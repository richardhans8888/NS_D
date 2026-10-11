"""The 28 candidate stress-test cases, ported from 00_count_gedi.js.

type A = input corrupted, biomass UNCHANGED  -> false-alarm test
type B = biomass GENUINELY changed           -> detection test

Event dates are approximate. Verify each against PVMBG / MAGMA Indonesia,
BNPB, or the Smithsonian GVP before using it in the paper.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

GEDI_START = date(2019, 4, 18)
GEDI_END_DEFAULT = date(2025, 7, 9)  # replaced by the live value from Earth Engine
# GEDI sat in storage on the ISS. Approximate; `check` measures it from the data.
GEDI_STORAGE_GAP = (date(2023, 3, 17), date(2024, 4, 26))
NEAR_GAP_DAYS = 30


@dataclass(frozen=True)
class Case:
    id: str
    type: str          # 'A' or 'B'
    group: str         # ash, haze, tidal, cloud, drought, volcanic, fire, conversion, geohazard
    name: str
    lon: float
    lat: float
    event: str         # ISO date, 'continuous' or 'ongoing'
    mechanism: str

    @property
    def event_date(self) -> date | None:
        try:
            return date.fromisoformat(self.event)
        except ValueError:
            return None

    @property
    def event_kind(self) -> str:
        return "date" if self.event_date else self.event


_RAW = [
    # ---------- TYPE A — ash ----------
    ("A01", "A", "ash", "Anak Krakatau ashfall", 105.42, -6.10, "2026-09-04", "volcanic ash on leaves"),
    ("A02", "A", "ash", "Merapi ashfall", 110.45, -7.54, "2023-03-11", "volcanic ash on leaves"),
    ("A03", "A", "ash", "Semeru ashfall (outer zone)", 112.92, -8.05, "2021-12-04", "volcanic ash on leaves"),
    ("A04", "A", "ash", "Sinabung ashfall", 98.39, 3.17, "2020-08-10", "volcanic ash on leaves"),
    ("A05", "A", "ash", "Lewotobi Laki-laki ashfall", 122.78, -8.54, "2024-11-03", "volcanic ash on leaves"),
    # ---------- TYPE A — smoke haze ----------
    ("A06", "A", "haze", "Riau peat haze (outside scars)", 101.50, 0.50, "2019-09-15", "smoke blocks optical"),
    ("A07", "A", "haze", "South Sumatra haze (OKI)", 105.00, -3.20, "2019-09-20", "smoke blocks optical"),
    ("A08", "A", "haze", "C. Kalimantan haze (Palangkaraya)", 113.90, -2.20, "2023-10-05", "smoke blocks optical"),
    ("A09", "A", "haze", "W. Kalimantan haze (Ketapang)", 110.00, -1.85, "2019-09-15", "smoke blocks optical"),
    # ---------- TYPE A — tidal inundation ----------
    ("A10", "A", "tidal", "Mangrove tidal — Segara Anakan", 108.80, -7.70, "continuous", "water under canopy"),
    ("A11", "A", "tidal", "Mangrove tidal — Berau delta", 117.50, 2.10, "continuous", "water under canopy"),
    ("A12", "A", "tidal", "Mangrove tidal — Bintuni Bay, Papua", 133.50, -2.30, "continuous", "water under canopy"),
    # ---------- TYPE A — cloud and phenology ----------
    ("A13", "A", "cloud", "Monsoon cloud — W. Papua interior", 132.50, -2.00, "2023-01-15", "persistent cloud"),
    ("A14", "A", "drought", "Drought leaf-drop — Java teak (Cepu)", 111.55, -7.15, "2023-09-01", "leaves fall, wood stays"),
    ("A15", "A", "drought", "Drought savanna — Sumba, NTT", 119.90, -9.70, "2019-09-01", "seasonal browning"),
    ("A16", "A", "drought", "Drought savanna — Baluran, E. Java", 114.40, -7.85, "2023-09-01", "seasonal browning"),
    # ---------- TYPE B — volcanic destruction ----------
    ("B01", "B", "volcanic", "Semeru pyroclastic flow", 112.93, -8.13, "2021-12-04", "vegetation destroyed"),
    ("B02", "B", "volcanic", "Sunda Strait tsunami", 105.60, -6.40, "2018-12-22", "coastal forest destroyed"),
    # ---------- TYPE B — fire ----------
    ("B03", "B", "fire", "Peat fire burn scar — OKI", 105.20, -3.40, "2019-09-20", "combustion loss"),
    ("B04", "B", "fire", "Peat fire burn scar — C. Kalimantan", 114.20, -2.45, "2023-10-05", "combustion loss"),
    # ---------- TYPE B — land conversion ----------
    ("B05", "B", "conversion", "Oil palm conversion — Riau", 101.80, 0.20, "ongoing", "clear-cut"),
    ("B06", "B", "conversion", "Oil palm conversion — C. Kalimantan", 113.00, -2.50, "ongoing", "clear-cut"),
    ("B07", "B", "conversion", "Mangrove to aquaculture — Demak", 110.60, -6.90, "ongoing", "mangrove cleared"),
    ("B08", "B", "conversion", "Nickel mining — Morowali, Sulawesi", 121.90, -2.60, "ongoing", "forest stripped"),
    ("B09", "B", "conversion", "Forest conversion — Merauke, Papua", 140.30, -8.00, "ongoing", "clear-cut"),
    # ---------- TYPE B — geohazard ----------
    ("B10", "B", "geohazard", "Palu earthquake landslides", 119.90, -0.90, "2018-09-28", "vegetation stripped"),
    ("B11", "B", "geohazard", "Cianjur earthquake landslides", 107.10, -6.80, "2022-11-21", "vegetation stripped"),
    ("B12", "B", "geohazard", "Cyclone Seroja windthrow — Lembata", 123.40, -8.40, "2021-04-04", "windthrow + flooding"),
]

CASES: list[Case] = [Case(*r) for r in _RAW]
BY_ID: dict[str, Case] = {c.id: c for c in CASES}


def get(case_id: str) -> Case:
    try:
        return BY_ID[case_id.upper()]
    except KeyError:
        raise KeyError(f"Unknown case '{case_id}'. Valid: {', '.join(BY_ID)}")


def batch(n: int) -> list[Case]:
    """Same batching as the JS script: 3 batches of ~10."""
    per = math.ceil(len(CASES) / 3)
    lo = (n - 1) * per
    return CASES[lo:lo + per]


# ------------------------------------------------------------------ geometry

def bounds(c: Case, box_km: float) -> list[float]:
    """[west, south, east, north] of a box with half-width box_km around the point."""
    dlat = box_km / 110.574
    dlon = box_km / (111.320 * math.cos(math.radians(c.lat)))
    return [round(c.lon - dlon, 5), round(c.lat - dlat, 5),
            round(c.lon + dlon, 5), round(c.lat + dlat, 5)]


def _overlap_frac(a: list[float], b: list[float]) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return (w * h) / area if area else 0.0


def overlaps(c: Case, box_km: float) -> list[dict]:
    """Other cases whose boxes overlap this one. Shared footprints must be
    de-duplicated before spatial block CV, or training leaks into test."""
    me = bounds(c, box_km)
    out = []
    for o in CASES:
        if o.id == c.id:
            continue
        f = _overlap_frac(me, bounds(o, box_km))
        if f > 0:
            out.append({"id": o.id, "fraction": round(f, 3)})
    return sorted(out, key=lambda x: -x["fraction"])


# ------------------------------------------------------------------ flags

def flags(c: Case, gedi_end: date = GEDI_END_DEFAULT) -> dict:
    d = c.event_date
    g0, g1 = GEDI_STORAGE_GAP
    pre_gedi = bool(d and d < GEDI_START)
    in_gap = bool(d and g0 <= d <= g1)
    near_gap = bool(d and not in_gap and (
        timedelta(0) <= g0 - d <= timedelta(days=NEAR_GAP_DAYS)
        or timedelta(0) <= d - g1 <= timedelta(days=NEAR_GAP_DAYS)))
    after_end = bool(d and d > gedi_end)

    warnings = []
    if pre_gedi:
        warnings.append("Event predates GEDI (2019-04-18): no GEDI labels before the event. Use ESA CCI Biomass.")
    if in_gap:
        warnings.append("Event falls in the GEDI storage gap (~Mar 2023–Apr 2024): no GEDI footprints at the event.")
    if near_gap:
        warnings.append("Event is within 30 days of the GEDI storage gap: little or no GEDI on one side of it.")
    if after_end:
        warnings.append(f"Event is after the last GEDI data ({gedi_end.isoformat()}): no labels at or after the event.")

    if c.type == "A":
        label_source = "None needed: drift test (biomass assumed constant)"
    elif pre_gedi:
        label_source = "ESA CCI Biomass (before) + GEDI (after)"
    elif c.event_kind == "ongoing":
        label_source = "GEDI + Hansen loss year"
    elif after_end:
        label_source = "No GEDI after event"
    else:
        label_source = "GEDI before and after event"

    return {
        "pre_gedi": pre_gedi,
        "in_storage_gap": in_gap,
        "near_storage_gap": near_gap,
        "after_gedi_end": after_end,
        "label_source": label_source,
        "warnings": warnings,
    }


# ------------------------------------------------------------------ time windows

def _w(s: date, e: date, label: str) -> dict:
    return {"start": s.isoformat(), "end": e.isoformat(), "label": label}


def _minus_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year - 1, day=28)


def windows(c: Case, today: date | None = None) -> dict:
    """Default before / during / after / control composite windows.
    These are starting points; tune them per case once you have looked at the imagery."""
    today = today or date.today()
    d = c.event_date

    if c.event_kind == "continuous":
        out = {
            "before": _w(date(2024, 1, 1), date(2024, 7, 1), "Jan–Jun 2024"),
            "during": _w(date(2024, 7, 1), date(2025, 1, 1), "Jul–Dec 2024"),
            "after": None, "control": None,
            "note": "Tidal cases need per-scene tide state; these composites are visual context only.",
        }
    elif c.event_kind == "ongoing":
        out = {
            "before": _w(date(2019, 1, 1), date(2020, 1, 1), "2019"),
            "during": None,
            "after": _w(date(2024, 1, 1), date(2025, 1, 1), "2024"),
            "control": None,
            "note": "Conversion is dated per pixel with the Hansen loss-year layer.",
        }
    else:
        D = lambda n: d + timedelta(days=n)  # noqa: E731
        if c.type == "A":
            if c.group == "drought":
                b, du = (D(-150), D(-90)), (D(0), D(45))
            elif c.group == "haze":
                b, du = (D(-90), D(-30)), (D(0), D(30))
            else:
                b, du = (D(-75), D(-5)), (D(0), D(21))
            a = (D(60), D(150))
        else:
            b, du, a = (D(-365), D(-15)), (D(0), D(30)), (D(60), D(240))
        ctrl = (_minus_year(du[0]), _minus_year(du[1]))
        out = {
            "before": _w(*b, "Before"),
            "during": _w(*du, "During"),
            "after": _w(*a, "After"),
            "control": _w(*ctrl, "Control (same window, year before)"),
            "note": "Default windows. Tune per case.",
        }

    for k in ("before", "during", "after", "control"):
        w = out.get(k)
        if w and date.fromisoformat(w["start"]) > today:
            out[k] = None  # not happened yet
        elif w and date.fromisoformat(w["end"]) > today:
            w["end"] = today.isoformat()
            w["label"] += " (so far)"
    return out


def to_dict(c: Case, box_km: float = 40, gedi_end: date = GEDI_END_DEFAULT) -> dict:
    return {
        "id": c.id, "type": c.type, "group": c.group, "name": c.name,
        "lon": c.lon, "lat": c.lat, "event": c.event, "event_kind": c.event_kind,
        "mechanism": c.mechanism,
        "bounds": bounds(c, box_km),
        "flags": flags(c, gedi_end),
        "overlaps": overlaps(c, box_km),
        "windows": windows(c),
    }
