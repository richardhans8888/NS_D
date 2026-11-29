"""Event footprints: where a disaster actually is on the ground, and where its carbon goes.

A live event arrives as a point. This module replaces the generic impact circle with what satellites and agencies
actually observed, and then splits the carbon in it into the pools it is moving to.

  fire         burning now      NASA FIRMS active-fire pixels, latest day (1 km; 375 m VIIRS points if FIRMS_MAP_KEY is set)
               burn scar        Sentinel-2 dNBR, before vs after, severity classes of Key & Benson (2006)
               smoke / CO2      Sentinel-5P carbon monoxide, 3-day mean (CO is emitted with CO2 by fires: it shows the plume)
                                + downwind cone from the current wind (6 / 12 / 24 h of travel)
  volcano      danger zone      exclusion radius typical for the PVMBG / MAGMA alert level (check the official bulletin)
               hot spots        FIRMS pixels near the vent (lava, burning vegetation)
               gas plume        Sentinel-5P sulphur dioxide, 3-day mean + ash-fall cone from the 500 hPa (~5.5 km) wind
  earthquake   shaking          USGS ShakeMap intensity contours when USGS has one; otherwise rings from the
                                Atkinson, Worden & Wald (2014) intensity equation (approximate)
               landslide risk   forest on slopes >= 25 deg inside the strong-shaking (MMI >= VI) zone
  flood        water            Sentinel-1 radar: backscatter drop > 3 dB to below -15 dB, permanent water removed
  storm        wind             BMKG warning area + GFS 10 m wind speed now
  drought      deficit          CHIRPS rainfall, last 30 days as % of the 2001-2020 mean
  disturbance  canopy loss      RADD radar alerts of the last 90 days
  landslide    risk             forest on slopes >= 25 deg near the report
  haze         smoke            Sentinel-5P absorbing aerosol index + carbon monoxide

Carbon in each zone: GEDI L4B above-ground biomass (1 km mean) on ESA WorldCover vegetation, x 0.47, x 44/12
(the same classes as the live feed's 'carbon in zone'). Fire: biomass-weighted FORMIND mortality, IPCC combustion 0.32,
dead wood decaying at the site's AET (same climate and pools as the carbon flow).
Its fate follows app/allometry.py: fire = IPCC eq. 2.27 now + dead-wood decay later (FORMIND); killed but unburned
trees = dead-wood decay; ash, haze, cloud = apparent loss only.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

from . import allometry as A, config, datasets as D

from .constants import CO2_PER_C, COMBUSTION, CO2E_PER_T_BIOMASS, WC_TREES, WC_VEGETATION   # one set of constants

# Carbon is counted on a carbon basis everywhere (biomass x 0.47 x 44/12), so "now" + "later" always add up to what was
# killed. The IPCC emission factor (1.58 t CO2 per t burned) leaves out the carbon emitted as CO and CH4, which
# becomes CO2 in the air within weeks to years; using it here made the fire's carbon not balance.
VOLCANO_KM = {"IV": 7.0, "III": 4.0, "II": 2.0, "I": 0.0}
S5P_CO = "COPERNICUS/S5P/NRTI/L3_CO"
S5P_SO2 = "COPERNICUS/S5P/NRTI/L3_SO2"
S5P_AER = "COPERNICUS/S5P/NRTI/L3_AER_AI"
GSW = "JRC/GSW1_4/GlobalSurfaceWater"
RADD = "projects/radar-wur/raddalert/v1"
GFS = "NOAA/GFS0P25"
_cache: dict = {}
TTL = 1800


# ------------------------------------------------------------------ small geometry helpers (lon/lat, km)

def _now() -> datetime:
    return datetime.now(timezone.utc)


def dest(lon: float, lat: float, bearing: float, km: float) -> list[float]:
    R = 6371.0
    b, d = math.radians(bearing), km / R
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return [round(math.degrees(lo2), 5), round(math.degrees(la2), 5)]


def ring(lon: float, lat: float, km: float, n: int = 72) -> list[list[float]]:
    pts = [dest(lon, lat, 360 * i / n, km) for i in range(n)]
    return pts + [pts[0]]


def cone(lon: float, lat: float, toward: float, km: float, half: float = 16.0, n: int = 16) -> list[list[float]]:
    pts = [[lon, lat]] + [dest(lon, lat, toward - half + 2 * half * i / n, km) for i in range(n + 1)] + [[lon, lat]]
    return pts


def poly(coords, **props) -> dict:
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [coords]}, "properties": props}


def fc(features) -> dict:
    return {"type": "FeatureCollection", "features": [f for f in features if f]}


def bounds_of(*colls, extra: list | None = None) -> list[float] | None:
    xs, ys = [], []

    def walk(c):
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        elif isinstance(c, (list, tuple)):
            for x in c:
                walk(x)
    for col in colls:
        for f in (col or {}).get("features", []):
            walk(f.get("geometry", {}).get("coordinates", []))
    for p in extra or []:
        walk(p)
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def compass(deg: float) -> str:
    names = ["north", "north-northeast", "northeast", "east-northeast", "east", "east-southeast", "southeast", "south-southeast",
             "south", "south-southwest", "southwest", "west-southwest", "west", "west-northwest", "northwest", "north-northwest"]
    return names[round(deg / 22.5) % 16]


# ------------------------------------------------------------------ wind

def wind(lon: float, lat: float, level: str = "10m") -> dict | None:
    """Current wind at the event: Open-Meteo (GFS/ICON blend); GFS 10 m via Earth Engine as a fallback.
    Returns where the wind blows FROM and TOWARD (degrees), speed in km/h."""
    try:
        var = {"10m": "10m", "850hPa": "850hPa", "500hPa": "500hPa"}[level]
        url = ("https://api.open-meteo.com/v1/forecast?latitude={:.3f}&longitude={:.3f}&hourly=wind_speed_{v},wind_direction_{v}"
               "&wind_speed_unit=kmh&forecast_hours=3&timezone=UTC").format(lat, lon, v=var)
        j = requests.get(url, timeout=12).json()
        h = j["hourly"]
        sp, fr = float(h[f"wind_speed_{var}"][0]), float(h[f"wind_direction_{var}"][0])
        return {"from_deg": round(fr), "toward_deg": round((fr + 180) % 360), "speed_kmh": round(sp, 1),
                "level": {"10m": "10 m", "850hPa": "850 hPa (~1.5 km)", "500hPa": "500 hPa (~5.5 km)"}[level],
                "time": h["time"][0] + "Z", "source": "Open-Meteo forecast API"}
    except Exception:  # noqa: BLE001
        pass
    try:
        import ee
        now_ms = int(_now().timestamp() * 1000)
        col = ee.ImageCollection(GFS).filter(ee.Filter.gte("forecast_time", now_ms - 3 * 3600_000)).filter(ee.Filter.lte("forecast_time", now_ms + 3 * 3600_000))
        img = ee.Image(col.sort("creation_time", False).first())
        v = img.select(["u_component_of_wind_10m_above_ground", "v_component_of_wind_10m_above_ground"], ["u", "v"]) \
               .reduceRegion(ee.Reducer.first(), ee.Geometry.Point([lon, lat]), 27830).getInfo()
        u, vv = float(v["u"]), float(v["v"])
        toward = (math.degrees(math.atan2(u, vv)) + 360) % 360
        return {"from_deg": round((toward + 180) % 360), "toward_deg": round(toward), "speed_kmh": round(math.hypot(u, vv) * 3.6, 1),
                "level": "10 m", "time": None, "source": "NOAA GFS 0.25° via Earth Engine"}
    except Exception:  # noqa: BLE001
        return None


def plume(lon: float, lat: float, w: dict | None, what: str, cap_km: float = 600) -> tuple[dict | None, list[dict]]:
    """Downwind cone with 6 / 12 / 24 h travel marks: where the smoke, gas or ash (and the CO2 with it) is heading."""
    if not w or w["speed_kmh"] < 0.5:
        return None, []
    marks = []
    for hh in (6, 12, 24):
        km = min(cap_km, w["speed_kmh"] * hh)
        marks.append({"h": hh, "km": round(km), "at": dest(lon, lat, w["toward_deg"], km)})
    far = marks[-1]["km"]
    feats = [poly(cone(lon, lat, w["toward_deg"], far, 14 if far > 200 else 20), kind="plume", what=what),
             {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[lon, lat], marks[-1]["at"]]}, "properties": {"kind": "axis"}}]
    # arrowheads along the axis
    for frac in (0.33, 0.66, 0.97):
        tip = dest(lon, lat, w["toward_deg"], far * frac)
        back = far * frac - max(3.0, far * 0.04)
        feats.append(poly([dest(lon, lat, w["toward_deg"] - 3, back), tip, dest(lon, lat, w["toward_deg"] + 3, back),
                           dest(lon, lat, w["toward_deg"] - 3, back)], kind="arrow"))
    return fc(feats), marks


# ------------------------------------------------------------------ Earth Engine pieces

def _ee():
    import ee
    return ee


def _tile(img, vis) -> str:
    return img.getMapId(vis)["tile_fetcher"].url_format


def _carbon_image():
    """Area, tree area and above-ground biomass. Biomass is counted on all vegetated land (same classes as the live
    feed's 'carbon in zone'), so the two always agree; 'forest_ha' is tree cover and mangrove only."""
    ee = _ee()
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    tree = wc.remap(WC_TREES, [1] * len(WC_TREES), 0)
    veg = wc.remap(WC_VEGETATION, [1] * len(WC_VEGETATION), 0)
    agb = ee.Image(D.GEDI_L4B).select("MU").unmask(0)
    pa = ee.Image.pixelArea().divide(1e4)
    return ee.Image.cat([pa.rename("area_ha"), pa.updateMask(tree).rename("forest_ha"),
                         pa.multiply(agb).updateMask(veg).rename("agb_t")])


def _aet(ev: dict) -> float:
    """Site actual evapotranspiration for the dead-wood decay rate: the same climate the carbon flow uses."""
    from .carbonflow import site_climate          # local import: carbonflow is heavier and only needed here
    try:
        return float(site_climate(float(ev["lon"]), float(ev["lat"]))["aet_mm"])
    except Exception:  # noqa: BLE001
        return A.DEFAULT_AET_MM


def zone_stats(mask, region, scale: int = 100) -> dict:
    """Area, forest area and above-ground biomass (t dry matter) inside a mask image."""
    ee = _ee()
    r = _carbon_image().updateMask(mask).reduceRegion(ee.Reducer.sum(), region, scale, maxPixels=1e10, bestEffort=True, tileScale=4).getInfo()
    area, forest, agb = (float(r.get(k) or 0) for k in ("area_ha", "forest_ha", "agb_t"))
    return {"area_ha": round(area, 1), "forest_ha": round(forest, 1), "agb_t": round(agb),
            "co2e_stock_t": round(agb * A.CARBON_FRACTION * CO2_PER_C)}


def _vectors(mask, region, scale: int, limit: int = 600) -> dict:
    v = mask.selfMask().reduceToVectors(geometry=region, scale=scale, geometryType="polygon", eightConnected=True,
                                        labelProperty="v", maxPixels=1e9, bestEffort=True, tileScale=4).limit(limit)
    return v.getInfo()


def _iso(d) -> str:
    return d.strftime("%Y-%m-%d")


def _event_time(ev: dict) -> datetime:
    try:
        return datetime.fromisoformat(str(ev.get("time", "")).replace("Z", "+00:00"))
    except ValueError:
        return _now()


# ------------------------------------------------------------------ per hazard

def _fire(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = max(float(ev.get("radius_km") or 5), 15.0)
    region = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    t = min(_event_time(ev), _now())

    def burning():
        col = ee.ImageCollection(D.FIRMS).filterDate(_iso(_now() - timedelta(days=8)), _iso(_now() + timedelta(days=1))).select("T21")
        last = ee.Date(col.aggregate_max("system:time_start"))
        newest = col.filterDate(last.advance(-1, "day"), last.advance(1, "day")).max().gt(0)
        recent = col.max().gt(0).And(newest.unmask(0).Not())
        a = _vectors(newest, region, 1000)
        b = _vectors(recent, region, 1000)
        day = last.format("YYYY-MM-dd").getInfo()
        for f in a.get("features", []):
            f["properties"] = {"kind": "now"}
        for f in b.get("features", []):
            f["properties"] = {"kind": "recent"}
        out["layers"].append({"id": "fire-recent", "label": "Burned in the last 7 days (FIRMS 1 km)", "kind": "fill", "color": "#ff9f43", "opacity": 0.35, "data": b})
        out["layers"].append({"id": "fire-now", "label": f"Burning on {day} (FIRMS 1 km, latest day)", "kind": "fill", "color": "#ff2d55", "opacity": 0.75, "glow": True, "data": a})
        out["facts"].append(f"{len(a.get('features', []))} burning patches on {day}, {len(b.get('features', []))} patches burned earlier this week (NASA FIRMS, 1 km pixels).")
        return newest

    def viirs():
        import os
        key = os.getenv("FIRMS_MAP_KEY", "").strip()
        if not key:
            out["notes"].append("Add a free NASA FIRMS MAP_KEY (FIRMS_MAP_KEY in .env) to see individual 375 m VIIRS fire points.")
            return
        d = R / 111.0
        url = (f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/VIIRS_SNPP_NRT/"
               f"{lon - d:.3f},{lat - d:.3f},{lon + d:.3f},{lat + d:.3f}/2")
        txt = requests.get(url, timeout=20).text.strip().splitlines()
        hdr = txt[0].split(",")
        pts = []
        for line in txt[1:600]:
            row = dict(zip(hdr, line.split(",")))
            pts.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(row["longitude"]), float(row["latitude"])]},
                        "properties": {"kind": "viirs", "frp": float(row.get("frp") or 0), "t": f"{row.get('acq_date')} {row.get('acq_time')}"}})
        out["layers"].append({"id": "fire-viirs", "label": f"VIIRS 375 m fire detections, last 48 h ({len(pts)})", "kind": "point", "color": "#ffd60a", "data": fc(pts)})

    def scar():
        from .analysis import s2
        post0, post1 = t - timedelta(days=20), _now()
        pre0, pre1 = t - timedelta(days=95), t - timedelta(days=25)
        nbr = lambda c: c.median().normalizedDifference(["B8", "B12"])  # noqa: E731
        # The burn scar is read only inside the event's own impact zone (the dashed circle), not the wider 15 km search box,
        # so no burn specks are painted around unrelated villages.
        zone = ee.Geometry.Point([lon, lat]).buffer(max(float(ev.get("radius_km") or 5), 3.0) * 1000)
        post_c, pre_c = s2(zone, _iso(post0), _iso(post1)), s2(zone, _iso(pre0), _iso(pre1))
        dnbr = nbr(pre_c).subtract(nbr(post_c)).rename("dnbr").clip(zone)
        # dNBR alone also lights up harvested and newly flooded rice paddies (green -> bare soil or water), which painted
        # whole farm belts as 'burn scar'. A pixel counts only if
        #   - a NASA FIRMS hotspot was within 1 km since just before the event (on farmland: the hotspot's own 1 km pixel),
        #   - it did not turn to water, and is not built-up or open water on WorldCover,
        #   - it belongs to a patch of at least ~0.2 ha (20 pixels): single specks are noise, not a burn.
        from .change import fire_near
        f0, f1 = _iso(pre1), _iso(_now() + timedelta(days=1))
        wet = post_c.median().normalizedDifference(["B3", "B11"]).gt(0.1)
        wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
        crop = wc.eq(40)
        near = crop.And(fire_near(zone, f0, f1, km=0)).Or(crop.Not().And(fire_near(zone, f0, f1, km=1)))
        keep = dnbr.gte(0.1).And(near).And(wet.unmask(0).Not()).And(wc.neq(50)).And(wc.neq(80))
        keep = keep.And(keep.selfMask().connectedPixelCount(40, True).gte(20).unmask(0))
        dnbr = dnbr.updateMask(keep)
        vis = {"min": 0.1, "max": 0.7, "palette": ["#ffe08a", "#ff9f43", "#ff3b30", "#9b1b4f"]}
        out["layers"].append({"id": "fire-scar", "label": "Burn scar near fire hotspots, Sentinel-2 dNBR (yellow low → purple high)", "kind": "raster",
                              "tiles": _tile(dnbr.updateMask(dnbr.gte(0.1)), vis), "opacity": 0.85,
                              "legend": {**vis, "unit": "dNBR"}})
        classes = {"low": (0.10, 0.27, 0.185), "moderate": (0.27, 0.66, 0.465), "high": (0.66, 2.0, 0.80)}
        return dnbr, classes, zone, {"after": f"{_iso(post0)} – {_iso(post1)}", "before": f"{_iso(pre0)} – {_iso(pre1)}"}

    def co():
        # Background CO over the tropics is ~0.03-0.04 mol/m², so a fixed threshold paints the whole region orange
        # (with stripes where the orbits do not overlap). Show only CO clearly above the regional median, within 250 km.
        roi = ee.Geometry.Point([lon, lat]).buffer(250_000)
        img = ee.ImageCollection(S5P_CO).select("CO_column_number_density") \
            .filterDate(_iso(_now() - timedelta(days=3)), _iso(_now() + timedelta(days=1))).mean().clip(roi)
        med = img.reduceRegion(ee.Reducer.median(), roi, 7000, bestEffort=True).get("CO_column_number_density").getInfo() or 0.035
        lo = float(med) * 1.2
        vis = {"min": lo, "max": max(float(med) * 2.0, lo + 0.01), "palette": ["#ffd166", "#ff8c42", "#d9480f", "#7c2d12"]}
        out["layers"].append({"id": "co", "label": "Smoke: carbon monoxide above the regional background, Sentinel-5P, last 3 days", "kind": "raster",
                              "tiles": _tile(img.updateMask(img.gte(lo)), vis), "opacity": 0.5, "legend": {**vis, "unit": "mol/m²"}})

    with ThreadPoolExecutor(max_workers=4) as pool:
        fb, fs, fc_, fv = pool.submit(burning), pool.submit(scar), pool.submit(co), pool.submit(viirs)
        res = {}
        for name, f in (("burning", fb), ("scar", fs), ("co", fc_), ("viirs", fv)):
            try:
                res[name] = f.result()
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"{name}: {str(e)[:160]}")

    now_t = committed_t = 0.0
    aet = _aet(ev)
    if res.get("scar"):
        dnbr, classes, zone, win = res["scar"]
        jobs = {k: (lambda lo=lo, hi=hi: zone_stats(dnbr.gte(lo).And(dnbr.lt(hi)), zone, 30)) for k, (lo, hi, _) in classes.items()}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {k: pool.submit(fn) for k, fn in jobs.items()}
        for k, (lo, hi, mid) in classes.items():
            try:
                z = futs[k].result()
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"scar {k}: {str(e)[:120]}")
                continue
            s = A.severity_from_dnbr(mid)
            p = A.fire_mortality_biomass(s, 3)                       # share of the biomass killed
            killed = z["agb_t"] * p * (1 + A.ROOT_SHOOT) * CO2E_PER_T_BIOMASS   # t CO2e, trees and roots
            now = z["agb_t"] * p * COMBUSTION * CO2E_PER_T_BIOMASS              # burned leaves, bark and wood
            later = max(0.0, A.air_within(killed - now, 0.0, aet, 30))         # dead wood reaching the air within 30 years
            now_t += now
            committed_t += later
            out["zones"].append({"name": f"Burn scar, {k} severity (dNBR {lo}–{hi if hi < 2 else '+'})", **z, "role": "burned",
                                 "p_die": round(p, 2), "co2e_now_t": round(now), "co2e_later_t": round(later)})
        out["facts"].append(f"Burn scar compares Sentinel-2 before ({win['before']}) and after ({win['after']}); smoke and cloud can hide part of it.")
        out["facts"].append("Burn scar is read only inside the impact zone, within 1 km of a NASA FIRMS hotspot (on farmland: under the hotspot itself), "
                            "in patches of 0.2 ha or more. Harvested or flooded rice fields lose the same signal without any fire, so they are left out.")
    if res.get("burning") is not None:
        try:
            z = zone_stats(res["burning"], region, 100)
            out["zones"].append({"name": "Burning on the latest FIRMS day (1 km pixels)", **z, "role": "burning"})
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"burning stats: {str(e)[:120]}")
    w = wind(lon, lat, "850hPa") or wind(lon, lat, "10m")
    out["wind"] = w
    pl, marks = plume(lon, lat, w, "smoke and CO₂")
    if pl:
        out["layers"].append({"id": "plume", "label": f"Smoke drift, next 24 h (wind {w['level']})", "kind": "plume", "color": "#ffb86b", "data": pl})
        out["marks"] = marks
    out["fate"] = {"mechanism": "A", "now_t": round(now_t), "later_t": round(committed_t), "at_risk_t": 0, "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Burned leaves, bark and wood go to the air within days (IPCC combustion factor 0.32 of the killed trees' above-ground biomass; all of its carbon counted as CO₂).",
                             "Trees killed but not consumed stand as dead wood and rot: about half of it reaches the air in ~5 years (FORMIND dead-wood decay).",
                             "Peat under the forest can burn for weeks and release more than the trees; Sentinel-2 cannot see burn depth."]}


