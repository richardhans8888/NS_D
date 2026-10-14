"""ncml: machine learning and benchmarking for the NusaCarbon disaster notebooks.

Data: the 'ml_cells' table of research/nusacarbon_data.sqlite, one row per 500 m cell of forest in a case's 80 km
study box (scripts/fetch_open.py: Hansen forest change, ESA CCI biomass, Copernicus DEM).

Task 1 (classification)  Where is forest carbon lost? Target: the cell lost >= 5 % of its standing forest in the event
                         years. 8 models + 2 baselines.
Task 2 (regression)      How much carbon does the forest hold? Target: ESA CCI above-ground biomass (Mg/ha) of the cell's
                         forest. 7 models + 1 baseline.
Evaluation               spatial 5-fold cross-validation: the map is cut into 4 x 4 km blocks and whole blocks are held
                         out, so a model is always scored on places it never saw (no leakage from neighbouring cells).
"""
from __future__ import annotations

import math
import sqlite3
import time
import warnings
from datetime import datetime, timezone

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, mean_absolute_error, mean_squared_error,
                             precision_recall_curve, r2_score, roc_auc_score, roc_curve)
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC, SVR
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

import ncviz as V

warnings.filterwarnings("ignore")

LOSS_THRESHOLD = 0.05
BLOCK = 8                       # cells per block side: 8 x 500 m = 4 km
FOLDS = 5
SVM_MAX = 3000                  # SVMs scale badly: trained on a random 3,000 cells of each training fold
CELL_DEG = 0.0045
FEATURES = {
    "tree_cover_2000": "Tree cover in 2000 (%)",
    "forest_frac": "Standing forest share of the cell",
    "recent_clearing_frac": "Cleared in the 3 years before",
    "nbr_recent_clearing_frac": "Clearing nearby (1.5 km)",
    "dist_old_clearing_km": "Distance to earlier clearing (km)",
    "dist_water_km": "Distance to water / coast (km)",
    "water_frac": "Water share of the cell",
    "elevation_m": "Elevation (m)",
    "slope_deg": "Mean slope (°)",
    "slope_max_deg": "Steepest slope (°)",
    "biomass_mg_ha": "Biomass before the event (Mg/ha)",
    "dist_event_km": "Distance to the event (km)",
    "dist_epicentre_km": "Distance to the epicentre (km)",
}
REG_EXCLUDE = {"biomass_mg_ha"}
MODEL_COLOR = dict(zip(["Logistic regression", "Naive Bayes", "k-nearest neighbours", "Decision tree", "Random forest",
                        "Gradient boosting", "Neural network (MLP)", "Support vector machine"], V.C))
BASE_COLOR = "#a3a29c"


# ------------------------------------------------------------------ data

def table(case) -> pd.DataFrame:
    df = case.csv("ml_cells")
    if df is None:
        raise ValueError(f"{case.id}: no ml_cells table; run  python research/scripts/fetch_open.py {case.id}")
    df = df.copy()
    df["lost"] = (df["loss_frac"] >= LOSS_THRESHOLD).astype(int)
    blocks = (df["row"] // BLOCK) * 10_000 + (df["col"] // BLOCK)
    uniq = np.random.default_rng(0).permutation(blocks.unique())
    fold_of = {b: i % FOLDS for i, b in enumerate(uniq)}
    df["block"] = blocks
    df["fold"] = blocks.map(fold_of)
    return df


def features(df: pd.DataFrame, regression: bool = False) -> list[str]:
    fs = [f for f in FEATURES if f in df and df[f].notna().mean() > 0.9]
    if regression:
        fs = [f for f in fs if f not in REG_EXCLUDE]
    return fs


def _X(df, fs):
    X = df[fs].astype(float)
    return X.fillna(X.median())


# ------------------------------------------------------------------ models

def classifiers() -> dict:
    sc = StandardScaler
    return {
        "Logistic regression": make_pipeline(sc(), LogisticRegression(max_iter=3000)),
        "Naive Bayes": make_pipeline(sc(), GaussianNB()),
        "k-nearest neighbours": make_pipeline(sc(), KNeighborsClassifier(n_neighbors=30, weights="distance")),
        "Decision tree": DecisionTreeClassifier(max_depth=8, min_samples_leaf=25, random_state=0),
        "Random forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=3, max_features="sqrt", n_jobs=-1, random_state=0),
        "Gradient boosting": HistGradientBoostingClassifier(max_iter=250, learning_rate=0.06, l2_regularization=1.0, random_state=0),
        "Neural network (MLP)": make_pipeline(sc(), MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-3, early_stopping=True, max_iter=300, random_state=0)),
        "Support vector machine": make_pipeline(sc(), SVC(C=2.0, gamma="scale", probability=True, random_state=0)),
    }


