"""IDS-MTran (multi-scale conv branches -> PwP -> Transformer encoders -> CFE) plus baselines.

Choices the paper leaves open are exposed as arguments (patch sizes, d_model, heads, ...).
"""
from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F


def conv_bn(i: int, o: int, k: int, d: int = 1):
    return [nn.Conv2d(i, o, k, padding=d * (k - 1) // 2, dilation=d, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True)]


class SinusoidalPE(nn.Module):
    def __init__(self, d: int, max_len: int = 1024):
        super().__init__()
        pe = torch.zeros(max_len, d)
        pos = torch.arange(max_len).unsqueeze(1)
        div = torch.exp(torch.arange(0, d, 2) * (-math.log(10000.0) / d))
        pe[:, 0::2], pe[:, 1::2] = torch.sin(pos * div), torch.cos(pos * div)
        self.register_buffer("pe", pe)

    def forward(self, x):
        return x + self.pe[: x.size(1)]


class ConvBranch(nn.Module):
    """kind 0: 1x1 | kind 1: 1x1 + dilated 3x3 | kind 2: 1x1 + two stacked dilated 3x3 (stands in for 5x5)."""

    def __init__(self, kind: int, c: int):
        super().__init__()
        layers = conv_bn(1, c, 1)
        for _ in range(kind):
            layers += conv_bn(c, c, 3, d=2)
        self.net = nn.Sequential(*layers)

    def forward(self, x):
        return self.net(x)


class PwP(nn.Module):
    """Patching with Pooling: avg-pool -> up-sample (re-injected as a residual) -> s x s patches -> tokens."""

    def __init__(self, c: int, s: int, d: int, pool: int = 2):
        super().__init__()
        self.s, self.pool = s, pool
        self.proj = nn.Linear(c * s * s, d)
        self.norm = nn.LayerNorm(d)

    def forward(self, x):
        h, w = x.shape[-2:]
        up = F.interpolate(F.avg_pool2d(x, self.pool), size=(h, w), mode="nearest")
        x = x + up
        tok = F.unfold(x, kernel_size=self.s, stride=self.s).transpose(1, 2)  # B, T, c*s*s
        return self.norm(self.proj(tok)), (h // self.s, w // self.s)


def _resize(m: torch.Tensor, hw: tuple[int, int]) -> torch.Tensor:
    if tuple(m.shape[-2:]) == tuple(hw):
        return m
    if m.shape[-1] < hw[1]:
        return F.interpolate(m, size=hw, mode="bilinear", align_corners=False)
    return F.adaptive_avg_pool2d(m, hw)


class IDSMTran(nn.Module):
    def __init__(self, n_classes: int, side: int, branches=(0, 1, 2), patch_sizes=(2, 4, 8), channels: int = 32,
                 d_model: int = 64, n_heads: int = 4, ff_dim: int = 128, n_layers: int = 2,
                 dropout: float = 0.1, fusion: str = "cfe", pool: int = 2):
        super().__init__()
        assert fusion in {"cfe", "concat"}
        for k in branches:
            assert side % patch_sizes[k] == 0, f"side {side} not divisible by patch {patch_sizes[k]}"
        self.branches, self.fusion, self.d = list(branches), fusion, d_model
        self.convs = nn.ModuleList(ConvBranch(k, channels) for k in branches)
        self.pwps = nn.ModuleList(PwP(channels, patch_sizes[k], d_model, pool) for k in branches)
        # top-down fusion: low-level (auxiliary) tokens enrich the next, higher-level (primary) branch
        self.topdown = nn.ModuleList(nn.Conv2d(d_model, d_model, 1) for _ in branches[1:])
        self.pes = nn.ModuleList(SinusoidalPE(d_model) for _ in branches)
        self.encoders = nn.ModuleList(
            nn.TransformerEncoder(
                nn.TransformerEncoderLayer(d_model, n_heads, ff_dim, dropout, batch_first=True),
                n_layers, enable_nested_tensor=False)
            for _ in branches)
        self.out_hw = min(side // patch_sizes[k] for k in branches)
        nb = len(branches)
        if fusion == "cfe":
            self.cfe = nn.ModuleList(
                nn.Sequential(nn.Conv2d(nb * d_model, d_model, 1, bias=False), nn.BatchNorm2d(d_model), nn.ReLU(inplace=True))
                for _ in branches)
            feat = d_model * self.out_hw ** 2
        else:
            feat = nb * d_model * self.out_hw ** 2
        self.head = nn.Sequential(nn.Flatten(), nn.Linear(feat, 256), nn.ReLU(inplace=True), nn.Dropout(dropout),
                                  nn.Linear(256, 128), nn.ReLU(inplace=True), nn.Linear(128, n_classes))

    def forward(self, x):
        B = x.size(0)
        maps, grids, prev, prev_g = [], [], None, None
        for i, (conv, pwp) in enumerate(zip(self.convs, self.pwps)):
            tok, g = pwp(conv(x))
            if prev is not None:
                m = prev.transpose(1, 2).reshape(B, self.d, *prev_g)
                m = self.topdown[i - 1](F.adaptive_avg_pool2d(m, g)).flatten(2).transpose(1, 2)
                tok = tok + m
            prev, prev_g = tok, g
            tok = self.encoders[i](self.pes[i](tok))
            maps.append(tok.transpose(1, 2).reshape(B, self.d, *g))
            grids.append(g)
        if self.fusion == "cfe":
            feat = 0
            for i, g in enumerate(grids):
                z = self.cfe[i](torch.cat([_resize(m, g) for m in maps], dim=1))  # cross-scale enrichment
                feat = feat + F.adaptive_avg_pool2d(z, self.out_hw)             # distil to common size, then combine
        else:
            feat = torch.cat([F.adaptive_avg_pool2d(m, self.out_hw) for m in maps], dim=1)
        return self.head(feat)


# --------------------------------------------------------------------------- baselines
class CNNBaseline(nn.Module):
    def __init__(self, n_classes: int, side: int, **_):
        super().__init__()
        self.net = nn.Sequential(*conv_bn(1, 32, 3), *conv_bn(32, 64, 3), nn.MaxPool2d(2), *conv_bn(64, 128, 3),
                                 nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(128, n_classes))

    def forward(self, x):
        return self.net(x)


class RNNBaseline(nn.Module):
    """Rows of the feature matrix are time steps."""

    def __init__(self, n_classes: int, side: int, kind: str = "lstm", hidden: int = 128, **_):
        super().__init__()
        cls = nn.LSTM if kind == "lstm" else nn.RNN
        self.rnn = cls(side, hidden, num_layers=2, batch_first=True, dropout=0.1)
        self.fc = nn.Linear(hidden, n_classes)

    def forward(self, x):
        out, _ = self.rnn(x.squeeze(1))
        return self.fc(out[:, -1])


class ViTBaseline(nn.Module):
    """Single-scale Transformer (what the paper calls ViT): one patch size, mean-pooled tokens."""

    def __init__(self, n_classes: int, side: int, patch: int = 2, d_model: int = 64, n_heads: int = 4,
                 ff_dim: int = 128, n_layers: int = 2, dropout: float = 0.1, **_):
        super().__init__()
        self.p = patch
        self.embed = nn.Linear(patch * patch, d_model)
        self.pe = SinusoidalPE(d_model)
        self.enc = nn.TransformerEncoder(
            nn.TransformerEncoderLayer(d_model, n_heads, ff_dim, dropout, batch_first=True), n_layers,
            enable_nested_tensor=False)
        self.norm, self.fc = nn.LayerNorm(d_model), nn.Linear(d_model, n_classes)

    def forward(self, x):
        t = F.unfold(x, self.p, stride=self.p).transpose(1, 2)
        return self.fc(self.norm(self.enc(self.pe(self.embed(t)))).mean(1))


MODEL_NAMES = ["mtran", "mtran_p1", "mtran_p2", "mtran_p3", "mtran_concat", "cnn", "rnn", "lstm", "vit"]


def build_model(name: str, n_classes: int, side: int, **kw) -> nn.Module:
    if name == "mtran":
        return IDSMTran(n_classes, side, **kw)
    if name in {"mtran_p1", "mtran_p2", "mtran_p3"}:   # single-branch ablation (no cross-scale fusion)
        return IDSMTran(n_classes, side, branches=(int(name[-1]) - 1,), fusion="concat", **kw)
    if name == "mtran_concat":                          # three branches, plain concat instead of CFE
        return IDSMTran(n_classes, side, fusion="concat", **kw)
    if name == "cnn":
        return CNNBaseline(n_classes, side)
    if name in {"rnn", "lstm"}:
        return RNNBaseline(n_classes, side, kind=name)
    if name == "vit":
        return ViTBaseline(n_classes, side, **{k: v for k, v in kw.items() if k in {"d_model", "n_heads", "ff_dim", "n_layers", "dropout"}})
    raise ValueError(f"unknown model {name}; choose from {MODEL_NAMES}")
