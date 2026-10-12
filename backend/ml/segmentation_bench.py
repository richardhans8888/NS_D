"""Benchmark the crown segmentation (app/trees.py) on synthetic forests where every tree is known.

Each synthetic 128 m patch is drawn from FORMIND geometry: stem diameters log-normal around 28 cm, height and
crown diameter from FORMIND's power laws with +-15-20 % scatter, crowns as domes, tallest trees on top. The
segmentation never sees the truth; detected tops are matched to true tops within 3 m (one-to-one).

Reported: precision, recall, F1 for detection; bias and MAE of crown diameter against the true crown and against
the part of the crown that is actually visible from above. Trees less than half visible are excluded from the
truth (no method can see them). Output: ml/models/segmentation_bench.json

    python -m ml.segmentation_bench            (from backend/)

This checks that the algorithm is implemented correctly and how it degrades with density. It is not a field
validation: for that, compare against crowns digitised on NusaCarbon drone lidar.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import allometry as A, trees as T  # noqa: E402

OUT = Path(__file__).resolve().parent / "models" / "segmentation_bench.json"


def forest(rng: random.Random, n: int):
    P = T.PATCH
    h = np.zeros((P, P))
    yy, xx = np.indices(h.shape)
    tr = []
    for _ in range(n):
        d = min(150.0, rng.lognormvariate(math.log(28), 0.45))
        tr.append((A.h_formind(d) * rng.uniform(.85, 1.15), A.cd_formind(d) * rng.uniform(.8, 1.2), rng.uniform(0, P), rng.uniform(0, P)))
    owner, best = np.full(h.shape, -1), np.zeros(h.shape)
    for i, (ht, cd, cy, cx) in enumerate(tr):
        r = np.hypot(yy - cy, xx - cx) / (cd / 2)
        v = np.where(r <= 1, ht * (1 - .35 * r ** 2), 0)
        m = v > best
        best[m], owner[m] = v[m], i
    vis = np.bincount(owner[owner >= 0].ravel(), minlength=len(tr))
    h = best + np.random.default_rng(rng.randrange(1 << 30)).normal(0, .4, h.shape)
    return np.clip(h, 0, None), tr, vis


def bench(density: int, seeds: int = 8) -> dict:
    tp = fp = fn = 0
    err, err_vis = [], []
    for s in range(seeds):
        rng = random.Random(1000 * density + s)
        h, tr, vis = forest(rng, int(density * T.PATCH ** 2 / 1e4))
        lab, (rr, cc, _) = T.segment(h)
        area = np.bincount(lab.ravel(), minlength=len(rr) + 1)[1:]
        lo, hi = 14, T.PATCH - 14
        truth = [(i, t) for i, t in enumerate(tr) if vis[i] >= 0.5 * math.pi * (t[1] / 2) ** 2 and lo < t[2] < hi and lo < t[3] < hi]
        det = [(k, r, c) for k, (r, c) in enumerate(zip(rr.tolist(), cc.tolist())) if lo < r < hi and lo < c < hi]
        used = set()
        for i, t in truth:
            best, bd = None, 3.0
            for k, r, c in det:
                if k not in used and (dd := math.hypot(r - t[2], c - t[3])) < bd:
                    best, bd = k, dd
            if best is None:
                fn += 1
                continue
            used.add(best)
            tp += 1
            cd = 2 * math.sqrt(area[best] / math.pi)
            err.append(cd - t[1])
            err_vis.append(cd - 2 * math.sqrt(vis[i] / math.pi))
        fp += len(det) - len(used)
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    e, ev = np.array(err), np.array(err_vis)
    return {"trees_per_ha": density, "matched": tp, "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(2 * p * r / max(p + r, 1e-9), 3), "cd_bias_m": round(float(e.mean()), 2),
            "cd_mae_m": round(float(np.abs(e).mean()), 2), "cd_mae_visible_m": round(float(np.abs(ev).mean()), 2)}


def main() -> None:
    rows = [bench(d) for d in (120, 200, 280)]
    out = {"rows": rows, "segmentation": T.SEG, "windows": T.WINDOWS,
           "note": "Synthetic forests from FORMIND geometry; checks the implementation, not field accuracy."}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    for r in rows:
        print(r)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