def _volcano(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    mag = str(ev.get("magnitude") or "")
    lv = next((k for k in ("IV", "III", "II") if f"Level {k}" in mag or f"level {k}" in mag), None)
    if not lv:
        lv = {3: "IV", 2: "III"}.get(int(ev.get("severity") or 1), "II")
    r_km = VOLCANO_KM[lv]
    pt = ee.Geometry.Point([lon, lat])
    excl = ring(lon, lat, r_km)
    out["layers"].append({"id": "excl", "label": f"Exclusion zone {r_km:g} km (typical for alert Level {lv}; check the MAGMA bulletin)",
                          "kind": "fill", "color": "#ff5e3a", "opacity": 0.22, "data": fc([poly(excl, kind="excl")])})
    w = wind(lon, lat, "500hPa") or wind(lon, lat, "10m")
    out["wind"] = w
    pl, marks = plume(lon, lat, w, "ash and gas", cap_km=400)
    if pl:
        erupting = lv in ("III", "IV")
        out["layers"].append({"id": "plume", "kind": "plume", "color": "#c8b6a6", "data": pl,
                              "label": (f"Ash and gas drift, next 24 h (wind forecast, {w['level']})" if erupting else
                                        f"If it erupts: where ash and gas would drift, next 24 h (wind forecast, {w['level']})")})
        out["marks"] = marks
        # Where the ash lands: the first 60 km downwind, the same corridor the zone statistics below are taken over.
        # Drawn as an area so the map shows which forest is affected, not only the thin drift line.
        out["layers"].append({"id": "ashzone", "label": ("Ash-fall corridor, first 60 km downwind (forest may look damaged here)" if erupting else
                                                         "If it erupts: where ash would fall today, first 60 km downwind (wind forecast)"),
                              "kind": "fill", "color": "#f4a259", "opacity": 0.24,
                              "data": fc([poly(cone(lon, lat, w["toward_deg"], min(60, marks[-1]["km"]), 20), kind="ash")])})

    def so2():
        img = ee.ImageCollection(S5P_SO2).select("SO2_column_number_density").filterDate(_iso(_now() - timedelta(days=3)), _iso(_now() + timedelta(days=1))).mean()
        vis = {"min": 0.0005, "max": 0.005, "palette": ["#2b2d42", "#8d99ae", "#f4d35e", "#ee6c4d"]}
        out["layers"].append({"id": "so2", "label": "Volcanic gas: sulphur dioxide seen by Sentinel-5P, last 3 days", "kind": "raster",
                              "tiles": _tile(img.updateMask(img.gte(0.0005)), vis), "opacity": 0.6, "legend": {**vis, "unit": "mol/m²"}})

    def aer():
        # Observed, not forecast: Sentinel-5P's absorbing aerosol index rises above ~1 where ash or smoke is in the air.
        # Shown only where it is high, so a quiet volcano draws nothing and a real eruption shows its actual plume.
        area = pt.buffer(300000)
        img = (ee.ImageCollection(S5P_AER).select("absorbing_aerosol_index").filterBounds(area)
               .filterDate(_iso(_now() - timedelta(days=3)), _iso(_now() + timedelta(days=1))).max())
        vis = {"min": 1, "max": 4, "palette": ["#fde68a", "#f59e0b", "#b45309", "#5b2a0c"]}
        out["layers"].append({"id": "aer", "label": "Ash and smoke actually seen by Sentinel-5P, last 3 days (aerosol index above 1)",
                              "kind": "raster", "tiles": _tile(img.updateMask(img.gte(1)).clip(area), vis), "opacity": 0.55,
                              "legend": {**vis, "unit": "index"}})

    def hot():
        col = ee.ImageCollection(D.FIRMS).filterDate(_iso(_now() - timedelta(days=7)), _iso(_now() + timedelta(days=1))).select("T21")
        v = _vectors(col.max().gt(0), pt.buffer(15000), 1000)
        for f in v.get("features", []):
            f["properties"] = {"kind": "now"}
        out["layers"].append({"id": "hot", "label": "Hot spots near the vent, last 7 days (lava or burning vegetation)", "kind": "fill",
                              "color": "#ff2d55", "opacity": 0.7, "glow": True, "data": v})

    def z_excl():
        return zone_stats(ee.Image(1).clip(ee.Geometry.Polygon([excl])), ee.Geometry.Polygon([excl]), 100) if r_km > 0 else None

    def z_ash():
        if not marks:
            return None
        g = ee.Geometry.Polygon([cone(lon, lat, w["toward_deg"], min(60, marks[-1]["km"]), 20)])
        return zone_stats(ee.Image(1).clip(g), g, 100)

    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = {k: pool.submit(fn) for k, fn in (("so2", so2), ("aer", aer), ("hot", hot), ("excl", z_excl), ("ash", z_ash))}
    res = {}
    for k, f in futs.items():
        try:
            res[k] = f.result()
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{k}: {str(e)[:160]}")
    risk = 0
    if res.get("excl"):
        out["zones"].append({"name": f"Inside the {r_km:g} km exclusion zone", **res["excl"], "role": "at_risk"})
        risk = res["excl"]["co2e_stock_t"]
    if res.get("ash"):
        out["zones"].append({"name": "Ash-fall corridor, first 60 km downwind", **res["ash"], "role": "apparent"})
    out["fate"] = {"mechanism": "B/C", "now_t": 0, "later_t": 0, "at_risk_t": risk, "apparent": True,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Pyroclastic flows and lava inside the exclusion zone burn or bury forest: that carbon is at risk (released now if burned, later if buried and rotting).",
                             "Ash on leaves downwind makes the forest look dead to optical satellites while the trees are alive: apparent loss, not emission. Radar (Sentinel-1) checks this.",
                             "The volcano's own CO₂ and SO₂ come from magma, not from the forest, and are not counted as forest carbon."]}


