"""Specialty pages behind Analyze → Fire carbon and Analyze → Palm trees. Everything stays on its own page.

Fire carbon (any day or date range, Indonesia)
  events   NASA FIRMS hotspots in the window grouped into fires (hotspots within ~3 km merge). For each fire:
           its size (area of the 1 km hotspot pixels), the forest inside it (Hansen, tree cover >= 30 %, still
           standing), trees lost (RADD radar alerts inside the fire up to 30 days after it), and the carbon
           stock of the forest that burned (GEDI L4B biomass x 0.47).
  analyze  one fire in depth: Sentinel-2 before/after, burn severity from dNBR (USGS classes), the forest in
           each class, tree carbon killed (assumed mortality per class), when that carbon reaches the air
           (fate curve of our fire study: 26 % at once, 36 % by year 1, 98 % by year 30), daily hotspots, and
           pictures for the report.

Palm trees (monitoring, Indonesia)
  layers   where oil palm grows now (Forest Data Partnership palm model, latest year; falls back to the 2019
           global oil palm map), split into palms already there in 2019 and new palms since, plus the
           forest that was cleared to plant them.
  national current plantation area, new since 2019, and per province (500 m grid).
  detect   a circle the user clicks: palm area now, new since 2019, industrial vs smallholder (2019 map).
  analyze  the carbon in those palms (GEDI biomass, canopy height), the palm study's time-averaged range,
           uptake of young palms, the carbon debt of forest cleared for them, and pictures for the report.
"""
from __future__ import annotations

import base64
import math
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import ee

from . import cache, config, ee_client
from . import datasets as D

IDN_BOX = [95.0, -11.0, 141.0, 6.1]
RADD = "projects/radar-wur/raddalert/v1"
ETH_CANOPY = "users/nlang/ETH_GlobalCanopyHeight_2020_10m_v1"
PROVINCES = [   # (asset, country field, province name field, province code field): first one that exists is used
    ("FAO/GAUL_SIMPLIFIED_500m/2025/level1", "GAUL0_NAME", "GAUL1_NAME", "GAUL1_CODE"),
    ("FAO/GAUL/2015/level1", "ADM0_NAME", "ADM1_NAME", "ADM1_CODE"),
]
C_FRAC = 0.47                       # carbon fraction of dry biomass (IPCC)
CO2 = 44 / 12
TREES_PER_HA = 450                  # stems >= 10 cm DBH in Indonesian lowland forest plots (typical 400-600)
PALM_TC_HA = {"satellite": 21.0, "field": 40.0}   # time-averaged stock over a rotation, t C/ha (palm study)
PALM_UPTAKE = 2.2                   # t C/ha/yr, peak uptake of young palms (palm study, years 3-10)
FATE = [(0, 0.26), (1, 0.36), (5, 0.62), (10, 0.82), (30, 0.98)]   # share of killed tree carbon in the air (fire study)
# carbon released by burning tropical forest, split by gas: emission factors CO2 1620, CO 104, CH4 6.5 g/kg dry matter
# (Andreae 2019) -> carbon in CO2 90 %, the rest as carbon monoxide, methane and smoke particles
SMOKE_CO2_SHARE = 0.90
GCB_SINKS = {"atmosphere": 5.2, "ocean": 2.9, "land": 3.3}   # GtC/yr, Global Carbon Budget 2023, 2013-2022


def carbon_fates(before: float, killed: float) -> dict:
    """Five places the carbon of the burned land ends up, and how the CO2 that reaches the air is shared out later."""
    now = killed * FATE[0][1]
    rows = [
        {"key": "co2", "name": "Into the air now as CO\u2082", "when": "during the fire", "tc": now * SMOKE_CO2_SHARE,
         "how": f"carbon killed \u00d7 {FATE[0][1]:.2f} burned in the fire \u00d7 {SMOKE_CO2_SHARE:.2f} as CO\u2082 (Andreae 2019)"},
        {"key": "smoke", "name": "Into the air now as CO, methane and smoke", "when": "during the fire, CO turns to CO\u2082 within months",
         "tc": now * (1 - SMOKE_CO2_SHARE), "how": f"carbon killed \u00d7 {FATE[0][1]:.2f} \u00d7 {1 - SMOKE_CO2_SHARE:.2f}"},
        {"key": "rot", "name": "Dead wood that rots", "when": "over 1 to 30 years", "tc": killed * (FATE[-1][1] - FATE[0][1]),
         "how": f"carbon killed \u00d7 ({FATE[-1][1]:.2f} \u2212 {FATE[0][1]:.2f}), fate curve of the fire study"},
        {"key": "char", "name": "Stays in the soil as char and old wood", "when": "decades to centuries", "tc": killed * (1 - FATE[-1][1]),
         "how": f"carbon killed \u00d7 {1 - FATE[-1][1]:.2f}, the part the fate curve never releases"},
        {"key": "alive", "name": "Still alive in plants that survived", "when": "stays, and the plants keep growing", "tc": max(0.0, before - killed),
         "how": "carbon before \u2212 carbon killed"},
    ]
    for r in rows:
        r["co2e"] = r["tc"] * CO2
        r["share"] = r["tc"] / before if before else 0
    air = killed * FATE[-1][1]
    tot = sum(GCB_SINKS.values())
    sinks = [{"key": k, "share": v / tot, "tc": air * v / tot, "co2e": air * v / tot * CO2} for k, v in GCB_SINKS.items()]
    return {"rows": rows, "air_tc": air, "air_co2e": air * CO2, "sinks": sinks}
SEVERITY = [   # USGS dNBR classes; mortality = assumed share of trees killed in each class
    {"code": 1, "name": "Low", "min": 0.10, "max": 0.27, "mortality": 0.10, "color": "#ffd166"},
    {"code": 2, "name": "Moderate-low", "min": 0.27, "max": 0.44, "mortality": 0.35, "color": "#ff9f43"},
    {"code": 3, "name": "Moderate-high", "min": 0.44, "max": 0.66, "mortality": 0.70, "color": "#ff4d3d"},
    {"code": 4, "name": "High", "min": 0.66, "max": None, "mortality": 0.95, "color": "#a3001b"},
]
PALM_SAND = ["#d9bc85", "#e07ab0"]   # palms already there in 2019 (sand), new palms since (pink)

_tiles = cache.TTLMemo(ttl_s=3 * 3600)      # Earth Engine tile URLs expire after a few hours
_recent = cache.TTLMemo(ttl_s=6 * 3600)
_locks: dict = {}
_locks_guard = threading.Lock()


def _lock(key) -> threading.Lock:
    """One computation per key at a time: a second request waits for the first instead of starting it again."""
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _hansen_id() -> str:
    return D.resolve("Hansen forest change") or D.HANSEN_CANDIDATES[0]


def hansen_last_year() -> int:
    try:
        return int(_hansen_id().split("global_forest_change_")[1][:4]) - 1
    except (IndexError, ValueError):
        return 2023


def _region():
    return ee.Geometry.Rectangle(IDN_BOX, None, False)


def _idn_mask():
    idn = ee.FeatureCollection("USDOS/LSIB_SIMPLE/2017").filter(ee.Filter.eq("country_na", "Indonesia"))
    return ee.Image(0).paint(idn, 1).focalMax(5000, "circle", "meters").selfMask()


def _yydoy(d: date) -> int:
    return (d.year - 2000) * 1000 + d.timetuple().tm_yday


def _utc(ms) -> date:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date()


def _forest(year: int):
    """Trees: Hansen tree cover >= 30 % in 2000 still standing at the start of `year`, or ESA WorldCover 2021 tree cover
    (the second map catches forest that regrew after 2000 and keeps the count from falling to zero where Hansen is thin)."""
    h = ee.Image(_hansen_id())
    ly = h.select("lossyear")
    hansen = h.select("treecover2000").gte(30).And(ly.eq(0).Or(ly.gte(year - 2000))).unmask(0)
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map").eq(10).unmask(0)
    return hansen.Or(wc).rename("forest")


def _agb():
    return ee.Image(D.GEDI_L4B).select("MU").unmask(0)          # Mg/ha, 1 km


def _radd(start: date, end: date):
    img = ee.ImageCollection(RADD).filterMetadata("layer", "contains", "alert").sort("system:time_end", False).mosaic()
    dt = img.select("Date")
    return img.select("Alert").gte(2).And(dt.gte(_yydoy(start))).And(dt.lte(_yydoy(end)))


def _firms(start: date, end: date):
    return ee.ImageCollection(D.FIRMS).filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat()).select("T21")


def _thumb(img, region, dims=640, crs=None) -> str | None:
    """PNG of an already-visualised image, as a data URL (used on the page and in the PDF report)."""
    import requests
    try:
        url = img.getThumbURL({"region": region, "dimensions": dims, "format": "png", **({"crs": crs} if crs else {})})
        r = requests.get(url, timeout=90)
        r.raise_for_status()
        return "data:image/png;base64," + base64.b64encode(r.content).decode()
    except Exception:  # noqa: BLE001
        return None


def _rgb(col, raw=None):
    """True-colour picture: the cloud-masked median, with any hole (cloud or smoke on every pass) filled from the
    least-cloudy raw scene, so the picture is never black."""
    img = col.median()
    if raw is not None:
        img = img.unmask(ee.ImageCollection(raw).sort("CLOUDY_PIXEL_PERCENTAGE", False).mosaic())
    return img.visualize(bands=["B4", "B3", "B2"], min=0, max=2600, gamma=1.25)


def check_range(start: str, end: str) -> tuple[date, date]:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    today = date.today()
    if e > today:
        e = today
    if s > e:
        raise ValueError("The start date must be on or before the end date")
    if s < date(2015, 1, 1):
        raise ValueError("Dates from 2015 onwards")
    if (e - s).days > 366:
        raise ValueError("Pick one year at most")
    return s, e


# ====================================================================== fire: events in a window
# Split into four small requests the page makes at the same time, so the fires appear on the map first:
#   events  where the fires are, size, dates           (one Earth Engine call, 1 km grid)
#   stats   forest, trees lost, carbon of each fire     (one call, 250 m grid)
#   series  hotspots per day or week                    (one call)
#   layer   hotspot map tiles                           (one call)
# Results are kept on disk: a window that ended more than 10 days ago for good, a recent one for 3 hours.
# The common windows (last 7 / 30 / 90 days, this year) are refreshed in the background, so they open at once.

def _fresh(kind: str, params: dict, hours: float):
    hit = cache.get(kind, params)
    if hit and time.time() - hit.get("_t", 0) < hours * 3600:
        return hit
    return None


def _window_cached(kind: str, s: date, e: date, fn, force: bool = False) -> dict:
    params = {"s": s.isoformat(), "e": e.isoformat(), "v": 4}
    hours = 24 * 3650 if e < date.today() - timedelta(days=10) else 3
    if not force and (hit := _fresh(kind, params, hours)):
        return hit
    with _lock((kind, s, e)):
        if not force and (hit := _fresh(kind, params, hours)):
            return hit
        ee_client.require()
        out = fn()
        out["_t"] = time.time()
        return cache.put(kind, params, out)


