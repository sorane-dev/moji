"""A distribution over rules for moving type, independent of the example font.

Each column is a vector-valued function of a control and its surroundings.
The same coefficients must explain *every* letter of an unfamiliar design.
A reference supplies observations along new curves, never paired control
points. No style index, character label or target image enters the graph.
"""

from pathlib import Path
import json

import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from cut_geometry import DIM, VIEWS
from cut_gradient import Boundary, lookup, broadcast, normal, sample
from cut_model import Circuit
from counterform import connect

# Standard deviations in design pixels (em = 128), for the six explicit modes.
SCALES = (1.45, 1.45, 1.20, 1.20, 2.30, 2.30)


class Laws(nn.Module):
    def __init__(self, d=80, width=24, layers=3, blind=False):
        super().__init__()
        self.blind = blind
        self.width = width
        self.shape = nn.Linear(DIM, d)
        if not blind:
            self.paper = nn.Sequential(nn.Linear(VIEWS, d), nn.SiLU(), nn.Linear(d, d))
        self.blocks = nn.ModuleList(Circuit(d) for _ in range(layers))
        self.changes = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, 2 * width))
        self.register_buffer("axes", torch.diag(torch.tensor(SCALES)))
        self.register_buffer("eyes", torch.eye(2))

    def forward(self, x, geo, adj, mask, view, base, simple=False):
        xy = x.unsqueeze(-2) / 64.0 - 1.0
        axis = self.eyes.expand_as(base)
        rules = torch.cat([base, axis, xy * axis], dim=-2)
        precise = self.axes @ rules
        if simple:
            return precise
        h = self.shape(geo)
        if not self.blind:
            h = h + self.paper(view.float() / 127.5 - 1.0)
        mass = mask.float().unsqueeze(-1)
        scale = mass / mass.sum(1, keepdim=True).clamp_min(1.0)
        for layer in self.blocks:
            h = layer(h, adj, scale)
        residual = self.changes(h).view(*x.shape[:2], self.width, 2)
        residual = torch.tanh(residual) * (1.1 / self.width**0.5)
        return torch.cat([precise, residual], dim=-2)


def blend(modes, coef):
    # [letters, vertices, modes, 2] and [cuts, modes] -> [cuts, letters, vertices, 2]
    shape = (len(coef), *modes.shape[:2], 2)
    return (coef @ modes.transpose(-1, -2).reshape(-1, modes.shape[-2]).T).reshape(shape)


def repeat(z, count):
    return z.unsqueeze(0).expand(count, *z.shape).flatten(0, 1)


def pad(items, device):
    """Native and imported masters use the same fp16 feature quantization."""
    import numpy as np

    lengths = np.array([len(it["x"]) for it in items])
    keys = ("x", "geo", "adj", "view", "base")
    n = lengths.max()
    columns = {}
    for key in keys:
        first = items[0][key]
        a = np.zeros((len(lengths), n, *first.shape[1:]), dtype=first.dtype)
        for i, it in enumerate(items):
            a[i, : lengths[i]] = it[key]
        if key == "geo":
            a = a.astype(np.float16).astype(np.float32)
        elif key == "adj":
            a = a.astype(np.int64)
        columns[key] = torch.as_tensor(a, device=device)
    mask = torch.as_tensor(lengths[:, None] > np.arange(n), device=device)
    return columns["x"], columns["geo"], columns["adj"], mask, columns["view"], columns["base"]


def at_edges(quad, geom, modes, source):
    x, geo, adj, mask, *_ = geom
    slot, index = lookup(geo, adj)
    b, d = quad.b[slot], quad.d[slot]
    anchors = broadcast(x, index)
    pos = b @ anchors
    nds = normal(d @ anchors, geo[..., 44], mask)
    length = torch.linalg.vector_norm(nds, dim=-1)
    direction = F.normalize(nds, dim=-1, eps=1e-5)
    delta = direction * 0.68
    ink = (sample(source, pos - delta) - sample(source, pos + delta)).clamp(0.01, 1.0)
    w = length * ink
    w = w / w.sum((-2, -1), keepdim=True).clamp_min(1.0) / len(x)
    # Evaluate the actual cubic modes at the quadrature sites before
    # projecting on the normal. A handle is not a point on the curve.
    spread = connect(modes.flatten(2), index.flatten(1, 2)).reshape(*index.shape, -1)
    effects = (b @ spread).reshape(*pos.shape[:-1], modes.size(-2), 2)
    return pos, effects, direction, sample(source, pos), w


