"""From a contextual fragment back to an independent letter.

Two different unknowns matter. First predict the typographic body occupied
by the letter. Then move its actual contours, which need not dilate in
proportion to that body. Inputs come from a different glyph, including
when learning from its known independent form.
"""

import json
import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from cut_gradient import sample
from cut_geometry import DIM, VIEWS
from cut_model import Circuit
from family_model import penalty

CONTEXT = 98
HINT = 49
PATCH = (-12.0, -7.0, -4.0, -2.0, 0.0, 2.0, 4.0, 7.0, 12.0)


def scale_box(x, start, goal):
    a, b = start.chunk(2, -1)
    c, d = goal.chunk(2, -1)
    factor = ((d - c) / (b - a).clamp_min(3.0)).clamp(0.47, 5.5)
    origin, dst = (a + b) * 0.5, (c + d) * 0.5
    moved = (x - origin[:, None]) * factor[:, None] + dst[:, None]
    return moved, factor


class Solo(nn.Module):
    def __init__(self, d=96, layers=3, limit=16.0):
        super().__init__()
        self.limit = limit
        self.desc = nn.Sequential(
            nn.Linear(CONTEXT + HINT + 1, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU()
        )
        self.box = nn.Linear(d, 4)
        self.info = nn.Linear(DIM + 6, d)
        self.near = nn.Sequential(nn.Linear(VIEWS, d), nn.SiLU(), nn.Linear(d, d))
        self.guide = nn.Sequential(nn.Linear(len(PATCH) ** 2, d), nn.SiLU(), nn.Linear(d, d))
        self.steps = nn.ModuleList(Circuit(d) for _ in range(layers))
        self.delta = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 2))
        self.rank = nn.Sequential(nn.Linear(d * 2 + 3, d), nn.SiLU(), nn.Linear(d, 2))
        axis = torch.tensor(PATCH)
        patch = torch.stack(torch.meshgrid(axis, axis, indexing="xy"), -1).reshape(-1, 2)
        self.register_buffer("patch", patch)
        self.register_buffer("normal", torch.tensor([12.0, 12.0, 116.0, 116.0]))
        self.register_buffer("target", torch.tensor([8.0, 7.0, 120.0, 121.0]))
        nn.init.zeros_(self.box.bias)
        nn.init.normal_(self.delta[-1].weight, std=0.008)
        nn.init.zeros_(self.delta[-1].bias)

    def forward(self, x, geo, adj, mask, view, box, local, hint, summary, visible):
        s = visible.float()[:, None]
        desc = self.desc(torch.cat([local, summary * s, s], dim=-1))
        initial = self.target + 0.76 * s * (self.normal + summary[:, :4] * 24.0 - self.target)
        rect = initial + 26 * torch.tanh(self.box(desc))
        # Separate supervision for overall scale. Only a small part of
        # the boundary gradient needs to pass through the size regression.
        goal = 0.86 * rect.detach() + 0.14 * rect
        base, factor = scale_box(x, box, goal)
        mid = (box[:, :2] + box[:, 2:]) * 0.5
        span = (box[:, 2:] - box[:, :2]).clamp_min(3.0)
        pos = (x - mid[:, None]) / span[:, None] * 2
        coord = torch.cat([pos, base / 64.0 - 1.0, factor.log()[:, None].expand_as(x)], dim=-1)
        region = base.detach()[:, :, None] + self.patch
        # These are learned soft guides from other characters, not targets.
        guide = F.grid_sample(
            hint[:, None].float() / 255.0, region / 64.0 - 1.0, align_corners=False
        )[:, 0]
        h = self.info(torch.cat([geo, coord], dim=-1)) + desc[:, None]
        h = h + self.near(view.float() / 127.5 - 1.0) + self.guide(guide * 2.0 - 1.0) * s[:, None]
        weight = mask.float().unsqueeze(-1)
        pool = weight / weight.sum(1, keepdim=True).clamp_min(1.0)
        for layer in self.steps:
            h = layer(h, adj, pool)
        step = self.limit * torch.tanh(self.delta(h) / (self.limit / 3.2))
        stats = torch.cat([(h * pool).sum(1), desc, (step.abs() * pool).sum(1) * 0.25, s], dim=-1)
        cost = self.rank(stats)
        return dict(base=base, factor=factor, box=rect, step=step, pos=base + step, cost=cost)


