"""夫 across two closed forms. Keep the fork below the lower bar."""

from .alternates import END, line, remap, start
from .fragments import fit
from .singles import ink


def divide(s, x, r, b, t, bar_y):
    p = s.glyph("夫", 14061)[0]
    tail = [start(452, 370)] + p[3:11] + [line(530, 439)] + p[22:25] + [END]
    tform = remap(
        tail,
        lambda a, y: (
            a,
            round(bar_y + (y - 370) * (bar_y - b) / 449)
            if y < 370
            else y + round((bar_y - 370) * max(0, (833 - y) / 463)),
        ),
    )
    return [
        s.cross(x + 12, r, bar_y, 0.63 if r - x > 800 else 0.48),
        fit([tform], x, b, r, t),
    ]


def hundreds(s, *, narrow=False):
    """Two copies of the isolated 百 on the left of 奭, with the stem of 夫.

    The right 百 of the original 奭 touches a descending stroke. Neither
    stroke may start above the second horizontal in this arrangement.
    """
    x, r = (338, 966) if narrow else (42, 958)
    middle = (x + r) // 2
    gap = 48 if narrow else 78
    bottom, top = 221, 696
    lower, stem = divide(s, x, r, -77, 840, bottom)
    if narrow:
        stem = ink(stem, 3, 0)
    upper = s.cross(x + 19, r - 12, top, 0.58 if narrow else 0.78)
    boxes = ((x + 14, middle - gap), (middle + gap, r - 4))
    return [
        lower,
        stem,
        upper,
        *(
            s.part("奭", 14170, a, bottom + 78, b, top - 43, keep=(1, 2, 3))
            for a, b in boxes
        ),
    ]
