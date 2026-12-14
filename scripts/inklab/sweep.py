"""Learn a continuous footprint for each contributing stroke.

A second decoder for the pen experiment. It predicts displacement and
two spatial scales along each sampled trajectory. The common ink field
is a sum of line integrals of local (position-dependent) kernels. No
KAGE styles, parametric endpoint categories, pressure measurements,
raster exemplars or character identities are required at inference.
"""

import json
from pathlib import Path
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from cool import pace
from nib import subdivide
from penplan import geometry, Attention
from trace_fit import batch_lines
from traces import LENGTH


def segments(p):
    gap = torch.diff(p, dim=2)
    rear = F.pad(gap, (0, 0, 1, 0))
    fore = F.pad(gap, (0, 0, 0, 1))
    return rear, fore


def local(p, mask):
    b, s, n, _ = p.shape
    u, v = segments(p)
    left = torch.linalg.vector_norm(u, dim=-1)
    right = torch.linalg.vector_norm(v, dim=-1)
    length = left.cumsum(-1)
    total = length[:, :, -1:]
    axis = torch.arange(n, device=p.device, dtype=p.dtype).view(1, 1, n).expand_as(length)
    info = torch.stack(
        [
            length / 75.0,
            (total - length) / 75.0,
            (-0.16 * length).exp(),
            (0.16 * (length - total)).exp(),
            left / 6.0,
            right / 6.0,
            axis / (n - 1),
            axis == 0,
            axis == (n - 1),
        ],
        -1,
    )
    both = F.normalize(u + v, dim=-1, eps=0.15)
    a, d = both.unbind(-1)
    rotation = torch.stack([a.square() - d.square(), 2 * a * d], -1)
    # The observed density at displaced points distinguishes neighbors that
    # need room on opposite sides of the stroke and crossing ink.
    delta = (
        torch.arange(2, 128, 4, device=p.device, dtype=p.dtype) - p.flatten(1, 2).unsqueeze(-1)
    ) / 3.45
    h, g = (-0.5 * delta.square()).clamp_min(-20.0).exp().unbind(2)
    amount = (left + right) * 0.5 + ((axis == 0) | (axis == (n - 1))).float() * 3.4
    weight = (amount * mask[:, :, None]).flatten(1)[:, :, None] / (3.45 * 2.506628)
    data = torch.stack([torch.ones_like(a), a.square() - d.square(), 2 * a * d], -1).flatten(1, 2)
    image = (
        g.transpose(1, 2) @ ((h * weight)[:, :, :, None] * data[:, :, None, :]).flatten(2)
    ).view(b, 32, 32, 3)
    # 9 probes in the plane including the current point.
    offsets = torch.tensor(
        [[-8, -8], [0, -8], [8, -8], [-8, 0], [0, 0], [8, 0], [-8, 8], [0, 8], [8, 8]],
        device=p.device,
    )
    grid = (p[:, :, :, None] + offsets).flatten(2, 3) / 64.0 - 1.0
    close = F.grid_sample(image.permute(0, 3, 1, 2), grid, align_corners=False)
    return torch.cat(
        [
            (p - 64.0) / 48.0,
            (p - p.mean(2, keepdim=True)) / 32.0,
            u / 6.0,
            v / 6.0,
            F.normalize(u, dim=-1, eps=0.15),
            F.normalize(v, dim=-1, eps=0.15),
            both,
            rotation,
            info,
            close.permute(0, 2, 3, 1).reshape(b, s, n, -1),
        ],
        -1,
    )


class Neighborhood(nn.Module):
    def __init__(self, d, step=1):
        super().__init__()
        self.step = step
        self.norm = nn.LayerNorm(d)
        self.net = nn.Sequential(nn.Linear(3 * d, d * 2), nn.SiLU(), nn.Linear(d * 2, d))
        nn.init.normal_(self.net[-1].weight, std=0.025)
        nn.init.zeros_(self.net[-1].bias)

    def forward(self, x):
        h = self.norm(x)
        n = self.step
        nb = torch.cat([F.pad(h[:, :, :-n], (0, 0, n, 0)), h, F.pad(h[:, :, n:], (0, 0, 0, n))], -1)
        return x + self.net(nb)


class Sweep(nn.Module):
    def __init__(self, d=64, heads=4):
        super().__init__()
        self.stem = nn.Linear(LENGTH * 5 - 3 + 10, d)
        self.signal = nn.Linear(52, d)
        self.condition = nn.Sequential(nn.Linear(5, d), nn.SiLU(), nn.Linear(d, d))
        self.bias = nn.Sequential(nn.Linear(22, 32), nn.SiLU(), nn.Linear(32, heads * 5))
        self.h = heads
        self.attention = nn.ModuleList([Attention(d, heads) for _ in range(2)])
        self.steps = nn.ModuleList([Neighborhood(d, step) for step in (1, 2, 4, 1)])
        self.mix = nn.Linear(d, d)
        self.project = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 4))
        nn.init.normal_(self.project[-1].weight, std=0.012)
        nn.init.zeros_(self.project[-1].bias)

    def forward(self, p, mask, condition):
        cut, heft, mode = condition.unbind(-1)
        graph, pair = geometry(p, mask, mode)
        state = self.condition(
            torch.stack([cut * 2.0 - 1.0, heft, cut * heft, heft.square(), mode], -1)
        )
        x = self.stem(graph) + state[:, None]
        b, s = x.shape[:2]
        edge = self.bias(pair).view(b, s, s, self.h, 5).permute(0, 3, 1, 2, 4)
        for layer in self.attention:
            x = layer(x, edge[..., 0], edge[..., 1:], mask)
        h = self.signal(local(p, mask)) + 0.55 * x[:, :, None]
        for j, layer in enumerate(self.steps):
            h = layer(h)
            if j == 1:
                h = h + self.mix(h.mean(2, keepdim=True)) + 0.65 * state[:, None, None]
        params = self.project(h)
        delta, radius = params.chunk(2, -1)
        spread = 0.37 + F.softplus(radius * 2.0 + 1.9)
        shift = 9.0 * (delta * 0.34).tanh()
        return torch.cat([p + shift, spread.clamp_max(8.5)], -1)