def regressors() -> dict:
    sc = StandardScaler
    return {
        "Linear regression (ridge)": make_pipeline(sc(), Ridge(alpha=1.0)),
        "k-nearest neighbours": make_pipeline(sc(), KNeighborsRegressor(n_neighbors=30, weights="distance")),
        "Decision tree": DecisionTreeRegressor(max_depth=10, min_samples_leaf=20, random_state=0),
        "Random forest": RandomForestRegressor(n_estimators=200, min_samples_leaf=3, max_features=0.5, n_jobs=-1, random_state=0),
        "Gradient boosting": HistGradientBoostingRegressor(max_iter=300, learning_rate=0.06, random_state=0),
        "Neural network (MLP)": make_pipeline(sc(), MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-3, early_stopping=True, max_iter=400, random_state=0)),
        "Support vector machine": make_pipeline(sc(), SVR(C=30.0, epsilon=5.0, gamma="scale")),
    }


REG_COLOR = {m: MODEL_COLOR.get(m, MODEL_COLOR["Logistic regression"]) for m in regressors()}   # same model, same colour


def _sub(idx, y, n, seed=0):
    if len(idx) <= n:
        return idx
    rng = np.random.default_rng(seed)
    if y is None:
        return rng.choice(idx, n, replace=False)
    pos, neg = idx[y[idx] == 1], idx[y[idx] == 0]
    k = max(1, round(n * len(pos) / len(idx)))
    return np.concatenate([rng.choice(pos, min(k, len(pos)), replace=False), rng.choice(neg, min(n - k, len(neg)), replace=False)])


# ------------------------------------------------------------------ task 1: where is carbon lost

def benchmark_classification(df: pd.DataFrame) -> dict:
    fs = features(df)
    X, y, fold = _X(df, fs).values, df["lost"].values, df["fold"].values
    stock, lostc, frac = df["carbon_stock_t"].fillna(0).values, df["carbon_lost_t"].fillna(0).values, df["loss_frac"].values
    out, oof, pred_carbon = [], {}, {}
    for name, model in classifiers().items():
        p = np.zeros(len(y)); t0 = time.time(); carbon = np.zeros(len(y))
        for k in range(FOLDS):
            tr, te = np.where(fold != k)[0], np.where(fold == k)[0]
            if y[tr].sum() < 3:
                p[te] = y[tr].mean(); continue
            if name == "Support vector machine":
                tr = _sub(tr, y, SVM_MAX, k)
            m = clone(model).fit(X[tr], y[tr])
            p[te] = m.predict_proba(X[te])[:, 1]
            rp, rn = frac[tr][y[tr] == 1].mean(), frac[tr][y[tr] == 0].mean()
            carbon[te] = stock[te] * (p[te] * rp + (1 - p[te]) * rn)
        oof[name], pred_carbon[name] = p, carbon.sum()
        out.append(_cls_metrics(name, y, p, time.time() - t0))
    # baselines
    base = np.zeros(len(y)); carbon = np.zeros(len(y))
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        base[te] = y[tr].mean()
        carbon[te] = stock[te] * frac[tr].mean()
    oof["Baseline: base rate"], pred_carbon["Baseline: base rate"] = base, carbon.sum()
    br = _cls_metrics("Baseline: base rate", y, base, 0.0)
    br.update({"roc_auc": 0.5, "pr_auc": float(y.mean())})      # a constant score ranks nothing: AUC 0.5, PR-AUC = base rate
    out.append(br)
    rule = -df["dist_old_clearing_km"].fillna(df["dist_old_clearing_km"].max()).values
    r = _cls_metrics("Baseline: nearest earlier clearing", y, rule, 0.0, prob=False)
    oof["Baseline: nearest earlier clearing"] = rule
    out.append(r)
    res = pd.DataFrame(out).set_index("model")
    obs = lostc.sum()
    res["carbon_lost_pred_t"] = pd.Series(pred_carbon)
    res["carbon_error_pct"] = 100 * (res["carbon_lost_pred_t"] - obs) / obs if obs else np.nan
    ranked = res[~res.index.str.startswith("Baseline")].sort_values("pr_auc", ascending=False)
    res["rank"] = pd.Series({m: i + 1 for i, m in enumerate(ranked.index)})
    best = ranked.index[0]
    calibrated = res[~res.index.str.startswith("Baseline")]["brier"].idxmin()
    return {"table": res.sort_values(["rank"], na_position="last"), "oof": oof, "y": y, "features": fs, "best": best, "calibrated": calibrated,
            "observed_carbon_t": obs, "prevalence": float(y.mean()), "n": len(y), "positives": int(y.sum()), "df": df}


