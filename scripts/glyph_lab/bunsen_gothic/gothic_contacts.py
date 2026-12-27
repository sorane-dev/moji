"""Supervise narrow gaps, and distinguish stylistic joins from accidental bridges."""

from __future__ import annotations

import cv2
import numpy as np

if __package__:
    from .gothic_quality import components
else:
    from gothic_quality import components


def ridge(mask, *, distance=10.0, sigma=1.1, minimum=0.0):
    """Find the bisector of two close, distinct strokes, skipping small specks."""
    labels, areas = components(mask, False)
    usable = areas >= 20
    if np.count_nonzero(usable) < 2:
        return np.zeros_like(mask)
    ink = np.r_[False, usable][labels]
    d, nearest = cv2.distanceTransformWithLabels(
        (~ink).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
    )
    regions = nearest.astype(np.float32)
    border = cv2.dilate(regions, None) != cv2.erode(regions, None)
    border &= (d >= minimum) & (d < distance)
    confidence = np.clip((distance - d) / (distance * 0.45), 0, 1)
    line = cv2.GaussianBlur((border * confidence).astype(np.float32), (0, 0), sigma)
    return np.clip(line * 380 * (1 - 0.85 * mask / 255.0), 0, 255).astype(np.uint8)


def emphasis(teacher):
    """Target the white gap and both flanking strokes in the actual Gothic teacher."""
    gap = ridge(teacher)
    rim = cv2.dilate(gap, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    return cv2.addWeighted(gap, 0.58, rim, 0.42, 0)


def assign(reference, image):
    """Assign each substantial source component to one area in the target, or zero."""
    labels, areas = reference
    usable = np.flatnonzero(areas >= 20)
    goal, parts = components(image, False)
    n = len(parts) + 1
    if not len(usable) or not len(parts):
        return np.zeros(len(usable), dtype=int)
    if (len(areas) + 1) * n > 65536:
        out = []
        for j in usable:
            counts = np.bincount(goal[labels == j + 1], minlength=2)[1:]
            k = counts.argmax()
            out.append(k + 1 if counts[k] >= areas[j] * 0.19 else 0)
        return np.array(out)
    bins = np.bincount((labels * n + goal).ravel(), minlength=(len(areas) + 1) * n)
    hist = bins.reshape(-1, n)[1:, 1:][usable]
    best = hist.argmax(axis=1)
    ok = hist[np.arange(len(usable)), best] >= areas[usable] * 0.19
    return np.where(ok, best + 1, 0)


def pairs(labels):
    """Count unordered pairs with the same nonzero component label."""
    _, sizes = np.unique(labels[labels > 0], return_counts=True)
    return int((sizes * (sizes - 1)).sum() // 2)


def contact_errors(source, teacher, candidate):
    """Compare only pairs recognized in both masks. Missing ink is checked separately."""
    before = components(source, False)
    target = assign(before, teacher)
    trial = assign(before, candidate)
    keep = (target > 0) & (trial > 0)
    a, b = target[keep], trial[keep]
    same = pairs(a.astype(np.int64) * (int(b.max(initial=0)) + 1) + b)
    return {
        "joined": int(np.count_nonzero(trial) - len(np.unique(trial[trial > 0]))),
        "false_join": pairs(b) - same,
        "false_split": pairs(a) - same,
        "contact_missed": int(np.count_nonzero((target > 0) & (trial == 0))),
    }
