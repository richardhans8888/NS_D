"""Open forest, biomass and terrain data (no login) for the 12 cases, cut into 500 m cells: the machine-learning table.

For each case's 80 x 80 km study box:
  Hansen Global Forest Change v1.12 (30 m): tree cover in 2000, the year each pixel lost its forest (2001-2024), land/water
  ESA CCI Biomass v5.01 (100 m): above-ground biomass (Mg/ha) in the year before the event, and its uncertainty
  Copernicus DEM GLO-30 (30 m): elevation and slope

are read straight from their public cloud copies (only the box is downloaded) and summarised per 500 m cell:

  ml_cells     one row per cell that had forest: forest cover, recent clearing nearby, distance to earlier clearing,
               to water and to the event, terrain, biomass; and what happened in the event years: share of the forest
               lost (loss_frac), hectares and tonnes of carbon lost
  hansen_loss  hectares of tree cover lost per year 2001-2024 in the box

Event years: the event year and the next (dated events); 2020-2024 for the ongoing conversion cases.

    python research/scripts/fetch_open.py            all 12 cases (about 3-6 minutes per case)
    python research/scripts/fetch_open.py B10 B12    only these
    python research/scripts/fetch_open.py --force    fetch again even when a case is already in the data file
Needs: numpy, scipy, rasterio  (pip install rasterio scipy)
"""
from __future__ import annotations

import math
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")      # do not list the cloud bucket on open
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("CPL_VSIL_CURL_CHUNK_SIZE", "1048576")

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.enums import Resampling  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402
from rasterio.warp import reproject  # noqa: E402
from rasterio.windows import from_bounds  # noqa: E402
from scipy import ndimage  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import cases, get_doc, has, put_rows  # noqa: E402

RES = 0.00025                 # Hansen pixel (degrees, ~28 m)
CELL = 18                     # pixels per cell side -> 0.0045 deg ~ 500 m
C_FRAC, ROOTS = 0.47, 1.25    # carbon fraction of biomass; roots = 0.25 x above-ground
HANSEN = "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/Hansen_GFC-2024-v1.12_{layer}_{lat}_{lon}.tif"
CCI = "https://dap.ceda.ac.uk/neodc/esacci/biomass/data/agb/maps/v5.01/geotiff/{year}/{tile}_ESACCI-BIOMASS-L4-{var}-MERGED-100m-{year}-fv5.0.tif"
DEM = "https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
CCI_YEARS = [2010, 2015, 2016, 2017, 2018, 2019, 2020, 2021]


def years(c: dict):
    """(first event year, last event year) and the CCI biomass year used as 'before'."""
    try:
        y = int(str(c["event"])[:4])
        return y, min(y + 1, 2024), max(v for v in CCI_YEARS if v <= y - 1)
    except ValueError:
        return 2020, 2024, 2019


def grid(c: dict):
    w, s, e, n = float(c["west"]), float(c["south"]), float(c["east"]), float(c["north"])
    step = RES * CELL
    w, n = math.floor(w / step) * step, math.ceil(n / step) * step
    cols, rows = math.ceil((e - w) / step) * CELL, math.ceil((n - s) / step) * CELL
    return w, n, rows, cols


def _tiles10(w, n, e, s):
    out = []
    for top in range(int(math.ceil(n / 10) * 10), int(math.floor(s / 10) * 10), -10):
        for left in range(int(math.floor(w / 10) * 10), int(math.ceil(e / 10) * 10), 10):
            out.append((top, left))
    return out


def _paste(url, dst, dst_tf, resampling, src_nodata=None, dst_nodata=0):
    """Read the part of a cloud GeoTIFF that covers dst and reproject it into dst (in place). Missing tiles are skipped."""
    h, w = dst.shape
    west, north = dst_tf.c, dst_tf.f
    east, south = west + w * dst_tf.a, north + h * dst_tf.e
    try:
        with rasterio.open("/vsicurl/" + url) as r:
            b = r.bounds
            if b.right <= west or b.left >= east or b.top <= south or b.bottom >= north:
                return False
            pad = 2 * abs(r.res[0])
            win = from_bounds(max(west - pad, b.left), max(south - pad, b.bottom), min(east + pad, b.right), min(north + pad, b.top), r.transform)
            win = win.round_offsets().round_lengths()
            a = r.read(1, window=win)
            reproject(a, dst, src_transform=r.window_transform(win), src_crs=r.crs, dst_transform=dst_tf, dst_crs="EPSG:4326",
                      resampling=resampling, src_nodata=src_nodata if src_nodata is not None else r.nodata, dst_nodata=dst_nodata,
                      init_dest_nodata=False)
            return True
    except rasterio.errors.RasterioIOError:
        return False