def _cls_metrics(name, y, p, secs, prob=True):
    if y.min() == y.max():
        return {"model": name, "roc_auc": np.nan, "pr_auc": np.nan, "f1": np.nan, "precision": np.nan, "recall": np.nan,
                "threshold": np.nan, "accuracy": np.nan, "brier": np.nan, "seconds": round(secs, 1)}
    pr, rc, th = precision_recall_curve(y, p)
    f1 = 2 * pr * rc / np.maximum(pr + rc, 1e-12)
    i = int(np.nanargmax(f1[:-1])) if len(th) else 0
    t = th[i] if len(th) else 0.5
    yhat = (p >= t).astype(int)
    return {"model": name, "roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p), "f1": f1[i],
            "precision": pr[i], "recall": rc[i], "threshold": t if prob else np.nan, "accuracy": (yhat == y).mean(),
            "brier": brier_score_loss(y, p) if prob else np.nan, "seconds": round(secs, 1)}


def importance(bench: dict, n_repeats: int = 5) -> pd.Series:
    """Permutation importance of the best classifier on one held-out fold (drop in PR-AUC when a feature is shuffled)."""
    df, fs = bench["df"], bench["features"]
    X, y, fold = _X(df, fs).values, bench["y"], df["fold"].values
    k = int(pd.Series(fold[y == 1]).value_counts().idxmax()) if y.sum() else 0
    tr, te = np.where(fold != k)[0], np.where(fold == k)[0]
    if bench["best"] == "Support vector machine":
        tr = _sub(tr, y, SVM_MAX)
    m = clone(classifiers()[bench["best"]]).fit(X[tr], y[tr])
    r = permutation_importance(m, X[te], y[te], scoring="average_precision", n_repeats=n_repeats, random_state=0, n_jobs=1)
    return pd.Series(r.importances_mean, index=[FEATURES[f] for f in fs]).sort_values()


# ------------------------------------------------------------------ task 2: how much carbon

def benchmark_regression(df: pd.DataFrame) -> dict:
    d = df[(df["forest_frac"] >= 0.5) & df["biomass_mg_ha"].notna() & (df["biomass_mg_ha"] > 0)].reset_index(drop=True)
    fs = features(d, regression=True)
    X, y, fold = _X(d, fs).values, d["biomass_mg_ha"].values, d["fold"].values
    out, oof = [], {}
    for name, model in regressors().items():
        p = np.zeros(len(y)); t0 = time.time()
        for k in range(FOLDS):
            tr, te = np.where(fold != k)[0], np.where(fold == k)[0]
            if name == "Support vector machine":
                tr = _sub(tr, None, SVM_MAX, k)
            p[te] = clone(model).fit(X[tr], y[tr]).predict(X[te])
        oof[name] = p
        out.append(_reg_metrics(name, y, p, time.time() - t0))
    base = np.zeros(len(y))
    for k in range(FOLDS):
        base[fold == k] = y[fold != k].mean()
    oof["Baseline: mean"] = base
    out.append(_reg_metrics("Baseline: mean", y, base, 0.0))
    res = pd.DataFrame(out).set_index("model")
    ranked = res[~res.index.str.startswith("Baseline")].sort_values("rmse")
    res["rank"] = pd.Series({m: i + 1 for i, m in enumerate(ranked.index)})
    return {"table": res.sort_values("rank", na_position="last"), "oof": oof, "y": y, "features": fs, "best": ranked.index[0], "df": d}


def _reg_metrics(name, y, p, secs):
    rmse = math.sqrt(mean_squared_error(y, p))
    return {"model": name, "r2": r2_score(y, p), "rmse": rmse, "rel_rmse_pct": 100 * rmse / y.mean(), "mae": mean_absolute_error(y, p),
            "bias": float(np.mean(p - y)), "seconds": round(secs, 1)}


# ------------------------------------------------------------------ storing results for the all-cases notebook

def save(case, cls: dict, reg: dict) -> None:
    rows = []
    for m, r in cls["table"].iterrows():
        rows.append({"case_id": case.id, "task": "where carbon is lost (classification)", "model": m, **{k: _f(v) for k, v in r.items()}})
    for m, r in reg["table"].iterrows():
        rows.append({"case_id": case.id, "task": "how much carbon (regression)", "model": m, **{k: _f(v) for k, v in r.items()}})
    keys = list(dict.fromkeys(k for r in rows for k in r))
    con = sqlite3.connect(case.ds.path)
    have = [r[1] for r in con.execute('PRAGMA table_info("ml_benchmark")')]
    if not have:
        con.execute(f'CREATE TABLE ml_benchmark ({", ".join(chr(34) + k + chr(34) for k in keys + ["run_at"])})')
        have = keys + ["run_at"]
    for k in keys:
        if k not in have:
            con.execute(f'ALTER TABLE ml_benchmark ADD COLUMN "{k}"')
    con.execute("DELETE FROM ml_benchmark WHERE case_id = ?", (case.id,))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con.executemany(f'INSERT INTO ml_benchmark ({", ".join(chr(34) + k + chr(34) for k in keys)}, run_at) VALUES ({", ".join("?" * (len(keys) + 1))})',
                    [[r.get(k) for k in keys] + [now] for r in rows])
    con.commit(); con.close()


