"""Brush and flesh components."""

from .alternates import END, curve, line, shift, start, window
from .brine import column
from .canes import angle
from .crossed_hands import again
from .filaments import thread
from .fragments import fit, solid
from .hides import blue_moon
from .lips import drop
from .moonlight import moon
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .platters import intersect, surround
from .pulses import heart
from .quills import prongs
from .rails import hood
from .singles import Drawing, ink
from .skeins import hanging
from .soils import cap
from .sprouts import shelter
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from pen(s)
    yield from straight(s)
    yield from layered(s)
    yield from slope(s)
    yield from stones(s)
    yield from cut(s)
    yield from twists(s)
    yield from houses(s)
    yield from shadows(s)
    yield from grip_top(s)
    yield from light(s)


def lower(s, t=342, x=233, r=816):
    return blue_moon(s, x, -77, r, t)


def pen(s):
    yield s.finish(
        "𦘔",
        "聿の左下に彡",
        s.part("書", 20625, 54, 355, 948, 827, keep=(0, 1, 2)),
        s.post(463, -75, 367, 64),
        *[
            ink(s.stroke("㇒", x, y, 419, y + 163), 9, 8)
            for x, y in ((87, 145), (72, 43), (60, -78))
        ],
    )
    yield s.finish(
        "𦘝",
        "聿の下は冂の内に心と卩",
        s.part("書", 20625, 50, 369, 960, 833, keep=(0, 1, 2)),
        surround(s, -68, 346, 132, 907),
        heart(s, 247, 214, 553, -23),
        s.part("卩", 11711, 564, -78, 781, 233),
    )
    yield s.finish(
        "𦘟",
        "戶と支の下に聿",
        s.part("戶", 18594, 55, 341, 480, 833),
        s.part("支", 19889, 480, 408, 964, 828),
        s.part("聿", 32380, 65, -77, 952, 390),
    )
    yield s.finish(
        "𦘨",
        "聿の下に勿、左右に繰り返す",
        *[
            v
            for x in (42, 511)
            for v in (
                s.part("聿", 32380, x, 351, x + 445, 837),
                s.part("勿", 11533, x, -75, x + 428, 334),
            )
        ],
    )


def straight(s):
    yield s.finish(
        "𦘳",
        "月偏と横画に交わる乚",
        moon(s),
        *angle(s, 477, 293, 954, 725),
        s.part("乚", 9634, 650, -57, 964, 837),
    )
    p = s.glyph("亐", 9706)[0]
    yield s.finish(
        "𦘼",
        "亐の左下に月",
        p[:19]
        + shift(p[19:22], 67, 0)
        + [
            curve((644, 17), (621, 19), (567, 24)),
            line(567, 8),
            curve((634, -4), (638, -34), (636, -70)),
        ]
        + shift(p[26:31], 67, 0)
        + p[31:],
        s.part("月", 20657, 45, -77, 564, 253),
    )
    yield s.finish(
        "𦙃",
        "左下の折れに口、下は月",
        *angle(s, 125, 445, 947, 819),
        mouth(s, 312, 500, 813, 806),
        lower(s, 394, 245, 826),
    )
    yield s.finish(
        "𦙐",
        "月偏、左の縦に二横と人",
        moon(s, 40, 343),
        s.upright(441, -77, 815),
        people(s, 543, 322, 931, 823),
        *[s.cross(461, 951, y, 0.63) for y in (211, -21)],
    )


def layered(s):
    yield s.finish(
        "𦙘",
        "月偏、一と幺",
        moon(s, 39, 359),
        s.cross(416, 961, 744, 0.68),
        thread(s, 393, -51, 943, 739),
    )
    yield s.finish(
        "𦙛",
        "月偏、撇と冂を貫く乚",
        moon(s, 38, 333),
        cap(s, 388, 956, 813),
        box(s, 453, 178, 939, 588),
        s.part("乚", 9634, 631, -57, 966, 727),
    )
    yield s.finish("𦙪", "左の長い払いにヨ、下に月", *door(s), lower(s, 312, 319, 891))
    yield s.finish(
        "𦙹",
        "月偏、長い縦を持つ尸に乂",
        moon(s, 41, 359),
        s.post(470, -76, 767, 62, True),
        s.bend(486, 841, 526, 756),
        solid(510, 564, 873, 594),
        intersect(s, 555, -69, 952, 509),
    )


