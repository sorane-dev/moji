"""Melons, tiles, and the last jade groups."""

from .alternates import END, curve, line, shift, start
from .bends import flick
from .bonfires import sun_fire
from .chambers import paired
from .compact import cell
from .crosses import crossed, plus, upper
from .estuaries import top
from .extension_a import double_slant
from .filaments import thread
from .forests import crosses
from .fragments import fit, solid
from .groves import grass
from .jade import gem, stone
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import net, people
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .strides import veil
from .tides import open_legs
from .torches import coal
from .yawns import gasp


def draw(original):
    s = Drawing(original)
    yield from gems(s)
    yield from levels(s)
    yield from gifts(s)
    yield from levels_two(s)
    yield from melons(s)
    yield from gourds(s)
    yield from tiles(s)
    yield from pottery(s)
    yield from boxes(s)
    yield from endings(s)


def gems(s):
    yield s.finish("𤪃", "王偏と昚の下に火", stone(s, 324), *sun_fire(s, 340))
    yield s.finish(
        "𤪅",
        "王偏、夕の下に音",
        stone(s, 350),
        s.part("將", 15693, 362, 476, 936, 835, keep=(2,)),
        chord(s),
    )
    p, h, a = s.glyph("肀", 32381)
    yield s.finish(
        "𤪆",
        "王偏と横画の重なる縦、冖の下に牟",
        stone(s, 337),
        fit(
            [p[:23] + [line(451, 301), line(518, 301)] + p[26:], h, a],
            344,
            533,
            955,
            833,
        ),
        s.cross(375, 918, 490, 0.41),
        veil(s, 316, 324, 968, 476),
        s.part("牟", 25735, 316, -76, 947, 402),
    )
    yield s.finish(
        "𤪎",
        "欠の左は卜と囲いと二人、下に玉",
        s.post(67, 290, 771, 54, True),
        s.cross(89, 555, 326, 0.52),
        *upper(s, 282, 679, 511, 838),
        mouth(s, 174, 390, 512, 729),
        *[people(s, 248, y, 412, y + 83) for y in (468, 558)],
        gasp(s, 523, 290, 838),
        gem(s),
    )


def chord(s):
    a, *q = s.part("音", 43826, 366, -73, 957, 483)
    return [shift(a, 0, 14), *q]


def levels(s):
    yield s.finish(
        "𤪣",
        "王偏の右は廿と口を縦画でつなぎ、大の左右に点を一つずつ置く。下に土",
        stone(s, 304),
        *grass(s, 342, 592, 956, 836),
        s.post(393, 355, 542, 56, True),
        s.bend(417, 856, 355, 542, 57),
        solid(413, 381, 887, 408),
        fit([open_legs(s)], 286, 142, 969, 653),
        ink(drop(s, 412, 210, 490, 322), 7, 7),
        ink(s.stroke("㇒", 743, 215, 920, 326), 15, 7),
        ink(s.part("土", 13234, 334, -55, 925, 210), 2, 4),
    )
    yield s.finish(
        "𤪩",
        "王偏、中央に縦と人を四つ、下は左",
        stone(s, 345),
        cap(s, 368, 907),
        solid(650, 255, 710, 780),
        *[people(s, x, y, x + 207, y + 157) for x in (393, 741) for y in (372, 552)],
        s.part("左", 16668, 300, -74, 968, 370),
    )
    yield s.finish(
        "𤪫",
        "王偏、幺を二つ、戈の内に目",
        stone(s, 306),
        *[thread(s, x, 466, x + 243, 809) for x in (307, 694)],
        s.cross(319, 958, 371, 0.61),
        s.part("目", 27746, 353, -79, 612, 320),
        s.stroke("㇂", 605, -74, 970, 836),
        ink(s.stroke("㇒", 616, -69, 924, 277), 6, 4),
        drop(s, 739, 258, 805, 340),
    )
    yield s.finish(
        "𤪬",
        "王偏と二つの目の中央に土、下は八",
        stone(s, 305),
        *[s.part("目", 27746, x, 218, x + 187, 641) for x in (396, 740)],
        *plus(s, 331, 689, 968, 837, 144),
        s.cross(352, 951, 143, 0.48),
        s.part("共", 10923, 367, -73, 926, 116, keep=(0, 1)),
    )


