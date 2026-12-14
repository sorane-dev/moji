"""Antialias a learned moving footprint independently of the knot spacing.

A trajectory segment can be long relative to a Mincho hairline. A fixed
number of quadrature steps creates false islands. Limit the travel in units
of local kernel width, including on the inside of curves.
"""

import numpy as np
import torch
from sweep import imprint, to_ink


def interpolate(x, q=4, smooth=0.78, floor=0.68):
    v = np.array(x, dtype="float32", copy=True)
    v[..., 2:] = v[..., 2:].clip(min=floor)
    if q == 1:
        return v
    p = v[:, :-1]
    diff = np.diff(v, axis=1)
    velocity = np.concatenate([diff[:, :1], (diff[:, 1:] + diff[:, :-1]) * 0.5, diff[:, -1:]], 1)
    a = velocity[:, :-1] - diff
    b = velocity[:, 1:] - diff
    t = np.arange(q, dtype=np.float32)[None, None, :, None] / q
    z = (
        p[:, :, None]
        + t * diff[:, :, None]
        + smooth * t * (1 - t) * ((1 - t) * a[:, :, None] - t * b[:, :, None])
    )
    out = np.concatenate([z.reshape(len(v), -1, 4), v[:, -1:]], 1)
    out[..., 2:] = out[..., 2:].clip(min=floor)
    return out


@torch.inference_mode()
def fields(x, n=128, smooth=0.78, floor=0.68):
    v = interpolate(x, 4, smooth, floor)
    # Bin strokes by their maximum step in the pen's own metric.
    delta = np.diff(v[..., :2], axis=1)
    radius = np.minimum(v[:, 1:, 2:], v[:, :-1, 2:])
    dist = np.linalg.norm(delta / radius, axis=-1)
    requested = np.ceil(dist.max(1) / 1.30).clip(1, 32)
    result = np.empty((len(v), n, n), "float32")
    low = 0
    for k in (1, 2, 3, 5, 8, 12, 18, 25, 32):
        idx = np.flatnonzero((requested > low) & (requested <= k))
        low = k
        if not len(idx):
            continue
        for first in range(0, len(idx), 16):
            rows = idx[first : first + 16]
            p = torch.from_numpy(v[rows])[None]
            mask = torch.ones((1, len(rows)), dtype=torch.bool)
            result[rows] = imprint(p, mask, n=n, factor=k, layered=True)[0].numpy()
    return result


def ink(law, n=128, smooth=0.78, floor=0.68):
    return to_ink(fields(law, n, smooth, floor).sum(0), n)
