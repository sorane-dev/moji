"""Common glyph-level measures on aligned, square, 8-bit coverage rasters."""

import cv2
import numpy as np

cv2.setNumThreads(1)


def topology(a):
    # Treat diagonal foreground neighbors as joined, use 4-connectivity for white.
    b = np.pad(a.astype("uint8"), 1)
    n = cv2.connectedComponents(b, connectivity=8)[0] - 1
    m = cv2.connectedComponents(1 - b, connectivity=4)[0] - 2
    return n, m


def widths(a):
    # Median tangential run, restricted to runs >=2 px away from the glyph extremities.
    def axis(m):
        d = np.diff(np.pad(m.astype("int16"), ((0, 0), (1, 1))), axis=1)
        lengths = np.nonzero(d < 0)[1] - np.nonzero(d > 0)[1]
        if not lengths.size:
            return 0.0
        return np.percentile(lengths, 40)

    return np.asarray([axis(a), axis(a.T)])


def compare(ink, goal, stem=False):
    if not (ink.shape == goal.shape and ink.ndim == 3):
        raise ValueError("mask shape mismatch")
    a = ink >= 128
    b = goal >= 128
    iou = (a & b).sum((1, 2)) / np.maximum(1, (a | b).sum((1, 2)))
    scale = 1000 / ink.shape[-1]

    def center(v):
        pos = np.arange(v.shape[-1], dtype="float64")
        return np.stack([v.sum(k) @ pos for k in (1, 2)], 1) / np.maximum(1, v.sum((1, 2))[:, None])

    d = np.linalg.norm(center(ink) - center(goal), axis=1) * scale
    hx = np.array([topology(im) for im in a])
    ht = np.array([topology(im) for im in b])
    values = dict(
        iou=iou,
        area_pp=abs(ink.mean((1, 2)) - goal.mean((1, 2))) * (100 / 255),
        pixel_mae=np.abs(ink.astype("float32") - goal).mean((1, 2)) * (100 / 255),
        center=d,
        holes=hx[:, 1] != ht[:, 1],
        closed=np.maximum(ht[:, 1] - hx[:, 1], 0),
        parts=hx[:, 0] != ht[:, 0],
        combined=(hx != ht).any(1),
        empty=~a.any((1, 2)),
    )
    if stem:
        size = np.array([abs(widths(x) - widths(y)) for x, y in zip(a, b)]) * scale
        values["vertical"] = size[:, 0]
        values["horizontal"] = size[:, 1]
    return values


def summarize(arr, mask=slice(None)):
    out = {k: round(float(np.mean(v[mask])), 6) for k, v in arr.items()}
    v = arr["iou"][mask]
    return dict(n=len(v), p05=round(float(np.quantile(v, 0.05)), 6), **out)


def typography(ink):
    """Areas per em and counters per printed-face rectangle. No glyph alignment."""
    n = ink.shape[-1]
    rows = []
    for m in ink >= 128:
        bg = np.pad(1 - m.astype("uint8"), 1, constant_values=1)
        cnt, _, stats, _ = cv2.connectedComponentsWithStats(bg, connectivity=4)
        enclosed = stats[2:, cv2.CC_STAT_AREA].sum() if cnt >= 3 else 0
        x, y, w, h = cv2.boundingRect(m.astype("uint8"))
        rows.append((w * h / (n * n), enclosed / max(1, w * h), enclosed / (n * n)))
    a, b, c = np.asarray(rows).T
    return dict(face=a, counter=b, white=c, ink=ink.mean((1, 2)) / 255)


def optical(pred, goal):
    x, y = typography(pred), typography(goal)
    return {k + "_pp": np.abs(u - y[k]) * 100 for k, u in x.items()}


def interval(values, draws=2000, seed=67101):
    """Bootstrap one row per independent unit supplied by the caller."""
    a = np.asarray(values)
    ix = np.random.default_rng(seed).integers(len(a), size=(draws, len(a)))
    return [round(float(v), 6) for v in np.quantile(a[ix].mean(1), [0.025, 0.975])]
