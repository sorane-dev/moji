"""Inputs for conditional drawing. A font is demonstrated by example only."""

import numpy as np
import torch

from tip_harvest import FAMILIES, STYLE, open_data
from tip_matrix import Matrix, REF_MAX, format_query


def shrink(ink, side):
    n = len(ink)
    w = ink.shape[1] // side
    return ink.reshape(n, side, w, side, w).sum((2, 4), dtype=np.uint16).reshape(n, -1) / (w * w)


def context(ink):
    # 16x16 pixels of neighbouring ink, 8x8 of the whole letter, and
    # eight directional profiles. Images were taken *after* erasure.
    small = ink[:, 0]
    full = ink[:, 1]
    return np.rint(
        np.column_stack(
            [
                shrink(small, 16),
                shrink(full, 8),
                small.mean(1),
                small.mean(2),
                full.mean(1),
                full.mean(2),
            ]
        )
    ).astype(np.uint8)


class Examples:
    def __init__(self, root, device="cpu"):
        self.device = device
        self.m = m = Matrix(root)
        self.tag = m.tags
        self.held = np.array(STYLE)[self.tag[:, 0]]
        features = []
        images = []
        for i, name in enumerate(FAMILIES):
            d, meta = open_data(root, i)
            assert meta == m.info["sets"][name]
            features.append(d["feat"])
            images.append(context(d["ink"]))
        self.feat = np.concatenate(features)
        self.design = format_query(self.feat, self.tag[:, 3])
        self.pictures = np.concatenate(images)
        self.panels = []
        self.extra = []
        for i in range(len(FAMILIES)):
            chosen = self.tag[:, 0] == i
            s = np.flatnonzero(chosen & (self.tag[:, 2] == 4))
            more = np.flatnonzero(chosen & (self.tag[:, 2] == 5))
            assert len(s) <= REF_MAX
            assert len(set(self.tag[s, 1])) <= 16
            self.panels.append(np.pad(s, (0, REF_MAX - len(s)), constant_values=-1))
            self.extra.append(more)
        self.panels = np.stack(self.panels)
        self.key = torch.tensor(self.design, device=device)
        self.scale = torch.tensor(m.scale, device=device)
        self.norm = self.scale.pow(0.76)
        self.y = torch.tensor(m.code, device=device) / self.norm
        self.ink = torch.tensor(self.pictures, device=device)
        self.font = torch.tensor(self.tag[:, 0], device=device, dtype=torch.long)
        self.refset = self.refs()

    def refs(self, rng=None):
        ids = self.panels.copy()
        if rng is not None:
            for i, group in enumerate(self.extra):
                if STYLE[i]:
                    continue
                if rng.random() < 0.6:
                    n = int(rng.integers(24, REF_MAX + 1))
                    ids[i, :n] = rng.choice(group, n, replace=False)
                    ids[i, n:] = -1
        q = torch.tensor(ids, device=self.device)
        return (self.key[q], self.y[q], q >= 0)

    def restrict(self, split, held=False, k=None):
        include = self.tag[:, 2] == split
        if held is not None:
            include &= self.held == held
        if k is not None:
            include &= self.tag[:, 3] == k
        return np.flatnonzero(include)

    def batch(self, index):
        q = torch.as_tensor(index, device=self.device)
        return (self.key[q], self.ink[q].float() / 128.0 - 0.32, self.font[q]), self.y[q]
