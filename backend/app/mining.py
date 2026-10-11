"""Disaster data mining: fetch historical event catalogues, mine them, link them to carbon.

Sources (all public, all real):
  * USGS FDSN event web service   -> earthquakes with magnitude and hypocentre depth
  * NASA EONET v3 (status=all)     -> wildfires, volcanoes, floods, storms, landslides
  * NASA FIRMS via Earth Engine    -> active-fire hotspots (sampled 1 km cells)

Mining (pure Python, no extra packages):
  * ST-DBSCAN: spatial (and optionally temporal) density clustering
  * Gutenberg-Richter: magnitude of completeness (max curvature + 0.2),
    b-value by Aki (1965) maximum likelihood with Shi & Bolt (1982) uncertainty
  * Distributions: magnitude, depth, monthly counts, inter-event times
  * Per-event features for ML (cluster size, distance to cluster centre, days into sequence, NN distance)
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import requests

from . import cache, config

UA = {"User-Agent": "NusaCarbon-Private-Technologies/0.6 (research data mining)"}
TYPES = ["earthquake", "fire", "volcano", "flood", "storm", "landslide"]
EONET_CAT = {"wildfires": "fire", "volcanoes": "volcano", "floods": "flood", "severeStorms": "storm", "landslides": "landslide"}
RADIUS_KM = {"volcano": 10, "fire": 5, "earthquake": 20, "flood": 15, "storm": 30, "landslide": 5}
MAX_EVENTS = 20000


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ------------------------------------------------------------------ sources

def usgs(bbox, start, end, min_mag) -> list[dict]:
    """USGS FDSN event service. Splits long windows so no request exceeds the 20,000-event cap."""
    out, s = [], date.fromisoformat(start)
    e_all = date.fromisoformat(end)
    step = timedelta(days=366 * 2)
    while s <= e_all:
        e = min(e_all, s + step)
        q = {"format": "geojson", "starttime": s.isoformat(), "endtime": (e + timedelta(days=1)).isoformat(),
             "minlongitude": bbox[0], "minlatitude": bbox[1], "maxlongitude": bbox[2], "maxlatitude": bbox[3],
             "minmagnitude": min_mag, "orderby": "time-asc", "limit": MAX_EVENTS}
        r = requests.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params=q, headers=UA, timeout=60)
        r.raise_for_status()
        for f in r.json().get("features", []):
            p, (lon, lat, dep) = f["properties"], f["geometry"]["coordinates"][:3]
            if p.get("mag") is None:
                continue
            out.append({"id": "usgs-" + f["id"], "type": "earthquake", "source": "USGS",
                        "time": _iso(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)),
                        "lon": round(lon, 4), "lat": round(lat, 4), "depth_km": round(dep or 0, 1),
                        "mag": round(p["mag"], 2), "mag_type": p.get("magType"), "place": p.get("place") or "",
                        "title": f"M{p['mag']:.1f} earthquake", "url": p.get("url"),
                        "felt": p.get("felt"), "tsunami": p.get("tsunami"), "sig": p.get("sig")})
        if len(out) >= MAX_EVENTS:
            break
        s = e + timedelta(days=1)
    return out[:MAX_EVENTS]


def eonet(bbox, start, end, cats: list[str]) -> list[dict]:
    if not cats:
        return []
    q = {"status": "all", "start": start, "end": end, "category": ",".join(cats),
         "bbox": f"{bbox[0]},{bbox[3]},{bbox[2]},{bbox[1]}", "limit": 5000}
    r = requests.get("https://eonet.gsfc.nasa.gov/api/v3/events", params=q, headers=UA, timeout=60)
    r.raise_for_status()
    out = []
    for ev in r.json().get("events", []):
        cat = (ev.get("categories") or [{}])[0].get("id")
        typ = EONET_CAT.get(cat)
        geos = ev.get("geometry") or []
        if not typ or not geos:
            continue
        g0 = geos[0]
        c = g0.get("coordinates")
        if g0.get("type") == "Polygon":
            ring = c[0]
            c = [sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)]
        mags = [g.get("magnitudeValue") for g in geos if g.get("magnitudeValue") is not None]
        last = geos[-1].get("date") or g0.get("date")
        out.append({"id": "eonet-" + ev["id"], "type": typ, "source": "NASA EONET", "time": g0.get("date"),
                    "end_time": last, "lon": round(c[0], 4), "lat": round(c[1], 4), "depth_km": None,
                    "mag": round(max(mags), 2) if mags else None, "mag_type": geos[0].get("magnitudeUnit"),
                    "place": ev.get("title", ""), "title": ev.get("title", ""),
                    "url": (ev.get("sources") or [{}])[0].get("url"), "observations": len(geos)})
    return out


def firms(bbox, start, end, limit: int = 4000) -> list[dict]:
    """FIRMS hotspots via Earth Engine: 1 km cells that burned in the window, with burn-day count and max brightness."""
    import ee
    from . import datasets as D, ee_client
    ee_client.require()
    region = ee.Geometry.Rectangle(bbox, None, False)
    col = ee.ImageCollection(D.FIRMS).filterDate(start, (date.fromisoformat(end) + timedelta(days=1)).isoformat()).select("T21")
    days = col.count().rename("days")
    t21 = col.max().rename("t21")
    first = col.map(lambda im: ee.Image.constant(ee.Number(im.get("system:time_start")).divide(86400000)).rename("d")
                    .updateMask(im.select("T21").mask()).toFloat()).min().rename("first")
    stack = days.addBands(t21).addBands(first).addBands(days.gt(0).rename("cls")).updateMask(days.gt(0))
    fc = stack.stratifiedSample(numPoints=limit, classBand="cls", region=region, scale=1000, seed=7,
                                geometries=True, tileScale=8, dropNulls=True)
    out = []
    for f in fc.getInfo().get("features", []):
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        t = datetime.fromtimestamp(p["first"] * 86400, timezone.utc)
        out.append({"id": f"firms-{lat:.3f}-{lon:.3f}", "type": "fire", "source": "NASA FIRMS",
                    "time": _iso(t), "lon": round(lon, 4), "lat": round(lat, 4), "depth_km": None,
                    "mag": int(p["days"]), "mag_type": "burn days", "brightness_k": round(p["t21"], 1),
                    "place": "", "title": f"Fire hotspot ({int(p['days'])} day{'s' if p['days'] > 1 else ''})", "url": None})
    return out


def fetch(q: dict) -> dict:
    """q: bbox, start, end, min_mag, types. Cached on disk per query."""
    key = {k: q.get(k) for k in ("bbox", "start", "end", "min_mag", "types", "fire_limit")}
    hit = cache.get("mining", key)
    if hit and not q.get("refresh"):
        return hit | {"cached": True}
    if config.SIMULATE_EE:
        from . import sim
        out = sim.mining_catalog(q)
        return cache.put("mining", key, out)
    bbox, start, end, types = q["bbox"], q["start"], q["end"], set(q.get("types") or ["earthquake"])
    events, sources = [], []

    def run(name, fn):
        t0 = time.time()
        try:
            got = fn()
            events.extend(got)
            sources.append({"name": name, "ok": True, "count": len(got), "seconds": round(time.time() - t0, 1)})
        except Exception as e:  # noqa: BLE001
            sources.append({"name": name, "ok": False, "count": 0, "error": str(e)[:240]})

    if "earthquake" in types:
        run("USGS earthquake catalogue", lambda: usgs(bbox, start, end, q.get("min_mag", 4.0)))
    cats = [c for c, t in EONET_CAT.items() if t in types and not (t == "fire" and "fire_hotspots" in types)]
    if cats:
        run("NASA EONET", lambda: eonet(bbox, start, end, cats))
    if "fire_hotspots" in types:
        run("NASA FIRMS (Earth Engine)", lambda: firms(bbox, start, end, int(q.get("fire_limit") or 4000)))
    events.sort(key=lambda e: e["time"] or "")
    out = {"query": key, "events": events[:MAX_EVENTS], "sources": sources, "fetched_at": _iso(datetime.now(timezone.utc)),
           "truncated": len(events) > MAX_EVENTS}
    if all(s["ok"] for s in sources):
        cache.put("mining", key, out)
    return out


# ------------------------------------------------------------------ mining

def _xy(events):
    lat0 = sum(e["lat"] for e in events) / max(1, len(events))
    k = math.cos(math.radians(lat0))
    return [(e["lon"] * 111.32 * k, e["lat"] * 110.57) for e in events]


def dbscan(events: list[dict], eps_km: float, min_pts: int, eps_days: float = 0) -> list[int]:
    """ST-DBSCAN on a grid index. Returns a label per event (-1 = noise)."""
    n = len(events)
    if not n:
        return []
    xy = _xy(events)
    tt = [(_parse(e["time"]).timestamp() / 86400) if e.get("time") else 0 for e in events]
    grid = defaultdict(list)
    for i, (x, y) in enumerate(xy):
        grid[(int(x // eps_km), int(y // eps_km))].append(i)
    e2 = eps_km * eps_km

    def nb(i):
        x, y = xy[i]
        gx, gy = int(x // eps_km), int(y // eps_km)
        out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if (xy[j][0] - x) ** 2 + (xy[j][1] - y) ** 2 <= e2 and (not eps_days or abs(tt[j] - tt[i]) <= eps_days):
                        out.append(j)
        return out

    labels = [None] * n
    c = -1
    for i in range(n):
        if labels[i] is not None:
            continue
        ns = nb(i)
        if len(ns) < min_pts:
            labels[i] = -1
            continue
        c += 1
        labels[i] = c
        seeds = [j for j in ns if j != i]
        k = 0
        while k < len(seeds):
            j = seeds[k]
            k += 1
            if labels[j] == -1:
                labels[j] = c
            if labels[j] is not None:
                continue
            labels[j] = c
            nj = nb(j)
            if len(nj) >= min_pts:
                seeds.extend(x for x in nj if labels[x] is None or labels[x] == -1)
    # renumber by size (0 = largest)
    size = defaultdict(int)
    for l in labels:
        if l >= 0:
            size[l] += 1
    order = {l: r for r, (l, _) in enumerate(sorted(size.items(), key=lambda x: -x[1]))}
    return [order[l] if l >= 0 else -1 for l in labels]


def gutenberg_richter(mags: list[float], dm: float = 0.1) -> dict | None:
    mags = [m for m in mags if m is not None]
    if len(mags) < 20:
        return None
    lo, hi = math.floor(min(mags) / dm) * dm, math.ceil(max(mags) / dm) * dm
    nb = int(round((hi - lo) / dm)) + 1
    hist = [0] * nb
    for m in mags:
        hist[min(nb - 1, int(round((m - lo) / dm)))] += 1
    bins = [round(lo + i * dm, 2) for i in range(nb)]
    cum = [sum(hist[i:]) for i in range(nb)]
    mc = round(bins[max(range(nb), key=lambda i: hist[i])] + 0.2, 2)       # maximum curvature + 0.2
    above = [m for m in mags if m >= mc - 1e-9]
    out = {"bins": bins, "counts": hist, "cumulative": cum, "mc": mc, "n_above_mc": len(above), "dm": dm}
    if len(above) >= 20:
        mean = sum(above) / len(above)
        b = math.log10(math.e) / (mean - (mc - dm / 2))
        var = sum((m - mean) ** 2 for m in above) / (len(above) * (len(above) - 1))
        sb = 2.3 * b * b * math.sqrt(var)
        a = math.log10(len(above)) + b * mc
        out |= {"b": round(b, 3), "b_sd": round(sb, 3), "a": round(a, 3),
                "fit": [{"m": bins[i], "n": round(10 ** (a - b * bins[i]), 2)} for i in range(nb) if bins[i] >= mc]}
    return out


def _hist(vals, edges):
    h = [0] * (len(edges) - 1)
    for v in vals:
        for i in range(len(edges) - 1):
            if edges[i] <= v < edges[i + 1] or (i == len(edges) - 2 and v == edges[-1]):
                h[i] += 1
                break
    return [{"lo": edges[i], "hi": edges[i + 1], "n": h[i]} for i in range(len(h))]


def mine(events: list[dict], eps_km: float = 25, min_pts: int = 8, eps_days: float = 0) -> dict:
    t0 = time.time()
    labels = dbscan(events, eps_km, min_pts, eps_days)
    for e, l in zip(events, labels):
        e["cluster"] = l
    by = defaultdict(list)
    for e in events:
        if e["cluster"] >= 0:
            by[e["cluster"]].append(e)
    clusters = []
    for cid, es in sorted(by.items()):
        ts = sorted(_parse(e["time"]) for e in es if e.get("time"))
        mags = [e["mag"] for e in es if e.get("mag") is not None]
        deps = [e["depth_km"] for e in es if e.get("depth_km") is not None]
        lon = sum(e["lon"] for e in es) / len(es)
        lat = sum(e["lat"] for e in es) / len(es)
        mainshock = max(es, key=lambda e: e.get("mag") or -9)
        gr = gutenberg_richter(mags) if len(mags) >= 30 else None
        clusters.append({
            "id": cid, "n": len(es), "lon": round(lon, 4), "lat": round(lat, 4),
            "bbox": [min(e["lon"] for e in es), min(e["lat"] for e in es), max(e["lon"] for e in es), max(e["lat"] for e in es)],
            "types": {t: sum(1 for e in es if e["type"] == t) for t in {e["type"] for e in es}},
            "mag_max": max(mags) if mags else None, "mag_mean": round(sum(mags) / len(mags), 2) if mags else None,
            "depth_mean": round(sum(deps) / len(deps), 1) if deps else None,
            "start": _iso(ts[0]) if ts else None, "end": _iso(ts[-1]) if ts else None,
            "days": round((ts[-1] - ts[0]).total_seconds() / 86400, 1) if len(ts) > 1 else 0,
            "mainshock": {k: mainshock.get(k) for k in ("id", "title", "time", "mag", "place")},
            "b": gr.get("b") if gr else None,
        })
    # per-event features (for ML)
    cen = {c["id"]: c for c in clusters}
    xy = _xy(events)
    grid = defaultdict(list)
    for i, (x, y) in enumerate(xy):
        grid[(int(x // 50), int(y // 50))].append(i)
    for i, e in enumerate(events):
        c = cen.get(e["cluster"])
        if c:
            k = math.cos(math.radians(c["lat"]))
            e["dist_centre_km"] = round(math.hypot((e["lon"] - c["lon"]) * 111.32 * k, (e["lat"] - c["lat"]) * 110.57), 1)
            e["days_into_seq"] = round((_parse(e["time"]) - _parse(c["start"])).total_seconds() / 86400, 2) if c["start"] else None
            e["cluster_size"] = c["n"]
        else:
            e["dist_centre_km"] = e["days_into_seq"] = None
            e["cluster_size"] = 0
        x, y = xy[i]
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((int(x // 50) + dx, int(y // 50) + dy), ()):
                    if j != i:
                        d = math.hypot(xy[j][0] - x, xy[j][1] - y)
                        best = d if best is None or d < best else best
        e["nn_km"] = round(best, 1) if best is not None else None

    quakes = [e for e in events if e["type"] == "earthquake"]
    mags = [e["mag"] for e in quakes if e.get("mag") is not None]
    deps = [e["depth_km"] for e in quakes if e.get("depth_km") is not None]
    months = defaultdict(lambda: defaultdict(int))
    for e in events:
        if e.get("time"):
            months[e["time"][:7]][e["type"]] += 1
    ts = sorted(_parse(e["time"]).timestamp() for e in quakes if e.get("time"))
    gaps = [(b - a) / 86400 for a, b in zip(ts, ts[1:])]
    return {
        "params": {"eps_km": eps_km, "min_pts": min_pts, "eps_days": eps_days, "algorithm": "ST-DBSCAN" if eps_days else "DBSCAN"},
        "labels": labels, "clusters": clusters,
        "n_clusters": len(clusters), "noise": sum(1 for l in labels if l < 0),
        "by_type": {t: sum(1 for e in events if e["type"] == t) for t in TYPES if any(e["type"] == t for e in events)},
        "gr": gutenberg_richter(mags),
        "depth_hist": _hist(deps, [0, 10, 20, 35, 50, 70, 100, 150, 200, 300, 450, 700]) if deps else [],
        "mag_hist": _hist(mags, [round(x * 0.5, 1) for x in range(int(min(mags) * 2) if mags else 0, int(max(mags) * 2) + 2)]) if mags else [],
        "monthly": [{"month": m, **dict(v), "total": sum(v.values())} for m, v in sorted(months.items())],
        "interevent_days": {"median": round(sorted(gaps)[len(gaps) // 2], 3) if gaps else None,
                            "mean": round(sum(gaps) / len(gaps), 3) if gaps else None},
        "seconds": round(time.time() - t0, 2),
    }


# ------------------------------------------------------------------ carbon link

def enrich(events: list[dict]) -> list[dict]:
    """Above-ground carbon on green land inside each event's impact radius (same chain as the live console)."""
    evs = [dict(e, radius_km=RADIUS_KM.get(e["type"], 10)) for e in events[:150]]
    if config.SIMULATE_EE:
        from . import sim
        return sim.mining_enrich(evs)
    from . import ee_client, live
    ee_client.require()
    live.enrich(evs)
    return [{"id": e["id"], "radius_km": e["radius_km"], "m": e.get("m")} for e in evs]


FEATURE_COLUMNS = ["id", "type", "source", "time", "lon", "lat", "depth_km", "mag", "mag_type", "place", "cluster", "cluster_size",
                   "dist_centre_km", "days_into_seq", "nn_km", "co2e_t", "green_ha", "trees_ha", "agbd_mg_ha", "soc_t_ha", "url"]
