"""Conditional model of white intervals on a contour graph."""

from functools import lru_cache
import json

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from cut_rays import IMAGE_DIM, GEO_DIM, observe
from cut_style import S_DIM
from sources import hash_of


def offset(z, s):
    # Translating both sides by an equal amount cancels.
    u = z[:, 1:3].square()
    scale = (s[:, 4:6] * u).sum(1) / 64.0
    return z[:, 0] * (1.0 + scale) - 2.0 * (s[:, :2] * u).sum(1)


class Layer(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.net = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, d))

    def forward(self, x):
        return x + self.net(x)


class Opening(nn.Module):
    def __init__(self, d=96, layers=3, blind=False):
        super().__init__()
        self.blind = blind
        self.ink = nn.Linear(IMAGE_DIM, d)
        self.structure = nn.Linear(GEO_DIM + S_DIM + 2, d)
        self.net = nn.Sequential(
            *[Layer(d) for _ in range(layers)],
            nn.LayerNorm(d),
            nn.Linear(d, d // 2),
            nn.SiLU(),
            nn.Linear(d // 2, 2),
        )

    def forward(self, z, view, s, kana):
        ref = offset(z, s)
        features = torch.cat(
            [z[:, 0:1] / 6.0 - 1, z[:, 1:], s, ref[:, None] / 4.0, kana[:, None]], 1
        )
        h = self.structure(features)
        if not self.blind:
            h = h + self.ink(view.float() / 127.5 - 1.0)
        y = self.net(h)
        return ref + y[:, 0], y[:, 1] + (ref - 1.0) * 0.8


def objective(result, goal):
    d, logit = result
    # One channel reports physical clearance, another the probability
    # the reference printing has at least one 128th of an em of white.
    binary = F.binary_cross_entropy_with_logits(logit, (goal >= 1.0).float())
    return 0.62 * F.smooth_l1_loss(d, goal, beta=0.8) + binary


@lru_cache(maxsize=4)
def model_for(path, stamp):
    cfg = json.loads((path / "config.json").read_text())
    return load_weights(Opening(**cfg["structure"]), path / "model.safetensors", "cpu")


def restore(path):
    return model_for(path, hash_of(path / "model.safetensors"))


@torch.inference_mode()
def predict(net, info, white, condition, kana):
    if not white.any():
        return np.zeros(0), np.zeros(0)
    z, view, _, _ = observe(info, np.flatnonzero(white))
    s = torch.from_numpy(np.array(condition, dtype=np.float32))[None].expand(len(z), -1)
    flag = torch.full((len(z),), float(kana))
    d, logit = net(torch.from_numpy(z), torch.from_numpy(view), s, flag)
    return d.numpy().astype(float), logit.sigmoid().numpy().astype(float)
