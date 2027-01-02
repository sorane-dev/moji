"""Upper frames, seals, and forms under a sloping roof."""

from .alternates import END, line, remap, start
from .crosses import upper
from .first_strokes import twins_part
from .fragments import fit, solid
from .roots import wrap
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from canopies(s)
    yield from packets(s)
    yield from seals(s)
    yield from cliffs(s)
    yield from caves(s)


def canopy(s, y=622, x=454, r=895):
    return [*upper(s, x, y - 25, r), box(s, 99, -77, 932, y + 35)]


def split(s, b, t):
    return [
        box(s, 106, b, 943, t),
        ink(s.part("儿", 10839, 210, 440, 788, t - 49), 4, 7),
    ]


def canopies(s):
    yield s.finish(
        "𠧼",
        "卜と冂に又と瓜",
        *canopy(s),
        ink(s.part("又", 11858, 212, 357, 774, 551), 4, 5),
        s.part("瓜", 26766, 201, -49, 674, 332),
    )
    yield s.finish(
        "𠧽",
        "卜の下に風構えで夕と火を囲む",
        *upper(s, 466, 619, 930),
        s.part("凬", 11106, 34, -80, 955, 684, keep=(1,)),
        ink(s.part("夕", 14028, 233, 257, 719, 584), 4, 7),
        ink(s.part("火", 24711, 180, -70, 738, 232), 5, 5),
    )
    yield s.finish(
        "𠧿",
        "冏の中に失、上に卜",
        *upper(s, 453, 618, 912),
        *split(s, -76, 672),
        ink(s.part("失", 14069, 204, -48, 681, 406), 4, 3),
    )
    p = s.glyph("衣", 36646)[0]
    yield s.finish(
        "𠨁",
        "卜と上下の冂、下は衣の裾",
        *upper(s, 452, 644, 850),
        s.post(207, 354, 668, 62, True),
        s.bend(223, 722, 354, 670),
        fit(twins_part(s.glyph), 301, 382, 685, 616),
        box(s, 76, -78, 938, 394),
        fit([p[:3] + [line(435, 610)] + p[15:]], 194, -35, 695, 364),
    )
    yield s.finish(
        "𠨂",
        "卜と勿を二つ並べる",
        *[
            p
            for x in (41, 514)
            for p in (
                *upper(s, x + 235, 494, x + 447),
                s.part("勿", 11533, x, -71, x + 441, 687),
            )
        ],
    )
    yield s.finish(
        "𠨅",
        "卜の下に日と囗、囗に夕、左下から囲む",
        *upper(s, 516, 648, 929),
        s.part("日", 20195, 258, 445, 891, 685),
        s.part("囗", 13116, 240, 100, 898, 408),
        ink(s.part("夕", 14028, 338, 176, 752, 351), 6, 8),
        s.upright(102, -71, 766),
        s.cross(139, 903, -1, 0.65),
    )
    yield s.finish(
        "𠨆",
        "冏の中は工、下は丙",
        *upper(s, 429, 639, 877),
        s.post(124, 379, 676, 64, True),
        s.bend(151, 811, 376, 676),
        ink(s.part("儿", 10839, 207, 520, 770, 659), 4, 7),
        s.cross(310, 646, 462, 0.41),
        solid(467, 390, 528, 480),
        s.cross(205, 780, 384, 0.44),
        s.part("丙", 9549, 66, -73, 953, 359),
    )
    yield s.finish(
        "𠨇",
        "左右に短い冂を設け、又を三つ、下に木",
        *upper(s, 443, 613, 874),
        s.post(88, 249, 649, 61, True),
        s.bend(107, 834, 247, 649),
        ink(s.part("又", 11858, 227, 447, 745, 571), 3, 7),
        *[ink(s.part("又", 11858, x, 265, x + 295, 418), 5, 6) for x in (186, 503)],
        s.part("木", 20718, 51, -77, 958, 251),
    )
    yield s.finish(
        "𠨈",
        "卜と冏の中に日、下に丙",
        *upper(s, 451, 666, 921),
        s.post(120, 448, 695, 61, True),
        s.bend(142, 816, 457, 695),
        ink(s.part("儿", 10839, 188, 545, 788, 683), 4, 6),
        s.part("日", 20195, 243, 323, 767, 494),
        s.part("丙", 9549, 52, -78, 956, 309),
    )


def faces(s, x, y, r, t):
    h = t - y
    a = round((x + r) / 2) - 25
    top = t - round(h * 0.19)
    return [
        s.upright(a, top - 21, t, 52),
        s.cross(a + 28, r - 12, top + 21, 0.38),
        s.part("囗", 13116, x, y, r, top),
        *[
            ink(fit(twins_part(s.glyph), x + 78, b, r - 95, b + round(h * 0.226)), 5, 6)
            for b in (y + round(h * 0.20), y + round(h * 0.458))
        ],
    ]


