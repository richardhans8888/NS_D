"""Public (no-login) data for the 12 real-disaster cases.

Everything goes into the one data file research/nusacarbon_data.sqlite (tables have a case_id column):

  weather_daily, weather_hourly   ERA5 reanalysis via the Open-Meteo archive API: daily over the before -> after
                                  window; hourly for event day -10 .. +10 (wind 10 m / 100 m, gusts, rain, humidity)
  climate_normals                 monthly 1991-2020 normals at the case point
  usgs_aftershocks + documents usgs_event, shakemap_mmi, shakemap_pga, shakemap_info   (earthquake cases)
  ncei_tsunamis, ncei_volcanoes, ncei_earthquakes   all Indonesian records 2017-2025 (case_id 'ALL')
  ncei_records                    the NOAA records matching each case
  documents storm_track           NASA EONET geometry (Cyclone Seroja track)

The 'sources' table lists every dataset with its source, retrieval time and row count.

    python research/scripts/fetch_public.py            (from the AI folder; needs only 'requests')
    python research/scripts/fetch_public.py B10 B12    (only these cases)
"""
from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import cases, get_rows, has, put_doc, put_rows  # noqa: E402

UA = {"User-Agent": "NusaCarbon-research/1.0 (BINUS University; academic use)"}
NCEI = "https://www.ngdc.noaa.gov/hazel/hazard-service/api/v1"


def get(url: str, params: dict | None = None, kind: str = "json", tries: int = 3):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            if r.status_code == 429:
                time.sleep(10 * (i + 1))
                continue
            r.raise_for_status()
            return r.json() if kind == "json" else r.text
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


# ------------------------------------------------------------------ weather (ERA5 via Open-Meteo)

DAILY = ["precipitation_sum", "rain_sum", "temperature_2m_max", "temperature_2m_min", "wind_speed_10m_max",
         "wind_gusts_10m_max", "wind_direction_10m_dominant", "et0_fao_evapotranspiration"]
HOURLY = ["temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m", "wind_direction_10m",
          "wind_gusts_10m", "wind_speed_100m", "wind_direction_100m", "soil_moisture_0_to_7cm"]
ERA5_CITE = "Hersbach et al. 2020, The ERA5 global reanalysis, QJRMS 146:1999-2049; served by Open-Meteo (Zippenfenig 2023)"


def _table(block: dict) -> list[dict]:
    keys = [k for k in block if k != "time"]
    return [{"time": t, **{k: block[k][i] for k in keys}} for i, t in enumerate(block["time"])]


def weather(c: dict) -> None:
    lat, lon = float(c["lat"]), float(c["lon"])
    start = c["before_start"] or "2019-01-01"
    end = c["after_end"] or c["during_end"] or "2025-12-31"
    end = min(end, (date.today() - timedelta(days=6)).isoformat())    # ERA5 lags about 5 days
    base = {"latitude": lat, "longitude": lon, "timezone": "UTC", "wind_speed_unit": "kmh"}
    d = get("https://archive-api.open-meteo.com/v1/archive", {**base, "start_date": start, "end_date": end, "daily": ",".join(DAILY)})
    put_rows("weather_daily", c["case_id"], _table(d["daily"]), "Open-Meteo archive API (ERA5 / ERA5-Land)",
             f"{start} to {end} at {lat}, {lon}; units: mm, °C, km/h, degrees", ERA5_CITE)
    try:
        ev = date.fromisoformat(c["event"])
    except ValueError:
        return
    h = get("https://archive-api.open-meteo.com/v1/archive", {**base, "start_date": (ev - timedelta(days=10)).isoformat(),
                                                              "end_date": (ev + timedelta(days=10)).isoformat(), "hourly": ",".join(HOURLY)})
    put_rows("weather_hourly", c["case_id"], _table(h["hourly"]), "Open-Meteo archive API (ERA5)",
             f"event day -10 to +10 ({c['event']}), hourly, UTC", ERA5_CITE)


