"""Insect pairs, blood and the walking enclosure."""

from .alternates import END, curve, line, remap, start, window
from .boats import boat
from .brine import salt_boxes
from .canopies import roof
from .centre_boxes import pair as stacked_mouths
from .effort import horn
from .folded import cloak
from .fragments import fit, solid
from .granaries import cross_piece
from .lips import drop
from .moths import insect, twin_bugs
from .mouths import mouth
from .singles import Drawing, ink
from .sprouts import shelter
from .squares import box
from .strides import veil, walk
from .tigers import bug


def small_blood(s, top):
    # The top of the frame stays horizontal. Only the bottom slants.
    p = s.bend(110, 356, -2, top, 52)
    p[6:10] = [
        line(408, top - 29),
        line(439, top - 17),
        line(385, top + 24),
        line(350, top),
    ]
    return [
        p,
        s.post(73, -37, top, 51, True),
        solid(170, -21, 218, top - 15),
        solid(264, -6, 313, top - 15),
        [
            start(39, -24),
            line(54, -68),
            line(75, -56),
            line(434, 13),
            line(430, 33),
            END,
        ],
        ink([s.stroke("㇒", 173, top - 10, 269, top + 61)], 14, 6),
    ]


def raised(s, t=276):
    return [
        remap(p, lambda x, y: (x, y + round((x - 48) * 0.13)))
        for p in blood(s, t, 47, 401, -57)
    ]


def blood(s, t=279, x=46, r=962, b=-39):
    return ink(s.part("血", 36591, x, b, r, t), 3, 4)


def road(s, r=323, x=657):
    return [walk(s, r), s.part("衛", 36633, x, -77, 967, 804, keep=(1, 3))]


def cloth(s, r=403):
    return s.part("複", 36980, 32, -76, r, 832, keep=(0,))


