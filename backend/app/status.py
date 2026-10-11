"""Current hazard status of a project area: what is happening there now, and how it disturbs carbon and its measurement.

Each signal comes with a level: ok | watch | warning | unknown, plus the numbers behind it.
  nearby    live disaster events within 150 km (same feeds as the home map)
  weather   wind and rain right now (NOAA GFS)
  fire      NASA FIRMS hotspots in the area, last 3 and 7 days
  rain      CHIRPS rainfall, last 30 / 90 days, as % of the 2001-2020 normal (drought / extreme wet)
  flood     Sentinel-1 open water in the last 12 days beyond the permanent water mask (flood / surge)
  greenness MODIS NDVI, last 32 days vs the same weeks of 2015-2024 (drought stress, dieback, ash)
  forest    RADD radar forest-disturbance alerts, last 30 / 90 days (windthrow, insects, logging)
"""
from __future__ import annotations

import math
import time
from datetime import date, timedelta

from . import config, geo, live

_cache: dict = {}


def _lvl(v, warn, watch, low_is_bad=False):
    if v is None:
        return "unknown"
    if low_is_bad:
        return "warning" if v <= warn else "watch" if v <= watch else "ok"
    return "warning" if v >= warn else "watch" if v >= watch else "ok"


def _nearby(c, radius_km=150):
    region = "indonesia" if (94 <= c[0] <= 141.5 and -11.5 <= c[1] <= 6.5) else "world"
    try:
        d = live.get(region)
    except Exception:  # noqa: BLE001
        return [], None
    out = []
    for e in d.get("events", []):
        km = live._km((c[0], c[1]), (e["lon"], e["lat"]))
        if km <= radius_km:
            out.append({k: e.get(k) for k in ("id", "type", "title", "place", "time", "magnitude", "severity", "source", "source_url", "radius_km", "detail")}
                       | {"distance_km": round(km, 1), "inside_radius": km <= (e.get("radius_km") or 10)})
    return sorted(out, key=lambda x: x["distance_km"]), d.get("updated_at")


def _weather(c):
    try:
        w = live.weather("indonesia" if (86 <= c[0] <= 150 and -18 <= c[1] <= 14) else "world")
    except Exception:  # noqa: BLE001
        return None
    G = w.get("grid")
    if not G:
        return None
    i = min(G["nx"] - 1, max(0, round((c[0] - G["lon0"]) / G["dlon"])))
    j = min(G["ny"] - 1, max(0, round((c[1] - G["lat0"]) / G["dlat"])))
    k = j * G["nx"] + i
    u, v = G["u"][k], G["v"][k]
    frm = (math.degrees(math.atan2(-u, -v)) + 360) % 360
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return {"wind_ms": round(math.hypot(u, v), 1), "wind_from": dirs[round(frm / 22.5) % 16], "rain_mmh": G["p"][k], "cloud_pct": G["c"][k],
            "valid_time": w.get("valid_time"), "source": w.get("source")}


