"""Writes the three grouping notebooks into grouping/research/ (code only, not executed)."""
from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).resolve().parents[2]          # research/grouping
OUT = HERE / "research"
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell

SETUP = r'''%matplotlib inline
import json, sqlite3, time, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib as mpl
import matplotlib.pyplot as plt
from IPython.display import HTML, display
warnings.filterwarnings("ignore")

# the grouping folder: research/grouping/{data, research}
HERE = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "data" / "grouping_data.sqlite").exists())
DATA = HERE / "data"
DB = DATA / "grouping_data.sqlite"

plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9,
                     "axes.titleweight": "bold", "axes.titlesize": 10, "figure.facecolor": "white"})
GROUPS = ["Burn", "Break", "Drown & dry", "Hidden", "Human clearing"]
GROUP_COLOR = {"Burn": "#e34948", "Break": "#eda100", "Drown & dry": "#2a78d6", "Hidden": "#8a8984",
               "Human clearing": "#6250d6", "Kept": "#1baf7a", "Hidden (apparent)": "#c9c8c2"}

sites = pd.read_csv(DATA / "01_sites" / "sites.csv")
try:
    cells = pd.read_parquet(DATA / "02_cells" / "cells_all_sites.parquet")
except Exception:                       # no pyarrow or no parquet file: read the per-site CSV files instead (pip install pyarrow is faster)
    cells = pd.concat([pd.read_csv(f) for f in sorted((DATA / "02_cells").glob("cells_*_*.csv"))], ignore_index=True)
coast = json.loads((DATA / "01_sites" / "coastlines.geojson").read_text())
print(f"{len(sites)} sites · {len(cells):,} cells of 500 m · {cells.shape[1]} columns")


def draw_coast(ax, color="#d9d8d3", lw=0.4):
    for f in coast["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            ring = np.asarray(poly[0])
            ax.fill(ring[:, 0], ring[:, 1], color="#f1f0eb", lw=0)
            ax.plot(ring[:, 0], ring[:, 1], color=color, lw=lw)


def grid(df, col):
    """Turn one site's cells back into a 2-D map."""
    r0, c0 = df.row.min(), df.col.min()
    a = np.full((df.row.max() - r0 + 1, df.col.max() - c0 + 1), np.nan)
    a[df.row - r0, df.col - c0] = df[col].values
    ext = [df.lon.min() - 0.00225, df.lon.max() + 0.00225, df.lat.min() - 0.00225, df.lat.max() + 0.00225]
    return a, ext
'''


def nb(cells):
    n = nbf.v4.new_notebook(cells=cells)
    n["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"}}
    return n