def climatology(c: dict) -> None:
    """30-year monthly normals (1991-2020) of rain and temperature at the case point, for anomaly charts."""
    import statistics
    if has("climate_normals", c["case_id"]):
        return
    d = get("https://archive-api.open-meteo.com/v1/archive", {"latitude": float(c["lat"]), "longitude": float(c["lon"]), "timezone": "UTC",
                                                              "start_date": "1991-01-01", "end_date": "2020-12-31",
                                                              "daily": "precipitation_sum,temperature_2m_mean"})
    t, pr, tm = d["daily"]["time"], d["daily"]["precipitation_sum"], d["daily"]["temperature_2m_mean"]
    monthly: dict[tuple[int, int], list] = {}
    for day, r, te in zip(t, pr, tm):
        monthly.setdefault((int(day[:4]), int(day[5:7])), []).append((r or 0.0, te))
    rows = []
    for m in range(1, 13):
        tots = [sum(x[0] for x in v) for (y, mm), v in monthly.items() if mm == m]
        temps = [x[1] for (y, mm), v in monthly.items() if mm == m for x in v if x[1] is not None]
        rows.append({"month": m, "rain_mean_mm": round(statistics.mean(tots), 1), "rain_sd_mm": round(statistics.stdev(tots), 1),
                     "rain_p10_mm": round(sorted(tots)[3], 1), "rain_p90_mm": round(sorted(tots)[26], 1),
                     "temp_mean_c": round(statistics.mean(temps), 2), "years": len(tots)})
    put_rows("climate_normals", c["case_id"], rows, "Open-Meteo archive API (ERA5)",
             "monthly normals 1991-2020: mean, SD, 10th and 90th percentile of monthly rain; mean temperature", ERA5_CITE)


# ------------------------------------------------------------------ USGS (earthquake cases)

