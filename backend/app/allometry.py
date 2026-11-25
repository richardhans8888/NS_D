"""Tree allometry: rebuild a whole tree from what a satellite sees (crown diameter + height).

The chain, for one tree
-----------------------
  CD, H  (measured from the 1 m canopy height map: crown = segmented region, H = its top)
   -> D        stem diameter at 1.3 m                Jucker et al. 2017 (H x CD), or FORMIND CD-D inverted,
                                                     or a model trained on measured trees (ml/allometry_ml.py)
   -> CL       crown length = cl0 x H                FORMIND geometry (linear form, tropical cl0 0.3-0.4)
   -> H_bole   clear-bole (stem) height = H - CL
   -> AGB      above-ground biomass, three ways      Chave et al. 2014 eq. 4 (main), FORMIND geometric,
                                                     Jucker et al. 2017 direct (H x CD)
   -> BGB      roots = R x AGB                       R = 0.25 global forest mean (Huang et al. 2021);
                                                     mangroves: Komiyama et al. 2005 root equation
   -> C, CO2e  0.47 x (AGB + BGB), x 44/12           IPCC carbon fraction

After a disaster
----------------
  fire mortality    FORMIND / Busing & Solomon (2006): P(die) by fire-tolerance class, D and severity
  severity          s_fire from dNBR (0.10 -> 0, 0.66 -> 1): our proposed link, to be calibrated
  fate of the dead  FORMIND carbon cycle (after Sato et al. 2007): dead wood decays at
                    k = min(1, 10^(-1.4553 + 0.0014175 AET) / 12) per year; 70 % to the air,
                    30 % to soil (98.5 % fast, 1.5 % slow)

Units: D in cm, H / CD / CL in m, rho in g/cm3 (= t/m3), biomass in kg per tree unless named *_t.
Everything here is pure Python so it runs in every deployment (no numpy needed).
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

from .constants import CARBON_FRACTION, CO2_PER_C, ROOT_SHOOT, DEFAULT_AET_MM, TREE_D_SCALE_CM, COMBUSTION  # noqa: F401  (one set for the system)

# ------------------------------------------------------------------ published coefficients

# Jucker et al. 2017, Global Change Biology 23:177-190. D = a (H x CD)^b x exp(g^2 / 2), D in cm.
# Values as implemented in the itcSegment R package (dbh.R), which Jucker co-authored.
JUCKER_D = {
    "global": (0.557, 0.809, 0.056),
    "indomalaya_tropical_angiosperm": (0.486, 0.802, 0.0),
}
# Jucker 2017 direct biomass for angiosperms (itcSegment agb.R): AGB_kg = 0.016 (H x CD)^2.013 x exp(0.204^2 / 2)
JUCKER_AGB = (0.016, 2.013, 0.204)

# Chave et al. 2014 eq. 4: AGB_kg = 0.0673 (rho D^2 H)^0.976; residual standard error 0.357 (log scale)
CHAVE = (0.0673, 0.976, 0.357)

# FORMIND geometry, mid-points of the tropical parameter ranges in the FORMIND documentation (UFZ).
# The documentation's plots use D in cm with these values, so D is taken in cm for H-D and CD-D.
FORMIND = {
    "h0": 4.5, "h1": 0.45, "h_max": 55.0,   # H = h0 D^h1 (power law), capped at H_max (range 15-55 m)
    "cl0": 0.35,                            # CL = cl0 H (linear, the "most frequently used" form; range 0.3-0.4)
    "cd0": 0.55, "cd1": 0.70,               # CD = cd0 D^cd1 (power law; cd2 offset omitted)
    "f0": 0.775, "f1": -0.175,              # stem form factor f = f0 exp(f1 D[m]); ranges 0.75-0.80, -0.15 to -0.20
    "sigma": 0.7,                           # stem share of above-ground biomass
}


# Plant functional types. Wood densities are approximate group means for Southeast Asia; replace with the
# Global Wood Density Database (Zanne et al. 2009) value once a crown's genus is known.
FUNCTIONAL_TYPES = {
    "mixed":       {"label": "Mixed tropical forest", "rho": 0.57, "cl0": 0.35, "root": "ratio"},
    "dipterocarp": {"label": "Emergent / canopy dipterocarp", "rho": 0.60, "cl0": 0.30, "root": "ratio"},
    "pioneer":     {"label": "Pioneer (e.g. Macaranga)", "rho": 0.40, "cl0": 0.40, "root": "ratio"},
    "mangrove":    {"label": "Mangrove", "rho": 0.75, "cl0": 0.40, "root": "komiyama"},
    "acacia":      {"label": "Acacia / eucalyptus plantation", "rho": 0.50, "cl0": 0.40, "root": "ratio"},
}

# Uncertainty inputs for the Monte Carlo (1-sigma). H: Tolan et al. 2024 MAE 2.8 m -> sigma = MAE x 1.2533 for a
# normal error. The CD, rho and Jucker residual values are stated assumptions until validated on field crowns.
MC = {"h_sd_m": 2.8 * 1.2533, "cd_rel_sd": 0.15, "rho_rel_sd": 0.10, "jucker_log_sd": 0.25,
      "chave_log_sd": CHAVE[2], "root_sd": 0.10}

ML_MODEL = Path(__file__).resolve().parent.parent / "ml" / "models" / "allometry_best.json"


# ------------------------------------------------------------------ single equations

def d_jucker(h: float, cd: float, region: str = "indomalaya_tropical_angiosperm") -> float:
    a, b, g = JUCKER_D[region]
    return a * (h * cd) ** b * math.exp(g * g / 2)


def d_formind_inverse(cd: float, p: dict = FORMIND) -> float:
    return (cd / p["cd0"]) ** (1 / p["cd1"])


def h_formind(d_cm: float, p: dict = FORMIND) -> float:
    return min(p["h_max"], p["h0"] * d_cm ** p["h1"])


def cd_formind(d_cm: float, p: dict = FORMIND) -> float:
    return p["cd0"] * d_cm ** p["cd1"]


def agb_chave(d_cm: float, h: float, rho: float) -> float:
    a, b, _ = CHAVE
    return a * (rho * d_cm * d_cm * h) ** b


def agb_formind(d_cm: float, h: float, rho: float, p: dict = FORMIND) -> float:
    d_m = d_cm / 100
    f = p["f0"] * math.exp(p["f1"] * d_m)
    return math.pi / 4 * d_m * d_m * h * f * rho / p["sigma"] * 1000      # t -> kg


def agb_jucker(h: float, cd: float) -> float:
    a, b, s = JUCKER_AGB
    return a * (h * cd) ** b * math.exp(s * s / 2)


def agb_komiyama(d_cm: float, rho: float) -> float:
    return 0.251 * rho * d_cm ** 2.46          # Komiyama et al. 2005, common mangrove equation


def bgb_komiyama(d_cm: float, rho: float) -> float:
    return 0.199 * rho ** 0.899 * d_cm ** 2.22


# ------------------------------------------------------------------ the learned model (optional)

_ml_cache: dict = {}


def ml_model() -> dict | None:
    """Best crown -> stem model trained on measured trees (written by ml/allometry_ml.py), if present."""
    try:
        mt = ML_MODEL.stat().st_mtime
    except OSError:
        return None
    if _ml_cache.get("mt") != mt:
        try:
            _ml_cache.update(mt=mt, m=json.loads(ML_MODEL.read_text()))
        except (OSError, ValueError):
            return None
    return _ml_cache.get("m")


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-max(-60.0, min(60.0, x))))


def d_ml(h: float, cd: float, m: dict | None = None) -> float | None:
    """Evaluate the exported model. Supports the log-log regression and the MLP (logistic hidden layer)."""
    m = m or ml_model()
    if not m:
        return None
    x = [math.log(h), math.log(cd)]
    if m["kind"] == "loglinear":
        y = m["intercept"] + sum(c * v for c, v in zip(m["coef"], x))
        return math.exp(y + m.get("smear", 0.0))
    if m["kind"] == "mlp":
        z = [(v - mu) / sd for v, mu, sd in zip(x, m["x_mean"], m["x_sd"])]
        for li, (W, b) in enumerate(zip(m["weights"], m["biases"])):
            z = [sum(z[i] * W[i][j] for i in range(len(z))) + b[j] for j in range(len(b))]
            if li < len(m["weights"]) - 1:
                z = [_sig(v) for v in z]
        y = z[0] * m["y_sd"] + m["y_mean"]
        return math.exp(y + m.get("smear", 0.0))
    return None


# ------------------------------------------------------------------ the whole tree

def tree(cd: float, h: float | None = None, ftype: str = "mixed", d_method: str = "auto",
         rho: float | None = None, region: str = "indomalaya_tropical_angiosperm") -> dict:
    """Every attribute of one tree from its crown diameter (and height when measured)."""
    ft = FUNCTIONAL_TYPES.get(ftype, FUNCTIONAL_TYPES["mixed"])
    rho = rho or ft["rho"]
    cd = max(float(cd), 0.5)
    h_measured = h is not None
    if not h_measured:
        # no height: solve FORMIND's CD-D and H-D together (D from the crown, H from D)
        h = h_formind(d_formind_inverse(cd))
    h = max(float(h), 1.3)

    ml = ml_model()
    cands = {"jucker2017": d_jucker(h, cd, region), "formind_inverse": d_formind_inverse(cd)}
    dm = d_ml(h, cd, ml) if ml else None
    if dm:
        cands["ml"] = dm
    if d_method == "auto":
        d_method = "ml" if dm else "jucker2017"
    d = cands.get(d_method) or cands["jucker2017"]

    cl0 = ft["cl0"]
    cl = cl0 * h
    ca = math.pi / 4 * cd * cd
    if ftype == "mangrove":
        agb_main, agb_main_name = agb_komiyama(d, rho), "komiyama2005"
    else:
        agb_main, agb_main_name = agb_chave(d, h, rho), "chave2014"
    agbs = {"chave2014": agb_chave(d, h, rho), "formind_geometric": agb_formind(d, h, rho), "jucker2017_direct": agb_jucker(h, cd)}
    if ftype == "mangrove":
        agbs["komiyama2005"] = agb_main
    bgb = bgb_komiyama(d, rho) if ft["root"] == "komiyama" else ROOT_SHOOT * agb_main
    c = CARBON_FRACTION * (agb_main + bgb)
    return {
        "inputs": {"crown_diameter_m": round(cd, 2), "height_m": round(h, 1), "height_source": "measured" if h_measured else "FORMIND H-D",
                   "functional_type": ftype, "wood_density": rho},
        "crown_area_m2": round(ca, 1),
        "stem_diameter_cm": round(d, 1), "stem_method": d_method,
        "stem_candidates_cm": {k: round(v, 1) for k, v in cands.items()},
        "crown_length_m": round(cl, 1), "crown_base_height_m": round(h - cl, 1), "bole_height_m": round(h - cl, 1),
        "crown_volume_m3": round(ca * cl, 1),
        "basal_area_m2": round(math.pi / 4 * (d / 100) ** 2, 4),
        "agb_kg": round(agb_main, 1), "agb_method": agb_main_name,
        "agb_candidates_kg": {k: round(v, 1) for k, v in agbs.items()},
        "agb_spread": round(max(agbs.values()) / max(min(agbs.values()), 1e-9), 2),
        "bgb_kg": round(bgb, 1), "bgb_method": "Komiyama et al. 2005" if ft["root"] == "komiyama" else f"root:shoot {ROOT_SHOOT}",
        "carbon_kg": round(c, 1), "co2e_t": round(c * CO2_PER_C / 1000, 3),
        "modelled": ["crown_length_m", "bole_height_m", "bgb_kg"] + ([] if h_measured else ["height_m"]),
    }


def uncertainty(cd: float, h: float, ftype: str = "mixed", n: int = 1000, seed: int = 11) -> dict:
    """Monte Carlo error propagation through the chain (the BIOMASS-package approach): 5th / 50th / 95th percentiles."""
    ft = FUNCTIONAL_TYPES.get(ftype, FUNCTIONAL_TYPES["mixed"])
    rng = random.Random(seed)
    ds, agbs, cs = [], [], []
    for _ in range(n):
        hh = max(1.5, rng.gauss(h, MC["h_sd_m"]))
        cc = max(0.5, cd * (1 + rng.gauss(0, MC["cd_rel_sd"])))
        rho = max(0.2, ft["rho"] * (1 + rng.gauss(0, MC["rho_rel_sd"])))
        d = d_jucker(hh, cc) * math.exp(rng.gauss(0, MC["jucker_log_sd"]))
        agb = agb_chave(d, hh, rho) * math.exp(rng.gauss(0, MC["chave_log_sd"]))
        r = max(0.05, rng.gauss(ROOT_SHOOT, MC["root_sd"]))
        ds.append(d); agbs.append(agb); cs.append(CARBON_FRACTION * agb * (1 + r))

    def pct(v):
        v = sorted(v)
        return [round(v[int(q * (len(v) - 1))], 1) for q in (0.05, 0.5, 0.95)]
    return {"n": n, "stem_diameter_cm": pct(ds), "agb_kg": pct(agbs), "carbon_kg": pct(cs),
            "assumptions": MC, "note": "H error from Tolan et al. 2024 (MAE 2.8 m); CD, wood-density and Jucker residual errors are assumed until field validation."}


# ------------------------------------------------------------------ disasters

def severity_from_dnbr(dnbr: float) -> float:
    """Proposed link: Key & Benson (2006) unburned threshold 0.10 -> 0, high-severity threshold 0.66 -> 1."""
    return max(0.0, min(1.0, (dnbr - 0.10) / 0.56))


def fire_death_probability(d_cm: float, severity: float, tolerance: int = 3) -> float:
    """FORMIND fire module (Busing & Solomon 2006): tolerance 1 = always dies ... 4 = most resistant."""
    s = max(0.0, min(1.0, severity))
    if tolerance <= 1:
        p = 1.0
    elif tolerance == 2:
        p = math.exp((-(1 - s) * 0.00202 - 0.00053) * d_cm)
    elif tolerance == 3:
        p = math.exp((-(1 - s) * 0.02745 - 0.00255) * d_cm)
    else:
        p = math.exp(-0.00053 * d_cm) - 0.5 - (1 - s) * 0.5
    return max(0.0, min(1.0, p))


def fire_mortality_biomass(severity: float, tolerance: int = 3, rho: float = 0.57, d_scale_cm: float = TREE_D_SCALE_CM) -> float:
    """Share of a stand's above-ground BIOMASS killed by a fire of the given severity.

    The FORMIND curve gives P(die) per tree, and big trees survive better. Most carbon sits in big trees, so the share
    of carbon killed is lower than P(die) of an average tree. Integrated over stems >= 10 cm with the reverse-J
    distribution n(D) ~ exp(-(D - 10) / d_scale), each weighted by its Chave 2014 biomass (H from FORMIND H-D)."""
    num = den = 0.0
    for i in range(400):
        d = 10.0 + i * 0.5                       # 10 - 210 cm
        w = math.exp(-(d - 10.0) / d_scale_cm) * agb_chave(d, h_formind(d), rho)
        num += w * fire_death_probability(d, severity, tolerance)
        den += w
    return num / den if den else 0.0


def aet_budyko(rain_mm: float, et0_mm: float, omega: float = 2.6) -> float:
    """Annual actual evapotranspiration from rainfall and reference ET with Fu's Budyko curve (Fu 1981; Zhang et al.
    2004, WRR 40:W02502, omega = 2.6): AET / P = 1 + E0/P - (1 + (E0/P)^omega)^(1/omega). Always below both rainfall
    and reference ET, unlike min(P, E0), which overstated AET (and so the decay rate) at wet sites."""
    if rain_mm <= 0 or et0_mm <= 0:
        return DEFAULT_AET_MM
    x = et0_mm / rain_mm
    return rain_mm * (1 + x - (1 + x ** omega) ** (1 / omega))


def deadwood_k(aet_mm: float) -> float:
    """Annual dead-wood decomposition rate (FORMIND, after Sato et al. 2007)."""
    return min(1.0, 10 ** (-1.4553 + 0.0014175 * aet_mm) / 12)


# Soil-pool turnover: FORMIND's documentation does not list these values. Assumed here as roughly 10-year
# (fast) and 1,000-year (slow) turnover, in the spirit of the LPJ-family models Sato et al. built on.
SOIL_K = {"fast": 0.1, "slow": 0.001}


def emission_curve(dead_c_kg: float, aet_mm: float = DEFAULT_AET_MM, burned_c_kg: float = 0.0, years: int = 30, steps: int = 12) -> dict:
    """Carbon reaching the atmosphere over time from trees killed now (FORMIND 4-pool carbon cycle).

    burned_c_kg goes to the air at t = 0 (combustion); dead_c_kg enters the dead-wood pool and decays.
    Returns cumulative CO2e (t) per year.
    """
    k = deadwood_k(aet_mm)
    dead, fast, slow, air = dead_c_kg, 0.0, 0.0, burned_c_kg
    dt = 1 / steps
    out = [{"year": 0, "co2e_t": round(air * CO2_PER_C / 1000, 3), "dead_c_kg": round(dead, 1), "soil_c_kg": 0.0}]
    for y in range(1, years + 1):
        for _ in range(steps):
            dec = k * dead * dt
            dead -= dec
            air += 0.7 * dec
            fast += 0.985 * 0.3 * dec
            slow += 0.015 * 0.3 * dec
            rf, rs = SOIL_K["fast"] * fast * dt, SOIL_K["slow"] * slow * dt
            fast -= rf; slow -= rs; air += rf + rs
        out.append({"year": y, "co2e_t": round(air * CO2_PER_C / 1000, 3), "dead_c_kg": round(dead, 1), "soil_c_kg": round(fast + slow, 1)})
    return {"k_per_year": round(k, 4), "half_life_years": round(math.log(2) / k, 1) if k > 0 else None,
            "aet_mm": aet_mm, "curve": out,
            "note": "Dead-wood rate from FORMIND (Sato et al. 2007); soil turnover assumed (fast ~10 yr, slow ~1,000 yr)."}


def air_within(dead_t: float, burned_t: float = 0.0, aet_mm: float = DEFAULT_AET_MM, years: int = 30, steps: int = 12) -> float:
    """Tonnes reaching the air within `years`: everything burned, plus dead wood decaying (70 % to air, 30 % to soil
    pools that release later). Same pools as emission_curve, in any unit (t CO2e in, t CO2e out)."""
    k, dt = deadwood_k(aet_mm), 1 / steps
    dead, fast, slow, air = dead_t, 0.0, 0.0, burned_t
    for _ in range(years * steps):
        dec = k * dead * dt
        dead -= dec
        air += 0.7 * dec
        fast += 0.985 * 0.3 * dec
        slow += 0.015 * 0.3 * dec
        rf, rs = SOIL_K["fast"] * fast * dt, SOIL_K["slow"] * slow * dt
        fast -= rf; slow -= rs; air += rf + rs
    return air


def disaster_fate(tree_info: dict, kind: str, dnbr: float | None = None, tolerance: int = 3,
                  combustion: float = COMBUSTION, aet_mm: float = DEFAULT_AET_MM) -> dict:
    """What happens to one tree's carbon in a given disaster."""
    d, agb, c = tree_info["stem_diameter_cm"], tree_info["agb_kg"], tree_info["carbon_kg"]
    if kind in ("ash", "haze", "cloud", "tidal"):
        return {"kind": kind, "p_die": 0.0, "co2e_now_t": 0.0, "co2e_committed_t": 0.0,
                "note": "Apparent loss: the signal changed, the carbon did not."}
    if kind == "fire":
        s = severity_from_dnbr(dnbr if dnbr is not None else 0.44)
        p = fire_death_probability(d, s, tolerance)
        burned_c = CARBON_FRACTION * agb * combustion * p          # IPCC eq. 2.27, combustion factor ~0.32 primary forest
        dead_c = p * c - burned_c
        now = burned_c * CO2_PER_C / 1000
        curve = emission_curve(dead_c, aet_mm, burned_c)
        return {"kind": kind, "severity": round(s, 2), "p_die": round(p, 3), "co2e_now_t": round(now, 3),
                "co2e_committed_t": round(p * c * CO2_PER_C / 1000, 3), "curve": curve}
    p = 1.0
    curve = emission_curve(c, aet_mm)
    return {"kind": kind, "p_die": p, "co2e_now_t": 0.0, "co2e_committed_t": round(c * CO2_PER_C / 1000, 3), "curve": curve}


