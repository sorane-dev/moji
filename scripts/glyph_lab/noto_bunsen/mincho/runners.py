"""Running forms and early foot compounds."""

from .alternates import curve, line, remap
from .chambers import paired
from .crossed_hands import again
from .crosses import upper
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import net, people
from .pits import knife, pit
from .platters import surround
from .post_forms import lance, narrow, opening, sloping_head
from .pulses import heart
from .shells import parted, race
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .strides import veil


def runner(s, r=382):
    a, b = race(s)
    return [
        remap(a, lambda x, y: (round(x * r / 455) if x < 460 else x, y)),
        fit([b], 45, 483, r, 833),
    ]


def feet(s, r=420):
    return s.part("路", 39282, 29, -61, r, 810, keep=(3, 4))


from .felt import feathers


def basin(s):
    return [
        s.upright(450, 173, 565),
        s.upright(888, 178, 553),
        solid(485, 225, 921, 254),
        s.upright(657, 172, 787, 55),
        *[people(s, x, 278, x + 112, 539) for x in (527, 747)],
        s.cross(428, 953, 612, 0.53),
        cap(s, 444, 923, 827),
    ]


def ridge(s):
    p = s.glyph("斤", 20069)[0]
    return fit([p[:9] + [line(653, 445)] + p[13:]], 334, -58, 929, 832)


def bite(s, x, b, r):
    return [
        s.cross(x, r, 751, 0.66),
        *surround(s, 189, 706, x + 24, r - 8),
        ink(s.stroke("㇟", x + 119, 268, r - 101, 553), 8, 4),
        s.bend(x + 147, r - 179, 394, 564, 46),
        solid(x + 148, 422, r - 147, 451),
        s.cross(x - 8, r + 19, b, 0.6),
    ]


