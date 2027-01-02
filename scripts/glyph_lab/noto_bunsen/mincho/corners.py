"""Mouth clusters, compartments, and compounds inside a square."""

from .alternates import remap
from .arches import lattice, left, pair
from .brine import salt_boxes
from .compact import cell
from .crossed_hands import again, mu
from .crosses import upper
from .first_strokes import twins_part
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from tall(s)
    yield from more(s)
    yield from counts(s)
    yield from pools(s)
    yield from farms(s)
    yield from layers(s)


def group(s, k=True, y=566):
    if k:
        return [mouth(s, 295, y + 166, 699, 839), *pair(s, 142, y, 866, y + 146, 42)]
    return [mouth(s, x, y, x + 245, 818) for x in (78, 377, 676)]


def underneath(s, high=428):
    return [
        ink(s.part("爯", 25639, 245, 242, 559, high, keep=(1, 2)), 5, 5),
        drop(s, 457, 257, 540, 327),
        s.part("古", 11899, 236, -64, 561, 215),
    ]


def legs(s):
    return [s.part("厂", 11750, 55, -76, 941, 544), *underneath(s, 437)]


def tall(s):
    yield s.finish(
        "𡅛",
        "上に小さい折れと二横、比の下に兔",
        left(s, 250),
        s.part("⺈", 1362, 269, 636, 815, 845),
        s.post(374, 546, 716, 53, True),
        s.cross(397, 590, 657, 0.43),
        s.cross(398, 570, 565, 0.44),
        s.bend(661, 847, 536, 695, 52),
        solid(653, 560, 889, 585),
        s.part("比", 22767, 278, 355, 950, 533),
        s.part("兔", 10870, 258, -76, 957, 363),
    )
    yield s.finish(
        "𡅜",
        "口の右に日と横、下を言とする",
        left(s),
        s.part("日", 20195, 392, 615, 904, 830),
        *[s.cross(322, 940, y, 0.49) for y in (448, 556)],
        *[solid(x, 465, x + 49, 549) for x in (394, 823)],
        solid(593, 381, 645, 603),
        ink(s.part("大", 14054, 307, 268, 967, 435), 4, 7),
        s.part("言", 37503, 352, -76, 907, 279),
    )
    yield s.finish(
        "𡅝",
        "品の下を广、爫と横と口、右に又",
        *group(s, True, 519),
        s.upright(451, 450, 555, 53),
        s.part("厂", 11750, 65, -74, 945, 529),
        ink(s.part("爯", 25639, 236, 236, 557, 413, keep=(0, 1, 2)), 4, 4),
        s.cross(232, 585, 173, 0.5),
        mouth(s, 237, -77, 563, 127),
        again(s, 557, -72, 971, 406),
    )
    yield s.finish(
        "𡅟",
        "上に凵を大小二つ、その下に日を二つ、下に冏",
        s.part("亠", 9730, 61, 739, 957, 837),
        pit(s, 161, 830, 758, 581),
        pit(s, 334, 667, 762, 650),
        solid(467, 312, 531, 689),
        *[s.part("日", 20195, x, 394, x + 245, 595) for x in (117, 635)],
        box(s, 104, -78, 909, 374),
        s.part("儿", 10839, 226, 164, 761, 347),
        mouth(s, 279, 4, 698, 127),
    )
    yield s.finish(
        "𡅮",
        "三口と厂、左に爫と古、右に又",
        *group(s, False, 602),
        *legs(s),
        again(s, 572, -72, 968, 439),
    )


def middle(s):
    return [
        *pair(s, 130, 648, 891, 844, 44),
        *pair(s, 126, -77, 877, 113, 44),
        s.cross(43, 946, 590, 0.58),
        *[s.upright(x, 529, 666, 54) for x in (302, 639)],
    ]


