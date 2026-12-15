"""Condition the shape, width and turning of a serif on its intended rise.

Learning uses printed master pairs, including unequal seam widths. The
first variant leaves the contour intact at zero height change. A second
coefficient permits a response to a difference in seam width as well.
"""

import json
import numpy as np
import torch
from torch import nn

from tip_matrix import BAND, DIMS
from tip_net import mlp, Block, initialize
from sources import hash_of
from blocks import load_weights


class Shape(nn.Module):
    def __init__(self, width=96, opening=False):
        super().__init__()
        self.opening = opening
        self.map = mlp(16 + DIMS + 4 + 22, width, width)
        self.join = nn.Sequential(Block(width), Block(width), nn.LayerNorm(width))
        self.shift = nn.Linear(width, DIMS * (2 if opening else 1))
        initialize(self.shift, 0.008)

    def forward(self, x, code, peak, want, panel):
        drive = (want - peak).clamp(-40, 40) / 30
        width = panel[:, 11] - x[:, 7]
        terms = torch.stack([drive, peak / 40 - 1, want / 40 - 1, width], 1)
        query = torch.cat([x, code, terms, panel[:, 2:]], 1)
        change = self.shift(self.join(self.map(query)))
        new = code + change[:, :DIMS] * drive[:, None]
        if self.opening:
            new = new + change[:, DIMS:] * width[:, None].clamp(-2, 2)
        return new


def load_shape(folder):
    config = json.loads((folder / "config.json").read_text())
    return load_weights(Shape(**config["network"]), folder / "model.safetensors", "cpu")


def rows(base, scope, mode):
    path = base / "serif-rows" / f"{scope}-{mode}.npz"
    meta = json.loads(path.with_suffix(".json").read_text())
    assert meta["sha"] == hash_of(path)
    assert meta["data"] == hash_of(base / "exchange" / (scope + ".npz"))
    for name in ("paired", "serif", "serif-one"):
        assert meta[name] == hash_of(base / name / "model.safetensors")
    with np.load(path) as z:
        return dict(z), meta


def wing(points, width):
    """Signed area of the projection above the upper seam, trapezoidal samples."""
    if torch.is_tensor(points):
        h = (-points[..., 1] - width[:, None] * 0.5).clamp_min(0)
    else:
        h = np.maximum(0, -points[..., 1] - width[:, None] * 0.5)
    dx = points[:, :-1, 0] - points[:, 1:, 0]
    return ((h[:, 1:] + h[:, :-1]) * 0.5 * dx).sum(1)


class Set:
    def __init__(self, base, scope, mode, m, device, sample=0):
        self.device = device
        h, self.info = rows(base, scope, mode)
        self.n = len(h["pair"])
        ids = np.arange(self.n)
        if sample > 0:
            ids = np.random.default_rng(24401).permutation(ids)[:sample]
            self.n = len(ids)
        self.data = {
            k: torch.as_tensor(h[k][ids], device=device)
            for k in [
                "state",
                "code",
                "peak",
                "prediction",
                "hand",
                "features",
                "goalIndex",
                "truth",
            ]
        }
        for k in ["panels", "goal", "goalFeatures"]:
            self.data[k] = torch.as_tensor(h[k], device=device)
        self.mean = torch.as_tensor(m.mean.reshape(1, 97, 2) * BAND, device=device)
        self.basis = torch.as_tensor(m.basis * (m.scale**0.76 * BAND)[:, None], device=device)
        t = torch.linspace(0.0, 1.0, 97, device=device)
        self.scale = torch.stack([torch.sin(t * torch.pi), 0.5 - t], 1)
        self.scale[-1, 0] = 0

    def batch(self, ids, teacher=None):
        d = self.data
        j = d["goalIndex"][ids]
        base = d["features"][ids, 2:4]
        x = d["state"][ids]
        old = d["code"][ids]
        peak = d["peak"][ids]
        hand = d["panels"][d["hand"][ids]]
        truth = d["truth"][ids]
        want = d["prediction"][ids, 0]
        if teacher is not None:
            want = torch.where(torch.rand_like(want) < teacher, truth, want)
        args = x, old, peak, want, hand
        return (
            args,
            self.mean + self.scale * base[:, None],
            base[:, 1],
            d["goal"][j],
            d["goalFeatures"][j, 3],
            truth,
        )

    def losses(self, net, ids, teacher=None):
        args, c, width, goal, ref, truth = self.batch(ids, teacher)
        u = net(*args)
        shift = ((u - args[1]) @ self.basis).view(-1, 97, 2)
        points = (u @ self.basis).view(-1, 97, 2) + c
        got = -points[:, :, 1].amin(1) - width * 0.5
        error = points - goal
        distance = (error.square().sum(2) + 0.02).sqrt().mean(1)
        slope = torch.diff(error, dim=1).abs().mean((1, 2))
        height = (got - truth).abs()
        control = (got - args[3]).abs()
        area = (wing(points, width) - wing(goal, ref)).abs() / 100
        undo = shift.abs().mean((1, 2))
        bend = torch.diff(shift, n=2, dim=1).abs().mean((1, 2))
        # Measure both sides over the first four and first eight intervals.
        # The curve fitter already preserves the infinitesimal tangent.
        # A bowed shaft can still return sharply just beyond this point.
        f = self.data["features"][ids, 4:].reshape(-1, 2, 2)
        sides = torch.stack([points[:, :9], points[:, -9:].flip(1)], 1)
        step = sides[:, :, 4::4] - sides[:, :, :1]
        normal = f[..., None, 0] * step[..., 1] - f[..., None, 1] * step[..., 0]
        shaft = normal.abs().mean((1, 2))
        # Align the outer ends of the reference cap for the path objective.
        # Retain the physical target around its crown.
        d = (width - ref)[:, None]
        ramp = self.scale[:, 1].mul(2.4).clamp(-1, 1)
        cut = (ramp.abs() - 0.50).clamp_min(0) * ramp.sign()
        close = error[:, :, 1] - d * cut
        seated = (error[:, :, 0].square() + close.square() + 0.02).sqrt().mean(1)
        return torch.stack([distance, height, area, slope, control, undo, bend, shaft, seated], 1)

    @torch.inference_mode()
    def check(self, net):
        from cool import pace

        net.eval()
        log = []
        for ids in torch.arange(self.n, device=self.device).split(1024):
            log.append(self.losses(net, ids))
            pace(self.device)
        return torch.cat(log).mean(0).cpu().numpy()
