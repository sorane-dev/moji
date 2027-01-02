"""Water forms with a nested roof, paired water strokes, or a bird-tail hook."""

from .alternates import END, curve, line, remap, shift, start, window
from .arches import pair
from .centre_boxes import pair as stacked_mouths
from .effort import horn
from .extension_a import double_slant
from .forests import work
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .pits import knife, pit
from .prods import knock
from .singles import Drawing, ink
from .soils import cap
from .sprouts import mountain
from .squares import box
from .streams import river
from .strides import veil
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from blades(s)
    yield from inside(s)
    yield from birds(s)
    yield from corners(s)
    yield from chambers(s)
    yield from ropes(s)
    yield from halls(s)
    yield from guests(s)
    yield from bound(s)
    yield from extra(s)
    yield from rear(s)


def blades(s):
    yield s.finish(
        "𣹨",
        "氵、山の下に二と䶹、右に刂",
        river(s, 292),
        knife(s, 725),
        fit(mountain(s), 322, 558, 693, 840),
        *[s.cross(304, 695, y, 0.44) for y in (349, 476)],
        s.part("䶹", 61744, 302, -77, 689, 369),
    )
    yield s.finish("𣹳", "水を左右に置き、中に㐬", *rivers(s), midflow(s))
    yield s.finish(
        "𣹸",
        "氵に縦長の囲いと二点、中央を夫として両肩に払いと点",
        river(s, 261),
        tight(s),
        *[drop(s, 337, y, 449, y + 133) for y in (245, 478)],
        husband(s),
        ink(s.stroke("㇒", 525, 549, 644, 771), 7, 3),
        drop(s, 829, 564, 942, 771),
    )
    yield s.finish(
        "𣹺",
        "氵、口の下に巛と水",
        river(s, 316),
        mouth(s, 401, 538, 893, 823),
        ink(s.part("巛", 16651, 341, 322, 942, 520), 10, 6),
        ink(s.part("水", 22927, 294, -76, 952, 285), 4, 5),
    )


def rivers(s):
    hook = s.part("亅", 9693, 39, -78, 245, 835)[0]
    p, q = s.part("水", 22927, 673, -78, 981, 836)
    p[1:3] = [
        curve((937, 568), (897, 475), (868, 420)),
        curve((849, 496), (843, 616), (843, 705)),
    ]
    p[13:15] = [line(843, 598), curve((852, 396), (895, 165), (952, 27))]
    p[17] = curve((940, 160), (896, 281), (874, 397))
    q[0:2] = [start(663, 556), line(671, 526)]
    q[3:6] = [
        curve((741, 346), (710, 154), (655, 61)),
        line(665, 48),
        curve((740, 150), (769, 314), (787, 518)),
    ]
    q[6:9] = [curve((797, 522), (802, 526), (802, 535)), line(759, 596), line(736, 556)]
    a = s.stroke("㇇", 30, 59, 183, 615)
    a[0:5] = [
        start(118, 543),
        curve((111, 330), (74, 139), (22, 70)),
        line(32, 57),
        curve((111, 153), (153, 339), (162, 540)),
        curve((173, 543), (178, 547), (180, 554)),
    ]
    q[3:5] = shift(q[3:5], 29, 53)
    p[6:13] = remap(p[6:13], lambda x, y: (x - (20 if x < 779 else 0), y))
    return [
        hook,
        a,
        ink(s.stroke("㇒", 211, 465, 316, 654), 5, 0),
        drop(s, 209, 259, 293, 475),
        *ink(p, 4, 0),
        q,
    ]


def midflow(s):
    a, b, c, d = s.part("㐬", 2490, 288, -79, 702, 833)
    c[3:11] = remap(c[3:11], lambda x, y: (x - 26 if x > 662 else x, y))
    d[0:3] = [start(311, 459), line(331, 399), line(344, 416)]
    d[3] = curve((457, 432), (543, 448), (614, 473))
    d[4:10] = remap(d[4:10], lambda x, y: (x - (22 if x > 600 else 0), y))
    d[10:14] = shift(d[10:14], -21, 0)
    return [a, b, c, d]


def pace(s):
    a, b, c, d = s.part("步", 22576, 312, -78, 661, 836)
    return [ink(a, 6, 3)[0], b, ink(c, 10, 5)[0], d]


def husband(s):
    p = s.part("夫", 14061, 517, -76, 975, 831)[0]
    p[17:21] = shift(p[17:21], -54, -42)
    p[16:17] = shift(p[16:17], 0, -42)
    p[21] = shift([p[21]], 0, -42)[0]
    p[25:29] = shift(p[25:29], 0, -42)
    p[26:28] = shift(p[26:28], 70, 0)
    p[17:21] = shift(p[17:21], 8, 0)
    return p