# ================================================================================================ 01
N1 = [
    md("""# 01 · Grouping disasters by what they do to forest carbon

## What are we talking about?
When a disaster hits a forest, trees can **burn**, **break**, **drown or dry out**, or **look damaged without being damaged**
(ash, haze, cloud). Each of these sends the forest's carbon to the air on a different clock. Instead of studying every
disaster on its own, we **group disasters by what they do to the trees**, then ask machine learning to find the damage
in satellite pictures taken **before** and **after**.

## What are we answering?
| # | Question | Notebook |
|---|---|---|
| Q1 | Which disasters belong together (the carbon groups)? | **01** (this one) |
| Q2 | What does each group look like in the data: optical, radar, weather, carbon? | **02 · data atlas** |
| Q3 | Can machine learning **detect** lost forest from before / after images, and tell the **group**? How often is it right (success rate)? | **03 · detection** |
| Q4 | How much carbon did it detect, against **what actually happened** (Hansen record, published numbers)? When does that carbon reach the air? | **03 · benchmark** |
| Q5 | How did people measure this before (field counting, visual mapping, older satellite products)? | **01**, section 5 |
"""),
    code(SETUP),
    md("## 1 · The flow of the study"),
    code(r'''def box(ax, x, y, w, h, title, body="", color="#2a78d6"):
    ax.add_patch(mpl.patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.04",
                                            fc=mpl.colors.to_rgba(color, 0.10), ec=color, lw=1.6))
    ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=10.5, fontweight="bold")
    if body:
        ax.text(x + w / 2, y + h * 0.30, body, ha="center", va="center", fontsize=8, color="#52514e")

def arrow(ax, x0, y0, x1, y1):
    ax.annotate("", (x1, y1), (x0, y0), arrowprops=dict(arrowstyle="-|>", color="#8a8984", lw=1.4))

fig, ax = plt.subplots(figsize=(14, 6.2)); ax.set_xlim(0, 14); ax.set_ylim(0, 6.2); ax.axis("off")
box(ax, 0.2, 4.6, 2.4, 1.2, "Disaster", "16 Indonesian sites", "#52514e")
box(ax, 3.1, 4.6, 2.6, 1.2, "Carbon group", "Burn · Break · Drown & dry\nHidden · Human clearing", "#e34948")
box(ax, 6.2, 4.6, 3.0, 1.2, "Satellite before / after", "Sentinel-2 optical · Sentinel-1 radar", "#2a78d6")
box(ax, 9.7, 4.6, 4.1, 1.2, "Machine learning detector", "16 models · spatial cross-validation", "#6250d6")
box(ax, 9.7, 2.6, 4.1, 1.2, "Detected loss + group", "success rate: accuracy, F1, recall per group", "#6250d6")
box(ax, 5.2, 2.6, 4.0, 1.2, "Carbon lost", "biomass before × detected loss", "#1baf7a")
box(ax, 0.2, 2.6, 4.5, 1.2, "Benchmark vs what happened", "Hansen record · published numbers", "#eda100")
box(ax, 0.2, 0.5, 4.5, 1.2, "When it reaches the air", "four-pool carbon cycle (FORMIND)", "#e34948")
box(ax, 5.2, 0.5, 8.6, 1.2, "How people did it before", "field plots, burn index, dead-wood transects, visual mapping, GLAD / RADD alerts", "#8a8984")
for a in [(2.6, 5.2, 3.1, 5.2), (5.7, 5.2, 6.2, 5.2), (9.2, 5.2, 9.7, 5.2), (11.75, 4.6, 11.75, 3.8), (9.7, 3.2, 9.2, 3.2),
          (5.2, 3.2, 4.7, 3.2), (2.45, 2.6, 2.45, 1.7)]:
    arrow(ax, *a)
ax.annotate("", (9.5, 1.7), (9.5, 2.6), arrowprops=dict(arrowstyle="<|-", color="#c9c8c2", lw=1.2, ls="--"))
ax.set_title("From a disaster to carbon in the air: the flow of this research", fontsize=13, loc="left")
plt.show()'''),

    md("## 2 · The carbon groups\nDisasters that do the same thing to trees leave the same marks on a satellite picture, and their carbon reaches the air on the same clock."),
    code(r'''groups = pd.DataFrame([
    ("Burn", "Heat kills trees; part of the wood burns", "forest fire, peat fire, volcanic pyroclastic flow / lava",
     "NBR drops (burn scar), NDVI drops, radar drops", "part NOW (burned), rest rots over years"),
    ("Break", "Trees snapped, flattened, buried or washed away; not burned", "cyclone / windstorm, landslide (often from an earthquake), tsunami, lahar",
     "NDVI drops, no burn signal, radar changes, bare soil", "almost nothing at first, rots over 5-30 years"),
    ("Drown & dry", "Trees stand in water or drought for weeks; some die later", "long river floods, El Niño drought",
     "MNDWI rises / radar water (VV < -18 dB) in floods; NDMI drops in drought", "slowly, and the forest also stops absorbing carbon"),
    ("Hidden", "Nothing happens to the trees; the picture is fooled", "volcanic ash fall, smoke haze, cloud, tidal water",
     "optical brightness up / NDVI down, but RADAR STAYS THE SAME", "never: must not be counted as an emission"),
    ("Human clearing", "People clear the forest (reference, not a disaster)", "oil palm, mining, aquaculture, frontier clearing",
     "NDVI and radar drop, often with burning", "part now, rest over years"),
], columns=["group", "what happens to the trees", "disasters in it", "satellite signature", "when the carbon reaches the air"])
display(groups.style.set_properties(**{"text-align": "left", "font-size": "11px"}).hide(axis="index"))'''),
    code(r'''site_tab = sites[["case_id", "name", "event", "carbon_group", "mechanism"]].copy()
site_tab["cells"] = site_tab.case_id.map(cells.groupby("case_id").size())
site_tab["lost forest cells (%)"] = site_tab.case_id.map(cells.groupby("case_id")["lost"].mean() * 100).round(1)
site_tab["carbon lost (kt C)"] = site_tab.case_id.map(cells.groupby("case_id")["carbon_lost_t"].sum() / 1e3).round(1)
display(site_tab.style.apply(lambda r: [f"background-color: {mpl.colors.to_hex(mpl.colors.to_rgba(GROUP_COLOR[r.carbon_group], 0.18), keep_alpha=True)}"] * len(r), axis=1)
        .hide(axis="index").format(precision=1))'''),
    code(r'''fig, ax = plt.subplots(figsize=(14, 6.5))
draw_coast(ax)
for g, d in sites.groupby("carbon_group"):
    ax.scatter(d.lon, d.lat, s=260, color=GROUP_COLOR[g], edgecolor="white", lw=1.5, zorder=3, label=f"{g} ({len(d)})")
for r in sites.itertuples():
    ax.annotate(f"{r.case_id}", (r.lon, r.lat), xytext=(7, 6), textcoords="offset points", fontsize=8.5, fontweight="bold")
ax.set_xlim(94, 142); ax.set_ylim(-11.5, 6.5); ax.set_aspect("equal")
ax.legend(loc="lower left", frameon=False, title="carbon group"); ax.set_title("The 16 sites, coloured by carbon group")
plt.show()'''),
    code(r'''# how much of each group we have
summ = cells.groupby("carbon_group").agg(sites=("case_id", "nunique"), cells=("lost", "size"), lost_cells=("lost", "sum"),
                                         forest_kha=("forest_ha", lambda v: v.sum() / 1e3), carbon_stock_Mt=("carbon_stock_t", lambda v: v.sum() / 1e6),
                                         carbon_lost_kt=("carbon_lost_t", lambda v: v.sum() / 1e3)).reindex(GROUPS)
fig, ax = plt.subplots(1, 4, figsize=(15, 3.6))
for a, col, t in zip(ax, ["cells", "lost_cells", "carbon_stock_Mt", "carbon_lost_kt"],
                     ["500 m cells", "cells that lost forest", "carbon stock (Mt C)", "carbon lost (kt C)"]):
    a.barh(summ.index, summ[col], color=[GROUP_COLOR[g] for g in summ.index]); a.set_title(t); a.invert_yaxis()
    for i, v in enumerate(summ[col]): a.text(v, i, f" {v:,.0f}", va="center", fontsize=8)
plt.tight_layout(); plt.show()
summ.round(1)'''),

    md("""## 3 · What each group should look like (expected signature)
The table below is the **hypothesis** we test in notebook 02: arrows show the expected change from before to after.
"""),
    code(r'''sig = pd.DataFrame({
    "NDVI (green)":      ["↓↓", "↓", "↓ (later)", "↓ (fake)", "↓↓"],
    "NBR (burn)":        ["↓↓↓", "↓", "–", "↓ (fake)", "↓↓"],
    "NDMI (leaf water)": ["↓↓", "↓", "↓ (drought)", "–", "↓"],
    "MNDWI (water)":     ["–", "– / ↑ (tsunami)", "↑↑ (flood)", "–", "–"],
    "brightness":        ["↓ (char)", "↑ (bare soil)", "↓ (water)", "↑↑ (ash)", "↑"],
    "radar VH":          ["↓", "↓", "↓↓ (water)", "– (no change!)", "↓"],
}, index=GROUPS)
display(sig.style.set_properties(**{"text-align": "center", "font-size": "12px"}))'''),

    md("""## 4 · The data in this study
Everything lives in `data/` (see `data/README.md`). The single file `data/grouping_data.sqlite` holds every table; the
folders hold the same data as plain CSV / Parquet so each dataset is clearly named."""),
    code(r'''con = sqlite3.connect(DB)
inv = []
for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
    cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
    n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    ns = con.execute(f'SELECT COUNT(DISTINCT case_id) FROM "{t}"').fetchone()[0] if "case_id" in cols else None
    inv.append({"table": t, "rows": n, "columns": len(cols), "sites": ns})
inv = pd.DataFrame(inv).sort_values("rows", ascending=False)
src = pd.read_sql("SELECT dataset AS 'table', MIN(source) AS source, MIN(citation) AS citation FROM sources GROUP BY dataset", con)
inv = inv.merge(src, on="table", how="left")
display(inv.style.hide(axis="index").format({"rows": "{:,}"}).set_properties(**{"text-align": "left", "font-size": "11px"}))
print(f"total rows: {inv.rows.sum():,}")'''),
    code(r'''fig, ax = plt.subplots(1, 2, figsize=(15, 4.5))
top = inv.head(14)
ax[0].barh(top.table, top.rows, color="#2a78d6"); ax[0].set_xscale("log"); ax[0].invert_yaxis(); ax[0].set_title("Rows per table (log scale)")
comp = cells.groupby("case_id")[["ndvi_b", "ndvi_a", "vv_b", "vv_a", "biomass_mg_ha", "slope_deg"]].apply(lambda d: d.notna().mean())
im = ax[1].imshow(comp.T.values, cmap="Greens", vmin=0, vmax=1, aspect="auto")
ax[1].set_xticks(range(len(comp)), comp.index, rotation=90); ax[1].set_yticks(range(comp.shape[1]), comp.columns)
ax[1].set_title("Share of cells with a value (data completeness)"); plt.colorbar(im, ax=ax[1], shrink=0.8)
plt.tight_layout(); plt.show()'''),

    md("""## 5 · How people measured this before (manual counting and older technology)
Before machine learning, forest damage and its carbon were measured **by hand in the field**, **by people looking at
pictures**, and by **satellite products**. Each row says how it helps this study. Links open the source."""),
    code(r'''meth = pd.read_csv(DATA / "05_references" / "methods_and_references.csv")
show = meth.copy()
show["reference"] = [f'<a href="{u}" target="_blank">{r}</a>' for r, u in zip(show.reference, show.url)]
display(HTML(show.drop(columns=["url"]).to_html(escape=False, index=False)))'''),
    code(r'''kinds = sorted(meth.kind.unique())
kc = {k: plt.cm.tab10(i % 10) for i, k in enumerate(kinds)}
fig, ax = plt.subplots(figsize=(15, 5.5))
for i, r in enumerate(meth.sort_values("year").itertuples()):
    ax.scatter(r.year, i, s=90, color=kc[r.kind], zorder=3)
    ax.text(r.year + 0.6, i, r.method, va="center", fontsize=8)
ax.set_yticks([]); ax.set_xlim(1965, 2045); ax.grid(axis="x", color="#eee")
ax.legend(handles=[mpl.lines.Line2D([], [], marker="o", ls="", color=c, label=k) for k, c in kc.items()], loc="lower left", frameon=False, fontsize=8)
ax.set_title("From counting trees by hand to satellites and machine learning: the methods behind this study")
plt.show()'''),
    code(r'''# which carbon group each method can serve
m = pd.DataFrame(0, index=meth.method, columns=GROUPS[:4] + ["All"])
for r in meth.itertuples():
    for g in [x.strip() for x in r.carbon_groups.replace("(", ",").split(",")]:
        for col in m.columns:
            if g.startswith(col):
                m.loc[r.method, col] = 1
fig, ax = plt.subplots(figsize=(8, 7))
ax.imshow(m.values, cmap="Blues", vmin=0, vmax=1.4, aspect="auto")
ax.set_xticks(range(m.shape[1]), m.columns); ax.set_yticks(range(m.shape[0]), m.index, fontsize=8)
ax.set_title("Which group each method helps measure"); plt.show()'''),
    md("""### What this tells us
* **Field counting** (NFI plots, Composite Burn Index, dead-wood transects) is the truth, but slow and impossible inside a
  fresh disaster zone.
* **People looking at pictures** (Collect Earth, landslide inventories) scale it up, about 50 plots per person per day.
* **Satellite products** (Hansen, GLAD, RADD, GFED, damage proxy maps) cover everything, but each answers one question.
* **This study** joins them: satellites before / after as input, Hansen as the record of what happened, published field
  numbers as the benchmark, and machine learning to do what a person looking at pictures would do, everywhere at once."""),
]

