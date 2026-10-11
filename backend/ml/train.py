"""Train the multi-task U-Net and evaluate it on regions it never saw.

    python -m ml.train --epochs 40            # uses ml/data/patches.npz
    python -m ml.train --data ml/data/synthetic.npz --epochs 2   # pipeline test

Loss = cross-entropy on Dynamic World labels (class-balanced, ignore 255)
     + lambda x Huber on GEDI AGBD, only on pixels that have a footprint.
Metrics on the validation (Sulawesi) and test (Papua) patches:
  land cover   overall accuracy, mean IoU, Cohen's kappa, per-class precision / recall / F1, confusion matrix
  biomass      RMSE, bias, R2 against GEDI footprints
Writes ml/models/unet_fp32.pt (weights + normalisation + metrics) and ml/models/metrics.json.
"""
from __future__ import annotations

import argparse
import json
import math
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from . import config as C
from .unet import UNet, n_params


def device() -> torch.device:
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def load(path: str):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    split = np.array([m["split"] for m in meta])
    return z["x"].astype(np.float32), z["y"].astype(np.int64), z["agb"].astype(np.float32), split, meta


def norm_stats(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mu = x.mean(axis=(0, 2, 3))
    sd = x.std(axis=(0, 2, 3)) + 1e-6
    return mu, sd


def augment(x, y, a):
    k = np.random.randint(4)
    x, y, a = np.rot90(x, k, (1, 2)), np.rot90(y, k), np.rot90(a, k)
    if np.random.rand() < 0.5:
        x, y, a = x[:, :, ::-1], y[:, ::-1], a[:, ::-1]
    return x.copy(), y.copy(), a.copy()


def batches(idx, X, Y, A, bs, aug):
    idx = np.random.permutation(idx) if aug else idx
    for i in range(0, len(idx), bs):
        b = idx[i:i + bs]
        xs, ys, as_ = [], [], []
        for j in b:
            x, y, a = (augment(X[j], Y[j], A[j]) if aug else (X[j], Y[j], A[j]))
            xs.append(x); ys.append(y); as_.append(a)
        yield torch.from_numpy(np.stack(xs)), torch.from_numpy(np.stack(ys)), torch.from_numpy(np.stack(as_))


def class_weights(y: np.ndarray) -> torch.Tensor:
    cnt = np.bincount(y[y != C.IGNORE].ravel(), minlength=C.N_CLASSES).astype(np.float64)
    w = 1 / np.sqrt(np.maximum(cnt, 1))
    w[cnt == 0] = 0
    return torch.tensor(w / w[w > 0].mean(), dtype=torch.float32)


@torch.no_grad()
def evaluate(model, idx, X, Y, A, dev, bs=8) -> dict:
    model.eval()
    cm = np.zeros((C.N_CLASSES, C.N_CLASSES), np.int64)
    se = bias = n_agb = 0.0
    obs, pred = [], []
    for xb, yb, ab in batches(idx, X, Y, A, bs, False):
        seg, agb = model(xb.to(dev))
        p = seg.argmax(1).cpu().numpy()
        y = yb.numpy()
        ok = y != C.IGNORE
        cm += np.bincount(y[ok] * C.N_CLASSES + p[ok], minlength=C.N_CLASSES ** 2).reshape(C.N_CLASSES, C.N_CLASSES)
        a = ab.numpy()
        m = np.isfinite(a)
        if m.any():
            pa = agb.float().cpu().numpy()[m] * C.AGBD_SCALE
            obs.append(a[m]); pred.append(pa)
    return metrics(cm, np.concatenate(obs) if obs else np.array([]), np.concatenate(pred) if pred else np.array([]))


def metrics(cm: np.ndarray, obs: np.ndarray, pred: np.ndarray) -> dict:
    tot = cm.sum() or 1
    oa = np.trace(cm) / tot
    pe = (cm.sum(0) * cm.sum(1)).sum() / tot ** 2
    kappa = (oa - pe) / (1 - pe) if pe < 1 else 0.0
    per = []
    ious = []
    for k in range(C.N_CLASSES):
        tp = cm[k, k]
        fp, fn = cm[:, k].sum() - tp, cm[k, :].sum() - tp
        support = cm[k, :].sum()
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else None
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if support else None)
        iou = tp / (tp + fp + fn) if tp + fp + fn else None
        if support:
            ious.append(iou or 0.0)
        per.append({"class": C.CLASSES[k], "support_px": int(support), "precision": _r(prec), "recall": _r(rec),
                    "f1": _r(f1), "iou": _r(iou)})
    out = {"overall_accuracy": _r(oa), "kappa": _r(kappa), "miou": _r(float(np.mean(ious)) if ious else None),
           "per_class": per, "confusion": cm.tolist(), "pixels": int(tot)}
    if len(obs):
        err = pred - obs
        ss = ((obs - obs.mean()) ** 2).sum()
        out.update({"agbd_n": int(len(obs)), "agbd_rmse": _r(math.sqrt((err ** 2).mean()), 2), "agbd_bias": _r(err.mean(), 2),
                    "agbd_r2": _r(1 - (err ** 2).sum() / ss if ss else None), "agbd_mean_obs": _r(obs.mean(), 1)})
    return out


