"""Pull existing knots towards a second prediction without bending straight stems."""

from __future__ import annotations

from copy import copy

import cv2
import numpy as np
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from .gothic_crisp import safe_outline
    from .gothic_quality import soft_iou
    from .gothic_repair import Entry, expanded
else:
    from gothic_crisp import safe_outline
    from gothic_quality import soft_iou
    from gothic_repair import Entry, expanded


STRENGTHS = (("soft", 0.45), ("stems", 0.45), ("soft", 0.75))


def distance(bitmap):
    if bitmap.shape != (256, 256) or bitmap.dtype != np.uint8:
        raise ValueError("Expected a grayscale prediction at 256px")
    active = (bitmap >= 120).astype(np.uint8)
    if active.min() == active.max():
        raise ValueError("Prediction has no ink boundary")
    signed = cv2.distanceTransform(active, cv2.DIST_L2, 5) - cv2.distanceTransform(
        1 - active, cv2.DIST_L2, 5
    )
    return signed - 0.5 * np.sign(signed)


def correction(target, guide):
    """Estimate local normal displacement in a 256px em with positive y upwards.

    Subtract the *two predictions*, not the distance to the current outline.
    They usually share the same low-frequency rounding of a squared terminal.
    """
    a = distance(target)
    residual = np.clip(distance(guide) - a, -4, 4)
    diff = cv2.GaussianBlur(residual, (0, 0), 1.8)
    blur = cv2.GaussianBlur(a, (0, 0), 1.55)
    dx = cv2.Sobel(blur, -1, 1, 0, scale=0.125)
    dy = cv2.Sobel(blur, -1, 0, 1, scale=0.125)
    return np.dstack((-dx * diff, dy * diff))


def sample(field, points):
    # Positions are at pixel centres, relative to the MJ baseline at row 226.
    q = (points * [1, -1] + [-0.5, 225.5]).astype(np.float32)
    return cv2.remap(field, q, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def links(ends):
    ends = np.asarray(ends, dtype=int)
    if ends.ndim != 1 or not len(ends) or (np.diff(ends, prepend=-1) < 3).any():
        raise ValueError("Invalid closed outline")
    nxt = np.arange(1, ends[-1] + 2)
    nxt[ends] = np.r_[0, ends[:-1] + 1]
    return nxt


def groups(nxt, aligned):
    """Identify maximal collinear chains, including ones straddling a ring seam."""
    ids = np.arange(len(nxt))
    parent = np.where(aligned, nxt, ids)
    for _ in range(len(ids).bit_length()):
        other = parent[parent]
        if np.array_equal(other, parent):
            break
        parent = other
    if not np.array_equal(parent[aligned], parent[nxt[aligned]]):
        raise ValueError("Entire ring lies on a line")
    return parent


def tie(shifts, group, weights, fixed):
    mass = np.bincount(group, weights)
    means = np.bincount(group, shifts * weights)
    means[group[fixed]] = 0
    return means[group] / mass[group]


class Projection:
    """A proposal has identical knots, ring order and on/off-curve flags."""

    def __init__(self, letter, guide):
        self.guide = guide
        self.before = soft_iou(guide, letter.base[400][64:-64, 64:-64])
        g = letter.e.glyph
        xy = np.asarray(g.coordinates, float) / 8
        field = correction(letter.target, guide)
        nxt = links(g.endPtsOfContours)
        d = xy[nxt] - xy
        self.groups = [groups(nxt, dv == 0) for dv in d.T]
        on = (np.asarray(g.flags) & 1) != 0
        straight = on & on[nxt]
        local = sample(field, xy[:, None, :])[:, 0].astype(float)
        self.soft = local * 0.7 + (local[nxt] + local[nxt.argsort()]) * 0.15
        self.stems = np.zeros_like(xy)
        self.weights = np.ones_like(xy)
        t = np.linspace(0.13, 0.87, 13)[None, :, None]
        for v in (0, 1):
            width = abs(d[:, 1 - v])
            k = np.flatnonzero(straight & (d[:, v] == 0) & (width >= 5))
            if not len(k):
                continue
            values = sample(field, xy[k, None, :] + t * d[k, None, :])[:, :, v]
            # Ignore a local protrusion and damp disagreement along the stem.
            estimate = np.median(values, axis=1) * np.clip(
                (2.2 - values.std(axis=1)) * 0.85, 0, 1
            )
            self.weights[k, v] = width[k]
            self.stems[k, v] = self.soft[k, v] = estimate

    def move(self, profile, fixed):
        mode, scale = STRENGTHS[profile]
        source = self.soft if mode == "soft" else self.stems
        delta = np.column_stack(
            [
                tie(source[:, v], group, self.weights[:, v], fixed)
                for v, group in enumerate(self.groups)
            ]
        )
        return np.rint(np.clip(delta, -2.8, 2.8) * (8 * scale)).astype(int)


def translate(entry, shifts, delta):
    """Move knots and leave each old master displacement within half a font unit."""
    g = entry.glyph
    if delta.shape != (len(g.coordinates), 2) or delta.dtype.kind != "i":
        raise ValueError("Expected an integer offset for each point")
    if not delta.any():
        return None
    h = copy(g)
    h.coordinates = GlyphCoordinates((np.asarray(g.coordinates) + delta).tolist())
    h.recalcBounds(None)
    if not safe_outline(g, h):
        return None
    moves = []
    for tv, want in zip(entry.moves, shifts, strict=True):
        v = TupleVariation(tv.axes, list(tv.coordinates))
        for _ in range(len(h.coordinates) + 1):
            error = np.max(abs(expanded(h, v) - want), axis=1)
            affected = np.flatnonzero(error > 0.500001)
            if not len(affected):
                break
            for i in affected:
                v.coordinates[i] = tuple(map(int, np.rint(want[i])))
        else:
            raise ValueError("Could not preserve projected deltas")
        moves.append(v)
    return Entry(h, moves, (entry.metrics[0], h.xMin))