def _ipe_mmi(m: float, r_hypo: float) -> float:
    """Atkinson, Worden & Wald (2014) intensity prediction equation (as published for North America; approximate here)."""
    lr = math.log10(max(r_hypo, 1.0))
    return 0.309 + 1.864 * m - 1.672 * lr - 0.00219 * r_hypo + 1.77 * max(0.0, math.log10(r_hypo / 50)) - 0.383 * m * lr


def _ipe_radius(m: float, depth: float, level: float) -> float | None:
    lo, hi = 0.0, 1500.0
    if _ipe_mmi(m, math.hypot(0, depth)) < level:
        return None
    for _ in range(50):
        mid = (lo + hi) / 2
        if _ipe_mmi(m, math.hypot(mid, depth)) >= level:
            lo = mid
        else:
            hi = mid
    return lo


ROMAN = {4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX"}
MMI_COLOR = {4: "#9ecae1", 5: "#fdd049", 6: "#fdae61", 7: "#f46d43", 8: "#d73027", 9: "#a50026"}


def _shakemap(ev: dict) -> dict | None:
    """USGS ShakeMap MMI contours for this quake (matched by id, or by time and place for BMKG events)."""
    uid = ev["id"][5:] if ev["id"].startswith("usgs-") else None
    if not uid:
        t = _event_time(ev)
        q = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime={}&endtime={}&latitude={}&longitude={}&maxradiuskm=150"
             .format((t - timedelta(minutes=6)).strftime("%Y-%m-%dT%H:%M:%S"), (t + timedelta(minutes=6)).strftime("%Y-%m-%dT%H:%M:%S"), ev["lat"], ev["lon"]))
        feats = requests.get(q, timeout=15).json().get("features", [])
        if not feats:
            return None
        uid = feats[0]["id"]
    det = requests.get(f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/{uid}.geojson", timeout=15).json()
    sm = (det.get("properties", {}).get("products", {}).get("shakemap") or [None])[0]
    if not sm:
        return None
    url = (sm.get("contents", {}).get("download/cont_mmi.json") or {}).get("url")
    if not url:
        return None
    g = requests.get(url, timeout=20).json()
    for f in g.get("features", []):
        v = f.get("properties", {}).get("value")
        f["properties"] = {"mmi": v, "color": f.get("properties", {}).get("color") or MMI_COLOR.get(round(v or 0), "#fdae61"), "kind": "mmi"}
    return {"data": g, "url": f"https://earthquake.usgs.gov/earthquakes/eventpage/{uid}/shakemap"}


def _quake(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    try:
        m = float(str(ev.get("magnitude") or ev.get("title", "")).replace("M", "").split()[0])
    except (ValueError, IndexError):
        m = 5.0
    try:
        depth = float(str(ev.get("detail", "")).split("Depth")[1].split("km")[0].strip())
    except (IndexError, ValueError):
        depth = 10.0
    rings = {lvl: _ipe_radius(m, depth, lvl) for lvl in (4, 5, 6, 7, 8)}
    sm = None
    try:
        sm = _shakemap(ev)
    except Exception as e:  # noqa: BLE001
        out["notes"].append(f"USGS ShakeMap not available ({str(e)[:80]}); showing estimated intensity rings.")
    if sm:
        out["layers"].append({"id": "mmi", "label": "Shaking intensity, USGS ShakeMap contours (MMI)", "kind": "mmi", "data": sm["data"]})
        out["facts"].append(f"Shaking contours from USGS ShakeMap: {sm['url']}")
    else:
        feats = [poly(ring(lon, lat, r), mmi=lvl, color=MMI_COLOR[lvl], kind="mmi") for lvl, r in rings.items() if r and r > 0.5]
        out["layers"].append({"id": "mmi", "label": "Estimated shaking intensity (MMI rings, Atkinson–Worden–Wald 2014; approximate)",
                              "kind": "mmi", "estimated": True, "data": fc(feats)})
    r6 = rings.get(6)
    out["facts"].append(f"M{m:.1f} at {depth:.0f} km depth: strong shaking (MMI VI+) to about {r6:.0f} km." if r6 else
                        f"M{m:.1f} at {depth:.0f} km depth: estimated shaking stays below MMI VI (light damage only).")
    if r6 and r6 > 0.5:
        g = ee.Geometry.Point([lon, lat]).buffer(min(r6, 120) * 1000)
        slope = ee.Terrain.slope(ee.ImageCollection(D.DEM).select("DEM").mosaic().setDefaultProjection("EPSG:4326", None, 30))
        wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
        risk = slope.gte(25).And(wc.eq(10)).selfMask()
        try:
            out["layers"].append({"id": "slide", "label": "Landslide-prone forest: slope ≥ 25° inside strong shaking", "kind": "raster",
                                  "tiles": _tile(risk.clip(g), {"palette": ["#f7c35c"]}), "opacity": 0.75})
            z = zone_stats(risk, g, 60)
            out["zones"].append({"name": "Steep forest inside MMI ≥ VI (landslide-prone)", **z, "role": "at_risk"})
            risk_t = z["co2e_stock_t"]
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"landslide risk: {str(e)[:140]}")
            risk_t = 0
    else:
        risk_t = 0
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": risk_t, "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Shaking itself releases no forest carbon.",
                             "Landslides on steep forested slopes bury or uproot trees: that carbon moves to dead wood and soil and reaches the air over years, or stays buried.",
                             "Run 'Analyse this area' after the event to measure the actual landslide scars (Sentinel-2 / Dynamic World)."]}