def more(s):
    yield s.finish(
        "𡅱",
        "吅を上下に置き、その間に𦰩",
        *middle(s),
        mouth(s, 248, 334, 790, 524),
        s.cross(176, 848, 268, 0.49),
        ink(s.part("大", 14054, 53, 132, 952, 242), 4, 7),
        solid(461, 192, 527, 579),
    )
    yield s.finish(
        "𡅴",
        "三口と厂、左に十と口、右に攴",
        *group(s, False, 598),
        s.part("厂", 11750, 39, -77, 943, 564),
        s.part("乊", 9612, 219, 339, 603, 434, keep=(2,)),
        s.part("丷", 9587, 226, 172, 566, 339),
        solid(369, 121, 419, 397),
        s.cross(219, 566, 151, 0.48),
        mouth(s, 231, -70, 507, 138),
        *upper(s, 714, 308, 965, 430),
        again(s, 544, -77, 966, 322),
    )
    yield s.finish(
        "𡅻",
        "二つの口の間に見と点",
        *middle(s),
        s.part("見", 37298, 144, 139, 868, 525),
        drop(s, 623, 188, 721, 249),
    )
    yield s.finish(
        "𡅾",
        "品と厂、左に爫と古、右に攴",
        *group(s, True, 488),
        s.part("厂", 11750, 53, -75, 953, 498),
        *underneath(s, 395),
        *upper(s, 716, 249, 928, 413),
        again(s, 574, -73, 969, 284),
    )
    yield s.finish(
        "𡅿",
        "口偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        left(s, 260),
        *salt_boxes(s, 316, 947, 426, 835),
    )
    yield s.finish(
        "𡆅",
        "竹冠の下、左に正と横、右に凶と儿と夂",
        left(s, 248),
        s.part("節", 29971, 274, 571, 962, 837, keep=(4, 5)),
        s.cross(319, 567, 499, 0.48),
        solid(449, 45, 505, 533),
        s.cross(333, 558, 322, 0.43),
        s.cross(460, 578, 184, 0.37),
        s.post(337, 34, 276, 54, True),
        s.stroke("㇀", 263, -51, 534, 99),
        s.part("凶", 11119, 601, 388, 945, 550),
        s.part("儿", 10839, 559, 235, 952, 411),
        s.part("夂", 13988, 505, -76, 963, 234),
    )
    yield s.finish(
        "𡆏",
        "門の中に鬭の中身",
        left(s, 251),
        s.part("間", 42721, 284, -73, 947, 830, keep=(3, 4, 5, 6, 7, 8)),
        s.part("鬭", 45373, 375, 24, 818, 400, keep=(2, 3, 4, 5, 6)),
    )


def counts(s):
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡆐",
        "廿、中と左右の払い、土を重ねて右に喜",
        s.part("廿", 17159, 39, 601, 503, 833),
        mouth(s, 68, 377, 464, 591),
        ink(fit([p[:3] + p[5:13] + p[17:]], 38, 147, 494, 437), 6, 10),
        solid(232, 268, 292, 656),
        ink(s.stroke("㇒", 44, 250, 124, 344), 8, 4),
        drop(s, 375, 246, 463, 341),
        s.part("土", 13234, 53, -46, 496, 193),
        s.part("喜", 12549, 487, -77, 968, 822),
    )
    yield s.finish(
        "𡆒",
        "廿と中の下に儿、その下は土、右は喜",
        s.part("廿", 17159, 31, 603, 511, 833),
        s.part("中", 9573, 89, 321, 466, 639),
        s.cross(31, 503, 319, 0.53),
        s.part("儿", 10839, 35, 152, 501, 345),
        s.part("土", 13234, 52, -51, 482, 173),
        s.part("喜", 12549, 522, -73, 968, 817),
    )
    yield s.finish(
        "𡆓",
        "口の右上に丷と縦、下を鉤で囲う",
        left(s, 253),
        s.post(308, 645, 768, 51, True),
        s.part("丷", 9587, 388, 705, 806, 837),
        s.upright(606, 716, 838),
        s.cross(312, 937, 697, 0.5),
        s.part("丮", 9574, 344, -68, 966, 667, keep=(0,)),
        ink(s.part("爯", 25639, 329, 462, 759, 590, keep=(0, 1, 2)), 3, 1),
        fit(lattice(s), 317, 154, 798, 444),
        s.part("白", 27572, 374, -74, 787, 132),
    )


def fence(s):
    return s.part("囗", 13116, 102, -71, 926, 811)


def bays(s, b=-71, t=811):
    u = round(b + 0.69 * (t - b))
    v = round(b + 0.36 * (t - b))
    return [
        s.part("囗", 13116, 101, b, 926, t),
        s.post(353, u - 42, t - 30, 57),
        s.post(585, u - 42, t - 30, 57),
        solid(156, u, 376, u + 26),
        solid(614, u, 862, u + 26),
        s.bend(122, 352, b + 98 if b < 0 and t > 600 else b + 60, v),
        s.post(585, b + 98 if b < 0 and t > 600 else b + 60, v, 57, True),
        solid(612, v - 27, 844, v),
    ]


def pools(s):
    yield s.finish(
        "𡆥", "囲いの中に卜の縦と短い横", fence(s), *upper(s, 450, 96, 771, 662)
    )
    yield s.finish(
        "𡆪",
        "囲いの中に縦二本と横",
        fence(s),
        *[solid(x, 64, x + 56, 763) for x in (322, 613)],
        solid(139, 363, 847, 392),
    )
    yield s.finish(
        "𡆰",
        "囲いの中に二横と乚",
        fence(s),
        s.part("乚", 9634, 390, 111, 795, 672),
        s.cross(259, 721, 489, 0.55),
        s.cross(216, 808, 334, 0.57),
    )
    yield s.finish("𡆵", "囲いの四隅に口を配し、十字の空きを作る", *bays(s))
    p = s.glyph("氺", 22934)
    yield s.finish(
        "𡇋",
        "囲いを貫く亅と左右の点と払い",
        s.part("囗", 13116, 102, -71, 927, 678),
        fit(
            [
                p[0],
                remap(
                    p[1], lambda x, y: (x, y + 226 if 465 < x < 596 and y > 630 else y)
                ),
                p[2],
            ],
            221,
            107,
            785,
            837,
        ),
    )
    yield s.finish(
        "𡇛",
        "囲いの上の縦と横、下に公",
        fence(s),
        s.upright(464, 566, 847),
        s.cross(228, 766, 541, 0.54),
        s.part("公", 10913, 219, 83, 766, 513),
    )
    yield s.finish(
        "𡇩",
        "囲いの内に山と仉",
        fence(s),
        s.part("山", 15875, 275, 445, 725, 650),
        s.part("仉", 9796, 222, 87, 783, 417),
    )
    yield s.finish(
        "𡇬",
        "囲いの内に丷と正",
        fence(s),
        s.part("丷", 9587, 304, 455, 671, 673),
        s.part("正", 22573, 221, 66, 784, 481),
    )


