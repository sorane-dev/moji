"""Text, measures, axes, and long pennants above small interior forms."""

from .alternates import remap
from .chambers import paired
from .clapping import twin
from .crossed_hands import mu
from .filaments import thread
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import net
from .pits import pit
from .prods import child, knock, tap
from .pulses import mind
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from bars(s)
    yield from water(s)
    yield from stacks(s)
    yield from culture(s)
    yield from measures(s)
    yield from axes(s)
    yield from tops(s)
    yield from sides(s)
    yield from banners(s)


def paired_post(s, x):
    return [
        s.cross(x, x + 302, 604, 0.45),
        s.part("亅", 9693, x + 17, -78, x + 208, 839),
        ink(drop(s, x + 14, 323, x + 90, 526), 6, 4),
        ink(s.stroke("㇀", x + 5, 106, x + 142, 306), 4, 6),
        ink(s.stroke("㇒", x + 173, 348, x + 280, 534), 7, 6),
        drop(s, x + 186, 156, x + 286, 346),
    ]


def bars(s):
    yield s.finish(
        "𢿟",
        "二つの工と横折れ、下を口にする",
        s.bend(60, 443, 488, 770),
        s.part("工", 16667, 91, 559, 400, 717),
        solid(105, 493, 478, 520),
        s.post(65, 200, 515, 50, True),
        s.part("工", 16667, 116, 275, 423, 475),
        s.stroke("㇆", 62, -78, 512, 250),
        mouth(s, 144, 1, 384, 182),
        tap(s, 499),
    )
    yield s.finish(
        "𢿩",
        "卝と干、下に句を置く",
        *paired(s, 33, 541, 591, 831),
        s.part("干", 16877, 59, 344, 504, 573),
        s.part("句", 11900, 36, -77, 552, 406),
        tap(s, 526),
    )
    yield s.finish(
        "𢿷",
        "中央でつないだ二つの求と攴",
        *paired_post(s, 28),
        *paired_post(s, 331),
        tap(s, 619),
    )
    yield s.finish(
        "𢿹",
        "上を払った川、右に山と未、攴",
        cap(s, 53, 354),
        s.post(166, -78, 753, 55),
        s.part("川", 16653, 43, 63, 135, 591, keep=(0,)),
        s.upright(267, 71, 606, 54),
        s.part("山", 15875, 350, 481, 624, 832),
        s.part("未", 20720, 333, -73, 642, 495),
        tap(s, 622),
    )


def water(s):
    yield s.finish(
        "𣀍",
        "上の中に冖と氺と水",
        s.upright(240, 695, 839, 53),
        s.cross(260, 480, 768, 0.45),
        s.cross(72, 498, 682, 0.46),
        veil(s, 36, 504, 535, 669),
        ink(s.part("氺", 22934, 83, 314, 520, 556), 4, 4),
        ink(s.part("水", 22927, 42, -74, 528, 290), 5, 5),
        tap(s, 495),
    )
    yield s.finish(
        "𣀎",
        "爫、出、囲んだ小と攴",
        cap(s, 103, 498),
        ink(s.stroke("㇒", 52, 595, 169, 744), 6, 5),
        drop(s, 223, 626, 304, 703),
        drop(s, 372, 602, 527, 712),
        s.part("出", 11127, 71, 290, 526, 612),
        s.post(73, -48, 210, 54, True),
        s.cross(93, 544, -17, 0.49),
        s.part("小", 15709, 149, 40, 515, 241),
        tap(s, 510),
    )
    yield s.finish(
        "𣀚",
        "二点の下に日と冖と政",
        s.part("平", 16878, 261, 732, 705, 850, keep=(0, 1)),
        s.cross(105, 899, 679, 0.52),
        s.part("日", 20195, 214, 432, 822, 666),
        veil(s, 58, 302, 973, 422),
        s.part("政", 19913, 110, -77, 954, 303),
    )