def _flood(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = max(float(ev.get("radius_km") or 15), 15.0)
    g = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    from .analysis import s1
    after = s1(g, _iso(_now() - timedelta(days=12)), _iso(_now() + timedelta(days=1))).select("VV").min().focalMedian(30, "circle", "meters")
    before = s1(g, _iso(_now() - timedelta(days=75)), _iso(_now() - timedelta(days=20))).select("VV").median().focalMedian(30, "circle", "meters")
    perm = ee.Image(GSW).select("occurrence").unmask(0).gte(80)
    slope = ee.Terrain.slope(ee.ImageCollection(D.DEM).select("DEM").mosaic().setDefaultProjection("EPSG:4326", None, 30))
    water = after.lt(-15).And(after.subtract(before).lt(-3)).And(perm.Not()).And(slope.lt(5)).selfMask().clip(g)
    out["layers"].append({"id": "water", "label": "Flood water, Sentinel-1 radar (last 12 days vs 3–10 weeks before)", "kind": "raster",
                          "tiles": _tile(water, {"palette": ["#4dabf7"]}), "opacity": 0.8})
    z = zone_stats(water, g, 30)
    out["zones"].append({"name": "Newly flooded land", **z, "role": "at_risk"})
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": z["co2e_stock_t"], "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Most trees survive a short flood. If water stays for weeks, non-wetland trees die and rot: carbon moves to dead wood, then the air.",
                             "Under water, decay runs without oxygen and part of the carbon leaves as methane (CH₄), a stronger greenhouse gas.",
                             "Flood sediment can also bury organic matter and lock some carbon away."]}


