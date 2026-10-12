"""Individual trees from the 1 m Meta / WRI canopy height map: crowns, whole-tree allometry, carbon.

Height map   Tolan et al. 2024 (Remote Sensing of Environment 300:113888): 1 m canopy height from satellite RGB,
             ViT encoder + convolutional decoder trained on aerial lidar, MAE 2.8 m.
Sampling     N random 1 ha plots on tree cover (ESA WorldCover class 10). For each plot a 128 m x 128 m patch of
             the height map is fetched at 1 m (Earth Engine computePixels) and segmented here, in Python.
Tree tops    local maxima, variable window (radius 1 m below 20 m, 2 m above; after Popescu & Wynne 2004),
             at least 5 m tall.
Crowns       region growing from each top (Dalponte & Coomes 2016, the itcSegment algorithm): a pixel joins a crown
             when it is above th_seed x the top height, above th_crown x the crown's mean height, no higher than
             1.05 x the top, and within the maximum crown radius. Crowns grow together one ring at a time; a pixel
             contested by two crowns goes to the taller tree.
Per tree     crown area -> crown diameter; top -> height; then app/allometry.py: stem diameter (Jucker et al. 2017
             or the model trained on measured trees), crown length and clear-bole height (FORMIND), biomass
             (Chave et al. 2014, with FORMIND and Jucker as cross-checks), roots and carbon.
Scaling      per-plot sums -> mean +- 1.645 x SE over plots -> x tree-covered area.

Caveats      the height map sees only the top layer: understorey trees are invisible and touching crowns of
             similar height can merge, so counts are "canopy-dominant trees" and biomass is a lower bound
             cross-check of GEDI, not a replacement.
"""
from __future__ import annotations

import math
import random
from concurrent.futures import ThreadPoolExecutor

from . import allometry as A

META_CHM = "projects/sat-io/open-datasets/facebook/meta-canopy-height"
MIN_H = 5.0
N_PLOTS = 24
PLOT_R = 56.42            # m -> 1 ha circle
PATCH = 128               # m (and pixels): the plot plus a margin so edge crowns are whole
H_BINS = list(range(5, 61, 5))
CD_BINS = list(range(0, 31, 3))
# Dalponte & Coomes 2016 region growing. Their defaults are th_seed 0.45 / th_crown 0.55; 0.50 / 0.65 and the
# smaller windows below scored best on the synthetic benchmark (ml/segmentation_bench.py: F1 0.91, crown-diameter
# MAE 0.5 m at 200 trees/ha). Re-tune on NusaCarbon drone-lidar crowns before quoting field accuracy.
SEG = {"th_seed": 0.50, "th_crown": 0.65, "max_crown_d": 30.0}
# variable-window tree-top filter: (radius in px, from height, to height)
WINDOWS = [(1, MIN_H, 20), (2, 20, 1e9)]
RHO = A.FUNCTIONAL_TYPES["mixed"]["rho"]


# ------------------------------------------------------------------ segmentation (numpy)

def _np():
    import numpy as np
    return np


def local_maxima(h):
    """Variable-window tree tops. Returns (rows, cols, heights) sorted tallest first."""
    np = _np()
    H, W = h.shape
    pad = 4
    hp = np.pad(h, pad, constant_values=-1)
    tops = np.zeros_like(h, dtype=bool)
    for r, lo, hi in WINDOWS:
        m = np.full(h.shape, -1.0)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    m = np.maximum(m, hp[pad + dy:pad + dy + H, pad + dx:pad + dx + W])
        tops |= (h >= lo) & (h < hi) & (h >= m)
    rr, cc = np.nonzero(tops)
    hh = h[rr, cc]
    order = np.argsort(-hh, kind="stable")
    rr, cc, hh = rr[order], cc[order], hh[order]
    # flat tops: keep one pixel per plateau (drop a top within 1 px of a taller/earlier one)
    keep, taken = [], set()
    for i, (r, c) in enumerate(zip(rr.tolist(), cc.tolist())):
        if any((r + a, c + b) in taken for a in (-1, 0, 1) for b in (-1, 0, 1)):
            continue
        taken.add((r, c)); keep.append(i)
    return rr[keep], cc[keep], hh[keep]