@torch.no_grad()
def projection(r, nds, field):
    """First variation of normalized sliced CDF losses via Green's theorem.

    At t, integral over {x <= t} equals the boundary integral of min(x-t,0)
    times the x component of the outer normal. The variation needs just the
    indicator. The same calculation on y avoids matching individual strokes
    or forcing equal numbers of contours.
    """
    mass = field.sum((1, 2)).clamp_min(1.0)
    area = (r * nds).sum((1, 2, 3)).mul(0.5).clamp_min(60.0)
    steps = torch.arange(1, 129, device=r.device, dtype=torch.float32)
    pressure = torch.zeros_like(r[..., 0])
    score = 0.0
    for dim in (0, 1):
        pos = r[..., dim].flatten(1)
        n = nds[..., dim].flatten(1)
        bins = pos.floor().long().clamp(0, 128)

        def cumulative(z):
            return z.new_zeros(len(z), 129).scatter_add_(1, bins, z).cumsum(1)[:, :128]

        degrees = cumulative(pos * n) - steps * cumulative(n)
        actual = degrees / area[:, None]
        reference = field.sum(1 + dim).cumsum(1) / mass[:, None]
        error = actual - reference
        phi = torch.tanh(error / 0.032)
        tails = F.pad(phi.sum(1, keepdim=True) - phi.cumsum(1), (1, 0))
        coeff = (tails.gather(1, bins) - (phi * actual).sum(1, keepdim=True)) / area[:, None]
        pressure = pressure + coeff.reshape_as(pressure) * 0.5
        score = score + error.abs().sum(1) * 0.5
    return pressure, score, area, mass


def criterion(model, g, truth, rect, q, width, transport=0.18, rays=None):
    x, geo, adj, mask = g[:4]
    alpha = truth[..., 0].float() / 255.0
    point = model["pos"]
    extra = 0.0
    if rays is not None:
        from solo_constraints import project, resist

        velocity = project(model["base"], model["step"], g, rays)
        point = model["base"] + velocity
        extra = 0.20 * resist(model["base"], velocity, model["factor"], rays)
    with torch.no_grad():
        r, nds = q.points(point.detach(), geo, adj, mask)
        size = torch.linalg.vector_norm(nds, dim=-1)
        perimeter = size.sum((1, 2)).clamp_min(1.0)
        d = sample(truth[..., 1], r)
        dist = (d.abs() * size).sum((1, 2)) / perimeter
        move, proj, area, mass = projection(r, nds, alpha)
        out = torch.tanh((area - mass) / (0.59 * perimeter))
        normal = -torch.tanh(d / width) + 0.34 * out[:, None, None]
        normal = normal + transport * (move * perimeter[:, None, None]).clamp(-5, 5)
        force = nds * normal.unsqueeze(-1) / perimeter[:, None, None, None]
    z, _ = q.points(point, geo, adj, mask)
    shape = ((z - r) * force).sum((1, 2, 3))
    forecast = model["cost"]
    predict = F.smooth_l1_loss(
        forecast, torch.stack([dist, proj * 0.32], 1).clamp_max(4.5), beta=0.21, reduction="none"
    ).mean(1)
    crude = F.smooth_l1_loss(model["box"], rect, beta=1.4, reduction="none").mean(1)
    g0 = (model["base"].detach(), geo, adj, mask)
    smooth = penalty(model["step"], g0)
    quality = (1 / (1 + (proj / 10.0) ** 2)).clamp_min(0.15)
    loss = (shape + 0.018 * smooth + 0.049 * crude) * quality + 0.029 * predict + extra
    return loss.mean(), torch.stack(
        [dist.mean(), proj.mean(), crude.mean(), predict.mean()]
    ).detach()


def read(folder, device="cpu"):
    cfg = json.loads((folder / "config.json").read_text())
    net = load_weights(Solo(**cfg["model"]), folder / "model.safetensors", device)
    return net, cfg
