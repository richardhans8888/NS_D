"""Carbon-flow predictor: how much carbon a disaster releases, and where it goes.

Input: the change-detection result for the project area (affected patches with their carbon stock) and the event.

1. How much  - every affected patch is a source. Its carbon (above-ground from GEDI + roots) is split into
               burned at once (fire: IPCC combustion factor; FORMIND fire mortality from burn severity),
               killed and left to decay (FORMIND dead-wood decay at the site's climate: 70 % to the air, 30 % to soil),
               and "at risk" (flooded / stressed vegetation that is not yet dead).
2. Where, now  - a Lagrangian particle model: 600 parcels of CO2 leave the sources and are carried hour by hour by the
               wind field (Open-Meteo, 7 x 7 grid of points around the area, 10 m and 850 hPa levels) with turbulent
               spreading. Output per hour: where the CO2 is (cells with tonnes and the column CO2 increase in ppm),
               the plume centre, spread, area, share over sea, and the cities under it.
3. Where, years - the slow release from decaying wood drifts with the prevailing wind of the last 12 months (rose of
               directions, tonnes per direction in the first year).
4. Where, for good - once in the air, CO2 is shared between the atmosphere, ocean and land sinks
               (Global Carbon Budget 2023, 2013-2022 means).
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import requests

from . import allometry as A

from .constants import CO2_PER_C, COMBUSTION, DEFAULT_AET_MM, ROOT_SHOOT as ROOTS   # one set of constants for the system
DEFAULT_DNBR = 0.44                     # Key & Benson 2006: lower bound of moderate-high severity (burned class is dNBR >= 0.27)
AIR_MOL_M2 = 356_600                    # moles of air in a 1 m2 column (10,330 kg / 0.02897 kg/mol)
K_DIFF = 5000.0                         # horizontal eddy diffusivity, m2/s (mesoscale)
N_PART = 600
HOURS = [1, 3, 6, 12, 24, 48, 72]
SINKS = {"atmosphere": 5.2, "ocean": 2.9, "land": 3.3}   # GtC/yr, Global Carbon Budget 2023 (Friedlingstein et al. 2023), 2013-2022
UA = {"User-Agent": "NusaCarbon/1.0 (carbon-flow predictor)"}
_cache: dict = {}
_lock = threading.Lock()

CITIES = [  # name, lon, lat (approximate centres)
    ("Banda Aceh", 95.32, 5.55), ("Medan", 98.67, 3.59), ("Pekanbaru", 101.45, 0.51), ("Padang", 100.35, -0.95), ("Jambi", 103.61, -1.61),
    ("Palembang", 104.76, -2.98), ("Bengkulu", 102.26, -3.80), ("Bandar Lampung", 105.26, -5.43), ("Pangkal Pinang", 106.11, -2.13),
    ("Batam", 104.03, 1.13), ("Singapore", 103.82, 1.35), ("Johor Bahru", 103.76, 1.49), ("Kuala Lumpur", 101.69, 3.14),
    ("Jakarta", 106.85, -6.21), ("Serang", 106.15, -6.12), ("Bandung", 107.61, -6.91), ("Cianjur", 107.14, -6.82), ("Semarang", 110.42, -6.97),
    ("Yogyakarta", 110.37, -7.80), ("Surabaya", 112.75, -7.25), ("Malang", 112.63, -7.98), ("Lumajang", 113.22, -8.13), ("Denpasar", 115.22, -8.65),
    ("Mataram", 116.12, -8.58), ("Kupang", 123.60, -10.17), ("Dili", 125.57, -8.56), ("Pontianak", 109.34, -0.03), ("Kuching", 110.35, 1.55),
    ("Palangka Raya", 113.92, -2.21), ("Banjarmasin", 114.59, -3.32), ("Balikpapan", 116.83, -1.27), ("Samarinda", 117.15, -0.50),
    ("Kota Kinabalu", 116.07, 5.98), ("Bandar Seri Begawan", 114.94, 4.90), ("Makassar", 119.43, -5.15), ("Palu", 119.87, -0.90),
    ("Mamuju", 118.89, -2.68), ("Kendari", 122.51, -3.97), ("Gorontalo", 123.06, 0.54), ("Manado", 124.84, 1.47), ("Ternate", 127.38, 0.79),
    ("Ambon", 128.18, -3.70), ("Sorong", 131.25, -0.88), ("Jayapura", 140.67, -2.53), ("Merauke", 140.40, -8.49), ("Darwin", 130.84, -12.46),
    ("Davao", 125.61, 7.07), ("Manila", 120.98, 14.60), ("Kuantan", 103.33, 3.81),
]


# ------------------------------------------------------------------ small helpers

def _km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


def _bearing(lon1, lat1, lon2, lat2) -> float:
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1))
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(deg: float) -> str:
    return ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"][int((deg % 360) / 22.5 + 0.5) % 16]


def _get(url: str, params: dict, timeout: int = 25):
    r = requests.get(url, params=params, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _land_polys():
    p = Path(__file__).resolve().parent / "data" / "region_indonesia.json"
    try:
        j = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return []
    out = []
    for g in [j.get("IDN")] + list((j.get("others") or {}).values()):
        if not g:
            continue
        for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            ring = np.asarray(poly[0], float)
            out.append((ring[:, 0].min(), ring[:, 1].min(), ring[:, 0].max(), ring[:, 1].max(), ring))
    return out


_LAND = None


def on_land(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Point-in-polygon against the Natural Earth coastlines bundled with the app."""
    global _LAND
    if _LAND is None:
        _LAND = _land_polys()
    inside = np.zeros(len(lon), bool)
    x0, x1, y0, y1 = lon.min(), lon.max(), lat.min(), lat.max()
    for bx0, by0, bx1, by1, ring in _LAND:
        if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
            continue
        sel = (lon >= bx0) & (lon <= bx1) & (lat >= by0) & (lat <= by1) & ~inside
        if not sel.any():
            continue
        px, py = lon[sel], lat[sel]
        xi, yi = ring[:-1, 0], ring[:-1, 1]
        xj, yj = ring[1:, 0], ring[1:, 1]
        c = ((yi[None, :] > py[:, None]) != (yj[None, :] > py[:, None])) & \
            (px[:, None] < (xj - xi)[None, :] * (py[:, None] - yi[None, :]) / np.where(yj - yi == 0, 1e-12, yj - yi)[None, :] + xi[None, :])
        hit = (c.sum(axis=1) % 2) == 1
        idx = np.nonzero(sel)[0]
        inside[idx[hit]] = True
    return inside


