"""Predict typographic positions from unordered paths with ordered samples.

There are no character labels, stroke types, KAGE codes or reference queries
at inference. Pairwise relative positions modulate attention and messages.
"""

import json
import torch
from torch import nn

from blocks import load_weights
from traces import LENGTH
from trace_fit import batch_lines


def normalize_sketch(u):
    lower = u.min((0, 1))
    upper = u.max((0, 1))
    size = upper - lower
    long = max(1.0, size.max())
    # A narrow drawing is not automatically stretched into a square.
    factor = (107.0 / long) * (1 + 0.9 * (1.0 - size / long).clip(0, 0.22))
    return ((u - 0.5 * (lower + upper)) * factor.clip(0.54, 2.3) + [64.0, 65.0]).astype("float32")


def geometry(p, mask, sketch):
    b, s, n, _ = p.shape
    count = mask.sum(1, keepdim=True).clamp_min(1)
    d = p[:, :, 1:] - p[:, :, :-1]
    length = torch.linalg.vector_norm(d, dim=-1).clamp_min(0.05)
    velocity = d / length[:, :, :, None]
    low, high = p.amin(2), p.amax(2)
    start, end = p[:, :, 0, :], p[:, :, -1, :]
    middle = (low + high) * 0.5
    ext = torch.cat([low, high, start, end], -1)
    rank = torch.arange(s, dtype=p.dtype, device=p.device)[None, :, None]
    totals = length.sum(-1, keepdim=True)
    stats = torch.cat(
        [
            rank / count[:, :, None],
            (count.float()[:, :, None] / 16).expand(-1, s, -1),
            sketch.float()[:, None, None].expand(-1, s, -1),
            totals / 80.0,
            (high - low) / 64.0,
            (middle - 64) / 48.0,
            (end - start) / totals.clamp_min(0.5),
        ],
        -1,
    )
    path = torch.cat(
        [((p - 64) / 48.0).flatten(2), velocity.flatten(2), (length - 2.0) / 4.0, stats], -1
    )
    # Compare horizontal and vertical correspondences separately.
    span = ext[:, :, None, :] - ext[:, None, :, :]
    close = torch.exp(-0.5 * (span / 8).square())
    gap = torch.maximum(low[:, :, None, :], low[:, None, :, :]) - torch.minimum(
        high[:, :, None, :], high[:, None, :, :]
    )
    seam = start[:, :, None, :] - end[:, None, :, :]
    edge = torch.cat([span / 48.0, close, gap / 36.0, seam / 36.0, (seam / 6.0).tanh()], -1)
    return path, edge


class Attention(nn.Module):
    def __init__(self, d, heads):
        super().__init__()
        self.h = heads
        self.d = d // heads
        self.norm = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, d * 3)
        self.merge = nn.Linear(d + heads * 4, d)
        self.ff = nn.Sequential(
            nn.LayerNorm(d), nn.Linear(d, d * 2), nn.SiLU(), nn.Linear(d * 2, d)
        )

    def forward(self, h, bias, rel, mask):
        b, s, _ = h.shape
        q, k, v = (
            self.qkv(self.norm(h)).reshape(b, s, 3, self.h, self.d).permute(2, 0, 3, 1, 4).unbind(0)
        )
        w = (q @ k.transpose(-1, -2)) * (self.d**-0.5) + bias
        prob = w.masked_fill(~mask[:, None, None, :], -1.0e4).softmax(-1)
        msg = (prob @ v).transpose(1, 2).reshape(b, s, -1)
        assoc = (prob.unsqueeze(-1) * rel).sum(-2).transpose(1, 2).reshape(b, s, -1)
        h = h + self.merge(torch.cat((msg, assoc), -1))
        return h + self.ff(h)


class Planner(nn.Module):
    def __init__(self, d=96, layers=4, heads=4):
        super().__init__()
        self.heads = heads
        self.first = nn.Linear(LENGTH * 5 - 3 + 10, d)
        self.relation = nn.Sequential(nn.Linear(22, 32), nn.SiLU(), nn.Linear(32, heads * 5))
        self.layers = nn.ModuleList([Attention(d, heads) for _ in range(layers)])
        self.norm = nn.LayerNorm(d)
        self.shift = nn.Linear(d, LENGTH * 2)
        nn.init.zeros_(self.shift.bias)
        nn.init.normal_(self.shift.weight, std=0.003)

    def forward(self, p, mask, sketch):
        path, edge = geometry(p, mask, sketch)
        h = self.first(path)
        b, s, _, _ = edge.shape
        rel = self.relation(edge).reshape(b, s, s, self.heads, 5).permute(0, 3, 1, 2, 4)
        for layer in self.layers:
            h = layer(h, rel[..., 0], rel[..., 1:], mask)
        v = self.shift(self.norm(h)).reshape_as(p)
        scale = 4.0 + sketch[:, None, None, None] * 5.0
        return p + v * scale * mask[:, :, None, None]


def load_plan(root):
    folder = root / "penplan"
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(
        Planner(cfg["d"], cfg["layers"], cfg["heads"]), folder / "model.safetensors", "cpu"
    )


@torch.inference_mode()
def plan(model, lines, rough, strength=1.0, batch=24):
    if not -0.25 <= strength <= 1.5:
        raise ValueError("整える強さが範囲を超えています")
    out = []
    for lo in range(0, len(lines), batch):
        seq = lines[lo : lo + batch]
        src = [normalize_sketch(x) for x in seq] if rough else seq
        p, mask = batch_lines(src)
        delta = model(p, mask, torch.full((len(src),), float(rough))) - p
        result = (p + strength * delta).numpy()
        out.extend([a[: len(b)] for a, b in zip(result, src, strict=True)])
    return out
