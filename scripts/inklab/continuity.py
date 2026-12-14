"""Stroke-relative diagnostics, measured in the common 128 square.

These are checks against the *planned* gesture, not a count of legible
strokes. A connected blob may obtain a good score. Always show the direct
reference and complementary topology and retrieval measures.
"""

import cv2
import numpy as np


def coverage(ink, p):
    # Cubic and simple baselines are all sampled against the same path.
    a = p[:, :-1, None]
    z = a + (p[:, 1:, None] - a) * np.arange(4, dtype="float32")[None, None, :, None] / 4
    xy = z.reshape(len(p), -1, 2)[:, 3:-2]
    x, y = np.floor(xy).astype("int32").transpose(2, 0, 1)
    valid = (x >= 0) & (y >= 0) & (x < 128) & (y < 128)
    y, x = y.clip(0, 127), x.clip(0, 127)
    dist, label = cv2.distanceTransformWithLabels(
        np.asarray(ink < 128, "uint8"), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
    )
    close = (dist[y, x] <= 3.05) & valid
    tags = np.where(close, label[y, x], 0)
    # Nearest connected foreground component at each probe. A missing point
    # has label 0 and never votes in favor of continuity.
    count = np.array([np.bincount(row, minlength=2)[1:].max() for row in tags])
    ratio = count / tags.shape[1]
    return dict(
        off_path=float(1.0 - close.mean()),
        untraced=float((ratio < 0.8).mean()),
        some_untraced=bool((ratio < 0.8).any()),
        traced=float(ratio.mean()),
    )


def batch(images, lines):
    rows = [coverage(im, p) for im, p in zip(images, lines, strict=True)]
    return {k: np.array([r[k] for r in rows]) for k in rows[0]}


def diagnostics(images):
    fragments = []
    for im in images:
        n, _, stats, _ = cv2.connectedComponentsWithStats(
            (im >= 128).astype("uint8"), connectivity=8
        )
        a = stats[1:, cv2.CC_STAT_AREA]
        fragments.append([np.sum(a <= 8), np.sum(a <= 24), n - 1])
    tiny, small, total = np.asarray(fragments).T
    return dict(tiny=tiny > 0, tiny_count=tiny, small=small > 0, parts_n=total)
