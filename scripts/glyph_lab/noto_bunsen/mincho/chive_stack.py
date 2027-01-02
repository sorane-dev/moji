"""The two bars above 韭 and the spaces left around 莫."""

from .alternates import END, curve, line, shift, start
from .chives import crowned, upper
from .fragments import fit
from .leaves import leaf
from .registered_forms import finish
from .singles import Drawing, ink


def frame(s):
    p = s.glyph("齏", 47224)[3]
    left = [start(194, 422)] + p[38:42] + [line(255, 402), END]
    right = (
        [start(773, 439), line(773, -73)]
        + p[9:11]
        + [line(835, 413)]
        + shift(p[12:13], 0, -30)
        + [END]
    )
    return fit([left, right], 47, -79, 933, 325)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𧅱",
        "草冠下は齊の上。韭の上で左右をつなぐ",
        *leaf(s, 680),
        upper(s, 46, 344, 950, 726),
        frame(s),
        crowned(s, 196, -51, 854, 286, frame=True),
        variation=0,
    )
    yield s.finish(
        "𩐍", "草冠を分け、日と大をつなぎ、下に韭", *leaf(s, 687), *stack(s, False)
    )
    yield s.finish(
        "𩐖",
        "禾の下に莫。草冠をつなぎ、下に韭",
        ink(s.part("香", 44613, 45, 613, 951, 839, keep=(0,)), 4, 4),
        *stack(s, True),
    )


def stack(s, small):
    if small:
        top = s.part("莫", 34113, 92, 502, 909, 603, keep=(0,))
        y, b, t = 168, 485, 197
    else:
        top = []
        y, b, t = 227, 665, 282
    p, a, c = s.part("莫", 34113, 42, y, 962, b, keep=(1, 2, 3))
    top_y = p[2][1][0][1]
    mid = (top_y + y) // 2
    p[2:8] = [
        line(367, top_y),
        curve((303, top_y - 30), (177, y + 31), (42, y + 4)),
        line(51, y - 13),
        curve((228, y + 12), (356, mid - 4), (449, top_y)),
        line(578, top_y),
        curve((658, mid - 3), (767, y + 24), (910, y)),
    ]
    p[10] = curve((818, mid + 8), (707, mid + 19), (616, top_y))
    p[15:17] = shift(p[15:17], -76, 0)
    p[31:33] = shift(p[31:33], -76, 0)
    p[9:10] = shift(p[9:10], 0, 3)
    (v,) = s.part("䪞", 8668, 57, -55, 951, t, keep=(0,))
    v[8:10] = shift(v[8:10], 61, 0)
    v[40:44] = shift(v[40:44], -32, 0)
    return [*top, p, a, c, v]
