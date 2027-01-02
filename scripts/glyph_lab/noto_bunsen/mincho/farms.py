"""Farms, field boundaries and forms of 用."""

from .alternates import END, curve, line, shift, start
from .claws import claws
from .crossed_hands import mu
from .crosses import upper
from .forests import work
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .pits import pit
from .roots import wrap
from .singles import Drawing, ink
from .sprouts import shelter
from .strides import veil
from .sunshine import sun
from .tiles import floor_tile, tile


def draw(original):
    s = Drawing(original)
    yield from tiles(s)
    yield from flame(s)
    yield from holes(s)
    yield from turn(s)
    yield from use(s)
    yield from field(s)
    yield from central(s)
    yield from rise(s)
    yield from above(s)
    yield from crops(s)
    yield from last(s)


def tiles(s):
    tail = s.part("廡", 17094, 24, -78, 551, 833)
    yield s.finish(
        "𤮢",
        "廡の广の下は四つの点を離す。右は瓦",
        ink(tail[4:], 1, 1),
        ink(tail[:4], 6, 1),
        tile(s, 570),
    )
    yield s.finish(
        "𤮩",
        "亯、二つの人と干の隣に瓦",
        s.part("亯", 9759, 48, 304, 509, 833),
        *[people(s, x, 171, x + 209, 300) for x in (50, 291)],
        s.part("干", 16877, 34, -79, 508, 163),
        tile(s, 556),
    )
    yield s.finish(
        "𤮪",
        "北、冖と儿と瓦の右に火と廾",
        s.part("北", 11571, 55, 557, 511, 838),
        veil(s, 49, 380, 522, 550),
        ink(s.stroke("㇒", 71, 318, 267, 453), 7, 4),
        fit([wrap(s, 560, 360)], 303, 334, 492, 444),
        s.part("瓦", 26794, 44, -71, 493, 306),
        ink(s.part("火", 24711, 529, 378, 965, 834), 7, 7),
        s.part("廾", 17158, 493, -78, 965, 361),
    )
    yield s.finish(
        "𤮫",
        "缶のあとに爫と缶、右は瓦",
        ink(s.part("缶", 31707, 41, -30, 301, 830), 9, 0),
        ink(claws(s, 593, 829, 302, 610), 8, 6),
        ink(s.part("缶", 31707, 302, -72, 598, 555), 10, 3),
        ink(tile(s, 622), 5, 0),
    )


def flame(s):
    outer, hole, mark = floor_tile(s)
    crest = [
        unit
        for x in (479, 731)
        for unit in (
            s.post(x, 485, 608, 48, True),
            s.bend(x + 16, x + 141, 486, 608, 51),
            solid(x + 23, 508, x + 160, 534),
        )
    ]
    yield s.finish(
        "𤮳",
        "瓦の内に雚。草冠は卝の形。隹の上端を左に払う",
        ink(outer[:22] + [line(606, 739), line(606, 768)] + outer[26:], 5, 0),
        s.cross(249, 501, 739, 0.59),
        hole,
        ink(mark, 8, 1),
        s.upright(581, 680, 840, 57),
        s.upright(785, 680, 840, 57),
        s.cross(823, 953, 739, 0.51),
        crest,
        ink(s.part("雘", 43238, 456, 71, 917, 461, keep=(3, 4, 5, 6)), 2, 0),
    )
    yield s.finish(
        "𤮵",
        "耎と瓦の下は壴",
        s.part("耎", 32144, 41, 351, 515, 837),
        s.part("甓", 26906, 461, 387, 954, 814, keep=(0, 1)),
        drum(s),
    )
    yield s.finish(
        "𤮸",
        "雨冠と三つの口、田を左に置き右に瓦",
        s.part("霜", 43397, 42, 461, 558, 841, keep=(0, 1, 2, 3, 9)),
        *[mouth(s, x, 280, x + 144, 450) for x in (48, 208, 368)],
        plot(s, 84, -78, 508, 236),
        tile(s, 562),
    )


def drum(s):
    a, *g = s.part("壴", 13970, 56, -43, 946, 327)
    return [shift(a, 0, 6), *g]


