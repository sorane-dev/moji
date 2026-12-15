"""Train the positions, the curvature between turns and their transitions."""

import torch
from tip_edge_loss import Bounds
from tip_joint_model import render, following, Sampler
from tip_serif_path import wing
from tip_arcs import bez
import numpy as np
from torch.nn.functional import normalize


def norm(x):
    return torch.linalg.vector_norm(x, dim=-1)


class Loss:
    def __init__(self, m, device, fair=0.0, breadth=0.0):
        self.bounds = Bounds(m, device)
        self.sample = Sampler(device)
        self.fair = fair
        self.breadth = breadth
        self.section = torch.tensor([0.12, 0.33, 0.52, 0.70], device=device, dtype=torch.float32)
        self.lines = torch.tensor(bez(np.linspace(0, 1, 13)), device=device, dtype=torch.float32)

    def widths(self, p):
        """Transverse ink integrated along four lines cutting the contour."""
        x, y = p.unbind(2)
        a = x.amax(1, keepdim=True) * self.section
        mask = (x[:, :, None] > a[:, None, :]).float()
        cross = mask[:, 1:] - mask[:, :-1]
        dx = x[:, 1:, None] - x[:, :-1, None]
        t = ((a[:, None, :] - x[:, :-1, None]) * cross / dx.abs().clamp_min(0.075)).clamp(0, 1)
        return ((y[:, :-1, None] + t * (y[:, 1:, None] - y[:, :-1, None])) * cross).sum(1)

    def fairing(self, ctrl, rail, left, right):
        # A radius of curvature relative to cut size, using tangent
        # variation per chord. Signed corners are explicitly excluded.
        n, spans = ctrl.shape[:2]
        p = self.lines @ ctrl
        chord = p[:, :, 1:] - p[:, :, :-1]
        unit = normalize(chord, dim=-1, eps=0.01)
        tau = torch.cat([left.unsqueeze(2), unit, right.unsqueeze(2)], 2)
        d = norm(chord)
        scale = torch.cat([d[:, :, :1], d], 2) + torch.cat([d, d[:, :, -1:]], 2)
        scale[:, :, 0] *= 0.5
        scale[:, :, -1] *= 0.5
        jump = norm(tau[:, :, 1:] - tau[:, :, :-1])
        # Larger weight at both shoulders where the body continues.
        rim = jump[:, :, 0] * rail[:, :, 9] + jump[:, :, -1] * rail[:, :, 10]
        inv = jump * 2 / (scale + 0.14)
        rough = (inv - 0.012).relu()
        integral = (rough * jump).sum(2)
        turn = (jump.sum(2) - (1.1 * norm(left - right) + 0.08)).relu()
        pressure = rail[:, :, 12] * (1 - rail[:, :, 8])
        return ((11 * rim + 8 * turn + 120 * integral) * pressure).sum(1)

    def score(self, field, rail, f, g, goal, labels, actions, weight=1.0):
        ctrl, left, right, size = render(rail, f, actions)
        p, loc = self.sample(ctrl, rail[:, :, 12])
        bounds = self.bounds
        h, l, r, hook = field[:, :4].unbind(1)
        falls = l + r
        w, v = f[:, 3], g[:, 3]
        arc = norm(p - goal).mean(1)
        top = (p[:, :, 1].amin(1) - goal[:, :, 1].amin(1) + 0.5 * (w - v)).abs()
        toe = (p[:, :, 1].amax(1) - goal[:, :, 1].amax(1) - 0.5 * (w - v)).abs()
        area = (wing(p, w) - wing(goal, v)).abs() / 100
        fan = (bounds.fan(p, 2.0) - bounds.fan(goal, 2.0)).abs().mean(1)
        peak = (bounds.fan(p, 0.88)[:, 2] - bounds.fan(goal, 0.88)[:, 2]).abs()
        spread = (bounds.tapering(p) - bounds.tapering(goal)).abs()
        heading = norm(
            normalize(p[:, 3:] - p[:, :-3], dim=2) - normalize(goal[:, 3:] - goal[:, :-3], dim=2)
        ).mean(1)
        reach = (p[:, :, 0].amax(1) - f[:, 2]).abs()
        salient = (
            h * (1.45 * top + 0.38 * area + 0.43 * toe)
            + falls * (0.23 * fan + 0.17 * peak + 0.20 * spread)
            + hook * (0.60 * toe + 0.09 * fan)
        )
        # The ordered corners do not have to be at the same depth in
        # the blank and the destination. Compare local setbacks.
        joint = ctrl[:, :, 3]
        a = joint[:, :, 0] - f[:, 2:3] - (labels[:, :, 1] - g[:, 2:3])
        b = (
            joint[:, :, 1]
            - 0.5 * w[:, None] * rail[:, :, 13]
            - (labels[:, :, 2] - 0.5 * v[:, None] * rail[:, :, 13])
        )
        where = norm(torch.stack([a, b], 2))
        out = following(left)
        direction = norm(right - labels[:, :, 3:5]) + norm(out - labels[:, :, 5:7])
        strict = (labels[:, :, -1].abs() >= 0.4).float()
        cost = where + 9 * direction + 1.8 * abs(loc - labels[:, :, 0])
        sequence = (strict * cost).sum(1) / strict.sum(1).clamp_min(1)
        # Preserve tangent reversals and avoid degenerate short segments.
        sign = rail[:, :, 11]
        sin = right[:, :, 0] * out[:, :, 1] - right[:, :, 1] * out[:, :, 0]
        bend = (0.43 - sin * sign).relu().square() * sign.abs()
        short = (4 - size.squeeze(-1)).relu().square() * rail[:, :, 12]
        folds = norm(
            normalize(ctrl[:, :, 1] - ctrl[:, :, 0], dim=2)
            + normalize(ctrl[:, :, 2] - ctrl[:, :, 3], dim=2)
        )
        loop = (folds - 1.8).relu().square() * rail[:, :, 12]
        regularity = actions.square().sum(2).sum(1) / rail[:, :, 12].sum(1)
        loss = arc + 14 * heading + 0.52 * reach + salient + weight * 0.35 * sequence
        loss = loss + 0.67 * regularity + (10 * bend + short + 6 * loop).sum(1)
        if self.fair:
            regular = self.fairing(ctrl, rail, left, right)
            # Scale landmark positions relative to the edge of the shaft.
            # The maximum support in the incoming direction should stay
            # close to the opening's registered reach.
            depth = (p[:, :, 0].amax(1) - f[:, 2]).abs()
            position = top + area * 0.25
            loss = loss + self.fair * (
                regular * 0.6 + depth * 0.64 + h * position + hook * 0.24 * toe
            )
        if self.breadth:
            z = self.widths(p) - self.widths(goal)
            diff = (z[:, 1:] - z[:, :1]).abs().mean(1)
            loss = loss + self.breadth * falls * (0.62 * diff + 0.12 * z.abs().mean(1))
        return loss.mean(), p

    @torch.no_grad()
    def metrics(self, field, rail, f, g, y, labels, actions):
        ctrl, left, right, size = render(rail, f, actions)
        p, loc = self.sample(ctrl, rail[:, :, 12])

        def landmark(p, w):
            x, v = p.unbind(2)
            tip = v.gather(1, x.argmax(1)[:, None]).squeeze(1)
            return (
                (-v.amin(1) - 0.5 * w) * field[:, 0]
                + (field[:, 1] + field[:, 2]) * tip
                + (v.amax(1) - 0.5 * w) * field[:, 3]
            )

        arc = norm(p - y).mean(1)
        height = (landmark(p, f[:, 3]) - landmark(y, g[:, 3])).abs()
        fan = (self.bounds.fan(p, 2.0) - self.bounds.fan(y, 2.0)).abs().mean(1)
        area = (wing(p, f[:, 3]) - wing(y, g[:, 3])).abs() * 0.01
        return field[:, :4].T @ torch.stack([torch.ones_like(arc), arc, height, fan, area], 1)
