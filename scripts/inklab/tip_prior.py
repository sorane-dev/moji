"""Modulate context by dispersion measured on the style panel alone.

The prototype is the mean *input* from the 14 training weights. No
template outline is used for drawing. Both the opening and the hand
stay intact. All training sets use the original unmodified input.
"""

from functools import lru_cache

import numpy as np
from scipy.spatial.distance import pdist
import torch

from tip_matrix import BAND, scaffold, Matrix


POSITION = [4, 5, 14, 15]


@lru_cache(maxsize=3)
def typical(root):
    with np.load(root / "nibs" / "exchange" / "train.npz") as z:
        t = z["tags"]
        x = z["x"]
        return np.stack(
            [x[(t[:, 3] == 0) & (t[:, 4] == k)].mean(0, dtype=np.float64) for k in range(4)]
        ).astype(np.float32)


def standard(path, w, d):
    # Remove width and depth only to decide how varied the panel is.
    # Re-sample by length after the change of units.
    v = path * np.array([180.0 / max(d, 1.0), 50.0 / max(w, 1.0)])
    u = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(v, axis=0), axis=1))]
    x = np.linspace(0, u[-1], 97)
    return np.stack([np.interp(x, u, z) for z in v.T], axis=1)


def spread(refs, m):
    a, b, c = [v.detach().cpu().numpy() for v in refs]
    out = np.full((len(a), 4), np.inf, dtype=np.float32)
    for r, (x, y, mask) in enumerate(zip(a, b, c)):
        for k in range(4):
            idx = np.flatnonzero((x[:, k] > 0) & mask)
            if len(idx) < 4:
                continue
            w = x[idx, 7] * 34.0 + 58
            d = x[idx, 6] * 42.0 + 165
            points = (
                scaffold(w, d)
                + ((y[idx] * m.scale**0.76) @ m.basis + m.mean).reshape(-1, 97, 2) * BAND
            )
            norm = np.stack([standard(v, sw, sd) for v, sw, sd in zip(points, w, d)])
            distance = pdist(norm.reshape(len(idx), -1)) / np.sqrt(97.0)
            out[r, k] = np.median(distance)
    return out


class Context:
    def __init__(self, net, root, floor):
        self.net = net
        self.floor = floor
        self.mean = torch.tensor(typical(root))
        self.m = Matrix(root)
        self.refs = None

    def encode(self, z, refs):
        a, b, f = z
        if refs is not self.refs:
            sigma = spread(refs, self.m).astype(np.float64)
            self.amount = torch.tensor(1.0 / (1.0 + (sigma / self.floor) ** 2), dtype=torch.float32)
            self.refs = refs
        role = a[:, :4].argmax(1)
        target = self.mean[role]
        fraction = self.amount[f, role, None]
        shape = a.clone()
        shape[:, POSITION] += fraction * (target[:, POSITION] - shape[:, POSITION])
        image = b + fraction * (target[:, 16:] - b)
        return self.net.encode((shape, image, f), refs)