def _drought(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = max(float(ev.get("radius_km") or 25), 60.0)
    g = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    col = ee.ImageCollection(D.CHIRPS)
    last = ee.Date(col.filterDate(_iso(_now() - timedelta(days=90)), _iso(_now())).aggregate_max("system:time_start"))
    start = last.advance(-30, "day")
    now_sum = col.filterDate(start, last.advance(1, "day")).sum()
    d0, d1 = start.getRelative("day", "year"), last.getRelative("day", "year")
    clim = col.filterDate("2001-01-01", "2021-01-01").filter(ee.Filter.calendarRange(d0.add(1), d1.add(1), "day_of_year")).sum().divide(20)
    pct = now_sum.divide(clim.max(1)).multiply(100).clip(ee.Geometry.Point([lon, lat]).buffer(250000))
    vis = {"min": 0, "max": 150, "palette": ["#8c2d04", "#ec7014", "#fee391", "#c7e9c0", "#238b45"]}
    out["layers"].append({"id": "rain", "label": "Rain in the last 30 days, % of normal (CHIRPS)", "kind": "raster", "tiles": _tile(pct, vis),
                          "opacity": 0.6, "legend": {**vis, "unit": "% of normal"}})
    z = zone_stats(pct.lt(50), g, 500)
    out["zones"].append({"name": "Below half of normal rain", **z, "role": "at_risk"})
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": z["co2e_stock_t"], "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Drought first cuts photosynthesis: the forest absorbs less CO₂ (a weaker sink, not yet a release).",
                             "Long droughts kill large trees, whose wood then rots, and dry peat and litter make fires far more likely.",
                             "In 2015 drought plus fire made Indonesian forests a large carbon source."]}


