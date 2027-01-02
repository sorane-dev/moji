"""Pennants, sweeping legs under the breath radical, and stacked suns."""

from .alternates import END, curve, line, remap, shift, start, window
from .bends import flick
from .clapping import crossed
from .crossed_hands import again
from .fragments import fit, solid
from .initial_lines import small_cross
from .mansions import beam
from .mouths import mouth
from .partners import people
from .pennants import banner, pennant
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from standards(s)
    yield from cart(s)
    yield from breaths(s)
    yield from eaves(s)
    yield from uprights(s)
    yield from dots(s)
    yield from folds(s)
    yield from roofs(s)
    yield from sunlit(s)


def bear(s):
    return [banner(s), pennant(s)]


def deer(s):
    # The oblique of the pennant continues into the left stem.
    p = s.part("麃", 46727, 383, -72, 975, 613)
    p[4] = p[4][:19] + p[4][24:]
    return p


def standards(s):
    yield s.finish(
        "𣄘",
        "方と𠂉、骨を下に入れる",
        *bear(s),
        s.part("骨", 45051, 384, -77, 972, 572),
    )
    yield s.finish(
        "𣄟",
        "方の右に橐の上と二つの折れ",
        banner(s, 359),
        ink(s.part("橐", 22058, 367, 295, 968, 834, keep=(0, 1, 2)), 7, -2),
        s.post(450, 138, 293, 51, True),
        s.bend(707, 827, 135, 296, 49),
        solid(449, 264, 589, 294),
        solid(552, 265, 603, 405),
        solid(697, 265, 747, 405),
        *[solid(x, 157, x + 142, 183) for x in (450, 706)],
        *[solid(x, -19, x + 53, 188) for x in (537, 707)],
        s.cross(369, 954, -33, 0.49),
    )
    yield s.finish("𣄦", "方に𠂉と鹿、下に灬", *bear(s), deer(s))
    yield s.finish(
        "𣄧",
        "方の右に二点のしんにょう。貴の上に𠂉",
        ink(banner(s, 362), 3, 1),
        s.part("旂", 20120, 504, 557, 971, 839, keep=(2,)),
        ink(s.part("辶", 40053, 316, -67, 972, 790), 2, 0),
        ink(s.part("貴", 38808, 544, 54, 964, 652), 3, 0),
    )


def cart(s):
    yield s.finish(
        "𣄨",
        "方と𠂉、二つの口に車と斤",
        *bear(s),
        *[mouth(s, x, 394, x + 129, 514) for x in (400, 545)],
        s.part("車", 39684, 391, -76, 679, 372),
        s.part("斤", 20069, 685, -73, 975, 581),
    )
    yield s.finish(
        "𣄪",
        "方に𠂉、輿の中を囟、下を火",
        *bear(s),
        s.part("輿", 39866, 401, 302, 977, 537, keep=(7,)),
        crossed(s, 612, 338, 786, 618),
        s.part("火", 24711, 400, -71, 974, 245),
    )
    yield s.finish(
        "𣄫",
        "方の右に正と貝、頁",
        banner(s, 337),
        s.part("正", 22573, 315, 570, 627, 790),
        s.part("貝", 38774, 282, -71, 618, 552),
        s.part("頁", 43856, 635, -78, 972, 817),
    )
    yield s.finish(
        "𣄯",
        "風構えの上を払い、内側に旡",
        s.part("𠘨", 59511, 36, -79, 969, 751),
        flick(s, 419, 687),
        s.part("旡", 20184, 267, -66, 762, 594),
    )


def breath(s):
    # Extend the turned leg of 旡 to carry the second element.
    p = s.glyph("旡", 20184)[0]
    q = fit([p], 32, -73, 449, 829)[0]
    q[9:19] = p[9:19]
    q[13:15] = shift(q[13:15], 0, -66)
    q[9] = curve((224, -40), (250, -60), (426, -60))
    q[18] = line(425, 0)
    q[19] = curve((334, 0), (280, 4), q[19][1][-1])
    return q


