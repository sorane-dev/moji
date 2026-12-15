"""Localize asymmetric inconsistencies between two renderings of one character.

The goal is to separate 'this part is absent on one side' from normal
changes of typeface. Comparing both orders makes an asymmetric prediction
available for each candidate, even when an imperfect reference is used.
"""

import json

import torch
from torch import nn
from torch.nn import functional as F

from blocks import Local, pack, load_weights


class Feature(nn.Module):
    def __init__(self, c, d):
        super().__init__()
        self.step = nn.Sequential(Local(c, d, bias=False), nn.LayerNorm(d), nn.SiLU())

    def forward(self, x):
        return self.step(x)


class Witness(nn.Module):
    def __init__(self, width=64, depth=96, dimension=192):
        super().__init__()
        half = width // 2
        self.start = nn.Sequential(
            nn.Linear(16, half), nn.SiLU(), Feature(half, width), Feature(width, width)
        )
        self.down = nn.Sequential(
            nn.Linear(width * 4, depth), nn.SiLU(), Feature(depth, depth), Feature(depth, depth)
        )
        self.content = nn.Sequential(nn.Linear(depth, 24), nn.SiLU())
        self.readout = nn.Sequential(nn.LayerNorm(384), nn.Linear(384, dimension))
        self.low = nn.Sequential(nn.Linear(depth * 3, depth), nn.SiLU(), Feature(depth, width))
        self.up = nn.Sequential(
            nn.Linear(width * 4, width),
            nn.SiLU(),
            Feature(width, width),
            Feature(width, half),
            nn.Linear(half, 2),
        )

    def encode(self, images):
        x = images.unsqueeze(-1)
        h = self.start(pack(x, 4))
        v = self.down(pack(h))
        patch = self.content(v)
        pool = patch.reshape(len(x), 4, 2, 4, 2, 24).mean((2, 4)).flatten(1)
        code = F.normalize(self.readout(pool), dim=1)
        return h, v, code

    @staticmethod
    def join(x):
        a, b = x.chunk(2, 0)
        y = torch.cat([b, a])
        return torch.cat([x, y, (x - y).abs()], -1)

    def detect(self, h, v):
        context = self.low(self.join(v))
        up = context[:, :, None, :, None].expand(-1, -1, 2, -1, 2, -1).reshape(len(h), 16, 16, -1)
        return self.up(torch.cat([up, self.join(h)], -1))

    def forward(self, images):
        h, v, code = self.encode(images)
        logits = self.detect(h, v)
        a, b = code.chunk(2, 0)
        return logits, a @ b.T


def blockmean(x):
    return x.reshape(len(x), 16, 4, 16, 4).mean((2, 4))


def localized(neg, pos):
    # 16x16 supervision remains attached to the intentionally altered view.
    return torch.stack([blockmean((neg - pos).relu()), blockmean((pos - neg).relu())], -1)


def cost(pred, y, contrast=0.18):
    logits, score = pred
    weights = 1 + 6 * y
    # A small deficit in a fine stroke must not be overwhelmed by paper.
    target = 1 - torch.exp(-5.0 * y)
    loc = (F.binary_cross_entropy_with_logits(logits, target, reduction="none") * weights).mean()
    p = logits.sigmoid()
    per = (p - target).mean((1, 2)).abs().mean()
    truth = torch.arange(len(score), device=score.device)
    matching = 0.5 * (F.cross_entropy(score * 16, truth) + F.cross_entropy(score.T * 16, truth))
    return 8.0 * loc + per + contrast * matching, torch.stack(
        [
            loc.detach(),
            per.detach(),
            matching.detach(),
            (score.detach().argmax(1) == truth).float().mean(),
        ]
    )


def read(folder, device="cpu"):
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Witness(**cfg["model"]), folder / "model.safetensors", device), cfg
