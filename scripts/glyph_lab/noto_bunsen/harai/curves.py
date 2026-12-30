"""Local terminal replacement. Complex numbers are x + y*j in a 1000/em proof."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import LineString

from bunsen_gothic.proof_metrics import verify_geometry
from bunsen_gothic.static_proof import outline
from noto_parts import check

from ..static import SCALE
from .measure import DEPTHS, End

# (start, optional quadratic control, end), in TrueType drawing order.
Edge = tuple[complex, complex | None, complex]


def points(g, ring):
    start = g.endPtsOfContours[ring - 1] + 1 if ring else 0
    end = g.endPtsOfContours[ring] + 1
    return [
        (complex(x / SCALE, 880 - y / SCALE), bool(on & 1))
        for (x, y), on in zip(g.coordinates[start:end], g.flags[start:end], strict=True)
    ]


def encode(knots):
    def token(z, on):
        return (
            "" if on else "~"
        ) + f"{round(z.real * SCALE)},{round((880 - z.imag) * SCALE)}"

    return " ".join(token(z, on) for z, on in knots)


def segments(knots):
    expanded = []
    for i, (p, on) in enumerate(knots):
        prev, joined = knots[i - 1]
        if not on and not joined:
            expanded.append(((prev + p) / 2, True))
        expanded.append((p, on))
    if not expanded[0][1]:
        expanded = expanded[1:] + expanded[:1]
    n = len(expanded)
    edges = []
    for i, (p, on) in enumerate(expanded):
        if on:
            q, line = expanded[(i + 1) % n]
            edges.append((p, None, q) if line else (p, q, expanded[(i + 2) % n][0]))
    return edges


def encode_edges(chain):
    knots = []
    for i, (p, q, _) in enumerate(chain):
        _, before, end = chain[i - 1]
        check(abs(end - p) < 1e-7, "Open terminal join")
        # Keep implicit half units intact elsewhere on this contour.
        if q is None or before is None or abs(p - (q + before) / 2) > 1e-7:
            knots.append((p, True))
        if q is not None:
            knots.append((q, False))
    return encode(knots)


def split(edge: Edge, t):
    a, q, b = edge
    if q is None:
        p = a + (b - a) * t
        return (a, None, p), (p, None, b)
    m, n = a + (q - a) * t, q + (b - q) * t
    p = m + (n - m) * t
    return (a, m, p), (p, n, b)


@dataclass
class Join:
    index: int
    point: complex
    slope: float
    rest: Edge | None


def join(chain, index, step, end, depth):
    """Walk one flank from the tip and split at a measured transverse slice."""

    def along(z):
        return ((z - end.tip) / end.inward).real

    for offset in range(len(chain)):
        j = index + step * offset
        edge = chain[j % len(chain)]
        near, far = (edge[0], edge[2]) if step > 0 else (edge[2], edge[0])
        lo, hi = along(near), along(far)
        if lo > depth + 1 or lo < -6 or (hi < lo - 0.5 and lo > 5):
            return None
        if hi < depth:
            continue
        # A crossing was located on the polygonal proxy. Solve again
        # on the real contour, preserving the untouched part of this arc.
        a, q, b = edge
        if q is None:
            if along(b) == along(a):
                return None
            t = (depth - along(a)) / (along(b) - along(a))
        else:
            low, high = 0.0, 1.0
            for _ in range(24):
                t = (low + high) / 2
                p = a * (1 - t) ** 2 + 2 * q * t * (1 - t) + b * t * t
                if (along(p) - depth) * step < 0:
                    low = t
                else:
                    high = t
        if not 0 <= t <= 1:
            return None
        rest = split(edge, t)[int(step > 0)]
        point = rest[0] if step > 0 else rest[2]
        inward = (rest[1] if rest[1] is not None else far) - point
        if abs(inward) < 1.8 or abs(far - point) < 3:
            # Do not leave a microscopic control at the seam.
            inward = far - (q if q is not None else near)
            point, rest = far, None
        tangent = inward / end.inward
        if tangent.real <= 0.0001:
            return None
        slope = tangent.imag / tangent.real
        return Join(j, point, slope, rest) if abs(slope) < 0.72 else None
    return None


def smooth(p, start_slope, q, end_slope, axis):
    # Two quadratics share a tangent at their implicit midpoint.
    run = axis * (((q - p) / axis).real / 4)
    a = p + run * complex(1, start_slope)
    b = q - run * complex(1, end_slope)
    mid = (a + b) / 2
    return [(p, a, mid), (mid, b, q)]


def flatten(chain):
    result = [chain[0][0]]
    for p, q, b in chain:
        if q is not None:
            n = math.ceil(math.sqrt(abs(p + b - 2 * q) * 0.65))
            for k in range(1, n):
                t = k / n
                result.append(p * (1 - t) ** 2 + 2 * q * t * (1 - t) + b * t * t)
        result.append(b)
    return result


def clearance(arm, rest, others, end):
    """Reject approaches to a neighbouring edge, even without an intersection."""

    def along(z):
        return ((z - end.tip) / end.inward).real

    def line(zs):
        return LineString([(z.real, z.imag) for z in zs])

    gap = max(11, end.unit * 0.24)
    limit = min(along(arm[0][0]), along(arm[-1][-1])) - max(gap + 2, end.unit * 0.33)
    zone = [z for z in flatten(arm) if along(z) <= limit]
    if len(zone) < 2:
        return False
    near = line(zone)
    x1, y1, x2, y2 = near.bounds
    margin = gap + 1
    for group in (rest, *others):
        for edge in group:
            a, c, b = edge
            if c is None:
                c = b
            if (
                max(a.real, c.real, b.real) < x1 - margin
                or min(a.real, c.real, b.real) > x2 + margin
                or max(a.imag, c.imag, b.imag) < y1 - margin
                or min(a.imag, c.imag, b.imag) > y2 + margin
            ):
                continue
            if near.distance(line(flatten([edge]))) < gap + 0.65:
                return False
    return True


def reshape(chain, end: End, others):
    axis, unit = end.inward, end.unit
    center = min(range(len(chain)), key=lambda i: abs(chain[i][0] - end.tip))
    if abs(chain[center][0] - end.tip) > 0.45 * unit:
        return None
    for j in range(end.depth(), 8, -1):
        depth = float(DEPTHS[j]) * unit
        lower = join(chain, center - 1, -1, end, depth)
        upper = join(chain, center, 1, end, depth)
        if lower and upper:
            break
    else:
        return None
    p, q = lower.point, upper.point
    body = ((p - q) / axis).imag / unit
    if not 0.57 < body < 1.34 or upper.index - lower.index + 1 >= len(chain):
        return None
    c = end.centers
    drift = (sum(c[1:4]) - sum(c[6:9])) / (3 * 0.72)
    if abs(drift) > 0.18:
        return None
    middle = sum(c[1:6]) / 5 + drift * 0.37
    across = -1j * axis
    # A shallow sweep has a sloping cut. A steep slash ends almost
    # normal to its axis. Limit the width by the local stem at the join.
    width = (
        min(0.98, body + 0.06)
        if body < 1
        else min(1.12, max(body - 0.12, body - 0.03 if body < 1.05 else 1.02))
    )
    tilt = 0 if axis.real < 0.70 else 0.51 * min(1.07, (axis.real - 0.67) * 3.9)
    rest = [
        chain[k % len(chain)] for k in range(upper.index + 1, lower.index + len(chain))
    ]
    lead = [lower.rest] if lower.rest else []
    tail = [upper.rest] if upper.rest else []

    def tip_slope(point, seam):
        z = (seam.point - point) / axis
        avg = z.imag / z.real
        ceiling = -0.02 + min(0.16, -axis.imag / axis.real * 0.55)
        return min(0.145, ceiling, max(-0.22, avg * 0.92 + (avg - seam.slope) * 0.30))

    # Retreat locally when necessary. Never union a broadened tip to
    # another stroke just to make a validity check pass.
    for gain, retreat in (
        (0.95, 0),
        (0.95, 0.16),
        (0.93, 0.30),
        (0.91, 0.43),
        (0.90, 0.55),
    ):
        weight = unit * width * gain
        pos = end.tip + axis * ((0.11 + retreat) * unit) + across * (middle * unit)
        top = pos + across * (weight / 2)
        bottom = (
            pos - across * (weight / 2 + drift * tilt * weight) + axis * (tilt * weight)
        )
        shift = complex(
            max(0, min(18, end.tip.real - 7) - top.real),
            -max(0, bottom.imag - max(983, end.tip.imag + 14)),
        )
        top += shift
        bottom += shift
        if min(((p - bottom) / axis).real, ((q - top) / axis).real) < unit * 0.47:
            break
        arm = (
            smooth(p, lower.slope, bottom, tip_slope(bottom, lower), axis)
            + [(bottom, None, top)]
            + smooth(top, tip_slope(top, upper), q, upper.slope, axis)
        )
        if clearance(arm, tail + rest + lead, others, end):
            return rest + lead + arm + tail
    return None


def recut(g, ends):
    """Keep independent proposals only if the newly rounded contours pass."""
    accepted = []
    pieces = list(range(g.numberOfContours))
    paths = [segments(points(g, i)) for i in pieces]
    result = g
    for end in ends:
        i = end.ring
        trial = reshape(paths[i], end, paths[:i] + paths[i + 1 :])
        if trial is None:
            continue
        candidate = pieces.copy()
        candidate[i] = encode_edges(trial)
        h = outline(g, candidate)
        try:
            verify_geometry(h)
        except ValueError:
            continue
        accepted.append((round(end.tip.real), round(end.tip.imag)))
        result, paths[i], pieces = h, trial, candidate
    return result, accepted