def reference() -> dict:
    """Everything the UI and report need to show the method."""
    return {
        "functional_types": {k: {"label": v["label"], "rho": v["rho"], "cl0": v["cl0"]} for k, v in FUNCTIONAL_TYPES.items()},
        "jucker_d": JUCKER_D, "jucker_agb": JUCKER_AGB, "chave": CHAVE, "formind": FORMIND, "root_shoot": ROOT_SHOOT,
        "monte_carlo": MC, "soil_k": SOIL_K, "default_aet_mm": DEFAULT_AET_MM, "combustion": COMBUSTION, "carbon_fraction": CARBON_FRACTION,
        "ml": {k: v for k, v in (ml_model() or {}).items() if k in ("name", "kind", "metrics", "trained_on", "n_train", "n_test")} or None,
        "equations": [
            {"step": "Crown diameter", "eq": "CD = 2 √(CA / π)", "src": "crown area from the segmented 1 m canopy height map"},
            {"step": "Stem diameter", "eq": "D = 0.486 (H × CD)^0.802", "src": "Jucker et al. 2017, Indo-Malaya tropical angiosperms"},
            {"step": "Stem diameter (check)", "eq": "D = (CD / 0.55)^(1/0.70)", "src": "FORMIND crown–stem power law, inverted"},
            {"step": "Crown length", "eq": "CL = cl₀ × H  (cl₀ 0.30–0.40)", "src": "FORMIND geometry, linear form"},
            {"step": "Clear-bole height", "eq": "H_bole = H − CL", "src": "FORMIND cylinder-stem, cylinder-crown tree"},
            {"step": "Biomass (main)", "eq": "AGB = 0.0673 (ρ D² H)^0.976", "src": "Chave et al. 2014, eq. 4"},
            {"step": "Biomass (check)", "eq": "AGB = π/4 · D² · H · f · ρ / σ", "src": "FORMIND geometric approach"},
            {"step": "Biomass (check)", "eq": "AGB = 0.016 (H × CD)^2.013", "src": "Jucker et al. 2017, angiosperms"},
            {"step": "Roots", "eq": "BGB = 0.25 × AGB", "src": "Huang et al. 2021 (mangroves: Komiyama et al. 2005)"},
            {"step": "Carbon", "eq": "C = 0.47 (AGB + BGB);  CO₂e = C × 44/12", "src": "IPCC"},
            {"step": "Fire mortality", "eq": "P = exp([−(1−s)·0.02745 − 0.00255] D)", "src": "FORMIND fire module (Busing & Solomon 2006)"},
            {"step": "Dead-wood decay", "eq": "k = min(1, 10^(−1.4553 + 0.0014175 AET) / 12)", "src": "FORMIND carbon cycle (Sato et al. 2007)"},
        ],
    }
