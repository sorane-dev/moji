"""Sprouts, mountains and the first mountain compounds."""

from .alternates import END, line, remap, start, window
from .arches import pair
from .crossed_hands import again
from .crosses import upper
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .outstretched import branches, broad
from .partners import people
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from stems(s)
    yield from branching(s)
    yield from crowded(s)
    yield from mountains(s)
    yield from ends(s)


def stem(s, b=523):
    return s.part("屮", 15869, 121, b, 900, 838)


def shelter(s, b, t, x=39, r=960):
    return ink(s.part("𠆢", 59434, x, b, r, t), 3, 4)


def mountain(s, b=544):
    return s.part("岩", 15991, 132, b, 884, 841, keep=(0,))


def rocks(s, r=381):
    return s.part("﨑", 58808, 51, 29, r, 811, keep=(5,))


def canes(s, x, b, r, t):
    return [
        s.upright(x, (2 * b + t) // 3, t - 37, 59),
        s.upright(r - 58, (2 * b + t) // 3, t - 43, 58),
        solid(
            x + 16, b + round((t - b) * 0.44), r - 17, b + round((t - b) * 0.44) + 29
        ),
        s.stroke("㇟", (x + r) // 2 - 50, b, r + 64, t),
    ]


def first(s):
    yield s.finish(
        "𡴈",
        "横と縦から折れる鉤の中に出",
        s.cross(151, 944, 762, 0.67),
        s.post(126, 175, 794, 63, True),
        s.stroke("㇆", 157, -77, 962, 259),
        s.part("出", 11127, 252, 259, 828, 717),
    )
    yield s.finish(
        "𡴌",
        "人の中に一と縦、丷と下の囲い",
        shelter(s, 433, 834),
        s.cross(278, 727, 467, 0.58),
        solid(462, -76, 529, 482),
        *[s.upright(x, 112, 463) for x in (209, 749)],
        solid(250, 167, 794, 198),
        drop(s, 309, 249, 419, 403),
        ink(s.stroke("㇒", 578, 253, 704, 415), 8, 4),
    )
    yield s.finish(
        "𡴎",
        "屮の下に二つの折れを持つ追の上部",
        stem(s),
        s.part("𠂤", 59418, 205, -78, 862, 575),
    )
    yield s.finish(
        "𡴏",
        "屮と人と日",
        stem(s, 517),
        shelter(s, 213, 543),
        s.part("日", 20195, 226, -79, 802, 252),
    )
    yield s.finish(
        "𡴑",
        "屮と人と中",
        stem(s, 535),
        shelter(s, 247, 541),
        s.part("中", 9573, 200, -78, 832, 362),
    )


def stems(s):
    yield s.finish(
        "𡴒",
        "屮と横、大の払いの間に一、下には鉤",
        stem(s, 556),
        broad(s, 216, 38, 969, 581),
        s.cross(340, 699, 258, 0.44),
        s.part("令", 9833, 179, -74, 874, 210, keep=(2,)),
    )
    yield s.finish(
        "𡴓",
        "短い払い、交差の囲い、一と曲がりのある山形",
        ink(s.stroke("㇒", 377, 692, 537, 830), 9, 5),
        s.post(160, 439, 744, 63, True),
        s.bend(199, 763, 422, 701),
        ink(s.part("㐅", 2451, 302, 477, 718, 651), 6, 5),
        s.cross(59, 953, 422, 0.65),
        *canes(s, 158, -57, 829, 393),
    )
    yield s.finish(
        "𡴖",
        "屮の下に人、丷と干",
        stem(s),
        shelter(s, 322, 525),
        s.part("干", 16877, 51, -78, 944, 264),
        drop(s, 327, 220, 445, 343),
        ink(s.stroke("㇒", 590, 218, 712, 342), 7, 5),
    )
    yield s.finish(
        "𡴜",
        "屮と二点の間に人、下に日",
        stem(s, 562),
        ink(s.part("分", 11147, 85, 367, 928, 536, keep=(0, 1)), 6, 9),
        shelter(s, 186, 501),
        s.part("日", 20195, 214, -74, 805, 244),
    )
    yield s.finish(
        "𡴝",
        "屮と収の下部、下は大と十",
        stem(s, 590),
        s.upright(132, 408, 553),
        s.cross(144, 473, 425, 0.46),
        s.part("川", 16653, 66, 346, 390, 575, keep=(0,)),
        again(s, 516, 362, 932, 583),
        broad(s, 77, 39, 955, 326),
        s.upright(466, -75, 182),
        s.cross(314, 716, 64, 0.49),
    )
    yield s.finish(
        "𡴡",
        "上の囲いに人と縦、横の下に二口",
        *tree(s, 300),
        *pair(s, 119, -75, 912, 244, gap=60),
    )


def tree(s, b):
    if b == 300:
        middle = [s.upright(469, b, 830, 61)]
    else:
        middle = [s.upright(469, b + 285, 834, 61), s.upright(469, b + 17, b + 183, 59)]
    return [
        s.upright(152, b + 231, 746),
        s.upright(790, b + 231, 746),
        solid(184, b + 289, 820, b + 319),
        *middle,
        shelter(s, b + 67, b + 309),
        s.cross(273, 750, b + 77, 0.5),
    ]


def cluster(s, x, b, r, t):
    w = (r - x) // 2
    m = (x + r) // 2
    return [
        cap(s, x + 8, r - 11, t),
        solid(m - 27, b, m + 28, t - 79),
        *[
            people(
                s,
                a,
                b + j * (t - b - 104) // 2,
                a + w - 69,
                b + (j + 1) * (t - b - 104) // 2 - 25,
            )
            for a in (x, m + 50)
            for j in (0, 1)
        ],
    ]


def branching(s):
    yield s.finish(
        "𡴤",
        "上に四人と縦、下に屮",
        *cluster(s, 111, 347, 881, 832),
        s.part("屮", 15869, 103, -78, 910, 305),
    )
    yield s.finish(
        "𡴦",
        "屮と黑、丷を内に残す",
        stem(s, 550),
        s.part("黑", 46944, 54, -74, 959, 568),
    )
    yield s.finish(
        "𡴧",
        "屮と左右に向く縦横、人の下に亡",
        stem(s, 631),
        s.upright(252, 389, 592, 54),
        s.upright(136, 362, 525, 52),
        s.cross(282, 443, 509, 0.42),
        s.stroke("㇀", 80, 347, 452, 459),
        s.upright(686, 370, 619, 58),
        s.upright(823, 363, 582, 57),
        *[solid(566, y, 838 if y < 460 else 703, y + 30) for y in (385, 489)],
        shelter(s, 145, 371),
        s.part("亡", 9732, 284, -53, 842, 224),
    )
    yield s.finish(
        "𡴨",
        "上に芔、下に大と十",
        s.part("芔", 33520, 75, 328, 928, 839),
        broad(s, 67, 39, 954, 393),
        s.cross(271, 689, 85, 0.49),
        s.upright(468, -77, 207),
    )
    yield s.finish(
        "𡴩",
        "人の下に十、三口を並べる",
        *tree(s, 221),
        *[mouth(s, x, -67, x + 261, 234) for x in (97, 378, 661)],
    )


def crowded(s):
    yield s.finish(
        "𡴫",
        "上は屮と六の二画、下に屮と六を二組",
        stem(s, 545),
        s.cross(76, 939, 484, 0.52),
        s.upright(464, 498, 569, 59),
        ink(s.part("貝", 38774, 61, 374, 943, 476, keep=(0, 1)), 7, 7),
        *[
            v
            for x in (56, 523)
            for v in (
                s.part("屮", 15869, x, 160, x + 413, 361),
                s.part("六", 10916, x - 8, -77, x + 426, 170),
            )
        ],
    )
    yield s.finish(
        "𡴬",
        "四人と縦を二組、下は艸",
        *cluster(s, 56, 322, 491, 836),
        *cluster(s, 513, 322, 947, 836),
        s.part("艸", 33467, 64, -75, 929, 306),
    )
    yield s.finish(
        "𡴰",
        "山の右、二つの横鉤と左の縦",
        rocks(s, 373),
        s.stroke("㇆", 474, 478, 889, 804),
        s.upright(466, 175, 721),
        s.stroke("㇆", 483, -72, 950, 394),
    )
    yield s.finish(
        "𡵊",
        "山に卜と乙",
        rocks(s, 387),
        *upper(s, 607, 473, 934, 839),
        s.part("乙", 9633, 376, -52, 951, 521),
    )
    yield s.finish(
        "𡵋",
        "山の下に卜と乙",
        mountain(s, 566),
        *upper(s, 453, 323, 871, 556),
        s.part("乙", 9633, 64, -48, 947, 355),
    )


def valley(s, top):
    return [
        s.upright(147, -66, top, 60),
        s.upright(804, -65, top + 6, 59),
        solid(170, -19, 837, 11),
    ]


def mountains(s):
    yield s.finish(
        "𡵗",
        "山の下、左に短い折れ、下は大",
        mountain(s),
        s.bend(217, 731, 305, 471, 63),
        ink(s.stroke("㇒", 161, 319, 291, 528), 7, 5),
        branches(s, 38, -79, 957, 462),
    )
    yield s.finish(
        "𡶍",
        "山の中央から人を下ろし、下に亡",
        mountain(s, 574),
        shelter(s, 262, 604),
        s.part("亡", 9732, 217, -55, 875, 389),
    )
    p, q = s.glyph("氏", 22867)
    yield s.finish(
        "𡶳",
        "刀と氏の上部、横を引き下に山",
        s.part("刀", 11138, 57, 393, 498, 815),
        fit(
            [
                p[:10]
                + [line(250, 686)]
                + q[2:3]
                + p[12:13]
                + [line(949, -60), line(962, 26)]
                + p[19:20]
                + p[25:]
            ],
            510,
            402,
            957,
            831,
        ),
        s.cross(52, 962, 301, 0.71),
        s.part("山", 15875, 139, -69, 883, 276),
    )
    yield s.finish(
        "𡷓",
        "山、大の横と左右の払い、下に二本の縦を通す",
        mountain(s, 565),
        broad(s, 182, 41, 963, 575),
        s.upright(322, -76, 266),
        s.upright(648, -76, 266),
        s.cross(98, 932, 124, 0.6),
    )
    yield s.finish(
        "𡷩",
        "千と从の中に一、下に凵",
        cap(s, 135, 856, 835),
        solid(465, -10, 531, 763),
        s.cross(51, 942, 603, 0.66),
        people(s, 115, 254, 424, 540),
        people(s, 588, 254, 910, 540),
        s.cross(79, 921, 169, 0.52),
        *valley(s, 117),
    )
    yield s.finish(
        "𡸁",
        "千の中に井と一、下に凵",
        cap(s, 151, 850, 831),
        solid(469, -10, 532, 761),
        *[s.cross(61, 945, y, 0.56) for y in (574, 408, 242)],
        *[solid(x, 258, x + 57, 583) for x in (268, 698)],
        *valley(s, 175),
    )


def ends(s):
    yield s.finish(
        "𡸓",
        "屮の縦を貫き左右に二人ずつ",
        *[s.upright(x, 476, 798, 56) for x in (161, 776)],
        solid(186, 539, 806, 569),
        s.upright(460, -79, 839),
        *[people(s, x, b, x + 287, b + 246) for x in (103, 579) for b in (-32, 233)],
    )
    yield s.finish(
        "𡹽",
        "山の下に仌と曲がりに入った仌",
        mountain(s),
        *[people(s, x, y, x + 314, y + 222) for x in (66, 580) for y in (46, 294)],
        s.stroke("㇟", 456, -69, 966, 535),
    )
    p = s.glyph("良", 33454)[0]
    yield s.finish(
        "𡺒",
        "山と厂、下の艮は中の横を除く",
        mountain(s, 586),
        s.part("厂", 11750, 51, -71, 955, 585),
        s.part("亠", 9730, 248, 397, 898, 482),
        fit(
            [[start(221, 702)] + p[4:30] + [END], window(286, 363, 728, 673)],
            218,
            -65,
            941,
            363,
        ),
    )
    p = s.glyph("是", 20306)[3]
    yield s.finish(
        "𡺔",
        "是の横画と払いを左に集めて右に山を置く",
        s.part("日", 20195, 66, 418, 442, 813),
        fit(
            [
                remap(
                    p, lambda x, y: (round(x * 0.54) if y >= 140 or x <= 621 else x, y)
                )
            ],
            38,
            -74,
            948,
            411,
        ),
        s.part("山", 15875, 569, 71, 923, 838),
    )
    yield s.finish(
        "𡻲",
        "山から大の両側を下ろし下に囧",
        mountain(s, 598),
        broad(s, 302, 35, 966, 631),
        s.part("囧", 13142, 166, -78, 864, 294),
    )
