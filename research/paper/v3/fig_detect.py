import json, numpy as np, pandas as pd, warnings, matplotlib
warnings.filterwarnings("ignore"); matplotlib.use("Agg")
import matplotlib.pyplot as plt
from xgboost import XGBClassifier
D='/tmp/claude-0/research_work/research/grouping/data/'
cells=pd.read_parquet(D+'02_cells/cells_all_sites.parquet')
OPT=["ndvi_b","ndvi_a","d_ndvi","nbr_b","nbr_a","d_nbr","ndmi_b","ndmi_a","d_ndmi","mndwi_b","mndwi_a","d_mndwi","bright_b","bright_a","d_bright"]
RAD=["vv_b","vv_a","d_vv","vh_b","vh_a","d_vh","water_b","water_a","d_water"]
PLA=["tree_cover_2000","forest_frac","biomass_mg_ha","elevation_m","slope_deg","dist_water_km","water_frac"]
ALL=OPT+RAD+PLA
RNG=np.random.default_rng(0)
df=cells.dropna(subset=["d_ndvi"]).copy()
s=df.groupby("case_id").sample(frac=100000/len(df),random_state=0).copy()
blk=lambda d: d.case_id+"_"+(d.row//8).astype(str)+"_"+(d.col//8).astype(str)
s["block"]=blk(s); ub=s.block.unique(); fo=dict(zip(RNG.permutation(ub),np.arange(len(ub))%5)); s["fold"]=s.block.map(fo)
site=df[df.case_id=="B03"].copy(); site["block"]=blk(site); site["fold"]=site.block.map(fo).fillna(-1).astype(int)
site["p"]=np.nan
for k in range(5):
    tr=s[s.fold!=k]
    m=XGBClassifier(n_estimators=300,max_depth=6,learning_rate=0.06,subsample=0.8,colsample_bytree=0.8,n_jobs=-1,verbosity=0).fit(tr[ALL].values,tr.lost.values)
    te=(site.fold==k)|((site.fold==-1)&(k==0))
    if k==0: m0=m
    site.loc[te,"p"]=m.predict_proba(site.loc[te,ALL].values)[:,1]
# cells in blocks never sampled: predicted by fold-0 model (their block never appears in training)
meta=json.load(open('/tmp/claude-0/paper2/meta.json')); sl,sk=meta["sl"],meta["sk"]
thr=float(pd.read_csv('/tmp/claude-0/paper2/taskA.csv',index_col=0).loc["XGBoost","thr"])
site["cdet"]=site.carbon_stock_t*(site.p*sl+(1-site.p)*sk)
site.to_parquet('b03_pred.parquet')
from sklearn.metrics import roc_auc_score
print("B03 AUC",roc_auc_score(site.lost,site.p),"thr",thr,"det",site.cdet.sum()/1e3,"rec",site.carbon_lost_t.sum()/1e3)
n=int(max(site.row.max(),site.col.max()))+1
def grid(col):
    g=np.full((n,n),np.nan); g[site.row.values.astype(int),site.col.values.astype(int)]=site[col].values; return g
site["det"]=(site.p>=thr).astype(float); site["dvh"]=site.d_vh
panels=[("ndvi_b","(a) NDVI before","YlGn",(0.2,0.9)),("ndvi_a","(b) NDVI after","YlGn",(0.2,0.9)),
        ("d_nbr","(c) $\\Delta$NBR (after $-$ before)","RdBu",(-0.3,0.3)),("dvh","(d) $\\Delta$VH radar (dB)","PuOr",(-3,3)),
        ("p","(e) model: probability $\\hat p_i$ lost","magma_r",(0,1)),("det","(f) model: detected lost ($\\hat p_i \\geq \\tau$)","Greys",(0,1)),
        ("lost","(g) record: Hansen loss $y_i$","Greys",(0,1)),("cdet","(h) detected carbon $\\hat C_i$ (t C)","inferno_r",(0,float(np.nanpercentile(site.cdet,99))))]
fig,ax=plt.subplots(2,4,figsize=(12,6.3))
for a,(c,t,cm,(lo,hi)) in zip(ax.ravel(),panels):
    im=a.imshow(grid(c),cmap=cm,vmin=lo,vmax=hi,origin="upper",interpolation="nearest")
    a.set_title(t,fontsize=10.5,loc="left"); a.set_xticks([]); a.set_yticks([])
    a.set_facecolor("#dddddd")
    cb=fig.colorbar(im,ax=a,fraction=0.046,pad=0.02); cb.ax.tick_params(labelsize=8)
    if c in ("det","lost"): cb.ax.set_visible(False)
fig.text(0.005,0.73,"INPUT\n(satellite\nchange)",fontsize=10,weight="bold",va="center")
fig.text(0.005,0.27,"OUTPUT\n(detection\n& carbon)",fontsize=10,weight="bold",va="center")
plt.tight_layout(rect=(0.06,0,1,1))
plt.savefig('figures/g_howdetect.png',dpi=220); print("ok")
cell=site[(site.lost==1)&(site.p>0.9)].sort_values("carbon_stock_t").iloc[len(site[(site.lost==1)&(site.p>0.9)])//2]
print(cell[["row","col","ndvi_b","ndvi_a","d_ndvi","nbr_b","nbr_a","d_nbr","d_vh","carbon_stock_t","biomass_mg_ha","forest_ha","p","cdet","carbon_lost_t","loss_frac"]])