def stacks(s):
    p = s.glyph("或", 18544)
    yield s.finish(
        "𣀨",
        "上下で向きを変えた二つの或に攴",
        fit(p, 46, 393, 549, 841),
        [remap(q, lambda x, y: (587 - x, 452 - y)) for q in fit(p, 47, 77, 542, 530)],
        tap(s, 532),
    )
    yield s.finish(
        "𣀪",
        "或の下に忄と㠯、右に攴",
        s.part("或", 18544, 41, 408, 534, 842),
        fit(mind(s), 48, -77, 234, 379),
        s.part("㠯", 3622, 280, -77, 514, 368),
        tap(s, 546),
    )
    yield s.finish(
        "𣀭",
        "臼と縦、一と妟に攵",
        s.part("臼", 33186, 102, 592, 498, 808),
        s.upright(268, 623, 825),
        s.cross(51, 554, 543, 0.43),
        s.part("日", 20195, 113, 272, 505, 508),
        s.part("女", 14180, 53, -71, 548, 281),
        knock(s, 522),
    )
    yield s.finish(
        "𣀯",
        "麻の内側を二つの十と川、耳を置く",
        s.part("靡", 43566, 43, -76, 554, 833, keep=(0, 1, 2, 3, 4, 6, 7)),
        s.part("耳", 32218, 174, -71, 569, 338),
        tap(s, 553),
    )
    yield s.finish(
        "𣀰",
        "米の下に二つの廿と中縦、下は八",
        s.part("米", 30372, 37, 503, 543, 839),
        *twin(s, 65, 314, 503, 523),
        solid(135, 300, 415, 327),
        *twin(s, 53, 74, 531, 243),
        s.post(268, 65, 448, 48, True),
        s.cross(49, 547, 62, 0.48),
        ink(s.part("㒵", 2638, 73, -73, 493, 41, keep=(0, 1)), 6, 4),
        tap(s, 509),
    )


def culture(s):
    yield s.finish(
        "𣁃",
        "文の下に了と左右の点",
        ink(s.part("文", 20020, 56, 391, 950, 835), 6, 6),
        s.part("了", 9694, 207, -78, 800, 355),
        ink(s.part("小", 15709, 87, 4, 925, 221, keep=(0, 1)), 4, 6),
    )
    yield s.finish(
        "𣁨",
        "一、自、冖の中の手と白、下は文",
        s.cross(126, 896, 757, 0.62),
        s.part("自", 33151, 240, 526, 783, 776),
        veil(s, 54, 395, 951, 514),
        s.part("手", 18640, 116, 129, 459, 382),
        s.part("白", 27572, 512, 135, 836, 390),
        ink(s.part("文", 20020, 51, -72, 961, 109), 6, 7),
    )


def axe(s, x=492):
    return s.part("斨", 20074, x, -78, 970, 841, keep=(1,))


def measures(s):
    yield s.finish(
        "𣁬",
        "斗の点を横折れと横にする",
        s.part("斗", 20049, keep=(2,)),
        s.bend(108, 383, 418, 745),
        solid(105, 468, 421, 499),
    )
    yield s.finish(
        "𣁭",
        "提と縦払い、斗",
        s.upright(112, 257, 776),
        s.stroke("㇀", 42, 205, 291, 357),
        s.part("川", 16653, 111, -74, 343, 835, keep=(0,)),
        ink(s.stroke("㇙", 362, -33, 606, 322), 4, 8),
        s.part("斗", 20049, 496, -78, 958, 837),
    )
    yield s.finish(
        "𣂥",
        "斤の左に上を払った厂と兆",
        s.part("𠂆", 59411, 33, -70, 534, 840),
        s.part("兆", 10850, 193, -76, 536, 669),
        axe(s, 548),
    )
    yield s.finish(
        "𣂬",
        "勿と斤の下に二横と凵を置く",
        ink(s.part("勿", 11533, 68, 425, 489, 833), 5, 5),
        s.part("斤", 20069, 495, 416, 970, 828),
        s.cross(157, 849, 311, 0.55),
        s.cross(43, 962, 184, 0.58),
        solid(457, -36, 526, 325),
        pit(s, 179, 869, 136, -70),
    )


