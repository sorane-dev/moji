"""Tiered boxes, bowls, altar and bamboo forms."""

from .altars import altar, stalk
from .alternates import END, curve, line, shift, start, window
from .bends import flick
from .canes import cane
from .canopies import roof
from .compact import cell
from .crooks import dyad, page
from .crosses import upper
from .forests import crosses
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import net
from .platters import dish
from .shells import parted
from .sickness import sick
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .towns import slope


def trunk(s):
    return [
        s.upright(64, 466, 795),
        *upper(s, 218, 521, 471, 838),
        s.cross(83, 464, 505, 0.52),
        s.cross(40, 453, 382, 0.53),
        s.cross(45, 463, 226, 0.56),
        ink(s.stroke("㇓", 42, -73, 302, 398), 12, 3),
        drop(s, 223, 9, 393, 158),
    ]


def stepped(s):
    return [
        s.upright(113, 249, 836),
        *[
            s.bend(143, x, y - 181, y, 57)
            for x, y in ((309, 782), (345, 609), (381, 440))
        ],
        solid(149, 284, 414, 312),
    ]


def plates(s):
    return [*page(s), s.part("田", 26957, 305, 166, 788, 391), dish(s, 145, 165, 949)]


def signs(s):
    p = s.glyph("耳", 32218)[3]
    yield s.finish(
        "𭺪",
        "耳の下の払いをなくし横二本を残す",
        p[:3]
        + [
            line(254, 80),
            line(264, 80),
            curve((287, 80), (320, 91), (320, 98)),
            line(320, 723),
            line(672, 723),
        ]
        + p[8:11]
        + p[15:],
        solid(290, 467, 706, 498),
        solid(289, 210, 701, 240),
    )
    yield s.finish(
        "𭺫",
        "二本の縦の下に提、右は上下に出す",
        s.cross(67, 947, 645, 0.68),
        s.post(268, 70, 656, 65),
        s.upright(665, -78, 838, 67),
        solid(312, 418, 707, 447),
        slope(s, 87, 14, 694, 157),
    )
    p = s.stroke("㇄")
    q = s.part("堂", 13560, 41, 583, 954, 839, keep=(0, 1))
    yield s.finish(
        "𭺮",
        "堂の冠、口を縦曲げで包み甘を下に",
        shift(q[0], 0, -10),
        q[1],
        s.part("口", 11898, 255, 470, 761, 643),
        fit(
            [p[:4] + [line(945, 42)] + shift(p[5:12], 368, 0) + p[12:]],
            96,
            383,
            894,
            568,
        ),
        s.part("甘", 26920, 44, -76, 958, 351),
    )
    yield s.finish(
        "𭺸",
        "尸の縦を短くして用の上に置く",
        s.part("尸", 15778, 96, 495, 866, 816),
        box(s, 143, -75, 885, 504),
        solid(176, 306, 805, 336),
        solid(175, 132, 804, 161),
        s.post(460, -65, 469),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𭻊",
        "田と豕から頭の横と中の払いを抜く",
        s.part("田", 26957, 166, 377, 853, 819),
        fit(
            [
                [start(442, 710)]
                + p[10:13]
                + [curve((430, 499), (482, 415), (489, 363))]
                + p[18:30]
                + [END]
            ],
            69,
            -78,
            605,
            437,
        ),
        ink(s.stroke("㇏", 471, -42, 951, 266), 7, 6),
        ink(s.stroke("㇒", 582, 143, 845, 338), 8, 4),
    )
    p = s.glyph("疋", 27091)[0]
    yield s.finish(
        "𭻿",
        "日を貫く縦を下の右払いにつなぐ",
        s.cross(53, 956, 714, 0.63),
        s.part("日", 20195, 198, 245, 803, 654),
        s.upright(477, 18, 840),
        s.cross(493, 933, 168, 0.54),
        ink(s.stroke("㇓", 67, -72, 259, 289), 7, 3),
        fit(
            [
                [start(206, 224), line(218, 190)]
                + p[11:17]
                + [curve((377, 71), (303, 141), (206, 224)), END]
            ],
            213,
            -58,
            952,
            234,
        ),
    )
    yield s.finish(
        "𭼃",
        "左に止の縦二つと天、右にヨと疋",
        *trunk(s),
        s.bend(517, 821, 488, 752),
        solid(533, 521, 856, 549),
        s.part("疋", 27091, 450, -73, 965, 456),
    )
    yield s.finish(
        "𭼸",
        "疒の中に美の上部。左右に払い、その下に百と厶",
        sick(s),
        s.part("美", 31873, 308, 381, 943, 678, keep=(0,)),
        ink(s.stroke("㇒", 284, 169, 585, 403), 15, 4),
        ink(s.stroke("㇏", 661, 193, 962, 401), 14, 6),
        s.cross(484, 771, 301, 0.32),
        ink(s.stroke("㇒", 541, 216, 651, 314), 12, 2),
        cell(s, 397, 71, 829, 234, (151,), stem=60),
        ink(s.stroke("㇒", 414, -14, 621, 87), 15, 4),
        slope(s, 318, -73, 842, 42),
        drop(s, 684, -74, 920, 47),
    )


