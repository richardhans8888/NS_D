import json, math, sqlite3, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
D='/tmp/claude-0/research_work/research/grouping/data/'
con=sqlite3.connect(D+'grouping_data.sqlite')
w=pd.read_sql("select time,wind_speed_10m,wind_direction_10m,wind_speed_100m,wind_direction_100m from weather_hourly where case_id='B03' order by time",con)
w["time"]=pd.to_datetime(w.time); w=w[w.time>="2019-09-20"].reset_index(drop=True).iloc[:76]
U=np.zeros((2,len(w))); V=np.zeros((2,len(w)))
for li,lv in enumerate(["10m","100m"]):
    s,d=w[f"wind_speed_{lv}"].values,w[f"wind_direction_{lv}"].values  # km/h, from-direction
    U[li]=-s*np.sin(np.radians(d)); V[li]=-s*np.cos(np.radians(d))
site=pd.read_parquet('b03_pred.parquet')
burnedC=0.32*site.cdet.sum(); co2_72=burnedC*44/12*3/30   # 3 of ~30 burning days
src=site.sample(600,weights=site.cdet,random_state=1,replace=True)
rng=np.random.default_rng(7); K=5000.0; dt=0.25; sig=math.sqrt(2*K*dt*3600)/1000
lon=src.lon.values+rng.normal(0,0.002,600); lat=src.lat.values+rng.normal(0,0.002,600)
lev=(rng.random(600)<0.5).astype(int); trel=rng.uniform(0,72,600); mass=np.full(600,co2_72/600)
H=[6,24,48,72]; fr={}
for st in range(int(72/dt)+1):
    th=st*dt
    if th in H: fr[int(th)]=(lon.copy(),lat.copy(),trel<=th)
    if th>=72: break
    mv=trel<=th; it=min(int(th),len(w)-2); a=th-int(th)
    for li in (0,1):
        m=mv&(lev==li)
        u=(1-a)*U[li,it]+a*U[li,it+1]; v=(1-a)*V[li,it]+a*V[li,it+1]
        lat[m]+=(v*dt+rng.normal(0,sig,m.sum()))/110.574
        lon[m]+=(u*dt+rng.normal(0,sig,m.sum()))/(111.32*np.cos(np.radians(lat[m])))
c0=(site.lon.mean(),site.lat.mean())
def km(x1,y1,x2,y2):
    x1,y1,x2,y2=map(np.radians,(x1,y1,x2,y2)); h=np.sin((y2-y1)/2)**2+np.cos(y1)*np.cos(y2)*np.sin((x2-x1)/2)**2; return 6371*2*np.arcsin(np.sqrt(h))
stats={}
for h,(x,y,l) in fr.items():
    cx,cy=np.average(x[l],weights=mass[l]),np.average(y[l],weights=mass[l])
    b=(math.degrees(math.atan2(math.sin(math.radians(cx-c0[0]))*math.cos(math.radians(cy)),math.cos(math.radians(c0[1]))*math.sin(math.radians(cy))-math.sin(math.radians(c0[1]))*math.cos(math.radians(cy))*math.cos(math.radians(cx-c0[0]))))+360)%360
    cell=0.1; ix,iy=np.floor(x[l]/cell).astype(int),np.floor(y[l]/cell).astype(int)
    tt=pd.Series(mass[l]).groupby([ix,iy]).sum(); area=(cell*111320*math.cos(math.radians(cy)))*(cell*110574)
    ppm=tt.max()*1e6/44/area/356600*1e6
    stats[h]=dict(dist=float(km(c0[0],c0[1],cx,cy)),bearing=b,peak_ppm=float(ppm),far95=float(np.percentile(km(c0[0],c0[1],x[l],y[l]),95)),spread=float(np.sqrt(np.average(km(cx,cy,x[l],y[l])**2,weights=mass[l]))))
print(json.dumps(stats,indent=1)); print("burnedC kt",burnedC/1e3,"co2_72 kt",co2_72/1e3)
print(w[["wind_speed_10m","wind_direction_10m","wind_speed_100m","wind_direction_100m"]].describe().round(1))
# FORMIND fate
def fate(dead,burned,aet=1300,years=30,steps=12):
    k=min(1,10**(-1.4553+0.0014175*aet)/12); dtt=1/steps; air=[burned]; soil=[0]; dw=[dead]; fast=slow=0; ad=0
    for y in range(years):
        for _ in range(steps):
            dec=k*dead*dtt; dead-=dec; ad+=0.7*dec; fast+=0.985*0.3*dec; slow+=0.015*0.3*dec
            rf,rs=0.1*fast*dtt,0.001*slow*dtt; fast-=rf; slow-=rs; ad+=rf+rs
        air.append(burned+ad); soil.append(fast+slow); dw.append(dead)
    return np.array(air),np.array(soil),np.array(dw),k