def segment(h, px_m: float = 1.0, p: dict = SEG):
    """Dalponte & Coomes (2016) region growing. Returns (label image, tops). Label k (1..n) = k-th tallest top."""
    np = _np()
    h = np.nan_to_num(np.asarray(h, dtype=float), nan=0.0)
    rr, cc, hh = local_maxima(h)
    n = len(rr)
    lab = np.zeros(h.shape, dtype=np.int32)
    if n == 0:
        return lab, (rr, cc, hh)
    lab[rr, cc] = np.arange(1, n + 1)
    seed_h = np.concatenate([[0.0], hh])
    seed_r = np.concatenate([[0], rr]).astype(float)
    seed_c = np.concatenate([[0], cc]).astype(float)
    max_r_px = p["max_crown_d"] / 2 / px_m
    yy, xx = np.indices(h.shape)
    big = n + 1
    for _ in range(int(max_r_px) + 2):
        s = np.bincount(lab.ravel(), weights=h.ravel(), minlength=n + 1)
        c = np.bincount(lab.ravel(), minlength=n + 1)
        mean_h = np.where(c > 0, s / np.maximum(c, 1), 0)
        # smallest non-zero neighbour label = the tallest neighbouring crown
        L = np.where(lab > 0, lab, big)
        nb = np.full(h.shape, big)
        nb[1:, :] = np.minimum(nb[1:, :], L[:-1, :]); nb[:-1, :] = np.minimum(nb[:-1, :], L[1:, :])
        nb[:, 1:] = np.minimum(nb[:, 1:], L[:, :-1]); nb[:, :-1] = np.minimum(nb[:, :-1], L[:, 1:])
        cand = (lab == 0) & (nb < big) & (h >= MIN_H * 0.4)
        if not cand.any():
            break
        k = np.where(cand, nb, 0)
        dist = np.hypot(yy - seed_r[k], xx - seed_c[k])
        ok = cand & (h > seed_h[k] * p["th_seed"]) & (h > mean_h[k] * p["th_crown"]) & (h <= seed_h[k] * 1.05) & (dist <= max_r_px)
        if not ok.any():
            break
        lab[ok] = k[ok]
    return lab, (rr, cc, hh)


def crowns(h, px_m: float = 1.0, centre=None, radius_m: float = PLOT_R) -> list[dict]:
    """Crowns whose top lies inside the plot circle: height, area, diameter, position."""
    np = _np()
    lab, (rr, cc, hh) = segment(h, px_m)
    if len(rr) == 0:
        return []
    area = np.bincount(lab.ravel(), minlength=len(rr) + 1)[1:] * px_m * px_m
    cy, cx = centre if centre is not None else (h.shape[0] / 2, h.shape[1] / 2)
    out = []
    for i, (r, c, ht) in enumerate(zip(rr.tolist(), cc.tolist(), hh.tolist())):
        if math.hypot((r - cy) * px_m, (c - cx) * px_m) > radius_m:
            continue
        ca = float(area[i])
        out.append({"h": round(ht, 1), "ca": round(ca, 1), "cd": round(2 * math.sqrt(ca / math.pi), 2),
                    "x": round((c - cx) * px_m, 1), "y": round((cy - r) * px_m, 1)})
    return out


# ------------------------------------------------------------------ Earth Engine side

def _chm():
    import ee
    return ee.ImageCollection(META_CHM).mosaic().select([0], ["h"])


