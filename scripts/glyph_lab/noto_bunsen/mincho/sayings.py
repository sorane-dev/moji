"""Speech compounds and paired tall stems."""

from .alternates import END, curve, line, remap, start, window
from .boats import boat
from .bodies import blade
from .brine import column
from .fragments import fit, solid
from .granaries import cross_piece
from .horns import said, word
from .learning import upper as wing_top
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .sunshine import sun


def people_pair(s, x, b, r, t, rows):
    d = (t - b) // rows
    return [
        ink(
            s.part("从", 9805, u, y, u + (r - x) // 2 - 53, y + d - 25, keep=(1,)), 8, 5
        )
        for u in (x, (x + r) // 2 + 46)
        for y in range(b, t - d + 1, d)
    ]


def shear(s):
    _, p, e = s.glyph("斲", 20089)
    q = (
        p[:15]
        + [
            line(40, 48),
            line(48, 18),
            line(567, 18),
            curve((583, 18), (591, 19), (594, 31)),
            line(531, 95),
            line(489, 48),
            line(396, 48),
        ]
        + p[21:50]
        + [line(341, 48), line(267, 48)]
        + p[52:62]
        + [
            line(267, 700),
            curve((285, 704), (294, 710), (299, 715)),
            line(235, 765),
            line(206, 728),
            line(140, 728),
            END,
        ]
    )
    return fit([q, e, window(133, 564, 212, 699)], 408, -40, 964, 814)


def lodging(s, work_top=False):
    return [
        *people_pair(s, 39, 484, 955, 842, 2),
        cap(s, 341, 692, 834),
        solid(466, 417, 521, 771),
        s.part("厂", 11750, 42, -73, 940, 486),
        word(s, 257 if work_top else 373, 220, -75, 920),
    ]


def halberd(s):
    p = s.glyph("裁", 36827)[3]
    return [s.part("裁", 36827, keep=(0,)), [start(42, 540)] + p[7:35] + [END]]


def rise(s, n):
    return [
        s.part("立", 29488, 59, 531, 543, 838),
        *halberd(s),
        word(s, 224 if n else 493, 67, -67, 526),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧨣",
        "冂に合の下部と言を加え上に短い横画",
        box(s, 106, -73, 915, 692),
        s.cross(256, 577, 745),
        solid(473, 596, 535, 766),
        shelter(s, 462, 662, 218, 796),
        mouth(s, 321, 364, 691, 472),
        word(s, 352, 221, -66, 766),
    )
    yield s.finish(
        "𧨥",
        "言偏に氏の初めと日",
        said(s, 372),
        cap(s, 454, 917, 825),
        s.upright(477, 325, 764),
        s.stroke("㇀", 380, 294, 755, 408),
        ink(s.stroke("㇏", 692, 305, 957, 738), 7, 6),
        sun(s, -63, 293, 454, 897),
    )
    yield s.finish(
        "𧨪",
        "言偏に攴と月",
        said(s, 369),
        s.part("攴", 19896, 324, 326, 954, 832),
        s.part("肙", 32426, 443, -70, 877, 362, keep=(0, 1, 2)),
    )
    yield s.finish("𧨺", "戈の内に立と言", *rise(s, False))
    yield s.finish(
        "𧩁",
        "二つの水で言を挟む",
        *[ink(s.part("水", 22927, x, -71, x + 289, 824), 5, 4) for x in (43, 664)],
        word(s, 768, 345, -68, 634),
    )
    yield s.finish(
        "𧩊",
        "言偏に夸の大の左右に点",
        said(s, 348),
        s.part("夸", 14078, 351, -66, 954, 837),
        drop(s, 350, 433, 481, 570),
        ink(s.stroke("㇒", 795, 443, 912, 600), 8, 4),
    )
    yield s.finish(
        "𧩑",
        "言偏に口の外を囲み月を置く",
        said(s, 361),
        mouth(s, 584, 505, 901, 811),
        s.upright(424, 371, 827),
        s.cross(455, 959, 389),
        s.part("肙", 32426, 474, -73, 903, 350, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𧩔",
        "言偏に广の下に平の下部",
        said(s, 382),
        s.part("厂", 11750, 333, -63, 945, 824),
        s.upright(626, 735, 837),
        s.part("䒑", 7005, 481, 400, 941, 677),
        solid(666, -77, 730, 416),
        s.cross(462, 952, 199, 0.67),
    )
    yield s.finish(
        "𧩘",
        "言偏に払いを三つずつ入れた羽",
        said(s, 347),
        *[s.part("司", 11925, x, -73, x + 257, 805, keep=(1,)) for x in (371, 677)],
        *[
            ink(s.stroke("㇒", x, y, x + 201, y + 208), 10, 6)
            for x in (345, 641)
            for y in (103, 321, 501)
        ],
    )
    yield s.finish(
        "𧪀",
        "言偏に上の折れと下の匚に工を入れる",
        said(s, 380),
        s.bend(423, 844, 329, 761),
        s.upright(448, -61, 394),
        s.cross(486, 956, -48),
        solid(464, 344, 868, 375),
        *[ink(s.part("工", 16667, 507, y, 824, y + 188), 4, 4) for y in (74, 464)],
    )
    yield s.finish(
        "𧪖",
        "言偏に戈の内に工と八",
        said(s, 365),
        s.part("戎", 18534, 391, -72, 961, 837, keep=(0, 1)),
        ink(s.part("工", 16667, 379, 251, 595, 508), 4, 3),
        ink(s.stroke("㇒", 340, -43, 476, 192), 8, 5),
        drop(s, 502, 30, 593, 192),
    )
    yield s.finish(
        "𧪗",
        "言偏に撇と凵の内の縦と人二つ",
        said(s, 359),
        cap(s, 383, 902, 826),
        s.cross(341, 956, 562),
        pit(s, 404, 895, 500, -71),
        solid(614, -27, 676, 762),
        *people_pair(s, 456, 84, 868, 473, 1),
    )
    yield s.finish("𧪧", "言偏に上下を閉じた斲の左", said(s, 358), shear(s))
    yield s.finish(
        "𧪱",
        "言偏に勹と日と夸",
        said(s, 353),
        s.part("勹", 11526, 382, 398, 948, 832),
        sun(s, 411, 630, 479, 713),
        s.part("夸", 14078, 371, 173, 949, 383, keep=(1,)),
        s.cross(488, 803, 195, 0.57),
        s.part("夸", 14078, 404, -77, 903, 175, keep=(2,)),
    )
    yield s.finish(
        "𧪷",
        "廿に交差を入れ言の横に斤",
        s.part("廿", 17159, 40, 375, 561, 827),
        *cross_piece(s, 211, 486, 391, 657),
        word(s, 371, 43, -64, 561),
        blade(s, 490),
    )
    yield s.finish(
        "𧪺",
        "言偏に人の下の工と四縦",
        said(s, 363),
        shelter(s, 432, 837, 343, 965),
        s.cross(502, 809, 480, 0.62),
        solid(626, 145, 683, 500),
        *[
            s.upright(x, -65 if x in (405, 853) else -48, 436, 51)
            for x in (405, 532, 726, 853)
        ],
        solid(418, 129, 880, 159),
    )
    yield s.finish(
        "𧫐",
        "言偏に厶と足の下に月",
        said(s, 356),
        s.part("厶", 11826, 372, 565, 945, 828),
        s.part("疋", 27091, 361, 288, 932, 562),
        s.part("肙", 32426, 437, -79, 896, 268, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𧫟",
        "言偏に縦二画で隹を囲んで大を置く",
        said(s, 364),
        s.part("隹", 43176, 493, 307, 954, 835),
        s.upright(407, 188, 812),
        s.cross(427, 687, 228, 0.6),
        ink(s.part("大", 14054, 354, -69, 949, 275), 3, 5),
    )
    yield s.finish(
        "𧫨",
        "言偏に广の内に屮と目",
        said(s, 342),
        s.part("广", 16900, 327, -68, 960, 838),
        s.part("屮", 15869, 513, 378, 915, 633),
        s.part("目", 27746, 497, -71, 917, 335),
    )
    yield s.finish(
        "𧫯",
        "北に厂の内に工と言を入れる",
        s.part("北", 11571, 46, 545, 951, 836),
        s.part("厂", 11750, 49, -77, 947, 531),
        ink(s.part("工", 16667, 254, 327, 880, 483), 5, 5),
        word(s, 301, 193, -66, 944),
    )
    yield s.finish(
        "𧬉",
        "日と出の下に大と言",
        sun(s, 630, 817),
        s.part("出", 11127, 140, 440, 870, 612),
        ink(broad(s, 263, 52, 942, 431), 4, 5),
        word(s, 305, 155, -74, 844),
    )
    yield s.finish("𧬑", "四人を並べた縦の下の厂の中に言", *lodging(s))
    yield s.finish(
        "𧬓",
        "㚔と横を貫く曲がりの下に言",
        s.part("大", 14054, 42, 562, 493, 835),
        drop(s, 141, 466, 217, 557),
        s.stroke("㇒", 277, 461, 406, 547),
        s.cross(66, 471, 458, 0.58),
        s.cross(48, 496, 376, 0.59),
        solid(235, 314, 294, 478),
        s.part("丮", 9574, 517, 364, 958, 817),
        s.cross(251, 831, 290, 0.58),
        word(s, 278),
    )
    yield s.finish(
        "𧬡",
        "言偏に四人を囲んで土",
        said(s, 347),
        *people_pair(s, 372, 193, 961, 728, 2),
        cap(s, 437, 920, 829),
        solid(627, 7, 678, 782),
        s.cross(359, 965, 16),
        s.cross(413, 918, 143, 0.68),
    )
    yield s.finish("𧬣", "戈の内に音と言", *rise(s, True), sun(s, 246, 488, 145, 471))
    yield s.finish(
        "𧬦",
        "言偏に二つの爭",
        said(s, 313),
        *[ink(s.part("爭", 25636, x, -71, x + 286, 831), 2, 2) for x in (331, 659)],
    )
    yield s.finish(
        "𧬭",
        "言偏に一と口と互の下に囲った交差と丁",
        said(s, 333),
        s.cross(354, 948, 753),
        mouth(s, 385, 446, 593, 690),
        s.cross(634, 925, 634, 0.55),
        s.cross(642, 928, 535, 0.52),
        s.upright(778, 448, 681),
        remap(s.upright(642, 481, 626, 54), lambda x, y: (x + (y - 491) // 6, y)),
        box(s, 399, -76, 929, 439),
        *cross_piece(s, 507, 222, 786, 353),
        s.part("丁", 9512, 477, -64, 777, 165),
    )
    yield s.finish(
        "𧬴",
        "言偏に囲いの中に交差と四点を置き下に月",
        said(s, 347),
        *column(s, 387, 384, 953, 830, -77),
    )
    yield s.finish(
        "𧬿",
        "言偏に凵で千と四人を囲む",
        said(s, 347),
        cap(s, 385, 909, 831),
        s.cross(358, 961, 577),
        pit(s, 390, 932, 508, -60),
        solid(621, -1, 682, 713),
        *people_pair(s, 468, 54, 858, 505, 2),
    )
    yield s.finish(
        "𧭁",
        "出と二人と攵の下に言",
        s.part("出", 11127, 85, 513, 462, 834),
        *[people(s, x, 323, x + 192, 506) for x in (52, 288)],
        s.part("攵", 19897, 510, 336, 953, 831),
        word(s, 311),
    )
    yield s.finish(
        "𧭄",
        "言偏に巛の下で臼と木を重ねる",
        said(s, 345),
        ink(s.part("巛", 16651, 387, 601, 918, 833), 8, 5),
        s.part("叟", 11889, 424, 234, 901, 546, keep=(3, 0)),
        solid(616, 211, 675, 571),
        ink(s.part("木", 20718, 342, -61, 945, 263), 3, 4),
    )
    yield s.finish(
        "𧭔",
        "舟偏の下は縦画。上の羽は左右とも二本の左払い。縦の下端ははねずに止める。下に人と言",
        boat(s, 362),
        wing_top(s, 376, 531, 963, 818),
        shelter(s, 322, 511, 367, 959),
        ink(word(s, 360, 389, -78, 912), 1, 1),
    )

    yield s.finish(
        "𧭕",
        "言偏に爪と丂の右に二つの巾",
        said(s, 303),
        ink(s.part("爫", 25632, 329, 543, 615, 825), 6, 4),
        ink(s.part("丂", 9513, 316, -59, 596, 497), 5, 4),
        ink(s.stroke("㇒", 642, 573, 806, 828), 8, 6),
        s.cross(696, 946, 666),
        *[
            s.part("巾", 16701, x, y, x + 268, y + 292)
            for x, y in ((684, 307), (657, -69))
        ],
    )
    yield s.finish(
        "𧭨",
        "四人を並べた縦の下の厂に工と言",
        *lodging(s, True),
        ink(s.part("工", 16667, 275, 282, 851, 391), 4, 4),
    )
