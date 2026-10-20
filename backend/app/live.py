"""Live disaster feed + carbon exposure, for the home dashboard.

Sources (all public, no keys):
  BMKG            Indonesian earthquakes (M5+ and felt)          data.bmkg.go.id
  USGS            Earthquakes M4.5+, past week, worldwide        earthquake.usgs.gov
  GDACS           Global disaster alerts: volcano, flood, storm, drought, wildfire
  NASA EONET      Open natural events: volcanoes, wildfires, storms, floods, landslides
  Smithsonian GVP Weekly volcanic activity report
  NASA FIRMS      Active-fire hotspots (via Google Earth Engine), clustered into fire events

For every event, Earth Engine measures what sits inside its impact radius:
above-ground carbon stock (GEDI L4B, 1 km), forest area (ESA WorldCover) and
fire hotspots in the last 72 hours. This is carbon EXPOSED, not carbon lost.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import ee
import requests

from . import config, datasets as D, ee_client

REGIONS = {"indonesia": [94.0, -11.5, 141.5, 6.5], "world": [-180.0, -60.0, 180.0, 75.0]}
TTL_S = 600
SERVERLESS_TTL_S = 1800   # Vercel: rebuild the shared snapshot at most every 30 minutes
UA = {"User-Agent": "NusaCarbon-Private-Technologies/0.3 (environmental research platform)"}
GEDI_L4B = "LARSE/GEDI/GEDI04_B_002"
RADIUS_KM = {"volcano": 10, "fire": 5, "earthquake": 20, "flood": 15, "storm": 30,
             "landslide": 5, "drought": 25, "haze": 25, "disturbance": 8, "other": 10}
CO2_FACTOR = 0.47 * 44 / 12

_cache: dict = {}
_locks = {r: threading.Lock() for r in REGIONS}
_geo_cache_path = config.CACHE_DIR / "placenames.json"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
           "Accept": "application/rss+xml, application/xml, text/xml, */*", "Accept-Language": "en-US,en;q=0.9"}


def _get(url: str, kind: str = "json", timeout: int = 20, browser: bool = False):
    r = requests.get(url, headers=BROWSER if browser else UA, timeout=timeout)
    r.raise_for_status()
    return r.json() if kind == "json" else r.text


def _in(b, lon, lat):
    return b[0] <= lon <= b[2] and b[1] <= lat <= b[3]


def _km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _ev(**k) -> dict:
    k.setdefault("severity", 1)
    k.setdefault("detail", "")
    k.setdefault("magnitude", None)
    k["radius_km"] = RADIUS_KM.get(k["type"], 10)
    k["lon"], k["lat"] = round(float(k["lon"]), 4), round(float(k["lat"]), 4)
    return k


# ------------------------------------------------------------------ feeds

_DIRS = {"timurlaut": "NE", "baratlaut": "NW", "tenggara": "SE", "baratdaya": "SW", "utara": "N",
         "selatan": "S", "timur": "E", "barat": "W"}
_PROV = {"NAD": "Aceh", "ACEH": "Aceh", "SUMUT": "North Sumatra", "SUMBAR": "West Sumatra", "SUMSEL": "South Sumatra",
         "RIAU": "Riau", "KEPRI": "Riau Islands", "JAMBI": "Jambi", "BENGKULU": "Bengkulu", "LAMPUNG": "Lampung",
         "BABEL": "Bangka Belitung", "BANTEN": "Banten", "JABAR": "West Java", "JATENG": "Central Java", "DIY": "Yogyakarta",
         "JATIM": "East Java", "BALI": "Bali", "NTB": "West Nusa Tenggara", "NTT": "East Nusa Tenggara",
         "KALBAR": "West Kalimantan", "KALTENG": "Central Kalimantan", "KALSEL": "South Kalimantan", "KALTIM": "East Kalimantan",
         "KALTARA": "North Kalimantan", "SULUT": "North Sulawesi", "SULTENG": "Central Sulawesi", "SULSEL": "South Sulawesi",
         "SULTRA": "Southeast Sulawesi", "SULBAR": "West Sulawesi", "GORONTALO": "Gorontalo", "MALUKU": "Maluku",
         "MALUT": "North Maluku", "PAPUA": "Papua", "PABAR": "West Papua", "PAPUABARAT": "West Papua", "PAPUABRT": "West Papua"}


def _bmkg_place(w: str) -> str:
    """'125 km Tenggara BITUNG-SULUT' -> '125 km SE of Bitung, North Sulawesi'"""
    w = (w or "").strip()
    where = ""
    pre = re.match(r"^pusat gempa berada di (darat|laut)\s+(.*)$", w, re.I)  # 'Pusat Gempa Berada Di Darat 31 Km Tenggara Yalimo'
    if pre:
        where = "on land" if pre.group(1).lower() == "darat" else "at sea"
        w = pre.group(2)
    m = re.match(r"^\s*(\d+)\s*km\s+(\S+)\s+(.+)$", w, re.I)
    if not m:
        return (w.title() + (f" ({where})" if where else "")).strip()
    km, d, rest = m.groups()
    parts = rest.rsplit("-", 1)
    town = parts[0].replace("KEP.", "Kep. ").title().replace("Kep. ", "Kep. ")
    prov = _PROV.get(parts[1].strip().upper().replace(" ", ""), parts[1].title()) if len(parts) == 2 else ""
    return f"{km} km {_DIRS.get(d.lower(), d)} of {town}" + (f", {prov}" if prov else "") + (f" ({where})" if where else "")

def bmkg(_box) -> list[dict]:
    out = []
    for url, felt in (("https://data.bmkg.go.id/DataMKG/TEWS/gempaterkini.json", False),
                      ("https://data.bmkg.go.id/DataMKG/TEWS/gempadirasakan.json", True)):
        rows = _get(url)["Infogempa"]["gempa"]
        rows = rows if isinstance(rows, list) else [rows]
        for g in rows:
            lat, lon = (float(x) for x in g["Coordinates"].split(","))
            t = datetime.fromisoformat(g["DateTime"])
            if _now() - t > timedelta(days=7):
                continue
            mag = float(g["Magnitude"])
            pot = (g.get("Potensi") or "").lower()
            tsunami = "berpotensi tsunami" in pot and "tidak" not in pot
            felt_txt = f" · felt {g['Dirasakan']}" if felt and g.get("Dirasakan") else ""
            out.append(_ev(id=f"bmkg-{g['DateTime']}", type="earthquake", title=f"M{mag:.1f} earthquake",
                           place=_bmkg_place(g.get("Wilayah")), lon=lon, lat=lat, time=_iso(t),
                           magnitude=f"M{mag:.1f}", severity=3 if mag >= 6 or tsunami else 2 if mag >= 5 else 1,
                           detail=f"Depth {g.get('Kedalaman', '?')} · {'Tsunami potential' if tsunami else 'No tsunami potential'}{felt_txt}",
                           source="BMKG", source_url="https://www.bmkg.go.id/gempabumi/gempabumi-terkini"))
    return out


def usgs(box) -> list[dict]:
    j = _get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson")
    out = []
    for f in j["features"]:
        lon, lat, depth = f["geometry"]["coordinates"]
        if not _in(box, lon, lat):
            continue
        p = f["properties"]
        mag = p.get("mag") or 0
        alert = p.get("alert")
        out.append(_ev(id=f"usgs-{f['id']}", type="earthquake", title=f"M{mag:.1f} earthquake", place=p.get("place") or "",
                       lon=lon, lat=lat, time=_iso(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)),
                       magnitude=f"M{mag:.1f}", severity=3 if mag >= 6.5 or alert in ("orange", "red") else 2 if mag >= 5.5 else 1,
                       detail=f"Depth {depth:.0f} km" + (" · tsunami flag" if p.get("tsunami") else ""),
                       source="USGS", source_url=p.get("url") or "https://earthquake.usgs.gov"))
    return out


GDACS_TYPES = {"VO": "volcano", "FL": "flood", "TC": "storm", "DR": "drought", "WF": "fire"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def gdacs(box) -> list[dict]:
    """GDACS RSS (stable public feed). Earthquakes are skipped: BMKG and USGS cover them better."""
    root = ET.fromstring(_get("https://www.gdacs.org/xml/rss.xml", kind="text", browser=True))
    out = []
    for it in root.iter("item"):
        f = {}
        for ch in it.iter():
            name = _local(ch.tag)
            if name not in f:
                f[name] = ch
        et = (f.get("eventtype").text if f.get("eventtype") is not None else "") or ""
        if et not in GDACS_TYPES:
            continue
        pt = f.get("point")  # georss:point "lat lon"
        try:
            if pt is not None and pt.text and len(pt.text.split()) == 2:
                lat, lon = (float(x) for x in pt.text.split())
            else:
                lat, lon = float(f["lat"].text), float(f["long"].text)
        except (KeyError, TypeError, ValueError):
            continue
        if not _in(box, lon, lat):
            continue
        txt = lambda k: (f[k].text or "").strip() if f.get(k) is not None and f[k].text else ""  # noqa: E731
        if txt("iscurrent").lower() == "false":
            try:
                if _now() - parsedate_to_datetime(txt("todate")) > timedelta(days=14):
                    continue
            except (TypeError, ValueError):
                pass
        typ = GDACS_TYPES[et]
        name = txt("eventname") or txt("title")
        country = txt("country")
        title = {"volcano": f"{name} volcano", "storm": f"Tropical cyclone {name}", "flood": "Flood",
                 "drought": "Drought", "fire": "Wildfire"}[typ] if name else typ.title()
        lvl = (txt("alertlevel") or "Green").lower()
        pop = f.get("population")
        pop_txt = (pop.text or "").strip() if pop is not None and pop.text else ""
        try:
            t = parsedate_to_datetime(txt("fromdate") or txt("pubDate"))
        except (TypeError, ValueError):
            t = _now()
        link = txt("link")
        out.append(_ev(id=f"gdacs-{et}-{txt('eventid')}", type=typ, title=title, place=country, lon=lon, lat=lat,
                       time=_iso(t), magnitude=f"GDACS {lvl.title()}", severity={"red": 3, "orange": 2}.get(lvl, 1),
                       detail=(txt("description")[:220] + (f" · {pop_txt}" if pop_txt else "")).strip(" ·"),
                       source="GDACS", source_url=link if link.startswith("http") else f"https://www.gdacs.org/{link.lstrip('/')}"))
    return out


EONET_TYPES = {"volcanoes": "volcano", "wildfires": "fire", "severeStorms": "storm", "floods": "flood",
               "landslides": "landslide", "drought": "drought", "dustHaze": "haze", "earthquakes": "earthquake"}


def eonet(box) -> list[dict]:
    j = _get("https://eonet.gsfc.nasa.gov/api/v3/events?status=open&days=30")
    out = []
    for e in j.get("events", []):
        cat = (e.get("categories") or [{}])[0].get("id")
        if cat not in EONET_TYPES:
            continue
        pts = [g for g in e.get("geometry", []) if g.get("type") == "Point"]
        if not pts:
            continue
        g = pts[-1]
        lon, lat = g["coordinates"][:2]
        if not _in(box, lon, lat):
            continue
        mag = f"{g['magnitudeValue']:g} {g.get('magnitudeUnit') or ''}".strip() if g.get("magnitudeValue") else None
        src = (e.get("sources") or [{}])[0]
        out.append(_ev(id=f"eonet-{e['id']}", type=EONET_TYPES[cat], title=e.get("title") or cat, place="",
                       lon=lon, lat=lat, time=g.get("date") or _iso(_now()), magnitude=mag, severity=2 if cat == "volcanoes" else 1,
                       detail=f"NASA EONET · {src.get('id', '')}", source="NASA EONET", source_url=src.get("url") or e.get("link")))
    return out


GVP_STATUS = {"new eruptive activity": 3, "new unrest": 2, "ongoing activity": 2}


def gvp(box) -> list[dict]:
    txt = _get("https://volcano.si.edu/news/WeeklyVolcanoRSS.xml", kind="text", browser=True, timeout=10)
    root = ET.fromstring(txt)
    ns = {"georss": "http://www.georss.org/georss"}
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        pt = it.findtext("georss:point", namespaces=ns)
        if not pt:
            continue
        lat, lon = (float(x) for x in pt.split()[:2])
        if not _in(box, lon, lat):
            continue
        m = re.match(r"^(.*?) \((.*?)\) - Report for (.*?) - (.*)$", title)
        name, country, period, status = (m.groups() if m else (title, "", "", "Activity"))
        try:
            t = parsedate_to_datetime(it.findtext("pubDate"))
        except (TypeError, ValueError):
            t = _now()
        out.append(_ev(id=f"gvp-{(it.findtext('guid') or name).split('#')[-1]}", type="volcano", title=f"{name} volcano",
                       place=country, lon=lon, lat=lat, time=_iso(t), magnitude=status,
                       severity=GVP_STATUS.get(status.lower(), 2), detail=f"Smithsonian GVP · {period}",
                       source="Smithsonian GVP", source_url=it.findtext("link") or "https://volcano.si.edu"))
    return out


# ---- Indonesian national sources (cover the hazards the global feeds miss) ----
# Volcano coordinates (Smithsonian GVP VOTW summit positions), keyed by a normalised MAGMA name.
VOLC = {
    "semeru": (-8.108, 112.922), "merapi": (-7.540, 110.446), "lewotobi laki laki": (-8.542, 122.775),
    "lewotobi perempuan": (-8.575, 122.780), "lewotobi": (-8.542, 122.775), "ibu": (1.488, 127.630), "dukono": (1.693, 127.894),
    "marapi": (-0.381, 100.473), "lewotolok": (-8.272, 123.505), "ili lewotolok": (-8.272, 123.505), "ile lewotolok": (-8.272, 123.505),
    "karangetang": (2.780, 125.400), "ruang": (2.300, 125.370), "sinabung": (3.170, 98.392), "kerinci": (-1.697, 101.264),
    "bromo": (-7.942, 112.950), "tengger caldera": (-7.942, 112.950), "raung": (-8.119, 114.042), "ijen": (-8.058, 114.242),
    "agung": (-8.343, 115.508), "batur": (-8.242, 115.375), "rinjani": (-8.420, 116.470), "sangeang api": (-8.200, 119.070),
    "inielika": (-8.730, 120.980), "inie lika": (-8.730, 120.980), "ebulobo": (-8.820, 121.180), "ili boleng": (-8.342, 123.258),
    "rokatenda": (-8.320, 121.708), "egon": (-8.676, 122.455), "lokon": (1.358, 124.792), "lokon empung": (1.358, 124.792),
    "soputan": (1.112, 124.737), "gamalama": (0.800, 127.330), "gamkonora": (1.380, 127.530), "banda api": (-4.525, 129.871),
    "anak krakatau": (-6.102, 105.423), "krakatau": (-6.102, 105.423), "tangkuban parahu": (-6.770, 107.600), "tangkuban perahu": (-6.770, 107.600),
    "papandayan": (-7.320, 107.730), "guntur": (-7.143, 107.840), "galunggung": (-7.250, 108.058), "gede": (-6.780, 106.980),
    "salak": (-6.720, 106.730), "slamet": (-7.242, 109.208), "dieng": (-7.200, 109.920), "sundoro": (-7.300, 109.992),
    "sindoro": (-7.300, 109.992), "sumbing": (-7.384, 110.070), "kelud": (-7.930, 112.308), "arjuno welirang": (-7.725, 112.580),
    "lamongan": (-7.979, 113.342), "tambora": (-8.250, 118.000), "wurlali": (-7.125, 128.675), "awu": (3.689, 125.447),
    "banua wuhu": (3.138, 125.491), "colo": (-0.170, 121.608), "talang": (-0.978, 100.679), "tandikat": (-0.433, 100.317),
    "kaba": (-3.520, 102.620), "dempo": (-4.030, 103.130), "seulawah agam": (5.448, 95.658), "peut sague": (4.914, 96.329),
    "peuet sague": (4.914, 96.329), "bur ni telong": (4.769, 96.821), "burni telong": (4.769, 96.821), "sorik marapi": (0.686, 99.539),
    "ili werung": (-8.530, 123.570), "anak ranakah": (-8.620, 120.520), "mahawu": (1.358, 124.858), "tangkoko": (1.520, 125.200),
    "ambang": (0.750, 124.420), "kie besi": (0.320, 127.400), "sirung": (-8.510, 124.130), "iya": (-8.897, 121.645),
    "kelimutu": (-8.770, 121.820), "lereboleng": (-8.360, 122.840), "karang": (-6.270, 106.041), "ciremai": (-6.892, 108.400),
    "cereme": (-6.892, 108.400), "wayang windu": (-7.208, 107.630), "ungaran": (-7.180, 110.330), "lawu": (-7.625, 111.192),
    "batu tara": (-7.792, 123.579), "emperor of china": (-6.620, 124.220), "nila": (-6.730, 129.500), "serua": (-6.300, 130.000),
    "manuk": (-5.530, 130.292), "teon": (-6.920, 129.125), "mahangetang": (3.000, 125.480), "ruang islands": (2.300, 125.370),
    "hood": (1.200, 124.500),
}
MAGMA_LEVEL = {"IV": ("Level IV (Awas)", 3), "III": ("Level III (Siaga)", 2), "II": ("Level II (Waspada)", 1)}


def _vkey(n: str) -> str:
    n = re.sub(r"\(.*?\)", " ", n.lower())
    n = re.sub(r"\b(gunung|g\.|gn\.|mount|mt\.?)\s*", " ", n)
    return re.sub(r"[^a-z]+", " ", n).strip()


def _strip(h: str) -> str:
    import html as _h
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def magma(box) -> list[dict]:
    """PVMBG / MAGMA Indonesia activity levels. The page is a table: a level heading row, then 'Name - Province' rows."""
    url = "https://magma.esdm.go.id/v1/gunung-api/tingkat-aktivitas"
    page = _get(url, kind="text", browser=True, timeout=25)
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    m = re.search(r"(?is)<tbody[^>]*>(.*?)</tbody>", page)
    rows = re.findall(r"(?is)<tr\b.*?</tr>", m.group(1) if m else page)
    out, level, missing = [], None, []
    for row in rows:
        text = _strip(row)
        lv = re.search(r"\bLevel\s+(IV|III|II|I)\b", text)
        if lv and " - " not in text:
            level = lv.group(1)
            continue
        if level not in MAGMA_LEVEL:
            continue
        href = re.search(r'href="(https?://[^"]+)"', row)
        for cell in re.findall(r"(?is)<td\b.*?</td>", row) or [row]:
            t = _strip(cell).replace("Lihat laporan", "").replace("Lihat Laporan", "").strip()
            if " - " not in t or t.replace(" ", "").isdigit():
                continue
            name, prov = (x.strip() for x in t.split(" - ", 1))
            ll = VOLC.get(_vkey(name))
            if not ll:
                k = _vkey(name)
                ll = next((v for kk, v in VOLC.items() if kk in k or k in kk and len(k) > 3), None)
            if not ll:
                missing.append(name)
                continue
            lat, lon = ll
            if not _in(box, lon, lat):
                continue
            label, sev = MAGMA_LEVEL[level]
            out.append(_ev(id=f"magma-{_vkey(name).replace(' ', '-')}", type="volcano", title=f"{name} volcano", place=prov,
                           lon=lon, lat=lat, time=_iso(_now()), magnitude=label, severity=sev,
                           detail=f"PVMBG / MAGMA Indonesia status: {label}.",
                           source="MAGMA Indonesia", source_url=href.group(1) if href else url))
    if not out and missing:
        raise RuntimeError(f"no coordinates for {', '.join(missing[:6])}")
    if not out and not rows:
        raise RuntimeError("level table not found on the MAGMA page")
    return out


PB_TYPES = {"flood": ("flood", "Flood reports"), "wind": ("storm", "Extreme wind reports"), "volcano": ("volcano", "Volcano reports"),
            "fire": ("fire", "Forest fire reports"), "haze": ("haze", "Haze reports"), "earthquake": ("earthquake", "Earthquake damage reports")}


def _num(v) -> float:
    """A report field as a number: lists (several answers) count by their largest value, or their length."""
    if isinstance(v, (list, tuple)):
        vals = [_num(x) for x in v]
        return max([x for x in vals if x] or [float(len(v))])
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def petabencana(box) -> list[dict]:
    """PetaBencana.id (BNPB-supported crowd reports, last 7 days): floods, extreme wind, volcano, fire, haze.
    Reports of the same hazard within 25 km are merged into one event."""
    j = _get("https://api.petabencana.id/reports?geoformat=geojson&timeperiod=604800", timeout=25)
    feats = (j.get("result") or {}).get("features") or []
    groups: list[dict] = []
    for f in feats:
        p = f.get("properties") or {}
        kind = p.get("disaster_type")
        if kind not in PB_TYPES:
            continue
        try:
            lon, lat = f["geometry"]["coordinates"][:2]
        except (KeyError, TypeError):
            continue
        if not _in(box, lon, lat):
            continue
        g = next((g for g in groups if g["k"] == kind and _km((g["lon"], g["lat"]), (lon, lat)) < 25), None)
        if not g:
            g = {"k": kind, "lon": lon, "lat": lat, "n": 0, "t": p.get("created_at"), "deep": 0, "region": (p.get("tags") or {}).get("instance_region_code")}
            groups.append(g)
        g["n"] += 1
        g["t"] = max(g["t"] or "", p.get("created_at") or "")
        rd = p.get("report_data") or {}
        g["deep"] = max(g["deep"], _num(rd.get("flood_depth")), 150 * _num(rd.get("impact")) / 2, 150 * _num(rd.get("volcanicSigns")) / 4)
    out = []
    for g in sorted(groups, key=lambda g: -g["n"])[:20]:
        typ, title = PB_TYPES[g["k"]]
        sev = 3 if g["deep"] >= 150 or g["n"] >= 15 else 2 if g["deep"] >= 70 or g["n"] >= 5 else 1
        extra = f" · deepest {g['deep']:.0f} cm" if g["k"] == "flood" and g["deep"] else ""
        out.append(_ev(id=f"pb-{g['k']}-{g['lat']:.2f}-{g['lon']:.2f}", type=typ, title=title, place=_placename(g["lon"], g["lat"]),
                       lon=g["lon"], lat=g["lat"], time=(g["t"][:19] + "Z") if g["t"] else _iso(_now()), magnitude=f"{g['n']} report{'s' if g['n'] > 1 else ''}",
                       severity=sev, detail=f"PetaBencana.id: {g['n']} geotagged citizen report{'s' if g['n'] > 1 else ''} in the last 7 days{extra}.",
                       source="PetaBencana.id", source_url="https://petabencana.id/map"))
    return out


PROV_LL = {"aceh": (4.4, 96.9), "sumatera utara": (2.1, 99.5), "sumatera barat": (-0.8, 100.6), "riau": (0.5, 101.7),
           "kepulauan riau": (1.0, 104.5), "jambi": (-1.6, 103.0), "sumatera selatan": (-3.3, 104.2), "bengkulu": (-3.6, 102.3),
           "lampung": (-4.9, 105.3), "bangka belitung": (-2.5, 106.4), "banten": (-6.4, 106.1), "dki jakarta": (-6.2, 106.8),
           "jakarta": (-6.2, 106.8), "jawa barat": (-6.9, 107.6), "jawa tengah": (-7.2, 110.1), "yogyakarta": (-7.9, 110.4),
           "jawa timur": (-7.6, 112.4), "bali": (-8.4, 115.2), "nusa tenggara barat": (-8.6, 117.4), "nusa tenggara timur": (-8.8, 121.1),
           "kalimantan barat": (-0.1, 111.1), "kalimantan tengah": (-1.7, 113.4), "kalimantan selatan": (-3.1, 115.3),
           "kalimantan timur": (0.5, 116.4), "kalimantan utara": (3.0, 116.3), "sulawesi utara": (1.0, 124.5), "gorontalo": (0.7, 122.4),
           "sulawesi tengah": (-1.4, 121.4), "sulawesi barat": (-2.5, 119.3), "sulawesi selatan": (-3.7, 120.0),
           "sulawesi tenggara": (-4.1, 122.2), "maluku utara": (1.6, 127.8), "maluku": (-3.2, 129.8), "papua barat daya": (-1.0, 131.5),
           "papua barat": (-1.3, 133.2), "papua tengah": (-3.6, 136.5), "papua pegunungan": (-4.1, 139.0), "papua selatan": (-7.0, 139.5),
           "papua": (-2.6, 140.0)}


def _cap_centroid(xml: str):
    pts = []
    for poly in re.findall(r"<(?:\w+:)?polygon>(.*?)</(?:\w+:)?polygon>", xml, re.S):
        for pair in poly.split():
            try:
                la, lo = (float(x) for x in pair.split(",")[:2])
                pts.append((lo, la))
            except ValueError:
                pass
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def bmkg_nowcast(box) -> list[dict]:
    """BMKG early warnings for extreme weather (nowcast, 0-6 h): heavy rain, lightning and strong wind, per province (CAP)."""
    root = ET.fromstring(_get("https://www.bmkg.go.id/alerts/nowcast/id/rss.xml", kind="text", browser=True, timeout=15))
    items = list(root.iter("item"))[:25]

    def cap_of(it):
        link = (it.findtext("link") or "").strip()
        if not link.startswith("http"):
            return None
        try:
            return _get(link, kind="text", browser=True, timeout=8)
        except Exception:  # noqa: BLE001
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        caps = list(pool.map(cap_of, items))
    out = []
    for it, cap in zip(items, caps):
        title = (it.findtext("title") or "").strip()
        desc = _strip(it.findtext("description") or "")
        link = (it.findtext("link") or "").strip()
        low = (title + " " + desc).lower()
        prov = next((k for k in sorted(PROV_LL, key=len, reverse=True) if k in low), None)
        ll, sev_txt, expires, area = None, "", None, ""
        if cap:
            try:
                ll = _cap_centroid(cap)
                sev_txt = (re.search(r"<(?:\w+:)?severity>(.*?)<", cap) or [None, ""])[1]
                expires = (re.search(r"<(?:\w+:)?expires>(.*?)<", cap) or [None, None])[1]
                area = _strip((re.search(r"<(?:\w+:)?areaDesc>(.*?)<", cap, re.S) or [None, ""])[1])
            except Exception:  # noqa: BLE001
                pass
        if expires:
            try:
                if datetime.fromisoformat(expires) < _now():
                    continue
            except ValueError:
                pass
        if not ll and prov:
            lat, lon = PROV_LL[prov]
            ll = (lon, lat)
        if not ll or not _in(box, *ll):
            continue
        wind = "angin" in low or "wind" in low
        try:
            t = parsedate_to_datetime(it.findtext("pubDate"))
        except (TypeError, ValueError):
            t = _now()
        sev = {"extreme": 3, "severe": 2}.get(sev_txt.lower(), 2 if wind else 1)
        out.append(_ev(id=f"bmkgw-{(prov or title)[:30].replace(' ', '-')}-{t:%m%d%H}", type="storm",
                       title="Thunderstorm & strong wind warning" if wind else "Heavy rain warning",
                       place=(prov or "").title() or area[:60], lon=ll[0], lat=ll[1], time=_iso(t),
                       magnitude=sev_txt or "Nowcast", severity=sev, detail=(desc or title)[:240],
                       source="BMKG warnings", source_url=link or "https://www.bmkg.go.id/cuaca/peringatan-dini-cuaca"))
    return out


def _firms(days: int):
    end = ee.Date(_iso(_now()).replace("Z", ""))
    return ee.ImageCollection(D.FIRMS).filterDate(end.advance(-days, "day"), end).select("T21")


_names: dict | None = None
_name_queue: list = []
_name_lock = threading.Lock()
_name_thread: threading.Thread | None = None


def _names_cache() -> dict:
    global _names
    if _names is None:
        try:
            _names = json.loads(_geo_cache_path.read_text()) if _geo_cache_path.exists() else {}
        except (json.JSONDecodeError, OSError):
            _names = {}
    return _names


def _near_province(lon: float, lat: float) -> str:
    best = min(PROV_LL.items(), key=lambda kv: (kv[1][0] - lat) ** 2 + ((kv[1][1] - lon) * math.cos(math.radians(lat))) ** 2)
    name = best[0].replace("dki ", "").title().replace("Sumatera", "Sumatra").replace("Jawa", "Java")
    return f"near {name}"


def _resolve_names() -> None:
    """Background: look up queued place names at Nominatim's fair-use rate (1 request/second)."""
    global _name_thread
    done = 0
    while True:
        with _name_lock:
            if not _name_queue:
                _name_thread = None
                break
            key = _name_queue.pop(0)
        lat, lon = (float(x) for x in key.split(","))
        try:
            j = _get(f"https://nominatim.openstreetmap.org/reverse?format=json&zoom=8&lat={lat}&lon={lon}&accept-language=en", timeout=8)
            a = j.get("address", {})
            name = ", ".join(x for x in (a.get("county") or a.get("city") or a.get("regency"), a.get("state")) if x) or j.get("display_name", "")[:60]
        except Exception:  # noqa: BLE001
            name = ""
        if name:
            _names_cache()[key] = name
            done += 1
            if done % 5 == 0 or not _name_queue:
                try:
                    _geo_cache_path.write_text(json.dumps(_names_cache()))
                except OSError:
                    pass
        time.sleep(1.1)