def _clusters(s: date, e: date) -> dict:
    region, mask = _region(), _idn_mask()
    col = _firms(s, e)
    cnt = col.count().rename("n").updateMask(mask)
    fp = cnt.gt(0)
    days = (e - s).days + 1          # merge distance: 3 km for a short window, 1 km for a season (otherwise a whole province joins up)
    blob = fp.focalMax(3 if days <= 14 else 2 if days <= 45 else 1, "circle", "pixels").selfMask()
    vec = blob.reduceToVectors(geometry=region, scale=1000, geometryType="polygon", eightConnected=True,
                               labelProperty="b", maxPixels=1e10, bestEffort=True, tileScale=4)
    ha = ee.Image.pixelArea().divide(1e4)
    vec = cnt.unmask(0).addBands(ha.updateMask(fp).unmask(0).rename("fp_ha")).reduceRegions(vec, ee.Reducer.sum(), 1000)
    vec = vec.filter(ee.Filter.gte("n", 3)).sort("n", False).limit(60)
    t0 = ee.Date(s.isoformat())
    day = col.map(lambda im: ee.Image.constant(ee.Date(im.get("system:time_start")).difference(t0, "day"))
                  .toFloat().updateMask(im.mask()))
    days = day.min().rename("d0").addBands(day.max().rename("d1"))
    vec = days.reduceRegions(vec, ee.Reducer.min().combine(ee.Reducer.max(), "", True), 1000)
    vec = vec.map(lambda f: ee.Feature(f.geometry().simplify(400)).copyProperties(f).set("c", f.geometry().centroid(100).coordinates()))
    info = vec.getInfo()
    from .live import _placename
    fires = []
    for f in info.get("features", []):
        p = f["properties"]
        lon, lat = p["c"]
        d0 = s + timedelta(days=int(p.get("d0_min") or 0))
        d1 = s + timedelta(days=int(p.get("d1_max") or 0))
        ring = f.get("geometry")
        xs = [c[0] for poly in _polys(ring) for c in poly[0]] or [lon]
        ys = [c[1] for poly in _polys(ring) for c in poly[0]] or [lat]
        fires.append({"id": f"fire-{lat:.3f}-{lon:.3f}-{s}", "lon": lon, "lat": lat, "place": _placename(lon, lat),
                      "hotspots": int(p.get("n") or 0), "first": min(d0, e).isoformat(), "last": min(d1, e).isoformat(),
                      "days": (min(d1, e) - min(d0, e)).days + 1, "size_ha": float(p.get("fp_ha") or 0),
                      "bbox": [min(xs), min(ys), max(xs), max(ys)], "geometry": ring})
    fires.sort(key=lambda x: -x["hotspots"])
    return {"start": s.isoformat(), "end": e.isoformat(), "fires": fires,
            "totals": {"fires": len(fires), "hotspots": sum(f["hotspots"] for f in fires), "size_ha": sum(f["size_ha"] for f in fires)},
            "trees_per_ha": TREES_PER_HA,
            "sources": ["NASA FIRMS active fires (MODIS, 1 km)", "RADD forest alerts (Sentinel-1, Wageningen University)",
                        f"Hansen Global Forest Change ({_hansen_id().split('/')[-1]})", "GEDI L4B gridded biomass (NASA)"]}


def fire_events(start: str, end: str, force: bool = False) -> dict:
    s, e = check_range(start, end)
    if config.SIMULATE_EE:
        d = _sim_fire_events(s, e)
        return {k: v for k, v in d.items() if k not in ("series", "layer")}
    return _window_cached("sp-fire-ev", s, e, lambda: _clusters(s, e), force)


def _stats(s: date, e: date, fires: list[dict]) -> dict:
    if not fires:
        return {"by_id": {}, "totals": _stat_totals({})}
    fc = ee.FeatureCollection([ee.Feature(ee.Geometry(f["geometry"]) if f.get("geometry") else ee.Geometry.Point([f["lon"], f["lat"]]).buffer(1500),
                                          {"i": f["id"]}) for f in fires])
    fp = _firms(s, e).count().gt(0)
    ha = ee.Image.pixelArea().divide(1e4)
    forest = _forest(s.year)
    burnt_forest = ha.updateMask(fp.And(forest)).unmask(0)
    stats = ee.Image.cat([
        burnt_forest.rename("forest_ha"),
        burnt_forest.multiply(_agb()).multiply(C_FRAC).rename("stock_tc"),
        ha.updateMask(_radd(s, min(e + timedelta(days=30), date.today())).And(fp.unmask(0).focalMax(1000, "circle", "meters"))).unmask(0).rename("radd_ha"),
    ])
    info = stats.reduceRegions(fc, ee.Reducer.sum(), 250, tileScale=4).getInfo()
    by = {}
    for f in info.get("features", []):
        p = f["properties"]
        radd = float(p.get("radd_ha") or 0)
        stock = float(p.get("stock_tc") or 0)
        by[p["i"]] = {"forest_ha": float(p.get("forest_ha") or 0), "trees_lost_ha": radd, "trees_lost": round(radd * TREES_PER_HA),
                      "stock_tc": stock, "stock_co2e": stock * CO2}
    return {"by_id": by, "totals": _stat_totals(by)}


def _stat_totals(by: dict) -> dict:
    keys = ("forest_ha", "trees_lost_ha", "trees_lost", "stock_tc", "stock_co2e")
    return {k: sum(v[k] for v in by.values()) for k in keys}


def fire_stats(start: str, end: str, force: bool = False) -> dict:
    s, e = check_range(start, end)
    if config.SIMULATE_EE:
        d = _sim_fire_events(s, e)
        by = {f["id"]: {k: f[k] for k in ("forest_ha", "trees_lost_ha", "trees_lost", "stock_tc", "stock_co2e")} for f in d["fires"]}
        return {"by_id": by, "totals": _stat_totals(by)}
    ev = fire_events(start, end)
    return _window_cached("sp-fire-st", s, e, lambda: _stats(s, e, ev["fires"]), force)


def fire_series(start: str, end: str, force: bool = False) -> dict:
    s, e = check_range(start, end)
    if config.SIMULATE_EE:
        return {"series": _sim_fire_events(s, e)["series"]}
    return _window_cached("sp-fire-se", s, e, lambda: {"series": _series(s, e)}, force)


def fire_layer(start: str, end: str) -> dict:
    s, e = check_range(start, end)
    if config.SIMULATE_EE:
        return {"layer": None}
    key = ("fire-layer", s, e)
    if hit := _tiles.get(key):
        return hit
    ee_client.require()
    return _tiles.put(key, {"layer": _hot_layer(s, e)})


def _polys(g) -> list:
    if not g:
        return []
    if g.get("type") == "Polygon":
        return [g["coordinates"]]
    if g.get("type") == "MultiPolygon":
        return g["coordinates"]
    return []


def _fire_totals(fires: list[dict]) -> dict:
    keys = ("hotspots", "size_ha", "forest_ha", "trees_lost_ha", "trees_lost", "stock_tc", "stock_co2e")
    t = {k: sum(f[k] for f in fires) for k in keys}
    t["fires"] = len(fires)
    return t


def _series(s: date, e: date, g=None) -> list[dict]:
    """Hotspots per day (windows up to 62 days) or per week."""
    days = (e - s).days + 1
    step = 1 if days <= 62 else 7
    bins, d = [], s
    while d <= e:
        bins.append((d, min(e, d + timedelta(days=step - 1))))
        d += timedelta(days=step)
    col = ee.ImageCollection(D.FIRMS).select("T21")
    bands = []
    for i, (a, b) in enumerate(bins):
        c = col.filterDate(a.isoformat(), (b + timedelta(days=1)).isoformat())
        bands.append(ee.Image(ee.Algorithms.If(c.size().gt(0), c.count(), ee.Image.constant(0))).unmask(0).toFloat().rename(f"d{i}"))
    stack = ee.Image.cat(bands)
    if g is None:
        stack, g = stack.updateMask(_idn_mask()), _region()
    r = stack.reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e10, bestEffort=True, tileScale=4).getInfo() or {}
    return [{"date": a.isoformat(), "end": b.isoformat(), "bin": "day" if step == 1 else "week", "hotspots": int(r.get(f"d{i}") or 0)}
            for i, (a, b) in enumerate(bins)]


def _hot_layer(s: date, e: date) -> str | None:
    try:
        f = _firms(s, e).count().selfMask()
        return f.focalMax(1200, "circle", "meters").getMapId({"min": 1, "max": 6, "palette": ["#ffc067", "#ff6a3d", "#c4001d"]})["tile_fetcher"].url_format
    except Exception:  # noqa: BLE001
        return None


# ====================================================================== fire: one fire in depth

def fire_analyze(f: dict) -> dict:
    """The scan of one fire: where it burned and how badly, the vegetation carbon there, and where its CO2 drifts."""
    s, e = check_range(f["start"], f["end"])
    if config.SIMULATE_EE:
        return _sim_fire_analyze(f, s, e)
    params = {"id": f.get("id"), "s": s.isoformat(), "e": e.isoformat(), "lon": round(float(f["lon"]), 4), "lat": round(float(f["lat"]), 4), "v": 4}
    hours = 24 * 3650 if e < date.today() - timedelta(days=60) else 6       # the "after" picture settles 60 days after the fire
    if hit := _fresh("sp-fire-an", params, hours):
        return _tile_ok(hit, "severity_tile")
    with _lock(("fire-an", params["id"], params["s"])):
        if hit := _fresh("sp-fire-an", params, hours):
            return _tile_ok(hit, "severity_tile")
        ee_client.require()
        out = _fire_analyze(f, s, e)
        out["_t"] = time.time()
        return cache.put("sp-fire-an", params, out)


def fire_ml(f: dict) -> dict:
    """Machine-learning burned-area map (random forest trained on this fire) and the carbon answers."""
    s, e = check_range(f["start"], f["end"])
    if config.SIMULATE_EE:
        return _sim_fire_ml(f, s, e)
    params = {"id": f.get("id"), "s": s.isoformat(), "e": e.isoformat(), "lon": round(float(f["lon"]), 4), "lat": round(float(f["lat"]), 4), "v": 3}
    hours = 24 * 3650 if e < date.today() - timedelta(days=60) else 6
    if hit := _fresh("sp-fire-ml", params, hours):
        return _tile_ok(hit, "ml_tile")
    with _lock(("fire-ml", params["id"], params["s"])):
        if hit := _fresh("sp-fire-ml", params, hours):
            return _tile_ok(hit, "ml_tile")
        ee_client.require()
        out = _fire_ml(f, s, e)
        out["_t"] = time.time()
        return cache.put("sp-fire-ml", params, out)


def _tile_ok(d: dict, key: str) -> dict:
    """Earth Engine tile links expire after a few hours; an older saved result is returned without its map layer."""
    return {**d, key: None} if time.time() - d.get("_t", 0) > 2 * 3600 else d


