"""Split one local bridge on a simple MJ ring, preserving all unrelated curves."""

from __future__ import annotations

from copy import copy

import cv2
import numpy as np
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from .gothic_crisp import compatible, safe_outline, transform
    from .gothic_parts import rings
    from .gothic_projection import distance, sample
    from .gothic_refine import PROFILES
    from .gothic_repair import Entry, expanded
    from .gothic_strokes import Plan
else:
    from gothic_crisp import compatible, safe_outline, transform
    from gothic_parts import rings
    from gothic_projection import distance, sample
    from gothic_refine import PROFILES
    from gothic_repair import Entry, expanded
    from gothic_strokes import Plan


def endpoint(ids, side, margin, step):
    """Walk inwards to the first supported point, then interpolate the new cap."""
    hit = np.flatnonzero(side[ids] >= margin)
    if not len(hit):
        return None
    offset = int(hit[0])
    i = ids[offset]
    j = (i - step) % len(side)
    if side[i] <= side[j] or side[j] > margin:
        return None
    fraction = (margin - side[j]) / (side[i] - side[j])
    return offset, i, j, fraction


def piece(points, flags, shifts, side, ids, margin):
    """Close an arc on the side of the intended gap with two on-curve ends.

    Coordinates use a 256px em. Only the short cut through the control
    polygon is approximated. The interior keeps its quadratic point order.
    """
    first = endpoint(ids, side, margin, 1)
    last = endpoint(ids[::-1], side, margin, -1)
    if not first or not last or first[0] + last[0] >= len(ids) - 2:
        return None
    kept = ids[first[0] : len(ids) - last[0]]
    xy, tags, deltas = points[kept], flags[kept], shifts[:, kept]
    for end, (_, i, j, t) in enumerate([first, last]):
        point = points[i] * t + points[j] * (1 - t)
        if np.linalg.norm(point - points[i]) < 0.95:
            tags[-1 if end else 0] = 1
            continue
        delta = shifts[:, i] * t + shifts[:, j] * (1 - t)
        index = len(xy) if end else 0
        xy = np.insert(xy, index, point, axis=0)
        tags = np.insert(tags, index, 1)
        deltas = np.insert(deltas, index, delta, axis=1)
    if not 2.5 <= np.linalg.norm(xy[-1] - xy[0]) <= 26:
        return None
    return xy, tags, deltas


def replace(original, index, parts):
    """Insert two contours in place of one. Retain sparse deltas on other rings."""
    g = original.glyph
    h = copy(g)
    slices = list(rings(g))
    if not 0 <= index < len(slices) or len(parts) != 2:
        raise ValueError("Expected one ring and two replacement pieces")
    slot = slices[index]
    coords = np.rint(np.vstack([p for p, _, _ in parts]) * 8).astype(int)
    data = list(g.coordinates)
    data[slot] = coords.tolist()
    h.coordinates = GlyphCoordinates(data)
    h.flags = bytearray(g.flags)
    h.flags[slot] = bytearray(np.concatenate([f for _, f, _ in parts]))
    lengths = [s.stop - s.start for s in slices]
    lengths[index : index + 1] = [len(p) for p, _, _ in parts]
    h.endPtsOfContours = (np.cumsum(lengths) - 1).tolist()
    h.numberOfContours = len(lengths)
    h.recalcBounds(None)
    if not safe_outline(g, h):
        return None
    moves = []
    shifts = np.concatenate([d for _, _, d in parts], axis=1)
    for v, d in zip(original.moves, shifts, strict=True):
        values = list(v.coordinates)
        values[slot] = [tuple(map(int, row)) for row in np.rint(d)]
        moves.append(TupleVariation(v.axes, values))
    return Entry(h, moves, (original.metrics[0], h.xMin))


def polish(entry, index):
    """Square local terminals. Never change a ring away from the new endpoints."""
    g = entry.glyph
    shifts = np.stack([expanded(g, v) for v in entry.moves])
    pts = np.asarray(g.coordinates, dtype=float) / 8
    fixed = np.ones(len(pts), bool)
    for sl in list(rings(g))[index : index + 2]:
        pos = pts[sl]
        near = (
            np.minimum(
                np.linalg.norm(pos - pos[0], axis=1),
                np.linalg.norm(pos - pos[-1], axis=1),
            )
            <= 24.0
        )
        if near.sum() >= 3:
            fixed[sl] = ~near
    if fixed.all():
        return None
    for profile in PROFILES[:2]:
        plan = Plan(g, shifts, profile, fixed)
        use = compatible(plan, set(plan.changed))
        if use:
            result = transform(entry, plan, use)
            if result and safe_outline(g, result.glyph):
                return result
    return None


def crossings(points, values, proximity, image):
    """Allow one short passage across a bridge, not a stroke through a counter."""
    positive = values >= 0
    hits = []
    for i in np.flatnonzero(positive != np.roll(positive, -1)):
        i = int(i)
        j = (i + 1) % len(values)
        t = values[i] / (values[i] - values[j])
        loc = points[i] * (1 - t) + points[j] * t
        x, y = np.rint(loc).astype(int)
        if 0 <= x < 256 and 0 <= y < 256 and proximity[y, x] <= 4.5:
            hits.append((i, positive[i], loc))
    if len(hits) != 2:
        return None
    (i, sign, p), (j, other, q) = hits
    if sign == other or not 2 <= np.linalg.norm(p - q) <= 23:
        return None
    middle = np.rint(np.linspace(p, q, 12)[1:-1]).astype(int)
    if (image[middle[:, 1], middle[:, 0]] >= 128).mean() < 0.8:
        return None
    return i, j, sign


def propose(entry, base, guide, labels, a, b):
    """Cut at the distance bisector of *two disjoint predicted ink regions*."""
    if a == b or min(a, b) <= 0:
        raise ValueError("Expected two distinct foreground labels")
    first, second = [distance((labels == k).astype(np.uint8) * 255) for k in (a, b)]
    diff = cv2.GaussianBlur((second - first) * 0.5, (0, 0), 1.6)
    near = (
        (base >= 128)
        & (abs(diff) < 1.15)
        & (np.minimum(first, second) > -10)
        & (guide < 128)
    )
    if not near.any():
        return
    proximity = cv2.distanceTransform((~near).astype(np.uint8), cv2.DIST_L2, 5)
    g = entry.glyph
    xy = np.asarray(g.coordinates, float) / 8
    pixels = xy * [1, -1] + [0, 226]
    flags = np.asarray(g.flags)
    shifts = np.stack([expanded(g, v) for v in entry.moves])
    field = sample(diff, xy[:, None, :])[:, 0]
    for k, sl in enumerate(rings(g)):
        value = field[sl]
        ends = crossings(pixels[sl], value, proximity, base)
        if not ends:
            continue
        i, j, sign = ends
        direction = -1 if sign else 1
        front = np.arange(i + 1, j + 1)
        back = np.arange(j + 1, i + 1 + len(value)) % len(value)
        for margin in (2.25, 1.45, 3.2):
            left = piece(
                xy[sl], flags[sl], shifts[:, sl], value * direction, front, margin
            )
            right = piece(
                xy[sl], flags[sl], shifts[:, sl], -value * direction, back, margin
            )
            if left is None or right is None:
                continue
            result = replace(entry, k, [left, right])
            if result:
                squared = polish(result, k)
                if squared:
                    yield squared, k, margin, True
                yield result, k, margin, False
