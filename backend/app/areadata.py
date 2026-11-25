"""Everything measurable inside a selected box, for research.

Four tables, each downloadable as CSV:
  summary  - one row per variable (land cover, trees, biomass & carbon, soil, terrain, water, climate, fire)
  profile  - SoilGrids properties at six standard depths (0-5 ... 100-200 cm)
  series   - one row per year (forest loss, fire, rainfall, NDVI, temperature)
  grid     - the box cut into cells, one row per cell with every variable (ML-ready)

Every value carries its unit, dataset ID and the scale it was computed at. Nothing is modelled
here beyond unit conversion and the IPCC carbon chain (AGB x 0.47 x 44/12).
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import ee

from . import cache, config, datasets as D, ee_client

from .constants import CARBON_FRACTION as CF, CO2_PER_C as C2  # noqa: E402  (shared constants)
WC = [(10, "tree", "Tree cover"), (20, "shrub", "Shrubland"), (30, "grass", "Grassland"), (40, "crop", "Cropland"),
      (50, "built", "Built-up"), (60, "bare", "Bare / sparse vegetation"), (80, "water", "Permanent water"),
      (90, "wetland", "Herbaceous wetland"), (95, "mangrove", "Mangrove"), (100, "moss", "Moss and lichen")]
GREEN_WC = [10, 20, 30, 40, 90, 95, 100]
DEPTHS = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"]
# SoilGrids mapped units -> conventional units (ISRIC conversion factors)
SOIL = [("soc", "Soil organic carbon", "g/kg", 10), ("ocd", "Organic carbon density", "kg/m³", 10),
        ("bdod", "Bulk density", "kg/dm³", 100), ("clay", "Clay", "%", 10), ("silt", "Silt", "%", 10), ("sand", "Sand", "%", 10),
        ("phh2o", "pH (H₂O)", "pH", 10), ("nitrogen", "Total nitrogen", "g/kg", 100), ("cec", "Cation exchange capacity", "cmol(c)/kg", 10)]
SOURCES = {
    "worldcover": D.WORLDCOVER, "hansen": None, "eth": "users/nlang/ETH_GlobalCanopyHeight_2020_10m_v1",
    "l4b": "LARSE/GEDI/GEDI04_B_002", "l4a": D.GEDI_L4A, "soilgrids": "projects/soilgrids-isric/*_mean", "dem": D.DEM,
    "gsw": "JRC/GSW1_4/GlobalSurfaceWater", "chirps": D.CHIRPS, "era5": "ECMWF/ERA5_LAND/MONTHLY_AGGR",
    "modis": "MODIS/061/MOD13Q1", "firms": D.FIRMS,
}


def _hansen():
    return D.resolve("Hansen forest change") or D.HANSEN_CANDIDATES[0]


def area_ha(b) -> float:
    w, s, e, n = b
    return abs(e - w) * 111.32 * math.cos(math.radians((s + n) / 2)) * abs(n - s) * 110.57 * 100


def scale_for(ha: float) -> int:
    return 30 if ha < 50_000 else 100 if ha < 1_000_000 else 250 if ha < 10_000_000 else 1000 if ha < 100_000_000 else 2000


def _row(group, key, label, value, unit, source, note="", nd=2):
    v = None if value is None else round(value, nd) if isinstance(value, float) else value
    return {"group": group, "key": key, "label": label, "value": v, "unit": unit, "source": source, "note": note}


# ------------------------------------------------------------------ summary

def _summary(g, b, sc):
    ha = ee.Image.pixelArea().divide(1e4)
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    green = wc.remap(GREEN_WC, [1] * len(GREEN_WC), 0)
    h = ee.Image(_hansen())
    l4b = ee.Image(SOURCES["l4b"])
    eth = ee.Image(SOURCES["eth"])
    ocs = ee.Image("projects/soilgrids-isric/ocs_mean").select("ocs_0-30cm_mean")
    dcol = ee.ImageCollection(D.DEM).filterBounds(g).select("DEM")
    dem = dcol.mosaic().setDefaultProjection(dcol.first().projection())
    gsw = ee.Image(SOURCES["gsw"])
    sums = ee.Image.cat(
        [ha.rename("area"), ha.updateMask(green).unmask(0).rename("green")]
        + [ha.updateMask(wc.eq(c)).unmask(0).rename(k) for c, k, _ in WC]
        + [ha.updateMask(h.select("treecover2000").gte(30)).unmask(0).rename("tc30"),
           ha.updateMask(h.select("loss").eq(1)).unmask(0).rename("loss_all"),
           ha.updateMask(h.select("lossyear").gte(15)).unmask(0).rename("loss_15"),
           ha.updateMask(h.select("gain").eq(1)).unmask(0).rename("gain"),
           ha.updateMask(h.select("treecover2000").gte(30).And(h.select("loss").eq(0))).unmask(0).rename("tc_now"),
           ha.updateMask(gsw.select("occurrence").gte(90)).unmask(0).rename("water_perm"),
           ha.updateMask(gsw.select("max_extent").eq(1)).unmask(0).rename("water_max"),
           ha.updateMask(green.And(l4b.select("MU").mask())).unmask(0).rename("l4b_ha"),
           l4b.select("MU").multiply(ha).updateMask(green).unmask(0).rename("agb"),
           l4b.select("SE").multiply(ha).updateMask(green).unmask(0).rename("agb_se"),
           ocs.multiply(ha).unmask(0).rename("ocs_t"), ha.updateMask(ocs.mask()).unmask(0).rename("ocs_ha")])
    r_sum = sums.reduceRegion(ee.Reducer.sum(), g, sc, maxPixels=1e10, tileScale=8, bestEffort=True)
    stat = ee.Reducer.mean().combine(ee.Reducer.minMax(), "", True).combine(ee.Reducer.percentile([90]), "", True)
    r_tc = h.select("treecover2000").rename("tc").reduceRegion(ee.Reducer.mean(), g, sc, maxPixels=1e10, tileScale=8, bestEffort=True)
    r_ch = eth.updateMask(wc.eq(10).Or(wc.eq(95))).rename("ch").reduceRegion(stat, g, max(sc, 10), maxPixels=1e10, tileScale=8, bestEffort=True)
    r_dem = ee.Image.cat([dem.rename("elev"), ee.Terrain.slope(dem).rename("slope")]).reduceRegion(stat, g, max(sc, 30), maxPixels=1e10, tileScale=8, bestEffort=True)
    r_occ = gsw.select("occurrence").rename("occ").reduceRegion(ee.Reducer.mean(), g, max(sc, 30), maxPixels=1e10, tileScale=8, bestEffort=True)
    # GEDI L4A footprints (all months): count and mean
    col = ee.ImageCollection(D.GEDI_L4A).filterBounds(g).map(
        lambda im: im.updateMask(im.select("l4_quality_flag").eq(1)).updateMask(im.select("degrade_flag").eq(0)).select("agbd"))
    a = col.select("agbd")
    big = area_ha(b) > 5_000_000      # footprint count at 25 m is too slow for very large boxes
    r_l4a = None if big else ee.Image.cat([a.count().rename("n"), a.sum().rename("s")]).reduceRegion(ee.Reducer.sum(), g, 25, maxPixels=1e12, tileScale=16, bestEffort=True)
    # climate (last 5 full years)
    y1 = date.today().year - 1
    rain = ee.ImageCollection(D.CHIRPS).filterDate(f"{y1 - 4}-01-01", f"{y1 + 1}-01-01").sum().divide(5).rename("rain")
    temp = ee.ImageCollection(SOURCES["era5"]).filterDate(f"{y1 - 4}-01-01", f"{y1 + 1}-01-01").select("temperature_2m").mean().subtract(273.15).rename("t2m")
    ndvi = ee.ImageCollection(SOURCES["modis"]).filterDate(f"{y1}-01-01", f"{y1 + 1}-01-01").select("NDVI").mean().multiply(0.0001).rename("ndvi")
    r_clim = ee.Image.cat([rain, temp, ndvi]).reduceRegion(ee.Reducer.mean(), g, max(sc, 500), maxPixels=1e10, tileScale=8, bestEffort=True)
    fire = ee.ImageCollection(D.FIRMS).filterDate(f"{y1 - 4}-01-01", f"{y1 + 1}-01-01").select("T21").count().rename("fire")
    r_fire = fire.reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e10, tileScale=8, bestEffort=True)
    parts = {"sum": r_sum, "tc": r_tc, "ch": r_ch, "dem": r_dem, "occ": r_occ, "clim": r_clim, "fire": r_fire}
    if r_l4a is not None:
        parts["l4a"] = r_l4a
    out = ee.Dictionary(parts).getInfo()
    return out, y1


def _summary_rows(o, y1, sc) -> list[dict]:
    S = o.get("sum") or {}
    g = lambda k: float(S.get(k) or 0)  # noqa: E731
    area, green = g("area") or 1, g("green")
    rows = [_row("Area", "area_ha", "Selected area", area, "ha", "geometry"),
            _row("Area", "green_ha", "Green (vegetated) land", green, "ha", SOURCES["worldcover"], "WorldCover classes 10,20,30,40,90,95,100"),
            _row("Area", "green_pct", "Green share", 100 * green / area, "%", SOURCES["worldcover"])]
    for c, k, lab in WC:
        rows.append(_row("Land cover", f"lc_{k}_ha", lab, g(k), "ha", SOURCES["worldcover"], f"class {c}; {100 * g(k) / area:.2f}% of area"))
    tc, ch, l4a = o.get("tc") or {}, o.get("ch") or {}, o.get("l4a") or {}
    rows += [
        _row("Trees", "tree_cover_ha", "Tree cover (WorldCover 2021)", g("tree") + g("mangrove"), "ha", SOURCES["worldcover"], "trees + mangrove"),
        _row("Trees", "treecover2000_mean", "Mean tree canopy cover, year 2000", tc.get("tc"), "%", _hansen()),
        _row("Trees", "forest2000_ha", "Forest in 2000 (canopy ≥ 30%)", g("tc30"), "ha", _hansen()),
        _row("Trees", "forest_remaining_ha", "Forest 2000 not lost since", g("tc_now"), "ha", _hansen(), "canopy ≥ 30% in 2000 and no recorded loss"),
        _row("Trees", "loss_2001_ha", "Tree-cover loss since 2001", g("loss_all"), "ha", _hansen()),
        _row("Trees", "loss_2015_ha", "Tree-cover loss since 2015", g("loss_15"), "ha", _hansen()),
        _row("Trees", "gain_ha", "Tree-cover gain 2000–2012", g("gain"), "ha", _hansen()),
        _row("Trees", "canopy_mean_m", "Canopy height, mean", ch.get("ch_mean"), "m", SOURCES["eth"], "tree + mangrove pixels"),
        _row("Trees", "canopy_p90_m", "Canopy height, 90th percentile", ch.get("ch_p90"), "m", SOURCES["eth"]),
        _row("Trees", "canopy_max_m", "Canopy height, max", ch.get("ch_max"), "m", SOURCES["eth"]),
    ]
    l4b = g("l4b_ha")
    mu = g("agb") / l4b if l4b else None
    se = g("agb_se") / l4b if l4b else None
    agb = mu * green if mu is not None else None
    n = float(l4a.get("n") or 0)
    rows += [
        _row("Biomass & carbon", "gedi_l4a_footprints", "GEDI L4A footprints (quality-filtered)", int(n) if o.get("l4a") is not None else None, "count", SOURCES["l4a"],
             "all months since 2019" if o.get("l4a") is not None else "skipped: box over 50,000 km²; draw a smaller box for footprint counts"),
        _row("Biomass & carbon", "gedi_l4a_agbd_mean", "GEDI L4A mean footprint biomass", (float(l4a.get("s") or 0) / n) if n else None, "Mg/ha", SOURCES["l4a"]),
        _row("Biomass & carbon", "l4b_agbd_mean", "GEDI L4B mean biomass density (green land)", mu, "Mg/ha", SOURCES["l4b"]),
        _row("Biomass & carbon", "l4b_agbd_se", "GEDI L4B standard error", se, "Mg/ha", SOURCES["l4b"]),
        _row("Biomass & carbon", "l4b_coverage_pct", "L4B coverage of green land", 100 * l4b / green if green else None, "%", SOURCES["l4b"]),
        _row("Biomass & carbon", "agb_t", "Above-ground biomass", agb, "t dry matter", SOURCES["l4b"], "mean AGBD × green area", 0),
        _row("Biomass & carbon", "carbon_t", "Above-ground carbon", agb * CF if agb is not None else None, "t C", "IPCC 2006 CF 0.47", "", 0),
        _row("Biomass & carbon", "co2e_t", "Above-ground CO₂e", agb * CF * C2 if agb is not None else None, "t CO₂e", "× 44/12", "", 0),
        _row("Biomass & carbon", "co2e_ci90_t", "CO₂e 90% interval (±)", 1.645 * se * green * CF * C2 if se is not None else None, "t CO₂e", "z 1.645, SE fully correlated", "", 0),
        _row("Biomass & carbon", "co2e_per_ha", "CO₂e density, green land", agb * CF * C2 / green if agb and green else None, "t CO₂e/ha", ""),
    ]
    ocs_ha = g("ocs_ha")
    rows += [
        _row("Soil", "soc_stock_0_30_t_ha", "Soil organic carbon stock 0–30 cm", g("ocs_t") / ocs_ha if ocs_ha else None, "t C/ha", "projects/soilgrids-isric/ocs_mean"),
        _row("Soil", "soc_stock_0_30_t", "Soil organic carbon 0–30 cm, total", g("ocs_t"), "t C", "projects/soilgrids-isric/ocs_mean", "", 0),
        _row("Soil", "soc_co2e_0_30_t", "Soil organic carbon 0–30 cm as CO₂e", g("ocs_t") * C2, "t CO₂e", "× 44/12", "not added to above-ground", 0),
    ]
    d = o.get("dem") or {}
    rows += [_row("Terrain", "elev_mean_m", "Elevation, mean", d.get("elev_mean"), "m", D.DEM), _row("Terrain", "elev_min_m", "Elevation, min", d.get("elev_min"), "m", D.DEM),
             _row("Terrain", "elev_max_m", "Elevation, max", d.get("elev_max"), "m", D.DEM), _row("Terrain", "slope_mean_deg", "Slope, mean", d.get("slope_mean"), "°", D.DEM),
             _row("Terrain", "slope_p90_deg", "Slope, 90th percentile", d.get("slope_p90"), "°", D.DEM)]
    rows += [_row("Water", "water_permanent_ha", "Permanent surface water (occurrence ≥ 90%)", g("water_perm"), "ha", SOURCES["gsw"], "1984–2021"),
             _row("Water", "water_max_extent_ha", "Water ever observed (max extent)", g("water_max"), "ha", SOURCES["gsw"]),
             _row("Water", "water_occurrence_mean", "Mean water occurrence", (o.get("occ") or {}).get("occ"), "%", SOURCES["gsw"])]
    c = o.get("clim") or {}
    rows += [_row("Climate", "rain_mm_yr", f"Rainfall, mean {y1 - 4}–{y1}", c.get("rain"), "mm/yr", D.CHIRPS),
             _row("Climate", "t2m_c", f"Air temperature 2 m, mean {y1 - 4}–{y1}", c.get("t2m"), "°C", SOURCES["era5"]),
             _row("Climate", "ndvi_mean", f"NDVI, mean {y1}", c.get("ndvi"), "index", SOURCES["modis"], "MODIS 250 m, 16-day"),
             _row("Fire", "fire_pixel_days", f"Active-fire pixel-days {y1 - 4}–{y1}", (o.get("fire") or {}).get("fire"), "count", D.FIRMS, "1 km cells × days with detection")]
    for r in rows:
        r["scale_m"] = sc
    return rows


# ------------------------------------------------------------------ soil profile

def _profile(g, sc):
    imgs = []
    for k, _, _, _ in SOIL:
        imgs.append(ee.Image(f"projects/soilgrids-isric/{k}_mean").select([f"{k}_{d}_mean" for d in DEPTHS], [f"{k}|{d}" for d in DEPTHS]))
    r = ee.Image.cat(imgs).reduceRegion(ee.Reducer.mean(), g, max(sc, 250), maxPixels=1e10, tileScale=8, bestEffort=True).getInfo()
    rows = []
    for d in DEPTHS:
        row = {"depth": d, "top_cm": int(d.split("-")[0]), "bottom_cm": int(d.split("-")[1].replace("cm", ""))}
        for k, _, unit, f in SOIL:
            v = r.get(f"{k}|{d}")
            row[f"{k}"] = round(v / f, 3) if v is not None else None
        rows.append(row)
    return rows


# ------------------------------------------------------------------ annual series

def _series(g, y0, y1, sc):
    h = ee.Image(_hansen())
    ha = ee.Image.pixelArea().divide(1e4)
    big = max(sc, 500)

    def year(y):
        y = ee.Number(y)
        s = ee.Date.fromYMD(y, 1, 1)
        e = s.advance(1, "year")
        loss = ha.updateMask(h.select("lossyear").eq(y.subtract(2000))).reduceRegion(ee.Reducer.sum(), g, sc, maxPixels=1e10, tileScale=8, bestEffort=True).get("area")
        fire = ee.ImageCollection(D.FIRMS).filterDate(s, e).select("T21").count().reduceRegion(ee.Reducer.sum(), g, 1000, maxPixels=1e10, tileScale=8, bestEffort=True).get("T21")
        rain = ee.ImageCollection(D.CHIRPS).filterDate(s, e).sum().reduceRegion(ee.Reducer.mean(), g, big, maxPixels=1e10, tileScale=8, bestEffort=True).get("precipitation")
        ndvi = ee.ImageCollection(SOURCES["modis"]).filterDate(s, e).select("NDVI").mean().reduceRegion(ee.Reducer.mean(), g, big, maxPixels=1e10, tileScale=8, bestEffort=True).get("NDVI")
        t2m = ee.ImageCollection(SOURCES["era5"]).filterDate(s, e).select("temperature_2m").mean().reduceRegion(ee.Reducer.mean(), g, big, maxPixels=1e10, tileScale=8, bestEffort=True).get("temperature_2m")
        return ee.Dictionary({"year": y, "loss_ha": loss, "fire_pixel_days": fire, "rain_mm": rain, "ndvi": ndvi, "t2m": t2m})

    rows = ee.List.sequence(y0, y1).map(year).getInfo()
    out = []
    for r in rows:
        out.append({"year": int(r["year"]), "forest_loss_ha": round(r["loss_ha"], 2) if r.get("loss_ha") is not None and r["year"] <= 2024 else None,
                    "fire_pixel_days": int(r["fire_pixel_days"] or 0) if r.get("fire_pixel_days") is not None else None,
                    "rain_mm": round(r["rain_mm"], 1) if r.get("rain_mm") is not None else None,
                    "ndvi": round(r["ndvi"] * 0.0001, 4) if r.get("ndvi") is not None else None,
                    "t2m_c": round(r["t2m"] - 273.15, 2) if r.get("t2m") is not None else None})
    return out


# ------------------------------------------------------------------ grid

def cells(b, n):
    w, s, e, nn = b
    dx, dy = (e - w) / n, (nn - s) / n
    out = []
    for j in range(n):
        for i in range(n):
            out.append({"cell": f"r{j:02d}c{i:02d}", "row": j, "col": i,
                        "bbox": [w + i * dx, s + j * dy, w + (i + 1) * dx, s + (j + 1) * dy]})
    return out


def _grid(b, n, sc):
    cs = cells(b, n)
    fc = ee.FeatureCollection([ee.Feature(ee.Geometry.Rectangle(c["bbox"], None, False), {"cell": c["cell"]}) for c in cs])
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    green = wc.remap(GREEN_WC, [1] * len(GREEN_WC), 0)
    h = ee.Image(_hansen())
    l4b = ee.Image(SOURCES["l4b"])
    dcol = ee.ImageCollection(D.DEM).select("DEM")
    dem = dcol.mosaic().setDefaultProjection(dcol.first().projection())
    y1 = date.today().year - 1
    img = ee.Image.cat([
        green.rename("green_frac"), wc.eq(10).Or(wc.eq(95)).rename("tree_frac"), wc.eq(40).rename("crop_frac"),
        wc.eq(50).rename("built_frac"), wc.eq(80).rename("water_frac"),
        h.select("treecover2000").rename("treecover2000"), h.select("loss").rename("loss_frac"),
        h.select("lossyear").gte(15).rename("loss15_frac"),
        ee.Image(SOURCES["eth"]).rename("canopy_m"),
        l4b.select("MU").updateMask(green).rename("agbd_l4b"), l4b.select("SE").updateMask(green).rename("agbd_se"),
        ee.Image("projects/soilgrids-isric/ocs_mean").select("ocs_0-30cm_mean").rename("soc_t_ha"),
        ee.Image("projects/soilgrids-isric/clay_mean").select("clay_0-5cm_mean").divide(10).rename("clay_pct"),
        ee.Image("projects/soilgrids-isric/phh2o_mean").select("phh2o_0-5cm_mean").divide(10).rename("ph"),
        dem.rename("elev_m"), ee.Terrain.slope(dem).rename("slope_deg"),
        ee.Image(SOURCES["gsw"]).select("occurrence").unmask(0).rename("water_occ"),
        ee.ImageCollection(D.CHIRPS).filterDate(f"{y1 - 4}-01-01", f"{y1 + 1}-01-01").sum().divide(5).rename("rain_mm_yr"),
        ee.ImageCollection(SOURCES["modis"]).filterDate(f"{y1}-01-01", f"{y1 + 1}-01-01").select("NDVI").mean().multiply(0.0001).rename("ndvi"),
    ])
    cell_m = max(30, min(1000, int(((b[2] - b[0]) * 111320 / n) / 25)))
    red = img.reduceRegions(fc, ee.Reducer.mean(), max(sc, cell_m), tileScale=8)
    fire = ee.ImageCollection(D.FIRMS).filterDate(f"{y1 - 4}-01-01", f"{y1 + 1}-01-01").select("T21").count().unmask(0)
    fred = fire.reduceRegions(fc, ee.Reducer.sum(), 1000, tileScale=8)
    info, finfo = red.getInfo(), fred.getInfo()
    fires = {f["properties"]["cell"]: f["properties"].get("sum") for f in finfo.get("features", [])}
    by = {f["properties"]["cell"]: f["properties"] for f in info.get("features", [])}
    rows = []
    for c in cs:
        p = by.get(c["cell"], {})
        w, s, e, nn = c["bbox"]
        a = area_ha(c["bbox"])
        gf = p.get("green_frac")
        mu = p.get("agbd_l4b")
        row = {"cell": c["cell"], "row": c["row"], "col": c["col"], "lon": round((w + e) / 2, 5), "lat": round((s + nn) / 2, 5),
               "west": round(w, 5), "south": round(s, 5), "east": round(e, 5), "north": round(nn, 5), "area_ha": round(a, 1)}
        for k in ("green_frac", "tree_frac", "crop_frac", "built_frac", "water_frac", "loss_frac", "loss15_frac"):
            row[k] = round(p[k], 4) if p.get(k) is not None else None
        for k in ("treecover2000", "canopy_m", "agbd_l4b", "agbd_se", "soc_t_ha", "clay_pct", "ph", "elev_m", "slope_deg", "water_occ", "rain_mm_yr", "ndvi"):
            row[k] = round(p[k], 3) if p.get(k) is not None else None
        row["co2e_t"] = round(mu * a * (gf or 0) * CF * C2, 1) if mu is not None and gf is not None else None
        row["fire_pixel_days"] = int(fires.get(c["cell"]) or 0)
        rows.append(row)
    return rows


# ------------------------------------------------------------------ public

def extract(bbox: list[float], grid_n: int = 12, years: tuple[int, int] | None = None) -> dict:
    grid_n = max(2, min(30, int(grid_n)))
    y1 = date.today().year - 1
    y0, y1 = years or (2001, y1)
    key = {"bbox": [round(v, 4) for v in bbox], "grid": grid_n, "years": [y0, y1]}
    hit = cache.get("areadata", key)
    if hit:
        return hit | {"cached": True}
    ha = area_ha(bbox)
    sc = scale_for(ha)
    if config.SIMULATE_EE:
        from . import sim
        out = sim.area_data(bbox, grid_n, y0, y1, sc)
        return cache.put("areadata", key, out)
    ee_client.require()
    g = ee.Geometry.Rectangle(bbox, None, False)
    errors = {}
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="area") as pool:
        jobs = {"summary": pool.submit(_summary, g, bbox, sc), "profile": pool.submit(_profile, g, sc),
                "series": pool.submit(_series, g, y0, y1, sc), "grid": pool.submit(_grid, bbox, grid_n, sc)}
        res = {}
        for k, f in jobs.items():
            try:
                res[k] = f.result()
            except Exception as e:  # noqa: BLE001
                errors[k] = str(e)[:300]
    summary = _summary_rows(*res["summary"], sc) if "summary" in res else []
    out = {"bbox": bbox, "area_ha": round(ha, 1), "scale_m": sc, "grid_n": grid_n, "years": [y0, y1],
           "summary": summary, "profile": res.get("profile", []), "series": res.get("series", []), "grid": res.get("grid", []),
           "soil_vars": [{"key": k, "label": l, "unit": u} for k, l, u, _ in SOIL], "errors": errors,
           "sources": {k: (v or _hansen()) for k, v in SOURCES.items()}}
    if not errors:
        cache.put("areadata", key, out)
    return out