def _placename(lon: float, lat: float) -> str:
    """Cached name, or the nearest province at once; the exact name is looked up in the background for the next refresh."""
    global _name_thread
    key = f"{lat:.2f},{lon:.2f}"
    hit = _names_cache().get(key)
    if hit:
        return hit
    with _name_lock:
        if key not in _name_queue:
            _name_queue.append(key)
        if _name_thread is None:
            _name_thread = threading.Thread(target=_resolve_names, daemon=True)
            _name_thread.start()
    return _near_province(lon, lat)


def fire_clusters(box) -> list[dict]:
    """Group the last 72 h of FIRMS hotspots into fire events (3 km merge distance)."""
    region = ee.Geometry.Rectangle(box, None, False)
    col = _firms(3)
    cnt = col.count().rename("n")
    blob = cnt.gt(0).focalMax(3, "circle", "pixels").selfMask()
    vec = blob.reduceToVectors(geometry=region, scale=1000, geometryType="polygon", eightConnected=True,
                               labelProperty="b", maxPixels=1e10, bestEffort=True, tileScale=8)
    vec = cnt.reduceRegions(vec, ee.Reducer.sum(), 1000).filter(ee.Filter.gte("sum", 3)).sort("sum", False).limit(12)
    vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(100), {"n": f.get("sum")}))
    def run():
        return ee.Dictionary({"f": vec, "latest": ee.Date(col.aggregate_max("system:time_start")).format("YYYY-MM-dd")}).getInfo()
    res = _cached(("firms", tuple(box)), run, hours=0.5)
    feats = (res.get("f") or {}).get("features", [])
    r = {"latest": res.get("latest")}
    out = []
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        n = int(f["properties"]["n"])
        place = _placename(lon, lat)
        out.append(_ev(id=f"firms-{lat:.2f}-{lon:.2f}", type="fire", title="Active fire cluster", place=place,
                       lon=lon, lat=lat, time=f"{r['latest']}T00:00:00Z", magnitude=f"{n} hotspots",
                       severity=3 if n >= 50 else 2 if n >= 15 else 1,
                       detail=f"NASA FIRMS · {n} hotspot detections in 72 h", source="NASA FIRMS",
                       source_url="https://firms.modaps.eosdis.nasa.gov/map/"))
    return out