# ------------------------------------------------------------------ 1. how much

_clim_cache: dict = {}


def site_climate(lon: float, lat: float) -> dict:
    """Last 12 months at the site (ERA5 via Open-Meteo): actual evapotranspiration for the decay rate, and the prevailing
    drift of the air. AET from rainfall and reference ET with Fu's Budyko curve. Kept 12 h per ~10 km."""
    key = (round(lon, 1), round(lat, 1))
    hit = _clim_cache.get(key)
    if hit and time.time() - hit[0] < 43200:
        return hit[1]
    out = _site_climate(lon, lat)
    if out.get("ok"):
        _clim_cache[key] = (time.time(), out)
    return out


def _site_climate(lon: float, lat: float) -> dict:
    end = date.today() - timedelta(days=7)
    start = end - timedelta(days=365)
    try:
        d = _get("https://archive-api.open-meteo.com/v1/archive", {
            "latitude": round(lat, 3), "longitude": round(lon, 3), "start_date": start.isoformat(), "end_date": end.isoformat(),
            "daily": "precipitation_sum,et0_fao_evapotranspiration,wind_direction_10m_dominant,wind_speed_10m_max",
            "wind_speed_unit": "kmh", "timezone": "UTC"})["daily"]
        rain = float(np.nansum(np.array(d["precipitation_sum"], float)))
        et0 = float(np.nansum(np.array(d["et0_fao_evapotranspiration"], float)))
        dirs = np.array(d["wind_direction_10m_dominant"], float)
        spd = np.array(d["wind_speed_10m_max"], float)
        return {"ok": True, "aet_mm": round(A.aet_budyko(rain, et0)), "rain_mm": round(rain), "et0_mm": round(et0),
                "dirs": dirs, "speeds": spd, "period": f"{start} to {end}",
                "source": "ERA5 via Open-Meteo archive; AET from rain and reference ET (Fu's Budyko curve, omega 2.6)"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "aet_mm": DEFAULT_AET_MM, "dirs": None, "speeds": None, "error": str(e)[:160],
                "source": "default AET 1,300 mm/yr (wet tropical lowland); weather service unreachable"}


