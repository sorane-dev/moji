"""Carriage forms, 辛, 辰, and the first 辵 compounds."""

from .alternates import END, curve, line, remap, shift, start
from .boars import pace, parade
from .bodies import wrap_top
from .canes import cane
from .compact import cell
from .crossed_hands import again
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .mouths import mouth
from .shells import crown
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .sprouts import shelter
from .summer import foot as late
from .sunshine import sun
from .tracks import carriage


def cart(s, x, b, r, t):
    return s.part("車", 39684, x, b, r, t)


def stack(s, high):
    v = 438 if high else 496
    return [
        cap(s, 344, 813, 834),
        solid(473, v, 535, 767),
        *parade(s, 36, v + 42, 969, 721, 56),
        *([s.cross(68, 920, v, 0.56)] if high else []),
        s.part("厂", 11750, 47, -68, 950, v - (27 if high else -42)),
        cart(s, 197, -74, 942, v - 82),
    ]


def split(s, x, b, r, t):
    return [
        s.part("𦥑", 60853, x, b, x + 126, t, keep=(0,)),
        s.part("𦥑", 60853, r - 127, b, r, t - 23, keep=(1,)),
    ]


def cliff(s, x=347):
    return [
        ink(s.stroke("㇓", x, -71, x + 151, 744), 10, 2),
        cap(s, x + 103, 858, 835),
        drop(s, 614, 592, 715, 718),
        drop(s, 823, 597, 963, 780),
        mouth(s, x + 127, 403, 921, 584),
    ]


def spice(s, x, b, r, t):
    return s.part("辧", 40023, x, b, r, t, keep=(0, 4, 5))


def double(s, x=384, r=659, t=837):
    return [
        s.part("辧", 40023, 34, -77, x, t, keep=(1, 2, 3)),
        s.part("辧", 40023, r, -77, 969, t, keep=(0, 4, 5)),
    ]


def sign(s, x, b, r, t):
    d = (x + r) // 2
    return [
        s.cross(x, r, t - 96, 0.47),
        s.upright(d - 25, b + 169, t, 55),
        mouth(s, x + 53, b, r - 41, t - 143),
    ]


def slope(s):
    return ink(s.part("形", 17357, 42, 433, 428, 838, keep=(0, 1, 2)), 8, 5)


def road(s):
    return [slope(s), s.part("趣", 39160, keep=(4,))]


def straight(s, oblique):
    a, p = s.glyph("辰", 40038)
    stem = (
        p[:5]
        + [line(488, 386), line(488, 57), line(328, 26)]
        + p[7:12]
        + [line(553, 79), line(553, 386), line(617, 386)]
    )
    tail = remap(p[15:19], lambda x, y: (x + round((966 - x) * 0.21), y))
    cross = (
        remap(p[19:23], lambda x, y: (x + round((966 - x) * 0.21), y))
        if oblique
        else []
    )
    return [
        a,
        stem + tail + cross + [curve((681, 265), (653, 322), (639, 386))] + p[24:],
        s.upright(265, 7, 295),
    ]


def hook(s):
    p = s.glyph("⺄", 1360)[0]
    return remap(
        p,
        lambda x, y: (
            x + round((966 - x) * 0.51) if x > 550 else x,
            y + 25 if y > 500 else y,
        ),
    )