# ------------------------------------------------------------------ slow-changing EE feeds (cached 6 h)

_slow: dict = {}
RADD = "projects/radar-wur/raddalert/v1"


def _cached(key, fn, hours=6):
    hit = _slow.get(key)
    if hit and time.time() - hit[0] < hours * 3600:
        return hit[1]
    val = fn()
    _slow[key] = (time.time(), val)
    return val


def _yydoy(d) -> int:
    return (d.year - 2000) * 1000 + d.timetuple().tm_yday


def radd_clusters(box) -> list[dict]:
    """Forest disturbance in the last 30 days from RADD (Sentinel-1 radar alerts, Wageningen University).
    RADD does not say WHY the canopy was lost: windthrow, insect or pathogen dieback, logging or fire."""
    def run():
        region = ee.Geometry.Rectangle(box, None, False)
        col = ee.ImageCollection(RADD).filterMetadata("layer", "contains", "alert").filterBounds(region)
        img = col.sort("system:time_end", False).mosaic()
        cutoff = _yydoy(_now().date() - timedelta(days=30))
        recent = img.select("Alert").gte(2).And(img.select("Date").gte(cutoff)).selfMask()
        ha = ee.Image.pixelArea().divide(1e4).updateMask(recent).rename("ha")
        blob = recent.focalMax(1000, "circle", "meters").selfMask()
        vec = blob.reduceToVectors(geometry=region, scale=500, geometryType="polygon", eightConnected=True,
                                   labelProperty="b", maxPixels=1e10, bestEffort=True, tileScale=8)
        vec = ha.reduceRegions(vec, ee.Reducer.sum(), 100, tileScale=8).filter(ee.Filter.gte("sum", 20)).sort("sum", False).limit(10)
        vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(100), {"ha": f.get("sum")}))
        return vec.getInfo().get("features", [])
    feats = _cached(("radd", tuple(box)), run)
    out = []
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        h = float(f["properties"]["ha"])
        out.append(_ev(id=f"radd-{lat:.2f}-{lon:.2f}", type="disturbance", title="Forest disturbance alert", place=_placename(lon, lat),
                       lon=lon, lat=lat, time=_iso(_now() - timedelta(days=15)), magnitude=f"{h:,.0f} ha in 30 days",
                       severity=3 if h >= 500 else 2 if h >= 100 else 1,
                       detail="RADD radar alerts (Sentinel-1). Cause not attributed: windthrow, insect or pathogen dieback, logging or fire.",
                       source="RADD (WUR)", source_url="https://radd-alert.wur.nl"))
    return out


