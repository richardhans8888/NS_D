"""Crown + height -> stem diameter: regression vs ANN vs SVM vs random forest, on measured trees.

This follows the comparison design of Bueno et al. (2022, Forests 13:1295) -- the same four model families and the
same four metrics (R2, RMSE, MAE, MAPE) -- but in the direction a satellite needs: the inputs are only what can be
seen from above (tree height H and crown diameter CD) and the output is stem diameter D.

Data      Tallo database (Jucker et al. 2022, Global Change Biology; Zenodo 10.5281/zenodo.6637599): 498,838
          measured trees. We keep angiosperms with D >= 5 cm, H and crown radius present and not flagged as
          outliers, in tropical Asia and Australasia (lon 90-160 E, lat 12 S - 25 N) unless --all is given.
Split     by site: trees are grouped into 0.5 degree cells; 20 % of the cells are held out as the test set and
          never touched during training. Five-fold cross-validation (also by cell) on the rest picks the settings.
          A random split would put neighbours of the same stand in both sets and inflate every score.
Models    1 Jucker 2017 (published, no fitting)       D = 0.486 (H x CD)^0.802
          2 FORMIND crown law, inverted (published)   D = (CD / 0.55)^(1/0.70)
          3 REG  log-log regression                   ln D = b0 + b1 ln H + b2 ln CD   (+ Duan smearing)
          4 REG-J  Jucker form refitted               ln D = a + b ln(H x CD)
          5 ANN  multilayer perceptron, logistic hidden layer (3 neurons per input, as Bueno et al.)
          6 SVM  support vector regression, linear (as Bueno et al.) and RBF kernels
          7 RF   random forest
          All learned models work on ln H, ln CD -> ln D and are back-transformed with a smearing factor.
Carbon    Each model's D is pushed through Chave et al. 2014 (same H, rho = 0.57) and the summed biomass is compared
          with the biomass from the measured D: the error that reaches the carbon number.
Output    ml/models/allometry_metrics.json  every model, CV and test metrics
          ml/models/allometry_best.json     the best model the app can run without scikit-learn
                                            (log-log regression or the ANN, exported as plain numbers)

    bash train-allometry.sh                 (downloads nothing; put Tallo.csv in backend/ml/data/ first)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "Tallo.csv"
OUT_METRICS = ROOT / "models" / "allometry_metrics.json"
OUT_BEST = ROOT / "models" / "allometry_best.json"
BOX = (90.0, -12.0, 160.0, 25.0)          # lon min, lat min, lon max, lat max: tropical Asia + Australasia
RHO = 0.57


def load(path: Path, everywhere: bool = False) -> dict:
    keep = {k: [] for k in ("d", "h", "cd", "lat", "lon", "ref", "genus", "family")}
    seen = dropped = 0
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            seen += 1
            try:
                d, h, cr = float(row["stem_diameter_cm"]), float(row["height_m"]), float(row["crown_radius_m"])
                lat, lon = float(row["latitude"]), float(row["longitude"])
            except (KeyError, ValueError, TypeError):
                dropped += 1
                continue
            if row.get("height_outlier", "N") == "Y" or row.get("crown_radius_outlier", "N") == "Y":
                dropped += 1
                continue
            if (row.get("division") or "").lower().startswith("gymno"):
                continue
            if not (d >= 5 and h >= 1.3 and cr > 0.1) or any(map(math.isnan, (d, h, cr))):
                continue
            if not everywhere and not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]):
                continue
            keep["d"].append(d); keep["h"].append(h); keep["cd"].append(2 * cr)
            keep["lat"].append(lat); keep["lon"].append(lon); keep["ref"].append(row.get("reference_id", ""))
            keep["genus"].append(row.get("genus", "")); keep["family"].append(row.get("family", ""))
    out = {k: np.asarray(v) if k in ("d", "h", "cd", "lat", "lon") else v for k, v in keep.items()}
    out["rows_read"], out["rows_bad"] = seen, dropped
    return out


def groups_of(lat, lon, cell: float = 0.5):
    return np.asarray([f"{math.floor(a / cell)}_{math.floor(b / cell)}" for a, b in zip(lat, lon)])


def metrics(obs, pred, h) -> dict:
    obs, pred = np.asarray(obs, float), np.asarray(pred, float)
    res = obs - pred
    ss = ((obs - obs.mean()) ** 2).sum()
    agb_o = 0.0673 * (RHO * obs ** 2 * h) ** 0.976
    agb_p = 0.0673 * (RHO * pred ** 2 * h) ** 0.976
    return {"r2": round(float(1 - (res ** 2).sum() / ss), 4), "rmse_cm": round(float(np.sqrt((res ** 2).mean())), 2),
            "mae_cm": round(float(np.abs(res).mean()), 2), "mape_pct": round(float((np.abs(res) / obs).mean() * 100), 2),
            "bias_cm": round(float(-res.mean()), 2),
            "agb_bias_pct": round(float((agb_p.sum() - agb_o.sum()) / agb_o.sum() * 100), 2),
            "agb_tree_mape_pct": round(float((np.abs(agb_p - agb_o) / agb_o).mean() * 100), 1)}


class Logged:
    """Wrap a scikit-learn regressor so it learns ln D from (ln H, ln CD) and predicts D with Duan smearing."""

    def __init__(self, est, scale: bool = False):
        self.est, self.scale, self.smear = est, scale, 1.0

    def _x(self, h, cd):
        x = np.column_stack([np.log(h), np.log(cd)])
        return (x - self.mu) / self.sd if self.scale else x

    def fit(self, h, cd, d):
        x = np.column_stack([np.log(h), np.log(cd)])
        self.mu, self.sd = x.mean(0), x.std(0) + 1e-12
        self.est.fit(self._x(h, cd), np.log(d))
        self.smear = float(np.mean(np.exp(np.log(d) - self.est.predict(self._x(h, cd)))))
        return self

    def predict(self, h, cd):
        return np.exp(self.est.predict(self._x(h, cd))) * self.smear


def candidates():
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import LinearRegression
    from sklearn.neural_network import MLPRegressor
    from sklearn.svm import SVR, LinearSVR

    class JuckerForm(LinearRegression):
        def fit(self, X, y):
            return super().fit(X.sum(1, keepdims=True), y)

        def predict(self, X):
            return super().predict(X.sum(1, keepdims=True))

    return {
        "REG (ln D ~ ln H + ln CD)": lambda: Logged(LinearRegression()),
        "REG-J (Jucker form refitted)": lambda: Logged(JuckerForm()),
        "ANN (MLP 2-6-1, logistic)": lambda: Logged(MLPRegressor(hidden_layer_sizes=(6,), activation="logistic", solver="lbfgs", max_iter=4000, alpha=1e-4, random_state=0), scale=True),
        "ANN (MLP 2-16-8-1, logistic)": lambda: Logged(MLPRegressor(hidden_layer_sizes=(16, 8), activation="logistic", solver="lbfgs", max_iter=4000, alpha=1e-3, random_state=0), scale=True),
        "SVM (linear, epsilon)": lambda: Logged(LinearSVR(epsilon=0.05, C=1.0, max_iter=20000, random_state=0), scale=True),
        "SVM (RBF)": lambda: Logged(SVR(kernel="rbf", C=3.0, epsilon=0.05), scale=True),
        "RF (500 trees)": lambda: Logged(RandomForestRegressor(n_estimators=500, min_samples_leaf=5, n_jobs=-1, random_state=0)),
    }


def published():
    sys.path.insert(0, str(ROOT.parent))
    from app import allometry as A
    return {"Jucker 2017 (published)": lambda h, cd: np.asarray([A.d_jucker(a, b) for a, b in zip(h, cd)]),
            "FORMIND crown law inverted (published)": lambda h, cd: np.asarray([A.d_formind_inverse(b) for b in cd])}


def export(name: str, m: Logged) -> dict | None:
    """Plain-number export the app can evaluate without scikit-learn (see app/allometry.py d_ml)."""
    est = m.est
    if name.startswith("REG-J"):
        b = float(est.coef_[0])
        return {"kind": "loglinear", "intercept": float(est.intercept_), "coef": [b, b], "smear": math.log(m.smear)}
    if name.startswith("REG"):
        return {"kind": "loglinear", "intercept": float(est.intercept_), "coef": [float(c) for c in est.coef_], "smear": math.log(m.smear)}
    if name.startswith("ANN"):
        return {"kind": "mlp", "x_mean": m.mu.tolist(), "x_sd": m.sd.tolist(), "y_mean": 0.0, "y_sd": 1.0,
                "weights": [w.tolist() for w in est.coefs_], "biases": [b.tolist() for b in est.intercepts_], "smear": math.log(m.smear)}
    return None


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--all", action="store_true", help="use every tropical and temperate angiosperm, not just tropical Asia")
    ap.add_argument("--max", type=int, default=60000, help="cap on trees (random sample) to keep SVM tractable")
    a = ap.parse_args(argv)
    from sklearn.model_selection import GroupKFold, GroupShuffleSplit

    path = Path(a.data)
    if not path.exists():
        sys.exit(f"Missing {path}. Download Tallo.csv from https://zenodo.org/records/6637599 and put it there.")
    t0 = time.time()
    D = load(path, a.all)
    n = len(D["d"])
    if n < 200:
        sys.exit(f"Only {n} usable trees in the region; try --all.")
    rng = np.random.default_rng(0)
    idx = np.arange(n)
    if n > a.max:
        idx = np.sort(rng.choice(n, a.max, replace=False))
    d, h, cd = D["d"][idx], D["h"][idx], D["cd"][idx]
    g = groups_of(D["lat"][idx], D["lon"][idx])
    tr, te = next(GroupShuffleSplit(1, test_size=0.2, random_state=0).split(d, groups=g))
    print(f"{n} usable trees ({D['rows_read']} read) -> using {len(idx)}: train {len(tr)} / test {len(te)} in {len(set(g[te]))} held-out 0.5 deg cells")

    rows = []
    for name, f in published().items():
        rows.append({"model": name, "family": "published", "fitted": False,
                     "test": metrics(d[te], f(h[te], cd[te]), h[te]), "train": metrics(d[tr], f(h[tr], cd[tr]), h[tr])})
        print(f"  {name:42s} test RMSE {rows[-1]['test']['rmse_cm']:6.2f}  R2 {rows[-1]['test']['r2']:.3f}")

    best, fitted = None, {}
    gkf = GroupKFold(5)
    for name, make in candidates().items():
        cv = []
        sub = tr if not name.startswith("SVM (RBF)") else tr[rng.permutation(len(tr))[:min(len(tr), 15000)]]
        for a_i, b_i in gkf.split(sub, groups=g[sub]):
            ia, ib = sub[a_i], sub[b_i]
            m = make().fit(h[ia], cd[ia], d[ia])
            cv.append(metrics(d[ib], m.predict(h[ib], cd[ib]), h[ib]))
        m = make().fit(h[sub], cd[sub], d[sub])
        row = {"model": name, "family": name.split()[0].split("-")[0], "fitted": True,
               "cv": {k: round(float(np.mean([c[k] for c in cv])), 3) for k in cv[0]},
               "train": metrics(d[sub], m.predict(h[sub], cd[sub]), h[sub]),
               "test": metrics(d[te], m.predict(h[te], cd[te]), h[te])}
        rows.append(row)
        fitted[name] = m
        print(f"  {name:42s} test RMSE {row['test']['rmse_cm']:6.2f}  R2 {row['test']['r2']:.3f}  (CV RMSE {row['cv']['rmse_cm']:.2f})")
        if export(name, m) and (best is None or row["cv"]["rmse_cm"] < best[1]["cv"]["rmse_cm"]):
            best = (name, row)

    overall = min((r for r in rows), key=lambda r: r["test"]["rmse_cm"])
    meta = {"data": "Tallo database (Jucker et al. 2022), Zenodo 10.5281/zenodo.6637599",
            "region": "all angiosperms" if a.all else "tropical Asia and Australasia (lon 90-160, lat -12 to 25)",
            "n_usable": int(n), "n_used": int(len(idx)), "n_train": int(len(tr)), "n_test": int(len(te)),
            "test_cells": int(len(set(g[te]))), "split": "by 0.5 degree site cell (20 % of cells held out)",
            "metrics_note": "D in cm. agb_bias_pct: summed Chave 2014 biomass from predicted vs measured D (same H, rho 0.57).",
            "best_overall_on_test": overall["model"], "seconds": round(time.time() - t0, 1)}
    OUT_METRICS.parent.mkdir(exist_ok=True)
    OUT_METRICS.write_text(json.dumps({**meta, "rows": rows}, indent=1))
    if best:
        name, row = best
        OUT_BEST.write_text(json.dumps({"name": name, **export(name, fitted[name]), "metrics": row["test"], "cv": row["cv"],
                                        "n_train": meta["n_train"], "n_test": meta["n_test"], "trained_on": meta["data"] + "; " + meta["region"]}, indent=1))
        print(f"\nDeployed in the app: {name} (best cross-validated model the app can run). Best on the test set overall: {overall['model']}.")
    print("wrote", OUT_METRICS)


if __name__ == "__main__":
    main()