def gifts(s):
    yield s.finish(
        "𤫆",
        "人の下を一と二つずつの交差、玉にする",
        ink(shelter(s, 666, 842), 4, 6),
        s.cross(274, 731, 670, 0.32),
        solid(470, 229, 530, 685),
        box(s, 141, 213, 906, 590),
        ink(s.stroke("㇒", 61, 548, 383, 642), 8, 5),
        drop(s, 636, 551, 963, 643),
        *[q for x in (236, 557) for q in crosses(s, x, 258, x + 194, 513)],
        s.part("玉", 26216, 74, -57, 937, 179),
    )
    yield s.finish(
        "𤫋",
        "王偏に横折れ曲げと珎、下を貝",
        stone(s, 292),
        s.part("⺄", 1360, 303, 386, 973, 834),
        stone_small(s),
        s.part("尔", 15717, 512, 427, 747, 741),
        s.part("貝", 38774, 312, -80, 960, 407),
    )
    yield s.finish(
        "𤫍",
        "横画を渡した二つの王、下に人と金",
        s.part("王", 26218, 585, 471, 934, 697),
        ink(s.part("人", 9779, 44, 283, 969, 557), 3, 5),
        s.cross(65, 944, 725, 0.54),
        s.upright(458, 485, 834),
        s.part("琵", 26466, 57, 476, 415, 694, keep=(2,)),
        *metal(s),
    )


def metal(s):
    a, b, r, p = s.part("金", 41269, 46, -65, 958, 369)
    return [
        [a, b, r, p[:13] + [line(530, 246), line(465, 246)] + p[21:]],
        s.cross(492, 742, 169, 0.32),
    ]


def stone_small(s):
    return s.part("珠", 26327, 307, 448, 493, 714, keep=(1,))


def levels_two(s):
    jade = stone(s, 318)[0]
    jade[3:5] = [line(525, 271), line(523, 282)]
    yield s.finish(
        "𤫘",
        "王偏の右に目と冖。王偏の払いを止の底まで伸ばし、几、匕と夊を置く",
        jade,
        s.cross(341, 961, 776, 0.5),
        flick(s, 605, 682),
        cell(s, 429, 481, 856, 710, (548, 618), stem=55, base=False),
        veil(s, 318, 346, 976, 504),
        s.upright(322, 186, 326, 45),
        s.upright(424, 232, 387, 46),
        s.cross(438, 513, 309, 0.28),
        ink(s.part("几", 11093, 498, 204, 751, 421), 4, 2),
        ink(s.part("匕", 11567, 771, 214, 948, 405), 7, 4),
        ink(crossed(s, 268, -71, 955, 201), 3, 5),
    )

    yield s.finish(
        "𤫧",
        "王偏と二つに分けた草冠、罒と大の払い、下は韭",
        stone(s, 307),
        *paired(s, 335, 938, 692, 838),
        *net(s, 401, 501, 899, 680),
        broad(s, 278, 307, 975, 525),
        s.part("韭", 43817, 331, -54, 961, 309),
    )


def melons(s):
    yield s.finish(
        "𤫰", "瓜の内に弗", melon(s), s.part("弗", 17202, 557, 167, 960, 821)
    )
    yield s.finish(
        "𤬒",
        "瓜の内に人の入る囲い、下は皿",
        melon(s),
        mouth(s, 573, 450, 935, 803),
        people(s, 643, 499, 836, 722),
        s.part("皿", 27671, 568, 151, 962, 419),
    )
    yield s.finish(
        "𤬗",
        "壺と瓜",
        s.part("壺", 13976, 50, -45, 470, 834),
        s.part("瓜", 26766, 491, -75, 967, 817),
    )
    yield s.finish(
        "𤬚",
        "瓜と广、廉の中の横画に代えて短い払い",
        ink(s.part("瓜", 26766, 35, -55, 369, 836), 5, 4),
        s.part("厂", 11750, 386, -74, 957, 747),
        s.upright(623, 695, 846),
        cap(s, 513, 893, 638),
        together(s),
    )


def together(s):
    _, a, p, h, i, j, k = s.glyph("兼", 10937)
    p = [start(68, 671)] + p[3:53] + [END]
    return fit([a, p, h, i, j, k], 500, -77, 972, 532)


def melon(s):
    p = s.part("瓜", 26766, 26, -78, 602, 834)[0]
    return (
        p[:18]
        + [
            line(412, 747),
            curve((424, 125), (512, -28), (886, -78)),
            curve((903, -46), (930, -28), (955, -21)),
            line(963, -6),
            curve((524, 23), (446, 206), (434, 753)),
        ]
        + p[23:]
    )