def imprint(profile, mask, n=128, factor=4, layered=False):
    """Separable quadrature evaluated on any square grid.

    The mass is in multiples of local length divided by standard deviation
    *along* the trajectory, so travel with a broad tip need not darken a line.
    """
    samples = subdivide(profile, factor)
    xy, sigma = samples.chunk(2, -1)
    u, v = segments(xy)
    ratio = sigma.reciprocal()
    a = torch.linalg.vector_norm(u * ratio, dim=-1)
    b = torch.linalg.vector_norm(v * ratio, dim=-1)
    ds = (a + b) * 0.5
    # The integral on a half line undercounts a starting mark.
    endpoint = torch.zeros_like(ds)
    endpoint[:, :, [0, -1]] = 1.19
    mass = (ds + endpoint) * mask[:, :, None] * (1.0 / math.sqrt(2 * math.pi))
    grid = (torch.arange(n, dtype=xy.dtype, device=xy.device) + 0.5) * (128.0 / n)
    z = (grid - xy.unsqueeze(-1)) * ratio.unsqueeze(-1)
    fx, fy = (-0.5 * z.square()).clamp_min(-22).exp().unbind(-2)
    if layered:
        return fy.transpose(2, 3) @ (fx * mass.unsqueeze(-1))
    return fy.flatten(1, 2).transpose(1, 2) @ (fx * mass.unsqueeze(-1)).flatten(1, 2)


def opacity(field, sharpness=10.0):
    return torch.sigmoid((field - 0.47) * sharpness)


def loss(profile, p, mask, target, sdf, coarse=False):
    field = imprint(profile, mask, n=64 if coarse else 128, factor=3)
    if coarse:
        target = F.avg_pool2d(target[:, None], 2)[:, 0]
        sdf = F.avg_pool2d(sdf[:, None], 2)[:, 0]
    smooth = opacity(field, 7.8 if coarse else 11.0)
    amount = torch.abs(smooth.mean((1, 2)) - target.mean((1, 2))).mean()
    far = (smooth * (-sdf).relu() + (1.0 - smooth) * sdf.relu()).mean()
    pixel = (smooth - target).square().mean()
    pull = ((field.clamp(max=0.78) - 0.63).square() * target).mean()
    # Smooth centerline corrections and spreads; relief at the ends so that
    # a pointed entry and a wider exit can occur on a thin horizontal.
    shift = profile[..., :2] - p
    width = profile[..., 2:]
    w = mask.float() / mask.sum()

    def avg(t):
        return (t.mean((-1, -2)) * w).sum()

    drift = avg(shift.square())
    variation = avg(torch.diff(shift, dim=2).square())
    bend = avg(torch.diff(shift, n=2, dim=2).square())
    pressure = avg(torch.diff(width, n=2, dim=2).square())
    # Elasticity on the trajectory: prevent a local jump becoming a gap.
    dv = torch.diff(profile[..., :2], dim=2)
    dx = torch.diff(p, dim=2)
    scale = torch.linalg.vector_norm(dx, dim=-1, keepdim=True)
    stretch = avg(
        (torch.linalg.vector_norm(dv, dim=-1, keepdim=True) - scale - 0.75).relu().square()
    )
    fidelity = pixel + 0.057 * far + 0.26 * pull + 0.23 * amount
    regular = (
        drift * 0.00019
        + variation * 0.00115
        + bend * 0.0006
        + pressure * 0.00063
        + stretch * 0.00053
    )
    return fidelity + regular


def load_sweep(root, device="cpu", version="sweep"):
    folder = Path(root) / version
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Sweep(cfg["d"]), folder / "model.safetensors", device)


@torch.inference_mode()
def render(model, lines, settings, mode=0.0, batch=18, n=128, factor=6, detail=False):
    dev = next(model.parameters()).device
    out = []
    laws = []
    for j in range(0, len(lines), batch):
        p, mask = (v.to(dev) for v in batch_lines(lines[j : j + batch]))
        rows = []
        profiles = []
        for cut, weight in settings:
            z = torch.tensor([[cut, weight, mode]], device=dev, dtype=p.dtype).expand(len(p), -1)
            q = model(p, mask, z)
            density = imprint(q, mask, n, factor)
            rows.append(density.cpu().numpy())
            if detail:
                profiles.append(q.cpu().numpy())
            pace(dev)
        if detail:
            for k, entry in enumerate(lines[j : j + batch]):
                laws.append(np.stack([v[k, : len(entry)] for v in profiles]))
        out.append(np.stack(rows, 1))
    value = np.concatenate(out)
    return (value, laws) if detail else value


def to_ink(density, n=128):
    return np.rint(255 * np.clip((density - 0.47) * (3.7 * n / 128.0) + 0.5, 0.0, 1.0)).astype(
        "uint8"
    )
