"""Learn the mapping from a single 512px observation to virtual sample grids.

Both the fine and the coarse features are derived from the same tile. The
target renderer is consulted only when making labels or scoring predictions.
"""

import numpy as np
from critical import sensitive, windows
from grid_features import block, candidates, encode
from grid_net import predict as grid_vote

SIDE = 512
BASE = 256
QUERY = (24, 48, 128, 256)


def coarse(raw):
    if raw.dtype != np.uint8 or raw.shape[1:] != (SIDE, SIDE):
        raise ValueError("need 512px uint8 coverage masks")
    # 255 includes completely filled cells. Use 1.0 coverage when reducing.
    regions = raw.reshape(len(raw), BASE, 2, BASE, 2)
    totals = regions.sum(axis=(2, 4), dtype=np.uint16) + (regions == 255).sum(
        axis=(2, 4), dtype=np.uint16
    )
    return np.minimum(255, (totals + 2) // 4).astype(np.uint8)


def exact(raw, s):
    """Integrate the fine grid with exact pixel overlaps at arbitrary scales."""
    if not 16 <= s <= 256 or raw.shape[1:] != (SIDE, SIDE) or raw.dtype != np.uint8:
        raise ValueError("invalid coverage grid")
    left = (np.arange(s) * SIDE)[:, None]
    x = (np.arange(SIDE) * s)[None, :]
    weight = (np.minimum(x + s, left + SIDE) - np.maximum(x, left)).clip(0)
    kernel = weight.astype(np.float32) / SIDE
    return kernel @ raw.astype(np.float32) @ kernel.T


def detail(raw, idx, s):
    """Evaluate fine-grid coverage around the uncertain pixels only."""
    w = int(np.ceil(SIDE / s / 2) + 2) * 2
    n, y, x = idx
    center = (np.stack([y, x], axis=1) + 0.5) * (SIDE / s)
    i, j = np.rint(center).astype(int).T
    pad = np.pad(raw, ((0, 0), (w // 2, w // 2), (w // 2, w // 2)))
    views = np.lib.stride_tricks.sliding_window_view(pad, (w, w), axis=(1, 2))
    result = []
    for offset in range(0, len(n), 2048):
        k = slice(offset, offset + 2048)
        crop = views[n[k], i[k], j[k]]
        result.append(block(tuple(v[k] for v in idx), crop, s, side=SIDE))
    return np.concatenate(result) if result else np.empty((0, 30), np.float32)


def features(raw, small, s, encoder, head, *, limit=None, rng=None):
    if not 16 <= s <= 256 or len(raw) != len(small):
        raise ValueError("unaligned scale request")
    x, idx, area = encode(small, s, encoder, limit=limit, rng=rng)
    _, a, b = grid_vote(head, x)
    patch = detail(raw, idx, s)
    values = exact(raw, s)
    predictions = candidates(values[idx], patch)
    centered = predictions - 127.999
    residual = predictions - 4 * np.rint(predictions / 4)
    local = windows(values, idx)
    extras = np.column_stack(
        [
            np.arcsinh(a),
            np.arcsinh(b),
            np.arcsinh(values[idx] - 127.5),
            np.arcsinh(values[idx] - area[idx]),
            np.arcsinh(patch),
            np.arcsinh(centered),
            np.tanh(centered * 5),
            np.abs(residual),
            np.exp(-30 * np.abs(residual)),
            np.arcsinh(local - windows(area, idx)),
            sensitive(local),
        ]
    )
    return np.concatenate([x, extras], axis=1).astype(np.float32), idx, values