def _scene(f: dict, s: date, e: date) -> dict:
    """Everything the scan and the ML analysis share: the area, the satellite pictures, burn severity and biomass."""
    from .analysis import s1, s2
    lon, lat = float(f["lon"]), float(f["lat"])
    geom = f.get("geometry")
    g = ee.Geometry(geom) if geom else ee.Geometry.Point([lon, lat]).buffer(5000)
    g = g.buffer(1000, 200)
    cap = ee.Geometry.Point([lon, lat]).buffer(30000, 500)              # keep the analysis to 30 km around the fire
    g = ee.Geometry(ee.Algorithms.If(g.area(1000).gt(cap.area(1000)), g.intersection(cap, 500), g))
    box = g.bounds(500).buffer(2000, 500).bounds(500)
    today = date.today()
    pre_s, pre_e = s - timedelta(days=120), s - timedelta(days=1)
    post_s, post_e = e + timedelta(days=1), min(e + timedelta(days=60), today)
    if (post_e - post_s).days < 21:
        # fewer than three weeks since the fire ended (or it is still burning): a few smoky passes give no clear picture,
        # so also use the last month of the fire itself; land that burned weeks ago already shows its scar
        post_s, post_e = max(s, min(e, today) - timedelta(days=30)), today + timedelta(days=1)
    pre, post = s2(box, pre_s.isoformat(), pre_e.isoformat()), s2(box, post_s.isoformat(), post_e.isoformat())
    pre_raw, post_raw = (s2(box, pre_s.isoformat(), pre_e.isoformat(), cloud_mask=False),
                         s2(box, post_s.isoformat(), post_e.isoformat(), cloud_mask=False))
    r_pre = s1(box, (s - timedelta(days=60)).isoformat(), s.isoformat())
    r_post = s1(box, s.isoformat(), min(e + timedelta(days=30), today + timedelta(days=1)).isoformat())
    nbr = lambda im: im.normalizedDifference(["B8", "B12"])  # noqa: E731
    # share of the fire area where both composites have a clear pixel (clouds and smoke can mask all of it)
    cov = ee.Algorithms.If(pre.size().gt(0).And(post.size().gt(0)),
                           nbr(pre.median()).subtract(nbr(post.median())).mask().rename("v")
                           .reduceRegion(ee.Reducer.mean(), g, 300, maxPixels=1e9, tileScale=4).get("v"), 0)
    n = ee.Dictionary({"pre": pre.size(), "post": post.size(), "rpre": r_pre.size(), "rpost": r_post.size(), "cov": cov}).getInfo()
    n["cov"] = float(n.get("cov") or 0)
    ha = ee.Image.pixelArea().divide(1e4)
    fp = _firms(s, e).count().gt(0).unmask(0)                # 1 km hotspot pixels during the fire
    dnbr = None
    hot = ee.Image(0).where(fp.focalMax(500, "circle", "meters"), 2).rename("sev").toInt()   # hotspot footprint, moderate-low
    if n["pre"] and n["post"] and n["cov"] >= 0.05:
        dnbr = nbr(pre.median()).subtract(nbr(post.median())).rename("dnbr")
        sev = (ee.Image(0).where(dnbr.gte(0.10), 1).where(dnbr.gte(0.27), 2).where(dnbr.gte(0.44), 3).where(dnbr.gte(0.66), 4)
               .updateMask(dnbr.mask()).rename("sev").toInt())
        if n["cov"] < 0.9:                                   # where cloud or smoke hides the ground on every pass: the hotspot footprint
            sev = sev.unmask(hot).rename("sev").toInt()
            source = "sentinel-2+hotspots"
        else:
            source = "sentinel-2"
    else:                                                    # no clear picture after the fire yet: the hotspot footprint, moderate-low
        sev = hot
        source = "hotspots"
    mort = sev.remap([0, 1, 2, 3, 4], [0] + [c["mortality"] for c in SEVERITY]).rename("m")
    return {"lon": lon, "lat": lat, "g": g, "box": box, "pre": pre, "post": post, "pre_raw": pre_raw, "post_raw": post_raw, "r_pre": r_pre, "r_post": r_post, "n": n, "ha": ha,
            "fp": fp, "dnbr": dnbr, "sev": sev, "mort": mort, "source": source, "forest": _forest(s.year), "agb": _agb(),
            "pre_window": [pre_s.isoformat(), pre_e.isoformat()], "post_window": [post_s.isoformat(), min(post_e, today).isoformat()]}


def _plume(lon: float, lat: float, s: date, e: date, days: int) -> dict | None:
    """Where the smoke and CO2 go: 600 air parcels released at the fire and carried hour by hour by the real wind
    (10 m and 850 hPa) for 72 hours, with turbulent spreading (the carbon-flow model of the app). Unit release;
    the caller scales it by the tonnes of CO2 the fire put in the air."""
    try:
        from . import carbonflow as CF
        when = min(e, date.today())
        start = datetime(when.year, when.month, when.day, 5, tzinfo=timezone.utc)     # about noon in Indonesia, when fires flare
        now = datetime.now(timezone.utc)
        if start > now - timedelta(hours=1):
            start = now - timedelta(hours=2)
        try:
            field = CF.wind_field(lon, lat, start)
            synthetic = False
        except Exception:  # noqa: BLE001
            field, synthetic = CF._synthetic_field(lon, lat, start), True
        sim = CF.particles([{"lon": lon, "lat": lat, "t": 1.0}], field, release_h=min(12.0, 6.0 * max(1, days)), upper_share=0.5)
        frames, cell = CF.frames_out(sim, lon, lat)
        tot = sum(CF.SINKS.values())
        return {"frames": frames, "track": sim["track"], "cell_deg": cell, "start": start.isoformat(), "source": field["source"],
                "synthetic": synthetic, "sinks": {k: v / tot for k, v in CF.SINKS.items()}}
    except Exception as ex:  # noqa: BLE001
        return {"error": str(ex)[:200]}


def _scale_plume(p: dict | None, t_co2: float) -> dict | None:
    if not p or not p.get("frames"):
        return p
    k = max(t_co2, 0.0)
    for fr in p["frames"]:
        fr["mass_t"] = round(fr.get("mass_t", 0) * k, 1)
        fr["peak_ppm"] = round(fr.get("peak_ppm", 0) * k, 4)
        for c in fr.get("cities", []):
            c["t"] = round(c["t"] * k, 1)
        for ft in fr.get("cells", {}).get("features", []):
            ft["properties"]["t"] = round(ft["properties"]["t"] * k, 2)
            ft["properties"]["ppm"] = round(ft["properties"]["ppm"] * k, 5)
    p["t_co2"] = t_co2
    return p


def _hotspot_points(s: date, e: date, box) -> list:
    """Every NASA FIRMS hotspot in the box during the fire: [lon, lat, day, brightness K]. Lets the page show
    where the fire burned on each day, and so which way the front moved."""
    col = ee.ImageCollection(D.FIRMS).filterDate(s.isoformat(), (e + timedelta(days=1)).isoformat()).filterBounds(box)

    def vec(im):
        t = im.select("T21").toInt()
        d = ee.Date(im.get("system:time_start")).format("YYYY-MM-dd")
        return (t.updateMask(t.gt(0)).reduceToVectors(geometry=box, scale=1000, geometryType="centroid", labelProperty="t21",
                                                      maxPixels=1e9, bestEffort=True)
                .map(lambda ft: ft.set("d", d)))
    try:
        fc = col.map(vec).flatten().limit(4000).getInfo()
        return [[round(x["geometry"]["coordinates"][0], 5), round(x["geometry"]["coordinates"][1], 5), x["properties"]["d"],
                 x["properties"].get("t21")] for x in fc.get("features", [])]
    except Exception:  # noqa: BLE001
        return []