def inner(s, t=309):
    return [ink(insect(s, x, 52, x + 292, t), 3, 3) for x in (176, 513)]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧔀",
        "虫偏に北、冖、儿、瓦の順に置く",
        bug(s, 323),
        ink(s.part("㼱", 5542, 363, 543, 953, 829, keep=(2, 3)), 5, 4),
        veil(s, 351, 330, 953, 509),
        ink(s.stroke("㇒", 374, 254, 597, 432), 13, 10),
        ink(s.stroke("㇟", 657, 265, 935, 445), 11, 8),
        ink(s.part("瓦", 26794, 389, -69, 956, 226), 3, 4),
    )
    yield s.finish(
        "𧔁",
        "二の下に中と口と二つの虫",
        s.cross(149, 866, 774, 0.66),
        s.cross(57, 938, 696, 0.68),
        mouth(s, 145, 487, 867, 660),
        solid(469, 477, 530, 717),
        mouth(s, 144, 306, 871, 469),
        *twin_bugs(s, 305),
    )
    yield s.finish(
        "𧔂",
        "宀の下に牟の下部と二つの虫",
        roof(s, 601),
        ink(s.part("厶", 11826, 222, 532, 812, 735), 4, 5),
        ink(s.part("牛", 25730, 107, 273, 912, 518), 2, 4),
        *twin_bugs(s, 278),
    )
    a, b, c, d, p = s.part("原", 11787, 42, 308, 947, 818)
    yield s.finish(
        "𧔞",
        "原のがんだれを延ばし虫二つを入れる",
        a,
        b,
        c,
        d,
        s.part("原", 11787, 42, -72, 947, 818, keep=(4,))[0][:5] + p[5:],
        *[ink(insect(s, x, -64, x + 349, 296), 3, 2) for x in (199, 581)],
    )
    a, b, c, _, d, e = s.glyph("酋", 40966)
    d = [start(213, 24)] + d[1:23] + [line(784, 24), END]
    yield s.finish(
        "𧔭",
        "西に人を入れて下に虫二つ",
        fit([a, b, c, d, e], 51, 294, 946, 835),
        ink(s.part("人", 9779, 303, 375, 703, 469), 10, 6),
        *twin_bugs(s, 289),
    )
    yield s.finish(
        "𧔰",
        "隹の下の冂に虫二つ",
        s.part("隹", 43176, 49, 408, 937, 832),
        box(s, 72, -71, 919, 406),
        *inner(s),
    )
    yield s.finish(
        "𧔱",
        "臼の下に囲った交差と禸と虫",
        ink(s.part("臼", 33186, 142, 628, 846, 834), 4, 4),
        mouth(s, 230, 453, 806, 620),
        *cross_piece(s, 346, 499, 704, 603),
        ink(s.part("禸", 28931, 49, 176, 939, 465), 4, 4),
        ink(insect(s, 88, -63, 942, 200), 4, 5),
    )
    yield s.finish(
        "𧔶",
        "舟偏に火と人と二対の点と虫",
        boat(s, 325),
        ink(s.part("火", 24711, 363, 566, 957, 838), 4, 6),
        shelter(s, 298, 535, 338, 956),
        *[
            drop(s, x, y, x + 92, y + 88)
            for x, y in ((346, 396), (422, 445), (751, 429), (822, 448))
        ],
        insect(s, 349, -65, 937, 306),
    )
    yield s.finish(
        "𧕕",
        "亡と中と亡の下に虫二つ",
        ink(s.part("亡", 9732, 85, 687, 934, 835), 2, 9),
        s.part("貴", 38808, 56, 450, 944, 660, keep=(2, 3, 4)),
        ink(s.part("亡", 9732, 75, 322, 935, 433), 2, 8),
        *twin_bugs(s, 294),
    )
    yield s.finish(
        "𧕢",
        "立の下に中と口と二つの虫",
        *stacked_mouths(
            s, (72, 616, 948, 836), (184, 443, 840, 586), (170, 269, 851, 411), 491
        ),
        *[ink(p, 2, 3) for p in twin_bugs(s, 235)],
    )
    p = s.glyph("雋", 43212)[4]
    yield s.finish(
        "𧕣",
        "雋の中に二つの虫",
        s.part("雋", 43212, 45, 497, 946, 831, keep=(0, 1, 2, 3)),
        fit(
            [
                p[:6]
                + [
                    line(361, 158),
                    line(425, 158),
                    line(425, 180),
                    line(586, 180),
                    line(586, 157),
                    line(650, 157),
                ]
                + p[14:29]
                + [line(586, 210), line(425, 210)]
                + p[31:]
            ],
            74,
            -76,
            964,
            473,
        ),
        *inner(s, 244),
    )
    p = s.part("廱", 17128, 49, 189, 941, 832)
    p[3] = s.part("廱", 17128, 44, -73, 941, 832, keep=(3,))[0][:5] + p[3][5:]
    yield s.finish("𧖇", "廱の下に虫を入れる", p, insect(s, 201, -70, 939, 172))
    yield s.finish(
        "𧖉",
        "尸の内に工四つと虫二つ",
        window(231, 641, 810, 760),
        s.part("尸", 15778, 42, -68, 920, 822, keep=(1,))[0][:4]
        + s.part("尸", 15778, 42, 222, 920, 822, keep=(1,))[0][4:],
        *[
            ink(s.part("工", 16667, x, y, x + 338, y + 141), 4, 4)
            for x in (232, 603)
            for y in (255, 418)
        ],
        *[ink(insect(s, x, -65, x + 354, 245), 4, 4) for x in (190, 578)],
    )
    yield s.finish(
        "𧖋",
        "虫偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        bug(s, 348),
        *salt_boxes(s, 390, 952, 423, 833),
    )
    yield s.finish(
        "𧖗",
        "虫偏に𧞻。中央は左に工を挟む折れ、右に爻",
        bug(s, 330),
        *cloak(s, 345),
    )

    p = s.part("書", 20625, 43, 383, 949, 834, keep=(0, 1, 2))
    yield s.finish(
        "𧗁",
        "書の上に左の三撇を添えて下に血",
        p,
        *[
            ink(s.part("乊", 9612, 65, y, 402, y + 61, keep=(2,)), 4, 4)
            for y in (158, 233, 301)
        ],
        solid(461, 235, 526, 419),
        blood(s, 191),
    )
    p, *q = s.glyph("幾", 16897)
    yield s.finish(
        "𧗇",
        "幾から人を除き、左下に血。上の横画の下は平らにする",
        p[:19] + p[26:],
        q,
        *small_blood(s, 191),
    )

    yield s.finish(
        "𧗑",
        "㚔と攴の下に血",
        ink(s.part("大", 14054, 53, 549, 478, 834), 5, 5),
        drop(s, 142, 447, 224, 527),
        ink(s.stroke("㇒", 302, 448, 420, 537), 6, 5),
        s.cross(62, 491, 407, 0.61),
        s.cross(102, 484, 320, 0.61),
        solid(235, 203, 294, 422),
        s.part("攴", 19896, 530, 243, 957, 824),
        blood(s, 244),
    )
    p, *q = s.glyph("幾", 16897)
    people = ink(s.part("人", 9779, 37, 160, 446, 407), 13, 6)[0]
    people[5:] = [curve((200, 193), (247, 263), (258, 391)), END]
    yield s.finish(
        "𧗒",
        "幾の人の左払いを横画の上まで伸ばす。その下に血",
        p[:19] + p[26:],
        q,
        people,
        ink([s.stroke("㇔", 214, 164, 450, 291)], 8, 9),
        *small_blood(s, 107),
    )

    yield s.finish(
        "𧗚",
        "書の上の下に丙二つと血",
        s.part("書", 20625, 45, 431, 946, 828, keep=(0, 1, 2)),
        *[ink(s.part("丙", 9549, x, 119, x + 422, 411), 2, 4) for x in (54, 512)],
        blood(s, 183),
    )
    yield s.finish(
        "𧗮",
        "行構えに五の下に口",
        *road(s),
        remap(s.upright(418, 407, 829), lambda x, y: (x + round((y - 407) * 0.12), y)),
        s.bend(303, 563, 391, 649),
        s.cross(278, 684, 394, 0.62),
        mouth(s, 315, -44, 654, 320),
    )
    yield s.finish(
        "𧗵",
        "行構えに玄と十",
        *road(s),
        ink(s.part("玄", 26205, 300, 177, 672, 828), 9, 4),
        s.cross(254, 713, 105, 0.68),
        s.upright(460, -72, 171),
    )
    yield s.finish(
        "𧗷",
        "行構えに求",
        *road(s, 290, 714),
        ink(s.part("救", 19937, 288, -68, 694, 836, keep=(0, 1, 2, 3)), 4, 3),
    )
    yield s.finish(
        "𧗻",
        "行構えに角頭と匚の中に夫",
        *road(s, 292, 693),
        horn(s, 249, 465, 652, 832),
        s.part("匚", 11577, 329, -60, 691, 617),
        ink(s.part("夫", 14061, 416, 75, 681, 515), 5, 2),
    )
    yield s.finish(
        "𧘒",
        "衣偏に二つの払いと横画",
        cloth(s, 414),
        s.cross(532, 833, 754, 0.59),
        s.cross(417, 963, 325),
        remap(
            s.stroke("㇓", 300, -67, 610, 563),
            lambda x, y: (x + round((563 - y) * 0.09), y),
        ),
        ink(s.stroke("㇏", 732, -74, 948, 786), 16, 4),
    )