def drought_zones(box) -> list[dict]:
    """Rainfall deficit: last 60 available CHIRPS days as % of the 2001-2020 mean for the same calendar window."""
    def run():
        region = ee.Geometry.Rectangle(box, None, False)
        col = ee.ImageCollection(D.CHIRPS)
        last = ee.Date(col.filterDate(_now() - timedelta(days=120), _now()).aggregate_max("system:time_start"))
        start = last.advance(-60, "day")
        now_sum = col.filterDate(start, last.advance(1, "day")).sum()
        doy0, doy1 = start.getRelative("day", "year"), last.getRelative("day", "year")
        clim = col.filterDate("2001-01-01", "2021-01-01").filter(ee.Filter.calendarRange(doy0.add(1), doy1.add(1), "day_of_year"))
        clim_sum = clim.sum().divide(20)
        ratio = now_sum.divide(clim_sum.max(1)).rename("r").updateMask(clim_sum.gt(60))
        dry = ratio.lt(0.5).selfMask()
        vec = dry.reduceToVectors(geometry=region, scale=10000, geometryType="polygon", eightConnected=True, labelProperty="d",
                                  maxPixels=1e9, bestEffort=True)
        vec = vec.map(lambda f: f.set("area_km2", f.geometry().area(1000).divide(1e6)))
        vec = ratio.reduceRegions(vec.filter(ee.Filter.gte("area_km2", 1500)), ee.Reducer.mean(), 5000).sort("area_km2", False).limit(6)
        vec = vec.map(lambda f: ee.Feature(f.geometry().centroid(1000), {"r": f.get("mean"), "km2": f.get("area_km2")}))
        return {"f": vec.getInfo().get("features", []), "last": last.format("YYYY-MM-dd").getInfo()}
    res = _cached(("drought", tuple(box)), run)
    out = []
    for f in res["f"]:
        lon, lat = f["geometry"]["coordinates"]
        r, km2 = float(f["properties"].get("r") or 0), float(f["properties"].get("km2") or 0)
        out.append(_ev(id=f"drought-{lat:.1f}-{lon:.1f}", type="drought", title="Rainfall deficit (drought)", place=_placename(lon, lat),
                       lon=lon, lat=lat, time=f"{res['last']}T00:00:00Z", magnitude=f"{r * 100:.0f}% of normal rain",
                       severity=3 if r < 0.25 else 2 if r < 0.4 else 1,
                       detail=f"CHIRPS: last 60 days at {r * 100:.0f}% of the 2001–2020 mean over about {km2:,.0f} km².",
                       source="CHIRPS (UCSB)", source_url="https://www.chc.ucsb.edu/data/chirps"))
    return out