def _fire_analyze(f: dict, s: date, e: date) -> dict:
    S = _scene(f, s, e)
    g, box, ha, n, sev, mort, agb, forest = S["g"], S["box"], S["ha"], S["n"], S["sev"], S["mort"], S["agb"], S["forest"]
    today = date.today()
    out = {"id": f.get("id"), "lon": S["lon"], "lat": S["lat"], "start": s.isoformat(), "end": e.isoformat(), "place": f.get("place", ""),
           "pre_window": S["pre_window"], "post_window": S["post_window"], "images": {"pre": n["pre"], "post": n["post"], "radar": n["rpre"] + n["rpost"]},
           "severity_source": S["source"], "severity_classes": SEVERITY, "fate": FATE, "trees_per_ha": TREES_PER_HA}
    radd = _radd(s, min(e + timedelta(days=30), today))
    veg_c = ha.multiply(agb).multiply(C_FRAC)                                 # all vegetation, not only forest
    base = ee.Image.cat([ha.rename("area"), ha.updateMask(forest).unmask(0).rename("forest"), veg_c.rename("stock"),
                         ha.updateMask(S["fp"]).unmask(0).rename("fp"),
                         ha.updateMask(radd).unmask(0).rename("radd"), veg_c.updateMask(radd).unmask(0).rename("radd_c")])
    grp = ee.Image.cat([ha.rename("a"), ha.updateMask(forest).unmask(0).rename("f"), veg_c.rename("c"), veg_c.multiply(mort).rename("k"), sev])
    req = {"base": base.reduceRegion(ee.Reducer.sum(), g, 30, maxPixels=1e10, tileScale=8),
           "agb": agb.updateMask(sev.gte(1)).reduceRegion(ee.Reducer.mean(), g, 1000, maxPixels=1e9),
           "agb_all": agb.reduceRegion(ee.Reducer.mean(), g, 1000, maxPixels=1e9),
           "sev": grp.reduceRegion(ee.Reducer.sum().repeat(4).group(groupField=4, groupName="sev"), g, 30, maxPixels=1e10, tileScale=8),
           "box": box.coordinates()}
    if S["dnbr"] is not None:
        req["dnbr"] = S["dnbr"].reduceRegion(ee.Reducer.mean(), g, 30, maxPixels=1e10, tileScale=8)
    # pictures (before, after, burn severity), fetched at the same time as the numbers and the wind
    pre, post = S["pre"], S["post"]
    bg = _rgb(post, S["post_raw"]) if n["post"] else (_rgb(pre, S["pre_raw"]) if n["pre"] else ee.Image(0).visualize(palette=["#0b1712"]))
    sev_vis = sev.selfMask().visualize(min=1, max=4, palette=[c["color"] for c in SEVERITY])
    outline = ee.Image().byte().paint(ee.FeatureCollection([ee.Feature(g)]), 1, 2).visualize(palette=["#ffffff"])
    jobs = ([("before", _rgb(pre, S["pre_raw"]))] if n["pre"] else []) + ([("after", _rgb(post, S["post_raw"]))] if n["post"] else []) + \
        [("severity", ee.ImageCollection([bg.multiply(0.5).toByte(), sev_vis, outline]).mosaic())]

    def sev_tile():
        try:
            return sev.selfMask().getMapId({"min": 1, "max": 4, "palette": [c["color"] for c in SEVERITY]})["tile_fetcher"].url_format
        except Exception:  # noqa: BLE001
            return None
    days = (e - s).days + 1
    with ThreadPoolExecutor(max_workers=7) as ex:
        f_r = ex.submit(lambda: ee.Dictionary(req).getInfo())
        f_s = ex.submit(_series, s - timedelta(days=min(14, days)), e, g)
        f_t = ex.submit(sev_tile)
        f_w = ex.submit(_plume, S["lon"], S["lat"], s, e, days)
        f_p = {k: ex.submit(_thumb, img, box, 560) for k, img in jobs}
        # see-through layers for the 3D view: burned area, trees, and the satellite pictures, in web-mercator
        layers3d = {"burn": sev.selfMask().visualize(min=1, max=4, palette=[c["color"] for c in SEVERITY]),
                    "trees": S["forest"].selfMask().visualize(palette=["#1fbf5a"])}
        if n["post"]:
            layers3d["after"] = _rgb(post, S["post_raw"])
        if n["pre"]:
            layers3d["before"] = _rgb(pre, S["pre_raw"])
        f_o = {k: ex.submit(_thumb, img, box, 1024, "EPSG:3857") for k, img in layers3d.items()}
        f_h = ex.submit(_hotspot_points, s, e, box)
        r = f_r.result()
        out["series"] = f_s.result()
        out["severity_tile"] = f_t.result()
        plume = f_w.result()
        out["pictures"] = {k: v.result() for k, v in f_p.items()}
        out["overlays"] = {k: v.result() for k, v in f_o.items()}
        out["hotspot_points"] = f_h.result()
    ring = (r.get("box") or [[]])[0]
    if ring:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        out["box"] = [min(xs), min(ys), max(xs), max(ys)]
    b = r["base"] or {}
    out.update(area_ha=b.get("area") or 0, forest_ha=b.get("forest") or 0, stock_tc=b.get("stock") or 0, hotspot_ha=b.get("fp") or 0,
               trees_lost_ha=b.get("radd") or 0, trees_lost=round((b.get("radd") or 0) * TREES_PER_HA),
               radd_carbon_tc=b.get("radd_c") or 0, agb_mg_ha=(r.get("agb") or {}).get("MU") or (r.get("agb_all") or {}).get("MU"))
    groups = {int(x["sev"]): x["sum"] for x in (r.get("sev") or {}).get("groups", [])}
    rows, killed = [], 0.0
    for c in SEVERITY:
        a, fo, cs, k = groups.get(c["code"], [0, 0, 0, 0])
        rows.append({**c, "area_ha": a, "forest_ha": fo, "stock_tc": cs, "killed_tc": k})
        killed += k
    out["unburned_ha"] = groups.get(0, [0])[0]
    out["dnbr_mean"] = (r.get("dnbr") or {}).get("dnbr")
    out["severity"] = rows
    out["burned_ha"] = sum(x["area_ha"] for x in rows)
    out["burned_forest_ha"] = sum(x["forest_ha"] for x in rows)
    out["burned_stock_tc"] = sum(x["stock_tc"] for x in rows)
    out["killed_tc"] = killed
    out["killed_co2e"] = killed * CO2
    out["released_now_tc"] = killed * FATE[0][1]
    out["released_now_co2e"] = killed * FATE[0][1] * CO2
    out["trees_killed_est"] = round(sum(x["forest_ha"] * x["mortality"] for x in rows) * TREES_PER_HA)
    out["emissions"] = [{"years": y, "share": sh, "tc": killed * sh, "co2e": killed * sh * CO2} for y, sh in FATE]
    out["plume"] = _scale_plume(plume, out["released_now_co2e"])
    out["method"] = (("Burn severity from the change in the Normalised Burn Ratio (dNBR, Sentinel-2 B8/B12) between a cloud-free composite of "
                      f"{S['pre_window'][0]} – {S['pre_window'][1]} and one of {S['post_window'][0]} – {S['post_window'][1]}, in USGS classes. ")
                     if S["source"] == "sentinel-2" else
                     ("Burn severity from the change in the Normalised Burn Ratio (dNBR, Sentinel-2 B8/B12) between "
                      f"{S['pre_window'][0]} – {S['pre_window'][1]} and {S['post_window'][0]} – {S['post_window'][1]}; where cloud or smoke hid the "
                      f"ground on every pass ({100 * (1 - n['cov']):.0f} % of the area) the NASA FIRMS hotspot footprint fills in at moderate-low severity. ")
                     if S["source"] == "sentinel-2+hotspots" else
                     ("There is no cloud-free Sentinel-2 picture after this fire yet, so the burned area is the NASA FIRMS hotspot footprint "
                      "(1 km pixels, 500 m margin) at moderate-low severity; the scan sharpens by itself as new pictures arrive. ")) + \
        ("Vegetation carbon = area × GEDI L4B biomass (all vegetation, not only forest) × 0.47. Forest = Hansen tree cover ≥ 30 % still standing. "
         "Carbon killed uses an assumed share of plants killed per class (10 / 35 / 70 / 95 %); 26 % of it goes up in the fire, the rest as the "
         "dead wood rots (98 % by year 30, fate curve of our fire study). Trees lost = RADD radar alerts up to 30 days after the fire, "
         f"counted at {TREES_PER_HA} stems ≥ 10 cm per hectare. CO2 drift: 600 air parcels carried by the hourly wind for 72 hours.")
    out["sources"] = ["Sentinel-2 L2A (ESA Copernicus) with Cloud Score+", "Sentinel-1 GRD (ESA Copernicus)", "NASA FIRMS",
                      "RADD alerts (Wageningen University)", f"Hansen Global Forest Change ({_hansen_id().split('/')[-1]})",
                      "GEDI L4B biomass (NASA)", (plume or {}).get("source") or "Open-Meteo wind", "Global Carbon Budget 2023"]
    return out


ML_FEATURES = {"p_B2": "Blue after", "p_B3": "Green after", "p_B4": "Red after", "p_B8": "Near-infrared after", "p_B11": "SWIR 1 after",
               "p_B12": "SWIR 2 after", "dNBR": "Burn ratio change", "dNDVI": "Greenness change", "dNDMI": "Leaf water change",
               "NBR_pre": "Burn ratio before", "NDVI_pre": "Greenness before", "dVV": "Radar VV change", "dVH": "Radar VH change",
               "VV_post": "Radar VV after", "VH_post": "Radar VH after", "conv_mean3": "3x3 burn average (conv)",
               "conv_mean7": "7x7 burn average (conv)", "conv_edge": "Burn edges, Sobel (conv)", "conv_tex": "Burn texture (conv)",
               "conv_lap": "Burn spots, Laplacian (conv)"}


