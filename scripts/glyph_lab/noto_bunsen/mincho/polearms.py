"""Complex mind forms, halberds with successive angled strokes."""

from .alternates import END, curve, line, remap, shift, start
from .bowstrings import bar_hook
from .canopies import roof
from .crossed_hands import mu
from .effort import bamboo
from .filaments import thread
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import knife
from .pulses import compact_heart, heart, mind
from .singles import Drawing, ink
from .squares import box
from .strides import turns


def draw(original):
    s = Drawing(original)
    yield from knots(s)
    yield from stacked(s)
    yield from heavy(s)
    yield from narrow(s)
    yield from crowns(s)
    yield from spears(s)
    yield from spears_below(s)


def meander(s, b, t):
    m = t - 222
    hook = bar_hook(s)
    hook = (
        hook[:5]
        + [
            curve((648, 2), (617, 9), (570, 17)),
            line(569, -1),
            curve((605, -10), (614, -19), (629, -31)),
        ]
        + hook[8:]
    )
    return [
        s.bend(113, 817, m - 42, t - 28, 56),
        s.cross(268, 720, m + 83, 0.48),
        solid(442, m + 31, 496, m + 94),
        s.cross(258, 773, m + 24, 0.45),
        s.post(152, m - 241, m - 55, 58, True),
        solid(189, m - 54, 841, m - 26),
        s.cross(264, 736, m - 117, 0.44),
        solid(465, m - 191, 523, m - 104),
        fit([hook], 172, b, 952, m - 124),
    ]


def knots(s):
    yield s.finish(
        "𢢦",
        "亠の下に田を挟む幺、下に心",
        s.part("亠", 9730, 64, 717, 949, 848),
        *[thread(s, x, 282, x + 249, 688) for x in (50, 710)],
        s.part("田", 26957, 318, 292, 682, 694),
        heart(s, 270),
    )
    yield s.finish(
        "𢢧",
        "二組の工を折れで巻き、口と心を下に添える",
        s.bend(79, 840, 557, 806),
        s.cross(223, 761, 724, 0.39),
        solid(453, 643, 509, 741),
        s.cross(192, 788, 645, 0.40),
        s.post(118, 316, 582, 62, True),
        solid(145, 568, 864, 594),
        s.cross(268, 737, 493, 0.39),
        solid(448, 424, 504, 513),
        s.cross(207, 787, 418, 0.40),
        [
            start(141, 361),
            line(145, 335),
            line(850, 335),
            curve((836, 260), (826, 222), (800, 209)),
            curve((784, 202), (731, 209), (678, 212)),
            line(678, 196),
            curve((730, 187), (748, 177), (757, 137)),
            curve((886, 135), (888, 194), (918, 324)),
            *shift(s.glyph("弓", 17194)[0][18:21], 47, 27),
            END,
        ],
        s.post(247, 144, 274, 56, True),
        s.bend(260, 565, 150, 274, 55),
        solid(252, 180, 595, 206),
        ink(heart(s, 119, 68, 927, -76), 4, 3),
    )
    yield s.finish(
        "𢣊",
        "忄と点のある交差、禾、下に目",
        mind(s, 264),
        drop(s, 376, 676, 505, 819),
        ink(s.part("㐅", 2451, 267, 326, 577, 665), 6, 7),
        s.part("禾", 28945, 584, 331, 964, 822),
        s.part("目", 27746, 402, -78, 876, 304),
    )
    p = s.glyph("走", 39077)[1]
    q = [start(532, 451), line(467, 451)] + p[6:20] + [END]
    q = remap(q, lambda x, y: (x - round(min(x, 545) * 0.29), y))
    yield s.finish(
        "𢣜",
        "忄と辵、右に車を置く",
        mind(s, 250),
        ink(s.part("彡", 17356, 289, 360, 558, 823), 6, 4),
        s.part("車", 39684, 580, 90, 950, 834),
        remap(
            fit([q], 263, -79, 954, 388)[0],
            lambda x, y: (
                485 if x == 535 else 543 if x == 575 else x,
                455 if y == 388 else y,
            ),
        ),
    )
    yield s.finish(
        "𢣝",
        "忄の右に尨を二段に重ねる",
        mind(s),
        *[s.part("尨", 15746, 327, b, 945, b + 431) for b in (-59, 414)],
    )


def lamp(s, x, b, r, t):
    m = (x + r) // 2
    h = round((t - b) * 0.41)
    return [
        s.part("亯", 9759, x, b + h, r, t),
        s.cross(x, r, b + round(h * 0.15), 0.47),
        s.cross(x + 31, r - 26, b + round(h * 0.43), 0.45),
        s.post(m - 27, b, b + round(h * 0.91), 54),
        *[
            solid(a, b + round(h * 0.46), a + 47, b + round(h * 1.15))
            for a in (x + round(0.24 * (r - x)), r - round(0.27 * (r - x)))
        ],
    ]


