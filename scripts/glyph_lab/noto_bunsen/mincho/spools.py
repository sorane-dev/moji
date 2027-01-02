"""Piled threads, feathers and mortar forms."""

from .alternates import END, curve, line, remap, shift, start
from .beams import double_deer
from .bends import flick
from .boars import curved_hook
from .crooks import dyad
from .crossed_hands import again
from .crosses import upper
from .filaments import thread
from .fragments import fit, solid
from .initial_lines import small_cross
from .knots import book
from .lips import drop
from .moonlight import moon
from .partners import net, people
from .pits import pit
from .roots import tail
from .silk import cord, silk
from .singles import Drawing, collect, ink
from .sprouts import shelter
from .squares import box
from .staffs import branch
from .tiers import plates, stepped
from .tiers import trunk as trunk_foot
from .towns import slope
from .tracks import month


def silk_side(s):
    yield s.finish(
        "𮇬",
        "止の二つの縦と天、右に人と米",
        *trunk_foot(s),
        shelter(s, 440, 838, 410, 965),
        s.part("米", 30372, 469, -76, 957, 483),
    )
    yield s.finish(
        "𮈅",
        "糸と匁、右の払いを左の斜画の途中から出す",
        ink(silk(s, 392), 3, 1),
        ink(s.part("勹", 11526, 385, -76, 900, 834), 2, 2),
        ink(s.stroke("㇒", 361, -76, 686, 641), 12, 4),
        ink(s.stroke("㇏", 462, 16, 967, 541), 13, 5),
    )
    p = s.glyph("丈", 9521)[0]
    left = (
        p[:6]
        + [
            curve((541, 66), (606, 27), (687, -12)),
            curve((789, -49), (801, 19), (523, 168)),
        ]
        + p[10:]
    )
    yield s.finish(
        "𮈌",
        "糸に二つの丈、初めの右払いを止める",
        silk(s, 303),
        ink(fit([left], 302, -70, 643, 831), 9, 3),
        ink(s.part("丈", 9521, 612, -76, 970, 832), 9, 3),
    )
    q, sweep = s.glyph("刄", 11144)
    yield s.finish(
        "𮈛",
        "生と刄、下を糸にする",
        s.part("生", 26931, 46, 421, 491, 835),
        fit(
            [
                q,
                [
                    start(138, 565),
                    line(119, 545),
                    curve((246, 435), (310, 398), (374, 353)),
                ]
                + sweep[9:33]
                + [curve((248, 471), (194, 515), (138, 565)), END],
            ],
            494,
            397,
            962,
            809,
        ),
        cord(s, 46, -76, 947, 417),
    )
    yield s.finish(
        "𮈦",
        "糸に卉と一、下は夂",
        silk(s, 354),
        s.cross(390, 944, 710, 0.54),
        s.upright(616, 570, 840),
        s.cross(391, 956, 515, 0.48),
        *[s.upright(x, 346, 664) for x in (458, 780)],
        s.cross(355, 965, 341, 0.54),
        s.part("夂", 13988, 359, -78, 968, 390),
    )
    yield s.finish(
        "𮈷",
        "糸と亠、矢の形の下に口",
        silk(s, 342),
        s.upright(595, 697, 837),
        s.cross(345, 967, 678, 0.6),
        ink(s.stroke("㇒", 404, 448, 606, 691), 11, 6),
        slope(s, 382, 426, 849, 516),
        drop(s, 733, 423, 925, 599),
        s.post(605, 188, 470),
        ink(s.stroke("㇒", 339, 178, 626, 439), 10, 4),
        ink(s.stroke("㇏", 656, 183, 968, 442), 10, 5),
        s.part("口", 11898, 440, -75, 872, 148),
    )
    yield s.finish(
        "𮉈",
        "糸と䒑、縦を二本通したヨと从",
        silk(s, 335),
        *dyad(s, 410, 591, 842, 833),
        s.cross(327, 951, 604, 0.55),
        s.bend(431, 831, 244, 516),
        solid(416, 272, 847, 301),
        s.cross(355, 963, 375, 0.52),
        *[s.post(x, 282, 624) for x in (534, 701)],
        *[people(s, x, -47, x + 303, 221) for x in (319, 642)],
    )
    yield s.finish(
        "𮉗",
        "糸に尸と二つの田、下は皿",
        silk(s, 312),
        fit(collect(plates(s)), 309, -76, 948, 814),
    )
    yield s.finish(
        "𮉟", "糸に二つの内をのせた麗", silk(s, 308), *double_deer(s, 292, 973)
    )


