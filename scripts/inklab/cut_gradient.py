"""Boundary first variation of a weighted ink error, with cubic quadrature.

For a fixed target we can write a coverage error as a constant plus the
integral of a scalar field over the candidate. Its first variation only
needs the value of that field on the boundary. No matching curves and no
second-order gradient through the normal. Uses the *oriented* boundary,
so coincidence and crossings must be tested on the actual final print.
"""

import torch
import numpy as np
from torch import nn
from torch.nn import functional as F

from counterform import connect
from cut_geometry import cubic


def tables(q):
    # One slot per control. A straight edge occupies one slot. Cubic
    # anchors and both handles cover consecutive thirds of their curve.
    knots, weights = np.polynomial.legendre.leggauss(q)
    unit = (knots + 1.0) * 0.5
    t = (unit[None, :] + np.arange(3)[:, None]) / 3
    b, d = cubic(t)
    line = np.stack([1.0 - unit, 0.0 * unit, 0.0 * unit, unit], axis=-1)
    diff = np.broadcast_to([-1.0, 0.0, 0.0, 1.0], line.shape)
    return np.concatenate([b, line[None]]), np.concatenate([d / 3.0, diff[None]]) * (weights * 0.5)[
        :, None
    ]


def lookup(geo, adj):
    n = geo.shape[1]
    phase = geo[..., 2].long()
    slot = torch.where(geo[..., 1] > 0.0, 3, phase)
    head = torch.arange(n, device=geo.device).unsqueeze(0) - phase
    last = adj[..., 3]
    first = adj[..., 1].gather(1, head)
    second = adj[..., 0].gather(1, last)
    return slot, torch.stack([head, first, second, last], dim=-1)


def broadcast(x, index):
    return connect(x, index.flatten(1, 2)).reshape(*index.shape, 2)


def sample(field, r):
    # field is in bytes, center at 128. An out-of-frame sample is white.
    return (
        F.grid_sample(
            field.float().unsqueeze(1),
            r / 64.0 - 1.0,
            mode="bilinear",
            align_corners=False,
            padding_mode="zeros",
        )[:, 0].sub(128.0)
        * 0.05
    )


def normal(tangent, sign, mask):
    return torch.stack([tangent[..., 1], -tangent[..., 0]], dim=-1) * (sign * mask)[..., None, None]


class Boundary(nn.Module):
    def __init__(self, q=8):
        super().__init__()
        b, d = tables(q)
        self.register_buffer("b", torch.tensor(b, dtype=torch.float32))
        self.register_buffer("d", torch.tensor(d, dtype=torch.float32))

    def points(self, x, geo, adj, mask):
        slot, index = lookup(geo, adj)
        controls = broadcast(x, index)
        b, d = self.b[slot], self.d[slot]
        r = b @ controls
        nds = normal(d @ controls, geo[..., 44], mask)
        return r, nds

    @torch.no_grad()
    def first(self, x, geo, adj, mask, target, width, source=None):
        # Evaluate the normal and signed distance with gradients off.
        r, nds = self.points(x, geo, adj, mask)
        length = torch.linalg.vector_norm(nds, dim=-1)
        v = sample(target, r)
        f = -torch.tanh(v / width)
        amount = length.sum((1, 2)).clamp_min(1.0)
        if source is not None:
            # Ignore hidden contours in the input. This is a fixed
            # visibility estimate throughout the step.
            x0, field = source
            r0, n0 = self.points(x0, geo, adj, mask)
            ext = 0.64 * F.normalize(n0, dim=-1, eps=0.00001)
            visibility = (sample(field, r0 - ext) - sample(field, r0 + ext)).clamp(0.06, 1.0)
            f = f * visibility
        g = nds * f.unsqueeze(-1) / amount[:, None, None, None]
        monitor = (v.abs() * length).sum((1, 2)) / amount
        return g, monitor

    def forward(self, x, geo, adj, mask, target, width, source=None):
        g, dist = self.first(x.detach(), geo, adj, mask, target, width, source)
        slot, index = lookup(geo, adj)
        p = broadcast(x, index)
        weights = self.b[slot].transpose(-1, -2) @ g
        # Only its gradient is used. Distances are a separate diagnostic.
        return ((p - p.detach()) * weights).sum((1, 2, 3)), dist
