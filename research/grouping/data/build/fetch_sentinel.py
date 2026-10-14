"""Before / after satellite measurements for every 500 m cell of every site (the data the detector learns from).

    python fetch_sentinel.py              all sites missing from the table
    python fetch_sentinel.py B10 G15      only these
    python fetch_sentinel.py --force      fetch again

Sentinel-2 L2A (optical, Element84 Earth Search on AWS, no login)
    cloud-free median composite of the BEFORE window and of the AFTER window (scene classification mask: keep
    vegetation, bare soil, water); bands green, red, NIR, SWIR1, SWIR2 read from the COG overviews at ~80 m and
    averaged to 100 m, then to the 500 m cell. Indices:
        NDVI  = (NIR - red) / (NIR + red)            greenness            drops when trees die
        NBR   = (NIR - SWIR2) / (NIR + SWIR2)        burn ratio           drops after fire (dNBR = before - after)
        NDMI  = (NIR - SWIR1) / (NIR + SWIR1)        leaf water           drops with drought / damage
        MNDWI = (green - SWIR1) / (green + SWIR1)    open water           rises in floods
        bright = mean(green, red, NIR)               brightness           rises under ash
Sentinel-1 RTC (radar, Microsoft Planetary Computer, anonymous token)
    median gamma0 VV and VH in dB, before and after; share of 100 m pixels that look like open water (VV < -18 dB).
    Radar sees through cloud, smoke and ash: optical change without radar change = "Hidden" (apparent) loss.

Output: table 'sentinel_cells' in grouping_data.sqlite (one row per case_id, row, col; same grid as ml_cells).
"""
from __future__ import annotations

import math
import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.update({"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
                   "GDAL_HTTP_MULTIRANGE": "YES", "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES", "VSI_CACHE": "TRUE",
                   "AWS_NO_SIGN_REQUEST": "YES", "GDAL_HTTP_MAX_RETRY": "3", "GDAL_HTTP_RETRY_DELAY": "1"})

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

DB = Path(os.getenv("NC_DB") or Path(__file__).resolve().parents[1] / "grouping_data.sqlite")
RES30 = 0.00025            # Hansen pixel; the cell grid is 18 of these
CELL = 18
SUB = 5                    # 5 x 5 pixels of 0.0009 deg (~100 m) per 500 m cell
PX = RES30 * CELL / SUB
MAX_S2, MAX_S1 = 24, 12    # observations per window
S2_KEEP = {4, 5, 6, 11}    # SCL classes kept: vegetation, bare soil, water, snow/bright (ash)
EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"


def cases():
    con = sqlite3.connect(DB)
    df = pd.read_sql("SELECT * FROM cases ORDER BY case_id", con)
    con.close()
    return df.to_dict("records")


def grid(c):
    """Same grid as research/scripts/fetch_open.py, at 100 m (5 x 5 per cell)."""
    w, s, e, n = float(c["west"]), float(c["south"]), float(c["east"]), float(c["north"])
    step = RES30 * CELL
    w, n = math.floor(w / step) * step, math.ceil(n / step) * step
    cols, rows = math.ceil((e - w) / step), math.ceil((n - s) / step)
    return w, n, rows, cols


def windows(c):
    if c["event"] == "ongoing":
        return ("2020-01-01", "2020-12-31"), ("2024-01-01", "2024-12-31")
    return (c["before_start"], c["before_end"]), (c["after_start"], c["after_end"])


def read_to_grid(href, tf, shape, nearest=False, target_m=80):
    """Read a cloud GeoTIFF from its overview closest to ~80 m and warp it onto the 100 m lat/lon grid."""
    with rasterio.open(href) as src:
        res = abs(src.res[0])
        ovs = src.overviews(1)
        level = None
        for i, f in enumerate(ovs):
            if res * f <= target_m * 1.01:
                level = i
    kw = {"overview_level": level} if level is not None else {}
    with rasterio.open(href, **kw) as src:
        with WarpedVRT(src, crs="EPSG:4326", transform=tf, width=shape[1], height=shape[0],
                       resampling=Resampling.nearest if nearest else Resampling.average, src_nodata=src.nodata or 0, nodata=0) as vrt:
            return vrt.read(1).astype(np.float32)


