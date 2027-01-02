"""Cliffs turned inward and short-tailed birds."""

from .alternates import line
from .boars import parade
from .compact import cell
from .doors import hill, plain, stack
from .felt import feathers
from .fragments import fit, solid
from .groves import grass
from .jade import bar
from .lips import drop
from .metals import facing
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .pits import pit
from .pulses import heart
from .rank_strokes import dotted
from .roots import wrap
from .shells import parted
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .strides import veil
from .summer import foot as late
from .towns import slope


def bird(s, x=416):
    return s.part("錐", 41752, x, -76, 967, 839, keep=(2, 3, 4, 5))


def flight(s, t=523, x=45, r=945, b=-76):
    return s.part("隹", 43176, x, b, r, t)


def surround_both(s):
    return [stack(s, 60, -71, 294, 833), plain(s, 715, -71, 950, 832)]


def pole(s, end, extra=False):
    return [
        cap(s, 382, 934, 837),
        s.upright(620, end, 772),
        *parade(s, 348, 50 if not extra else 179, 957, 704, 53),
    ]


def branches(s, x, b, r, t):
    return [
        s.part("山", 15875, x + 14, t - 122, r - 6, t),
        ink(shelter(s, b + 121, t - 96, x, r), 2, 2),
        *parted(s, x + 19, b, r - 14, b + 121),
    ]


def raised(s):
    return [
        s.cross(315, 693, 695, 0.46),
        s.upright(382, 534, 834, 49),
        s.upright(569, 534, 830, 49),
        solid(393, 542, 584, 569),
    ]