def stacked(s):
    yield s.finish(
        "𢤀",
        "上に興、下に心",
        s.part("興", 33206, 54, 176, 948, 840),
        heart(s, 244, 140, 810),
    )
    yield s.finish("𢤈", "忄の右に亯と干", mind(s, 308), *lamp(s, 321, -77, 957, 847))
    yield s.finish(
        "𢤉",
        "竹冠に二つの工、折れの中に心",
        bamboo(s, 59, 939, 675),
        *meander(s, -47, 668),
        heart(s, 174, 95, 621, -69),
    )
    yield s.finish(
        "𢤋",
        "忄と土、間に目二つ、下に八",
        mind(s, 288),
        s.cross(327, 910, 699, 0.53),
        s.upright(591, 165, 848, 57),
        s.cross(303, 948, 143, 0.52),
        *[s.part("目", 27746, x, 208, x + 194, 644) for x in (345, 698)],
        s.part("貝", 38774, 305, -69, 940, 115, keep=(0, 1)),
    )
    yield s.finish(
        "𢤏",
        "二本の縦を下ろした横画と串、末に心",
        s.cross(137, 846, 778, 0.57),
        s.cross(78, 921, 695, 0.54),
        *[solid(x, 513, x + 55, 799) for x in (346, 596)],
        *[mouth(s, x, 547, x + 204, 679) for x in (158, 623)],
        s.part("串", 9581, 177, 162, 825, 560),
        heart(s, 147),
    )
    yield s.finish(
        "𢤒",
        "臼の左を二段、中央に縦、右は横三本を二段、下に心",
        *[s.part("叟", 11889, 119, b, 403, b + 261, keep=(3,)) for b in (279, 577)],
        s.upright(458, 250, 833),
        *[p for b in (260, 545) for p in turns(s, 583, b, 917, b + 272)],
        heart(s, 237),
    )
    yield s.finish(
        "𢤚",
        "忄と戈の間に厶二つと早",
        mind(s, 229),
        *[ink(mu(s, x, 612, x + 185, 826), 4, 4) for x in (255, 464)],
        s.part("早", 20200, 272, -75, 610, 590),
        s.part("戈", 18525, 619, -77, 963, 827),
    )


def heavy(s):
    yield s.finish(
        "𢤪",
        "忄と二点の辶、宀の下は八と豕",
        ink(mind(s, 227), 4, 1),
        ink(s.part("逭", 40367, 227, -71, 957, 718, keep=(0, 1, 2)), 5, 2),
        ink(s.part("宀", 15418, 457, 636, 957, 837), 8, 1),
        ink(s.part("遂", 62796, 438, 59, 939, 637, keep=(2, 3, 5), variant=2), 3, 1),
    )
    yield s.finish(
        "𢤴",
        "二つの辛の間に忄",
        s.part("辛", 39999, 40, -69, 376, 835),
        s.part("性", 17673, 381, -79, 601, 844, keep=(0, 1, 2)),
        s.part("辛", 39999, 616, -76, 964, 839),
    )
    yield s.finish(
        "𢤶",
        "青の月を省き冂を添え、口と又、下に古と心",
        s.part("士", 13958, 50, 636, 452, 842),
        box(s, 107, 427, 455, 617),
        solid(134, 502, 415, 530),
        mouth(s, 507, 649, 910, 834),
        s.part("又", 11858, 475, 396, 944, 637),
        s.part("古", 11899, 64, 169, 930, 395),
        heart(s, 155),
    )


def narrow(s):
    yield s.finish(
        "𢥁",
        "屮を三つ、その下に由と厶、心",
        s.part("屮", 15869, 156, 684, 844, 846),
        *[s.part("屮", 15869, x, 516, x + 322, 675) for x in (107, 554)],
        s.part("由", 26958, 191, 280, 807, 576),
        mu(s, 125, 151, 913, 326),
        heart(s, 142),
    )
    yield s.finish(
        "𢥍",
        "丣の左を払う、金、右に刂、下は心",
        ink(s.part("丣", 9562, 85, 494, 688, 828), 2, 4),
        ink(s.part("金", 41269, 55, 169, 686, 568), 4, 5),
        knife(s, 710, 139, 931, 838),
        ink(heart(s, 148), 3, 6),
    )
    yield s.finish(
        "𢥓",
        "忄に业、羊と口を重ねて寸を添える",
        mind(s, 248),
        s.part("业", 9550, 258, 592, 692, 843),
        s.part("𦍌", 60795, 273, 192, 686, 539),
        mouth(s, 338, -73, 652, 166),
        s.part("寸", 15671, 687, -76, 964, 822),
    )


def halls(s):
    return [
        ink(roof(s, 595, 844), 2, 5),
        *[
            piece
            for x in (142, 505)
            for piece in (
                s.cross(x + 20, x + 265, 589, 0.37),
                s.cross(x + 12, x + 296, 503, 0.4),
                s.cross(x, x + 328, 415, 0.4),
                solid(x + 128, 425, x + 186, 605),
            )
        ],
        s.cross(62, 949, 291, 0.6),
        ink(s.stroke("㇒", 45, 110, 525, 377), 5, 6),
        ink(s.stroke("㇏", 613, 138, 956, 306), 14, 9),
    ]


