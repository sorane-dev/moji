"""Extend two well-supported tangent lines to recover an oblique or bevelled corner."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

if __package__:
    from .gothic_boxes import bounds
    from .gothic_crisp import compatible, safe_outline, transform
    from .gothic_parts import rings
    from .gothic_strokes import Part, Plan
else:
    from gothic_boxes import bounds
    from gothic_crisp import compatible, safe_outline, transform
    from gothic_parts import rings
    from gothic_strokes import Part, Plan


def cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


@dataclass(frozen=True)
class Spec:
    length: float
    reach: float
    bend: float
    angle: float
    convex: int = 0


SPECS = (
    Spec(7.0, 5.0, 2.5, 0.28),
    Spec(5.5, 6.5, 3.2, 0.36),
    Spec(4.5, 8.0, 3.5, 0.46),
    Spec(5.0, 7.0, 3.3, 0.45, -1),
    Spec(5.0, 7.0, 3.3, 0.45, 1),
)


def corners(old):
    """Find arcs with short monotone bends between longer tangents.

    The new point is the intersection of the incoming and outgoing tangents.
    Translate both lines by their old endpoint deltas and intersect again to
    get the weight motion. A turn may cross the start of the contour.
    """
    p = old.points
    n = len(p)
    ids = np.flatnonzero(old.flags & 1)
    m = len(ids)
    width = min(6, m - 3)
    if width < 1:
        return []
    a = np.repeat(ids, width)
    b = ids[(np.arange(m)[:, None] + np.arange(1, width + 1)) % m].ravel()
    u = p[a] - p[a - 1]
    v = p[(b + 1) % n] - p[b]
    incoming = np.linalg.norm(u, axis=1)
    outgoing = np.linalg.norm(v, axis=1)
    u /= np.maximum(incoming[:, None], 1e-5)
    v /= np.maximum(outgoing[:, None], 1e-5)
    ab = p[b] - p[a]
    sin = cross(u, v)
    div = np.where(abs(sin) > 0.01, sin, 1.0)
    h = cross(ab, v) / div
    k = cross(u, ab) / div
    reach = np.maximum(h, k)
    good = (
        (incoming >= 4.0)
        & (outgoing >= 4.0)
        & (np.abs(sin) > 0.86)
        & (np.minimum(h, k) >= -0.35)
        & (reach <= 8.1)
        & (h + k > 1.0)
    )
    out = []
    for i in np.flatnonzero(good):
        ids0 = np.arange(a[i], b[i] + (n if b[i] < a[i] else 0) + 1) % n
        arc = p[ids0]
        at = p[a[i]] + h[i] * u[i]
        left = (at - arc) @ u[i]
        right = (arc - at) @ v[i]
        if min(left.min(), right.min()) < -0.4 - reach[i] * abs(u[i] @ v[i]):
            continue
        dev = np.max(np.minimum(abs(cross(arc - at, u[i])), abs(cross(arc - at, v[i]))))
        angle = abs(u[i] @ v[i])
        if dev > 3.55 or max(left.max() - h[i], right.max() - k[i]) > 1.2:
            continue
        if np.min(np.diff(arc, axis=0) @ (u[i] + v[i])) < -1.2:
            continue
        da = old.shifts[:, a[i]]
        db = old.shifts[:, b[i]]
        move = da + (cross(db - da, v[i]) / sin[i])[:, None] * u[i]
        score = min(22, incoming[i], outgoing[i]) - 0.50 * reach[i] - dev - 3.5 * angle
        out.append(
            (
                score,
                ids0,
                at,
                move,
                (min(incoming[i], outgoing[i]), reach[i], dev, angle, np.sign(sin[i])),
            )
        )
    return sorted(out, key=lambda v: -v[0])


def reshape(old, options, c):
    n = len(old.points)
    lock = np.zeros(n, bool)
    keep = ~lock
    p = old.points.copy()
    m = old.shifts.copy()
    for _, ids, pos, move, (length, reach, bend, angle, turn) in options:
        if (
            angle > c.angle
            or length < c.length
            or reach > c.reach
            or bend > c.bend
            or c.convex
            and c.convex != turn
        ):
            continue
        if lock[ids].any():
            continue
        p[ids[-1]] = pos
        m[:, ids[-1]] = move
        keep[ids[:-1]] = False
        lock[ids] = True
    if keep.all() or keep.sum() < 3 or (old.flags[keep] & 1).sum() < 3:
        return
    return Part(p[keep], old.flags[keep], m[:, keep])


def protected(points, boxes):
    """Keep distorted white counters intact even when too irregular to square."""
    if not boxes or cv2.contourArea(points.astype(np.float32), True) <= 0:
        return False
    lo, hi = points.min(0), points.max(0)
    area = np.prod(hi - lo)
    for a, b in boxes:
        overlap = np.maximum(0, np.minimum(hi, b) - np.maximum(lo, a)).prod()
        if overlap >= area * 0.45 and overlap >= np.prod(b - a) * 0.20:
            return True
    return False


class Turns(Plan):
    def __init__(self, x):
        self.glyph = g = x.e.glyph
        self.original = [
            Part(
                np.asarray(g.coordinates[sl], float) / 8,
                np.asarray(g.flags[sl]),
                x.shifts[:, sl],
            )
            for sl in rings(g)
        ]
        boxes = bounds(x.ref)
        self.available = {
            k: opts
            for k, r in enumerate(self.original)
            if not protected(r.points, boxes) and (opts := corners(r))
        }

    def proposals(self, x):
        seen = set()
        for i, c in enumerate(SPECS):
            self.changed = {
                k: v
                for k, opts in self.available.items()
                if (v := reshape(self.original[k], opts, c))
            }
            token = tuple((k, v.points.tobytes()) for k, v in self.changed.items())
            if not token or token in seen:
                continue
            seen.add(token)
            use = compatible(self, set(self.changed))
            if not use:
                continue
            e = transform(x.e, self, use)
            if e and safe_outline(x.e.glyph, e.glyph):
                yield i, e


def rank(before, after, expected):
    d = after - before
    if d[3] > 0.006 or min(d[1:3]) < -0.11 or d[2] < 0.10:
        return
    diff = abs(after - expected) - abs(before - expected)
    if diff[0] > 0.025 or diff[1] > 0.8 or diff[2] > 0.9 or d[6] > 0.005:
        return
    v = (
        d[1] * 0.5
        + d[2] * 0.8
        - d[3] * 23
        - max(0, diff[0]) * 7
        - diff[2] * 0.46
        - diff[1] * 0.35
    )
    if v > 0.12:
        return float(v)
