"""Reassemble disjoint variable contours and preserve interpolation on retained knots."""

from __future__ import annotations

import cv2
import numpy as np
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from scipy.ndimage import maximum_filter1d, minimum_filter1d

if __package__:
    from .gothic_parts import compose, rings
    from .gothic_repair import Entry, expanded
else:
    from gothic_parts import compose, rings
    from gothic_repair import Entry, expanded


def entry(font, gid):
    name = font.getGlyphName(gid)
    g = font["glyf"][name]
    vs = font["gvar"].variations[name]
    if (
        g.numberOfContours < 1
        or len(vs) != 2
        or {v.axes["wght"][1] for v in vs} != {-1, 1}
        or any(len(v.coordinates) != len(g.coordinates) + 4 for v in vs)
    ):
        raise ValueError(f"Unsupported masters for GID {gid}")
    return Entry(g, vs, font["hmtx"][name])


def selection(template, indices):
    paths = [sl for i, sl in enumerate(rings(template.glyph)) if i in indices]
    if (
        len(paths) != len(indices)
        or not paths
        or len(paths) == template.glyph.numberOfContours
    ):
        raise ValueError("Expected a strict subset of donor contours")
    glyph = compose((template.glyph, sl) for sl in paths)
    moves = []
    for v in template.moves:
        deltas = [d for sl in paths for d in v.coordinates[sl]]
        moves.append(TupleVariation(v.axes, deltas + [(0, 0)] * 4))
    return Entry(glyph, moves, (template.metrics[0], glyph.xMin))


def combine(component, body):
    paths = ((g, sl) for g in [component.glyph, body.glyph] for sl in rings(g))
    glyph = compose(paths)
    moves = []
    if (
        len(body.moves) != len(component.moves)
        or body.metrics[0] != component.metrics[0]
    ):
        raise ValueError("Mismatched component masters or advances")
    for v in body.moves:
        (peer,) = (t for t in component.moves if t.axes == v.axes)
        moves.append(
            TupleVariation(v.axes, list(peer.coordinates[:-4]) + list(v.coordinates))
        )
    return Entry(glyph, moves, (body.metrics[0], glyph.xMin))


def retain(original, kept):
    """Removing an IUP anchor affects surviving points on that contour.

    Copy whole rings verbatim. Materialize only the deltas whose interpolation
    changes, with a half-unit bound after integer encoding.
    """
    g = original.glyph
    if not kept or any(len(ids) < 3 for ids in kept):
        raise ValueError("Missing or short retained contour")
    ids = np.concatenate(kept)
    if ids.min() < 0 or ids.max() >= len(g.flags) or np.any(np.diff(ids) <= 0):
        raise ValueError("Unordered retained coordinates")
    h = Glyph()
    h.numberOfContours = len(kept)
    h.coordinates = GlyphCoordinates([g.coordinates[i] for i in ids])
    h.flags = bytearray(g.flags[i] for i in ids)
    h.endPtsOfContours = (np.cumsum([len(r) for r in kept]) - 1).tolist()
    h.program = Program()
    h.recalcBounds(None)
    moves = []
    for tv in original.moves:
        want = expanded(g, tv)[ids]
        coords = [tv.coordinates[i] for i in ids] + list(tv.coordinates[-4:])
        v = TupleVariation(tv.axes, coords)
        # A newly explicit point can itself change adjoining interpolations.
        for _ in range(len(ids) + 1):
            error = np.max(abs(expanded(h, v) - want), axis=1)
            affected = np.flatnonzero(error > 0.500001)
            if not len(affected):
                break
            for i in affected:
                v.coordinates[i] = tuple(map(int, np.rint(want[i])))
        else:
            raise ValueError("Could not preserve original IUP deltas")
        moves.append(v)
    return Entry(h, moves, (original.metrics[0], h.xMin))


def remove_arc(drop, on, dist, pts):
    """Close one short connection at existing on-curve points, or reject."""
    joined = (
        minimum_filter1d(
            maximum_filter1d(drop.astype(np.uint8), 9, mode="wrap"), 9, mode="wrap"
        )
        > 0
    )
    drop = drop | (joined & (dist > 2.1))
    if not (on & ~drop).any():
        return None
    for _ in range(5):
        drop |= (np.roll(drop, 1) | np.roll(drop, -1)) & ~on
    starts = np.flatnonzero((~drop) & np.roll(drop, -1))
    ends = np.flatnonzero((~drop) & np.roll(drop, 1))
    if len(starts) != 1 or len(ends) != 1:
        return None
    start, end = starts[0], ends[0]
    if not (on[start] and on[end]):
        return None
    length = float(np.linalg.norm(pts[start] - pts[end]) / 8)
    if not 3 <= length <= 30:
        return None
    return ~drop, length


def trim(original, target, region, margin):
    """Remove the old generated component near the registered source region."""
    g = original.glyph
    points = np.asarray(g.coordinates, float)
    x = (points[:, 0] / 8).astype(int).clip(0, 255)
    y = (226 - points[:, 1] / 8).astype(int).clip(0, 255)

    def sample(image):
        d = cv2.distanceTransform((image < 128).astype(np.uint8), cv2.DIST_L2, 5)
        return d[y, x]

    core, close = sample(target), sample(region)
    far = (core > margin) & (close < 24)
    kept = []
    seam = 0.0
    for sl in rings(g):
        group = np.arange(sl.start, sl.stop)
        drop = far[sl]
        if drop.mean() > 0.48 and (np.median(close[sl]) < 14 or core[sl].min() > 2.1):
            continue
        if drop.any():
            if seam:
                return None
            on = (np.asarray(g.flags[sl]) & 1) > 0
            result = remove_arc(drop, on, core[sl], points[sl])
            if result is None:
                return None
            retainable, seam = result
            group = group[retainable]
        if len(group) < 3:
            return None
        kept.append(group)
    if not kept or sum(map(len, kept)) == len(g.flags):
        return None
    return retain(original, kept), seam
