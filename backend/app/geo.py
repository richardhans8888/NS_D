"""Earth Engine analysis of an arbitrary project area (drawn, uploaded or a case box).

Every number here comes from a public dataset; nothing is invented. Where a
method choice matters (carbon fraction, design effect, thresholds) it is a
named constant and is written into the run's provenance.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import ee

from . import config, datasets as D
from .analysis import GEDI_PALETTE, NDVI_PALETTE, WC_CLASSES, ndvi, s1, s2

# ------------------------------------------------------------------ constants
GROUPS = [  # key, label, colour
    ("forest", "Forest", "#1f7a3f"),
    ("mangrove", "Mangrove", "#0f766e"),
    ("vegetated", "Vegetated land", "#9bc53d"),
    ("water", "Water", "#2f6fdf"),
    ("land", "Land", "#a0703a"),
]
KEYS = [g[0] for g in GROUPS]
GREEN = {"forest", "mangrove", "vegetated"}      # only these are analysed
GREEN_CODES = [0, 1, 2]
MIN_UNIT_HA = 0.05
MAX_UNITS = 250
# Dynamic World labels: 0 water 1 trees 2 grass 3 flooded_veg 4 crops 5 shrub 6 built 7 bare 8 snow
DW_TO_GROUP = [3, 0, 2, 2, 2, 2, 4, 4, 4]
# ESA WorldCover classes (WC_CLASSES order) -> group
WC_TO_GROUP = [0, 2, 2, 2, 4, 4, 4, 3, 2, 1, 2]

from .constants import CARBON_FRACTION, CO2_PER_C, ROOT_SHOOT, Z90  # noqa: E402  (shared constants)
DESIGN_EFFECT = 4.0               # GEDI footprints along a track are autocorrelated
MIN_FOOTPRINTS = 10
NEIGHBOURHOOD_M = 5000
DISTURB_NDVI = -0.10
DISTURB_VH_DB = -1.5
ETH_CANOPY = "users/nlang/ETH_GlobalCanopyHeight_2020_10m_v1"
SOILGRIDS = "projects/soilgrids-isric/{}_mean"
DYNAMIC_WORLD = "GOOGLE/DYNAMICWORLD/V1"
DW_BANDS = ["water", "trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub", "built", "bare", "snow_and_ice"]
ERA5_MONTHLY = "ECMWF/ERA5_LAND/MONTHLY_AGGR"


# ------------------------------------------------------------------ geometry (no EE needed)

def rings(geom: dict) -> list[list[list[float]]]:
    t = geom.get("type")
    if t == "Polygon":
        return [geom["coordinates"][0]]
    if t == "MultiPolygon":
        return [p[0] for p in geom["coordinates"]]
    raise ValueError("Project area must be a Polygon or MultiPolygon.")


def polygons(geom: dict) -> list[list[list[list[float]]]]:
    """Every polygon as [outer ring, hole, hole, ...]."""
    t = geom.get("type")
    if t == "Polygon":
        return [geom["coordinates"]]
    if t == "MultiPolygon":
        return list(geom["coordinates"])
    raise ValueError("Project area must be a Polygon or MultiPolygon.")


_A, _F = 6_378_137.0, 1 / 298.257223563          # WGS84
_E2 = _F * (2 - _F)
_E = math.sqrt(_E2)


def _q(phi: float) -> float:
    sp = math.sin(phi)
    return (1 - _E2) * (sp / (1 - _E2 * sp * sp) - math.log((1 - _E * sp) / (1 + _E * sp)) / (2 * _E))


_QP = _q(math.pi / 2)
_RQ = _A * math.sqrt(_QP / 2)                     # authalic radius, 6,371,007 m


def _ring_m2(ring: list[list[float]]) -> float:
    """Ring area on the WGS84 ellipsoid: latitudes mapped to authalic latitude (an equal-area map onto a sphere),
    then the spherical polygon formula (Chamberlain & Duquette 2007). Matches GeographicLib to about 0.01 %."""
    s = 0.0
    for i in range(len(ring) - 1):
        lon1, lon2 = math.radians(ring[i][0]), math.radians(ring[i + 1][0])
        b1 = math.asin(max(-1.0, min(1.0, _q(math.radians(ring[i][1])) / _QP)))
        b2 = math.asin(max(-1.0, min(1.0, _q(math.radians(ring[i + 1][1])) / _QP)))
        s += (lon2 - lon1) * (2 + math.sin(b1) + math.sin(b2))
    return abs(s) * _RQ * _RQ / 2


def area_ha(geom: dict) -> float:
    """Area on the WGS84 ellipsoid, with holes subtracted (Earth Engine also measures on the ellipsoid)."""
    total = 0.0
    for poly in polygons(geom):
        total += _ring_m2(poly[0]) - sum(_ring_m2(h) for h in poly[1:])
    return max(total, 0.0) / 1e4


def centroid(geom: dict) -> list[float]:
    """Area-weighted centroid of the outer rings (shoelace in a local equal-scale projection)."""
    sx = sy = sa = 0.0
    for poly in polygons(geom):
        ring = poly[0]
        lat0 = sum(p[1] for p in ring) / len(ring)
        k = math.cos(math.radians(lat0))
        for i in range(len(ring) - 1):
            x1, y1, x2, y2 = ring[i][0] * k, ring[i][1], ring[i + 1][0] * k, ring[i + 1][1]
            c = x1 * y2 - x2 * y1
            sa += c; sx += (x1 + x2) * c / k; sy += (y1 + y2) * c
    if abs(sa) < 1e-15:
        pts = [p for r in rings(geom) for p in r[:-1]]
        return [round(sum(p[0] for p in pts) / len(pts), 5), round(sum(p[1] for p in pts) / len(pts), 5)]
    return [round(sx / (3 * sa), 5), round(sy / (3 * sa), 5)]


def n_vertices(geom: dict) -> int:
    return sum(len(r) - 1 for r in rings(geom))


def validate(geom: dict) -> dict:
    if not isinstance(geom, dict):
        raise ValueError("Missing project area.")
    if geom.get("type") == "Feature":
        geom = geom["geometry"]
    a = area_ha(geom)
    if a < 0.05:
        raise ValueError("The area is too small (under 0.05 ha).")
    if a > config.MAX_AREA_HA:
        raise ValueError(f"The area is {a:,.0f} ha. The limit is {config.MAX_AREA_HA:,.0f} ha per run; split it up.")
    return geom


def scale_for(ha: float) -> int:
    return 10 if ha < 2_000 else 20 if ha < 20_000 else 30 if ha < 200_000 else 60


def to_ee(geom: dict) -> ee.Geometry:
    return ee.Geometry(geom, None, False)


# ------------------------------------------------------------------ windows

def iso(d: date) -> str:
    return d.isoformat()


def default_params(today: date | None = None) -> dict:
    t = today or date.today()
    recent = (t - timedelta(days=60), t)
    return {
        "landcover": {"start": iso(t - timedelta(days=180)), "end": iso(t), "label": "Last 6 months"},
        "recent": {"start": iso(recent[0]), "end": iso(recent[1]), "label": "Last 60 days"},
        "baseline": {"start": iso(recent[0].replace(year=recent[0].year - 1)),
                     "end": iso(recent[1].replace(year=recent[1].year - 1)), "label": "Same window, last year"},
        "series": {"start": iso(date(t.year - 2, t.month, 1)), "end": iso(t), "label": "Last 24 months"},
    }


# ------------------------------------------------------------------ land cover

def landcover_image(g: ee.Geometry, start: str, end: str) -> tuple[ee.Image, ee.Number]:
    dw = ee.ImageCollection(DYNAMIC_WORLD).filterBounds(g).filterDate(start, end).select("label")
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    wc_grp = wc.remap(WC_CLASSES, WC_TO_GROUP).rename("g")
    dw_grp = dw.reduce(ee.Reducer.mode()).remap(list(range(9)), DW_TO_GROUP).rename("g")
    grp = ee.Image(ee.Algorithms.If(dw.size().gt(0), dw_grp, wc_grp)).unmask(wc_grp)
    # WorldCover is the better mangrove map; DW calls mangrove "trees" or "flooded vegetation"
    grp = grp.where(wc.eq(95).And(grp.lte(2)), 1).rename("g").toByte()
    return grp, dw.size()


def landcover_stats(geom: dict, start: str, end: str, with_patches: bool = True) -> dict:
    g = to_ee(geom)
    ha = area_ha(geom)
    scale = scale_for(ha)
    grp, n_dw = landcover_image(g, start, end)

    areas = ee.Image.pixelArea().divide(1e4).addBands(grp).reduceRegion(
        ee.Reducer.sum().group(1, "g"), g, scale, maxPixels=1e11, tileScale=8, bestEffort=True).get("groups")

    clear = s2(g, start, end)
    idx = clear.median()
    spectral = ee.Image.cat([
        idx.normalizedDifference(["B8", "B4"]).rename("ndvi"),
        idx.normalizedDifference(["B3", "B8"]).rename("ndwi"),
    ]).reduceRegion(ee.Reducer.mean(), g, max(scale, 20), maxPixels=1e10, bestEffort=True)

    # what the Dynamic World network "believes" on average: mean per-class softmax probability, and top-1 confidence
    dwp = ee.ImageCollection(DYNAMIC_WORLD).filterBounds(g).filterDate(start, end).select(DW_BANDS).mean()
    dw_stats = dwp.addBands(dwp.reduce(ee.Reducer.max()).rename("top1")).reduceRegion(
        ee.Reducer.mean(), g, max(scale, 20), maxPixels=1e10, tileScale=8, bestEffort=True)
    payload = {"areas": areas, "n_dw": n_dw, "n_s2": clear.size(),
               "spectral": ee.Algorithms.If(clear.size().gt(0), spectral, None),
               "dw": ee.Algorithms.If(n_dw.gt(0), dw_stats, None)}

    vscale = max(scale, 20 if ha < 20_000 else 60)
    patches_on = with_patches and ha <= 60_000
    if patches_on:
        vec = grp.focalMode(1).clip(g).reduceToVectors(
            geometry=g, scale=vscale, geometryType="polygon", eightConnected=True,
            labelProperty="g", maxPixels=1e10, tileScale=8, bestEffort=True)
        vec = vec.map(lambda f: f.set("area_ha", f.geometry().area(vscale).divide(1e4)))
        vec = vec.filter(ee.Filter.gte("area_ha", 0.1))
        payload["counts"] = vec.aggregate_histogram("g")
        # every green unit (the analysis is split into these), plus the largest non-green patches for context
        green = vec.filter(ee.Filter.inList("g", GREEN_CODES)).filter(ee.Filter.gte("area_ha", MIN_UNIT_HA)) \
                   .sort("area_ha", False).limit(MAX_UNITS)
        other = ee.FeatureCollection([vec.filter(ee.Filter.eq("g", i)).sort("area_ha", False).limit(6) for i in (3, 4)]).flatten()
        patch_fc = green.merge(other).map(lambda f: f.setGeometry(f.geometry().simplify(vscale)))

    r = ee.Dictionary(payload).getInfo()
    patch_info = patch_fc.getInfo() if patches_on else {"features": []}

    by_code = {int(x["g"]): x["sum"] for x in (r.get("areas") or [])}
    total = sum(by_code.values()) or ha
    counts = {int(float(k)): v for k, v in (r.get("counts") or {}).items()}
    classes = []
    for i, (k, label, colour) in enumerate(GROUPS):
        a = by_code.get(i, 0.0)
        classes.append({"key": k, "label": label, "color": colour, "area_ha": round(a, 2),
                        "pct": round(100 * a / total, 1) if total else 0, "patches": counts.get(i, 0)})

    patches = []
    for n, f in enumerate(patch_info.get("features", [])):
        code = int(f["properties"]["g"])
        geo = f["geometry"]
        if geo.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        patches.append({"id": f"p{n}", "class": KEYS[code], "green": KEYS[code] in GREEN,
                        "area_ha": round(f["properties"]["area_ha"], 2),
                        "geometry": geo, "centroid": centroid(geo), "vertices": n_vertices(geo)})

    green_ha = sum(c["area_ha"] for c in classes if c["key"] in GREEN)
    units = [x for x in patches if x["green"]]
    sp = r.get("spectral") or {}
    return {
        "classes": classes, "total_ha": round(total, 2), "patches": patches,
        "green": {"area_ha": round(green_ha, 2), "pct": round(100 * green_ha / total, 1) if total else 0,
                  "units": sum(counts.get(i, 0) for i in GREEN_CODES), "units_outlined": len(units),
                  "units_ha": round(sum(x["area_ha"] for x in units), 2),
                  "excluded_ha": round(total - green_ha, 2)},
        "patches_note": None if patches_on else "Area too large to outline patches (over 60,000 ha).",
        "ndvi": round(sp["ndvi"], 3) if sp.get("ndvi") is not None else None,
        "ndwi": round(sp["ndwi"], 3) if sp.get("ndwi") is not None else None,
        "n_dynamic_world": r.get("n_dw"), "n_sentinel2": r.get("n_s2"),
        "model": dw_model_summary(r.get("dw"), r.get("n_dw"), scale, len(units), vscale if patches_on else None),
        "window": {"start": start, "end": end}, "scale_m": scale,
        "source": f"Dynamic World ({start} → {end}) · ESA WorldCover 2021 v200 (mangrove) · Sentinel-2 NDVI/NDWI",
    }


DW_LABELS = {"water": "Water", "trees": "Trees", "grass": "Grass", "flooded_vegetation": "Flooded vegetation", "crops": "Crops",
             "shrub_and_scrub": "Shrub & scrub", "built": "Built", "bare": "Bare", "snow_and_ice": "Snow & ice"}
DW_GREEN = {"trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub"}


def dw_model_summary(dw: dict | None, n_img, scale: int, n_units: int, vscale) -> dict:
    """How the green areas were detected, in numbers the interface can show."""
    probs = []
    for k in DW_BANDS:
        v = (dw or {}).get(k)
        probs.append({"key": k, "label": DW_LABELS[k], "p": round(v, 3) if v is not None else None, "green": k in DW_GREEN})
    return {
        "name": "Dynamic World V1", "type": "Fully convolutional neural network (semantic segmentation)",
        "input": "Sentinel-2 L1C, 9 spectral bands, 10 m", "output": "Per-pixel probability for 9 land-cover classes",
        "images": n_img, "probs": probs, "top1": round(dw["top1"], 3) if dw and dw.get("top1") is not None else None,
        "green_prob": round(sum(p["p"] or 0 for p in probs if p["green"]), 3) if dw else None,
        "steps": [
            "Collect every Sentinel-2 scene over the area in the window",
            "Dynamic World network scores each 10 m pixel in each scene (9 class probabilities)",
            "Take the most frequent label per pixel across all scenes (temporal mode)",
            "Group labels: trees -> forest; grass, crops, shrub, flooded vegetation -> vegetated; water; built and bare -> land",
            "ESA WorldCover mangrove class overrides trees on the coast",
            f"Vectorise connected green pixels at {vscale or scale} m; drop areas under {MIN_UNIT_HA} ha",
        ],
        "units": n_units, "scale_m": scale,
        "paper": "Brown et al. 2022, Scientific Data 9:251",
    }


# ------------------------------------------------------------------ biomass

def _gedi_full(g: ee.Geometry) -> ee.ImageCollection:
    return (ee.ImageCollection(D.GEDI_L4A).filterBounds(g)
            .map(lambda im: im.updateMask(im.select("l4_quality_flag").eq(1))
                              .updateMask(im.select("degrade_flag").eq(0))
                              .select(["agbd", "agbd_se"])))


def _gedi_sums(g: ee.Geometry) -> tuple[ee.Image, ee.Image, ee.Number]:
    """Per-pixel sums over every GEDI month: Σagbd, Σagbd², Σse², n (one image, one pass).
    A footprint pixel seen in k months contributes k samples, exactly as the per-month loop did."""
    col = _gedi_full(g)
    a = col.select("agbd")
    n = a.count().unmask(0)
    sums = ee.Image.cat([
        a.sum().rename("a"),
        a.map(lambda i: i.multiply(i)).sum().rename("a2"),
        col.select("agbd_se").map(lambda i: i.multiply(i)).sum().rename("se2"),
        n.rename("n"),
    ]).updateMask(n.gt(0))
    return sums, a.mean().rename("agbd"), col.size()


def _gedi_parse(out: dict, source: str) -> dict:
    acc = {i: [0.0, 0.0, 0.0, 0.0] for i in range(len(GROUPS))}
    for groups in out.get("groups_list") or [out.get("groups") or []]:
        for gr in groups or []:
            i = int(gr["g"])
            if i in acc:
                acc[i] = [x + y for x, y in zip(acc[i], gr["sum"])]
    hist = [0] * 24
    for h in out.get("hist_list") or [out.get("hist") or []]:
        for j, row in enumerate(h or []):
            hist[j] += row[1]
    return {"by_class": acc, "hist": [{"bin": j * 25, "count": int(c)} for j, c in enumerate(hist)],
            "months": out.get("months"), "source": source}


def gedi_by_class_composite(g: ee.Geometry, grp: ee.Image) -> dict:
    """One pass over per-pixel sums of every GEDI month (fast; one request)."""
    sums, mean, months = _gedi_sums(g)
    stack = sums.addBands(grp.rename("g"))
    r = stack.reduceRegion(ee.Reducer.sum().repeat(4).group(4, "g"), g, 25, maxPixels=1e12, tileScale=16)
    h = mean.reduceRegion(ee.Reducer.fixedHistogram(0, 600, 24), g, 25, maxPixels=1e12, tileScale=16)
    out = ee.Dictionary({"groups": r.get("groups"), "hist": h.get("agbd"), "months": months}).getInfo()
    return _gedi_parse(out, "GEDI L4A footprints (composite pass)")


def gedi_by_class_monthly(g: ee.Geometry, grp: ee.Image) -> dict:
    """One reduction per GEDI month on its native grid (slower, but each month keeps its own projection)."""
    def per(img):
        a, se = img.select("agbd"), img.select("agbd_se")
        stack = ee.Image.cat([a.rename("a"), a.multiply(a).rename("a2"), se.multiply(se).rename("se2"),
                              a.multiply(0).add(1).rename("n"), grp.rename("g")]).updateMask(a.mask())
        r = stack.reduceRegion(ee.Reducer.sum().repeat(4).group(4, "g"), g, 25, maxPixels=1e10, tileScale=16)
        h = a.reduceRegion(ee.Reducer.fixedHistogram(0, 600, 24), g, 25, maxPixels=1e10, tileScale=16)
        return ee.Feature(None, {"groups": r.get("groups"), "hist": h.get("agbd")})
    fc = ee.FeatureCollection(_gedi_full(g).map(per))
    out = ee.Dictionary({"groups_list": fc.aggregate_array("groups"), "hist_list": fc.aggregate_array("hist"),
                         "months": fc.size()}).getInfo()
    return _gedi_parse(out, "GEDI L4A footprints (per-month pass)")


def gedi_by_class(g: ee.Geometry, grp: ee.Image, ha: float | None = None) -> dict:
    """Footprint-level sums per land-cover class: n, Σagbd, Σagbd², Σse², plus a histogram.
    Fast composite pass first; if it sees no footprints, the per-month pass checks again (areas up to 30,000 ha)."""
    err = None
    try:
        r = gedi_by_class_composite(g, grp)
        if sum(v[3] for v in r["by_class"].values()) > 0:
            return r
    except Exception as e:  # noqa: BLE001
        err, r = e, None
    if ha is None or ha <= 30_000:
        m = gedi_by_class_monthly(g, grp)
        if r is None or sum(v[3] for v in m["by_class"].values()) > 0:
            return m
    if r is None:
        raise err
    return r


def empty_gedi() -> dict:
    return {"by_class": {i: [0.0, 0.0, 0.0, 0.0] for i in range(len(GROUPS))},
            "hist": [{"bin": j * 25, "count": 0} for j in range(24)], "months": 0, "source": "none"}


def l4b_by_class(g: ee.Geometry, grp: ee.Image, ha: float) -> dict:
    """GEDI L4B 1 km gridded mean AGBD (MU) and its standard error (SE), averaged per class.
    Used where L4A footprints are too few, or if the footprint pass fails."""
    b = ee.Image(D.GEDI_L4B)
    sc = 100 if ha < 50_000 else 250
    img = ee.Image.cat([b.select("MU").rename("mu"), b.select("SE").rename("se"), grp.rename("g")])
    r = img.reduceRegion(ee.Reducer.mean().repeat(2).group(2, "g"), g.buffer(1000), sc,
                         maxPixels=1e12, tileScale=16, bestEffort=True).get("groups").getInfo()
    out = {}
    for row in r or []:
        mu, se = (row.get("mean") or [None, None])[:2]
        if mu is not None:
            out[int(row["g"])] = {"mu": mu, "se": se if se is not None else mu * 0.3}
    return out


def _stats(s: list[float]) -> dict | None:
    total, sq, se2, n = s
    if n < 1:
        return None
    mean = total / n
    sd = math.sqrt(max(sq / n - mean * mean, 0))
    n_eff = max(n / DESIGN_EFFECT, 1)
    se_mean = math.sqrt((sd ** 2 + se2 / n) / n_eff)
    return {"n": int(n), "n_eff": round(n_eff, 1), "mean": mean, "sd": sd, "se_mean": se_mean}


def carbon(lc: dict, inside: dict, around: dict | None, grid: dict | None = None) -> dict:
    factor = CARBON_FRACTION * CO2_PER_C
    rows, tot = [], 0.0
    sd_by_source: dict = {}      # classes from one shared source (pooled neighbourhood, L4B grid) have correlated errors
    pooled_around = None
    if around:
        s = [sum(v[k] for v in around["by_class"].values()) for k in range(4)]
        pooled_around = _stats(s)
    for i, c in enumerate(lc["classes"]):
        st_in = _stats(inside["by_class"][i])
        st_ar = _stats(around["by_class"][i]) if around else None
        src = ("class", i)
        if c["key"] not in GREEN:
            st, method = None, "Not vegetated: excluded (only green areas are analysed)"
        elif st_in and st_in["n"] >= MIN_FOOTPRINTS:
            st, method = st_in, "GEDI footprints inside the area"
        elif st_ar and st_ar["n"] >= MIN_FOOTPRINTS:
            st, method = st_ar, f"GEDI footprints within {NEIGHBOURHOOD_M // 1000} km (too few inside)"
        elif grid and grid.get(i):
            st = {"n": 0, "n_eff": 0, "mean": grid[i]["mu"], "sd": None, "se_mean": grid[i]["se"]}
            method, src = "GEDI L4B 1 km gridded mean (too few L4A footprints)", ("l4b",)
        elif pooled_around and pooled_around["n"] >= MIN_FOOTPRINTS and c["key"] != "land":
            st, method, src = pooled_around, f"All GEDI footprints within {NEIGHBOURHOOD_M // 1000} km, all classes pooled", ("pooled",)
        else:
            st, method = None, "Too few GEDI footprints: not estimated"
        a = c["area_ha"]
        if st:
            co2 = st["mean"] * a * factor
            ci = Z90 * st["se_mean"] * a * factor
            tot += co2
            sd_by_source[src] = sd_by_source.get(src, 0.0) + ci / Z90
        else:
            co2 = ci = 0.0
        rows.append({
            "key": c["key"], "label": c["label"], "color": c["color"], "area_ha": a,
            "footprints_inside": st_in["n"] if st_in else 0,
            "n": st["n"] if st else 0, "n_eff": st["n_eff"] if st else 0,
            "agbd_mean": round(st["mean"], 1) if st else None,
            "agbd_sd": round(st["sd"], 1) if st and st.get("sd") is not None else None,
            "agbd_ci90": round(Z90 * st["se_mean"], 1) if st else None,
            "co2e_t": round(co2, 1), "co2e_ci90_t": round(ci, 1), "method": method,
        })
    ci_total = Z90 * math.sqrt(sum(v * v for v in sd_by_source.values()))   # independent sources add in quadrature
    area = sum(c["area_ha"] for c in lc["classes"] if c["key"] in GREEN) or 1   # per hectare of green
    veg = sum(r["area_ha"] for r in rows if r["agbd_mean"] is not None) or 1
    return {
        "classes": rows,
        "co2e_t": round(tot, 1),
        "co2e_ci90_t": round(ci_total, 1),
        "rel_ci90_pct": round(100 * ci_total / tot, 1) if tot else None,
        "co2e_per_ha": round(tot / area, 1),
        "agbd_mean": round(sum((r["agbd_mean"] or 0) * r["area_ha"] for r in rows) / veg, 1),
        "carbon_t": round(tot / CO2_PER_C, 1),
        "footprints_inside": sum(r["footprints_inside"] for r in rows if r["key"] in GREEN),
        "histogram": inside["hist"],
        "constants": {"carbon_fraction": CARBON_FRACTION, "co2_per_c": round(CO2_PER_C, 4), "root_shoot": ROOT_SHOOT,
                      "design_effect": DESIGN_EFFECT, "z90": Z90, "min_footprints": MIN_FOOTPRINTS},
    }


def unit_carbon(lc: dict, c: dict) -> list[dict]:
    """Carbon for each green unit = its area x its class's mean biomass (with the class's 90% CI)."""
    by = {r["key"]: r for r in c["classes"]}
    f = CARBON_FRACTION * CO2_PER_C
    out = []
    for p in lc.get("patches", []):
        if not p.get("green"):
            continue
        r = by.get(p["class"]) or {}
        m, ci = r.get("agbd_mean"), r.get("agbd_ci90")
        out.append({"id": p["id"], "class": p["class"], "area_ha": p["area_ha"], "centroid": p["centroid"],
                    "co2e_t": round(m * p["area_ha"] * f, 1) if m is not None else None,
                    "co2e_ci90_t": round(ci * p["area_ha"] * f, 1) if ci is not None else None})
    return sorted(out, key=lambda x: -(x["co2e_t"] or 0))


def canopy_height(g: ee.Geometry, grp: ee.Image, scale: int) -> dict | None:
    try:
        ch = ee.Image(ETH_CANOPY).updateMask(grp.lte(1))
        r = ch.reduceRegion(ee.Reducer.mean().combine(ee.Reducer.percentile([90]), "", True),
                            g, max(scale, 10), maxPixels=1e10, bestEffort=True).getInfo()
        vals = list(r.values())
        if not vals or vals[0] is None:
            return None
        keys = sorted(r)
        mean = next(r[k] for k in keys if "mean" in k)
        p90 = next(r[k] for k in keys if "p90" in k)
        return {"mean_m": round(mean, 1), "p90_m": round(p90, 1), "source": "ETH Global Canopy Height 2020 (10 m), forest + mangrove only"}
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ time series

def green_mask(g: ee.Geometry) -> ee.Image:
    """Stable vegetation mask (ESA WorldCover 2021): trees, shrub, grass, crops, wetland, mangrove, moss.
    Used for time series and change so that areas cleared recently still count as 'green before'."""
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    return wc.remap([10, 20, 30, 40, 90, 95, 100], [1] * 7, 0).selfMask()


def timeseries(g: ee.Geometry, start: str, end: str, scale: int, mask: ee.Image | None = None) -> dict:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    n = min((e.year - s.year) * 12 + (e.month - s.month) + 1, 48)
    t0 = ee.Date(iso(date(s.year, s.month, 1)))
    sc = max(scale, 30)

    def mean_of(col, img, band, sc_):
        if mask is not None and sc_ < 1000:
            img = img.updateMask(mask)
        return ee.Algorithms.If(col.size().gt(0),
                                img.reduceRegion(ee.Reducer.mean(), g, sc_, maxPixels=1e9, bestEffort=True).get(band),
                                None)

    def month(i):
        m0 = t0.advance(i, "month")
        m1 = m0.advance(1, "month")
        clean, raw, rad = s2(g, m0, m1), s2(g, m0, m1, cloud_mask=False), s1(g, m0, m1)
        rain = ee.ImageCollection(D.CHIRPS).filterBounds(g).filterDate(m0, m1).select("precipitation")
        era = ee.ImageCollection(ERA5_MONTHLY).filterDate(m0, m1).select("temperature_2m")
        return ee.Feature(None, {
            "month": m0.format("YYYY-MM"),
            "ndvi": mean_of(clean, ndvi(clean.median()), "ndvi", sc),
            "ndvi_raw": mean_of(raw, ndvi(raw.median()), "ndvi", sc),
            "vv_db": mean_of(rad, rad.select("VV").mean(), "VV", sc),
            "vh_db": mean_of(rad, rad.select("VH").mean(), "VH", sc),
            "rain_mm": mean_of(rain, rain.sum(), "precipitation", 5000),
            "temp_k": mean_of(era, era.mean(), "temperature_2m", 11000),
            "n_s2": raw.size(), "n_s2_clear": clean.size(), "n_s1": rad.size(),
        })

    rows = [f["properties"] for f in ee.FeatureCollection(ee.List.sequence(0, n - 1).map(month)).getInfo()["features"]]
    for r in rows:
        for k in ("ndvi", "ndvi_raw", "vv_db", "vh_db", "rain_mm"):
            if r.get(k) is not None:
                r[k] = round(r[k], 3)
        r["temp_c"] = round(r.pop("temp_k") - 273.15, 2) if r.get("temp_k") is not None else None
        r.pop("temp_k", None)
    clear = sum(1 for r in rows if r.get("ndvi") is not None)
    return {"rows": rows, "months": len(rows), "clear_months": clear, "start": start, "end": end}


# ------------------------------------------------------------------ disturbance

def disturbance(g: ee.Geometry, geom_ha: float, scale: int, baseline: dict, recent: dict, mask: ee.Image | None = None) -> dict:
    sc = max(scale, 20)

    def m(col, img, band):
        if mask is not None:
            img = img.updateMask(mask)
        return ee.Algorithms.If(col.size().gt(0),
                                img.reduceRegion(ee.Reducer.mean(), g, sc, maxPixels=1e10, bestEffort=True).get(band), None)

    b_s2, r_s2 = s2(g, baseline["start"], baseline["end"]), s2(g, recent["start"], recent["end"])
    r_raw = s2(g, recent["start"], recent["end"], cloud_mask=False)
    b_s1, r_s1 = s1(g, baseline["start"], baseline["end"]), s1(g, recent["start"], recent["end"])
    fire_end = ee.Date(recent["end"])
    fires = (ee.ImageCollection(D.FIRMS).filterBounds(g).filterDate(fire_end.advance(-365, "day"), fire_end)
             .select("T21"))
    payload = {
        "ndvi_base": m(b_s2, ndvi(b_s2.median()), "ndvi"),
        "ndvi_recent": m(r_s2, ndvi(r_s2.median()), "ndvi"),
        "ndvi_recent_raw": m(r_raw, ndvi(r_raw.median()), "ndvi"),
        "vh_base": m(b_s1, b_s1.select("VH").mean(), "VH"),
        "vh_recent": m(r_s1, r_s1.select("VH").mean(), "VH"),
        "n": {"s2_base": b_s2.size(), "s2_recent": r_s2.size(), "s2_recent_raw": r_raw.size(),
              "s1_base": b_s1.size(), "s1_recent": r_s1.size()},
        "fire_pixel_days": ee.Algorithms.If(
            fires.size().gt(0),
            fires.count().reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e9, bestEffort=True).get("T21"), 0),
    }
    hansen = D.resolve("Hansen forest change")
    if hansen:
        ly = ee.Image(hansen).select("lossyear")
        payload["loss"] = ee.Image.pixelArea().divide(1e4).addBands(ly).updateMask(ly.gt(0)).reduceRegion(
            ee.Reducer.sum().group(1, "year"), g, max(scale, 30), maxPixels=1e10, bestEffort=True).get("groups")
    r = ee.Dictionary(payload).getInfo()

    loss = sorted(({"year": 2000 + int(x["year"]), "ha": round(x["sum"], 2)} for x in (r.get("loss") or [])),
                  key=lambda x: x["year"])
    recent_loss = sum(x["ha"] for x in loss if x["year"] >= date.today().year - 3)

    def d(a, b):
        return round(r[a] - r[b], 3) if r.get(a) is not None and r.get(b) is not None else None

    d_ndvi_raw, d_ndvi, d_vh = d("ndvi_recent_raw", "ndvi_base"), d("ndvi_recent", "ndvi_base"), d("vh_recent", "vh_base")
    optical = d_ndvi_raw is not None and d_ndvi_raw <= DISTURB_NDVI
    radar = d_vh is not None and d_vh <= DISTURB_VH_DB
    if d_ndvi_raw is None and d_vh is None:
        v = ("insufficient", "Not enough imagery", "No usable Sentinel-2 or Sentinel-1 scenes in one of the windows.")
    elif optical and not radar:
        v = ("apparent", "Optical anomaly, radar stable",
             "Greenness dropped but radar backscatter held steady. That pattern fits ash, haze, cloud or tide on the "
             "optical sensor, not a loss of wood. No carbon change is flagged.")
    elif optical and radar:
        v = ("possible_loss", "Optical and radar both dropped",
             "Both sensors changed together, which fits clearing, fire or a landslide. Review the imagery and the "
             "forest-loss record before reporting.")
    elif radar:
        v = ("radar_only", "Radar change only",
             "Radar backscatter fell while greenness held. This can be flooding, soil moisture or structural damage. Review the imagery.")
    else:
        v = ("stable", "Stable", "No meaningful change between the baseline and the recent window on either sensor.")

    return {
        "verdict": v[0], "title": v[1], "message": v[2],
        "rule": f"Rule-based screening v0: ΔNDVI ≤ {DISTURB_NDVI} and ΔVH ≤ {DISTURB_VH_DB} dB",
        "baseline": baseline, "recent": recent,
        "ndvi_base": r.get("ndvi_base"), "ndvi_recent": r.get("ndvi_recent"), "ndvi_recent_raw": r.get("ndvi_recent_raw"),
        "vh_base": r.get("vh_base"), "vh_recent": r.get("vh_recent"),
        "delta_ndvi": d_ndvi, "delta_ndvi_raw": d_ndvi_raw, "delta_vh_db": d_vh,
        "scenes": r.get("n"), "fire_pixel_days_12m": int(r.get("fire_pixel_days") or 0),
        "forest_loss_by_year": loss, "forest_loss_recent_ha": round(recent_loss, 2),
        "forest_loss_recent_pct": round(100 * recent_loss / geom_ha, 2) if geom_ha else 0,
        "forest_loss_source": hansen,
    }


# ------------------------------------------------------------------ soil, terrain

def soil_terrain(g: ee.Geometry, scale: int, mask: ee.Image | None = None) -> dict:
    out: dict = {}
    try:
        depths = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"]
        soc = ee.Image(SOILGRIDS.format("soc")).select([f"soc_{d}_mean" for d in depths], depths)
        extra = ee.Image.cat([
            ee.Image(SOILGRIDS.format("ocs")).select(["ocs_0-30cm_mean"], ["ocs"]),
            ee.Image(SOILGRIDS.format("clay")).select(["clay_0-5cm_mean"], ["clay"]),
            ee.Image(SOILGRIDS.format("sand")).select(["sand_0-5cm_mean"], ["sand"]),
            ee.Image(SOILGRIDS.format("phh2o")).select(["phh2o_0-5cm_mean"], ["ph"]),
        ])
        simg = soc.addBands(extra)
        r = (simg.updateMask(mask) if mask is not None else simg).reduceRegion(ee.Reducer.mean(), g, max(scale, 250), maxPixels=1e9, bestEffort=True).getInfo()
        if all(v is None for v in r.values()):  # green mask too fine for 250 m soil pixels
            r = simg.reduceRegion(ee.Reducer.mean(), g, max(scale, 250), maxPixels=1e9, bestEffort=True).getInfo()
        out["soil"] = {
            "soc_profile": [{"depth": d, "soc_g_kg": round(r[d] / 10, 1) if r.get(d) is not None else None} for d in depths],
            "ocs_0_30_t_ha": round(r["ocs"], 1) if r.get("ocs") is not None else None,
            "clay_pct": round(r["clay"] / 10, 1) if r.get("clay") is not None else None,
            "sand_pct": round(r["sand"] / 10, 1) if r.get("sand") is not None else None,
            "ph": round(r["ph"] / 10, 1) if r.get("ph") is not None else None,
            "source": "SoilGrids 2.0 (ISRIC), 250 m",
        }
    except Exception as e:  # noqa: BLE001
        out["soil"] = {"error": str(e)[:200]}
    try:
        col = ee.ImageCollection(D.DEM).filterBounds(g).select("DEM")
        dem = col.mosaic().setDefaultProjection(col.first().projection()).rename("elev")
        img = dem.addBands(ee.Terrain.slope(dem).rename("slope"))
        red = ee.Reducer.mean().combine(ee.Reducer.min(), "", True).combine(ee.Reducer.max(), "", True)
        r = img.reduceRegion(red, g, max(scale, 30), maxPixels=1e10, bestEffort=True).getInfo()
        out["terrain"] = {k: round(v, 1) for k, v in r.items() if v is not None} | {"source": "Copernicus DEM GLO-30"}
    except Exception as e:  # noqa: BLE001
        out["terrain"] = {"error": str(e)[:200]}
    return out


# ------------------------------------------------------------------ confidence

def confidence(c: dict, ts: dict, lc: dict) -> dict:
    rel = (c["rel_ci90_pct"] or 100) / 100
    n_eff = c["footprints_inside"] / DESIGN_EFFECT
    f_ci = max(0.0, min(1.0, 1 - rel / 0.6))
    f_n = max(0.0, min(1.0, math.log10(n_eff + 1) / 2))
    f_img = ts["clear_months"] / ts["months"] if ts.get("months") else 0
    score = round(100 * (0.45 * f_ci + 0.30 * f_n + 0.25 * f_img))
    tier = "High" if score >= 75 else "Medium" if score >= 50 else "Low"
    return {"score": score, "tier": tier, "parts": [
        {"label": "Precision of the estimate", "weight": 45, "value": round(100 * f_ci),
         "detail": f"±{c['rel_ci90_pct']}% at 90% confidence" if c["rel_ci90_pct"] is not None else "not estimated"},
        {"label": "GEDI sampling inside the area", "weight": 30, "value": round(100 * f_n),
         "detail": f"{c['footprints_inside']:,} footprints (≈{n_eff:,.0f} independent)"},
        {"label": "Clear optical imagery", "weight": 25, "value": round(100 * f_img),
         "detail": f"{ts['clear_months']} of {ts['months']} months had cloud-free Sentinel-2"},
    ]}


# ------------------------------------------------------------------ map layers

LC_PALETTE = [g[2] for g in GROUPS]


def layers(geom: dict, params: dict) -> list[dict]:
    g = to_ee(geom)
    box = g.bounds().buffer(300)
    rc, lcw = params["recent"], params["landcover"]
    grp, _ = landcover_image(g, lcw["start"], lcw["end"])
    rgb = {"bands": ["B4", "B3", "B2"], "min": 0, "max": 2500, "gamma": 1.3}
    specs = [
        ("truecolor", "True colour · recent (cloud-masked)", "Imagery", s2(box, rc["start"], rc["end"]).median().clip(box), rgb, None),
        ("truecolor_raw", "True colour · recent (raw)", "Imagery", s2(box, rc["start"], rc["end"], cloud_mask=False).median().clip(box), rgb, None),
        ("landcover", "Land cover regions", "Analysis", grp.clip(g), {"min": 0, "max": 4, "palette": LC_PALETTE}, None),
        ("ndvi", "Vegetation greenness (NDVI)", "Analysis", ndvi(s2(box, lcw["start"], lcw["end"]).median()).clip(box),
         {"min": 0, "max": 0.9, "palette": NDVI_PALETTE}, {"min": 0, "max": 0.9, "unit": "NDVI", "palette": NDVI_PALETTE}),
        ("gedi", "GEDI biomass footprints", "Analysis",
         ee.ImageCollection(D.GEDI_L4A).filterBounds(box).map(
             lambda im: im.updateMask(im.select("l4_quality_flag").eq(1)).select("agbd")).mean().focalMax(1).clip(box),
         {"min": 0, "max": 400, "palette": GEDI_PALETTE}, {"min": 0, "max": 400, "unit": "Mg/ha", "palette": GEDI_PALETTE}),
        ("radar", "Radar backscatter VH · recent", "Imagery", s1(box, rc["start"], rc["end"]).select("VH").mean().clip(box),
         {"min": -25, "max": -10}, {"min": -25, "max": -10, "unit": "dB", "palette": ["#000000", "#ffffff"]}),
    ]
    hansen = D.resolve("Hansen forest change")
    if hansen:
        ly = ee.Image(hansen).select("lossyear")
        specs.append(("loss", "Forest loss 2019+ (Hansen)", "Analysis", ly.updateMask(ly.gte(19)).clip(box),
                      {"min": 19, "max": 24, "palette": ["#ffe08a", "#f59e0b", "#dc2626"]},
                      {"min": 2019, "max": 2024, "unit": "year", "palette": ["#ffe08a", "#f59e0b", "#dc2626"]}))
    from concurrent.futures import ThreadPoolExecutor

    def build(s):
        key, label, group, img, vis, legend = s
        try:
            url = img.getMapId(vis)["tile_fetcher"].url_format
            return {"key": key, "label": label, "group": group, "url": url, "legend": legend, "error": None}
        except Exception as e:  # noqa: BLE001
            return {"key": key, "label": label, "group": group, "url": None, "legend": legend, "error": str(e)[:200]}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(build, specs))


def provenance(params: dict, scale: int) -> dict:
    hansen = D.resolve("Hansen forest change") if not config.SIMULATE_EE else D.HANSEN_CANDIDATES[0]
    return {
        "engine": "Google Earth Engine", "ee_project": config.EE_PROJECT,
        "earthengine_api": getattr(ee, "__version__", "?"), "code_version": "nusacarbon-mrv 0.7.0",
        "windows": params, "analysis_scale_m": scale,
        "datasets": [
            {"name": "Dynamic World V1", "id": DYNAMIC_WORLD, "use": "Land cover regions"},
            {"name": "ESA WorldCover 2021 v200", "id": D.WORLDCOVER, "use": "Mangrove mask, fallback land cover"},
            {"name": "GEDI L4A v2.1 (monthly raster)", "id": D.GEDI_L4A, "use": "Above-ground biomass density, 2019→"},
            {"name": "Sentinel-2 L2A harmonised", "id": D.S2_SR, "use": "NDVI, true colour"},
            {"name": "Cloud Score+", "id": D.CS_PLUS, "use": f"Cloud mask (clear ≥ {config.CS_PLUS_THRESHOLD})"},
            {"name": "Sentinel-1 GRD", "id": D.S1_GRD, "use": "Radar backscatter VV/VH"},
            {"name": "Hansen Global Forest Change", "id": hansen, "use": "Forest loss by year"},
            {"name": "FIRMS", "id": D.FIRMS, "use": "Active fire detections"},
            {"name": "CHIRPS daily", "id": D.CHIRPS, "use": "Rainfall"},
            {"name": "ERA5-Land monthly", "id": ERA5_MONTHLY, "use": "Air temperature"},
            {"name": "SoilGrids 2.0", "id": "projects/soilgrids-isric/*", "use": "Soil organic carbon"},
            {"name": "Copernicus DEM GLO-30", "id": D.DEM, "use": "Elevation, slope"},
            {"name": "ETH Global Canopy Height 2020", "id": ETH_CANOPY, "use": "Canopy height; Random Forest feature"},
            {"name": "GEDI L4B v2.1 (1 km gridded)", "id": D.GEDI_L4B, "use": "Biomass fallback where footprints are too few"},
            {"name": "Global oil palm map 2019", "id": D.OIL_PALM, "use": "Plantation type: oil palm (industrial, smallholder)"},
            {"name": "Natural Forests of the World 2020", "id": D.NATURAL_FOREST, "use": "Plantation type: natural forest probability"},
            {"name": "Forest Data Partnership commodity models", "id": "projects/forestdatapartnership/assets/{palm,rubber,cocoa}/model_2026a → 2025b → 2025a", "use": "Plantation type: rubber, cocoa, palm probability (first version that exists; 2025a not yet peer-reviewed)"},
            {"name": "Meta / WRI 1 m canopy height", "id": "projects/sat-io/open-datasets/facebook/meta-canopy-height", "use": "Tree tops (local maxima) and heights for the tree count"},
            {"name": "RADD forest disturbance alerts", "id": "projects/radar-wur/raddalert/v1", "use": "Canopy loss in the before / after change map"},
            {"name": "JRC Global Surface Water 1.4", "id": "JRC/GSW1_4/GlobalSurfaceWater", "use": "Permanent water excluded from flood change"},
        ],
        "thresholds": {"natural_forest_probability": 0.52, "commodity_probability": 0.6,
                       "note": "Natural Forests of the World is a probability map (B0 0–250 scaled to 0–1); the natural vs planted split depends on this threshold."},
        "references": [
            "Brown, C.F. et al. (2022) Dynamic World, near real-time global 10 m land use land cover mapping. Scientific Data 9: 251. doi:10.1038/s41597-022-01307-4",
            "Zanaga, D. et al. (2022) ESA WorldCover 10 m 2021 v200. doi:10.5281/zenodo.7254221",
            "Dubayah, R. et al. GEDI L4A Footprint Level Aboveground Biomass Density, Version 2.1. ORNL DAAC",
            "Neumann, M. et al. Natural forests of the world: a 2020 baseline for deforestation and degradation monitoring. Preprint doi:10.31223/X5ZX6P",
            "Forest Data Partnership: commodity probability models (cocoa, rubber, palm), Google Earth Engine catalog",
            "Descals, A. et al. (2021) High-resolution global map of smallholder and industrial closed-canopy oil palm plantations. Earth System Science Data 13: 1211–1231. doi:10.5194/essd-13-1211-2021",
            "Tolan, J. et al. (2024) Very high resolution canopy height maps from RGB imagery using self-supervised vision transformer and convolutional decoder trained on aerial lidar. Remote Sensing of Environment 300: 113888",
            "Chave, J. et al. (2014) Improved allometric models to estimate the aboveground biomass of tropical trees. Global Change Biology 20: 3177–3190",
            "Dalponte, M. & Coomes, D.A. (2016) Tree-centric mapping of forest carbon density from airborne laser scanning and hyperspectral data. Methods in Ecology and Evolution 7: 1236–1245",
            "Jucker, T. et al. (2017) Allometric equations for integrating remote sensing imagery into forest monitoring programmes. Global Change Biology 23: 177–190",
            "Jucker, T. et al. (2022) Tallo: a global tree allometry and crown architecture database. Global Change Biology. Data: Zenodo 10.5281/zenodo.6637599",
            "Bueno, G.F. et al. (2022) Machine learning: crown diameter predictive modeling for open-grown trees in the Cerrado biome, Brazil. Forests 13: 1295",
            "Fischer, R. et al. (2016) Lessons learned from applying a forest gap model to understand ecosystem and carbon dynamics of complex tropical forests. Ecological Modelling 326: 124–133 (FORMIND)",
            "Huang, Y. et al. (2021) A global map of root biomass across the world's forests. Earth System Science Data 13: 4263–4274",
            "Reiche, J. et al. (2021) Forest disturbance alerts for the Congo Basin using Sentinel-1. Environmental Research Letters 16: 024005",
            "Key, C.H. & Benson, N.C. (2006) Landscape assessment: ground measure of severity, the Composite Burn Index; and remote sensing of severity, the Normalized Burn Ratio. USDA RMRS-GTR-164-CD",
            "Ronneberger, O., Fischer, P. & Brox, T. (2015) U-Net: convolutional networks for biomedical image segmentation. MICCAI, LNCS 9351: 234–241",
            "Weinstein, B.G. et al. (2020) DeepForest: a Python package for RGB deep learning tree crown delineation. Methods in Ecology and Evolution 11(12): 1743–1751",
            "Ball, J.G.C. et al. (2023) Accurate delineation of individual tree crowns in tropical forests from aerial RGB imagery using Mask R-CNN. Remote Sensing in Ecology and Conservation 9(5): 641–655. doi:10.1002/rse2.332",
        ],
        "method": {
            "carbon": "AGB (Mg/ha) × area × 0.47 (IPCC carbon fraction) × 44/12 = tCO₂e, per land-cover class",
            "uncertainty": "90% CI from footprint variance and GEDI per-footprint SE, effective n = n / 4 (design effect)",
            "scope": "Green areas only (forest, mangrove, other vegetation); built-up land and water are excluded. "
                 "Above-ground live biomass only. Soil and below-ground carbon are reported separately and not added.",
            "status": "Screening estimate. Not a verified methodology application.",
        },
    }
