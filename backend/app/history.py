"""Disaster history for any date range: the calendar on the home page.

Live feeds only show the last few days. For a past window this module combines:
  * real archives that accept a date range: USGS (FDSN event query), GDACS (event search API), NASA EONET (status=all);
  * Earth Engine for exactly that window: NASA FIRMS fire clusters, RADD forest-disturbance alerts, CHIRPS rainfall deficit;
  * NusaCarbon's own archive: every live snapshot is stored month by month (on disk and in the database), so feeds that
    keep no history of their own (BMKG, MAGMA, PetaBencana, GVP, BMKG warnings) can still be browsed later.
Carbon per event is the same stock-at-risk chain as the live feed.
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone

import ee
import requests

from . import config, datasets as D, ee_client
from . import live as L

MAX_DAYS = 366
EARLIEST = date(2015, 1, 1)
ARCHIVE_DIR = config.CACHE_DIR / "event-archive"
JSON_HDR = {"User-Agent": L.BROWSER["User-Agent"], "Accept": "application/json"}
BUDGET_S = 240

_lock = threading.Lock()
_cache: dict = {}
_building: dict = {}


# ------------------------------------------------------------------ own archive (month buckets)

def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield f"{y:04d}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def archive(events: list[dict]) -> None:
    """Keep every live event (with its carbon readout) in month files and in the database."""
    by: dict = {}
    for e in events:
        t = e.get("time") or ""
        if len(t) >= 7:
            by.setdefault(t[:7], {})[e["id"]] = e
    with _lock:
        for mon, evs in by.items():
            p = ARCHIVE_DIR / f"{mon}.json"
            try:
                old = json.loads(p.read_text()) if p.exists() else {}
            except (OSError, json.JSONDecodeError):
                old = {}
            old.update(evs)
            try:
                ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(old))
            except OSError:
                pass
            if config.DATABASE_URL:
                try:
                    from .db import kv_get, kv_set
                    db_old = kv_get(f"archive:{mon}")[0] or {}
                    db_old.update(evs)
                    kv_set(f"archive:{mon}", db_old)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()


def archived(box, start: date, end: date) -> list[dict]:
    out: dict = {}
    a, b = start.isoformat(), end.isoformat()
    for mon in _months(start, end):
        got: dict = {}
        p = ARCHIVE_DIR / f"{mon}.json"
        if p.exists():
            try:
                got.update(json.loads(p.read_text()))
            except (OSError, json.JSONDecodeError):
                pass
        if config.DATABASE_URL:
            try:
                from .db import kv_get
                got.update(kv_get(f"archive:{mon}")[0] or {})
            except Exception:  # noqa: BLE001
                pass
        for e in got.values():
            if a <= (e.get("time") or "")[:10] <= b and L._in(box, e["lon"], e["lat"]):
                out[e["id"]] = dict(e)
    return list(out.values())


# ------------------------------------------------------------------ web archives with a date range

def _json(url: str, timeout: int = 40):
    for i in range(2):                               # one retry on a dropped connection
        try:
            r = requests.get(url, headers=JSON_HDR, timeout=timeout)
            break
        except requests.ConnectionError:
            if i:
                raise
            time.sleep(2)
    r.raise_for_status()
    return r.json()


def _usgs_chunk(box, mm, a: date, b: date) -> list:
    """One window of the FDSN query. The service is slow (15-30 s) and sometimes answers 502/504: retry."""
    url = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&limit=300"
           f"&starttime={a}&endtime={b + timedelta(days=1)}&minmagnitude={mm}"
           f"&minlongitude={box[0]}&minlatitude={box[1]}&maxlongitude={box[2]}&maxlatitude={box[3]}")
    err = None
    for i in range(3):
        try:
            return _json(url, timeout=75).get("features", [])
        except requests.RequestException as e:
            err = e
            time.sleep(2 + 3 * i)
    raise err


def usgs(box, start: date, end: date) -> list[dict]:
    mm = 4.5 if box == L.REGIONS["indonesia"] else 5.5
    chunks, a = [], start
    while a <= end:                                  # month-sized pieces, fetched four at a time
        b = min(end, a + timedelta(days=30))
        chunks.append((a, b))
        a = b + timedelta(days=1)
    feats, errs = [], []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in [ex.submit(_usgs_chunk, box, mm, a, b) for a, b in chunks]:
            try:
                feats += fut.result()
            except Exception as e:  # noqa: BLE001
                errs.append(e)
    if errs and not feats:
        raise errs[0]
    j = {"features": feats}
    out = []
    for f in j.get("features", []):
        lon, lat, depth = f["geometry"]["coordinates"]
        p = f["properties"]
        mag = p.get("mag") or 0
        alert = p.get("alert")
        out.append(L._ev(id=f"usgs-{f['id']}", type="earthquake", title=f"M{mag:.1f} earthquake", place=p.get("place") or "",
                         lon=lon, lat=lat, time=L._iso(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)),
                         magnitude=f"M{mag:.1f}", severity=3 if mag >= 6.5 or alert in ("orange", "red") else 2 if mag >= 5.5 else 1,
                         detail=f"Depth {depth or 0:.0f} km" + (" · tsunami flag" if p.get("tsunami") else ""),
                         source="USGS", source_url=p.get("url") or "https://earthquake.usgs.gov"))
    return out


def gdacs(box, start: date, end: date) -> list[dict]:
    out = []
    for page in range(1, 6):
        j = _json("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?eventlist=FL;VO;TC;DR;WF"
                  f"&fromDate={start}&toDate={end}&alertlevel=Green;Orange;Red&pagenumber={page}")
        feats = j.get("features") or []
        for f in feats:
            p = f.get("properties") or {}
            typ = L.GDACS_TYPES.get(p.get("eventtype"))
            try:
                lon, lat = (float(x) for x in f["geometry"]["coordinates"][:2])
            except (KeyError, TypeError, ValueError):
                continue
            if not typ or not L._in(box, lon, lat):
                continue
            name = p.get("eventname") or ""
            title = {"volcano": f"{name} volcano", "storm": f"Tropical cyclone {name}", "flood": "Flood",
                     "drought": "Drought", "fire": "Wildfire"}[typ] if name else (p.get("name") or typ.title())
            lvl = (p.get("alertlevel") or "Green").lower()
            t0 = (p.get("fromdate") or f"{start}T00:00:00")[:19]
            t1 = (p.get("todate") or "")[:10]
            url = (p.get("url") or {}).get("report") or f"https://www.gdacs.org/report.aspx?eventtype={p.get('eventtype')}&eventid={p.get('eventid')}"
            out.append(L._ev(id=f"gdacs-{p.get('eventtype')}-{p.get('eventid')}", type=typ, title=title, place=p.get("country") or "",
                             lon=lon, lat=lat, time=t0 + "Z", magnitude=f"GDACS {lvl.title()}",
                             severity={"red": 3, "orange": 2}.get(lvl, 1),
                             detail=(p.get("description") or "") + (f" · until {t1}" if t1 else ""),
                             source="GDACS", source_url=url))
        if len(feats) < 100:
            break
    return out


def eonet(box, start: date, end: date) -> list[dict]:
    j = _json(f"https://eonet.gsfc.nasa.gov/api/v3/events?status=all&start={start}&end={end}"
              f"&bbox={box[0]},{box[3]},{box[2]},{box[1]}&limit=500")
    out = []
    for e in j.get("events", []):
        cat = (e.get("categories") or [{}])[0].get("id")
        if cat not in L.EONET_TYPES:
            continue
        pts = [g for g in e.get("geometry", []) if g.get("type") == "Point" and (g.get("date") or "")[:10] <= end.isoformat()]
        if not pts:
            continue
        g = pts[-1]
        lon, lat = g["coordinates"][:2]
        if not L._in(box, lon, lat):
            continue
        mag = f"{g['magnitudeValue']:g} {g.get('magnitudeUnit') or ''}".strip() if g.get("magnitudeValue") else None
        src = (e.get("sources") or [{}])[0]
        out.append(L._ev(id=f"eonet-{e['id']}", type=L.EONET_TYPES[cat], title=e.get("title") or cat, place="",
                         lon=lon, lat=lat, time=g.get("date") or f"{end}T00:00:00Z", magnitude=mag,
                         severity=2 if cat == "volcanoes" else 1, detail=f"NASA EONET · {src.get('id', '')}",
                         source="NASA EONET", source_url=src.get("url") or e.get("link")))
    return out


# ------------------------------------------------------------------ Earth Engine for the exact window

def _firms(start: date, end: date):
    return ee.ImageCollection(D.FIRMS).filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat()).select("T21")


def fires(box, start: date, end: date) -> list[dict]:
    """FIRMS hotspots in the window grouped into fire events; each dated by its last day of burning."""
    region = ee.Geometry.Rectangle(box, None, False)
    col = _firms(start, end)
    t0 = ee.Date(start.isoformat())
    cnt = col.count().rename("n")
    last = col.map(lambda im: ee.Image.constant(ee.Date(im.get("system:time_start")).difference(t0, "day"))
                   .toFloat().updateMask(im.mask())).max().rename("d")
    blob = cnt.gt(0).focalMax(3, "circle", "pixels").selfMask()
    vec = blob.reduceToVectors(geometry=region, scale=1000, geometryType="polygon", eightConnected=True,
                               labelProperty="b", maxPixels=1e10, bestEffort=True, tileScale=8)
    vec = cnt.reduceRegions(vec, ee.Reducer.sum(), 1000).filter(ee.Filter.gte("sum", 3)).sort("sum", False).limit(15)
    vec = last.reduceRegions(vec, ee.Reducer.max().setOutputs(["d"]), 1000)
    vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(100), {"n": f.get("sum"), "d": f.get("d")}))
    out = []
    for f in vec.getInfo().get("features", []):
        lon, lat = f["geometry"]["coordinates"]
        n = int(f["properties"]["n"])
        d = start + timedelta(days=int(f["properties"].get("d") or 0))
        out.append(L._ev(id=f"firms-{lat:.2f}-{lon:.2f}-{start}", type="fire", title="Fire cluster", place=L._placename(lon, lat),
                         lon=lon, lat=lat, time=f"{min(d, end)}T00:00:00Z", magnitude=f"{n} hotspots",
                         severity=3 if n >= 50 else 2 if n >= 15 else 1,
                         detail=f"NASA FIRMS · {n} hotspot detections between {start:%d %b} and {end:%d %b %Y}",
                         source="NASA FIRMS", source_url="https://firms.modaps.eosdis.nasa.gov/map/"))
    return out


def radd(box, start: date, end: date) -> list[dict]:
    region = ee.Geometry.Rectangle(box, None, False)
    col = ee.ImageCollection(L.RADD).filterMetadata("layer", "contains", "alert").filterBounds(region)
    img = col.sort("system:time_end", False).mosaic()
    dt = img.select("Date")
    hit = img.select("Alert").gte(2).And(dt.gte(L._yydoy(start))).And(dt.lte(L._yydoy(end))).selfMask()
    ha = ee.Image.pixelArea().divide(1e4).updateMask(hit).rename("ha")
    blob = hit.focalMax(1000, "circle", "meters").selfMask()
    vec = blob.reduceToVectors(geometry=region, scale=500, geometryType="polygon", eightConnected=True,
                               labelProperty="b", maxPixels=1e10, bestEffort=True, tileScale=8)
    vec = ha.reduceRegions(vec, ee.Reducer.sum(), 100, tileScale=8).filter(ee.Filter.gte("sum", 20)).sort("sum", False).limit(10)
    vec = dt.updateMask(hit).reduceRegions(vec, ee.Reducer.max().setOutputs(["d"]), 100, tileScale=8)
    vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(100), {"ha": f.get("sum"), "d": f.get("d")}))
    out = []
    for f in vec.getInfo().get("features", []):
        lon, lat = f["geometry"]["coordinates"]
        h = float(f["properties"]["ha"])
        yd = int(f["properties"].get("d") or L._yydoy(end))
        try:
            when = date(2000 + yd // 1000, 1, 1) + timedelta(days=yd % 1000 - 1)
        except ValueError:
            when = end
        out.append(L._ev(id=f"radd-{lat:.2f}-{lon:.2f}-{start}", type="disturbance", title="Forest disturbance alert",
                         place=L._placename(lon, lat), lon=lon, lat=lat, time=f"{when}T00:00:00Z",
                         magnitude=f"{h:,.0f} ha in the period", severity=3 if h >= 500 else 2 if h >= 100 else 1,
                         detail="RADD radar alerts (Sentinel-1). Cause not attributed: windthrow, insect or pathogen dieback, logging or fire.",
                         source="RADD (WUR)", source_url="https://radd-alert.wur.nl"))
    return out


def drought(box, start: date, end: date) -> list[dict]:
    """Rain in the window as % of the 2001-2020 mean for the same calendar days (windows of 20 days or more)."""
    if (end - start).days < 19:
        return []
    region = ee.Geometry.Rectangle(box, None, False)
    col = ee.ImageCollection(D.CHIRPS)
    have = col.filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat())
    n = have.size()
    now_sum = have.sum()
    d0 = ee.Date(start.isoformat()).getRelative("day", "year").add(1)
    d1 = ee.Date(start.isoformat()).getRelative("day", "year").add(n)
    clim = col.filterDate("2001-01-01", "2021-01-01").filter(ee.Filter.calendarRange(d0, d1, "day_of_year")).sum().divide(20)
    ratio = now_sum.divide(clim.max(1)).rename("r").updateMask(clim.gt(60))
    vec = ratio.lt(0.5).selfMask().reduceToVectors(geometry=region, scale=10000, geometryType="polygon", eightConnected=True,
                                                   labelProperty="d", maxPixels=1e9, bestEffort=True)
    vec = vec.map(lambda f: f.set("area_km2", f.geometry().area(1000).divide(1e6)))
    vec = ratio.reduceRegions(vec.filter(ee.Filter.gte("area_km2", 1500)), ee.Reducer.mean(), 5000).sort("area_km2", False).limit(6)
    vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(1000), {"r": f.get("mean"), "km2": f.get("area_km2")}))
    res = ee.Dictionary({"f": vec, "n": n}).getInfo()
    days = int(res.get("n") or 0)
    if days < 15:
        return []
    last = start + timedelta(days=days - 1)
    out = []
    for f in (res.get("f") or {}).get("features", []):
        lon, lat = f["geometry"]["coordinates"]
        r, km2 = float(f["properties"].get("r") or 0), float(f["properties"].get("km2") or 0)
        out.append(L._ev(id=f"drought-{lat:.1f}-{lon:.1f}-{start}", type="drought", title="Rainfall deficit (drought)",
                         place=L._placename(lon, lat), lon=lon, lat=lat, time=f"{last}T00:00:00Z",
                         magnitude=f"{r * 100:.0f}% of normal rain", severity=3 if r < 0.25 else 2 if r < 0.4 else 1,
                         detail=f"CHIRPS: {start:%d %b} – {last:%d %b %Y} at {r * 100:.0f}% of the 2001–2020 mean over about {km2:,.0f} km².",
                         source="CHIRPS (UCSB)", source_url="https://www.chc.ucsb.edu/data/chirps"))
    return out


def fire_series(box, region: str, start: date, end: date) -> list[dict]:
    """Hotspots per day (windows up to 45 days) or per week, inside Indonesia's border for the Indonesia view."""
    days = (end - start).days + 1
    step = 1 if days <= 45 else 7
    bins, d = [], start
    while d <= end:
        bins.append((d, min(end, d + timedelta(days=step - 1))))
        d += timedelta(days=step)
    col = ee.ImageCollection(D.FIRMS).select("T21")
    bands, sizes = [], []
    for i, (a, b) in enumerate(bins):
        c = col.filterDate(a.isoformat(), (b + timedelta(days=1)).isoformat())
        bands.append(ee.Image(ee.Algorithms.If(c.size().gt(0), c.count(), ee.Image.constant(0))).unmask(0).rename(f"d{i}"))
        sizes.append(c.size())
    stack = ee.Image.cat(bands)
    if region == "indonesia":
        idn = ee.FeatureCollection("USDOS/LSIB_SIMPLE/2017").filter(ee.Filter.eq("country_na", "Indonesia"))
        stack = stack.updateMask(ee.Image(0).paint(idn, 1).focalMax(5000, "circle", "meters").selfMask())
    r = ee.Dictionary({"sums": stack.reduceRegion(ee.Reducer.sum(), ee.Geometry.Rectangle(box, None, False), 1000,
                                                  maxPixels=1e10, bestEffort=True, tileScale=4),
                       "sizes": ee.List(sizes)}).getInfo()
    return [{"date": a.isoformat(), "end": b.isoformat(), "bin": "day" if step == 1 else "week",
             "hotspots": int((r["sums"] or {}).get(f"d{i}") or 0), "has_data": r["sizes"][i] > 0}
            for i, (a, b) in enumerate(bins)]