def tight(s):
    p = s.part("朋", 20661, 216, -78, 535, 815, keep=(4,))[0]
    p[4:6] = [curve((321, 89), (342, 261), (342, 447)), line(342, 746), line(452, 746)]
    return p


def inside(s):
    yield s.finish(
        "𣹿",
        "氵に商の上部、冂の内側を方にする",
        river(s, 302),
        head(s, 611),
        box(s, 357, -76, 951, 607),
        s.part("方", 20103, 426, 32, 837, 540),
    )
    yield s.finish(
        "𣺁",
        "氵、戌の雁垂の下へ横と月",
        river(s, 293),
        month(s),
        s.cross(422, 664, 493, 0.39),
        s.part("胃", 32509, 438, -77, 649, 451, keep=(5, 6, 7)),
    )


def head(s, y):
    return [
        s.part("衰", 36671, 313, 737, 955, 838, keep=(0,))[0],
        drop(s, 446, y + 2, 558, 706)[0],
        ink(s.stroke("㇒", 692, y - 6, 815, 739), 7, 5)[0],
    ]


def month(s):
    d, p = s.part("戌", 18530, 304, -78, 967, 832, keep=(1, 2))
    p[:6] = shift(p[:6], -37, 40)
    p[1:5] = shift(p[1:5], 0, -40)
    p[6] = line(690, 631)
    p[7] = curve((704, 450), (729, 305), (761, 205))
    p[8] = curve((734, 111), (700, 34), (645, -57))
    p[9] = line(656, -67)
    p[10] = curve((720, 0), (762, 71), (785, 139))
    p[26] = line(938, 691)
    p[27] = line(902, 661)
    p[11] = curve((799, 81), (832, 17), (868, -22))
    p[18] = curve((856, 92), (825, 162), (812, 202))
    p[19] = curve((851, 278), (893, 389), (928, 489))
    p[20:22] = shift(p[20:22], 51, 34)
    p[22] = curve((849, 441), (819, 353), (794, 271))
    p[23] = curve((767, 367), (753, 486), (745, 631))
    p[24:33] = remap(
        p[24:33], lambda x, y: (x + 37 if x <= 727 else x, y + 40 if y < 750 else y)
    )
    p[33:35] = shift(p[33:35], -37, 40)
    return [shift(d, 20, 34), p]


def birds(s):
    yield s.finish("𣻍", "氵、烏の頭を⺈と口にする", river(s, 289), raven(s), eared(s))
    yield s.finish(
        "𣻏",
        "氵と鳥の中に木、木の右払いを点にする",
        river(s, 300),
        bird(s),
        ink(s.part("朴", 20734, 270, -79, 753, 266, keep=(1,)), 5, 5),
    )
    yield s.finish(
        "𣻖",
        "氵、少の縦を鉤とし、下に免",
        river(s, 303),
        rabbit(s),
        s.part("亅", 9693, 454, 619, 653, 843),
    )
    yield s.finish("𣻣", "両側の水の間に步", *rivers(s), pace(s))


def eared(s):
    p = horn(s, 315, 541, 789, 841)[0]
    p[6:8] = [curve((711, 686), (671, 647), (651, 622)), line(676, 620)]
    return p


def raven(s):
    *dots, p, _h = s.part("烏", 24905, 295, -79, 961, 840)
    p = [start(471, 638), line(414, 668)] + p[4:32] + shift(p[32:36], 0, -76) + [END]
    return [*dots, p, window(470, 532, 773, 609)]


def rabbit(s):
    a, b, *other = s.part("㝹", 3426, 305, -78, 963, 836, keep=(1, 2, 4, 5, 6, 7))
    b = shift(b, -22, 0)
    return [a, b, *other]


def bird(s):
    _a, _b, _c, _d, p, h, j = s.part("鳥", 46081, 296, -78, 962, 838)
    p[4:9] = shift(p[4:9], 0, 59)
    p[9:16] = shift(p[9:16], -11, 48)
    p[16:27] = shift(p[16:27], 0, 59)
    p[27:32] = shift(p[27:32], 0, 25)
    h = shift(h, 0, 16)
    return [p, h, j]


