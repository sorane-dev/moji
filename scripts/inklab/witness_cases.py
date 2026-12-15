"""Controlled synthetic flaws and benign changes of style, shift and width."""

import numpy as np
import torch
from torch.nn import functional as F

from witness_net import localized


class Examples:
    def __init__(self, a, counts, dev):
        self.tiles = torch.as_tensor(a, device=dev)
        self.n = torch.as_tensor(counts, device=dev)
        self.dev = dev
        p = torch.arange(64, dtype=torch.float32, device=dev) + 0.5
        self.xy = torch.stack(torch.meshgrid(p, p, indexing="xy"), -1)[None]

    def batch(self, rng, batch, ids=None):
        # The index agreement is the only content label. On 1/5 of pairs the
        # comparison is within, rather than between, the two type designs.
        def tensor(v):
            return torch.as_tensor(v, device=self.dev)

        sel = rng.choice(len(self.tiles), batch, replace=False) if ids is None else ids
        cut = rng.integers(2, size=batch)
        ids = tensor(np.tile(sel, 2))
        kinds = tensor(np.r_[cut, cut ^ (rng.random(batch) > 0.2)])
        count = self.n[ids, kinds].float()
        raw = self.tiles[ids, kinds]
        x = raw[..., 0].float() / 255
        n = len(x)

        def rand(*tail):
            return tensor(rng.random((n, *tail), dtype=np.float32))

        def scalar():
            return rand(1, 1)

        # On some samples both views are damaged, independently. Paint out
        # a printed island, fill a counter, or shift a fragment elsewhere.
        chosen = (rand(2) * count).floor() + 1
        region = (raw[..., 1] == chosen[:, 0, None, None]).float()
        hole = (raw[..., 2] == chosen[:, 1, None, None]).float()
        p = self.xy
        where = scalar()
        center = rand(1, 1, 2) * 44 + 10
        scale = rand(1, 1, 2) * 13 + 5
        patch = (1 - (((p - center) / scale) ** 2).sum(-1)) * 7
        edge = rand(1, 1, 2) * 2 - 1
        cutline = ((p - 32) * edge).sum(-1) - (scalar() * 10 + 6)
        crop = torch.where(where < 0.7, patch, cutline).clamp(0, 1)
        which = scalar()
        delete = torch.where((which < 0.38) & (count[:, 0, None, None] > 0), region, crop)
        fill = (which >= 0.78) & (count[:, 1, None, None] > 0)
        missing = x * delete
        shift = (rand(1, 1, 2) * 2 - 1) * 15

        def sample(pic, points):
            return F.grid_sample(pic, points / 32 - 1, align_corners=False)

        moved = sample(missing[:, None], p + shift)[:, 0]
        changed = (x - missing).clamp_min(0)
        changed = torch.where(scalar() < 0.45, torch.maximum(changed, moved), changed)
        changed = torch.where(fill, torch.maximum(x, hole), changed)
        donor = x.roll(1, 0)
        changed = torch.where(which > 0.94, x * (1 - crop) + donor * crop, changed)
        altered = scalar() < 0.48
        changed = torch.where(altered, changed, x)

        # Apply the same local warp to a damaged drawing and its private
        # clean counterfactual. No counterpart's warp is shared with it.
        stretch = 0.89 + rand(1, 1, 2) * 0.22
        low = rand(2, 4, 4) * 2 - 1
        variation = F.interpolate(low, size=(64, 64), mode="bilinear", align_corners=False)
        field = (p - 32) * stretch + 32 + (rand(1, 1, 2) * 2 - 1) * 2.5
        field = field + variation.permute(0, 2, 3, 1) * (rand(1, 1, 1) * 3.2)
        pair = sample(torch.stack([x, changed], 1), field)
        # Nonlinear gray response in both observations is a nuisance.
        contrast = rand(1, 1, 1) * 1.6 - 0.8
        alpha = (pair + contrast * pair * (1 - pair)).clamp(0, 1)
        clean, obs = alpha[:, 0], alpha[:, 1]
        return obs, localized(clean, obs)