def packets(s):
    yield s.finish(
        "𠨋",
        "卜の下に囗と二人を上下三か所に",
        *faces(s, 214, 369, 844, 843),
        *faces(s, 72, -74, 499, 365),
        *faces(s, 525, -74, 947, 365),
    )
    yield s.finish(
        "𠨌",
        "卜と冂の中に条、その下に二つの票",
        *upper(s, 429, 669, 773),
        s.post(108, 307, 693, 62, True),
        s.bend(135, 812, 312, 693),
        ink(s.part("条", 20791, 198, 310, 777, 633), 4, 2),
        *[s.part("票", 28775, x, -79, x + 434, 292) for x in (50, 515)],
    )


def under(s, y):
    return [
        ink(s.part("大", 14054, 51, 108, 964, y), 4, 6),
        ink(s.part("㔾", 2783, 305, -68, 728, 114), 3, 6),
    ]


def seals(s):
    yield s.finish(
        "𠨍",
        "卩の左に二つの払いと右上がりの横",
        s.part("卩", 11711, 540, -79, 910, 793),
        remap(
            s.part("川", 16653, 37, -77, 359, 642, keep=(0,))[0],
            lambda x, y: (x + round(max(0, y + 82) * 0.16), y),
        ),
        remap(s.upright(124, 230, 835), lambda x, y: (x + round((y - 315) * 0.22), y)),
        s.stroke("㇀", 34, 162, 365, 317),
    )
    yield s.finish(
        "𠨓",
        "弓の最初の折れに短い縦、左右に二つ",
        *[
            p
            for x in (50, 503)
            for p in (
                s.part("弓", 17194, x, -78, x + 431, 811),
                solid(x + 151, 532, x + 205, 759),
            )
        ],
    )
    yield s.finish(
        "𠨟",
        "釆の下に左右の払い。横と左払いが交差し、下は㔾",
        ink(s.part("釆", 41255, 85, 469, 915, 839), 5, 7),
        s.cross(41, 940, 310, 0.56),
        ink(s.stroke("㇒", 48, 79, 541, 425), 6, 5),
        ink(s.stroke("㇏", 641, 152, 949, 320), 10, 9),
        ink(s.part("㔾", 2783, 294, -70, 822, 198), 6, 7),
    )
    yield s.finish(
        "𠨦",
        "頁の脚を几に替え、右は却",
        s.part("頁", 43856, 52, 491, 412, 835, keep=(2, 3, 4, 5)),
        s.part("冖", 10973, 27, 350, 418, 488),
        s.part("川", 16653, 51, -77, 216, 348, keep=(0,)),
        s.bend(147, 292, 32, 318),
        s.stroke("㇀", 273, -25, 426, 100),
        s.part("却", 11727, 450, -76, 956, 821),
    )
    yield s.finish(
        "𠨩",
        "同を臼の左右で囲い、大と㔾を下に",
        s.part("臾", 33189, 112, 412, 309, 835, keep=(2,)),
        s.part("臾", 33189, 681, 426, 899, 802, keep=(1,)),
        s.part("同", 11947, 332, 446, 661, 790),
        *under(s, 445),
    )


def cliff(s):
    return s.part("厂", 11750)


def cliffs(s):
    yield s.finish(
        "𠨰",
        "厂の中に横二本、中央から乚",
        cliff(s),
        s.bend(165, 777, 186, 540),
        solid(178, 245, 808, 273),
        wrap(s, 444, 647),
    )
    p = s.glyph("凬", 11106)[1]
    yield s.finish(
        "𠨷",
        "二段目の横から縦、内に曲がる横折れ",
        cliff(s),
        s.cross(270, 945, 596),
        solid(501, 170, 567, 610),
        s.upright(282, 106, 515),
        solid(323, 156, 864, 185),
        fit([[start(299, 767), line(308, 738)] + p[6:18] + [END]], 541, -70, 966, 458),
    )
    yield s.finish(
        "𠩀",
        "厂の中に二つの凵と縦",
        cliff(s),
        s.part("凵", 11117, 308, 342, 873, 622),
        s.part("凵", 11117, 245, 26, 951, 306),
        s.upright(556, -77, 669),
    )
    yield s.finish(
        "𠩄",
        "上を長い一、内側を二縦、一点と払い、右端に亇",
        s.cross(48, 956, 763),
        s.upright(102, -78, 690),
        s.part("川", 16653, 232, -76, 539, 684, keep=(0,)),
        ink(s.part("丶", 9586, 205, 245, 322, 454), 12, 8),
        ink(s.stroke("㇒", 273, 302, 379, 511), 6, 2),
        s.part("𠂉", 59413, 565, 327, 968, 659),
        s.part("亅", 9693, 636, -76, 885, 498),
    )
    yield s.finish(
        "𠩊",
        "厂と日、上は短い払いから二横へ",
        cliff(s),
        remap(s.upright(319, 325, 666), lambda x, y: (x + round((y - 481) * 0.22), y)),
        s.cross(359, 878, 531),
        s.cross(315, 929, 376),
        s.part("日", 20195, 295, -76, 890, 289),
    )
    yield s.finish(
        "𠩋",
        "厂の中に丷と横、短い凵の中に縦",
        cliff(s),
        s.part("丷", 9587, 383, 493, 821, 669),
        s.cross(251, 956, 423),
        solid(550, -77, 614, 447),
        s.part("凵", 11117, 292, 61, 909, 388),
    )
    yield s.finish(
        "𠩌",
        "厂の下を囗で囲い、長い払い二つに点",
        cliff(s),
        s.part("囗", 13116, 255, -68, 933, 653),
        ink(s.stroke("㇒", 343, 269, 555, 551), 4, 5),
        s.part("丶", 9586, 476, 105, 798, 432),
        s.stroke("㇒", 366, 71, 827, 527),
    )
    yield s.finish(
        "𠩍",
        "厂に一本の縦、右は土と又",
        cliff(s),
        s.upright(248, -67, 641),
        s.part("土", 13234, 378, 377, 967, 670),
        ink(s.part("又", 11858, 354, -68, 945, 341), 4, 5),
    )
    yield s.finish(
        "𠩎",
        "乍の下を一につなぐ",
        cliff(s),
        s.part("乍", 9616, 241, -3, 950, 665),
        s.cross(203, 945, -20),
    )