def hansen_layer(layer, w, n, rows, cols):
    tf = from_origin(w, n, RES, RES)
    out = np.zeros((rows, cols), np.uint8)
    for top, left in _tiles10(w, n, w + cols * RES, n - rows * RES):
        lat = f"{abs(top):02d}{'N' if top >= 0 else 'S'}"
        lon = f"{abs(left):03d}{'E' if left >= 0 else 'W'}"
        # no nodata on either side: newer GDAL (3.10+) otherwise shifts every valid 0 ("no loss") to 1 to avoid a nodata clash
        _paste(HANSEN.format(layer=layer, lat=lat, lon=lon), out, tf, Resampling.nearest, dst_nodata=None)
    return out


def cci_layer(year, var, w, n, rows, cols):
    tf = from_origin(w, n, RES, RES)
    out = np.full((rows, cols), np.nan, np.float32)
    for top, left in _tiles10(w, n, w + cols * RES, n - rows * RES):
        tile = f"{'N' if top >= 0 else 'S'}{abs(top):02d}{'E' if left >= 0 else 'W'}{abs(left):03d}"
        tmp = np.full((rows, cols), np.nan, np.float32)
        if _paste(CCI.format(year=year, tile=tile, var=var), tmp, tf, Resampling.nearest, dst_nodata=np.nan):
            out = np.where(np.isnan(out), tmp, out)
    return out


def dem_layer(w, n, rows, cols):
    tf = from_origin(w, n, RES, RES)
    out = np.full((rows, cols), np.nan, np.float32)
    s, e = n - rows * RES, w + cols * RES
    for lat in range(math.floor(s), math.ceil(n)):
        for lon in range(math.floor(w), math.ceil(e)):
            name = f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM"
            tmp = np.full((rows, cols), np.nan, np.float32)
            if _paste(DEM.format(n=name), tmp, tf, Resampling.bilinear, dst_nodata=np.nan):
                out = np.where(np.isnan(out), tmp, out)
    return np.nan_to_num(out, nan=0.0)        # ocean tiles do not exist: sea level


def block(a, how="mean"):
    r, c = a.shape[0] // CELL, a.shape[1] // CELL
    b = a[: r * CELL, : c * CELL].reshape(r, CELL, c, CELL)
    if how == "sum":
        return b.sum(axis=(1, 3))
    if how == "max":
        return b.max(axis=(1, 3))
    if how == "nanmean":
        with np.errstate(all="ignore"):
            return np.nanmean(b, axis=(1, 3))
    return b.mean(axis=(1, 3))


def km_dist(c, lon, lat):
    return 6371 * 2 * np.arcsin(np.sqrt(np.sin(np.radians(lat - c[1]) / 2) ** 2 +
                                        np.cos(np.radians(lat)) * np.cos(np.radians(c[1])) * np.sin(np.radians(lon - c[0]) / 2) ** 2))