# ------------------------------------------------------------------ merge + carbon

def _dedupe(events: list[dict]) -> list[dict]:
    order = {"BMKG": 0, "MAGMA Indonesia": 1, "GDACS": 2, "Smithsonian GVP": 3, "BMKG warnings": 4, "NASA FIRMS": 5, "USGS": 6,
             "NASA EONET": 7, "PetaBencana.id": 8, "RADD (WUR)": 9, "CHIRPS (UCSB)": 10}
    events = sorted(events, key=lambda e: (order.get(e["source"], 9), -e["severity"]))
    kept: list[dict] = []
    for e in events:
        twin = None
        for k in kept:
            if k["type"] != e["type"]:
                continue
            near = _km((k["lon"], k["lat"]), (e["lon"], e["lat"]))
            if e["type"] == "earthquake":
                dt = abs((datetime.fromisoformat(k["time"].replace("Z", "+00:00")) -
                          datetime.fromisoformat(e["time"].replace("Z", "+00:00"))).total_seconds())
                if near < 120 and dt < 900:
                    twin = k
            elif near < 30:
                twin = k
            if twin:
                break
        if twin:
            twin["severity"] = max(twin["severity"], e["severity"])
            if e["source"] != twin["source"] and all(a["source"] != e["source"] for a in twin.get("also", [])):
                twin.setdefault("also", []).append({"source": e["source"], "url": e["source_url"]})
        else:
            kept.append(e)
    return kept


# ------------------------------------------------------------------ per-event methodology readout
# Same chain as a project analysis: green area x mean AGBD -> AGB x 0.47 -> C x 44/12 -> CO2e.
WC_LIVE = [("tree", "Tree cover", 10, "#1f7a3f"), ("mangrove", "Mangrove", 95, "#0f766e"), ("shrub", "Shrubland", 20, "#6f9e3a"),
           ("grass", "Grassland", 30, "#b5cf5a"), ("crop", "Cropland", 40, "#e4c65a"), ("wetland", "Herbaceous wetland", 90, "#4fb3a9"),
           ("water", "Open water", 80, "#2f6fdf"), ("built", "Built-up", 50, "#c75a4a"), ("bare", "Bare / sparse", 60, "#a0703a")]
GREEN_WC = [10, 20, 30, 40, 90, 95, 100]
ROOT_SHOOT = 0.37          # IPCC 2006 Table 4.4, tropical rainforest (indicative, not in total)
CF, C2CO2, Z90 = 0.47, 44 / 12, 1.645


