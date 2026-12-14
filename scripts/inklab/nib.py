"""A stroke-conditioned neural ink field for the pen and sketch experiments.

The network gets anonymous ordered polylines. Its input image records local
contributions from all strokes at once, including tangents, terminations
and subpixel coordinates. Occupancy is not prescribed by a fixed pen.
"""

from pathlib import Path
import json

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import Global, Local, Mod, pack, unpack, load_weights
from cool import pace
from trace_fit import batch_lines
from sources import FACES

# Light, regular and bold *cuts*. The continuous control in the studio is
# an experiment in interpolation and does not represent an OpenType axis.
CUTS = [
    "NotoSansCJK-Regular",
    "NotoSerifCJK-Regular",
    "NotoSansCJK-Light",
    "NotoSerifCJK-Light",
    "NotoSansCJK-Bold",
    "NotoSerifCJK-Bold",
]
assert set(CUTS) <= set(FACES["content"] + FACES["train"])
LABELS = [(0.0, 0.0), (1.0, 0.0), (0.0, -1.0), (1.0, -1.0), (0.0, 1.0), (1.0, 1.0)]
CHANNELS = 14


def subdivide(p, factor=3):
    """Quadrature samples only; the editable pen knots do not change."""
    if factor <= 1:
        return p
    t = torch.arange(factor, device=p.device, dtype=p.dtype).view(1, 1, 1, -1, 1) / factor
    left = p[:, :, :-1, None, :]
    dense = left + (p[:, :, 1:, None, :] - left) * t
    return torch.cat([dense.flatten(2, 3), p[:, :, -1:]], 2)


def sample_features(p, mask):
    """Planar line integrals. Distinct trajectories may overlap in a pixel."""
    p = subdivide(p)
    b, s, n, _ = p.shape
    sigma = 2.02
    diff = torch.diff(p, dim=2)
    distance = torch.linalg.vector_norm(diff, dim=-1).clamp_min(0.07)
    start = F.pad(diff, (0, 0, 1, 0))
    end = F.pad(diff, (0, 0, 0, 1))
    ds = F.normalize(start, dim=-1, eps=0.12)
    de = F.normalize(end, dim=-1, eps=0.12)
    unit = F.normalize(ds + de, dim=-1, eps=0.12)
    u, v = unit.unbind(-1)
    left = F.pad(distance, (1, 0))
    right = F.pad(distance, (0, 1))
    along = left.cumsum(-1)
    length = along[:, :, -1:]
    phase = along / length.clamp_min(0.2)
    t = (along / 4).neg().exp()
    last = ((along - length) / 4).exp()
    mass = (left + right) * 0.5
    mass[:, :, [0, -1]] += sigma * 1.16
    mass *= mask[:, :, None].float() / (sigma * 2.506628)
    values = torch.stack(
        [
            torch.ones_like(u),
            u,
            v,
            u.square() - v.square(),
            2 * u * v,
            2 * phase - 1.0,
            (length / 50.0 - 1.0).clamp(-1, 2).expand_as(u),
            t,
            last,
            ds[..., 0] * de[..., 1] - ds[..., 1] * de[..., 0],
            (de[..., 0] - ds[..., 0]) * 0.75,
            (de[..., 1] - ds[..., 1]) * 0.75,
        ],
        -1,
    )
    delta = (
        torch.arange(1, 128, 2, dtype=p.dtype, device=p.device) - p.flatten(1, 2).unsqueeze(-1)
    ) / sigma
    blob = (-0.5 * delta.square()).clamp_min(-22.0).exp()
    x, y = blob.unbind(2)
    # The additional two moment channels retain offset within a sampling cell.
    z = (values * mass[..., None]).flatten(1, 2)
    fused = y.transpose(1, 2) @ (x.unsqueeze(-1) * z.unsqueeze(2)).flatten(2)
    ink = fused.view(b, 64, 64, CHANNELS - 2)
    a0 = x * mass.flatten(1).unsqueeze(-1)
    mx = y.transpose(1, 2) @ (delta[:, :, 0] * a0)
    my = (delta[:, :, 1] * y).transpose(1, 2) @ a0
    return torch.cat([ink, mx[..., None], my[..., None]], -1)


class Nib(nn.Module):
    def __init__(self, d=64):
        super().__init__()
        k = d * 2
        h = d * 3
        self.style = nn.Sequential(nn.Linear(5, k), nn.SiLU(), nn.Linear(k, k))
        self.first = nn.Linear(CHANNELS * 4, d)
        self.encode = Mod(d, k)
        self.down1 = nn.Linear(d * 4, k)
        self.low = Mod(k, k)
        self.down2 = nn.Linear(k * 4, h)
        self.neck = Mod(h, k)
        self.context = Global(h)
        self.mid = Mod(h, k)
        self.up1 = nn.Linear(h, k * 4)
        self.merge1 = nn.Linear(k * 2, k)
        self.high = Mod(k, k)
        self.up2 = nn.Linear(k, d * 4)
        self.merge2 = nn.Linear(d * 2, d)
        self.decode = Mod(d, k)
        self.out = nn.Sequential(nn.LayerNorm(d), Local(d, d), nn.SiLU(), nn.Linear(d, 16))

    def forward(self, signal, condition):
        cut, heft, mode = condition.unbind(-1)
        z = self.style(torch.stack([cut * 2 - 1, heft, cut * heft, heft.square(), mode], -1))[
            :, None
        ]
        p = self.encode(self.first(pack(signal)), z)
        q = self.low(self.down1(pack(p)), z)
        a = self.neck(self.down2(pack(q)), z)
        a = self.mid(self.context(a), z)
        a = self.high(self.merge1(torch.cat([unpack(self.up1(a)), q], -1)), z)
        a = self.decode(self.merge2(torch.cat([unpack(self.up2(a)), p], -1)), z)
        return unpack(self.out(a), 4)[..., 0]


def load_nib(root, device="cpu", version="nib"):
    folder = Path(root) / version
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Nib(cfg["d"]), folder / "model.safetensors", device)


def objective(pred, alpha, distance):
    contour = F.smooth_l1_loss(pred, distance, beta=0.78, reduction="none")
    boundary = (contour * (1.0 - 0.09 * distance.abs())).mean()
    level = F.binary_cross_entropy_with_logits(pred * 2.2, alpha)
    ink = torch.sigmoid(pred * 3.1)
    tone = (ink.mean((-2, -1)) - alpha.mean((-2, -1))).abs().mean()
    # Row / column projections discourage filling narrow gaps between stems.
    proj = sum((ink.mean(axis) - alpha.mean(axis)).abs().mean() for axis in (1, 2))
    return level + 0.27 * boundary + 1.4 * tone + 0.13 * proj


@torch.inference_mode()
def draw(model, lines, settings, mode=0.0, batch=20):
    dev = next(model.parameters()).device
    result = []
    for j in range(0, len(lines), batch):
        points, valid = batch_lines(lines[j : j + batch])
        feats = sample_features(points.to(dev), valid.to(dev))
        drafts = []
        for family, weight in settings:
            constants = torch.tensor([[family, weight, mode]], device=dev, dtype=torch.float32)
            logits = model(feats, constants.expand(len(feats), -1))
            drafts.append(logits.cpu().numpy())
            pace(dev)
        result.append(np.stack(drafts, axis=1))
    return np.concatenate(result)