def fire_layer(start: date, end: date) -> dict:
    out = {}
    try:
        out["carbon"] = L.layers().get("carbon")
    except Exception:  # noqa: BLE001
        pass
    try:
        f = _firms(start, end).count().selfMask()
        out["fires"] = f.focalMax(1500, "circle", "meters").getMapId({"min": 1, "max": 6, "palette": ["#ffb347", "#ff6a3d", "#ff2d55"]})["tile_fetcher"].url_format
    except Exception as e:  # noqa: BLE001
        out["fires_error"] = str(e)[:200]
    return {k: v for k, v in out.items() if v}


def _fires_in_window(events: list[dict], start: date, end: date) -> None:
    if not events:
        return
    fc = ee.FeatureCollection([ee.Feature(ee.Geometry.Point([e["lon"], e["lat"]]).buffer(e["radius_km"] * 1000, 200), {"i": i})
                               for i, e in enumerate(events)])
    info = _firms(start, end).count().rename("fires").unmask(0).reduceRegions(fc, ee.Reducer.sum(), 1000).getInfo()
    for f in info.get("features", []):
        e = events[int(f["properties"]["i"])]
        e["fires_72h"] = int(f["properties"].get("sum") or 0)
        if e.get("m") is not None:
            e["m"] = dict(e["m"], fires_72h=e["fires_72h"])