def _detail_image():
    ha = ee.Image.pixelArea().divide(1e4)
    wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
    green = wc.remap(GREEN_WC, [1] * len(GREEN_WC), 0)
    bands = [ha.rename("area")]
    bands += [ha.updateMask(wc.eq(code)).unmask(0).rename(k) for k, _, code, _ in WC_LIVE]
    bands.append(ha.updateMask(green).unmask(0).rename("green"))
    l4b = ee.Image(GEDI_L4B)
    mu, se = l4b.select("MU"), l4b.select("SE")
    gm = green.And(mu.mask())
    bands += [ha.updateMask(gm).unmask(0).rename("l4b_ha"),
              mu.multiply(ha).updateMask(gm).unmask(0).rename("agb"),
              se.multiply(ha).updateMask(gm).unmask(0).rename("agb_se")]
    ch = ee.Image("users/nlang/ETH_GlobalCanopyHeight_2020_10m_v1").updateMask(wc.eq(10).Or(wc.eq(95)))
    bands += [ch.multiply(ha).unmask(0).rename("ch_x"), ha.updateMask(ch.mask()).unmask(0).rename("ch_ha")]
    ocs = ee.Image("projects/soilgrids-isric/ocs_mean").select("ocs_0-30cm_mean")
    bands += [ocs.multiply(ha).unmask(0).rename("ocs"), ha.updateMask(ocs.mask()).unmask(0).rename("ocs_ha")]
    hansen = ee.Image(D.resolve("Hansen forest change") or D.HANSEN_CANDIDATES[0])
    bands += [hansen.select("loss").multiply(ha).unmask(0).rename("loss"),
              ha.updateMask(hansen.select("treecover2000").gte(30)).unmask(0).rename("tc30")]
    end = ee.Date(_iso(_now()).replace("Z", ""))
    rain = ee.ImageCollection(D.CHIRPS).filterDate(end.advance(-100, "day"), end)
    last = rain.sort("system:time_start", False).limit(30)
    rsum = last.sum()
    bands += [rsum.multiply(ha).unmask(0).rename("rain_x"), ha.updateMask(rsum.mask()).unmask(0).rename("rain_ha")]
    dcol = ee.ImageCollection(D.DEM).select("DEM")
    dem = dcol.mosaic().setDefaultProjection(dcol.first().projection())
    bands += [dem.multiply(ha).unmask(0).rename("elev_x"), ha.updateMask(dem.mask()).unmask(0).rename("elev_ha")]
    window = ee.Dictionary({"start": ee.Date(last.aggregate_min("system:time_start")).format("YYYY-MM-dd"),
                            "end": ee.Date(last.aggregate_max("system:time_start")).format("YYYY-MM-dd"),
                            "days": last.size()})
    return ee.Image.cat(bands), window


def detail_from_sums(p: dict, rain_window: dict | None = None) -> dict:
    """Turn the raw area-weighted sums into the methodology readout shown on the home page."""
    g = lambda k: float(p.get(k) or 0)  # noqa: E731
    area = g("area") or 1
    cover = [{"key": k, "label": lab, "color": col, "ha": round(g(k), 1), "pct": round(100 * g(k) / area, 1)}
             for k, lab, _, col in WC_LIVE]
    rest = max(area - sum(c["ha"] for c in cover), 0)
    cover.append({"key": "other", "label": "Sea / no data", "color": "#22352c", "ha": round(rest, 1), "pct": round(100 * rest / area, 1)})
    green = g("green")
    l4b = g("l4b_ha")
    agbd = g("agb") / l4b if l4b > 0 else None
    agbd_se = g("agb_se") / l4b if l4b > 0 else None
    agb_t = agbd * green if agbd is not None else None
    c_t = agb_t * CF if agb_t is not None else None
    co2 = c_t * C2CO2 if c_t is not None else None
    ci = Z90 * agbd_se * green * CF * C2CO2 if agbd_se is not None else None
    soc_ha = g("ocs") / g("ocs_ha") if g("ocs_ha") > 0 else None
    soc_t = soc_ha * (area - g("water") - rest) if soc_ha is not None else None
    trees = g("tree") + g("mangrove")
    r = lambda x, n=0: (round(x, n) if n else round(x)) if x is not None else None  # noqa: E731
    return {
        "area_ha": r(area), "cover": cover,
        "green_ha": r(green), "green_pct": r(100 * green / area, 1), "trees_ha": r(trees), "trees_pct": r(100 * trees / area, 1),
        "canopy_m": r(g("ch_x") / g("ch_ha"), 1) if g("ch_ha") > 0 else None,
        "agbd_mg_ha": r(agbd, 1), "agbd_se_mg_ha": r(agbd_se, 1),
        "l4b_cover_pct": r(100 * l4b / green, 1) if green > 0 else None,
        "agb_t": r(agb_t), "c_t": r(c_t), "co2e_t": r(co2), "co2e_ci90_t": r(ci),
        "rel_ci90_pct": r(100 * ci / co2, 1) if co2 and ci is not None else None,
        "co2e_t_ha": r(co2 / green, 1) if co2 and green else None,
        "bgb_co2e_t": r(co2 * ROOT_SHOOT) if co2 is not None else None,
        "soc_t_ha": r(soc_ha, 1), "soc_t": r(soc_t), "soc_co2e_t": r(soc_t * C2CO2) if soc_t is not None else None,
        "loss_ha": r(g("loss")), "tc2000_ha": r(g("tc30")),
        "loss_pct": r(100 * g("loss") / g("tc30"), 1) if g("tc30") > 0 else None,
        "rain30_mm": r(g("rain_x") / g("rain_ha"), 1) if g("rain_ha") > 0 else None,
        "rain_window": rain_window,
        "elev_m": r(g("elev_x") / g("elev_ha")) if g("elev_ha") > 0 else None,
        "constants": {"carbon_fraction": CF, "co2_per_c": round(C2CO2, 4), "z90": Z90, "root_shoot": ROOT_SHOOT},
    }


_enriched: dict = {}


def enrich(events: list[dict]) -> None:
    """Carbon, land cover and fires inside each event's impact zone. Results are kept 3 h per event, so a refresh only
    sends the new events to Earth Engine."""
    now = time.time()
    todo = []
    for e in events:
        hit = _enriched.get((e["id"], e["radius_km"]))
        if hit and now - hit[0] < 3 * 3600:
            e.update(hit[1])
        else:
            todo.append(e)
    if todo:
        _enrich(todo)
        for e in todo:
            if "m" in e:
                _enriched[(e["id"], e["radius_km"])] = (now, {k: e[k] for k in ("m", "co2e_t", "forest_ha", "fires_72h") if k in e})


def _enrich(events: list[dict]) -> None:
    if not events:
        return
    fc = ee.FeatureCollection([ee.Feature(ee.Geometry.Point([e["lon"], e["lat"]]).buffer(e["radius_km"] * 1000, 200), {"i": i})
                               for i, e in enumerate(events)])
    w = None
    try:
        img, window = _detail_image()
        s_info = img.reduceRegions(fc, ee.Reducer.sum(), 250, tileScale=8).getInfo()
        try:
            w = window.getInfo()
        except Exception:  # noqa: BLE001
            w = None
    except Exception as e:  # noqa: BLE001  (one dataset unavailable: fall back to the core chain)
        print("live detail pass failed, using core chain:", str(e)[:300])
        ha = ee.Image.pixelArea().divide(1e4)
        wc = ee.ImageCollection(D.WORLDCOVER).first().select("Map")
        green = wc.remap(GREEN_WC, [1] * len(GREEN_WC), 0)
        mu = ee.Image(GEDI_L4B).select("MU")
        gm = green.And(mu.mask())
        core = ee.Image.cat([ha.rename("area"), ha.updateMask(green).unmask(0).rename("green"),
                             ha.updateMask(wc.eq(10)).unmask(0).rename("tree"), ha.updateMask(wc.eq(95)).unmask(0).rename("mangrove"),
                             ha.updateMask(wc.eq(80)).unmask(0).rename("water"),
                             ha.updateMask(gm).unmask(0).rename("l4b_ha"), mu.multiply(ha).updateMask(gm).unmask(0).rename("agb")])
        s_info = core.reduceRegions(fc, ee.Reducer.sum(), 250, tileScale=8).getInfo()
    f_info = _firms(3).count().rename("fires").unmask(0).reduceRegions(fc, ee.Reducer.sum(), 1000).getInfo()
    for f in s_info.get("features", []):
        e = events[int(f["properties"]["i"])]
        m = detail_from_sums(f["properties"], w)
        e["m"] = m
        e["co2e_t"] = m["co2e_t"] or 0
        e["forest_ha"] = m["trees_ha"] or 0
    for f in f_info.get("features", []):
        e = events[int(f["properties"]["i"])]
        e["fires_72h"] = int(f["properties"].get("sum") or 0)
        if e.get("m") is not None:
            e["m"]["fires_72h"] = e["fires_72h"]