def _scale(item, asset):
    """DN -> surface reflectance. Earth Search already removes the processing-baseline-04 offset when
    'earthsearch:boa_offset_applied' is true (checked: DNs then match older baselines), so the offset is used only
    for baseline >= 04.00 scenes where it was not applied."""
    rb = (asset.extra_fields or {}).get("raster:bands") or [{}]
    scale = float(rb[0].get("scale", 1e-4))
    p = item.properties
    if p.get("earthsearch:boa_offset_applied"):
        return scale, 0.0
    try:
        newer = float(p.get("s2:processing_baseline", "0")) >= 4.0
    except ValueError:
        newer = False
    return scale, (-0.1 if newer else 0.0)


def s2_composite(bbox, win, tf, shape):
    from pystac_client import Client
    items = []
    for coll in ("sentinel-2-l2a", "sentinel-2-c1-l2a"):
        try:
            s = Client.open(EARTH_SEARCH).search(collections=[coll], bbox=bbox, datetime=f"{win[0]}/{win[1]}",
                                                 query={"eo:cloud_cover": {"lt": 80}}, max_items=300)
            items = sorted(s.items(), key=lambda it: it.properties.get("eo:cloud_cover", 100))[:MAX_S2]
        except Exception as e:  # noqa: BLE001
            print("    search failed", coll, str(e)[:120], flush=True)
        if items:
            break
    bands = {"green": "green", "red": "red", "nir": "nir", "swir16": "swir16", "swir22": "swir22"}

    def one(it):
        try:
            scl = read_to_grid(it.assets["scl"].href, tf, shape, nearest=True)
            ok = np.isin(scl, list(S2_KEEP))
            if ok.mean() < 0.01:
                return None
            out = []
            for b in bands:
                a = it.assets[b]
                sc, of = _scale(it, a)
                dn = read_to_grid(a.href, tf, shape)
                v = np.where(ok & (dn > 0), np.clip(dn * sc + of, 0.0, 1.5), np.nan)
                out.append(v.astype(np.float16))
            return np.stack(out)
        except Exception as e:  # noqa: BLE001
            print("    scene failed", it.id, str(e)[:100], flush=True)
            return None

    with ThreadPoolExecutor(8) as ex:
        stack = [r for r in ex.map(one, items) if r is not None]
    if not stack:
        return None, 0
    arr = np.stack(stack).astype(np.float32)                     # obs, band, y, x
    nobs = np.isfinite(arr[:, 2]).sum(0)
    with np.errstate(all="ignore"):
        med = np.nanmedian(arr, axis=0)
    return dict(zip(bands, med)) | {"n": nobs}, len(stack)


def s1_composite(bbox, win, tf, shape):
    import planetary_computer as pc
    from pystac_client import Client
    try:
        cat = Client.open(PC, modifier=pc.sign_inplace)
        items = list(cat.search(collections=["sentinel-1-rtc"], bbox=bbox, datetime=f"{win[0]}/{win[1]}", max_items=200).items())
    except Exception as e:  # noqa: BLE001
        print("    S1 search failed", str(e)[:120], flush=True)
        return None, 0
    # spread the observations over the window (several tiles per date are fine: they fill different parts)
    items = sorted(items, key=lambda it: it.datetime)
    if len(items) > MAX_S1 * 3:
        idx = np.linspace(0, len(items) - 1, MAX_S1 * 3).astype(int)
        items = [items[i] for i in idx]

    def one(it):
        try:
            vv = read_to_grid(it.assets["vv"].href, tf, shape)
            vh = read_to_grid(it.assets["vh"].href, tf, shape)
            m = (vv > 0) & (vh > 0)
            if m.mean() < 0.01:
                return None
            return np.stack([np.where(m, vv, np.nan), np.where(m, vh, np.nan)]).astype(np.float32)
        except Exception as e:  # noqa: BLE001
            print("    S1 scene failed", it.id, str(e)[:100], flush=True)
            return None

    with ThreadPoolExecutor(8) as ex:
        stack = [r for r in ex.map(one, items) if r is not None]
    if not stack:
        return None, 0
    arr = np.stack(stack)
    with np.errstate(all="ignore"):
        med = np.nanmedian(arr, axis=0)
        vv_db, vh_db = 10 * np.log10(med[0]), 10 * np.log10(med[1])
        water = np.nanmean(np.where(np.isfinite(arr[:, 0]), (10 * np.log10(arr[:, 0]) < -18).astype(float), np.nan), axis=0)
    return {"vv": vv_db, "vh": vh_db, "water": water, "n": np.isfinite(arr[:, 0]).sum(0)}, len(stack)


def to_cells(a, rows, cols, how="mean"):
    b = a[:rows * SUB, :cols * SUB].reshape(rows, SUB, cols, SUB)
    with np.errstate(all="ignore"):
        return np.nansum(b, axis=(1, 3)) if how == "sum" else np.nanmean(b, axis=(1, 3))


