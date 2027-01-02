"""Stacks of eyes and the enclosures of 目 and 罒."""

from .alternates import END, curve, line, remap, start
from .bends import flick
from .chambers import paired
from .clapping import twin
from .crossed_hands import again, mu
from .crosses import plus
from .effort import horn
from .filaments import thread
from .first_strokes import twins_part
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mansions import house
from .mouths import mouth
from .paired_hundreds import divide
from .partners import net, people
from .pits import knife
from .platters import eye, intersect, side, surround
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .summer import foot as below
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from pairs(s)
    yield from water(s)
    yield from caves(s)
    yield from hillsides(s)
    yield from busy(s)
    yield from tiny(s)
    yield from fingers(s)
    yield from hands(s)
    yield from letters(s)
    yield from small(s)
    yield from twice(s)
    yield from last(s)


def first(s):
    yield s.finish(
        "𥆞",
        "横になった目と縦、下は厂に罒",
        *net(s, 138, 455, 765, 818),
        s.upright(808, 340, 832),
        *cliff(s),
        *net(s, 267, -76, 897, 318),
    )
    yield s.finish(
        "𥆳",
        "上は縦二本に払いと四点を並べ、下は目",
        s.cross(49, 949, 615, 0.64),
        s.part("川", 16653, 58, 368, 385, 838, keep=(0,)),
        s.upright(662, 377, 836),
        *[
            ink(drop(s, x, y, x + 116, y + 134), 7, 5)
            for x, y in ((99, 658), (321, 415), (473, 427), (778, 417))
        ],
        eye(s, 192, -74, 841, 358),
    )
    a, p, q = s.glyph("兩", 10905)
    yield s.finish(
        "𥇑",
        "目偏、兩の二つの縦を冂の上に伸ばす",
        side(s),
        fit([q], 362, -77, 979, 823),
        *[inner(k, x) for x, k in ((475, p), (715, a))],
    )


def inner(k, x):
    p = fit([k], x, 134, x + 136, 703)[0]
    return ink(
        [
            [
                start(x + 48, 664),
                line(x + 8, 664),
                line(x + 11, 642),
                line(x + 50, 642),
                line(x + 50, 557),
            ]
            + p[5:12]
            + [
                line(x + 81, 639),
                curve((x + 98, 643), (x + 111, 650), (x + 118, 659)),
                line(x + 68, 703),
                END,
            ]
        ],
        5,
        1,
    )


def cliff(s):
    return [
        s.part("川", 16653, 42, -68, 222, 422, keep=(0,)),
        solid(173, 363, 854, 392),
    ]


def two(s, x=87, r=928, b=188, t=624, d=0):
    m = (x + r) // 2
    return [eye(s, x, b, m - 94 - d, t), eye(s, m + 88 + d, b, r, t)]


def pairs(s):
    yield s.finish(
        "𥇛",
        "大の左右に目を一つずつ",
        s.cross(48, 958, 676, 0.72),
        divide(s, 48, 963, -76, 839, 263)[1],
        *two(s, 91, 924, 212, 608, 8),
    )
    yield s.finish(
        "𥈜",
        "夫の二本の横画の間に左右の目",
        *divide(s, 44, 952, -73, 808, 274),
        s.cross(54, 948, 707, 0.68),
        *two(s, 95, 929, 366, 659),
    )
    yield s.finish(
        "𥈸",
        "木の左右は二つの目",
        *two(s, 75, 941, 277, 601),
        s.cross(53, 954, 678, 0.76),
        s.upright(464, -80, 837),
        ink(s.stroke("㇒", 59, 8, 499, 276), 6, 6),
        ink(s.stroke("㇏", 514, 42, 957, 275), 3, 5),
    )


def waves(s):
    p, q = s.part("水", 22927, 355, -79, 963, 835)
    a = remap(p, lambda x, y: (x, round(y * 0.70) if y < 780 and x > 670 else y))
    return [a, fit([q], 350, 32, 583, 457)]


def open_arms(s):
    a, p, _, b = s.part("奐", 14110, 341, -77, 972, 837)
    q = p[:8] + [line(831, 569), line(831, 379)] + p[17:]
    return [
        a,
        q,
        b,
        ink(s.stroke("㇓", 510, 342, 617, 580), 6, 3),
        fit([wrap(s, 528, 532)], 669, 356, 802, 581),
    ]


