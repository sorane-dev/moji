"""Continuous 24x24 shift-tolerant orientation maps and local worst-patch checks.

Designed as a deterministic, zero-training Stage-2 verifier/reranker on top of
the 8x8 orientation.Index shortlist. Unlike skeleton thinning (which breaks on
Mincho hairlines and serifs), integer-smoothed 24x24 signed orientation maps
preserve 2px (4% of em) stroke detail while tolerating +/-2px cross-font shifts,
and the worst 6x6 patch (12x12 px) catches localized single-dot or single-stroke
variant differences (e.g. 衤/礻, 黄/黃, 隹, 月) that vanish in global L2 sums.
"""

from __future__ import annotations

import numpy as np
from noto_parts import check

from . import orientation, profiles

SHIFT_PENALTY = 200
PATCH_SIZE = 6
PATCH_STRIDE = 2


def _binomial_2d(planes):
    """Exact integer separable [1, 2, 1] blur on (N, 8, 24, 24)."""
    p = np.pad(planes, ((0, 0), (0, 0), (1, 1), (1, 1)), mode="edge")
    y = p[:, :, :-2, :] + 2 * p[:, :, 1:-1, :] + p[:, :, 2:, :]
    return y[:, :, :, :-2] + 2 * y[:, :, :, 1:-1] + y[:, :, :, 2:]


def grad_maps(tiles, *, use_balance=True):
    """Return integer-rounded (N, 8, 24, 24) Hellinger orientation maps."""
    check(
        tiles.ndim == 3 and tiles.shape[1:] == (profiles.SIDE, profiles.SIDE),
        "Expected (N, 48, 48) cropped tiles",
    )
    src = profiles.balance(tiles) if use_balance else tiles
    n = len(src)
    gx, gy = orientation.gradients(src)
    planes = np.stack(
        [
            plane.reshape(n, 24, 2, 24, 2).sum((2, 4), dtype=np.int64)
            for plane in orientation.votes(gx, gy)
        ],
        axis=1,
    )
    smooth = _binomial_2d(planes)
    mass = np.maximum(smooth.sum(axis=(1, 2, 3), keepdims=True), 1)
    return np.rint(np.sqrt((smooth * 256000.0) / mass)).astype(np.float32)


def shift_score(query_map, candidate_maps):
    """Compare query (8, 24, 24) against candidates (K, 8, 24, 24) over +/-1 cell shifts.

    Returns (best_l2, worst_patch) as int64 arrays of shape (K,):
      - best_l2: minimum global squared L2 across the 9 shifts (+ mild shift penalty).
      - worst_patch: maximum 6x6 patch squared L2 at the best alignment.
    """
    check(query_map.shape == (8, 24, 24), "Expected (8, 24, 24) query map")
    check(
        candidate_maps.ndim == 4 and candidate_maps.shape[1:] == (8, 24, 24),
        "Expected (K, 8, 24, 24) candidate maps",
    )
    k = len(candidate_maps)
    q_inner = query_map[:, 1:23, 1:23].astype(np.int64)
    best_l2 = np.full(k, 10**18, dtype=np.int64)
    best_diff2 = np.zeros((k, 22, 22), dtype=np.int64)

    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            c_sub = candidate_maps[:, :, 1 + dy : 23 + dy, 1 + dx : 23 + dx].astype(
                np.int64
            )
            diff = c_sub - q_inner[None, :, :, :]
            diff2 = (diff * diff).sum(axis=1)
            pen = SHIFT_PENALTY * (abs(dx) + abs(dy))
            tot = diff2.sum(axis=(1, 2)) + pen
            better = tot < best_l2
            if np.any(better):
                best_l2[better] = tot[better]
                best_diff2[better] = diff2[better]

    worst_patch = np.zeros(k, dtype=np.int64)
    limit = 22 - PATCH_SIZE + 1
    for y in range(0, limit, PATCH_STRIDE):
        for x in range(0, limit, PATCH_STRIDE):
            patch = best_diff2[:, y : y + PATCH_SIZE, x : x + PATCH_SIZE].sum(
                axis=(1, 2)
            )
            np.maximum(worst_patch, patch, out=worst_patch)
    return best_l2, worst_patch


def discrepancy(a_image, b_image, *, use_balance=True):
    """Return (shift_l2, worst_patch) between two 160 ppem impressions."""
    maps = grad_maps(
        np.stack([profiles.crop(a_image), profiles.crop(b_image)]),
        use_balance=use_balance,
    )
    l2, patch = shift_score(maps[0], maps[1:2])
    return int(l2[0]), int(patch[0])


def combine_score(stage1, shift_l2, worst_patch):
    """Combine integer Stage-1 512D score with shift-tolerant 24x24 and worst 6x6 patch.

    Fixed integer weights (no dataset-dependent normalization):
      combined = 10 * stage1 + 4 * shift_l2 + 12 * worst_patch
    """
    return (
        10 * np.asarray(stage1, dtype=np.int64)
        + 4 * np.asarray(shift_l2, dtype=np.int64)
        + 12 * np.asarray(worst_patch, dtype=np.int64)
    )