def pools(dead_t: float, burned_t: float, aet: float, years: int = 50) -> dict:
    """FORMIND 4-pool carbon cycle in t CO2e per year: burned (air at t=0), decay to air, soil, still dead wood."""
    k, steps = A.deadwood_k(aet), 12
    dt = 1 / steps
    dead, fast, slow, air_d = dead_t, 0.0, 0.0, 0.0
    out = {"year": [0], "burned": [round(burned_t, 1)], "decay_air": [0.0], "soil": [0.0], "dead": [round(dead, 1)]}
    for y in range(1, years + 1):
        for _ in range(steps):
            dec = k * dead * dt
            dead -= dec
            air_d += 0.7 * dec
            fast += 0.985 * 0.3 * dec
            slow += 0.015 * 0.3 * dec
            rf, rs = A.SOIL_K["fast"] * fast * dt, A.SOIL_K["slow"] * slow * dt
            fast -= rf; slow -= rs; air_d += rf + rs
        out["year"].append(y)
        out["burned"].append(round(burned_t, 1)); out["decay_air"].append(round(air_d, 1))
        out["soil"].append(round(fast + slow, 1)); out["dead"].append(round(dead, 1))
    return out


def _air_at(p: dict, y: int) -> float:
    return p["burned"][y] + p["decay_air"][y]


def budget(change: dict, event: dict | None, scenario: dict, aet: float) -> dict:
    """Split every affected patch's carbon into burned now / killed and decaying / at risk."""
    ev_type = (event or {}).get("type") or ""
    dnbr = scenario.get("dnbr")
    if dnbr is None:
        dnbr = max(DEFAULT_DNBR, float((change.get("indices") or {}).get("dnbr_mean") or 0))
    sev = A.severity_from_dnbr(dnbr)
    p_fire = A.fire_mortality_biomass(sev, 3)          # share of the stand's biomass killed (big trees survive better)
    canopy_fate = scenario.get("canopy_fate") or ("burn" if ev_type in ("fire", "volcano") else "rot")
    flood_m = float(scenario.get("flooded_mortality", 0.0))
    stress_m = float(scenario.get("stressed_mortality", 0.0))
    rules = {
        "burned": {"mortality": p_fire, "burn": COMBUSTION,
                   "why": f"FORMIND fire mortality: {round(100 * p_fire)} % of the biomass killed at severity {sev:.2f} (dNBR {dnbr:.2f}), weighted over a tropical stem-size distribution; {round(100 * COMBUSTION)} % of the killed trees' above-ground biomass burns (IPCC)"},
        "canopy_loss": {"mortality": 1.0, "burn": COMBUSTION if canopy_fate == "burn" else 0.0, "timber": 0.5 if canopy_fate == "timber" else 0.0,
                        "why": {"burn": "canopy removed and the debris burned (IPCC combustion factor 0.32)",
                                "rot": "canopy removed; the wood is left on site to decay",
                                "timber": "canopy removed; half the stem wood is taken as timber (stored), the rest decays"}[canopy_fate]},
        "flooded": {"mortality": flood_m, "burn": 0.0, "why": f"{round(100 * flood_m)} % of flooded trees assumed to die (choose in the scenario); the rest is at risk"},
        "stressed": {"mortality": stress_m, "burn": 0.0, "why": f"{round(100 * stress_m)} % of stressed vegetation assumed to die (choose in the scenario); the rest is at risk"},
    }
    classes, patches = {}, []
    for p in change.get("patches") or []:
        r = rules.get(p.get("key"))
        if not r or not p.get("affected"):
            continue
        stock = float(p.get("co2e_t") or 0) * (1 + ROOTS)            # change detection reports above-ground only
        killed = stock * r["mortality"]
        burned = killed / (1 + ROOTS) * r["burn"]                     # only above-ground biomass burns
        timber = killed / (1 + ROOTS) * r.get("timber", 0.0) * 0.65    # stem share of above-ground biomass ~65 %
        dead = killed - burned - timber
        at_risk = stock - killed
        c = classes.setdefault(p["key"], {"key": p["key"], "label": p.get("label"), "color": p.get("color"), "patches": 0, "area_ha": 0.0,
                                          "stock_t": 0.0, "killed_t": 0.0, "burned_t": 0.0, "timber_t": 0.0, "dead_t": 0.0, "at_risk_t": 0.0,
                                          "mortality": round(r["mortality"], 3), "why": r["why"]})
        c["patches"] += 1; c["area_ha"] += float(p.get("area_ha") or 0)
        for k, v in (("stock_t", stock), ("killed_t", killed), ("burned_t", burned), ("timber_t", timber), ("dead_t", dead), ("at_risk_t", at_risk)):
            c[k] += v
        patches.append({"id": p.get("id"), "key": p["key"], "label": p.get("label"), "color": p.get("color"), "centroid": p.get("centroid"),
                        "area_ha": round(float(p.get("area_ha") or 0), 2), "stock_t": stock, "killed_t": killed, "burned_t": burned,
                        "timber_t": timber, "dead_t": dead, "at_risk_t": at_risk})
    k = A.deadwood_k(aet)
    for c in classes.values():
        pc = pools(c["dead_t"], c["burned_t"], aet, 30)
        c.update({"air_1y_t": _air_at(pc, 1), "air_10y_t": _air_at(pc, 10), "air_30y_t": _air_at(pc, 30)})
        for kk in ("area_ha", "stock_t", "killed_t", "burned_t", "timber_t", "dead_t", "at_risk_t", "air_1y_t", "air_10y_t", "air_30y_t"):
            c[kk] = round(c[kk], 1)
    for p in patches:
        f = lambda y: A.air_within(p["dead_t"], p["burned_t"], aet, y)  # noqa: E731  (same pools as the classes)
        p.update({"air_now_t": round(p["burned_t"], 1), "air_1y_t": round(f(1), 1), "air_10y_t": round(f(10), 1),
                  "decay_t_per_day": round(0.7 * p["dead_t"] * k / 365, 2)})
        for kk in ("stock_t", "killed_t", "burned_t", "timber_t", "dead_t", "at_risk_t"):
            p[kk] = round(p[kk], 1)
    patches.sort(key=lambda p: -(p["burned_t"] + p["dead_t"]))
    return {"classes": list(classes.values()), "patches": patches, "severity": round(sev, 2), "dnbr_used": round(dnbr, 3),
            "fire_mortality": round(p_fire, 3), "canopy_fate": canopy_fate}


