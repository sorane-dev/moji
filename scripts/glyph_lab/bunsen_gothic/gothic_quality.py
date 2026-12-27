"""Measurements on the rendered em, used by both the fitter and the final OTC audit."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

import cv2
import freetype as ft
import numpy as np


def render(
    face, gid: int, size: int = 256, *, pad: int = 0, baseline: int | None = None
):
    """Render grayscale ink without hinting. Padding never changes the em or origin."""
    face.set_pixel_sizes(size, size)
    face.load_glyph(
        int(gid), ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    )
    slot = face.glyph
    bm = slot.bitmap
    side = size + 2 * pad
    result = np.zeros((side, side), np.uint8)
    if not bm.width or not bm.rows:
        return result
    if bm.pixel_mode != ft.FT_PIXEL_MODE_GRAY or bm.pitch < bm.width:
        raise ValueError("Expected a grayscale FreeType bitmap with positive pitch")
    # Copy before the next FT_Load_Glyph reuses the slot. bm.buffer builds a Python list per pixel.
    raw = ctypes.string_at(bm._FT_Bitmap.buffer, bm.rows * bm.pitch)
    data = np.frombuffer(raw, dtype=np.uint8).reshape(bm.rows, bm.pitch)[:, : bm.width]
    if baseline is None:
        baseline = round(face.size.ascender / 64)
    x0 = slot.bitmap_left + pad
    y0 = baseline - slot.bitmap_top + pad
    x, y = max(0, x0), max(0, y0)
    sx, sy = max(0, -x0), max(0, -y0)
    w, h = min(bm.width - sx, side - x), min(bm.rows - sy, side - y)
    if w > 0 and h > 0:
        result[y : y + h, x : x + w] = data[sy : sy + h, sx : sx + w]
    return result


def ink(mask):
    return cv2.sumElems(mask)[0]


def soft_iou(a, b):
    """Area of intersection divided by area of union, retaining antialiasing."""
    union = ink(cv2.max(a, b))
    return ink(cv2.min(a, b)) / union if union else 1.0


def components(mask, holes):
    black = mask >= 128
    # Dual connectivities ensure that diagonally touching strokes close a counter.
    field = np.pad(~black, 1, constant_values=True) if holes else black
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        field.astype(np.uint8), connectivity=4 if holes else 8
    )
    if holes:
        # The padded exterior is label 1. Do not score it as an enclosed white area.
        return np.maximum(labels[1:-1, 1:-1] - 1, 0), stats[2:, 4]
    return labels, stats[1:, 4]


@dataclass(frozen=True)
class Change:
    lost: int
    merged: int


def compare_components(before, after, holes):
    """Compare labelled areas without allocating a quadratic matrix on noisy masks."""
    a, area = before
    b, target = after
    keep = np.flatnonzero(area >= (25 if holes else 20))
    if not len(keep):
        return Change(0, 0)
    if not len(target):
        return Change(len(keep), 0)
    n = len(target) + 1
    if (len(area) + 1) * n <= 65536:
        shared = np.bincount((a * n + b).ravel(), minlength=(len(area) + 1) * n)
        intersections = shared.reshape(len(area) + 1, n)[1:, 1:][keep]
        best = intersections.argmax(axis=1)
        counts = intersections[np.arange(len(keep)), best]
    else:
        # Sort only pairs that share a pixel. Break ties by the smaller component label.
        both = (a != 0) & (b != 0)
        ids, weights = np.unique(
            a[both].astype(np.int64) * n + b[both], return_counts=True
        )
        prev, nxt = np.divmod(ids, n)
        order = np.lexsort((nxt, -weights, prev))
        labels, first = np.unique(prev[order], return_index=True)
        matched = order[first]
        best = np.zeros(len(area), np.int32)
        counts = np.zeros(len(area), np.int32)
        best[labels - 1] = nxt[matched] - 1
        counts[labels - 1] = weights[matched]
        best, counts = best[keep], counts[keep]
    survived = counts >= area[keep] * (0.18 if holes else 0.19)
    return Change(
        int((~survived).sum()), int(survived.sum()) - len(np.unique(best[survived]))
    )


def structure_error(original, actual):
    for holes, reason in ((True, "counter_lost"), (False, "stroke_lost")):
        before = components(original, holes)
        if not len(before[1]):
            continue
        after = components(actual, holes)
        if len(before[1]) * len(after[1]) > 16384:
            return "fragmentation"
        if compare_components(before, after, holes).lost:
            return reason
    return None


def fit_error(target, actual):
    """Validate the saved glyph against its own prediction, not a different style."""
    mass = ink(target)
    if not mass or not ink(actual):
        return "empty_fit"
    if not 0.90 <= ink(actual) / mass <= 1.065:
        return "fit_mass"
    if soft_iou(target, actual) < 0.84:
        return "fit_overlap"
    for holes, kind in ((True, "counter"), (False, "stroke")):
        a, b = components(target, holes), components(actual, holes)
        if compare_components(a, b, holes).lost:
            return "fit_" + kind + "_lost"
        if compare_components(b, a, holes).lost:
            return "fit_" + kind + "_added"
    return None


def missing_region(reference, trial, holes):
    """Pixels of a lost stroke or a lost/merged counter, in reference coordinates."""
    labels, areas = components(reference, holes)
    actual, _ = components(trial, holes)
    selected = np.zeros(len(areas) + 1, np.uint8)
    matched = {}
    for index in np.flatnonzero(areas >= (25 if holes else 20)):
        key = index + 1
        overlap = np.bincount(actual[labels == key], minlength=2)[1:]
        best = overlap.argmax()
        if overlap[best] < areas[index] * (0.18 if holes else 0.19):
            selected[key] = 255
        elif holes:
            if best in matched:
                selected[matched[best]] = 255
                selected[key] = 255
            matched[best] = key
    return selected[labels]


def distant_ink(reference, trial):
    """Largest connected region of source ink with no nearby counterpart, at 256px."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
    far = ((reference >= 128) & (cv2.dilate(trial, kernel) < 128)).astype(np.uint8)
    area = cv2.connectedComponentsWithStats(far, connectivity=8)[2][1:, 4]
    return int(area.max(initial=0))
