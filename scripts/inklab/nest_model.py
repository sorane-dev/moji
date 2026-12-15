"""Neighbours compete for space. The hierarchy is communicated by relations."""

import math
import json
from pathlib import Path

import torch
from torch import nn

from blocks import load_weights


def feed(w, h, d):
    return nn.Sequential(nn.Linear(w, h), nn.SiLU(), nn.Linear(h, d))


class Mixer(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.norm = nn.LayerNorm(d)
        self.proj = nn.Linear(d, d * 3)
        self.output = nn.Linear(d, d)
        self.refine = nn.Sequential(
            nn.LayerNorm(d), nn.Linear(d, d * 2), nn.SiLU(), nn.Linear(d * 2, d)
        )
        self.drop = nn.Dropout(0.06)

    def forward(self, x, bias, side):
        b, n, d = x.shape
        q, k, v = (
            self.proj(self.norm(x)).reshape(b, n, 3, 4, d // 4).permute(2, 0, 3, 1, 4).unbind(0)
        )
        w = torch.softmax((q @ k.transpose(-1, -2)) * (2 / math.sqrt(d)) + bias, -1)
        msg = (w @ v) + (w[..., None] * side).sum(3)
        x = x + self.drop(self.output(msg.transpose(1, 2).reshape(b, n, d)))
        return x + self.drop(self.refine(x))


class Layout(nn.Module):
    def __init__(self, d=96, depth=3, blind=False):
        super().__init__()
        self.blind = blind
        self.embed = feed(118, d, d)
        self.edge = feed(16, d // 2, d + 4)
        self.blocks = nn.ModuleList([Mixer(d) for _ in range(depth)])
        self.norm = nn.LayerNorm(d)
        self.head = feed(d, d, 5)
        nn.init.normal_(self.head[-1].weight, std=0.006)
        nn.init.zeros_(self.head[-1].bias)

    def forward(self, z):
        tokens = z["source"]
        if self.blind:
            tokens = torch.cat([tokens[..., :54], torch.zeros_like(tokens[..., 54:])], -1)
        x = self.embed(tokens)
        b, n, d = x.shape
        u = self.edge(z["links"])
        bias = u[..., :4].permute(0, 3, 1, 2).masked_fill(~z["mask"][:, None, None, :], -1.0e4)
        side = u[..., 4:].reshape(b, n, n, 4, d // 4).permute(0, 3, 1, 2, 4)
        for m in self.blocks:
            x = m(x, bias, side)
        h = self.norm(x)
        return h, self.head(h)


def geometry(base, r):
    ctr = base[..., :2] + 0.1 * r[..., :2].clamp(-3.8, 3.8)
    extent = base[..., 2:] * torch.exp(0.42 * r[..., 2:4].clamp(-5.0, 2.7))
    return torch.cat([ctr, extent], -1)


def match(v, layer):
    return torch.gather(v, 1, layer[..., None].expand(-1, -1, v.shape[-1]))


def apply(z, box):
    point = match(box, z["layer"])
    return point[..., :2] + z["xy"] * point[..., 2:]


def objective(z, r):
    x = z["target"]
    w = x[..., 5]
    e = (geometry(z["base"], r) - x[..., :4]) / 0.05
    # An auxiliary per-leaf optical weight head. It is also a useful
    # diagnostic when the contours of the input variant cannot agree.
    err = ((e.square() + 0.10).sqrt() - 0.31623).mean(-1)
    ink = (r[..., 4] - ((x[..., 4] - 0.085) * 14)).abs()
    return ((err + 0.14 * ink) * w).sum() / w.sum().clamp_min(1.0)


def restore(path, device="cpu"):
    path = Path(path)
    cfg = json.loads((path / "config.json").read_text())
    model = Layout(**cfg["arch"])
    return load_weights(model, path / "model.safetensors", device), cfg