def water(s):
    yield s.finish(
        "𥇫",
        "目に水、上に点と払いと一",
        side(s),
        *waves(s),
        drop(s, 428, 623, 563, 779),
        ink(s.stroke("㇒", 757, 606, 901, 780), 10, 4),
        s.cross(363, 971, 551, 0.54),
    )
    yield s.finish(
        "𥇮",
        "二つの人と刂、下に一と払いと目",
        *[people(s, 66, y, 583, y + 154) for y in (491, 665)],
        knife(s, 619, 492, 925, 837),
        s.cross(55, 951, 398, 0.61),
        ink(s.stroke("㇒", 44, 101, 374, 423), 6, 4),
        eye(s, 297, -76, 850, 323),
    )
    yield s.finish(
        "𥈃",
        "目の右に穴、人、又",
        side(s),
        s.part("穴", 29262, 364, 592, 957, 832, keep=(2,)),
        ink(s.stroke("㇒", 346, 441, 578, 636), 9, 6),
        drop(s, 729, 472, 913, 604),
        shelter(s, 226, 537, 344, 963),
        again(s, 390, -77, 941, 247),
    )
    yield s.finish("𥈉", "目偏と奐、内は左払いと縦を曲げる", side(s), *open_arms(s))
    yield s.finish(
        "𥈚",
        "目に二点しんにょう、内は广と人",
        side(s),
        s.part("辶", 40053, 325, -77, 972, 825),
        fit(house(s), 518, 121, 964, 839),
        ink(s.part("人", 9779, 604, 111, 955, 621), 11, 4),
    )


def caves(s):
    yield s.finish(
        "𥈷",
        "右は目、左は士と冖、下に示に似た三本の縦と払い",
        eye(s, 574, -74, 951, 798),
        *plus(s, 44, 715, 530, 838, 584, 55),
        veil(s, 35, 465, 534, 634),
        s.cross(135, 440, 467, 0.43),
        s.cross(54, 528, 356, 0.48),
        s.upright(257, -74, 378, 58),
        s.part("川", 16653, 56, -18, 205, 287, keep=(0,)),
        s.upright(399, 3, 289, 53),
    )
    yield s.finish(
        "𥈽",
        "塞の下を目に替える",
        s.part("塞", 13713, 45, 330, 958, 836, keep=(0, 1, 3)),
        eye(s, 215, -72, 827, 425),
    )
    for c, b, desc in (("𥉚", -76, ""), ("𥋍", -27, "、下に二横画")):
        yield s.finish(
            c,
            "目偏、払いから中縦と四つの人" + desc,
            side(s),
            cap(s, 351, 927),
            solid(625, b, 684, 761),
            *[
                ink(
                    fit(
                        twins_part(s.glyph),
                        x,
                        y,
                        x + 236,
                        y + (296 if c == "𥉚" else 219),
                    ),
                    4,
                    3,
                )
                for x in (366, 716)
                for y in ((40, 387) if c == "𥉚" else (212, 462))
            ],
            *(
                [s.cross(363, 975, 127, 0.54), s.cross(343, 970, -39, 0.55)]
                if c == "𥋍"
                else []
            ),
        )


def opposed(s):
    return [
        s.cross(347, 955, -41, 0.57),
        s.post(389, 505, 774, 54, True),
        s.bend(422, 536, 373, 774, 56),
        solid(425, 559, 581, 587),
        s.post(389, 171, 422, 54, True),
        solid(412, 392, 548, 422),
        s.bend(409, 534, -22, 225, 54),
        s.post(687, 373, 774, 54, True),
        s.bend(704, 834, 500, 774, 57),
        solid(712, 559, 865, 587),
        s.bend(704, 834, 123, 407, 56),
        s.post(687, -19, 224, 53, True),
        solid(701, 159, 857, 189),
    ]


