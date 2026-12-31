"""Screen GJ ink and counters directly on the saved quadratic outlines."""

from __future__ import annotations

from collections import namedtuple

import pathops
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_quality import Change

# Same nominal minimum areas and overlap ratios as compare_components at 256 px.
EM = 1000
Regions = namedtuple("Regions", "ink counters")


def regions(path):
    """Return solid regions separately, including islands inside counters."""
    path.simplify(clockwise=True, keep_starting_points=False)
    rings = [r for r in path.contours if r.area]
    children = [[] for _ in rings]
    for i, r in enumerate(rings):
        containers = [
            j
            for j, outer in enumerate(rings)
            if outer.area > r.area
            and outer.clockwise != r.clockwise
            and outer.contains(r.points[0])
        ]
        if containers:
            parent = min(containers, key=lambda j: rings[j].area)
            children[parent].append(i)

    result = Regions([], [])
    for r, direct in zip(rings, children, strict=True):
        # Only subtract immediate children. A second counter within an island
        # must not be considered part of the enclosing counter.
        part = pathops.Path()
        part.addPath(r)
        for child in direct:
            part.addPath(rings[child])
        if direct:
            part.simplify(clockwise=True, keep_starting_points=False)
        (result.ink if r.clockwise else result.counters).append(part)
    return result


class Face:
    def __init__(self, font):
        self.glyphs = font.getGlyphSet()
        self.cmap = font.getBestCmap()
        self.scale = EM / font["head"].unitsPerEm

    def regions(self, cp):
        path = pathops.Path()
        self.glyphs[self.cmap[cp]].draw(path.getPen())
        return regions(path.transform(self.scale, 0, 0, -self.scale, 0, 880))


def overlap(a, b):
    x, y, right, top = a.bounds
    u, v, end, high = b.bounds
    if right <= u or end <= x or top <= v or high <= y:
        return 0
    return pathops.op(a, b, pathops.PathOp.INTERSECTION).area


def compare(source, target, *, counters):
    threshold = (25 if counters else 20) * (EM / 256) ** 2
    minimum = 0.18 if counters else 0.19
    used = set()
    lost = merged = 0
    for part in source:
        if part.area < threshold:
            continue
        scores = [overlap(part, dest) for dest in target]
        if max(scores, default=0) < minimum * part.area:
            lost += 1
            continue
        best = scores.index(max(scores))
        if best in used:
            merged += 1
        used.add(best)
    return Change(lost, merged)


def losses(source, target):
    ink = compare(source.ink, target.ink, counters=False)
    white = compare(source.counters, target.counters, counters=True)
    return ink.lost, white.lost, white.merged


def screen(admin, before, after, entries):
    """Map labels with possible losses to their counts in each saved GJ face."""
    previous, current = {}, {}
    with (
        TTFont(admin, lazy=True) as source,
        TTFont(before, fontNumber=1, lazy=True) as old,
        TTFont(after, fontNumber=1, lazy=True) as new,
    ):
        ref, a, b = map(Face, (source, old, new))
        for label, cp in entries:
            original = ref.regions(cp)
            for face, report in ((a, previous), (b, current)):
                ink, opened, merged = losses(original, face.regions(cp))
                if ink or opened or merged:
                    report[label] = {
                        "ink_lost": ink,
                        "counter_lost": opened,
                        "counter_merged": merged,
                    }
    return previous, current
