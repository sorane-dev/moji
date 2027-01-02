"""Distinct registered forms with a narrow right-hand 瓦.

The bottom stroke may stop short of the right leg (甄, MJ017578).
In the following forms it meets either a curved or a square leg.
"""

from .alternates import END, curve, line, start
from .fragments import fit
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing


def joined(p, i, x, y):
    """Close the counter, retaining the original leg and dot."""
    outer = [
        *p[: i + 1],
        curve((x - 185, y - 69), (x - 66, y - 25), (x, y)),
        curve((x + 10, y - 40), (x + 22, y - 73), p[i + 6][1][-1]),
        *p[i + 7 :],
    ]
    counter = [
        start(*p[i + 3][1][-1]),
        p[i + 4],
        p[i + 5],
        curve((p[i + 5][1][-1][0] - 2, 333), (x - 23, 208), (x - 6, y + 26)),
        END,
    ]
    return outer, counter


def level(s, *box):
    d, p = s.part("甑", 26899, keep=(0, 2))
    outer = p[:7] + [curve((655, 3), (733, 43), (798, 67))] + p[12:]
    counter = [start(612, 43), *p[10:12], line(798, 96), END]
    return fit([d, outer, counter], *box)


def draw(original):
    s = Drawing(original)
    bend = "瓦の左下の画は右脚につなげ、右脚を斜めに曲げてはねる"
    flat = "瓦の左下の画は右脚につなげ、右脚を水平に折ってはねる"
    for ch, cid, donor, j, i, x, y, v in (
        ("瓯", 26816, None, 3, 6, 822, 83, 3),
        ("瓺", 26844, None, 1, 46, 822, 77, None),
        ("瓿", 26855, None, 2, 6, 838, 64, None),
        ("甄", 26868, None, 3, 2, 829, 84, 2),
        ("甌", 26885, None, 8, 6, 839, 74, 2),
        ("甎", 26891, None, 6, 48, 840, 73, 1),
        ("甑", 61894, 0, 10, 6, 839, 65, 4),
        ("甑", 62440, 1, 9, 6, 833, 66, 6),
        ("甒", 26903, None, 4, 5, 837, 67, None),
    ):
        a = s.glyph(ch, cid, donor)
        yield finish(
            s, ch, bend, *a[:j], *joined(a[j], i, x, y), *a[j + 1 :], variation=v
        )

    _, p, b, _ = s.glyph("砙", 28225)
    yield finish(
        s,
        "砙",
        bend,
        [start(429, 739), *p[28:53], END],
        b,
        tile_side(s, 392, -76, 971, 814),
    )
    yield finish(
        s,
        "㼰",
        bend,
        s.part("㼰", 5541, keep=(2, 3, 4, 5, 6, 7)),
        tile_side(s, 501, -72, 969, 795),
    )
    yield finish(
        s,
        "𣐎",
        bend,
        s.part("枤", 20890, 30, -77, 453, 834, keep=(1,)),
        tile_side(s, 425, -74, 964, 819),
    )
    yield finish(
        s, "瓶", flat, s.part("瓶", 26833, keep=(0, 2, 3)), level(s, 458, -77, 968, 811)
    )
    yield finish(
        s,
        "甁",
        flat,
        s.part("甁", 26860, keep=(1,)),
        level(s, 474, -77, 968, 811),
        variation=2,
    )
    yield finish(
        s,
        "甑",
        flat,
        s.part("甑", 26899, keep=(1, *range(3, 9))),
        level(s, 480, -68, 975, 813),
        variation=5,
    )
    yield finish(
        s,
        "瓴",
        flat,
        s.part("鴒", 46143, 29, -77, 525, 832, keep=(0, 5, 6)),
        level(s, 455, -77, 968, 814),
        variation=2,
    )
    p = s.glyph("甄", 62437, 1)
    yield finish(
        s,
        "甄",
        flat,
        [start(504, 754), *p[2][26:49], END],
        p[1],
        *p[3:],
        level(s, 503, -74, 965, 814),
        variation=4,
    )
    yield finish(s, "薽", "草冠をつなぎ、" + flat, s.part("薽", 35363), variation=1)