def axes(s):
    yield s.finish(
        "𣂱",
        "斤の左を二つの幺に縦、三方を囲む",
        s.part("匚", 11577, 65, 1, 559, 818),
        *[thread(s, x, 104, x + 188, 717) for x in (133, 400)],
        solid(335, 71, 382, 769),
        axe(s, 531),
    )
    yield s.finish(
        "𣂹",
        "山と八、人と屮の右に斤",
        s.part("山", 15875, 77, 591, 506, 833),
        s.part("㒵", 2638, 55, 460, 535, 596, keep=(0, 1)),
        shelter(s, 291, 515, 38, 564),
        child(s, 101, -74, 508, 336),
        axe(s, 518),
    )
    yield s.finish(
        "𣂿",
        "罒と伐、右に斤",
        *net(s, 88, 572, 530, 819),
        s.part("伐", 9897, 43, -73, 516, 554),
        axe(s, 533),
    )


def tops(s):
    yield s.finish(
        "𣃅",
        "斤、冖、左右の脚、下に兔",
        s.part("斤", 20069, 139, 531, 892, 836),
        veil(s, 64, 392, 957, 542),
        s.part("充", 10847, 126, 355, 911, 506, keep=(0, 1)),
        s.part("兔", 10870, 59, -77, 942, 338),
    )
    yield s.finish(
        "𣃐",
        "斤と貢、厶と力",
        s.part("斤", 20069, 33, -75, 338, 833),
        s.part("貢", 38780, 339, -75, 658, 819),
        mu(s, 669, 462, 968, 825),
        s.part("力", 11384, 645, -78, 945, 445),
    )
    yield s.finish(
        "𣃞",
        "厂、丬と方",
        s.part("厂", 11750, 51, -78, 979, 797),
        s.part("亅", 9693, 251, -79, 492, 657),
        drop(s, 246, 356, 362, 562),
        s.stroke("㇀", 248, 136, 532, 327),
        s.part("方", 20103, 477, -77, 964, 668),
    )


def banner(s, x=394):
    return s.part("旂", 20120, 35, -75, x, 834, keep=(1,))


def pennant(s):
    return s.part("旂", 20120, 425, 511, 960, 835, keep=(2,))


def sides(s):
    yield s.finish(
        "𣃢",
        "方の右に人と二横、下に縦曲げ",
        banner(s, 390),
        shelter(s, 475, 833, 411, 974),
        s.cross(507, 828, 423, 0.46),
        s.cross(379, 949, 253, 0.56),
        wrap(s, 508, 264),
    )
    yield s.finish(
        "𣃪",
        "一と風の外構え、中に土と方",
        s.cross(82, 917, 757, 0.61),
        s.part("𠘨", 59511, 44, -78, 969, 664),
        solid(462, 397, 527, 776),
        s.cross(311, 689, 506, 0.55),
        s.cross(273, 739, 392, 0.51),
        s.part("方", 20103, 248, -78, 727, 418),
    )
    yield s.finish(
        "𣃯",
        "方と𠂉、右下は風の構えに縦と横",
        banner(s),
        pennant(s),
        s.part("𠘨", 59511, 409, -76, 972, 546),
        solid(637, 103, 700, 512),
        s.cross(357, 971, 98, 0.53),
    )


def banners(s):
    yield s.finish(
        "𣃿",
        "方と𠂉、北の二つの曲げ",
        banner(s),
        pennant(s),
        s.part("北", 11571, 392, 48, 575, 533, keep=(0,)),
        s.part("北", 11571, 755, 88, 968, 557, keep=(1,)),
        wrap(s, 616, 564),
    )
    yield s.finish(
        "𣄅",
        "方の右に人、下に二横と短い払いと口",
        banner(s, 388),
        shelter(s, 516, 839, 414, 971),
        s.cross(537, 774, 502, 0.4),
        s.cross(432, 909, 385, 0.51),
        ink(s.stroke("㇒", 557, 224, 693, 402), 9, 6),
        mouth(s, 461, -78, 908, 258),
    )
