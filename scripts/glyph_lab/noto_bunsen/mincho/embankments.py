"""Repeated fields and layered compounds with earth or scholar."""

from .alternates import END, curve, line, remap, shift, start
from .crossed_hands import again, mu
from .crosses import upper
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink
from .soils import cap, floor, ground


def draw(original):
    s = Drawing(original)
    yield from sons(s)
    yield from stacks(s)
    yield from valley(s)
    yield from frames(s)
    yield from solids(s)
    yield from tops(s)


def moon_dots(s, x, y, r, t):
    p = s.glyph("肋", 32399)[2]
    return [
        fit(
            [
                p[:5]
                + [curve((172, 346), (170, 576), (170, 753)), line(316, 753)]
                + p[6:]
            ],
            x,
            y,
            r,
            t,
        ),
        *[drop(s, x + 82, h, r - 96, h + 109) for h in (y + 300, y + 510)],
    ]


def deer(s, *bounds):
    a, p, b, c, *_ = s.glyph("鹿", 46714)
    return fit(
        [
            a,
            p[:13] + p[23:],
            b,
            c,
            solid(368, 543, 431, 697),
            solid(598, 543, 661, 697),
        ],
        *bounds,
    )


def sons(s):
    yield s.finish(
        "𡏸",
        "上に子と幺、中央に横、下は凵に交差と土",
        ink(s.part("孫", 15378, 40, 441, 464, 830, keep=(4,)), 2, 5),
        ink(s.part("幺", 16889, 443, 431, 915, 836), 6, 5),
        s.cross(447, 961, 558, 0.58),
        pit(s, 148, 876, 411, 112),
        ink(s.part("㐅", 2451, 270, 190, 713, 391), 6, 9),
        floor(s, 132),
    )
    yield s.finish(
        "𡐐",
        "左右の月に点を二つずつ入れ、彡を挟む",
        ground(s, 246),
        *moon_dots(s, 216, -78, 508, 803),
        ink(s.part("彡", 17356, 503, 21, 704, 807), 7, 2),
        *moon_dots(s, 674, -78, 966, 821),
    )
    yield s.finish(
        "𡐑",
        "坴の上部の下、囧の中を日とする",
        s.part("坴", 13348, 48, 441, 943, 844, keep=(1,)),
        s.part("莔", 34058, 106, -76, 916, 429, keep=(1, 2, 3)),
        solid(369, 47, 633, 72),
    )
    yield s.finish(
        "𡐝",
        "右を鹿の上部とし、下に火を置く",
        ground(s, 317),
        *deer(s, 249, -73, 961, 837),
        ink(s.part("火", 24711, 412, -75, 963, 310), 6, 5),
    )
    yield s.finish(
        "𡐟",
        "撇と縦の両側に人を二つずつ置き、下に横と鉤",
        ground(s, 312),
        *twins(s, 348),
        s.part("甹", 26966, 332, -76, 957, 426, keep=(0,)),
    )
    yield s.finish(
        "𡐪",
        "上は左右それぞれに縦二本、下に开と土",
        *[
            s.upright(x, 458 if x in (144, 797) else 655, 839, 60)
            for x in (144, 378, 559, 797)
        ],
        solid(176, 689, 408, 718),
        solid(589, 689, 820, 718),
        s.cross(172, 457, 577, 0.43),
        s.cross(520, 831, 577, 0.43),
        solid(177, 488, 822, 515),
        *two_open(s),
        floor(s, 178),
    )


def two_open(s):
    p = s.glyph("开", 17160)[0]
    q = [start(305, 723)] + p[5:7] + p[9:13] + [line(372, 723), END]
    return [
        ink(fit([q], 47, 145, 366, 379), 2, 7),
        solid(652, 169, 716, 388),
        *[
            s.cross(x, r, y, 0.55)
            for x, r in ((64, 467), (541, 951))
            for y in (248, 372)
        ],
    ]