def hillsides(s):
    yield s.finish("𥉝", "目偏、二組の縦と折れ、下に一", side(s), *opposed(s))
    yield s.finish(
        "𥉱",
        "目偏、大の下に𦥑を置き中央から曲げる",
        side(s),
        ink(s.part("大", 14054, 357, 427, 976, 836), 5, 5),
        *[
            fit([p], x, 48, x + 143, 436)
            for p, x in zip(s.glyph("𦥑", 60853), (436, 720), strict=True)
        ],
        fit([wrap(s, 540, 478)], 632, -63, 957, 524),
    )
    yield s.finish(
        "𥉵",
        "广の中は𣏟と目",
        s.part("靡", 43566, keep=(4,)),
        s.part("靡", 43566, 216, 346, 957, 676, keep=(0, 1, 2, 3, 6, 7)),
        eye(s, 285, -76, 869, 324),
    )


def busy(s):
    yield s.finish(
        "𥊊",
        "目に卉の上部、八と人と十",
        side(s),
        *plus(s, 399, 724, 920, 842, 625, 56),
        *twin(s, 352, 512, 960, 704),
        ink(s.stroke("㇒", 354, 281, 562, 511), 7, 3),
        drop(s, 755, 343, 933, 485),
        shelter(s, 110, 393, 345, 955),
        *plus(s, 409, 81, 907, 239),
    )
    yield s.finish(
        "𥊕",
        "目に人偏と縦、支の下に月",
        side(s),
        ink(s.part("亻", 9780, 349, -68, 506, 830), 6, 4),
        s.upright(508, 40, 709, 52),
        s.part("支", 19889, 590, 290, 974, 836),
        s.part("青", 43532, 659, -75, 923, 320, keep=(0, 1, 2)),
    )
    p = s.glyph("弟", 17219)
    yield s.finish(
        "𥊽",
        "罒に縦と二対の払い、下は弟",
        *net(s, 132, 638, 908, 829),
        s.upright(464, 436, 699),
        *[
            ink(s.stroke("㇒", x - 27, y, 396, y + 77), 6, 7)
            for x, y in ((120, 429), (157, 534))
        ],
        *[drop(s, 577, y, 916, y + 65) for y in (444, 548)],
        fit(p, 57, -77, 956, 414),
    )


def top_horn(s):
    p = horn(s, 349, 465, 805, 837)[0]
    return [
        p[:6]
        + [
            curve((695, 670), (649, 626), (623, 584)),
            line(642, 584),
            curve((695, 605), (751, 659), (776, 705)),
        ]
        + p[9:]
    ]


def tiny(s):
    yield s.finish(
        "𥋀",
        "目偏の右は折れと縦。折れの内外に横画三本ずつ、下に又",
        side(s),
        s.post(427, 550, 794, 55, True),
        s.cross(446, 770, 777, 0.46),
        s.cross(446, 741, 691, 0.43),
        s.cross(443, 759, 600, 0.41),
        s.upright(795, 516, 833),
        s.part("川", 16653, 309, -76, 461, 555, keep=(0,)),
        s.cross(412, 958, 502, 0.44),
        s.bend(524, 815, 259, 448),
        solid(494, 352, 846, 377),
        solid(531, 280, 846, 305),
        ink(s.part("又", 11858, 427, -79, 973, 240), 8, 9),
    )
    yield s.finish(
        "𥋂",
        "目に角の上、三室の口に八と夊",
        side(s),
        *top_horn(s),
        *net(s, 423, 387, 939, 622),
        ink(s.stroke("㇒", 345, 195, 570, 382), 6, 5),
        drop(s, 738, 218, 938, 355),
        below(s, 301, 351, -78, 967),
    )


def fingers(s):
    yield s.finish(
        "𥋚",
        "左右を分けた艹に罒と戈、下を目にする",
        *paired(s, 59, 942, 663, 838),
        *net(s, 138, 472, 880, 661),
        s.part("戛", 18549, 46, 218, 950, 474, keep=(0, 1)),
        eye(s, 186, -78, 837, 197),
    )
    yield s.finish(
        "𥋦",
        "目と广の内に二つの口と厶、下に匕",
        side(s),
        fit(house(s), 333, -72, 963, 836),
        solid(432, 489, 896, 516),
        solid(430, 587, 880, 613),
        s.post(610, 468, 717, 53),
        s.bend(804, 836, 470, 613, 56),
        *[ink(mu(s, x, 227, x + 206, 451), 9, 5) for x in (492, 749)],
        ink(s.part("匕", 11567, 513, -62, 956, 204), 5, 3),
    )


