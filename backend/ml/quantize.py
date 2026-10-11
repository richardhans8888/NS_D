"""Quantization study: the same trained U-Net at different numeric precisions.

    python -m ml.quantize                    # after ml.train; uses the test (unseen) region
    python -m ml.quantize --qat-epochs 3     # also quantization-aware training

Variants
  fp32          reference
  fp16          weights and activations in half precision (bfloat16 on CPU when float16 conv is unsupported)
  int8_dynamic  torch dynamic quantization: only Linear / recurrent layers are converted, so a pure conv
                net is left almost unchanged. Kept on purpose: it shows why conv nets need static quantization.
  int8_static   post-training static quantization: Conv+BN+ReLU fused, per-channel weight observers,
                activations calibrated on 32 training patches (qnnpack on Apple silicon / ARM, fbgemm on x86)
  int8_qat      quantization-aware training: fake-quant inserted and fine-tuned for a few epochs, then converted

For each: file size, CPU latency per 128 x 128 patch (median of 20 runs, 1 thread and all threads),
land-cover accuracy (OA, mIoU, kappa) and biomass error (RMSE, R2) on the held-out region, the change
versus FP32, and the carbon a 1,000 ha forest would be assigned (to show what precision does to tCO2e).
Writes ml/models/quantization.json and ml/models/quantization.csv.
"""
from __future__ import annotations

import argparse
import copy
import csv
import io
import json
import os
import statistics
import time
import warnings

import numpy as np
import torch

from . import config as C
from .train import batches, evaluate, load
from .unet import UNet

warnings.filterwarnings("ignore", category=DeprecationWarning)
from torch.ao.quantization import (convert, get_default_qat_qconfig, get_default_qconfig, prepare, prepare_qat,  # noqa: E402
                                   quantize_dynamic)

CO2_FACTOR = 0.47 * 44 / 12


def engine() -> str:
    eng = torch.backends.quantized.supported_engines
    pick = "qnnpack" if ("qnnpack" in eng and os.uname().machine in ("arm64", "aarch64")) else ("fbgemm" if "fbgemm" in eng else "qnnpack")
    torch.backends.quantized.engine = pick
    return pick


def load_fp32(path: str | None = None):
    ck = torch.load(path or C.MODEL_DIR / "unet_fp32.pt", map_location="cpu", weights_only=False)
    m = UNet(widths=tuple(ck.get("widths", (32, 64, 128, 256))))
    m.load_state_dict(ck["state_dict"])
    return m.eval(), ck


def size_mb(model) -> float:
    buf = io.BytesIO()
    torch.save(model.state_dict(), buf)
    return round(buf.tell() / 1e6, 3)


@torch.no_grad()
def latency_ms(model, dtype=torch.float32, threads: int | None = None, runs: int = 20) -> float:
    old = torch.get_num_threads()
    if threads:
        torch.set_num_threads(threads)
    x = torch.randn(1, C.IN_CH, C.PATCH, C.PATCH).to(dtype)
    for _ in range(3):
        model(x)
    ts = []
    for _ in range(runs):
        t = time.perf_counter(); model(x); ts.append((time.perf_counter() - t) * 1000)
    torch.set_num_threads(old)
    return round(statistics.median(ts), 2)


@torch.no_grad()
def gpu_latency_ms(model, dev, runs: int = 20) -> float:
    x = torch.randn(1, C.IN_CH, C.PATCH, C.PATCH, device=dev)
    sync = torch.mps.synchronize if dev.type == "mps" else torch.cuda.synchronize
    for _ in range(3):
        model(x)
    sync()
    ts = []
    for _ in range(runs):
        t = time.perf_counter(); model(x); sync(); ts.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(ts), 2)


class Cast(torch.nn.Module):
    """Runs a half-precision model on float32 inputs and returns float32 outputs."""
    def __init__(self, m, dtype):
        super().__init__()
        self.m, self.dtype = m, dtype

    def forward(self, x):
        s, a = self.m(x.to(self.dtype))
        return s.float(), a.float()


def half(model):
    """FP16 where it is native: the Apple GPU (MPS) or CUDA. On a CPU without native half-precision convolution
    the accuracy effect is simulated (weights rounded to FP16, computed in FP32) and latency is not reported."""
    for dev in ("mps", "cuda"):
        ok = (dev == "mps" and torch.backends.mps.is_available()) or (dev == "cuda" and torch.cuda.is_available())
        if ok:
            m = copy.deepcopy(model).to(dev).half()
            return Cast(m, torch.float16), f"float16 on {dev.upper()}", torch.device(dev)
    m = copy.deepcopy(model)
    with torch.no_grad():
        for p_ in m.parameters():
            p_.copy_(p_.half().float())
        for b in m.buffers():
            if b.dtype.is_floating_point:
                b.copy_(b.half().float())
    return m, "float16 weights (simulated on CPU)", None


def static_int8(model, X, calib_idx):
    q = copy.deepcopy(model).eval().fuse()
    q.qconfig = get_default_qconfig(torch.backends.quantized.engine)
    prepare(q, inplace=True)
    with torch.no_grad():
        for xb, _, _ in batches(calib_idx, X, np.zeros((len(X), 1, 1), np.int64), np.zeros((len(X), 1, 1), np.float32), 8, False):
            q(xb)
    convert(q, inplace=True)
    return q


