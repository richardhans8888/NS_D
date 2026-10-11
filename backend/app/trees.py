"""Individual trees from the 1 m Meta / WRI canopy height map, and a bottom-up biomass estimate.

Tree tops   local maxima of canopy height (Tolan et al. 2024, 1 m, ViT encoder + conv decoder trained on
            aerial lidar): a pixel is a top when it is the highest within a crown-sized window and >= 5 m.
            Window radius grows with height (2 m below 15 m, 3 m to 25 m, 4 m above), the usual
            variable-window filter (Popescu & Wynne 2004).
Sampling    for speed the count is made in N random 1 ha plots on tree cover (ESA WorldCover class 10),
            then scaled to the tree-covered area: mean +- 1.645 x SE of the plot densities.
Allometry   Chave et al. (2014) Global Change Biology 20:3177-3190
              eq. 6a  ln(H) = 0.893 - E + 0.760 ln(D) - 0.0340 (ln D)^2   -> D from H (E = environmental stress)
              eq. 4   AGB_kg = 0.0673 x (rho D^2 H)^0.976
            rho = 0.57 g/cm3 (tropical Asia mean wood density; field plots should use the BIOMASS package
            wood-density lookup per species instead).

Caveats     the canopy-height map has ~2.8 m mean absolute error and sees only the top layer, so understorey
            and suppressed trees are missed and very dense canopies merge crowns: treat the count as
            "canopy-dominant trees" and the AGB as an independent cross-check of GEDI, not a replacement.
"""
from __future__ import annotations

import math

import ee

from . import datasets as D, geo

META_CHM = "projects/sat-io/open-datasets/facebook/meta-canopy-height"
RHO = 0.57
E_STRESS = 0.0          # Chave E for humid lowland Sumatra/Borneo is close to 0 (range about -0.1 to 0.1)
MIN_H = 5.0
N_PLOTS = 48
PLOT_R = 56.42          # m -> 1 ha circle
H_BINS = list(range(5, 61, 5))


def d_from_h(h: float, e: float = E_STRESS) -> float:
    """Invert Chave 2014 eq. 6a for diameter (cm) at height h (m)."""
    a, b, c = -0.0340, 0.760, 0.893 - e - math.log(h)
    disc = b * b - 4 * a * c
    if disc <= 0:
        return 150.0
    x = (-b + math.sqrt(disc)) / (2 * a)
    return float(min(max(math.exp(x), 5.0), 250.0))


def agb_kg(h: float, rho: float = RHO) -> float:
    d = d_from_h(h)
    return 0.0673 * (rho * d * d * h) ** 0.976


def _chm() -> ee.Image:
    return ee.ImageCollection(META_CHM).mosaic().select([0], ["h"])


def tops(chm: ee.Image) -> ee.Image:
    h = chm
    w2 = h.eq(h.focalMax(2, "circle", "meters"))
    w3 = h.eq(h.focalMax(3, "circle", "meters"))
    w4 = h.eq(h.focalMax(4, "circle", "meters"))
    is_top = (h.gte(MIN_H).And(h.lt(15)).And(w2)).Or(h.gte(15).And(h.lt(25)).And(w3)).Or(h.gte(25).And(w4))
    return is_top.selfMask().rename("top")