def crossing(s, b=402, inner=True):
    ps = [
        ink(s.stroke("㇒", 54, b + 148, 427, 844), 10, 6),
        ink(s.stroke("㇒", 46, b, 686, 801), 7, 4),
        ink(s.stroke("㇏", 331, b + 7, 941, 771), 4, 4),
        ink(s.stroke("㇒", 637, b + 97, 815, 665), 12, 4),
        ink(s.stroke("㇒", 733, b + 46, 934, 580), 11, 3),
    ]
    if inner:
        ps.extend([s.cross(341, 667, 747, 0.48), drop(s, 222, b + 103, 406, 661)])
    return ps


def white(s):
    yield s.finish(
        "𭼾",
        "交差した払いと三つの短い払い、下に天",
        *crossing(s, 403, False),
        s.part("天", 14057, 59, -78, 958, 381),
    )
    yield s.finish(
        "𭽂",
        "交差した払いの上に点と横、下を放とする",
        *crossing(s),
        s.upright(244, 291, 406),
        fit(
            [[start(43, 647)] + s.glyph("方", 20103)[0][3:26] + [END]],
            48,
            -76,
            490,
            356,
        ),
        s.part("救", 19937, 450, -78, 973, 424, keep=(4, 5)),
    )
    yield s.finish(
        "𭽇",
        "白の下は二横に縦曲げ",
        s.part("白", 27572, 142, 375, 842, 844),
        s.part("乚", 9634, 143, -55, 917, 308),
        s.cross(169, 829, 260, 0.54),
        s.cross(163, 820, 130, 0.53),
    )
    yield s.finish(
        "𭽸",
        "皷の下に夂と点、提",
        s.part("皷", 27660, 49, 332, 951, 844),
        ink(s.part("夂", 13988, 65, 73, 958, 406), 3, 4),
        drop(s, 405, 19, 598, 101),
        slope(s, 248, -73, 751, 36),
    )
    yield s.finish(
        "𭽒",
        "白と日、下から出る短い縦",
        s.part("白", 27572, 195, 410, 843, 839),
        s.part("日", 20195, 125, 69, 891, 396),
        s.post(479, -76, 115, 69),
    )


def bowls(s):
    yield s.finish(
        "𭽼",
        "内の下に皿",
        s.upright(223, 344, 718),
        s.bend(245, 696, 338, 681),
        ink(s.stroke("㇓", 323, 356, 557, 827), 9, 3),
        drop(s, 471, 376, 675, 570),
        dish(s, 342),
    )
    p = s.glyph("夫", 14061)[0]
    yield s.finish(
        "𭾂",
        "上から丷と横、夫、皿",
        *dyad(s, 229, 665, 769, 827),
        s.cross(90, 914, 645, 0.58),
        fit(
            [
                p[:2]
                + [
                    line(347, 370),
                    curve((253, 194), (160, 61), (41, -60)),
                    line(52, -79),
                    curve((205, 22), (329, 166), (429, 370)),
                    line(513, 370),
                ]
                + p[7:15]
                + [line(448, 400), curve((481, 464), (511, 542), (538, 610))]
                + p[17:21]
                + [line(549, 639), line(608, 796), line(516, 796), line(471, 639)]
                + p[26:28]
                + [line(463, 610), curve((426, 518), (395, 458), (360, 400)), END]
            ],
            36,
            178,
            964,
            653,
        ),
        dish(s, 264),
    )
    p = s.glyph("尸", 15778)[1]
    yield s.finish(
        "𭾊",
        "尸に田、縦を中央に通して下に皿",
        fit(
            [
                p[:4] + [curve((138, 1), (214, 108), (231, 488))] + p[5:],
                window(231, 517, 807, 724),
                solid(214, 610, 847, 637),
            ],
            49,
            -73,
            912,
            745,
        ),
        s.upright(498, 235, 841),
        s.part("日", 20195, 296, 186, 792, 402),
        dish(s, 158, 177, 937),
    )
    yield s.finish(
        "𭾋",
        "目の右を段状にし、右上に横三本、下に皿",
        *stepped(s),
        s.part("𠂉", 59413, 498, 451, 938, 829),
        s.cross(571, 922, 441, 0.46),
        s.cross(528, 952, 288, 0.52),
        dish(s, 244),
    )
    yield s.finish("𭾐", "一と尸を縦でつなぎ田と皿を収める", *plates(s))


