"""ncviz: loading, plotting and carbon-pathway prediction for the NusaCarbon disaster-carbon research notebook.

Data: ONE file, research/nusacarbon_data.sqlite (every dataset is a table with a case_id column; maps and nested
records are JSON in the 'documents' table; 'sources' says where each dataset came from).

Notebook flow: load() the data -> visualise(case) -> predict(case) where the carbon goes.
One house style for every figure (light editorial look, validated categorical palette, thin marks, recessive grid).
"""
from __future__ import annotations

import json
import math
import sqlite3
import warnings
from datetime import date, datetime
from pathlib import Path

import matplotlib as mpl
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib import patheffects as _pe
from matplotlib.patches import Rectangle

warnings.filterwarnings("ignore", category=UserWarning)

RESEARCH = Path(__file__).resolve().parent
DB = RESEARCH / "nusacarbon_data.sqlite"

# ------------------------------------------------------------------ style

SURF, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#8a8984", "#e6e5e0"
# categorical slots in fixed order (validated palette: blue, orange, aqua, yellow, magenta, green, violet, red)
C = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = C
WINDOW_COLOR = {"before": BLUE, "during": ORANGE, "after": AQUA, "control": MUTED}
GROUP_COLOR = {"volcanic": RED, "fire": ORANGE, "conversion": VIOLET, "geohazard": YELLOW}
GROUP_LABEL = {"volcanic": "Volcano / tsunami", "fire": "Fire", "conversion": "Land conversion", "geohazard": "Earthquake / storm"}
BLUES = LinearSegmentedColormap.from_list("nc_blues", ["#eef4fc", "#9cc1ee", "#2a78d6", "#123f78"])
GREENS = LinearSegmentedColormap.from_list("nc_greens", ["#eef7f1", "#9fd8b5", "#1baf7a", "#0b5a3c"])
HEAT = LinearSegmentedColormap.from_list("nc_heat", ["#fff1c9", "#fdbe5c", "#f2703c", "#c42a35", "#6b0f2a"])
DIVERGE = LinearSegmentedColormap.from_list("nc_div", [ORANGE, "#f0eeea", BLUE])
MMI_COLORS = {1: "#ffffff", 2: "#bfccff", 3: "#a0e6ff", 4: "#80ffff", 5: "#7aff93", 6: "#ffff00", 7: "#ffc800", 8: "#ff9100", 9: "#ff0000", 10: "#c80000"}
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}


def setup() -> None:
    mpl.rcParams.update({
        "figure.facecolor": SURF, "axes.facecolor": SURF, "savefig.facecolor": SURF, "figure.dpi": 110,
        "font.family": "sans-serif", "font.sans-serif": ["Inter", "Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 10, "axes.titlesize": 11.5, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 10,
        "axes.labelsize": 9.5, "axes.labelcolor": INK2, "axes.edgecolor": GRID, "axes.linewidth": 0.8,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y",
        "grid.color": GRID, "grid.linewidth": 0.7, "xtick.color": MUTED, "ytick.color": MUTED, "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5, "xtick.major.size": 0, "ytick.major.size": 0, "legend.frameon": False, "legend.fontsize": 8.5,
        "text.color": INK, "lines.linewidth": 2.0, "lines.solid_capstyle": "round", "figure.constrained_layout.use": False,
    })
    import logging
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)


def headline(fig, title: str, sub: str = "", y: float = 0.995) -> None:
    fig.text(0.012, y, title, fontsize=15, fontweight="bold", color=INK, va="top", ha="left")
    if sub:
        fig.text(0.012, y - 0.045 * (6 / fig.get_figheight()), sub, fontsize=10, color=INK2, va="top", ha="left")


def source(fig, text: str) -> None:
    fig.text(0.012, 0.004, "Source: " + text, fontsize=7.5, color=MUTED, va="bottom", ha="left")


def _date_axis(ax, fmt="%b %Y", minor=None):
    ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))
    if minor:
        ax.xaxis.set_minor_locator(minor)


def _event_line(ax, ev, label=True, y=0.98):
    if ev is None:
        return
    ax.axvline(pd.Timestamp(ev), color=RED, lw=1.2, ls=(0, (4, 3)), zorder=5)
    if label:
        ax.text(pd.Timestamp(ev), y - 0.08, " event", transform=ax.get_xaxis_transform(), color=RED, fontsize=8, va="top", ha="left", fontweight="bold")


def _windows(ax, case, alpha=0.07, labels=False):
    for k in ("before", "during", "after"):
        s, e = case.info.get(f"{k}_start"), case.info.get(f"{k}_end")
        if s and e:
            ax.axvspan(pd.Timestamp(s), pd.Timestamp(e), color=WINDOW_COLOR[k], alpha=alpha, lw=0, zorder=0)
            if labels:
                ax.text(pd.Timestamp(s) + (pd.Timestamp(e) - pd.Timestamp(s)) / 2, 1.0, k, transform=ax.get_xaxis_transform(),
                        ha="center", va="bottom", fontsize=8, color=WINDOW_COLOR[k], fontweight="bold")


# ------------------------------------------------------------------ data

class Dataset:
    """The whole research data file, loaded once: ds.tables[name] (DataFrames), ds.doc(case, name), ds['B10'] -> Case."""

    def __init__(self, path: str | Path = DB):
        self.path = Path(path)
        con = sqlite3.connect(self.path)
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        self.tables = {n: pd.read_sql(f'SELECT * FROM "{n}"', con) for n in names if n != "documents"}
        self.docs = {(c, n): txt for c, n, txt in con.execute("SELECT case_id, name, content FROM documents")}
        con.close()
        self._json: dict = {}
        self.cases = [Case(self, r) for r in self.tables["cases"].sort_values("case_id").to_dict("records")]
        self.by_id = {c.id: c for c in self.cases}

    def __getitem__(self, cid: str) -> "Case":
        return self.by_id[cid]

    def table(self, name: str, case_id: str | None = None):
        t = self.tables.get(name)
        if t is None:
            return None
        if case_id is not None:
            t = t[t["case_id"] == case_id]
        t = t.drop(columns="case_id").reset_index(drop=True)
        return None if t.empty else t

    def doc(self, case_id: str, name: str):
        key = (case_id, name)
        if key not in self._json and key in self.docs:
            self._json[key] = json.loads(self.docs[key])
        return self._json.get(key)

    def inventory(self) -> pd.DataFrame:
        """Every dataset in the file: what it is, how many rows, which cases have it, and where it came from."""
        src = self.tables.get("sources", pd.DataFrame(columns=["dataset", "case_id", "rows", "source"]))
        rows = []
        for name, t in self.tables.items():
            if name in ("sources", "ee_log"):
                continue
            s = src[src["dataset"] == name]
            ids = sorted(set(t["case_id"])) if "case_id" in t else []
            rows.append({"dataset": name, "kind": "table", "rows": len(t), "columns": t.shape[1] - 1,
                         "cases": ", ".join(ids) if len(ids) < 12 else "all 12", "source": s["source"].iloc[0] if len(s) else ""})
        for name in sorted({n for _, n in self.docs}):
            ids = sorted(c for c, n in self.docs if n == name)
            s = src[src["dataset"] == name]
            rows.append({"dataset": name, "kind": "map / JSON", "rows": int(pd.to_numeric(s["rows"], errors="coerce").fillna(1).sum()) if len(s) else len(ids),
                         "columns": None, "cases": ", ".join(ids), "source": s["source"].iloc[0] if len(s) else ""})
        out = pd.DataFrame(rows).set_index("dataset")
        out["columns"] = out["columns"].astype("Int64")
        return out


_DS: Dataset | None = None


def load(path: str | Path = DB) -> Dataset:
    """Load the research data file (call once at the top of the notebook)."""
    global _DS, _LAND
    _DS, _LAND = Dataset(path), None
    return _DS


def _ds() -> Dataset:
    return _DS if _DS is not None else load()


class Case:
    """One disaster: its row of the cases table plus its slice of every dataset."""

    def __init__(self, ds: Dataset, info: dict):
        self.ds, self.info = ds, info
        self.id, self.name, self.group = info["case_id"], info["name"], info["group"]
        self.lon, self.lat = float(info["lon"]), float(info["lat"])
        try:
            self.event = pd.Timestamp(info["event"])
        except (ValueError, TypeError):
            self.event = None
        self.daily = self.csv("weather_daily", parse="time")
        self.hourly = self.csv("weather_hourly", parse="time")
        self.normals = self.csv("climate_normals")
        self.ncei = self.csv("ncei_records")

    def __repr__(self):
        return f"<Case {self.id} {self.name}>"

    def has(self, name: str) -> bool:
        if (self.id, name) in self.ds.docs:
            return True
        t = self.ds.tables.get(name)
        return t is not None and bool((t["case_id"] == self.id).any())

    def json(self, name: str):
        return self.ds.doc(self.id, name)

    def csv(self, name: str, parse=None):
        df = self.ds.table(name, self.id)
        if df is not None and parse:
            df[parse] = pd.to_datetime(df[parse])
        return df

    @property
    def box(self):
        i = self.info
        return [float(i["west"]), float(i["south"]), float(i["east"]), float(i["north"])]

    @property
    def core(self):
        i = self.info
        return [float(i["core_west"]), float(i["core_south"]), float(i["core_east"]), float(i["core_north"])]

    def windows(self):
        out = []
        for k in ("before", "during", "after", "control"):
            s, e = self.info.get(f"{k}_start"), self.info.get(f"{k}_end")
            if s and e:
                out.append((k, pd.Timestamp(s), pd.Timestamp(e)))
        return out


def all_cases() -> list[Case]:
    return _ds().cases


_LAND = None


def land():
    global _LAND
    if _LAND is None:
        j = _ds().doc("ALL", "coastlines")
        polys = []
        for geom in [j["IDN"]] + list(j["others"].values()):
            coords = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
            for p in coords:
                polys.append((np.array(p[0]), geom is j["IDN"]))
        _LAND = polys
    return _LAND


def km(lon1, lat1, lon2, lat2):
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def facts(case: Case) -> pd.DataFrame:
    i = case.info
    rows = [("Case", f"{case.id} · {case.name}"), ("Hazard group", GROUP_LABEL.get(case.group, case.group)),
            ("What changed", i["mechanism"]), ("Event", i["event"]), ("Location", f"{case.lat:.3f}°, {case.lon:.3f}°"),
            ("Study box", f"{2 * float(i['box_half_km']):.0f} × {2 * float(i['box_half_km']):.0f} km (GEDI, Hansen, Sentinel-5P)"),
            ("Event core", f"{2 * float(i['core_half_km']):.0f} × {2 * float(i['core_half_km']):.0f} km (change detection, crowns, FIRMS)")]
    for k, s, e in case.windows():
        rows.append((f"{k.title()} window", f"{s:%d %b %Y} – {e:%d %b %Y}"))
    rows.append(("Biomass labels", i["label_source"]))
    if i.get("warnings"):
        rows.append(("Caveats", i["warnings"].replace(" | ", "\n")))
    return pd.DataFrame(rows, columns=["", " "]).set_index("")


def inventory(case: Case) -> pd.DataFrame:
    """The datasets this case has in the data file, with row counts."""
    rows = []
    for name, t in case.ds.tables.items():
        if name in ("sources", "ee_log", "cases") or "case_id" not in t:
            continue
        n = int((t["case_id"] == case.id).sum())
        if n:
            rows.append({"dataset": name, "rows": n, "columns": t.shape[1] - 1})
    for c, n in case.ds.docs:
        if c == case.id:
            rows.append({"dataset": n, "rows": None, "columns": None})
    return pd.DataFrame(rows).set_index("dataset")


def preview(ds: Dataset, n: int = 4) -> None:
    """Show the first rows of every dataset table."""
    from IPython.display import Markdown, display
    for name, t in ds.tables.items():
        if name in ("ee_log", "cases"):
            continue
        display(Markdown(f"**`{name}`** · {len(t):,} rows × {t.shape[1]} columns"))
        display(t.head(n))


# ------------------------------------------------------------------ 1. where and when

def _land(ax, polys, focus_idn=True):
    idn = [p for p, is_idn in polys if is_idn]
    oth = [p for p, is_idn in polys if not is_idn]
    ax.add_collection(PolyCollection(oth, facecolor="#ecebe6", edgecolor="#d6d4cd", lw=0.4, zorder=1))
    ax.add_collection(PolyCollection(idn, facecolor="#e2efe6" if focus_idn else "#ecebe6", edgecolor="#a9c7b4", lw=0.5, zorder=1))


