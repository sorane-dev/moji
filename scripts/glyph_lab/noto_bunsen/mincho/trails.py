"""Walking forms with two dots or three slanting strokes."""

from .alternates import remap
from .boars import curved_hook
from .claws import claws
from .crossed_hands import again
from .crosses import plus, upper
from .fragments import fit, solid
from .granaries import cross_piece
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .pits import knife, pit
from .quills import prongs
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .sprouts import shelter
from .summer import foot as late
from .sunshine import sun
from .wagons import cart, road, slope


def move(s):
    return s.part("辿", 40077, keep=(0, 1, 3))


def single(s):
    return s.part("近", 40123, keep=(0, 2))


def passer(s, x=343):
    return ink(s.part("亻", 9780, x, 57, x + 193, 832), 9, 3)


def foot_step(s, x=382):
    return [*road(s), passer(s, x)]


def flare(s, x=531):
    return [
        ink(s.part("火", 24711, x, 431, 954, 826), 7, 4),
        s.post(x + 41, 133, 396, 53),
        s.stroke("㇀", x + 4, 138, x + 211, 261),
        ink(s.stroke("㇓", x + 15, 44, x + 197, 414), 7, 4),
        again(s, x + 161, 59, 947, 411),
    ]


def rays(s, x, b, r, t):
    return [
        ink(s.part("𡿨", 59942, u, b, u + (r - x) // 3 - 29, t), 12, 5)
        for u in range(x, r - 6, (r - x) // 3)
    ]


def panels(s, x, b, r, t):
    d = (r - x) // 2
    return [
        s.post(x, b, t),
        curved_hook(s, x + 24, b, r, t),
        s.upright(x + d - 27, b - 23, t + 253, 58),
        *[
            v
            for u in (x + 68, x + d + 51)
            for y in (b + 109, b + 269)
            for v in cross_piece(s, u, y, u + d - 129, y + 121)
        ],
    ]


def quarter(s):
    p = s.glyph("犬", 25855)[1]
    return fit(
        [remap(p, lambda x, y: (x, y if y < 100 or y > 700 else y + 71))],
        312,
        98,
        952,
        831,
    )


def twin(s):
    return [
        s.upright(368, 319, 732),
        solid(402, 337, 622, 365),
        s.upright(469, 88, 841),
        s.upright(592, 292, 721, 54),
        s.upright(684, 298, 730, 48),
        s.upright(879, 321, 718, 49),
        solid(696, 339, 907, 366),
        remap(
            s.stroke("㇟", 780, 92, 977, 819),
            lambda x, y: (x, round(94 + (y - 94) * 0.66) if x > 865 else y),
        ),
    ]


def direction(s):
    return [
        s.bend(399, 824, 483, 741, 55),
        s.cross(350, 964, 605, 0.6),
        solid(415, 508, 847, 533),
        s.cross(333, 944, 409, 0.58),
        s.upright(643, 68, 840),
        *[ink(s.stroke("㇒", 350, y, 609, y + 97), 7, 8) for y in (79, 181, 292)],
    ]


def corner(s):
    return [
        s.post(374, 91, 577),
        curved_hook(s, 412, 56, 877, 574),
        s.upright(608, 75, 839, 62),
        s.cross(306, 955, 710, 0.64),
        solid(413, 398, 883, 421),
        solid(404, 264, 878, 292),
        drop(s, 724, 574, 927, 679),
        ink(s.stroke("㇒", 301, 588, 536, 697), 7, 6),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨑽",
        "二点の辶に丮",
        move(s),
        s.part("⺄", 1360, 389, 105, 956, 807),
        s.upright(512, 91, 689),
        s.cross(341, 716, 355, 0.6),
        s.cross(359, 713, 545, 0.61),
    )
    yield s.finish(
        "𨑿",
        "二点の辶に山と十",
        move(s),
        pit(s, 374, 916, 549, 96),
        *plus(s, 342, 671, 955, 834, 157),
    )
    yield s.finish(
        "𨒁",
        "二点の辶に二つの几",
        move(s),
        *[ink(s.part("几", 11093, x, 86, x + 308, 828), 9, 3) for x in (306, 650)],
    )
    yield s.finish(
        "𨒎",
        "二点の辶に匚と二",
        move(s),
        s.post(393, 93, 816),
        *[s.cross(431, 950, y, 0.67) for y in (171, 362, 550, 738)],
    )
    yield s.finish(
        "𨒏",
        "二点の辶に縦と横、下の左右の点",
        move(s),
        quarter(s),
        drop(s, 354, 391, 501, 561),
        ink(s.stroke("㇒", 700, 393, 892, 545), 8, 4),
    )
    yield s.finish(
        "𨒠",
        "彡と止の右に山に木の下半分",
        slope(s),
        s.upright(211, 111, 453),
        s.cross(239, 452, 266, 0.52),
        s.post(79, 54, 321, 58),
        s.stroke("㇀", 41, -55, 445, 83),
        pit(s, 471, 923, 717, 416),
        s.upright(638, -67, 837),
        *out(s, 425, -14, 960, 484),
    )
    yield s.finish(
        "𨒢",
        "二点の辶に撇の重なりと縦",
        move(s),
        drop(s, 350, 472, 557, 668),
        ink(s.stroke("㇒", 423, 543, 719, 824), 6, 5),
        ink(s.stroke("㇒", 325, 196, 877, 714), 3, 2),
        s.upright(583, 65, 405),
        drop(s, 657, 162, 944, 408),
        ink(s.stroke("㇒", 731, 357, 949, 567), 6, 4),
    )
    yield s.finish("𨒯", "二点の辶に縦二つと二つの凵", move(s), *twin(s))
    yield s.finish(
        "𨒼", "三つの撇と走の下部に艮", *road(s), s.part("艮", 33452, 447, 86, 959, 837)
    )
    yield s.finish(
        "𨓃",
        "二点の辶に撇と横、鉤と四点",
        move(s),
        s.cross(450, 942, 684, 0.66),
        ink(s.stroke("㇓", 397, 485, 518, 818), 10, 3),
        s.stroke("㇆", 402, 75, 971, 552),
        ink(s.part("鳥", 46081, 349, 183, 817, 420, keep=(0, 1, 2, 3)), 4, 4),
    )
    yield s.finish(
        "𨓄",
        "二点の辶に三つの十",
        move(s),
        *plus(s, 318, 636, 966, 831, 72),
        *[v for x in (302, 718) for v in plus(s, x, 399, x + 225, 577, 101, 56)],
    )
    yield s.finish(
        "𨓶",
        "三つの撇と走の下にヨの下の一と火",
        *road(s),
        *prongs(s, 466, 572, 906, 819),
        s.cross(424, 959, 490, 0.66),
        ink(s.part("火", 24711, 423, 86, 963, 451), 7, 5),
    )
    yield s.finish("𨓸", "二点の辶に木と用", move(s), *corner(s))
    yield s.finish(
        "𨔃",
        "二点の辶に亻と口、三つの折れ",
        move(s),
        passer(s, 277),
        mouth(s, 509, 480, 932, 824),
        *rays(s, 504, 94, 978, 411),
    )
    yield s.finish(
        "𨔄",
        "二点の辶に撇と重ねた巾",
        move(s),
        ink(s.stroke("㇓", 314, 86, 478, 764), 10, 4),
        cap(s, 379, 904, 827),
        s.cross(388, 959, 611, 0.6),
        *[s.part("冂", 10946, 504, y, 912, y + 188) for y in (109, 375)],
        s.upright(648, 68, 635),
    )
    yield s.finish(
        "𨔖",
        "二点の辶に卜の下に同",
        move(s),
        *upper(s, 586, 550, 932, 835),
        s.part("同", 11947, 347, 61, 946, 600),
    )
    yield s.finish(
        "𨔜",
        "二点の辶に三つの折れ、コと刂",
        move(s),
        *rays(s, 320, 534, 738, 837),
        s.upright(357, 66, 517),
        curved_hook(s, 386, 67, 672, 520),
        s.cross(464, 594, 326, 0.42),
        knife(s, 739, 77, 946, 823),
    )
    yield s.finish("𨔥", "二点の辶に聿の縦、左下の三つの撇", move(s), *direction(s))
    yield s.finish(
        "𨔪",
        "二点のしんにょう。勹の中に車",
        move(s),
        s.part("勹", 11526, 268, 83, 962, 843),
        *[
            remap(p, lambda x, y: (x + 77 if x < 390 and y > 520 else x, y))
            for p in ink(cart(s, 343, 176, 799, 648), 3, 3)
        ],
    )
    yield s.finish(
        "𨔬",
        "二点の辶に左右に交差する払い、下に干",
        move(s),
        s.cross(311, 952, 719, 0.57),
        *[v for x in (331, 651) for v in cross_piece(s, x, 493, x + 268, 788)],
        s.cross(350, 931, 430, 0.57),
        s.part("干", 16877, 328, 78, 947, 391),
    )
    yield s.finish(
        "𨕏",
        "二点の辶に大と西",
        move(s),
        broad(s, 535, 329, 960, 838),
        s.part("西", 37274, 354, 63, 932, 510),
    )
    yield s.finish(
        "𨕙",
        "一点の辶に自、二本の横と力と折れ",
        single(s),
        s.part("自", 33151, 389, 417, 837, 834),
        solid(389, 290, 442, 449),
        s.cross(417, 925, 376, 0.58),
        s.stroke("㇆", 399, 59, 945, 324),
        ink(s.part("力", 11384, 349, 93, 756, 263), 6, 4),
    )
    yield s.finish(
        "𨕟",
        "二点の辶に鬼の上の部分と夂",
        move(s),
        s.part("申", 26960, 409, 398, 883, 834),
        s.part("儿", 10839, 328, 355, 943, 525),
        late(s, 338, 339, 66, 960),
    )
    yield s.finish(
        "𨕦",
        "二点の辶に宀、八と人、夕",
        move(s),
        s.part("字", 15348, 304, 603, 954, 841, keep=(1,)),
        *out(s, 346, 522, 920, 657),
        shelter(s, 322, 557, 355, 965),
        ink(s.part("夕", 14028, 375, 74, 870, 394), 6, 4),
    )
    yield s.finish(
        "𨕩",
        "二点の辶に亻、火と下の二本の払い",
        move(s),
        passer(s, 294),
        *flare(s, 511),
    )
    yield s.finish(
        "𨕪",
        "三つの撇と走の下部に倓",
        *foot_step(s, 382),
        s.part("炎", 24782, 579, 84, 963, 830),
    )
    yield s.finish(
        "𨕼",
        "三つの撇と走の下部に亻、火と二本の払い",
        *foot_step(s, 394),
        *flare(s, 590),
    )
    yield s.finish(
        "𨕽",
        "三つの撇と走の下に入と疌",
        *road(s),
        s.part("入", 10898, 409, 565, 956, 827),
        s.part("疌", 27092, 409, 55, 973, 578),
    )
    yield s.finish(
        "𨖁",
        "三つの撇と走の下に折れ三つと自",
        *road(s),
        *rays(s, 448, 620, 965, 835),
        s.cross(437, 952, 538, 0.59),
        s.part("自", 33151, 511, 86, 908, 555),
    )
    yield s.finish(
        "𨖍",
        "二点の辶に五と午の下の口",
        move(s),
        s.part("五", 9712, 329, 453, 609, 797),
        s.part("午", 11668, 604, 69, 968, 832),
        mouth(s, 326, 85, 613, 373),
    )
    yield s.finish(
        "𨖤",
        "三つの撇と走の下に夂と炎",
        *road(s),
        late(s, 832, 414, 537, 954),
        ink(s.part("炎", 24782, 456, 78, 956, 515), 4, 4),
    )
    yield s.finish(
        "𨖥",
        "二点の辶に广の内の由と厶二つ",
        move(s),
        s.part("广", 16900, 276, 72, 959, 841),
        s.part("由", 26958, 429, 395, 904, 744),
        *[ink(s.part("厶", 11826, x, 89, x + 238, 352), 9, 4) for x in (390, 678)],
    )
    yield s.finish(
        "𨖪",
        "三つの撇と走の下に爫、日、升",
        *road(s),
        claws(s, 628, 838, 425, 949),
        sun(s, 365, 603, 506, 899),
        s.part("廾", 17158, 459, 72, 958, 341),
    )
    yield s.finish(
        "𨖯",
        "二点の辶に卣と欠",
        move(s),
        s.part("卣", 11703, 319, 82, 625, 835),
        ink(s.part("欠", 22445, 649, 64, 966, 831), 10, 5),
    )
    yield s.finish(
        "𨖸",
        "二点の辶に止と日と少",
        move(s),
        s.part("止", 22572, 295, 610, 956, 831),
        sun(s, 325, 581, 379, 884),
        ink(s.part("少", 15713, 311, 74, 947, 310), 8, 6),
    )
    yield s.finish(
        "𨗃",
        "三つの撇と走の下に十と冂、四つの交差",
        *road(s),
        s.cross(436, 950, 671, 0.56),
        *panels(s, 452, 73, 925, 580),
    )