# ------------------------------------------------------------------ 2. where, the next 72 hours

def _grid_points(lon: float, lat: float, step: float = 3.0, n: int = 7):
    half = (n - 1) / 2
    lats = lat + (np.arange(n) - half) * step
    lons = lon + (np.arange(n) - half) * step
    return lons, lats


def wind_field(lon: float, lat: float, start: datetime, hours: int = 75) -> dict:
    """Hourly wind (u, v in km/h toward) on a 7 x 7 grid (3 deg, about ±1,000 km) at 10 m and 850 hPa, from `start`."""
    lons, lats = _grid_points(lon, lat)
    LO, LA = np.meshgrid(lons, lats)
    now = datetime.now(timezone.utc)
    end = start + timedelta(hours=hours)
    if start > now - timedelta(days=3):
        url, extra, src = "https://api.open-meteo.com/v1/forecast", {"past_days": 3, "forecast_days": 5}, "Open-Meteo forecast (GFS/ICON)"
        levels = ("10m", "850hPa")
    elif start >= datetime(2021, 3, 24, tzinfo=timezone.utc):
        url, extra, src = "https://historical-forecast-api.open-meteo.com/v1/forecast", \
            {"start_date": start.date().isoformat(), "end_date": end.date().isoformat()}, "Open-Meteo historical forecast"
        levels = ("10m", "850hPa")
    else:
        url, extra, src = "https://archive-api.open-meteo.com/v1/archive", \
            {"start_date": start.date().isoformat(), "end_date": end.date().isoformat()}, "ERA5 via Open-Meteo archive (100 m wind as the upper level)"
        levels = ("10m", "100m")
    vars_ = ",".join(f"wind_speed_{lv},wind_direction_{lv}" for lv in levels)
    j = _get(url, {"latitude": ",".join(f"{v:.3f}" for v in LA.ravel()), "longitude": ",".join(f"{v:.3f}" for v in LO.ravel()),
                   "hourly": vars_, "wind_speed_unit": "kmh", "timezone": "UTC", **extra}, timeout=40)
    j = j if isinstance(j, list) else [j]
    times = np.array([datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in j[0]["hourly"]["time"]])
    i0 = int(np.searchsorted(times, start.replace(minute=0, second=0, microsecond=0)))
    sl = slice(i0, i0 + hours + 1)
    U = np.zeros((2, len(lats), len(lons), len(times[sl])), np.float32)
    V = np.zeros_like(U)
    for idx, pt in enumerate(j):
        iy, ix = divmod(idx, len(lons))
        for li, lv in enumerate(levels):
            s = np.array(pt["hourly"][f"wind_speed_{lv}"], float)[sl]
            d = np.array(pt["hourly"][f"wind_direction_{lv}"], float)[sl]
            s, d = np.nan_to_num(s, nan=0.0), np.nan_to_num(d, nan=0.0)
            U[li, iy, ix] = -s * np.sin(np.radians(d))
            V[li, iy, ix] = -s * np.cos(np.radians(d))
    return {"lons": lons, "lats": lats, "U": U, "V": V, "t0": times[sl][0], "levels": levels, "source": src}


