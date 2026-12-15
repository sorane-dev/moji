"""Modify native Bézier controls from a measured change on reference letters."""

import json
import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from counterform import local, connect
from cut_geometry import DIM, VIEWS
from cut_style import S_DIM


class Circuit(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.norm = nn.LayerNorm(d)
        self.out = nn.Linear(d, d // 2)
        self.inp = nn.Linear(d * 3, d)
        self.global_proj = nn.Linear(d, d)
        self.mix = nn.Sequential(nn.SiLU(), nn.Linear(d, d))

    def forward(self, h, adj, pool):
        z = self.norm(h)
        msg = local(self.out(z), adj)
        all_points = self.global_proj((pool * z).sum(1, keepdim=True))
        return h + self.mix(self.inp(torch.cat([z, msg], dim=-1)) + all_points)


def prior(x, base, condition):
    s = condition[:, None]
    force = (s[..., :2, None] * base).sum(-2)
    return force + s[..., 2:4] + (x / 64.0 - 1.0) * s[..., 4:6]


class Pressure(nn.Module):
    def __init__(self, d=64, layers=3, plain=False):
        super().__init__()
        self.plain = plain
        self.geom = nn.Linear(DIM + 2, d)
        self.ink = nn.Sequential(nn.Linear(VIEWS, d), nn.SiLU(), nn.Linear(d, d))
        self.style = nn.Sequential(nn.Linear(S_DIM + 1, d), nn.SiLU(), nn.Linear(d, 2 * d))
        self.blocks = nn.ModuleList([Circuit(d) for _ in range(layers)])
        self.output = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 2))
        nn.init.normal_(self.output[-1].weight, std=0.01)
        nn.init.zeros_(self.output[-1].bias)

    def forward(self, x, geo, adj, mask, view, base, condition, script, features=False):
        seed = prior(x, base, condition)
        gain = (condition[:, :2].abs().mean(-1) + condition[:, 6].abs()).mul(0.5).clamp(max=4.0)
        # Exactly zero in the unedited design.
        amp, bias = self.style(torch.cat([condition, script[:, None]], -1)).chunk(2, -1)
        h = self.geom(torch.cat([geo, seed * 0.4], -1))
        if not self.plain:
            h = h + self.ink(view.float() / 127.5 - 1.0)
        h = h * (1.0 + amp[:, None]) + bias[:, None]
        pool = mask.float().unsqueeze(-1)
        pool = pool / pool.sum(1, keepdim=True).clamp_min(1.0)
        for layer in self.blocks:
            h = layer(h, adj, pool)
        correction = 2.5 * torch.tanh(self.output(h) * 0.4)
        moved = seed + correction * gain[:, None, None]
        if features:
            return torch.cat([moved, self.output[0](h)], -1)
        return moved


def regularity(delta, x, geo, adj, mask, base, condition):
    # Penalize overtaking a close handle, bending a long axial edge, and
    # overshoot relative to the reference change. No target input.
    seed = prior(x, base, condition)
    right = adj[..., 1]
    diff = connect(delta, right) - delta
    edge = connect(x, right) - x
    length = torch.linalg.vector_norm(edge, dim=-1)
    tangent = edge / length.clamp_min(0.05).unsqueeze(-1)
    stretch = (diff * tangent).sum(-1)
    bend = diff[..., 0] * tangent[..., 1] - diff[..., 1] * tangent[..., 0]
    fold = F.relu(-stretch - length * 0.70).square()
    axial = geo[..., 1] * (edge == 0.0).any(-1)
    pressure = (delta - seed).square().sum(-1)
    local = diff.square().sum(-1)
    w = local / (0.9 + length) + 1.6 * fold + 0.21 * axial * bend.square() + 0.10 * pressure
    return (w * mask).sum(1) / mask.sum(1)


def read_model(folder, device="cpu"):
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Pressure(**cfg["structure"]), folder / "model.safetensors", device)