def door(s, line_at=None):
    return [
        s.part("𠂆", 59411, 56, -72, 910, 833),
        s.bend(227, 795, 386, 632),
        solid(215, 502, 817, 529),
        solid(216, 400, 831, 427),
        *([s.cross(208, 936, line_at, 0.56)] if line_at else []),
    ]


def slope(s):
    yield s.finish(
        "𦚃",
        "月偏、山の縦画を延ばし、下は儿",
        moon(s, 47, 331),
        s.upright(627, -72, 837),
        s.upright(407, 391, 763),
        s.upright(828, 400, 770),
        solid(434, 434, 865, 463),
        ink(s.stroke("㇓", 354, -58, 563, 362), 7, 4),
        s.part("乚", 9634, 779, -35, 964, 368),
    )
    yield s.finish(
        "𦚉",
        "大と両側の点の下に月",
        broad(s, 386, 36, 968, 838),
        drop(s, 104, 546, 217, 611),
        ink(s.stroke("㇒", 741, 553, 834, 611), 10, 6),
        lower(s, 423, 241, 783),
    )
    yield s.finish(
        "𦚌",
        "長い払い、ヨの上に一、下に月",
        s.part("𠂆", 59411, 68, -68, 901, 836),
        s.cross(224, 972, 650, 0.56),
        s.bend(237, 824, 383, 587),
        solid(244, 478, 849, 505),
        solid(247, 389, 847, 415),
        lower(s, 345, 341, 884),
    )
    yield s.finish(
        "𦚑",
        "ヨの下の横画を右に延ばして月を置く",
        *door(s, 315),
        lower(s, 269, 347, 859),
    )


def stones(s):
    yield s.finish(
        "𦚙",
        "人と肉の下に土",
        shelter(s, 579, 840),
        s.part("肉", 32396, 174, 202, 840, 638),
        s.part("土", 13234, 88, -38, 925, 214),
    )
    yield s.finish(
        "𦛫",
        "左の二つの払い、了と又の下に一と月",
        s.part("了", 9694, 173, 390, 722, 833),
        *bend(s),
        again(s, 555, 400, 940, 686),
        s.cross(60, 935, 325, 0.5),
        lower(s, 292),
    )
    yield s.finish(
        "𦛬",
        "左の二つの払い、幺と又の下に月",
        *bend(s),
        thread(s, 365, 385, 638, 829),
        again(s, 633, 355, 963, 784),
        lower(s, 343),
    )


def bend(s):
    return [
        ink(s.stroke("㇒", 104, 566, 206, 733), 13, 7),
        s.stroke("㇀", 55, 519, 344, 652),
        ink(s.stroke("㇓", 53, 380, 346, 765), 7, 4),
    ]


def cut(s):
    yield s.finish(
        "𦛴",
        "月偏と勹、内側は縦による上下の凵",
        moon(s, 45, 345),
        fit([hood(s, 21, -36)], 346, -72, 949, 838),
        *[
            v
            for y in (142, 369)
            for v in (
                s.upright(440, y - 39, y + 170, 51),
                s.upright(752, y - 43, y + 151, 51),
                solid(473, y, 797, y + 26),
            )
        ],
        ink(s.stroke("㇓", 422, -69, 686, 614), 9, 5),
    )
    yield s.finish(
        "𦜚",
        "左に支、右に又二つ、下に月",
        s.cross(63, 460, 680, 0.56),
        s.upright(231, 557, 831, 56),
        ink(s.part("㕛", 2813, 44, 368, 478, 602, keep=(0,)), 8, 7),
        ink(s.part("㕛", 2813, 518, 364, 958, 818), 4, 4),
        lower(s, 349, 236, 815),
    )


