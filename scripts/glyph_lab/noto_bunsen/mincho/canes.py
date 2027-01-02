"""Forms of 立 and the first bamboo composites."""

from .alternates import END, line, remap, shift, start
from .crosses import plus
from .farms import plot
from .forests import foot
from .fragments import fit, solid
from .hides import blue_moon
from .hollows import good, upright
from .lips import drop
from .mouths import mouth
from .outstretched import branches
from .partners import people
from .pits import pit
from .platters import surround
from .rails import hood
from .relics import weapon
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap, ground
from .streams import river
from .sunshine import sun
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from heads(s)
    yield from middle(s)
    yield from edges(s)
    yield from flat(s)
    yield from hands(s)
    yield from west(s)
    yield from outer(s)
    yield from last(s)


def standing(s):
    return s.part("竦", 29541, 42, 4, 412, 827, keep=(0, 4, 5))


def heads(s):
    yield s.finish(
        "𥪑",
        "立の下の左に点、跳ねと払い、右は牛と曲げ",
        upright(s, 535),
        drop(s, 109, 225, 281, 473),
        s.stroke("㇀", 47, 30, 398, 242),
        s.stroke("㇓", 75, -75, 444, 558),
        wrap(s, 525, 558),
        s.part("牛", 25730, 614, 26, 944, 533),
    )
    yield s.finish(
        "𥪬",
        "立偏、右は彑、二つの払いと氺",
        standing(s),
        s.part("彑", 17323, 445, 436, 960, 839),
        *[
            ink(s.stroke("㇒", x, y, x + 242, y + 201), 5, 4)
            for x, y in ((382, 249), (525, 240))
        ],
        ink(s.part("氺", 22934, 409, -71, 964, 286), 6, 4),
    )
    yield s.finish(
        "𥪻",
        "上は耳の右に横、払い、曲げと三横画、下は立",
        s.part("耳", 32218, 36, 307, 469, 808),
        s.cross(448, 937, 665, 0.55),
        ink(s.stroke("㇓", 449, 330, 627, 829), 8, 5),
        fit([wrap(s, 540, 650)], 627, 339, 949, 588),
        *[s.cross(728, 919, y, 0.32) for y in (571, 492, 410)],
        s.part("立", 29488, 38, -58, 958, 307),
    )


def middle(s):
    yield s.finish(
        "𥫈",
        "立、二つの日、一と共",
        upright(s, 587),
        *[sun(s, 295, 572, x, x + 286) for x in (143, 568)],
        s.cross(84, 918, 241, 0.46),
        s.part("共", 10923, 37, -73, 960, 226),
    )
    yield s.finish(
        "𥫍",
        "立、二つの縦を通した二横、田と八、中に土",
        upright(s, 617),
        *[s.cross(71, 929, y, 0.42) for y in (521, 433)],
        *[s.upright(x, 402, 599, 54) for x in (332, 632)],
        s.cross(64, 947, 358, 0.5),
        plot(s, 181, 135, 835, 338),
        ink(s.stroke("㇒", 62, 4, 450, 116), 6, 5),
        drop(s, 554, 2, 954, 119),
        s.cross(327, 658, 13, 0.29),
        solid(470, -53, 531, 163),
        s.cross(124, 918, -63, 0.47),
    )
    yield s.finish(
        "𥫐",
        "立と二つの日の間に縦、冂に大と口",
        upright(s, 589),
        *[sun(s, 356, 574, x, x + 266) for x in (142, 586)],
        solid(469, 364, 531, 608),
        *surround(s, -76, 319, 128, 911),
        s.part("大", 14054, 206, 104, 809, 305),
        mouth(s, 336, -56, 691, 127),
    )


def cane(s, b=568):
    return s.part("笋", 29612, 33, b, 964, 838, keep=(3, 4))


def angle(s, x, b, r, t):
    return [s.upright(x, b - 24, t), s.cross(x + 28, r, b, 0.56)]


def edges(s):
    p = s.glyph("牙", 25722)[0]
    yield s.finish(
        "𥫻",
        "竹、横に縦、左の折れと長い右払い",
        cane(s),
        s.upright(548, -77, 621),
        s.cross(118, 905, 477, 0.55),
        fit([p[:4] + [line(934, 427)] + p[17:20] + p[30:]], 89, 162, 952, 424),
        drop(s, 275, -39, 899, 191),
    )
    yield s.finish(
        "𥬻",
        "竹に土、二つの曲げの中に横",
        cane(s),
        fit(ground(s), 48, -39, 391, 526),
        wrap(s, 419, 533),
        fit([wrap(s, 526, 514)], 611, 94, 932, 522),
        s.cross(503, 941, 294, 0.5),
    )
    yield s.finish(
        "𥭣",
        "竹の下に曲げと日、八",
        cane(s, 576),
        remap(
            s.stroke("㇄"),
            lambda x, y: (
                x - 220 if x < 445 else round(225 + (x - 445) * 2.05),
                round(-41 + (y - 42) * 0.84),
            ),
        ),
        sun(s, 193, 571, 323, 891),
        ink(s.stroke("㇒", 244, 33, 558, 178), 6, 5),
        drop(s, 634, 34, 890, 166),
    )
    yield s.finish(
        "𥭰",
        "竹の下に横と十、右の斜め鉤、下は木",
        cane(s, 580),
        s.cross(145, 799, 502, 0.47),
        ink(s.stroke("㇂", 714, 287, 937, 531), 7, 5),
        ink(s.stroke("㇓", 61, 249, 521, 462), 5, 5),
        s.cross(110, 667, 368, 0.47),
        foot(s, 259),
    )


