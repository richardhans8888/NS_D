"""Individual tree crowns on drone or aerial RGB imagery with DeepForest (Weinstein et al. 2020).

DeepForest is a RetinaNet object detector (ResNet-50 convolutional backbone + feature pyramid) pre-trained
on ~30 million crowns from NEON aerial imagery. It needs 10-50 cm RGB: drone orthomosaics or aerial photos,
NOT Sentinel-2 (10 m pixels are larger than a crown). For Indonesian tropical forest, Detectree2
(Ball et al. 2023, Mask R-CNN trained on Malaysian Borneo) is usually more accurate but needs detectron2,
which installs most easily on Linux with an NVIDIA GPU.

    pip install deepforest                       # or: bash setup-ml.sh --deepforest
    python -m ml.deepforest_count plot_ortho.tif --patch 400 --score 0.3

Writes <name>_crowns.csv (one box per tree, with score and crown area) and <name>_crowns.geojson when the
image is a GeoTIFF, then prints trees per hectare. Combine the crown count with tree heights (field plots or
the 1 m canopy-height map) and the Chave et al. (2014) equation in app/trees.py for plot biomass.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def run(path: str, patch: int = 400, overlap: float = 0.15, score: float = 0.3, res_m: float | None = None) -> dict:
    try:
        from deepforest import main as dfm
    except ImportError as e:
        raise SystemExit("DeepForest is not installed: run  bash setup-ml.sh --deepforest") from e
    model = dfm.deepforest()
    try:                                    # DeepForest >= 1.4
        model.load_model(model_name="weecology/deepforest-tree", revision="main")
    except (AttributeError, TypeError):     # older releases
        model.use_release()
    try:
        boxes = model.predict_tile(path=path, patch_size=patch, patch_overlap=overlap)
    except TypeError:
        boxes = model.predict_tile(raster_path=path, patch_size=patch, patch_overlap=overlap)
    boxes = boxes[boxes["score"] >= score].copy() if boxes is not None and len(boxes) else boxes
    p = Path(path)
    crs_info, transform = None, None
    try:
        import rasterio
        with rasterio.open(path) as src:
            transform, crs_info = src.transform, src.crs
            res_m = res_m or abs(src.transform.a)
            width_m, height_m = src.width * abs(src.transform.a), src.height * abs(src.transform.e)
    except Exception:  # noqa: BLE001
        width_m = height_m = None
    n = 0 if boxes is None else len(boxes)
    rows = []
    for _, b in (boxes.iterrows() if n else []):
        w, h = (b.xmax - b.xmin), (b.ymax - b.ymin)
        area = (w * res_m) * (h * res_m) * math.pi / 4 if res_m else None
        rows.append({"xmin": float(b.xmin), "ymin": float(b.ymin), "xmax": float(b.xmax), "ymax": float(b.ymax),
                     "score": round(float(b.score), 3), "crown_m2": round(area, 2) if area else None,
                     "crown_diameter_m": round(math.sqrt(4 * area / math.pi), 2) if area else None})
    csv_path = p.with_name(p.stem + "_crowns.csv")
    with open(csv_path, "w") as f:
        f.write(",".join(rows[0].keys()) + "\n" if rows else "xmin,ymin,xmax,ymax,score,crown_m2,crown_diameter_m\n")
        for r in rows:
            f.write(",".join("" if v is None else str(v) for v in r.values()) + "\n")
    out = {"image": str(p), "trees": n, "csv": str(csv_path), "score_threshold": score}
    if transform is not None:
        feats = []
        for r in rows:
            (x0, y0), (x1, y1) = transform * (r["xmin"], r["ymin"]), transform * (r["xmax"], r["ymax"])
            feats.append({"type": "Feature", "properties": {k: r[k] for k in ("score", "crown_m2", "crown_diameter_m")},
                          "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}})
        gj = p.with_name(p.stem + "_crowns.geojson")
        gj.write_text(json.dumps({"type": "FeatureCollection", "crs": str(crs_info), "features": feats}))
        out["geojson"] = str(gj)
    if width_m and height_m:
        ha = width_m * height_m / 1e4
        out["image_ha"] = round(ha, 2)
        out["trees_per_ha"] = round(n / ha, 1) if ha else None
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--patch", type=int, default=400)
    ap.add_argument("--overlap", type=float, default=0.15)
    ap.add_argument("--score", type=float, default=0.3)
    ap.add_argument("--res", type=float, default=None, help="pixel size in metres for non-georeferenced images")
    a = ap.parse_args()
    run(a.image, a.patch, a.overlap, a.score, a.res)