def wing(s, x, b, r, t):
    m = (x + r) // 2
    return [
        ink(s.part("刀", 11138, m, b, r, t), 10, 5),
        s.upright(x + 105, b + 17, t + 5, 55),
        *[
            ink(s.stroke("㇒", x, y, m - 22, y + 83), 6, 9)
            for y in (b + 56, b + 142, b + 228)
        ],
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧻧",
        "走に广と干",
        *runner(s, 398),
        s.part("广", 16900, 440, 81, 961, 837),
        s.part("干", 16877, 537, 63, 957, 610),
    )
    yield s.finish(
        "𧻺", "走に狂", *runner(s, 396), s.part("狂", 25882, 420, 91, 966, 813)
    )
    yield s.finish(
        "𧼉", "走の内に横二画と冂の内の折れ", *race(s), *bite(s, 442, 118, 951)
    )
    yield s.finish(
        "𧼟",
        "走の内に阝と百",
        *runner(s, 392),
        ink(s.part("阝", 42920, 431, 63, 646, 819), 3, 1),
        s.part("百", 27573, 668, 84, 968, 817),
    )
    yield s.finish(
        "𧼱",
        "走の内に复",
        *runner(s, 404),
        ink(s.part("复", 14008, 368, 92, 957, 838), 4, 2),
    )
    yield s.finish("𧼶", "走の内に撇と両の内の人二つ", *runner(s, 411), *basin(s))
    yield s.finish(
        "𧽁",
        "走に契の上と廾",
        *runner(s),
        *wing(s, 386, 488, 926, 818),
        s.part("廾", 17158, 375, 77, 976, 433),
    )
    yield s.finish(
        "𧽓",
        "走に十と口、欠",
        *runner(s, 390),
        s.upright(513, 496, 834),
        s.cross(417, 701, 663, 0.56),
        s.cross(408, 660, 482, 0.46),
        mouth(s, 409, 127, 685, 407),
        ink(s.part("欠", 22445, 671, 78, 966, 822), 7, 2),
    )
    yield s.finish(
        "𧽔",
        "走に宀と石、又",
        *runner(s, 354),
        s.part("字", 15348, 351, 619, 966, 836, keep=(1,)),
        stone(s, 381, 107, 628, 564),
        again(s, 652, 84, 963, 564),
    )
    yield s.finish(
        "𧽯", "走に斬", *runner(s, 351), s.part("斬", 20078, 358, 73, 968, 831)
    )
    yield s.finish(
        "𧽳",
        "走に竹の左と一、隹",
        *runner(s, 370),
        s.part("𠂉", 59413, 369, 598, 929, 837),
        s.cross(369, 950, 577, 0.52),
        s.part("隹", 43176, 350, 78, 948, 632),
    )
    yield s.finish(
        "𧽴",
        "走に广と咅",
        *runner(s, 398),
        s.part("广", 16900, 401, 91, 949, 837),
        s.part("咅", 12129, 502, 71, 960, 634),
    )
    yield s.finish(
        "𧽹",
        "走の中は草冠の横をつないだ萠。月の中はどちらも二点",
        *runner(s, 357),
        s.part("萠", 34363, 341, 103, 958, 837),
    )

    yield s.finish(
        "𧾁",
        "走に撇二画と人に非",
        *runner(s, 381),
        cap(s, 427, 890, 832),
        s.cross(367, 929, 652, 0.6),
        *out(s, 401, 491, 952, 739),
        s.part("非", 43557, 421, 76, 925, 476),
    )
    yield s.finish(
        "𧾂",
        "走に車と戈",
        *runner(s, 341),
        s.part("車", 39684, 343, 74, 663, 840),
        ink(s.part("戈", 18525, 665, 88, 968, 819), 5, 1),
    )
    yield s.finish(
        "𧾇",
        "走に覀と一、令",
        *runner(s, 381),
        s.part("覀", 37276, 391, 549, 965, 820),
        s.cross(391, 958, 465, 0.56),
        ink(s.part("亼", 9781, 378, 316, 964, 511), 8, 6),
        s.stroke("㇇", 584, 133, 845, 274),
        solid(478, 244, 657, 266),
        drop(s, 558, 69, 770, 173),
    )
    yield s.finish(
        "𧾈",
        "走に目と罒と万",
        *runner(s, 374),
        *surround(s, 626, 831, 472, 893),
        *[s.cross(554, 794, y, 0.38) for y in (648, 702)],
        *net(s, 383, 437, 953, 609),
        s.part("万", 9520, 387, 81, 944, 418),
    )
    yield s.finish(
        "𧾔",
        "走に戊の中の二と口、心",
        *runner(s, 371),
        s.part("戚", 18548, 363, 81, 966, 841, keep=(3, 4)),
        s.cross(529, 672, 539, 0.42),
        mouth(s, 529, 355, 676, 494),
        ink(heart(s, 301, 510, 698, 139), 6, 3),
    )
    yield s.finish(
        "𧾜", "三つの走を並べる", *[v for x in (44, 352, 663) for v in short_race(s, x)]
    )
    yield s.finish(
        "𧾞",
        "走に大と口と戈。王の頭は水平、下は右上がり",
        *runner(s, 344),
        sloping_head(s, 395, 682, 674, 843),
        opening(s, 425, 397, 673, 564),
        narrow(s, 384, 126, 682, 370, False),
        lance(s, 376, 61, 976, 837),
    )
    yield s.finish(
        "𧾠",
        "走に宀の下の儿、余と又",
        *runner(s, 329),
        s.part("字", 15348, 362, 614, 956, 842, keep=(1,)),
        *parted(s, 378, 526, 939, 691),
        s.part("余", 9994, 353, 71, 644, 520),
        again(s, 662, 96, 957, 465),
    )
    yield s.finish(
        "𧾩",
        "走に卜と冖、谷と又",
        *runner(s, 345),
        *upper(s, 523, 664, 717, 841),
        veil(s, 369, 584, 699, 704),
        ink(s.part("谷", 38595, 346, 79, 696, 594), 6, 4),
        again(s, 708, 86, 971, 707),
    )
    yield s.finish(
        "𧾫",
        "走に自と冖。儿の下は冂の中に二縦",
        *runner(s, 355),
        s.part("自", 33151, 471, 516, 876, 835),
        veil(s, 360, 388, 966, 505),
        *parted(s, 397, 338, 923, 473),
        s.part("冂", 10946, 453, 79, 906, 317),
        *surround(s, 137, 249, 564, 803),
    )

    yield s.finish(
        "𧾬",
        "走に林と月、卜と又",
        *runner(s, 335),
        ink(s.part("林", 20875, 359, 502, 671, 838), 5, 4),
        s.part("月", 20657, 389, 68, 671, 464),
        *upper(s, 776, 522, 972, 842),
        again(s, 675, 88, 971, 567),
    )
    yield s.finish(
        "𧾯",
        "走の中に草と魚と刂",
        *runner(s, 337),
        *paired(s, 349, 960, 658, 841),
        ink(s.part("魚", 45488, 344, 68, 724, 644), 4, 1),
        knife(s, 749, 64, 945, 669),
    )
    yield s.finish(
        "𧾰",
        "走に羽の下に異",
        *runner(s, 380),
        feathers(s, 409, 573, 930, 822),
        s.part("異", 27054, 379, 63, 968, 558),
    )
    yield s.finish(
        "𧾳",
        "走に二つの丰を凵に収めて豆",
        *runner(s, 369),
        pit(s, 392, 924, 791, 513),
        *[ink(s.part("丰", 9576, x, 552, x + 146, 837), 5, 4) for x in (488, 679)],
        s.part("豆", 38628, 388, 84, 953, 488),
    )
    yield s.finish(
        "𧾴",
        "走の右に興の上と火",
        *runner(s, 383),
        s.part("𦥑", 60853, 391, 366, 552, 839, keep=(0,)),
        s.part("𦥑", 60853, 807, 377, 952, 793, keep=(1,)),
        ink(s.part("囟", 13127, 566, 410, 788, 826), 4, 3),
        s.cross(376, 968, 353, 0.57),
        ink(s.part("火", 24711, 396, 80, 959, 331), 7, 7),
    )
    yield s.finish(
        "𧾶",
        "走に禸の上部と二つの虫",
        *runner(s, 349),
        *[cap(s, 392, 908, y) for y in (847, 536)],
        s.part("田", 26957, 424, 542, 898, 779),
        drop(s, 811, 399, 963, 493),
        *[ink(s.part("虫", 35789, x, 81, x + 278, 384), 3, 4) for x in (370, 665)],
    )
    yield s.finish(
        "𧿗",
        "彳の縦を鉤にして右点、足を並べる",
        s.part("後", 17425, 53, 553, 372, 834, keep=(0,)),
        ink(s.stroke("㇒", 40, 237, 408, 667), 6, 4),
        s.stroke("㇚", 58, -76, 278, 541),
        drop(s, 303, 173, 443, 323),
        s.part("足", 39197, 362, -67, 967, 811),
    )
    yield s.finish(
        "𨀇",
        "足偏の右の弓の内の人",
        feet(s, 399),
        s.bend(449, 866, 472, 822),
        solid(530, 506, 886, 536),
        ink(s.stroke("㇓", 435, 337, 586, 566), 9, 5),
        s.stroke("㇆", 491, -71, 957, 394),
        people(s, 457, -29, 837, 333),
    )
    yield s.finish(
        "𨀔",
        "足偏に曲の中を縦と鉤にする",
        feet(s, 371),
        s.part("月", 20657, 379, -73, 903, 822),
        solid(663, 310, 725, 780),
        s.cross(385, 968, 304, 0.69),
    )
    yield s.finish(
        "𨀩",
        "足偏に門構えの上の人",
        feet(s, 369),
        s.part("冂", 10946, 382, -76, 961, 418),
        *surround(s, 378, 832, 462, 900),
        people(s, 549, 458, 806, 738),
    )
    yield s.finish(
        "𨀭",
        "足偏と斤に二つの縦脚",
        feet(s, 376),
        ridge(s),
        s.upright(620, 344, 664),
        ink(s.stroke("㇓", 389, -59, 632, 397), 9, 4),
        s.stroke("㇟", 779, -48, 963, 410),
        solid(566, 364, 824, 393),
    )
    yield s.finish(
        "𨁓",
        "足に撇、左に上の縦、右に匕二つ",
        feet(s, 348),
        cap(s, 421, 913, 832),
        solid(615, 220, 681, 757),
        s.cross(416, 627, 432, 0.57),
        s.upright(477, 194, 621),
        s.stroke("㇀", 340, 110, 651, 250),
        s.stroke("㇟", 615, -46, 970, 331),
        s.stroke("㇟", 747, 290, 951, 659),
        ink(s.stroke("㇒", 775, 486, 953, 625), 7, 5),
    )
    yield s.finish(
        "𨁕",
        "足と二つの縦、右側に三つの点",
        feet(s, 340),
        ink(s.stroke("㇔", 345, 426, 457, 646), 12, 5),
        ink(s.stroke("㇓", 272, -71, 573, 833), 9, 4),
        s.upright(739, -77, 836),
        s.cross(363, 967, 369),
        *[
            ink(s.stroke("㇔", x, y, x + 117, y + 167), 12, 6)
            for x, y in ((526, 156), (586, -31), (837, 7))
        ],
    )


def stone(s, x, b, r, t):
    return s.part("石", 28171, x, b, r, t)


def short_race(s, x):
    a, b = race(s)
    return [
        fit([b], x, 473, x + 269, 823),
        fit(
            [
                a[:9]
                + [
                    curve((176, 72), (246, -8), (391, -48)),
                    line(455, 20),
                    curve((370, 33), (314, 61), (293, 94)),
                ]
                + a[15:]
            ],
            x - 18,
            -57,
            x + 279,
            446,
        ),
    ]
