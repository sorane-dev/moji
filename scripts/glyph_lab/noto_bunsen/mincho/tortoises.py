"""Fish, birds, stags and turtle variants."""

from .alternates import END, curve, line, remap, start
from .boars import curved_hook, parade
from .bodies import parcel
from .canes import angle, cane
from .compact import lattice
from .crooks import dyad
from .crossed_hands import mu
from .effort import horn
from .fins import fish
from .fragments import fit, solid
from .hems import hem
from .knots import book
from .lips import drop
from .partners import net, people
from .platters import surround
from .singles import Drawing, collect, ink
from .sprouts import shelter
from .strides import veil
from .tiers import plates
from .towns import slope
from .walking import tight
from .waterfowl import fowl, tail


def fishery(s):
    yield s.finish(
        "𮫳",
        "魚偏と升、右に点",
        fish(s, 422),
        s.part("升", 11667, 400, -78, 963, 831),
        drop(s, 841, 117, 972, 347),
    )
    a, p = s.glyph("互", 9709)
    yield s.finish(
        "𮫵",
        "魚偏に互、その内に二点",
        fish(s, 423),
        fit(
            [
                remap(
                    z,
                    lambda x, y: (
                        x - 48 + round((y - 402) * 0.044)
                        if x < 500
                        else x + 64 + round((y - 402) * 0.053),
                        y + (67 if 485 <= y <= 600 else -78 if 140 < y <= 256 else 0),
                    ),
                )
                for z in (a, p)
            ],
            388,
            -55,
            962,
            817,
        ),
        drop(s, 598, 401, 762, 524),
        drop(s, 575, 223, 732, 355),
    )
    yield s.finish(
        "𮬁",
        "魚偏と广、二縦を横で結び右に点",
        fish(s, 404),
        s.part("广", 16900, 370, -75, 961, 838),
        s.bend(456, 870, 255, 517, 55),
        solid(456, 290, 912, 317),
        *[s.upright(x, -9, 614, 52) for x in (612, 752)],
        slope(s, 466, -57, 913, 66),
        drop(s, 842, -75, 966, 184),
    )
    yield s.finish(
        "𮬇",
        "魚偏と戌、下に少を入れる",
        fish(s, 368),
        s.part("戊", 18528, 342, -76, 964, 836),
        s.cross(486, 639, 463, 0.36),
        ink(s.part("少", 15713, 474, 63, 686, 427), 5, 3),
    )
    yield s.finish(
        "𮬓",
        "魚偏。中央に罒と水、右は攵",
        ink(fish(s, 349), 4, 0),
        lattice(s, 366, 504, 662, 800, 42),
        ink(s.part("水", 22927, 413, -72, 710, 471, keep=(0,)), 7, 2),
        ink(s.part("水", 22927, 284, -15, 447, 332, keep=(1,)), 6, 2),
        ink(s.part("攵", 19897, 630, -76, 969, 837), 8, 2),
    )

    yield s.finish(
        "𮬗",
        "魚偏、右に尸と二つの田と皿",
        fish(s, 367),
        fit(collect(plates(s)), 371, -75, 955, 820),
    )


def birds(s):
    yield s.finish(
        "𮭋",
        "三点と横、二つの幺と鳥",
        drop(s, 161, 679, 291, 826),
        *dyad(s, 365, 702, 808, 828),
        s.cross(47, 953, 655, 0.62),
        *[ink(s.part("幺", 16889, x, 439, x + 393, 666), 7, 4) for x in (64, 522)],
        tail(s, 449),
    )
    yield s.finish(
        "𮭝",
        "鳥の左に竹冠、𠂉と干、丷と干",
        fit(cane(s), 47, 603, 572, 834),
        ink(s.stroke("㇒", 43, 384, 196, 578), 10, 4),
        s.cross(55, 419, 352, 0.45),
        s.post(191, 359, 482, 52),
        *dyad(s, 100, 228, 402, 327),
        s.part("干", 16877, 49, -76, 393, 211),
        curved_hook(s, 103, -70, 535, 525),
        fowl(s, 569),
    )
    yield s.finish(
        "𮭟",
        "弓の内に人を六つ、右に鳥",
        s.bend(71, 396, 636, 785),
        solid(75, 661, 440, 687),
        ink(s.stroke("㇓", 57, 477, 155, 684), 9, 4),
        fit([curved_hook(s, 76, -78, 468, 579)], 80, -76, 523, 582),
        *[
            people(s, x, y, x + 121, y + 152)
            for x in (39, 173, 307)
            for y in (143, 323)
        ],
        *[s.upright(x, -63 if x < 319 else 30, 121, 45) for x in (73, 180, 328)],
        fowl(s, 521),
    )