def breaths(s):
    yield s.finish(
        "𣄰", "旡の脚に可", breath(s), s.part("可", 11913, 470, 58, 959, 811)
    )
    yield s.finish(
        "𣄲", "旡の脚に危", breath(s), s.part("危", 11723, 445, 151, 941, 843)
    )
    yield s.finish(
        "𣄷", "旡の脚に亰", breath(s), s.part("亰", 9761, 439, 144, 914, 839)
    )
    yield s.finish(
        "𣄺", "旡の脚に爲", breath(s), s.part("爲", 25644, 452, 99, 915, 838)
    )


def sun(s, b=504, t=810, x=189, r=852):
    return s.part("日", 20195, x, b, r, t)


def tick(s, r=386):
    return sun(s, 26, 774, 55, r)


def broad_leg(s):
    p = s.part("人", 9779, 115, -64, 966, 682)[0]
    p = remap(p, lambda x, y: (x - 164 if 409 < x < 683 else x, y))
    p[6] = curve((404, 233), (526, 62), (898, -64))
    p[9] = curve((563, 104), (398, 271), (381, 649))
    return p


def eaves(s):
    p = s.glyph("身", 39619)[1]
    q = (
        p[:4]
        + [
            line(239, 517),
            curve((179, 513), (111, 510), (71, 506)),
            line(97, 428),
            line(149, 458),
            line(662, 508),
            curve((507, 391), (288, 312), (40, 270)),
            line(49, 256),
            curve((309, 284), (530, 351), (687, 440)),
        ]
        + p[12:19]
        + [
            line(754, 490),
            curve((839, 543), (900, 611), (921, 638)),
            line(958, 648),
            line(889, 700),
            line(754, 568),
        ]
        + p[24:]
    )
    yield s.finish(
        "𣅞",
        "身を高い横画にして日を置く",
        q,
        window(306, 516, 687, 684),
        sun(s, -71, 278, 183, 489),
    )
    yield s.finish(
        "𣅣",
        "日を二段にして長い横で揃える",
        sun(s, 417, 812, 166, 895),
        s.post(126, 0, 349, 65, True),
        s.bend(137, 825, -2, 348),
        solid(166, 135, 863, 164),
        s.cross(46, 963, -21, 0.51),
    )
    yield s.finish(
        "𣅦",
        "厂に人と日",
        s.part("厂", 11750, 46, -78, 965, 819),
        broad_leg(s),
        sun(s, 193, 638, 580, 928),
    )
    yield s.finish(
        "𣅯",
        "二横の間に日と二縦",
        s.cross(56, 944, 735, 0.59),
        s.cross(40, 962, -27, 0.63),
        sun(s, 42, 686, 273, 746),
        s.upright(126, 58, 678),
        s.upright(811, 61, 687),
    )


def uprights(s):
    yield s.finish(
        "𣅲",
        "手の左に縦、下の左に日",
        s.post(154, 369, 770, 64, True),
        cap(s, 168, 889),
        s.part("亅", 9693, 563, -76, 832, 674),
        s.cross(189, 935, 553, 0.53),
        s.cross(183, 963, 402, 0.55),
        sun(s, -74, 337, 155, 539),
    )
    yield s.finish(
        "𣆄",
        "日を二画で囲み下に勿",
        s.post(124, 356, 819, 62, True),
        s.cross(142, 972, 395, 0.58),
        sun(s, 442, 828, 275, 868),
        s.part("勿", 11533, 78, -73, 878, 416),
    )
    yield s.finish(
        "𣆜",
        "日の右に段を付けた枠と横画",
        tick(s, 342),
        s.post(414, -77, 779, 64, True),
        s.bend(435, 683, 504, 778),
        solid(708, 503, 860, 532),
        s.bend(727, 883, 207, 535),
        solid(727, 242, 912, 272),
        s.post(717, 29, 265, 56, True),
        s.cross(427, 954, 7, 0.6),
    )