def _f(v):
    try:
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
    except (TypeError, ValueError):
        return v


# ------------------------------------------------------------------ figures

def _grid(df, col):
    r0, c0 = int(df["row"].min()), int(df["col"].min())
    a = np.full((int(df["row"].max()) - r0 + 1, int(df["col"].max()) - c0 + 1), np.nan)
    a[(df["row"] - r0).astype(int), (df["col"] - c0).astype(int)] = df[col].values
    ext = [df["lon"].min() - CELL_DEG / 2, df["lon"].max() + CELL_DEG / 2, df["lat"].min() - CELL_DEG / 2, df["lat"].max() + CELL_DEG / 2]
    return a, ext


def _map(ax, case, df, col, cmap, title, vmin=None, vmax=None, label=None, norm=None, legend=None):
    a, ext = _grid(df, col)
    ax.set_facecolor("#efeee9")
    im = ax.imshow(a, extent=ext, cmap=cmap, vmin=vmin, vmax=vmax, norm=norm, interpolation="nearest", aspect=1 / math.cos(math.radians(case.lat)))
    ax.scatter(case.lon, case.lat, marker="*", s=130, color=V.GROUP_COLOR.get(case.group, V.RED), edgecolor=V.INK, lw=0.7, zorder=5)
    ax.set_title(title, fontsize=10); ax.grid(False)
    ax.tick_params(labelsize=7)
    ax.xaxis.set_major_locator(mpl.ticker.MaxNLocator(3)); ax.yaxis.set_major_locator(mpl.ticker.MaxNLocator(3))
    if legend:                                   # categorical map: a legend, not a colour bar
        ax.legend(handles=[mpl.patches.Patch(color=c, label=l) for l, c in legend], loc="lower left", fontsize=7.5, frameon=True,
                  facecolor=V.SURF, edgecolor=V.GRID, ncol=len(legend) if len(legend) <= 2 else 1)
        return im
    cb = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.02)
    cb.outline.set_visible(False); cb.ax.tick_params(labelsize=7)
    if label:
        cb.set_label(label, fontsize=7.5, color=V.INK2)
    return im


def data_maps(case, df):
    """What the models see: six of the cell features, and what actually happened."""
    fig, ax = plt.subplots(2, 4, figsize=(13, 6.6))
    fig.subplots_adjust(left=0.03, right=0.97, top=0.84, bottom=0.07, wspace=0.32, hspace=0.32)
    _map(ax[0, 0], case, df, "tree_cover_2000", V.GREENS, "Tree cover 2000", 0, 100, "%")
    _map(ax[0, 1], case, df, "biomass_mg_ha", V.GREENS, "Biomass before the event", 0, np.nanpercentile(df["biomass_mg_ha"], 98), "Mg/ha")
    _map(ax[0, 2], case, df, "elevation_m", mpl.colormaps["Greys"], "Elevation", 0, None, "m")
    _map(ax[0, 3], case, df, "slope_deg", V.HEAT, "Mean slope", 0, None, "°")
    _map(ax[1, 0], case, df, "dist_old_clearing_km", V.BLUES.reversed(), "Distance to earlier clearing", 0, np.nanpercentile(df["dist_old_clearing_km"], 98), "km")
    _map(ax[1, 1], case, df, "nbr_recent_clearing_frac", V.HEAT, "Clearing nearby, 3 yrs before", 0, max(0.05, np.nanpercentile(df["nbr_recent_clearing_frac"], 98)), "share")
    _map(ax[1, 2], case, df, "loss_frac", V.HEAT, "Forest lost in the event years", 0, max(0.1, np.nanpercentile(df["loss_frac"], 99)), "share of the cell")
    _map(ax[1, 3], case, df, "carbon_lost_t", V.HEAT, "Carbon lost", 0, max(1, np.nanpercentile(df["carbon_lost_t"], 99)), "t C per cell")
    V.headline(fig, "What the models see, and what happened", f"{len(df):,} cells of 500 m with forest in the 80 km study box · bottom right: the targets")
    V.source(fig, "Hansen GFC v1.12; ESA CCI Biomass v5.01; Copernicus DEM GLO-30 (scripts/fetch_open.py)")
    return fig


