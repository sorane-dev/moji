"""Synthesize complete missing terminal arcs from the stump and context.

A reference encoder communicates both a global style and relevant local
examples. A conditional flow draws deviations around a robust centre.
No class-specific curve formula or library of final outlines.
"""

import json

import torch
from torch import nn
from blocks import load_weights
from tip_matrix import DIMS


def mlp(d, h, n):
    return nn.Sequential(nn.Linear(d, h), nn.SiLU(), nn.Linear(h, n))


def initialize(layer, std=0.013):
    nn.init.normal_(layer.weight, std=std)
    nn.init.zeros_(layer.bias)


class Block(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.f = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d * 2), nn.SiLU(), nn.Linear(d * 2, d))
        initialize(self.f[-1], 0.026)

    def forward(self, x):
        return x + self.f(x)


class Endings(nn.Module):
    def __init__(self, d=160, visual=True, style=True, depth=3, retain=False):
        super().__init__()
        self.retain = retain
        self.visual = visual
        self.style = style
        self.form = mlp(16, d, d)
        self.photo = mlp(448, d, d)
        self.hints = mlp(16 + DIMS, 128, 132)
        self.query = mlp(d, 96, 64)
        self.paint = mlp(d + 128 + 2 * DIMS, d, d)
        self.layers = nn.Sequential(*[Block(d) for _ in range(depth)], nn.LayerNorm(d))
        self.pred = mlp(d, d, DIMS)
        initialize(self.pred[-1])
        self.start = nn.Linear(d + DIMS + 9, d)
        self.fields = nn.ModuleList([Block(d) for _ in range(3)])
        self.end = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, DIMS))
        initialize(self.end[-1])

    def encode(self, z, refs):
        shape, im, family = z
        x = self.form(shape)
        if self.visual:
            x = x + self.photo(im)
        if self.style:
            f, y, mask = refs
            context = self.hints(torch.cat([f, y], -1))
            target = context[family]  # integer index only addresses the supplied support set
            key = target[..., :64].reshape(*target.shape[:2], 4, 16)
            logit = (key * self.query(x).reshape(len(x), 1, 4, 16)).sum(-1) * 0.25 + target[
                ..., 128:
            ]
            direct = (f[family, :, :4] * shape[:, None, :4]).sum(-1, keepdim=True)
            if self.retain:
                # One head is a convex combination of available reference
                # arcs of this type. The net generates the departure from it.
                ids = (direct[..., :1] > 0) & mask[family, :, None]
                restrict = ids.any(1, keepdim=True) & ~ids
                first = logit[..., :1].masked_fill(restrict, -1.0e4)
                logit = torch.cat([first, logit[..., 1:]], -1)
            weights = torch.softmax(
                (logit + 1.75 * direct).masked_fill(~mask[family, :, None], -1.0e4), 1
            )
            local = (
                target[..., 64:128].reshape(*target.shape[:2], 4, 16) * weights[..., None]
            ).sum(1)
            general = ((context[..., 64:128] * mask[..., None]).sum(1) / mask.sum(1, keepdim=True))[
                family
            ]
            avg = weights[:, :, :2].transpose(1, 2) @ y[family]
            ref = torch.cat([local.flatten(1), general, avg.flatten(1)], 1)
        else:
            ref = x.new_zeros((len(x), 128 + DIMS * 2))
        q = self.layers(self.paint(torch.cat([x, ref], -1)) + x)
        return q, self.pred(q) + (avg[:, 0] if self.style and self.retain else 0)

    def field(self, q, u, t):
        phase = t * t.new_tensor([3.14159265, 6.2831853, 12.5663706, 25.1327412])[None]
        x = self.start(torch.cat([q, u, phase.cos(), phase.sin(), t], 1))
        for block in self.fields:
            x = block(x)
        return self.end(x)

    def forward(self, z, refs, target):
        q, center = self.encode(z, refs)
        u = target - center.detach()
        tau = torch.rand_like(u[:, :1])
        noise = torch.randn_like(u) * 0.45
        mix = tau * u + (1.0 - tau) * noise
        pred = self.field(q, mix, tau)
        return center - target, pred - u + noise

    @torch.no_grad()
    def draw(self, z, refs, seed, steps=8, temperature=1.0):
        q, center = self.encode(z, refs)
        x = seed * 0.45 * temperature
        t = x.new_zeros((len(q), 1))
        for i in range(steps):
            v = self.field(q, x, t + i / steps)
            half = self.field(q, x + v * (0.5 / steps), t + (i + 0.5) / steps)
            x = x + half / steps
        return center, center + x


def restore(path, device="cpu"):
    cfg = json.loads((path / "config.json").read_text())
    net = Endings(**cfg["network"])
    return load_weights(net, path / "model.safetensors", device), cfg
