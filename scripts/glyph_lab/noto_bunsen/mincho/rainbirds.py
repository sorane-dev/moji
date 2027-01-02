"""Forms with two verticals under the roof of 廿. The horizontal
counts and gaps between the boxes are part of the MJ distinction.
"""

from .alternates import END, curve, line, remap, start
from .clouds import tails
from .fragments import fit, solid
from .lips import drop
from .pinnacles import bird
from .registered_forms import finish
from .singles import Drawing, ink
from .sprouts import shelter
from .towns import slope


def lid(s, b=593, t=837):
    return [
        s.upright(133, b, t, 56),
        s.upright(341, b, t, 56),
        s.cross(32, 525, (b + t) // 2 + 6, 0.67),
        solid(142, b + 36, 361, b + 63),
    ]


def bamboo(s, high):
    base = 678 if high else 660
    width = 525 if high else 543
    l, r = ink(s.part("笋", 29612, 30, base, width, 837, keep=(3, 4)), 3, 3)
    l[7:11] = remap(l[7:11], lambda x, y: (x - 26, y))
    return [l, r]


def box(s, b, t, middle=False, x=77, r=458):
    return [
        s.post(x, b, t - 32, 56, True),
        s.bend(x + 33, r - 57, b + 3, t - 32, 57),
        solid(x + 16, b + 31, r - 28, b + 58),
    ] + (
        [solid(x + 22, (b + t) // 2 - 11, r - 23, (b + t) // 2 + 15)] if middle else []
    )


def small_box(s, b, t, middle=False):
    # Shorten the corner serifs so three stacked bars don't close up.
    top = t - 18
    stem = s.post(77, b, top, 54, True)
    stem[0] = start(77, t)
    corner = s.bend(109, 404, b + 3, top, 55)
    corner[1:3] = [line(118, top - 25), line(404, top - 25)]
    corner[6:10] = [
        line(459, top - 21),
        curve((474, top - 17), (489, top - 12), (494, top - 6)),
        line(426, t + 17),
        line(396, top),
    ]
    return [stem, corner, solid(95, b + 17, 426, b + 42)] + (
        [solid(102, (b + t) // 2 - 12, 431, (b + t) // 2 + 13)] if middle else []
    )


def foot(s, stem, flat=True):
    return [
        s.upright(235, -20 if flat else -4, stem, 61),
        s.cross(91, 469, 61 if flat else 98, 0.53),
        s.cross(40, 525, -32, 0.55) if flat else ink(slope(s, 48, -61, 484, 41), 4, 6),
    ]


def draw(original):
    s = Drawing(original)
    # The diverging pair extends below 中, between two shorter dots.
    v = s.glyph("難", 43266)[1]
    legs = remap(v[15:20], lambda x, y: (x + 21, 211 + round(0.78 * y)))
    arc = [
        start(233, 394),
        line(233, 342),
        *legs,
        curve((290, 331), (293, 359), (293, 394)),
        END,
    ]
    yield finish(
        s,
        "𩁘",
        "廿の下に中。人の左右に点と払い。下は土の横画を上げる",
        *lid(s),
        solid(233, 368, 293, 642),
        *box(s, 390, 583),
        arc,
        ink(drop(s, 87, 267, 169, 355), 9, 2),
        ink(s.stroke("㇒", 367, 279, 475, 359), 12, 8),
        *foot(s, 224, False),
        bird(s, 491),
    )
    yield finish(
        s,
        "𩁣",
        "廿の下に口を二つ。中を縦に通し、八と土を置く",
        *lid(s),
        *small_box(s, 421, 572),
        *small_box(s, 232, 398),
        solid(235, -16, 296, 642),
        *tails(s, 38, 113, 506, 222),
        s.cross(91, 439, 61, 0.49),
        s.cross(41, 521, -32, 0.62),
        bird(s, 491),
    )
    yield finish(
        s,
        "𩁤",
        "廿の下は中と里。中央に一本の縦画",
        *lid(s),
        *box(s, 404, 577),
        *box(s, 130, 382, True),
        solid(235, -16, 296, 642),
        s.cross(66, 481, 57, 0.59),
        s.cross(28, 520, -35, 0.65),
        bird(s, 491),
    )
    pair = s.part("兀", 10840, 46, 92, 513, 235)
    pair = ink(pair, 8, 6)
    pair[0][8:22] = [
        line(332, 202),
        line(332, 143),
        curve((332, 113), (339, 107), (396, 107)),
        line(449, 107),
        curve((509, 107), (526, 111), (526, 128)),
        curve((526, 136), (520, 141), (510, 146)),
        line(506, 172),
        line(494, 172),
        curve((483, 138), (478, 138), (460, 138)),
        line(411, 138),
        curve((397, 138), (391, 140), (391, 148)),
        line(391, 202),
    ]
    yield finish(
        s,
        "𩁬",
        "廿の下に串。兀の下に土を置く",
        *lid(s),
        *small_box(s, 422, 572),
        *small_box(s, 243, 398),
        solid(235, 205, 296, 642),
        pair,
        s.upright(225, -29, 148, 59),
        s.cross(82, 455, 41, 0.44),
        s.cross(36, 516, -39, 0.64),
        bird(s, 493),
    )
    for high, ch in enumerate("𩁪𩁳"):
        b = 186 if high else 203
        y = 392 if high else 420
        t = 657 if high else 837
        base = 514 if high else 641
        crown = lid(s, base, t)
        if high:
            crown[-2] = s.cross(32, 516, 592, 0.4)
            crown[-1] = solid(142, 537, 361, 561)
        yield finish(
            s,
            ch,
            ("竹冠の下は" if high else "") + "廿、小、田。八の下は土の横画を上げる",
            *([bamboo(s, True)] if high else []),
            *crown,
            ink(s.stroke("㇚", 175, y + 23, 297, base + 49), 6, 2),
            ink(s.stroke("㇒", 46, y + 31, 197, base - 15), 9, 9),
            ink(drop(s, 344, y + 34, 481, base - 19), 3, 3),
            *small_box(s, b, y, True),
            solid(235, -35, 296, y - 35),
            *tails(s, 49, 79, 487, b - 8),
            s.cross(98, 453, 29, 0.53),
            ink(slope(s, 44, -68, 511, 6), 4, 6),
            bird(s, 505),
        )
    yield finish(
        s,
        "𩁲",
        "竹冠の下は人、串。八と土を置く",
        bamboo(s, False),
        ink(shelter(s, 514, 644, 34, 499), 4, 6),
        s.upright(235, 194, 546, 56),
        *small_box(s, 370, 494),
        *small_box(s, 212, 345),
        *tails(s, 41, 77, 496, 200),
        s.upright(235, -45, 137, 60),
        s.cross(81, 462, 27, 0.45),
        s.cross(41, 527, -55, 0.59),
        bird(s, 501),
    )

    dots, slash, p, h = s.glyph("卷", 11732)
    long = p[:12] + p[39:]
    long[2:4] = [line(281, 623), line(289, 593)]
    roof = ink(fit([dots, slash, long, h], 40, 468, 962, 842), 1, 2)
    yield finish(
        s,
        "𩁫",
        "卷の上部に左払いと点。雚の草冠は中央を開け、隹の短い画は左払い",
        roof,
        s.part("艹", 58885, 251, 443, 748, 549, variant=1),
        s.part("觀", 37383, 145, 264, 879, 425, keep=(0, 1, 6, 7)),
        s.part("隻", 43180, 39, -77, 939, 247, keep=(2, 3, 4, 5)),
    )
