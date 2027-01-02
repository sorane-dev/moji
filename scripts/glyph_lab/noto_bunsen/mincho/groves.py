"""Wood pairs, enclosures, rain covers and dense right-hand forms."""

from .alternates import END, curve, line, remap, shift, start, window
from .arches import pair
from .brine import salt_boxes
from .crossed_hands import again
from .effort import horn
from .folded import folded, strikes
from .forests import foot
from .fragments import fit, solid
from .lips import drop
from .moonlight import hills, wood
from .mouths import mouth
from .partners import net
from .singles import Drawing, ink
from .sprouts import mountain, shelter
from .strides import veil
from .sunshine import legs, sun


def draw(original):
    s = Drawing(original)
    yield from trees(s)
    yield from roof(s)
    yield from corners(s)
    yield from frames(s)
    yield from three(s)
    yield from central(s)
    yield from high(s)
    yield from top(s)
    yield from last(s)


def grove(s, b=-77, t=310):
    return s.part("橆", 22040, 39, b, 970, t, keep=(7, 8))


def grass(s, x, b, r, t):
    return [
        s.upright(x + (54 if r - x < 340 else 76), b, t, 55),
        s.upright(r - (115 if r - x < 340 else 142), b, t, 55),
        s.cross(x, r, (2 * t + b) // 3 - 39, 0.43),
        solid(x + 84, b + 40, r - 89, b + 66),
    ]


def track(s):
    p = s.part("走", 39077, 256, -77, 969, 405, keep=(1,))[0]
    q = [
        start(547, 307),
        line(515, 262),
        line(493, 262),
        line(493, 382),
        curve((512, 386), (519, 393), (520, 397)),
        line(437, 408),
        line(437, 59),
        curve((398, 100), (378, 152), (367, 202)),
        line(382, 310),
        curve((399, 314), (407, 319), (409, 331)),
        line(324, 350),
        curve((325, 172), (299, 36), (252, -70)),
        line(264, -78),
        curve((305, -26), (343, 59), (361, 155)),
        curve((418, 15), (481, -52), (779, -54)),
    ]
    return (
        q
        + p[15:19]
        + [
            curve((616, 3), (539, 20), (493, 34)),
            line(493, 235),
            line(578, 235),
            curve((587, 235), (596, 238), (599, 245)),
            END,
        ]
    )


def trees(s):
    yield s.finish(
        "𣚨",
        "廿と木を二組並べる",
        *[p for x in (41, 510) for p in grass(s, x, 385, x + 448, 837)],
        grove(s, -78, 433),
    )
    yield s.finish(
        "𣚪",
        "木、亠の下を亦にし、下を正にする",
        wood(s, 352),
        ink(s.part("亦", 9742, 350, 414, 960, 834), 4, 3),
        s.cross(431, 908, 375, 0.47),
        s.part("正", 22573, 338, -44, 969, 342),
    )
    yield s.finish(
        "𣜀",
        "走の上を禾にして戉を包む",
        wood(s, 307),
        s.part("禾", 28945, 292, 414, 593, 832),
        track(s),
        s.part("戉", 18526, 550, 42, 968, 825),
    )
    yield s.finish(
        "𣜇",
        "木の右を朿と貝にする",
        wood(s, 334),
        s.part("朿", 20750, 348, 354, 973, 837),
        s.part("貝", 38774, 383, -77, 940, 377),
    )


def roof(s):
    yield s.finish(
        "𣜈",
        "人の下に二横と縦、双の下に林",
        shelter(s, 558, 839),
        s.upright(464, 282, 711, 62),
        s.cross(289, 780, 588, 0.4),
        s.cross(66, 940, 514, 0.5),
        *[
            ink(s.part("双", 11863, x, 289, x + 364, 496, keep=(0,)), 5, 6)
            for x in (63, 559)
        ],
        grove(s, -77, 250),
    )
    yield s.finish(
        "𣜺",
        "林と冖、尸の下に巴",
        grove(s, 550, 835),
        veil(s, 43, 397, 956, 542),
        s.part("尸", 15778, 74, -76, 879, 412),
        s.part("巴", 16687, 280, -51, 967, 182),
    )
    yield s.finish(
        "𣝄",
        "木、車の上部の下に冖と亞",
        wood(s, 308),
        s.part("橐", 22058, 328, 343, 963, 838, keep=(0, 1, 2)),
        lower(s),
    )


def lower(s):
    q, p = s.part("亞", 9725, 368, -49, 913, 378)
    p[24:32] = [line(730, 478), line(545, 478)]
    q[13:15] = [line(600, 470), line(675, 470)]
    return [p, q]


def corners(s):
    yield s.finish(
        "𣝖",
        "魚の上部と一、日と更の払い、右は末",
        horn(s, 35, 601, 477, 833),
        s.bend(189, 347, 547, 680, 53),
        ink(s.stroke("㇓", 192, 543, 289, 705), 17, 2),
        s.cross(56, 538, 528, 0.46),
        sun(s, 266, 507, 119, 495),
        s.cross(63, 509, 209, 0.47),
        s.post(131, 100, 216, 51, True),
        s.cross(151, 517, 134, 0.4),
        s.part("川", 16653, 77, -78, 332, 261, keep=(0,)),
        drop(s, 320, -57, 489, 99),
        s.part("末", 20721, 518, -63, 977, 821),
    )
    yield s.finish(
        "𣝥",
        "楙の下に風の囲いと厶",
        fit(s.glyph("楙", 21603), 37, 409, 964, 840, keep=False),
        s.part("風", 44099, 53, -74, 969, 377, keep=(3,)),
        s.part("厶", 11826, 226, -38, 786, 314),
    )
    yield s.finish(
        "𣝻",
        "木と罒、下に昜",
        s.part("森", 21412, 47, 600, 964, 836, keep=(2,)),
        *net(s, 145, 452, 878, 595),
        s.part("昜", 20277, 69, -79, 928, 462),
    )
    yield s.finish(
        "𣝼",
        "木、自と冖の下に儿、二重の冂",
        wood(s, 334),
        s.part("自", 33151, 434, 529, 879, 838),
        veil(s, 346, 356, 961, 501),
        s.part("充", 10847, 375, 294, 936, 465, keep=(0, 1)),
        s.part("冂", 10946, 417, -77, 914, 248),
        s.post(556, 13, 165, 51, True),
        s.bend(576, 730, 12, 163, 50),
    )


def car(s, b=501):
    p, q, h = s.part("橐", 22058, 65, b, 940, 840, keep=(0, 1, 2))
    return [p, q, h]


def boxcar(s):
    return [
        s.cross(83, 942, 748, 0.57),
        s.upright(460, 501, 839),
        mouth(s, 204, 535, 827, 715),
    ]


def frames(s):
    yield s.finish(
        "𣞈",
        "一と中、缶を囲んで下に木",
        *boxcar(s),
        s.part("囗", 13116, 166, 192, 880, 540),
        s.part("缶", 31707, 262, 273, 746, 447),
        foot(s, 174),
    )
    yield s.finish(
        "𣞏",
        "三つの山の下に石と木",
        mountain(s, 682),
        *[s.part("山", 15875, x, 477, x + 401, 669) for x in (79, 528)],
        s.part("石", 28171, 45, 166, 943, 459),
        foot(s, 166),
    )
    yield s.finish(
        "𣞖",
        "林と囲った炎",
        grove(s, 510, 836),
        s.part("囗", 13116, 131, -78, 893, 494),
        ink(s.part("炎", 24782, 223, 17, 786, 396), 3, 6),
    )
    yield s.finish(
        "𣞚",
        "木と四人、下を左にする",
        wood(s, 343),
        *hills(s, 373, 306, 943, 837),
        s.part("左", 16668, 320, -68, 963, 346),
    )


def three(s):
    yield s.finish(
        "𣞞",
        "木、业の下に羊、折れと又",
        wood(s, 333),
        s.part("业", 9550, 354, 650, 961, 839),
        ink(s.part("平", 16878, 458, 565, 828, 628, keep=(0, 1)), 4, 5),
        s.upright(636, -78, 558, 58),
        *[
            s.cross(x, r, y, 0.42)
            for x, r, y in ((388, 940, 526), (428, 903, 437), (349, 949, 345))
        ],
        s.post(396, 67, 277, 52, True),
        solid(425, 127, 668, 154),
        s.part("川", 16653, 376, -78, 600, 311, keep=(0,)),
        again(s, 711, -77, 972, 323),
    )
    yield s.finish(
        "𣞣",
        "橆の下を木、亡、木とする",
        s.part("橆", 22040, 52, 382, 956, 844, keep=tuple(range(7))),
        s.part("楙", 21603, 38, -76, 360, 349, keep=(0,)),
        s.part("亡", 9732, 355, -59, 650, 362),
        s.part("楙", 21603, 645, -71, 966, 357, keep=(1,)),
    )
    yield s.finish(
        "𣟰",
        "輿の八の下に木",
        s.part("輿", 39866, 42, 302, 963, 842, keep=tuple(range(2, 8))),
        *fit(legs(s), 64, 162, 951, 310),
        foot(s, 163),
    )


def branches(s, central=False, b=291):
    p = s.part("大", 14054, 42, b, 965, 840)[0]
    p[2:6] = [line(446, 751), line(53, 751), line(61, 722), line(444, 722)]
    p[6] = curve((425, 555), (302, b + 100), (42, b + 15))
    p[8] = curve((353, b + 66), (480, 561), (508, 713))
    p[9] = curve((539, 568), (659, b + 57), (892, b))
    p[12:18] = [
        curve((691, b + 107), (568, 579), (548, 722)),
        line(930, 722),
        curve((942, 722), (950, 726), (955, 736)),
        line(872, 803),
        line(826, 751),
        line(521, 751),
    ]
    p[18] = line(526, 816)
    if central:
        p[6:9] = [
            curve((386, 506), (231, 397), (46, b + 15)),
            line(54, b),
            curve((244, b + 45), (374, 433), (465, 590)),
            line(465, b + 4),
            line(523, b + 4),
            line(523, 684),
        ]
    return [
        p,
        *[
            z
            for x in (33, 658)
            for z in grass(s, x, 506 if b > 320 else 467, x + 332, 692)
        ],
    ]


def central(s):
    yield s.finish("𣞤", "大の両側に廿を入れ、下は林", *branches(s), grove(s, -76, 320))
    yield s.finish(
        "𣟒", "大の縦を下ろし両側に廿、下に林", *branches(s, True), grove(s, -76, 303)
    )
    yield s.finish(
        "𣟻",
        "木、立の下を冖で包み、患を置く",
        wood(s, 332),
        s.part("京", 9752, 356, 720, 950, 839, keep=(4,)),
        s.part("平", 16878, 440, 594, 836, 709, keep=(0, 1)),
        veil(s, 327, 461, 970, 631),
        s.part("患", 17866, 344, -74, 951, 544),
    )


def high(s):
    yield s.finish(
        "𣠐",
        "木と亠、口を二重に重ねて十",
        wood(s, 333),
        s.part("京", 9752, 356, 707, 949, 841, keep=(4,)),
        mouth(s, 473, 545, 852, 690),
        mouth(s, 392, 255, 937, 542),
        mouth(s, 505, 328, 832, 483),
        s.post(388, 56, 217, 55, True),
        s.post(849, 60, 226, 54, True),
        mouth(s, 507, 121, 827, 248),
        s.cross(400, 962, 46, 0.46),
        s.upright(619, -76, 73),
    )
    yield s.finish(
        "𣠔",
        "車と冖の下に圂、木",
        car(s, 469),
        s.part("圂", 13183, 152, 127, 870, 440),
        foot(s, 135),
    )

    def flanks(x):
        return [
            s.upright(x + 63, 477, 692, 56),
            s.upright(x + 218, 477, 692, 56),
            s.cross(x, x + 332, 592, 0.44),
            solid(x + 80, 510, x + 249, 535),
        ]

    yield s.finish(
        "𣠮",
        "大の左右に廿。下は亡と林",
        branches(s, b=362)[0],
        flanks(32),
        flanks(639),
        ink(s.part("亡", 9732, 308, 252, 698, 458), 5, 5),
        s.part("橆", 22040, 36, -77, 472, 227, keep=(7,)),
        s.part("橆", 22040, 434, -77, 973, 227, keep=(8,)),
    )


def fire(s):
    a, b = s.glyph("𦥑", 60853)
    return [
        fit([a], 333, 339, 491, 771),
        fit([b], 795, 332, 957, 763),
        s.part("囟", 13127, 499, 363, 786, 838),
        s.cross(328, 975, 322, 0.51),
        s.part("火", 24711, 330, -79, 975, 303),
    ]


def top(s):
    yield s.finish("𣠙", "木、𦥑に囟を入れ、一の下に火", wood(s, 308), *fire(s))
    yield s.finish(
        "𣠴",
        "桼、右に山、冂と又、文",
        fit(s.glyph("桼", 21216), 33, -78, 427, 821, keep=False),
        s.part("山", 15875, 477, 683, 929, 836),
        s.post(485, 314, 607, 51, True),
        s.bend(513, 871, 306, 616, 53),
        again(s, 564, 342, 836, 531),
        s.part("文", 20020, 449, -75, 972, 324),
    )
    yield s.finish("𣠹", "木と纂、目の中を横画一つに", wood(s, 332), compile_threads(s))
    yield s.finish(
        "𣡎",
        "木、鬯、秦を並べる",
        wood(s, 281),
        fit(s.glyph("鬯", 45379), 276, -65, 603, 816, keep=False),
        s.part("秦", 29008, 607, -78, 979, 831),
    )


def compile_threads(s):
    a, b, _c, _d, _e, p, f, g = s.glyph("纂", 31487)
    p[41:45] = shift(p[41:45], -52, 0)
    return fit(
        [a, b, window(282, 530, 728, 615), window(282, 403, 728, 502), p, f, g],
        314,
        -78,
        973,
        838,
    )


def last(s):
    yield s.finish(
        "𣡠",
        "木の右に目を二つ。曼の頭は横画が左右の縦画から離れた冃",
        wood(s, 312),
        *[ink(s.part("目", 27746, x, 587, x + 278, 827), 1, 5) for x in (350, 664)],
        s.post(374, 345, 518, 53, True),
        s.bend(390, 838, 346, 518, 55),
        s.cross(465, 786, 431, 0.31),
        s.cross(465, 787, 367, 0.31),
        *net(s, 329, 151, 962, 331),
        ink(again(s, 347, -77, 951, 133), 3, 6),
    )
    yield s.finish(
        "𣡣",
        "木偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        wood(s, 338),
        *salt_boxes(s, 390, 952, 424, 836),
    )
    yield s.finish(
        "𣡦",
        "一と中、囲いの中に二つの口と巳と爻。下は木",
        s.cross(58, 948, 747, 0.70),
        s.upright(466, 485, 835),
        ink(mouth(s, 177, 550, 848, 711), 5, 8),
        remap(
            s.part("囗", 13116, 121, 84, 927, 535)[0],
            lambda i, j: (i, j + 30 if j < 110 else j),
        ),
        s.part("囗", 13116, 121, 84, 927, 535)[1],
        *[ink(p, 3, 8) for p in pair(s, 218, 351, 796, 450, 39)],
        ink(s.part("巳", 16686, 224, 181, 495, 319), 4, 7),
        *strikes(s, 533, 171, 784, 334),
        [start(467, 144), *ink(foot(s, 94), 3, 6)[0][1:-3], line(539, 144), END],
    )

    yield s.finish(
        "𣡪",
        "橐の上部に口二つ。左は己に工、右は爻。下に木",
        car(s, 505),
        *[ink(p, 2, 6) for p in pair(s, 201, 420, 803, 536, 33)],
        *folded(s, 129, 91, 465, 396),
        *strikes(s, 531, 122, 898, 398),
        ink(foot(s, 93), 3, 6),
    )
