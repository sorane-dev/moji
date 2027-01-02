"""Covers, interrupted strokes and enclosed forms."""

from .alternates import END, curve, line, remap, shift, start, window
from .arches import pair
from .boars import curved_hook
from .canes import angle
from .crossed_hands import again
from .effort import strong
from .fragments import fit, solid
from .granaries import cross_piece
from .hems import hem
from .knots import book, slanting
from .lips import drop
from .mouths import mouth
from .partners import net, people
from .pits import knife
from .rails import case, hood
from .singles import Drawing, ink
from .soils import floor, ground
from .strides import veil
from .towns import slope


def lying(s):
    z = s.glyph("尸", 15778)[1]
    ps = [
        z[:4]
        + [curve((175, 55), (223, 218), (231, 345))]
        + shift(z[5:9], 0, -142)
        + z[9:],
        window(231, 376, 807, 726),
        solid(197, 528, 849, 557),
    ]
    return fit(ps, 46, -78, 932, 613)


def page(s, r=928):
    p = s.glyph("尸", 15778)[1]
    return [
        s.cross(78, r, 746, 0.64),
        fit(
            [
                p[:4]
                + [curve((156, 34), (219, 183), (228, 506))]
                + shift(p[5:9], 0, 19)
                + p[9:],
                window(230, 536, 807, 725),
                solid(197, 615, 835, 644),
            ],
            34,
            -80,
            r - 28,
            681,
        ),
        solid((r + 40) // 2 - 25, 429, (r + 40) // 2 + 33, 763),
    ]


def dyad(s, x, b, r, t):
    return [
        drop(s, x, b, x + (r - x) * 35 // 100, t),
        ink(s.stroke("㇒", x + (r - x) * 66 // 100, b, r, t), 10, 5),
    ]


def left_cluster(s):
    p, *other = s.part("推", 19157, 40, -77, 525, 644, keep=(0, 1, 2, 3))
    return [
        [
            start(314, 541),
            line(270, 484),
            *p[2:35],
            line(307, 484),
            line(362, 521),
            END,
        ],
        *other,
    ]


def mass(s, b):
    return s.part("推", 19157, 40, -77, 537, b, keep=(0, 1, 2, 3))


def power(s):
    yield s.finish(
        "𭄏",
        "上は戸の中に十、下に匆、右に刂",
        *page(s, 631),
        s.part("匆", 11542, 155, -76, 623, 350),
        knife(s, 657),
    )
    yield s.finish(
        "𭄧",
        "弋の二横の間に日、左下に力",
        s.cross(71, 956, 711, 0.66),
        s.part("日", 20195, 205, 449, 868, 674),
        veil(s, 71, 181, 962, 400),
        s.part("力", 11384, 64, -78, 532, 303),
        s.stroke("㇂", 447, -75, 950, 833),
    )
    yield s.finish(
        "𭄿",
        "龷に隹、右に力",
        s.part("龷", 47436, 55, 552, 569, 840),
        mass(s, 516),
        strong(s, 543),
    )
    yield s.finish(
        "𭅃",
        "隹の上に縦画と横画、その下の左右に点、右に力",
        s.upright(255, 684, 836),
        s.cross(35, 545, 678, 0.66),
        [
            start(47, 627),
            curve((37, 483), (96, 485), (145, 571)),
            line(150, 592),
            curve((99, 558), (73, 559), (62, 627)),
            END,
        ],
        [
            start(387, 649),
            curve((447, 622), (435, 607), (360, 567)),
            line(366, 552),
            curve((530, 583), (515, 631), (406, 656)),
            END,
        ],
        left_cluster(s),
        strong(s, 512),
    )
    yield s.finish(
        "𭅊",
        "勹の中に丷と止",
        hood(s, 35, -14),
        *dyad(s, 251, 460, 631, 631),
        s.cross(146, 761, 444, 0.59),
        s.post(462, 112, 463),
        s.cross(490, 700, 298, 0.43),
        s.upright(209, 51, 356),
        s.cross(238, 742, 102, 0.55),
    )
    p = s.glyph("勿", 11533)[0]
    strokes = [
        fit([[start(631, 620)] + p[9:12] + [END]], x, b, x + w, 260)
        for x, b, w in ((208, 38, 333), (306, -18, 356), (437, -58, 363))
    ]
    yield s.finish(
        "𭅍",
        "上に尸と十、下は勿に交差する払い",
        *page(s, 943),
        fit([p[:4] + p[12:]], 196, -79, 948, 363),
        *strokes,
        drop(s, 312, 45, 808, 185),
    )
    yield s.finish(
        "𭅑",
        "拳の上部の下に匕",
        s.part("拳", 18875, 55, 193, 960, 844, keep=(0, 1, 2)),
        s.part("匕", 11567, 266, -54, 870, 297),
    )
    p, h = s.glyph("老", 32122)
    yield s.finish(
        "𭅒",
        "老の上に点と払い",
        fit([p, h], 38, -69, 965, 703),
        *dyad(s, 208, 653, 694, 841),
        s.cross(94, 765, 659, 0.57),
    )


def eaves(s):
    yield s.finish(
        "𭅝",
        "匚の中に日と女と二点",
        case(s),
        s.part("日", 20195, 259, 457, 853, 694),
        s.part("女", 14180, 193, 76, 872, 409),
        drop(s, 237, 299, 371, 426),
        ink(s.stroke("㇒", 555, 306, 683, 422), 9, 2),
    )
    yield s.finish(
        "𭅟",
        "丷と一の下に折れと交差、下に儿と縦",
        *dyad(s, 238, 654, 771, 837),
        s.cross(35, 962, 642, 0.73),
        s.stroke("㇄", 174, 356, 870, 680),
        *cross_piece(s, 291, 424, 716, 599),
        s.part("儿", 10839, 44, -73, 958, 318),
        s.upright(449, -51, 256),
    )
    for ch in "𭅯𭅰":
        ps = lying(s)
        yield s.finish(
            ch,
            "尸の上に短い横画を右へ出し、縦は"
            + ("下端の横画まで通す" if ch == "𭅰" else "内側の横画から離す"),
            ps,
            s.upright(462, 258 if ch == "𭅰" else 558, 842),
            s.cross(500, 870 if ch == "𭅰" else 901, 706 if ch == "𭅰" else 700, 0.67),
        )
    yield s.finish(
        "𭅲",
        "㔾の内側に点",
        s.part("㔾", 2783, 117, 1, 921, 782),
        drop(s, 279, 385, 470, 643),
    )
    yield s.finish(
        "𭅳",
        "横折れに点、下に卜",
        drop(s, 307, 603, 535, 825),
        curved_hook(s, 68, 342, 942, 655),
        s.post(447, -76, 602, 66),
        drop(s, 556, 167, 807, 323),
    )
    yield s.finish(
        "𭅴",
        "左払いと二、下に卜",
        remap(s.upright(193, 408, 837), lambda x, y: (x + (y - 562) // 4 - 28, y)),
        s.cross(220, 834, 671, 0.59),
        curved_hook(s, 191, 256, 951, 532),
        s.post(438, -75, 476),
        drop(s, 529, 93, 834, 281),
    )


def halls(s):
    yield s.finish(
        "𭆄",
        "厂の中にヨと縦と几",
        s.part("厂", 11750),
        *book(s, 269, 336, 928, 614, 1),
        s.upright(524, 351, 697),
        s.part("几", 11093, 219, -72, 963, 254),
    )
    p = s.glyph("艮", 33452)[0]
    yield s.finish(
        "𭆒",
        "曲と厂、下は艮を一段に",
        s.part("曲", 20615, 174, 471, 894, 842),
        s.part("厂", 11750, 41, -77, 948, 458),
        fit([p, window(279, 398, 722, 740)], 182, -76, 965, 357),
    )
    yield s.finish(
        "𭆔",
        "厂に日、処と口",
        s.part("厂", 11750),
        s.part("日", 20195, 294, 468, 873, 678),
        s.part("処", 11100, 214, 145, 944, 450),
        s.part("口", 11898, 300, -77, 866, 131),
    )
    yield s.finish(
        "𭆤",
        "參の上に水の鉤、左に点と提",
        s.part("參", 11849, 47, 220, 954, 843, keep=(3, 4)),
        s.part("亅", 9693, 278, -77, 592, 384),
        drop(s, 222, 139, 354, 269),
        slope(s, 66, -21, 442, 130),
        ink(s.stroke("㇒", 672, 115, 814, 291), 9, 4),
        drop(s, 532, -38, 917, 166),
    )
    yield s.finish(
        "𭆥",
        "横折れの下に又",
        ink(s.stroke("㇇", 35, -57, 455, 776), 9, 5),
        again(s, 289, -77, 959, 489),
    )
    ps = [s.post(130, -77, 779, 64, True)]
    for i in range(3):
        x, y = 340 + i * 36, 757 - i * 250
        ps.extend(
            [
                remap(
                    s.bend(161, x, y - 271, y, 61),
                    lambda a, b, y=y: (a + (b - y) // 10 if a >= 325 else a, b),
                ),
                solid(173, y - 251, x + 15, y - 223),
            ]
        )
    yield s.finish(
        "𭆬",
        "縦に三つの折れ、右にコと又",
        *ps,
        s.part("叚", 11881, 516, -75, 954, 816, keep=(2, 3, 4)),
    )
    yield s.finish(
        "𭆶",
        "𠂉に罒、目と又",
        s.part("𠂉", 59413, 40, 594, 929, 840),
        *net(s, 142, 490, 910, 672),
        s.part("目", 27746, 221, 225, 836, 473),
        again(s, 37, -75, 968, 224),
    )


def lower(s):
    p, h = s.glyph("五", 9712)
    q = p[:16] + [
        curve((465, 566), (487, 705), (501, 780)),
        curve((533, 785), (538, 795), (541, 808)),
        line(435, 829),
        curve((417, 681), (392, 553), (368, 426)),
        END,
    ]
    yield s.finish(
        "𭇁",
        "五の上の横を除き、下に口",
        fit([q, h], 52, 374, 945, 841),
        s.part("口", 11898, 177, -75, 861, 319),
    )
    yield s.finish(
        "𭇢", "尸に十、下に口", *page(s, 950), s.part("口", 11898, 262, -78, 892, 307)
    )
    yield s.finish(
        "𭈆",
        "𠂉の下に口、一と衣の裾",
        s.part("𠂉", 59413, 41, 531, 935, 846),
        s.part("口", 11898, 215, 410, 854, 628),
        s.cross(51, 948, 326, 0.66),
        hem(s, 352),
    )
    yield s.finish(
        "𭉈",
        "口の右に丷と老",
        mouth(s, 56, 93, 325, 724),
        *dyad(s, 368, 593, 800, 833),
        s.part("老", 32122, 333, -66, 964, 617),
        s.cross(352, 861, 602, 0.47),
    )
    yield s.finish(
        "𭉘",
        "𠂉の下に折れと品",
        s.part("𠂉", 59413, 45, 561, 949, 841),
        *angle(s, 96, -76, 960, 538),
        s.part("品", 12217, 245, 74, 914, 595),
    )
    yield s.finish(
        "𭉵",
        "丷の下に厂、比の下に一と口",
        *dyad(s, 298, 639, 750, 831),
        s.part("厂", 11750, 41, -77, 956, 709),
        s.part("比", 22767, 235, 351, 957, 598),
        s.bend(359, 626, 210, 301, 58),
        s.cross(228, 955, 202, 0.63),
        s.part("口", 11898, 313, -71, 849, 171),
    )
    yield s.finish(
        "𭌌",
        "襄の上部を十、吅、冖に",
        s.cross(86, 951, 757, 0.61),
        s.upright(466, 643, 840),
        *pair(s, 174, 556, 841, 716, 101),
        veil(s, 54, 325, 953, 535),
        s.part("襄", 37135, 47, -78, 954, 431, keep=(1, 2, 3, 4)),
    )
    p, *q = s.glyph("嚴", 13050)
    p = (
        p[:13]
        + [
            line(453, 440),
            curve((467, 442), (478, 446), (485, 453)),
            line(418, 511),
            line(385, 476),
        ]
        + p[18:20]
        + [line(392, 446), line(370, 370)]
        + p[22:]
    )
    yield s.finish(
        "𭌔",
        "口と縦と人、下に嚴の敢を折れに",
        s.part("口", 11898, 167, 601, 441, 804),
        s.upright(517, 542, 841),
        people(s, 618, 625, 921, 829),
        p,
        *q[:5],
    )


def soils(s):
    yield s.finish(
        "𭍻",
        "川の左二本とり、下に土",
        s.part("儿", 10839, 43, 281, 296, 834, keep=(1,)),
        s.upright(339, 283, 832),
        s.part("り", 1540, 466, 295, 921, 824),
        *floor(s, 363),
    )
    yield s.finish(
        "𭍼",
        "丩と圡、左の縦の下を鉤にする",
        s.upright(133, 159, 770),
        slope(s, 41, 107, 478, 303),
        s.part("亅", 9693, 123, -76, 429, 841),
        s.part("圡", 13236, 438, -41, 956, 829),
    )
    yield s.finish(
        "𭎕",
        "土の下に三つの払いと提",
        s.part("土", 13234, 52, 493, 951, 841),
        s.upright(473, -7, 448),
        ink(s.stroke("㇒", 49, -21, 516, 318), 8, 4),
        ink(s.stroke("㇒", 71, 148, 383, 443), 7, 4),
        drop(s, 225, 154, 342, 267),
        slope(s, 331, -78, 642, 73),
        slanting(s, 515, -55, 958, 374),
    )
    yield s.finish(
        "𭏍",
        "土と甘に勿、横長の底線",
        ground(s, 319),
        s.part("甘", 26920, 332, 388, 922, 834),
        s.cross(311, 952, 408, 0.53),
        s.part("勿", 11533, 247, -76, 932, 379),
    )
    yield s.finish(
        "𭐝",
        "夂の右下に左払いを二本足す",
        s.part("夂", 13988, 44, 36, 949, 734),
        ink(s.stroke("㇒", 546, 253, 837, 484), 10, 6),
        ink(s.stroke("㇒", 682, 158, 958, 371), 10, 5),
    )


def draw(original):
    s = Drawing(original)
    yield from power(s)
    yield from eaves(s)
    yield from halls(s)
    yield from lower(s)
    yield from soils(s)