def run(c: dict) -> int:
    t0 = time.time()
    cid = c["case_id"]
    y0, y1, ycci = years(c)
    w, n, rows, cols = grid(c)
    lat0 = n - rows * RES / 2
    px_m = (RES * 111320 * math.cos(math.radians(lat0)), RES * 110574)
    px_ha = px_m[0] * px_m[1] / 1e4
    print(f"  grid {rows} x {cols} px, {rows // CELL} x {cols // CELL} cells; event years {y0}-{y1}; biomass {ycci}", flush=True)
    tc = hansen_layer("treecover2000", w, n, rows, cols)
    ly = hansen_layer("lossyear", w, n, rows, cols)
    dm = hansen_layer("datamask", w, n, rows, cols)
    print(f"  Hansen read {time.time() - t0:.0f} s", flush=True)
    agb = cci_layer(ycci, "AGB", w, n, rows, cols)
    agb_sd = cci_layer(ycci, "AGB_SD", w, n, rows, cols)
    print(f"  CCI biomass read {time.time() - t0:.0f} s", flush=True)
    z = dem_layer(w, n, rows, cols)
    print(f"  DEM read {time.time() - t0:.0f} s", flush=True)

    land, water = dm == 1, dm == 2
    forest = (tc >= 30) & land
    lost_before = (ly > 0) & (ly < y0 - 2000)
    intact = forest & ~lost_before                                  # forest standing when the event began
    lost = intact & (ly >= y0 - 2000) & (ly <= y1 - 2000)            # ... and lost in the event years
    recent = forest & (ly >= y0 - 2003) & (ly < y0 - 2000)           # cleared in the 3 years before
    hansen_rows = [{"year": 2000 + v, "loss_ha": round(float(((ly == v) & forest).sum() * px_ha), 1)} for v in range(1, 25)]

    gy, gx = np.gradient(z, px_m[1], px_m[0])
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
    d_loss = ndimage.distance_transform_edt(~lost_before, sampling=(px_m[1], px_m[0])).astype(np.float32) / 1000 if lost_before.any() \
        else np.full(tc.shape, 50.0, np.float32)
    d_water = ndimage.distance_transform_edt(~water, sampling=(px_m[1], px_m[0])).astype(np.float32) / 1000 if water.any() \
        else np.full(tc.shape, 50.0, np.float32)
    agb_i = np.where(intact, np.nan_to_num(agb), 0.0)
    carbon_px = agb_i * px_ha * C_FRAC * ROOTS                       # t C per pixel (trees incl. roots)

    n_int = block(intact.astype(np.float32), "sum")
    n_for = block(forest.astype(np.float32), "sum")
    n_lost = block(lost.astype(np.float32), "sum")
    rec = block(recent.astype(np.float32), "sum")
    nbr = ndimage.uniform_filter(rec, 3, mode="nearest") / np.maximum(ndimage.uniform_filter(n_for, 3, mode="nearest"), 1)
    cells = {
        "tree_cover_2000": block(tc.astype(np.float32)),
        "forest_frac": n_int / CELL ** 2,
        "recent_clearing_frac": rec / np.maximum(n_for, 1),
        "nbr_recent_clearing_frac": nbr,
        "dist_old_clearing_km": block(d_loss),
        "dist_water_km": block(d_water),
        "water_frac": block(water.astype(np.float32)),
        "elevation_m": block(z),
        "slope_deg": block(slope),
        "slope_max_deg": block(slope, "max"),
        "biomass_mg_ha": block(np.where(intact, agb, np.nan), "nanmean"),
        "biomass_sd_mg_ha": block(np.where(intact, agb_sd, np.nan), "nanmean"),
        "carbon_stock_t": block(carbon_px, "sum"),
        "carbon_lost_t": block(np.where(lost, carbon_px, 0.0), "sum"),
        "forest_ha": n_int * px_ha,
        "lost_ha": n_lost * px_ha,
        "loss_frac": n_lost / np.maximum(n_int, 1),
    }
    r, cc = n_int.shape
    lat = n - (np.arange(r) + 0.5) * RES * CELL
    lon = w + (np.arange(cc) + 0.5) * RES * CELL
    LON, LAT = np.meshgrid(lon, lat)
    point = (float(c["lon"]), float(c["lat"]))
    cells["dist_event_km"] = km_dist(point, LON, LAT)
    ev = get_doc(cid, "usgs_event")
    if ev:
        ex, ey = ev["geometry"]["coordinates"][:2]
        cells["dist_epicentre_km"] = km_dist((ex, ey), LON, LAT)
    keep = n_int >= 0.05 * CELL ** 2                                   # cells with at least 5 % standing forest
    out = []
    for i, j in zip(*np.nonzero(keep)):
        row = {"row": int(i), "col": int(j), "lon": round(float(LON[i, j]), 5), "lat": round(float(LAT[i, j]), 5)}
        for k, a in cells.items():
            v = float(a[i, j])
            row[k] = None if math.isnan(v) else round(v, 4)
        out.append(row)
    src = ("Hansen GFC v1.12 (storage.googleapis.com/earthenginepartners-hansen), ESA CCI Biomass v5.01 (dap.ceda.ac.uk), "
           "Copernicus DEM GLO-30 (copernicus-dem-30m.s3.amazonaws.com)")
    put_rows("ml_cells", cid, out, src,
             f"500 m cells with >= 5 % standing forest in the 80 km box; event years {y0}-{y1}; biomass {ycci}; forest = tree cover 2000 >= 30 %",
             "Hansen et al. 2013, Science 342:850; Santoro & Cartus 2024, ESA Biomass CCI v5.01; Copernicus DEM GLO-30 (ESA 2021)")
    put_rows("hansen_loss", cid, hansen_rows, "Hansen GFC v1.12 (public tiles)", "tree cover 2000 >= 30 %, study box, 30 m", "Hansen et al. 2013")
    print(f"  {len(out)} forest cells, {int(sum(1 for o in out if (o['loss_frac'] or 0) >= 0.05))} with >= 5 % lost; "
          f"{sum(o['carbon_lost_t'] or 0 for o in out):,.0f} t C lost; {time.time() - t0:.0f} s", flush=True)
    return len(out)


def main(argv):
    only = {a.upper() for a in argv if not a.startswith("--")}
    force = "--force" in argv
    for c in cases():
        if only and c["case_id"] not in only:
            continue
        if not force and has("ml_cells", c["case_id"]):
            print(f"{c['case_id']} already there (use --force to fetch again)")
            continue
        print(f"{c['case_id']} {c['name']}", flush=True)
        try:
            run(c)
        except Exception as e:  # noqa: BLE001
            import traceback
            print(f"  FAILED: {e}\n{traceback.format_exc()[-800:]}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
