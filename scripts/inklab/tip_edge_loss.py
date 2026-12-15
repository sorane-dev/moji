"""Supervise exposed positions without prescribing the geometry of a terminal."""

import numpy as np
import torch
from tip_edge_read import SLOPES
from tip_matrix import BAND, scaffold
from tip_serif_path import wing
from torch.nn.functional import normalize


class Bounds:
    def __init__(self, m, device):
        def cast(a):
            return torch.as_tensor(a, dtype=torch.float32, device=device)

        self.mean = cast(m.mean * BAND)
        self.proj = cast(m.scale[:, None] ** 0.76 * m.basis * BAND)
        self.arc = cast(scaffold(np.ones(1), np.ones(1)))
        self.slopes = cast(SLOPES)

    def decode(self, code, widths):
        return self.arc * widths[:, None, :2] + (code @ self.proj + self.mean).reshape(-1, 97, 2)

    def fan(self, p, temp):
        x, y = p.unbind(2)
        scores = x.unsqueeze(-1) + y.unsqueeze(-1) * self.slopes
        weights = (scores / temp).softmax(1)
        return (weights * y.unsqueeze(-1)).sum(1)

    @staticmethod
    def tapering(p):
        # At a blunt end many points lie close to the same outer plane.
        x, y = p.unbind(2)
        mass = (x / 5.0).softmax(1)
        center = (mass * y).sum(1, keepdim=True)
        return ((mass * (y - center).square()).sum(1) + 0.1).sqrt()

    @staticmethod
    def spacing(p):
        delta = torch.linalg.vector_norm(p[:, 1:] - p[:, :-1], dim=2)
        return (delta - delta.mean(1, keepdim=True)).abs().mean(1)

    @staticmethod
    def peak_distance(path):
        # Horizontal setback of the peak from the rightmost point.
        x, y = path.unbind(2)
        peak = ((0.09 * x - y) / 2.0).softmax(1)
        return x.amax(1) - (x * peak).sum(1)

    def error(self, field, widths, y, code, weight=1.0, optical=False):
        h, l, r, hook = field[:, :4].unbind(1)
        falls = l + r
        w, v = widths[:, 1:].unbind(1)
        p = self.decode(code, widths)
        arc = torch.linalg.vector_norm(p - y, dim=-1).mean(1)
        a = normalize(p[:, 3:] - p[:, :-3], dim=2)
        b = normalize(y[:, 3:] - y[:, :-3], dim=2)
        turns = torch.linalg.vector_norm(a - b, dim=2).mean(1)
        delta = torch.stack([p[:, 4] - p[:, 0], p[:, -5] - p[:, -1]], 1)
        tang = torch.stack([1 + field[:, 8:10] / 3, field[:, 10:12] / 1.8], 2)
        join = torch.linalg.vector_norm(normalize(delta, dim=2) - tang, dim=2).mean(1)
        reach = (p[:, :, 0].amax(1) - widths[:, 0]).abs()
        top = (p[:, :, 1].amin(1) - y[:, :, 1].amin(1) + (w - v) * 0.5).abs()
        base = (p[:, :, 1].amax(1) - y[:, :, 1].amax(1) - (w - v) * 0.5).abs()
        area = (wing(p, w) - wing(y, v)).abs() * 0.01
        fan = (self.fan(p, 2.0) - self.fan(y, 2.0)).abs()
        aim = (self.fan(p, 0.85)[:, 2] - self.fan(y, 0.85)[:, 2]).abs()
        taper = (self.tapering(p) - self.tapering(y)).abs()
        oblique = fan.mean(1)
        salient = (
            h * (0.95 * top + 0.32 * area)
            + falls * (0.17 * oblique + 0.13 * aim + 0.20 * taper)
            + hook * (0.52 * base + 0.10 * oblique)
        )
        z = (code - field[:, 504:544]).square().mean(1)
        loss = arc + 10 * turns + 3 * join + 0.16 * reach + weight * salient + 13 * z
        if optical:
            # Relative to the two sides of the shaft, measured in print
            # units. The early part of the arc is the lower edge. Its
            # elevation can be nonzero in a rolling or modulated stroke.
            under = (
                ((p[:, :24, 1] - w[:, None] * 0.5) - (y[:, :24, 1] - v[:, None] * 0.5))
                .abs()
                .mean(1)
            )
            setback = (self.peak_distance(p) - self.peak_distance(y)).abs()
            level = (
                p[:, :, 1]
                - y[:, :, 1]
                - (w - v)[:, None] * 0.5 * (y[:, :, 1] * 2 / v[:, None]).clamp(-1, 1)
            )
            aligned = torch.linalg.vector_norm(
                torch.stack([p[:, :, 0] - y[:, :, 0], level], -1), dim=2
            ).mean(1)
            upper = ((-y[:, :, 1].amin(1) - v * 0.5) / 15).clamp(0, 1)
            bar = (
                0.70 * (aligned - arc)
                + 0.72 * under
                + 0.29 * base
                + 0.16 * upper * setback
                + 0.36 * top
                + 0.20 * area
            )
            step = self.spacing(p)
            loss = loss + 10 * join + 0.50 * reach + 2.2 * step + 6 * turns + h * bar
        return loss.mean(), p

    @torch.no_grad()
    def validate(self, field, widths, y, code):
        p = self.decode(code, widths)

        def landmark(points, w):
            x, u = points.unbind(2)
            tip = u.gather(1, x.argmax(1)[:, None]).squeeze(1)
            return (
                (-u.amin(1) - 0.5 * w) * field[:, 0]
                + (field[:, 1] + field[:, 2]) * tip
                + (u.amax(1) - 0.5 * w) * field[:, 3]
            )

        arc = torch.linalg.vector_norm(p - y, dim=2).mean(1)
        height = abs(landmark(p, widths[:, 1]) - landmark(y, widths[:, 2]))
        fan = (self.fan(p, 2.0) - self.fan(y, 2.0)).abs().mean(1)
        area = (wing(p, widths[:, 1]) - wing(y, widths[:, 2])).abs() * 0.01
        k = field[:, :4]
        return k.T @ torch.stack([torch.ones_like(arc), arc, height, fan, area], 1)


def marks(scores):
    rows = scores[:, 1:] / scores[:, :1]
    return np.r_[rows[:, 0].mean(), rows[:, 0], rows[:, 1], rows[1:3, 2].mean(), rows[0, 3]]


def criterion(q):
    return q[0] + 0.25 * q[5] + 0.055 * (q[6] + q[7]) + 0.105 * q[8] + 0.055 * q[9] + 0.080 * q[10]