def cv_map(case, df):
    """How the models are tested: 4 x 4 km blocks, each held out once."""
    fig, ax = plt.subplots(1, 2, figsize=(13, 5.4))
    fig.subplots_adjust(left=0.04, right=0.97, top=0.8, bottom=0.06, wspace=0.18)
    cmap = mpl.colors.ListedColormap(V.C[:FOLDS])
    _map(ax[0], case, df, "fold", cmap, "Test fold of every cell (4 km blocks)", -0.5, FOLDS - 0.5,
         legend=[(f"fold {i + 1}", V.C[i]) for i in range(FOLDS)])
    d = df.assign(lost_plot=df["lost"].astype(float))
    _map(ax[1], case, d, "lost_plot", mpl.colors.ListedColormap(["#dfe9e2", V.RED]), f"Target: lost ≥ {LOSS_THRESHOLD:.0%} of its forest", -0.5, 1.5,
         legend=[("forest kept", "#dfe9e2"), ("forest lost", V.RED)])
    n, pos = len(df), int(df["lost"].sum())
    V.headline(fig, "How the models are tested: spatial cross-validation",
               f"Train on 4 folds, test on the 5th, five times · {n:,} cells, {pos:,} lost forest ({100 * pos / n:.1f}%) · nearby cells never sit in both train and test")
    return fig


def benchmark_chart(b: dict):
    t = b["table"]
    order = t.sort_values("pr_auc").index
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.8), sharey=True)
    fig.subplots_adjust(left=0.2, right=0.985, top=0.76, bottom=0.12, wspace=0.08)
    for a, col, title in zip(ax, ["roc_auc", "pr_auc", "f1"], ["ROC-AUC (0.5 = guessing)", "PR-AUC (precision–recall)", "Best F1"]):
        v = t.loc[order, col]
        cols = [MODEL_COLOR.get(m, BASE_COLOR) for m in order]
        a.barh(range(len(order)), v.fillna(0), color=cols, height=0.66, edgecolor=V.SURF)
        for i, x in enumerate(v):
            if not np.isnan(x):
                a.text(x, i, f" {x:.3f}", va="center", fontsize=8, fontweight="bold" if order[i] == b["best"] else "normal")
        a.set_title(title); a.grid(axis="x"); a.grid(axis="y", visible=False); a.set_xlim(0, 1.12)
    ax[0].axvline(0.5, color=V.INK2, lw=0.8, ls=(0, (3, 2)))
    ax[1].axvline(b["prevalence"], color=V.INK2, lw=0.8, ls=(0, (3, 2)))
    ax[1].text(b["prevalence"], len(order) - 0.3, f" base rate {b['prevalence']:.3f}", fontsize=7.5, color=V.INK2, va="bottom")
    ax[0].set_yticks(range(len(order)), order, fontsize=9)
    V.headline(fig, "Benchmark: where is forest carbon lost?",
               f"Out-of-fold scores, {b['n']:,} cells · best by PR-AUC: {b['best']} · grey = baselines")
    V.source(fig, "scikit-learn; spatial 5-fold cross-validation on 4 km blocks")
    return fig


def curves(b: dict):
    y = b["y"]
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.7))
    fig.subplots_adjust(left=0.06, right=0.985, top=0.76, bottom=0.14, wspace=0.28)
    for m, p in b["oof"].items():
        col, lw, ls = MODEL_COLOR.get(m, BASE_COLOR), 2.4 if m == b["best"] else 1.3, "-" if m in MODEL_COLOR else (0, (3, 2))
        if y.min() == y.max():
            continue
        fpr, tpr, _ = roc_curve(y, p)
        ax[0].plot(fpr, tpr, color=col, lw=lw, ls=ls, label=m)
        pr, rc, _ = precision_recall_curve(y, p)
        ax[1].plot(rc, pr, color=col, lw=lw, ls=ls)
        if m in MODEL_COLOR or m == "Baseline: base rate":
            bins = np.linspace(0, 1, 11)
            idx = np.clip(np.digitize(p, bins) - 1, 0, 9)
            mp = [p[idx == i].mean() for i in range(10) if (idx == i).sum() >= 20]
            mo = [y[idx == i].mean() for i in range(10) if (idx == i).sum() >= 20]
            ax[2].plot(mp, mo, color=col, lw=lw, ls=ls, marker="o", ms=3)
    ax[0].plot([0, 1], [0, 1], color=V.GRID, lw=1); ax[0].set_xlabel("false positive rate"); ax[0].set_ylabel("true positive rate"); ax[0].set_title("ROC curves")
    ax[1].axhline(b["prevalence"], color=V.GRID, lw=1); ax[1].set_xlabel("recall (share of lost cells found)"); ax[1].set_ylabel("precision"); ax[1].set_title("Precision–recall")
    ax[2].plot([0, 1], [0, 1], color=V.INK2, lw=0.8, ls=(0, (2, 2))); ax[2].set_xlabel("predicted probability"); ax[2].set_ylabel("observed share lost")
    ax[2].set_title("Calibration (on the line = honest probabilities)")
    for a in ax:
        a.grid(True, which="both", axis="both", color=V.GRID, lw=0.5)
    ax[0].legend(fontsize=7, loc="lower right")
    V.headline(fig, "How the models trade off finding lost forest against false alarms", f"Thick line: {b['best']} · dashed grey: baselines")
    return fig