def corners(s):
    yield s.finish(
        "𣼙",
        "白に三と右の縦画、夕に水を重ねる",
        s.part("白", 27572, 133, 450, 491, 838),
        s.bend(541, 824, 460, 758),
        *[solid(549, y, 848, y + 29) for y in (492, 606)],
        ink(s.part("夕", 14028, 84, 184, 756, 423), 5, 6),
        ink(s.part("水", 22927, 63, -79, 942, 261), 4, 6),
    )
    yield s.finish(
        "𣼜",
        "氵と大、内を左右それぞれ三横とし中央の縦を曲げる",
        river(s, 289),
        broad(s, 455, 269, 969, 838),
        s.upright(359, 21, 444, 55),
        s.stroke("㇟", 553, -53, 951, 582),
        s.bend(677, 782, 94, 424, 54),
        *[s.cross(387, 515, y, 0.35) for y in (107, 260, 408)],
        *[solid(681, y, 810, y + 29) for y in (116, 260)],
    )
    yield s.finish(
        "𣼣",
        "氵、漏の点を兩の左右の入に変える",
        river(s, 311),
        s.part("漏", 24075, 286, -79, 964, 832, keep=(7, 8)),
        *[
            ink(s.part("兩", 10905, x, 66, x + 127, 332, keep=(i,)), 5, 4)
            for i, x in enumerate((726, 519))
        ],
    )
    yield s.finish(
        "𣽐",
        "氵、上は三横二縦、下に冂と上の縦を省いた半",
        river(s, 297),
        s.cross(301, 959, 745, 0.54),
        *[solid(x, 399, x + 56, 761) for x in (452, 747)],
        *[solid(483, y, 767, y + 29) for y in (515, 624)],
        box(s, 330, -79, 955, 453),
        half(s),
    )


def half(s):
    a, b, p = s.part("半", 11670, 437, -60, 831, 368)
    p = [start(462, 221)] + p[3:24] + [END]
    return [*ink(a, 6, 4), *ink(b, 5, 4), p]


def chambers(s):
    yield s.finish(
        "𣽔",
        "氵に㢴、囲いの下を土にする",
        river(s, 287),
        library(s),
        fit(double_slant(s.glyph)[1:], 361, 219, 786, 478),
        *[s.cross(319, 788, y, 0.41) for y in (47, 131)],
        s.upright(526, 65, 226, 54),
    )
    yield s.finish(
        "𣽢",
        "氵、立の下に中と口",
        river(s, 295),
        *stacked_mouths(
            s, (319, 560, 955, 841), (387, 237, 914, 522), (366, -76, 932, 204), 633
        ),
    )
    yield s.finish(
        "𣽱",
        "氵、亠に厽と月",
        river(s, 295),
        s.part("衰", 36671, 330, 708, 951, 841, keep=(0,)),
        *[
            ink(s.part("牟", 25735, *b, keep=(0,)), 6, 4)
            for b in ((372, 542, 909, 720), (292, 338, 611, 526), (642, 337, 967, 526))
        ],
        s.part("胃", 32509, 413, -77, 874, 317, keep=(5, 6, 7)),
    )


def library(s):
    p = s.part("㢴", 3760, 323, -76, 949, 822, keep=(0,))[0]
    p[2:19] = shift(p[2:19], 0, 46)
    p[7:14] = shift(p[7:14], 0, -46)
    return p


def ropes(s):
    yield s.finish(
        "𣽲",
        "氵、牽の内側を上下二つの三角にする",
        river(s, 302),
        s.part("衰", 36671, 320, 701, 951, 841, keep=(0,)),
        *[
            ink(s.part("牟", 25735, 397, y, 870, y + 159, keep=(0,)), 5, 4)
            for y in (350, 561)
        ],
        veil(s, 294, 429, 966, 612),
        s.part("牽", 25778, 311, -77, 973, 357, keep=(0,)),
    )
    yield s.finish(
        "𣽳",
        "氵と兼の上に二つの払い、右に几",
        river(s, 207),
        joined(s),
        cap(s, 232, 422),
        cap(s, 426, 605),
        s.part("几", 11093, 610, -73, 975, 803),
    )
    yield s.finish(
        "𣾣",
        "氵に二点のしんにょう。大の両脇には点と払い。その下は干",
        ink(river(s, 245), 4, 0),
        ink(two_dots(s), 4, 0),
        ink(broad(s, 434, 469, 967, 839), 12, 2),
        ink(drop(s, 480, 535, 580, 622), 9, 5),
        ink(s.stroke("㇒", 848, 540, 953, 630), 10, 5),
        s.cross(582, 853, 464, 0.51),
        s.cross(492, 956, 283, 0.63),
        s.post(677, 38, 482, 65),
    )
    yield s.finish(
        "𣾭",
        "氵、上下に折れた囲い、内を工と工と口にする",
        river(s, 294),
        s.bend(306, 819, 540, 803),
        *work(s, 364, 628, 765, 730),
        s.post(343, 223, 568, 59, True),
        solid(368, 548, 858, 575),
        *work(s, 467, 343, 845, 460),
        s.part("司", 11925, 362, -76, 956, 303, keep=(1,)),
        mouth(s, 425, 1, 758, 218),
    )


