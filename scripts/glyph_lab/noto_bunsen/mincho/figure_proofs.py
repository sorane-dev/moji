"""Corrections for distinct figures in Extension A."""

from .alternates import END, curve, line, remap, start
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    base = s.glyph("㒝", 2613)
    crown = base[6]
    lower = base[1]
    yield finish(
        s,
        "㒝",
        "蔑の草冠は中央を空け、横を左右の縦で止める",
        base[0],
        lower[:5]
        + [line(433, 224)]
        + lower[8:31]
        + remap(lower[36:], lambda x, y: (x, y - round(max(0, y - 320) * 0.21))),
        base[2:6],
        ink(s.part("丶", 9586, 472, 57, 573, 193), 17, 6),
        ink(s.part("丶", 9586, 734, 318, 806, 380), 15, 6),
        [
            start(549, 725),
            *crown[8:12],
            line(331, 725),
            line(339, 696),
            *crown[14:19],
            END,
        ],
        crown[:7] + crown[19:],
    )
    p = s.glyph("繇", 31358)[2]
    # Leave both marks free below their shoulders instead of running them
    # into the bottom diagonal of 夕.
    vessel = (
        p[:4]
        + [
            curve((151, 601), (167, 576), (171, 550)),
            curve((207, 527), (245, 592), (134, 636)),
            curve((158, 649), (182, 664), (203, 679)),
            curve((235, 657), (257, 637), (270, 613)),
            curve((318, 598), (315, 663), (221, 691)),
            line(245, 709),
            line(407, 709),
            curve((336, 603), (200, 509), (36, 453)),
        ]
        + p[7:]
    )
    yield finish(
        s,
        "㒡",
        "右を繇にし、缶の上に夕と二点を置く",
        s.part("㒡", 2617, keep=(6,)),
        ink(fit([vessel], 235, -62, 608, 836), 1, 0),
        ink(s.part("繇", 31358, 604, -77, 958, 833, keep=(0, 1, 5, 6)), 4, 1),
    )
    base, inner, b, c, r, *_ = s.glyph("㒨", 2624)
    yield finish(
        s,
        "㒨",
        "上に丿、同の横と口を左の縦に接する",
        s.part("亻", 9780, 29, -78, 290, 836),
        remap(
            base[:8] + [line(317, 801), line(317, 362), line(372, 362)] + base[25:],
            lambda x, y: (x if x < 372 else 372 + round((x - 372) * 0.78), y),
        ),
        inner[:3] + inner[28:],
        b,
        c,
        [start(607, 749), *inner[18:22], END],
        s.bend(493, 684, 370, 762, 43),
        s.post(493, 363, 739, 45, True),
        [r[0], line(762, 468), line(771, 439), r[3], line(830, 362), line(890, 362)]
        + r[6:10]
        + [line(762, 785), line(770, 755)]
        + r[12:14]
        + [line(766, 631), line(775, 601)]
        + r[16:],
        s.cross(520, 662, 622, 0.34),
        s.bend(522, 594, 415, 554, 41),
        solid(523, 441, 624, 468),
    )
    _, bar, evening, outer = s.glyph("㓘", 2677)
    yield finish(
        s,
        "㓘",
        "几の内側は夕に二点、下は点のない王",
        outer,
        bar,
        remap(evening, lambda x, y: (x + 10, y + max(0, round((717 - y) * 0.061)))),
        remap(
            [start(366, 510), *evening[8:10], END],
            lambda x, y: (x - 80, 479 + round((y - 510) * 0.72)),
        ),
    )
    yield finish(
        s,
        "㓱",
        "刂の左は兪、月の中は二点、横に折れが二つ",
        s.part("㓱", 2702, keep=(0, 1)),
        ink(s.part("兪", 10907, 31, 457, 633, 841, keep=(6,)), 5, 2),
        s.cross(222, 496, 524, 0.57),
        s.part("兪", 10907, 96, -78, 352, 472, keep=(5,)),
        ink(s.part("兪", 10907, 181, 98, 268, 349, keep=(1, 2)), 6, 5),
        ink(s.part("兪", 10907, 363, -79, 655, 471, keep=(3, 4)), 5, 1),
    )
