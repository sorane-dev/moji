"""Position native Noto Serif CJK contours for the supplementary repertoire.

All boxes refer to the CFF design grid with the y axis pointing upwards.
Keep complete rings, including counters, in the same transformation.
"""

from .alternates import END, form, line, remap, start


def _scale(paths, axis, lower, upper, keep):
    values = [pt[axis] for path in paths for _, pts in path for pt in pts]
    lo, hi = min(values), max(values)
    ratio = (upper - lower) / (hi - lo)
    if not keep or ratio >= 0.975:
        return lambda x: round(lower + (x - lo) * ratio)

    # Straight sides that face each other delimit the stem. Allocate more
    # space there than in the white intervals, especially for horizontals.
    near, far = (18, 39) if axis else (34, 81)
    sides = []
    for path in paths:
        last = path[0][1][0]
        for _, pts in path[1:]:
            point = pts[-1] if pts else path[0][1][0]
            a, b = last[1 - axis], point[1 - axis]
            if len(pts) < 2 and abs(point[axis] - last[axis]) < 3 and abs(a - b) >= 42:
                sides.append((last[axis], min(a, b), max(a, b), a < b))
            last = point
    spans = []
    for u, a, b, pos in sorted(sides):
        if pos == bool(axis):
            for v, c, d, rev in sorted(sides):
                if pos != rev and near <= v - u <= far and min(b, d) - max(a, c) >= 28:
                    if spans and u <= spans[-1][1]:
                        spans[-1] = (spans[-1][0], max(v, spans[-1][1]))
                    else:
                        spans.append((u, v))
                    break
    length = sum(v - u for u, v in spans)
    # Bound the amount of compression of small internal counters.
    weight = min(0.9 if axis else 0.86, ratio * 1.92)
    weight = max(
        ratio, min(weight, ratio * (1 + 0.55 * (hi - lo - length) / max(length, 1)))
    )
    space = (
        ratio
        if length == hi - lo
        else (upper - lower - weight * length) / (hi - lo - length)
    )

    def map_value(x):
        ink = sum(max(0, min(x, v) - u) for u, v in spans)
        return round(lower + space * (x - lo - ink) + weight * ink)

    return map_value


def fit(paths, left, bottom, right, top, *, keep=True):
    """Fit a set of contours, optionally keeping straight strokes near full weight."""
    xmap = _scale(paths, 0, left, right, keep)
    ymap = _scale(paths, 1, bottom, top, keep)
    return [remap(path, lambda x, y: (xmap(x), ymap(y))) for path in paths]


def solid(left, bottom, right, top):
    """Straight connecting segment. Opposite winding to a counter."""
    return [
        start(left, bottom),
        line(right, bottom),
        line(right, top),
        line(left, top),
        END,
    ]


class Strokes:
    """Extend straight portions without stretching serifs or vertical feet."""

    def __init__(self, original):
        (self.bar,) = original("一", 9511)
        _, self.frame = original("口", 11898)

    def cross(self, left, right, bottom, size=0.78):
        """Horizontal from 一. Preserve the short diagonal at its left."""

        def point(x, y):
            if x < 100:
                return left + x - 48, bottom + round((y - 398) * 0.9)
            return right + round(size * (x - 959)), bottom + round(
                (y - 398) * (0.9 if y <= 431 else size)
            )

        return remap(self.bar, point)

    def post(self, x, bottom, top, width=62, sloped=False):
        """Upright from 口, with a sloped or a flat top."""
        foot = remap(
            self.frame[12:15],
            lambda a, b: (x + round((a - 158) * width / 67), bottom + b + 40),
        )
        return [start(x, top + (31 if sloped else 0)), *foot, line(x + width, top), END]

    def bend(self, left, x, bottom, top, width=62):
        """Top-right corner from 口, with lower terminal."""

        def point(a, b):
            return x + round(
                (a - 778) * width / 68
            ), bottom + 27 + b if b < 93 else top + b - 687

        return [
            start(left, top),
            line(left + 9, top - 29),
            line(x, top - 29),
            *remap(self.frame[3:10], point),
            END,
        ]

    @staticmethod
    def form(ch, v, caption, paths):
        return form(ch, v, 9511, "一・口 cid11898 の横画と折れ、" + caption, paths)