def _fire_ml(f: dict, s: date, e: date) -> dict:
    S = _scene(f, s, e)
    box, ha, n, agb, forest, fp = S["box"], S["ha"], S["n"], S["agb"], S["forest"], S["fp"]
    feats, dnbr = [], S["dnbr"]
    if n["pre"]:
        pm = S["pre"].median()
        feats += [pm.normalizedDifference(["B8", "B12"]).rename("NBR_pre"), pm.normalizedDifference(["B8", "B4"]).rename("NDVI_pre")]
    if n["post"]:
        qm = S["post"].median()
        feats.append(qm.select(["B2", "B3", "B4", "B8", "B11", "B12"], ["p_B2", "p_B3", "p_B4", "p_B8", "p_B11", "p_B12"]))
        if n["pre"]:
            feats += [dnbr.rename("dNBR"),
                      pm.normalizedDifference(["B8", "B4"]).subtract(qm.normalizedDifference(["B8", "B4"])).rename("dNDVI"),
                      pm.normalizedDifference(["B8", "B11"]).subtract(qm.normalizedDifference(["B8", "B11"])).rename("dNDMI")]
    if n["rpre"] and n["rpost"]:
        a, b = S["r_pre"].median(), S["r_post"].median()
        feats += [b.select("VV").subtract(a.select("VV")).rename("dVV"), b.select("VH").subtract(a.select("VH")).rename("dVH"),
                  b.select("VV").rename("VV_post"), b.select("VH").rename("VH_post")]
    if not n["post"] and not (n["rpre"] and n["rpost"]):
        raise ValueError("There is no satellite picture of this place after the fire yet (no clear Sentinel-2 and no Sentinel-1 radar pass). Try again in a few days.")
    # convolution: small windows slide over the burn signal, the first thing a convolutional network does
    if dnbr is not None:
        base, rng, base_name = dnbr, (-0.1, 0.6), "dNBR (burn ratio change)"
    elif n["rpre"] and n["rpost"]:
        base, rng, base_name = S["r_post"].median().select("VH").subtract(S["r_pre"].median().select("VH")).multiply(-1), (-3, 6), "radar VH drop (Sentinel-1)"
    else:
        base, rng, base_name = S["post"].median().normalizedDifference(["B8", "B12"]).multiply(-1), (-0.6, 0.2), "burn ratio after (Sentinel-2)"
    base = base.rename("b").unmask(0)
    sob = ee.Kernel.sobel()
    conv = {"conv_mean3": base.convolve(ee.Kernel.square(1)), "conv_mean7": base.convolve(ee.Kernel.square(3)),
            "conv_edge": base.convolve(sob).hypot(base.convolve(sob.rotate(1))),
            "conv_tex": base.reduceNeighborhood(ee.Reducer.stdDev(), ee.Kernel.square(2)),
            "conv_lap": base.convolve(ee.Kernel.laplacian8()).abs()}
    feats += [v.rename(k) for k, v in conv.items()]
    X = ee.Image.cat(feats).unmask(0)
    names = X.bandNames()
    burned_lbl = fp.eq(1).And(dnbr.gt(0.2) if dnbr is not None else ee.Image(1))
    clean_lbl = fp.focalMax(2000, "circle", "meters").eq(0).And(dnbr.lt(0.08) if dnbr is not None else ee.Image(1))
    lab = ee.Image(0).where(burned_lbl, 1).updateMask(burned_lbl.Or(clean_lbl)).rename("label").toInt()
    pts = X.addBands(lab).stratifiedSample(numPoints=450, classBand="label", region=box, scale=30, seed=7, geometries=False, tileScale=4)
    pts = pts.randomColumn("r", 7)
    train, test = pts.filter(ee.Filter.lt("r", 0.7)), pts.filter(ee.Filter.gte("r", 0.7))
    clf = ee.Classifier.smileRandomForest(numberOfTrees=80, seed=7).train(train, "label", names)
    # three more models on the same training pixels, so the carbon answer comes with a spread
    others = {"gbt": ee.Classifier.smileGradientTreeBoost(numberOfTrees=60, shrinkage=0.1, seed=7).train(train, "label", names),
              "cart": ee.Classifier.smileCart(maxNodes=64).train(train, "label", names)}
    has_dnbr = dnbr is not None and bool(n["pre"]) and bool(n["post"])
    prob = X.classify(ee.Classifier.smileRandomForest(numberOfTrees=80, seed=7).setOutputMode("PROBABILITY").train(train, "label", names)).rename("p")
    em = test.classify(clf).errorMatrix("label", "classification", [0, 1])
    ml = X.classify(clf).rename("ml")
    burned = ml.eq(1)
    veg_c = ha.multiply(agb).multiply(C_FRAC)
    mort = S["mort"].where(S["sev"].eq(0), SEVERITY[1]["mortality"])           # ML-burned pixels dNBR calls unburned: moderate-low
    stats = ee.Image.cat([ha.updateMask(burned).unmask(0).rename("ml_ha"), ha.updateMask(burned.And(forest)).unmask(0).rename("ml_forest"),
                          veg_c.updateMask(burned).unmask(0).rename("before"), veg_c.multiply(mort).updateMask(burned).unmask(0).rename("killed"),
                          ha.updateMask(S["sev"].gte(1)).unmask(0).rename("sev_ha"), ha.updateMask(fp).unmask(0).rename("fp_ha"),
                          ha.updateMask(burned.And(fp)).unmask(0).rename("both")])
    model_maps = {k: X.classify(c).eq(1) for k, c in others.items()}
    if has_dnbr:
        model_maps["rule"] = dnbr.gt(SEVERITY[0]["min"]).unmask(0)
    for k, mm in model_maps.items():
        stats = stats.addBands(ee.Image.cat([ha.updateMask(mm).unmask(0).rename(f"{k}_ha"), veg_c.updateMask(mm).unmask(0).rename(f"{k}_before"),
                                             veg_c.multiply(mort).updateMask(mm).unmask(0).rename(f"{k}_killed")]))
    req = {"s": stats.reduceRegion(ee.Reducer.sum(), box, 30, maxPixels=1e10, tileScale=8), "acc": em.accuracy(), "kappa": em.kappa(),
           "m": em.array(), "imp": clf.explain().get("importance"), "n_train": train.size(), "n_test": test.size(),
           "classes": train.aggregate_histogram("label"), "test_classes": test.aggregate_histogram("label"), "names": names}
    for k, c in others.items():
        em_k = test.classify(c).errorMatrix("label", "classification", [0, 1])
        req[f"acc_{k}"], req[f"kappa_{k}"] = em_k.accuracy(), em_k.kappa()
    if has_dnbr:
        em_r = test.map(lambda ft: ft.set("classification", ee.Number(ft.get("dNBR")).gt(SEVERITY[0]["min"]).toInt())).errorMatrix("label", "classification", [0, 1])
        req["acc_rule"], req["kappa_rule"] = em_r.accuracy(), em_r.kappa()
    bg = _rgb(S["post"], S["post_raw"]) if n["post"] else (_rgb(S["pre"], S["pre_raw"]) if n["pre"] else ee.Image(0).visualize(palette=["#0b1712"]))
    ml_vis = burned.selfMask().visualize(palette=["#ff3b30"], opacity=0.85)

    def tile():
        try:
            return burned.selfMask().getMapId({"palette": ["#ff2d55"]})["tile_fetcher"].url_format
        except Exception:  # noqa: BLE001
            return None
    # one picture for each step of the walkthrough on the page
    lo, hi = rng
    fire_pal = ["#000000", "#3a1405", "#ff6a3d", "#ffe6d6"]
    dim = bg.multiply(0.45).toByte()
    steps = {
        "input": bg,
        "signal": base.visualize(min=lo, max=hi, palette=fire_pal),
        "labels": ee.ImageCollection([dim, clean_lbl.selfMask().visualize(palette=["#ffffff"], opacity=0.55),
                                      burned_lbl.selfMask().visualize(palette=["#ff6a3d"])]).mosaic(),
        "smooth": conv["conv_mean7"].visualize(min=lo, max=hi, palette=fire_pal),
        "edges": conv["conv_edge"].visualize(min=0, max=(hi - lo) * 0.5, palette=["#000000", "#555555", "#ffffff"]),
        "texture": conv["conv_tex"].visualize(min=0, max=(hi - lo) * 0.25, palette=["#000000", "#7a2a10", "#ff9f70"]),
        "prob": prob.visualize(min=0, max=1, palette=["#000000", "#3a1405", "#ff6a3d", "#fff1e6"]),
    }
    with ThreadPoolExecutor(max_workers=10) as ex:
        f_r = ex.submit(lambda: ee.Dictionary(req).getInfo())
        f_t = ex.submit(tile)
        f_p = ex.submit(_thumb, ee.ImageCollection([bg.multiply(0.55).toByte(), ml_vis]).mosaic(), box, 560)
        f_s = {k: ex.submit(_thumb, v, box, 380) for k, v in steps.items()}
        r = f_r.result()
        out = {"ml_tile": f_t.result(), "picture": f_p.result(), "steps": {k: v.result() for k, v in f_s.items()},
               "conv": {"signal": base_name, "range": [lo, hi], "kernels": ["3x3 mean", "7x7 mean", "Sobel edge (x, y)", "5x5 texture (std. dev.)", "Laplacian 8"]}}
    st = r["s"] or {}
    m = r.get("m") or [[0, 0], [0, 0]]
    imp = r.get("imp") or {}
    tot_imp = sum(imp.values()) or 1
    before, killed = st.get("before") or 0, st.get("killed") or 0
    now = killed * FATE[0][1]
    out.update({
        "model": "Convolution features + random forest, 80 trees (Earth Engine)", "features": [ML_FEATURES.get(x, x) for x in r.get("names", [])],
        "importance": sorted(({"feature": ML_FEATURES.get(k, k), "share": v / tot_imp} for k, v in imp.items()), key=lambda x: -x["share"]),
        "accuracy": r.get("acc"), "kappa": r.get("kappa"), "confusion": m, "n_train": r.get("n_train"), "n_test": r.get("n_test"),
        "labels": "burned = NASA FIRMS hotspot pixel" + (" with dNBR > 0.2" if dnbr is not None else "") +
                  "; not burned = more than 2 km from any hotspot" + (" with dNBR < 0.08" if dnbr is not None else ""),
        "burned_ha": st.get("ml_ha") or 0, "burned_forest_ha": st.get("ml_forest") or 0,
        "compare": {"ml_ha": st.get("ml_ha") or 0, "dnbr_ha": st.get("sev_ha") or 0, "hotspot_ha": st.get("fp_ha") or 0, "agree_ha": st.get("both") or 0},
        "carbon": {"before_tc": before, "burned_now_tc": now, "lost_tc": killed, "left_tc": max(0.0, before - killed),
                   "before_co2e": before * CO2, "burned_now_co2e": now * CO2, "lost_co2e": killed * CO2,
                   "lost_share": killed / before if before else 0, "cars_year": killed * CO2 / 4.6},
        "severity_source": S["source"], "images": n,
        "classes": {"train": r.get("classes") or {}, "test": r.get("test_classes") or {}},
    })
    info = {"rf": ("Random forest", "80 trees, each on a random part of the pixels and features"),
            "gbt": ("Gradient boosting", "60 small trees, each one fixing the last one's mistakes"),
            "cart": ("Single decision tree", "one tree, at most 64 leaves"),
            "rule": ("Burn-ratio rule (no learning)", f"dNBR above {SEVERITY[0]['min']}, the USGS rule")}
    models = [{"id": "rf", "name": info["rf"][0], "detail": info["rf"][1], "accuracy": r.get("acc"), "kappa": r.get("kappa"),
               "burned_ha": st.get("ml_ha") or 0, "before_tc": before, "lost_tc": killed}]
    for k in model_maps:
        models.append({"id": k, "name": info[k][0], "detail": info[k][1], "accuracy": r.get(f"acc_{k}"), "kappa": r.get(f"kappa_{k}"),
                       "burned_ha": st.get(f"{k}_ha") or 0, "before_tc": st.get(f"{k}_before") or 0, "lost_tc": st.get(f"{k}_killed") or 0})
    out["models"] = models
    out["ensemble"] = _ensemble(models)
    out["fates"] = carbon_fates(before, killed)
    return out


def _ensemble(models: list) -> dict:
    """Mean and spread of the carbon lost over the models that learned (the rule is shown but not averaged)."""
    ml = [m for m in models if m["id"] != "rule"] or models
    v = [m["lost_tc"] for m in ml]
    mean = sum(v) / len(v)
    sd = (sum((x - mean) ** 2 for x in v) / len(v)) ** 0.5
    return {"n": len(ml), "lost_tc": mean, "lost_co2e": mean * CO2, "min_tc": min(v), "max_tc": max(v), "sd_tc": sd,
            "spread_pct": 100 * sd / mean if mean else 0, "burned_ha": sum(m["burned_ha"] for m in ml) / len(ml)}


# ====================================================================== palm trees

def _fdp_palm():
    """Latest year of the Forest Data Partnership palm model: (probability image, year) or (None, None)."""
    key = ("fdp-palm",)
    if (hit := _tiles.get(key)) is not None:
        return (ee.ImageCollection(hit["id"]).filterDate(f"{hit['year']}-01-01", f"{hit['year'] + 1}-01-01").select("probability").mosaic(), hit["year"]) if hit.get("id") else (None, None)
    for cid in D.FDP["palm"]:
        if D.exists(cid):
            try:
                t = ee.ImageCollection(cid).aggregate_max("system:time_start").getInfo()
                y = _utc(t).year
                _tiles.put(key, {"id": cid, "year": y})
                return ee.ImageCollection(cid).filterDate(f"{y}-01-01", f"{y + 1}-01-01").select("probability").mosaic(), y
            except Exception:  # noqa: BLE001
                continue
    _tiles.put(key, {})
    return None, None


def _palm2019():
    return ee.ImageCollection(D.OIL_PALM).select("classification").mosaic().unmask(3)     # 1 industrial, 2 smallholder, 3 other


def _palm_now():
    """(palm-now mask 0/1, palm-2019 classes, year of the 'now' map)."""
    op = _palm2019()
    old = op.lte(2)
    prob, y = _fdp_palm()
    if prob is None:
        return old, op, 2019
    return prob.unmask(0).gte(0.6).Or(old.And(prob.mask().Not())), op, y


def _new_palm(now, op):
    """New palm trees since 2019: palm now, not palm in the 2019 map, AND the land lost its tree cover in 2019 or later
    (Hansen). Requiring the clearing keeps out places where the two maps simply disagree."""
    ly = ee.Image(_hansen_id()).select("lossyear")
    return now.And(op.lte(2).Not()).And(ly.gte(19))


def palm_layers() -> dict:
    if config.SIMULATE_EE:
        return {"simulated": True, "palm": None, "cleared": None, "year": 2024}
    key = ("palm-layers-3",)
    if hit := _tiles.get(key):
        return hit
    with _lock(key):
        if hit := _tiles.get(key):
            return hit
        ee_client.require()
        now, op, y = _palm_now()
        cls = ee.Image(0).where(now, 1).where(_new_palm(now, op), 2).selfMask()
        ly = ee.Image(_hansen_id()).select("lossyear")
        cleared = ly.updateMask(ly.gt(0).And(now))
        out = {"palm": cls.getMapId({"min": 1, "max": 2, "palette": PALM_SAND})["tile_fetcher"].url_format,
               "cleared": cleared.getMapId({"min": 1, "max": 24, "palette": ["#f8c9ff", "#d17bff", "#9b4dff", "#5b2bd6"]})["tile_fetcher"].url_format,
               "year": y}
        return _tiles.put(key, out)