def _synthetic_field(lon: float, lat: float, start: datetime, hours: int = 75) -> dict:
    """Used only when the weather service cannot be reached: a steady south-easterly trade wind (marked as illustrative)."""
    lons, lats = _grid_points(lon, lat)
    t = np.arange(hours + 1)
    U = np.zeros((2, 7, 7, hours + 1), np.float32); V = np.zeros_like(U)
    U[0] += -10 + 3 * np.sin(2 * np.pi * t / 24); V[0] += 6
    U[1] += -22; V[1] += 4
    return {"lons": lons, "lats": lats, "U": U, "V": V, "t0": start, "levels": ("10m", "850hPa"), "source": "illustrative wind (weather service unreachable)"}


def _interp(field, li, lon, lat, th):
    lons, lats = field["lons"], field["lats"]
    fx = np.clip((lon - lons[0]) / (lons[1] - lons[0]), 0, len(lons) - 1.001)
    fy = np.clip((lat - lats[0]) / (lats[1] - lats[0]), 0, len(lats) - 1.001)
    nt = field["U"].shape[-1]
    ft = np.clip(th, 0, nt - 1.001)
    x0, y0, t0 = fx.astype(int), fy.astype(int), int(ft)
    ax, ay, at = fx - x0, fy - y0, ft - t0
    out = []
    for A_ in (field["U"], field["V"]):
        a = A_[li]
        v = 0
        for dy, wy in ((0, 1 - ay), (1, ay)):
            for dx, wx in ((0, 1 - ax), (1, ax)):
                v = v + wy * wx * ((1 - at) * a[y0 + dy, x0 + dx, t0] + at * a[y0 + dy, x0 + dx, min(t0 + 1, nt - 1)])
        out.append(v)
    return out


def particles(sources: list[dict], field: dict, release_h: float, upper_share: float, seed: int = 7) -> dict:
    """Advect N_PART parcels from the sources for 72 h. Each source: lon, lat, t (tonnes CO2 carried)."""
    rng = np.random.default_rng(seed)
    total = sum(s["t"] for s in sources) or 1.0
    counts = np.maximum(1, np.round(N_PART * np.array([s["t"] for s in sources]) / total)).astype(int)
    lon = np.concatenate([np.full(c, s["lon"]) + rng.normal(0, 0.01, c) for s, c in zip(sources, counts)])
    lat = np.concatenate([np.full(c, s["lat"]) + rng.normal(0, 0.01, c) for s, c in zip(sources, counts)])
    mass = np.concatenate([np.full(c, s["t"] / c) for s, c in zip(sources, counts)])
    level = (rng.random(len(lon)) < upper_share).astype(int)
    t_rel = rng.uniform(0, release_h, len(lon))
    dt = 0.25
    sig = math.sqrt(2 * K_DIFF * dt * 3600) / 1000          # km per sub-step
    frames, track = {}, []
    for step in range(int(72 / dt) + 1):
        th = step * dt
        if th in HOURS:
            frames[int(th)] = (lon.copy(), lat.copy(), (t_rel <= th).copy())
        if abs(th - round(th)) < 1e-9:
            live = t_rel <= th
            if live.any():
                w = mass[live]
                track.append([round(float(np.average(lon[live], weights=w)), 4), round(float(np.average(lat[live], weights=w)), 4), int(round(th))])
        if th >= 72:
            break
        move = t_rel <= th
        if not move.any():
            continue
        for li in (0, 1):
            m = move & (level == li)
            if not m.any():
                continue
            u, v = _interp(field, li, lon[m], lat[m], th)
            dx = u * dt + rng.normal(0, sig, m.sum())
            dy = v * dt + rng.normal(0, sig, m.sum())
            lat[m] += dy / 110.574
            lon[m] += dx / (111.320 * np.cos(np.radians(lat[m])))
    return {"frames": frames, "mass": mass, "track": track, "level": level}