def double(s):
    return [eye(s, x, 496, x + 345, 813) for x in (117, 556)]


def hands(s):
    yield s.finish(
        "𥋬",
        "上下に二つの目と冖、八の右を曲げ下に冂と口",
        *double(s),
        veil(s, 50, 321, 962, 493),
        ink(s.stroke("㇒", 58, 241, 451, 431), 5, 8),
        fit([wrap(s, 558, 419)], 548, 265, 947, 438),
        surround(s, -77, 224, 168, 864),
        mouth(s, 340, -71, 715, 145),
    )
    yield s.finish(
        "𥌗",
        "目に自と冖、左右の払いの下を冂と口に",
        side(s),
        s.part("自", 33151, 447, 489, 912, 834),
        veil(s, 369, 343, 965, 480),
        ink(s.stroke("㇒", 331, 142, 577, 373), 4, 4),
        s.cross(561, 821, 337, 0.39),
        ink(s.stroke("㇏", 730, 192, 965, 352), 6, 7),
        surround(s, -76, 228, 423, 919),
        mouth(s, 575, -62, 792, 147),
    )


def letters(s):
    yield s.finish(
        "𥌝",
        "目偏に𦥑、内に幺、下に火",
        side(s),
        *[
            fit([p], x, 359, x + 144, 814)
            for p, x in zip(s.glyph("𦥑", 60853), (350, 816), strict=True)
        ],
        thread(s, 510, 361, 800, 834),
        s.cross(321, 968, 279, 0.52),
        coal(s, 339, -76, 966, 252),
    )
    yield s.finish(
        "𥌟",
        "上と矢、右は余、下に目",
        s.part("上", 9523, 44, 652, 497, 840),
        s.part("矢", 28139, 42, 283, 470, 652),
        s.part("余", 9994, 479, 280, 957, 837),
        eye(s, 184, -78, 845, 262),
    )
    yield s.finish(
        "𥌪",
        "目偏、夫の左右に小さな目",
        side(s),
        *divide(s, 334, 970, -76, 805, 242),
        s.cross(352, 967, 715, 0.57),
        *two(s, 379, 975, 298, 641),
    )


def small(s):
    yield s.finish(
        "𥌵",
        "廿と口、人と土を左に、右は目と匕",
        *grass(s, 48, 614, 538, 841),
        mouth(s, 128, 361, 481, 586),
        solid(259, 560, 311, 676),
        drop(s, 69, 229, 142, 335),
        ink(s.stroke("㇒", 453, 280, 533, 350), 7, 4),
        shelter(s, 157, 396, 48, 523),
        *plus(s, 91, 83, 504, 212, -30, 58),
        s.stroke("㇀", 47, -73, 547, 54),
        eye(s, 551, 360, 939, 815),
        ink(s.part("匕", 11567, 563, -60, 969, 317), 6, 4),
    )


def twice(s):
    yield s.finish(
        "𥍄",
        "左目の下に光、右の守と目を囲む",
        eye(s, 72, 512, 448, 819),
        s.part("守", 15436, 467, 397, 969, 837),
        s.upright(222, 184, 502),
        drop(s, 71, 267, 165, 419),
        ink(s.stroke("㇒", 335, 267, 471, 435), 7, 5),
        s.cross(35, 482, 176, 0.43),
        ink(s.stroke("㇓", 48, -71, 208, 193), 6, 3),
        fit([wrap(s, 305, 189)], 307, -61, 970, 193),
        eye(s, 537, 54, 892, 348),
    )


def last(s):
    yield s.finish(
        "𥍌",
        "目偏、𦥑の中に縦長の囲いと交差、下に火",
        side(s),
        *[
            fit([p], x, 359, x + 143, 812)
            for x, p in zip((351, 827), s.glyph("𦥑", 60853), strict=True)
        ],
        surround(s, 328, 748, 506, 817),
        solid(543, 374, 760, 402),
        ink(intersect(s, 568, 433, 724, 663), 5, 2),
        fit([flick(s, 662, 738)], 613, 719, 717, 837),
        s.cross(331, 978, 285, 0.44),
        coal(s, 337, -78, 970, 272),
    )
