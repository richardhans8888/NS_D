"""Earth Engine data for the 12 real-disaster cases (needs your Earth Engine login: run through fetch-research.sh).

Everything goes into the one data file research/nusacarbon_data.sqlite (tables have a case_id column):

  gedi_footprints     GEDI L4A footprints in the 80 x 80 km study box (quality_flag 1, degrade_flag 0): lon, lat,
                      month, agbd (Mg/ha), agbd_se, period (before / after the event). Up to 60,000 per case (random
                      sample when there are more; the 'sources' table records the full count)
  gedi_features       up to 6,000 of those footprints with the satellite features of THEIR year: Sentinel-2 bands +
                      indices, Sentinel-1 VV/VH, elevation, slope, 1 m canopy height, Dynamic World trees -> RQ1
  documents change_summary / change_polygons   the app's change detection on the 20 x 20 km event core
  dynamic_world       land-cover area (ha) per class, before vs after, event core
  crowns, crown_plots every tree crown segmented in up to 24 random 1 ha plots: height, crown diameter, stem diameter,
                      crown length, clear-stem height, biomass (3 methods), roots, carbon -> RQ2
  hansen_loss         tree-cover loss (ha) per year 2001-2024 in the study box
  firms_daily         fire cases: active-fire pixels per day, event -60 .. +90 days
  s5p_daily           fire cases: Sentinel-5P CO; volcanic cases: SO2; daily box mean
  ee_log              what ran, how long, any errors

Steps that already succeeded are skipped (use --force to redo).

    python research/scripts/fetch_ee.py                 all 12 cases
    python research/scripts/fetch_ee.py B03 B10         only these
    python research/scripts/fetch_ee.py --force B03     recompute
"""
from __future__ import annotations

import math
import random
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ee  # noqa: E402

from app import allometry as A, analysis as AN, change as CH, datasets as D, ee_client, trees as T  # noqa: E402
from common import cases, get_rows, log_step, put_doc, put_rows, step_done  # noqa: E402

CORE_KM = 10.0                     # half-width of the event core used for change, land cover and crowns
FEAT_MAX = 6000
GEDI_MAX = 60000                   # footprints kept per case (random sample above this)
FIRE = {"fire"}
VOLC = {"volcanic"}
HANSEN = ["UMD/hansen/global_forest_change_2024_v1_12", "UMD/hansen/global_forest_change_2023_v1_11"]
S5P = {"CO": ("COPERNICUS/S5P/OFFL/L3_CO", "CO_column_number_density"), "SO2": ("COPERNICUS/S5P/OFFL/L3_SO2", "SO2_column_number_density")}
DW = "GOOGLE/DYNAMICWORLD/V1"
DW_NAMES = ["water", "trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub", "built", "bare", "snow_and_ice"]


# ------------------------------------------------------------------ helpers

def box(c: dict, half_km: float) -> list[float]:
    lat, lon = float(c["lat"]), float(c["lon"])
    dlat, dlon = half_km / 110.574, half_km / (111.320 * math.cos(math.radians(lat)))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


def rect(b) -> ee.Geometry:
    return ee.Geometry.Rectangle(b, None, False)


def geojson_rect(b) -> dict:
    return {"type": "Polygon", "coordinates": [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]]]}


def event_date(c: dict) -> date | None:
    try:
        return date.fromisoformat(c["event"])
    except ValueError:
        return None


def features_of(fc: ee.FeatureCollection) -> list[dict]:
    """All features, paging past the 5,000-element getInfo limit."""
    try:
        r = ee.data.computeFeatures({"expression": fc})
        return r.get("features", []) if isinstance(r, dict) else list(r)
    except Exception:  # noqa: BLE001  (older clients)
        out, n, step = [], fc.size().getInfo(), 4000
        lst = fc.toList(n)
        for i in range(0, n, step):
            out += ee.FeatureCollection(lst.slice(i, i + step)).getInfo()["features"]
        return out