def confusion(b: dict):
    t = b["table"].loc[b["best"]]
    y, p = b["y"], b["oof"][b["best"]]
    cm = confusion_matrix(y, (p >= t["threshold"]).astype(int), labels=[0, 1])
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4), gridspec_kw={"width_ratios": [1, 1.4]})
    fig.subplots_adjust(left=0.08, right=0.97, top=0.78, bottom=0.12, wspace=0.3)
    a = ax[0]
    a.imshow(cm / cm.sum(axis=1, keepdims=True), cmap=V.BLUES, vmin=0, vmax=1)
    for (i, j), v in np.ndenumerate(cm):
        a.text(j, i, f"{v:,}\n{100 * v / max(cm[i].sum(), 1):.0f}% of row", ha="center", va="center", fontsize=10,
               color="white" if v / max(cm[i].sum(), 1) > 0.55 else V.INK)
    a.set_xticks([0, 1], ["predicted: kept", "predicted: lost"]); a.set_yticks([0, 1], ["actually kept", "actually lost"]); a.grid(False)
    a.set_title(f"Confusion matrix at threshold {t['threshold']:.2f}")
    a = ax[1]; a.axis("off")
    rows = [("Model", b["best"]), ("Cells tested", f"{b['n']:,} (all out-of-fold)"), ("Lost forest", f"{b['positives']:,} cells ({100 * b['prevalence']:.1f}%)"),
            ("ROC-AUC", f"{t['roc_auc']:.3f}"), ("PR-AUC", f"{t['pr_auc']:.3f}  ({t['pr_auc'] / max(b['prevalence'], 1e-9):.1f}× the base rate)"),
            ("Precision", f"{t['precision']:.1%} of cells flagged really lost forest"), ("Recall", f"{t['recall']:.1%} of the lost cells were found"),
            ("Accuracy", f"{t['accuracy']:.1%}  (all-'kept' would score {1 - b['prevalence']:.1%})"), ("Brier score", f"{t['brier']:.4f} (lower is better)")]
    for i, (k, v) in enumerate(rows):
        a.text(0, 1 - i * 0.11, k, fontsize=9.5, color=V.INK2, transform=a.transAxes, va="top")
        a.text(0.28, 1 - i * 0.11, v, fontsize=9.5, color=V.INK, fontweight="bold", transform=a.transAxes, va="top")
    V.headline(fig, "How accurate is the best model?", "Every number here comes from cells the model did not see when it was trained")
    return fig


def importance_chart(b: dict, imp: pd.Series):
    fig, ax = plt.subplots(figsize=(13, 4.6))
    fig.subplots_adjust(left=0.28, right=0.97, top=0.8, bottom=0.12)
    ax.barh(imp.index, imp.values, color=[V.GREEN if v > 0 else BASE_COLOR for v in imp.values], height=0.62)
    for i, v in enumerate(imp.values):
        ax.text(v, i, f" {v:+.3f}", va="center", fontsize=8)
    ax.axvline(0, color=V.INK2, lw=0.8); ax.grid(axis="x"); ax.grid(axis="y", visible=False)
    ax.set_xlabel("drop in PR-AUC when the feature is shuffled")
    V.headline(fig, f"What drives the prediction ({b['best']})", "Permutation importance on a held-out fold: the bigger the drop, the more the model relies on it")
    return fig


def risk_map(case, b: dict):
    df = b["df"].assign(p=b["oof"][b["best"]])
    fig, ax = plt.subplots(1, 2, figsize=(13, 5.6))
    fig.subplots_adjust(left=0.04, right=0.97, top=0.8, bottom=0.06, wspace=0.16)
    _map(ax[0], case, df, "p", V.HEAT, f"Predicted chance of losing forest ({b['best']})", 0, max(0.2, np.nanpercentile(df["p"], 99.5)), "probability")
    _map(ax[1], case, df, "loss_frac", V.HEAT, "What actually happened (Hansen)", 0, max(0.1, np.nanpercentile(df["loss_frac"], 99)), "share of the forest lost")
    V.headline(fig, "Predicted versus actual: where the forest carbon is lost",
               "Left: each cell scored by a model that never saw it (out-of-fold) · right: observed loss in the event years")
    return fig