def _palm_national() -> dict:
    region, mask = _region(), _idn_mask()
    ha = ee.Image.pixelArea().divide(1e4)
    now, op, y = _palm_now()
    new = _new_palm(now, op)
    img = ee.Image.cat([ha.updateMask(now).unmask(0).rename("now"), ha.updateMask(new).unmask(0).rename("new"),
                        ha.updateMask(op.eq(1)).unmask(0).rename("ind"), ha.updateMask(op.eq(2)).unmask(0).rename("sm")]).updateMask(mask)
    kw = dict(geometry=region, scale=500, maxPixels=1e11, tileScale=16)
    t = img.reduceRegion(ee.Reducer.sum(), **kw).getInfo() or {}
    out = {"palm_ha": t.get("now") or 0, "new_ha": t.get("new") or 0, "industrial_2019_ha": t.get("ind") or 0,
           "smallholder_2019_ha": t.get("sm") or 0, "year": y, "provinces": []}
    try:
        asset, f0, f1, fc = next(p for p in PROVINCES if D.exists(p[0]))
        prov = ee.FeatureCollection(asset).filter(ee.Filter.eq(f0, "Indonesia"))
        code = ee.Image().int().paint(prov, fc).rename("code")
        g = img.select(["now", "new"]).addBands(code).reduceRegion(ee.Reducer.sum().repeat(2).group(groupField=2, groupName="code"), **kw)
        meta = prov.map(lambda f: ee.Feature(None, {"code": f.get(fc), "name": f.get(f1), "c": f.geometry().centroid(1000).coordinates()}))
        r2 = ee.Dictionary({"g": g, "meta": meta.toList(200)}).getInfo()
        names = {int(x["properties"]["code"]): x["properties"] for x in r2["meta"]}
        rows = []
        for grp in (r2["g"] or {}).get("groups", []):
            p = names.get(int(grp["code"]))
            a, b = grp["sum"]
            if p and a >= 1:
                rows.append({"name": p["name"], "lon": p["c"][0], "lat": p["c"][1], "palm_ha": a, "new_ha": b})
        out["provinces"] = sorted(rows, key=lambda x: -x["palm_ha"])
    except Exception as e:  # noqa: BLE001
        out["provinces_error"] = str(e)[:200]
    out["carbon_t_c"] = {k: out["palm_ha"] * v for k, v in PALM_TC_HA.items()}
    out["grid_m"] = 500
    out["sources"] = [f"Forest Data Partnership palm model ({y})" if y != 2019 else "Global oil palm map 2019", "Global oil palm map 2019, Descals et al. (10 m)", "Provinces: FAO GAUL"]
    return out


def palm_national() -> dict:
    if config.SIMULATE_EE:
        return _sim_palm_national()
    params = {"v": 3}
    if hit := cache.get("special-palm", params):
        return hit
    with _lock(("palm-national",)):
        if hit := cache.get("special-palm", params):
            return hit
        ee_client.require()
        return cache.put("special-palm", params, _palm_national())


def palm_points() -> dict:
    """A random sample of real palm locations across Indonesia (established and new since 2019), for the particle field."""
    if config.SIMULATE_EE:
        return _sim_palm_points()
    params = {"v": 1}
    if hit := cache.get("special-palm-pts", params):
        return hit
    with _lock(("palm-points",)):
        if hit := cache.get("special-palm-pts", params):
            return hit
        ee_client.require()
        now, op, y = _palm_now()
        new = _new_palm(now, op)
        cls = ee.Image(0).where(now, 1).where(new, 2).rename("c").updateMask(_idn_mask()).selfMask().toByte()
        fc = cls.stratifiedSample(numPoints=0, classBand="c", region=_region(), scale=300, classValues=[1, 2], classPoints=[4200, 1100],
                                  geometries=True, seed=11, tileScale=16)
        feats = fc.getInfo().get("features", [])
        pts = [[round(f["geometry"]["coordinates"][0], 3), round(f["geometry"]["coordinates"][1], 3), int(f["properties"]["c"])] for f in feats]
        return cache.put("special-palm-pts", params, {"points": pts, "year": y, "note": "random sample, equal chance per 300 m palm pixel within each class"})


def _circle(lon, lat, km):
    return ee.Geometry.Point([lon, lat]).buffer(km * 1000, 100)


def palm_detect(lon: float, lat: float, radius_km: float) -> dict:
    r = min(max(float(radius_km), 1.0), 25.0)
    if config.SIMULATE_EE:
        return _sim_palm_detect(lon, lat, r)
    params = {"lon": round(lon, 4), "lat": round(lat, 4), "r": r, "v": 2}
    if hit := _fresh("sp-palm-de", params, 24 * 30):
        return hit
    ee_client.require()
    out = _palm_detect(lon, lat, r)
    out["_t"] = time.time()
    return cache.put("sp-palm-de", params, out)


def _palm_detect(lon: float, lat: float, r: float) -> dict:
    g = _circle(lon, lat, r)
    ha = ee.Image.pixelArea().divide(1e4)
    now, op, y = _palm_now()
    land = ee.ImageCollection(D.WORLDCOVER).first().select("Map").neq(80)
    img = ee.Image.cat([ha.rename("area"), ha.updateMask(land).unmask(0).rename("land"),
                        ha.updateMask(now).unmask(0).rename("now"), ha.updateMask(_new_palm(now, op)).unmask(0).rename("new"),
                        ha.updateMask(now.And(op.eq(1))).unmask(0).rename("ind"), ha.updateMask(now.And(op.eq(2))).unmask(0).rename("sm"),
                        ha.updateMask(_forest(date.today().year).And(now.Not())).unmask(0).rename("forest")])
    # how old the palms are (year the forest under them was cleared, Hansen) and how the two palm maps agree
    ly = ee.Image(_hansen_id()).select("lossyear").unmask(0)
    old = op.lte(2)
    img = img.addBands(ee.Image.cat([ha.updateMask(now.And(ly.eq(0))).unmask(0).rename("a0"),
                                     ha.updateMask(now.And(ly.gte(1)).And(ly.lte(10))).unmask(0).rename("a1"),
                                     ha.updateMask(now.And(ly.gte(11)).And(ly.lte(18))).unmask(0).rename("a2"),
                                     ha.updateMask(now.And(ly.gte(19))).unmask(0).rename("a3"),
                                     ha.updateMask(now.And(old)).unmask(0).rename("both"),
                                     ha.updateMask(now.And(old.Not())).unmask(0).rename("only_now"),
                                     ha.updateMask(old.And(now.Not())).unmask(0).rename("only_2019")]))
    s = img.reduceRegion(ee.Reducer.sum(), g, 30, maxPixels=1e10, tileScale=4).getInfo() or {}
    out = {"lon": lon, "lat": lat, "radius_km": r, "year": y, "area_ha": s.get("area") or 0, "land_ha": s.get("land") or 0,
           "palm_ha": s.get("now") or 0, "new_ha": s.get("new") or 0, "industrial_ha": s.get("ind") or 0,
           "smallholder_ha": s.get("sm") or 0, "forest_ha": s.get("forest") or 0}
    out["established_ha"] = out["palm_ha"] - out["new_ha"]
    out["palm_share"] = out["palm_ha"] / out["land_ha"] if out["land_ha"] else 0
    out["age_bands"] = [{"id": k, "ha": s.get(k) or 0} for k in ("a0", "a1", "a2", "a3")]
    out["agree"] = {"both_ha": s.get("both") or 0, "only_now_ha": s.get("only_now") or 0, "only_2019_ha": s.get("only_2019") or 0}
    try:
        from .live import _placename
        out["place"] = _placename(lon, lat)
    except Exception:  # noqa: BLE001
        out["place"] = ""
    return out


def palm_signals(lon: float, lat: float, radius_km: float) -> dict:
    """What the satellites see in the centre of the circle: radar, greenness and canopy texture over the palms vs the
    other land, and how sure the palm model is (histogram of its probability)."""
    r = min(max(float(radius_km), 1.0), 25.0)
    if config.SIMULATE_EE:
        return _sim_palm_signals(lon, lat, r)
    params = {"lon": round(lon, 4), "lat": round(lat, 4), "r": r, "v": 1}
    if hit := _fresh("sp-palm-sg", params, 24 * 30):
        return hit
    ee_client.require()
    out = _palm_signals(lon, lat, r)
    out["_t"] = time.time()
    return cache.put("sp-palm-sg", params, out)


def _palm_signals(lon: float, lat: float, r: float) -> dict:
    from .analysis import s1, s2
    core = min(r, 5.0)                                     # measured in the centre (at most 5 km) so it stays quick
    g = _circle(lon, lat, core)
    t = date.today()
    a, b = (t - timedelta(days=365)).isoformat(), t.isoformat()
    now, op, y = _palm_now()
    land = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    veg = land.neq(80).And(land.neq(50)).And(land.neq(60))      # not water, built-up or bare
    other = veg.And(now.Not())
    r1 = s1(g, a, b).median()
    vhvv = r1.select("VH").subtract(r1.select("VV")).rename("vhvv")
    vh_sd = r1.select("VH").reduceNeighborhood(ee.Reducer.stdDev(), ee.Kernel.square(1)).rename("vhsd")
    o = s2(g, a, b).median()
    nd = o.normalizedDifference(["B8", "B4"]).rename("ndvi")
    ndmi = o.normalizedDifference(["B8", "B11"]).rename("ndmi")
    tex = o.select("B8").reduceNeighborhood(ee.Reducer.stdDev(), ee.Kernel.square(1)).divide(o.select("B8").max(1)).rename("tex")
    stack = ee.Image.cat([vhvv, vh_sd, nd, ndmi, tex])
    kw = dict(geometry=g, scale=20, maxPixels=1e9, tileScale=4)
    req = {"palm": stack.updateMask(now).reduceRegion(ee.Reducer.median(), **kw),
           "other": stack.updateMask(other).reduceRegion(ee.Reducer.median(), **kw),
           "n": ee.Image.cat([now.rename("p"), other.rename("o")]).reduceRegion(ee.Reducer.sum(), **kw)}
    prob, _ = _fdp_palm()
    if prob is not None:
        req["hist"] = prob.updateMask(veg).rename("p").reduceRegion(ee.Reducer.fixedHistogram(0, 1, 10), **kw)
    res = ee.Dictionary(req).getInfo()
    pm, ot = res.get("palm") or {}, res.get("other") or {}
    names = {"vhvv": ("Radar VH − VV", "dB"), "vhsd": ("Radar texture (VH spread)", "dB"), "ndvi": ("Greenness (NDVI)", ""),
             "ndmi": ("Leaf water (NDMI)", ""), "tex": ("Canopy texture (near-infrared spread)", "")}
    sig = [{"id": k, "name": n, "unit": u, "palm": pm.get(k), "other": ot.get(k)} for k, (n, u) in names.items()]
    h = (res.get("hist") or {}).get("p") or []
    tot = sum(c for _, c in h) or 1
    out = {"lon": lon, "lat": lat, "radius_km": r, "core_km": core, "signals": sig,
           "pixels": {"palm": (res.get("n") or {}).get("p") or 0, "other": (res.get("n") or {}).get("o") or 0},
           "prob_hist": [{"lo": lo, "share": c / tot} for lo, c in h], "threshold": 0.6, "model_year": y,
           "window": [a, b], "sources": ["Sentinel-1 GRD (ESA Copernicus)", "Sentinel-2 with Cloud Score+ (ESA Copernicus)",
                                          f"Forest Data Partnership palm model ({y})", "ESA WorldCover 2021"]}
    return out


def palm_analyze(lon: float, lat: float, radius_km: float) -> dict:
    r = min(max(float(radius_km), 1.0), 25.0)
    if config.SIMULATE_EE:
        return _sim_palm_analyze(lon, lat, r)
    params = {"lon": round(lon, 4), "lat": round(lat, 4), "r": r, "v": 1}
    if hit := _fresh("sp-palm-an", params, 24 * 7):       # palm maps change yearly; pictures are the last 12 months
        return hit
    ee_client.require()
    out = _palm_analyze(lon, lat, r)
    out["_t"] = time.time()
    return cache.put("sp-palm-an", params, out)