def nd(a, b):
    with np.errstate(all="ignore"):
        s = a + b
        return np.where(s > 0.02, np.clip((a - b) / s, -1, 1), np.nan)


def run(c):
    cid = c["case_id"]
    w, n, rows, cols = grid(c)
    tf = from_origin(w, n, PX, PX)
    shape = (rows * SUB, cols * SUB)
    bbox = (w, n - rows * RES30 * CELL, w + cols * RES30 * CELL, n)
    bw, aw = windows(c)
    t0 = time.time()
    out = {}
    for tag, win in (("b", bw), ("a", aw)):
        s2, k2 = s2_composite(bbox, win, tf, shape)
        print(f"  S2 {tag} {win[0]}..{win[1]}: {k2} scenes ({time.time() - t0:.0f} s)", flush=True)
        if s2:
            g, r, nir, s1_, s2_ = s2["green"], s2["red"], s2["nir"], s2["swir16"], s2["swir22"]
            for k, v in {"ndvi": nd(nir, r), "nbr": nd(nir, s2_), "ndmi": nd(nir, s1_), "mndwi": nd(g, s1_),
                         "bright": (g + r + nir) / 3}.items():
                out[f"{k}_{tag}"] = to_cells(v, rows, cols)
            out[f"s2_obs_{tag}"] = to_cells(s2["n"].astype(np.float32), rows, cols)
            out[f"s2_scenes_{tag}"] = np.full((rows, cols), k2, np.float32)
        s1, k1 = s1_composite(bbox, win, tf, shape)
        print(f"  S1 {tag}: {k1} scenes ({time.time() - t0:.0f} s)", flush=True)
        if s1:
            for k in ("vv", "vh", "water"):
                out[f"{k}_{tag}"] = to_cells(s1[k], rows, cols)
            out[f"s1_obs_{tag}"] = to_cells(s1["n"].astype(np.float32), rows, cols)
    for k in ("ndvi", "nbr", "ndmi", "mndwi", "bright", "vv", "vh", "water"):
        if f"{k}_b" in out and f"{k}_a" in out:
            out[f"d_{k}"] = out[f"{k}_a"] - out[f"{k}_b"]          # after minus before (dNBR in the burn literature = -d_nbr)
    if not out:
        return 0
    con = sqlite3.connect(DB)
    cells = pd.read_sql("SELECT row, col FROM ml_cells WHERE case_id = ?", con, params=[cid])
    df = cells.copy()
    df.insert(0, "case_id", cid)
    for k, a in out.items():
        df[k] = a[cells["row"].values, cells["col"].values].round(4)
    df["before_window"], df["after_window"] = f"{bw[0]}..{bw[1]}", f"{aw[0]}..{aw[1]}"
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "sentinel_cells" in have:
        con.execute("DELETE FROM sentinel_cells WHERE case_id = ?", (cid,))
        old = [r[1] for r in con.execute("PRAGMA table_info(sentinel_cells)")]
        for k in df.columns:
            if k not in old:
                con.execute(f'ALTER TABLE sentinel_cells ADD COLUMN "{k}"')
    df.to_sql("sentinel_cells", con, if_exists="append", index=False)
    con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,datetime('now'))",
                ("sentinel_cells", cid, len(df), "Sentinel-2 L2A (Earth Search, AWS); Sentinel-1 RTC (Microsoft Planetary Computer)",
                 f"median composites, before {bw[0]}..{bw[1]}, after {aw[0]}..{aw[1]}; ~80 m overviews averaged to 100 m and to the 500 m cell",
                 "Copernicus Sentinel-1/2 data (ESA); Element84 Earth Search; Microsoft Planetary Computer"))
    con.commit(); con.close()
    print(f"  {cid}: {len(df):,} cells written ({time.time() - t0:.0f} s)", flush=True)
    return len(df)


def main(argv):
    only = {a.upper() for a in argv if not a.startswith("--")}
    force = "--force" in argv
    con = sqlite3.connect(DB)
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    done = {r[0] for r in con.execute("SELECT DISTINCT case_id FROM sentinel_cells")} if "sentinel_cells" in have else set()
    con.close()
    for c in cases():
        if (only and c["case_id"] not in only) or (c["case_id"] in done and not force):
            continue
        print(f"{c['case_id']} {c['name']}", flush=True)
        try:
            run(c)
        except Exception as e:  # noqa: BLE001
            import traceback
            print("  FAILED", e, traceback.format_exc()[-600:], flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