def _geo_axes(ax, ext):
    ax.set_xlim(ext[0], ext[2]); ax.set_ylim(ext[1], ext[3])
    ax.set_aspect(1 / math.cos(math.radians((ext[1] + ext[3]) / 2)))
    ax.set_facecolor("#f3f6f8")
    ax.grid(True, axis="both", color="#e3e8ec", lw=0.6)
    ax.xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f"{v:.1f}°E" if abs(v - round(v)) > 1e-6 else f"{v:.0f}°E"))
    ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f"{abs(v):.1f}°{'S' if v < 0 else 'N'}" if abs(v - round(v)) > 1e-6 else f"{abs(v):.0f}°{'S' if v < 0 else 'N'}"))
    for s in ax.spines.values():
        s.set_visible(True); s.set_color("#cfd6db")


def _scalebar(ax, ext, km_len=None):
    lat = ext[1] + (ext[3] - ext[1]) * 0.07
    width_km = km(ext[0], lat, ext[2], lat)
    km_len = km_len or [v for v in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500) if v <= width_km / 4][-1]
    dlon = km_len / (111.32 * math.cos(math.radians(lat)))
    x0 = ext[0] + (ext[2] - ext[0]) * 0.05
    ax.plot([x0, x0 + dlon], [lat, lat], color=INK, lw=2.5, solid_capstyle="butt", zorder=9)
    ax.text(x0 + dlon / 2, lat + (ext[3] - ext[1]) * 0.015, f"{km_len} km", ha="center", va="bottom", fontsize=8, color=INK, zorder=9)


def map_where(case: Case, others: list[Case] | None = None, extra=None):
    """Indonesia with every case, and a zoom on this case's study box and event core."""
    polys = land()
    fig = plt.figure(figsize=(13, 5.6))
    a1 = fig.add_axes([0.03, 0.08, 0.52, 0.78])
    a2 = fig.add_axes([0.60, 0.08, 0.38, 0.78])
    _land(a1, polys)
    _geo_axes(a1, [94, -11.5, 141.5, 6.5])
    for o in others or []:
        if o.id == case.id:
            continue
        a1.scatter(o.lon, o.lat, s=34, color=GROUP_COLOR.get(o.group, MUTED), alpha=0.45, edgecolor=SURF, lw=0.8, zorder=4)
        a1.text(o.lon + 0.5, o.lat + 0.35, o.id, fontsize=7, color=MUTED, zorder=4)
    a1.scatter(case.lon, case.lat, s=170, marker="*", color=GROUP_COLOR.get(case.group, RED), edgecolor=INK, lw=0.8, zorder=6)
    a1.text(case.lon + 0.7, case.lat + 0.55, f"{case.id} · {case.name}", fontsize=9, fontweight="bold", color=INK, zorder=6,
            bbox=dict(boxstyle="round,pad=0.3", fc=SURF, ec=GRID, lw=0.6))
    b = case.box
    a1.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec=INK, lw=0.8, zorder=5))
    a1.set_title("All 12 real-disaster cases", loc="left")
    handles = [mpl.lines.Line2D([], [], marker="o", ls="", color=c, label=GROUP_LABEL[g], markersize=6) for g, c in GROUP_COLOR.items()]
    a1.legend(handles=handles, loc="lower left", fontsize=8, ncol=2, frameon=True, facecolor=SURF, edgecolor=GRID)

    pad = (b[2] - b[0]) * 0.18
    ext = [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]
    _land(a2, polys)
    _geo_axes(a2, ext)
    if extra:
        extra(a2)
    a2.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec=INK, lw=1.1, ls=(0, (5, 3)), zorder=7))
    cb = case.core
    a2.add_patch(Rectangle((cb[0], cb[1]), cb[2] - cb[0], cb[3] - cb[1], fc=GROUP_COLOR.get(case.group, RED), alpha=0.12,
                           ec=GROUP_COLOR.get(case.group, RED), lw=1.6, zorder=7))
    a2.scatter(case.lon, case.lat, s=200, marker="*", color=GROUP_COLOR.get(case.group, RED), edgecolor=INK, lw=0.8, zorder=8)
    a2.text(b[0], b[3] + (ext[3] - ext[1]) * 0.012, f"study box {2 * float(case.info['box_half_km']):.0f} km", fontsize=8, color=INK2, va="bottom")
    a2.text(cb[2], cb[3], f" event core {2 * float(case.info['core_half_km']):.0f} km", fontsize=8, color=GROUP_COLOR.get(case.group, RED),
            va="bottom", fontweight="bold", zorder=8)
    _scalebar(a2, ext)
    a2.set_title("Study area", loc="left")
    headline(fig, f"{case.id} · {case.name}", f"{case.info['mechanism'].capitalize()} · event {case.info['event']}", y=0.995)
    source(fig, "Natural Earth 1:10m coastlines; case catalogue backend/app/cases.py")
    return fig


def timeline(case: Case):
    """The composite windows the analysis compares, on one time axis."""
    w = case.windows()
    if not w:
        return None
    fig, ax = plt.subplots(figsize=(13, 2.1))
    fig.subplots_adjust(left=0.09, right=0.98, top=0.62, bottom=0.25)
    order = {"control": 3, "before": 2, "during": 1, "after": 0}
    for k, s, e in w:
        y = order[k]
        ax.barh(y, (e - s).days, left=s, height=0.55, color=WINDOW_COLOR[k], alpha=0.85 if k != "control" else 0.5)
        span = (max(x[2] for x in w) - min(x[1] for x in w)).days or 1
        lab = f"{s:%d %b %y} – {e:%d %b %y}"
        if (e - s).days / span > 0.16:
            ax.text(s + (e - s) / 2, y, lab, ha="center", va="center", fontsize=7.5,
                    color="white" if k != "control" else INK, fontweight="bold")
        else:
            ax.text(e + pd.Timedelta(days=max(2, span // 150)), y, lab, ha="left", va="center", fontsize=7.5, color=INK2)
    ax.set_yticks([order[k] for k, _, _ in w], [k for k, _, _ in w])
    ax.grid(False); ax.spines["left"].set_visible(False)
    _event_line(ax, case.event)
    _date_axis(ax, "%b %Y")
    headline(fig, "Comparison windows", "Satellite composites are built for each window and compared; the control repeats the before-season one year earlier", y=0.99)
    return fig


# ------------------------------------------------------------------ 2. weather and climate

def _normal_daily(case: Case, idx: pd.DatetimeIndex) -> pd.Series:
    n = case.normals.set_index("month")["rain_mean_mm"]
    return pd.Series([n[d.month] / d.days_in_month for d in idx], index=idx)


def weather_overview(case: Case):
    """Daily rain, 30-day rain against the 1991-2020 normal, and wind; windows shaded, event marked."""
    df = case.daily.set_index("time")
    norm = _normal_daily(case, df.index)
    r30, n30 = df["precipitation_sum"].rolling(30, min_periods=20).sum(), norm.rolling(30, min_periods=20).sum()
    fig, ax = plt.subplots(3, 1, figsize=(13, 8.6), sharex=True, gridspec_kw={"height_ratios": [1, 1.25, 1]})
    fig.subplots_adjust(left=0.07, right=0.985, top=0.885, bottom=0.07, hspace=0.32)
    a = ax[0]
    a.bar(df.index, df["precipitation_sum"], width=1.0, color=BLUE, alpha=0.9)
    a.set_ylabel("mm / day"); a.set_title("Daily rainfall")
    big = df["precipitation_sum"].idxmax()
    a.annotate(f"{df['precipitation_sum'].max():.0f} mm\n{big:%d %b %Y}", (big, df['precipitation_sum'].max()), xytext=(8, -6),
               textcoords="offset points", fontsize=8, color=INK2, va="top")
    a = ax[1]
    a.plot(r30.index, r30, color=INK, lw=1.6, label="Last 30 days, observed")
    a.plot(n30.index, n30, color=MUTED, lw=1.2, ls=(0, (3, 2)), label="1991–2020 normal")
    a.fill_between(r30.index, r30, n30, where=r30 < n30, color=ORANGE, alpha=0.35, lw=0, label="drier than normal")
    a.fill_between(r30.index, r30, n30, where=r30 >= n30, color=BLUE, alpha=0.25, lw=0, label="wetter than normal")
    a.set_ylabel("mm in 30 days"); a.set_title("30-day rainfall against the 30-year normal")
    a.legend(loc="upper left", ncol=4)
    a = ax[2]
    a.plot(df.index, df["wind_gusts_10m_max"], color=VIOLET, lw=1.0, alpha=0.55, label="max gust")
    a.plot(df.index, df["wind_speed_10m_max"], color=VIOLET, lw=1.6, label="max wind (10 m)")
    a.set_ylabel("km/h"); a.set_title("Daily maximum wind"); a.legend(loc="upper left", ncol=2)
    for a in ax:
        _windows(a, case)
        _event_line(a, case.event, label=a is ax[0])
    _windows(ax[0], case, alpha=0, labels=True)
    _date_axis(ax[2], "%b %Y")
    span = f"{df.index.min():%d %b %Y} – {df.index.max():%d %b %Y}"
    headline(fig, "Weather around the event", f"ERA5 reanalysis at the case point, {span}; shading = comparison windows (blue before, orange during, aqua after)")
    source(fig, "ERA5 (Hersbach et al. 2020) via the Open-Meteo archive API; normals = ERA5 monthly means 1991–2020")
    return fig


def rain_anomaly(case: Case):
    """Each month's rain as a percentage of its 1991-2020 normal (diverging: orange drier, blue wetter)."""
    df = case.daily.set_index("time")["precipitation_sum"].resample("MS").sum()
    full = case.daily.set_index("time")["precipitation_sum"].resample("MS").count()
    df = df[full >= 25]
    n = case.normals.set_index("month")["rain_mean_mm"]
    pct = 100 * df / [n[d.month] for d in df.index]
    fig, ax = plt.subplots(figsize=(13, 3.9))
    fig.subplots_adjust(left=0.07, right=0.985, top=0.78, bottom=0.14)
    dev = (pct - 100).clip(-100, 150)
    cols = [DIVERGE(Normalize(-100, 100)(min(max(v, -100), 100))) for v in dev]
    ax.bar(pct.index, dev, width=25, color=cols, edgecolor=SURF, lw=0.8)
    ax.axhline(0, color=INK2, lw=0.8)
    for d, v, p in zip(pct.index, dev, pct):
        if abs(v) >= 45:
            ax.text(d, v + (6 if v > 0 else -6), f"{p:.0f}%", ha="center", va="bottom" if v > 0 else "top", fontsize=7.5, color=INK2)
    ax.set_ylabel("% above / below normal")
    ax.set_ylim(min(-30, dev.min() - 22), max(30, dev.max() + 22))
    ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f"{v:+.0f}"))
    _event_line(ax, case.event)
    _date_axis(ax, "%b %y")
    driest = pct.idxmin()
    headline(fig, "Monthly rainfall anomaly", f"Driest month: {driest:%B %Y} at {pct.min():.0f}% of normal · wettest: {pct.idxmax():%B %Y} at {pct.max():.0f}%")
    source(fig, "ERA5 via Open-Meteo; normal = 1991–2020 mean of the same calendar month")
    return fig


def event_hours(case: Case):
    """Hour by hour, ten days either side of the event: wind and rain, with a wind rose for the event window."""
    if case.hourly is None:
        return None
    h = case.hourly.set_index("time")
    fig = plt.figure(figsize=(13, 6.6))
    a1 = fig.add_axes([0.06, 0.52, 0.62, 0.32])
    a2 = fig.add_axes([0.06, 0.10, 0.62, 0.32], sharex=a1)
    a3 = fig.add_axes([0.73, 0.10, 0.25, 0.70], projection="polar")
    a1.plot(h.index, h["wind_gusts_10m"], color=VIOLET, lw=0.9, alpha=0.5, label="gust 10 m")
    a1.plot(h.index, h["wind_speed_100m"], color=AQUA, lw=1.2, label="wind 100 m")
    a1.plot(h.index, h["wind_speed_10m"], color=VIOLET, lw=1.5, label="wind 10 m")
    a1.set_ylabel("km/h"); a1.set_title("Wind, hourly"); a1.legend(ncol=3, loc="upper left")
    a2.bar(h.index, h["precipitation"], width=1 / 24, color=BLUE)
    a2.set_ylabel("mm / hour"); a2.set_title("Rain, hourly")
    for a in (a1, a2):
        _event_line(a, case.event, label=a is a1)
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    plt.setp(a1.get_xticklabels(), visible=False)
    ev = case.event
    sel = h.loc[ev - pd.Timedelta(days=3): ev + pd.Timedelta(days=3)] if ev is not None else h
    windrose(a3, sel["wind_direction_10m"], sel["wind_speed_10m"])
    a3.set_title("Wind rose, event ±3 days\n(direction wind blows FROM)", fontsize=9.5, pad=18)
    tot = h.loc[ev - pd.Timedelta(days=1): ev + pd.Timedelta(days=2), "precipitation"].sum() if ev is not None else h["precipitation"].sum()
    headline(fig, "The event hour by hour", f"ERA5, 10 days either side · rain from day −1 to +2: {tot:.0f} mm · max gust {h['wind_gusts_10m'].max():.0f} km/h")
    source(fig, "ERA5 via Open-Meteo (hourly, UTC)")
    return fig


def windrose(ax, direction, speed, bins=(0, 5, 10, 20, 30, 300)):
    d = np.asarray(direction, float); s = np.asarray(speed, float)
    ok = ~np.isnan(d) & ~np.isnan(s)
    d, s = d[ok], s[ok]
    sectors = 16
    width = 2 * np.pi / sectors
    centers = np.arange(sectors) * width
    idx = np.round(d / (360 / sectors)).astype(int) % sectors
    bottom = np.zeros(sectors)
    shades = [BLUES(x) for x in np.linspace(0.25, 1, len(bins) - 1)]
    for i in range(len(bins) - 1):
        m = (s >= bins[i]) & (s < bins[i + 1])
        counts = np.bincount(idx[m], minlength=sectors) / max(len(d), 1) * 100
        ax.bar(centers, counts, width=width * 0.92, bottom=bottom, color=shades[i], edgecolor=SURF, lw=0.6,
               label=f"{bins[i]}–{bins[i + 1]} km/h" if bins[i + 1] < 300 else f"> {bins[i]} km/h")
        bottom += counts
    ax.set_theta_zero_location("N"); ax.set_theta_direction(-1)
    ax.set_xticks(np.radians([0, 90, 180, 270]), ["N", "E", "S", "W"])
    ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.tick_params(axis="y", labelsize=7, colors=MUTED)
    ax.grid(color=GRID)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3, fontsize=7, handlelength=1, columnspacing=0.8)