def baskets(s):
    yield s.finish(
        "𮉰",
        "缶の横画を二つの縦画でつなぐ",
        s.part("𠂉", 59413, 71, 469, 911, 839),
        s.upright(481, -9, 709),
        *[s.upright(x, 278, 625) for x in (265, 716)],
        s.cross(56, 949, 466, 0.66),
        s.cross(111, 905, 266, 0.61),
        pit(s, 142, 867, 225, -70),
    )
    yield s.finish(
        "𮉼",
        "撇の下に用と二つの横",
        flick(s, 374, 702),
        s.upright(179, -75, 753),
        s.stroke("㇆", 204, -75, 897, 749),
        s.post(486, -51, 693),
        *[s.cross(54, 955, y, 0.64) for y in (224, 453)],
    )
    yield s.finish(
        "𮊆",
        "竹の左と罒、下に犮の変形",
        s.part("𠂉", 59413, 42, 520, 927, 841),
        *net(s, 161, 375, 848, 620),
        s.cross(90, 860, 266, 0.49),
        drop(s, 816, 234, 955, 369),
        ink(s.stroke("㇒", 49, -46, 471, 350), 10, 4),
        again(s, 205, -78, 944, 240),
    )
    yield s.finish(
        "𮊌",
        "冂、二つの交差の下に糸と七の形",
        box(s, 107, -77, 935, 802),
        *[fit([small_cross(s)[:-2] + [END]], x, 457, x + 244, 700) for x in (225, 546)],
        ink(cord(s, 195, -39, 505, 460), 6, 4),
        s.upright(612, 320, 442),
        s.cross(494, 821, 305, 0.46),
        s.stroke("㇟", 538, 39, 761, 327),
    )
    p = s.stroke("㇄")
    yield s.finish(
        "𮊷",
        "縦の折れと二横、罒の下に月と羊と丮の変形",
        fit(
            [p[:4] + [line(951, 42)] + shift(p[5:12], 379, 0) + p[12:]],
            53,
            576,
            946,
            840,
        ),
        s.cross(239, 846, 749, 0.49),
        s.cross(239, 870, 665, 0.45),
        s.part("罒", 31772, 132, 368, 854, 542),
        s.part("月", 20657, 36, -77, 348, 360),
        s.part("羊", 31866, 351, -78, 640, 341, keep=(1,)),
        drop(s, 403, 229, 474, 335),
        s.part("丮", 9574, 633, -66, 960, 343, keep=(0,)),
        s.cross(655, 803, 186, 0.33),
        s.cross(647, 813, 86, 0.32),
        ink(s.stroke("㇓", 591, -76, 754, 312), 7, 2),
    )


def feathers(s):
    for ch in "𮊿𮋀":
        bottom = (
            [s.part("小", 15709, 132, -78, 725, 284), drop(s, 694, -2, 894, 220)]
            if ch == "𮊿"
            else [
                s.stroke("㇚", 280, -77, 511, 348),
                ink(s.stroke("㇒", 98, -7, 330, 192), 9, 5),
                ink(s.stroke("㇏", 510, -40, 962, 236), 10, 4),
                ink(s.stroke("㇒", 657, 44, 816, 180), 12, 5),
            ]
        )
        yield s.finish(
            ch,
            "二つのヨの下に人と水の点画",
            *[v for x in (109, 531) for v in book(s, x, 472, x + 395, 769)],
            shelter(s, 191, 433),
            *bottom,
        )
    rice = s.part("粞", 30456, 40, 343, 448, 838, keep=(0, 1, 2))
    rice[2][13:16] = remap(rice[2][13:16], lambda a, b: (a, b - 33))
    yield s.finish(
        "𮋒",
        "米の右下は点。下は田。右の羽の中は横画二本ずつ",
        ink(rice, 1, 4),
        s.part("田", 26957, 83, -77, 409, 306),
        *[curved_hook(s, x, -77, x + 208, 802) for x in (457, 724)],
        *[solid(x, y, x + 162, y + 29) for x in (471, 738) for y in (271, 494)],
    )
    yield s.finish(
        "𮋝",
        "耂の下に上と日。最上部の縦は横画でいったん止める",
        s.cross(205, 713, 670, 0.57),
        s.upright(426, 518, 834),
        s.cross(56, 939, 509, 0.63),
        s.stroke("㇒", 42, 202, 892, 803),
        *upper(s, 461, 235, 837, 478),
        s.cross(316, 931, 231, 0.56),
        ink(s.part("日", 20195, 245, -77, 831, 194), 1, 4),
    )


