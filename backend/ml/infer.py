"""Run the trained U-Net on a project area (used by the app).

Areas up to 4,000 ha are predicted wall to wall in 256 x 256 tiles (10 m). Larger areas are sampled with
up to 12 random tiles inside the polygon, and the class shares are estimated from those tiles.
The variant (fp32, int8_static, int8_qat) is set with NC_CNN_VARIANT; default int8_static when it exists.
"""
from __future__ import annotations

import base64
import json
import math
import os
import random
import struct
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config as C

TILE = 256
FULL_MAX_HA = 4000
SAMPLE_TILES = 12
CO2_FACTOR = 0.47 * 44 / 12
_model = {"key": None, "m": None, "ck": None}
_lock = threading.Lock()


from .info import _files, pick_variant, status  # noqa: E402,F401  (re-exported)


def load_model(variant: str | None = None):
    import copy
    import warnings
    import torch
    from .unet import UNet
    variant = variant or pick_variant()
    with _lock:
        if _model["key"] == variant:
            return _model["m"], _model["ck"], variant
        ck = torch.load(C.MODEL_DIR / "unet_fp32.pt", map_location="cpu", weights_only=False)
        m = UNet(widths=tuple(ck.get("widths", (32, 64, 128, 256))))
        m.load_state_dict(ck["state_dict"])
        m.eval()
        if variant in ("int8_static", "int8_qat"):
            warnings.filterwarnings("ignore", category=DeprecationWarning)
            from torch.ao.quantization import convert, get_default_qconfig, prepare
            from .quantize import engine
            engine()
            q = copy.deepcopy(m).eval().fuse()
            q.qconfig = get_default_qconfig(torch.backends.quantized.engine)
            prepare(q, inplace=True)
            convert(q, inplace=True)
            q.load_state_dict(torch.load(C.MODEL_DIR / f"unet_{variant}.pt", map_location="cpu", weights_only=False))
            m = q.eval()
        _model.update(key=variant, m=m, ck=ck)
        return m, ck, variant


# ------------------------------------------------------------------ geometry helpers

def _ring(geom):
    return geom["coordinates"][0] if geom["type"] == "Polygon" else geom["coordinates"][0][0]


def _inside_mask(ring, lons, lats):
    """Point-in-polygon for a grid of pixel centres (even-odd rule)."""
    x, y = lons[None, :], lats[:, None]
    ins = np.zeros((len(lats), len(lons)), bool)
    r = np.asarray(ring)
    for i in range(len(r) - 1):
        x1, y1, x2, y2 = r[i][0], r[i][1], r[i + 1][0], r[i + 1][1]
        if y1 == y2:
            continue
        cond = (y1 > y) != (y2 > y)
        xin = (x2 - x1) * (y - y1) / (y2 - y1) + x1
        ins ^= cond & (x < xin)
    return ins


def png_rgba(rgba: np.ndarray) -> str:
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[i].tobytes() for i in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


def colorize(cls: np.ndarray, inside: np.ndarray, alpha: int = 170) -> np.ndarray:
    pal = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in C.CLASS_COLORS], np.uint8)
    rgba = np.zeros(cls.shape + (4,), np.uint8)
    rgba[..., :3] = pal[np.clip(cls, 0, C.N_CLASSES - 1)]
    rgba[..., 3] = np.where(inside, alpha, 0)
    return rgba


# ------------------------------------------------------------------ prediction

def _tiles(geom, ha: float):
    ring = _ring(geom)
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    deg = C.RES_M / 111320.0
    span = TILE * deg
    if ha <= FULL_MAX_HA:
        nx = max(1, math.ceil((max(xs) - min(xs)) / span))
        ny = max(1, math.ceil((max(ys) - min(ys)) / span))
        return [(min(xs) + i * span, max(ys) - j * span) for j in range(ny) for i in range(nx)], "wall-to-wall"
    rng = random.Random(int(abs(sum(xs) * 1000)))
    out, tries = [], 0
    while len(out) < SAMPLE_TILES and tries < 500:
        tries += 1
        cx, cy = rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys))
        if _inside_mask(ring, np.array([cx]), np.array([cy]))[0, 0]:
            out.append((cx - span / 2, cy + span / 2))
    return out, f"sample of {len(out)} tiles"


def _fetch(ee, x0, y0, start, end):
    from .data import stack
    deg = C.RES_M / 111320.0
    g = ee.Geometry.Rectangle([x0, y0 - TILE * deg, x0 + TILE * deg, y0])
    req = {"expression": stack(ee, g, start, end), "fileFormat": "NUMPY_NDARRAY",
           "grid": {"dimensions": {"width": TILE, "height": TILE},
                    "affineTransform": {"scaleX": deg, "shearX": 0, "translateX": x0, "shearY": 0, "scaleY": -deg, "translateY": y0},
                    "crsCode": "EPSG:4326"}}
    arr = ee.data.computePixels(req)
    cube = np.stack([arr[n] for n in arr.dtype.names]).astype(np.float32)
    return cube