def antler_panel(s):
    p = s.glyph("麗", 46789)[4]
    main = (
        [start(133, 516)]
        + p[21:37]
        + [
            curve((914, 497), (870, 527), (870, 527)),
            line(823, 485),
            line(209, 485),
            line(133, 516),
            END,
        ]
    )
    return [
        main,
        s.part("麗", 46789, keep=(0, 1, 2, 3, 6, 7, 8, 9, 10)),
        *[surround(s, 533, 706, x, x + 345) for x in (99, 545)],
    ]


def deer(s):
    yield s.finish(
        "𮭴",
        "广の下に亠、三室と比、下は衣の脚",
        s.part("廣", 17099, keep=(9,)),
        s.upright(529, 595, 662),
        s.cross(171, 947, 585, 0.51),
        s.bend(165, 788, 364, 508),
        solid(167, 390, 816, 417),
        solid(374, 408, 440, 604),
        solid(624, 409, 679, 598),
        ink(s.part("比", 22767, 243, 191, 930, 383), 6, 4),
        fit(hem(s, 231), 169, -79, 955, 193),
    )
    for ch, marks in (("𮭶", False), ("𮭷", True)):
        down = (
            [s.part("黒", 46945, 198, -79, 944, 187, keep=(0, 1, 2, 3))]
            if marks
            else [mu(s, x, -52, x + 350, 156) for x in (209, 599)]
        )
        yield s.finish(
            ch,
            "麗の比を" + ("四点にする" if marks else "二つの厶にする"),
            *antler_panel(s),
            *down,
        )
    yield s.finish(
        "𮮁",
        "麥の払いの内側に曹",
        s.part("麩", 46839, keep=(0, 1, 2, 3)),
        s.part("曹", 20626, 535, 78, 965, 830),
    )
    yield s.finish(
        "𮮆",
        "麦の払いの内側に包",
        s.part("麺", 46887, keep=(0, 1)),
        *parcel(s, 448, 88, 980, 829),
    )


def nose(s):
    return [
        s.part("田", 26957, 141, 130, 892, 452),
        s.cross(131, 949, 19, 0.59),
        ink(s.stroke("㇓", 75, -64, 166, 98), 15, 6),
        s.upright(550, -76, 103),
    ]


def even(s, split):
    return [
        s.upright(483, 692, 835),
        s.cross(48, 942, 682, 0.59),
        s.part("尸", 15778, 34, 231, 406, 676),
        *(
            [
                drop(s, 423, 522, 498, 635),
                ink(s.stroke("㇒", 515, 493, 619, 658), 13, 5),
                s.upright(470, 306, 522, 52),
            ]
            if split
            else [ink(s.part("亻", 9780, 415, 303, 576, 642), 7, 5)]
        ),
        s.part("齊", 47207, 577, 297, 953, 662, keep=(5,)),
    ]


