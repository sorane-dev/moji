"""Insect pairs and complex insect compounds."""

from .alternates import shift
from .bends import flick
from .crossed_hands import again
from .effort import horn
from .fragments import solid
from .granaries import cross_piece, rice
from .linens import cloth_part
from .lips import drop
from .mansions import house
from .mouths import mouth
from .outstretched import broad
from .partners import net
from .pits import knife, pit
from .platters import surround
from .singles import Drawing, ink
from .squares import box
from .strides import veil
from .tigers import bug


def insect(s, x, b, r, t):
    return s.part("虫", 35789, x, b, r, t)


def compressed(s, *rect):
    a, p, b = insect(s, *rect)
    # Lower the foot while keeping the last stroke clear of the next 虫.
    p = p[:26] + shift(p[26:27], 0, 7) + shift(p[27:29], 0, -7) + p[29:]
    return ink([a, p, b], 4, 5)


def twin_bugs(s, t=316):
    return [ink(insect(s, x, -66, x + 433, t), 3, 3) for x in (48, 512)]


def base(s, x, b, r, t):
    return [
        s.cross(x, r, b, 0.64),
        s.cross(x + 19, r - 21, (t + b) // 2 - 1, 0.48),
        s.upright((x + r) // 2 - 32, b + 14, t),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧌫",
        "虫偏に左右の離れた臼と縦画",
        bug(s, 396),
        s.part("叟", 11889, 420, 126, 965, 687, keep=(0, 3)),
        s.upright(658, -78, 835),
    )
    yield s.finish(
        "𧌵",
        "虫偏に巛と月と立刀",
        bug(s, 342),
        ink(s.part("巛", 16651, 338, 488, 719, 837), 8, 4),
        s.part("肙", 32426, 398, -72, 667, 460, keep=(0, 1, 2)),
        knife(s, 737, -73, 926, 825),
    )
    yield s.finish(
        "𧍹",
        "虫偏に凵で囲む一と自",
        bug(s, 368),
        pit(s, 396, 901, 662, -70),
        s.cross(382, 947, 732),
        s.part("自", 33151, 517, 96, 807, 761),
    )
    yield s.finish(
        "𧍺",
        "虫偏に背を合わせた二つのヨ",
        bug(s, 385),
        s.post(459, 469, 811),
        s.cross(487, 804, 746),
        s.cross(488, 799, 625),
        s.cross(471, 905, 503),
        s.upright(852, 390, 831),
        ink(s.stroke("㇓", 351, -72, 525, 399), 9, 4),
        s.bend(493, 821, -60, 326),
        solid(559, 175, 849, 205),
        solid(568, 28, 841, 57),
    )
    yield s.finish(
        "𧍽",
        "广の中に夕と虫を置き下に土",
        *house(s),
        ink(s.part("夕", 14028, 214, 128, 536, 611), 5, 4),
        insect(s, 551, 188, 948, 594),
        *base(s, 189, -45, 951, 182),
    )
    p, *q = s.glyph("幾", 16897)
    yield s.finish(
        "𧎶",
        "幾から人を除いて虫を入れる",
        p[:19] + p[25:],
        q,
        insect(s, 57, -63, 494, 270),
    )
    yield s.finish(
        "𧏁",
        "がんだれに工と払いを置き虫土を囲む",
        s.part("厂", 11750, 38, -74, 488, 821),
        s.upright(222, 0, 492),
        s.upright(338, 7, 626),
        s.cross(183, 482, 601, 0.67),
        s.stroke("㇀", 158, -58, 506, 89),
        ink(s.stroke("㇏", 403, -75, 947, 469), 12, 3),
        ink(s.stroke("㇒", 401, 342, 539, 538), 11, 4),
        insect(s, 554, 376, 953, 825),
        *base(s, 619, 164, 950, 359),
    )
    yield s.finish(
        "𧏔",
        "永を囲む匚の横に虫と土",
        s.part("匚", 11577, 83, -66, 507, 800),
        s.part("永", 22931, 193, 74, 515, 678),
        insect(s, 537, 302, 944, 830),
        *base(s, 510, -41, 964, 268),
    )
    yield s.finish(
        "𧏝",
        "厽の下に左右の縦で二横と虫を囲む",
        ink(s.part("厽", 11839, 52, 387, 938, 825), 4, 5),
        ink(s.stroke("㇓", 51, -69, 271, 357), 13, 4),
        s.upright(797, -70, 383),
        s.cross(282, 748, 278, 0.62),
        s.cross(304, 747, 196, 0.54),
        ink(insect(s, 253, -61, 753, 181), 5, 4),
    )
    yield s.finish(
        "𧏩",
        "虫偏に鬼の中を交差させる",
        bug(s, 339),
        flick(s, 592, 682),
        mouth(s, 417, 289, 897, 724),
        *cross_piece(s, 501, 382, 787, 639),
        ink(s.stroke("㇓", 318, -70, 591, 366), 6, 3),
        s.stroke("㇟", 619, -47, 950, 344),
        ink(s.part("厶", 11826, 714, 63, 912, 271), 10, 6),
    )
    yield s.finish(
        "𧐘",
        "龴の下に冂で二つの虫と縦を囲む",
        ink(s.part("龴", 47433, 176, 563, 829, 820), 4, 4),
        box(s, 87, -80, 914, 625),
        solid(474, -64, 534, 598),
        *[ink(insect(s, x, 34, x + 259, 488), 3, 3) for x in (175, 566)],
    )
    yield s.finish(
        "𧐬",
        "虫偏に小の下に会を囲む",
        bug(s, 375),
        ink(s.part("小", 15709, 396, 549, 948, 835), 6, 4),
        box(s, 399, -79, 944, 513),
        ink(s.part("会", 9909, 474, 23, 838, 445), 3, 1),
    )
    yield s.finish(
        "𧐲",
        "虫偏に夂と罒の下に巾",
        bug(s, 380),
        ink(s.part("夂", 13988, 388, 436, 957, 837), 4, 3),
        *net(s, 445, 226, 891, 423),
        cloth_part(s, 219, 456, 896),
    )
    yield s.finish(
        "𧑩",
        "虫偏に罒の下の厂と艮から一を省く",
        bug(s, 359),
        *net(s, 409, 564, 937, 820),
        s.part("厂", 11750, 338, -78, 954, 527),
        mouth(s, 551, 175, 888, 403),
        s.post(551, -24, 364),
        s.stroke("㇀", 484, -62, 709, 19),
        ink(s.stroke("㇏", 646, -68, 949, 215), 10, 3),
        ink(s.stroke("㇒", 741, 39, 931, 179), 7, 5),
    )
    yield s.finish(
        "𧑰",
        "虫偏に二画を置いた貮",
        bug(s, 359),
        s.part("貮", 38800, 351, -70, 963, 839),
        s.cross(417, 666, 640, 0.54),
    )
    yield s.finish(
        "𧑴",
        "角頭の枠から中央の曲がりを延ばし左右に虫",
        horn(s, 40, 501, 621, 835),
        mouth(s, 164, 371, 839, 693),
        s.stroke("㇟", 448, -70, 961, 656),
        ink(insect(s, 43, -27, 412, 345), 4, 5),
        ink(insect(s, 546, 36, 900, 338), 6, 4),
    )
    yield s.finish(
        "𧒞",
        "虫偏に米を囲んで月を置く",
        bug(s, 391),
        s.part("囗", 13116, 421, 373, 928, 803),
        ink(rice(s, 514, 480, 820, 717), 8, 6),
        s.part("肙", 32426, 464, -74, 886, 348, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𧒟",
        "冖の上に縦、内に大と虫二つ",
        s.upright(464, 692, 835),
        *surround(s, 534, 750, 111, 910),
        broad(s, 306, 43, 958, 663),
        *twin_bugs(s, 317),
    )
    yield s.finish(
        "𧒤",
        "二つの縦に三横を重ね冖の虫と下に虫",
        s.cross(63, 929, 753),
        s.upright(280, 497, 834),
        s.upright(656, 497, 833),
        solid(307, 682, 686, 709),
        solid(314, 612, 685, 641),
        veil(s, 51, 371, 948, 556),
        compressed(s, 132, 235, 872, 475),
        compressed(s, 84, -66, 917, 203),
    )
    yield s.finish(
        "𧒼",
        "虫偏に墼の上の車と凵と殳",
        bug(s, 331),
        s.part("墼", 13871, 324, -80, 968, 831, keep=(1, 2, 3, 4, 5, 6, 7, 8)),
    )
    yield s.finish(
        "𧓞",
        "虫と鬲の右に縦の長い丰",
        s.part("螎", 36246, 31, -71, 689, 836),
        s.upright(798, -78, 838),
        ink(s.stroke("㇀", 702, 493, 962, 642), 3, 5),
        s.cross(701, 962, 310, 0.56),
        s.cross(701, 962, 111, 0.6),
    )
    yield s.finish(
        "𧓟",
        "臼の右を二つの曲がりで囲み下に虫二つ",
        s.part("𦥑", 60853, 94, 402, 353, 833, keep=(0,)),
        s.stroke("㇟", 384, 334, 949, 822),
        s.upright(538, 436, 822),
        s.bend(621, 812, 420, 746),
        solid(657, 581, 846, 607),
        solid(652, 471, 839, 500),
        *twin_bugs(s, 298),
    )
    yield s.finish(
        "𧓾",
        "虫偏に角頭と交差する二画、罒と又",
        bug(s, 344),
        horn(s, 336, 555, 788, 829),
        *surround(s, 497, 693, 448, 925),
        ink(s.stroke("㇒", 498, 516, 758, 685), 9, 3),
        drop(s, 566, 516, 852, 606),
        *net(s, 407, 312, 936, 485),
        solid(636, 154, 698, 288),
        s.cross(679, 928, 208, 0.64),
        again(s, 379, -64, 959, 174),
    )