def trunk(s, x, b, r, t):
    return [
        ink(shelter(s, b + 88, t, x, r), 5, 2),
        s.upright((x + r) // 2 - 21, b, t - 98, 45),
    ]


def crown(s, x, b, r, t):
    return s.part("士", 13958, x, b, r, t)


def grain(s):
    return [
        pit(s, 435, 919, 814, 628),
        s.cross(389, 966, 524, 0.48),
        s.upright(651, 533, 839),
        *parted(s, 400, 349, 952, 548),
        late(s, 347, 383, -77, 966),
    ]


def beam(s, x, r, left):
    tail = (
        people(s, x + 101, -65, r, 241)
        if left
        else ink(s.part("人", 9779, x + 95, -65, r, 252), 5, 2)
    )
    return [
        cap(s, x + 25, r, 836),
        ink(s.stroke("㇓", x, -73, x + 79, 762), 10, 2),
        s.post(x + 124, 433, 719, 47),
        s.cross(x + 149, r, 610, 0.38),
        s.bend(x + 64, r - 57, 392, 483, 37),
        ink(s.stroke("㇟", x + 145, 273, r, 460), 5, 3),
        ink(s.stroke("㇓", x + 45, -73, x + 110, 493), 6, 2),
        tail,
    ]


def top(s):
    return [
        s.cross(42, 929, 726, 0.61),
        s.upright(269, 541, 835),
        s.upright(650, 545, 835),
        s.cross(47, 957, 567, 0.59),
        ink(s.stroke("㇒", 49, 373, 362, 585), 7, 6),
        ink(s.stroke("㇏", 615, 395, 966, 589), 7, 5),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨼭",
        "こざとに宀、井の下の払いに巳",
        hill(s, 348),
        s.part("宀", 15418, 368, 669, 949, 839),
        *[s.cross(364, 963, y, 0.51) for y in (617, 505, 393)],
        s.post(519, 412, 709, 56),
        s.post(729, 411, 703, 56),
        ink(s.stroke("㇒", 329, 184, 585, 446), 6, 3),
        s.stroke("㇏", 730, 201, 964, 427),
        s.part("巳", 16686, 463, -55, 943, 316),
    )
    yield s.finish(
        "𨽖",
        "こざとに亠、馬と衣の下",
        hill(s, 361),
        bar(s, 364, 715, 955, 838),
        s.part("馬", 44660, 404, 179, 949, 688),
        s.part("𧘇", 61028, 329, -73, 967, 194),
    )
    yield s.finish(
        "𨿂",
        "人偏に壬と隹",
        ink(s.part("亻", 9780, 33, -75, 209, 830), 5, 3),
        cap(s, 226, 512, 808),
        s.post(302, 88, 738),
        s.cross(191, 478, 469, 0.45),
        slope(s, 202, 7, 480, 167),
        bird(s, 453),
    )
    yield s.finish(
        "𨻉",
        "こざとと向き合う鉤二つ",
        hill(s, 361),
        *facing(s),
        s.cross(365, 968, -38, 0.56),
    )
    yield s.finish("𨻌", "こざとの右に撇、四つの人と縦", hill(s, 348), *pole(s, -78))
    yield s.finish(
        "𨻪", "左は阜の上、右は山と儿と夊", stack(s, 81, -76, 388, 829), *grain(s)
    )
    yield s.finish(
        "𨻯",
        "こざとと三つの短い横、下に豆の下半分",
        hill(s),
        s.post(448, 388, 830),
        *[s.cross(466, 888, y, 0.54) for y in (772, 635, 511)],
        s.cross(356, 972, 389, 0.6),
        mouth(s, 464, 127, 862, 362),
        ink(s.part("丷", 9587, 497, -12, 822, 124), 5, 3),
        s.cross(370, 963, -47, 0.54),
    )
    yield s.finish(
        "𨻰",
        "こざとと木の中の臼",
        hill(s, 356),
        s.cross(338, 963, 671, 0.64),
        s.upright(627, -74, 842),
        s.part("臾", 33189, 388, 290, 928, 600, keep=(1, 2)),
        ink(s.stroke("㇒", 318, 13, 680, 335), 8, 4),
        ink(s.stroke("㇏", 651, 39, 963, 341), 7, 3),
    )
    yield s.finish(
        "𨻿",
        "左は阜の上、右は習",
        stack(s, 74, -79, 376, 824),
        feathers(s, 377, 389, 951, 799),
        s.part("白", 27572, 434, -71, 901, 394),
    )
    yield s.finish(
        "𨼆",
        "こざとと二縦、右側が下まで折れた三横、心",
        hill(s, 354),
        s.post(446, 537, 782),
        s.upright(662, 541, 841),
        s.cross(691, 904, 692, 0.51),
        s.bend(349, 816, 291, 548, 57),
        s.cross(317, 969, 419, 0.61),
        solid(377, 306, 829, 332),
        ink(heart(s, 263, 337, 946, -66), 4, 3),
    )
    (left,) = s.part("几", 11093, 338, -73, 684, 335)
    # The left leg turns up to the right, without a second hook.
    left = left[:7] + [
        line(539, 22),
        line(486, 7),
        line(511, -58),
        line(690, 54),
        line(684, 71),
        line(596, 41),
        *left[19:],
    ]
    yield s.finish(
        "𨼘",
        "阜偏。目の下辺と冖を共有。左の几の右脚は次の几へはね上げる",
        hill(s),
        s.cross(371, 963, 760, 0.58),
        ink(s.stroke("㇒", 575, 659, 688, 777), 12, 3),
        cell(s, 471, 398, 841, 679, (479, 568), base=False),
        ink(veil(s, 337, 261, 957, 464), 6, 1),
        left,
        ink(s.part("几", 11093, 630, -67, 961, 331), 4, 2),
    )

    yield s.finish(
        "𨼦",
        "こざとの右は四つの人、撇と中縦の下を二横",
        hill(s, 365),
        *pole(s, -24, True),
        s.cross(425, 895, 121, 0.59),
        s.cross(368, 968, -45, 0.55),
    )
    yield s.finish("𨼱", "向かい合う阜の上部、中央に夬", *surround_both(s), *broken(s))
    yield s.finish(
        "𨽄",
        "向かい合う阜の上部、中央に吏",
        *surround_both(s),
        ink(s.part("吏", 11951, 307, -77, 702, 839), 3, 2),
    )
    yield s.finish(
        "𨽐",
        "こざとに士と儿、その下は先が二つ",
        hill(s, 344),
        crown(s, 364, 628, 951, 839),
        *parted(s, 365, 464, 965, 673),
        *[ink(s.part("先", 10853, x, -78, x + 299, 451), 3, 3) for x in (340, 654)],
    )
    yield s.finish(
        "𨽑",
        "こざと、上は撇と二点、下は易と彡",
        hill(s, 343),
        cap(s, 376, 935, 837),
        drop(s, 594, 616, 713, 741),
        drop(s, 833, 584, 965, 741),
        ink(s.stroke("㇓", 353, 500, 461, 762), 9, 5),
        ink(s.part("易", 20266, 359, -74, 746, 582), 5, 1),
        ink(s.part("彡", 17356, 727, -67, 963, 576), 7, 3),
    )
    yield s.finish(
        "𨽝",
        "向かい合う阜、間に廿と月を重ねた形",
        *surround_both(s),
        *raised(s),
        box(s, 356, -76, 651, 463),
        s.cross(312, 701, 301, 0.42),
        s.cross(306, 701, 111, 0.41),
        s.upright(465, -67, 529, 51),
    )
    yield s.finish(
        "𨽡",
        "向かい合う阜、間に八と豕。右下は点",
        *surround_both(s),
        dotted(s, 303, -77, 707, 837, 9, 0),
    )
    yield s.finish(
        "𨽫",
        "阜と山、八の下に二組の山と八",
        s.part("阜", 42919, 26, -78, 372, 837),
        s.part("山", 15875, 412, 622, 929, 834),
        s.cross(396, 937, 538, 0.51),
        solid(638, 561, 686, 719),
        ink(s.part("八", 10910, 388, 387, 948, 507), 11, 5),
        *[
            p
            for x in (357, 667)
            for p in (
                s.part("山", 15875, x, 112, x + 259, 397),
                s.cross(x - 28, x + 282, 82, 0.4),
                ink(s.part("八", 10910, x, -70, x + 262, 63), 10, 4),
            )
        ],
    )
    yield s.finish(
        "𨽬",
        "こざとに大の下に二つの廿、林",
        hill(s, 353),
        broad(s, 527, 347, 959, 835),
        *[p for x in (351, 653) for p in grass(s, x, 287, x + 315, 589)],
        ink(s.part("林", 20875, 339, -78, 948, 263), 4, 4),
    )
    yield s.finish(
        "𨽯",
        "こざとの右に撇を冠した虎を二つ",
        hill(s, 304),
        *beam(s, 306, 625, True),
        *beam(s, 632, 960, False),
    )
    yield s.finish(
        "𨽰",
        "こざとに山、人、儿の組を三つ",
        hill(s, 325),
        *branches(s, 345, 444, 957, 833),
        *branches(s, 314, -68, 636, 409),
        *branches(s, 628, -65, 967, 409),
    )
    yield s.finish(
        "𨽴",
        "向かい合う阜、間に廿と横、四つの傘と縦",
        *surround_both(s),
        *raised(s),
        s.cross(296, 711, 464, 0.42),
        *[
            p
            for x in (300, 510)
            for y in (-68, 191)
            for p in trunk(s, x, y, x + 193, y + 236)
        ],
    )
    yield s.finish(
        "𨽵",
        "向かい合う阜の間に㸂。豕の上は八、しんにょうは二点",
        *surround_both(s),
        ink(s.part("遂", 62796, 304, 301, 705, 837, variant=2), 8, 2),
        ink(s.part("㸂", 5215, 296, -77, 702, 260, keep=(0, 2)), 7, 0),
    )
    yield s.finish(
        "𨾁",
        "入の下に上と示、隷の右半分",
        s.part("入", 10898, 29, 537, 963, 816),
        ink(s.part("上", 9523, 49, 374, 402, 539), 4, 3),
        ink(s.part("示", 28686, 32, -78, 411, 350), 4, 3),
        s.part("隷", 43172, 405, -77, 961, 555, keep=(1, 3, 5, 6, 7)),
    )
    yield s.finish(
        "𨾗",
        "左を長くした隹と折れの下に大",
        flight(s, 834, 160, 938, 301),
        s.post(81, 212, 681),
        s.bend(117, 769, 112, 258, 61),
        ink(s.part("大", 14054, 51, -73, 949, 268), 6, 5),
    )
    yield s.finish(
        "𨾮",
        "大に二点、隹",
        ink(s.part("大", 14054, 35, 467, 953, 831), 5, 5),
        drop(s, 56, 508, 272, 655),
        ink(s.stroke("㇒", 738, 566, 897, 686), 11, 4),
        flight(s, 586),
    )
    yield s.finish(
        "𨿁",
        "二点、撇と丂を添えた隹",
        ink(s.stroke("㇓", 34, 423, 167, 777), 9, 3),
        cap(s, 100, 524, 836),
        drop(s, 213, 514, 318, 680),
        drop(s, 342, 554, 476, 714),
        ink(s.part("丂", 9513, 62, -70, 476, 437), 4, 4),
        ink(s.stroke("㇓", 141, 277, 255, 501), 6, 4),
        bird(s, 464),
    )
    yield s.finish(
        "𨿳",
        "爿の向こうに人偏と隹",
        s.part("爿", 25663, 25, -76, 277, 814),
        s.cross(247, 949, 767, 0.61),
        s.part("亻", 9780, 254, -78, 507, 728),
        flight(s, 703, 455, 961),
    )
    yield s.finish(
        "𩀸",
        "堯の脚を伸ばして上に隹",
        s.part("堯", 13636, 45, 357, 545, 837, keep=(1, 2, 3)),
        s.cross(48, 541, 289, 0.47),
        ink(s.stroke("㇒", 38, -78, 252, 361), 8, 4),
        wrap(s, 326, 349),
        flight(s, 776, 501, 938, 78),
    )
    yield s.finish(
        "𩁂",
        "共の上に二つの口、下に隹",
        *top(s),
        *[mouth(s, x, 351, x + 213, 507) for x in (250, 534)],
        flight(s, 357),
    )
    yield s.finish(
        "𩁅",
        "四つの人を貫く縦と撇、右は隹",
        cap(s, 54, 552, 832),
        s.upright(265, 42, 733),
        *parade(s, 24, 157, 546, 688, 41),
        s.cross(44, 508, 123, 0.52),
        slope(s, 44, -47, 535, 100),
        bird(s, 524),
    )


def broken(s):
    a, p = s.glyph("夬", 14062)
    return [
        fit([a, p[:12] + [line(537, 344)] + p[17:]], 314, -74, 692, 830),
        drop(s, 490, 56, 677, 349),
    ]