def mouths(s):
    yield s.finish(
        "𮮴", "自と田、払いと十", s.part("自", 33151, 204, 478, 801, 839), *nose(s)
    )
    yield s.finish(
        "𮮵", "白と田、払いと十", s.part("白", 27572, 204, 471, 809, 839), *nose(s)
    )
    yield s.finish(
        "𮮹",
        "鼻、右の冠に士と冖、田と厶と疋",
        s.part("䶑", 9464, keep=tuple(range(1, 10))),
        s.part("士", 13958, 473, 664, 933, 835),
        veil(s, 423, 521, 960, 644),
        s.part("田", 26957, 515, 264, 888, 548),
        mu(s, 452, 184, 895, 305),
        ink(s.part("疋", 27091, 466, -73, 961, 159), 8, 5),
    )
    yield s.finish(
        "𮮺",
        "亠に尸と亻と氏、下は冂の内に一",
        *even(s, False),
        *surround(s, -72, 269, 203, 875),
        solid(230, 78, 811, 108),
    )
    yield s.finish(
        "𮮼",
        "亠に尸と丫と氏、下は日",
        *even(s, True),
        s.part("日", 20195, 200, -72, 891, 274),
    )
    yield s.finish(
        "𮮽",
        "止の下、四つの人の周りに縦と横",
        s.upright(202, 582, 762),
        s.upright(453, 574, 839),
        s.cross(488, 860, 701, 0.52),
        s.cross(48, 944, 560, 0.66),
        *angle(s, 124, -27, 954, 533),
        *parade(s, 241, 67, 882, 510, 49),
    )


def bars(s, b=135, t=370):
    return [*book(s, 75, b, 402, t - 14), *book(s, 77, b + 257, 418, t + 229)]


def interlace(s, x, b, r, t):
    return [
        *tight(s, x, b, r, t),
        fit(s.part("鬯", 45379, keep=(0, 1, 2, 3, 5)), x + 81, b + 76, r - 89, t - 81),
    ]


def shells(s):
    yield s.finish(
        "𮯛",
        "⺈と冖、二つのヨと交差の囲いの下に曲げ",
        s.part("⺈", 1362, 131, 530, 714, 838),
        veil(s, 53, 451, 971, 612),
        *bars(s, 18, 204),
        *interlace(s, 463, 61, 905, 462),
        s.stroke("㇟", 620, -65, 967, 119),
    )
    yield s.finish(
        "𮯜",
        "丷と冂と人、左下のヨを二つにし右に囲い",
        *dyad(s, 206, 619, 810, 834),
        *surround(s, 454, 692, 106, 926),
        shelter(s, 471, 667, 191, 813),
        *bars(s, -11, 165),
        s.stroke("㇟", 435, -63, 968, 465),
        *interlace(s, 546, 57, 894, 393),
    )
    yield s.finish(
        "𮯝",
        "𠂉と罒、二つのヨ、曲げの内に刃",
        s.part("𠂉", 59413, 46, 463, 948, 835),
        *net(s, 181, 403, 877, 590),
        *bars(s, -27, 134),
        s.stroke("㇟", 444, -54, 951, 398),
        ink(s.part("刃", 11141, 550, 46, 896, 383), 7, 6),
    )
    yield s.finish(
        "𮯞",
        "⺈と冂と横、二つのヨ、曲げの内に目",
        horn(s, 58, 454, 698, 841),
        *surround(s, 442, 633, 177, 935),
        s.cross(276, 795, 473, 0.49),
        *bars(s, -7, 166),
        s.stroke("㇟", 459, -63, 970, 432),
        s.part("目", 27746, 605, 59, 889, 422),
    )
    yield s.finish(
        "𮯟",
        "⺈の下に口、中央に縦の曲げ、左右に目",
        horn(s, 42, 460, 636, 839),
        *tight(s, 196, 409, 898, 670),
        s.stroke("㇟", 448, -55, 965, 638),
        s.part("目", 27746, 103, 32, 389, 405),
        s.part("目", 27746, 581, 45, 862, 401),
    )


def draw(original):
    s = Drawing(original)
    yield from fishery(s)
    yield from birds(s)
    yield from deer(s)
    yield from mouths(s)
    yield from shells(s)
