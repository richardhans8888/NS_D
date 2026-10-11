"""Development-only stand-in for Earth Engine (NC_SIMULATE_EE=1).

Produces results with the same shape as geo.py so the interface can be built
and tested without network access. Every payload carries simulated=True and the
UI shows a banner. Never used unless the environment variable is set.
"""
from __future__ import annotations

import math
import random
import time
from datetime import date

from . import geo


def _rng(geom: dict) -> random.Random:
    c = geo.centroid(geom)
    return random.Random(int(abs(c[0] * 1000) + abs(c[1] * 1000)))


def _sub_polygon(geom: dict, rng: random.Random, frac: float) -> dict:
    ring = geo.rings(geom)[0]
    cx, cy = geo.centroid(geom)
    k = math.sqrt(frac)
    ox, oy = rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25)
    pts = [[cx + (x - cx) * k + ox * (x - cx), cy + (y - cy) * k + oy * (y - cy)] for x, y in ring]
    return {"type": "Polygon", "coordinates": [pts]}


def landcover_stats(geom: dict, start: str, end: str, with_patches: bool = True) -> dict:
    time.sleep(1.2)
    rng = _rng(geom)
    ha = geo.area_ha(geom)
    ring = geo.rings(geom)[0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    n = 7
    dx, dy = (x1 - x0) / n, (y1 - y0) / n
    weights = [("forest", .42), ("vegetated", .2), ("mangrove", .03), ("land", .3), ("water", .05)]
    cells = []
    for i in range(n):
        for j in range(n):
            r, acc, k = rng.random(), 0, "land"
            for key, w in weights:
                acc += w
                if r <= acc:
                    k = key
                    break
            cells.append((k, i, j))
    cell_ha = ha / (n * n)
    patches = []
    for idx, (k, i, j) in enumerate(cells):
        pad = 0.08
        g = {"type": "Polygon", "coordinates": [[[x0 + (i + pad) * dx, y0 + (j + pad) * dy], [x0 + (i + 1 - pad) * dx, y0 + (j + pad) * dy],
                                                 [x0 + (i + 1 - pad) * dx, y0 + (j + 1 - pad) * dy], [x0 + (i + pad) * dx, y0 + (j + 1 - pad) * dy],
                                                 [x0 + (i + pad) * dx, y0 + (j + pad) * dy]]]}
        patches.append({"id": f"p{idx}", "class": k, "green": k in geo.GREEN, "area_ha": round(cell_ha * rng.uniform(.6, .84), 2),
                        "geometry": g, "centroid": geo.centroid(g), "vertices": 4})
    classes = []
    for k, label, colour in geo.GROUPS:
        a = sum(p["area_ha"] for p in patches if p["class"] == k) * 1.15
        classes.append({"key": k, "label": label, "color": colour, "area_ha": round(a, 2), "pct": 0,
                        "patches": sum(1 for p in patches if p["class"] == k)})
    tot = sum(c["area_ha"] for c in classes) or 1
    for c in classes:
        c["pct"] = round(100 * c["area_ha"] / tot, 1)
    green_ha = sum(c["area_ha"] for c in classes if c["key"] in geo.GREEN)
    units = [p for p in patches if p["green"]]
    return {"classes": classes, "total_ha": round(tot, 2), "patches": patches, "patches_note": None,
            "green": {"area_ha": round(green_ha, 2), "pct": round(100 * green_ha / tot, 1), "units": len(units),
                      "units_outlined": len(units), "units_ha": round(sum(u["area_ha"] for u in units), 2),
                      "excluded_ha": round(tot - green_ha, 2)},
            "ndvi": round(rng.uniform(0.55, 0.8), 3), "ndwi": round(rng.uniform(-0.6, -0.3), 3),
            "n_dynamic_world": rng.randint(20, 60), "n_sentinel2": rng.randint(10, 35),
            "window": {"start": start, "end": end}, "scale_m": geo.scale_for(ha),
            "source": f"SIMULATED · Dynamic World ({start} → {end}) · ESA WorldCover 2021 v200", "simulated": True,
            "model": _dw_model(rng, classes, len(units), geo.scale_for(ha))}


def _dw_model(rng, classes, n_units, scale):
    share = {c["key"]: c["pct"] / 100 for c in classes}
    raw = {"water": share["water"] * .9, "trees": share["forest"] * .85 + share["mangrove"] * .5, "grass": share["vegetated"] * .25,
           "flooded_vegetation": share["mangrove"] * .4 + .01, "crops": share["vegetated"] * .45, "shrub_and_scrub": share["vegetated"] * .25 + .02,
           "built": share["land"] * .6, "bare": share["land"] * .3, "snow_and_ice": .002}
    tot = sum(raw.values()) or 1
    dw = {k: v / tot for k, v in raw.items()}
    dw["top1"] = rng.uniform(.62, .78)
    return geo.dw_model_summary(dw, rng.randint(20, 60), scale, n_units, max(scale, 20))


def plantation(geom: dict, lc: dict) -> dict:
    """Simulated plantation-type detection (same shape as models.plantation)."""
    from .models import TYPES
    time.sleep(1.1)
    rng = _rng(geom)
    units = [p for p in lc.get("patches", []) if p.get("green")]
    pick = {"forest": [6, 7, 2, 3, 4], "mangrove": [1], "vegetated": [8, 9, 3, 5]}
    tb = {t[0]: t for t in TYPES}
    out_units, area = [], {}
    for u in units:
        code = rng.choice(pick.get(u.get("class"), [9]))
        t = tb[code]
        out_units.append({"id": u["id"], "type": t[1], "label": t[2], "color": t[3], "share": round(rng.uniform(.58, .95), 2)})
        area[code] = area.get(code, 0) + u["area_ha"]
    tot = sum(area.values()) or 1
    base = {1: 160, 2: 70, 3: 55, 4: 95, 5: 60, 6: 240, 7: 120, 8: 8, 9: 25}
    rows = [{"code": c, "key": tb[c][1], "label": tb[c][2], "color": tb[c][3], "basis": tb[c][4], "area_ha": round(a, 2),
             "pct": round(100 * a / tot, 1), "confidence": round(rng.uniform(.62, .93), 2), "gedi_n": rng.randint(12, 400),
             "agbd_mean": round(base[c] * rng.uniform(.85, 1.15), 1)} for c, a in area.items()]
    rows.sort(key=lambda x: -x["area_ha"])
    return {"types": rows, "units": out_units, "dominant": rows[0] if rows else None, "simulated": True,
            "models_used": ["Global oil palm map 2019", "Natural Forests of the World 2020", "FDP rubber model", "FDP cocoa model"],
            "models_missing": [], "scale_m": 20, "thresholds": {"palm": .6, "rubber": .6, "cocoa": .6, "natural": .52},
            "rule": "Priority: mangrove > oil palm > rubber > cocoa > natural forest > other trees; "
                    "non-tree green split by the Dynamic World label (crops vs grass/shrub/wetland)."}


def random_forest(geom: dict, lc: dict) -> dict:
    """Simulated live Random Forest result (same shape as models.random_forest)."""
    from .models import FEATURES, FEATURE_LABELS, RF
    time.sleep(2.4)
    rng = _rng(geom)
    n = rng.randint(380, 900)
    n_test = int(n * .3)
    scatter = []
    for _ in range(min(n_test, 300)):
        y = max(2, rng.gauss(170, 85))
        scatter.append({"y": round(y, 1), "p": round(max(2, y * .78 + 35 + rng.gauss(0, 38)), 1)})
    ys, ps = [x["y"] for x in scatter], [x["p"] for x in scatter]
    my = sum(ys) / len(ys)
    sse = sum((a - b) ** 2 for a, b in zip(ys, ps)); sst = sum((a - my) ** 2 for a in ys)
    w = {"canopy": 22, "p_trees": 13, "VH": 12, "B11": 9, "ndmi": 8, "B12": 7, "elev": 6, "VV": 5, "nbr": 4, "ndvi": 4,
         "vh_vv": 3, "B8": 2.5, "slope": 1.8, "B4": 1.2, "B3": .8, "B2": .7}
    tot = sum(w.values())
    imp = sorted(({"key": k, "label": FEATURE_LABELS[k], "value": round(100 * v / tot, 1)} for k, v in w.items()), key=lambda x: -x["value"])
    cls = []
    co2 = 0
    for c in lc["classes"]:
        if c["key"] not in geo.GREEN:
            continue
        m = {"forest": 205, "mangrove": 150, "vegetated": 48}[c["key"]] * rng.uniform(.9, 1.1)
        v = m * c["area_ha"] * geo.CARBON_FRACTION * geo.CO2_PER_C
        co2 += v
        cls.append({"key": c["key"], "agbd_pred": round(m, 1), "agbd_sd": round(m * .35, 1), "area_ha": c["area_ha"], "co2e_t": round(v, 1)})
    rmse = math.sqrt(sse / len(ys))
    return {"ok": True, "simulated": True, "algorithm": "Random Forest regression (Earth Engine smileRandomForest)", "hyper": RF,
            "features": [{"key": k, "label": FEATURE_LABELS[k]} for k in FEATURES],
            "label": "GEDI L4A footprint AGBD (Mg/ha), quality-filtered", "image_window": {"start": "2025-10-10", "end": "2026-10-10"},
            "training_region": "project area", "n_train": n - n_test, "n_test": n_test,
            "metrics": {"r2": round(1 - sse / sst, 3), "rmse": round(rmse, 1), "rel_rmse_pct": round(100 * rmse / my, 1),
                        "bias": round(sum(b - a for a, b in zip(ys, ps)) / len(ys), 1), "mean_obs": round(my, 1)},
            "importance": imp, "scatter": scatter, "classes": cls, "co2e_t": round(co2, 1)}


def gedi_by_class(geom: dict, lc: dict) -> dict:
    time.sleep(1.6)
    rng = _rng(geom)
    base = {"forest": 240, "mangrove": 160, "vegetated": 45, "water": 5, "land": 20}
    acc = {}
    for i, c in enumerate(lc["classes"]):
        n = int(c["area_ha"] * rng.uniform(0.6, 1.4) * (1 if c["key"] != "water" else 0.1))
        m, sd, se = base[c["key"]] * rng.uniform(0.8, 1.2), base[c["key"]] * 0.45, base[c["key"]] * 0.3
        acc[i] = [m * n, (sd ** 2 + m ** 2) * n, se ** 2 * n, n]
    hist = [{"bin": j * 25, "count": int(400 * math.exp(-((j * 25 - 220) / 110) ** 2) * rng.uniform(0.7, 1.3))} for j in range(24)]
    return {"by_class": acc, "hist": hist, "months": 70, "source": "GEDI L4A footprints (simulated)"}


def timeseries(geom: dict, start: str, end: str, event: str | None = None) -> dict:
    rng = _rng(geom)
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    rows, y, m = [], s.year, s.month
    while (y, m) <= (e.year, e.month) and len(rows) < 48:
        season = math.sin((m - 3) / 12 * 2 * math.pi)
        cloudy = rng.random() < 0.25
        nd = 0.72 + 0.06 * season + rng.uniform(-0.03, 0.03)
        rows.append({"month": f"{y}-{m:02d}", "ndvi": None if cloudy else round(nd, 3),
                     "ndvi_raw": round(nd - (rng.uniform(0.1, 0.3) if cloudy else rng.uniform(0, 0.04)), 3),
                     "vv_db": round(-7.5 + rng.uniform(-0.4, 0.4), 2), "vh_db": round(-13.8 + rng.uniform(-0.5, 0.5), 2),
                     "rain_mm": round(max(0, 220 + 140 * -season + rng.uniform(-60, 60)), 1),
                     "temp_c": round(26.8 + 0.8 * season + rng.uniform(-0.3, 0.3), 2),
                     "n_s2": rng.randint(3, 7), "n_s2_clear": 0 if cloudy else rng.randint(1, 4), "n_s1": rng.randint(2, 5)})
        m = m + 1 if m < 12 else 1
        y = y + (1 if m == 1 else 0)
    clear = sum(1 for r in rows if r["ndvi"] is not None)
    return {"rows": rows, "months": len(rows), "clear_months": clear, "start": start, "end": end}


def disturbance(geom: dict, ha: float, baseline: dict, recent: dict) -> dict:
    rng = _rng(geom)
    nb, nr = 0.74, 0.74 - rng.uniform(0.12, 0.2)
    vb, vr = -13.6, -13.6 + rng.uniform(-0.5, 0.5)
    loss = [{"year": y, "ha": round(ha * rng.uniform(0, 0.004), 2)} for y in range(2015, 2025)]
    recent_loss = sum(x["ha"] for x in loss if x["year"] >= date.today().year - 3)
    return {"verdict": "apparent", "title": "Optical anomaly, radar stable",
            "message": "Greenness dropped but radar backscatter held steady. That pattern fits ash, haze, cloud or tide on "
                       "the optical sensor, not a loss of wood. No carbon change is flagged.",
            "rule": f"Rule-based screening v0: ΔNDVI ≤ {geo.DISTURB_NDVI} and ΔVH ≤ {geo.DISTURB_VH_DB} dB",
            "baseline": baseline, "recent": recent, "ndvi_base": nb, "ndvi_recent": nb - 0.02, "ndvi_recent_raw": round(nr, 3),
            "vh_base": vb, "vh_recent": round(vr, 2), "delta_ndvi": -0.02, "delta_ndvi_raw": round(nr - nb, 3),
            "delta_vh_db": round(vr - vb, 2),
            "scenes": {"s2_base": 9, "s2_recent": 3, "s2_recent_raw": 11, "s1_base": 5, "s1_recent": 5},
            "fire_pixel_days_12m": rng.randint(0, 4), "forest_loss_by_year": loss,
            "forest_loss_recent_ha": round(recent_loss, 2), "forest_loss_recent_pct": round(100 * recent_loss / ha, 2),
            "forest_loss_source": "UMD/hansen/global_forest_change_2024_v1_12"}


def soil_terrain(geom: dict) -> dict:
    rng = _rng(geom)
    base = rng.uniform(25, 45)
    depths = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"]
    return {"soil": {"soc_profile": [{"depth": d, "soc_g_kg": round(base * (0.72 ** i), 1)} for i, d in enumerate(depths)],
                     "ocs_0_30_t_ha": round(rng.uniform(45, 80), 1), "clay_pct": round(rng.uniform(25, 45), 1),
                     "sand_pct": round(rng.uniform(15, 35), 1), "ph": round(rng.uniform(4.6, 5.8), 1),
                     "source": "SIMULATED · SoilGrids 2.0"},
            "terrain": {"elev_mean": round(rng.uniform(20, 600), 1), "elev_min": 5.0, "elev_max": round(rng.uniform(600, 1400), 1),
                        "slope_mean": round(rng.uniform(2, 18), 1), "slope_min": 0.0, "slope_max": round(rng.uniform(25, 50), 1),
                        "source": "SIMULATED · Copernicus DEM"}}


def canopy(geom: dict) -> dict:
    rng = _rng(geom)
    return {"mean_m": round(rng.uniform(18, 28), 1), "p90_m": round(rng.uniform(30, 40), 1), "source": "SIMULATED · ETH canopy height"}


def live(region: str) -> dict:
    """Simulated live feed (development only). Real locations, invented readings."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    ago = lambda h: (now - timedelta(hours=h)).isoformat(timespec="seconds").replace("+00:00", "Z")  # noqa: E731
    E = [
        ("volcano", "Lewotobi Laki-laki volcano", "East Nusa Tenggara", 122.78, -8.54, 5, 3, "New Eruptive Activity", "Smithsonian GVP", 10, 412_000, 6_100, 3),
        ("volcano", "Semeru volcano", "East Java", 112.92, -8.11, 30, 2, "Ongoing Activity", "Smithsonian GVP", 10, 1_380_000, 14_900, 0),
        ("volcano", "Ibu volcano", "North Maluku", 127.63, 1.49, 52, 2, "Ongoing Activity", "GDACS", 10, 960_000, 11_200, 1),
        ("volcano", "Dukono volcano", "North Maluku", 127.88, 1.69, 70, 2, "Ongoing Activity", "Smithsonian GVP", 10, 1_120_000, 12_800, 0),
        ("earthquake", "M5.8 earthquake", "230 km NW of Tahuna, Sangihe", 125.19, 5.66, 41, 2, "M5.8", "BMKG", 20, 0, 0, 0),
        ("earthquake", "M5.1 earthquake", "125 km SE of Bitung, North Sulawesi", 126.03, 0.77, 21, 2, "M5.1", "BMKG", 20, 0, 0, 0),
        ("earthquake", "M4.7 earthquake", "Central Sulawesi", 121.4, -1.2, 9, 1, "M4.7", "USGS", 20, 2_950_000, 61_000, 0),
        ("fire", "Active fire cluster", "Ogan Komering Ilir, South Sumatra", 105.21, -3.38, 14, 3, "68 hotspots", "NASA FIRMS", 5, 188_000, 2_300, 68),
        ("fire", "Active fire cluster", "Pulang Pisau, Central Kalimantan", 114.15, -2.62, 14, 2, "27 hotspots", "NASA FIRMS", 5, 241_000, 3_900, 27),
        ("fire", "Active fire cluster", "Ketapang, West Kalimantan", 110.2, -1.95, 14, 2, "19 hotspots", "NASA FIRMS", 5, 205_000, 3_100, 19),
        ("flood", "Flood", "Demak, Central Java", 110.62, -6.89, 26, 2, "GDACS Orange", "GDACS", 15, 96_000, 900, 0),
        ("storm", "Tropical depression", "Arafura Sea", 136.5, -9.6, 18, 1, "35 kts", "NASA EONET", 30, 310_000, 4_200, 0),
        ("drought", "Rainfall deficit (drought)", "East Nusa Tenggara", 121.2, -9.4, 30, 2, "34% of normal rain", "CHIRPS (UCSB)", 25, 0, 0, 0),
        ("disturbance", "Forest disturbance alert", "Kapuas Hulu, West Kalimantan", 112.6, 0.9, 200, 2, "240 ha in 30 days", "RADD (WUR)", 8, 0, 0, 0),
        ("disturbance", "Forest disturbance alert", "Mimika, Central Papua", 136.9, -4.6, 260, 1, "62 ha in 30 days", "RADD (WUR)", 8, 0, 0, 0),
    ]
    events = [{"id": f"sim-{i}", "type": t, "title": ti, "place": pl, "lon": lo, "lat": la, "time": ago(h), "severity": sv,
               "magnitude": mg, "source": src, "source_url": "https://www.gdacs.org", "radius_km": r, "co2e_t": c,
               "forest_ha": fh, "fires_72h": fz, "detail": f"{src} · simulated"} for i, (t, ti, pl, lo, la, h, sv, mg, src, r, c, fh, fz) in enumerate(E)]
    from .live import detail_from_sums
    import random
    if region == "indonesia":
        from . import region as R
        events, _ = R.filter_events(events)
    for e in events:
        rng = random.Random(e["id"])
        area = math.pi * e["radius_km"] ** 2 * 100
        land = area * (0.35 if e["type"] in ("earthquake", "storm") else 0.92)
        fr = {"tree": rng.uniform(.25, .6), "mangrove": rng.uniform(0, .06), "shrub": rng.uniform(.03, .1), "grass": rng.uniform(.02, .08),
              "crop": rng.uniform(.05, .25), "wetland": rng.uniform(0, .05), "water": rng.uniform(.01, .05), "built": rng.uniform(.01, .06), "bare": rng.uniform(0, .03)}
        tot = sum(fr.values())
        p = {k: land * v / tot for k, v in fr.items()}
        green = sum(p[k] for k in ("tree", "mangrove", "shrub", "grass", "crop", "wetland"))
        mu = rng.uniform(90, 260) if e["type"] != "flood" else rng.uniform(40, 90)
        p |= {"area": area, "green": green, "l4b_ha": green * .93, "agb": mu * green * .93, "agb_se": mu * rng.uniform(.12, .22) * green * .93,
              "ch_x": rng.uniform(14, 31) * (p["tree"] + p["mangrove"]), "ch_ha": p["tree"] + p["mangrove"],
              "ocs": rng.uniform(38, 95) * land, "ocs_ha": land, "loss": p["tree"] * rng.uniform(.03, .2), "tc30": p["tree"] * 1.15,
              "rain_x": rng.uniform(40, 320) * land, "rain_ha": land, "elev_x": rng.uniform(5, 900) * land, "elev_ha": land}
        e["m"] = detail_from_sums(p, {"start": (now.date() - timedelta(days=40)).isoformat(), "end": (now.date() - timedelta(days=11)).isoformat(), "days": 30})
        e["m"]["fires_72h"] = e["fires_72h"]
        e["co2e_t"], e["forest_ha"] = e["m"]["co2e_t"], e["m"]["trees_ha"]
    by = {}
    for e in events:
        by[e["type"]] = by.get(e["type"], 0) + 1
    days = [{"date": (now.date() - timedelta(days=i)).isoformat(), "hotspots": n, "has_data": i > 0}
            for i, n in zip(range(7, -1, -1), [412, 538, 601, 487, 655, 702, 590, 0])]
    top = max(events, key=lambda e: e["co2e_t"])
    return {"region": region, "bbox": [94, -11.5, 141.5, 6.5], "updated_at": ago(0.05), "seconds": 0.1, "simulated": True,
            "carbon_ok": True,
            "summary": {"events": len(events), "by_type": by, "co2e_exposed_t": sum(e["co2e_t"] for e in events),
                        "forest_exposed_ha": sum(e["forest_ha"] for e in events), "hotspots_72h": 1779, "quakes_m5": 2,
                        "volcanoes": by["volcano"], "most_exposed": {k: top[k] for k in ("id", "title", "place", "co2e_t", "radius_km")}},
            "fire_days": days, "events": events, "layers": {},
            "sources": [{"name": n, "ok": True, "count": c} for n, c in (("BMKG", 2), ("USGS", 1), ("GDACS", 2), ("NASA EONET", 1), ("Smithsonian GVP", 3), ("NASA FIRMS", 3))],
            "note": "SIMULATED data for interface development."}


def weather(region: str) -> dict:
    """Simulated monsoon-like wind field (development only)."""
    import math as m
    w, s, e, n, step = 86.0, -18.0, 150.0, 14.0, 1.5
    nx, ny = int((e - w) / step) + 1, int((n - s) / step) + 1
    u, v, p, c = [], [], [], []
    for j in range(ny):
        for i in range(nx):
            lon, lat = w + i * step, s + j * step
            u.append(round(-6 * m.cos(m.radians(lat * 6)) + 2 * m.sin(lon / 9), 2))
            v.append(round(3 * m.sin(m.radians(lon * 4)) - lat / 8, 2))
            r = max(0.0, 3.5 * m.sin(lon / 5 + lat / 3) * m.cos(lat / 4) - 1.2)
            p.append(round(r, 2)); c.append(min(100, int(40 + 50 * r)))
    return {"region": region, "grid": {"lon0": w, "lat0": s, "dlon": step, "dlat": step, "nx": nx, "ny": ny, "u": u, "v": v, "p": p, "c": c},
            "valid_time": None, "model_run": None, "mean_wind_ms": 5.2, "raining_pct": 18.0, "source": "SIMULATED wind field"}


# ------------------------------------------------------------------ data mining (development only)

def mining_catalog(q: dict) -> dict:
    """A synthetic but physically shaped catalogue: Sunda-arc subduction quakes (Gutenberg-Richter b~1, slab depth
    increasing inland), aftershock sequences, plus fires, volcanoes and floods. Labelled SIMULATED."""
    from datetime import datetime, timedelta, timezone
    time.sleep(1.0)
    rng = random.Random(42)
    b = q["bbox"]
    t0 = datetime.fromisoformat(q["start"]).replace(tzinfo=timezone.utc)
    t1 = datetime.fromisoformat(q["end"]).replace(tzinfo=timezone.utc)
    span = (t1 - t0).total_seconds()
    types = set(q.get("types") or ["earthquake"])
    mmin = float(q.get("min_mag", 4.0))
    arc = [(95.0, 4.5), (97.5, 1.5), (100.0, -2.0), (102.5, -4.6), (105.5, -7.2), (110.0, -9.2), (115.0, -10.2), (120.0, -10.6),
           (124.0, -9.8), (127.0, -7.5), (129.5, -6.8), (126.5, 1.5), (122.5, 0.8), (128.0, 2.5)]
    ev = []

    def quake(lon, lat, t, m, dep, tag):
        if b[0] <= lon <= b[2] and b[1] <= lat <= b[3] and t0 <= t <= t1:
            ev.append({"id": f"sim-{tag}-{len(ev)}", "type": "earthquake", "source": "USGS (simulated)", "time": t.isoformat(timespec="seconds").replace("+00:00", "Z"),
                       "lon": round(lon, 4), "lat": round(lat, 4), "depth_km": round(dep, 1), "mag": round(m, 1), "mag_type": "mb",
                       "place": f"{abs(lat):.1f}°{'S' if lat < 0 else 'N'} {lon:.1f}°E", "title": f"M{m:.1f} earthquake", "url": None})

    def gr(lo):
        return min(8.6, lo - math.log10(1 - rng.random()) / 1.0)

    if "earthquake" in types:
        for _ in range(2200):
            k = rng.randrange(len(arc) - 1)
            f = rng.random()
            lon = arc[k][0] + (arc[k + 1][0] - arc[k][0]) * f
            lat = arc[k][1] + (arc[k + 1][1] - arc[k][1]) * f
            inland = rng.random() ** 1.6 * 2.4
            nx, ny = (arc[k + 1][1] - arc[k][1]), -(arc[k + 1][0] - arc[k][0])
            L = math.hypot(nx, ny) or 1
            lon += -nx / L * inland + rng.gauss(0, .25); lat += -ny / L * inland + rng.gauss(0, .25)
            dep = max(3, 12 + inland * 75 + rng.gauss(0, 12))
            quake(lon, lat, t0 + timedelta(seconds=rng.random() * span), gr(mmin), dep, "bg")
        for _ in range(7):   # aftershock sequences (Omori-like decay)
            k = rng.randrange(len(arc) - 1)
            lon, lat = arc[k][0] + rng.uniform(-.5, .5), arc[k][1] + rng.uniform(-.5, .5)
            ts = t0 + timedelta(seconds=rng.random() * span * .9)
            mm = rng.uniform(6.3, 7.8)
            dep0 = rng.uniform(10, 45)
            quake(lon, lat, ts, mm, dep0, "ms")
            for _ in range(int(10 ** (mm - 5.2))):
                dt = (rng.random() ** 3) * 120
                quake(lon + rng.gauss(0, .35), lat + rng.gauss(0, .3), ts + timedelta(days=dt), gr(mmin), max(2, dep0 + rng.gauss(0, 8)), "as")
    others = [("fire", 8, [(113.8, -2.3), (104.8, -3.2), (110.3, -1.6), (101.4, 0.6)], 40, "burn days"),
              ("volcano", 1, [(110.44, -7.54), (112.92, -8.11), (122.78, -8.54), (127.63, 1.49), (98.39, 3.17)], 6, None),
              ("flood", 3, [(110.6, -6.9), (106.8, -6.2), (113.4, -7.3), (119.4, -5.1)], 10, None),
              ("storm", 4, [(124, -12), (115, -13), (135, -10)], 5, "kts")]
    for typ, sd, centres, n, unit in others:
        want = typ in types or (typ == "fire" and "fire_hotspots" in types)
        if not want:
            continue
        for c in centres:
            for _ in range(n * (12 if typ == "fire" and "fire_hotspots" in types else 1)):
                lon, lat = c[0] + rng.gauss(0, .3 * sd / 3), c[1] + rng.gauss(0, .3 * sd / 3)
                if not (b[0] <= lon <= b[2] and b[1] <= lat <= b[3]):
                    continue
                t = t0 + timedelta(seconds=rng.random() * span)
                if typ == "fire":   # fire season
                    t = t.replace(month=rng.choice([8, 9, 10]), day=rng.randint(1, 28))
                    if not (t0 <= t <= t1):
                        continue
                ev.append({"id": f"sim-{typ}-{len(ev)}", "type": typ, "source": "NASA (simulated)", "time": t.isoformat(timespec="seconds").replace("+00:00", "Z"),
                           "lon": round(lon, 4), "lat": round(lat, 4), "depth_km": None,
                           "mag": rng.randint(1, 9) if typ == "fire" else (rng.randint(35, 90) if typ == "storm" else None), "mag_type": unit,
                           "place": f"{abs(lat):.1f}°{'S' if lat < 0 else 'N'} {lon:.1f}°E", "title": f"{typ.capitalize()} (simulated)", "url": None})
    ev.sort(key=lambda e: e["time"])
    return {"query": {k: q.get(k) for k in ("bbox", "start", "end", "min_mag", "types")}, "events": ev, "simulated": True,
            "sources": [{"name": "USGS earthquake catalogue (simulated)", "ok": True, "count": sum(1 for e in ev if e["type"] == "earthquake"), "seconds": 0.4},
                        {"name": "NASA EONET / FIRMS (simulated)", "ok": True, "count": sum(1 for e in ev if e["type"] != "earthquake"), "seconds": 0.6}],
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "truncated": False}


def mining_enrich(evs: list[dict]) -> list[dict]:
    from .live import detail_from_sums
    time.sleep(1.0)
    out = []
    for e in evs:
        rng = random.Random(e["id"])
        area = math.pi * e["radius_km"] ** 2 * 100
        land = area * rng.uniform(.1, .95)
        green = land * rng.uniform(.4, .9)
        mu = rng.uniform(40, 260)
        p = {"area": area, "tree": green * .6, "mangrove": green * .03, "shrub": green * .1, "grass": green * .07, "crop": green * .2,
             "water": land * .03, "built": land * .04, "green": green, "l4b_ha": green * .9, "agb": mu * green * .9,
             "agb_se": mu * .18 * green * .9, "ch_x": rng.uniform(12, 30) * green * .63, "ch_ha": green * .63,
             "ocs": rng.uniform(35, 110) * land, "ocs_ha": land, "loss": green * rng.uniform(0, .15), "tc30": green * .7,
             "rain_x": rng.uniform(50, 300) * land, "rain_ha": land, "elev_x": rng.uniform(5, 1200) * land, "elev_ha": land}
        out.append({"id": e["id"], "radius_km": e["radius_km"], "m": detail_from_sums(p)})
    return out


def area_data(bbox, grid_n, y0, y1, sc) -> dict:
    """Simulated area extraction (same shape as areadata.extract)."""
    from . import areadata as A
    time.sleep(1.4)
    rng = random.Random(int(abs(bbox[0] * 100 + bbox[1] * 1000)))
    ha = A.area_ha(bbox)
    fr = {"tree": rng.uniform(.3, .6), "shrub": .05, "grass": .04, "crop": rng.uniform(.1, .25), "built": .03, "bare": .01, "water": .04, "wetland": .02, "mangrove": .02, "moss": 0}
    t = sum(fr.values())
    S = {k: ha * v / t for k, v in fr.items()}
    green = sum(S[k] for k in ("tree", "shrub", "grass", "crop", "wetland", "mangrove", "moss"))
    mu = rng.uniform(110, 230)
    S |= {"area": ha, "green": green, "tc30": S["tree"] * 1.3, "loss_all": S["tree"] * .28, "loss_15": S["tree"] * .12, "gain": S["tree"] * .02,
          "tc_now": S["tree"] * 1.02, "water_perm": S["water"] * .8, "water_max": S["water"] * 1.6, "l4b_ha": green * .93,
          "agb": mu * green * .93, "agb_se": mu * .17 * green * .93, "ocs_t": rng.uniform(45, 95) * ha * .95, "ocs_ha": ha * .95}
    o = {"sum": S, "tc": {"tc": rng.uniform(45, 75)}, "ch": {"ch_mean": rng.uniform(14, 26), "ch_min": 0, "ch_max": rng.uniform(38, 50), "ch_p90": rng.uniform(25, 34)},
         "dem": {"elev_mean": rng.uniform(20, 600), "elev_min": 0, "elev_max": rng.uniform(800, 2500), "slope_mean": rng.uniform(2, 14), "slope_p90": rng.uniform(15, 30)},
         "occ": {"occ": rng.uniform(1, 6)}, "l4a": {"n": int(ha / 40), "s": int(ha / 40) * mu * 1.05},
         "clim": {"rain": rng.uniform(1900, 3200), "t2m": rng.uniform(24, 27.5), "ndvi": rng.uniform(.55, .78)}, "fire": {"fire": int(ha / 900)}}
    summary = A._summary_rows(o, y1, sc)
    profile = []
    for i, d in enumerate(A.DEPTHS):
        top, bot = int(d.split("-")[0]), int(d.split("-")[1].replace("cm", ""))
        profile.append({"depth": d, "top_cm": top, "bottom_cm": bot, "soc": round(42 * math.exp(-i / 2.2) + 4, 2), "ocd": round(38 * math.exp(-i / 2.4) + 3, 2),
                        "bdod": round(1.05 + .06 * i, 3), "clay": round(38 + 2.5 * i, 2), "silt": round(26 - i, 2), "sand": round(36 - 1.5 * i, 2),
                        "phh2o": round(4.6 + .08 * i, 2), "nitrogen": round(2.4 * math.exp(-i / 2) + .2, 3), "cec": round(18 - 1.6 * i, 2)})
    series = []
    for y in range(y0, y1 + 1):
        series.append({"year": y, "forest_loss_ha": round(S["loss_all"] / 24 * rng.uniform(.3, 2.2), 1) if y <= 2024 else None,
                       "fire_pixel_days": int(rng.uniform(0, 1) ** 2 * ha / 400 * (3 if y in (2015, 2019, 2023) else 1)),
                       "rain_mm": round(rng.uniform(1700, 3400), 1), "ndvi": round(rng.uniform(.6, .76), 4), "t2m_c": round(25 + (y - 2001) * .025 + rng.gauss(0, .2), 2)})
    grid = []
    for c in A.cells(bbox, grid_n):
        w, s, e, n = c["bbox"]
        a = A.area_ha(c["bbox"])
        gf = max(0, min(1, rng.gauss(.75, .2)))
        m = max(0, rng.gauss(mu, 50))
        grid.append({"cell": c["cell"], "row": c["row"], "col": c["col"], "lon": round((w + e) / 2, 5), "lat": round((s + n) / 2, 5),
                     "west": round(w, 5), "south": round(s, 5), "east": round(e, 5), "north": round(n, 5), "area_ha": round(a, 1),
                     "green_frac": round(gf, 4), "tree_frac": round(gf * rng.uniform(.4, .9), 4), "crop_frac": round((1 - gf) * .5, 4), "built_frac": round((1 - gf) * .2, 4),
                     "water_frac": round((1 - gf) * .3, 4), "loss_frac": round(rng.uniform(0, .3), 4), "loss15_frac": round(rng.uniform(0, .15), 4),
                     "treecover2000": round(rng.uniform(20, 90), 3), "canopy_m": round(rng.uniform(8, 30), 3), "agbd_l4b": round(m, 3), "agbd_se": round(m * .17, 3),
                     "soc_t_ha": round(rng.uniform(40, 110), 3), "clay_pct": round(rng.uniform(20, 50), 3), "ph": round(rng.uniform(4.3, 6), 3),
                     "elev_m": round(rng.uniform(5, 900), 3), "slope_deg": round(rng.uniform(0, 25), 3), "water_occ": round(rng.uniform(0, 10), 3),
                     "rain_mm_yr": round(rng.uniform(1800, 3300), 3), "ndvi": round(rng.uniform(.4, .85), 3),
                     "co2e_t": round(m * a * gf * A.CF * A.C2, 1), "fire_pixel_days": int(rng.uniform(0, 1) ** 3 * 40)})
    return {"bbox": bbox, "area_ha": round(ha, 1), "scale_m": sc, "grid_n": grid_n, "years": [y0, y1], "summary": summary, "profile": profile,
            "series": series, "grid": grid, "soil_vars": [{"key": k, "label": l, "unit": u} for k, l, u, _ in A.SOIL], "errors": {},
            "sources": {k: (v or "UMD/hansen/global_forest_change_2024_v1_12") for k, v in A.SOURCES.items()}, "simulated": True}


def status_raw(geom: dict) -> dict:
    """Simulated raw status signals (same shape as status._ee)."""
    rng = _rng(geom)
    ha = geo.area_ha(geom)
    time.sleep(0.8)
    return {"fire": {"d3": rng.choice([0, 0, 2, 5]), "d7": rng.choice([0, 3, 9]), "near7": rng.randint(0, 25)},
            "rain": {"r30": {"mm": rng.uniform(40, 260), "norm": 210}, "r90": {"mm": rng.uniform(250, 700), "norm": 640}, "last": "2026-09-30"},
            "flood": {"scenes": 3, "water_ha": ha * .08, "unusual_ha": ha * rng.uniform(0, .05), "last": "2026-10-08"},
            "green": {"now": rng.uniform(5200, 7600), "base": 7100, "date": "2026-09-29"},
            "forest": {"d30": rng.uniform(0, 12), "d90": rng.uniform(5, 40), "n_images": 2}}


def _inside(pt, ring) -> bool:
    x, y, ins = pt[0], pt[1], False
    for i in range(len(ring) - 1):
        (x1, y1), (x2, y2) = ring[i][:2], ring[i + 1][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            ins = not ins
    return ins


def change(geom: dict, event: dict | None = None) -> dict:
    """Simulated before/after change map (same shape as change.run)."""
    from . import change as C
    time.sleep(1.6)
    rng = _rng(geom)
    ring = geo.rings(geom)[0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    ha = geo.area_ha(geom)
    w = C.windows(event)
    kind = (event or {}).get("type")
    weights = {"fire": [6, 0, 2, 2, 1], "flood": [0, 7, 1, 2, 1], "storm": [0, 2, 6, 3, 1], "drought": [0, 0, 1, 7, 1],
               "volcano": [1, 0, 3, 5, 1], "disturbance": [0, 0, 7, 2, 1]}.get(kind, [2, 2, 3, 4, 3])
    feats, sums = [], {c[0]: [0.0, 0.0, 0.0] for c in C.CLASSES}
    span = min(max(xs) - min(xs), max(ys) - min(ys))
    tries = 0
    while len(feats) < 14 and tries < 400:
        tries += 1
        p = (rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)))
        if not _inside(p, ring):
            continue
        code = rng.choices([1, 2, 3, 4, 5], weights)[0]
        r = span * rng.uniform(0.02, 0.07)
        n = 9
        pts = [[p[0] + r * rng.uniform(0.6, 1.25) * math.cos(2 * math.pi * k / n),
                p[1] + r * rng.uniform(0.6, 1.25) * math.sin(2 * math.pi * k / n)] for k in range(n)]
        pts.append(pts[0])
        a = geo.area_ha({"type": "Polygon", "coordinates": [pts]})
        agbd = rng.uniform(60, 260)
        co2 = a * agbd * C.CO2_FACTOR
        sums[code][0] += a
        sums[code][1] += co2
        sums[code][2] += co2 * 0.12
        feats.append({"geometry": {"type": "Polygon", "coordinates": [pts]}, "properties": {"cls": code, "ha": a, "co2": co2}})
    stable = max(ha - sum(s[0] for s in sums.values()), 0)
    r = {"grouped": [{"cls": k, "sum": v} for k, v in sums.items()] + [{"cls": 0, "sum": [stable, 0, 0]}],
         "green_ha": ha * 0.7, "d_ndvi": round(rng.uniform(-0.09, -0.02), 3), "dnbr": round(rng.uniform(0.01, 0.12), 3),
         "n": {"s2_before": rng.randint(4, 14), "s2_after": rng.randint(2, 9), "s1_before": rng.randint(8, 16), "s1_after": rng.randint(5, 12)}}
    feats.sort(key=lambda f: -f["properties"]["co2"])
    return C.assemble(r, feats, w, ha, 20, {"change": None, "before": None, "after": None}, simulated=True)


def trees(geom: dict) -> dict:
    """Simulated tree count (same shape as trees.count)."""
    from . import trees as T
    rng = _rng(geom)
    plots = []
    for _ in range(T.N_PLOTS):
        n_tot, p = 0, {}
        for lo in T.H_BINS:
            mu = max(0.0, 60 * math.exp(-((lo - 22) ** 2) / 120)) * rng.uniform(0.6, 1.4)
            p[f"b{lo}"] = int(mu)
            n_tot += int(mu)
        p["n"] = n_tot
        plots.append(p)
    return T.summarise(plots, rng.uniform(18, 27), geo.area_ha(geom) * 0.42, simulated=True)


def cnn_status() -> dict:
    """Simulated CNN status: the shape the app shows once train-cnn.sh has run (numbers are illustrative)."""
    from ml.info import static_architecture
    from ml import config as MC
    per = [("water", .97, .95), ("trees", .93, .95), ("grass", .58, .49), ("flooded_vegetation", .44, .38), ("crops", .79, .74),
           ("shrub_and_scrub", .55, .61), ("built", .88, .84), ("bare", .62, .57), ("snow_and_ice", None, None)]
    pc = [{"class": k, "precision": p, "recall": r, "f1": round(2 * p * r / (p + r), 3) if p else None, "support_px": 0 if p is None else 100000}
          for k, p, r in per]
    test = {"overall_accuracy": 0.861, "kappa": 0.794, "miou": 0.612, "per_class": pc, "agbd_rmse": 71.4, "agbd_bias": -6.2, "agbd_r2": 0.48, "agbd_n": 18342}
    rows = [
        {"variant": "fp32", "dtype": "float32", "size_mb": 13.36, "latency_ms_1thread": 96.0, "oa": .861, "miou": .612, "kappa": .794, "agbd_rmse": 71.4, "agbd_r2": .48, "size_x": 1.0, "speedup_x": 1.0, "d_miou": 0, "d_co2e_pct": 0, "device": "cpu"},
        {"variant": "fp16", "dtype": "float16 on MPS", "size_mb": 6.68, "latency_ms_1thread": 11.2, "oa": .861, "miou": .612, "kappa": .794, "agbd_rmse": 71.4, "agbd_r2": .48, "size_x": 2.0, "speedup_x": None, "d_miou": 0, "d_co2e_pct": -0.02, "device": "mps"},
        {"variant": "int8_dynamic", "dtype": "qint8 (Linear only)", "size_mb": 13.36, "latency_ms_1thread": 95.1, "oa": .861, "miou": .612, "kappa": .794, "agbd_rmse": 71.4, "agbd_r2": .48, "size_x": 1.0, "speedup_x": 1.01, "d_miou": 0, "d_co2e_pct": 0, "device": "cpu"},
        {"variant": "int8_static", "dtype": "qint8 / quint8 · qnnpack", "size_mb": 3.41, "latency_ms_1thread": 27.9, "oa": .855, "miou": .601, "kappa": .786, "agbd_rmse": 73.0, "agbd_r2": .46, "size_x": 3.92, "speedup_x": 3.44, "d_miou": -.011, "d_co2e_pct": 1.4, "device": "cpu"},
        {"variant": "int8_qat", "dtype": "qint8 / quint8 · qnnpack · QAT 3 ep", "size_mb": 3.41, "latency_ms_1thread": 28.3, "oa": .859, "miou": .609, "kappa": .791, "agbd_rmse": 71.9, "agbd_r2": .47, "size_x": 3.92, "speedup_x": 3.39, "d_miou": -.003, "d_co2e_pct": 0.4, "device": "cpu"},
    ]
    return {"trained": True, "simulated": True, "torch": "2.9.1 (simulated)", "torch_installed": True,
            "variants": ["fp32", "int8_static", "int8_qat"], "variant": "int8_static",
            "metrics": {"epochs": 40, "params": 3326410, "n": {"train": 300, "val": 60, "test": 60}, "device": "mps",
                        "val": test, "test": test, "regions": {k: v[1] for k, v in MC.REGIONS.items()},
                        "history": [{"epoch": e, "loss": round(1.9 * 0.93 ** e + 0.35, 3), "val_miou": round(0.62 - 0.4 * 0.9 ** e, 3)} for e in range(1, 41)]},
            "quantization": {"engine": "qnnpack", "torch": "2.9.1", "cpu": "arm64", "test_patches": 60, "rows": rows},
            "architecture": static_architecture(), "classes": MC.CLASSES, "class_colors": MC.CLASS_COLORS, "channels": MC.CHANNELS}


def cnn_predict(geom: dict) -> dict:
    """Simulated U-Net prediction with a real overlay image (needs numpy)."""
    from ml import config as MC
    time.sleep(1.1)
    rng = _rng(geom)
    ring = geo.rings(geom)[0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    ha = geo.area_ha(geom)
    shares = [0.04, 0.46, 0.08, 0.02, 0.22, 0.1, 0.03, 0.05, 0.0]
    out = {"ok": True, "simulated": True, "variant": "int8_static", "mode": "wall-to-wall", "tiles": 6, "pixels": int(ha * 100),
           "classes": [{"key": k, "label": k.replace("_", " ").capitalize(), "color": MC.CLASS_COLORS[i], "area_ha": round(ha * s, 2), "pct": round(100 * s, 2)}
                       for i, (k, s) in enumerate(zip(MC.CLASSES, shares))],
           "green_ha": round(ha * 0.88, 2), "agbd_mean": round(rng.uniform(150, 230), 1), "agreement_dw_pct": round(rng.uniform(82, 90), 1),
           "mean_confidence": round(rng.uniform(0.74, 0.86), 3), "window": ["2025-10-11", "2026-10-12"], "overlays": [],
           "timing": {"fetch_s": 3.4, "inference_ms_per_tile": 41.0, "total_s": 4.1}, "gedi_check": {"n": 212, "rmse": 68.3, "bias": -4.1}}
    out["co2e_t"] = round(out["agbd_mean"] * out["green_ha"] * 0.47 * 44 / 12, 1)
    try:
        import numpy as np
        from ml.infer import _inside_mask, colorize, png_rgba
        w, s_, e, n = min(xs), min(ys), max(xs), max(ys)
        N = 160
        lons, lats = np.linspace(w, e, N), np.linspace(n, s_, N)
        yy, xx = np.mgrid[0:N, 0:N]
        cls = np.full((N, N), 4)
        for _ in range(9):
            cx, cy, r = rng.uniform(0, N), rng.uniform(0, N), rng.uniform(12, 38)
            cls[(xx - cx) ** 2 + (yy - cy) ** 2 < r * r] = rng.choice([1, 1, 1, 5, 2])
        cls[(xx + yy * 0.3) < rng.uniform(8, 20)] = 0
        out["overlays"] = [{"bounds": [w, s_, e, n], "png": png_rgba(colorize(cls, _inside_mask(ring, lons, lats)))}]
    except ImportError:
        pass
    return out