def predict(geom: dict, variant: str | None = None, window: tuple[str, str] | None = None) -> dict:
    import ee
    import torch
    from app import geo
    t0 = time.time()
    m, ck, variant = load_model(variant)
    mu, sd = np.array(ck["mu"], np.float32), np.array(ck["sd"], np.float32)
    ha = geo.area_ha(geom)
    tiles, mode = _tiles(geom, ha)
    start, end = window or recent_window()
    with ThreadPoolExecutor(max_workers=8) as pool:
        cubes = list(pool.map(lambda t: _fetch(ee, t[0], t[1], start, end), tiles))
    t_fetch = time.time() - t0
    ring = _ring(geom)
    deg = C.RES_M / 111320.0
    counts = np.zeros(C.N_CLASSES, np.int64)
    agree = labelled = 0
    agb_sum = agb_n = 0.0
    conf_sum = 0.0
    n_in = 0
    gedi_o, gedi_p = [], []
    overlays = []
    t_inf = 0.0
    for (x0, y0), cube in zip(tiles, cubes):
        x = cube[: C.IN_CH].copy()
        x[C.CHANNELS.index("VV")] = np.clip(x[C.CHANNELS.index("VV")], -30, 5)
        x[C.CHANNELS.index("VH")] = np.clip(x[C.CHANNELS.index("VH")], -35, 0)
        x = (x - mu[:, None, None]) / sd[:, None, None]
        ti = time.time()
        with torch.no_grad():
            seg, agb = m(torch.from_numpy(x[None]))
            prob = torch.softmax(seg.float(), 1)[0].numpy()
            agb = agb.float()[0].numpy() * C.AGBD_SCALE
        t_inf += time.time() - ti
        cls = prob.argmax(0)
        lons = x0 + (np.arange(TILE) + 0.5) * deg
        lats = y0 - (np.arange(TILE) + 0.5) * deg
        ins = _inside_mask(ring, lons, lats)
        n_in += int(ins.sum())
        counts += np.bincount(cls[ins].ravel(), minlength=C.N_CLASSES)
        conf_sum += float(prob.max(0)[ins].sum())
        dw = cube[C.IN_CH].astype(np.int64)
        lab = ins & (dw != C.IGNORE)
        labelled += int(lab.sum())
        agree += int((cls[lab] == dw[lab]).sum())
        green = ins & np.isin(cls, C.GREEN)
        agb_sum += float(agb[green].sum()); agb_n += int(green.sum())
        gd = cube[C.IN_CH + 1]
        gm = ins & (gd >= 0)
        gedi_o += gd[gm].tolist(); gedi_p += agb[gm].tolist()
        overlays.append({"bounds": [x0, y0 - TILE * deg, x0 + TILE * deg, y0], "png": png_rgba(colorize(cls, ins))})
    lat0 = sum(p[1] for p in ring) / len(ring)
    px_ha = (C.RES_M ** 2) * 1e-4 * math.cos(math.radians(lat0))      # 10 m x 10 m in a degree grid
    scale = ha / n_in if mode != "wall-to-wall" and n_in else px_ha
    classes = [{"key": k, "label": k.replace("_", " ").capitalize(), "color": C.CLASS_COLORS[i],
                "area_ha": round(float(counts[i]) * scale, 2), "pct": round(100 * counts[i] / max(n_in, 1), 2)}
               for i, k in enumerate(C.CLASSES)]
    green_ha = sum(c["area_ha"] for i, c in enumerate(classes) if i in C.GREEN)
    agbd = agb_sum / agb_n if agb_n else None
    out = {"ok": True, "simulated": False, "variant": variant, "mode": mode, "tiles": len(tiles), "pixels": n_in,
           "classes": classes, "green_ha": round(green_ha, 2), "agbd_mean": round(agbd, 1) if agbd else None,
           "co2e_t": round(agbd * green_ha * CO2_FACTOR, 1) if agbd else None,
           "agreement_dw_pct": round(100 * agree / labelled, 1) if labelled else None,
           "mean_confidence": round(conf_sum / max(n_in, 1), 3), "overlays": overlays, "window": [start, end],
           "timing": {"fetch_s": round(t_fetch, 2), "inference_ms_per_tile": round(1000 * t_inf / max(len(tiles), 1), 1),
                      "total_s": round(time.time() - t0, 2)}}
    if len(gedi_o) >= 5:
        o, p = np.array(gedi_o), np.array(gedi_p)
        out["gedi_check"] = {"n": len(o), "rmse": round(float(np.sqrt(((p - o) ** 2).mean())), 1), "bias": round(float((p - o).mean()), 1)}
    return out


def recent_window() -> tuple[str, str]:
    from datetime import date, timedelta
    t = date.today()
    return (t - timedelta(days=365)).isoformat(), (t + timedelta(days=1)).isoformat()