def pole(s):
    p = s.glyph("賊", 38841)[3]
    return [
        s.glyph("賊", 38841)[0],
        [start(49, 554), line(57, 525), line(657, 525)]
        + p[3:19]
        + [line(722, 525)]
        + shift(p[20:25], 0, -80)
        + p[25:28]
        + [line(654, 554), END],
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨌏",
        "車を左下に置き、上に士と戈",
        *pole(s),
        s.cross(68, 544, 688, 0.56),
        s.upright(288, 524, 842),
        cart(s, 44, -68, 541, 486),
    )
    yield s.finish(
        "𨌝",
        "車に人、下に升と点",
        carriage(s, 439),
        shelter(s, 405, 838, 382, 963),
        s.part("升", 11667, 421, -78, 949, 487),
        drop(s, 827, 66, 950, 235),
    )
    yield s.finish(
        "𨍔",
        "士の下、車と二つの山、左の払い",
        crown(s, 43, 622, 945, 839),
        cart(s, 339, -76, 669, 609),
        *mounts(s, 52, 321, True),
        *mounts(s, 695, 948, False),
    )
    yield s.finish(
        "𨍯",
        "日に二つの縦、二横と八の下に車",
        sun(s, 557, 814, 156, 865),
        *[solid(x, 459, x + 59, 603) for x in (302, 634)],
        s.cross(84, 936, 508, 0.52),
        s.cross(38, 964, 418, 0.58),
        *out(s, 53, 300, 955, 434),
        cart(s, 127, -74, 906, 416),
    )
    yield s.finish(
        "𨍻",
        "車の左に合と尸、儿",
        s.part("合", 11943, 40, 389, 446, 825),
        s.part("尸", 15778, 43, -69, 460, 362),
        s.part("儿", 10839, 109, -49, 503, 139),
        cart(s, 480, -72, 947, 838),
    )
    yield s.finish(
        "𨎉",
        "車偏に厂の内の聿と足の脚",
        carriage(s, 376),
        ink(s.stroke("㇓", 330, -72, 544, 738), 9, 2),
        cap(s, 448, 908, 837),
        s.part("聿", 32380, 506, 156, 960, 693),
        pace(s, 419, -74, 954, 268),
    )
    yield s.finish(
        "𨎕",
        "車の横の戊の内に亼と口",
        carriage(s, 337),
        s.part("戚", 18548, 330, -72, 962, 839, keep=(3, 4)),
        ink(s.part("亼", 9781, 471, 322, 691, 580), 9, 5),
        mouth(s, 488, 122, 664, 282),
    )
    yield s.finish(
        "𨎘",
        "車の横に撇と二点、貝",
        carriage(s, 407),
        cap(s, 475, 895, 819),
        ink(s.stroke("㇒", 428, 541, 566, 749), 6, 4),
        drop(s, 648, 595, 761, 713),
        drop(s, 835, 554, 966, 741),
        s.part("貝", 38774, 397, -73, 958, 566),
    )
    yield s.finish(
        "𨎡",
        "車偏に戸の下のイと戈",
        carriage(s, 372),
        s.part("尸", 15778, 336, -72, 954, 657),
        bar(s, 374, 698, 952, 839),
        s.part("亻", 9780, 483, -62, 622, 379),
        ink(s.part("戈", 18525, 650, -64, 957, 335), 7, 4),
    )
    yield s.finish("𨎯", "撇と四人の下の厂に車", *stack(s, False))
    yield s.finish(
        "𨏁",
        "車の横の十とムと田、右に欠の上と又",
        carriage(s, 376),
        s.cross(393, 703, 669, 0.53),
        s.upright(496, 660, 829),
        ink(s.part("厶", 11826, 402, 418, 635, 646), 6, 6),
        s.part("田", 26957, 406, -53, 636, 348),
        ink(s.stroke("㇓", 670, 399, 800, 836), 9, 3),
        again(s, 675, -74, 966, 608),
    )
    yield s.finish("𨏇", "撇と四人と横の下の厂に車", *stack(s, True))
    yield s.finish(
        "𨏉",
        "竹と具の目に八、下の車",
        cane(s, 667),
        s.part("目", 27746, 203, 396, 835, 639),
        s.cross(42, 958, 343, 0.59),
        *out(s, 69, 225, 943, 361),
        cart(s, 165, -78, 846, 264),
    )
    yield s.finish(
        "𨏋",
        "車の横に三つの折れ、臼と木",
        carriage(s, 363),
        *[
            ink(s.part("𡿨", 59942, x, 598, x + 124, 837), 10, 4)
            for x in (432, 608, 785)
        ],
        *split(s, 422, 315, 934, 572),
        s.upright(643, 311, 556),
        solid(446, 310, 548, 338),
        solid(819, 310, 892, 338),
        s.part("木", 20718, 381, -77, 957, 369),
    )
    yield s.finish(
        "𨏝",
        "車偏の横に厂と点二つ、卯と又",
        carriage(s, 306),
        *cliff(s, 308),
        s.upright(508, 173, 369),
        s.cross(515, 653, 253, 0.41),
        s.stroke("㇀", 458, 165, 687, 241),
        s.upright(669, 172, 397),
        s.stroke("㇟", 735, 170, 941, 391),
        ink(s.stroke("㇒", 767, 246, 928, 332), 7, 4),
        again(s, 417, -73, 960, 133),
    )
    yield s.finish(
        "𨏤",
        "車偏の右は人と一。下に爾の冂と四つの交差。中央を縦画が貫く",
        carriage(s, 333),
        ink(shelter(s, 615, 834, 364, 959), 2, 2),
        s.cross(427, 858, 571, 0.33),
        ink(s.part("冂", 10946, 377, -70, 963, 445), 6, 2),
        solid(618, -73, 677, 587),
        ink(s.stroke("㇒", 361, 461, 552, 550), 11, 4),
        ink(drop(s, 730, 475, 943, 536), 7, 9),
        *[
            ink(s.part("爾", 25662, x, y, x + 128, y + 143, keep=(1,)), 5, 4)
            for x in (466, 711)
            for y in (51, 216)
        ],
    )
    yield s.finish(
        "𨏩",
        "月と凡の間に、二点のしんにょうの連",
        *wrap_top(s),
        ink(s.part("連", 58799, 332, -66, 659, 401, variant=0), 3, 1),
    )
    yield s.finish(
        "𨏸",
        "車偏。右は亠と二口、回、示",
        carriage(s, 351),
        bar(s, 380, 717, 966, 838),
        *[cell(s, x, 547, x + 197, 655, stem=51) for x in (402, 682)],
        cell(s, 382, 229, 923, 480, stem=55),
        cell(s, 497, 300, 799, 404, stem=53),
        s.cross(434, 880, 170, 0.36),
        ink(s.part("示", 28686, 348, -76, 975, 134, keep=(1, 2, 3)), 2, 4),
    )

    # Extend the top stroke into a rising cap, then enclose 白 and 八.
    boundary = s.part("厂", 11750, 268, -73, 1182, 659)[0]
    yield s.finish(
        "𨐂",
        "車偏。上の払いから点二つと左払い。その下に厂、臼の中に白、八と夂",
        ink(carriage(s, 336), 4, 1),
        ink(s.stroke("㇒", 363, 586, 509, 779), 6, 4),
        cap(s, 461, 921, 838),
        ink(drop(s, 619, 623, 708, 746), 9, 2),
        ink(drop(s, 792, 636, 968, 762), 8, 1),
        boundary[:5] + [line(439, 588), line(373, 588), END],
        s.cross(378, 906, 584, 0.47),
        ink(s.part("𦥑", 60853, 469, 275, 587, 547, keep=(0,)), 7, 5),
        ink(s.part("白", 27572, 628, 287, 771, 550), 10, 6),
        ink(s.part("𦥑", 60853, 812, 271, 956, 535, keep=(1,)), 8, 5),
        ink(s.part("兵", 10928, 469, 175, 687, 257, keep=(1,)), 5, 4),
        ink(s.part("兵", 10928, 722, 161, 963, 255, keep=(0,)), 6, 5),
        ink(s.part("夂", 13988, 385, -75, 967, 174), 5, 9),
    )
    yield s.finish(
        "𨐃",
        "金を上に一つ、下に二つ。車の二室の間を空ける",
        ink(fit(s.glyph("鑫", 42392), 41, 293, 947, 838, keep=False), 0, 2),
        s.cross(87, 923, 221, 0.53),
        cell(s, 175, 23, 812, 165, (92,), stem=58),
        s.cross(46, 954, -38, 0.57),
        s.upright(464, -77, 267, 63),
    )

    yield s.finish(
        "𨐰",
        "二つの辛の間に八と刀",
        *double(s, 342, 668),
        ink(s.part("八", 10910, 372, 443, 654, 808), 10, 4),
        ink(s.part("刀", 11138, 359, -57, 643, 412), 12, 4),
    )
    yield s.finish(
        "𨐳",
        "辛の横に戸と口、分の下部",
        s.part("尸", 15778, 47, -64, 516, 731),
        cap(s, 112, 518, 824),
        mouth(s, 205, 260, 504, 430),
        s.part("分", 11147, 149, -76, 515, 245),
        spice(s, 522, -75, 963, 832),
    )
    yield s.finish(
        "𨐵",
        "二つの辛の中に必",
        *double(s, 323, 678),
        ink(s.part("必", 17521, 343, -62, 653, 825), 9, 4),
    )
    yield s.finish(
        "𨐹",
        "台と辛の下に夂と火",
        ink(s.part("台", 11914, 62, 420, 453, 828), 3, 3),
        spice(s, 502, 426, 921, 821),
        late(s, 392, 61, 113, 953),
        ink(s.part("火", 24711, 95, -74, 951, 139), 4, 7),
    )
    yield s.finish(
        "𨐾",
        "折れの内に二つの辛と三、口",
        hook(s),
        s.part("辧", 40023, 27, -71, 311, 687, keep=(1, 2, 3)),
        spice(s, 550, -66, 773, 681),
        s.part("三", 9522, 336, 295, 531, 700),
        mouth(s, 345, -51, 521, 208),
    )
    yield s.finish(
        "𨑀",
        "古の上の横に二つの辛",
        *[v for x in (61, 517) for v in sign(s, x, 455, x + 423, 838)],
        *double(s, 450, 548, 473),
    )
    yield s.finish(
        "𨑁",
        "興の口を目にし、新を下に",
        s.part("興", 33206, 64, 421, 937, 826),
        solid(456, 550, 558, 576),
        s.part("新", 20083, 38, -69, 969, 372),
    )
    yield s.finish("𨑃", "辰の左縦を下げて二本とし、右払いのみ", *straight(s, False))
    yield s.finish(
        "𨑄", "辰の左縦を下げて二本とし、払いに点を添える", *straight(s, True)
    )
    yield s.finish(
        "𨑋",
        "二つの木と囟の下に辰",
        *[ink(s.part("木", 20718, x, 523, x + 309, 835), 5, 6) for x in (34, 645)],
        ink(s.part("囟", 13127, 367, 518, 632, 835), 4, 2),
        s.part("辰", 40038, 60, -68, 941, 504),
    )
    yield s.finish(
        "𨑛",
        "三つの撇に足の下と丂",
        *road(s),
        ink(s.part("丂", 9513, 469, 116, 961, 753), 4, 4),
    )
    yield s.finish(
        "𨑡", "三つの撇に足の下と土", *road(s), s.part("土", 13234, 468, 124, 940, 819)
    )
    yield s.finish(
        "𨑢",
        "三つの撇に足の下と二人",
        *road(s),
        ink(s.part("从", 9805, 394, 113, 967, 817), 6, 3),
    )


def mounts(s, x, r, left):
    return [
        s.post(x, 191, 527),
        s.upright(r - 49, 176, 541, 48),
        solid(x + 21, 222, r - 23, 248),
        ink(s.stroke("㇓", x - 19, -70, x + 147, 597), 9, 2)
        if left
        else s.upright(x + 85, -66, 609, 52),
    ]