def joined(s):
    _, a, p, b, c, d, e = s.glyph("兼", 10937)
    p = [start(66, 671)] + p[3:53] + [END]
    paths = fit([a, p, b, c, d, e], 216, -78, 660, 690)
    p = paths[1]
    p[27:31] = [
        curve((535, 196), (562, 116), (572, 69)),
        curve((621, 29), (636, 126), (513, 225)),
    ]
    return paths + [solid(x, 615, x + 55, 774) for x in (338, 443)]


def two_dots(s):
    a, b, p = s.part("逹", 40403, 263, -74, 965, 816, keep=(0, 1, 2))
    return [shift(a, -12, 0), b, p]


def halls(s):
    yield s.finish(
        "𣾮",
        "氵、尸の下に二つの几を重ね、右に殳",
        river(s, 252),
        corpse(s),
        s.part("几", 11093, 343, 299, 588, 504),
        s.part("几", 11093, 320, -65, 592, 242),
        s.part("殳", 22694, 598, -78, 968, 814),
    )
    yield s.finish(
        "𣿗",
        "氵、卝と凵の下に方、右に攵",
        river(s, 263),
        s.upright(441, 425, 839, 53),
        s.cross(295, 644, 674, 0.4),
        *[s.upright(x, 648, 806, 54) for x in (313, 547)],
        pit(s, 290, 629, 597, 412),
        s.part("万", 9520, 218, -78, 659, 343),
        solid(441, 298, 494, 461),
        knock(s, 611),
    )
    yield s.finish(
        "𣿙",
        "氵、朿の下に貝",
        river(s, 291),
        s.part("朿", 20750, 290, 393, 957, 838),
        s.part("貝", 38774, 325, -78, 930, 413),
    )
    yield s.finish(
        "𣿣",
        "氵、圭の右に刀、下を皿にする",
        river(s, 291),
        s.upright(432, 586, 841, 54),
        s.upright(432, 353, 539, 54),
        ink(s.stroke("㇓", 618, 488, 687, 652), 6, 2),
        *[s.cross(298, 601, y, 0.43) for y in (453, 571, 706)],
        s.stroke("㇀", 298, 313, 600, 398),
        s.part("刀", 11138, 645, 293, 958, 817),
        s.part("皿", 27671, 278, -44, 961, 276),
    )


def corpse(s):
    h, p = s.part("尸", 15778, 224, -78, 604, 815)
    p[4:9] = shift(p[4:9], 0, 108)
    h = remap(h, lambda x, y: (x, round(749 + 0.52 * (y - 749))))
    return [h, p]


def guests(s):
    yield s.finish(
        "𣿤",
        "氵、二個の占の下に久",
        river(s, 294),
        *[s.part("占", 11700, x, 356, x + 271, 823) for x in (334, 661)],
        ink(s.part("久", 9605, 296, -78, 967, 349), 4, 6),
    )
    yield s.finish(
        "𣿳",
        "氵、大に二点と横長の日、下は火",
        river(s, 279),
        broad(s, 481, 291, 958, 838),
        drop(s, 305, 542, 386, 649),
        ink(s.stroke("㇒", 870, 561, 958, 642), 10, 8),
        sun(s, 321, 516, 426, 853),
        ink(s.part("火", 24711, 297, -76, 972, 285), 4, 7),
    )
    yield s.finish(
        "𤀅",
        "氵、左右の口の間から大を払い、一と口",
        river(s, 300),
        shoulders(s),
        *pair(s, 333, 647, 934, 838, 91),
        s.cross(448, 835, 206, 0.49),
        mouth(s, 412, -78, 875, 174),
    )
    yield s.finish(
        "𤀬",
        "氵、米と二縦三横の下に大",
        river(s, 273),
        ink(s.part("米", 30372, 274, 502, 966, 839), 2, 3),
        *[s.upright(x, 224, 509, 56) for x in (458, 729)],
        *[s.cross(361, 921, y, 0.44) for y in (242, 325, 407)],
        s.part("美", 31873, 277, -77, 961, 221, keep=(1,)),
    )