def frames_out(sim: dict, src_lon: float, src_lat: float) -> tuple[list[dict], float]:
    """Gridded tonnes and column-CO2 increase per hour, plus plume centre, spread, sea share and cities underneath."""
    mass = sim["mass"]
    allx = np.concatenate([f[0][f[2]] for f in sim["frames"].values() if f[2].any()] or [np.array([src_lon])])
    ally = np.concatenate([f[1][f[2]] for f in sim["frames"].values() if f[2].any()] or [np.array([src_lat])])
    ext = max(allx.max() - allx.min(), ally.max() - ally.min(), 0.4)
    cell = float(np.clip(round(ext / 36, 3), 0.03, 0.5))
    out = []
    for h in HOURS:
        lon, lat, live = sim["frames"][h]
        if not live.any():
            out.append({"h": h, "mass_t": 0.0, "cells": {"type": "FeatureCollection", "features": []}, "points": []})
            continue
        x, y, w = lon[live], lat[live], mass[live]
        ix, iy = np.floor(x / cell).astype(int), np.floor(y / cell).astype(int)
        keys = {}
        for a, b, m in zip(ix, iy, w):
            keys[(a, b)] = keys.get((a, b), 0.0) + float(m)
        feats, peak = [], 0.0
        for (a, b), t in keys.items():
            x0, y0 = a * cell, b * cell
            area_m2 = (cell * 111320 * math.cos(math.radians(y0 + cell / 2))) * (cell * 110574)
            ppm = t * 1e6 / 44.0 / area_m2 / AIR_MOL_M2 * 1e6
            peak = max(peak, ppm)
            feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x0 + cell, y0], [x0 + cell, y0 + cell], [x0, y0 + cell], [x0, y0]]]},
                          "properties": {"t": round(t, 2), "ppm": round(ppm, 4)}})
        cx, cy = float(np.average(x, weights=w)), float(np.average(y, weights=w))
        d = _km(cx, cy, x, y)
        land = on_land(x, y)
        sea_pct = round(100 * float(w[~land].sum() / w.sum()), 0)
        far = _km(src_lon, src_lat, x, y)
        cities = []
        cell_t = {k: v for k, v in keys.items()}
        for name, clon, clat in CITIES:
            k = (int(math.floor(clon / cell)), int(math.floor(clat / cell)))
            nb = cell_t.get(k, 0.0)
            if nb > 0:
                cities.append({"name": name, "t": round(nb, 1), "lon": clon, "lat": clat})
        cities.sort(key=lambda c: -c["t"])
        pick = np.random.default_rng(h).choice(len(x), size=min(350, len(x)), replace=False)
        out.append({"h": h, "mass_t": round(float(w.sum()), 1), "cells": {"type": "FeatureCollection", "features": feats},
                    "centre": [round(cx, 4), round(cy, 4)], "dist_km": round(float(_km(src_lon, src_lat, cx, cy)), 1),
                    "bearing": round(_bearing(src_lon, src_lat, cx, cy)), "toward": compass(_bearing(src_lon, src_lat, cx, cy)),
                    "spread_km": round(float(np.sqrt(np.average(d ** 2, weights=w))), 1), "far_km": round(float(np.percentile(far, 95)), 1),
                    "area_km2": round(len(keys) * (cell * 111.32) * (cell * 110.57) * math.cos(math.radians(cy))),
                    "peak_ppm": round(peak, 3), "sea_pct": sea_pct, "cities": cities[:6],
                    "points": [[round(float(x[i]), 4), round(float(y[i]), 4), int(sim["level"][live][i])] for i in pick]})
    return out, cell


# ------------------------------------------------------------------ 3. where, over the years