def _storm(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = float(ev.get("radius_km") or 30)
    out["layers"].append({"id": "warn", "label": f"BMKG warning area (approximate, {R:g} km)", "kind": "line", "color": "#8ab8ff", "dash": True,
                          "data": fc([poly(ring(lon, lat, R), kind="warn")])})
    now_ms = int(_now().timestamp() * 1000)
    col = ee.ImageCollection(GFS).filter(ee.Filter.gte("forecast_time", now_ms - 3 * 3600_000)).filter(ee.Filter.lte("forecast_time", now_ms + 3 * 3600_000))
    img = ee.Image(col.sort("creation_time", False).first())
    sp = img.select("u_component_of_wind_10m_above_ground").hypot(img.select("v_component_of_wind_10m_above_ground")).multiply(3.6)
    vis = {"min": 10, "max": 70, "palette": ["#0b3d91", "#2a9df4", "#f9c74f", "#f3722c", "#d00000"]}
    out["layers"].append({"id": "windspeed", "label": "Wind speed now, km/h (GFS 10 m)", "kind": "raster",
                          "tiles": _tile(sp.clip(ee.Geometry.Point([lon, lat]).buffer(300000)), vis), "opacity": 0.45, "legend": {**vis, "unit": "km/h"}})
    g = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    z = zone_stats(ee.Image(1), g, 100)
    out["zones"].append({"name": "Forest inside the warning area", **z, "role": "at_risk"})
    out["wind"] = wind(lon, lat, "10m")
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": z["co2e_stock_t"], "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["Strong wind snaps and uproots trees. Nothing burns, so no CO₂ is released on the day.",
                             "Fallen trees rot on the ground: their carbon reaches the air over years (half-life about 5 years in a wet climate).",
                             "RADD radar alerts usually show the windthrow gaps within 1–2 weeks."]}


def _disturbance(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = max(float(ev.get("radius_km") or 8), 10.0)
    g = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    img = ee.ImageCollection(RADD).filterMetadata("layer", "contains", "alert").filterBounds(g).sort("system:time_end", False).mosaic()
    d = (_now() - timedelta(days=90)).date()
    cutoff = (d.year % 100) * 1000 + d.timetuple().tm_yday
    alert = img.select("Alert").gte(2).And(img.select("Date").gte(cutoff)).selfMask().clip(g)
    out["layers"].append({"id": "radd", "label": "Canopy lost in the last 90 days (RADD radar alerts, 10 m)", "kind": "raster",
                          "tiles": _tile(alert, {"palette": ["#ff4fd8"]}), "opacity": 0.9})
    z = zone_stats(alert, g, 10)
    out["zones"].append({"name": "Canopy lost (RADD)", **z, "role": "lost"})
    lost = z["co2e_stock_t"] * (1 + A.ROOT_SHOOT)
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": round(A.air_within(lost, 0.0, _aet(ev), 30)), "at_risk_t": 0, "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["RADD shows where the canopy disappeared but not why: windthrow, dieback, logging or fire.",
                             "If the wood is left, it rots over years; if it is burned for clearing, most goes to the air at once; if it is harvested, some stays in timber."]}