def count(geom: dict, green_tree_ha: float | None = None, seed: int = 7) -> dict:
    g = geo.to_ee(geom)
    chm = _chm()
    tree_cover = ee.ImageCollection(D.WORLDCOVER).first().select("Map").eq(10)
    t = tops(chm)
    hist_bins = ee.Image.cat([t.multiply(0).add(1).updateMask(t).rename("n")]
                             + [t.updateMask(chm.gte(lo).And(chm.lt(lo + 5))).rename(f"b{lo}") for lo in H_BINS])
    plots = (ee.FeatureCollection.randomPoints(g.buffer(-PLOT_R), N_PLOTS * 3, seed)
             .map(lambda f: f.set("tc", tree_cover.reduceRegion(ee.Reducer.mean(), f.geometry(), 30).get("Map")))
             .filter(ee.Filter.gte("tc", 0.5)).limit(N_PLOTS)
             .map(lambda f: f.buffer(PLOT_R)))
    per = hist_bins.reduceRegions(plots, ee.Reducer.count(), 1, tileScale=4)
    hmean = chm.updateMask(chm.gte(MIN_H)).reduceRegions(plots, ee.Reducer.mean(), 1, tileScale=4)
    tree_ha = (ee.Image.pixelArea().divide(1e4).updateMask(tree_cover)
               .reduceRegion(ee.Reducer.sum(), g, max(10, geo.scale_for(geo.area_ha(geom))), maxPixels=1e12, bestEffort=True).get("area"))
    r = ee.Dictionary({"plots": per.toList(N_PLOTS).map(lambda f: ee.Feature(f).toDictionary()),
                       "hmean": hmean.aggregate_mean("mean"), "tree_ha": tree_ha}).getInfo()
    return summarise(r.get("plots") or [], r.get("hmean"), green_tree_ha or r.get("tree_ha"), simulated=False)


def summarise(plots: list[dict], hmean: float | None, tree_ha: float | None, simulated: bool) -> dict:
    dens = [float(p.get("n") or 0) for p in plots]
    n = len(dens)
    if n < 3:
        return {"ok": False, "reason": f"Only {n} tree-covered 1 ha plots fit inside the area (need 3+)", "simulated": simulated}
    m = sum(dens) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in dens) / (n - 1))
    se = sd / math.sqrt(n)
    hist = [sum(float(p.get(f"b{lo}") or 0) for p in plots) for lo in H_BINS]
    tot_tops = sum(hist) or 1
    # bottom-up AGB per plot: sum over height bins (bin centre) of count x Chave AGB
    agb_plot = [sum(float(p.get(f"b{lo}") or 0) * agb_kg(lo + 2.5) for lo in H_BINS) / 1000 for p in plots]   # Mg per ha
    am = sum(agb_plot) / n
    asd = math.sqrt(sum((x - am) ** 2 for x in agb_plot) / (n - 1))
    ase = asd / math.sqrt(n)
    total = m * tree_ha if tree_ha else None
    return {
        "ok": True, "simulated": simulated, "plots": n, "plot_ha": 1.0,
        "trees_per_ha": round(m, 1), "trees_per_ha_ci90": round(1.645 * se, 1),
        "tree_cover_ha": round(tree_ha, 1) if tree_ha else None,
        "trees_total": round(total) if total else None,
        "trees_total_ci90": round(1.645 * se * tree_ha) if tree_ha else None,
        "mean_top_height_m": round(sum((lo + 2.5) * c for lo, c in zip(H_BINS, hist)) / tot_tops, 1),
        "mean_canopy_height_m": round(hmean, 1) if isinstance(hmean, (int, float)) else None,
        "height_hist": [{"from": lo, "to": lo + 5, "trees": round(c / n, 1), "dbh_cm": round(d_from_h(lo + 2.5), 1),
                         "agb_kg": round(agb_kg(lo + 2.5))} for lo, c in zip(H_BINS, hist)],
        "agb_chave_mg_ha": round(am, 1), "agb_chave_ci90": round(1.645 * ase, 1),
        "allometry": {"equation": "AGB = 0.0673 x (rho D^2 H)^0.976 (Chave et al. 2014, eq. 4)",
                      "h_to_d": "ln H = 0.893 - E + 0.760 ln D - 0.0340 (ln D)^2 (eq. 6a), solved for D", "rho": RHO, "E": E_STRESS},
        "method": "Local maxima of the Meta/WRI 1 m canopy height map (variable window 2-4 m, >= 5 m tall) in random 1 ha plots on ESA WorldCover tree cover",
        "caveat": "Counts canopy-dominant trees only: understorey is invisible to the canopy-height map (MAE about 2.8 m) and touching crowns can merge.",
        "sources": ["Tolan et al. 2024, Remote Sensing of Environment 300:113888 (Meta/WRI 1 m canopy height)",
                    "Chave et al. 2014, Global Change Biology 20:3177-3190", "ESA WorldCover 2021 v200 (Zanaga et al. 2022)"],
    }