def climate_heatmap(case: Case):
    """Rain per month, year by year, against the normal: the seasonal rhythm and the odd years."""
    s = case.daily.set_index("time")["precipitation_sum"]
    m = s.resample("MS").sum()
    cnt = s.resample("MS").count()
    m = m[cnt >= 25]
    tab = m.groupby([m.index.year, m.index.month]).sum().unstack()
    n = case.normals.set_index("month")["rain_mean_mm"]
    pct = 100 * tab / n.values[None, : tab.shape[1]] if tab.shape[1] == 12 else 100 * tab / n.reindex(tab.columns).values[None, :]
    fig, ax = plt.subplots(1, 2, figsize=(13, 0.55 * len(tab) + 2.6), gridspec_kw={"width_ratios": [3.2, 1]})
    fig.subplots_adjust(left=0.06, right=0.97, top=0.78, bottom=0.12, wspace=0.30)
    a = ax[0]
    im = a.imshow(pct.values, cmap=DIVERGE, vmin=0, vmax=200, aspect="auto")
    for (i, j), v in np.ndenumerate(tab.values):
        if not np.isnan(v):
            a.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5, color=INK if 40 < pct.values[i, j] < 170 else "white")
    a.set_xticks(range(tab.shape[1]), [date(2000, mm, 1).strftime("%b") for mm in tab.columns])
    a.set_yticks(range(len(tab)), tab.index)
    a.grid(False)
    cb = fig.colorbar(im, ax=a, fraction=0.025, pad=0.01)
    cb.set_label("% of 1991–2020 normal", fontsize=8, color=INK2); cb.outline.set_visible(False)
    a.set_title("Monthly rain (mm); colour = % of normal")
    a = ax[1]
    yr = tab.sum(axis=1)
    full = tab.notna().sum(axis=1) == 12
    a.barh(range(len(yr)), yr, color=[BLUE if f else GRID for f in full], height=0.6)
    a.axvline(n.sum(), color=INK2, ls=(0, (3, 2)), lw=1)
    a.text(n.sum(), -0.75, " normal", fontsize=7.5, color=INK2, va="bottom")
    a.set_yticks(range(len(yr)), yr.index); a.invert_yaxis()
    a.grid(axis="x"); a.grid(axis="y", visible=False)
    a.set_title("Yearly total (mm)")
    ax[0].set_ylim(len(tab) - 0.5, -0.5)
    headline(fig, "Rainfall year by year", "Each cell is one month's rain; brown = drier than the 1991–2020 normal, blue = wetter (grey yearly bars are incomplete years)")
    source(fig, "ERA5 via Open-Meteo")
    return fig


# ------------------------------------------------------------------ 3. hazard-specific

def _mmi_lines(ax, gj, lw=1.6):
    for f in gj["features"]:
        v = f["properties"].get("value")
        col = f["properties"].get("color") or MMI_COLORS.get(int(round(v or 0)), MUTED)
        for line in f["geometry"]["coordinates"]:
            a = np.array(line)
            ax.plot(a[:, 0], a[:, 1], color=col, lw=lw if float(v) % 1 == 0 else lw * 0.5, zorder=4,
                    path_effects=[_pe.withStroke(linewidth=lw + 1.3, foreground="#00000022")] if float(v) % 1 == 0 else None)


def quake_shakemap(case: Case):
    """ShakeMap intensity contours with the aftershock sequence, and peak ground acceleration."""
    mmi = case.json("shakemap_mmi")
    seq = case.csv("usgs_aftershocks", parse="time")
    ev = case.json("usgs_event")
    elon, elat, edep = ev["geometry"]["coordinates"]
    p = ev["properties"]
    polys = land()
    xs = [c[0] for f in mmi["features"] for ln in f["geometry"]["coordinates"] for c in ln]
    ys = [c[1] for f in mmi["features"] for ln in f["geometry"]["coordinates"] for c in ln]
    ext = [min(xs), min(ys), max(xs), max(ys)]
    fig = plt.figure(figsize=(13, 7.2))
    a1 = fig.add_axes([0.04, 0.08, 0.55, 0.78])
    _land(a1, polys); _geo_axes(a1, ext)
    _mmi_lines(a1, mmi)
    for f in mmi["features"]:
        v = f["properties"]["value"]
        if float(v) % 1 == 0 and v >= 3:
            ln = max(f["geometry"]["coordinates"], key=len)
            k = len(ln) // 3
            a1.text(ln[k][0], ln[k][1], ROMAN[int(v)], fontsize=8.5, fontweight="bold", color=INK, ha="center", va="center", zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc=SURF, ec="none", alpha=0.85))
    if seq is not None and len(seq) > 1:
        after = seq[seq["time"] > seq["time"].min()]
        days = (after["time"] - seq["time"].min()).dt.total_seconds() / 86400
        sc = a1.scatter(after["lon"], after["lat"], s=4 * 2.2 ** (after["mag"] - 2), c=days, cmap=GREENS.reversed(), vmin=0, vmax=30,
                        edgecolor=INK, lw=0.3, alpha=0.85, zorder=7)
        cb = fig.colorbar(sc, ax=a1, fraction=0.03, pad=0.01, shrink=0.6)
        cb.set_label("aftershock: days after main shock", fontsize=8, color=INK2); cb.outline.set_visible(False)
    a1.scatter(elon, elat, s=420, marker="*", color=RED, edgecolor=INK, lw=1, zorder=9)
    b = case.box
    a1.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec=INK, lw=1, ls=(0, (5, 3)), zorder=8))
    a1.scatter(case.lon, case.lat, s=60, marker="s", color=YELLOW, edgecolor=INK, zorder=9)
    a1.text(case.lon, case.lat, "  landslide study area", fontsize=8, fontweight="bold", va="center", zorder=9)
    _scalebar(a1, ext)
    a1.set_title("Shaking intensity (MMI) and aftershocks", loc="left")
    a2 = fig.add_axes([0.66, 0.50, 0.32, 0.36])
    levels = sorted({f["properties"]["value"] for f in mmi["features"] if float(f["properties"]["value"]) % 1 == 0})
    areas = []
    for v in levels:
        f = max((f for f in mmi["features"] if f["properties"]["value"] == v), key=lambda f: max(len(l) for l in f["geometry"]["coordinates"]))
        ln = np.array(max(f["geometry"]["coordinates"], key=len))
        lat0 = np.radians(ln[:, 1].mean())
        x, y = ln[:, 0] * 111.32 * np.cos(lat0), ln[:, 1] * 110.57
        areas.append(0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) if np.allclose(ln[0], ln[-1]) else np.nan)
    a2.barh([ROMAN[int(v)] for v in levels], areas, color=[MMI_COLORS[int(v)] for v in levels], edgecolor=INK2, lw=0.4)
    a2.set_xscale("log"); a2.grid(axis="x"); a2.grid(axis="y", visible=False)
    a2.set_title("Area inside each intensity contour (km², closed rings)", loc="left", fontsize=9.5)
    a3 = fig.add_axes([0.66, 0.08, 0.32, 0.30]); a3.axis("off")
    rows = [("Magnitude", f"M{p['mag']}"), ("Depth", f"{edep:.0f} km"), ("Time (UTC)", datetime.utcfromtimestamp(p["time"] / 1000).strftime("%d %b %Y %H:%M")),
            ("USGS id", ev["id"]), ("Max intensity", f"MMI {max(levels):.0f} ({ROMAN[int(max(levels))]})"),
            ("Aftershocks M2.5+ (30 d)", f"{0 if seq is None else len(seq) - 1}"), ("Felt reports (DYFI)", str(p.get('felt') or '—')),
            ("Tsunami flag", "yes" if p.get("tsunami") else "no"), ("PAGER alert", (p.get("alert") or "—").upper())]
    for i, (k, v) in enumerate(rows):
        a3.text(0, 1 - i * 0.11, k, fontsize=9, color=INK2, va="top", transform=a3.transAxes)
        a3.text(0.55, 1 - i * 0.11, v, fontsize=9, color=INK, fontweight="bold", va="top", transform=a3.transAxes)
    headline(fig, f"M{p['mag']} {p.get('place', '')}", "USGS ShakeMap contours: the ground shaking that triggers landslides on forested slopes")
    source(fig, "USGS ComCat and ShakeMap (Worden et al. 2020)")
    return fig


def quake_sequence(case: Case):
    """Aftershock decay (Omori) and the magnitude–frequency law (Gutenberg–Richter, Aki b-value)."""
    seq = case.csv("usgs_aftershocks", parse="time")
    if seq is None or len(seq) < 8:
        return None
    seq = seq.sort_values("time")
    t0 = seq["time"].iloc[0]
    tday = (seq["time"] - t0).dt.total_seconds() / 86400
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.4), gridspec_kw={"width_ratios": [1.5, 1, 1]})
    fig.subplots_adjust(left=0.06, right=0.985, top=0.76, bottom=0.15, wspace=0.28)
    a = ax[0]
    a.vlines(tday, 2.5, seq["mag"], color=MUTED, lw=0.8)
    a.scatter(tday, seq["mag"], s=12 * 1.8 ** (seq["mag"] - 2.5), color=YELLOW, edgecolor=INK, lw=0.4, zorder=3)
    a.set_xlabel("days after main shock"); a.set_ylabel("magnitude"); a.set_title("Sequence, 30 days")
    a.set_ylim(2.4, seq["mag"].max() + 0.4)
    a = ax[1]
    after = tday[tday > 0.01]
    bins = np.logspace(np.log10(max(after.min(), 0.01)), np.log10(30), 12)
    cnt, edges = np.histogram(after, bins)
    rate = cnt / np.diff(edges)
    mid = np.sqrt(edges[1:] * edges[:-1])
    ok = cnt > 0
    a.loglog(mid[ok], rate[ok], "o", color=YELLOW, mec=INK, mew=0.5, ms=6)
    if ok.sum() >= 3:
        pfit = np.polyfit(np.log10(mid[ok]), np.log10(rate[ok]), 1)
        xx = np.logspace(np.log10(mid[ok].min()), np.log10(mid[ok].max()), 30)
        a.loglog(xx, 10 ** np.polyval(pfit, np.log10(xx)), color=INK2, lw=1.2, ls=(0, (3, 2)))
        a.text(0.05, 0.08, f"Omori p ≈ {-pfit[0]:.2f}", transform=a.transAxes, fontsize=9, fontweight="bold")
    a.set_xlabel("days after main shock"); a.set_ylabel("aftershocks per day"); a.set_title("Decay (modified Omori)")
    a.grid(True, which="both", axis="both", color=GRID, lw=0.5)
    a = ax[2]
    m = np.sort(seq["mag"].values)
    mags = np.arange(2.5, m.max() + 0.1, 0.1)
    n = [(m >= x - 1e-9).sum() for x in mags]
    a.semilogy(mags, n, drawstyle="steps-post", color=INK, lw=1.4)
    mc = 4.0 if (m >= 4.0).sum() >= 10 else 2.5
    sel = m[m >= mc]
    b = np.log10(np.e) / (sel.mean() - (mc - 0.05)) if len(sel) > 3 else np.nan
    if not np.isnan(b):
        aval = np.log10(len(sel)) + b * mc
        a.semilogy(mags[mags >= mc], 10 ** (aval - b * mags[mags >= mc]), color=RED, lw=1.2, ls=(0, (3, 2)))
        a.text(0.42, 0.85, f"b = {b:.2f} (Mc {mc})\nn = {len(sel)}", transform=a.transAxes, fontsize=9, fontweight="bold")
    a.set_xlabel("magnitude M"); a.set_ylabel("events ≥ M"); a.set_title("Gutenberg–Richter")
    a.grid(True, which="both", axis="both", color=GRID, lw=0.5)
    headline(fig, "Aftershock sequence", f"{len(seq)} events M2.5+ within 150 km in 30 days; each aftershock can trigger new slope failures")
    source(fig, "USGS ComCat; b-value by maximum likelihood (Aki 1965); global catalogue completeness above ~M4 in this region")
    return fig