def holes(s):
    yield s.finish(
        "𤮺",
        "凵の内に右まで延ばす横画と短い横画",
        pit(s, 206, 801, 828, -81),
        solid(241, 582, 764, 612),
        s.cross(253, 672, 355, 0.71),
    )
    yield s.finish(
        "𤯌",
        "广の中は𣏟と甘",
        s.part("靡", 43566, keep=(4,)),
        s.part("靡", 43566, 210, 356, 955, 684, keep=(0, 1, 2, 3, 6, 7)),
        s.part("甘", 26920, 203, -81, 957, 333),
    )
    yield s.finish(
        "𤯏",
        "甘を二つ並べ下を示形と木にする",
        *[s.part("甘", 26920, x, 353, x + 429, 832) for x in (50, 506)],
        s.part("示", 28686, 40, -77, 483, 358, keep=(1, 2, 3)),
        s.part("木", 20718, 475, -79, 963, 422),
    )
    yield s.finish(
        "𤯖",
        "二つの左払いと点、右に生",
        ink(s.stroke("㇓", 118, 276, 266, 832), 11, 4),
        s.stroke("㇀", 40, 247, 382, 387),
        ink(s.stroke("㇓", 65, -78, 467, 706), 7, 3),
        drop(s, 295, 13, 461, 279),
        s.part("生", 26931, 460, -46, 961, 839),
    )


def turn(s):
    yield s.finish("𤯳", "㪅と生を一つの右払いでつなぐ", *change(s, 839))
    yield s.finish(
        "𤯽", "弗の下に㪅と生", s.part("弗", 17202, 77, 530, 952, 837), *change(s, 513)
    )
    yield s.finish(
        "𤰀",
        "䑞と山、下は土",
        s.part("䑞", 6950, 39, -73, 597, 817),
        pit(s, 626, 908, 785, 318),
        s.upright(732, -44, 837),
        s.cross(609, 955, 167, 0.52),
        s.cross(591, 963, -47, 0.5),
    )


def change(s, t):
    p, a = s.glyph("又", 11858)[::-1]
    p[7:11] = [
        curve((653, 9), (990, -58), (1310, -58)),
        line(1490, -58),
        curve((1500, -5), (1529, 6), (1576, 35)),
        line(1578, 52),
        curve((1000, 55), (787, 59), (557, 223)),
    ]
    k = (t + 274) // 3
    return [
        s.part("丙", 9549, 48, k, 475, t),
        s.upright(241, k - 101, k + 14, 58),
        s.cross(273, 437, k - 76, 0.41),
        ink(fit([p, a], 49, -73, 962, k - 94), 4, 4),
        s.part("生", 26931, 531, 51, 950, t),
    ]


def use(s):
    yield s.finish("𤰃", "用の左上を開き中央と右だけをつなぐ", *split(s))
    yield s.finish(
        "𤰆",
        "左払いと右の縦の中央に上と縦と横二本",
        ink(s.stroke("㇓", 67, -72, 228, 803), 11, 4),
        s.upright(806, -77, 836),
        *upper(s, 452, 548, 718, 791),
        s.cross(286, 735, 537, 0.54),
        s.upright(461, 12, 504),
        *[s.cross(274, 754, y, 0.51) for y in (166, 350)],
    )
    yield s.finish(
        "𤰏",
        "甬を並べて花を下に置く",
        *[q for x in (77, 526) for q in barrel(s, x)],
        s.part("花", 33589, 50, -62, 959, 350),
    )
    yield s.finish(
        "𤰑",
        "上に亠と厶形と口、下に月と廿と用と凡",
        bar(s, 61, 727, 948, 840),
        mu(s, 111, 595, 903, 770),
        mouth(s, 206, 448, 794, 604),
        s.part("月", 20657, 38, -77, 308, 415),
        s.upright(378, 297, 425, 44),
        s.upright(522, 297, 425, 44),
        s.cross(321, 617, 366, 0.34),
        s.cross(321, 632, 284, 0.33),
        s.part("用", 26943, 338, -77, 631, 271),
        s.part("凡", 11094, 653, -74, 968, 412),
    )


def split(s):
    p = s.glyph("用", 26943)[2]
    return [
        p[:22]
        + [
            line(505, 766),
            line(505, 737),
            line(795, 737),
            line(795, 291),
            line(216, 291),
        ]
        + [
            curve((230, 409), (234, 591), (234, 769)),
            curve((256, 771), (267, 785), (269, 795)),
            line(168, 805),
            END,
        ],
        s.upright(472, 268, 835, 65),
        *[solid(x, y, 820, y + 29) for x, y in ((511, 595), (211, 431))],
    ]


def barrel(s, x):
    p, *h = s.glyph("甬", 26949)
    return [
        s.bend(x, x + 291, 618, 774, 55),
        solid(x, 651, x + 309, 676),
        fit([[start(232, 539)] + p[5:27] + [END], *h], x, 373, x + 387, 593),
    ]


def plot(s, x=133, b=-70, r=889, t=363):
    return s.part("田", 26957, x, b, r, t)