def _ee(geom):
    import ee
    from . import datasets as D
    g = geo.to_ee(geom)
    ha = geo.area_ha(geom)
    sc = max(geo.scale_for(ha), 30)
    today = date.today()
    out = {}
    px = ee.Image.pixelArea().divide(1e4)
    firms = ee.ImageCollection(D.FIRMS).select("T21")
    gb = g.buffer(10000)
    fire = ee.Dictionary({
        "d3": firms.filterDate((today - timedelta(days=3)).isoformat(), (today + timedelta(days=1)).isoformat()).count().reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e9, bestEffort=True).get("T21"),
        "d7": firms.filterDate((today - timedelta(days=7)).isoformat(), (today + timedelta(days=1)).isoformat()).count().reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e9, bestEffort=True).get("T21"),
        "near7": firms.filterDate((today - timedelta(days=7)).isoformat(), (today + timedelta(days=1)).isoformat()).count().reduceRegion(ee.Reducer.sum(), gb, 1000, maxPixels=1e9, bestEffort=True).get("T21"),
    })
    ch = ee.ImageCollection(D.CHIRPS)
    last = ee.Date(ch.filterDate((today - timedelta(days=120)).isoformat(), today.isoformat()).aggregate_max("system:time_start"))

    def pct(days):
        s = last.advance(-days, "day")
        now = ch.filterDate(s, last.advance(1, "day")).sum()
        d0, d1 = s.getRelative("day", "year").add(1), last.getRelative("day", "year").add(1)
        norm = ch.filterDate("2001-01-01", "2021-01-01").filter(ee.Filter.calendarRange(d0, d1, "day_of_year")).sum().divide(20)
        return ee.Dictionary({"mm": now.reduceRegion(ee.Reducer.mean(), g, 5000, bestEffort=True).get("precipitation"),
                              "norm": norm.reduceRegion(ee.Reducer.mean(), g, 5000, bestEffort=True).get("precipitation")})
    rain = ee.Dictionary({"r30": pct(30), "r90": pct(90), "last": last.format("YYYY-MM-dd")})
    # flood: Sentinel-1 water (VV < -16 dB) in the last 12 days, outside permanent water
    s1 = ee.ImageCollection(D.S1_GRD).filterBounds(g).filterDate((today - timedelta(days=12)).isoformat(), (today + timedelta(days=1)).isoformat()) \
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV")).filter(ee.Filter.eq("instrumentMode", "IW")).select("VV")
    perm = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").unmask(0).gte(80)
    water = s1.median().lt(-16)
    flood = ee.Dictionary({
        "scenes": s1.size(),
        "water_ha": ee.Algorithms.If(s1.size().gt(0), px.updateMask(water).reduceRegion(ee.Reducer.sum(), g, max(sc, 20), maxPixels=1e10, bestEffort=True).get("area"), None),
        "unusual_ha": ee.Algorithms.If(s1.size().gt(0), px.updateMask(water.And(perm.Not())).reduceRegion(ee.Reducer.sum(), g, max(sc, 20), maxPixels=1e10, bestEffort=True).get("area"), None),
        "last": ee.Algorithms.If(s1.size().gt(0), ee.Date(s1.aggregate_max("system:time_start")).format("YYYY-MM-dd"), None),
    })
    # greenness anomaly (MODIS 16-day NDVI)
    mod = ee.ImageCollection("MODIS/061/MOD13Q1").select("NDVI")
    mlast = ee.Date(mod.filterDate((today - timedelta(days=60)).isoformat(), today.isoformat()).aggregate_max("system:time_start"))
    recent = mod.filterDate(mlast.advance(-32, "day"), mlast.advance(1, "day")).mean()
    d0, d1 = mlast.advance(-32, "day").getRelative("day", "year").add(1), mlast.getRelative("day", "year").add(1)
    base = mod.filterDate("2015-01-01", f"{today.year}-01-01").filter(ee.Filter.calendarRange(d0, d1, "day_of_year")).mean()
    gm = geo.green_mask(g)
    green = ee.Dictionary({"now": recent.updateMask(gm).reduceRegion(ee.Reducer.mean(), g, 250, bestEffort=True).get("NDVI"),
                           "base": base.updateMask(gm).reduceRegion(ee.Reducer.mean(), g, 250, bestEffort=True).get("NDVI"),
                           "date": mlast.format("YYYY-MM-dd")})
    parts = {"fire": fire, "rain": rain, "flood": flood, "green": green}
    for k, v in parts.items():
        try:
            out[k] = v.getInfo()
        except Exception as e:  # noqa: BLE001
            out[k] = {"error": str(e)[:200]}
    # RADD (may be unavailable for some regions)
    try:
        col = ee.ImageCollection(live.RADD).filterMetadata("layer", "contains", "alert").filterBounds(g)
        img = col.sort("system:time_end", False).mosaic()
        al = img.select("Alert").gte(2)
        dt = img.select("Date")
        out["forest"] = ee.Dictionary({
            "d30": px.updateMask(al.And(dt.gte(live._yydoy(today - timedelta(days=30))))).reduceRegion(ee.Reducer.sum(), g, 30, maxPixels=1e10, bestEffort=True).get("area"),
            "d90": px.updateMask(al.And(dt.gte(live._yydoy(today - timedelta(days=90))))).reduceRegion(ee.Reducer.sum(), g, 30, maxPixels=1e10, bestEffort=True).get("area"),
            "n_images": col.size()}).getInfo()
    except Exception as e:  # noqa: BLE001
        out["forest"] = {"error": str(e)[:200]}
    return out