def cyclone(case: Case):
    """Seroja's track, intensity and distance from the study area, against ERA5 at the site."""
    gj = case.json("storm_track")
    pts = [f for f in gj["features"] if "Seroja" in f["properties"]["title"]]
    t = pd.to_datetime([f["properties"]["date"] for f in pts]).tz_localize(None)
    lon = np.array([f["geometry"]["coordinates"][0] for f in pts]); lat = np.array([f["geometry"]["coordinates"][1] for f in pts])
    kt = np.array([f["properties"]["magnitude"] or np.nan for f in pts], float)
    order = np.argsort(t); t, lon, lat, kt = t[order], lon[order], lat[order], kt[order]
    dist = np.array([km(case.lon, case.lat, a, b) for a, b in zip(lon, lat)])
    fig = plt.figure(figsize=(13, 7.4))
    a1 = fig.add_axes([0.04, 0.08, 0.50, 0.78])
    ext = [min(lon.min(), case.lon) - 1.5, min(lat.min(), case.lat) - 1.5, max(lon.max(), case.lon) + 1.5, max(lat.max(), case.lat) + 1.5]
    _land(a1, land()); _geo_axes(a1, ext)
    segs = np.stack([np.c_[lon[:-1], lat[:-1]], np.c_[lon[1:], lat[1:]]], axis=1)
    norm = Normalize(30, max(80, np.nanmax(kt)))
    lc = LineCollection(segs, cmap=HEAT, norm=norm, lw=4, zorder=5, capstyle="round")
    lc.set_array(kt[:-1]); a1.add_collection(lc)
    sc = a1.scatter(lon, lat, c=kt, cmap=HEAT, norm=norm, s=36, edgecolor=INK, lw=0.5, zorder=6)
    for i in range(0, len(t), 4):
        a1.text(lon[i] + 0.15, lat[i] + 0.12, f"{t[i]:%d %b %H}h", fontsize=7, color=INK2, zorder=6)
    a1.scatter(case.lon, case.lat, s=260, marker="*", color=GREEN, edgecolor=INK, zorder=8)
    a1.text(case.lon - 0.4, case.lat + 0.45, "Lembata (study area)", fontsize=8.5, fontweight="bold", ha="right", zorder=8)
    i = int(np.argmin(dist))
    a1.plot([case.lon, lon[i]], [case.lat, lat[i]], color=INK, lw=0.8, ls=(0, (2, 2)), zorder=7)
    a1.text(lon[i] - 0.3, lat[i] + 0.9, f"first named position\n{t[i]:%d %b %H:%M} UTC, {dist[i]:.0f} km", fontsize=7.5, ha="right", zorder=7,
            bbox=dict(boxstyle="round,pad=0.25", fc=SURF, ec=GRID, lw=0.5))
    cb = fig.colorbar(sc, ax=a1, fraction=0.03, pad=0.01, shrink=0.6); cb.set_label("max sustained wind (kt)", fontsize=8); cb.outline.set_visible(False)
    _scalebar(a1, ext)
    a1.set_title("Track of Tropical Cyclone Seroja", loc="left")
    a2 = fig.add_axes([0.62, 0.62, 0.36, 0.24]); a3 = fig.add_axes([0.62, 0.35, 0.36, 0.18], sharex=a2); a4 = fig.add_axes([0.62, 0.08, 0.36, 0.18], sharex=a2)
    a2.plot(t, kt * 1.852, color=RED, lw=1.8, marker="o", ms=3); a2.set_ylabel("km/h"); a2.set_title("Storm intensity (track, 1-min sustained)", fontsize=9.5)
    a3.plot(t, dist, color=INK, lw=1.6); a3.set_ylabel("km"); a3.set_title("Distance from Lembata", fontsize=9.5)
    h = case.hourly.set_index("time").loc[t.min() - pd.Timedelta(hours=12): t.max()]
    a4.plot(h.index, h["wind_gusts_10m"], color=VIOLET, lw=1.2, label="gust"); a4.plot(h.index, h["wind_speed_10m"], color=VIOLET, lw=0.8, alpha=0.6, label="wind")
    a4.set_ylabel("km/h"); a4.set_title("ERA5 wind at Lembata (smooths the storm core)", fontsize=9.5); a4.legend(ncol=2, fontsize=7.5)
    for a in (a2, a3, a4):
        a.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
        a.axvline(t[i], color=GREEN, lw=1, ls=(0, (3, 2)))
    plt.setp(a2.get_xticklabels(), visible=False); plt.setp(a3.get_xticklabels(), visible=False)
    rain = case.hourly.set_index("time").loc["2021-04-03":"2021-04-05", "precipitation"].sum()
    headline(fig, "Cyclone Seroja, April 2021", f"Peak {np.nanmax(kt):.0f} kt ({np.nanmax(kt) * 1.852:.0f} km/h) · ERA5 rain at Lembata 3–5 Apr: {rain:.0f} mm · the track starts when the storm was named; "
             "the tropical low that struck Lembata on 3–4 Apr came before it")
    source(fig, "NASA EONET v3 (JTWC/GDACS track positions); ERA5 via Open-Meteo")
    return fig


def volcano_catalogue(case: Case, name: str):
    """Every recorded Indonesian eruption 2017-2025 (NOAA NCEI), this volcano highlighted, with the human toll."""
    v = _ds().table("ncei_volcanoes")
    v["date"] = pd.to_datetime(dict(year=v["year"], month=v["month"].fillna(1), day=v["day"].fillna(1)), errors="coerce")
    v["vei"] = pd.to_numeric(v["vei"], errors="coerce")
    names = list(dict.fromkeys(v.sort_values("latitude")["name"]))
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [2.2, 1]})
    fig.subplots_adjust(left=0.16, right=0.985, top=0.78, bottom=0.12, wspace=0.25)
    a = ax[0]
    for _, r in v.iterrows():
        mine = name.lower() in str(r["name"]).lower()
        s = 40 + 70 * (r["vei"] if not np.isnan(r["vei"]) else 0.5)
        a.scatter(r["date"], names.index(r["name"]), s=s, color=RED if mine else MUTED, alpha=0.9 if mine else 0.45, edgecolor=INK if mine else SURF, lw=0.8, zorder=3)
        if not np.isnan(r["vei"]):
            a.text(r["date"], names.index(r["name"]) + 0.32, f"VEI {r['vei']:.0f}", fontsize=7, ha="center", color=INK if mine else MUTED)
    a.set_yticks(range(len(names)), names); a.set_ylim(-0.7, len(names) - 0.3)
    a.grid(axis="x"); a.grid(axis="y", visible=False)
    a.set_title("Significant eruptions in Indonesia (bubble size = VEI)")
    _date_axis(a, "%Y")
    a = ax[1]
    mine = v[v["name"].str.contains(name, case=False, na=False)]
    cols = [("deathsTotal", "deaths"), ("injuriesTotal", "injuries"), ("housesDestroyedTotal", "houses destroyed")]
    vals = [pd.to_numeric(mine[c], errors="coerce").sum() if c in mine else 0 for c, _ in cols]
    a.barh([l for _, l in cols], vals, color=RED, height=0.55)
    for i, x in enumerate(vals):
        a.text(x, i, f" {x:,.0f}", va="center", fontsize=9, fontweight="bold")
    a.set_xscale("symlog"); a.grid(axis="x"); a.grid(axis="y", visible=False)
    a.set_title(f"{name}: recorded impact 2017–2025")
    headline(fig, f"{name} in the national eruption record", f"{len(mine)} significant {name} eruption record(s) of {len(v)} in Indonesia, 2017–2025")
    source(fig, "NOAA NCEI Global Significant Volcanic Eruptions Database (doi:10.7289/V5JW8BSH)")
    return fig


