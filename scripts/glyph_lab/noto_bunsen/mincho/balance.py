"""Optical weight of fitted components in Regular 400, in a 4096-unit em."""

from copy import deepcopy
from hashlib import sha256
from math import hypot

from bunsen_gothic.proof_metrics import verify_geometry
from noto_parts import check

from ..static import EM, ORIGIN


def fingerprint(g):
    """Bind contour indices to the exact normalized plan, independent of placement."""
    x, y = g.coordinates[0]
    points = tuple(
        (int(a - x), int(b - y), int(f) & 1)
        for (a, b), f in zip(g.coordinates, g.flags, strict=True)
    )
    return sha256(
        repr((points, tuple(g.endPtsOfContours))).encode("ascii")
    ).hexdigest()[:20]


def segments(g):
    start = 0
    for end in g.endPtsOfContours:
        yield start, end + 1
        start = end + 1


def offset(a, b):
    # In a normalized TrueType contour the ink lies to our right.
    x, y = b[0] - a[0], b[1] - a[1]
    length = hypot(x, y)
    return (-y / length, x / length) if length else None


def spread(g, changes):
    """Move a specified contour along its normals with a bounded miter."""
    out = deepcopy(g)
    for k, (left, right) in enumerate(segments(g)):
        if k not in changes:
            continue
        dx, dy = changes[k]
        points = g.coordinates[left:right]
        normals = [offset(points[i - 1], p) for i, p in enumerate(points)]
        for i, (x, y) in enumerate(points):
            ax, ay = next(v for v in (normals[i - j] for j in range(len(points))) if v)
            bx, by = next(
                v
                for v in (
                    normals[(i + 1 + j) % len(points)] for j in range(len(points))
                )
                if v
            )
            factor = 1 / max(0.70, 1 + ax * bx + ay * by)
            out.coordinates[left + i] = (
                x + round(dx * (ax + bx) * factor),
                y + round(dy * (ay + by) * factor),
            )
    out.recalcBounds(None)
    return out


def recipe(text):
    result = {}
    for item in text.split():
        ring, dx, dy = map(int, item.split(","))
        check(
            ring >= 0
            and ring not in result
            and 0 <= dx <= 55
            and 0 <= dy <= 40
            and (dx or dy),
            "Invalid weight adjustment",
        )
        result[ring] = (dx, dy)
    check(result, "No selected contours")
    return result


def apply(plan, rows):
    """Only correct the documented strokes of reconstructed forms.

    Work after tangent repair so that ring numbers and winding are stable.
    These optical offsets must not be replayed at another weight.
    """
    seen = set()
    for row in rows:
        key = tuple(int(cp, 16) for cp in row["key"].split("+"))
        name = plan.keys[key]
        g = plan.glyphs[name]
        kind, source = plan.origins[name]
        check(
            name not in seen and (kind == "detail" or kind.startswith("parts-")),
            f"Not a unique reconstructed form {key}",
        )
        check(
            g.numberOfContours > 0 and fingerprint(g) == row["outline"],
            f"Changed source geometry {key}",
        )
        changes = recipe(row["contours"])
        check(max(changes) < g.numberOfContours, f"Missing contour {key}")
        h = spread(g, changes)
        verify_geometry(h)
        check(
            h.coordinates != g.coordinates
            and plan.horizontal[name][0] == EM
            and plan.vertical[name][0] == EM,
            f"Invalid optical correction {key}",
        )
        plan.glyphs[name] = h
        plan.horizontal[name] = (EM, h.xMin)
        plan.vertical[name] = (EM, ORIGIN - h.yMax)
        plan.origins[name] = (kind, source + " / 部品の線幅を調整")
        seen.add(name)
    return len(seen)