def twins(s, b):
    return [
        cap(s, 355, 923),
        solid(599, b, 661, 757),
        *[
            ink(
                s.part("巫", 16676, x, y, x + 227, y + (715 - b) // 2 + 3, keep=(1,)),
                9,
                5,
            )
            for x in (338, 697)
            for y in (b + 28, (662 + b) // 2 + 9)
        ],
    ]


def tower(s):
    return [
        ground(s, 285),
        s.bend(328, 819, 467, 798),
        s.cross(402, 772, 693, 0.5),
        solid(544, 593, 607, 709),
        s.cross(401, 777, 574, 0.52),
        s.post(355, 172, 525, 60, True),
        solid(378, 477, 852, 505),
        s.cross(452, 789, 391, 0.46),
        solid(572, 293, 632, 403),
        s.cross(448, 794, 288, 0.48),
        s.stroke("㇆", 369, -77, 944, 253),
    ]


def stacks(s):
    yield s.finish(
        "𡑊",
        "二対の人を縦で分け、土の下まで貫く",
        ground(s, 300),
        *twins(s, 191),
        solid(599, -27, 661, 251),
        s.cross(329, 923, 161, 0.61),
        s.cross(287, 971, -48, 0.7),
    )
    yield s.finish(
        "𡑏",
        "右の二つの折れの中に工を置き、下を口とする",
        *tower(s),
        mouth(s, 412, -7, 776, 176),
    )
    yield s.finish(
        "𡑘",
        "氏と侖、下を土とする",
        s.part("氏", 22867, 42, 233, 433, 837),
        s.part("侖", 10086, 459, 232, 961, 839),
        floor(s, 202),
    )
    yield s.finish(
        "𡑙",
        "右上に歹と水、下に木",
        ground(s, 288),
        ink(s.part("歹", 22610, 298, 374, 577, 819), 5, 4),
        ink(s.part("水", 22927, 591, 391, 962, 836), 3, 3),
        s.part("木", 20718, 273, -79, 968, 360),
    )
    yield s.finish(
        "𡑹",
        "折れの中に二つの工、下を四点とする",
        *tower(s),
        ink(s.part("灬", 24714, 276, -47, 754, 161), 7, 6),
    )
    a = s.glyph("藂", 35375)
    yield s.finish(
        "𡒍",
        "聚の耳の横画を右端まで通し、下に土を置く",
        fit(
            [
                *a[1:3],
                remap(a[3], lambda x, y: (x, round(0.91 * (y + 79)) - 79)),
                remap(a[4], lambda x, y: (x, round(289 + (y - 274) * 0.853))),
                remap(a[5], lambda x, y: (x, round(289 + (y - 274) * 0.853))),
                *a[6:9],
                a[9][:8] + [line(926, 604)] + shift(a[9][9:12], 371, 0) + a[9][12:],
            ],
            43,
            165,
            960,
            839,
        ),
        floor(s, 149),
    )


def crown(s, x, y, r, t):
    return [ink(s.part("巤", 16665, x, y, r, t, keep=(0, 1, 2)), 4, 4)]


def valley(s):
    yield s.finish(
        "𡒏",
        "右に巛と交差を囲う口、下は曲がりの中に水",
        ground(s, 306),
        *crown(s, 317, 626, 904, 842),
        mouth(s, 350, 357, 911, 619),
        ink(s.part("㐅", 2451, 452, 419, 783, 551), 8, 9),
        s.part("風", 44099, 214, -74, 968, 333, keep=(3,)),
        ink(s.part("水", 22927, 444, -76, 797, 279, keep=(0,)), 3, 4),
        drop(s, 403, 118, 486, 244),
        s.stroke("㇀", 379, 0, 580, 120),
    )
    yield s.finish(
        "𡒑",
        "三つの山、下に圭を囲む",
        *little_hill(s, 190, 629, 817, 840),
        *[p for x in (66, 512) for p in little_hill(s, x, 448, x + 410, 609)],
        s.part("風", 44099, 39, -59, 963, 433, keep=(3,)),
        s.part("圭", 13250, 226, -41, 737, 359),
    )
    yield s.finish(
        "𡒓",
        "臣の右に撇と二横、内に縦二本の口、下に土",
        s.part("臣", 33137, 82, 211, 454, 815),
        s.part("𠂉", 59413, 454, 523, 950, 834),
        s.cross(563, 909, 538, 0.55),
        mouth(s, 518, 230, 921, 485),
        *[solid(x, 277, x + 45, 451) for x in (634, 737)],
        floor(s, 191),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡒣",
        "右を廿と中、左右の点と人、下に土とする",
        ground(s, 298),
        s.part("廿", 17159, 306, 585, 939, 834),
        mouth(s, 367, 339, 880, 557),
        solid(577, 349, 637, 638),
        ink(fit([p[:3] + p[5:13] + p[17:]], 283, 157, 968, 394), 3, 8),
        drop(s, 349, 239, 449, 325),
        ink(s.stroke("㇒", 764, 236, 890, 317), 5, 3),
        s.cross(387, 861, 60, 0.53),
        s.cross(291, 953, -55, 0.65),
        s.upright(578, -39, 210),
    )
    yield s.finish(
        "𡒽",
        "土を入れた凵を三つ重ね、下に土を置く",
        *pitted(s, 195, 513, 805, 831),
        *[p for x in (61, 519) for p in pitted(s, x, 199, x + 410, 490)],
        floor(s, 178),
    )
    yield s.finish(
        "𡓓",
        "人の上下に臼を分けて置き、下を土とする",
        *hands(s, 532, 834),
        ink(s.part("𠆢", 59434, 39, 363, 965, 599), 4, 7),
        *hands(s, 168, 392),
        floor(s, 151),
    )
    yield s.finish(
        "𡓙",
        "业と厶、二本の縦に三横を通し下に又を添える",
        ground(s, 298),
        ink(s.part("业", 9550, 287, 672, 961, 840), 2, 4),
        mu(s, 386, 540, 873, 682),
        *[s.cross(329, 936, y, 0.49) for y in (249, 348, 443)],
        s.upright(443, -76, 531, 59),
        s.upright(676, 251, 534, 55),
        s.upright(336, 10, 203, 51),
        s.stroke("㇀", 265, -34, 525, 64),
        again(s, 507, -76, 950, 218),
    )


def pitted(s, x, b, r, t):
    w = r - x
    k = x + w // 2 - 29
    return [
        pit(s, x, r, t - 13, b),
        s.cross(x + 105, r - 94, t - 110, 0.41),
        s.cross(x + 83, r - 90, b + 100, 0.42),
        s.upright(k, b + 116, t, 51),
    ]


def little_hill(s, x, b, r, t):
    w = 58
    return [
        *[s.upright(k, b, t - 22, w) for k in (x, r - w)],
        s.upright((x + r - w) // 2, b + 36, t, w),
        solid(x + 18, b + 32, r - 26, b + 58),
    ]


def hands(s, y, t):
    p = s.glyph("臼", 33186)[0]
    return fit(
        [
            p[:7] + [line(453, 15), line(453, 44)] + p[23:],
            [start(810, 15)] + p[7:23] + [line(545, 44), line(532, 15), END],
        ],
        177,
        y,
        846,
        t,
    )


def double(s, side=False):
    x = 277 if side else 32
    w = 355 if side else 464
    m = x + w // 2 - 28
    return [
        s.part("亯", 9759, x, 355 if side else 316, x + w, 834),
        *(
            [
                ink(s.part("丷", 9587, x + 52, 210, x + w - 58, 327), 4, 4),
                solid(m, -74, m + 56, 189),
                *[s.cross(x, x + w, z, 0.47) for z in (18, 98, 179)],
            ]
            if side
            else [
                *[
                    solid(x + a, 235, x + a + 52, 335)
                    for a in (w // 4, w * 3 // 4 - 53)
                ],
                s.upright(m, -77, 230, 56),
                *[s.cross(x, x + w, z, 0.53) for z in (237, 96, -5)],
            ]
        ),
    ]


def frames(s):
    yield s.finish(
        "𡓛",
        "谷に宀と吉を添え下に土",
        s.part("谷", 38595, 38, 225, 470, 837),
        s.part("宀", 15418, 475, 653, 973, 842),
        solid(687, 506, 750, 746),
        s.cross(565, 874, 614, 0.51),
        s.cross(494, 951, 497, 0.56),
        mouth(s, 544, 216, 906, 472),
        floor(s, 206),
    )
    yield s.finish(
        "𡓼",
        "左を止と谷、右を谷とし、下に土",
        s.part("止", 22572, 44, 633, 469, 834),
        ink(s.part("谷", 38595, 43, 202, 470, 613), 2, 4),
        s.part("谷", 38595, 468, 213, 959, 836),
        floor(s, 189),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡔂",
        "宀の中に工を四つ置き、両側に払いと短い折れ、下を土とする",
        s.part("宀", 15418, 41, 607, 960, 841),
        *[ink(s.part("王", 26218, x, 364, x + 352, 602), 1, 4) for x in (127, 517)],
        ink(fit([p[:3] + p[5:13] + p[17:]], 48, 156, 963, 376), 4, 6),
        ink(s.stroke("㇒", 131, 220, 351, 331), 10, 3),
        s.stroke("㇀", 64, 204, 334, 259),
        ink(s.stroke("㇇", 628, 158, 902, 340), 6, 4),
        floor(s, 202),
    )
    yield s.finish(
        "𡔈",
        "一と八の下に曲がりを置き、内に貝二つと土",
        s.cross(50, 946, 760, 0.78),
        ink(s.stroke("㇒", 52, 600, 397, 729), 7, 7),
        drop(s, 570, 610, 926, 722),
        s.part("風", 44099, 39, -71, 973, 598, keep=(3,)),
        *[s.part("貝", 38774, x, 148, x + 234, 510) for x in (240, 498)],
        s.upright(439, -40, 123, 54),
        s.cross(274, 685, 26, 0.47),
        s.cross(178, 772, -57, 0.53),
    )
    yield s.finish(
        "𡔊",
        "左を亯と羊、右を丮に土とする",
        *double(s),
        s.part("丮", 9574, 523, 337, 965, 841, keep=(0,)),
        s.part("川", 16653, 503, 309, 681, 806, keep=(0,)),
        s.cross(530, 749, 549, 0.46),
        s.cross(530, 749, 664, 0.46),
        s.part("土", 13234, 503, -46, 960, 337),
    )
    yield s.finish(
        "𡔋",
        "土、亯と下の丷の順に置き、右に攴を添える",
        ground(s, 246),
        *double(s, True),
        *upper(s, 748, 514, 957, 836),
        again(s, 642, -78, 975, 503),
    )


def triple_field(s, x, b, r, t):
    # Four verticals below the three upper posts. Only the two middle
    # ones continue past the low crossbar to frame a final cell.
    a = [
        s.upright(62, 309, 423, 47),
        s.upright(210, 326, 439, 48),
        s.upright(350, 309, 422, 48),
        solid(74, 326, 374, 350),
        [
            start(53, 292),
            line(53, 170),
            curve((53, 104), (37, 54), (4, 9)),
            line(17, -1),
            curve((85, 39), (101, 121), (101, 171)),
            line(101, 272),
            END,
        ],
        s.bend(64, 371, 109, 268, 45),
        solid(57, 140, 392, 163),
        s.post(158, 0, 338, 46),
        s.post(265, 0, 338, 46),
        solid(168, 34, 295, 57),
    ]
    return fit(a, x, b, r, t, keep=False)


def solids(s):
    yield s.finish(
        "𡔘",
        "二つの土の間とその下の左右に、山の下が三列で中央だけ一段長い形を置く",
        ink(s.part("圦", 13241, 43, 456, 277, 815, keep=(0,)), 5, 3),
        ink(s.part("土", 13234, 744, 436, 968, 820), 6, 4),
        triple_field(s, 251, 399, 730, 833),
        *[triple_field(s, x, -75, x + 446, 375) for x in (38, 504)],
    )
    yield s.finish(
        "𡔙",
        "三つの鹿、上の左に土を置く",
        s.part("圦", 13241, 35, 509, 280, 820, keep=(0,)),
        s.part("鹿", 46714, 270, 368, 960, 843),
        *[s.part("鹿", 46714, x, -74, x + 437, 346) for x in (42, 510)],
    )
    p = s.glyph("用", 26943)[2]
    yield s.finish(
        "𡔝",
        "士と外枠の中に下が開いた二本の縦",
        s.part("士", 13958, 67, 488, 948, 835),
        fit(
            [
                p[:5]
                + [
                    curve((233, 419), (234, 500), (234, 737)),
                    line(804, 737),
                    line(804, 250),
                    line(818, 250),
                    line(860, 267),
                ]
                + p[18:]
            ],
            52,
            -78,
            876,
            440,
        ),
        *[s.post(x, 88, 397, 64) for x in (409, 597)],
        solid(211, 158, 453, 187),
        solid(630, 158, 819, 187),
    )
    yield s.finish(
        "𡔤",
        "吉の下に丹を置き、点を縦に替える",
        s.part("吉", 11944, 67, 403, 934, 839),
        fit(
            [
                s.glyph("丹", 9590)[2][:3]
                + [line(235, -72), line(244, -72), line(302, -53)]
                + [line(302, 351)]
                + s.glyph("丹", 9590)[2][6:],
                s.glyph("丹", 9590)[1],
            ],
            45,
            -78,
            960,
            387,
        ),
        solid(476, 151, 537, 354),
    )
    yield s.finish(
        "𡔥",
        "士の下に二重の凵、横を通す",
        s.part("士", 13958, 37, 566, 955, 834),
        pit(s, 115, 909, 530, -78),
        pit(s, 327, 682, 530, 91),
        s.cross(34, 964, 315, 0.82),
    )


def blanket(s):
    return [
        s.part("士", 13958, 93, 616, 906, 838),
        s.part("冖", 10973, 36, 433, 962, 577),
    ]


def tops(s):
    yield s.finish(
        "𡔦",
        "吉の口の下から二本の縦を引いて二横を通す",
        s.part("吉", 11944, 46, 256, 946, 838),
        *[solid(x, -31, x + 65, 311) for x in (346, 586)],
        s.cross(41, 964, 128, 0.74),
        s.cross(111, 868, -53, 0.71),
    )
    yield s.finish(
        "𡔫",
        "士と冖、交差を囲み下に一",
        *blanket(s),
        mouth(s, 179, 39, 842, 405),
        ink(s.part("㐅", 2451, 286, 144, 697, 332), 7, 7),
        s.cross(65, 956, -36, 0.76),
    )
    yield s.finish(
        "𡔬",
        "士と横から折れた曲がりの中に里",
        s.part("士", 13958, 61, 580, 928, 841),
        s.part("丮", 9574, 49, -67, 965, 533, keep=(0,)),
        s.part("里", 41263, 48, -45, 713, 425),
    )
    yield s.finish(
        "𡔻",
        "士と冖の下に三つの払い、右は横画と日を曲がりで囲む",
        *blanket(s),
        s.cross(326, 730, 390, 0.59),
        ink(s.part("彡", 17356, 42, -39, 393, 420), 6, 6),
        s.stroke("㇟", 456, -53, 963, 417),
        s.part("日", 20195, 594, 48, 891, 353),
    )
