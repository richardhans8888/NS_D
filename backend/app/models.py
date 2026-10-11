"""Machine-learning layer of an analysis.

1. Plantation / vegetation type: combines published deep-learning maps
   (oil palm CNN, Forest Data Partnership commodity models, Natural Forests
   of the World vision transformer) with our Dynamic World land cover, and
   reports what each green unit most likely is.
2. Live biomass model: a Random Forest trained, at run time, on the GEDI
   footprints in and around the project area (labels) against Sentinel-2,
   Sentinel-1, terrain and canopy-height features, then used to predict
   biomass on every green pixel. Held-out footprints give R2 / RMSE.

Everything returns plain dicts; any optional dataset that is missing is skipped
and named in the output, never invented.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

import ee

from . import datasets as D, geo
from .analysis import s1, s2

# ------------------------------------------------------------------ plantation types

TYPES = [  # code, key, label, colour, what decides it
    (1, "mangrove", "Mangrove forest", "#0f766e", "ESA WorldCover mangrove class"),
    (2, "palm_industrial", "Oil palm · industrial", "#e4572e", "Global oil palm map (CNN, Sentinel-1 + 2)"),
    (3, "palm_smallholder", "Oil palm · smallholder", "#f29e4c", "Global oil palm map / FDP palm model"),
    (4, "rubber", "Rubber plantation", "#d4a72c", "Forest Data Partnership rubber model"),
    (5, "cocoa", "Cocoa agroforestry", "#8d5b3e", "Forest Data Partnership cocoa model"),
    (6, "natural_forest", "Natural forest", "#1f7a3f", "Natural Forests of the World (vision transformer)"),
    (7, "other_trees", "Planted or secondary trees", "#56b07f", "Tree cover not matched to a commodity or natural forest"),
    (8, "cropland", "Cropland (rice, maize, vegetables)", "#e4c65a", "Dynamic World crops label"),
    (9, "shrub_grass", "Shrub, grass & wetland", "#9bc53d", "Dynamic World grass / shrub / flooded vegetation"),
]
TYPE_BY_CODE = {t[0]: t for t in TYPES}
THRESH = {"palm": 0.6, "rubber": 0.6, "cocoa": 0.6, "natural": 0.52}


def _fdp(kind: str, g: ee.Geometry):
    for cid in D.FDP[kind]:
        if D.exists(cid):
            col = ee.ImageCollection(cid).filterBounds(g).sort("system:time_start")
            return col.select("probability").mosaic().unmask(0), cid
    return None, None


def type_image(g: ee.Geometry, start: str, end: str) -> tuple[ee.Image, ee.Image, dict]:
    """Per-pixel plantation type code (0 = not green) and a matching model-confidence image (0-1)."""
    grp, _ = geo.landcover_image(g, start, end)
    dw = ee.ImageCollection(geo.DYNAMIC_WORLD).filterBounds(g).filterDate(start, end)
    dwp = dw.select(geo.DW_BANDS).mean()
    label = dw.select("label").reduce(ee.Reducer.mode())
    used, missing = [], []

    veg = grp.lte(2)
    trees = grp.eq(0)
    t = ee.Image(0).where(grp.eq(2), 9).where(grp.eq(2).And(label.eq(4)), 8)
    conf = ee.Image(0).where(grp.eq(2), dwp.select(["grass", "shrub_and_scrub", "flooded_vegetation"]).reduce(ee.Reducer.max())) \
                      .where(grp.eq(2).And(label.eq(4)), dwp.select("crops"))
    t = t.where(trees, 7)
    conf = conf.where(trees, dwp.select("trees"))

    if D.exists(D.NATURAL_FOREST):
        nat = ee.ImageCollection(D.NATURAL_FOREST).mosaic().select("B0").divide(250).unmask(0)
        t = t.where(trees.And(nat.gte(THRESH["natural"])), 6)
        conf = conf.where(trees.And(nat.gte(THRESH["natural"])), nat)
        used.append("Natural Forests of the World 2020")
    else:  # fallback rule: closed canopy in 2000 and tall today
        hansen = ee.Image(D.resolve("Hansen forest change") or D.HANSEN_CANDIDATES[0])
        ch = ee.Image(geo.ETH_CANOPY)
        rule = hansen.select("treecover2000").gte(60).And(ch.gte(15))
        t = t.where(trees.And(rule), 6)
        missing.append("Natural Forests of the World (used tree cover 2000 >= 60% and canopy >= 15 m instead)")

    for kind, code in (("cocoa", 5), ("rubber", 4)):
        img, cid = _fdp(kind, g)
        if img is not None:
            hit = veg.And(img.gte(THRESH[kind]))
            t, conf = t.where(hit, code), conf.where(hit, img)
            used.append(f"FDP {kind} model")
        else:
            missing.append(f"FDP {kind} model")

    palm_p, _ = _fdp("palm", g)
    if D.exists(D.OIL_PALM):
        op = ee.ImageCollection(D.OIL_PALM).select("classification").mosaic().unmask(3)
        palm_any = op.eq(1).Or(op.eq(2))
        if palm_p is not None:
            palm_any = palm_any.Or(palm_p.gte(THRESH["palm"]))
        t = t.where(veg.And(palm_any), 3).where(veg.And(op.eq(1)), 2)
        conf = conf.where(veg.And(palm_any), palm_p if palm_p is not None else ee.Image(0.9))
        used.append("Global oil palm map 2019")
    elif palm_p is not None:
        hit = veg.And(palm_p.gte(THRESH["palm"]))
        t, conf = t.where(hit, 3), conf.where(hit, palm_p)
        used.append("FDP palm model")
    else:
        missing.append("oil palm maps")

    t = t.where(grp.eq(1), 1)
    conf = conf.where(grp.eq(1), dwp.select("trees").add(dwp.select("flooded_vegetation")).min(1))
    return t.updateMask(veg).rename("t").toByte(), conf.updateMask(veg).rename("conf"), {"used": used, "missing": missing}


def plantation(geom: dict, start: str, end: str, units: list[dict] | None = None, with_biomass: bool = True) -> dict:
    g = geo.to_ee(geom)
    ha = geo.area_ha(geom)
    scale = max(geo.scale_for(ha), 20)
    t, conf, info = type_image(g, start, end)
    px = ee.Image.pixelArea().divide(1e4)
    areas = px.addBands(t).reduceRegion(ee.Reducer.sum().group(1, "t"), g, scale, maxPixels=1e11, tileScale=16, bestEffort=True).get("groups")
    confs = conf.addBands(t).reduceRegion(ee.Reducer.mean().group(1, "t"), g, scale, maxPixels=1e11, tileScale=16, bestEffort=True).get("groups")
    payload = {"areas": areas, "conf": confs}
    if with_biomass:
        sums, _, _ = geo._gedi_sums(g)
        payload["gedi"] = sums.addBands(t).reduceRegion(ee.Reducer.sum().repeat(4).group(4, "t"), g, 25,
                                                         maxPixels=1e12, tileScale=16).get("groups")
    r = ee.Dictionary(payload).getInfo()

    area = {int(x["t"]): x["sum"] for x in r.get("areas") or []}
    cmean = {int(x["t"]): x["mean"] for x in r.get("conf") or []}
    gsum = {int(x["t"]): x["sum"] for x in r.get("gedi") or []}
    total = sum(area.values()) or 1
    rows = []
    for code, key, label, color, basis in TYPES:
        a = area.get(code, 0.0)
        if a <= 0:
            continue
        st = geo._stats(gsum[code]) if code in gsum else None
        rows.append({"code": code, "key": key, "label": label, "color": color, "basis": basis,
                     "area_ha": round(a, 2), "pct": round(100 * a / total, 1),
                     "confidence": round(cmean[code], 2) if cmean.get(code) is not None else None,
                     "gedi_n": int(st["n"]) if st else 0,
                     "agbd_mean": round(st["mean"], 1) if st and st["n"] >= geo.MIN_FOOTPRINTS else None})
    rows.sort(key=lambda x: -x["area_ha"])

    unit_types = []
    if units:
        fc = ee.FeatureCollection([ee.Feature(ee.Geometry(u["geometry"], None, False), {"id": u["id"]}) for u in units[:250]])
        red = t.reduceRegions(fc, ee.Reducer.frequencyHistogram(), scale, tileScale=8).getInfo()
        for f in red.get("features", []):
            h = f["properties"].get("histogram") or {}
            if not h:
                continue
            tot = sum(h.values())
            code, cnt = max(((int(float(k)), v) for k, v in h.items()), key=lambda x: x[1])
            if code not in TYPE_BY_CODE:
                continue
            tt = TYPE_BY_CODE[code]
            unit_types.append({"id": f["properties"]["id"], "type": tt[1], "label": tt[2], "color": tt[3],
                               "share": round(cnt / tot, 2)})
    dominant = rows[0] if rows else None
    return {"types": rows, "units": unit_types, "dominant": dominant, "models_used": info["used"],
            "models_missing": info["missing"], "scale_m": scale,
            "thresholds": THRESH,
            "rule": "Priority: mangrove > oil palm > rubber > cocoa > natural forest > other trees; "
                    "non-tree green split by the Dynamic World label (crops vs grass/shrub/wetland)."}


# ------------------------------------------------------------------ live Random Forest

FEATURES = ["B2", "B3", "B4", "B8", "B11", "B12", "ndvi", "nbr", "ndmi", "VV", "VH", "vh_vv", "elev", "slope", "canopy", "p_trees"]
FEATURE_LABELS = {"B2": "Blue (S2 B2)", "B3": "Green (S2 B3)", "B4": "Red (S2 B4)", "B8": "Near-infrared (S2 B8)",
                  "B11": "SWIR-1 (S2 B11)", "B12": "SWIR-2 (S2 B12)", "ndvi": "NDVI", "nbr": "NBR", "ndmi": "NDMI",
                  "VV": "Radar VV (S1)", "VH": "Radar VH (S1)", "vh_vv": "VH − VV ratio", "elev": "Elevation",
                  "slope": "Slope", "canopy": "Canopy height (ETH)", "p_trees": "DW tree probability"}
RF = {"trees": 120, "min_leaf": 2, "bag": 0.632, "seed": 42, "test_share": 0.3, "per_class": 900}


def _features(region: ee.Geometry, start: str, end: str) -> ee.Image:
    opt = s2(region, start, end).median()
    opt = opt.addBands([opt.normalizedDifference(["B8", "B4"]).rename("ndvi"),
                        opt.normalizedDifference(["B8", "B12"]).rename("nbr"),
                        opt.normalizedDifference(["B8", "B11"]).rename("ndmi")])
    rad = s1(region, start, end).median()
    rad = rad.addBands(rad.select("VH").subtract(rad.select("VV")).rename("vh_vv"))
    dcol = ee.ImageCollection(D.DEM).filterBounds(region).select("DEM")
    dem = dcol.mosaic().setDefaultProjection(dcol.first().projection()).rename("elev")
    ch = ee.Image(geo.ETH_CANOPY).rename("canopy").unmask(0)
    ptrees = ee.ImageCollection(geo.DYNAMIC_WORLD).filterBounds(region).filterDate(start, end).select("trees").mean().rename("p_trees")
    return ee.Image.cat([opt, rad, dem, ee.Terrain.slope(dem).rename("slope"), ch, ptrees]).select(FEATURES).toFloat()


def random_forest(geom: dict, lcw: dict, units_class_ha: dict) -> dict:
    """Train on GEDI footprints (in the area, or within 3-5 km for small areas), test on held-out footprints,
    predict biomass on every green pixel. units_class_ha: {class_key: green area ha} for the carbon total."""
    g = geo.to_ee(geom)
    ha = geo.area_ha(geom)
    pad = 0 if ha >= 3000 else 3000 if ha >= 300 else 5000
    region = g.buffer(pad) if pad else g
    # a full year of imagery gives cloud-free medians in the tropics; ends at the land-cover window end
    end = lcw["end"]
    start = (date.fromisoformat(end) - timedelta(days=365)).isoformat()
    feat = _features(region, start, end)
    grp, _ = geo.landcover_image(region, lcw["start"], lcw["end"])
    sums, _, _ = geo._gedi_sums(region)
    label = sums.select("a").divide(sums.select("n")).rename("agbd")
    strata = grp.updateMask(label.mask()).updateMask(grp.lte(2)).rename("cls")
    samples = feat.addBands(label).addBands(strata).stratifiedSample(
        numPoints=RF["per_class"], classBand="cls", region=region, scale=25, seed=RF["seed"],
        tileScale=16, dropNulls=True, geometries=False).randomColumn("rand", RF["seed"])
    train = samples.filter(ee.Filter.lt("rand", 1 - RF["test_share"]))
    test = samples.filter(ee.Filter.gte("rand", 1 - RF["test_share"]))
    model = ee.Classifier.smileRandomForest(numberOfTrees=RF["trees"], minLeafPopulation=RF["min_leaf"],
                                            bagFraction=RF["bag"], seed=RF["seed"]).setOutputMode("REGRESSION") \
        .train(train, "agbd", FEATURES)
    tested = test.classify(model, "pred")
    pred = feat.classify(model, "pred").updateMask(geo.green_mask(g))
    sc = max(geo.scale_for(ha), 20)
    by_cls = pred.addBands(grp.rename("g")).reduceRegion(ee.Reducer.mean().combine(ee.Reducer.stdDev(), "", True).group(1, "g"),
                                                         g, sc, maxPixels=1e11, tileScale=16, bestEffort=True).get("groups")
    out = ee.Dictionary({
        "n_train": train.size(), "n_test": test.size(),
        "y": tested.aggregate_array("agbd"), "p": tested.aggregate_array("pred"),
        "imp": model.explain().get("importance"), "by_cls": by_cls,
    }).getInfo()

    y, p = out.get("y") or [], out.get("p") or []
    n_train = out.get("n_train") or 0
    if n_train < 30 or len(y) < 10:
        return {"ok": False, "reason": f"Only {n_train + len(y)} GEDI footprints in reach; at least 40 are needed to train.",
                "n_train": n_train, "n_test": len(y)}
    my = sum(y) / len(y)
    sse = sum((a - b) ** 2 for a, b in zip(y, p))
    sst = sum((a - my) ** 2 for a in y) or 1
    rmse = math.sqrt(sse / len(y))
    imp = out.get("imp") or {}
    tot_imp = sum(imp.values()) or 1
    importance = sorted(({"key": k, "label": FEATURE_LABELS.get(k, k), "value": round(100 * v / tot_imp, 1)} for k, v in imp.items()),
                        key=lambda x: -x["value"])
    rng = random.Random(1)
    idx = list(range(len(y)))
    rng.shuffle(idx)
    scatter = [{"y": round(y[i], 1), "p": round(p[i], 1)} for i in idx[:300]]
    cls_rows, co2 = [], 0.0
    for row in out.get("by_cls") or []:
        k = geo.KEYS[int(row["g"])]
        if k not in geo.GREEN or row.get("mean") is None:
            continue
        a = units_class_ha.get(k, 0)
        c = row["mean"] * a * geo.CARBON_FRACTION * geo.CO2_PER_C
        co2 += c
        cls_rows.append({"key": k, "agbd_pred": round(row["mean"], 1), "agbd_sd": round(row.get("stdDev") or 0, 1),
                         "area_ha": a, "co2e_t": round(c, 1)})
    return {
        "ok": True, "algorithm": "Random Forest regression (Earth Engine smileRandomForest)",
        "hyper": RF, "features": [{"key": k, "label": FEATURE_LABELS[k]} for k in FEATURES],
        "label": "GEDI L4A footprint AGBD (Mg/ha), quality-filtered", "image_window": {"start": start, "end": end},
        "training_region": "project area" if not pad else f"project area + {pad // 1000} km",
        "n_train": n_train, "n_test": len(y),
        "metrics": {"r2": round(1 - sse / sst, 3), "rmse": round(rmse, 1), "rel_rmse_pct": round(100 * rmse / my, 1) if my else None,
                    "bias": round(sum(b - a for a, b in zip(y, p)) / len(y), 1), "mean_obs": round(my, 1)},
        "importance": importance, "scatter": scatter, "classes": cls_rows, "co2e_t": round(co2, 1),
    }