def _palm_analyze(lon: float, lat: float, r: float) -> dict:
    from .analysis import s2
    g = _circle(lon, lat, r)
    box = g.bounds(500)
    ha = ee.Image.pixelArea().divide(1e4)
    now, op, y = _palm_now()
    agb = _agb()
    ly = ee.Image(_hansen_id()).select("lossyear")
    cleared = ly.gt(0).And(now)
    forest = _forest(date.today().year).And(now.Not())
    req = {
        "c": ee.Image.cat([ha.updateMask(now).unmask(0).multiply(agb).multiply(C_FRAC).rename("palm_c"),
                           ha.updateMask(cleared).unmask(0).rename("cl")]).reduceRegion(ee.Reducer.sum(), g, 30, maxPixels=1e10, tileScale=4),
        "agb": agb.updateMask(now).reduceRegion(ee.Reducer.mean(), g, 1000, maxPixels=1e9),
        "fagb": agb.updateMask(forest).reduceRegion(ee.Reducer.mean(), g, 1000, maxPixels=1e9),
        "h": ee.Image(ETH_CANOPY).updateMask(now).reduceRegion(ee.Reducer.mean(), g, 30, maxPixels=1e10, tileScale=4),
        "years": ha.updateMask(cleared).addBands(ly.updateMask(cleared).rename("y")).reduceRegion(
            ee.Reducer.sum().group(groupField=1, groupName="y"), g, 30, maxPixels=1e10, tileScale=4),
    }
    # pictures: recent true colour, and the same with the palms highlighted in sand (fetched with the numbers)
    t = date.today()
    rgb = _rgb(s2(box, (t - timedelta(days=365)).isoformat(), t.isoformat()))
    cls = ee.Image(0).where(now, 1).where(_new_palm(now, op), 2).selfMask()
    ring = ee.Image().byte().paint(ee.FeatureCollection([ee.Feature(g)]), 1, 2).visualize(palette=["#ffffff"])
    hl = ee.ImageCollection([rgb.multiply(0.6).toByte(), cls.visualize(min=1, max=2, palette=PALM_SAND, opacity=0.85), ring]).mosaic()
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_base = ex.submit(palm_detect, lon, lat, r)
        f_res = ex.submit(lambda: ee.Dictionary(req).getInfo())
        f_a = ex.submit(_thumb, ee.ImageCollection([rgb, ring]).mosaic(), box, 560)
        f_b = ex.submit(_thumb, hl, box, 560)
        base, res = f_base.result(), f_res.result()
        pics = {"satellite": f_a.result(), "palms": f_b.result()}
    c = res["c"] or {}
    palm_agb = (res.get("agb") or {}).get("MU")
    forest_agb = (res.get("fagb") or {}).get("MU")
    h = res.get("h") or {}
    cl = c.get("cl") or 0
    out = {**base, "palm_agb_mg_ha": palm_agb, "forest_agb_mg_ha": forest_agb, "palm_height_m": next(iter(h.values()), None),
           "carbon_now_tc": c.get("palm_c") or 0,
           "carbon_avg_tc": {k: base["palm_ha"] * v for k, v in PALM_TC_HA.items()}, "palm_tc_ha": PALM_TC_HA,
           "young_uptake_tc_yr": base["new_ha"] * PALM_UPTAKE, "palm_uptake": PALM_UPTAKE,
           "cleared_ha": cl, "carbon_debt_tc": cl * (forest_agb or 0) * C_FRAC,
           "cleared_by_year": sorted(({"year": 2000 + int(x["y"]), "ha": x["sum"]} for x in (res.get("years") or {}).get("groups", [])), key=lambda x: x["year"])}
    out["carbon_now_co2e"] = out["carbon_now_tc"] * CO2
    out["pictures"] = pics
    out["method"] = (f"Palms now: Forest Data Partnership palm model ({y}), probability ≥ 0.6; type (industrial or smallholder) and "
                     "'new since 2019' = palm now that was not palm in the 2019 global oil palm map (Descals et al.) and stands on land cleared in 2019 or later (Hansen). Carbon now = palm area × GEDI L4B biomass × 0.47. "
                     "Average over a rotation: 21 t C/ha (satellite) to 40 t C/ha (field), from our palm study. Young palms absorb up to "
                     f"{PALM_UPTAKE} t C/ha/yr. Carbon debt = forest cleared inside today's palms (Hansen) × biomass of the forest still standing nearby × 0.47.")
    out["sources"] = ["Forest Data Partnership palm model", "Global oil palm map 2019 (Descals et al.)", "GEDI L4B biomass (NASA)",
                      "ETH Global Canopy Height 2020", f"Hansen Global Forest Change ({_hansen_id().split('/')[-1]})", "Sentinel-2 (ESA Copernicus)"]
    return out


def presets(today: date | None = None) -> list[tuple[str, str]]:
    """The windows behind the calendar's quick buttons, kept ready so they open at once."""
    t = today or date.today()
    return [((t - timedelta(days=n - 1)).isoformat(), t.isoformat()) for n in (90, 30, 7, 1)] + [(f"{t.year}-01-01", t.isoformat())]


def warm() -> None:
    """Background, forever: the Indonesia-wide palm numbers once, and the fire windows behind the calendar's
    quick buttons every 3 hours (each request then answers from disk in milliseconds)."""
    for _ in range(60):
        if ee_client.status().get("ok"):
            break
        time.sleep(10)
    else:
        return
    for fn in (palm_national, palm_layers):
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass
    first = True
    while True:
        for a, b in presets():
            for fn in (fire_events, fire_series, fire_stats):
                try:
                    fn(a, b, force=not first)
                except Exception:  # noqa: BLE001
                    pass
            try:
                fire_layer(a, b)
            except Exception:  # noqa: BLE001
                pass
        first = False
        time.sleep(3 * 3600 - 900)          # refresh before the 3-hour cache runs out


# ====================================================================== simulated (development only)

def _sim_fire_events(s: date, e: date) -> dict:
    rng = random.Random(f"{s}{e}")
    spots = [("Ogan Komering Ilir, South Sumatra", 105.6, -3.4), ("Pulang Pisau, Central Kalimantan", 114.2, -2.9),
             ("Ketapang, West Kalimantan", 110.4, -1.8), ("Musi Banyuasin, South Sumatra", 104.0, -2.4),
             ("Merauke, South Papua", 140.4, -8.1), ("Kapuas, Central Kalimantan", 114.4, -2.2), ("Pelalawan, Riau", 102.2, 0.2),
             ("Muaro Jambi, Jambi", 103.9, -1.7), ("Kubu Raya, West Kalimantan", 109.6, -0.4), ("Paser, East Kalimantan", 116.1, -1.8),
             ("Sumba Timur, East Nusa Tenggara", 120.3, -9.9), ("Bengkalis, Riau", 102.0, 1.3)]
    fires = []
    for place, lon, lat in spots:
        n = int(rng.lognormvariate(3.2, 1.1))
        lon, lat = lon + rng.uniform(-.3, .3), lat + rng.uniform(-.3, .3)
        size = n * 100 * rng.uniform(.5, 1)
        forest = size * rng.uniform(.1, .6)
        radd = forest * rng.uniform(.05, .25)
        d0 = s + timedelta(days=rng.randint(0, max(0, (e - s).days)))
        d1 = min(e, d0 + timedelta(days=rng.randint(0, 12)))
        k = 0.02 * math.sqrt(size / 100)
        fires.append({"id": f"fire-{lat:.3f}-{lon:.3f}-{s}", "lon": lon, "lat": lat, "place": place, "hotspots": n,
                      "first": d0.isoformat(), "last": d1.isoformat(), "days": (d1 - d0).days + 1, "size_ha": size, "forest_ha": forest,
                      "trees_lost_ha": radd, "trees_lost": round(radd * TREES_PER_HA), "stock_tc": forest * 95, "stock_co2e": forest * 95 * CO2,
                      "bbox": [lon - k, lat - k, lon + k, lat + k],
                      "geometry": {"type": "Polygon", "coordinates": [[[lon - k, lat - k], [lon + k, lat - k], [lon + k, lat + k], [lon - k, lat + k], [lon - k, lat - k]]]}})
    fires.sort(key=lambda x: -x["hotspots"])
    days = (e - s).days + 1
    step = 1 if days <= 62 else 7
    series, d = [], s
    while d <= e:
        b = min(e, d + timedelta(days=step - 1))
        series.append({"date": d.isoformat(), "end": b.isoformat(), "bin": "day" if step == 1 else "week", "hotspots": int(rng.uniform(50, 900) * step)})
        d += timedelta(days=step)
    return {"start": s.isoformat(), "end": e.isoformat(), "fires": fires, "totals": _fire_totals(fires), "series": series,
            "layer": None, "trees_per_ha": TREES_PER_HA, "simulated": True, "sources": []}


def _sim_fire_analyze(f: dict, s: date, e: date, wait: float = 6) -> dict:
    time.sleep(wait)                       # development mode: let the scan animation be seen
    rng = random.Random(f.get("id", ""))
    lon, lat = float(f["lon"]), float(f["lat"])
    area = float(f.get("size_ha") or 3000)
    rows, killed = [], 0.0
    for c, w in zip(SEVERITY, (.38, .3, .2, .12)):
        a = area * w
        cs = a * rng.uniform(40, 120) * C_FRAC
        rows.append({**c, "area_ha": a, "forest_ha": a * .45, "stock_tc": cs, "killed_tc": cs * c["mortality"]})
        killed += cs * c["mortality"]
    series = [{"date": (s + timedelta(days=i)).isoformat(), "end": (s + timedelta(days=i)).isoformat(), "bin": "day", "hotspots": int(rng.uniform(0, 30))}
              for i in range(min(40, (e - s).days + 1))]
    # an illustrative plume drifting north-west
    frames, track = [], []
    for h in (1, 3, 6, 12, 24, 48, 72):
        cx, cy = lon - 0.035 * h, lat + 0.012 * h
        spread = 0.02 + 0.012 * h
        pts = [[cx + rng.gauss(0, spread), cy + rng.gauss(0, spread * .6), rng.randint(0, 1)] for _ in range(220)]
        cells = []
        for _ in range(40):
            x, y = cx + rng.gauss(0, spread), cy + rng.gauss(0, spread * .6)
            d = spread / 3
            cells.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]},
                          "properties": {"t": round(rng.uniform(1, 50), 1), "ppm": round(rng.uniform(.01, 2) / (1 + h / 6), 3)}})
        frames.append({"h": h, "mass_t": round(killed * .26 * CO2 * min(1, h / 6), 1), "cells": {"type": "FeatureCollection", "features": cells},
                       "centre": [round(cx, 4), round(cy, 4)], "dist_km": round(math.hypot(.035 * h, .012 * h) * 111, 1), "bearing": 290, "toward": "WNW",
                       "spread_km": round(spread * 111, 1), "far_km": round(spread * 111 * 2.5, 1), "area_km2": round((spread * 222) ** 2),
                       "peak_ppm": round(2 / (1 + h / 6), 3), "sea_pct": min(80, h), "cities": [{"name": "Palangka Raya", "t": 120.0, "lon": 113.92, "lat": -2.21}] if h in (6, 12) else [],
                       "points": pts})
    for h in range(0, 73, 3):
        track.append([round(lon - 0.035 * h, 4), round(lat + 0.012 * h, 4), h])
    plume = {"frames": frames, "track": track, "cell_deg": .05, "start": f"{e}T05:00:00+00:00", "source": "illustrative wind (development mode)",
             "synthetic": True, "sinks": {"atmosphere": .46, "ocean": .25, "land": .29}, "t_co2": killed * .26 * CO2}
    return {"id": f.get("id"), "lon": lon, "lat": lat, "start": s.isoformat(), "end": e.isoformat(), "place": f.get("place", ""),
            "pre_window": [(s - timedelta(days=120)).isoformat(), (s - timedelta(days=1)).isoformat()], "post_window": [(e + timedelta(days=1)).isoformat(), (e + timedelta(days=60)).isoformat()],
            "images": {"pre": 14, "post": 5, "radar": 9}, "severity_source": "sentinel-2", "severity_classes": SEVERITY, "fate": FATE, "trees_per_ha": TREES_PER_HA,
            "area_ha": area * 1.8, "forest_ha": area * .5, "stock_tc": area * 1.8 * 70 * C_FRAC, "hotspot_ha": area, "trees_lost_ha": area * .08,
            "trees_lost": round(area * .08 * TREES_PER_HA), "radd_carbon_tc": area * .08 * 150 * C_FRAC, "agb_mg_ha": 82.0,
            "severity": rows, "burned_ha": area, "burned_forest_ha": area * .45, "burned_stock_tc": sum(r["stock_tc"] for r in rows),
            "killed_tc": killed, "killed_co2e": killed * CO2, "released_now_tc": killed * .26, "released_now_co2e": killed * .26 * CO2,
            "trees_killed_est": round(sum(r["forest_ha"] * r["mortality"] for r in rows) * TREES_PER_HA),
            "emissions": [{"years": y, "share": sh, "tc": killed * sh, "co2e": killed * sh * CO2} for y, sh in FATE],
            "series": series, "pictures": {}, "overlays": {}, "unburned_ha": area * .8,
            "box": [lon - .12, lat - .09, lon + .12, lat + .09],
            "hotspot_points": [[round(lon - .05 + .018 * d + rng.gauss(0, .012), 5), round(lat - .03 + .011 * d + rng.gauss(0, .009), 5),
                                (s + timedelta(days=min(d, max(0, (e - s).days)))).isoformat(), rng.randint(300, 360)]
                               for d in range(5) for _ in range(18 + 6 * d)], "dnbr_mean": 0.21, "plume": plume, "simulated": True,
            "method": "Simulated numbers (development mode).", "sources": []}