fig,ax=plt.subplots(1,2,figsize=(10,4.1),gridspec_kw=dict(width_ratios=[1.25,1]))
a=ax[0]; gj=json.load(open(D+'01_sites/coastlines.geojson'))
for f in gj["features"]:
    g=f["geometry"]; polys=g["coordinates"] if g["type"]=="MultiPolygon" else [g["coordinates"]]
    for p in polys:
        r=np.array(p[0]); a.fill(r[:,0],r[:,1],color="#eeeeee",ec="#999999",lw=0.5,zorder=0)
cols={6:"#fdae61",24:"#f46d43",48:"#d73027",72:"#7f0000"}
for h,(x,y,l) in sorted(fr.items(),reverse=True):
    a.scatter(x[l],y[l],s=4,color=cols[h],alpha=0.6,label=f"{h} h",zorder=2)
a.scatter(site.lon,site.lat,s=0.3,color="#555555",alpha=0.15,zorder=1)
a.plot(*c0,marker="*",ms=12,color="k",zorder=3)
for nm,x,y in [("Palembang",104.76,-2.98),("Jambi",103.61,-1.61),("Pekanbaru",101.45,0.51),("Singapore",103.82,1.35),("Bangka",106.1,-2.13),("Bandar Lampung",105.26,-5.43),("Jakarta",106.85,-6.21)]:
    pass
allx=np.concatenate([v[0][v[2]] for v in fr.values()]); ally=np.concatenate([v[1][v[2]] for v in fr.values()])
a.set_xlim(min(allx.min(),c0[0])-1,max(allx.max(),c0[0])+1); a.set_ylim(min(ally.min(),c0[1])-1,max(ally.max(),c0[1])+1)
for nm,x,y in [("Palembang",104.76,-2.98),("Jambi",103.61,-1.61),("Pekanbaru",101.45,0.51),("Singapore",103.82,1.35),("Padang",100.35,-0.95),("Medan",98.67,3.59)]:
    if a.get_xlim()[0]<x<a.get_xlim()[1] and a.get_ylim()[0]<y<a.get_ylim()[1]:
        a.plot(x,y,"o",ms=3.5,color="k",zorder=4); a.text(x+0.1,y+0.1,nm,fontsize=8,zorder=4)
a.set_aspect("equal"); a.legend(title="after release",fontsize=8,title_fontsize=8,markerscale=3,loc="lower left")
a.set_title("(a) Where the burned CO$_2$ goes: OKI fire, 20–23 Sep 2019",fontsize=10,loc="left"); a.tick_params(labelsize=8)
a.set_xlabel("longitude",fontsize=8); a.set_ylabel("latitude",fontsize=8)
b=ax[1]; yrs=np.arange(31)
for lab,dead,burn,ls in [("Burn (32% burns at once)",0.68,0.32,"-"),("Break / Drown (decay only)",1.0,0.0,"--")]:
    air,soil,dw,k=fate(dead,burn); b.plot(yrs,100*air,ls,color="k",lw=2); b.plot(yrs,100*dw,ls,color="#999999",lw=1.5)
    b.plot(yrs,100*soil,ls,color="#8c510a",lw=1.2)
from matplotlib.lines import Line2D
b.set_xlabel("years after the event",fontsize=9); b.set_ylabel("% of the detected carbon",fontsize=9); b.set_ylim(0,100); b.grid(alpha=0.3)
l1=b.legend([Line2D([],[],color=c,lw=2) for c in ["k","#999999","#8c510a"]],["in the air","still dead wood","in the soil"],fontsize=7.5,loc="center right",title="where",title_fontsize=7.5)
b.add_artist(l1); b.legend([Line2D([],[],color="k",ls=x) for x in ["-","--"]],["Burn: 32% burns at once","Break, Drown: decay only"],fontsize=7.5,loc="upper right",bbox_to_anchor=(1,0.78))
kw=dict(fontsize=7.5,arrowprops=dict(arrowstyle="->",lw=0.8),bbox=dict(fc="white",ec="none",pad=1))
b.annotate("Burn: 41% in the air after 1 yr",xy=(1,41),xytext=(9,52),**kw); b.annotate("Break: 13% after 1 yr",xy=(1,13.3),xytext=(9,40),**kw); b.set_title(f"(b) When it reaches the air (FORMIND, k={k:.2f}/yr)",fontsize=10,loc="left"); b.tick_params(labelsize=8)
plt.tight_layout(); plt.savefig('figures/g_transport.png',dpi=220)
air,soil,dw,k=fate(0.68,0.32); air2,_,_,_=fate(1,0)
print("burn air y1,y5,y30",air[1],air[5],air[30],"break",air2[1],air2[5],air2[30],"half-life",math.log(2)/k)
