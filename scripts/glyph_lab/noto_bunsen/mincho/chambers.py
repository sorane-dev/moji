"""Under the roof radical."""

from .alternates import END, line, remap, shift, start
from .canopies import roof
from .compact import cell, lattice
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .outstretched import branches, broad
from .partners import net, people, skirt
from .singles import Drawing, ink
from .soils import floor


def draw(original):
    s = Drawing(original)
    yield from rooms(s)
    yield from quarters(s)
    yield from pillars(s)
    yield from tables(s)
    yield from corners(s)
    yield from broad_rooms(s)
    yield from dreams(s)


def high(s):
    return roof(s, 600)


def drop_left(s, x, b, r, t):
    return ink(s.stroke("㇒", x, b, r, t), 9, 5)


def rooms(s):
    yield s.finish(
        "𡨵",
        "宀の下に大と旦",
        roof(s),
        broad(s, 291, 36, 963, 645),
        s.part("日", 20195, 228, 31, 800, 332),
        s.cross(57, 946, -45, 0.68),
    )
    p = s.glyph("先", 10853)[0]
    yield s.finish(
        "𡨷",
        "左に先の縦と一、右から人を下ろし下を長く曲げる",
        roof(s),
        fit([p[:12] + [line(571, 340), line(637, 340)] + p[26:]], 44, -79, 584, 596),
        s.stroke("㇟", 356, -43, 945, 264),
        s.part("人", 9779, 447, 72, 923, 597),
    )
    yield s.finish(
        "𡨿",
        "宀と短い払い、冈と火",
        high(s),
        drop_left(s, 424, 510, 559, 661),
        s.part("冈", 10953, 175, 229, 854, 549),
        ink(s.part("火", 24711, 50, -76, 957, 247), 4, 6),
    )
    yield s.finish(
        "𡩂",
        "宀と一の下に血、八",
        roof(s, 574),
        s.cross(153, 774, 534, 0.54),
        s.part("血", 36591, 41, 125, 962, 530),
        ink(s.part("貝", 38774, 69, -68, 932, 92, keep=(0, 1)), 5, 7),
    )
    p = s.glyph("木", 20718)[0]
    yield s.finish(
        "𡩪",
        "宀と一、二口に縦を通し中央から左右に払う",
        high(s),
        s.cross(175, 779, 571, 0.5),
        mouth(s, 207, 366, 802, 525),
        mouth(s, 142, 153, 868, 339),
        solid(463, 186, 528, 592),
        fit(
            [
                [
                    start(531, 604),
                    line(465, 604),
                    *p[9:17],
                    *p[17:21],
                    line(531, 575),
                    END,
                ]
            ],
            40,
            -80,
            960,
            212,
        ),
    )
    yield s.finish(
        "𡪒",
        "二つの巾の下に田",
        high(s),
        *[s.part("巾", 16701, x, 260, x + 419, 648) for x in (68, 524)],
        s.part("田", 26957, 201, -79, 828, 211),
    )