def _plots(geom: dict, seed: int = 7):
    import ee
    from . import datasets as D, geo
    g = geo.to_ee(geom)
    tree_cover = ee.ImageCollection(D.WORLDCOVER).first().select("Map").eq(10)
    pts = (ee.FeatureCollection.randomPoints(g.buffer(-PLOT_R), N_PLOTS * 3, seed)
           .map(lambda f: f.set("tc", tree_cover.reduceRegion(ee.Reducer.mean(), f.geometry().buffer(PLOT_R), 30).get("Map")))
           .filter(ee.Filter.gte("tc", 0.5)).limit(N_PLOTS))
    tree_ha = (ee.Image.pixelArea().divide(1e4).updateMask(tree_cover)
               .reduceRegion(ee.Reducer.sum(), g, max(10, geo.scale_for(geo.area_ha(geom))), maxPixels=1e12, bestEffort=True).get("area"))
    r = ee.Dictionary({"pts": pts.geometry().coordinates(), "tree_ha": tree_ha}).getInfo()
    coords = r.get("pts") or []
    if coords and isinstance(coords[0], (int, float)):
        coords = [coords]
    return coords, r.get("tree_ha")


def _patch(lon: float, lat: float):
    import ee
    np = _np()
    dy = 1 / 111320.0
    dx = dy / max(math.cos(math.radians(lat)), 0.2)
    x0, y0 = lon - PATCH / 2 * dx, lat + PATCH / 2 * dy
    req = {"expression": _chm().unmask(0), "fileFormat": "NUMPY_NDARRAY",
           "grid": {"dimensions": {"width": PATCH, "height": PATCH},
                    "affineTransform": {"scaleX": dx, "shearX": 0, "translateX": x0, "shearY": 0, "scaleY": -dy, "translateY": y0},
                    "crsCode": "EPSG:4326"}}
    arr = ee.data.computePixels(req)
    return np.asarray(arr["h"], dtype=float)


def count(geom: dict, green_tree_ha: float | None = None, seed: int = 7, ftype: str = "mixed") -> dict:
    coords, tree_ha = _plots(geom, seed)
    if len(coords) < 3:
        return {"ok": False, "reason": f"Only {len(coords)} tree-covered 1 ha plots fit inside the area (need 3+)", "simulated": False}
    with ThreadPoolExecutor(max_workers=8) as pool:
        patches = list(pool.map(lambda c: _patch(c[0], c[1]), coords))
    plots = [crowns(p) for p in patches]
    return summarise(plots, green_tree_ha or tree_ha, simulated=False, ftype=ftype,
                     hmean=[float(p[p >= MIN_H].mean()) for p in patches if (p >= MIN_H).any()])


# ------------------------------------------------------------------ simulated height map (offline mode)

def synthetic_patch(rng: random.Random, density: float = 1.0):
    """A plausible 128 m patch: trees with FORMIND-consistent crowns, drawn as rounded domes, tallest on top."""
    np = _np()
    h = np.zeros((PATCH, PATCH))
    yy, xx = np.indices(h.shape)
    n = int(rng.uniform(170, 260) * density * (PATCH * PATCH) / 1e4)
    trees = []
    for _ in range(n):
        d = min(150.0, rng.lognormvariate(math.log(28), 0.45))
        ht = A.h_formind(d) * rng.uniform(0.85, 1.15)
        cd = A.cd_formind(d) * rng.uniform(0.8, 1.2)
        trees.append((ht, cd, rng.uniform(0, PATCH), rng.uniform(0, PATCH)))
    for ht, cd, cy, cx in sorted(trees):
        r = np.hypot(yy - cy, xx - cx) / (cd / 2)
        dome = np.where(r <= 1, ht * (1 - 0.35 * r ** 2), 0)
        h = np.maximum(h, dome)
    noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0, 0.4, h.shape)
    return np.clip(h + noise, 0, None)


def simulate(geom: dict, area_ha: float, seed: int) -> dict:
    rng = random.Random(seed)
    patches = [synthetic_patch(rng, rng.uniform(0.8, 1.2)) for _ in range(12)]
    plots = [crowns(p) for p in patches]
    return summarise(plots, area_ha * 0.42, simulated=True, hmean=[float(p[p >= MIN_H].mean()) for p in patches])