# ================================================================================================ 02
N2 = [
    md("""# 02 · Data atlas: what each carbon group looks like
Lots of data, shown as pictures. For every site: optical and radar **before vs after**, the forest that was really lost,
the weather around the event, the carbon. Then the groups side by side: do they leave different marks?"""),
    code(SETUP),
    md("## 1 · Every site in numbers"),
    code(r'''agg = cells.groupby(["case_id", "carbon_group"]).agg(
    cells=("lost", "size"), lost_pct=("lost", lambda v: 100 * v.mean()), forest_kha=("forest_ha", lambda v: v.sum() / 1e3),
    biomass_mean=("biomass_mg_ha", "mean"), carbon_stock_kt=("carbon_stock_t", lambda v: v.sum() / 1e3),
    carbon_lost_kt=("carbon_lost_t", lambda v: v.sum() / 1e3), s2_scenes_before=("s2_scenes_b", "max"), s2_scenes_after=("s2_scenes_a", "max"),
    d_ndvi_lost=("d_ndvi", lambda v: v[cells.loc[v.index, "lost"] == 1].mean()), d_ndvi_kept=("d_ndvi", lambda v: v[cells.loc[v.index, "lost"] == 0].mean()),
).reset_index()
display(agg.style.hide(axis="index").format(precision=2).background_gradient(subset=["lost_pct", "carbon_lost_kt"], cmap="Reds"))'''),

    md("## 2 · Optical before vs after, every site\nNDVI before, NDVI after, the change, and what Hansen recorded as lost."),
    code(r'''def site_row(axs, d, cols, titles, cmaps, lims):
    for a, c, t, cm, lim in zip(axs, cols, titles, cmaps, lims):
        if c not in d or d[c].notna().sum() == 0:
            a.axis("off"); continue
        g, ext = grid(d, c)
        im = a.imshow(g, extent=ext, cmap=cm, vmin=lim[0], vmax=lim[1], interpolation="nearest")
        a.set_title(t, fontsize=8.5); a.set_xticks([]); a.set_yticks([])
        a.set_aspect(1 / np.cos(np.radians(d.lat.mean())))
    return im

for cid, d in cells.groupby("case_id"):
    g = d.carbon_group.iloc[0]
    fig, axs = plt.subplots(1, 5, figsize=(16, 3.3))
    site_row(axs, d, ["ndvi_b", "ndvi_a", "d_ndvi", "d_nbr", "loss_frac"],
             ["NDVI before", "NDVI after", "change in NDVI", "change in NBR (burn)", "forest lost (Hansen)"],
             ["YlGn", "YlGn", "RdBu", "RdBu", "magma_r"], [(0, 0.9), (0, 0.9), (-0.3, 0.3), (-0.3, 0.3), (0, 0.5)])
    fig.suptitle(f"{cid} · {d.name.iloc[0]} · group: {g}", x=0.01, ha="left", fontweight="bold", color=GROUP_COLOR[g])
    plt.tight_layout(); plt.show()'''),

    md("## 3 · Radar before vs after, every site\nRadar sees through cloud, smoke and ash. Water looks very dark (VV below about −18 dB)."),
    code(r'''for cid, d in cells.groupby("case_id"):
    g = d.carbon_group.iloc[0]
    fig, axs = plt.subplots(1, 5, figsize=(16, 3.3))
    site_row(axs, d, ["vh_b", "vh_a", "d_vh", "d_vv", "d_water"],
             ["radar VH before (dB)", "radar VH after (dB)", "change in VH (dB)", "change in VV (dB)", "change in water share"],
             ["Greys_r", "Greys_r", "RdBu", "RdBu", "PuOr"], [(-20, -8), (-20, -8), (-3, 3), (-3, 3), (-0.3, 0.3)])
    fig.suptitle(f"{cid} · {d.name.iloc[0]} · group: {g}", x=0.01, ha="left", fontweight="bold", color=GROUP_COLOR[g])
    plt.tight_layout(); plt.show()'''),

    md("## 4 · Do the groups leave different marks?\nChange from before to after, for cells that lost forest (filled) and cells that kept it (hollow), by group."),
    code(r'''feats = [("d_ndvi", "NDVI"), ("d_nbr", "NBR (burn)"), ("d_ndmi", "NDMI (leaf water)"), ("d_mndwi", "MNDWI (water)"),
         ("d_bright", "brightness"), ("d_vv", "radar VV (dB)"), ("d_vh", "radar VH (dB)"), ("d_water", "radar water share")]
fig, axs = plt.subplots(2, 4, figsize=(16, 7.5))
for a, (f, t) in zip(axs.ravel(), feats):
    data, pos, cols = [], [], []
    for i, g in enumerate(GROUPS):
        for j, lost in enumerate([1, 0]):
            v = cells.loc[(cells.carbon_group == g) & (cells.lost == lost), f].dropna()
            data.append(v.clip(v.quantile(0.01), v.quantile(0.99)) if len(v) else [np.nan]); pos.append(i * 3 + j); cols.append((GROUP_COLOR[g], lost))
    bp = a.boxplot(data, positions=pos, widths=0.8, patch_artist=True, showfliers=False, medianprops=dict(color="black"))
    for patch, (c, lost) in zip(bp["boxes"], cols):
        patch.set_facecolor(c if lost else "white"); patch.set_edgecolor(c)
    a.axhline(0, color="#999", lw=0.8); a.set_title(f"change in {t}")
    a.set_xticks([i * 3 + 0.5 for i in range(len(GROUPS))], [g.replace(" ", "\n", 1) for g in GROUPS], fontsize=7.5)
fig.suptitle("Filled = lost forest (Hansen), hollow = forest kept", x=0.01, ha="left")
plt.tight_layout(); plt.show()'''),
    code(r'''# the 'Hidden' test: optical change against radar change
fig, ax = plt.subplots(1, 2, figsize=(15, 6))
s = cells.dropna(subset=["d_ndvi", "d_vh"]).sample(min(60000, len(cells)), random_state=0)
for g in GROUPS:
    d = s[s.carbon_group == g]
    ax[0].scatter(d.d_vh, d.d_ndvi, s=2, alpha=0.25, color=GROUP_COLOR[g], label=g)
ax[0].axhline(0, color="#999", lw=0.7); ax[0].axvline(0, color="#999", lw=0.7)
ax[0].set_xlim(-4, 4); ax[0].set_ylim(-0.6, 0.4); ax[0].set_xlabel("change in radar VH (dB)"); ax[0].set_ylabel("change in NDVI")
ax[0].text(0.2, -0.5, "optical drops, radar does not:\nHIDDEN (ash, haze)", fontsize=9, color="#52514e")
ax[0].legend(markerscale=6, frameon=False); ax[0].set_title("Optical vs radar change, all cells")
med = cells.groupby(["carbon_group", "lost"])[["d_ndvi", "d_vh"]].median().reset_index()
for r in med.itertuples():
    ax[1].scatter(r.d_vh, r.d_ndvi, s=220, color=GROUP_COLOR[r.carbon_group], marker="o" if r.lost else "s", edgecolor="black" if r.lost else "white")
    ax[1].annotate(f"{r.carbon_group}{' (lost)' if r.lost else ''}", (r.d_vh, r.d_ndvi), xytext=(6, 4), textcoords="offset points", fontsize=8)
ax[1].axhline(0, color="#999", lw=0.7); ax[1].axvline(0, color="#999", lw=0.7)
ax[1].set_xlabel("median change in radar VH (dB)"); ax[1].set_ylabel("median change in NDVI"); ax[1].set_title("Group medians (circle = lost, square = kept)")
plt.tight_layout(); plt.show()'''),

    md("## 5 · Forest loss year by year (Hansen record)\nThe red line marks the event. A Burn or Break disaster should show a spike; a Hidden one should not."),
    code(r'''hl = pd.read_csv(DATA / "03_timeseries" / "hansen_loss_by_year.csv")
fig, axs = plt.subplots(4, 4, figsize=(16, 11), sharex=True)
for a, r in zip(axs.ravel(), sites.itertuples()):
    d = hl[hl.case_id == r.case_id]
    a.bar(d.year, d.loss_ha / 1e3, color=GROUP_COLOR[r.carbon_group], alpha=0.85)
    if r.event != "ongoing":
        a.axvline(int(r.event[:4]), color="#e34948", lw=1.5)
    a.set_title(f"{r.case_id} · {r.name[:28]}", fontsize=8.5); a.tick_params(labelsize=7)
for a in axs[:, 0]: a.set_ylabel("loss (kha)")
plt.suptitle("Tree-cover loss per year in each 80 km box", x=0.01, ha="left", fontweight="bold"); plt.tight_layout(); plt.show()'''),

    md("## 6 · Weather around each event (NASA POWER)\n30-day rain and root-zone soil wetness, against the 2015–2024 normal for the same day of the year."),
    code(r'''pw = pd.read_csv(DATA / "03_timeseries" / "weather_nasa_power_daily.csv", parse_dates=["date"])
pw["doy"] = pw.date.dt.dayofyear
pw["rain30"] = pw.groupby("case_id").rain_mm.transform(lambda v: v.rolling(30, min_periods=10).sum())
clim = pw.groupby(["case_id", "doy"]).agg(rain30_norm=("rain30", "mean"), wet_norm=("root_soil_wetness_0_1", "mean")).reset_index()
pw = pw.merge(clim, on=["case_id", "doy"])
fig, axs = plt.subplots(4, 4, figsize=(16, 11))
for a, r in zip(axs.ravel(), sites.itertuples()):
    ev = pd.Timestamp("2022-01-01") if r.event == "ongoing" else pd.Timestamp(r.event)
    d = pw[(pw.case_id == r.case_id) & (pw.date.between(ev - pd.Timedelta(days=365), ev + pd.Timedelta(days=365)))]
    a.fill_between(d.date, d.rain30_norm, color="#c9c8c2", alpha=0.6, label="normal")
    a.plot(d.date, d.rain30, color=GROUP_COLOR[r.carbon_group], lw=1.2, label="this year")
    a2 = a.twinx(); a2.plot(d.date, d.root_soil_wetness_0_1, color="#2a78d6", lw=0.8, alpha=0.6); a2.set_ylim(0, 1); a2.tick_params(labelsize=6)
    a.axvline(ev, color="#e34948", lw=1.2); a.set_title(f"{r.case_id} · {r.carbon_group}", fontsize=8.5); a.tick_params(labelsize=6, axis="x", rotation=30)
axs[0, 0].legend(fontsize=7, frameon=False)
plt.suptitle("30-day rainfall (mm) vs normal, ±1 year around the event · blue line: root-zone soil wetness", x=0.01, ha="left", fontweight="bold")
plt.tight_layout(); plt.show()'''),
    code(r'''# rain and soil wetness in the 90 days before each event, as anomalies
rows = []
for r in sites.itertuples():
    if r.event == "ongoing":
        continue
    ev = pd.Timestamp(r.event)
    d = pw[(pw.case_id == r.case_id) & pw.date.between(ev - pd.Timedelta(days=90), ev)]
    rows.append({"case_id": r.case_id, "group": r.carbon_group, "rain_90d_mm": d.rain_mm.sum(),
                 "rain_anomaly_pct": 100 * (d.rain30.mean() / d.rain30_norm.mean() - 1),
                 "soil_wetness_anomaly": d.root_soil_wetness_0_1.mean() - d.wet_norm.mean(), "max_temp_c": d.temp_max_c.max()})
wx = pd.DataFrame(rows)
fig, ax = plt.subplots(figsize=(12, 4))
ax.bar(wx.case_id, wx.rain_anomaly_pct, color=[GROUP_COLOR[g] for g in wx.group]); ax.axhline(0, color="#999")
ax.set_ylabel("rain vs normal (%)"); ax.set_title("Was it unusually wet or dry in the 90 days before the event?"); plt.show()
wx.round(2)'''),

    md("## 7 · Carbon in the forest"),
    code(r'''fig, ax = plt.subplots(1, 3, figsize=(16, 4.5))
for g in GROUPS:
    v = cells.loc[cells.carbon_group == g, "biomass_mg_ha"].dropna()
    ax[0].hist(v, bins=60, range=(0, 400), histtype="step", lw=1.6, color=GROUP_COLOR[g], density=True, label=g)
ax[0].set_xlabel("above-ground biomass before (Mg/ha)"); ax[0].legend(frameon=False); ax[0].set_title("Biomass by group")
cl = cells.groupby("case_id").agg(stock=("carbon_stock_t", "sum"), lost=("carbon_lost_t", "sum"), g=("carbon_group", "first"))
ax[1].bar(cl.index, cl.lost / 1e3, color=[GROUP_COLOR[g] for g in cl.g]); ax[1].set_yscale("log"); ax[1].tick_params(axis="x", rotation=90)
ax[1].set_title("Carbon lost per site (kt C, log)")
ax[2].scatter(cells.slope_deg, cells.loss_frac, s=1, alpha=0.1, c=cells.carbon_group.map(GROUP_COLOR))
ax[2].set_xlabel("slope (°)"); ax[2].set_ylabel("share of forest lost"); ax[2].set_title("Loss against slope")
plt.tight_layout(); plt.show()'''),

    md("## 8 · How the measurements relate"),
    code(r'''num = ["ndvi_b", "ndvi_a", "d_ndvi", "d_nbr", "d_ndmi", "d_mndwi", "d_bright", "vv_b", "vh_b", "d_vv", "d_vh", "d_water",
       "tree_cover_2000", "forest_frac", "biomass_mg_ha", "elevation_m", "slope_deg", "dist_water_km", "dist_event_km", "loss_frac"]
num = [c for c in num if c in cells]
cm = cells[num].corr(method="spearman")
fig, ax = plt.subplots(figsize=(11, 9))
im = ax.imshow(cm, cmap="RdBu_r", vmin=-1, vmax=1)
ax.set_xticks(range(len(num)), num, rotation=90); ax.set_yticks(range(len(num)), num)
for (i, j), v in np.ndenumerate(cm.values):
    if abs(v) > 0.3 and i != j: ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=6.5)
plt.colorbar(im, shrink=0.7); ax.set_title("Spearman correlation between the measurements and the loss"); plt.show()'''),
    code(r'''from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
chg = ["d_ndvi", "d_nbr", "d_ndmi", "d_mndwi", "d_bright", "d_vv", "d_vh", "d_water"]
d = cells.dropna(subset=chg)
d = d[d.lost == 1].sample(min(20000, int((d.lost == 1).sum())), random_state=0)
z = PCA(2).fit_transform(StandardScaler().fit_transform(d[chg]))
fig, ax = plt.subplots(figsize=(9, 7))
for g in GROUPS:
    m = (d.carbon_group == g).values
    ax.scatter(z[m, 0], z[m, 1], s=3, alpha=0.35, color=GROUP_COLOR[g], label=g)
ax.legend(markerscale=6, frameon=False); ax.set_xlabel("PC 1"); ax.set_ylabel("PC 2")
ax.set_title("Lost-forest cells in 'change space': do the groups separate?"); plt.show()'''),
]