def dots(s):
    yield s.finish(
        "𣆠",
        "日と山の横に又を囲う",
        sun(s, 438),
        s.part("山", 15875, 67, 3, 431, 374),
        s.stroke("㇟", 472, -43, 946, 371),
        again(s, 544, 81, 866, 342),
    )
    yield s.finish(
        "𣆷",
        "日の下に土と縦曲げに入れた土",
        sun(s, 414),
        s.part("坡", 13322, 37, -27, 384, 406, keep=(3,)),
        s.stroke("㇟", 413, -37, 964, 407),
        s.part("土", 13234, 523, 85, 902, 378),
    )
    yield s.finish(
        "𣆼",
        "日の左を払い、右に折れ、下に廾",
        *flanks(s),
        sun(s, 404, 683, 307, 691),
        beam(s, 358),
    )


def flanks(s):
    p = s.part("臼", 33186, 114, 382, 923, 835)[0]
    return [p[:7] + p[30:], [start(799, 392), *p[9:18], END]]


def folds(s):
    yield s.finish(
        "𣇙",
        "皃と日を曲げの内に",
        s.part("白", 27572, 105, 271, 511, 848),
        s.part("川", 16653, 53, -71, 257, 332, keep=(0,)),
        wrap(s, 321, 341),
        sun(s, 106, 765, 550, 904),
    )
    yield s.finish(
        "𣈎",
        "日と冖の下に交差と木",
        sun(s, 547, 826),
        veil(s, 61, 366, 959, 542),
        fit([small_cross(s)[:-2] + [END]], 185, 225, 835, 401),
        s.part("木", 20718, 33, -77, 975, 239),
    )


def roofs(s):
    yield s.finish(
        "𣈩",
        "日の下に二つの払い、二段の人",
        sun(s, 541, 810),
        s.part("癶", 27563, 49, 239, 961, 541),
        *[shelter(s, b, b + 236, 168, 868) for b in (81, -72)],
    )
    yield s.finish(
        "𣉊",
        "日と土、丷、兀",
        tick(s, 317),
        s.part("土", 13234, 337, 544, 961, 833),
        s.part("平", 16878, 400, 334, 894, 520, keep=(0, 1)),
        s.cross(329, 957, 290, 0.54),
        s.part("兀", 10840, 367, -73, 956, 274),
    )
    yield s.finish(
        "𣉩",
        "亞の下に八を開き日を入れる",
        s.part("亞", 9725, 53, 404, 964, 825),
        *legs(s),
        sun(s, -76, 256, 247, 807),
    )


def legs(s):
    p = s.glyph("舉", 33207)[1]
    return [
        shift([start(x, 392), *p[i:j], END], 0, 29)
        for x, i, j in ((271, 35, 38), (666, 39, 43))
    ]


def trailing(s):
    p = s.glyph("是", 20306)[3]
    core = remap(p[:10] + p[24:], lambda x, y: (x - 83 if 159 < x < 385 else x, y))
    core[9] = curve((519, 6), (402, 14), (333, 54))
    core[10] = line(273, 82)
    core[11] = curve((245, 107), (222, 135), (207, 160))
    return [
        core,
        solid(280, 54, 338, 392),
        s.cross(69, 500, 373, 0.51),
        s.cross(306, 483, 194, 0.38),
    ]


def sunlit(s):
    yield s.finish(
        "𣊂",
        "日と立、三つの人を縦に",
        sun(s, 592, 827),
        s.part("立", 29488, 88, 355, 946, 572),
        *[
            shelter(s, b, b + 220, x, 1000 - x)
            for x, b in [(42, 125), (113, 22), (137, -77)]
        ],
    )
    yield s.finish(
        "𣊒",
        "左に是の足、寺を入れる",
        sun(s, 462, 817, 111, 466),
        *trailing(s),
        s.part("寺", 15673, 509, 96, 969, 834),
    )
    yield s.finish(
        "𣊚",
        "日と二、四人を縦で貫く",
        sun(s, 575),
        s.cross(62, 953, 489, 0.57),
        *[people(s, x, b, x + 289, b + 162) for x in (135, 562) for b in (267, 95)],
        s.cross(59, 966, 39, 0.58),
        s.post(456, -76, 608),
    )
