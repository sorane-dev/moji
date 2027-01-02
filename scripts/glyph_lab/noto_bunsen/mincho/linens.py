"""Craft strokes, coiled forms, and cloth components."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, line, remap, shift, start, window
from .bends import flick
from .closed_turns import closed_bag, loop
from .crossed_hands import again
from .effort import horn
from .fragments import fit, solid
from .lips import drop
from .partners import net, people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from craft(s)
    yield from coils(s)
    yield from linen(s)
    yield from cloth(s)
    yield from curtains(s)
    yield from banners(s)
    yield from flags(s)


def craft(s):
    yield s.finish(
        "𢀠",
        "三横に長い払いを貫いて左を添える",
        cap(s, 102, 836),
        s.cross(109, 894, 606, 0.66),
        s.cross(46, 963, 467, 0.69),
        s.stroke("㇒", 32, 91, 552, 767),
        s.part("左", 16668, 116, -64, 951, 449),
    )
    yield s.finish(
        "𢀣",
        "巫に二縦と又",
        s.part("巫", 16676, 63, 421, 947, 833),
        s.upright(122, 93, 346),
        s.stroke("㇀", 39, 29, 336, 142),
        s.part("川", 16653, 157, -73, 426, 381, keep=(0,)),
        again(s, 407, -76, 959, 341),
    )
    yield s.finish(
        "𢀪",
        "工に雨、点の代わりに人を四つ",
        s.cross(117, 859, 766, 0.58),
        solid(463, 659, 532, 785),
        s.cross(37, 963, 645, 0.62),
        s.part("雨", 43272, 65, -75, 943, 623, keep=(4,)),
        *[people(s, x, b, x + 200, b + 165) for x in (220, 563) for b in (24, 217)],
    )
    p = s.glyph("風", 44099)[3]
    yield s.finish(
        "𢀯",
        "風の構えに短い二縦と目二つと工",
        s.cross(83, 936, 742, 0.76),
        s.post(390, 593, 757),
        s.post(566, 596, 753),
        fit(
            [
                p[:5]
                + [
                    line(222, 726),
                    line(410, 726),
                    line(410, 755),
                    line(245, 755),
                    line(158, 803),
                    END,
                ]
            ],
            37,
            -71,
            451,
            654,
        ),
        fit([[start(567, 738)] + p[6:18] + [line(567, 767), END]], 571, -66, 974, 661),
        *[s.part("目", 27746, x, 162, x + 205, 576) for x in (269, 525)],
        s.cross(238, 709, 99, 0.48),
        solid(453, -24, 517, 112),
        s.cross(187, 794, -42, 0.56),
    )


def coils(s):
    yield s.finish(
        "𢀺",
        "凵内に夫、下に巳",
        pit(s, 108, 918, 791, 317),
        s.part("夫", 14061, 205, 415, 792, 837),
        s.part("巳", 16686, 128, -59, 910, 300),
    )
    p = s.glyph("基", 13547)[0]

    def level(x, y):
        return (x, y) if y >= 690 else (x, y + 209)

    yield s.finish(
        "𢁀",
        "共から広がる両払いの内に包",
        remap(p, level),
        window(345, 557, 654, 690),
        broad_bag(s),
    )
    yield s.finish(
        "𢁂",
        "其から広がる両払いに巳",
        s.part("基", 13547, 33, 186, 972, 838, keep=(0, 1, 3, 4)),
        s.part("巳", 16686, 262, -61, 873, 265),
    )
    yield s.finish(
        "𢁃",
        "山が二つ、人と巳",
        *[s.part("山", 15875, x, 549, x + 404, 837) for x in (101, 512)],
        shelter(s, 307, 536),
        s.part("巳", 16686, 173, -55, 910, 331),
    )
    p = s.glyph("匕", 11567)[0]
    yield s.finish(
        "𢁄",
        "匕を左右逆にして矢の上、右は巳",
        ink(
            fit(
                [list(reversedContour(remap(p, lambda x, y: (1000 - x, y))))],
                62,
                544,
                438,
                829,
            ),
            8,
            11,
        ),
        s.part("疑", 27099, 38, -79, 484, 504, keep=(0,)),
        s.part("釲", 41306, 522, -51, 957, 800, keep=(3, 4)),
    )
    yield s.finish(
        "𢁎",
        "左に巳と世の縦三本、右に巛と日を貫く七",
        loop(s, 77, 489, 458, 813, 57),
        s.cross(34, 477, 296, 0.47),
        *[s.upright(x, -72 if x != 231 else -19, 455, 54) for x in (94, 231, 366)],
        solid(113, -29, 398, -2),
        ink(s.part("巛", 16651, 494, 595, 919, 835), 5, 5),
        s.part("日", 20195, 505, 135, 944, 555),
        s.cross(452, 961, 62, 0.54),
        s.upright(670, 32, 585, 58),
        s.stroke("㇟", 670, -67, 945, 126),
    )
    yield s.finish(
        "𢁏",
        "告と血の三室、下の横を外して己",
        s.part("告", 12047, 42, -39, 463, 828),
        flick(s, 649, 725),
        *net(s, 512, 466, 948, 743),
        s.part("己", 16684, 495, -54, 954, 420),
    )


def cloth_part(s, t=344, x=155, r=883):
    return s.part("幣", 16849, x, -79, r, t, keep=(6,))


def linked(s, t, x, r, top):
    p = s.glyph("幣", 16849)[6]
    q = fit([[start(465, 338)] + p[1:26] + [line(530, 338), END]], x, -79, r, t)[0]
    return [start(q[0][1][0][0], top)] + q[1:-2] + [line(q[-2][1][0][0], top), END]


def bolt(s, r=360):
    return s.part("帄", 16708, 51, -78, r, 833, keep=(1,))


def linen(s):
    yield s.finish(
        "𢁓",
        "一と払いに巾の縦を接続",
        s.cross(42, 953, 745, 0.79),
        ink(s.stroke("㇒", 42, 493, 338, 716), 9, 9),
        linked(s, 578, 201, 900, 761),
    )
    p = s.glyph("布", 16707)[0]
    yield s.finish(
        "𢁛",
        "左上の横と払いに、上を短い払いとした巾",
        [start(511, 531)] + p[1:42] + [line(576, 531), END],
        cap(s, 415, 868, 603),
    )
    p, q = s.glyph("氏", 22867)
    yield s.finish(
        "𢁤",
        "巾の右の氏から横画を外す",
        bolt(s),
        fit(
            [
                p[:11]
                + q[1:3]
                + p[12:20]
                + [curve((588, 549), (582, 646), (580, 726))]
                + p[26:]
            ],
            391,
            -78,
            963,
            820,
        ),
    )
    yield s.finish(
        "𢁨",
        "尹の下、左の払いまで巾を入れる",
        s.part("尹", 15779, 25, 236, 969, 823),
        cloth_part(s, 386, 239, 907),
    )
    yield s.finish(
        "𢁰",
        "人の下に丷と巾",
        shelter(s, 474, 840),
        ink(s.part("丷", 9587, 263, 394, 728, 518), 6, 8),
        linked(s, 422, 170, 879, 551),
        s.upright(460, 518, 607, 68),
    )


def cloth(s):
    yield s.finish(
        "𢁺",
        "上に払いを置き、中の巾を二重に囲う",
        s.part("𠂆", 59411, 34, -77, 876, 839),
        s.cross(195, 958, 582, 0.62),
        fit(
            [
                remap(
                    s.stroke("㇆"),
                    lambda x, y: (
                        x + round((661 - x) * 0.57) if x < 661 and y < 120 else x,
                        y,
                    ),
                )
            ],
            209,
            -78,
            960,
            494,
        ),
        linked(s, 353, 307, 747, 597),
        s.upright(480, 585, 674),
    )
    yield s.finish(
        "𢂟",
        "二縦と又の下、二横の上の端を縦に折る",
        s.upright(117, 515, 783),
        s.stroke("㇀", 45, 464, 383, 601),
        s.part("川", 16653, 163, 392, 439, 837, keep=(0,)),
        again(s, 417, 394, 960, 784),
        s.bend(134, 760, 166, 346),
        solid(129, 201, 779, 227),
        cloth_part(s, 214, 127, 891),
    )
    yield s.finish(
        "𢂨",
        "凢二つに巾",
        *[s.part("凢", 11096, x, 333, x + 453, 838) for x in (33, 506)],
        cloth_part(s, 303, 181, 879),
    )
    yield s.finish(
        "𢂪",
        "亡、巛、巾の順に置く",
        s.part("盲", 27750, 56, 570, 947, 837, keep=(4,)),
        ink(s.part("巛", 16651, 135, 312, 848, 541), 5, 7),
        cloth_part(s, 306),
    )
    yield s.finish(
        "𢂫",
        "尹の下は角の頭と巾",
        s.part("尹", 15779, 42, 401, 958, 826),
        horn(s, 77, 116, 752, 431),
        linked(s, 211, 225, 891, 290),
    )
    yield s.finish(
        "𢂮",
        "巾と壬の下の横に儿を通す",
        bolt(s),
        cap(s, 426, 912, 837),
        s.cross(437, 939, 550, 0.64),
        s.cross(369, 973, 356, 0.61),
        solid(643, 376, 706, 754),
        s.part("川", 16653, 327, -71, 607, 389, keep=(0,)),
        s.stroke("㇟", 712, -61, 968, 383),
    )
    yield s.finish(
        "𢂯",
        "十の下に小さな人を二つ、下を巾",
        s.cross(53, 952, 685, 0.71),
        s.upright(464, 364, 838),
        *[people(s, x, 368, x + 320, 653) for x in (90, 566)],
        cloth_part(s, 363),
    )


def corners(s, x=146, b=440, r=858, t=840):
    m = (x + r) // 2
    return [
        s.part("𦥑", 60853, x, b, m - 13, t, keep=(0,)),
        s.part("𦥑", 60853, m + 15, b, r, t - 29, keep=(1,)),
    ]


def curtains(s):
    yield s.finish(
        "𢃁",
        "冂と中央の二縦に右払いを二つ、巾",
        box(s, 95, -79, 947, 629),
        s.upright(271, 456, 735, 55),
        s.bend(296, 677, 442, 716, 59),
        flick(s, 489, 715),
        *[ink(s.stroke("㇒", 278, y, 628, y + 152), 6, 6) for y in (359, 241)],
        cloth_part(s, 267, 246, 709),
    )
    yield s.finish(
        "𢃵",
        "臼の側画の間を開け、中央の横を両側へ延ばす",
        *corners(s, 121, 492, 878, 837),
        solid(34, 643, 190, 670),
        s.cross(757, 966, 634, 0.53),
        horn(s, 58, 125, 751, 494),
        linked(s, 247, 174, 924, 344),
    )
    yield s.finish(
        "𢃹",
        "冂を重ねて夂と巾、両側を払う",
        box(s, 88, -80, 947, 662),
        s.post(244, 587, 774, 61, True),
        s.bend(301, 702, 589, 775),
        ink(s.stroke("㇒", 184, 397, 398, 577), 4, 3),
        drop(s, 628, 439, 812, 576),
        ink(s.part("夂", 13988, 196, 223, 771, 537), 4, 7),
        cloth_part(s, 225, 209, 719),
    )


def double(s, b):
    p = s.glyph("帚", 16739)[1]
    return [
        s.cross(67, 912, b + 363, 0.64),
        s.part("帚", 16739, 24, b + 176, 973, b + 333, keep=(2,)),
        fit([p[:26] + [line(530, 650), line(465, 650), END]], 184, b, 848, b + 380),
    ]


def banners(s):
    yield s.finish(
        "𢄀",
        "冖と巾を重ね、上の横から縦を下ろす形を二度置く",
        *double(s, -79),
        *double(s, 403),
    )
    p, q = s.glyph("戈", 18525)
    yield s.finish(
        "𢄅",
        "巾の右は戈の下に滅の火を置く",
        bolt(s, 314),
        fit(
            [
                p,
                q[:4]
                + [line(918, 537)]
                + shift(q[5:8], 0, -38)
                + [line(435, 566)]
                + q[9:13]
                + [line(52, 561), line(61, 532)]
                + q[15:],
            ],
            311,
            -81,
            966,
            834,
        ),
        s.cross(335, 547, 440, 0.49),
        ink(s.part("火", 24711, 316, 62, 535, 405), 13, 6),
    )


def long_middle(s):
    p = s.glyph("巾", 16701)[0]
    return fit(
        [p[:23] + [line(530, 2213), line(464, 2213)] + p[26:]], 185, -78, 880, 785
    )


def flags(s):
    yield s.finish(
        "𢄉",
        "一と巾の間に左の二払いと夕、右の又",
        s.cross(46, 955, 764, 0.74),
        long_middle(s),
        *[ink(s.stroke("㇒", 67, b, 429, b + 136), 6, 5) for b in (514, 607)],
        ink(s.part("夕", 14028, 44, 143, 432, 501), 7, 3),
        again(s, 569, 310, 953, 700),
    )
    yield s.finish(
        "𢄕",
        "人と亠に凶、交差の両側に点、下は巾",
        shelter(s, 523, 844),
        s.part("亠", 9730, 324, 572, 672, 731),
        s.upright(172, 255, 532, 54),
        s.upright(774, 257, 527, 54),
        solid(190, 299, 809, 326),
        ink(s.part("㐅", 2451, 353, 346, 658, 557), 8, 6),
        *[drop(s, x, 404, x + 107, 502) for x in (263, 641)],
        cloth_part(s, 247, 131, 899),
    )
    yield s.finish(
        "𢄖",
        "由と小さな人屋根の両側に折れと短い払い、下に巾",
        s.part("由", 26958, 165, 471, 861, 845),
        shelter(s, 158, 480),
        s.upright(147, 264, 448, 51),
        solid(175, 324, 355, 349),
        *[
            ink(s.stroke("㇒", x, b, x + 107, b + 139), 8, 3)
            for x, b in ((599, 317), (739, 237))
        ],
        cloth_part(s, 302, 207, 823),
    )
    yield s.finish(
        "𢄚",
        "左右の臼を離し、その下に夕と巾",
        *corners(s, 177, 534, 825, 840),
        ink(s.part("夕", 14028, 39, 174, 910, 514), 5, 9),
        cloth_part(s, 219, 181, 895),
    )


def broad_bag(s):
    # Keep the two successive left-falling strokes distinct.
    p = s.part("包", 11541, 51, 76, 813, 485, keep=(0,))[0]
    p = [
        start(363, 485),
        curve((300, 343), (165, 194), (51, 111)),
        line(62, 94),
        curve((216, 180), (325, 291), (383, 379)),
        line(718, 379),
        *remap(
            p[5:12],
            lambda i, j: (i + round((720 - i) * 0.45), j + round((j - 76) * 0.33)),
        ),
        curve((764, 147), (771, 300), (779, 387)),
        line(743, 428),
        line(718, 408),
        line(401, 408),
        line(425, 445),
        curve((450, 444), (462, 453), (463, 467)),
        END,
    ]
    _, q, a = closed_bag(s, 86, -51, 936, 471)

    def adjust(x, y):
        if x < 591:
            return x + 44, y
        if y > 40:
            return x, y + 51
        return x, y

    q = remap(q, adjust)
    q[-2] = line(258, 276)
    return [p, q, remap(a, adjust)]