def caves(s):
    yield s.finish(
        "𠩖",
        "丷と厂の中に肀",
        s.part("丷", 9587, 251, 624, 731, 840),
        s.part("厂", 11750, 54, -77, 962, 681),
        s.part("肀", 32381, 253, -79, 959, 564),
    )
    yield s.finish(
        "𠩛",
        "厂の中に囗と二つの人",
        cliff(s),
        s.part("囗", 13116, 254, -72, 930, 644),
        *[ink(fit(twins_part(s.glyph), 363, y, 763, y + 202), 4, 5) for y in (96, 339)],
    )
    yield s.finish(
        "𠩞",
        "厂と内側の払い、口と子",
        cliff(s),
        s.part("尸", 15778, 181, -72, 886, 577),
        s.part("乊", 9612, 300, 528, 832, 657, keep=(2,)),
        s.part("子", 15340, 383, -77, 954, 261),
    )
    yield s.finish(
        "𠩟",
        "土に左右二人",
        cliff(s),
        s.upright(557, -19, 673),
        s.cross(247, 930, 495, 0.64),
        s.cross(244, 939, -34, 0.65),
        *[fit(twins_part(s.glyph), x, 47, x + 245, 429) for x in (262, 656)],
    )
    yield s.finish(
        "𠩩",
        "二つの折れと日の下は大",
        cliff(s),
        s.part("日", 20195, 417, 363, 900, 656),
        s.upright(267, 262, 562),
        s.bend(307, 730, 158, 311),
        s.part("大", 14054, 214, -78, 952, 291),
    )
    yield s.finish(
        "𠩮",
        "厂の内の横と払い、右下に自",
        cliff(s),
        s.cross(252, 930, 548, 0.63),
        ink(s.stroke("㇒", 213, 145, 487, 681), 4, 5),
        s.part("自", 33151, 491, -77, 907, 509),
    )
    yield s.finish(
        "𠩰",
        "二つの口を置き、下の口に十",
        cliff(s),
        s.part("口", 11898, 308, 404, 858, 674),
        s.part("口", 11898, 274, 138, 905, 365),
        s.cross(201, 943, 58, 0.56),
        solid(552, -78, 613, 202),
    )
    yield s.finish(
        "𠩽",
        "厂と二横の下に米を置き、一を引く",
        cliff(s),
        s.cross(285, 949, 582, 0.6),
        ink(s.stroke("㇄", 264, 464, 893, 613), 1, 6),
        ink(s.part("米", 30372, 224, 68, 943, 422), 3, 4),
        s.cross(202, 964, -12),
    )
    yield s.finish(
        "𠩿",
        "厂の下に田、中央に縦を通し下に二横",
        cliff(s),
        s.part("田", 26957, 254, 348, 919, 677),
        solid(542, -76, 607, 399),
        *[solid(x, 96, x + 56, 394) for x in (376, 716)],
        s.cross(204, 952, 239, 0.72),
        s.cross(224, 927, 83, 0.69),
    )
    yield s.finish(
        "𠪋",
        "厂の内に日、凵で囲んだ口、その下を丁",
        cliff(s),
        s.part("日", 20195, 282, 459, 896, 665),
        s.part("凵", 11117, 237, 92, 955, 426),
        s.part("口", 11898, 373, 227, 817, 417),
        s.part("亅", 9693, 390, -79, 612, 156),
    )