def tsunami_catalogue(highlight: str = "KRAKATAU", what: str = "the 22 Dec 2018 Anak Krakatau flank-collapse tsunami that struck the study coast"):
    t = _ds().table("ncei_tsunamis")
    t["date"] = pd.to_datetime(dict(year=t["year"], month=t["month"], day=t["day"]), errors="coerce")
    t = t.sort_values("date")
    cause = {1: "earthquake", 3: "earthquake + landslide", 4: "volcano + earthquake", 6: "volcano", 7: "volcano + landslide"}
    fig, ax = plt.subplots(figsize=(13, 4.4))
    fig.subplots_adjust(left=0.06, right=0.985, top=0.78, bottom=0.25)
    h = pd.to_numeric(t["maxWaterHeight"], errors="coerce").fillna(0)
    mine = t["locationName"].str.contains(highlight, case=False, na=False)
    ax.bar(range(len(t)), h, color=[RED if m else BLUE for m in mine], width=0.65)
    for i, (hh, d, n) in enumerate(zip(h, t["deathsTotal"], t["locationName"])):
        if hh > 0:
            ax.text(i, hh, f"{hh:.1f} m" + (f"\n{int(d):,} death{'s' if d > 1 else ''}" if pd.notna(d) and d > 0 else ""), ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(range(len(t)), [f"{d:%Y-%m}\n{str(n).split(':')[0][:14].title()}" for d, n in zip(t["date"], t["locationName"])], rotation=0, fontsize=7)
    ax.set_ylabel("max water height (m)")
    ax.set_ylim(0, h.max() * 1.3)
    headline(fig, "Indonesian tsunamis 2017–2025", f"Red: {what} · causes in the record: " + ", ".join(sorted({cause.get(int(c), str(c)) for c in t['causeCode'].dropna()})))
    source(fig, "NOAA NCEI Global Historical Tsunami Database (doi:10.7289/V5PN93H7)")
    return fig


def fire_weather(case: Case):
    """The drought that made the fire possible: cumulative rain since the dry season began, dry spells, and air dryness."""
    df = case.daily.set_index("time")
    ev = case.event
    start = pd.Timestamp(year=ev.year, month=5, day=1)
    seg = df.loc[start: ev + pd.Timedelta(days=60), "precipitation_sum"]
    norm = _normal_daily(case, seg.index)
    fig = plt.figure(figsize=(13, 8.4))
    a1 = fig.add_axes([0.06, 0.53, 0.56, 0.32])
    a1.plot(seg.index, seg.cumsum(), color=INK, lw=2, label=f"{ev.year}, observed")
    a1.plot(seg.index, norm.cumsum(), color=MUTED, lw=1.4, ls=(0, (3, 2)), label="1991–2020 normal")
    a1.fill_between(seg.index, seg.cumsum(), norm.cumsum(), color=ORANGE, alpha=0.3, lw=0, label="deficit")
    deficit = norm.loc[:ev].sum() - seg.loc[:ev].sum()
    a1.annotate(f"−{deficit:.0f} mm by the event\n({100 * seg.loc[:ev].sum() / norm.loc[:ev].sum():.0f}% of normal)",
                (ev, seg.loc[:ev].sum()), xytext=(-150, 30), textcoords="offset points", fontsize=8.5, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    a1.set_ylabel("mm since 1 May"); a1.set_title("Cumulative rain since the start of the dry season"); a1.legend(loc="upper left")
    _event_line(a1, ev)
    a2 = fig.add_axes([0.06, 0.10, 0.56, 0.30], sharex=a1)
    dry = (seg < 1).astype(int)
    run = dry.groupby((dry != dry.shift()).cumsum()).cumsum() * dry
    a2.fill_between(run.index, run, step="post", color=ORANGE, alpha=0.8, lw=0)
    a2.set_ylabel("days"); a2.set_title(f"Consecutive dry days (< 1 mm) · longest spell {int(run.max())} days")
    _event_line(a2, ev, label=False)
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    plt.setp(a1.get_xticklabels(), visible=False)
    a3 = fig.add_axes([0.70, 0.60, 0.28, 0.25])
    h = case.hourly.set_index("time")
    es = 0.6108 * np.exp(17.27 * h["temperature_2m"] / (h["temperature_2m"] + 237.3))
    vpd = (es * (1 - h["relative_humidity_2m"] / 100)).resample("D").max()
    a3.bar(vpd.index, vpd, width=0.8, color=[RED if v >= 2 else YELLOW if v >= 1.2 else BLUE for v in vpd])
    a3.axhline(2, color=RED, lw=0.8, ls=(0, (3, 2))); a3.text(1.0, 2.05, "very dry air ≥ 2 kPa ", fontsize=7.5, color=RED, va="bottom", ha="right", transform=a3.get_yaxis_transform(),
             bbox=dict(boxstyle="round,pad=0.15", fc=SURF, ec="none"))
    a3.set_ylabel("kPa"); a3.set_title("Daily peak vapour-pressure deficit", fontsize=10)
    _event_line(a3, ev, label=False); a3.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    a3.xaxis.set_major_locator(mdates.DayLocator(interval=7))
    a4 = fig.add_axes([0.745, 0.16, 0.20, 0.27], projection="polar")
    sel = h.loc[ev - pd.Timedelta(days=5): ev + pd.Timedelta(days=5)]
    windrose(a4, (sel["wind_direction_10m"] + 180) % 360, sel["wind_speed_10m"])
    a4.set_title("Where the smoke went\n(direction the wind blows TOWARD, ±5 days)", fontsize=9, pad=12)
    headline(fig, "Fire weather", "Peat burns after a long dry season: the deficit, the dry spells and the dry air together set the stage")
    source(fig, "ERA5 via Open-Meteo; VPD from 2 m temperature and humidity (Tetens)")
    return fig


# ------------------------------------------------------------------ 4. Earth Engine products (when fetched)

EE_FILES = {"gedi_footprints": "GEDI L4A biomass footprints", "gedi_features": "Footprints + satellite features",
            "change_summary": "Change detection summary", "change_polygons": "Changed patches",
            "dynamic_world": "Dynamic World before/after", "crowns": "Tree crowns + allometry", "crown_plots": "Crown plots",
            "hansen_loss": "Hansen forest loss per year", "firms_daily": "FIRMS fire pixels per day", "s5p_daily": "Sentinel-5P CO / SO₂ per day"}


def ee_status(case: Case) -> pd.DataFrame:
    rows = [{"dataset": label, "table": f, "status": "✓ fetched" if case.has(f) else "pending · run make data"}
            for f, label in EE_FILES.items()]
    return pd.DataFrame(rows).set_index("dataset")


def ee_has(case: Case, f: str) -> bool:
    return case.has(f)


def gedi(case: Case):
    g = case.csv("gedi_footprints")
    g["month"] = pd.to_datetime(g["month"])
    fig = plt.figure(figsize=(13, 6.2))
    a1 = fig.add_axes([0.04, 0.08, 0.40, 0.76])
    b = case.box
    _land(a1, land()); _geo_axes(a1, [b[0], b[1], b[2], b[3]])
    s = g.sample(min(len(g), 40000), random_state=1)
    sc = a1.scatter(s["lon"], s["lat"], c=s["agbd"], s=2, cmap=GREENS, vmin=0, vmax=np.nanpercentile(g["agbd"], 97), lw=0, zorder=3)
    a1.scatter(case.lon, case.lat, marker="*", s=180, color=GROUP_COLOR.get(case.group, RED), edgecolor=INK, zorder=5)
    cb = fig.colorbar(sc, ax=a1, fraction=0.035, pad=0.01, shrink=0.7); cb.set_label("AGBD (Mg/ha)", fontsize=8); cb.outline.set_visible(False)
    a1.set_title(f"{len(g):,} GEDI footprints", loc="left")
    a2 = fig.add_axes([0.52, 0.53, 0.46, 0.31])
    for per, col in (("before", BLUE), ("after", ORANGE)):
        x = g.loc[g["period"] == per, "agbd"]
        if len(x):
            a2.hist(x.clip(upper=500), bins=60, color=col, alpha=0.55, label=f"{per} the event (n={len(x):,}, median {x.median():.0f})", density=True)
    if g["period"].isna().all() or (g["period"].fillna("") == "").all():
        a2.hist(g["agbd"].clip(upper=500), bins=60, color=GREEN, alpha=0.7, density=True, label=f"all (median {g['agbd'].median():.0f})")
    a2.set_xlabel("above-ground biomass density (Mg/ha)"); a2.set_title("Biomass distribution"); a2.legend()
    a3 = fig.add_axes([0.52, 0.10, 0.46, 0.30])
    m = g.groupby("month").agg(n=("agbd", "size"), med=("agbd", "median"))
    a3.bar(m.index, m["n"], width=25, color=GREEN, alpha=0.8)
    a3.set_ylabel("footprints"); a3.set_title("Footprints per month (gaps = cloud, orbit, or the 2023–24 storage period)")
    _event_line(a3, case.event)
    a3.xaxis.set_major_locator(mdates.YearLocator()); _date_axis(a3, "%Y")
    headline(fig, "GEDI lidar biomass in the study box", "Each dot is one 25 m footprint with quality flag 1 and degrade flag 0")
    source(fig, "GEDI L4A v2.1 (Dubayah et al. 2022) via Earth Engine")
    return fig


def gedi_features(case: Case):
    f = case.csv("gedi_features")
    cols = [c for c in ("chm", "ndvi", "nbr", "ndmi", "VH", "VV", "elev", "dw_trees") if c in f]
    if not cols:
        return None
    fig, ax = plt.subplots(2, 4, figsize=(13, 6.2), sharey=True)
    fig.subplots_adjust(left=0.06, right=0.985, top=0.83, bottom=0.08, wspace=0.08, hspace=0.42)
    for a, c in zip(ax.ravel(), cols):
        x, y = f[c], f["agbd"].clip(upper=600)
        ok = x.notna() & y.notna()
        a.hexbin(x[ok], y[ok], gridsize=32, cmap=GREENS, mincnt=1, lw=0)
        r = np.corrcoef(x[ok], y[ok])[0, 1] if ok.sum() > 3 else np.nan
        a.set_title(f"{c}   r = {r:+.2f}", fontsize=10); a.grid(False)
    for a in ax.ravel()[len(cols):]:
        a.axis("off")
    for a in ax[:, 0]:
        a.set_ylabel("AGBD (Mg/ha)")
    headline(fig, "What the satellites see at each GEDI footprint", f"{len(f):,} footprints; features from the footprint's own year: canopy height, optical indices, radar, terrain, land cover")
    source(fig, "Sentinel-2 (Cloud Score+), Sentinel-1, Copernicus DEM, Meta/WRI canopy height, Dynamic World via Earth Engine")
    return fig


def change(case: Case):
    s = case.json("change_summary")
    cl = [c for c in s["classes"] if c.get("area_ha")]
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4))
    fig.subplots_adjust(left=0.12, right=0.985, top=0.76, bottom=0.14, wspace=0.35)
    lab = [c["label"] for c in cl]; col = [c.get("color", MUTED) for c in cl]
    ax[0].barh(lab, [c["area_ha"] for c in cl], color=col); ax[0].set_title("Area (ha)"); ax[0].grid(axis="x"); ax[0].grid(axis="y", visible=False)
    ax[1].barh(lab, [c.get("co2e_t", 0) / 1000 for c in cl], color=col); ax[1].set_title("CO₂e stock in it (kt)"); ax[1].grid(axis="x"); ax[1].grid(axis="y", visible=False)
    for a, key, div in ((ax[0], "area_ha", 1), (ax[1], "co2e_t", 1000)):
        for i, c in enumerate(cl):
            v = c.get(key, 0) / div
            a.text(v, i, f" {v:,.0f}" if v >= 10 else f" {v:,.1f}", va="center", fontsize=8.5)
    headline(fig, "What changed between the before and after windows", s.get("headline", ""))
    source(fig, "NusaCarbon change detection: Sentinel-2 dNBR / dNDVI / MNDWI, Sentinel-1 VV, Dynamic World, RADD; carbon from GEDI L4B")
    return fig


def dynamic_world(case: Case):
    d = case.csv("dynamic_world")
    p = d.pivot_table(index="class", columns="window", values="ha", aggfunc="sum").fillna(0)
    p = p.reindex(p.max(axis=1).sort_values().index)
    fig, ax = plt.subplots(figsize=(13, 4.6))
    fig.subplots_adjust(left=0.16, right=0.985, top=0.78, bottom=0.12)
    y = np.arange(len(p))
    for i, (b, a) in enumerate(zip(p.get("before", 0), p.get("after", 0))):
        ax.plot([b, a], [i, i], color=RED if a < b else GREEN, lw=2.2, alpha=0.8)
    ax.scatter(p.get("before", 0), y, s=60, color=BLUE, zorder=3, label="before")
    ax.scatter(p.get("after", 0), y, s=60, color=ORANGE, zorder=3, label="after")
    ax.set_yticks(y, [c.replace("_", " ") for c in p.index]); ax.grid(axis="x"); ax.grid(axis="y", visible=False)
    ax.set_xlabel("hectares in the 20 × 20 km event core"); ax.legend(loc="lower right")
    tr = p.loc["trees"] if "trees" in p.index else None
    sub = f"Trees: {tr.get('before', 0):,.0f} → {tr.get('after', 0):,.0f} ha" if tr is not None else ""
    headline(fig, "Land cover before and after (Dynamic World)", sub)
    source(fig, "Dynamic World V1 (Brown et al. 2022), most frequent label per window")
    return fig


def crowns(case: Case):
    c = case.csv("crowns")
    if c is None or c.empty:
        return None
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.8))
    fig.subplots_adjust(left=0.06, right=0.985, top=0.76, bottom=0.14, wspace=0.3)
    hb = ax[0].hexbin(c["crown_diameter_m"], c["height_m"], C=c["stem_diameter_cm"], reduce_C_function=np.median, gridsize=28, cmap=GREENS, lw=0)
    cb = fig.colorbar(hb, ax=ax[0], fraction=0.045, pad=0.02); cb.set_label("median stem Ø (cm)", fontsize=8); cb.outline.set_visible(False)
    ax[0].set_xlabel("crown diameter (m)"); ax[0].set_ylabel("height (m)"); ax[0].set_title("Crown × height → stem"); ax[0].grid(False)
    ax[1].hist(c["stem_diameter_cm"], bins=40, color=GREEN, alpha=0.85); ax[1].set_xlabel("stem diameter at 1.3 m (cm)"); ax[1].set_title("Stem diameters")
    m = c[["agb_chave_kg", "agb_formind_kg", "agb_jucker_kg"]].sum() / 1000
    ax[2].bar(["Chave 2014", "FORMIND", "Jucker 2017"], m, color=[GREEN, AQUA, BLUE], width=0.6)
    for i, v in enumerate(m):
        ax[2].text(i, v, f"{v:,.0f} t", ha="center", va="bottom", fontsize=9, fontweight="bold")
    ax[2].set_title("Biomass of all crowns, three methods")
    headline(fig, "Individual trees from the 1 m canopy height map",
             f"{len(c):,} crowns in {c['plot'].nunique()} plots of 1 ha · mean height {c['height_m'].mean():.1f} m · crown {c['crown_diameter_m'].mean():.1f} m · stem {c['stem_diameter_cm'].mean():.0f} cm")
    source(fig, "Meta/WRI canopy height (Tolan et al. 2024); Dalponte & Coomes 2016; Jucker et al. 2017; FORMIND; Chave et al. 2014")
    return fig


def hansen(case: Case):
    h = case.csv("hansen_loss").sort_values("year")
    fig, ax = plt.subplots(figsize=(13, 3.8))
    fig.subplots_adjust(left=0.07, right=0.985, top=0.76, bottom=0.12)
    ev_year = case.event.year if case.event is not None else None
    ax.bar(h["year"], h["loss_ha"], color=[RED if y == ev_year else VIOLET for y in h["year"]], width=0.7)
    ax.set_ylabel("hectares lost"); ax.set_xticks(h["year"][::2])
    headline(fig, "Tree-cover loss per year in the study box", f"Total 2001–{h['year'].max()}: {h['loss_ha'].sum():,.0f} ha (tree cover ≥ 30 % in 2000)" + (f" · red = event year {ev_year}" if ev_year else ""))
    source(fig, "Hansen et al. 2013, Global Forest Change")
    return fig