# ------------------------------------------------------------------ steps

def gedi_footprints(c: dict) -> int:
    g = rect(box(c, float(c["box_half_km"])))
    ev = event_date(c)
    col = ee.ImageCollection(D.GEDI_L4A).filterBounds(g)
    months = col.aggregate_array("system:index").getInfo()

    def month(idx: str) -> list[dict]:
        img = ee.Image(col.filter(ee.Filter.eq("system:index", idx)).first())
        ok = img.select("l4_quality_flag").eq(1).And(img.select("degrade_flag").eq(0))
        s = img.select(["agbd", "agbd_se"]).updateMask(ok)
        fc = s.sample(region=g, scale=25, geometries=True, dropNulls=True, tileScale=4)
        day = img.date().format("YYYY-MM-dd").getInfo()
        rows = []
        for f in features_of(fc):
            lon, lat = f["geometry"]["coordinates"]
            rows.append({"lon": round(lon, 6), "lat": round(lat, 6), "month": day[:7], "agbd": round(f["properties"]["agbd"], 2),
                         "agbd_se": round(f["properties"].get("agbd_se") or 0, 2),
                         "period": "" if not ev else ("before" if day < ev.isoformat() else "after")})
        return rows

    rows = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for part in pool.map(month, months):
            rows += part
    total = len(rows)
    if total > GEDI_MAX:
        rows = random.Random(7).sample(rows, GEDI_MAX)
    n = put_rows("gedi_footprints", c["case_id"], rows, "GEDI L4A v2.1 monthly raster (LARSE/GEDI/GEDI04_A_002_MONTHLY) via Earth Engine",
                 f"{len(months)} monthly granules; quality_flag 1, degrade_flag 0; 25 m; {total} footprints found, {len(rows)} kept",
           "Dubayah et al. 2022, GEDI L4A Footprint Level Aboveground Biomass Density, Version 2.1, ORNL DAAC. doi:10.3334/ORNLDAAC/2056")
    return n


