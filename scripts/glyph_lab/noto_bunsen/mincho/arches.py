"""Top bars, enclosing arches, and crowded compounds."""

from .alternates import remap
from .brine import column
from .crossed_hands import again
from .crosses import crossed
from .first_strokes import twins_part
from .fragments import fit, solid
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from high(s)
    yield from doubled(s)
    yield from jaws(s)
    yield from outer(s)
    yield from top(s)
    yield from last(s)


def left(s, r=280):
    return mouth(s, 51, 112, r, 727)


def pair(s, x=140, y=434, r=882, t=690, gap=91):
    w = (r - x) // 2 - gap
    return [mouth(s, x, y, x + w, t), mouth(s, r - w, y, r, t)]


def stage(s, t=408):
    p = s.glyph("大", 14054)[0]
    return [
        box(s, 117, -77, 911, t),
        ink(fit([p], 229, 137, 779, t - 72), 4, 8),
        mouth(s, 348, -5, 640, 123),
    ]


def lattice(s):
    return [
        s.bend(62, 798, 464, 781),
        *[s.cross(138, 737, y, 0.49) for y in (559, 657)],
        solid(464, 573, 524, 683),
        s.post(120, 238, 502, 59, True),
        solid(145, 464, 821, 492),
        solid(478, 293, 535, 422),
        *[s.cross(188, 749, y, 0.45) for y in (301, 392)],
    ]


def high(s):
    yield s.finish(
        "𠾃",
        "亠と二つの凵の下に大と口を囲う",
        s.part("亠", 9730, 49, 706, 952, 839),
        pit(s, 289, 719, 735, 587),
        pit(s, 149, 841, 659, 450),
        solid(464, 377, 523, 642),
        *stage(s, 416),
    )
    yield s.finish(
        "𠾄",
        "二つの爪の下に几の外形と古",
        *[s.part("爯", 25639, 88, y, 937, y + 170, keep=(0, 1, 2)) for y in (665, 465)],
        s.part("凬", 11106, 51, -77, 967, 486, keep=(1,)),
        s.part("古", 11899, 263, -48, 738, 362),
    )
    yield s.finish(
        "𠾉",
        "互い違いに工を配し、下に吋と大きい折れ",
        *lattice(s),
        s.part("𠃌", 59422, 159, -61, 966, 277),
        mouth(s, 124, -17, 411, 216),
        s.part("寸", 15671, 443, -78, 831, 224),
    )
    yield s.finish(
        "𠾊",
        "口の右、縦を挟んで重なる人",
        left(s, 309),
        s.part("乊", 9612, 315, 705, 926, 842, keep=(2,)),
        solid(580, 9, 642, 751),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 218, y + 223), 6, 3)
            for x in (324, 682)
            for y in (178, 431)
        ],
        s.cross(328, 912, 124, 0.55),
        s.cross(247, 963, -13, 0.59),
    )
    yield s.finish(
        "𠾰",
        "宀の下に夂と至",
        left(s),
        s.part("宀", 15418, 295, 610, 960, 845),
        ink(s.part("夂", 13988, 299, 365, 966, 651), 4, 6),
        s.part("至", 33166, 277, -36, 969, 348),
    )
    yield s.finish(
        "𠿆",
        "厶、大の内に三横と縦、下は夊",
        left(s, 265),
        s.part("参", 11847, 271, 411, 971, 841, keep=(3,)),
        s.upright(590, 234, 497, 55),
        *[s.cross(373, r, y, 0.5) for r, y in [(862, 416), (868, 327), (922, 238)]],
        crossed(s, 276, -79, 961, 243),
    )