def _sim_fire_ml(f: dict, s: date, e: date) -> dict:
    time.sleep(6)
    a = _sim_fire_analyze(f, s, e, wait=0)
    ml = a["burned_ha"] * 1.07
    before = a["burned_stock_tc"] * 1.07
    killed = a["killed_tc"] * 1.05
    return {"ml_tile": None, "picture": None, "steps": {}, "conv": {"signal": "dNBR (burn ratio change)", "range": [-0.1, 0.6], "kernels": ["3x3 mean", "7x7 mean", "Sobel edge (x, y)", "5x5 texture (std. dev.)", "Laplacian 8"]},
            "model": "Convolution features + random forest, 80 trees (Earth Engine)",
            "features": list(ML_FEATURES.values()),
            "importance": sorted(({"feature": ML_FEATURES[k], "share": w} for k, w in zip(["dNBR", "conv_mean7", "conv_edge", "p_B12", "conv_tex", "dNDMI", "p_B8", "conv_mean3", "dNDVI", "conv_lap", "p_B11", "dVH", "NBR_pre", "p_B4", "VV_post"], [.17, .13, .11, .09, .08, .07, .06, .06, .05, .04, .04, .03, .03, .02, .02])), key=lambda x: -x["share"]),
            "accuracy": 0.934, "kappa": 0.867, "confusion": [[131, 9], [10, 126]], "n_train": 624, "n_test": 276,
            "labels": "burned = NASA FIRMS hotspot pixel with dNBR > 0.2; not burned = more than 2 km from any hotspot with dNBR < 0.08",
            "burned_ha": ml, "burned_forest_ha": ml * .44, "compare": {"ml_ha": ml, "dnbr_ha": a["burned_ha"], "hotspot_ha": a["hotspot_ha"], "agree_ha": ml * .7},
            "carbon": {"before_tc": before, "burned_now_tc": killed * .26, "lost_tc": killed, "left_tc": before - killed, "before_co2e": before * CO2,
                       "burned_now_co2e": killed * .26 * CO2, "lost_co2e": killed * CO2, "lost_share": killed / before, "cars_year": killed * CO2 / 4.6},
            "severity_source": "sentinel-2", "images": {"pre": 14, "post": 5, "rpre": 4, "rpost": 5}, "simulated": True,
            "classes": {"train": {"0": 316, "1": 308}, "test": {"0": 140, "1": 136}},
            "models": (ms := [{"id": i, "name": nm, "detail": d, "accuracy": ac, "kappa": kp, "burned_ha": ml * k, "before_tc": before * k, "lost_tc": killed * k * kk}
                              for i, nm, d, ac, kp, k, kk in [("rf", "Random forest", "80 trees, each on a random part of the pixels and features", .934, .867, 1, 1),
                                                               ("gbt", "Gradient boosting", "60 small trees, each one fixing the last one's mistakes", .927, .854, 1.04, 1.03),
                                                               ("cart", "Single decision tree", "one tree, at most 64 leaves", .891, .782, 1.11, 1.09),
                                                               ("rule", "Burn-ratio rule (no learning)", "dNBR above 0.1, the USGS rule", .842, .684, .93, .95)]]),
            "ensemble": _ensemble(ms), "fates": carbon_fates(before, killed)}


def _sim_palm_national() -> dict:
    rng = random.Random(7)
    provs = [("Riau", 101.8, 0.5), ("Kalimantan Barat", 111.0, -0.2), ("Kalimantan Tengah", 113.4, -1.6), ("Sumatera Utara", 99.1, 2.1),
             ("Sumatera Selatan", 104.2, -3.3), ("Jambi", 102.9, -1.6), ("Kalimantan Timur", 116.4, 0.5), ("Aceh", 96.7, 4.4),
             ("Papua Selatan", 140.0, -7.5), ("Sulawesi Barat", 119.3, -2.0)]
    rows = [{"name": n, "lon": lo, "lat": la, "palm_ha": rng.uniform(1e5, 3e6), "new_ha": rng.uniform(5e3, 2e5)} for n, lo, la in provs]
    rows.sort(key=lambda x: -x["palm_ha"])
    p = sum(r["palm_ha"] for r in rows)
    return {"palm_ha": p, "new_ha": sum(r["new_ha"] for r in rows), "industrial_2019_ha": p * .52, "smallholder_2019_ha": p * .4, "year": 2024,
            "provinces": rows, "carbon_t_c": {k: p * v for k, v in PALM_TC_HA.items()}, "grid_m": 500, "simulated": True, "sources": []}


def _sim_palm_points() -> dict:
    rng = random.Random(3)
    nat = _sim_palm_national()
    tot = sum(p["palm_ha"] for p in nat["provinces"])
    pts = []
    for p in nat["provinces"]:
        n = int(5000 * p["palm_ha"] / tot)
        for _ in range(n):
            a, r = rng.uniform(0, 6.283), abs(rng.gauss(0, .55)) + rng.random() * .15
            pts.append([round(p["lon"] + r * math.cos(a) * 1.3, 3), round(p["lat"] + r * math.sin(a), 3), 2 if rng.random() < p["new_ha"] / p["palm_ha"] * 2.5 else 1])
    return {"points": pts, "year": 2024, "simulated": True}


def _sim_palm_detect(lon: float, lat: float, r: float) -> dict:
    rng = random.Random(f"{lon:.3f}{lat:.3f}{r}")
    area = math.pi * r * r * 100
    ind, sm, new = area * rng.uniform(0, .35), area * rng.uniform(0, .25), area * rng.uniform(0, .06)
    palm = ind + sm + new
    return {"lon": lon, "lat": lat, "radius_km": r, "year": 2024, "area_ha": area, "land_ha": area * .95, "palm_ha": palm, "new_ha": new,
            "established_ha": palm - new, "industrial_ha": ind, "smallholder_ha": sm, "forest_ha": area * rng.uniform(.05, .4),
            "palm_share": palm / (area * .95), "place": "", "simulated": True,
            "age_bands": [{"id": k, "ha": palm * w} for k, w in (("a0", .34), ("a1", .29), ("a2", .25), ("a3", .12))],
            "agree": {"both_ha": (ind + sm) * .86, "only_now_ha": palm - (ind + sm) * .86, "only_2019_ha": (ind + sm) * .09}}


def _sim_palm_signals(lon: float, lat: float, r: float) -> dict:
    rng = random.Random(f"sg{lon:.3f}{lat:.3f}")
    j = lambda x, d: x + rng.uniform(-d, d)  # noqa: E731
    sig = [{"id": "vhvv", "name": "Radar VH − VV", "unit": "dB", "palm": j(-7.4, .4), "other": j(-6.0, .4)},
           {"id": "vhsd", "name": "Radar texture (VH spread)", "unit": "dB", "palm": j(1.1, .15), "other": j(1.6, .2)},
           {"id": "ndvi", "name": "Greenness (NDVI)", "unit": "", "palm": j(.78, .03), "other": j(.66, .05)},
           {"id": "ndmi", "name": "Leaf water (NDMI)", "unit": "", "palm": j(.31, .03), "other": j(.22, .04)},
           {"id": "tex", "name": "Canopy texture (near-infrared spread)", "unit": "", "palm": j(.045, .006), "other": j(.072, .01)}]
    raw = [rng.uniform(.5, 1) * (3.2 if i == 0 else 1.0 if i < 3 else .35 if i < 6 else .5 + (i - 5) * .55) for i in range(10)]
    t = sum(raw)
    return {"lon": lon, "lat": lat, "radius_km": r, "core_km": min(r, 5.0), "signals": sig, "pixels": {"palm": 61000, "other": 120000},
            "prob_hist": [{"lo": i / 10, "share": v / t} for i, v in enumerate(raw)], "threshold": 0.6, "model_year": 2024,
            "window": ["2025-11-01", "2026-11-01"], "simulated": True, "sources": []}


def _sim_palm_analyze(lon: float, lat: float, r: float) -> dict:
    b = _sim_palm_detect(lon, lat, r)
    cl = b["palm_ha"] * .3
    return {**b, "palm_agb_mg_ha": 48.0, "forest_agb_mg_ha": 180.0, "palm_height_m": 11.5, "carbon_now_tc": b["palm_ha"] * 48 * C_FRAC,
            "carbon_now_co2e": b["palm_ha"] * 48 * C_FRAC * CO2, "carbon_avg_tc": {k: b["palm_ha"] * v for k, v in PALM_TC_HA.items()},
            "palm_tc_ha": PALM_TC_HA, "young_uptake_tc_yr": b["new_ha"] * PALM_UPTAKE, "palm_uptake": PALM_UPTAKE, "cleared_ha": cl,
            "carbon_debt_tc": cl * 180 * C_FRAC, "cleared_by_year": [{"year": y, "ha": cl / 24} for y in range(2001, 2025)],
            "pictures": {}, "method": "Simulated numbers (development mode).", "sources": []}
