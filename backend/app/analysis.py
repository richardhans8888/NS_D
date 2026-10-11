"""Everything that actually asks Earth Engine for numbers or map tiles."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

import ee

from . import cache, config, datasets as D, ee_client
from . import cases as C

GEDI_PALETTE = ["#8B5A2B", "#E8C547", "#9FD356", "#15803D"]
NDVI_PALETTE = ["#7c2d12", "#d97706", "#fde68a", "#86efac", "#15803d", "#064e3b"]
WC_CLASSES = [10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]
WC_PALETTE = ["#006400", "#ffbb22", "#ffff4c", "#f096ff", "#fa0000", "#b4b4b4",
              "#f0f0f0", "#0064c8", "#0096a0", "#00cf75", "#fae6a0"]

_tiles = cache.TTLMemo(ttl_s=3 * 3600)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def geom(c: C.Case, box_km: float) -> ee.Geometry:
    return ee.Geometry.Rectangle(C.bounds(c, box_km), None, False)


# ------------------------------------------------------------------ GEDI

def gedi(g: ee.Geometry | None = None) -> ee.ImageCollection:
    col = ee.ImageCollection(D.GEDI_L4A)
    if g is not None:
        col = col.filterBounds(g)
    return col.map(lambda im: im.updateMask(im.select("l4_quality_flag").eq(1))
                                .updateMask(im.select("degrade_flag").eq(0))
                                .select("agbd"))


def _never_empty(col: ee.ImageCollection) -> ee.ImageCollection:
    """Add one fully masked image so count()/sum() still return an 'agbd' band
    when a date filter leaves the collection empty."""
    blank = ee.Image.constant(0).toFloat().rename("agbd").updateMask(ee.Image.constant(0))
    return col.merge(ee.ImageCollection([blank]))


def gedi_last_date() -> str:
    hit = cache.get("gedi_end", {"asset": D.GEDI_L4A, "day": date.today().isoformat()})
    if hit:
        return hit["date"]
    ee_client.require()
    d = ee.Date(ee.ImageCollection(D.GEDI_L4A).aggregate_max("system:time_start")).format("YYYY-MM-dd").getInfo()
    cache.put("gedi_end", {"asset": D.GEDI_L4A, "day": date.today().isoformat()}, {"date": d})
    return d


def gedi_end_date() -> date:
    try:
        return date.fromisoformat(gedi_last_date())
    except Exception:  # noqa: BLE001
        return C.GEDI_END_DEFAULT


def tier(n: int | None) -> str:
    if n is None:
        return "unknown"
    if n > 50_000:
        return "excellent"
    if n >= 5_000:
        return "workable"
    if n >= 1_000:
        return "tight"
    return "drop"


TIER_ADVICE = {
    "excellent": "Use this case.",
    "workable": "Usable. Expect wider confidence intervals.",
    "tight": "Enlarge the box to 60 or 80 km and re-run.",
    "drop": "Drop the case, or use ESA CCI labels.",
    "unknown": "",
}


def footprint_stats(c: C.Case, box_km: float = config.BOX_KM_DEFAULT, refresh: bool = False) -> dict:
    """Usable GEDI L4A footprints in the box (quality_flag=1, degrade_flag=0),
    split before/after the event, plus the per-footprint mean AGBD."""
    params = {"case": c.id, "box_km": box_km}
    if not refresh and (hit := cache.get("footprints", params)):
        return hit

    ee_client.require()
    t0 = time.time()
    g = geom(c, box_km)
    col = gedi(g)
    bands = [
        _never_empty(col).count().rename("n_all"),
        _never_empty(col).sum().rename("agbd_sum"),
    ]
    d = c.event_date
    split = bool(d and d > C.GEDI_START)
    if split:
        bands += [
            _never_empty(col.filterDate("2019-01-01", d.isoformat())).count().rename("n_pre"),
            _never_empty(col.filterDate(d.isoformat(), "2100-01-01")).count().rename("n_post"),
        ]
    r = ee.Image.cat(bands).reduceRegion(
        reducer=ee.Reducer.sum(), geometry=g, scale=25,
        maxPixels=1e10, tileScale=4,
    ).getInfo()

    n_all = int(round(r.get("n_all") or 0))
    agbd_sum = r.get("agbd_sum") or 0
    if split:
        n_pre, n_post = int(round(r.get("n_pre") or 0)), int(round(r.get("n_post") or 0))
    elif d:  # event before GEDI started
        n_pre, n_post = 0, n_all
    else:
        n_pre = n_post = None

    t = tier(n_all)
    out = {
        "case": c.id, "type": c.type, "name": c.name, "box_km": box_km,
        "footprints": n_all, "footprints_pre_event": n_pre, "footprints_post_event": n_post,
        "mean_agbd_mg_ha": round(agbd_sum / n_all, 1) if n_all else None,
        "tier": t, "advice": TIER_ADVICE[t],
        "flags": C.flags(c, gedi_end_date()),
        "computed_at": _now(), "seconds": round(time.time() - t0, 1),
        "ee_project": config.EE_PROJECT,
    }
    return cache.put("footprints", params, out)


# ------------------------------------------------------------------ optical / radar

def s2(g: ee.Geometry, start: str, end: str, cloud_mask: bool = True) -> ee.ImageCollection:
    """Sentinel-2, surface reflectance where it exists, top-of-atmosphere otherwise.
    cloud_mask=False keeps ash and haze in the picture, which is the point of
    the Type A tests: Cloud Score+ can delete the very corruption you are measuring."""
    sr = ee.ImageCollection(D.S2_SR).filterBounds(g).filterDate(start, end)
    toa = ee.ImageCollection(D.S2_TOA).filterBounds(g).filterDate(start, end)
    col = ee.ImageCollection(ee.Algorithms.If(sr.size().gt(0), sr, toa))
    if cloud_mask:
        col = col.linkCollection(ee.ImageCollection(D.CS_PLUS), ["cs"]).map(
            lambda im: im.updateMask(im.select("cs").gte(config.CS_PLUS_THRESHOLD)))
    return col.select(["B2", "B3", "B4", "B8", "B11", "B12"])


def s1(g: ee.Geometry, start: str, end: str) -> ee.ImageCollection:
    return (ee.ImageCollection(D.S1_GRD).filterBounds(g).filterDate(start, end)
            .filter(ee.Filter.eq("instrumentMode", "IW"))
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
            .select(["VV", "VH"]))


def ndvi(img: ee.Image) -> ee.Image:
    return img.normalizedDifference(["B8", "B4"]).rename("ndvi")


# ------------------------------------------------------------------ map layers

def _layer_specs(c: C.Case, box_km: float) -> list[dict]:
    g = geom(c, box_km)
    w = C.windows(c)
    rgb = {"bands": ["B4", "B3", "B2"], "min": 0, "max": 2500, "gamma": 1.3}
    specs = [{
        "key": "gedi", "group": "Labels", "window": None,
        "label": "GEDI L4A biomass, Mg/ha (dilated for visibility)",
        "image": gedi(g).mean().focalMax(2).clip(g),
        "vis": {"min": 0, "max": 400, "palette": GEDI_PALETTE},
        "legend": {"min": 0, "max": 400, "unit": "Mg/ha", "palette": GEDI_PALETTE},
    }]
    for name in ("before", "during", "after", "control"):
        win = w.get(name)
        if not win:
            continue
        s, e = win["start"], win["end"]
        specs.append({"key": f"s2_{name}", "group": "Sentinel-2", "window": win,
                      "label": f"True colour · {win['label']} (cloud-masked)",
                      "image": s2(g, s, e).median().clip(g), "vis": rgb})
        if name == "during":
            specs.append({"key": "s2_during_raw", "group": "Sentinel-2", "window": win,
                          "label": f"True colour · {win['label']} (raw, keeps ash/haze)",
                          "image": s2(g, s, e, cloud_mask=False).median().clip(g), "vis": rgb})
        if name in ("before", "during", "after"):
            specs.append({"key": f"ndvi_{name}", "group": "Sentinel-2", "window": win,
                          "label": f"NDVI · {win['label']}" + (" (raw)" if name == "during" else ""),
                          "image": ndvi(s2(g, s, e, cloud_mask=(name != "during")).median()).clip(g),
                          "vis": {"min": 0, "max": 0.9, "palette": NDVI_PALETTE},
                          "legend": {"min": 0, "max": 0.9, "unit": "NDVI", "palette": NDVI_PALETTE}})
            specs.append({"key": f"s1_{name}", "group": "Sentinel-1", "window": win,
                          "label": f"Radar VH (dB) · {win['label']}",
                          "image": s1(g, s, e).select("VH").mean().clip(g),
                          "vis": {"min": -25, "max": -10},
                          "legend": {"min": -25, "max": -10, "unit": "dB", "palette": ["#000000", "#ffffff"]}})

    hansen_id = D.resolve("Hansen forest change")
    if hansen_id:
        ly = ee.Image(hansen_id).select("lossyear")
        specs.append({"key": "hansen", "group": "Reference", "window": None,
                      "label": "Hansen forest loss 2019+ (yellow → red = later)",
                      "image": ly.updateMask(ly.gte(19)).clip(g),
                      "vis": {"min": 19, "max": 24, "palette": ["#ffe08a", "#f59e0b", "#dc2626"]}})
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    specs.append({"key": "worldcover", "group": "Reference", "window": None,
                  "label": "ESA WorldCover 2021 land cover",
                  "image": wc.remap(WC_CLASSES, list(range(len(WC_CLASSES)))).clip(g),
                  "vis": {"min": 0, "max": len(WC_CLASSES) - 1, "palette": WC_PALETTE}})
    return specs


def _tile_url(img: ee.Image, vis: dict) -> str:
    return img.getMapId(vis)["tile_fetcher"].url_format


def layers(c: C.Case, box_km: float = config.BOX_KM_DEFAULT) -> dict:
    key = (c.id, box_km)
    if hit := _tiles.get(key):
        return hit
    ee_client.require()
    specs = _layer_specs(c, box_km)

    def build(spec):
        try:
            return {"url": _tile_url(spec["image"], spec["vis"]), "error": None}
        except Exception as e:  # noqa: BLE001
            return {"url": None, "error": str(e)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(build, specs))

    out = {"case": c.id, "box_km": box_km, "bounds": C.bounds(c, box_km), "created_at": _now(), "layers": []}
    for spec, res in zip(specs, results):
        out["layers"].append({k: spec.get(k) for k in ("key", "label", "group", "window", "legend")} | res)
    return _tiles.put(key, out)


# ------------------------------------------------------------------ time series

def _ts_range(c: C.Case) -> tuple[date, date]:
    d, today = c.event_date, date.today()
    if c.event_kind == "continuous":
        s, e = date(2024, 1, 1), date(2025, 1, 1)
    elif c.event_kind == "ongoing":
        s, e = date(2019, 1, 1), date(2025, 1, 1)
    else:
        s = date(d.year - 1, d.month, 1)
        e = date(d.year + (d.month + 6 - 1) // 12, (d.month + 6 - 1) % 12 + 1, 1)
    return s, min(e, today)


def timeseries(c: C.Case, core_km: float = 5, refresh: bool = False) -> dict:
    """Monthly NDVI (cloud-masked and raw) and Sentinel-1 VH over a small core box
    around the case point. This is the raw signal the models will see."""
    s, e = _ts_range(c)
    params = {"case": c.id, "core_km": core_km, "start": s.isoformat(), "end": e.isoformat()}
    if not refresh and (hit := cache.get("timeseries", params)):
        return hit

    ee_client.require()
    t0 = time.time()
    g = geom(c, core_km)
    n_months = (e.year - s.year) * 12 + (e.month - s.month)
    start = ee.Date(s.isoformat())

    def month(i):
        m0 = start.advance(i, "month")
        m1 = m0.advance(1, "month")
        clean = s2(g, m0, m1)
        raw = s2(g, m0, m1, cloud_mask=False)
        rad = s1(g, m0, m1)

        def mean_of(col, fn, band):
            return ee.Algorithms.If(
                col.size().gt(0),
                fn(col).reduceRegion(ee.Reducer.mean(), g, 60, maxPixels=1e9, bestEffort=True).get(band),
                None)

        return ee.Feature(None, {
            "month": m0.format("YYYY-MM"),
            "ndvi": mean_of(clean, lambda x: ndvi(x.median()), "ndvi"),
            "ndvi_raw": mean_of(raw, lambda x: ndvi(x.median()), "ndvi"),
            "vh_db": mean_of(rad, lambda x: x.select("VH").mean(), "VH"),
            "vv_db": mean_of(rad, lambda x: x.select("VV").mean(), "VV"),
            "n_s2": raw.size(), "n_s1": rad.size(),
        })

    fc = ee.FeatureCollection(ee.List.sequence(0, max(n_months - 1, 0)).map(month))
    rows = [f["properties"] for f in fc.getInfo()["features"]]
    for r in rows:
        for k in ("ndvi", "ndvi_raw", "vh_db", "vv_db"):
            if r.get(k) is not None:
                r[k] = round(r[k], 4)
    out = {"case": c.id, "core_km": core_km, "start": s.isoformat(), "end": e.isoformat(),
           "event": c.event, "rows": rows, "computed_at": _now(), "seconds": round(time.time() - t0, 1)}
    return cache.put("timeseries", params, out)