def _landslide(ev: dict, out: dict) -> None:
    ee = _ee()
    lon, lat = ev["lon"], ev["lat"]
    R = max(float(ev.get("radius_km") or 5), 5.0)
    g = ee.Geometry.Point([lon, lat]).buffer(R * 1000)
    slope = ee.Terrain.slope(ee.ImageCollection(D.DEM).select("DEM").mosaic().setDefaultProjection("EPSG:4326", None, 30))
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    risk = slope.gte(25).And(wc.eq(10)).selfMask().clip(g)
    out["layers"].append({"id": "slide", "label": "Landslide-prone forest: slope ≥ 25°", "kind": "raster", "tiles": _tile(risk, {"palette": ["#f7c35c"]}), "opacity": 0.75})
    z = zone_stats(risk, g, 30)
    out["zones"].append({"name": "Steep forest near the report", **z, "role": "at_risk"})
    out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": z["co2e_stock_t"], "apparent": False,
                   "half_life_yr": round(math.log(2) / A.deadwood_k(_aet(ev)), 1),
                   "lines": ["A landslide strips trees and topsoil: buried wood decays slowly, exposed wood rots over years.",
                             "Analyse the area to map the actual scar from Sentinel-2 and Dynamic World."]}


def _haze(ev: dict, out: dict) -> None:
    ee = _ee()
    img = ee.ImageCollection(S5P_AER).select("absorbing_aerosol_index").filterDate(_iso(_now() - timedelta(days=3)), _iso(_now() + timedelta(days=1))).mean()
    vis = {"min": 0.5, "max": 3.5, "palette": ["#5c4d3c", "#a68a64", "#e9c46a", "#f4a261"]}
    out["layers"].append({"id": "aer", "label": "Smoke haze: Sentinel-5P absorbing aerosol index, last 3 days", "kind": "raster",
                          "tiles": _tile(img.updateMask(img.gte(0.5)), vis), "opacity": 0.6, "legend": {**vis, "unit": "index"}})
    w = wind(ev["lon"], ev["lat"], "850hPa") or wind(ev["lon"], ev["lat"], "10m")
    out["wind"] = w
    pl, marks = plume(ev["lon"], ev["lat"], w, "haze")
    if pl:
        out["layers"].append({"id": "plume", "label": f"Haze drift, next 24 h (wind {w['level']})", "kind": "plume", "color": "#d6b98c", "data": pl})
        out["marks"] = marks
    out["fate"] = {"mechanism": "C", "now_t": 0, "later_t": 0, "at_risk_t": 0, "apparent": True, "half_life_yr": None,
                   "lines": ["Haze here is smoke from fires elsewhere: the CO₂ was released where the fires burn, not where the haze sits.",
                             "Under haze, optical satellites see a dull, 'damaged' forest that is actually fine: apparent loss, a false alarm."]}


BUILDERS = {"fire": _fire, "volcano": _volcano, "earthquake": _quake, "flood": _flood, "drought": _drought, "storm": _storm,
            "disturbance": _disturbance, "landslide": _landslide, "haze": _haze}

SOURCES = {
    "fire": ["NASA FIRMS (MODIS/VIIRS) via Earth Engine", "Copernicus Sentinel-2 (dNBR; Key & Benson 2006)", "Copernicus Sentinel-5P TROPOMI CO",
             "Open-Meteo / NOAA GFS wind", "IPCC 2006/2019 fire emissions", "FORMIND fire mortality and dead-wood decay"],
    "volcano": ["PVMBG / MAGMA Indonesia alert levels", "Copernicus Sentinel-5P TROPOMI SO₂", "NASA FIRMS", "Open-Meteo 500 hPa wind"],
    "earthquake": ["USGS ShakeMap (or Atkinson, Worden & Wald 2014 intensity equation)", "Copernicus DEM GLO-30 slope", "ESA WorldCover"],
    "flood": ["Copernicus Sentinel-1 GRD", "JRC Global Surface Water (permanent water removed)", "Copernicus DEM"],
    "drought": ["CHIRPS daily rainfall (UCSB), 2001–2020 normal"],
    "storm": ["BMKG nowcast warnings", "NOAA GFS 0.25° wind"],
    "disturbance": ["RADD radar alerts (Wageningen University)"],
    "landslide": ["Copernicus DEM GLO-30", "ESA WorldCover"],
    "haze": ["Copernicus Sentinel-5P TROPOMI aerosol index", "Open-Meteo wind"],
}


def footprint(ev: dict) -> dict:
    """Everything the map and the carbon-fate panel need for one event (cached 30 min)."""
    key = f"{ev.get('id')}:{ev.get('time')}"
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    typ = ev.get("type", "other")
    out = {"ok": True, "event_id": ev.get("id"), "type": typ, "simulated": False, "layers": [], "zones": [], "facts": [], "notes": [],
           "errors": [], "wind": None, "marks": [], "fate": None, "sources": SOURCES.get(typ, []), "generated": _now().isoformat(timespec="seconds")}
    if config.SIMULATE_EE:
        out = simulate(ev)
    else:
        fn = BUILDERS.get(typ)
        if not fn:
            out["ok"] = False
            out["errors"].append(f"No footprint method for '{typ}' events yet.")
        else:
            from . import ee_client
            ee_client.require()
            try:
                fn(ev, out)
            except Exception as e:  # noqa: BLE001
                out["errors"].append(str(e)[:240])
                out["ok"] = bool(out["layers"])
    _finish(ev, out)
    _cache[key] = (time.time(), out)
    return out


def _finish(ev: dict, out: dict) -> None:
    geo = [l["data"] for l in out["layers"] if l.get("data") and l.get("kind") != "plume"]
    extra = [[ev["lon"], ev["lat"]]] + ([out["marks"][0]["at"]] if out.get("marks") and out["marks"][0]["km"] <= 40 else [])
    b = bounds_of(*geo, extra=extra)
    if b and b[2] - b[0] < 0.08:
        b = [b[0] - 0.06, b[1] - 0.06, b[2] + 0.06, b[3] + 0.06]
    out["bounds"] = b
    if out.get("marks"):
        try:
            from .live import _placename
            out["marks"][-1]["place"] = _placename(*out["marks"][-1]["at"]) or None
        except Exception:  # noqa: BLE001
            pass
    w = out.get("wind")
    if w and out.get("marks"):
        m = out["marks"]
        out["drift"] = (f"Heading {compass(w['toward_deg'])} at {w['speed_kmh']:.0f} km/h ({w['level']} wind): about {m[0]['km']} km in 6 h, "
                        f"{m[-1]['km']} km in 24 h" + (f", toward {m[-1]['place']}" if m[-1].get("place") else "") + ".")


# ------------------------------------------------------------------ simulated (offline UI development)