# ------------------------------------------------------------------ build + cache

def _label(start: date, end: date) -> str:
    if start.day == 1 and (end + timedelta(days=1)).day == 1 and start.month == end.month and start.year == end.year:
        return f"{start:%B %Y}"
    if start.year == end.year:
        return f"{start.day} {start:%b} – {end.day} {end:%b %Y}"
    return f"{start.day} {start:%b %Y} – {end.day} {end:%b %Y}"


def build(region: str, start: date, end: date) -> dict:
    box = L.REGIONS[region]
    t0 = time.time()
    sources, events = [], []
    ee_ok = True
    try:
        ee_client.require()
    except Exception as e:  # noqa: BLE001
        ee_ok = False
        sources.append({"name": "Earth Engine", "ok": False, "count": 0, "error": str(e)[:300]})
    feeds = [("USGS earthquake archive", usgs), ("GDACS event archive", gdacs), ("NASA EONET archive", eonet),
             ("NusaCarbon archive (BMKG, MAGMA, PetaBencana, GVP)", archived)]
    if ee_ok and region == "indonesia":
        feeds += [("NASA FIRMS fire clusters", fires), ("RADD forest alerts", radd), ("CHIRPS rainfall deficit", drought)]
    pool = ThreadPoolExecutor(max_workers=10)
    jobs = {pool.submit(fn, box, start, end): name for name, fn in feeds}
    f_ser = pool.submit(fire_series, box, region, start, end) if ee_ok else None
    f_lay = pool.submit(fire_layer, start, end) if ee_ok else None
    wait(list(jobs) + [x for x in (f_ser, f_lay) if x], timeout=BUDGET_S)
    for f, name in jobs.items():
        if not f.done():
            sources.append({"name": name, "ok": False, "count": 0, "error": f"no answer within {BUDGET_S} s"})
            continue
        try:
            got = f.result()
            events += got
            sources.append({"name": name, "ok": True, "count": len(got)})
        except Exception as e:  # noqa: BLE001
            sources.append({"name": name, "ok": False, "count": 0, "error": str(e)[:200]})
    events = L._dedupe(events)
    if region == "indonesia":
        from . import region as R
        events, _ = R.filter_events(events)
    events = L._balanced(events)
    carbon_ok = ee_ok
    if ee_ok:
        try:
            L.enrich(events)
            _fires_in_window(events, start, end)
        except Exception as e:  # noqa: BLE001
            carbon_ok = False
            sources.append({"name": "Earth Engine carbon", "ok": False, "count": 0, "error": str(e)[:300]})
            traceback.print_exc()
    series, lay = [], {}
    for fut, label in ((f_ser, "series"), (f_lay, "layers")):
        try:
            val = fut.result(timeout=1) if fut and fut.done() else None
        except Exception as e:  # noqa: BLE001
            val = None
            sources.append({"name": f"Earth Engine fire {label}", "ok": False, "count": 0, "error": str(e)[:200]})
        if label == "series":
            series = val or []
        else:
            lay = val or {}
    pool.shutdown(wait=False, cancel_futures=True)

    by_type: dict = {}
    for e in events:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    exposed = [e for e in events if e.get("co2e_t") is not None]
    top = max(exposed, key=lambda e: e["co2e_t"], default=None)
    total = sum(d["hotspots"] for d in series if d["has_data"]) if series else None
    return {
        "region": region, "bbox": box, "updated_at": L._iso(L._now()), "seconds": round(time.time() - t0, 1),
        "simulated": False, "carbon_ok": carbon_ok, "complete": True,
        "range": {"start": start.isoformat(), "end": end.isoformat(), "days": (end - start).days + 1, "label": _label(start, end)},
        "summary": {
            "events": len(events), "by_type": by_type,
            "co2e_exposed_t": sum(e.get("co2e_t", 0) for e in exposed),
            "forest_exposed_ha": sum(e.get("forest_ha", 0) for e in exposed),
            "hotspots_72h": total,
            "quakes_m5": sum(1 for e in events if e["type"] == "earthquake" and e["severity"] >= 2),
            "volcanoes": by_type.get("volcano", 0),
            "most_exposed": {k: top[k] for k in ("id", "title", "place", "co2e_t", "radius_km")} if top else None,
        },
        "fire_days": series, "events": events, "sources": sources, "layers": lay,
        "note": "History view: events that happened in the chosen window. Carbon is today's above-ground stock inside each "
                "event's impact radius (stock at risk, not carbon lost).",
    }