def writing(s):
    yield s.finish(
        "𮌁",
        "五横を縦で結び、下の横から右へ点を引く",
        s.upright(463, -80, 835),
        *[
            s.cross(x, 1000 - x, y, 0.58)
            for x, y in ((148, 735), (75, 624), (131, 514), (108, 407), (47, 292))
        ],
        drop(s, 487, 20, 857, 245),
    )
    p = s.glyph("聿", 32380)[0]
    yield s.finish(
        "𮌂",
        "聿の下に儿を置く",
        p[:14]
        + [line(326, 285), line(334, 256)]
        + p[16:18]
        + [line(326, 135), line(334, 106)]
        + p[20:25]
        + [line(653, 106), line(684, 118), line(629, 171), line(606, 135)]
        + p[29:31]
        + [line(646, 256), line(687, 269), line(628, 322), line(607, 285)]
        + p[35:],
        s.glyph("聿", 32380)[1:],
        ink(s.stroke("㇓", 45, -66, 266, 356), 12, 4),
        s.stroke("㇟", 745, -46, 936, 315),
    )
    yield s.finish(
        "𮌄",
        "肀に冂を重ねて中に二つの干の形",
        s.bend(139, 803, 459, 729),
        solid(142, 510, 844, 538),
        s.cross(49, 951, 597, 0.6),
        s.upright(471, -79, 842),
        s.upright(92, -75, 448),
        s.bend(123, 830, -69, 422),
        *[
            v
            for x in (167, 557)
            for v in (
                s.cross(x, x + 226, 288, 0.39),
                s.cross(x - 7, x + 250, 176, 0.41),
                s.post(x + 84, -67, 194),
            )
        ],
    )
    yield s.finish(
        "𮌏",
        "月に丷と弓",
        moon(s, 45, 376),
        *dyad(s, 473, 652, 882, 837),
        s.part("弓", 17194, 406, -70, 945, 694),
    )
    yield s.finish(
        "𮌐",
        "人の上に丿と丶、下に月",
        ink(s.stroke("㇒", 46, 571, 226, 824), 11, 4),
        drop(s, 687, 661, 932, 822),
        s.cross(218, 792, 644, 0.48),
        s.cross(69, 944, 510, 0.56),
        ink(s.stroke("㇒", 44, 222, 539, 827), 9, 5),
        ink(s.stroke("㇏", 512, 251, 957, 660), 9, 5),
        *month(s, 248, -78, 798, 381),
    )
    p = s.stroke("㇄")
    yield s.finish(
        "𮌩",
        "上から亾と口、下に月と丮",
        fit(
            [p[:4] + [line(921, 42)] + shift(p[5:12], 355, 0) + p[12:]],
            100,
            596,
            933,
            839,
        ),
        ink(s.stroke("㇒", 240, 680, 570, 829), 7, 6),
        drop(s, 449, 682, 811, 807),
        s.part("口", 11898, 185, 381, 834, 556),
        s.part("月", 20657, 47, -77, 430, 338),
        s.part("丮", 9574, 429, -71, 967, 370, keep=(0,)),
        s.cross(458, 739, 191, 0.4),
        s.cross(462, 755, 88, 0.41),
        ink(s.stroke("㇓", 445, -74, 647, 325), 9, 4),
    )
    yield s.finish(
        "𮍉",
        "肉の中に人を二つ。右下端は鉤。右の幺と助の下に凢と力",
        narrow_meat(s),
        ink(thread(s, 385, 462, 557, 831), 11, 2),
        ink(s.part("助", 11400, 556, 414, 957, 835), 7, 3),
        ink(s.stroke("㇓", 366, -74, 482, 313), 18, 5),
        s.bend(428, 549, 100, 321, 55),
        ink(s.stroke("㇟", 550, -62, 963, 237), 3, 7),
        ink(s.part("力", 11384, 672, 39, 930, 383), 10, 4),
        ink(fit([flick(s, 453, 199)], 448, 296, 554, 429), 5, 3),
    )


def narrow_meat(s):
    p, q = ink(s.part("肉", 32396, 59, -72, 351, 822), 10, 0)
    # Keep the tip of the hook long enough to see at this width.
    p[17:22] = [
        curve((284, 15), (279, 9), (268, 9)),
        curve((255, 9), (212, 14), (190, 15)),
        line(190, 1),
        curve((216, -3), (239, -12), (249, -24)),
        curve((258, -35), (262, -55), (263, -72)),
    ]
    return [p, q]