def fire_series(case: Case):
    f = case.csv("firms_daily", parse="date")
    s = case.csv("s5p_daily", parse="date")
    n = (f is not None) + (s is not None)
    if not n:
        return None
    fig, ax = plt.subplots(n, 1, figsize=(13, 2.9 * n + 1), sharex=True)
    ax = np.atleast_1d(ax)
    fig.subplots_adjust(left=0.07, right=0.985, top=0.8, bottom=0.1, hspace=0.35)
    i = 0
    if f is not None:
        ax[i].bar(f["date"], f["fire_pixels_box"], color=ORANGE, width=0.9, label="80 km box")
        ax[i].bar(f["date"], f["fire_pixels_core"], color=RED, width=0.9, label="20 km core")
        ax[i].set_ylabel("fire pixels / day"); ax[i].set_title("Active fires (FIRMS)"); ax[i].legend(ncol=2); i += 1
    if s is not None:
        col = [c for c in s.columns if c.endswith("mol_m2")][0]
        ax[i].plot(s["date"], s[col], color=INK, lw=1.4, marker="o", ms=2)
        ax[i].set_ylabel("mol/m²"); ax[i].set_title(f"Sentinel-5P {col.split('_')[0]} column, box mean")
    for a in ax:
        _event_line(a, case.event, label=a is ax[0])
    ax[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b %Y"))
    sub = f"{int(f['fire_pixels_box'].sum()):,} fire-pixel detections in the 80 km box over {len(f)} days" if f is not None else "Daily box mean of the satellite gas column"
    headline(fig, "Fire and smoke, day by day" if case.group == "fire" else "Volcanic gas, day by day", sub)
    source(fig, "NASA FIRMS; Copernicus Sentinel-5P TROPOMI via Earth Engine")
    return fig


# ------------------------------------------------------------------ 5. prediction: where the carbon goes

AGB_SHARE = 1 / 1.25          # roots = 0.25 x above-ground biomass (Huang et al. 2021), so 80 % of tree carbon is above ground
CF = 0.32                     # IPCC 2006 Vol. 4 Table 2.6: combustion factor, primary tropical forest
SOIL_K = {"fast": 0.1, "slow": 0.001}    # soil turnover per year (assumed ~10 yr and ~1,000 yr; FORMIND docs give no values)
FIRE_PATH = "IPCC 2006 Vol. 4 Table 2.6: 32 % of above-ground biomass burns (primary tropical forest)"
PATHWAYS = {
    "B01": ("Pyroclastic flow burns and buries the valley forest", CF, "assumed to burn like a forest fire (IPCC factor 0.32)"),
    "B02": ("Tsunami uproots the coastal forest; the wood is left to rot", 0.0, "no burning"),
    "B03": ("Peat-swamp forest burns", CF, FIRE_PATH + "; the peat itself is extra and not modelled"),
    "B04": ("Peat-swamp forest burns", CF, FIRE_PATH + "; the peat itself is extra and not modelled"),
    "B05": ("Forest cleared for oil palm; the slash is burned", CF, "assumed clearing fire (IPCC factor 0.32); logs taken away not modelled"),
    "B06": ("Forest cleared for oil palm; the slash is burned", CF, "assumed clearing fire (IPCC factor 0.32); logs taken away not modelled"),
    "B07": ("Mangrove cut for fish ponds; the wood is left to rot", 0.0, "no burning; mangrove soil carbon dug up by the ponds not modelled"),
    "B08": ("Forest stripped for a nickel mine; the wood is buried", 0.0, "no burning; burial slows decay (not modelled)"),
    "B09": ("Forest cleared for estates; the slash is burned", CF, "assumed clearing fire (IPCC factor 0.32)"),
    "B10": ("Landslides strip and bury the slope forest", 0.0, "no burning; deeply buried wood decays more slowly (not modelled)"),
    "B11": ("Landslides strip and bury the slope forest", 0.0, "no burning; deeply buried wood decays more slowly (not modelled)"),
    "B12": ("Cyclone snaps and uproots trees; the wood is left to rot", 0.0, "no burning"),
}
POOL_COLOR = {"burned": RED, "decayed": ORANGE, "dead": YELLOW, "soil": GREEN}
POOL_LABEL = {"burned": "in the air · burned at once", "decayed": "in the air · from decay", "dead": "still dead wood", "soil": "in the soil"}


def aet_proxy(case: Case) -> float:
    """Annual actual evapotranspiration proxy: min(reference ET0, rain) per year, averaged (mm/yr)."""
    d = case.daily.set_index("time")
    y = d[["et0_fao_evapotranspiration", "precipitation_sum"]].resample("YS").sum()
    cnt = d["precipitation_sum"].resample("YS").count()
    y = y[cnt >= 300]
    if y.empty:
        f = 365 / len(d)
        return float(min(d["et0_fao_evapotranspiration"].sum(), d["precipitation_sum"].sum()) * f)
    return float(np.minimum(y["et0_fao_evapotranspiration"], y["precipitation_sum"]).mean())


def deadwood_k(aet: float) -> float:
    """FORMIND dead-wood decomposition rate per year (after Sato et al. 2007)."""
    return min(1.0, 10 ** (-1.4553 + 0.0014175 * aet) / 12)


def fate_pools(burn: float, aet: float, years: int = 50, steps: int = 12) -> pd.DataFrame:
    """FORMIND 4-pool carbon cycle for 1 unit of killed tree carbon: share in each pool, month by month.

    burn   share burned at once (to the air on day 0)
    the rest is dead wood; each month k/12 of it decays: 70 % to the air, 30 % to the soil (98.5 % fast pool, 1.5 % slow);
    the soil pools release to the air at SOIL_K.
    """
    k, dt = deadwood_k(aet), 1 / steps
    dead, fast, slow, burned, decayed = 1.0 - burn, 0.0, 0.0, burn, 0.0
    out = [(0.0, burned, decayed, dead, 0.0)]
    for i in range(1, years * steps + 1):
        dec = k * dead * dt
        dead -= dec
        decayed += 0.7 * dec
        fast += 0.985 * 0.3 * dec
        slow += 0.015 * 0.3 * dec
        rf, rs = SOIL_K["fast"] * fast * dt, SOIL_K["slow"] * slow * dt
        fast -= rf; slow -= rs; decayed += rf + rs
        out.append((i * dt, burned, decayed, dead, fast + slow))
    return pd.DataFrame(out, columns=["year", "burned", "decayed", "dead", "soil"]).set_index("year")


def _in_air(burn, aet, year):
    f = fate_pools(burn, aet, years=max(1, math.ceil(year)))
    r = f.iloc[(np.abs(f.index - year)).argmin()]
    return r["burned"] + r["decayed"]


def air_range(case: Case, year: float) -> tuple[float, float, float]:
    """Share in the air after `year` years: central value and range (AET ±20 %, combustion factor 0.20–0.45 when burning)."""
    _, cf, _ = PATHWAYS.get(case.id, ("", 0.0, ""))
    aet = aet_proxy(case)
    cfs = (cf,) if cf == 0 else (0.20, cf, 0.45)
    vals = [_in_air(c * AGB_SHARE, a, year) for c in cfs for a in (aet * 0.8, aet, aet * 1.2)]
    return _in_air(cf * AGB_SHARE, aet, year), min(vals), max(vals)


def killed_carbon_t(case: Case):
    """Tonnes of tree carbon (incl. roots) lost in the event years: Hansen forest loss x ESA CCI biomass (ml_cells), or the
    Earth Engine change map when that is all there is."""
    cells = case.csv("ml_cells")
    if cells is not None:
        return float(cells["carbon_lost_t"].fillna(0).sum())
    s = case.json("change_summary") if case.has("change_summary") else None
    co2 = (s or {}).get("affected", {}).get("co2e_t")
    return co2 / (44 / 12) if co2 else None


def drift_tracks(case: Case, hours: int = 48, every: int = 3, span=(-12, 36)):
    """Forward trajectories of air leaving the site, from the hourly ERA5 100 m wind at the site (uniform-wind assumption).

    One track starts at the event time; the others start every `every` hours over `span` (hours around the event) and show the spread.
    Returns a list of (start_offset_h, lon array, lat array, hours array).
    """
    if case.hourly is None or case.event is None:
        return []
    h = case.hourly.set_index("time")
    spd, dirn = h["wind_speed_100m"].astype(float), h["wind_direction_100m"].astype(float)
    tracks = []
    for off in range(span[0], span[1] + 1, every):
        t0 = case.event + pd.Timedelta(hours=off)
        lon, lat, xs, ys, hs = case.lon, case.lat, [case.lon], [case.lat], [0]
        for i in range(hours):
            t = t0 + pd.Timedelta(hours=i)
            if t not in spd.index or np.isnan(spd[t]):
                break
            to = math.radians((dirn[t] + 180) % 360)
            lon += spd[t] * math.sin(to) / (111.32 * math.cos(math.radians(lat)))
            lat += spd[t] * math.cos(to) / 110.57
            xs.append(lon); ys.append(lat); hs.append(i + 1)
        if len(xs) > 1:
            tracks.append((off, np.array(xs), np.array(ys), np.array(hs)))
    return tracks


def monthly_drift(case: Case) -> pd.DataFrame:
    """Prevailing direction the air moves TOWARD in each calendar month (circular mean of the daily dominant wind) and its steadiness R."""
    d = case.daily.set_index("time")
    to = np.radians((d["wind_direction_10m_dominant"].astype(float) + 180) % 360)
    sp = d["wind_speed_10m_max"].astype(float)
    g = pd.DataFrame({"s": np.sin(to), "c": np.cos(to), "spd": sp}).groupby(d.index.month).mean()
    g["toward_deg"] = (np.degrees(np.arctan2(g["s"], g["c"])) + 360) % 360
    g["R"] = np.hypot(g["s"], g["c"])
    g.index.name = "month"
    return g[["toward_deg", "R", "spd"]]


def _drift_map(ax, case: Case, pulse: bool = True):
    """pulse=True (something burned): 48 h trajectories of the smoke. Otherwise the CO₂ leaks out over years: monthly prevailing drift."""
    polys = land()
    tracks = drift_tracks(case) if pulse else []
    col = GROUP_COLOR.get(case.group, RED)
    if tracks:
        xs = np.concatenate([t[1] for t in tracks] + [[case.lon]]); ys = np.concatenate([t[2] for t in tracks] + [[case.lat]])
        cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
        half = max(xs.max() - xs.min(), ys.max() - ys.min(), 2.0) / 2 * 1.18
        ext = [cx - half, cy - half, cx + half, cy + half]
    else:
        ext = [case.lon - 2.2, case.lat - 2.2, case.lon + 2.2, case.lat + 2.2]
    _land(ax, polys); _geo_axes(ax, ext)
    for r_km in (100, 200, 400, 800):
        if r_km / 111 < (ext[2] - ext[0]) * 0.7:
            th = np.linspace(0, 2 * np.pi, 200)
            ax.plot(case.lon + r_km / (111.32 * math.cos(math.radians(case.lat))) * np.sin(th), case.lat + r_km / 110.57 * np.cos(th),
                    color=MUTED, lw=0.6, ls=(0, (2, 3)), zorder=2)
            ax.text(case.lon, case.lat + r_km / 110.57, f"{r_km} km", fontsize=7, color=MUTED, ha="center", va="bottom", zorder=2, clip_on=True)
    if tracks:
        for off, x, y, _ in tracks:
            if off != 0:
                ax.plot(x, y, color=col, lw=1.0, alpha=0.28, zorder=3)
        main = next((t for t in tracks if t[0] == 0), tracks[len(tracks) // 2])
        _, x, y, hrs = main
        ax.plot(x, y, color=INK, lw=3.4, zorder=4, solid_capstyle="round")
        ax.plot(x, y, color=col, lw=2.2, zorder=5, solid_capstyle="round")
        last = (case.lon, case.lat)
        for mark in (6, 12, 24, 48):
            j = np.where(hrs == mark)[0]
            if len(j) and math.hypot(x[j][0] - last[0], y[j][0] - last[1]) > 0.06 * (ext[2] - ext[0]):
                last = (x[j][0], y[j][0])
                ax.scatter(x[j], y[j], s=46, color=SURF, edgecolor=INK, lw=1.2, zorder=6)
                ax.text(x[j][0], y[j][0], f"  {mark} h", fontsize=8.5, fontweight="bold", va="center", zorder=6,
                        path_effects=[_pe.withStroke(linewidth=3, foreground=SURF)])
        dist = km(case.lon, case.lat, x[-1], y[-1])
        ax.set_title(f"Where the smoke and CO₂ drift: {dist:,.0f} km in {hrs[-1]} h", loc="left")
        note = f"bold: air leaving at the event time ({case.event:%d %b %Y} 00 UTC) · faint: leaving every 3 h from −12 h to +36 h"
    else:
        md = monthly_drift(case)
        L = (ext[2] - ext[0]) * 0.36
        for m, r in md.iterrows():
            th = math.radians(r["toward_deg"])
            c2 = BLUE if m in (11, 12, 1, 2, 3, 4) else ORANGE
            dx, dy = L * r["R"] * math.sin(th) / math.cos(math.radians(case.lat)), L * r["R"] * math.cos(th)
            ax.annotate("", (case.lon + dx, case.lat + dy), (case.lon, case.lat), zorder=5,
                        arrowprops=dict(arrowstyle="-|>", color=c2, lw=1.8, mutation_scale=12, shrinkA=0, shrinkB=0))
            ax.text(case.lon + dx * 1.12, case.lat + dy * 1.12, date(2000, int(m), 1).strftime("%b"), fontsize=7.5, color=INK2, ha="center", va="center",
                    zorder=6, path_effects=[_pe.withStroke(linewidth=2.5, foreground=SURF)])
        ax.set_title("Where its CO₂ drifts as the wood decays, month by month", loc="left")
        ax.legend(handles=[mpl.lines.Line2D([], [], color=BLUE, lw=2, label="wet season (Nov–Apr)"),
                           mpl.lines.Line2D([], [], color=ORANGE, lw=2, label="dry season (May–Oct)")], loc="upper right", frameon=True,
                  facecolor=SURF, edgecolor=GRID)
        note = "arrow = prevailing direction the air moves TOWARD; length = how steady the wind is in that month (ERA5 daily dominant wind)"
    ax.scatter(case.lon, case.lat, s=240, marker="*", color=col, edgecolor=INK, lw=0.9, zorder=8)
    _scalebar(ax, ext)
    return note


def predict(case: Case, predicted_t: float | None = None, model: str | None = None):
    """Where this case's carbon goes: the drift of the CO₂ it releases, and the carbon pools over the next 50 years."""
    what, cf, why = PATHWAYS.get(case.id, ("Trees killed", 0.0, ""))
    burn = cf * AGB_SHARE
    aet = aet_proxy(case)
    k = deadwood_k(aet)
    f = fate_pools(burn, aet)
    fig = plt.figure(figsize=(13, 7.6))
    a1 = fig.add_axes([0.035, 0.09, 0.44, 0.74])
    note = _drift_map(a1, case, pulse=burn > 0)
    a1.text(0, -0.075, note, transform=a1.transAxes, fontsize=7.5, color=INK2, va="top")
    a2 = fig.add_axes([0.55, 0.47, 0.30, 0.36])
    order = ["burned", "decayed", "soil", "dead"]
    a2.stackplot(f.index, [f[c] for c in order], colors=[POOL_COLOR[c] for c in order], edgecolor=SURF, lw=0.6, alpha=0.92)
    a2.set_xlim(0, 50); a2.set_ylim(0, 1)
    a2.yaxis.set_major_formatter(mpl.ticker.PercentFormatter(1.0))
    a2.set_xlabel("years after the disaster"); a2.set_title("Where each tonne of killed tree carbon is", loc="left")
    end = f.iloc[-1]
    cum = 0
    for c in order:
        v = end[c]
        if v > 0.025:
            a2.text(51, cum + v / 2, f"{POOL_LABEL[c].replace(' · ', chr(10))}\n{100 * v:.0f}% at 50 yr", fontsize=7.5, color=INK, va="center",
                    ha="left", clip_on=False, linespacing=1.1)
        cum += v
    for yv in (1, 10, 30):
        a2.axvline(yv, color=INK, lw=0.6, ls=(0, (2, 2)), alpha=0.6)
        a2.text(yv + 0.6, 0.97, f"{yv} yr", fontsize=7.5, color=INK, ha="left", va="top", transform=a2.get_xaxis_transform(),
                path_effects=[_pe.withStroke(linewidth=2.2, foreground=SURF)])
    a3 = fig.add_axes([0.55, 0.06, 0.43, 0.30]); a3.axis("off")
    c_t = killed_carbon_t(case)
    lines = [("What happens", what), ("Burned at once", f"{100 * burn:.0f} % of the tree carbon" if burn else "none")]
    for yv in (1, 10, 30):
        mid, lo, hi = air_range(case, yv)
        lines.append((f"In the air after {yv} yr", f"{100 * mid:.0f} %  (range {100 * lo:.0f}–{100 * hi:.0f} %)"))
    a30 = _in_air(burn, aet, 30)
    lines += [("Dead-wood half-life", f"{math.log(2) / k:.1f} yr  (site AET ≈ {aet:,.0f} mm/yr)"),
              ("Carbon lost, observed", f"{c_t:,.0f} t C → {c_t * 44 / 12 * a30:,.0f} t CO₂ in the air by year 30" if c_t
               else "pending: run fetch_open.py")]
    if predicted_t is not None:
        lines.append(("Carbon lost, ML", f"{predicted_t:,.0f} t C ({model}) → {predicted_t * 44 / 12 * a30:,.0f} t CO₂ by year 30"))
    step = 0.135 if len(lines) <= 7 else 0.118
    for i, (kk, v) in enumerate(lines):
        a3.text(0, 1 - i * step, kk, fontsize=9, color=INK2, transform=a3.transAxes, va="top")
        a3.text(0.30, 1 - i * step, v, fontsize=9, color=INK, fontweight="bold", transform=a3.transAxes, va="top")
    headline(fig, f"{case.id} · Where the carbon goes", f"{case.name} · {what.lower()} · {why}")
    source(fig, "Drift: ERA5 hourly 100 m wind at the site via Open-Meteo · pools: FORMIND carbon cycle (Sato et al. 2007; Fischer et al. 2016), "
                "IPCC 2006 combustion factor, roots 0.25 × AGB (Huang et al. 2021)")
    return fig


def pathway_table(cases: list[Case]) -> pd.DataFrame:
    """The prediction inputs and results for every case in one table."""
    rows = []
    for c in cases:
        what, cf, why = PATHWAYS.get(c.id, ("", 0.0, ""))
        aet = aet_proxy(c)
        m10, lo10, hi10 = air_range(c, 10)
        rows.append({"case": c.id, "name": c.name, "what happens to the trees": what, "burned at once": f"{100 * cf * AGB_SHARE:.0f} %",
                     "AET (mm/yr)": round(aet), "decay k (1/yr)": round(deadwood_k(aet), 3), "half-life (yr)": round(math.log(2) / deadwood_k(aet), 1),
                     "in the air after 10 yr": f"{100 * m10:.0f} % ({100 * lo10:.0f}–{100 * hi10:.0f})", "basis": why})
    return pd.DataFrame(rows).set_index("case")


def predict_summary(cases: list[Case]):
    """All cases side by side: the share of killed carbon in each pool after 1, 10 and 30 years."""
    years = (1, 10, 30)
    order = ["burned", "decayed", "soil", "dead"]
    data = {}
    for c in cases:
        _, cf, _ = PATHWAYS.get(c.id, ("", 0.0, ""))
        f = fate_pools(cf * AGB_SHARE, aet_proxy(c))
        data[c.id] = {y: f.iloc[(np.abs(f.index - y)).argmin()] for y in years}
    ids = sorted(data, key=lambda i: -(data[i][10]["burned"] + data[i][10]["decayed"]))
    fig, ax = plt.subplots(1, 3, figsize=(13, 5.6), sharey=True)
    fig.subplots_adjust(left=0.2, right=0.985, top=0.76, bottom=0.08, wspace=0.08)
    def short(n):
        n = n.replace(" — ", ", ").replace("Peat fire burn scar", "Peat fire")
        return n if len(n) <= 30 else n[:29].rstrip(" ,") + "…"
    names = {c.id: f"{c.id} {short(c.name)}" for c in cases}
    for a, y in zip(ax, years):
        left = np.zeros(len(ids))
        for p in order:
            v = np.array([data[i][y][p] for i in ids])
            a.barh(range(len(ids)), v, left=left, color=POOL_COLOR[p], height=0.68, edgecolor=SURF, lw=1.2, label=POOL_LABEL[p])
            left += v
        air = [data[i][y]["burned"] + data[i][y]["decayed"] for i in ids]
        for j, v in enumerate(air):
            a.text(v, j, f" {100 * v:.0f}%", va="center", fontsize=7.5, color=INK, fontweight="bold",
                   path_effects=[_pe.withStroke(linewidth=2.2, foreground=SURF)])
        a.set_xlim(0, 1); a.xaxis.set_major_formatter(mpl.ticker.PercentFormatter(1.0))
        a.set_title(f"after {y} year{'s' if y > 1 else ''}"); a.grid(axis="x"); a.grid(axis="y", visible=False)
        a.invert_yaxis() if a is ax[0] else None
    ax[0].set_yticks(range(len(ids)), [names[i] for i in ids], fontsize=8.5)
    ax[0].legend(loc="upper left", bbox_to_anchor=(0, 1.2), ncol=4, fontsize=8.5)
    headline(fig, "Where the carbon goes, all 12 cases", "Share of each tonne of killed tree carbon in each pool; bold number = share already in the air as CO₂ · sorted by year 10", y=0.995)
    source(fig, "FORMIND carbon cycle with each site's ERA5 climate; IPCC 2006 combustion factor where the trees burn")
    return fig


# ------------------------------------------------------------------ notebook drivers: one call per case

def _show(fig_or_df):
    from IPython.display import display
    if fig_or_df is None:
        return
    display(fig_or_df)
    if isinstance(fig_or_df, mpl.figure.Figure):
        plt.close(fig_or_df)


def visualise(case: Case) -> None:
    """Every figure for one case, in order: numbers, map, timing, weather, the hazard, then satellite data when fetched."""
    from IPython.display import Markdown, display
    others = case.ds.cases
    dated = case.event is not None
    _show(key_numbers(case))
    if case.has("shakemap_mmi"):
        _show(map_where(case, others, extra=lambda ax: _mmi_lines(ax, case.json("shakemap_mmi"), lw=1.0)))
    else:
        _show(map_where(case, others))
    if dated:
        _show(timeline(case))
    _show(weather_overview(case))
    _show(rain_anomaly(case))
    _show(event_hours(case) if dated and case.hourly is not None else climate_heatmap(case))
    if case.group == "fire" and dated:
        _show(fire_weather(case))
    elif case.id == "B01":
        _show(volcano_catalogue(case, "Semeru"))
    elif case.id == "B02":
        _show(tsunami_catalogue()); _show(volcano_catalogue(case, "Krakatau"))
    elif case.has("usgs_event"):
        _show(quake_shakemap(case)); _show(quake_sequence(case))
        if case.id == "B10":
            _show(tsunami_catalogue("SULAWESI", "the 28 Sep 2018 Palu tsunami (earthquake + submarine landslides)"))
    elif case.has("storm_track"):
        _show(cyclone(case))
    shown = 0
    for name, fn in (("gedi_footprints", gedi), ("gedi_features", gedi_features), ("change_summary", change), ("dynamic_world", dynamic_world),
                     ("crowns", crowns), ("hansen_loss", hansen)):
        if case.has(name):
            _show(fn(case)); shown += 1
    if case.has("firms_daily") or case.has("s5p_daily"):
        _show(fire_series(case)); shown += 1
    if not shown:
        display(Markdown("*Satellite datasets (GEDI biomass, change detection, land cover, tree crowns, forest loss, fires) for this case "
                         "fill in here after running `make data`.*"))


# ------------------------------------------------------------------ 6. key numbers and cross-case comparison

def key_numbers(case: Case) -> pd.DataFrame:
    """The headline numbers of this case, each computed from the dataset named beside it."""
    rows = []
    d = case.daily.set_index("time")
    rows.append(("Weather record", f"{len(d):,} days, {d.index.min():%d %b %Y} – {d.index.max():%d %b %Y}", "weather_daily"))
    m = d["precipitation_sum"].resample("MS").sum()[d["precipitation_sum"].resample("MS").count() >= 25]
    n = case.normals.set_index("month")["rain_mean_mm"]
    pct = 100 * m / [n[x.month] for x in m.index]
    rows.append(("Driest month", f"{pct.idxmin():%B %Y}: {m[pct.idxmin()]:.0f} mm = {pct.min():.0f}% of normal", "climate_normals"))
    if case.event is not None and case.event in d.index:
        em = case.event.replace(day=1)
        if em in pct.index:
            rows.append(("Event month rain", f"{m[em]:.0f} mm = {pct[em]:.0f}% of the 1991–2020 normal", "weather_daily"))
        r90 = d.loc[case.event - pd.Timedelta(days=90): case.event, "precipitation_sum"].sum()
        n90 = _normal_daily(case, d.loc[case.event - pd.Timedelta(days=90): case.event].index).sum()
        rows.append(("Rain in the 90 days before", f"{r90:.0f} mm vs {n90:.0f} mm normal ({100 * r90 / n90:.0f}%)", "weather_daily"))
    if case.hourly is not None and case.event is not None:
        h = case.hourly.set_index("time")
        rows.append(("Max gust, event ±10 days", f"{h['wind_gusts_10m'].max():.0f} km/h on {h['wind_gusts_10m'].idxmax():%d %b %H:%M} UTC", "weather_hourly"))
        rows.append(("Rain day −1 to +2", f"{h.loc[case.event - pd.Timedelta(days=1): case.event + pd.Timedelta(days=2), 'precipitation'].sum():.0f} mm", "weather_hourly"))
    if case.has("usgs_event"):
        ev = case.json("usgs_event")["properties"]
        seq = case.csv("usgs_aftershocks")
        rows.append(("Earthquake", f"M{ev['mag']} · {ev.get('place')} · PAGER {(ev.get('alert') or '—').upper()}", "usgs_event"))
        rows.append(("Aftershocks M2.5+ in 30 days", f"{0 if seq is None else len(seq) - 1}", "usgs_aftershocks"))
    if case.ncei is not None:
        for _, r in case.ncei.iterrows():
            what = {"tsunamis": "Tsunami record", "volcanoes": "Eruption record", "earthquakes": "Earthquake record"}[r["table"]]
            deaths = r.get("deathsTotal") if pd.notna(r.get("deathsTotal")) else r.get("deaths")
            extra = f" · VEI {int(r['vei'])}" if "vei" in r and pd.notna(r.get("vei")) else (f" · M{r['eqMagnitude']}" if pd.notna(r.get("eqMagnitude", np.nan)) else "")
            wh = f" · max water {r['maxWaterHeight']} m" if pd.notna(r.get("maxWaterHeight", np.nan)) else ""
            rows.append((what, f"{r['date']} · {r.get('locationName', r.get('name', ''))}{extra}{wh} · deaths {int(deaths) if pd.notna(deaths) else '—'}", "ncei_records"))
    aet = aet_proxy(case)
    rows.append(("Dead-wood half-life (FORMIND)", f"{math.log(2) / deadwood_k(aet):.1f} yr at AET ≈ {aet:,.0f} mm/yr", "weather_daily"))
    for f, label in (("gedi_footprints", "GEDI footprints"), ("crowns", "Tree crowns segmented")):
        if case.has(f):
            rows.append((label, f"{len(case.csv(f)):,}", f))
    return pd.DataFrame(rows, columns=["Measure", "Value", "From dataset"]).set_index("Measure")


LABEL_POS = {"B01": (0.6, -1.0, "left"), "B02": (-0.7, 0.6, "right"), "B03": (0.7, 0.3, "left"), "B04": (0.7, -1.0, "left"),
             "B05": (0.7, 0.45, "left"), "B06": (-0.7, 0.7, "right"), "B07": (0.6, 0.6, "left"), "B08": (0.7, 0.3, "left"),
             "B09": (-0.7, 0.7, "right"), "B10": (0.7, 0.45, "left"), "B11": (-0.6, -1.1, "right"), "B12": (0.6, -1.0, "left")}


def overview_map(cases: list[Case]):
    polys = land()
    fig = plt.figure(figsize=(13, 6.2))
    ax = fig.add_axes([0.03, 0.06, 0.94, 0.82])
    _land(ax, polys); _geo_axes(ax, [94, -11.5, 141.5, 6.5])
    for c in cases:
        ax.scatter(c.lon, c.lat, s=150, color=GROUP_COLOR[c.group], edgecolor=INK, lw=0.8, zorder=5)
        b = c.box
        ax.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec=GROUP_COLOR[c.group], lw=0.9, zorder=4))
        dx, dy, ha = LABEL_POS.get(c.id, (0.6, 0.45, "left"))
        ax.text(c.lon + dx, c.lat + dy, f"{c.id} {c.name}", fontsize=7.5, color=INK, zorder=6, ha=ha,
                bbox=dict(boxstyle="round,pad=0.2", fc=SURF, ec="none", alpha=0.85))
    handles = [mpl.lines.Line2D([], [], marker="o", ls="", color=col, markeredgecolor=INK, label=GROUP_LABEL[g], markersize=8) for g, col in GROUP_COLOR.items()]
    ax.legend(handles=handles, loc="lower left", ncol=4, frameon=True, facecolor=SURF, edgecolor=GRID)
    headline(fig, "Twelve real-disaster cases across Indonesia", "Each square is an 80 × 80 km study box; colour = hazard group")
    source(fig, "Natural Earth 1:10m; NusaCarbon case catalogue")
    return fig


def quakes_map():
    q = _ds().table("ncei_earthquakes")
    q["deathsTotal"] = pd.to_numeric(q.get("deathsTotal"), errors="coerce").fillna(0)
    fig = plt.figure(figsize=(13, 6.2))
    ax = fig.add_axes([0.03, 0.06, 0.86, 0.82])
    _land(ax, land()); _geo_axes(ax, [94, -11.5, 141.5, 6.5])
    sc = ax.scatter(q["longitude"], q["latitude"], s=6 * 2.6 ** (q["eqMagnitude"] - 5), c=np.log10(q["deathsTotal"] + 1), cmap=HEAT, vmin=0, vmax=4,
                    edgecolor=INK, lw=0.5, alpha=0.9, zorder=5)
    for _, r in q.sort_values("deathsTotal", ascending=False).head(5).iterrows():
        ax.text(r["longitude"] + 0.5, r["latitude"] - 0.6, f"M{r['eqMagnitude']} {int(r['year'])} · {int(r['deathsTotal']):,} deaths", fontsize=7.5, zorder=6,
                bbox=dict(boxstyle="round,pad=0.2", fc=SURF, ec="none", alpha=0.85))
    cax = fig.add_axes([0.905, 0.25, 0.012, 0.45])
    cb = fig.colorbar(sc, cax=cax); cb.set_ticks([0, 1, 2, 3, 4], labels=["0", "10", "100", "1k", "10k"]); cb.set_label("deaths", fontsize=8); cb.outline.set_visible(False)
    headline(fig, f"{len(q)} significant earthquakes in Indonesia, 2017–2025", "Bubble size = magnitude, colour = deaths (log scale)")
    source(fig, "NOAA NCEI Global Significant Earthquake Database (doi:10.7289/V5TD9V7K)")
    return fig


def compare_cases(cases: list[Case]):
    rows = []
    for c in cases:
        d = c.daily.set_index("time")
        aet = aet_proxy(c)
        r = {"id": c.id, "group": c.group, "half_life": math.log(2) / deadwood_k(aet), "aet": aet}
        if c.event is not None and c.event in d.index:
            r90 = d.loc[c.event - pd.Timedelta(days=90): c.event, "precipitation_sum"].sum()
            n90 = _normal_daily(c, d.loc[c.event - pd.Timedelta(days=90): c.event].index).sum()
            r["rain90"] = 100 * r90 / n90
        rows.append(r)
    t = pd.DataFrame(rows)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    fig.subplots_adjust(left=0.06, right=0.985, top=0.76, bottom=0.14, wspace=0.25)
    e = t.dropna(subset=["rain90"]).sort_values("rain90")
    ax[0].barh(e["id"], e["rain90"] - 100, color=[DIVERGE(Normalize(-100, 100)(v - 100)) for v in e["rain90"]], height=0.6)
    ax[0].axvline(0, color=INK2, lw=0.8)
    for i, v in enumerate(e["rain90"]):
        ax[0].text(v - 100, i, f" {v:.0f}% " , va="center", ha="left" if v >= 100 else "right", fontsize=8)
    ax[0].set_title("Rain in the 90 days before the event, % of normal"); ax[0].grid(axis="x"); ax[0].grid(axis="y", visible=False)
    ax[0].set_xlim(-100, max(200, e["rain90"].max() - 100 + 40))
    ax[0].xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f"{v + 100:.0f}%"))
    s2 = t.sort_values("half_life")
    ax[1].barh(s2["id"], s2["half_life"], color=[GROUP_COLOR[g] for g in s2["group"]], height=0.6)
    for i, v in enumerate(s2["half_life"]):
        ax[1].text(v, i, f" {v:.1f} yr", va="center", fontsize=8)
    ax[1].set_title("Dead-wood half-life at each site (FORMIND)"); ax[1].grid(axis="x"); ax[1].grid(axis="y", visible=False)
    headline(fig, "How the cases compare", "Left: was it unusually dry or wet before the event? Right: how fast would killed trees return their carbon to the air?")
    source(fig, "ERA5 via Open-Meteo; FORMIND dead-wood decay (Sato et al. 2007) with AET ≈ min(ET0, rain)")
    return fig