def farms(s):
    yield s.finish(
        "𡇭",
        "囲いの中に女を二つ、間に一",
        fence(s),
        *[ink(s.part("女", 14180, 229, y, 769, y + 237), 4, 6) for y in (85, 429)],
        s.cross(207, 781, 346, 0.55),
    )
    p = s.glyph("袋", 36725)[1]
    yield s.finish(
        "𡇴",
        "囲いと止、下は衣の裾",
        fence(s),
        s.upright(474, 427, 681),
        s.cross(512, 738, 549, 0.5),
        s.upright(280, 432, 588),
        fit([p[:7] + p[11:]], 217, 82, 789, 527),
    )
    yield s.finish(
        "𡇷",
        "丷の下に囲いと各",
        s.part("丷", 9587, 273, 606, 773, 846),
        s.part("囗", 13116, 109, -70, 928, 672),
        s.part("各", 11939, 217, 74, 789, 554),
    )
    yield s.finish(
        "𡇾",
        "囲いの中に廿と匕と口",
        fence(s),
        s.part("廿", 17159, 205, 465, 784, 681),
        ink(s.part("匕", 11567, 287, 278, 724, 438), 3, 5),
        mouth(s, 288, 83, 722, 245),
    )
    yield s.finish(
        "𡈇",
        "囲いの中に厶、その下の口を縦横とも三つずつに割る",
        fence(s),
        ink(mu(s, 220, 470, 793, 690), 9, 5),
        cell(s, 272, 124, 717, 423, (215, 304), stem=55),
        *[solid(x, 137, x + 51, 412) for x in (403, 532)],
    )

    yield s.finish(
        "𡈋",
        "車の下を四隅の開いた区画に",
        *bays(s, -69, 449),
        mouth(s, 231, 452, 794, 664),
        s.upright(464, 416, 833),
        s.cross(56, 955, 723),
    )


def layers(s):
    yield s.finish(
        "𡈌",
        "草冠の下に冂を置き、中は儿と小さい冂",
        fence(s),
        s.part("艹", 33469, 225, 541, 771, 687),
        s.post(286, 93, 490, 55, True),
        s.bend(304, 684, 89, 491, 54),
        s.part("儿", 10839, 342, 293, 649, 469),
        s.post(397, 86, 231, 51, True),
        s.bend(411, 534, 85, 227, 51),
    )
    yield s.finish(
        "𡈍",
        "田の区画に四人を置く",
        fence(s),
        solid(466, 64, 522, 767),
        solid(154, 361, 845, 389),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 214, y + 248), 4, 5)
            for x in (201, 561)
            for y in (86, 426)
        ],
    )
    yield s.finish(
        "𡈖",
        "止と二つの亻と彡を囲う",
        fence(s),
        s.part("止", 22572, 200, 474, 785, 684),
        *[ink(s.part("亻", 9780, x, 92, x + 147, 432), 4, 4) for x in (184, 362)],
        ink(s.part("彡", 17356, 541, 84, 771, 429), 7, 7),
    )
    yield s.finish(
        "𡈘",
        "二組の兀を内に置き、丷を上に",
        fence(s),
        s.part("丷", 9587, 313, 557, 692, 685),
        *[ink(s.part("兀", 10840, 220, y, 762, y + 182), 1, 4) for y in (194, 395)],
        s.post(285, 27, 131, 56, True),
        s.bend(317, 638, 27, 132, 57),
    )
    yield s.finish(
        "𡈞",
        "囲いの内に丷、大と王を二段に置く",
        fence(s),
        drop(s, 211, 475, 307, 557),
        ink(s.stroke("㇒", 657, 482, 770, 568), 6, 3),
        ink(s.part("大", 14054, 219, 449, 769, 686), 5, 5),
        *[
            s.cross(x, r, y, 0.52)
            for x, r, y in [
                (204, 779, 83),
                (256, 731, 197),
                (224, 761, 297),
                (275, 729, 398),
            ]
        ],
        solid(461, 93, 519, 252),
        solid(461, 308, 519, 476),
    )
    yield s.finish(
        "𡈪",
        "囲いの中に白、折れと巾、右に彡",
        fence(s),
        s.part("白", 27572, 211, 437, 545, 701),
        s.part("𠂊", 59414, 229, 256, 556, 456),
        s.part("巾", 16701, 236, 89, 549, 303),
        ink(s.part("彡", 17356, 580, 93, 779, 652), 7, 5),
    )
