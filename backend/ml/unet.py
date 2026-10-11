"""Multi-task U-Net (Ronneberger et al. 2015) for Sentinel-2 + Sentinel-1 patches.

    input   14 x 128 x 128   (10 S2 bands, NDVI, NDWI, S1 VV, VH)
    encoder 4 stages of [Conv3x3 - BatchNorm - ReLU] x 2, max-pool between stages (32 -> 64 -> 128 -> 256)
    bottom  [Conv3x3 - BN - ReLU] x 2 at 256 channels, 8 x 8
    decoder nearest upsample x2 + Conv3x3, concatenate the skip connection, double conv (256 -> 128 -> 64 -> 32)
    heads   1x1 conv -> 9 Dynamic World class logits per pixel (segmentation)
            1x1 conv -> softplus -> above-ground biomass density per pixel (regression, Mg/ha / 300)

Written for eager-mode quantization: every Conv-BN-ReLU triple can be fused, skip concatenation goes
through FloatFunctional, and QuantStub / DeQuantStub mark the INT8 region, so the same model can be
run as FP32, FP16, dynamic INT8, static INT8 (post-training) or quantization-aware trained INT8.
"""
from __future__ import annotations

import torch
from torch import nn
from torch.ao.nn.quantized import FloatFunctional
from torch.ao.quantization import DeQuantStub, QuantStub, fuse_modules

from .config import IN_CH, N_CLASSES


class ConvBNReLU(nn.Sequential):
    def __init__(self, cin: int, cout: int, k: int = 3):
        super().__init__(nn.Conv2d(cin, cout, k, padding=k // 2, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=False))


class Double(nn.Sequential):
    def __init__(self, cin: int, cout: int):
        super().__init__(ConvBNReLU(cin, cout), ConvBNReLU(cout, cout))


class Up(nn.Module):
    def __init__(self, cin: int, cskip: int, cout: int):
        super().__init__()
        self.up = nn.Upsample(scale_factor=2, mode="nearest")
        self.reduce = ConvBNReLU(cin, cout)
        self.cat = FloatFunctional()
        self.conv = Double(cout + cskip, cout)

    def forward(self, x, skip):
        x = self.reduce(self.up(x))
        return self.conv(self.cat.cat([x, skip], dim=1))


class UNet(nn.Module):
    def __init__(self, in_ch: int = IN_CH, n_classes: int = N_CLASSES, widths=(32, 64, 128, 256)):
        super().__init__()
        w1, w2, w3, w4 = widths
        self.quant, self.dequant_seg, self.dequant_agb = QuantStub(), DeQuantStub(), DeQuantStub()
        self.e1, self.e2, self.e3, self.e4 = Double(in_ch, w1), Double(w1, w2), Double(w2, w3), Double(w3, w4)
        self.pool = nn.MaxPool2d(2)
        self.bottom = Double(w4, w4)
        self.u3, self.u2, self.u1 = Up(w4, w3, w3), Up(w3, w2, w2), Up(w2, w1, w1)
        self.seg = nn.Conv2d(w1, n_classes, 1)
        self.agb = nn.Conv2d(w1, 1, 1)
        self.softplus = nn.Softplus()
        self.widths = widths

    def forward(self, x):
        x = self.quant(x)
        s1 = self.e1(x)
        s2 = self.e2(self.pool(s1))
        s3 = self.e3(self.pool(s2))
        b = self.bottom(self.e4(self.pool(s3)))
        d = self.u3(b, s3)
        d = self.u2(d, s2)
        d = self.u1(d, s1)
        seg = self.dequant_seg(self.seg(d))
        agb = self.softplus(self.dequant_agb(self.agb(d)))
        return seg, agb.squeeze(1)

    def fuse(self):
        """Fuse every Conv-BN-ReLU in place (needed before static quantization)."""
        for m in self.modules():
            if isinstance(m, ConvBNReLU):
                fuse_modules(m, ["0", "1", "2"], inplace=True)
        return self


def describe(model: nn.Module, size: int = 128) -> list[dict]:
    """Layer table for the app (name, type, output shape, parameters)."""
    rows, hooks = [], []

    def hook(name):
        def f(mod, inp, out):
            o = out[0] if isinstance(out, tuple) else out
            rows.append({"name": name, "type": type(mod).__name__, "shape": list(o.shape[1:]),
                         "params": sum(p.numel() for p in mod.parameters(recurse=False)) +
                         sum(p.numel() for c in mod.children() for p in c.parameters())})
        return f

    for name in ("e1", "e2", "e3", "e4", "bottom", "u3", "u2", "u1", "seg", "agb"):
        hooks.append(getattr(model, name).register_forward_hook(hook(name)))
    model.eval()
    with torch.no_grad():
        model(torch.zeros(1, IN_CH, size, size))
    for h in hooks:
        h.remove()
    return rows


def n_params(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())