def doubled(s):
    yield s.finish(
        "𠿖",
        "虍の中に巾、その右は欠",
        left(s, 231),
        s.part("虍", 35721, 221, -76, 615, 835, keep=(1,)),
        ink(s.part("虍", 35721, 304, 334, 569, 530, keep=(0,)), 3, 5),
        s.part("巾", 16701, 318, -78, 585, 309),
        s.part("欠", 22445, 587, -77, 965, 829),
    )
    yield s.finish(
        "𠿥",
        "口の右、囲いに四つの点と交差、下は月",
        left(s, 312),
        *column(s, 371, 384, 955, 826, -74),
    )
    yield s.finish(
        "𠿧",
        "二つの口を十の左右に、下に大と口を囲う",
        *pair(s, 141, 455, 880, 697),
        s.upright(461, 359, 838),
        s.cross(48, 961, 719),
        *stage(s),
    )
    yield s.finish(
        "𡁐",
        "二つの十、その下に人を重ね下段を个に",
        left(s, 271),
        *[
            p
            for x in (302, 645)
            for p in (
                s.cross(x, x + 301, 715, 0.56),
                s.upright(x + 122, 604, 835, 58),
                *[
                    ink(fit(twins_part(s.glyph), x, y, x + 311, y + 210), 4, 5)
                    for y in (239, 438)
                ],
                s.upright(x + 103, -76, 232, 58),
            )
        ],
    )
    yield s.finish(
        "𡁑",
        "口の右、高い横の下に口と折れ、下に丷の入る冂",
        left(s, 267),
        s.part("竵", 29571, 260, 382, 960, 807, keep=(1, 5, 8, 9)),
        box(s, 324, -75, 923, 383),
        s.part("丷", 9587, 432, 172, 782, 294),
        *[s.cross(403, 820, y, 0.49) for y in (44, 143)],
        solid(569, -71, 625, 168),
    )
    p = s.glyph("㼲", 5543)
    q = s.glyph("凬", 11106)[1]
    yield s.finish(
        "𡁓",
        "而と大、瓦の右辺は曲がって終わる",
        left(s, 263),
        fit(
            [
                p[0],
                p[2],
                p[1][:39]
                + remap(
                    q[7:15],
                    lambda x, y: (
                        791 + round((x - 771) * 0.89),
                        521 + round((y - 738) * 0.726),
                    ),
                )
                + p[1][51:],
            ],
            285,
            -75,
            973,
            818,
        ),
    )


def jaws(s):
    yield s.finish(
        "𡁗",
        "喬の右、亠と儿に一を加える",
        s.part("喬", 12581, 33, -71, 516, 836),
        s.part("亠", 9730, 526, 599, 961, 838),
        s.part("儿", 10839, 473, -77, 971, 567),
        solid(604, 327, 820, 354),
    )
    yield s.finish(
        "𡁰",
        "口と糸、右は上に小さい口を置き横と月",
        left(s, 240),
        ink(s.part("糸", 30661, 247, -77, 558, 837), 7, 5),
        s.post(591, 438, 810, 54, True),
        s.cross(611, 941, 459, 0.51),
        mouth(s, 690, 553, 947, 828),
        box(s, 603, -73, 940, 405),
        *[solid(633, y, 900, y + 26) for y in (108, 241)],
    )
    yield s.finish(
        "𡂣",
        "馬の下に井、その左右を縦で結ぶ",
        left(s, 273),
        s.part("馬", 44660, 290, 241, 959, 825),
        mouth(s, 327, 13, 900, 210),
        s.part("川", 16653, 308, -75, 541, 241, keep=(0,)),
        s.upright(698, -77, 230, 55),
    )
    yield s.finish(
        "𡂤",
        "四つの口を干で分け、下は亾",
        *[mouth(s, x, y, x + 249, y + 176) for x in (129, 605) for y in (215, 523)],
        s.cross(43, 955, 741, 0.6),
        s.cross(55, 948, 468, 0.54),
        solid(460, 226, 525, 754),
        s.post(133, -77, 141, 62, True),
        s.cross(160, 941, -16, 0.62),
        ink(fit(twins_part(s.glyph), 248, 31, 813, 191), 3, 5),
    )
    yield s.finish(
        "𡂥",
        "止の下に八、中の下にも八、末尾に土",
        left(s, 263),
        s.part("止", 22572, 289, 613, 933, 832),
        s.part("只", 11905, 285, 474, 960, 602, keep=(0, 1)),
        s.part("中", 9573, 398, 241, 845, 548),
        s.part("只", 11905, 314, 128, 949, 223, keep=(0, 1)),
        s.part("土", 13234, 312, -37, 968, 130),
    )
    yield s.finish(
        "𡂦",
        "二口の間を工に二本の縦、下に大と口を囲う",
        *pair(s, 126, 502, 906, 718, 139),
        s.cross(52, 955, 759),
        s.cross(54, 951, 449, 0.45),
        *[solid(x, 466, x + 55, 771) for x in (405, 541)],
        *stage(s, 397),
    )
    yield s.finish(
        "𡂧",
        "横画と二口を二段重ね、下は縦を長くした亡",
        *[
            p
            for y in (539, 267)
            for p in (*pair(s, 145, y, 871, y + 186), s.cross(56, 957, y + 206, 0.53))
        ],
        s.cross(54, 942, 199, 0.48),
        solid(466, 118, 533, 218),
        s.post(174, -73, 157, 65, True),
        s.cross(197, 889, 102, 0.67),
        s.cross(207, 959, -19, 0.58),
    )