def build(geom: dict, raw: dict | None = None, nearby=None, weather=None, live_at=None) -> dict:
    ha = geo.area_ha(geom)
    r = raw or {}
    sig = []
    # nearby events
    nb = nearby or []
    inside = [e for e in nb if e["inside_radius"]]
    sig.append({"key": "nearby", "label": "Disasters nearby", "hazard": inside[0]["type"] if inside else (nb[0]["type"] if nb else None),
                "level": "warning" if inside else "watch" if nb else "ok",
                "value": len(nb), "unit": "events within 150 km",
                "detail": (f"Inside the impact radius of {inside[0]['title']} ({inside[0]['distance_km']} km)." if inside
                           else f"Closest: {nb[0]['title']}, {nb[0]['distance_km']} km away." if nb else "No active events within 150 km."),
                "source": "BMKG · USGS · GDACS · NASA EONET · FIRMS · RADD · CHIRPS", "events": nb[:12]})
    # weather
    if weather:
        w = weather
        lv = "warning" if w["wind_ms"] >= 17 or w["rain_mmh"] >= 10 else "watch" if w["wind_ms"] >= 10 or w["rain_mmh"] >= 4 else "ok"
        sig.append({"key": "weather", "label": "Wind and rain now", "hazard": "storm", "level": lv, "value": w["wind_ms"], "unit": "m/s wind",
                    "detail": f"Wind from {w['wind_from']} at {w['wind_ms']} m/s · rain {w['rain_mmh']} mm/h · cloud {w['cloud_pct']}%.",
                    "source": w.get("source") or "NOAA GFS", "extra": w})
    f = r.get("fire") or {}
    if "error" not in f:
        d3, d7, n7 = (f.get(k) or 0 for k in ("d3", "d7", "near7"))
        sig.append({"key": "fire", "label": "Active fire", "hazard": "fire", "level": "warning" if d3 >= 1 else "watch" if d7 >= 1 or n7 >= 5 else "ok",
                    "value": int(d7), "unit": "hotspot pixel-days, 7 days",
                    "detail": f"{int(d3)} in the last 3 days inside the area · {int(n7)} within 10 km in 7 days.", "source": "NASA FIRMS (MODIS/VIIRS), 1 km"})
    rn = r.get("rain") or {}
    if "error" not in rn and rn.get("r30"):
        def p(x):
            return 100 * x["mm"] / x["norm"] if x.get("mm") is not None and x.get("norm") else None
        p30, p90 = p(rn["r30"]), p(rn["r90"])
        lv = "warning" if (p90 is not None and p90 < 50) or (p30 is not None and p30 > 250) else "watch" if (p90 is not None and p90 < 75) or (p30 is not None and p30 > 175) else "ok"
        sig.append({"key": "rain", "label": "Rainfall vs normal", "hazard": "drought" if (p90 or 100) < 100 else "flood", "level": lv,
                    "value": round(p90) if p90 is not None else None, "unit": "% of normal, 90 days",
                    "detail": f"Last 30 days: {round(p30) if p30 is not None else '—'}% of normal ({round(rn['r30']['mm'] or 0)} mm). Last 90 days: {round(p90) if p90 is not None else '—'}%. Data to {rn.get('last')}.",
                    "source": "CHIRPS daily vs 2001–2020"})
    fl = r.get("flood") or {}
    if "error" not in fl:
        un = fl.get("unusual_ha")
        frac = 100 * un / ha if un is not None and ha else None
        sig.append({"key": "flood", "label": "Flooding / standing water", "hazard": "flood",
                    "level": "unknown" if not fl.get("scenes") else _lvl(frac, 10, 3), "value": round(un) if un is not None else None, "unit": "ha unusual water",
                    "detail": (f"{fl['scenes']} radar scenes to {fl.get('last')}: {round(fl.get('water_ha') or 0)} ha open water, of which {round(un or 0)} ha ({frac:.1f}%) is outside permanent water."
                               if fl.get("scenes") else "No Sentinel-1 scene in the last 12 days."),
                    "source": "Sentinel-1 VV < −16 dB · JRC permanent water"})
    gr = r.get("green") or {}
    if "error" not in gr and gr.get("now") is not None and gr.get("base"):
        an = (gr["now"] - gr["base"]) / gr["base"] * 100
        sig.append({"key": "green", "label": "Vegetation greenness", "hazard": "drought", "level": _lvl(an, -20, -10, low_is_bad=True),
                    "value": round(an, 1), "unit": "% vs normal",
                    "detail": f"NDVI {gr['now'] * 1e-4:.2f} now vs {gr['base'] * 1e-4:.2f} usual for these weeks (to {gr.get('date')}). A drop can mean drought stress, dieback, insects, ash or cloud.",
                    "source": "MODIS MOD13Q1, 250 m, 2015–2024 baseline"})
    fo = r.get("forest") or {}
    if "error" not in fo and fo.get("n_images"):
        d30, d90 = fo.get("d30") or 0, fo.get("d90") or 0
        sig.append({"key": "forest", "label": "Forest disturbance alerts", "hazard": "disturbance", "level": "warning" if d30 >= 5 else "watch" if d90 >= 1 else "ok",
                    "value": round(d30, 1), "unit": "ha, 30 days",
                    "detail": f"{d30:.1f} ha in 30 days · {d90:.1f} ha in 90 days. Radar sees the canopy loss, not its cause: windthrow, insects or pathogens, logging or fire.",
                    "source": "RADD, Sentinel-1 (Wageningen University)"})
    elif "error" in fo or not fo.get("n_images"):
        sig.append({"key": "forest", "label": "Forest disturbance alerts", "hazard": "disturbance", "level": "unknown", "value": None, "unit": "",
                    "detail": "RADD alerts are not available for this area (they cover primary humid tropical forest).", "source": "RADD"})
    order = {"warning": 0, "watch": 1, "unknown": 2, "ok": 3}
    overall = min((s["level"] for s in sig if s["level"] != "unknown"), key=lambda l: order[l], default="unknown")
    return {"overall": overall, "signals": sig, "area_ha": round(ha, 1), "checked_at": live._iso(live._now()), "live_updated_at": live_at}


def get(geom: dict, refresh: bool = False) -> dict:
    key = str(geo.centroid(geom)) + str(round(geo.area_ha(geom)))
    hit = _cache.get(key)
    if hit and not refresh and time.time() - hit[0] < 1800:
        return hit[1] | {"cached": True}
    c = geo.centroid(geom)
    nb, live_at = _nearby(c)
    w = _weather(c)
    if config.SIMULATE_EE:
        from . import sim
        raw = sim.status_raw(geom)
    else:
        from . import ee_client
        ee_client.require()
        raw = _ee(geom)
    out = build(geom, raw, nb, w, live_at)
    _cache[key] = (time.time(), out)
    return out
