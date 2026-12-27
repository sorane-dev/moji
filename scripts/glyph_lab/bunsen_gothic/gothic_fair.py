"""Align shallow turns in quadratic curves without rounding terminals or straight edges."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

if __package__:
    from . import gothic_boxes as boxes
    from . import gothic_projection as projection
    from .gothic_repair import expanded
    from .gothic_screen import PAD
else:
    import gothic_boxes as boxes
    import gothic_projection as projection
    from gothic_repair import expanded
    from gothic_screen import PAD


@dataclass(frozen=True)
class Constraints:
    """Movement limit in 256px ems, angular limit in radians."""

    deviation: float
    angle: float
    repeats: int
    only_curve: bool
    anchor: float


SPECS = (
    Constraints(0.85, 0.52, 3, True, 0.40),
    Constraints(1.50, 0.72, 4, True, 0.42),
    Constraints(2.15, 0.85, 6, False, 0.50),
    Constraints(1.35, 0.65, 6, False, 0.44),
    Constraints(0.55, 0.44, 3, True, 0.15),
    Constraints(2.35, 0.72, 7, True, 0.54),
)
MAX_TURN = 0.86


def angle(points, prev, nxt):
    """Absolute one-sided tangent jump. Off-curve control points are not joins."""
    dif = points[nxt] - points
    length = np.linalg.norm(dif, axis=1)
    v = dif / np.maximum(length[:, None], 1.0e-8)
    u = v[prev]
    a = np.abs(np.arctan2(v[:, 0] * u[:, 1] - v[:, 1] * u[:, 0], (v * u).sum(1)))
    return a, length


class Curve:
    def __init__(self, g):
        self.xy = xy = np.asarray(g.coordinates, dtype=float) / 8
        self.on = on = (np.asarray(g.flags) & 1) != 0
        self.nxt = nxt = projection.links(g.endPtsOfContours)
        self.prev = prev = nxt.argsort()
        self.turn, self.length = angle(xy, prev, nxt)
        self.valid = on & (np.minimum(self.length, self.length[prev]) >= 1.1)
        self.curves = (~on[prev]) | (~on[nxt])
        self.use = self.valid & (self.turn <= MAX_TURN)
        self.locked = (
            (xy == xy[prev]) | (xy == xy[nxt]) | (xy == xy.max(0)) | (xy == xy.min(0))
        )
        self.right = (
            self.length[prev] / np.maximum(self.length[prev] + self.length, 1.0e-5)
        )[:, None]

    def shift(self, c):
        """Project joins onto their neighbours' chords using a damped local solve.

        The distance from the on-curve point to the chord is the residual.
        Distribute it over the two neighbours by their opposite chord lengths.
        An anchor is stiffer than a handle. Each step is clamped relative to
        the input, so later passes cannot accumulate unlimited displacement.
        """
        xy, prev, nxt, on = self.xy, self.prev, self.nxt, self.on
        gentle = self.valid & (self.turn <= c.angle) & (self.turn > 0.002)
        if c.only_curve:
            gentle &= self.curves
        if not gentle.any():
            return
        cap = on & ~gentle
        free = np.where(on, c.anchor, 1.0)[:, None] * (~self.locked)
        # Protect the corner and both handles defining its tangents.
        free[cap | (~on & (cap[prev] | cap[nxt]))] = 0
        if not free.any():
            return
        h = xy.copy()
        left, right = 1.0 - self.right, self.right
        compliance = free + left**2 * free[prev] + right**2 * free[nxt]
        for _ in range(c.repeats):
            chord = h[nxt] - h[prev]
            normal = (
                chord[:, ::-1]
                * [-1, 1]
                / np.maximum(np.linalg.norm(chord, axis=1, keepdims=True), 1.0e-6)
            )
            diff = np.sum(normal * (h - h[prev]), 1, keepdims=True)
            denom = np.sum(compliance * normal**2, 1, keepdims=True)
            disp = diff * normal * gentle[:, None] / np.maximum(denom, 0.02)
            step = free * (-disp + (disp * left)[nxt] + (disp * right)[prev])
            update = h - xy + step * 0.53
            h = xy + update * np.minimum(
                1,
                c.deviation
                / np.maximum(np.linalg.norm(update, axis=1, keepdims=True), 1.0e-6),
            )
        return np.rint((h - xy) * 8).astype(int)

    def change(self, before, after):
        """Use the same set of shallow vertices at every master."""
        a, length = angle(before, self.prev, self.nxt)
        b, distance = angle(after, self.prev, self.nxt)
        if np.any(distance < np.minimum(length, 1.1) * 0.62):
            return None
        if np.max((b - a)[self.valid], initial=0) > 0.10:
            return None
        if np.max(abs(b - a)[self.on & ~self.use], initial=0) > 0.12:
            return None
        old, new = a[self.use], b[self.use]
        if old.sum() - new.sum() < 0.075 or old @ old <= new @ new:
            return None
        return [float(old.sum()), float(new.sum()), float(old @ old), float(new @ new)]


class Fair:
    """Fit the regular, then measure the actual reconstructed IUP masters."""

    def __init__(self, letter):
        self.curve = Curve(letter.e.glyph)
        self.ref = boxes.profiles.rectangles(letter.original[PAD:-PAD, PAD:-PAD])
        self.motions = letter.shifts / 8
        self.stats = {}

    def proposals(self, x):
        seen = set()
        c = self.curve
        for k, spec in enumerate(SPECS):
            delta = c.shift(spec)
            if delta is None or not delta.any() or delta.tobytes() in seen:
                continue
            seen.add(delta.tobytes())
            result = c.change(c.xy, c.xy + delta / 8)
            if result is None:
                continue
            e = projection.translate(x.e, x.shifts, delta)
            if not e:
                continue
            scores = {"400": result}
            for motion, tv in zip(self.motions, e.moves, strict=True):
                end = c.xy + (delta + expanded(e.glyph, tv)) / 8
                stat = c.change(c.xy + motion, end)
                if stat is None:
                    break
                scores["700" if tv.axes["wght"][1] > 0 else "300"] = stat
            else:
                self.stats[k] = scores
                yield k, e

    def rank(self, x, after, k):
        d = after - x.before
        if (
            d[3] > 0.002
            or min(d[1:3]) < -0.11
            or abs(d[0]) > 0.006
            or abs(d[6]) > 0.003
            or d[5] > 0.001
        ):
            return
        drift = abs(after[0] - x.expected[0]) - abs(x.before[0] - x.expected[0])
        if drift > 0.0015:
            return
        score = (
            min(v[0] - v[1] for v in self.stats[k].values())
            + d[1] * 0.35
            + d[2] * 0.25
            - d[3] * 25
            - max(0, drift) * 60
        )
        return float(score) if score > 0.14 else None

    def retained(self, x, trial):
        return boxes.preserved(self.ref, x.base, trial)