def status_matrix(cases: list[Case]):
    files = ["weather_daily", "weather_hourly", "climate_normals", "ncei_records", "shakemap_mmi", "storm_track"] + list(EE_FILES)
    labels = ["ERA5 daily", "ERA5 hourly", "Normals", "NOAA NCEI", "ShakeMap", "Storm track"] + list(EE_FILES.values())
    M = np.array([[1 if c.has(f) else 0 for f in files] for c in cases])
    fig, ax = plt.subplots(figsize=(13, 5.4))
    fig.subplots_adjust(left=0.08, right=0.985, top=0.72, bottom=0.05)
    ax.imshow(M, cmap=LinearSegmentedColormap.from_list("st", ["#efeee9", AQUA]), aspect="auto", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=40, ha="left", fontsize=8); ax.xaxis.tick_top()
    ax.set_yticks(range(len(cases)), [f"{c.id}" for c in cases]); ax.grid(False)
    for (i, j), v in np.ndenumerate(M):
        ax.text(j, i, "✓" if v else "·", ha="center", va="center", fontsize=9, color=SURF if v else MUTED)
    headline(fig, "What data each case has", f"{int(M.sum())} of {M.size} case × dataset cells filled · Earth Engine columns fill after make data", y=0.995)
    return fig


show = _show