# ================================================================================================ 03
N3 = [
    md("""# 03 · Can machine learning detect the damage, and how good is it?
**Task A · detect:** from satellite pictures before and after, did this 500 m cell lose its forest?
**Task B · group:** which carbon group is the change (Burn, Break, Drown & dry, Human clearing), or is it **Hidden**
(the picture changed, the forest did not), or kept?
**Benchmark:** the detected area and carbon against **what actually happened** (Hansen record) and published numbers.

**How we test (no cheating):** each site is cut into 4 × 4 km blocks; whole blocks are held out, so a model is always
scored on places it never saw. A second, harder test leaves **a whole site** out: can a model trained on other disasters
find this one?"""),
    code(SETUP),
    code(r'''QUICK = False            # True: a fast run on a sample with fewer models (for a first look)
MAX_CELLS = 40_000 if QUICK else 250_000
RNG = np.random.default_rng(0)

OPTICAL = ["ndvi_b", "ndvi_a", "d_ndvi", "nbr_b", "nbr_a", "d_nbr", "ndmi_b", "ndmi_a", "d_ndmi", "mndwi_b", "mndwi_a", "d_mndwi",
           "bright_b", "bright_a", "d_bright"]
RADAR = ["vv_b", "vv_a", "d_vv", "vh_b", "vh_a", "d_vh", "water_b", "water_a", "d_water"]
PLACE = ["tree_cover_2000", "forest_frac", "biomass_mg_ha", "elevation_m", "slope_deg", "dist_water_km", "water_frac"]
FEATURES = {"optical": OPTICAL, "radar": RADAR, "place": PLACE, "optical + radar": OPTICAL + RADAR, "all": OPTICAL + RADAR + PLACE}

df = cells.dropna(subset=["d_ndvi"]).copy()
if len(df) > MAX_CELLS:
    df = df.groupby("case_id").sample(frac=MAX_CELLS / len(df), random_state=0)       # same share of every site
df["block"] = df.case_id + "_" + (df.row // 8).astype(str) + "_" + (df.col // 8).astype(str)
ub = df.block.unique(); fold_of = dict(zip(RNG.permutation(ub), np.arange(len(ub)) % 5)); df["fold"] = df.block.map(fold_of)
print(f"{len(df):,} cells · {df.lost.mean():.1%} lost · {df.case_id.nunique()} sites")
df.groupby("carbon_group").lost.agg(["size", "mean"]).rename(columns={"size": "cells", "mean": "share lost"})'''),
    code(r'''from sklearn.base import clone
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import (RandomForestClassifier, ExtraTreesClassifier, AdaBoostClassifier, GradientBoostingClassifier,
                              HistGradientBoostingClassifier, StackingClassifier)
from sklearn.neural_network import MLPClassifier
from sklearn.svm import SVC
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, precision_score, recall_score, f1_score, roc_auc_score,
                             average_precision_score, matthews_corrcoef, cohen_kappa_score, brier_score_loss, roc_curve,
                             precision_recall_curve, confusion_matrix)
try:
    from xgboost import XGBClassifier
except ImportError:                     # pip install xgboost
    XGBClassifier = None
try:
    from lightgbm import LGBMClassifier
except ImportError:                     # pip install lightgbm
    LGBMClassifier = None

def P(model, scale=True):        # every model gets the same gap filling (+ scaling where it matters)
    steps = [SimpleImputer(strategy="median")] + ([StandardScaler()] if scale else []) + [model]
    return make_pipeline(*steps)

MODELS = {
    "Baseline (always 'kept')": P(DummyClassifier(strategy="prior"), False),
    "Logistic regression": P(LogisticRegression(max_iter=2000)),
    "Linear discriminant (LDA)": P(LinearDiscriminantAnalysis()),
    "Quadratic discriminant (QDA)": P(QuadraticDiscriminantAnalysis(reg_param=0.05)),
    "Naive Bayes": P(GaussianNB()),
    "k-nearest neighbours": P(KNeighborsClassifier(25, weights="distance", n_jobs=-1)),
    "Decision tree": P(DecisionTreeClassifier(max_depth=10, min_samples_leaf=30), False),
    "Random forest": P(RandomForestClassifier(300, min_samples_leaf=3, n_jobs=-1, random_state=0), False),
    "Extra trees": P(ExtraTreesClassifier(300, min_samples_leaf=3, n_jobs=-1, random_state=0), False),
    "AdaBoost": P(AdaBoostClassifier(n_estimators=200, random_state=0), False),
    "Gradient boosting": P(GradientBoostingClassifier(n_estimators=200, max_depth=3, random_state=0), False),
    "Hist gradient boosting": P(HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06), False),
    "Neural network (MLP)": P(MLPClassifier((128, 64), alpha=1e-3, early_stopping=True, max_iter=300, random_state=0)),
    "Support vector machine": P(SVC(C=2, probability=True, random_state=0)),
}
if XGBClassifier is not None:
    MODELS["XGBoost"] = P(XGBClassifier(n_estimators=400, max_depth=6, learning_rate=0.06, subsample=0.8, colsample_bytree=0.8, n_jobs=-1, verbosity=0), False)
if LGBMClassifier is not None:
    MODELS["LightGBM"] = P(LGBMClassifier(n_estimators=400, learning_rate=0.05, num_leaves=63, subsample=0.8, colsample_bytree=0.8, verbose=-1), False)
MODELS["Stacked ensemble"] = P(StackingClassifier(
    [("hgb", HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06)),
     ("et", ExtraTreesClassifier(200, min_samples_leaf=3, n_jobs=-1, random_state=0)),
     ("lr", make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)))],
    final_estimator=LogisticRegression(), cv=3, n_jobs=1), False)
SLOW = {"Support vector machine": 6000, "Gradient boosting": 60000, "AdaBoost": 80000, "Stacked ensemble": 80000, "k-nearest neighbours": 80000}
if QUICK:
    MODELS = {k: v for k, v in MODELS.items() if k in ["Baseline (always 'kept')", "Logistic regression", "Naive Bayes", "Random forest", "Hist gradient boosting", "Stacked ensemble"]}
print(len(MODELS), "models")'''),
    md("## Task A · Detect lost forest (all 16 sites together, spatial blocks)"),
    code(r'''def oof(model_name, model, X, y, folds, n_cap=None):
    """Out-of-fold probabilities: each block is predicted by a model that never saw it."""
    p = np.full(len(y), np.nan); t0 = time.time()
    for k in range(5):
        tr, te = np.where(folds != k)[0], np.where(folds == k)[0]
        if n_cap and len(tr) > n_cap:
            tr = RNG.choice(tr, n_cap, replace=False)
        m = clone(model).fit(X[tr], y[tr])
        p[te] = m.predict_proba(X[te])[:, 1]
    return p, time.time() - t0

def scores(y, p, secs=np.nan):
    pr, rc, th = precision_recall_curve(y, p)
    f1s = 2 * pr * rc / np.maximum(pr + rc, 1e-12); i = int(np.nanargmax(f1s[:-1])) if len(th) else 0
    t = th[i] if len(th) else 0.5; yh = (p >= t).astype(int)
    return {"accuracy": accuracy_score(y, yh), "balanced accuracy": balanced_accuracy_score(y, yh), "precision": precision_score(y, yh, zero_division=0),
            "recall (success on lost cells)": recall_score(y, yh), "F1": f1_score(y, yh), "ROC-AUC": roc_auc_score(y, p),
            "PR-AUC": average_precision_score(y, p), "MCC": matthews_corrcoef(y, yh), "Cohen kappa": cohen_kappa_score(y, yh),
            "Brier": brier_score_loss(y, p), "threshold": t, "seconds": secs}

X, y, folds = df[FEATURES["all"]].values.astype(float), df.lost.values, df.fold.values
PROB, ROWS = {}, []
for name, model in MODELS.items():
    p, s = oof(name, model, X, y, folds, SLOW.get(name))
    PROB[name] = p; ROWS.append({"model": name, **scores(y, p, s)})
    print(f"{name:32s} ROC-AUC {ROWS[-1]['ROC-AUC']:.3f}  F1 {ROWS[-1]['F1']:.3f}  ({s:.0f} s)")
A = pd.DataFrame(ROWS).set_index("model").sort_values("F1", ascending=False)
display(A.style.format(precision=3).background_gradient(subset=["F1", "ROC-AUC", "recall (success on lost cells)"], cmap="Greens"))'''),
    code(r'''BEST = A.index[0]
fig, ax = plt.subplots(1, 3, figsize=(17, 6), sharey=True)
order = A.sort_values("F1").index
for a, col in zip(ax, ["F1", "ROC-AUC", "recall (success on lost cells)"]):
    a.barh(order, A.loc[order, col], color=["#1b1b1b" if m == BEST else ("#c9c8c2" if m.startswith("Baseline") else "#2a78d6") for m in order])
    for i, v in enumerate(A.loc[order, col]): a.text(v, i, f" {v:.3f}", va="center", fontsize=8)
    a.set_title(col); a.set_xlim(0, 1.1)
plt.suptitle(f"Success rate of {len(A)} models at detecting lost forest (out-of-fold) · best: {BEST}", x=0.01, ha="left", fontweight="bold")
plt.tight_layout(); plt.show()'''),
    code(r'''fig, ax = plt.subplots(1, 2, figsize=(15, 6))
for name, p in PROB.items():
    if name.startswith("Baseline"): continue
    fpr, tpr, _ = roc_curve(y, p); pr, rc, _ = precision_recall_curve(y, p)
    lw = 2.6 if name == BEST else 0.9
    ax[0].plot(fpr, tpr, lw=lw, label=name); ax[1].plot(rc, pr, lw=lw)
ax[0].plot([0, 1], [0, 1], "k--", lw=0.7); ax[0].set_xlabel("false alarm rate"); ax[0].set_ylabel("share of lost forest found"); ax[0].set_title("ROC curves")
ax[1].axhline(y.mean(), color="#999", lw=0.8); ax[1].set_xlabel("recall"); ax[1].set_ylabel("precision"); ax[1].set_title("Precision–recall")
ax[0].legend(fontsize=7, ncol=2, frameon=False); plt.tight_layout(); plt.show()'''),
    code(r'''# success rate per carbon group: does the best model find Burn as easily as Break or Drown?
thr = A.loc[BEST, "threshold"]
rows = []
for name, p in PROB.items():
    yh = (p >= A.loc[name, "threshold"]).astype(int)
    for g in GROUPS:
        m = (df.carbon_group == g).values
        if m.sum() and y[m].sum():
            rows.append({"model": name, "group": g, "recall": recall_score(y[m], yh[m]), "false alarms": ((yh[m] == 1) & (y[m] == 0)).sum() / max((y[m] == 0).sum(), 1)})
G = pd.DataFrame(rows)
piv = G.pivot(index="model", columns="group", values="recall").reindex(A.index)
fig, ax = plt.subplots(1, 2, figsize=(16, 7))
for a, v, t, cmap in [(ax[0], piv, "Share of lost cells found, by group", "Greens"),
                      (ax[1], G.pivot(index="model", columns="group", values="false alarms").reindex(A.index), "False alarms in kept forest, by group", "Reds")]:
    im = a.imshow(v.values, cmap=cmap, vmin=0, vmax=1 if cmap == "Greens" else 0.3, aspect="auto")
    a.set_xticks(range(v.shape[1]), v.columns); a.set_yticks(range(v.shape[0]), v.index, fontsize=8); a.set_title(t)
    for (i, j), x in np.ndenumerate(v.values): a.text(j, i, f"{x:.2f}", ha="center", va="center", fontsize=7)
plt.tight_layout(); plt.show()
yh = (PROB[BEST] >= thr).astype(int)
cm = confusion_matrix(y, yh)
print(f"{BEST}: confusion matrix (rows: actually kept / lost; columns: predicted kept / lost)\n{cm}")'''),
    md("### Which pictures matter? Optical vs radar vs place\nThe best model trained on each feature set. Radar should matter most where the optical picture lies (Hidden)."),
    code(r'''best_model = MODELS[BEST]
rows = []
for fs, cols in FEATURES.items():
    p, _ = oof(BEST, best_model, df[cols].values.astype(float), y, folds, SLOW.get(BEST))
    r = scores(y, p); r["features"] = fs
    for g in GROUPS:
        m = (df.carbon_group == g).values
        if y[m].sum(): r[f"ROC-AUC {g}"] = roc_auc_score(y[m], p[m])
    rows.append(r)
FS = pd.DataFrame(rows).set_index("features")
display(FS[["F1", "ROC-AUC", "PR-AUC"] + [c for c in FS if c.startswith("ROC-AUC ")]].style.format(precision=3).background_gradient(cmap="Greens", axis=0))
FS[["F1", "ROC-AUC", "PR-AUC"]].plot.bar(figsize=(10, 4), rot=0, color=["#2a78d6", "#1baf7a", "#eda100"]); plt.title(f"{BEST}: which data helps detection"); plt.show()'''),
    code(r'''# what drives the best model (permutation importance on one held-out fold)
from sklearn.inspection import permutation_importance
k = 0; tr, te = np.where(folds != k)[0], np.where(folds == k)[0]
cap = SLOW.get(BEST); tr = RNG.choice(tr, cap, replace=False) if cap and len(tr) > cap else tr
m = clone(best_model).fit(X[tr], y[tr])
te_s = RNG.choice(te, min(len(te), 15000), replace=False)
imp = permutation_importance(m, X[te_s], y[te_s], scoring="average_precision", n_repeats=3, random_state=0, n_jobs=1)
I = pd.Series(imp.importances_mean, index=FEATURES["all"]).sort_values()
fig, ax = plt.subplots(figsize=(9, 8))
ax.barh(I.index, I.values, color=["#2a78d6" if c in OPTICAL else "#6250d6" if c in RADAR else "#1baf7a" for c in I.index])
ax.set_title(f"What {BEST} looks at (blue optical, purple radar, green place)"); ax.set_xlabel("drop in PR-AUC when shuffled"); plt.show()'''),
    md("### The harder test: leave one whole site out\nTrain on 15 disasters, detect the 16th. This is what happens when a new disaster strikes."),
    code(r'''LOSO = []
fast = {k: MODELS[k] for k in ["Logistic regression", "Random forest", "Hist gradient boosting", "LightGBM", "XGBoost", BEST] if k in MODELS}
P_LOSO = {k: np.full(len(df), np.nan) for k in fast}
for cid in sorted(df.case_id.unique()):
    te = (df.case_id == cid).values; tr = ~te
    if y[te].sum() == 0: continue
    tri = np.where(tr)[0]; tri = RNG.choice(tri, min(len(tri), 120000), replace=False)
    for name, model in fast.items():
        p = clone(model).fit(X[tri], y[tri]).predict_proba(X[te])[:, 1]; P_LOSO[name][te] = p
        s = scores(y[te], p); LOSO.append({"case_id": cid, "group": df.loc[te, "carbon_group"].iloc[0], "model": name, **s})
L = pd.DataFrame(LOSO)
piv = L.pivot(index="case_id", columns="model", values="F1")
fig, ax = plt.subplots(figsize=(14, 5))
piv.plot.bar(ax=ax, width=0.8); ax.set_ylabel("F1 on the unseen site"); ax.set_title("Leave-one-site-out: detecting a disaster the model has never seen")
for i, cid in enumerate(piv.index):
    ax.get_xticklabels()[i].set_color(GROUP_COLOR[sites.set_index("case_id").carbon_group[cid]])
plt.show()
L.groupby(["group", "model"])[["F1", "ROC-AUC", "recall (success on lost cells)"]].mean().round(3)'''),

    md("""## Task B · Which group is the change?
Labels: a cell that lost forest gets its site's group (Burn, Break, Drown & dry, Human clearing). At the Hidden sites, a
cell that did **not** lose forest but whose optical picture changed (NDVI down by more than 0.05 or brightness up by more than
0.02) is **Hidden (apparent)**: the trap a detector must not fall into. Everything else is **Kept**."""),
    code(r'''lab = np.where(df.lost == 1, df.carbon_group, "Kept").astype(object)
hid = (df.carbon_group == "Hidden") & (df.lost == 0) & ((df.d_ndvi < -0.05) | (df.d_bright > 0.02))
lab[hid.values] = "Hidden (apparent)"
lab[(df.carbon_group == "Hidden").values & (df.lost == 1).values] = "Burn"      # real loss at a volcano = burned / buried
df["label_b"] = lab
# keep the classes balanced enough to learn: at most 40,000 'Kept' cells
keep = (df.label_b != "Kept") | (RNG.random(len(df)) < 40000 / max((df.label_b == "Kept").sum(), 1))
B = df[keep].copy()
print(B.label_b.value_counts())
CLASSES = [c for c in ["Kept", "Burn", "Break", "Drown & dry", "Human clearing", "Hidden (apparent)"] if c in set(B.label_b)]
Xb, yb, fb = B[FEATURES["all"]].values.astype(float), B.label_b.map({c: i for i, c in enumerate(CLASSES)}).values, B.fold.values'''),
    code(r'''MODELS_B = {k: MODELS[k] for k in ["Logistic regression", "Naive Bayes", "k-nearest neighbours", "Decision tree", "Random forest", "Extra trees",
                                    "Hist gradient boosting", "XGBoost", "LightGBM", "Neural network (MLP)"] if k in MODELS}
RB, PRED_B = [], {}
for name, model in MODELS_B.items():
    pred = np.zeros(len(yb), int); t0 = time.time()
    for k in range(5):
        tr, te = np.where(fb != k)[0], np.where(fb == k)[0]
        pred[te] = clone(model).fit(Xb[tr], yb[tr]).predict(Xb[te])
    PRED_B[name] = pred
    rec = recall_score(yb, pred, average=None, labels=range(len(CLASSES)), zero_division=0)
    RB.append({"model": name, "accuracy": accuracy_score(yb, pred), "balanced accuracy": balanced_accuracy_score(yb, pred),
               "macro F1": f1_score(yb, pred, average="macro"), **{f"recall {c}": r for c, r in zip(CLASSES, rec)}, "seconds": time.time() - t0})
    print(f"{name:28s} macro-F1 {RB[-1]['macro F1']:.3f}")
RB = pd.DataFrame(RB).set_index("model").sort_values("macro F1", ascending=False)
display(RB.style.format(precision=3).background_gradient(cmap="Greens", subset=[c for c in RB if c != "seconds"]))'''),
    code(r'''BEST_B = RB.index[0]
cm = confusion_matrix(yb, PRED_B[BEST_B], labels=range(len(CLASSES)), normalize="true")
fig, ax = plt.subplots(1, 2, figsize=(16, 6.5), gridspec_kw={"width_ratios": [1.1, 1]})
im = ax[0].imshow(cm, cmap="Blues", vmin=0, vmax=1)
ax[0].set_xticks(range(len(CLASSES)), CLASSES, rotation=30, ha="right"); ax[0].set_yticks(range(len(CLASSES)), CLASSES)
for (i, j), v in np.ndenumerate(cm): ax[0].text(j, i, f"{v:.2f}", ha="center", va="center", color="white" if v > 0.6 else "black", fontsize=9)
ax[0].set_xlabel("predicted"); ax[0].set_ylabel("actually"); ax[0].set_title(f"{BEST_B}: which group (share of each true class)")
rc = RB[[c for c in RB if c.startswith("recall ")]]
rc.columns = [c.replace("recall ", "") for c in rc.columns]
im = ax[1].imshow(rc.values, cmap="Greens", vmin=0, vmax=1, aspect="auto")
ax[1].set_xticks(range(rc.shape[1]), rc.columns, rotation=30, ha="right"); ax[1].set_yticks(range(rc.shape[0]), rc.index, fontsize=8)
for (i, j), v in np.ndenumerate(rc.values): ax[1].text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=7)
ax[1].set_title("Success rate per class, every model"); plt.tight_layout(); plt.show()'''),

    md("""## Benchmark · what we detected vs what actually happened
For every site: the **area** and **carbon** our best detector found, against the Hansen record (area of forest lost in the
event years × the carbon it held). Then the published numbers other people recorded."""),
    code(r'''df["p_best"] = PROB[BEST]
share_lost = df.loc[df.lost == 1, "loss_frac"].mean(); share_kept = df.loc[df.lost == 0, "loss_frac"].mean()
df["area_detected_ha"] = df.forest_ha * (df.p_best * share_lost + (1 - df.p_best) * share_kept)
df["carbon_detected_t"] = df.carbon_stock_t * (df.p_best * share_lost + (1 - df.p_best) * share_kept)
scale = cells.groupby("case_id").size() / df.groupby("case_id").size()          # back from the sample to the whole site
S = df.groupby(["case_id", "carbon_group"]).agg(area_detected_ha=("area_detected_ha", "sum"), area_recorded_ha=("lost_ha", "sum"),
                                                carbon_detected_t=("carbon_detected_t", "sum"), carbon_recorded_t=("carbon_lost_t", "sum")).reset_index()
for c in ["area_detected_ha", "area_recorded_ha", "carbon_detected_t", "carbon_recorded_t"]:
    S[c] = S[c] * S.case_id.map(scale)
S["carbon_error_pct"] = 100 * (S.carbon_detected_t / S.carbon_recorded_t - 1)
S["area_error_pct"] = 100 * (S.area_detected_ha / S.area_recorded_ha - 1)
display(S.style.hide(axis="index").format({c: "{:,.0f}" for c in S.columns if c.endswith(("_ha", "_t"))} | {"carbon_error_pct": "{:+.0f}%", "area_error_pct": "{:+.0f}%"})
        .background_gradient(subset=["carbon_error_pct"], cmap="RdBu_r", vmin=-100, vmax=100))'''),
    code(r'''fig, ax = plt.subplots(1, 3, figsize=(17, 5.5))
for a, (d, r, t) in zip(ax[:2], [("carbon_detected_t", "carbon_recorded_t", "carbon (t C)"), ("area_detected_ha", "area_recorded_ha", "area of forest lost (ha)")]):
    a.scatter(S[r], S[d], s=120, c=S.carbon_group.map(GROUP_COLOR), edgecolor="white", zorder=3)
    for row in S.itertuples(): a.annotate(row.case_id, (getattr(row, r), getattr(row, d)), xytext=(5, 3), textcoords="offset points", fontsize=8)
    lim = [max(1, S[[d, r]].min().min() * 0.5), S[[d, r]].max().max() * 2]
    a.plot(lim, lim, "k--", lw=0.8); a.set_xscale("log"); a.set_yscale("log"); a.set_xlim(lim); a.set_ylim(lim)
    a.set_xlabel(f"recorded (Hansen) {t}"); a.set_ylabel(f"detected {t}"); a.set_title(f"Detected vs recorded {t}")
g = S.groupby("carbon_group")[["carbon_detected_t", "carbon_recorded_t"]].sum().reindex(GROUPS).dropna() / 1e3
x = np.arange(len(g)); ax[2].bar(x - 0.2, g.carbon_recorded_t, 0.4, color="#c9c8c2", label="recorded (Hansen)")
ax[2].bar(x + 0.2, g.carbon_detected_t, 0.4, color=[GROUP_COLOR[k] for k in g.index], label="detected")
ax[2].set_xticks(x, g.index); ax[2].set_ylabel("kt C"); ax[2].legend(frameon=False); ax[2].set_title("By carbon group")
plt.tight_layout(); plt.show()'''),
    code(r'''rec = pd.read_csv(DATA / "05_references" / "recorded_benchmarks.csv")
rec["source"] = [f'<a href="{u}" target="_blank">{s}</a>' for s, u in zip(rec.source, rec.url)]
print("What other people recorded about these events (and two outside references):")
display(HTML(rec.drop(columns=["url"]).to_html(escape=False, index=False)))'''),

    md("## When does the detected carbon reach the air?\nFORMIND's four carbon pools: burned now (Burn only), dead wood that rots, a fast and a slow soil pool. Hidden sends nothing."),
    code(r'''BURN_SHARE = {"Burn": 0.32 * 0.8, "Human clearing": 0.32 * 0.8, "Break": 0.0, "Drown & dry": 0.0, "Hidden": 0.0}   # IPCC combustion x above-ground share
def to_air(c0, burn, aet=1800, years=30):
    k = min(1, 10 ** (-1.4553 + 0.0014175 * aet) / 12); W, A, Sf, Ss, out = c0 * (1 - burn), c0 * burn, 0.0, 0.0, [c0 * burn]
    for _ in range(years * 12):
        d = k * W / 12; W -= d; A += 0.7 * d; Sf += 0.3 * 0.985 * d; Ss += 0.3 * 0.015 * d
        rf, rs = 0.1 * Sf / 12, 0.001 * Ss / 12; Sf -= rf; Ss -= rs; A += rf + rs
        if (_ + 1) % 12 == 0: out.append(A)
    return np.array(out)
fig, ax = plt.subplots(1, 2, figsize=(15, 5))
for g, row in S.groupby("carbon_group").carbon_detected_t.sum().items():
    c = to_air(row if g != "Hidden" else 0.0, BURN_SHARE.get(g, 0))
    ax[0].plot(range(31), c * 44 / 12 / 1e6, lw=2.2, color=GROUP_COLOR[g], label=g)
    ax[1].plot(range(31), c / max(c[-1], 1e-9), lw=2.2, color=GROUP_COLOR[g])
ax[0].set_xlabel("years after the disaster"); ax[0].set_ylabel("Mt CO₂ in the air"); ax[0].legend(frameon=False); ax[0].set_title("Detected carbon reaching the air")
ax[1].set_xlabel("years after the disaster"); ax[1].set_ylabel("share of the 30-year total"); ax[1].set_title("Same, as a share: Burn is fast, Break and Drown are slow")
plt.tight_layout(); plt.show()'''),
    md("""## Write-up (fill in after running)
* **Q3 detection:** best model = … , success rate (F1 / recall) = … ; hardest group = … ; radar matters most for …
* **Q3 group:** best model = … , macro-F1 = … ; Hidden (apparent) recognised … % of the time.
* **Q4 benchmark:** detected carbon within … % of the Hansen record for … of 16 sites; biggest misses at …
* **Compared with older methods:** …"""),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, cells in [("01_flow_grouping_and_methods.ipynb", N1), ("02_data_atlas.ipynb", N2), ("03_detection_ml_and_benchmark.ipynb", N3)]:
        nbf.write(nb(cells), OUT / name)
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