def simulate(ev: dict) -> dict:
    import random
    rng = random.Random(hash(ev.get("id")) & 0xFFFF)
    lon, lat, typ = ev["lon"], ev["lat"], ev.get("type", "fire")
    out = {"ok": True, "event_id": ev.get("id"), "type": typ, "simulated": True, "layers": [], "zones": [], "facts": [], "notes": [],
           "errors": [], "wind": None, "marks": [], "fate": None, "sources": SOURCES.get(typ, []), "generated": _now().isoformat(timespec="seconds")}

    def blobs(n, spread_km, size_km, kind):
        feats = []
        for _ in range(n):
            c = dest(lon, lat, rng.uniform(0, 360), abs(rng.gauss(0, spread_km)))
            r = size_km * rng.uniform(0.5, 1.3)
            pts = [dest(c[0], c[1], a, r * rng.uniform(0.6, 1.25)) for a in range(0, 360, 30)]
            feats.append(poly(pts + [pts[0]], kind=kind))
        return fc(feats)
    w = {"from_deg": rng.choice([90, 110, 135]), "speed_kmh": round(rng.uniform(8, 22), 1), "level": "850 hPa (~1.5 km)", "source": "simulated"}
    w["toward_deg"] = (w["from_deg"] + 180) % 360
    agb_ha = rng.uniform(120, 260)
    if typ in ("fire", "haze"):
        out["layers"] += [{"id": "fire-recent", "label": "Burned in the last 7 days (simulated)", "kind": "fill", "color": "#ff9f43", "opacity": 0.35, "data": blobs(9, 5, 0.9, "recent")},
                          {"id": "fire-now", "label": "Burning on the latest day (simulated)", "kind": "fill", "color": "#ff2d55", "opacity": 0.75, "glow": True, "data": blobs(5, 3, 0.6, "now")}]
        out["layers"].append({"id": "fire-scar", "label": "Burn scar dNBR (simulated outline)", "kind": "fill", "color": "#9b1b4f", "opacity": 0.4, "data": blobs(4, 2.5, 1.8, "scar")})
        burned = rng.uniform(800, 3000)
        p = A.fire_mortality_biomass(0.6, 3)
        now = burned * agb_ha * p * COMBUSTION * CO2E_PER_T_BIOMASS
        later = A.air_within(burned * agb_ha * p * ((1 + A.ROOT_SHOOT) - COMBUSTION) * CO2E_PER_T_BIOMASS, 0.0, A.DEFAULT_AET_MM, 30)
        out["zones"] = [{"name": "Burn scar (simulated)", "area_ha": round(burned), "forest_ha": round(burned * 0.7), "agb_t": round(burned * agb_ha),
                         "co2e_stock_t": round(burned * agb_ha * CO2E_PER_T_BIOMASS), "role": "burned", "co2e_now_t": round(now), "co2e_later_t": round(later)}]
        out["fate"] = {"mechanism": "A", "now_t": round(now), "later_t": round(later), "at_risk_t": 0, "apparent": typ == "haze", "half_life_yr": round(math.log(2) / A.deadwood_k(A.DEFAULT_AET_MM), 1),
                       "lines": ["Simulated numbers (development mode)."]}
    elif typ == "volcano":
        out["layers"].append({"id": "excl", "label": "Exclusion zone 4 km (simulated)", "kind": "line", "color": "#ff5e3a", "dash": True, "data": fc([poly(ring(lon, lat, 4), kind="excl")])})
        out["layers"].append({"id": "hot", "label": "Hot spots near the vent (simulated)", "kind": "fill", "color": "#ff2d55", "opacity": 0.7, "glow": True, "data": blobs(3, 0.8, 0.5, "now")})
        out["zones"] = [{"name": "Inside the exclusion zone", "area_ha": 5027, "forest_ha": 2100, "agb_t": round(2100 * agb_ha), "co2e_stock_t": round(2100 * agb_ha * CO2E_PER_T_BIOMASS), "role": "at_risk"}]
        out["fate"] = {"mechanism": "B/C", "now_t": 0, "later_t": 0, "at_risk_t": out["zones"][0]["co2e_stock_t"], "apparent": True, "half_life_yr": round(math.log(2) / A.deadwood_k(A.DEFAULT_AET_MM), 1), "lines": ["Simulated."]}
        w["level"] = "500 hPa (~5.5 km)"
    elif typ == "earthquake":
        feats = [poly(ring(lon, lat, r), mmi=l, color=MMI_COLOR[l], kind="mmi") for l, r in ((4, 90), (5, 45), (6, 20), (7, 8))]
        out["layers"].append({"id": "mmi", "label": "Estimated shaking intensity (simulated)", "kind": "mmi", "estimated": True, "data": fc(feats)})
        out["layers"].append({"id": "slide", "label": "Landslide-prone forest (simulated)", "kind": "fill", "color": "#f7c35c", "opacity": 0.6, "data": blobs(12, 10, 0.9, "slide")})
        out["zones"] = [{"name": "Steep forest inside MMI ≥ VI", "area_ha": 6400, "forest_ha": 6400, "agb_t": round(6400 * agb_ha), "co2e_stock_t": round(6400 * agb_ha * CO2E_PER_T_BIOMASS), "role": "at_risk"}]
        out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": out["zones"][0]["co2e_stock_t"], "apparent": False, "half_life_yr": round(math.log(2) / A.deadwood_k(A.DEFAULT_AET_MM), 1), "lines": ["Simulated."]}
        w = None
    else:
        out["layers"].append({"id": "zone", "label": f"{typ.title()} footprint (simulated)", "kind": "fill", "color": "#4dabf7", "opacity": 0.5, "data": blobs(8, 6, 1.4, "zone")})
        out["zones"] = [{"name": "Affected land (simulated)", "area_ha": 3000, "forest_ha": 1500, "agb_t": round(1500 * agb_ha), "co2e_stock_t": round(1500 * agb_ha * CO2E_PER_T_BIOMASS), "role": "at_risk"}]
        out["fate"] = {"mechanism": "B", "now_t": 0, "later_t": 0, "at_risk_t": out["zones"][0]["co2e_stock_t"], "apparent": False, "half_life_yr": round(math.log(2) / A.deadwood_k(A.DEFAULT_AET_MM), 1), "lines": ["Simulated."]}
        w = None
    out["wind"] = w
    if w:
        pl, marks = plume(lon, lat, w, "smoke and CO₂" if typ != "volcano" else "ash and gas")
        out["layers"].append({"id": "plume", "label": f"Drift, next 24 h (wind {w['level']}, simulated)", "kind": "plume", "color": "#ffb86b" if typ != "volcano" else "#c8b6a6", "data": pl})
        out["marks"] = marks
    return out
