"""Stroke-graph attention and a differentiable proxy for a proof print."""

import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from tip_press_cache import N, UNIT


class Relate(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.linear = nn.Linear(d, 3 * d)
        self.out = nn.Linear(d + 13 * 4, d)
        self.norm = nn.LayerNorm(d)
        self.ff = nn.Sequential(nn.Linear(d, d * 2), nn.SiLU(), nn.Linear(d * 2, d))

    def forward(self, x, e, bias):
        b, n, d = x.shape
        q, k, v = self.linear(x).reshape(b, n, 3, 4, d // 4).unbind(2)
        score = (q.transpose(1, 2) @ k.transpose(1, 2).transpose(-1, -2)) / (d // 4) ** 0.5
        a = (score + bias).softmax(-1)
        context = (a @ v.transpose(1, 2)).transpose(1, 2).reshape(b, n, d)
        sides = (a.transpose(1, 2) @ e).reshape(b, n, -1)
        t = self.norm(x + self.out(torch.cat((context, sides), dim=-1)))
        return t + self.ff(t)


class Press(nn.Module):
    def __init__(self):
        super().__init__()
        d = 64
        self.body = nn.Linear(32, d)
        self.prints = nn.Linear(8, d)
        self.edges = nn.Sequential(nn.Linear(13, 24), nn.SiLU(), nn.Linear(24, 8))
        self.first = Relate(d)
        self.next = Relate(d)
        self.last = nn.Sequential(nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 6))
        nn.init.normal_(self.last[-1].weight, std=0.009)
        nn.init.zeros_(self.last[-1].bias)

    def forward(self, x, e, card, keep):
        b = self.edges(e).permute(0, 3, 1, 2) - (~keep[:, None, None, :]).float() * 100
        x = self.body(x) + self.prints(card)[:, None]
        x = self.first(x, e, b[:, :4])
        x = self.next(x, e, b[:, 4:])
        a = self.last(x)
        delta = card[:, None, :2] * 0.78 + a[:, :, :2] * 0.48
        lo = card[:, None, 7:8] * 0.28 + 0.32
        weight = torch.maximum(delta.clamp(max=1.85), -lo)
        xy = (a[:, :, 2:4] * 0.48).tanh() * 0.035
        scale = (a[:, :, 4:] * 0.5).tanh() * 0.13
        return torch.cat([weight, xy, scale], -1)


def restore(path, device="cpu"):
    return load_weights(Press(), path / "model.safetensors", device)


def grid(device):
    line = (torch.arange(N, device=device) + 0.5) / N
    u, v = torch.meshgrid(line, line, indexing="xy")
    return torch.stack([u, v], -1)


def impression(weights, space, keep, pos):
    plates, centers = space
    b, n = plates.shape[:2]
    orig, heavy, dark, full = plates.float().unbind(2)
    v, h = weights[:, :, :2, None, None].unbind(2)
    edge = (
        orig + (heavy - orig) * v + (dark - orig) * h + (full + orig - heavy - dark) * v * h
    ) / UNIT
    local = centers[:, :, None, None]
    move = weights[:, :, None, None, 2:4]
    scale = weights[:, :, None, None, 4:]
    coord = local + (pos - local - move) / (1.0 + scale)
    shifted = F.grid_sample(
        edge.reshape(b * n, 1, N, N),
        (coord * 2 - 1).reshape(b * n, N, N, 2),
        align_corners=False,
        padding_mode="border",
    ).reshape(b, n, N, N)
    merged = (shifted - (~keep[:, :, None, None]).float() * 99.0).amax(1)
    return (merged * 0.92 + 0.5).clamp(0, 1)


def reduce(im):
    b, m, n = im.shape
    return im.reshape(b, m // 2, 2, n // 2, 2).mean((2, 4))


def tonal(x):
    # Mean darkness, variation within a row and within a column, and
    # the extent of the light and dark interiors seen at this size.
    dims = (1, 2)
    return torch.stack(
        [
            x.mean(dims),
            (x[:, :, 1:] - x[:, :, :-1]).abs().mean(dims),
            (x[:, 1:] - x[:, :-1]).abs().mean(dims),
            (0.5 - x).relu().mean(dims),
            (x - 0.5).relu().mean(dims),
        ],
        1,
    )


def pooled(im, goal):
    diff = im - goal
    return diff.square().mean() + diff.mean((1, 2)).abs().mean()


def compare(im, goal):
    curve = (im - goal).abs().mean()
    black = im.mean((1, 2))
    mass = (black - goal.mean((1, 2))).abs().mean()
    gap = (tonal(im) - tonal(goal)).abs().mean()
    shape = 0
    for i in range(3):
        im, goal = reduce(im), reduce(goal)
        gap = gap + (tonal(im) - tonal(goal)).abs().mean()
        shape = shape + pooled(im, goal)
    return torch.stack([curve, mass, gap, shape, black.mean()])


def error(input, prediction, im, goal):
    _, _, card, keep = input
    n = keep.sum().clamp_min(1)
    weight = prediction[:, :, :2]
    step = (weight - card[:, None, :2] * 0.78).square().mean(2)
    move = (prediction[:, :, 2:4] * 64).square().mean(2)
    scale = (prediction[:, :, 4:] * 10).square().mean(2)
    cost = ((0.031 * step + 0.009 * move + 0.019 * scale) * keep).sum() / n
    obs = compare(im, goal)
    contrast = obs[0] * 0.39 + obs[1] * 0.38 + obs[2] * 1.1 + obs[3] * 0.66
    return contrast + cost, torch.cat((obs, cost[None]))