def _key(region, start, end):
    return f"{region}-{start}-{end}"


def get(region: str, start: date, end: date) -> dict:
    region = region if region in L.REGIONS else "indonesia"
    today = datetime.now(timezone.utc).date()
    end = min(end, today)
    if start > end:
        raise ValueError("The start date must be before the end date")
    if start < EARLIEST:
        raise ValueError(f"History starts on {EARLIEST:%d %B %Y}")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError("Pick a window of one year or less")
    if config.SIMULATE_EE:
        from . import sim
        return sim.live(region) | {"range": {"start": start.isoformat(), "end": end.isoformat(),
                                             "days": (end - start).days + 1, "label": _label(start, end)}}
    k = _key(region, start, end)
    ttl = 30 * 86400 if (today - end).days > 3 else 3600       # a closed window does not change
    hit = _cache.get(k)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    p = config.CACHE_DIR / "history" / f"{k}.json"
    if p.exists() and time.time() - p.stat().st_mtime < ttl:
        try:
            data = json.loads(p.read_text())
            _cache[k] = (p.stat().st_mtime, data)
            return data
        except (OSError, json.JSONDecodeError):
            pass
    lock = _building.setdefault(k, threading.Lock())
    with lock:                       # two viewers asking for the same window share one build
        hit = _cache.get(k)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        data = build(region, start, end)
        _cache[k] = (time.time(), data)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data))
        except OSError:
            pass
        return data