def eyes(s):
    yield s.finish(
        "𭾩",
        "目の上に千と横、左へ長い払い",
        cap(s, 145, 826, 832),
        s.post(429, 435, 752, 66),
        s.cross(162, 691, 577, 0.55),
        s.cross(63, 970, 425, 0.56),
        s.stroke("㇒", 44, 166, 901, 723),
        s.part("目", 27746, 328, -78, 809, 332),
    )
    yield s.finish(
        "𭾪",
        "罒の下に左の点と払い、右に縦の提と二つの払い",
        *net(s, 151, 528, 858, 813),
        ink(s.stroke("㇒", 138, 305, 317, 511), 9, 3),
        drop(s, 89, 183, 284, 392),
        ink(s.stroke("㇒", 46, -54, 430, 464), 10, 4),
        s.upright(494, -6, 527),
        slope(s, 369, -78, 743, 108),
        ink(s.stroke("㇏", 583, -44, 964, 477), 10, 4),
        ink(s.stroke("㇒", 702, 200, 932, 451), 10, 5),
    )
    yield s.finish(
        "𭿓",
        "撇と罒の下に土と羊",
        flick(s, 455, 721),
        *net(s, 144, 545, 866, 744),
        s.post(459, 370, 584),
        s.cross(136, 881, 456, 0.52),
        s.cross(57, 950, 357, 0.56),
        *dyad(s, 238, 220, 797, 423),
        s.cross(108, 917, 229, 0.54),
        s.cross(142, 859, 129, 0.49),
        s.cross(71, 946, 30, 0.56),
        s.post(460, -78, 253),
    )
    yield s.finish(
        "𭿥",
        "二つの目と華の横と縦",
        *[s.part("目", 27746, x, 436, x + 290, 807) for x in (150, 557)],
        s.upright(460, -77, 432),
        *[
            s.cross(x, 1002 - x, y, 0.5)
            for x, y in ((124, 356), (74, 244), (126, 131), (65, 19))
        ],
        solid(239, 140, 299, 369),
        solid(691, 138, 752, 372),
    )
    p = s.glyph("夕", 14028)[0]
    yield s.finish(
        "𭿶",
        "夕の左払いを延ばして横鉤と縦鉤を重ねる",
        [
            start(455, 839),
            curve((399, 711), (261, 523), (85, 435)),
            line(100, 416),
            curve((189, 458), (252, 487), (319, 551)),
            curve((387, 515), (428, 467), (472, 410)),
            curve((538, 389), (530, 505), (333, 568)),
        ]
        + [
            curve((354, 590), (379, 616), (391, 639)),
            line(753, 639),
            curve((552, 393), (283, 131), (44, 17)),
            line(54, -13),
            curve((326, 101), (595, 333), (864, 628)),
        ]
        + p[11:],
        s.stroke("㇖", 88, 177, 956, 417),
        s.stroke("㇚", 246, -81, 533, 372),
    )


def altars(s):
    yield s.finish(
        "𮁩",
        "示に崖と口",
        altar(s, 385),
        s.part("𠂆", 59411, 348, -77, 938, 819),
        s.part("口", 11898, 544, -78, 938, 449),
    )
    yield s.finish(
        "𮂔",
        "示に亠、空きを三段設けて田につなぐ",
        altar(s, 369),
        s.cross(374, 960, 684, 0.56),
        s.upright(625, 698, 839),
        s.post(471, 334, 698),
        s.post(789, 334, 697),
        solid(503, 560, 835, 588),
        solid(503, 448, 835, 476),
        s.part("田", 26957, 399, -76, 932, 363),
    )
    yield s.finish(
        "𮂢",
        "示と爫、冂の中に二つの爻と縦",
        altar(s, 342),
        cap(s, 427, 904, 827),
        ink(s.stroke("㇒", 384, 581, 551, 745), 8, 4),
        ink(drop(s, 581, 575, 695, 710), 10, 4),
        ink(drop(s, 770, 579, 950, 724), 9, 5),
        box(s, 389, -78, 960, 549),
        s.post(613, -76, 517),
        *[ink(p, 6, 4) for x in (467, 707) for p in crosses(s, x, 6, x + 123, 469)],
    )
    yield s.finish(
        "𮃖",
        "禾に夕、下に風構えと王",
        stalk(s, 349),
        s.part("夕", 14028, 347, 470, 879, 835),
        s.part("風", 44099, 296, -74, 963, 452, keep=(3,)),
        s.part("王", 26218, 481, -26, 776, 341),
    )
    yield s.finish(
        "𮃰",
        "人の下の横と二つの口、下に冊、右に禾",
        shelter(s, 484, 833, 40, 530),
        s.cross(206, 381, 577, 0.36),
        mouth(s, 127, 371, 455, 524),
        solid(275, 404, 328, 539),
        box(s, 101, -78, 489, 336),
        *[s.post(x, -77, 314, 48) for x in (203, 305)],
        solid(144, 132, 443, 157),
        s.part("禾", 28945, 483, -78, 971, 804),
    )


