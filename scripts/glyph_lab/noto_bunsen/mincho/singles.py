"""Build a supplementary ideograph from the pinned Japanese CFF.

Coordinates are in the original 1000-unit em. Keep a per-drawing list of
sources, including individual CJK strokes from U+31C0..U+31E3. A drawn unit
may be a single contour or a list of contours (including any counters).
"""

from math import hypot

from noto_parts import check

from ..static import assembled
from .alternates import remap
from .fragments import Strokes, fit


def collect(units):
    paths = []
    for part in units:
        check(part, "Empty drawing unit")
        if part[0][0] == "moveTo":
            part = [part]
        for path in part:
            check(
                path[0][0] == "moveTo" and path[-1][0] == "closePath",
                "Open contour in supplementary ideograph",
            )
            paths.append(path)
    return paths


class Drawing:
    def __init__(self, original):
        self.original = original
        self.strokes = Strokes(original)
        self.used = {}

    def glyph(self, ch, cid, variant=None):
        self.used[cid] = ch
        return self.original(ch, cid, variant)

    def part(self, ch, cid, *box, keep=None, variant=None):
        paths = self.glyph(ch, cid, variant)
        if keep is not None:
            paths = [paths[i] for i in keep]
        return fit(paths, *box) if box else paths

    def stroke(self, ch, *box):
        index = ord(ch) - 0x31C0
        check(0 <= index < 36, "Expected one CJK stroke")
        (p,) = self.part(ch, 1836 + index, *box)
        return p

    def cross(self, *args):
        self.used[9511] = "一"
        return self.strokes.cross(*args)

    def post(self, *args):
        self.used[11898] = "口"
        return self.strokes.post(*args)

    def bend(self, *args):
        self.used[11898] = "口"
        return self.strokes.bend(*args)

    def upright(self, left, bottom, top, width=64):
        p = self.stroke("㇑")
        return remap(
            p,
            lambda x, y: (
                left + round((x - 464) * width / 68),
                top + y - 798 if y > 300 else bottom + y + 43,
            ),
        )

    def finish(self, ch, note, *units):
        check(ord(ch) > 0xFFFF and self.used and note, "Missing supplementary donor")
        label = "、".join(f"{c} cid{i:05}" for i, c in self.used.items())
        self.used.clear()
        return (ord(ch),), label + " / " + note, assembled(collect(units))


def ink(paths, dx=7, dy=4):
    """Thicken small diagonal strokes in fitted parts, in original CFF units.

    Noto's ink is on the left. Offset each vertex along the bisector of the
    outward normals. Move the cubic handles with their respective endpoints,
    and limit miters at pointed terminals. This is for simple, open strokes
    with room all around, never applied globally.
    """

    def normal(p, q):
        x, y = q[0] - p[0], q[1] - p[1]
        n = hypot(x, y)
        return (y / n, -x / n) if n else (0, 0)

    def move(p, d):
        return p[0] + d[0], p[1] + d[1]

    def expand(p):
        first = p[0][1][0]
        segments = list(p[1:-1])
        closed = segments[-1][1][-1] == first
        if not closed:
            segments.append(("lineTo", (first,)))
        pts = [first] + [t[-1] for _, t in segments]
        offsets = []
        for i, (_, a) in enumerate(segments):
            here = pts[i]
            b = segments[i - 1][1]
            l = next(
                (z for z in (*reversed(b[:-1]), pts[i - 1 if i else -2]) if z != here),
                here,
            )
            r = next((z for z in a if z != here), here)
            ax, ay = normal(l, here)
            bx, by = normal(here, r)
            f = 1 / max(0.6, 1 + ax * bx + ay * by)
            offsets.append((round(dx * (ax + bx) * f), round(dy * (ay + by) * f)))
        offsets.append(offsets[0])
        out = [("moveTo", (move(first, offsets[0]),))]
        for i, (op, t) in enumerate(p[1:-1]):
            d = offsets[i + 1]
            if len(t) == 3:
                out.append((op, (move(t[0], offsets[i]), move(t[1], d), move(t[2], d))))
            else:
                out.append((op, (move(t[0], d),)))
        return out + [p[-1]]

    return [expand(p) for p in collect((paths,))]