def paired(s, x, r, b, t):
    m = (x + r) // 2
    return [
        v
        for a, c in ((x, m - 18), (m + 8, r))
        for v in (
            s.upright((a + c) // 2 - 30, b, t, 56),
            s.cross(a, c, (b + t) // 2 - 17, 0.42 if r - x < 600 else 0.5),
        )
    ]


def quarters(s):
    p = s.stroke("㇆")
    yield s.finish(
        "𡪛",
        "宀と一、縦と折れと貝",
        high(s),
        s.cross(127, 772, 566, 0.48),
        solid(457, 394, 521, 578),
        fit(
            [
                remap(
                    p,
                    lambda x, y: (
                        645 + round((x - 473) * 0.32)
                        if 473 <= x <= 728 and y < 100
                        else x,
                        y,
                    ),
                )
            ],
            149,
            279,
            949,
            448,
        ),
        s.bend(487, 799, 402, 523, 60),
        remap(
            s.upright(104, 391, 505, 58), lambda x, y: (x + round((y - 350) * 0.22), y)
        ),
        s.part("貝", 38774, 65, -69, 900, 358),
    )
    yield s.finish(
        "𡪤",
        "分離した草冠、中央の縦と両側の工、下を二横",
        high(s),
        *paired(s, 142, 841, 467, 658),
        s.cross(47, 962, 396, 0.58),
        solid(468, 47, 529, 404),
        s.upright(467, -77, 166),
        *[solid(x, 169, x + 56, 410) for x in (239, 706)],
        s.cross(101, 419, 280, 0.44),
        s.cross(609, 951, 280, 0.5),
        s.cross(49, 962, 153, 0.6),
        s.cross(118, 887, 46, 0.52),
    )
    yield s.finish(
        "𡪴",
        "宿の下の六は中央の縦を立てる",
        s.part("宿", 15546, 50, 241, 948, 841),
        s.upright(456, 157, 270),
        s.cross(62, 939, 140, 0.67),
        ink(s.part("貝", 38774, 59, -65, 946, 112, keep=(0, 1)), 4, 6),
    )
    p = s.glyph("米", 30372)[2]
    yield s.finish(
        "𡪼",
        "宀の中に广、聿の中と米をつなぐ",
        high(s),
        s.part("广", 16900, 49, -74, 942, 657),
        s.bend(301, 787, 265, 445, 56),
        s.cross(214, 951, 351, 0.55),
        solid(298, 285, 833, 312),
        s.part("小", 15709, 403, -78, 627, 487, keep=(2,)),
        s.part("米", 30372, 316, 166, 856, 273, keep=(0, 1)),
        fit(
            [[start(465, 462)] + p[2:8] + [line(530, 424)] + p[12:21] + [END]],
            204,
            -35,
            965,
            147,
        ),
    )
    yield s.finish(
        "𡫅",
        "完、目、火の順に重ねる",
        s.part("完", 15445, 37, 423, 963, 837),
        s.part("目", 27746, 178, 128, 845, 416),
        ink(s.part("火", 24711, 50, -74, 950, 151), 4, 6),
    )
    p = s.glyph("先", 10853)[0]
    yield s.finish(
        "𡫛",
        "自と冖の下に儿と冂と口",
        high(s),
        s.part("自", 33151, 190, 332, 799, 647),
        s.part("冖", 10973, 43, 185, 950, 305),
        ink(fit([[start(363, 382), *p[9:26], END]], 72, 130, 932, 288), 3, 5),
        s.post(207, -68, 115, 60, True),
        s.bend(237, 727, -67, 89, 58),
        mouth(s, 352, -69, 635, 39),
    )


def worktops(s, b=244, t=587):
    return [
        s.part("㠭", 3620, x, y, x + 389, z, keep=(2,))
        for x in (76, 519)
        for y, z in ((b, (t + b) // 2 - 17), ((t + b) // 2 + 24, t))
    ]


def lower_people(s, t):
    return [
        ink(s.part("𠆢", 59434, 50, b, 946, h), 5, 7) for b, h in ((69, t), (-75, 81))
    ]


def pillars(s):
    yield s.finish(
        "𡫜",
        "双十、人、双十を重ねて下に仌",
        high(s),
        *paired(s, 120, 831, 491, 635),
        ink(s.part("𠆢", 59434, 45, 302, 955, 507), 4, 5),
        *paired(s, 151, 827, 202, 321),
        *lower_people(s, 221),
    )
    yield s.finish(
        "𡫝",
        "木偏の右は大と丷の下に旦",
        roof(s),
        s.part("檀", 22140, 37, -77, 355, 572, keep=(9,)),
        broad(s, 242, 343, 962, 630),
        drop(s, 341, 345, 427, 432),
        s.stroke("㇒", 787, 337, 907, 436),
        s.part("日", 20195, 467, 71, 864, 313),
        s.cross(312, 953, -36, 0.55),
    )
    yield s.finish(
        "𡫟", "四つの工、下に大", high(s), *worktops(s), branches(s, 42, -74, 956, 218)
    )
    yield s.finish(
        "𡫤",
        "宀の下は中を横画で貫き、口、一、口の順に重ねる。縦は下の口まで通し、下に女",
        roof(s, 636),
        cell(s, 222, 503, 774, 658),
        s.cross(64, 953, 568, 0.45),
        cell(s, 185, 361, 796, 453),
        s.cross(53, 951, 291, 0.43),
        cell(s, 213, 151, 791, 244),
        solid(465, 151, 526, 738),
        ink(skirt(s, 163), 2, 2),
    )

    yield s.finish(
        "𡫩",
        "宀と四つのヨ、下に大",
        high(s),
        *[
            v
            for x in (123, 520)
            for b in (200, 412)
            for v in (
                s.bend(x, x + 274, b, b + 139, 55),
                solid(x + 7, b + 61, x + 324, b + 86),
                solid(x + 15, b + 4, x + 323, b + 30),
            )
        ],
        branches(s, 39, -75, 962, 207),
    )


def tables(s):
    yield s.finish(
        "𡫮",
        "二つの工と左右の払いの下に仌",
        high(s),
        *[s.part("㠭", 3620, x, 466, x + 395, 602, keep=(2,)) for x in (76, 508)],
        s.part("夕", 14028, 43, 164, 477, 445),
        ink(s.stroke("㇏", 516, 242, 960, 437), 2, 4),
        s.stroke("㇒", 688, 309, 831, 430),
        *lower_people(s, 231),
    )
    yield s.finish(
        "𡫳",
        "工を四つ並べて廾",
        high(s),
        *worktops(s, 258, 593),
        s.part("廾", 17158, 52, -75, 948, 250),
    )
    yield s.finish(
        "𡫵",
        "宀に衣と罒と禾",
        high(s),
        ink(s.part("衣", 36646, 131, 399, 850, 635), 3, 3),
        *net(s, 127, 204, 890, 372),
        s.part("禾", 28945, 49, -78, 956, 194),
    )
    p = s.glyph("弓", 17194)[0]
    yield s.finish(
        "𡫻",
        "上に弓、区に交差を二つと土、右に示",
        high(s),
        fit([p], 107, 395, 444, 585),
        mouth(s, 83, 130, 470, 381),
        *[ink(s.part("㐅", 2451, x, 201, x + 110, 325), 4, 3) for x in (151, 266)],
        s.part("圦", 13241, 52, -67, 460, 178, keep=(0,)),
        s.part("示", 28686, 499, -63, 951, 590),
    )
    yield s.finish(
        "𡫼",
        "宀の下に四つの工と大、末尾を土にする",
        high(s),
        *worktops(s, 320, 595),
        branches(s, 33, 111, 963, 285),
        *floor(s, 125, -49),
    )


def elders(s, x, b, r, t):
    return fit(s.glyph("老", 32122), x, b, r, t, keep=True)


def plains(s):
    return [
        ink(s.part("艸", 33467, x, b, r, t, keep=(side,)), 3, 4)
        for side, x, b, r, t in (
            (0, 51, 298, 324, 638),
            (0, 50, -72, 310, 268),
            (1, 710, 319, 953, 626),
            (1, 710, -69, 951, 278),
        )
    ]


def sheep(s, x, b, r, t):
    p, q = s.glyph("羌", 31870)
    return fit([shift(p, 0, -26), q], x, b, r, t)


def corners(s):
    yield s.finish(
        "𡫾",
        "宀の下、艸を上下に二つ置き、それぞれの中央に力と仌",
        roof(s, 649),
        *plains(s),
        ink(s.part("力", 11384, 349, 342, 684, 697), 5, 5),
        *[ink(people(s, 355, b, 674, b + 180), 1, 4) for b in (126, -72)],
    )
    yield s.finish(
        "𡬁",
        "宀の下に老を三つ置く。下の二つの匕は曲げてはねる",
        roof(s, 679),
        ink(elders(s, 62, 299, 929, 665), 3, 7),
        *[ink(elders(s, x, -66, x + 441, 269), 3, 5) for x in (43, 513)],
    )
    yield s.finish(
        "𡬃",
        "宀に三つの先",
        high(s),
        ink(s.part("先", 10853, 53, 304, 944, 616), 3, 4),
        *[ink(s.part("先", 10853, x, -76, x + 424, 265), 4, 5) for x in (52, 517)],
    )
    yield s.finish(
        "𡬎",
        "宀の下に羌を三つ。いずれも羊の下から右に曲げてはねる",
        ink(roof(s, 647, 840), 0, 5),
        ink(sheep(s, 57, 341, 933, 662), 0, 4),
        *[ink(sheep(s, x, -77, x + 435, 299), 4, 3) for x in (43, 520)],
    )
    yield s.finish(
        "𡬕",
        "宀に心、その下に老を三つ",
        roof(s, 633),
        s.part("𡩋", 59893, 115, 526, 875, 673, keep=(0, 1, 2, 3)),
        elders(s, 49, 252, 961, 519),
        *[elders(s, x, -64, x + 431, 221) for x in (52, 512)],
    )


def sleeping(s):
    p = s.glyph("寢", 15620)[3]
    return [high(s), fit([p[:18] + [line(127, 368)] + p[22:]], 53, -78, 319, 648)]


def close_net(s, b):
    return [
        s.post(403, b, 453, 49, True),
        s.bend(429, 823, b, 446, 51),
        solid(434, b + 16, 846, b + 39),
        *[solid(x, b + 22, x + 46, 433) for x in (546, 681)],
    ]


def cover(s, b=189):
    return [
        *paired(s, 350, 819, 506, 625),
        *close_net(s, min(b + 98, 350)),
        s.part("冖", 10973, 329, b, 966, b + 88),
    ]


def fish(s):
    p = s.glyph("魚", 45488)
    return fit(
        [p[4], remap(p[5], lambda x, y: (x, y + 168 if y < 220 else y)), p[6], p[7]],
        334,
        340,
        889,
        649,
    )


def broad_rooms(s):
    yield s.finish(
        "𡬇",
        "宀の下に爿と夢の上部と不",
        *sleeping(s),
        *cover(s, 212),
        ink(s.part("不", 9526, 357, -76, 893, 212), 2, 4),
    )
    yield s.finish(
        "𡬋",
        "宀の下に爿、魚の上部と冖、吉",
        *sleeping(s),
        fish(s),
        s.part("冖", 10973, 326, 222, 953, 322),
        s.part("吉", 11944, 350, -77, 901, 212),
    )


def dreams(s):
    yield s.finish(
        "𡬑",
        "爿と夢の上部に吾",
        *sleeping(s),
        *cover(s, 229),
        s.part("吾", 12026, 354, -74, 890, 221),
    )
    trunk = s.part("臬", 33153, 322, -78, 975, 102, keep=(0,))[0]
    trunk[0] = start(616, 126)
    trunk[-3:-1] = [line(674, 126)]
    yield s.finish(
        "𡬒",
        "宀の下に爿。右上は卝、下に罒、冖、臬",
        *sleeping(s),
        s.upright(502, 526, 678, 55),
        solid(341, 569, 522, 596),
        s.upright(705, 526, 678, 55),
        s.cross(725, 899, 555, 0.38),
        lattice(s, 407, 413, 872, 494),
        s.part("冖", 10973, 321, 280, 960, 368),
        trunk,
        s.part("臬", 33153, 426, 100, 865, 344, keep=(1, 2, 3, 4)),
    )

    yield s.finish(
        "𡬖",
        "爿の右の草冠は横を左右の縦で止める。下に罒と冖を重ね、その下は炎",
        *sleeping(s),
        s.upright(516, 514, 653, 54),
        solid(349, 570, 539, 596),
        s.upright(666, 514, 653, 54),
        s.cross(677, 901, 562, 0.39),
        lattice(s, 390, 382, 853, 493, stem=49),
        s.part("冖", 10973, 329, 264, 970, 370),
        ink(s.part("炎", 24782, 342, -75, 927, 251), 9, 4),
    )