def flat(s):
    yield s.finish(
        "𥭱",
        "竹、左下の折れの中に二つの口",
        cane(s),
        *angle(s, 112, 0, 946, 529),
        s.post(322, 68, 542, 61, True),
        s.bend(359, 752, 291, 514),
        s.bend(358, 783, 74, 306),
        solid(356, 105, 813, 131),
    )
    yield s.finish(
        "𥭷",
        "竹の下に日と亾",
        cane(s, 616),
        sun(s, 281, 601, 193, 847),
        *angle(s, 141, -22, 950, 255),
        people(s, 280, 27, 829, 274),
    )
    yield s.finish(
        "𥮢",
        "竹の下に二つの丑、縦画は直線",
        cane(s, 609),
        *[
            g
            for y in (-28, 312)
            for g in (
                s.bend(162, 736, y - 26, y + 244),
                solid(455, y + 15, 513, y + 232),
                s.cross(51, 951, y + 107, 0.5),
                solid(158, y, 774, y + 29),
            )
        ],
    )
    yield s.finish(
        "𥮪",
        "竹の下は折れに口、下に月",
        cane(s, 641),
        *angle(s, 123, 366, 942, 627),
        mouth(s, 315, 406, 830, 613),
        blue_moon(s, 187, -75, 841, 344),
    )


def hands(s):
    yield s.finish(
        "𥯺",
        "竹の下、左は大の中の二点と十、右は人",
        cane(s, 600),
        ink(s.part("大", 14054, 45, 154, 569, 592), 4, 3),
        drop(s, 43, 272, 151, 385),
        ink(s.stroke("㇒", 400, 286, 554, 403), 5, 4),
        *plus(s, 112, 95, 540, 258),
        s.part("人", 9779, 455, -76, 972, 578),
    )
    yield s.finish(
        "𥰬",
        "竹の下は勹に幸",
        cane(s, 604),
        fit([hood(s, 24, -41)], 43, -71, 937, 594),
        good(s, 119, -75, 748, 434),
    )
    yield s.finish(
        "𥰻",
        "竹の下に日、左右の払いと口",
        cane(s, 614),
        sun(s, 343, 590, 192, 818),
        s.cross(45, 967, 261, 0.47),
        *apart(s, 54, 964, 79, 386, 279),
        mouth(s, 232, -69, 799, 179),
    )
    yield s.finish(
        "𥱏",
        "竹と三横画。上の三本の縦と下の冉に横画二本を通す",
        cane(s, 623),
        *[
            s.cross(a, b, y, 0.42)
            for a, b, y in ((84, 908, 524), (113, 895, 442), (44, 944, 359))
        ],
        s.upright(278, 366, 608, 57),
        s.upright(657, 366, 608, 57),
        solid(464, 369, 522, 539),
        s.post(184, -75, 269, 60, True),
        s.bend(211, 734, 36, 269, 59),
        s.upright(464, 62, 338, 59),
        s.cross(80, 933, 156, 0.43),
        s.cross(41, 966, 60, 0.50),
        [
            start(729, 84),
            *shift(s.glyph("冉", 10954)[1][13:20], -27, 0),
            line(795, 84),
            END,
        ],
    )
    yield s.finish(
        "𥲌",
        "竹、氵と凵の中に四点と横と鉤",
        cane(s, 616),
        fit(river(s), 36, -73, 291, 586),
        pit(s, 311, 935, 439, -67),
        ink(s.stroke("㇖", 299, 429, 779, 591), 2, 4),
        ink(s.stroke("㇚", 451, 58, 699, 453), 2, 4),
        *[
            ink(drop(s, x, y, x + 132, y + 123), 5, 3)
            for x in (429, 726)
            for y in (143, 287)
        ],
    )


def apart(s, x, r, b, t, y):
    return [
        ink(s.stroke("㇒", x, b, 529, t), 7, 5),
        ink(s.stroke("㇏", 546, b, r, y), 6, 5),
    ]


def slab(s, x=309, r=645):
    return [
        *[
            s.cross(a, b, y, 0.46)
            for a, b, y in ((65, 917, 528), (94, 908, 429), (38, 964, 330))
        ],
        *[s.upright(v, 347, 622, 56) for v in (x, r)],
    ]