class Fit(nn.Module):
    def __init__(self, quad=5, ridge=0.011, steps=3, radius=0.84):
        super().__init__()
        self.quad = Boundary(quad)
        self.ridge = ridge
        self.radius = radius
        self.steps = steps

    def forward(self, geom, modes, source, target, keep=None, stats=False):
        # Support has shape [cuts, reference letters, 128, 128].
        base, response, direction, zero, w = at_edges(self.quad, geom, modes, source)
        return self.solve(base, response, direction, zero, w, target, keep, stats)

    def solve(self, base, response, direction, zero, w, target, keep=None, stats=False):
        many, n = target.shape[:2]
        dim = response.shape[-2]
        z = (response * direction.unsqueeze(-2)).sum(-1).reshape(-1, dim)
        eye = torch.eye(dim, dtype=z.dtype, device=z.device)
        regularize = eye * self.ridge
        if keep is not None:
            w = w * keep[:, None, None]
            w = w / w.sum().clamp_min(1.0e-7)
        prior = w.reshape(1, -1)
        goals = target.flatten(0, 1)
        theta = torch.zeros((many, dim), dtype=z.dtype, device=z.device)
        motion = response.detach().transpose(-1, -2).reshape(-1, dim)
        for stage in range(self.steps):
            # Treat the next set of correspondences as observations. Backprop
            # through the weighted normal equations, not the matching rule.
            with torch.no_grad():
                pos = base.unsqueeze(0) + (theta @ motion.T).reshape(many, *base.shape)
                diff = sample(goals, pos.flatten(0, 1)).reshape(many, n, -1)
                error = diff.flatten(1) - zero.reshape(1, -1)
                target_move = theta @ z.T + error.clamp(-4.5, 4.5)
                radius = 1.85 if stage == 0 else self.radius
                weight = prior / torch.sqrt(1.0 + (error / radius).square())
            trans = (weight.unsqueeze(-1) * z).transpose(1, 2)
            gram = trans @ z + regularize
            rhs = trans @ target_move.unsqueeze(-1)
            theta = torch.linalg.solve(gram, rhs).squeeze(-1)
        if stats:
            return theta, gram
        return theta


def penalty(delta, g):
    x, geo, adj, mask = g[:4]
    right = adj[..., 1]
    diff = connect(delta, right) - delta
    edge = connect(x, right) - x
    length = torch.linalg.vector_norm(edge, dim=-1)
    tangent = edge / length.clamp_min(0.05).unsqueeze(-1)
    stretch = (diff * tangent).sum(-1)
    bend = diff[..., 0] * tangent[..., 1] - diff[..., 1] * tangent[..., 0]
    fold = F.relu(-stretch - length * 0.65).square()
    axial = geo[..., 1] * (edge == 0).any(-1)
    smooth = diff.square().sum(-1) / (1.2 + length)
    cost = smooth + 2.6 * fold + 0.45 * axial * bend.square() + 0.025 * delta.square().sum(-1)
    return (cost * mask).sum(-1) / mask.sum(-1)


def loss(quad, geom, modes, theta, source, goals, area, width, stiffness, darkness):
    # Shape derivative for spatial ink error and total amount of ink.
    count = len(theta)
    step = blend(modes, theta).flatten(0, 1)
    g = tuple(repeat(x, count) for x in geom[:4])
    x, geo, adj, mask = g
    y = x + step
    grad, distance = quad(y, geo, adj, mask, goals.flatten(0, 1), width, (x, repeat(source, count)))
    if darkness:
        sites, n = quad.points(y.detach(), geo, adj, mask)
        surface = (sites * n).sum((1, 2, 3)) * 0.5
        length = torch.linalg.vector_norm(n, dim=-1).sum((1, 2)).clamp_min(1.0)
        force = torch.tanh((surface - area.flatten()) / (length * 0.30)) / length
        r, _ = quad.points(y, geo, adj, mask)
        grad = grad + darkness * force * ((r - sites) * n).sum((1, 2, 3))
    return (grad + stiffness * penalty(step, g)).mean(), distance.mean()


def load(folder: Path, device="cpu"):
    cfg = json.loads((folder / "config.json").read_text())
    net = load_weights(Laws(**cfg["model"]), folder / "model.safetensors", device)
    return net, Fit(**cfg["fit"]).to(device), cfg