def gourds(s):
    yield s.finish(
        "𤬡",
        "中に囟のある𦥑、下を一と火とし、右に瓜",
        *[
            fit([q] if q[0][0] == "moveTo" else q, 47 + i, b, 47 + j, t)
            for q, (i, j, b, t) in zip(
                top(s, 400),
                (
                    (0, 134, 400, 820),
                    (357, 480, 400, 826),
                    (150, 344, 399, 764),
                    (202, 279, 713, 844),
                    (219, 293, 499, 651),
                ),
            )
        ],
        s.cross(45, 530, 321, 0.46),
        coal(s, 46, -74, 518, 283),
        s.part("瓜", 26766, 533, -75, 961, 795),
    )
    yield s.finish(
        "𤬣",
        "二つの横画を挿した臼の中央に囟、下を瓠",
        *frame(s),
        s.part("瓠", 26777, 43, -80, 958, 394),
    )


def frame(s):
    a, b = s.glyph("𦥑", 60853)
    return [
        fit([a], 99, 399, 292, 818),
        fit([b], 698, 401, 940, 793),
        *[s.cross(127, 288, y, 0.31) for y in (660,)],
        *[solid(735, y, 875, y + 25) for y in (637,)],
        s.part("囟", 13127, 338, 415, 672, 837),
    ]


def tiles(s):
    yield s.finish(
        "𤬨",
        "瓦を下に延ばし内に凡",
        *floor_tile(s),
        s.part("凡", 11094, 461, 126, 967, 795),
    )
    yield s.finish(
        "𤬫",
        "瓦を下に延ばし内に卂",
        *floor_tile(s),
        s.part("⺄", 1360, 480, 88, 965, 726),
        *plus(s, 453, 336, 777, 622, 46),
    )
    yield s.finish(
        "𤬮",
        "横画と二本の斜線と点、その隣に瓦",
        s.cross(62, 487, 761, 0.62),
        ink(s.stroke("㇒", 133, 400, 330, 773), 7, 4),
        drop(s, 39, 330, 239, 554),
        ink(s.stroke("㇒", 88, 4, 436, 571), 7, 3),
        drop(s, 327, -31, 489, 233),
        s.stroke("㇀", 59, -39, 473, 105),
        tile(s, 507),
    )


def floor_tile(s):
    d, p, h = s.part("瓦", 26794, 48, -74, 553, 834)
    p[6:16] = [
        line(753, -71),
        *shift(s.glyph("瓦", 26794)[1][7:14], -2, -5),
        line(515, -9),
        curve((441, -9), (423, 0), (423, 45)),
    ]
    p[22:26] = shift(p[22:26], -61, 0)
    return [p, h, d]


def tile(s, x=531):
    return s.part("甗", 26917, x, -76, 964, 812, keep=(0, 2, 3))


def pottery(s):
    yield s.finish(
        "𤭩",
        "声に厶を入れ瓦を添える",
        s.part("声", 13965, 32, -80, 493, 841),
        ink(s.part("厶", 11826, 134, -53, 458, 236), 10, 4),
        tile(s, 506),
    )
    yield s.finish("𤭹", "盎と瓦", s.part("盎", 27693, 39, -49, 482, 835), tile(s, 512))
    yield s.finish(
        "𤭺", "罡に瓦を添える", s.part("罡", 31796, 41, -45, 496, 803), tile(s, 506)
    )
    yield s.finish(
        "𤮀",
        "二つの十の下に二つの幺、右に瓦",
        *paired(s, 41, 513, 593, 834),
        *[thread(s, x, -59, x + 216, 573) for x in (53, 281)],
        tile(s, 527),
    )
    yield s.finish(
        "𤮌",
        "瓦を下に延ばし内に接",
        *floor_tile(s),
        s.part("接", 19150, 449, 120, 966, 840),
    )


def boxes(s):
    yield s.finish(
        "𤮎", "絫の隣に瓦", s.part("絫", 30890, 29, -68, 512, 841), tile(s, 515)
    )
    yield s.finish(
        "𤮔",
        "㢴の下に土、右は瓦",
        fit(double_slant(s.glyph), 45, 179, 529, 810),
        s.part("土", 13234, 47, -52, 520, 216),
        tile(s, 526),
    )
    yield s.finish(
        "𤮖",
        "厶と井を囲み右に瓦",
        s.part("匚", 11577, 66, -58, 491, 821),
        ink(s.part("厶", 11826, 141, 473, 475, 741), 16, 12),
        s.part("井", 9713, 145, 84, 486, 452),
        tile(s, 516),
    )


def endings(s):
    yield s.finish(
        "𤮡",
        "分けた草冠、穴と瓦、右は央",
        *paired(s, 47, 517, 688, 836),
        s.part("空", 29278, 43, 374, 520, 704, keep=(1,)),
        s.part("瓦", 26794, 40, -54, 499, 364),
        s.part("央", 14065, 514, -78, 957, 838),
    )
