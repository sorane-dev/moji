"""The varied horizontal strokes of 呈 and 壬 inside 戈."""

from .alternates import line, remap
from .fragments import fit
from .singles import ink


def sloping_head(s, x, b, r, t):
    # Truncate 大 just after the two legs diverge. The right leg ends in a dot.
    p = s.glyph("大", 14054)[0]
    stem = p[:9] + [line(517, 514)] + p[13:]
    a = fit([stem], x, b, r, t)[0]
    y = a[5][1][0][1]
    a = [remap(a, lambda u, v: (u, v + 8 if y < v < y + (t - b) // 4 else v))]
    right = s.stroke("㇔", x + round((r - x) * 0.45), b + 3, r - 16, y - 6)
    return [*ink(a, 14, 3), *ink(right, 10, 11)]


def narrow(s, x, b, r, t, sweep=True, level=False):
    """A swept top or a straight top, independently of the final rising stroke."""
    if not level:
        ch, cid, k = ("郢", 40768, 2) if sweep else ("戜", 18550, 3)
    else:
        ch, cid, k = ("朢", 20704, 4) if sweep else ("望", 20689, 0)
    return ink(s.part(ch, cid, x, b, r, t, keep=(k,)), 3, 3)


def opening(s, x, b, r, t):
    return ink(s.part("口", 11898, x, b, r, t), 3 if r - x < 300 else 1, 6)


def lance(s, x, b, r, t):
    a, p = s.part("㦶", 4028, keep=(0, 2))
    p = remap(p, lambda u, v: (u, v - 66 if 648 <= v <= 745 else v))

    def pos(u, v):
        return (
            x + round((u - 50) * (r - x) / 906),
            b + round((v + 91) * (t - b) / 932),
        )

    return [
        *ink(remap(a, lambda u, v: (pos(u, v)[0] + 32, pos(u, v)[1])), 8, 1),
        *ink(remap(p, pos), 9, 0),
    ]