def national(box, name: str = "world") -> dict:
    """Fire hotspots per day for the last 8 days. One 8-band reduction; Indonesia's border is painted as a raster
    mask (5 km margin) instead of buffering the polygon, which was the slowest step of the whole feed."""
    def run():
        region = ee.Geometry.Rectangle(box, None, False)
        end = _now().date()
        days = [end - timedelta(days=i) for i in range(7, -1, -1)]
        col = ee.ImageCollection(D.FIRMS).select("T21")
        bands, sizes = [], []
        for i, d in enumerate(days):
            c = col.filterDate(d.isoformat(), (d + timedelta(days=1)).isoformat())
            bands.append(ee.Image(ee.Algorithms.If(c.size().gt(0), c.count(), ee.Image.constant(0))).unmask(0).rename(f"d{i}"))
            sizes.append(c.size())
        stack = ee.Image.cat(bands)
        if name == "indonesia":
            idn = ee.FeatureCollection("USDOS/LSIB_SIMPLE/2017").filter(ee.Filter.eq("country_na", "Indonesia"))
            stack = stack.updateMask(ee.Image(0).paint(idn, 1).focalMax(5000, "circle", "meters").selfMask())
        r = ee.Dictionary({"sums": stack.reduceRegion(ee.Reducer.sum(), region, 1000, maxPixels=1e10, bestEffort=True, tileScale=4),
                           "sizes": ee.List(sizes)}).getInfo()
        return {"fire_days": [{"date": d.isoformat(), "hotspots": int((r["sums"] or {}).get(f"d{i}") or 0), "has_data": r["sizes"][i] > 0}
                              for i, d in enumerate(days)]}
    return _cached(("national", tuple(box), name), run, hours=1)


def layers() -> dict:
    return _cached(("layers",), _layers, hours=1)


def _layers() -> dict:
    out = {}
    try:
        mu = ee.Image(GEDI_L4B).select("MU")
        out["carbon"] = mu.updateMask(mu.gt(5)).getMapId({"min": 0, "max": 350, "palette": ["#0b2a1f", "#0f6b4a", "#2fbf83", "#9ff2c9"]})["tile_fetcher"].url_format
    except Exception as e:  # noqa: BLE001
        out["carbon_error"] = str(e)[:200]
    try:
        f = _firms(3).count().selfMask()
        out["fires"] = f.focalMax(1500, "circle", "meters").getMapId({"min": 1, "max": 3, "palette": ["#ffb347", "#ff6a3d", "#ff2d55"]})["tile_fetcher"].url_format
    except Exception as e:  # noqa: BLE001
        out["fires_error"] = str(e)[:200]
    return out


# ------------------------------------------------------------------ public

FEEDS = [("BMKG", bmkg, {"indonesia"}), ("USGS", usgs, {"indonesia", "world"}), ("GDACS", gdacs, {"indonesia", "world"}),
         ("NASA EONET", eonet, {"indonesia", "world"}), ("MAGMA Indonesia volcanoes", magma, {"indonesia"}),
         ("Smithsonian GVP", gvp, {"indonesia", "world"}), ("PetaBencana.id reports", petabencana, {"indonesia"}),
         ("BMKG weather warnings", bmkg_nowcast, {"indonesia"}),
         ("NASA FIRMS", fire_clusters, {"indonesia"}), ("RADD forest alerts", radd_clusters, {"indonesia"}),
         ("CHIRPS drought", drought_zones, {"indonesia"})]

# Earthquakes and fire clusters are frequent; cap each hazard so rarer ones (storm, flood, drought, volcano,
# forest disturbance) always keep their place on the map.
TYPE_CAP = {"earthquake": 14, "fire": 12}
MAX_EVENTS = 70


def _balanced(events: list[dict]) -> list[dict]:
    ts = lambda e: datetime.fromisoformat(e["time"].replace("Z", "+00:00")).timestamp()  # noqa: E731
    events = sorted(events, key=lambda e: (-e["severity"], -ts(e)))
    taken, n = [], {}
    for e in events:
        if n.get(e["type"], 0) >= TYPE_CAP.get(e["type"], 12):
            continue
        n[e["type"]] = n.get(e["type"], 0) + 1
        taken.append(e)
    return taken[:MAX_EVENTS]


EE_FEEDS = (fire_clusters, radd_clusters, drought_zones)
WEB_BUDGET_S = 15          # web feeds that have not answered by then are skipped for this round
EE_BUDGET_S = 170          # Earth Engine feeds (Vercel allows 300 s per request)


def _timed(fn, box):
    s = time.time()
    got = fn(box)
    return got, round(time.time() - s, 1)


def build(region: str, quick: bool = False) -> dict:
    """Every feed at once: the web feeds (seconds) and the Earth Engine feeds, national fire series and map layers
    (cached, so a refresh only computes what changed) run in parallel; carbon per event follows."""
    box = REGIONS[region]
    t0 = time.time()
    sources, events = [], []
    ee_ok = not quick           # quick: web feeds only, in seconds; Earth Engine follows with the full build
    if ee_ok:
        try:
            ee_client.require()
        except Exception as e:  # noqa: BLE001
            ee_ok = False
            sources.append({"name": "Earth Engine", "ok": False, "count": 0, "error": str(e)[:300]})
    pool = ThreadPoolExecutor(max_workers=16)
    jobs = {}
    for name, fn, where in FEEDS:
        if region not in where or (fn in EE_FEEDS and not ee_ok):
            continue
        jobs[pool.submit(_timed, fn, box)] = (name, fn in EE_FEEDS)
    f_nat = pool.submit(national, box, region) if ee_ok else None
    f_lay = pool.submit(layers) if ee_ok else None
    web = [f for f, (_, is_ee) in jobs.items() if not is_ee]
    wait(web, timeout=WEB_BUDGET_S)
    wait([f for f, (_, is_ee) in jobs.items() if is_ee] + [x for x in (f_nat, f_lay) if x], timeout=max(5, EE_BUDGET_S - (time.time() - t0)))
    for f, (name, is_ee) in jobs.items():
        if not f.done():
            sources.append({"name": name, "ok": False, "count": 0, "error": f"no answer within {WEB_BUDGET_S if not is_ee else EE_BUDGET_S} s; skipped this round"})
            continue
        try:
            got, secs = f.result()
            events += got
            sources.append({"name": name, "ok": True, "count": len(got), "seconds": secs})
        except Exception as e:  # noqa: BLE001
            sources.append({"name": name, "ok": False, "count": 0, "error": str(e)[:200]})
    events = _dedupe(events)
    if region == "indonesia":                       # drop Malaysia, the Philippines, PNG, Timor-Leste, ... (box is a rectangle)
        from . import region as R
        events, dropped = R.filter_events(events)
        sources.append({"name": "Indonesia border filter", "ok": True, "count": dropped,
                        "note": "events outside Indonesian land and its 200 nm sea zone removed"})
    events = _balanced(events)

    carbon_ok, nat, lay = ee_ok, {}, {}
    if ee_ok:
        try:
            enrich(events)
            sources.append({"name": "Earth Engine carbon", "ok": True, "count": len(events)})
        except Exception as e:  # noqa: BLE001
            carbon_ok = False
            sources.append({"name": "Earth Engine carbon", "ok": False, "count": 0, "error": str(e)[:300]})
            traceback.print_exc()
        for fut, label in ((f_nat, "national"), (f_lay, "layers")):
            try:
                val = fut.result(timeout=1) if fut and fut.done() else {}
            except Exception as e:  # noqa: BLE001
                val = {}
                sources.append({"name": f"Earth Engine {label}", "ok": False, "count": 0, "error": str(e)[:200]})
            if label == "national":
                nat = val
            else:
                lay = val
    pool.shutdown(wait=False, cancel_futures=True)
    try:                                            # keep every event, so the calendar can show it later
        from . import history
        history.archive(events)
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    by_type: dict = {}
    for e in events:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    exposed = [e for e in events if e.get("co2e_t") is not None]
    top = max(exposed, key=lambda e: e["co2e_t"], default=None)
    fire_days = nat.get("fire_days", [])
    last3 = [d["hotspots"] for d in fire_days[-4:] if d["has_data"]]
    return {
        "region": region, "bbox": box, "updated_at": _iso(_now()), "seconds": round(time.time() - t0, 1),
        "simulated": False, "carbon_ok": carbon_ok, "complete": not quick,
        "summary": {
            "events": len(events), "by_type": by_type,
            "co2e_exposed_t": sum(e.get("co2e_t", 0) for e in exposed),
            "forest_exposed_ha": sum(e.get("forest_ha", 0) for e in exposed),
            "hotspots_72h": sum(last3) if last3 else None,
            "quakes_m5": sum(1 for e in events if e["type"] == "earthquake" and e["severity"] >= 2),
            "volcanoes": by_type.get("volcano", 0),
            "most_exposed": {k: top[k] for k in ("id", "title", "place", "co2e_t", "radius_km")} if top else None,
        },
        "fire_days": fire_days, "events": events, "sources": sources, "layers": lay,
        "note": "Carbon is above-ground live biomass on green land inside each event's impact radius: "
                "green area (ESA WorldCover) x mean AGBD (GEDI L4B, 1 km) x 0.47 x 44/12. It is stock at risk, "
                "not carbon lost. Soil carbon and below-ground biomass are shown separately and not added. Radii overlap where events are close.",
    }