def qat_int8(model, X, Y, A, tr, epochs: int, lr: float = 2e-4):
    from torch.nn import functional as F
    q = copy.deepcopy(model).train()
    q.eval().fuse().train()
    q.qconfig = get_default_qat_qconfig(torch.backends.quantized.engine)
    prepare_qat(q, inplace=True)
    opt = torch.optim.AdamW(q.parameters(), lr=lr)
    for ep in range(epochs):
        for xb, yb, ab in batches(tr, X, Y, A, 8, True):
            seg, agb = q(xb)
            loss = F.cross_entropy(seg, yb, ignore_index=C.IGNORE)
            m = torch.isfinite(ab)
            if m.any():
                loss = loss + 2.0 * F.huber_loss(agb[m], ab[m], delta=0.3)
            opt.zero_grad(); loss.backward(); opt.step()
        print(f"  QAT epoch {ep + 1}/{epochs} · loss {loss.item():.4f}")
    q.eval()
    return convert(q)


def run(data: str | None = None, qat_epochs: int = 0, out_dir=None) -> dict:
    eng = engine()
    model, ck = load_fp32()
    X, Y, A, split, _ = load(data or ck["report"]["data"])
    mu, sd = np.array(ck["mu"], np.float32), np.array(ck["sd"], np.float32)
    X = (X - mu[None, :, None, None]) / sd[None, :, None, None]
    tr, te = np.where(split == "train")[0], np.where(split == "test")[0]
    if not len(te):
        te = np.where(split == "val")[0]
    calib = tr[:32]
    variants = [("fp32", model, "float32")]
    h, hd, hdev = half(model)
    variants.append(("fp16", h, hd))
    variants.append(("int8_dynamic", quantize_dynamic(copy.deepcopy(model), {torch.nn.Linear}, dtype=torch.qint8), "qint8 (Linear only)"))
    variants.append(("int8_static", static_int8(model, X, calib), f"qint8 / quint8 · {eng}"))
    if qat_epochs:
        print("quantization-aware training…")
        variants.append(("int8_qat", qat_int8(model, X, Y, A / C.AGBD_SCALE, tr, qat_epochs), f"qint8 / quint8 · {eng} · QAT {qat_epochs} ep"))
    rows = []
    base = None
    for name, m, dtype in variants:
        m.eval()
        print(f"{name}: evaluating…")
        on_gpu = name == "fp16" and hdev is not None
        ev = evaluate(m, te, X, Y, A, hdev if on_gpu else torch.device("cpu"))
        if name == "fp16" and hdev is None:
            lat1 = latn = None                     # simulated: no native FP16 kernels on this CPU
        elif on_gpu:
            lat1 = latn = gpu_latency_ms(m, hdev)
        else:
            lat1 = latency_ms(m, threads=1)
            latn = latency_ms(m)
        sz = size_mb(copy.deepcopy(model).half()) if name == "fp16" else size_mb(m.m if isinstance(m, Cast) else m)
        r = {"variant": name, "dtype": dtype, "size_mb": sz, "latency_ms_1thread": lat1, "latency_ms_all": latn,
             "oa": ev["overall_accuracy"], "miou": ev["miou"], "kappa": ev["kappa"],
             "agbd_rmse": ev.get("agbd_rmse"), "agbd_bias": ev.get("agbd_bias"), "agbd_r2": ev.get("agbd_r2"),
             "tree_f1": next((p["f1"] for p in ev["per_class"] if p["class"] == "trees"), None)}
        if base is None:
            base = r
        r["size_x"] = round(base["size_mb"] / sz, 2) if sz else None
        r["speedup_x"] = round(base["latency_ms_1thread"] / lat1, 2) if lat1 and not on_gpu else None
        r["device"] = str(hdev) if on_gpu else "cpu"
        r["d_miou"] = _d(r["miou"], base["miou"])
        r["d_agbd_rmse"] = _d(r["agbd_rmse"], base["agbd_rmse"])
        rows.append(r)
        print(f"  size {sz} MB · {lat1} ms (1 thread) · OA {r['oa']} · mIoU {r['miou']} · AGBD RMSE {r['agbd_rmse']}")
    # what precision does to a carbon number: predicted mean AGBD on the test trees x 1,000 ha
    tree_px = te[:16]
    for r, (name, m, _) in zip(rows, variants):
        with torch.no_grad():
            xin = torch.from_numpy(X[tree_px])
            if name == "fp16" and hdev is not None:
                xin = xin.to(hdev)
            seg, agb = m(xin)
            seg, agb = seg.cpu(), agb.cpu()
            mask = seg.argmax(1) == 1
            mean = float((agb * C.AGBD_SCALE)[mask].mean()) if mask.any() else float("nan")
        r["co2e_per_1000ha_trees_t"] = None if np.isnan(mean) else round(mean * 1000 * CO2_FACTOR)
    b = rows[0]["co2e_per_1000ha_trees_t"]
    for r in rows:
        r["d_co2e_pct"] = round(100 * (r["co2e_per_1000ha_trees_t"] - b) / b, 2) if b and r["co2e_per_1000ha_trees_t"] else None
    rep = {"engine": eng, "torch": torch.__version__, "test_patches": int(len(te)), "calibration_patches": int(len(calib)),
           "cpu": os.uname().machine, "threads": torch.get_num_threads(), "rows": rows}
    out = out_dir or C.MODEL_DIR
    (out / "quantization.json").write_text(json.dumps(rep, indent=1))
    with open(out / "quantization.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    for name, m, _ in variants:
        if name.startswith("int8_static") or name == "int8_qat":
            torch.save(m.state_dict(), out / f"unet_{name}.pt")
    print(f"saved {out / 'quantization.json'} and quantization.csv")
    return rep


def _d(a, b):
    return None if a is None or b is None else round(a - b, 4)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None)
    ap.add_argument("--qat-epochs", type=int, default=0)
    a = ap.parse_args()
    run(a.data, a.qat_epochs)