def repeated(s):
    return [
        s.part("𦥑", 60853, 339, 329, 495, 817, keep=(0,)),
        s.part("𦥑", 60853, 801, 329, 954, 817, keep=(1,)),
        s.part("囟", 13127, 513, 317, 778, 843),
        s.cross(304, 958, 282, 0.54),
        s.part("火", 24711, 298, -74, 964, 268),
    ]


def crowns(s):
    yield s.finish(
        "𢥛",
        "宀と王二つ。横画が左払いと交差し、下は心",
        *halls(s),
        ink(heart(s, 156, 88, 912), 5, 3),
    )
    yield s.finish(
        "𢥜",
        "宀と王二つ。横画が左払いと交差し、下は慕の心",
        *halls(s),
        ink(s.part("慕", 18178, 160, -77, 874, 232, keep=(0, 1, 2, 3)), 6, 6),
    )
    yield s.finish("𢥡", "忄と臼の内に囟、下に火", mind(s, 287), *repeated(s))
    yield s.finish(
        "𢥦",
        "亯と羊、右に攵と心",
        ink(s.part("亯", 9759, 35, 365, 501, 838), 2, 5),
        ink(s.part("羊", 31866, 57, -75, 469, 334), 1, 2),
        ink(s.part("攵", 19897, 519, 345, 958, 830), 9, 6),
        compact_heart(s, 495, -57, 953, 307),
    )
    yield s.finish(
        "𢥲",
        "亯と干、右に攵、下に心",
        *lamp(s, 54, 195, 497, 846),
        s.part("攵", 19897, 501, 181, 956, 810),
        heart(s, 168),
    )
    yield s.finish(
        "𢦊",
        "甚一つの下に甚二つ、末に心",
        ink(s.part("甚", 26922, 154, 552, 855, 831), 2, 4),
        *[ink(s.part("甚", 26922, x, 196, x + 433, 533), 3, 3) for x in (52, 519)],
        compact_heart(s, 74, -67, 939, 165),
    )


def halberd(s, b=528):
    d, p = s.glyph("武", 22578)[1:3]
    dx = -172 if b > 590 else -17
    pos = 577 + dx
    q = (
        [
            start(pos, 834),
            curve((pos, 797), (pos + 5, b + 64), (pos + 10, b + 29)),
            line(45, b + 29),
            line(54, b),
            line(pos + 12, b),
            curve((pos + 37, round(b * 0.56)), (pos + 95, 115), (827, -27)),
        ]
        + p[6:12]
        + [curve((pos + 162, 145), (pos + 99, round(b * 0.618)), (pos + 79, b))]
        + shift(p[13:17], 0, b - 554)
        + [
            line(pos + 77, b + 29),
            curve((pos + 73, b + 62), (pos + 71, 757), (pos + 71, 795)),
        ]
        + shift(p[19:21], dx, 0)
    )
    return [
        fit(
            [d],
            552 if b > 590 else 701,
            b + 62,
            726 if b > 590 else 895,
            min(b + 235, 833),
        ),
        q,
    ]


def slash(s, x, y, r, t):
    return ink(s.stroke("㇒", x, y, r, t), 2, 1)


def spears(s):
    yield s.finish(
        "𢦌",
        "一横の下に戈",
        s.cross(50, 944, 796, 0.63),
        s.part("戈", 18525, 67, -77, 945, 721),
    )
    yield s.finish(
        "𢦍",
        "弋の中に二払い",
        *halberd(s, 648),
        slash(s, 47, 177, 746, 592),
        slash(s, 89, -57, 893, 384),
    )
    yield s.finish(
        "𢦐",
        "弋と戈の左端に横折れと下の横画",
        *halberd(s, 507),
        s.bend(70, 335, 178, 694),
        solid(70, 238, 364, 267),
        slash(s, 341, -71, 880, 462),
    )
    yield s.finish(
        "𢦑",
        "弋の中に三払い",
        *halberd(s, 661),
        *[
            slash(s, 45, b, r, t)
            for b, r, t in ((346, 736, 639), (125, 793, 528), (-69, 896, 385))
        ],
    )
    yield s.finish(
        "𢦒",
        "弋の左に二横と縦、下に払い",
        *halberd(s, 487),
        s.upright(292, 495, 837),
        *[s.cross(110, 489, y, 0.47) for y in (607, 724)],
        slash(s, 337, -74, 847, 428),
    )


def spears_below(s):
    yield s.finish(
        "𢦜",
        "左は払いと点を二組、右は戈",
        *[
            q
            for x in (34, 247)
            for q in (
                s.part("川", 16653, x, -59, x + 154, 819, keep=(0,)),
                drop(s, x + 109, 127, x + 286, 482),
            )
        ],
        s.part("戈", 18525, 462, -76, 964, 835),
    )
    yield s.finish(
        "𢦞",
        "弋の左に爪、下に払い",
        *halberd(s, 535),
        s.part("爪", 25630, 38, 38, 514, 461),
        slash(s, 431, -70, 883, 455),
    )
    yield s.finish(
        "𢦣",
        "弋の払いは日に重ねる",
        *halberd(s, 648),
        s.part("日", 20195, 160, 155, 862, 576),
        slash(s, 92, -67, 719, 138),
    )