_building: dict = {}


def _save(region: str, data: dict) -> None:
    _cache[region] = (time.time(), data)
    try:
        (config.CACHE_DIR / f"live-{region}.json").write_text(json.dumps(data))
    except OSError:
        pass
    if config.DATABASE_URL:
        try:
            from .db import kv_set
            kv_set(f"live:{region}", data)
        except Exception:  # noqa: BLE001
            traceback.print_exc()


def _full(region: str) -> dict:
    """Build a fresh snapshot (one build at a time per region; callers that arrive meanwhile get the same result)."""
    with _locks[region]:
        hit = _cache.get(region)
        if hit and time.time() - hit[0] < 60 and hit[1].get("complete"):
            return hit[1]
        data = build(region)
        _save(region, data)
        return data


def _kick(region: str) -> None:
    """Refresh in the background (always-on server only)."""
    if config.SERVERLESS or (_building.get(region) and _building[region].is_alive()):
        return
    t = threading.Thread(target=lambda: (_full(region) if not _locks[region].locked() else None), daemon=True)
    _building[region] = t
    t.start()


def get(region: str = "indonesia", refresh: bool = False, complete: bool = False) -> dict:
    """Answers at once. A fresh snapshot (under 10 min) is returned as it is; otherwise the last snapshot comes back
    immediately with "pending": true and a fresh one is built (in the background, or by the browser's follow-up
    request with complete=1 on serverless hosting). refresh / complete wait for the fresh snapshot."""
    region = region if region in REGIONS else "indonesia"
    if config.SIMULATE_EE:
        from . import sim
        return sim.live(region)
    hit = _cache.get(region)
    fresh = hit and time.time() - hit[0] < TTL_S and hit[1].get("complete", True)
    if fresh and not refresh:
        return hit[1]
    if refresh or complete:
        return _full(region)
    if config.SERVERLESS:   # one shared snapshot through the database
        try:
            from .db import kv_get
            snap, age = kv_get(f"live:{region}")
        except Exception:  # noqa: BLE001
            snap, age = None, None
        if snap and age is not None and age < SERVERLESS_TTL_S:
            _cache[region] = (time.time() - age, snap)
            return snap
        if snap:
            return snap | {"stale": True, "pending": True}
    snap = (hit[1] if hit else None) or cached_or_none(region)
    if snap:
        _kick(region)
        return snap | {"stale": True, "pending": True}
    quick = build(region, quick=True)      # first time ever: web feeds now (seconds), the rest follows
    _cache[region] = (time.time() - TTL_S + 30, quick)
    _kick(region)
    return quick | {"pending": True}


def warm_forever():
    """Background refresher so the home page opens instantly."""
    while True:
        try:
            get("indonesia", refresh=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(TTL_S)


def cached_or_none(region: str):
    hit = _cache.get(region)
    if hit:
        return hit[1]
    p = config.CACHE_DIR / f"live-{region}.json"
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return None
    if config.DATABASE_URL:
        from .db import kv_get
        return kv_get(f"live:{region}")[0]
    return None


# ------------------------------------------------------------------ wind + rain (NOAA GFS 0.25° via Earth Engine)

GFS = "NOAA/GFS0P25"
WX_GRID = {"indonesia": ([86.0, -18.0, 150.0, 14.0], 1.5), "world": ([-180.0, -60.0, 180.0, 72.0], 6.0)}
_wx: dict = {}


def weather(region: str = "indonesia") -> dict:
    """Current 10 m wind and precipitation on a regular grid, for the animated map layer."""
    region = region if region in WX_GRID else "indonesia"
    if config.SIMULATE_EE:
        from . import sim
        return sim.weather(region)
    hit = _wx.get(region)
    if hit and time.time() - hit[0] < 2700:
        return hit[1]
    ee_client.require()
    (w, s, e, n), step = WX_GRID[region]
    nx, ny = int(round((e - w) / step)) + 1, int(round((n - s) / step)) + 1
    pts = [ee.Feature(ee.Geometry.Point([w + i * step, s + j * step]), {"k": j * nx + i}) for j in range(ny) for i in range(nx)]
    now_ms = int(_now().timestamp() * 1000)
    col = (ee.ImageCollection(GFS).filter(ee.Filter.gte("forecast_time", now_ms - 3 * 3600_000))
           .filter(ee.Filter.lte("forecast_time", now_ms + 3 * 3600_000)))
    col = col.filter(ee.Filter.eq("creation_time", col.aggregate_max("creation_time")))
    img = ee.Image(col.sort("forecast_time").first())
    bands = ["u_component_of_wind_10m_above_ground", "v_component_of_wind_10m_above_ground",
             "precipitation_rate", "total_cloud_cover_entire_atmosphere"]
    fc = img.select(bands, ["u", "v", "p", "c"]).reduceRegions(ee.FeatureCollection(pts), ee.Reducer.first(), 27830)
    feats = fc.getInfo().get("features", [])
    meta = ee.Dictionary({"f": img.get("forecast_time"), "c": img.get("creation_time")}).getInfo()
    size = nx * ny
    u, v, p, c = [0.0] * size, [0.0] * size, [0.0] * size, [0.0] * size
    for f in feats:
        q = f["properties"]
        k = int(q["k"])
        u[k], v[k] = round(q.get("u") or 0, 2), round(q.get("v") or 0, 2)
        p[k] = round((q.get("p") or 0) * 3600, 2)   # kg m-2 s-1 -> mm per hour
        c[k] = round(q.get("c") or 0)
    speeds = [math.hypot(a, b) for a, b in zip(u, v)]
    out = {"region": region, "grid": {"lon0": w, "lat0": s, "dlon": step, "dlat": step, "nx": nx, "ny": ny,
                                      "u": u, "v": v, "p": p, "c": c},
           "valid_time": _iso(datetime.fromtimestamp(meta["f"] / 1000, timezone.utc)) if meta.get("f") else None,
           "model_run": _iso(datetime.fromtimestamp(meta["c"] / 1000, timezone.utc)) if meta.get("c") else None,
           "mean_wind_ms": round(sum(speeds) / len(speeds), 1) if speeds else None,
           "raining_pct": round(100 * sum(1 for x in p if x >= 0.2) / size, 1) if size else None,
           "source": "NOAA GFS 0.25° via Google Earth Engine"}
    _wx[region] = (time.time(), out)
    return out
