"""Training constraints for expanding a cramped typographic part."""

import json
import numpy as np
import torch
from torch.nn import functional as F

from counterform import connect
from sources import hash_of


class Contacts:
    def __init__(self, root, data):
        folder = root / "solo-data" / data.style
        entry = json.loads((folder / "rays.json").read_text())
        file = folder / "rays.npz"
        assert data.note["sha"] == entry["source"] and hash_of(file) == entry["sha"]
        with np.load(file) as z:
            self.labels = torch.as_tensor(z["labels"], device=data.dev, dtype=torch.long)
            self.points = torch.as_tensor(z["points"], device=data.dev, dtype=torch.long)
            self.rows = torch.as_tensor(z["rows"], device=data.dev)
        self.entry = entry

    def select(self, ids, sample):
        return self.labels[ids], self.points[sample], self.rows[sample]


def project(base, step, g, c):
    """Match shared coordinates; discourage overshooting on short handles.

    The closing edge is treated identically. Padding has exactly zero weight.
    Final generation still uses the full inequality solver.
    """
    adj, mask = g[2:4]
    left, right = adj[..., 0], adj[..., 1]
    loc = c[0]
    valid = mask[..., None].to(step.dtype)
    count = torch.zeros_like(base).scatter_add_(1, loc, valid.expand_as(step))
    factor = valid / count.gather(1, loc).clamp_min(1.0)

    def shared(q):
        summed = torch.zeros_like(q).scatter_add_(1, loc, q * factor)
        return summed.gather(1, loc) * valid

    dx = connect(base, right) - base
    v = shared(step)
    for _ in range(2):
        sign = dx.sign()
        gap = (connect(v, right) - v) * sign + 0.87 * dx.abs()
        excess = F.relu(-gap) * sign * valid
        v = v + 0.46 * shared(connect(excess, left) - excess)
    return v


def resist(base, step, stretch, c):
    """Penalize closing a fine counter or turning a stroke inside out.

    A normal transforms by the inverse transpose. Distances are therefore
    measured along the transformed short direction, even for oblique strokes.
    """
    _, ids, v = c
    coeff, unit, r, white = v[..., :8], v[..., 8:10], v[..., 10], v[..., 11]
    m = connect(base + step, ids.flatten(1, 2)).reshape(*ids.shape, 2)
    delta = (m * coeff.unsqueeze(-1)).sum(-2)
    dirs = F.normalize(unit / stretch[:, None], dim=-1)
    width = (delta * dirs).sum(-1)
    ink = 1.0 - white
    lower = torch.minimum(0.66 * r, white * 1.76 + ink * 1.74)
    reversed = F.relu(lower - width).square()
    # A broad interval can grow with the whole letter. A thin stroke
    # seldom becomes twice as thick just because it has more room.
    fat = ink * F.relu(width - 1.4 * r - 0.45).square()
    valid = (r > 0).float()
    return ((reversed + 0.07 * fat) * valid).sum(1) / valid.sum(1).clamp_min(1.0)
