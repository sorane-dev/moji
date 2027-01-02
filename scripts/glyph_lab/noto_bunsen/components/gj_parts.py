"""Extract two disjoint sets of original Noto curves for a proposed reading.

Contour numbers are zero based. Work in Noto Serif CJK Regular's 1000-em
space until the final cubic-to-quadratic conversion. A sample raster may
suggest a drawing, but it cannot add coordinates to the outline.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from noto_parts import check, rings

from .. import geometry, gj_check
from ..donors import cut
from ..mincho.quickproof.run import impression
from ..static import assembled
from . import orientation, pairing, profiles
from .pairing import box

SIDES = 6
MAX_XOR = 40


def locate(paths, masks):
    """Assign complete rings by proximity of their on-curve endpoints.

    Include the counters. An ambiguous path, eg a stem touching its
    neighbour, is unsafe. The two rendered sets are checked next.
    """
    distances = [
        cv2.distanceTransform((m < 80).astype(np.uint8), cv2.DIST_C, 3) for m in masks
    ]
    result = [[], []]
    for j, path in enumerate(paths):
        points = [args[-1] for _, args in path if args]
        check(points, "Empty CFF path")
        x, y = np.array(points).T
        a = np.clip(np.rint(3.5 + x * 0.16).astype(int), 0, 167)
        b = np.clip(np.rint(144.5 - y * 0.16).astype(int), 0, 167)
        costs = [d[b, a].sum() for d in distances]
        check(costs[0] != costs[1], "Ambiguous source ring")
        result[int(costs[0] > costs[1])].append(j)
    check(all(result), "One-sided contour selection")
    return tuple(tuple(s) for s in result)


def residual(a, b):
    x = a >= 112
    y = b >= 112
    return int((x ^ y).sum()) * 1000 // max(1, int((x | y).sum()))


def render(glyphs, size=160):
    face = geometry.tiny_face(glyphs)
    return [impression(face, i + 1, size) for i in range(len(glyphs))]


def isolate(paths, masks):
    ids = locate(paths, masks)
    pieces = [assembled([cut(paths, indices, 0, 0)]) for indices in ids]
    for glyph, indices in zip(pieces, ids, strict=True):
        check(glyph.numberOfContours == len(indices), "Changed CFF ring count")
        geometry.verify_geometry(glyph)
    proof = render(pieces)
    for expected, actual in zip(masks, proof, strict=True):
        check(residual(expected, actual) <= MAX_XOR, "Unfaithful component")
    return ids, proof


def extents(b):
    x, y, w, h = b
    return x, y, x + w, y + h


def dimension(a, b):
    """Maximum allowed difference in an individual component dimension."""
    return abs(a - b) * 100 <= 19 * min(a, b) + 300


def proportions(axis, reference, trial):
    """Keep a conspicuously narrower box narrower, e.g. the two 口 in GJ000058."""
    for x, y in zip(reference, trial, strict=True):
        if not dimension(x[2], y[2]) or not dimension(x[3], y[3]):
            return False
    lateral = 3 if axis == "⿰" else 2
    a, b = (s[lateral] for s in reference)
    c, d = (s[lateral] for s in trial)
    # A small difference may be stylistic. Preserve strong contrast and
    # reject a reversal, even when all individual dimensions are similar.
    if abs(a - b) >= 15 and (a - b) * (c - d) <= 0:
        return False
    return abs((a - b) - (c - d)) <= max(13, abs(a - b) // 2)


def tile_cost(a, b):
    hist = orientation.encode(np.stack([profiles.crop(a), profiles.crop(b)]))
    return int(((hist[0] - hist[1]) ** 2).sum())


def distance(a, b):
    coords = sum(
        abs(x - y) for x, y in zip(extents(box(a)), extents(box(b)), strict=True)
    )
    mass = abs(int((a >= 112).sum()) - int((b >= 112).sum()))
    return coords * 94 + mass * 3


@dataclass
class Piece:
    gid: int
    rings: tuple[int, ...]
    distance: int
    rank: int
    shape: tuple[int, ...]
    ink: np.ndarray

    def source(self, names):
        return names[self.gid]


class Source:
    def __init__(self, font, names, draw):
        self.names = names
        self.glyphs = font.getGlyphSet()
        self.draw = draw
        self.contours = lru_cache(4096)(self._contours)
        self.split = lru_cache(1024)(self._split)

    def _contours(self, gid):
        return rings(self.glyphs[self.names[gid][2]])

    def _split(self, key, axis):
        # A failure affects only this source slot. No ring is dropped.
        masks = key.read(self.draw, axis)
        try:
            return isolate(self.contours(key.gid), masks)
        except ValueError:
            return None

    def nominees(self, axis, side, goal, shortlist):
        seen = set()
        base = box(goal)
        topology = gj_check.counts(goal)
        # Ties among instances of the same component are expected. Do not
        # mistake small margins between them for different character names.
        limit = min(pairing.LIMIT, max(17000, shortlist[0].cost * 135 // 100))
        for match in shortlist:
            if match.cost > limit:
                break
            item = self.split(match.location, axis)
            if item is None:
                continue
            slots, images = item
            proof = images[side]
            bounds = box(proof)
            if not all(dimension(base[i], bounds[i]) for i in (2, 3)):
                continue
            if gj_check.counts(proof) != topology:
                continue
            key = (proof >= 112).tobytes()
            if key in seen:
                continue
            new = tile_cost(goal, proof)
            if new > pairing.LIMIT:
                continue
            seen.add(key)
            yield Piece(
                match.location.gid,
                slots[side],
                new,
                new + distance(goal, proof),
                bounds,
                proof,
            )
            if len(seen) >= SIDES:
                break