def carbon_check(b: dict):
    t = b["table"].dropna(subset=["carbon_lost_pred_t"])
    order = t.sort_values("carbon_lost_pred_t").index
    fig, ax = plt.subplots(figsize=(13, 4.6))
    fig.subplots_adjust(left=0.24, right=0.94, top=0.78, bottom=0.12)
    obs = b["observed_carbon_t"]
    ax.barh(range(len(order)), t.loc[order, "carbon_lost_pred_t"] / 1000, color=[MODEL_COLOR.get(m, BASE_COLOR) for m in order], height=0.62)
    ax.axvline(obs / 1000, color=V.INK, lw=1.6)
    ax.text(obs / 1000, len(order) - 0.4, f" observed {obs / 1000:,.1f} kt C", fontsize=8.5, fontweight="bold", va="bottom")
    for i, m in enumerate(order):
        ax.text(t.loc[m, "carbon_lost_pred_t"] / 1000, i, f" {t.loc[m, 'carbon_error_pct']:+.0f}%", va="center", fontsize=8)
    ax.set_yticks(range(len(order)), order, fontsize=9); ax.grid(axis="x"); ax.grid(axis="y", visible=False)
    ax.set_xlabel("carbon lost in the study box (kt C, trees + roots)")
    V.headline(fig, "How much carbon is lost: predicted totals against the observed total",
               "Each cell's expected loss = its carbon × (chance of loss × typical loss share); summed over the box")
    V.source(fig, "Observed = Hansen forest loss in the event years × ESA CCI biomass × 0.47 × 1.25 (roots)")
    return fig


def regression_chart(r: dict):
    t = r["table"]
    order = t.sort_values("rmse", ascending=False).index
    fig = plt.figure(figsize=(13, 5.2))
    a1 = fig.add_axes([0.2, 0.12, 0.22, 0.64]); a2 = fig.add_axes([0.45, 0.12, 0.2, 0.64], sharey=a1); a3 = fig.add_axes([0.72, 0.12, 0.26, 0.64])
    cols = [REG_COLOR.get(m, BASE_COLOR) for m in order]
    a1.barh(range(len(order)), t.loc[order, "r2"].clip(lower=-0.2), color=cols, height=0.62)
    a2.barh(range(len(order)), t.loc[order, "rmse"], color=cols, height=0.62)
    for i, m in enumerate(order):
        a1.text(max(t.loc[m, "r2"], 0), i, f" {t.loc[m, 'r2']:.2f}", va="center", fontsize=8, fontweight="bold" if m == r["best"] else "normal")
        a2.text(t.loc[m, "rmse"], i, f" {t.loc[m, 'rmse']:.0f}", va="center", fontsize=8)
    a1.set_yticks(range(len(order)), order, fontsize=9); plt.setp(a2.get_yticklabels(), visible=False)
    a1.set_title("R² (1 = perfect)"); a2.set_title("RMSE (Mg/ha)")
    for a in (a1, a2):
        a.grid(axis="x"); a.grid(axis="y", visible=False)
    a1.set_xlim(-0.2, 1.1)
    y, p = r["y"], r["oof"][r["best"]]
    a3.hexbin(y, p, gridsize=35, cmap=V.GREENS, mincnt=1, lw=0)
    lim = [0, np.nanpercentile(np.r_[y, p], 99.5)]
    a3.plot(lim, lim, color=V.INK2, lw=0.9, ls=(0, (3, 2))); a3.set_xlim(lim); a3.set_ylim(lim)
    a3.set_xlabel("ESA CCI biomass (Mg/ha)"); a3.set_ylabel("predicted (Mg/ha)"); a3.set_title(r["best"]); a3.grid(False)
    tb = t.loc[r["best"]]
    V.headline(fig, "Benchmark: how much carbon is in the forest?",
               f"Predicting biomass from terrain, tree cover and clearing history · best {r['best']}: R² {tb['r2']:.2f}, RMSE {tb['rmse']:.0f} Mg/ha ({tb['rel_rmse_pct']:.0f}% of mean), bias {tb['bias']:+.1f}", y=0.995)
    V.source(fig, "Out-of-fold, spatial 5-fold cross-validation; cells with ≥ 50 % forest")
    return fig


def show_table(t: pd.DataFrame, kind: str = "cls"):
    if kind == "cls":
        cols = {"rank": "Rank", "roc_auc": "ROC-AUC", "pr_auc": "PR-AUC", "f1": "F1", "precision": "Precision", "recall": "Recall",
                "accuracy": "Accuracy", "brier": "Brier", "carbon_error_pct": "Carbon total error %", "seconds": "Train s (5 folds)"}
        fmt = {"ROC-AUC": "{:.3f}", "PR-AUC": "{:.3f}", "F1": "{:.3f}", "Precision": "{:.1%}", "Recall": "{:.1%}", "Accuracy": "{:.1%}",
               "Brier": "{:.4f}", "Carbon total error %": "{:+.0f}", "Train s (5 folds)": "{:.1f}", "Rank": "{:.0f}"}
        best_col, good_high = "PR-AUC", True
    else:
        cols = {"rank": "Rank", "r2": "R²", "rmse": "RMSE Mg/ha", "rel_rmse_pct": "RMSE % of mean", "mae": "MAE Mg/ha", "bias": "Bias Mg/ha", "seconds": "Train s (5 folds)"}
        fmt = {"R²": "{:.3f}", "RMSE Mg/ha": "{:.1f}", "RMSE % of mean": "{:.0f}", "MAE Mg/ha": "{:.1f}", "Bias Mg/ha": "{:+.1f}", "Train s (5 folds)": "{:.1f}", "Rank": "{:.0f}"}
        best_col, good_high = "R²", True
    d = t[[c for c in cols if c in t]].rename(columns=cols)
    return (d.style.format(fmt, na_rep="—").background_gradient(subset=[best_col], cmap=V.GREENS if good_high else V.GREENS.reversed())
            .set_properties(**{"font-size": "12px"}))