# ------------------------------------------------------------------ summary

def _ci(vals: list[float]) -> tuple[float, float]:
    n = len(vals)
    m = sum(vals) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    return m, 1.645 * sd / math.sqrt(n)


def summarise(plots: list[list[dict]], tree_ha: float | None, simulated: bool, ftype: str = "mixed", hmean=None) -> dict:
    n = len(plots)
    if n < 3:
        return {"ok": False, "reason": f"Only {n} plots (need 3+)", "simulated": simulated}
    per = {"n": [], "agb": [], "agb_formind": [], "agb_jucker": [], "bgb": [], "c": []}
    all_trees = []
    for trees in plots:
        sums = dict.fromkeys(per, 0.0)
        for t in trees:
            a = A.tree(t["cd"], t["h"], ftype)
            t2 = {**t, "d": a["stem_diameter_cm"], "cl": a["crown_length_m"], "bole": a["bole_height_m"],
                  "agb": a["agb_kg"], "agb_f": a["agb_candidates_kg"]["formind_geometric"], "agb_j": a["agb_candidates_kg"]["jucker2017_direct"],
                  "bgb": a["bgb_kg"], "c": a["carbon_kg"], "d_jucker": a["stem_candidates_cm"]["jucker2017"],
                  "d_formind": a["stem_candidates_cm"]["formind_inverse"], "d_method": a["stem_method"]}
            all_trees.append(t2)
            sums["n"] += 1; sums["agb"] += t2["agb"]; sums["agb_formind"] += t2["agb_f"]; sums["agb_jucker"] += t2["agb_j"]
            sums["bgb"] += t2["bgb"]; sums["c"] += t2["c"]
        for k in per:
            per[k].append(sums[k] / (1 if k == "n" else 1000))      # trees/ha, Mg/ha
    m_n, ci_n = _ci(per["n"])
    m_agb, ci_agb = _ci(per["agb"])
    m_c, ci_c = _ci(per["c"])
    nt = max(len(all_trees), 1)
    hist = [[t for t in all_trees if lo <= t["h"] < lo + 5] for lo in H_BINS]
    cdh = [[t for t in all_trees if lo <= t["cd"] < lo + 3] for lo in CD_BINS]
    mean = lambda xs, k: round(sum(x[k] for x in xs) / len(xs), 1) if xs else None   # noqa: E731
    big = sorted(all_trees, key=lambda t: -t["agb"])
    sample = big[:12] + random.Random(3).sample(big[12:], min(28, max(len(big) - 12, 0)))
    total = m_n * tree_ha if tree_ha else None
    co2_ha = m_c * A.CO2_PER_C
    ml = A.ml_model()
    ft = A.FUNCTIONAL_TYPES.get(ftype, A.FUNCTIONAL_TYPES["mixed"])
    return {
        "ok": True, "simulated": simulated, "plots": n, "plot_ha": 1.0, "functional_type": ftype,
        "trees_per_ha": round(m_n, 1), "trees_per_ha_ci90": round(ci_n, 1),
        "tree_cover_ha": round(tree_ha, 1) if tree_ha else None,
        "trees_total": round(total) if total else None,
        "trees_total_ci90": round(ci_n * tree_ha) if tree_ha else None,
        "mean_top_height_m": mean(all_trees, "h"),
        "mean_canopy_height_m": round(sum(hmean) / len(hmean), 1) if hmean else None,
        "mean_crown_diameter_m": mean(all_trees, "cd"), "mean_stem_diameter_cm": mean(all_trees, "d"),
        "mean_crown_length_m": mean(all_trees, "cl"), "mean_bole_height_m": mean(all_trees, "bole"),
        "height_hist": [{"from": lo, "to": lo + 5, "trees": round(len(b) / n, 1), "dbh_cm": mean(b, "d") or 0,
                         "agb_kg": round(sum(t["agb"] for t in b) / len(b)) if b else 0} for lo, b in zip(H_BINS, hist)],
        "cd_hist": [{"from": lo, "to": lo + 3, "trees": round(len(b) / n, 1), "dbh_cm": mean(b, "d") or 0} for lo, b in zip(CD_BINS, cdh)],
        "agb_chave_mg_ha": round(m_agb, 1), "agb_chave_ci90": round(ci_agb, 1),
        "agb_methods_mg_ha": {"chave2014": round(m_agb, 1), "formind_geometric": round(sum(per["agb_formind"]) / n, 1),
                              "jucker2017_direct": round(sum(per["agb_jucker"]) / n, 1)},
        "bgb_mg_ha": round(sum(per["bgb"]) / n, 1),
        "carbon_mg_ha": round(m_c, 1), "carbon_ci90": round(ci_c, 1),
        "co2e_t_ha": round(co2_ha, 1), "co2e_total_t": round(co2_ha * tree_ha) if tree_ha else None,
        "stem_method": all_trees[0]["d_method"] if all_trees else "jucker2017",
        "stem_methods_mean_cm": {"jucker2017": mean(all_trees, "d_jucker"), "formind_inverse": mean(all_trees, "d_formind")},
        "trees_sampled": nt,
        "sample_trees": [{k: t[k] for k in ("h", "cd", "ca", "d", "cl", "bole", "agb", "agb_f", "agb_j", "bgb", "c")} for t in sample],
        "segmentation": {**SEG, "min_height_m": MIN_H, "patch_m": PATCH, "method": "Dalponte & Coomes 2016 region growing"},
        "allometry": {"equation": "AGB = 0.0673 x (rho D^2 H)^0.976 (Chave et al. 2014, eq. 4)",
                      "h_to_d": "D = 0.486 (H x CD)^0.802 (Jucker et al. 2017, Indo-Malaya tropical angiosperms)" if not ml else f"D from {ml.get('name')} trained on measured trees",
                      "rho": ft["rho"], "E": None, "crown_length": f"CL = {ft['cl0']} x H (FORMIND)",
                      "roots": f"BGB = {A.ROOT_SHOOT} x AGB (Huang et al. 2021)"},
        "ml_model": {k: ml.get(k) for k in ("name", "metrics", "n_train", "n_test")} if ml else None,
        "method": "Crowns segmented on the Meta/WRI 1 m canopy height map (tops by variable window, crowns by Dalponte & Coomes 2016 region growing) in random 1 ha plots on ESA WorldCover tree cover; each tree rebuilt from crown diameter and height",
        "caveat": "Canopy-dominant trees only: understorey is invisible to the canopy-height map (MAE about 2.8 m) and touching crowns of similar height can merge. Crown length, clear-bole height and roots are modelled, not measured.",
        "sources": ["Tolan et al. 2024, Remote Sensing of Environment 300:113888 (Meta/WRI 1 m canopy height)",
                    "Dalponte & Coomes 2016, Methods in Ecology and Evolution 7:1236-1245 (crown segmentation)",
                    "Jucker et al. 2017, Global Change Biology 23:177-190 (stem diameter from H x CD)",
                    "FORMIND documentation, UFZ (crown length, geometric biomass, carbon cycle)",
                    "Chave et al. 2014, Global Change Biology 20:3177-3190", "Huang et al. 2021, ESSD 13:4263 (roots)",
                    "ESA WorldCover 2021 v200 (Zanaga et al. 2022)"],
    }


def d_from_h(h: float, e: float = 0.0) -> float:
    """Kept for older callers: Chave 2014 eq. 6a inverted (D from H alone, no crown)."""
    a, b, c = -0.0340, 0.760, 0.893 - e - math.log(h)
    disc = b * b - 4 * a * c
    if disc <= 0:
        return 150.0
    x = (-b + math.sqrt(disc)) / (2 * a)
    return float(min(max(math.exp(x), 5.0), 250.0))