def wide_steps(s):
    return [
        s.upright(157, -75, 817),
        *[
            remap(
                s.bend(183, x, y - 275, y),
                lambda a, b, y=y: (a + min(0, (b - y) // 9), b),
            )
            for x, y in ((619, 772), (708, 521), (794, 276))
        ],
        solid(187, -5, 820, 21),
    ]


def left_frame(s):
    return [
        s.upright(86, 417, 807),
        solid(115, 462, 289, 491),
        solid(45, 329, 277, 359),
        ink(s.stroke("㇓", 39, -66, 201, 348), 8, 4),
    ]


def stabbing(s):
    return [
        s.stroke("㇂", 533, -73, 946, 837),
        drop(s, 725, 691, 886, 844),
        ink(s.stroke("㇒", 485, -74, 882, 552), 9, 4),
    ]


def sides(s):
    yield s.finish("𮍌", "左に一本の縦、右は段に組んだ三つの折れ", *wide_steps(s))
    yield s.finish(
        "𮍍",
        "段の形の右に又",
        fit(collect(stepped(s)), 83, -76, 479, 807),
        again(s, 447, -67, 963, 764),
    )
    yield s.finish(
        "𮍎",
        "左の縦と二つの横、右に臣",
        *left_frame(s),
        s.part("厂", 11750, 160, -69, 967, 832),
        s.part("臣", 33137, 390, 10, 943, 703),
    )
    yield s.finish(
        "𮍐",
        "二本の縦に段と戈を重ねる",
        s.upright(65, 349, 767),
        solid(101, 419, 281, 449),
        s.part("厂", 11750, 131, -70, 951, 735),
        fit(collect(stepped(s)), 303, 17, 554, 570),
        *stabbing(s),
    )
    yield s.finish(
        "𮍒",
        "二点と厂、臣と戈、上に点",
        drop(s, 341, 694, 533, 836),
        drop(s, 58, 404, 201, 633),
        slope(s, 65, 136, 239, 307),
        s.part("厂", 11750, 89, -77, 969, 693),
        s.part("臣", 33137, 322, 102, 594, 598),
        *stabbing(s),
    )
    yield s.finish(
        "𮍠",
        "至に支の変形と点",
        s.part("致", 33168, 35, -39, 439, 759, keep=(0, 1)),
        branch(s, 424, -78, 969, 832),
    )


def frame(s):
    p = s.glyph("𦥑", 60853)[0]
    return [
        fit([p[:6] + [line(183, 198)] + p[18:]], 107, 113, 333, 823),
        s.cross(146, 307, 338, 0.41),
        s.cross(148, 304, 535, 0.39),
        s.bend(730, 820, 129, 762),
        solid(735, 339, 838, 367),
        solid(735, 535, 840, 562),
    ]


def gifts(s):
    yield s.finish(
        "𮍧",
        "𦥑の中央の縦から左右に払う",
        s.part("𦥑", 60853, 114, 280, 859, 830),
        s.cross(37, 958, 326, 0.62),
        s.upright(459, 330, 478),
        ink(s.stroke("㇒", 56, -78, 776, 346), 6, 3),
        ink(s.stroke("㇏", 234, -78, 947, 346), 4, 3),
    )
    yield s.finish(
        "𮍨",
        "巻の上と臼",
        *dyad(s, 193, 676, 826, 837),
        s.cross(159, 834, 651, 0.57),
        s.cross(71, 954, 493, 0.56),
        ink(s.stroke("㇒", 44, 235, 574, 834), 12, 4),
        ink(s.stroke("㇏", 561, 268, 955, 665), 8, 4),
        s.part("臼", 33186, 274, -75, 754, 442),
    )
    for ch in "𮍬𮍭":
        inside = (
            [
                s.upright(374, 210, 699),
                s.bend(400, 593, 212, 654),
                fit([flick(s, 426, 684)], 448, 632, 577, 840),
            ]
            if ch == "𮍬"
            else [s.part("歹", 22610, 335, 183, 704, 804)]
        )
        yield s.finish(
            ch,
            "左右の臼の間に丿と冂または歹、下に八",
            *frame(s),
            *inside,
            *tail(s, 118),
        )


def draw(original):
    s = Drawing(original)
    yield from silk_side(s)
    yield from baskets(s)
    yield from feathers(s)
    yield from writing(s)
    yield from sides(s)
    yield from gifts(s)