def gedi_features(c: dict) -> int:
    rows = get_rows("gedi_footprints", c["case_id"])
    for r in rows:
        r.pop("case_id", None)
    if not rows:
        return 0
    step = max(1, len(rows) // FEAT_MAX)
    rows = rows[::step][:FEAT_MAX]
    g = rect(box(c, float(c["box_half_km"])))
    dem = ee.ImageCollection(D.DEM).select("DEM").mosaic().setDefaultProjection("EPSG:4326", None, 30)
    terr = ee.Image.cat([dem.rename("elev"), ee.Terrain.slope(dem).rename("slope")])
    chm_col = ee.ImageCollection(T.META_CHM)
    proj = ee.Image(chm_col.first()).projection()
    chm = (chm_col.mosaic().select([0], ["chm"]).setDefaultProjection(proj)
           .reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(proj.atScale(25)))
    out = []
    by_year: dict[int, list] = {}
    for r in rows:
        by_year.setdefault(int(r["month"][:4]), []).append(r)
    for yr, rs in sorted(by_year.items()):
        s, e = f"{yr}-01-01", f"{yr + 1}-01-01"
        s2m = AN.s2(g, s, e).median()
        idx = ee.Image.cat([s2m, s2m.normalizedDifference(["B8", "B4"]).rename("ndvi"), s2m.normalizedDifference(["B8", "B12"]).rename("nbr"),
                            s2m.normalizedDifference(["B8", "B11"]).rename("ndmi")])
        s1m = AN.s1(g, s, e).median()
        dwp = ee.ImageCollection(DW).filterBounds(g).filterDate(s, e).select("trees").mean().rename("dw_trees")
        stack = ee.Image.cat([idx, s1m, terr, chm, dwp])
        fc = ee.FeatureCollection([ee.Feature(ee.Geometry.Point([float(r["lon"]), float(r["lat"])]), {"k": i}) for i, r in enumerate(rs)])
        smp = stack.sampleRegions(fc, scale=25, tileScale=4, geometries=False)
        vals = {f["properties"]["k"]: f["properties"] for f in features_of(smp)}
        for i, r in enumerate(rs):
            v = vals.get(i)
            if v:
                v.pop("k", None)
                out.append({**r, "feature_year": yr, **{k: (round(x, 4) if isinstance(x, float) else x) for k, x in v.items()}})
    n = put_rows("gedi_features", c["case_id"], out, "Earth Engine: Sentinel-2 SR (Cloud Score+), Sentinel-1 GRD, Copernicus DEM GLO-30, Meta/WRI 1 m canopy height, Dynamic World",
           "features of the footprint's own year; S2 reflectance x10000, S1 dB, CHM m (25 m mean), dw_trees = mean tree probability",
           "Copernicus Sentinel data; Tolan et al. 2024; Brown et al. 2022 (Dynamic World); Pasquarella et al. 2023 (Cloud Score+)")
    return n


def windows(c: dict) -> tuple[dict, dict]:
    return ({"start": c["before_start"], "end": c["before_end"]}, {"start": c["after_start"], "end": c["after_end"]})


def change(c: dict) -> int:
    b = box(c, CORE_KM)
    before, after = windows(c)
    r = CH.run(geojson_rect(b), before=before, after=after, auto_event=False, tiles=False)
    patches = r.pop("patches", []) or []
    feats = [{"type": "Feature", "geometry": q.pop("geometry"), "properties": q} for q in patches]
    put_doc(c["case_id"], "change_summary", r, "NusaCarbon change detection (backend/app/change.py) on Sentinel-2, Sentinel-1, Dynamic World, RADD, GEDI L4B",
           f"event core {2 * CORE_KM:g} x {2 * CORE_KM:g} km; before {before['start']}..{before['end']}, after {after['start']}..{after['end']}",
           "Key & Benson 2006 (dNBR); Reiche et al. 2021 (RADD); Brown et al. 2022 (Dynamic World); GEDI L4B (Dubayah et al. 2022)")
    put_doc(c["case_id"], "change_polygons", {"type": "FeatureCollection", "features": feats}, "NusaCarbon change detection",
            "largest changed patches", "", rows=len(feats))
    return 1


def dynamic_world(c: dict) -> int:
    g = rect(box(c, CORE_KM))
    before, after = windows(c)
    rows = []
    for name, w in (("before", before), ("after", after)):
        lab = ee.ImageCollection(DW).filterBounds(g).filterDate(w["start"], w["end"]).select("label").mode()
        r = ee.Image.pixelArea().divide(1e4).addBands(lab).reduceRegion(ee.Reducer.sum().group(1, "cls"), g, 20, maxPixels=1e10, bestEffort=True, tileScale=4).getInfo()
        for grp in r.get("groups", []):
            rows.append({"window": name, "start": w["start"], "end": w["end"], "class": DW_NAMES[int(grp["cls"])], "ha": round(grp["sum"], 1)})
    n = put_rows("dynamic_world", c["case_id"], rows, "Dynamic World V1 (GOOGLE/DYNAMICWORLD/V1), mode label per window", "event core, 20 m", "Brown et al. 2022, Scientific Data 9:251")
    return n


def crowns(c: dict) -> int:
    g = geojson_rect(box(c, CORE_KM))
    coords, tree_ha = T._plots(g, seed=7)
    if not coords:
        put_rows("crowns", c["case_id"], [], "no tree-cover plots found in the event core")
        return 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        patches = list(pool.map(lambda xy: T._patch(xy[0], xy[1]), coords))
    rows, plots = [], []
    for pi, ((lon, lat), patch) in enumerate(zip(coords, patches)):
        cr = T.crowns(patch)
        plots.append(cr)
        for k, t in enumerate(cr):
            a = A.tree(t["cd"], t["h"])
            rows.append({"plot": pi, "plot_lon": round(lon, 6), "plot_lat": round(lat, 6), "tree": k, "dx_m": t["x"], "dy_m": t["y"],
                         "height_m": t["h"], "crown_area_m2": t["ca"], "crown_diameter_m": t["cd"],
                         "stem_diameter_cm": a["stem_diameter_cm"], "stem_method": a["stem_method"],
                         "stem_jucker_cm": a["stem_candidates_cm"]["jucker2017"], "stem_formind_cm": a["stem_candidates_cm"]["formind_inverse"],
                         "crown_length_m": a["crown_length_m"], "bole_height_m": a["bole_height_m"],
                         "agb_chave_kg": a["agb_candidates_kg"]["chave2014"], "agb_formind_kg": a["agb_candidates_kg"]["formind_geometric"],
                         "agb_jucker_kg": a["agb_candidates_kg"]["jucker2017_direct"], "bgb_kg": a["bgb_kg"], "carbon_kg": a["carbon_kg"],
                         "co2e_t": a["co2e_t"]})
    n = put_rows("crowns", c["case_id"], rows, "Meta/WRI 1 m canopy height via Earth Engine; crowns by Dalponte & Coomes 2016 region growing; allometry app/allometry.py",
           f"{len(coords)} random 1 ha plots on tree cover in the event core. Canopy height map imagery 2017-2020: pre-event canopy for most cases",
           "Tolan et al. 2024; Dalponte & Coomes 2016; Jucker et al. 2017; FORMIND (Fischer et al. 2016); Chave et al. 2014; Huang et al. 2021")
    s = T.summarise(plots, tree_ha, simulated=False) if len(plots) >= 3 else {}
    prow = []
    for pi, cr in enumerate(plots):
        agb = sum(r["agb_chave_kg"] for r in rows if r["plot"] == pi) / 1000
        cc = sum(r["carbon_kg"] for r in rows if r["plot"] == pi) / 1000
        prow.append({"plot": pi, "lon": coords[pi][0], "lat": coords[pi][1], "trees": len(cr), "agb_mg_ha": round(agb, 2), "carbon_mg_ha": round(cc, 2)})
    put_rows("crown_plots", c["case_id"], prow, "derived from the crowns table", f"per 1 ha plot; area mean {s.get('agb_chave_mg_ha')} Mg/ha AGB", "")
    return n


def hansen(c: dict) -> int:
    g = rect(box(c, float(c["box_half_km"])))
    img = None
    for a in HANSEN:
        try:
            img = ee.Image(a)
            img.bandNames().getInfo()
            asset = a
            break
        except Exception:  # noqa: BLE001
            img = None
    if img is None:
        raise RuntimeError("no Hansen GFC asset available")
    forest = img.select("treecover2000").gte(30)
    loss = img.select("lossyear").updateMask(forest.And(img.select("loss").eq(1)))
    r = ee.Image.pixelArea().divide(1e4).addBands(loss).reduceRegion(ee.Reducer.sum().group(1, "y"), g, 30, maxPixels=1e11, bestEffort=True, tileScale=8).getInfo()
    rows = [{"year": 2000 + int(x["y"]), "loss_ha": round(x["sum"], 1)} for x in r.get("groups", [])]
    n = put_rows("hansen_loss", c["case_id"], rows, f"Hansen Global Forest Change ({asset})", "tree cover 2000 >= 30 %, study box, 30 m", "Hansen et al. 2013, Science 342:850-853")
    return n


def _daily(col: ee.ImageCollection, band: str, g: ee.Geometry, start: date, days: int, reducer, scale: int) -> list[dict]:
    seq = ee.List.sequence(0, days - 1)
    s = ee.Date(start.isoformat())

    def one(i):
        d0 = s.advance(i, "day")
        sub = col.filterDate(d0, d0.advance(1, "day")).select(band)
        v = ee.Algorithms.If(sub.size().gt(0), sub.mosaic().reduceRegion(reducer, g, scale, maxPixels=1e10, bestEffort=True).get(band), None)
        return ee.Feature(None, {"date": d0.format("YYYY-MM-dd"), "v": v, "images": sub.size()})
    return [f["properties"] for f in ee.FeatureCollection(seq.map(one)).getInfo()["features"]]


def firms(c: dict) -> int:
    ev = event_date(c)
    start = ev - timedelta(days=60)
    days = 150
    col = ee.ImageCollection(D.FIRMS)
    fire = col.map(lambda im: im.select("T21").gt(0).selfMask().rename("T21").copyProperties(im, ["system:time_start"]))
    core = _daily(fire, "T21", rect(box(c, CORE_KM)), start, days, ee.Reducer.count(), 1000)
    full = _daily(fire, "T21", rect(box(c, float(c["box_half_km"]))), start, days, ee.Reducer.count(), 1000)
    rows = [{"date": a["date"], "fire_pixels_core": a["v"] or 0, "fire_pixels_box": b["v"] or 0} for a, b in zip(core, full)]
    n = put_rows("firms_daily", c["case_id"], rows, "NASA FIRMS (MODIS 1 km, Earth Engine 'FIRMS')", f"active-fire pixels per day, {start} + {days} days; core 20 km, box 80 km",
           "Giglio et al. 2016, The collection 6 MODIS active fire detection algorithm; NASA FIRMS")
    return n


def s5p(c: dict) -> int:
    ev = event_date(c)
    gas = "CO" if c["group"] in FIRE else "SO2"
    asset, band = S5P[gas]
    start = ev - timedelta(days=60)
    if start < date(2018, 7, 1):
        start = date(2018, 7, 1)
    days = max(1, min(150, (ev + timedelta(days=90) - start).days))
    rows = _daily(ee.ImageCollection(asset), band, rect(box(c, float(c["box_half_km"]))), start, days, ee.Reducer.mean(), 7000)
    rows = [{"date": r["date"], f"{gas}_mol_m2": r["v"], "images": r["images"]} for r in rows]
    n = put_rows("s5p_daily", c["case_id"], rows, f"Copernicus Sentinel-5P TROPOMI {gas} (offline L3, Earth Engine)", f"daily box mean, mol/m2, from {start}",
           "Copernicus Sentinel-5P; Veefkind et al. 2012 (TROPOMI)")
    return n


STEPS = [("gedi_footprints", gedi_footprints, lambda c: True),
         ("gedi_features", gedi_features, lambda c: True),
         ("change", change, lambda c: bool(c["after_start"])),
         ("dynamic_world", dynamic_world, lambda c: bool(c["after_start"])),
         ("crowns", crowns, lambda c: True),
         ("hansen", hansen, lambda c: True),
         ("firms", firms, lambda c: c["group"] in FIRE and event_date(c)),
         ("s5p", s5p, lambda c: c["group"] in FIRE | VOLC and event_date(c) and event_date(c) >= date(2018, 9, 1))]


def main(argv: list[str]) -> None:
    force = "--force" in argv
    only = {a.upper() for a in argv if not a.startswith("--")}
    ee_client.require()
    for c in cases():
        if only and c["case_id"] not in only:
            continue
        cid = c["case_id"]
        print(f"\n{cid} {c['name']}")
        for name, fn, applies in STEPS:
            if not applies(c):
                continue
            if step_done(cid, name) and not force:
                print(f"  {name:16s} already there")
                continue
            t0 = time.time()
            try:
                n = fn(c)
                log_step(cid, name, True, n, round(time.time() - t0, 1))
                print(f"  {name:16s} ok  {n if n is not None else ''} rows  {time.time() - t0:.0f} s")
            except Exception as e:  # noqa: BLE001
                log_step(cid, name, False, None, round(time.time() - t0, 1), (str(e)[:400] + "\n" + traceback.format_exc()[-1200:]))
                print(f"  {name:16s} FAILED: {str(e)[:160]}")
    print("\ndone")


if __name__ == "__main__":
    main(sys.argv[1:])
