"""Learn the movement of native on-curve and control points together.

Each vertex can attend to other nodes within the contour, within a part,
and across the white separating the two parts. In addition, send directed
messages to the two adjacent handles and the anchors on the previous and
next Bézier segments. The point order and cyclic curve programs are fixed.
"""

import math

import torch
from torch import nn

from blocks import load_weights
from counterform_features import OBSERVATIONS


def connect(x, side):
    d = x.size(-1)
    return torch.gather(x, 1, side.unsqueeze(-1).expand(-1, -1, d))


def local(x, link):
    z = link[:, :, :4].reshape(len(x), -1)
    return connect(x, z).reshape(*x.shape[:2], -1)


def relation(z, index, mask):
    # Four positive, unnormalized priors over receiving vertices.
    # Two are local. Two consider the whole body.
    xy = z[:, :, :2] * 64.0
    u = xy[..., 0]
    v = xy[..., 1]
    dx = (u[:, :, None] - u[:, None, :]).abs()
    dy = (v[:, :, None] - v[:, None, :]).abs()
    close = dx + dy
    part = z[:, :, 8]
    within = (part[:, :, None] == part[:, None, :]).float()
    cycle = index[:, :, 4]
    same = (cycle[:, :, None] == cycle[:, None, :]).float()
    bias = torch.stack(
        [
            1.2 * same - close / 10.0,
            0.7 * within - torch.minimum(dx, dy) / 2.7 - close / 39.0,
            -1.42 * within - close / 16.0,
            0.36 * within - close / 97.0,
        ],
        1,
    )
    return bias.masked_fill(~mask[:, None, None, :], -1e4)


class Exchange(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.start = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, d * 3)
        self.inward = nn.Linear(d, d // 4)
        self.combine = nn.Sequential(nn.Linear(2 * d, d), nn.Dropout(0.035))
        self.fuse = nn.Sequential(
            nn.LayerNorm(d), nn.Linear(d, d * 2), nn.SiLU(), nn.Linear(d * 2, d)
        )
        nn.init.normal_(self.combine[0].weight, std=0.025)
        nn.init.normal_(self.fuse[-1].weight, std=0.024)

    def forward(self, x, link, bias):
        n, t, d = x.shape
        h = self.start(x)
        q, k, v = self.qkv(h).view(n, t, 3, 4, d // 4).permute(2, 0, 3, 1, 4).unbind(0)
        attn = torch.softmax((q @ k.transpose(-1, -2)) * (2 / math.sqrt(d)) + bias, -1)
        wide = (attn @ v).transpose(1, 2).reshape(n, t, d)
        narrow = local(self.inward(h), link)
        x = x + self.combine(torch.cat([narrow, wide], 2))
        return x + self.fuse(x)


def feed(n, d):
    return nn.Sequential(nn.Linear(n, d), nn.SiLU(), nn.Linear(d, d))


class Model(nn.Module):
    def __init__(self, d=96, layers=4, vector=False, plain=False):
        super().__init__()
        assert d % 16 == 0
        self.geometry = feed(34, d)
        self.stem = feed(64 if vector else OBSERVATIONS, d)
        self.scale = 4.0 if vector else 2.2
        self.plain = plain
        self.connect = nn.ModuleList(Exchange(d) for _ in range(layers))
        self.head = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 4))
        nn.init.normal_(self.head[-1].weight, std=0.013)
        nn.init.zeros_(self.head[-1].bias)

    def forward(self, z, view, index, mask):
        photo = view.float() * (1.0 / 255.0) - 0.25
        x = self.geometry(z) + self.stem(torch.zeros_like(photo) if self.plain else photo)
        bias = relation(z, index, mask)
        for block in self.connect:
            x = block(x, index, bias)
        y = self.head(x)
        return (y[:, :, :2] * self.scale, y[:, :, 2:].clamp(-1.85, 2.55))


def objective(prediction, target, weight, index):
    # The same term across consecutive points penalizes distortion of
    # strokes even when a rigid translation would be rather harmless.
    delta, uncertainty = prediction
    error = delta - target

    def value(x):
        return (x.square() + 0.085**2).sqrt() - 0.085

    mae = value(error)
    scaled = mae * torch.exp(-uncertainty) + uncertainty
    edge = error - connect(error, index[:, :, 1])
    span = error - connect(error, index[:, :, 3])
    main = 0.72 * mae + 0.28 * scaled + 0.41 * value(edge) + 0.16 * value(span)
    return (weight.unsqueeze(-1) * main).sum() / (2 * weight.sum().clamp(min=1))


def restore(path, device="cpu"):
    import json

    info = json.loads((path / "config.json").read_text())
    net = Model(**info["structure"])
    return load_weights(net, path / "model.safetensors", device), info
