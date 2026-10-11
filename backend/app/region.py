"""Is a point in Indonesia? Used to keep the Indonesia live view to Indonesia only.

A point counts when it is on Indonesian land, or at sea where Indonesia is the nearest country and it is
within 370 km (200 nautical miles, the EEZ limit) of the Indonesian coast. Points on another country's land
(Malaysia, the Philippines, Papua New Guinea, Timor-Leste, Brunei, Singapore, Australia, ...) are dropped.
The nearest-coast rule approximates the maritime median lines.
Borders: Natural Earth 1:10m admin-0, simplified (app/data/region_indonesia.json).
"""
from __future__ import annotations

import functools
import json
import math
from pathlib import Path

EEZ_KM = 370.0
_PATH = Path(__file__).parent / "data" / "region_indonesia.json"


@functools.lru_cache(maxsize=1)
def _data():
    raw = json.loads(_PATH.read_text())

    def prep(g):
        out = []
        for poly in g["coordinates"]:
            ring = poly[0]
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            out.append((min(xs), min(ys), max(xs), max(ys), ring))
        return out
    return prep(raw["IDN"]), {k: prep(v) for k, v in raw["others"].items()}


def _pip(x, y, polys) -> bool:
    for x0, y0, x1, y1, ring in polys:
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        ins = False
        for i in range(len(ring) - 1):
            (ax, ay), (bx, by) = ring[i][:2], ring[i + 1][:2]
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                ins = not ins
        if ins:
            return True
    return False


def _dist_km(x, y, polys, best: float = 1e9) -> float:
    k = math.cos(math.radians(y)) * 111.32
    for x0, y0, x1, y1, ring in polys:
        dx = max(x0 - x, 0, x - x1) * k
        dy = max(y0 - y, 0, y - y1) * 110.57
        if math.hypot(dx, dy) >= best:
            continue
        for px, py in ring:
            d = math.hypot((px - x) * k, (py - y) * 110.57)
            if d < best:
                best = d
    return best


@functools.lru_cache(maxsize=4096)
def in_indonesia(lon: float, lat: float) -> bool:
    idn, others = _data()
    lon, lat = round(lon, 3), round(lat, 3)
    if _pip(lon, lat, idn):
        return True
    if any(_pip(lon, lat, p) for p in others.values()):
        return False
    d_idn = _dist_km(lon, lat, idn)
    if d_idn > EEZ_KM:
        return False
    d_other = 1e9
    for p in others.values():
        d_other = _dist_km(lon, lat, p, d_other)
    return d_idn <= d_other


def filter_events(events: list[dict]) -> tuple[list[dict], int]:
    kept = [e for e in events if in_indonesia(float(e["lon"]), float(e["lat"]))]
    return kept, len(events) - len(kept)