def summary_all(ds):
    """All cases side by side (from the ml_benchmark table the case notebooks write)."""
    t = ds.tables.get("ml_benchmark")
    if t is None:
        return None, None
    c = t[(t["task"].str.startswith("where")) & ~t["model"].str.startswith("Baseline")]
    piv = c.pivot_table(index="model", columns="case_id", values="pr_auc")
    roc = c.pivot_table(index="model", columns="case_id", values="roc_auc")
    r = t[(t["task"].str.startswith("how")) & ~t["model"].str.startswith("Baseline")].pivot_table(index="model", columns="case_id", values="r2")
    fig, ax = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [1.2, 1]})
    fig.subplots_adjust(left=0.15, right=0.98, top=0.8, bottom=0.12, wspace=0.42)
    for a, m, title, cmap in ((ax[0], roc, "ROC-AUC: where carbon is lost", V.BLUES), (ax[1], r, "R²: how much carbon (biomass)", V.GREENS)):
        a.imshow(m.values, cmap=cmap, vmin=0.5 if a is ax[0] else 0, vmax=1, aspect="auto")
        for (i, j), v in np.ndenumerate(m.values):
            if not np.isnan(v):
                a.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=7.5, color="white" if v > (0.85 if a is ax[0] else 0.6) else V.INK)
        a.set_xticks(range(m.shape[1]), m.columns, fontsize=8); a.set_yticks(range(m.shape[0]), m.index, fontsize=8.5); a.grid(False)
        a.set_title(title)
    V.headline(fig, "Every model on every disaster", "Out-of-fold scores from the 12 case notebooks (spatial 5-fold cross-validation)")
    return fig, (piv, roc, r)


CLS_INFO = {
    "Logistic regression": ("linear", "log-odds of loss as a weighted sum of the features; features standardised"),
    "Naive Bayes": ("probabilistic", "Gaussian naive Bayes: each feature's distribution per class, assumed independent"),
    "k-nearest neighbours": ("instance-based", "the 30 most similar cells vote, closer ones count more; features standardised"),
    "Decision tree": ("tree", "one tree, max depth 8, at least 25 cells per leaf"),
    "Random forest": ("ensemble of trees (bagging)", "200 trees on bootstrap samples, √(features) tried per split, ≥ 3 cells per leaf"),
    "Gradient boosting": ("ensemble of trees (boosting)", "250 shallow trees added one by one to fix the previous errors; learning rate 0.06, L2 1.0"),
    "Neural network (MLP)": ("neural network", "2 hidden layers (64 and 32 neurons, ReLU), L2 1e-3, early stopping; features standardised"),
    "Support vector machine": ("kernel", f"RBF kernel, C = 2, Platt-scaled probabilities; trained on {SVM_MAX:,} cells per fold; standardised"),
}
REG_INFO = {
    "Linear regression (ridge)": ("linear", "biomass as a weighted sum of the features, ridge penalty 1.0; standardised"),
    "k-nearest neighbours": ("instance-based", "mean of the 30 most similar cells, distance-weighted; standardised"),
    "Decision tree": ("tree", "one tree, max depth 10, at least 20 cells per leaf"),
    "Random forest": ("ensemble of trees (bagging)", "200 trees, half the features per split, ≥ 3 cells per leaf"),
    "Gradient boosting": ("ensemble of trees (boosting)", "300 boosting rounds, learning rate 0.06"),
    "Neural network (MLP)": ("neural network", "2 hidden layers (64, 32), L2 1e-3, early stopping; standardised"),
    "Support vector machine": ("kernel", f"ε-SVR, RBF kernel, C = 30, ε = 5 Mg/ha; {SVM_MAX:,} training cells per fold; standardised"),
}


def model_table(kind: str = "cls") -> pd.DataFrame:
    info = CLS_INFO if kind == "cls" else REG_INFO
    base = ({"Baseline: base rate": ("baseline", "predicts the share of lost cells in the training folds for every cell"),
             "Baseline: nearest earlier clearing": ("baseline", "rule: the closer a cell is to earlier clearing, the higher its risk")}
            if kind == "cls" else {"Baseline: mean": ("baseline", "predicts the training-fold mean biomass for every cell")})
    rows = [{"model": m, "family": f, "how it works / settings": d} for m, (f, d) in {**info, **base}.items()]
    return pd.DataFrame(rows).set_index("model").style.set_properties(**{"text-align": "left", "font-size": "12px"})
