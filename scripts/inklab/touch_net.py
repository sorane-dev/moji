"""Infer a series from an unordered bag of contour events in one glyph."""

import torch
from torch import nn
from torch.nn import functional as F
from blocks import load_weights
from panel_context import read_json
from touch_data import DIM


class Signature(nn.Module):
    def __init__(self, classes, hidden=96, width=48, heads=4, d=48):
        super().__init__()
        self.local = nn.Linear(DIM, hidden)
        self.feature = nn.Linear(hidden, width)
        self.focus = nn.Linear(width, heads, bias=False)
        self.mix = nn.Linear(width * (heads + 2), hidden)
        self.emit = nn.Linear(hidden, d, bias=False)
        self.centers = nn.Parameter(torch.randn(classes, d) * 0.16)

    def forward(self, x):
        h = F.silu(self.local(x * 2.0 - 1.0))
        y = F.silu(self.feature(h))
        focus = torch.softmax(self.focus(y).transpose(1, 2).clamp(-6.0, 6.0), -1)
        mean = y.mean(1)
        deviation = (y.square().mean(1) - mean.square()).clamp_min(0.00001).sqrt()
        z = torch.cat([mean, deviation, (focus @ y).flatten(1)], 1)
        signature = F.normalize(self.emit(F.silu(self.mix(z))), dim=-1)
        return signature, focus

    def logits(self, z):
        return z @ F.normalize(self.centers, dim=-1).T * 16.0

    def loss(self, x, target):
        noise = torch.rand(len(x), 1, 1, device=x.device)
        jitter = (noise - 0.5) * 0.38
        x = (x + 4.0 * x * (1.0 - x) * jitter).clip(0.0, 1.0)
        y, att = self(x)
        logits = self.logits(y)
        ce = F.cross_entropy(logits, target, label_smoothing=0.015)
        affinity = 12.0 * (y @ y.T)
        peers = target[None] == target[:, None]
        eye = torch.eye(len(target), device=x.device, dtype=torch.bool)
        logp = F.log_softmax(affinity.masked_fill(eye, -10000.0), dim=-1)
        pos = peers & ~eye
        consistency = -((logp * pos).sum(-1) / pos.sum(-1).clamp_min(1)).mean()
        loss = ce + consistency * 0.35
        return loss, torch.stack(
            [
                loss.detach(),
                ce.detach(),
                consistency.detach(),
                (logits.argmax(-1) == target).float().mean(),
                att.detach().amax(-1).mean(),
            ]
        )


def load(folder, dev="cpu"):
    cfg = read_json(folder / "config.json")
    return load_weights(Signature(**cfg["model"]), folder / "model.safetensors", dev), cfg
