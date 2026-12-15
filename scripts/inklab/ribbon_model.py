"""Infer the isolated ink and the cover independently, one profile per column."""

import torch
from torch import nn
from torch.nn import functional as F

from ribbon_data import H, W


class Across(nn.Module):
    def __init__(self, width, delta):
        super().__init__()
        self.delta = delta
        self.norm = nn.LayerNorm(width)
        self.first = nn.Linear(width * 3, width * 2)
        self.second = nn.Linear(width * 2, width)
        nn.init.normal_(self.second.weight, std=0.018)
        nn.init.zeros_(self.second.bias)

    def forward(self, x):
        d = self.delta
        z = F.pad(self.norm(x), (0, 0, d, d))
        across = torch.cat((z[:, : -2 * d], z[:, d:-d], z[:, 2 * d :]), -1)
        return x + self.second(F.silu(self.first(across)))


class Section(nn.Module):
    def __init__(self, width=96, steps=(1, 2, 4, 8, 16, 8, 4, 2, 1)):
        super().__init__()
        self.register_buffer("phase", torch.linspace(-1.0, 1.0, W).view(1, W, 1))
        self.entry = nn.Linear(H + 2, width)
        self.net = nn.Sequential(*(Across(width, d) for d in steps))
        self.norm = nn.LayerNorm(width)
        self.masks = nn.Linear(width, H * 2)

    def forward(self, x):
        t = self.phase.expand(len(x), -1, -1)
        z = self.entry(torch.cat((x, t, t.abs()), -1))
        y = self.net(z)
        return self.masks(self.norm(y)).chunk(2, -1)


def silhouette(logits, y, location):
    density = logits.sigmoid()
    cross = (F.softplus(logits) - y * logits).mean()
    err = density - y
    l1 = err.abs().sum((1, 2))
    w = y.sum((1, 2)) + 80.0
    rel = (l1 / w).mean()
    profile = err.sum(2)
    loss = (profile.abs() / (1.0 + y.sum(2).sqrt())).mean()
    if location:
        # Penalize transport over metal on both sides of the centre.
        cum = err.cumsum(-1)
        reach = (cum.abs() + (cum - profile.unsqueeze(-1)).abs()).mean()
        loss = loss + 0.48 * reach
    return 5.0 * cross + 0.36 * rel + 0.057 * loss


def teach(outputs, a, b):
    return silhouette(outputs[0], a, True) + 0.36 * silhouette(outputs[1], b, False)


def measure(sample, target, cover):
    guess = sample >= 0.5
    known = target >= 0.5
    occ = cover >= 0.5
    valid = (target.sum((1, 2)) > 30.0).float()

    def ratio(a, b):
        return a.sum() / b.sum().clamp_min(1)

    def iou(where):
        return ratio(guess & known & where, (guess | known) & where)

    use = (target.sum(2) > 1.0) & (sample.sum(2) > 1.0)

    def center(x):
        j = torch.arange(x.shape[2], device=x.device)
        return (x * j).sum(2) / x.sum(2).clamp_min(0.1)

    return dict(
        iou=iou(True),
        visible=iou(~occ),
        hidden=iou(occ),
        recall=ratio(guess & known & occ, known & occ),
        false_ink=ratio(guess & ~known & occ, occ & ~known),
        drift=ratio((center(sample) - center(target)).abs() * use, use),
        weight=ratio((sample.sum(2) - target.sum(2)).abs() * use, use),
        rejects=ratio((guess.sum((1, 2)) >= 40) * (1 - valid), 1 - valid),
    )
