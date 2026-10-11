"""CNN status for the app (no numpy / torch needed to import this module)."""
from __future__ import annotations

import json
import os

from . import config as C


def _files():
    return {v: (C.MODEL_DIR / f"unet_{v}.pt") for v in ("fp32", "int8_static", "int8_qat")}


def status() -> dict:
    f = _files()
    trained = f["fp32"].exists()
    try:
        import torch  # noqa: F401
        torch_ok, torch_v = True, __import__("torch").__version__
    except Exception:  # noqa: BLE001
        torch_ok, torch_v = False, None
    metrics = json.loads((C.MODEL_DIR / "metrics.json").read_text()) if (C.MODEL_DIR / "metrics.json").exists() else None
    quant = json.loads((C.MODEL_DIR / "quantization.json").read_text()) if (C.MODEL_DIR / "quantization.json").exists() else None
    out = {"trained": trained and torch_ok, "torch": torch_v, "torch_installed": torch_ok,
           "variants": [v for v, p in f.items() if p.exists()], "variant": pick_variant() if trained else None,
           "metrics": _slim(metrics), "quantization": quant, "architecture": architecture() if torch_ok else static_architecture(),
           "classes": C.CLASSES, "class_colors": C.CLASS_COLORS, "channels": C.CHANNELS}
    if not torch_ok:
        out["next_step"] = "bash setup-ml.sh   (installs PyTorch 2.9.1 into the app's environment)"
    elif not trained:
        out["next_step"] = "bash train-cnn.sh   (downloads training patches from Earth Engine, trains, quantizes)"
    return out


def _slim(m):
    if not m:
        return None
    keep = {k: m.get(k) for k in ("epochs", "params", "n", "device", "seconds", "regions", "history")}
    for s in ("val", "test"):
        if m.get(s):
            keep[s] = {k: m[s].get(k) for k in ("overall_accuracy", "kappa", "miou", "per_class", "agbd_rmse", "agbd_bias", "agbd_r2", "agbd_n", "confusion")}
    return keep


def static_architecture() -> dict:
    w = (32, 64, 128, 256)
    p = C.PATCH
    stages = [("Input", "14 bands", [14, p, p]), ("Encoder 1", "2 × Conv3×3-BN-ReLU", [w[0], p, p]),
              ("Encoder 2", "MaxPool + 2 × Conv", [w[1], p // 2, p // 2]), ("Encoder 3", "MaxPool + 2 × Conv", [w[2], p // 4, p // 4]),
              ("Encoder 4", "MaxPool + 2 × Conv", [w[3], p // 8, p // 8]), ("Bottleneck", "2 × Conv", [w[3], p // 8, p // 8]),
              ("Decoder 3", "Up ×2 + Conv, skip concat, 2 × Conv", [w[2], p // 4, p // 4]),
              ("Decoder 2", "Up ×2 + Conv, skip concat, 2 × Conv", [w[1], p // 2, p // 2]),
              ("Decoder 1", "Up ×2 + Conv, skip concat, 2 × Conv", [w[0], p, p]),
              ("Land-cover head", "Conv1×1 → 9 classes (softmax)", [9, p, p]), ("Biomass head", "Conv1×1 → softplus (Mg/ha)", [1, p, p])]
    return {"stages": [{"name": a, "op": b, "shape": c} for a, b, c in stages], "params": 3326410, "conv_layers": 21}


def architecture() -> dict:
    from .unet import UNet, describe, n_params
    import torch
    m = UNet()
    rows = describe(m)
    base = static_architecture()
    names = {"e1": 1, "e2": 2, "e3": 3, "e4": 4, "bottom": 5, "u3": 6, "u2": 7, "u1": 8, "seg": 9, "agb": 10}
    for r in rows:
        st = base["stages"][names[r["name"]]]
        st["params"] = r["params"]
        st["shape"] = r["shape"]
    base["params"] = n_params(m)
    base["conv_layers"] = sum(1 for x in m.modules() if isinstance(x, torch.nn.Conv2d))
    return base


def pick_variant() -> str:
    f = _files()
    want = os.environ.get("NC_CNN_VARIANT")
    if want and f.get(want, C.MODEL_DIR / "x").exists():
        return want
    return "int8_static" if f["int8_static"].exists() else "fp32"
