"""What changed inside the project area: a before / after comparison that maps the affected parts.

Each pixel is compared between two windows (Sentinel-2 optical, Sentinel-1 radar, Dynamic World labels,
RADD radar alerts) and given one change class, in this priority order:

  1 Burned             dNBR > 0.27 and post-fire NBR < 0.1 on land that was green before, within 2 km of a
                       NASA FIRMS hotspot and not turned to water (rules out harvested or flooded paddies) (Key & Benson 2006)
  2 Flooded            new water: MNDWI > 0.1 after but not before, or Sentinel-1 VV < -17 dB
                       after and > -14.5 dB before, outside permanent water (JRC occurrence < 50%)
  3 Canopy loss        trees before (Dynamic World) and a RADD alert dated in the after window,
                       or trees -> not trees with dNDVI < -0.2, or dNDVI < -0.3
  4 Vegetation stress  green before and dNDVI < -0.12 (still green: drought, ash, defoliation, pests)
  5 Recovering         dNDVI > +0.12 and NDVI after > 0.4 (regrowth; not counted as affected)

Classes 1-4 are "affected". Carbon in the affected parts = GEDI L4B gridded AGBD under each pixel x area
x 0.47 x 44/12: the stock that was exposed, not a measured loss.

Windows: if a live disaster overlaps the area, before = 120 days up to the event and after = event to
+90 days (or today). Otherwise after = the last 75 days and before = the same calendar window a year
earlier, so the season is the same in both.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import ee

from . import datasets as D, geo
from .analysis import s1, s2

from .constants import CO2E_PER_T_BIOMASS as CO2_FACTOR  # noqa: E402  (shared constants)
Z90 = 1.645
CLASSES = [  # code, key, label, colour, affected
    (1, "burned", "Burned", "#ff4d5e", True),
    (2, "flooded", "Flooded", "#3b8cff", True),
    (3, "canopy_loss", "Canopy loss", "#ff8a1f", True),
    (4, "stressed", "Vegetation stress", "#f2cf3d", True),
    (5, "recovering", "Recovering", "#3ee0a1", False),
]
BY_CODE = {c[0]: c for c in CLASSES}
T = {"dnbr": 0.27, "nbr_post": 0.1, "mndwi": 0.1, "vv_after": -17.0, "vv_before": -14.5, "jrc_perm": 50,
     "ndvi_loss": -0.2, "ndvi_loss_any": -0.3, "ndvi_stress": -0.12, "ndvi_gain": 0.12, "ndvi_gain_min": 0.4}
DW_GREEN = [1, 2, 3, 4, 5]          # trees, grass, flooded vegetation, crops, shrub & scrub
RADD = "projects/radar-wur/raddalert/v1"
JRC = "JRC/GSW1_4/GlobalSurfaceWater"
DW = "GOOGLE/DYNAMICWORLD/V1"
BANDS6 = ["B2", "B3", "B4", "B8", "B11", "B12"]


def _iso(d: date) -> str:
    return d.isoformat()


MIN_AFTER_DAYS = 30     # shortest 'after' window that reliably holds clear Sentinel-1/2 passes


def windows(event: dict | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    if event and event.get("time"):
        try:
            ev = datetime.fromisoformat(str(event["time"]).replace("Z", "+00:00")).date()
        except ValueError:
            ev = None
        if ev and ev <= today:
            after_start, after_end, note = ev, min(ev + timedelta(days=90), today), None
            if (after_end - ev).days < MIN_AFTER_DAYS:
                # Too recent for satellites to have passed (Sentinel-2 revisits every ~5 days, Sentinel-1 every 6-12, and
                # clouds hide many passes), or an ongoing alert with no start date (a volcano's MAGMA level is dated when it
                # is read). An 'after' window of a day or two holds no images, so every pixel compared as 'no change'.
                # Compare the last MIN_AFTER_DAYS days with the four months before them instead, and say so.
                after_start, after_end = min(ev, today - timedelta(days=MIN_AFTER_DAYS)), today
                age = (today - ev).days
                ago = "less than a day" if age < 1 else f"only {age} day{'' if age == 1 else 's'}"
                note = (f"The event is {ago} old (or an ongoing alert with no start date), too recent "
                        f"for clear satellite passes. Comparing the last {MIN_AFTER_DAYS} days with the 4 months before; "
                        "run it again in 1-2 weeks to see the event itself.")
            return {"basis": "event", "event": {k: event.get(k) for k in ("id", "title", "type", "time", "place", "source",
                                                                           "lon", "lat", "severity", "magnitude")},
                    "note": note,
                    "before": {"start": _iso(after_start - timedelta(days=120)), "end": _iso(after_start)},          # end dates are exclusive
                    "after": {"start": _iso(after_start), "end": _iso(after_end + timedelta(days=1))}}
    a0 = today - timedelta(days=75)
    return {"basis": "season", "event": None,
            "before": {"start": _iso(a0 - timedelta(days=365)), "end": _iso(today - timedelta(days=365) + timedelta(days=1))},
            "after": {"start": _iso(a0), "end": _iso(today + timedelta(days=1))}}


def overlapping_event(geom: dict) -> dict | None:
    """The most severe live disaster whose impact zone overlaps the area (from the cached live feed; no fetch)."""
    try:
        from . import live
        data = (live._cache.get("indonesia") or (None, None))[1] or live.cached_or_none("indonesia")
    except Exception:  # noqa: BLE001
        data = None
    if not data:
        return None
    c = geo.centroid(geom)
    ring = geo.rings(geom)[0]
    r_km = max(live._km(c, p) for p in ring) if ring else 0
    hits = [e for e in data.get("events", []) if live._km(c, (e["lon"], e["lat"])) <= e["radius_km"] + r_km]
    return max(hits, key=lambda e: (e["severity"], e["time"]), default=None)


def _median(col: ee.ImageCollection, bands: list[str]) -> ee.Image:
    empty = ee.Image.constant([0] * len(bands)).rename(bands).updateMask(ee.Image.constant(0))
    return ee.Image(ee.Algorithms.If(col.size().gt(0), col.median(), empty))


def _idx(m: ee.Image) -> ee.Image:
    return ee.Image.cat([m.normalizedDifference(["B8", "B4"]).rename("ndvi"),
                         m.normalizedDifference(["B8", "B12"]).rename("nbr"),
                         m.normalizedDifference(["B3", "B11"]).rename("mndwi")])


def _dw_label(g, start, end) -> ee.Image:
    col = ee.ImageCollection(DW).filterBounds(g).filterDate(start, end).select("label")
    return ee.Image(ee.Algorithms.If(col.size().gt(0), col.mode(), ee.Image.constant(-1).rename("label").updateMask(0)))


def _yydoy(d: date) -> int:
    return (d.year - 2000) * 1000 + d.timetuple().tm_yday


def fire_near(box: ee.Geometry, start: str, end: str, km: int = 2) -> ee.Image:
    """1 where a NASA FIRMS hotspot was seen within `km` km between start and end, else 0 (1 km grid)."""
    col = ee.ImageCollection(D.FIRMS).filterBounds(box).filterDate(start, end).select("T21")
    hot = col.max().gt(0).unmask(0).reproject(ee.Projection("EPSG:4326").atScale(1000))
    if km > 0:
        hot = hot.focalMax(km, "circle", "pixels")
    return ee.Image(ee.Algorithms.If(col.size().gt(0), hot, ee.Image.constant(0))).unmask(0)


def classify(g: ee.Geometry, w: dict) -> tuple[ee.Image, dict]:
    b, a = w["before"], w["after"]
    box = g.bounds().buffer(200)
    sb, sa = s2(box, b["start"], b["end"]), s2(box, a["start"], a["end"])
    ib, ia = _idx(_median(sb, BANDS6)), _idx(_median(sa, BANDS6))
    d_ndvi = ia.select("ndvi").subtract(ib.select("ndvi")).rename("d_ndvi")
    dnbr = ib.select("nbr").subtract(ia.select("nbr")).rename("dnbr")
    rb, ra = s1(box, b["start"], b["end"]), s1(box, a["start"], a["end"])
    vvb = ee.Image(ee.Algorithms.If(rb.size().gt(0), rb.select("VV").median(), ee.Image.constant(0).rename("VV").updateMask(0)))
    vva = ee.Image(ee.Algorithms.If(ra.size().gt(0), ra.select("VV").median(), ee.Image.constant(0).rename("VV").updateMask(0)))
    perm = ee.Image(JRC).select("occurrence").unmask(0).gte(T["jrc_perm"])
    lb, la = _dw_label(box, b["start"], b["end"]), _dw_label(box, a["start"], a["end"])
    wc_green = geo.green_mask(g).unmask(0)
    green_b = lb.remap(DW_GREEN, [1] * len(DW_GREEN), 0).unmask(0).Or(wc_green).And(perm.Not())
    trees_b, trees_a = lb.eq(1).unmask(0), la.eq(1).unmask(0)

    try:
        a0, a1 = date.fromisoformat(a["start"]), date.fromisoformat(a["end"])
        radd = (ee.ImageCollection(RADD).filterMetadata("layer", "contains", "alert").filterBounds(box)
                .sort("system:time_end", False).mosaic())
        radd_hit = (radd.select("Alert").gte(2).And(radd.select("Date").gte(_yydoy(a0)))
                    .And(radd.select("Date").lte(_yydoy(a1))).unmask(0))
    except Exception:  # noqa: BLE001
        radd_hit = ee.Image.constant(0)

    new_water_opt = ia.select("mndwi").gt(T["mndwi"]).And(ib.select("mndwi").lte(T["mndwi"])).unmask(0)
    # A burn needs fire evidence. A harvested or newly flooded rice paddy also loses NBR (green -> bare soil or water) and
    # passed the dNBR rule on its own, so whole rice belts showed up as 'burned'. Keep a burn only within 2 km of a
    # NASA FIRMS hotspot seen from two weeks before the 'after' window to its end, and never where the land turned to water.
    burned = (dnbr.gt(T["dnbr"]).And(ia.select("nbr").lt(T["nbr_post"])).And(green_b)
              .And(fire_near(box, (date.fromisoformat(a["start"]) - timedelta(days=15)).isoformat(), a["end"]))
              .And(new_water_opt.Not()).unmask(0))
    new_water_sar = vva.lt(T["vv_after"]).And(vvb.gt(T["vv_before"])).unmask(0)
    flooded = new_water_opt.Or(new_water_sar).And(perm.Not())
    loss = trees_b.And(radd_hit.Or(trees_a.Not().And(d_ndvi.lt(T["ndvi_loss"])).unmask(0))).Or(
        green_b.And(d_ndvi.lt(T["ndvi_loss_any"]).unmask(0)))
    stress = green_b.And(d_ndvi.lt(T["ndvi_stress"]).unmask(0))
    gain = d_ndvi.gt(T["ndvi_gain"]).And(ia.select("ndvi").gt(T["ndvi_gain_min"])).unmask(0)

    cls = (ee.Image(0).where(gain, 5).where(stress, 4).where(loss, 3).where(flooded, 2).where(burned, 1)
           .rename("cls").clip(g).toByte())
    extra = {"d_ndvi": d_ndvi, "dnbr": dnbr, "green_b": green_b,
             "rgb_before": _median(sb, BANDS6).clip(box), "rgb_after": _median(sa, BANDS6).clip(box),
             "n": {"s2_before": sb.size(), "s2_after": sa.size(), "s1_before": rb.size(), "s1_after": ra.size()}}
    return cls, extra


def _agbd() -> tuple[ee.Image, ee.Image]:
    l4b = ee.Image(D.GEDI_L4B)
    return l4b.select("MU").unmask(0), l4b.select("SE").unmask(0)


def run(geom: dict, event: dict | None = None, before: dict | None = None, after: dict | None = None,
        auto_event: bool = True, tiles: bool = True) -> dict:
    geom = geo.validate(geom)
    ha = geo.area_ha(geom)
    if event is None and auto_event and not (before and after):
        event = overlapping_event(geom)
    w = windows(event)
    if before and after:
        w = {"basis": "custom", "event": None, "before": before, "after": after}
    g = geo.to_ee(geom)
    cls, x = classify(g, w)
    scale = max(10, geo.scale_for(ha))
    mu, se = _agbd()
    px_ha = ee.Image.pixelArea().divide(1e4)
    stack = ee.Image.cat([px_ha.rename("ha"), px_ha.multiply(mu).multiply(CO2_FACTOR).rename("co2"),
                          px_ha.multiply(se).multiply(CO2_FACTOR).rename("co2se"), cls])
    grouped = stack.reduceRegion(ee.Reducer.sum().repeat(3).group(3, "cls"), g, scale, maxPixels=1e12, bestEffort=True, tileScale=8)
    green_ha = px_ha.rename("ha").updateMask(x["green_b"]).reduceRegion(ee.Reducer.sum(), g, max(scale, 20), maxPixels=1e12, bestEffort=True, tileScale=8)
    means = ee.Image.cat([x["d_ndvi"], x["dnbr"]]).updateMask(x["green_b"]).reduceRegion(
        ee.Reducer.mean(), g, max(scale, 20), maxPixels=1e12, bestEffort=True, tileScale=8)

    vscale = int(max(20, min(250, math.sqrt(ha * 1e4) / 400)))
    changed = cls.updateMask(cls.gte(1).And(cls.lte(5)))
    vec = changed.reduceToVectors(geometry=g, scale=vscale, geometryType="polygon", eightConnected=True, labelProperty="cls",
                                  maxPixels=1e10, bestEffort=True, tileScale=8)
    vstack = ee.Image.cat([px_ha.rename("ha"), px_ha.multiply(mu).multiply(CO2_FACTOR).rename("co2")])
    vec = vstack.reduceRegions(vec, ee.Reducer.sum(), vscale, tileScale=8)
    min_ha = max(0.3, ha * 0.0005)
    vec = (vec.filter(ee.Filter.gte("ha", min_ha)).sort("co2", False).limit(160)
           .map(lambda f: f.setGeometry(f.geometry().simplify(vscale))))
    payload = ee.Dictionary({"grouped": grouped.get("groups"), "green_ha": green_ha.get("ha", 0),
                             "d_ndvi": means.get("d_ndvi"), "dnbr": means.get("dnbr"), "n": x["n"]})

    def info():
        return payload.getInfo()

    def vectors():
        return vec.getInfo().get("features", [])

    def tile(img, vis):
        try:
            return img.getMapId(vis)["tile_fetcher"].url_format
        except Exception:  # noqa: BLE001
            return None

    rgb = {"bands": ["B4", "B3", "B2"], "min": 0, "max": 2500, "gamma": 1.3}
    pal = ["#000000"] + [c[3] for c in CLASSES]
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_info, f_vec = pool.submit(info), pool.submit(vectors)
        f_t = [pool.submit(tile, *a) for a in ((changed.selfMask(), {"min": 0, "max": 5, "palette": pal}),
                                                  (x["rgb_before"], rgb), (x["rgb_after"], rgb))] if tiles else []
        r, feats = f_info.result(), f_vec.result()
        turls = [f.result() for f in f_t] if tiles else [None, None, None]
    return assemble(r, feats, w, ha, vscale, {"change": turls[0], "before": turls[1], "after": turls[2]}, simulated=False)


def assemble(r: dict, feats: list, w: dict, ha: float, vscale: int, tiles: dict, simulated: bool) -> dict:
    by = {int(gr["cls"]): gr["sum"] for gr in (r.get("grouped") or [])}
    green = float(r.get("green_ha") or 0) or None
    classes = []
    for code, key, label, color, affected in CLASSES:
        s = by.get(code, [0, 0, 0])
        classes.append({"code": code, "key": key, "label": label, "color": color, "affected": affected,
                        "area_ha": round(s[0], 2), "pct": round(100 * s[0] / ha, 2) if ha else 0,
                        "co2e_t": round(s[1], 1), "co2e_ci90_t": round(Z90 * s[2], 1)})
    aff = [c for c in classes if c["affected"]]
    a_ha = sum(c["area_ha"] for c in aff)
    a_co2 = sum(c["co2e_t"] for c in aff)
    stable = by.get(0, [0, 0, 0])
    patches = []
    for i, f in enumerate(feats):
        p = f.get("properties", {})
        code = int(p.get("cls") or p.get("label") or 0)
        if code not in BY_CODE:
            continue
        c = BY_CODE[code]
        ring = f["geometry"]["coordinates"][0] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"][0][0]
        cx = sum(q[0] for q in ring) / len(ring)
        cy = sum(q[1] for q in ring) / len(ring)
        patches.append({"id": f"chg-{i}", "code": code, "key": c[1], "label": c[2], "color": c[3], "affected": c[4],
                        "area_ha": round(float(p.get("ha") or 0), 2), "co2e_t": round(float(p.get("co2") or 0), 1),
                        "centroid": [round(cx, 5), round(cy, 5)], "geometry": f["geometry"]})
    zone = _event_zone(w, patches, a_ha)
    top = max(aff, key=lambda c: c["area_ha"], default=None)
    if a_ha <= 0:
        headline = "No affected land detected between the two windows"
    else:
        headline = f"{a_ha:,.1f} ha affected ({100 * a_ha / ha:.1f}% of the area), mostly {top['label'].lower()}"
    return {
        "simulated": simulated, "windows": w, "headline": headline,
        "affected": {"area_ha": round(a_ha, 2), "pct_of_area": round(100 * a_ha / ha, 2) if ha else 0,
                     "pct_of_green": round(100 * a_ha / green, 2) if green else None,
                     "co2e_t": round(a_co2, 1), "co2e_ci90_t": round(Z90 * math.sqrt(sum((c["co2e_ci90_t"] / Z90) ** 2 for c in aff)), 1)},
        "stable_ha": round(stable[0], 2), "green_before_ha": round(green, 2) if green else None,
        "classes": classes, "patches": patches, "n_patches": len(patches), "event_zone": zone,
        "indices": {"d_ndvi_mean": _r(r.get("d_ndvi"), 3), "dnbr_mean": _r(r.get("dnbr"), 3)},
        "scenes": r.get("n") or {}, "tiles": tiles, "thresholds": T, "vector_scale_m": vscale,
        "method": ("Pixel-wise before/after comparison: Sentinel-2 dNDVI, dNBR and MNDWI (Cloud Score+ masked medians), "
                   "Sentinel-1 VV new-water test, Dynamic World label transitions and RADD radar alerts. Carbon in "
                   "affected parts = GEDI L4B AGBD x area x 0.47 x 44/12 (stock exposed, not measured loss)."),
        "sources": ["Sentinel-2 SR (COPERNICUS/S2_SR_HARMONIZED)", "Sentinel-1 GRD", "Dynamic World V1 (Brown et al. 2022)",
                    "RADD alerts (Reiche et al. 2021)", "JRC Global Surface Water", "GEDI L4B (Dubayah et al.)",
                    "ESA WorldCover 2021 v200 (Zanaga et al. 2022)"],
    }


def _event_zone(w: dict, patches: list, total_ha: float) -> dict | None:
    """For a volcano, which outlined changes lie inside its exclusion zone (where lava or pyroclastic flows act) and
    which lie elsewhere (season, farming, clearing: not the volcano). Ash outside the zone coats leaves but rarely kills."""
    ev = w.get("event") or {}
    if ev.get("type") != "volcano" or ev.get("lon") is None or ev.get("lat") is None:
        return None
    from .footprint import VOLCANO_KM
    mag = str(ev.get("magnitude") or "")
    lv = next((k for k in ("IV", "III", "II") if f"Level {k}" in mag or f"level {k}" in mag), None)
    lv = lv or {3: "IV", 2: "III"}.get(int(ev.get("severity") or 1), "II")
    r_km = max(VOLCANO_KM.get(lv, 2.0), 2.0)
    lon0, lat0 = float(ev["lon"]), float(ev["lat"])

    def km(lon, lat):
        p1, p2 = math.radians(lat0), math.radians(lat)
        a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon - lon0) / 2) ** 2
        return 12742 * math.asin(math.sqrt(a))

    # Inside: the outlined affected patches whose centre lies in the zone. Outside: all other affected land, so the two
    # add up to the card's total (small changes are counted in the total but not outlined as patches).
    inside = 0.0
    for p in patches:
        if not p.get("affected"):
            continue
        p["in_volcano_zone"] = km(*p["centroid"]) <= r_km
        if p["in_volcano_zone"]:
            inside += p["area_ha"]
    inside = min(inside, total_ha)
    outside = max(0.0, total_ha - inside)
    return {"name": f"{r_km:g} km exclusion zone (alert Level {lv})", "radius_km": r_km, "level": lv,
            "inside_ha": round(inside, 2), "outside_ha": round(outside, 2)}


def _r(v, n):
    return round(v, n) if isinstance(v, (int, float)) else None