# ------------------------------------------------------------------ the full datasets of one case

def datasets(case: Case) -> list[tuple[str, pd.DataFrame, str]]:
    """Every dataset this case has in the data file, as tables (maps and nested records are flattened)."""
    src = case.ds.tables.get("sources", pd.DataFrame(columns=["dataset", "case_id", "source", "note"]))

    def about(name):
        r = src[(src["dataset"] == name) & (src["case_id"] == case.id)]
        return f"{r['source'].iloc[0]} · {r['note'].iloc[0]}" if len(r) else ""
    out = [("cases (this case)", pd.DataFrame([case.info]).T.rename(columns={0: "value"}), "backend/app/cases.py")]
    for name, t in case.ds.tables.items():
        if name in ("sources", "ee_log", "cases", "ml_benchmark") or "case_id" not in t:
            continue
        d = t[t["case_id"] == case.id].drop(columns="case_id")
        if len(d):
            out.append((name, d.dropna(axis=1, how="all").reset_index(drop=True), about(name)))
    for (cid, name) in case.ds.docs:
        if cid != case.id:
            continue
        j = case.ds.doc(cid, name)
        if isinstance(j, dict) and j.get("type") == "FeatureCollection":
            rows = []
            for f in j["features"]:
                g = f.get("geometry") or {}
                pts = g.get("coordinates")
                flat = []
                def walk(c):
                    if c and isinstance(c[0], (int, float)):
                        flat.append(c)
                    elif c:
                        for x in c:
                            walk(x)
                walk(pts)
                lon = round(sum(p[0] for p in flat) / len(flat), 4) if flat else None
                lat = round(sum(p[1] for p in flat) / len(flat), 4) if flat else None
                rows.append({**{k: v for k, v in (f.get("properties") or {}).items() if not isinstance(v, (dict, list))},
                             "geometry": g.get("type"), "points": len(flat), "lon": lon, "lat": lat})
            out.append((name, pd.DataFrame(rows), about(name)))
        elif isinstance(j, dict):
            if name == "change_summary":
                out.append((name + " (classes)", pd.DataFrame(j.get("classes") or []), about(name)))
            elif name == "usgs_event":
                p = j.get("properties", {})
                keep = {k: v for k, v in p.items() if not isinstance(v, (dict, list))}
                out.append((name, pd.DataFrame([keep]).T.rename(columns={0: "value"}), about(name)))
            else:
                out.append((name, pd.json_normalize(j, max_level=1).T.rename(columns={0: "value"}), about(name)))
    return out


def show_datasets(case: Case, show_fn) -> None:
    """Display every dataset in full (interactive: search, sort, page)."""
    from IPython.display import Markdown, display
    for name, d, about in datasets(case):
        display(Markdown(f"### `{name}` · {len(d):,} rows × {d.shape[1]} columns\n{about}"))
        show_fn(d.round(4) if len(d) > 1000 else d)
