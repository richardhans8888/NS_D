"""Build the CNN training set from Earth Engine.

For random points on land in each region (config.REGIONS) a 128 x 128 patch at 10 m is downloaded with
ee.data.computePixels (no Drive export needed):

  inputs  Sentinel-2 SR median for the year (Cloud Score+ >= 0.6), 10 bands / 10000, NDVI, NDWI,
          Sentinel-1 VV / VH median (dB)
  labels  Dynamic World label mode for the same year (0-8; 255 where no clear observation)
  target  GEDI L4A AGBD (Mg/ha), quality-filtered monthly raster, mean over the year; NaN where no footprint

    python -m ml.data --per-region 60          # about 420 patches, ~200 MB
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np

from . import config as C


def _ee():
    sys.path.insert(0, str(C.ROOT.parent))
    from app import ee_client
    ee_client.require()
    import ee
    return ee


def stack(ee, g, start: str, end: str):
    """The 16-band image: 14 inputs + DW label + GEDI AGBD."""
    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(g).filterDate(start, end)
          .linkCollection(ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"), ["cs"])
          .map(lambda im: im.updateMask(im.select("cs").gte(0.6))).select(C.S2_BANDS).median().divide(10000))
    nd = s2.normalizedDifference(["B8", "B4"]).rename("NDVI")
    nw = s2.normalizedDifference(["B3", "B8"]).rename("NDWI")
    s1 = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(g).filterDate(start, end)
          .filter(ee.Filter.eq("instrumentMode", "IW")).filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
          .select(["VV", "VH"]).median())
    dw = (ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterBounds(g).filterDate(start, end).select("label").mode()
          .unmask(C.IGNORE).rename("label"))
    gedi = (ee.ImageCollection("LARSE/GEDI/GEDI04_A_002_MONTHLY").filterBounds(g).filterDate(start, end)
            .map(lambda im: im.updateMask(im.select("l4_quality_flag").eq(1)).updateMask(im.select("degrade_flag").eq(0)))
            .select("agbd").mean().unmask(-1).rename("agbd"))
    return ee.Image.cat([s2.unmask(0), nd.unmask(0), nw.unmask(0), s1.unmask(-25), dw, gedi]).toFloat()


def fetch_patch(ee, lon: float, lat: float, start: str, end: str) -> dict | None:
    deg = C.RES_M / 111320.0
    half = C.PATCH * deg / 2
    g = ee.Geometry.Rectangle([lon - half, lat - half, lon + half, lat + half])
    img = stack(ee, g, start, end)
    req = {"expression": img, "fileFormat": "NUMPY_NDARRAY",
           "grid": {"dimensions": {"width": C.PATCH, "height": C.PATCH},
                    "affineTransform": {"scaleX": deg, "shearX": 0, "translateX": lon - half,
                                        "shearY": 0, "scaleY": -deg, "translateY": lat + half},
                    "crsCode": "EPSG:4326"}}
    arr = ee.data.computePixels(req)
    names = arr.dtype.names
    cube = np.stack([arr[n] for n in names]).astype(np.float32)          # (16, H, W)
    x = cube[: C.IN_CH]
    x[C.CHANNELS.index("VV")] = np.clip(x[C.CHANNELS.index("VV")], -30, 5)
    x[C.CHANNELS.index("VH")] = np.clip(x[C.CHANNELS.index("VH")], -35, 0)
    y = cube[C.IN_CH].astype(np.uint8)
    agb = cube[C.IN_CH + 1]
    agb[agb < 0] = np.nan
    if (x[: len(C.S2_BANDS)].sum(0) == 0).mean() > 0.4:                   # mostly cloud / no data
        return None
    if (y == C.IGNORE).mean() > 0.5:
        return None
    return {"x": x.astype(np.float16), "y": y, "agb": agb.astype(np.float16), "lon": lon, "lat": lat}


def land_points(ee, box, n: int, seed: int) -> list[tuple[float, float]]:
    """Random points on land (ESA WorldCover not water / not no-data)."""
    g = ee.Geometry.Rectangle(box)
    wc = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map")
    land = wc.neq(80).And(wc.neq(0)).selfMask()
    pts = land.rename("l").sample(region=g, scale=500, numPixels=n * 6, seed=seed, geometries=True).limit(n)
    return [tuple(f["geometry"]["coordinates"]) for f in pts.getInfo()["features"]]


def build(per_region: int = 60, workers: int = 8, seed: int = 42, out: str | None = None) -> str:
    ee = _ee()
    start, end = C.YEAR_WINDOW
    jobs = []
    for name, (box, split) in C.REGIONS.items():
        pts = land_points(ee, box, per_region, seed)
        jobs += [(name, split, lon, lat) for lon, lat in pts]
        print(f"{name:14s} {split:5s} {len(pts)} points")
    random.Random(seed).shuffle(jobs)
    X, Y, A, meta = [], [], [], []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fetch_patch, ee, lon, lat, start, end): (name, split) for name, split, lon, lat in jobs}
        for i, f in enumerate(as_completed(futs), 1):
            name, split = futs[f]
            try:
                p = f.result()
            except Exception as e:  # noqa: BLE001
                print(f"  skip ({str(e)[:90]})")
                continue
            if p is None:
                continue
            X.append(p["x"]); Y.append(p["y"]); A.append(p["agb"])
            meta.append({"region": name, "split": split, "lon": p["lon"], "lat": p["lat"]})
            if i % 20 == 0:
                print(f"  {i}/{len(jobs)} requested · {len(X)} kept · {time.time() - t0:.0f}s")
    path = out or str(C.DATA_DIR / "patches.npz")
    np.savez_compressed(path, x=np.stack(X), y=np.stack(Y), agb=np.stack(A), meta=json.dumps(meta),
                        channels=json.dumps(C.CHANNELS), window=json.dumps(C.YEAR_WINDOW))
    n_gedi = int(np.isfinite(np.stack(A)).sum())
    print(f"saved {len(X)} patches to {path} · {n_gedi:,} GEDI pixels · {time.time() - t0:.0f}s")
    return path


def synthetic(n: int = 64, seed: int = 0, path: str | None = None) -> str:
    """Small fake dataset to test the pipeline without Earth Engine."""
    rng = np.random.default_rng(seed)
    X = rng.normal(0.1, 0.05, (n, C.IN_CH, C.PATCH, C.PATCH)).astype(np.float16)
    Y = np.zeros((n, C.PATCH, C.PATCH), np.uint8)
    A = np.full((n, C.PATCH, C.PATCH), np.nan, np.float16)
    yy, xx = np.mgrid[0:C.PATCH, 0:C.PATCH]
    meta = []
    for i in range(n):
        cx, cy, r = rng.integers(20, 108, 2).tolist() + [int(rng.integers(15, 45))]
        tree = (xx - cx) ** 2 + (yy - cy) ** 2 < r * r
        water = xx < rng.integers(0, 25)
        Y[i] = np.where(tree, 1, np.where(water, 0, 4))
        X[i, 6][tree] += 0.25; X[i, 10][tree] = 0.8; X[i, 11][water] = 0.4
        pts = rng.integers(0, C.PATCH, (40, 2))
        A[i, pts[:, 0], pts[:, 1]] = np.where(tree[pts[:, 0], pts[:, 1]], rng.normal(220, 40, 40), rng.normal(20, 8, 40))
        meta.append({"region": "synthetic", "split": ["train", "train", "train", "val", "test"][i % 5], "lon": 0, "lat": 0})
    path = path or str(C.DATA_DIR / "synthetic.npz")
    np.savez_compressed(path, x=X, y=Y, agb=A, meta=json.dumps(meta), channels=json.dumps(C.CHANNELS), window=json.dumps(["synthetic", ""]))
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-region", type=int, default=60)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--synthetic", action="store_true", help="fake data, for testing the pipeline only")
    a = ap.parse_args()
    print(synthetic() if a.synthetic else build(a.per_region, a.workers))