def west(s):
    yield s.finish(
        "𥲒",
        "竹、工の右に一と曲げ、二横と払い、下に木",
        cane(s, 608),
        s.cross(60, 390, 489, 0.47),
        solid(174, 302, 228, 516),
        s.stroke("㇀", 55, 214, 393, 366),
        s.bend(427, 737, 327, 517),
        fit([wrap(s, 524, 655)], 741, 256, 954, 514),
        ink(s.stroke("㇓", 351, 251, 615, 514), 7, 4),
        *[s.cross(390, 711, y, 0.38) for y in (346, 425)],
        foot(s, 227),
    )
    yield s.finish(
        "𥲙",
        "竹の下に三横、下に四縦と二横、中央二縦は貫通",
        cane(s, 616),
        *slab(s, 350, 582),
        s.post(163, -78, 274, 56, True),
        fit(
            [
                remap(
                    s.stroke("㇆"),
                    lambda x, y: (
                        x + round(max(0, 661 - x) * 0.67) if y < 99 else x,
                        y,
                    ),
                )
            ],
            183,
            -75,
            918,
            299,
        ),
        *[s.cross(68, 945, y, 0.5) for y in (53, 166)],
        *[solid(x, -72, x + 56, 369) for x in (350, 582)],
    )
    yield s.finish(
        "𥲦",
        "竹、一と二つの縦、四角い区画の下に大と二点",
        cane(s, 635),
        s.cross(59, 952, 569, 0.52),
        mouth(s, 135, 265, 884, 476),
        *[solid(x, 287, x + 57, 586) for x in (348, 595)],
        branches(s, 51, -72, 942, 298),
        drop(s, 141, 24, 274, 143),
        ink(s.stroke("㇒", 683, 16, 842, 137), 5, 4),
    )
    yield s.finish(
        "𥲩",
        "竹の下は大と丷、二横と左払い、右に人",
        cane(s, 611),
        ink(s.part("大", 14054, 41, 321, 573, 587), 5, 5),
        drop(s, 164, 247, 280, 354),
        ink(s.stroke("㇒", 371, 232, 506, 353), 5, 4),
        s.cross(69, 591, 197, 0.48),
        s.cross(98, 526, 74, 0.42),
        ink(s.stroke("㇓", 56, -68, 401, 216), 8, 6),
        s.part("人", 9779, 451, -78, 969, 584),
    )


def outer(s):
    yield s.finish(
        "𥳦",
        "竹と尚の下に少",
        cane(s, 644),
        s.part("尚", 15724, 126, 215, 903, 635),
        ink(s.part("少", 15713, 70, -75, 917, 280), 4, 4),
    )
    yield s.finish(
        "𥳨",
        "竹の下は尸に几と口、右に殳",
        cane(s, 638),
        s.part("尸", 15778, 52, -72, 498, 637),
        s.part("几", 11093, 184, 169, 522, 416),
        mouth(s, 168, -72, 483, 133),
        fit(weapon(s), 481, -70, 967, 611),
    )
    yield s.finish(
        "𥴂",
        "竹、田、一の下に二縦と三横の中央を縦画が貫く",
        cane(s, 628),
        plot(s, 186, 365, 831, 621),
        *[
            s.cross(x, r, y, 0.46)
            for x, r, y in (
                (109, 918, 318),
                (50, 965, 211),
                (83, 933, 103),
                (44, 958, -8),
            )
        ],
        *[solid(x, b, x + 60, 337) for x, b in ((233, 124), (473, -77), (716, 125))],
    )


def last(s):
    yield s.finish(
        "𥴓",
        "竹の下に一撇と縦、四つの人と土",
        cane(s, 649),
        cap(s, 98, 892, 619),
        solid(469, -24, 531, 564),
        *[people(s, x, y, x + 313, y + 163) for x in (148, 581) for y in (118, 312)],
        s.cross(134, 873, 57, 0.48),
        s.cross(51, 946, -49, 0.63),
    )
    yield s.finish(
        "𥴿",
        "竹の下に厂、三つの区画の下に土と口",
        cane(s, 645),
        s.part("厂", 11750, 39, -70, 954, 597),
        mouth(s, 173, 281, 873, 483),
        *[solid(x, 324, x + 56, 619) for x in (324, 573)],
        s.part("𠮷", 59552, 221, -73, 942, 298),
    )
    yield s.finish(
        "𥵐",
        "竹に横、日の両側に払いと二点、下に火",
        cane(s, 647),
        s.cross(53, 943, 521, 0.47),
        *apart(s, 36, 956, 323, 626, 539),
        drop(s, 75, 374, 211, 482),
        ink(s.stroke("㇒", 764, 384, 870, 489), 7, 4),
        sun(s, 176, 418, 229, 805),
        coal(s, 52, -77, 955, 164),
    )