def chambers(s, b=558):
    return [roof(s, b + 65, 840), *parted(s, 47, b, 954, b + 172)]


def bamboo(s):
    yield s.finish(
        "𮄒",
        "穴の下に撇と罒、用の中央を縦で貫く",
        *chambers(s, 563),
        flick(s, 366, 478),
        *net(s, 160, 322, 849, 515),
        s.part("風", 44099, 49, -77, 953, 303, keep=(3,)),
        solid(204, 144, 799, 173),
        solid(199, 44, 799, 74),
        s.post(462, -75, 279),
    )
    yield s.finish(
        "𮄣",
        "穴、龶と罒の下に左の払いと右の鉤にそれぞれ三横",
        roof(s, 660, 841),
        *parted(s, 39, 602, 954, 744),
        *[s.cross(x, 1003 - x, y, 0.4) for x, y in ((192, 550), (152, 478), (64, 403))],
        s.post(461, 416, 597),
        s.part("罒", 31772, 150, 253, 854, 388),
        ink(s.stroke("㇓", 35, -74, 413, 285), 6, 2),
        s.stroke("㇟", 587, -67, 947, 286),
        *[solid(62, y, 345, y + 25) for y in (47, 134, 208)],
        *[s.cross(612, 917, y, 0.39) for y in (54, 127, 205)],
    )
    yield s.finish(
        "𮄿",
        "竜を上に一つ下に二つ",
        *[
            shift(p, 0, -6) if j == 1 else p
            for bounds in (
                (53, 410, 956, 843),
                (37, -66, 478, 388),
                (517, -66, 958, 388),
            )
            for j, p in enumerate(s.part("竜", 29519, *bounds))
        ],
    )
    yield s.finish(
        "𮅏",
        "竹の下にヨ、縦鉤、横鉤と払い",
        cane(s, 633),
        s.bend(190, 804, 343, 527),
        solid(205, 389, 835, 418),
        s.stroke("㇚", 263, -71, 596, 555),
        s.stroke("㇖", 158, 131, 961, 335),
        s.upright(151, 85, 315),
        ink(s.stroke("㇒", 62, -35, 504, 303), 7, 5),
    )
    p = s.glyph("表", 36653)[0]
    main = p[:3] + [line(926, 409)] + p[4:6] + [line(811, 438), line(51, 438)] + p[33:]
    yield s.finish(
        "𮅶",
        "竹の下に表と口",
        cane(s, 610),
        s.upright(463, 157, 625),
        s.cross(63, 930, 498, 0.57),
        s.post(197, 329, 455),
        s.bend(222, 746, 325, 438, 59),
        solid(235, 349, 771, 372),
        s.cross(85, 935, 276, 0.53),
        fit([main], 48, -77, 965, 220),
    )
    yield s.finish(
        "𮆴",
        "竹の下に广と二つの点、二つの縦と四点",
        cane(s, 643),
        s.cross(92, 948, 549, 0.54),
        *dyad(s, 273, 423, 789, 526),
        ink(s.stroke("㇓", 36, -75, 231, 461), 12, 4),
        s.cross(170, 937, 387, 0.43),
        s.bend(310, 798, 94, 306),
        solid(308, 103, 828, 133),
        s.cross(177, 954, 202, 0.47),
        *[s.upright(x, 99, 408, 59) for x in (412, 633)],
        s.part("灬", 24714, 224, -78, 942, 77),
    )
    yield s.finish(
        "𮆶",
        "竹の下に正と鳥、上の払いでつなぐ",
        cane(s, 645),
        s.upright(248, 415, 540),
        s.post(487, 413, 578),
        s.cross(523, 852, 475, 0.41),
        s.cross(74, 964, 563, 0.48),
        s.cross(39, 937, 404, 0.47),
        s.part("鳥", 46081, 47, -75, 959, 436),
    )
    yield s.finish(
        "𮇓",
        "交差した払いに二つの短い払い、下は米",
        *crossing(s, 389),
        s.part("米", 30372, 47, -78, 963, 440),
    )


def draw(original):
    s = Drawing(original)
    yield from signs(s)
    yield from white(s)
    yield from bowls(s)
    yield from eyes(s)
    yield from altars(s)
    yield from bamboo(s)
