"""Copy local curve runs between two descendants of the same fitted trace.

Both descendants keep winding, contour order and original endpoints, but
can independently insert knots. Only align reciprocal nearby endpoints in
monotone order, leaving ambiguous segments intact. This changes the geometry
of the output paths, so even an exact local splice requires a new font audit.
"""

import itertools
from dataclasses import dataclass
from functools import cached_property

import numpy as np
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from precision import SIZE

UNIT = 10 * SIZE / 256
NEAR = 0.70


def contours(path):
    pen = RecordingPen()
    parse_path(path, pen)
    out = []
    strokes = None
    for op, points in pen.value:
        if op == "moveTo" and strokes is None:
            strokes = [(op, points)]
        elif op in ("lineTo", "curveTo") and strokes is not None:
            strokes.append((op, points))
        elif op == "closePath" and strokes is not None and len(strokes) > 1:
            if strokes[-1][1][-1] != strokes[0][1][0]:
                strokes.append(("lineTo", strokes[0][1]))
            out.append(strokes)
            strokes = None
        else:
            raise ValueError("expected closed CFF paths")
    if not out or strokes is not None:
        raise ValueError("unfinished contour")
    return out


def runs(a, b):
    p = np.array([x[-1] for _, x in a])
    q = np.array([x[-1] for _, x in b])
    if np.linalg.norm(p[0] - q[0]) > 2 * UNIT:
        raise ValueError("no shared origin")
    match = [(0, 0)]
    if min(len(a), len(b)) > 2:
        # Chunk long outlines to avoid quadratic temporary storage.
        from scipy.spatial import cKDTree

        d, j = cKDTree(q[1:-1]).query(p[1:-1])
        _, i = cKDTree(p[1:-1]).query(q[1:-1])
        use = np.flatnonzero((i[j] == np.arange(len(j))) & (d <= NEAR * UNIT))
        for index in use.tolist():
            if j[index] + 1 > match[-1][1]:
                match.append((index + 1, int(j[index]) + 1))
    match.append((len(a) - 1, len(b) - 1))
    for (s, t), (u, v) in itertools.pairwise(match):
        ab = a[s + 1 : u + 1]
        bb = b[t + 1 : v + 1]
        pts = [p[s], q[t]]
        for _, ct in ab + bb:
            pts.extend(ct)
        yield ab, bb, np.array(pts)


def boxes(where, pad):
    if pad < 0:
        raise ValueError("invalid halo")
    out = []
    for s, y, x in where:
        if not 0 <= min(x, y) <= max(x, y) < s:
            raise ValueError("invalid splice site")
        u = 10 * SIZE / s
        lo = np.array([x, s - 1 - y]) * u - pad * UNIT
        hi = lo + u + 2 * pad * UNIT
        out.append((lo, hi))
    return np.asarray(out).reshape(-1, 2, 2)


@dataclass
class Pair:
    original: str
    donor: str

    @cached_property
    def matched(self):
        return [
            list(runs(a, b))
            for a, b in zip(contours(self.original), contours(self.donor), strict=True)
        ]

    @cached_property
    def bounds(self):
        return [
            (
                np.stack([x.min(0) for _, _, x in c]),
                np.stack([x.max(0) for _, _, x in c]),
            )
            for c in self.matched
        ]

    def splice(self, where, pad=0.0, *, entire=False, invert=False):
        if not where:
            return self.donor if invert else self.original
        roi = boxes(where, pad)
        pen = SVGPathPen(None)
        for curve, (lo, hi) in zip(self.matched, self.bounds, strict=True):
            hit = (
                (
                    (hi[:, None, :] >= roi[None, :, 0, :])
                    & (lo[:, None, :] <= roi[None, :, 1, :])
                ).all(2)
            ).any(1)
            if entire:
                hit[:] = hit.any()
            if invert:
                hit = ~hit
            # A shared endpoint fixed by the donor stays at its donor coordinate
            # even if the next cubic belongs to the base outline.
            ends = [
                item[int(active or hit[(j + 1) % len(hit)])][-1][1][-1]
                for j, (item, active) in enumerate(zip(curve, hit, strict=True))
            ]
            pen.moveTo(ends[-1])
            for item, use, end in zip(curve, hit, ends, strict=True):
                run = item[int(use)]
                for op, coords in run[:-1]:
                    getattr(pen, op)(*coords)
                op, coords = run[-1]
                getattr(pen, op)(*coords[:-1], end)
            pen.closePath()
        return pen.getCommands()