def outer(s):
    yield s.finish(
        "𡂶",
        "左に口と縦、二横、右は口と曲と日",
        s.post(91, -75, 769, 63, True),
        s.bend(110, 338, 411, 769, 59),
        solid(135, 441, 363, 468),
        *[s.cross(112, 416, y, 0.6) for y in (121, 292)],
        mouth(s, 473, 572, 928, 812),
        s.part("曲", 20615, 434, 213, 966, 558),
        s.part("日", 20195, 491, -78, 884, 180),
    )
    yield s.finish(
        "𡃠",
        "豆と欠の下を咅とする",
        s.part("㰯", 4707, 42, 349, 967, 842),
        s.part("咅", 12129, 61, -79, 957, 364),
    )
    yield s.finish(
        "𡃥",
        "口の右に亠、小さい口と日、二横に二縦と長い一縦",
        left(s, 255),
        s.part("亠", 9730, 275, 715, 959, 844),
        mouth(s, 395, 519, 861, 689),
        s.part("日", 20195, 343, 241, 925, 504),
        *[s.cross(278, 950, y, 0.53) for y in (0, 116)],
        *[s.upright(x, 111, 218, 52) for x in (463, 740)],
        solid(599, -76, 656, 126),
    )
    yield s.finish(
        "𡃬",
        "亠の直下は凵と二口、下に大と口を囲う",
        s.part("亠", 9730, 54, 705, 955, 836),
        pit(s, 319, 681, 719, 590),
        solid(469, 347, 530, 628),
        *pair(s, 124, 439, 901, 578, 124),
        *stage(s),
    )
    yield s.finish(
        "𡃮",
        "丷の下の枠に二つの工、下に日と折れ",
        left(s, 271),
        s.part("丷", 9587, 371, 728, 860, 843),
        s.cross(300, 952, 693, 0.58),
        fit(lattice(s), 294, 182, 921, 694),
        s.part("𠃌", 59422, 362, -79, 956, 229),
        s.part("日", 20195, 371, -53, 736, 140),
    )


def top(s):
    yield s.finish(
        "𡄈",
        "殸、心、斜めの払いと口",
        s.part("罄", 31741, 44, 378, 961, 838, keep=tuple(range(6))),
        s.part("心", 17518, 66, 169, 937, 412),
        s.stroke("㇒", 42, 82, 738, 377),
        mouth(s, 186, -77, 843, 87),
    )
    yield s.finish(
        "𡄉",
        "二つの口の下、左に二つの工、右は交差する払い",
        s.part("吅", 11940, 121, 586, 908, 818),
        s.bend(67, 425, 195, 529, 51),
        s.post(89, -76, 255, 53, True),
        s.cross(121, 481, -22, 0.52),
        solid(118, 231, 450, 260),
        *[
            p
            for y in (44, 297)
            for p in (
                s.cross(176, 400, y, 0.38),
                solid(227, y + 14, 281, y + 109),
                s.cross(171, 392, y + 91, 0.39),
            )
        ],
        s.part("杀", 20751, 516, 305, 930, 564, keep=(2,)),
        ink(s.part("交", 9738, 451, -76, 965, 302, keep=(3,)), 2, 3),
    )
    yield s.finish(
        "𡄚",
        "亠の直下は凵と二つの日、下は冏",
        s.part("亠", 9730, 56, 719, 955, 840),
        pit(s, 359, 651, 740, 552),
        solid(475, 306, 535, 617),
        *[s.part("日", 20195, x, 406, x + 178, 666) for x in (148, 693)],
        box(s, 111, -74, 926, 378),
        s.part("儿", 10839, 231, 151, 794, 345),
        mouth(s, 294, -18, 700, 134),
    )
    yield s.finish(
        "𡄹",
        "左右に吕、中央は爫、幺と又",
        *[mouth(s, x, y, x + 208, y + 356) for y in (22, 425) for x in (56, 741)],
        s.part("爯", 25639, 295, 590, 716, 837, keep=(0, 1, 2)),
        ink(s.part("幺", 16889, 297, 236, 701, 576), 10, 7),
        s.part("㕛", 2813, 286, -78, 717, 217, keep=(0,)),
    )


def last(s):
    yield s.finish(
        "𡅓",
        "亠の下を癶と縦、下に果",
        left(s, 277),
        s.part("亠", 9730, 301, 699, 955, 840),
        ink(s.part("癶", 27563, 310, 422, 963, 585), 4, 6),
        solid(600, 474, 655, 662),
        s.part("丷", 9587, 428, 577, 819, 706),
        s.part("果", 20881, 284, -74, 965, 403),
    )
    yield s.finish(
        "𡅔",
        "三口の下に厂、その中は爫と横と口、右に又",
        *[mouth(s, x, 611, x + 250, 821) for x in (91, 380, 668)],
        s.part("厂", 11750, 54, -79, 943, 561),
        ink(s.part("爯", 25639, 225, 246, 563, 441, keep=(0, 1, 2)), 4, 4),
        s.cross(201, 588, 203, 0.49),
        mouth(s, 239, -69, 548, 171),
        again(s, 542, -78, 965, 426),
    )