def twists(s):
    p, _counter = s.part("戶", 18594, 342, -67, 939, 837)
    p = (
        p[:6]
        + [curve((479, 128), (500, 333), (498, 451))]
        + shift(p[7:11], 0, 166)
        + p[11:]
    )
    yield s.finish(
        "𦜛",
        "月偏と戶の中に勼",
        moon(s, 40, 318),
        p,
        window(498, 478, 852, 542),
        fit([hood(s, 21, -43)], 489, -76, 965, 424),
        ink(s.part("九", 9638, 547, -17, 806, 266), 5, 3),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𦜸",
        "月偏、宀の内に豕の左側",
        moon(s, 36, 320),
        s.part("宀", 15418, 341, 551, 969, 831),
        fit(
            [[start(31, 740)] + p[8:30] + [line(711, 710), line(721, 740), END]],
            367,
            -73,
            955,
            508,
        ),
    )
    yield s.finish(
        "𦝖",
        "月偏の右に口、左下の折れと月",
        moon(s, 45, 337),
        *angle(s, 432, 447, 953, 813),
        mouth(s, 561, 512, 894, 819),
        lower(s, 385, 465, 893),
    )


def houses(s):
    yield s.finish(
        "𦝵",
        "月偏、人の内に一と小、下に口",
        moon(s, 35, 296),
        shelter(s, 512, 835, 320, 974),
        s.cross(449, 872, 500, 0.53),
        s.post(610, 251, 520),
        ink(s.stroke("㇒", 355, 271, 547, 460), 6, 4),
        drop(s, 713, 278, 882, 451),
        mouth(s, 412, -66, 889, 225),
    )
    yield s.finish(
        "𦝸",
        "一、左に月、中央に丯、右に勿",
        s.upright(475, -77, 843),
        s.cross(43, 936, 670, 0.61),
        s.part("月", 20657, 63, -64, 353, 604),
        *[ink(s.stroke("㇒", 354, y, 609, y + 201), 8, 4) for y in (43, 215, 383)],
        ink(s.part("勿", 11533, 598, -75, 960, 626), 4, 4),
    )
    yield s.finish(
        "𦞅",
        "交差と四点を囲み、下には左が縦画の月",
        *column(s, 130, 393, 889, 837, -73),
    )


def shadows(s):
    yield s.finish(
        "𦞋",
        "二つのヨの下に一と力、肉",
        *[v for x in (88, 531) for v in prongs(s, x, 535, x + 387, 763)],
        s.cross(76, 970, 464, 0.59),
        s.part("力", 11384, 45, -66, 459, 409),
        s.part("肉", 32396, 488, -75, 937, 392),
    )
    yield s.finish(
        "𦞩",
        "臼の左右に幺を挟み、下に月",
        *[
            fit([p], x, 379, x + 235, 833)
            for x, p in zip((109, 704), s.glyph("𦥑", 60853))
        ],
        thread(s, 358, 377, 678, 829),
        lower(s, 343),
    )


def cold(s):
    p, a, b = s.glyph("謇", 38075)[6:]
    p = (
        p[:32]
        + [
            curve((153, 269), (243, 346), (303, 410)),
            line(658, 410),
            curve((701, 347), (801, 281), (907, 258)),
        ]
        + p[37:]
    )
    return fit([p, a, b], 43, 219, 956, 835)


def grip_top(s):
    yield s.finish("𦞫", "寒の上部と月", cold(s), lower(s, 314, 240, 798))
    yield s.finish(
        "𦟀",
        "吂の上部に月と丮",
        s.part("羸", 31949, 108, 423, 899, 841, keep=(7, 8, 9)),
        s.part("月", 20657, 51, -74, 414, 389),
        s.part("羸", 31949, 452, -72, 958, 404, keep=(2, 3)),
        s.cross(499, 716, 74, 0.43),
    )


def light(s):
    yield s.finish(
        "𦟕",
        "月偏、厂の中に昏",
        moon(s, 42, 304),
        s.cross(416, 926, 762, 0.62),
        ink(s.stroke("㇓", 323, -65, 491, 786), 13, 6),
        s.part("昏", 20257, 493, -74, 957, 716),
    )
    yield s.finish(
        "𦟝",
        "𠂹、一の下に月",
        *hanging(s, 116, 447, 892, 835),
        s.cross(56, 943, 366, 0.56),
        lower(s, 324, 220, 808),
    )