def _r(v, n=4):
    return None if v is None else round(float(v), n)


def train(data: str, epochs: int = 40, bs: int = 16, lr: float = 2e-3, lam: float = 2.0, seed: int = 0, out: str | None = None) -> dict:
    torch.manual_seed(seed); np.random.seed(seed)
    X, Y, A, split, meta = load(data)
    tr, va, te = (np.where(split == s)[0] for s in ("train", "val", "test"))
    mu, sd = norm_stats(X[tr])
    X = (X - mu[None, :, None, None]) / sd[None, :, None, None]
    A = A / C.AGBD_SCALE
    dev = device()
    model = UNet().to(dev)
    w = class_weights(Y[tr]).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    steps = max(1, epochs * math.ceil(len(tr) / bs))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps, pct_start=0.15)
    print(f"device {dev} · {n_params(model):,} parameters · train {len(tr)} / val {len(va)} / test {len(te)} patches")
    hist, best, best_state = [], -1, None
    t0 = time.time()
    for ep in range(1, epochs + 1):
        model.train()
        tl = n = 0
        for xb, yb, ab in batches(tr, X, Y, A, bs, True):
            xb, yb, ab = xb.to(dev), yb.to(dev), ab.to(dev)
            seg, agb = model(xb)
            loss = F.cross_entropy(seg, yb, weight=w, ignore_index=C.IGNORE)
            m = torch.isfinite(ab)
            if m.any():
                loss = loss + lam * F.huber_loss(agb[m], ab[m], delta=0.3)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            tl += loss.item() * len(xb); n += len(xb)
        v = evaluate(model, va if len(va) else tr[:8], X, Y, A * C.AGBD_SCALE, dev)
        score = (v["miou"] or 0) + 0.5 * max(v.get("agbd_r2") or 0, 0)
        hist.append({"epoch": ep, "loss": round(tl / max(n, 1), 4), "val_oa": v["overall_accuracy"], "val_miou": v["miou"],
                     "val_kappa": v["kappa"], "val_agbd_rmse": v.get("agbd_rmse"), "val_agbd_r2": v.get("agbd_r2")})
        print(f"epoch {ep:3d} · loss {hist[-1]['loss']:.4f} · val OA {v['overall_accuracy']} mIoU {v['miou']} κ {v['kappa']}"
              f" · AGBD RMSE {v.get('agbd_rmse')} R² {v.get('agbd_r2')} · {time.time() - t0:.0f}s")
        if score > best:
            best, best_state = score, {k: t.detach().cpu().clone() for k, t in model.state_dict().items()}
    model.load_state_dict(best_state)
    model.to(dev)
    val = evaluate(model, va if len(va) else tr[:8], X, Y, A * C.AGBD_SCALE, dev)
    test = evaluate(model, te, X, Y, A * C.AGBD_SCALE, dev) if len(te) else None
    report = {"data": data, "epochs": epochs, "batch": bs, "lr": lr, "lambda_agbd": lam, "device": str(dev),
              "params": n_params(model), "n": {"train": int(len(tr)), "val": int(len(va)), "test": int(len(te))},
              "regions": {k: v[1] for k, v in C.REGIONS.items()}, "val": val, "test": test, "history": hist,
              "seconds": round(time.time() - t0, 1), "channels": C.CHANNELS, "classes": C.CLASSES}
    path = out or str(C.MODEL_DIR / "unet_fp32.pt")
    torch.save({"state_dict": best_state, "mu": mu.tolist(), "sd": sd.tolist(), "report": report,
                "widths": list(model.widths)}, path)
    (C.MODEL_DIR / "metrics.json").write_text(json.dumps(report, indent=1))
    print(f"saved {path}\nTEST (unseen region): OA {test and test['overall_accuracy']} · mIoU {test and test['miou']} · "
          f"kappa {test and test['kappa']} · AGBD RMSE {test and test.get('agbd_rmse')} Mg/ha · R² {test and test.get('agbd_r2')}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(C.DATA_DIR / "patches.npz"))
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-3)
    a = ap.parse_args()
    train(a.data, a.epochs, a.batch, a.lr)