def field(s):
    yield s.finish(
        "𤰓", "短い一の右に田", s.cross(51, 411, 323, 0.73), plot(s, 441, -76, 947, 803)
    )
    yield s.finish(
        "𤰣",
        "由の下に縦曲げと横二本",
        s.part("由", 26958, 130, 390, 878, 839),
        s.stroke("㇟", 128, -44, 917, 383),
        s.cross(156, 949, 325, 0.66),
        s.cross(164, 768, 140, 0.62),
    )
    yield s.finish(
        "𤰧",
        "夕と田",
        s.part("夕", 14028, 67, 234, 828, 840),
        plot(s, 295, -72, 916, 312),
    )
    yield s.finish(
        "𤰱",
        "二本の縦で田を挟み上下を一にする",
        s.cross(51, 952, 745),
        *[s.upright(x, 67, 712) for x in (139, 805)],
        plot(s, 271, 115, 750, 676),
        s.cross(58, 948, -24),
    )


def central(s):
    yield s.finish(
        "𤰵",
        "田、一の下は曲げた縦に人",
        plot(s, 123, 429, 882, 805),
        s.cross(62, 954, 345),
        s.stroke("㇄", 154, -47, 900, 284),
        people(s, 333, 45, 802, 269),
    )
    yield s.finish(
        "𤱖",
        "甶の下に横と縦、折れ曲げ、左の縦と上がる短い横画",
        s.part("甶", 26963, 135, 401, 871, 833),
        s.cross(62, 952, 298),
        s.upright(449, 36, 329),
        s.upright(193, 36, 257),
        s.stroke("㇀", 61, -57, 741, 118),
        s.stroke("㇈", 483, -16, 931, 246),
    )
    yield s.finish(
        "𤱭",
        "折れと人、文の下に田",
        s.cross(207, 529, 733, 0.51),
        shelter(s, 525, 812),
        ink(s.part("文", 20020, 95, 309, 933, 578), 3, 6),
        plot(s, 160, -73, 838, 278),
    )


def rise(s):
    yield s.finish(
        "𤱮",
        "甶の下に短い前払いと衣の脚",
        s.part("甶", 26963, 128, 380, 871, 837),
        ink(s.stroke("㇒", 57, 159, 510, 382), 5, 4),
        robe_short(s),
    )
    yield s.finish(
        "𤱺",
        "共の二本の縦を左右に払い下は田",
        s.part("共", 10923, 67, 454, 948, 836, keep=(2, 3)),
        ink(s.stroke("㇒", 41, 212, 402, 476), 7, 5),
        ink(s.stroke("㇏", 610, 221, 967, 471), 6, 5),
        plot(s, 191, -76, 834, 330),
    )
    yield s.finish(
        "𤲉",
        "田と大の左右の払い、下に日",
        plot(s, 157, 496, 862, 812),
        broad(s, 251, 49, 965, 538),
        sun(s, -77, 282, 204, 803),
    )


def robe_short(s):
    p = s.glyph("衣", 36646)[0]
    return fit([p[:3] + [line(435, 610)] + p[15:]], 98, -78, 964, 342)


def above(s):
    yield s.finish(
        "𤲙",
        "厶と大の左右の払い、下に甾",
        mu(s, 102, 622, 905, 841),
        broad(s, 377, 41, 971, 701),
        ink(s.part("巛", 16651, 272, 239, 762, 408), 8, 3),
        plot(s, 158, -72, 840, 227),
    )
    yield s.finish(
        "𤲛",
        "上に三つの厶と人、下に田",
        mu(s, 160, 607, 854, 841),
        *[mu(s, x, 388, x + 363, 598) for x in (58, 554)],
        shelter(s, 224, 493),
        plot(s, 161, -75, 835, 351),
    )
    yield s.finish(
        "𤲮", "田、右は二つの工、曲げた横折れ鉤", plot(s, 53, 64, 348, 742), *ladder(s)
    )


def ladder(s):
    p = s.glyph("万", 9520)[0]
    return [
        s.bend(388, 850, 439, 761, 55),
        *work(s, 491, 562, 764, 700),
        s.post(429, 141, 509, 59, True),
        solid(459, 461, 873, 487),
        *work(s, 516, 259, 859, 385),
        fit([[start(104, 476), line(114, 447), *p[6:18], END]], 459, -78, 956, 216),
    ]


def crops(s):
    yield s.finish(
        "𤲷",
        "横の下に四人と縦、下を田",
        s.cross(55, 948, 704, 0.71),
        s.upright(466, 353, 842),
        *[people(s, x, y, x + 341, y + 154) for x in (83, 577) for y in (351, 530)],
        plot(s, 131, -77, 895, 335),
    )


def last(s):
    yield s.finish(
        "𤳋",
        "人の下に四人と縦、下を田",
        shelter(s, 546, 838),
        s.upright(469, 207, 660),
        *[people(s, x, y, x + 312, y + 139) for x in (112, 570) for y in (273, 422)],
        plot(s, 145, -74, 863, 274),
    )
