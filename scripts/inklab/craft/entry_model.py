"""Learn how to write a cap from observations of the same printed face.

No skeleton, KAGE labels, body predictions, glyph image or font id enters the
network. It observes a local opening and a bag of signed bend descriptions.
"""

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn


def unpack(rows):
    """Four pose variables, 0-3 corners, one more bend than corners."""
    n = len(rows)
    code = rows[:, 9].astype(int)
    count = np.floor(np.log2(code)).astype(int)
    role = rows[:, 2].astype(int)
    pose = rows[:, 5:9]
    d, _w, t, _spread = pose.T
    data = np.zeros((n, 78), np.float32)
    data[:, :4] = pose
    marks = np.zeros((n, 7), np.float32)
    marks[np.arange(n), role] = 1.0
    for m in range(4):
        ids = count == m
        if not ids.any():
            continue
        g = rows[ids]
        if m:
            x = g[:, 10 : 10 + 2 * m : 2]
            y = g[:, 11 : 10 + 2 * m : 2]
            data[ids, 4 : 4 + 2 * m : 2] = x
            data[ids, 5 : 4 + 2 * m : 2] = y - (x + d[ids, None]) * np.tan(t[ids, None])
            marks[ids, 4 : 4 + m] = (
                2 * ((code[ids, None] >> np.arange(m - 1, -1, -1)) & 1) - 1
            )
        data[ids, 10 : 10 + 17 * (m + 1)] = g[:, 10 + 2 * m : 10 + 2 * m + 17 * (m + 1)]
    return data, marks


class Brush(nn.Module):
    def __init__(self, width=56):
        super().__init__()
        # Seven role indicators, two poses and their differences, six
        # transported coordinates, four descriptors of smooth spans.
        self.match = nn.Sequential(
            nn.Linear(7 + 4 * 4 + 6 + 4 * 5, width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, 1 + 6 + 4),
        )
        nn.init.zeros_(self.match[-1].weight)
        nn.init.zeros_(self.match[-1].bias)

    @staticmethod
    def position(p):
        d, w, t, a = p.unbind(-1)
        return torch.stack([d * 0.018, w * 0.021, t * 4, a * 8], -1)

    def forward(self, q, marks, support, prior=False):
        # Relative width transfer is exact for horizontal slabs.
        g = support[:, :, :4]
        pose = self.position(q[:, None, :])
        u = self.position(g)
        diff = pose - u
        ratio = (q[:, None, 1] / g[:, :, 1].clamp_min(5)).clamp(0.43, 2.3)
        factor = torch.stack([ratio.pow(0.8), ratio], -1)
        points = support[:, :, 4:10].reshape(*u.shape[:2], 3, 2)
        warped = (points * factor.unsqueeze(-2)).flatten(-2)
        bends = support[:, :, 10:].reshape(*u.shape[:2], 4, 17)
        middle = bends[:, :, :, 3:5]
        start = bends[:, :, :, 8]
        stop = bends[:, :, :, 16]
        sketch = torch.cat(
            [bends[:, :, :, :1] - 1, middle, start.unsqueeze(-1), stop.unsqueeze(-1)],
            -1,
        )
        fixed = torch.cat([marks, pose[:, 0]], -1)
        obs = torch.cat(
            [
                fixed[:, None].expand(-1, u.shape[1], -1),
                u,
                diff,
                diff.abs(),
                warped * 0.018,
                sketch.flatten(-2),
            ],
            -1,
        )
        actions = self.match(obs)
        if prior:
            actions = actions * 0.0
        z = diff.abs().sum(-1)
        logits = actions[:, :, 0].clamp(-14, 14) - 0.85 * z
        logits = logits.masked_fill(g[:, :, 1] <= 0, -10000)
        a = F.softmax(logits, dim=1)
        # A query-specific shift, zero for equal poses. The same model
        # decides which examples govern curvature in each segment.
        move = 18 * torch.tanh(actions[:, :, 1:7]) * (1 - torch.exp(-z[:, :, None]))
        coords = (a[:, :, None] * (warped + move)).sum(1)
        w = F.softmax(logits[:, :, None] + actions[:, :, 7:].clamp(-6, 6), dim=1)
        curve = (w[:, :, :, None] * bends).sum(1)
        return torch.cat([q, coords, curve.flatten(1)], -1)


def shape(p, marks):
    d, w, t, _a = p[:, :4].unbind(-1)
    zero = d * 0
    corners = p[:, 4:10].reshape(-1, 3, 2)
    x = corners[:, :, 0] + d[:, None]
    y = corners[:, :, 1] + torch.tan(t[:, None]) * x
    xy = torch.stack([x, y], -1)
    lower = torch.stack([zero, -0.5 * w], -1)
    upper = torch.stack([zero, 0.5 * w], -1)
    flags = marks[:, 4:] != 0
    mask = torch.cat([torch.ones_like(flags[:, :1]), flags], 1)
    xy = torch.where(flags[:, :, None], xy, lower[:, None])
    pts = torch.cat([upper[:, None], xy, lower[:, None]], 1)
    chord = pts[:, 1:] - pts[:, :-1]
    r = torch.stack([chord, torch.stack([-chord[:, :, 1], chord[:, :, 0]], -1)], 2)
    curves = p[:, 10:].reshape(-1, 4, 17)
    mid = curves[:, :, 1:7].reshape(-1, 4, 3, 2) @ r + pts[:, :-1, None]
    dirs = curves[:, :, 7:].reshape(-1, 4, 5, 2) @ r
    raw_dir = F.normalize(dirs, dim=3, eps=0.15)
    arc = curves[:, :, 0] * torch.sqrt(chord.square().sum(-1) + 0.01)
    return xy, mid, raw_dir, arc, flags, mask


def distances(pred, expected, marks):
    xp, bp, tp, lp, _, _ = shape(pred, marks)
    x, b, t, length, corner, mask = shape(expected, marks)

    def delta(a, b):
        return torch.sqrt((a - b).square().sum(-1) + 0.04) - 0.2

    def average(u, v):
        return (u * v).sum(1) / v.sum(1).clamp_min(1)

    pos = average(delta(xp, x), corner)
    weight = length.clamp(14, 190) * mask
    bend = average(delta(bp, b).mean(2), weight)
    slope = average((tp - t).abs().sum(3).mean(2), weight)
    arc = average((length - lp).abs(), mask)
    return torch.stack([pos, bend, slope, arc], 1)


def cost(scores):
    return (
        0.37 * scores[..., 0]
        + 0.57 * scores[..., 1]
        + 3.5 * scores[..., 2]
        + 0.06 * scores[..., 3]
    )
