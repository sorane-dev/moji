"""Seals, crossed strokes, and summer and evening compounds."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .compact import cell
from .crosses import crossed
from .effort import horn
from .embankments import little_hill
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink
from .soils import cap, floor


def draw(original):
    s = Drawing(original)
    yield from seals(s)
    yield from corners(s)
    yield from feet(s)
    yield from winter(s)
    yield from summer(s)
    yield from evenings(s)
    yield from names(s)


def front(s):
    return [
        s.part("士", 13958, 72, 600, 932, 835),
        s.part("冖", 10973, 45, 422, 954, 559),
    ]


def base(s, y=116, t=337):
    return [
        s.post(132, y - 24, t, 59, True),
        s.bend(628, 797, y - 22, t - 30, 60),
        s.cross(152, 379, y, 0.44),
        solid(652, y, 823, y + 26),
        s.post(315, -41, y + 12, 57),
        s.post(627, -41, y + 43, 57, True),
        s.cross(47, 952, -52, 0.72),
    ]


def seal(s):
    return [
        s.part("士", 13958, 64, 621, 938, 837),
        mouth(s, 171, 397, 865, 600),
        *[solid(x, 311, x + 57, 577) for x in (344, 594)],
    ]


def high(s):
    return [
        s.part("吉", 11944, 60, 445, 928, 839),
        s.part("冖", 10973, 46, 285, 960, 431),
    ]


def gates(s):
    a, b, c, d, e, f = s.glyph("門", 42696)
    return fit(
        [
            a,
            b,
            c,
            d,
            e[:6]
            + [
                line(834, -76),
                line(847, -76),
                curve((870, -76), (893, -65), (900, -59)),
            ]
            + e[13:],
            f,
        ],
        95,
        -80,
        933,
        627,
    )


def seals(s):
    yield s.finish(
        "𡔼",
        "吉と冖、交差を入れた凵と土",
        *high(s),
        pit(s, 188, 836, 321, 109),
        ink(s.part("㐅", 2451, 279, 178, 700, 326), 8, 6),
        floor(s, 138),
    )
    yield s.finish(
        "𡔾",
        "士と冖、横と口から二本を下ろし亞の下部に合わせる",
        *front(s),
        s.cross(175, 766, 419, 0.55),
        mouth(s, 204, 237, 814, 397),
        *[solid(x, 155, x + 62, 271) for x in (350, 588)],
        *base(s, 45, 201),
        solid(149, 145, 382, 171),
    )
    yield s.finish(
        "𡕈",
        "士と三つ割りの口、下部は囲いに交差",
        *seal(s),
        *base(s, 38, 369),
        solid(146, 313, 370, 339),
        mouth(s, 248, 87, 766, 284),
        ink(s.part("㐅", 2451, 341, 138, 654, 239), 8, 7),
    )
    yield s.finish(
        "𡕉",
        "吉と冖、その中の癶に口を添えて凵で囲む",
        *high(s),
        ink(s.part("癶", 27563, 45, 132, 954, 341), 5, 8),
        solid(437, 304, 553, 329),
        mouth(s, 292, 13, 746, 171),
        pit(s, 138, 890, 104, -74),
    )
    yield s.finish(
        "𡕋",
        "士と大きな折れに二つの工、下に白",
        s.part("士", 13958, 44, 666, 952, 835),
        s.part("丮", 9574, 111, -51, 970, 622, keep=(0,)),
        s.bend(96, 615, 308, 492, 55),
        s.cross(155, 524, 388, 0.45),
        solid(278, 329, 338, 409),
        s.cross(105, 524, 320, 0.49),
        s.post(111, 95, 282, 55, True),
        s.cross(127, 601, 244, 0.45),
        s.cross(205, 567, 173, 0.47),
        solid(346, 185, 401, 260),
        fit(
            [
                s.glyph("㇆", 1842)[0][:6]
                + shift(s.glyph("㇆", 1842)[0][6:8], 99, 0)
                + s.glyph("㇆", 1842)[0][8:]
            ],
            116,
            -66,
            752,
            142,
        ),
        ink(s.part("日", 20195, 94, -73, 485, 65), 1, 3),
        ink(s.stroke("㇒", 252, 44, 330, 103), 12, 2),
    )
    yield s.finish(
        "𡕌",
        "士の下に門を置き、内に亠、口、丷と横",
        s.part("士", 13958, 65, 659, 945, 839),
        *gates(s),
        s.part("亠", 9730, 234, 217, 764, 334),
        s.part("豆", 38628, 221, -31, 778, 197, keep=(1, 2, 3, 4)),
    )


def corners(s):
    yield s.finish(
        "𡕍",
        "士と三つ割りの口、下部に吉を収める",
        *seal(s),
        s.post(125, 122, 365, 59, True),
        s.bend(613, 799, 124, 336),
        solid(143, 307, 380, 335),
        s.post(203, -35, 212, 59, True),
        s.bend(668, 729, -37, 185, 57),
        solid(221, 156, 291, 185),
        s.upright(471, 184, 396),
        s.cross(318, 679, 247, 0.38),
        s.cross(347, 638, 168, 0.36),
        mouth(s, 342, 5, 697, 139),
        s.cross(53, 944, -51, 0.76),
    )
    p = s.glyph("延", 17140)[1]
    yield s.finish(
        "𡕜",
        "夂の右に斜めの三本、下に出",
        ink(
            fit(
                [[*p[:3], line(225, 91), *p[6:12], line(208, 167), *p[29:]]],
                173,
                425,
                962,
                727,
                keep=False,
            ),
            4,
            8,
        ),
        s.stroke("㇒", 42, 543, 287, 841),
        s.stroke("㇇", 42, 389, 477, 778),
        *[ink(s.stroke("㇒", x, 451, x + 213, 812), 7, 4) for x in (390, 527, 664)],
        s.part("出", 11127, 163, -75, 884, 397),
    )
    yield s.finish(
        "𡕡",
        "二横を右の縦でつなぎ、丿と曲がりを添え下に夊",
        s.bend(114, 730, 628, 805),
        s.cross(66, 937, 607, 0.72),
        ink(s.stroke("㇒", 48, 346, 479, 614), 7, 5),
        ink(s.stroke("㇟", 513, 419, 942, 627), 2, 6),
        foot(s, 369),
    )
    yield s.finish(
        "𡕣",
        "三つの横と左の縦、その下に一と夊",
        s.post(231, 426, 829, 62, True),
        *[s.cross(258, r, y, 0.69) for y, r in ((531, 829), (650, 799), (774, 887))],
        s.cross(37, 966, 419, 0.79),
        foot(s, 393),
    )
    yield s.finish(
        "𡕪",
        "二つの折れの内側に二横、下に夊",
        s.bend(125, 818, 519, 806),
        s.bend(231, 667, 622, 683, 50),
        solid(253, 617, 692, 641),
        s.post(139, 288, 598, 58, True),
        solid(159, 548, 837, 577),
        s.post(307, 363, 509, 56, True),
        s.cross(339, 762, 463, 0.46),
        s.cross(339, 754, 383, 0.44),
        s.cross(157, 938, 301, 0.59),
        foot(s, 290),
    )


def foot(s, t=244, x=44, b=-78, r=961):
    return crossed(s, x, b, r, t)


def feet(s):
    yield s.finish(
        "𡕫",
        "折れと冂、交差の下に八と夊",
        horn(s, 61, 609, 633, 843),
        s.post(164, 385, 695, 61, True),
        s.bend(191, 788, 395, 677),
        ink(s.part("㐅", 2451, 287, 424, 706, 600), 6, 5),
        ink(s.stroke("㇒", 56, 274, 379, 418), 5, 3),
        drop(s, 585, 277, 911, 395),
        foot(s, 289),
    )
    yield s.finish(
        "𡕭",
        "吕を囲み、下に夊を置く",
        s.part("囗", 13116, 113, 295, 919, 819),
        *[mouth(s, 258, y, 751, y + 147) for y in (377, 553)],
        foot(s, 293),
    )
    yield s.finish(
        "𡕯",
        "左右に分けた臼に幺を収め、下に夊",
        s.part("叟", 11889, 81, 391, 346, 808, keep=(3,)),
        ink(s.part("幺", 16889, 361, 422, 674, 842), 9, 5),
        s.part("叟", 11889, 692, 390, 930, 817, keep=(0,)),
        foot(s, 399),
    )
    yield s.finish(
        "𡕲",
        "二対の人を土に添え、下に夊",
        s.upright(465, 315, 835),
        s.cross(76, 935, 718, 0.75),
        s.cross(41, 957, 304, 0.77),
        *[
            ink(s.part("巫", 16676, x, y, x + 300, y + 155, keep=(1,)), 9, 6)
            for x in (97, 588)
            for y in (361, 533)
        ],
        foot(s, 289),
    )
    yield s.finish(
        "𡕶",
        "北と宀、夸の上のように横を交わし下に夊",
        s.part("北", 11571, 56, 606, 944, 837),
        s.part("宀", 15418, 62, 412, 953, 592),
        s.cross(155, 567, 371, 0.42),
        ink(s.stroke("㇒", 69, 238, 505, 485), 3, 8),
        drop(s, 596, 333, 813, 427),
        s.stroke("㇟", 514, 238, 931, 389),
        foot(s, 218),
    )
    yield s.finish(
        "𡕹",
        "宀に目を二つ並べ、下に夊",
        s.part("宀", 15418, 46, 613, 957, 844),
        *[s.part("目", 27746, x, 328, x + 304, 651) for x in (120, 551)],
        foot(s, 273),
    )
    yield s.finish(
        "𡕺",
        "左に日、女と巾、右に幺と夊",
        s.part("日", 20195, 92, 580, 462, 822),
        ink(s.part("女", 14180, 35, 276, 462, 592), 5, 4),
        s.part("巾", 16701, 85, -77, 411, 294),
        ink(s.part("幺", 16889, 476, 370, 934, 836), 4, 6),
        foot(s, 334, 425, -75, 968),
    )


def claw(s):
    return [
        cap(s, 183, 822),
        ink(s.stroke("㇒", 42, 561, 261, 745), 6, 4),
        drop(s, 388, 618, 462, 701),
        drop(s, 703, 585, 924, 717),
    ]


def step(s, x=42):
    return [
        s.upright(x + 128, 247, 459, 54),
        s.upright(x + 34, 217, 385, 50),
        s.cross(x + 156, x + 285, 346, 0.39),
        s.stroke("㇀", x, 160, x + 309, 291),
    ]


def winter(s):
    yield s.finish(
        "𡕼",
        "爪の下に土と止、几、巳、下に夊",
        *claw(s),
        s.cross(268, 731, 568, 0.5),
        s.cross(65, 938, 470, 0.6),
        s.upright(464, 480, 681, 57),
        *step(s),
        s.part("几", 11093, 305, 214, 638, 439),
        s.part("巳", 16686, 674, 218, 954, 437),
        foot(s, 177),
    )
    yield s.finish(
        "𡕽",
        "爪の下に折れ、止と丿と縦と巳、下に夊",
        *claw(s),
        s.bend(159, 755, 440, 569),
        solid(173, 478, 795, 504),
        *step(s),
        s.part("川", 16653, 318, 192, 486, 482, keep=(0,)),
        solid(540, 209, 598, 501),
        s.part("巳", 16686, 647, 194, 957, 445),
        foot(s, 175),
    )
    yield s.finish(
        "𡕾",
        "百と二つの日、下に夊",
        s.part("百", 27573, 64, 499, 940, 836),
        *[s.part("日", 20195, x, 239, x + 347, 478) for x in (99, 553)],
        foot(s, 224),
    )
    yield s.finish(
        "𡕿",
        "一の下に自。中は山と几と巳、下に夊",
        s.part("頁", 43856, 56, 465, 947, 836, keep=(2, 3, 4, 5)),
        *[
            remap(p, lambda x, y: (x - 12 if y == 399 or y == 421 else x, y))
            for p in little_hill(s, 52, 209, 305, 432)
        ],
        ink(s.part("几", 11093, 322, 211, 650, 439), 2, 6),
        ink(s.part("巳", 16686, 677, 194, 966, 432), 2, 3),
        ink(foot(s, 172), 1, 4),
    )


def eve(s, r=489):
    return ink(s.part("夕", 14028, 37, -71, r, 837), 5, 1)


def summer(s):
    yield s.finish(
        "𡖀",
        "上の撇と鉤の下に尸、止と二縦と巳、下に夊",
        cap(s, 143, 819),
        s.stroke("㇚", 320, 572, 544, 762),
        ink(s.stroke("㇒", 43, 559, 344, 695), 4, 4),
        drop(s, 661, 556, 916, 710),
        [
            remap(p, lambda x, y: (x, y + round((552 - y) * 0.39) if y >= 250 else y))
            for p in s.part("尸", 15778, 26, -81, 925, 552)
        ],
        s.upright(343, 184, 343, 49),
        s.upright(238, 142, 298, 49),
        s.cross(361, 471, 247, 0.32),
        ink(s.stroke("㇀", 221, 132, 482, 211), 2, 3),
        *[solid(x, 198, x + 53, 419) for x in (511, 616)],
        ink(s.part("巳", 16686, 705, 192, 970, 367), 8, 6),
        ink(foot(s, 165, 162), 1, 3),
    )

    def short(l, b, r, t):
        d = r - l
        x = l + d * 34 // 100
        y = t - 112
        return [
            s.cross(l + 14, r - 11, t - 61, 0.52),
            [
                start(x + 64, t - 45),
                line(x + 29, y - 9),
                line(x + 76, y - 9),
                line(x + 132, t - 45),
                END,
            ],
            cell(s, l + d // 5, b + 151, r - d // 5, y, (b + 205, b + 260), stem=51),
            ink(
                fit(s.glyph("夌", 14004)[1:], l + 13, b, r - 10, b + 154, keep=False),
                7,
                7,
            ),
        ]

    yield s.finish(
        "𡖃",
        "上に夏、下に夏を二つ。三つの目の内側を二横で分ける",
        *short(64, 417, 932, 842),
        *short(25, -70, 488, 372),
        *short(507, -70, 970, 372),
    )

    yield s.finish(
        "𡖄",
        "夕の右に縦、横から縦に折れる",
        eve(s, 483),
        s.upright(543, -78, 829),
        s.bend(576, 848, 135, 637),
    )
    yield s.finish(
        "𡖆",
        "曲がりの中に夕",
        s.part("風", 44099, 50, -76, 975, 826, keep=(3,)),
        ink(s.part("夕", 14028, 241, 3, 694, 695), 4, 0),
    )
    yield s.finish(
        "𡖈",
        "コの内に縦、上下に二組",
        *[
            q
            for b in (396, -69)
            for q in (
                s.bend(102, 801, b, b + 376),
                solid(104, b + 51, 830, b + 79),
                solid(436, b + 64, 499, b + 367),
            )
        ],
    )


def many(s, r=481):
    return s.part("夥", 14052, 40, -76, r, 830, keep=(5,))


def evenings(s):
    p = s.glyph("火", 24711)[1]
    yield s.finish(
        "𡖍",
        "上に亠、火の右の払いの内に夕",
        s.part("亠", 9730, 52, 655, 948, 838),
        s.part("火", 24711, 79, 138, 217, 496, keep=(0,)),
        fit(
            [
                remap(
                    [start(584, 353)] + p[2:13] + [END],
                    lambda x, y: (x - 128 if 350 < x < 640 else x, y),
                )
            ],
            50,
            -77,
            956,
            611,
        ),
        ink(s.part("夕", 14028, 502, 162, 945, 610), 6, 5),
    )
    yield s.finish(
        "𡖕",
        "夕の右に曲がり、その中に山を二つ置く",
        eve(s, 409),
        s.part("丮", 9574, 423, -72, 967, 826, keep=(0,)),
        *[p for y in (334, -57) for p in little_hill(s, 466, y, 757, y + 352)],
    )
    yield s.finish(
        "𡖭",
        "多の右に短い撇、鉤と縦画に横画を二本通す",
        many(s, 404),
        flick(s, 610, 691),
        s.post(493, -74, 729, 63, True),
        s.stroke("㇆", 509, -74, 921, 741),
        solid(651, 12, 706, 684),
        s.cross(427, 968, 454, 0.56),
        s.cross(427, 968, 235, 0.56),
    )
    yield s.finish(
        "𡖰",
        "三つの払いと止を左に、多を右に",
        ink(s.part("彡", 17356, 27, 398, 431, 830), 4, 7),
        s.upright(251, 61, 483),
        s.upright(84, 12, 287),
        s.cross(277, 428, 227, 0.47),
        s.stroke("㇀", 32, -56, 461, 121),
        s.part("夥", 14052, 442, -77, 964, 830, keep=(5,)),
    )
    yield s.finish(
        "𡖴",
        "夕と冖の下に出、その下に兀",
        ink(s.part("夕", 14028, 138, 558, 789, 835), 8, 9),
        s.part("冖", 10973, 36, 413, 966, 609),
        s.part("出", 11127, 163, 190, 810, 478),
        s.cross(38, 962, 128, 0.7),
        s.part("儿", 10839, 43, -72, 936, 143),
    )


def small_pit(s, x, r, t, b):
    return [
        s.upright(x, b, t, 56),
        s.upright(r - 50, b, t, 56),
        solid(x + 15, b + 32, r - 26, b + 60),
    ]


def names(s):
    yield s.finish(
        "𡖸",
        "夕と冖、撇の下の二つの凵を縦で貫き、一と八",
        ink(s.part("夕", 14028, 138, 558, 789, 835), 8, 9),
        s.part("冖", 10973, 36, 413, 966, 609),
        s.part("乊", 9612, 167, 391, 774, 490, keep=(2,)),
        *small_pit(s, 188, 782, 401, 257),
        *small_pit(s, 121, 873, 240, 117),
        solid(461, 49, 526, 443),
        s.cross(37, 961, 44, 0.59),
        ink(s.stroke("㇒", 47, -64, 423, 25), 6, 9),
        drop(s, 556, -66, 919, 23),
    )
    a, b, p, h = s.glyph("夜", 14038)
    yield s.finish(
        "𡖺",
        "名の右に夜を置き、右の交差を下の払いへつなぐ",
        s.part("名", 11948, 32, -73, 407, 831),
        fit([a, b, p[:5] + [line(622, 103)] + p[8:], h], 421, -76, 969, 839),
    )
    yield s.finish(
        "𡖽",
        "多、右上に撇と横、折れの中に目",
        many(s, 404),
        s.part("𠂉", 59413, 338, 545, 963, 838),
        s.upright(436, -72, 569),
        s.cross(467, 957, -22, 0.52),
        s.part("目", 27746, 590, 70, 911, 585),
    )