def shoulders(s):
    p = broad(s, 186, 295, 972, 748)[0]
    p[3:6] = shift(p[3:6], 0, 85)
    return p


def bound(s):
    yield s.finish(
        "𤀱",
        "氵に二点のしんにょう。大の下は卝と干。上の横画は縦二本の間を空ける",
        ink(river(s, 245), 4, 0),
        ink(two_dots(s), 4, 0),
        ink(broad(s, 504, 464, 964, 837), 11, 1),
        solid(478, 450, 619, 480),
        s.cross(789, 948, 450, 0.53),
        s.upright(587, 363, 550, 59),
        s.upright(764, 363, 550, 59),
        s.cross(483, 949, 349, 0.56),
        s.cross(462, 962, 204, 0.57),
        s.post(673, 38, 370, 62),
    )
    yield s.finish(
        "𤀴",
        "氵の右に鳥。下に入れた豕の左右を払う",
        river(s, 283),
        pig_bird(s),
        boar(s),
    )


def pig_bird(s):
    p, h, j = bird(s)
    p[4:9] = shift(p[4:9], 0, 24)
    p[9:16] = [
        curve((864, 238), (853, 215), (841, 208)),
        line(800, 210),
        line(798, 199),
        curve((828, 192), (833, 180), (837, 154)),
        curve((905, 164), (908, 193), (918, 301)),
    ]
    p[14:19] = shift(p[15:19], 0, 24)
    return [p, h, j]


def boar(s):
    p = s.part("豕", 38651, 290, -77, 890, 249)[0]
    p[3:7] = shift(p[3:7], -110, 0)
    p[0] = start(746, 165)
    p[1] = curve((731, 146), (712, 127), (691, 111))
    p[35:37] = [
        curve((735, 111), (758, 120), (773, 132)),
        curve((791, 131), (795, 136), (799, 141)),
    ]
    return ink(p, 8, 6)


def extra(s):
    yield s.finish(
        "𤁉",
        "氵の右は廿と口を縦画でつなぎ、大の左右に点を一つずつ置く。下に土",
        river(s, 280),
        *grass(s, 338, 592, 930, 836),
        s.post(352, 356, 548, 55, True),
        s.bend(366, 823, 356, 546, 56),
        solid(373, 381, 841, 408),
        open_legs(s),
        ink(drop(s, 369, 239, 475, 332), 5, 4),
        ink(s.stroke("㇒", 740, 234, 894, 335), 15, 7),
        ink(s.part("土", 13234, 301, -52, 952, 228), 2, 4),
    )


def open_legs(s):
    p = s.part("大", 14054, 281, 160, 970, 601)[0]
    return [
        start(584, 644),
        line(575, 412),
        curve((550, 279), (420, 200), (272, 147)),
        line(282, 133),
        curve((461, 180), (574, 246), (618, 363)),
        curve((658, 252), (747, 179), (911, 145)),
        *p[10:12],
        curve((818, 194), (680, 282), (640, 412)),
        line(643, 644),
        END,
    ]


def rear(s):
    yield s.finish(
        "𤁍",
        "氵の右に尸と止を二組。止の縦画は下まで伸ばす",
        river(s, 250),
        *[s.part("尸", 15778, x, -73, x + 354, 819) for x in (234, 611)],
        *[s.part("止", 22572, x, -47, x + 287, 461) for x in (314, 686)],
    )
    yield s.finish(
        "𤁟",
        "氵、士に三つの折れ、下に口",
        river(s, 312),
        s.part("士", 13958, 305, 641, 952, 837),
        s.bend(339, 835, 339, 583),
        s.bend(418, 713, 399, 491, 53),
        solid(417, 419, 754, 446),
        s.post(356, 103, 377, 56, True),
        solid(386, 336, 862, 362),
        s.bend(451, 725, 161, 276, 56),
        solid(451, 199, 754, 226),
        s.part("司", 11925, 383, -79, 953, 160, keep=(1,)),
        mouth(s, 444, -42, 724, 97),
    )
    yield s.finish(
        "𤁫",
        "氵、兊と頁を並べる",
        river(s, 277),
        s.part("兊", 10855, 241, 329, 641, 836, keep=(1, 3, 4)),
        s.part("川", 16653, 245, -76, 391, 297, keep=(0,)),
        s.upright(496, -22, 285, 54),
        s.stroke("㇀", 448, -63, 657, 96),
        s.part("頁", 43856, 629, -79, 971, 811),
    )