def drift_rose(clim: dict, decay_t_year1: float) -> dict | None:
    if clim.get("dirs") is None:
        return None
    toward = (clim["dirs"] + 180) % 360
    ok = ~np.isnan(toward)
    sec = (np.round(toward[ok] / 22.5).astype(int)) % 16
    share = np.bincount(sec, minlength=16) / max(ok.sum(), 1)
    spd = clim["speeds"][ok]
    mean_spd = [round(float(spd[sec == i].mean()), 1) if (sec == i).any() else 0.0 for i in range(16)]
    s, c = np.sin(np.radians(toward[ok])).mean(), np.cos(np.radians(toward[ok])).mean()
    main = (math.degrees(math.atan2(s, c)) + 360) % 360
    return {"sectors": [{"toward_deg": i * 22.5, "toward": compass(i * 22.5), "share": round(float(share[i]), 4),
                         "t_year1": round(float(share[i] * decay_t_year1), 1), "speed_kmh": mean_spd[i]} for i in range(16)],
            "prevailing_toward": compass(main), "prevailing_deg": round(main), "steadiness": round(float(math.hypot(s, c)), 2),
            "period": clim.get("period"), "source": clim.get("source")}


# ------------------------------------------------------------------ main

def predict(geometry: dict, change: dict, event: dict | None = None, scenario: dict | None = None) -> dict:
    scenario = scenario or {}
    key = hashlib.sha1(json.dumps([[(p.get("id"), p.get("co2e_t")) for p in change.get("patches") or []], event, scenario,
                                   (change.get("windows") or {}).get("after")], sort_keys=True, default=str).encode()).hexdigest()
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
    t_start = time.time()
    ring = geometry["coordinates"][0] if geometry["type"] == "Polygon" else geometry["coordinates"][0][0]
    clon, clat = float(np.mean([p[0] for p in ring])), float(np.mean([p[1] for p in ring]))
    clim = site_climate(clon, clat)
    aet = float(clim["aet_mm"])
    b = budget(change, event, scenario, aet)
    tot = {k: round(sum(c[k] for c in b["classes"]), 1) for k in ("stock_t", "killed_t", "burned_t", "timber_t", "dead_t", "at_risk_t")}
    pl = pools(tot["dead_t"], tot["burned_t"], aet, 50)
    k = A.deadwood_k(aet)
    decay_per_day = 0.7 * tot["dead_t"] * k / 365

    # release time: the event, or now when the change has no event date
    w = change.get("windows") or {}
    ev_time = None
    if (w.get("basis") == "event") and (w.get("event") or {}).get("time"):
        try:
            ev_time = datetime.fromisoformat(str(w["event"]["time"]).replace("Z", "+00:00"))
        except ValueError:
            ev_time = None
    if ev_time is None and event and event.get("time"):
        try:
            ev_time = datetime.fromisoformat(str(event["time"]).replace("Z", "+00:00"))
        except ValueError:
            ev_time = None
    now = datetime.now(timezone.utc)
    mode = "event" if ev_time and ev_time < now - timedelta(hours=1) else "now"
    start = (ev_time if mode == "event" else now).astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    if ev_time and ev_time < datetime(1940, 1, 2, tzinfo=timezone.utc):
        start, mode = now.replace(minute=0, second=0, microsecond=0), "now"

    pulse = tot["burned_t"] > 0
    srcs = []
    for p in b["patches"]:
        if not p.get("centroid"):
            continue
        t = p["burned_t"] + (0.7 * p["dead_t"] * k / 365) * 3            # what leaves in the 72 h window
        if t > 0:
            srcs.append({"lon": float(p["centroid"][0]), "lat": float(p["centroid"][1]), "t": t})
    transport = None
    if srcs:
        try:
            field = wind_field(clon, clat, start)
        except Exception as e:  # noqa: BLE001
            field = _synthetic_field(clon, clat, start)
            field["error"] = str(e)[:160]
        sim = particles(srcs, field, release_h=12 if pulse else 72, upper_share=0.6 if pulse else 0.3)
        frames, cell = frames_out(sim, clon, clat)
        transport = {"mode": mode, "start": start.isoformat().replace("+00:00", "Z"), "wind_source": field["source"],
                     "wind_error": field.get("error"), "levels": list(field["levels"]), "particles": int(len(sim["mass"])),
                     "carried_t": round(sum(s["t"] for s in srcs), 1), "kind": "pulse" if pulse else "trickle",
                     "release_h": 12 if pulse else 72, "cell_deg": cell, "frames": frames, "track": sim["track"], "hours": HOURS,
                     "diffusivity_m2_s": K_DIFF}
    rose = drift_rose(clim, _air_at(pl, 1) - pl["burned"][1]) if tot["dead_t"] > 0 else None
    air30 = _air_at(pl, 30)
    s_tot = sum(SINKS.values())
    fate = {k2: {"share": round(v / s_tot, 3), "t_of_30y": round(air30 * v / s_tot, 1)} for k2, v in SINKS.items()}

    pts = [[p["centroid"][0], p["centroid"][1]] for p in b["patches"] if p.get("centroid")] + [[clon, clat]]
    if transport:
        for f in transport["frames"]:
            pts += [q[:2] for q in f["points"][:120]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    res = {
        "ok": True, "centre": [round(clon, 4), round(clat, 4)], "seconds": None,
        "totals": {**tot, "air_now_t": tot["burned_t"], "air_1y_t": _air_at(pl, 1), "air_10y_t": _air_at(pl, 10), "air_30y_t": air30,
                   "soil_30y_t": pl["soil"][30], "dead_10y_t": pl["dead"][10], "decay_t_per_day": round(decay_per_day, 2)},
        "ranges": _ranges(tot, aet),
        "classes": b["classes"], "patches": b["patches"][:40], "n_patches": len(b["patches"]),
        "assumptions": {"severity": b["severity"], "dnbr_used": b["dnbr_used"], "fire_mortality": b["fire_mortality"], "canopy_fate": b["canopy_fate"],
                        "combustion": COMBUSTION, "roots": ROOTS, "flooded_mortality": float(scenario.get("flooded_mortality", 0.0)),
                        "stressed_mortality": float(scenario.get("stressed_mortality", 0.0))},
        "decay": {"aet_mm": round(aet), "k_per_year": round(k, 4), "half_life_years": round(math.log(2) / k, 1), "climate_source": clim["source"],
                  "climate_period": clim.get("period")},
        "pools": pl, "transport": transport, "drift": rose, "sinks": fate,
        "bounds": [min(xs), min(ys), max(xs), max(ys)],
        "method": ("Carbon stock from the change detection (GEDI L4B above-ground biomass) plus roots (0.25 × AGB, Huang et al. 2021). "
                   "Burned: FORMIND fire mortality (Busing & Solomon 2006) weighted by biomass over a tropical stem-size distribution, and IPCC 2006 combustion factor 0.32. Killed wood decays at "
                   "k = min(1, 10^(−1.4553 + 0.0014175·AET)/12) per year (FORMIND, Sato et al. 2007), AET from the site's rain and reference ET (Fu's Budyko curve): 70 % to the air, 30 % to soil. "
                   f"Transport: {N_PART} parcels carried by hourly wind at two levels with turbulent diffusion ({int(K_DIFF)} m²/s). "
                   "Column CO₂ increase assumes the parcel's CO₂ is mixed through the whole air column (comparable with OCO-2 / OCO-3). "
                   "Long-term sinks: Global Carbon Budget 2023 (Friedlingstein et al. 2023), 2013–2022 means."),
    }
    res["seconds"] = round(time.time() - t_start, 1)
    with _lock:
        _cache[key] = (time.time(), res)
    return res


def _ranges(tot: dict, aet: float) -> dict:
    """Air after 10 years under combustion 0.20-0.45 and AET +-20 %, and the GEDI stock uncertainty is carried by the user's CI."""
    vals = []
    burn_frac = tot["burned_t"] / tot["killed_t"] if tot["killed_t"] else 0
    for cf in ((0.20, COMBUSTION, 0.45) if burn_frac > 0 else (0.0,)):
        scale = cf / COMBUSTION if burn_frac > 0 else 0
        burned = tot["burned_t"] * scale
        dead = tot["killed_t"] - burned - tot["timber_t"]
        for a in (aet * 0.8, aet, aet * 1.2):
            p = pools(max(dead, 0), burned, a, 10)
            vals.append(_air_at(p, 10))
    return {"air_10y_t": [round(min(vals), 1), round(max(vals), 1)]} if vals else {}