def usgs(c: dict) -> None:
    ev = date.fromisoformat(c["event"])
    q = get("https://earthquake.usgs.gov/fdsnws/event/1/query", {
        "format": "geojson", "starttime": (ev - timedelta(days=1)).isoformat(), "endtime": (ev + timedelta(days=2)).isoformat(),
        "latitude": c["lat"], "longitude": c["lon"], "maxradiuskm": 200, "minmagnitude": 5, "orderby": "magnitude"})
    if not q["features"]:
        print(f"  {c['case_id']}: no USGS M5+ event found")
        return
    main = q["features"][0]
    uid = main["id"]
    cid = c["case_id"]
    det = get(f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/{uid}.geojson")
    p = det["properties"]
    put_doc(cid, "usgs_event", det, "USGS ComCat", f"{uid}: M{p.get('mag')} {p.get('place')} {datetime.fromtimestamp(p['time'] / 1000, timezone.utc):%Y-%m-%d %H:%M} UTC",
            "U.S. Geological Survey, Earthquake Hazards Program, ANSS Comprehensive Catalog (ComCat)", rows=1)
    sm = (p.get("products", {}).get("shakemap") or [None])[0]
    if sm:
        for key, name in (("download/cont_mmi.json", "shakemap_mmi"), ("download/cont_pga.json", "shakemap_pga"),
                          ("download/info.json", "shakemap_info")):
            url = (sm.get("contents", {}).get(key) or {}).get("url")
            if url:
                put_doc(cid, name, get(url), "USGS ShakeMap", f"{uid} {key}", "Worden et al. 2020, ShakeMap Manual; U.S. Geological Survey")
    else:
        print(f"  {c['case_id']}: USGS has no ShakeMap for {uid}")
    t0 = datetime.fromtimestamp(p["time"] / 1000, timezone.utc)
    af = get("https://earthquake.usgs.gov/fdsnws/event/1/query", {
        "format": "geojson", "starttime": t0.isoformat(), "endtime": (t0 + timedelta(days=30)).isoformat(),
        "latitude": c["lat"], "longitude": c["lon"], "maxradiuskm": 150, "minmagnitude": 2.5})
    rows = [{"id": f["id"], "time": datetime.fromtimestamp(f["properties"]["time"] / 1000, timezone.utc).isoformat(),
             "mag": f["properties"]["mag"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1],
             "depth_km": f["geometry"]["coordinates"][2], "place": f["properties"]["place"]} for f in af["features"]]
    put_rows("usgs_aftershocks", cid, rows, "USGS ComCat", "main shock + aftershocks M2.5+, 30 days, 150 km", "USGS ComCat")


# ------------------------------------------------------------------ NOAA NCEI hazards

def ncei_all() -> None:
    """Indonesian tsunami, volcano and significant-earthquake records 2017-2025, plus the ones matched to our cases."""
    for kind, path, country in (("tsunamis", "tsunamis/events", "INDONESIA"), ("volcanoes", "volcanoes", "Indonesia"),
                                ("earthquakes", "earthquakes", "INDONESIA")):
        items, page = [], 1
        while True:
            d = get(f"{NCEI}/{path}", {"minYear": 2017, "maxYear": 2025, "country": country, "page": page})
            items += d.get("items", [])
            if page >= d.get("totalPages", 1):
                break
            page += 1
        put_rows(f"ncei_{kind}", "ALL", items, "NOAA NCEI Global Historical Hazards Database", "Indonesia, 2017-2025",
                 "NCEI/WDS Global Significant Earthquake, Tsunami and Volcano databases, NOAA National Centers for Environmental Information. doi:10.7289/V5TD9V7K, doi:10.7289/V5PN93H7, doi:10.7289/V5JW8BSH")


# ------------------------------------------------------------------ NASA EONET

def eonet(c: dict) -> None:
    cat = {"geohazard": None, "volcanic": "volcanoes"}.get(c["group"])
    if c["case_id"] == "B12":
        cat = "severeStorms"
    if not cat:
        return
    ev = date.fromisoformat(c["event"])
    d = get("https://eonet.gsfc.nasa.gov/api/v3/events", {"status": "all", "category": cat, "start": (ev - timedelta(days=15)).isoformat(),
                                                          "end": (ev + timedelta(days=15)).isoformat(),
                                                          "bbox": f"{float(c['lon']) - 12},{float(c['lat']) + 12},{float(c['lon']) + 12},{float(c['lat']) - 12}"})
    feats = []
    for e in d.get("events", []):
        for g in e["geometry"]:
            feats.append({"type": "Feature", "geometry": {"type": g["type"], "coordinates": g["coordinates"]},
                          "properties": {"title": e["title"], "date": g["date"], "magnitude": g.get("magnitudeValue"), "unit": g.get("magnitudeUnit"),
                                         "sources": ",".join(s["id"] for s in e.get("sources", []))}})
    if not feats:
        return
    put_doc(c["case_id"], "storm_track" if cat == "severeStorms" else f"eonet_{cat}", {"type": "FeatureCollection", "features": feats},
            "NASA EONET v3", ", ".join(sorted({f['properties']['title'] for f in feats})),
            "NASA Earth Observatory Natural Event Tracker (EONET) v3", rows=len(feats))


VOLCANO_NAME = {"B01": "Semeru", "B02": "Krakatau"}


def ncei_case(c: dict) -> None:
    """NCEI records that belong to this case: same event (within 3 days and 300 km), or the same volcano in any year."""
    import math
    ev = None
    try:
        ev = date.fromisoformat(c["event"])
    except ValueError:
        pass
    rows = []
    for kind in ("tsunamis", "volcanoes", "earthquakes"):
        for r in get_rows(f"ncei_{kind}", "ALL"):
            r.pop("case_id", None)
            try:
                lat, lon = float(r["latitude"]), float(r["longitude"])
                d = date(int(r["year"]), int(r.get("month") or 1), int(r.get("day") or 1))
            except (ValueError, KeyError, TypeError):
                continue
            dist = 111.2 * math.hypot(lat - float(c["lat"]), (lon - float(c["lon"])) * math.cos(math.radians(lat)))
            same_event = ev and abs((d - ev).days) <= 3 and dist <= 300
            same_volc = kind == "volcanoes" and VOLCANO_NAME.get(c["case_id"], "~") in (r.get("name") or "")
            if same_event or same_volc:
                rows.append({"table": kind, "date": d.isoformat(), "distance_km": round(dist, 1), **r})
    put_rows("ncei_records", c["case_id"], rows, "NOAA NCEI Global Historical Hazards Database (filtered)",
             "records within 3 days and 300 km of the event, or the same volcano",
             "NCEI/WDS Global Significant Earthquake, Tsunami and Volcano databases, NOAA NCEI")


def main(argv: list[str]) -> None:
    only = {a.upper() for a in argv if not a.startswith("--")}
    cs = [c for c in cases() if not only or c["case_id"] in only]
    for c in cs:
        print(f"{c['case_id']} {c['name']}")
        for fn in (weather, climatology, eonet):
            try:
                fn(c)
            except Exception as e:  # noqa: BLE001
                print(f"  {fn.__name__} failed: {e}")
        if c["group"] == "geohazard" and "earthquake" in c["name"].lower():
            try:
                usgs(c)
            except Exception as e:  # noqa: BLE001
                print(f"  usgs failed: {e}")
    if not has("ncei_volcanoes", "ALL") or not only:
        try:
            ncei_all()
        except Exception as e:  # noqa: BLE001
            print(f"  ncei failed: {e}")
    for c in cs:
        try:
            ncei_case(c)
        except Exception as e:  # noqa: BLE001
            print(f"  {c['case_id']} ncei records failed: {e}")
    print("done")


if __name__ == "__main__":
    main(sys.argv[1:])
