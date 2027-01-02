"""Stroke changes for MJ variants of Japanese Noto Serif CJK characters.

The donor is a specific CFF glyph of the pinned Regular release. Paths and
indices below are in that font's unscaled coordinate space. Keep destinations
as IVSes, independent of the output font's glyph order.
"""

from noto_parts import check, rings, unicode_map

from ..static import assembled
from .details import start
from .names import curve, line
from .variants import remap

END = ("closePath", ())


def window(left, bottom, right, top):
    """Clockwise counter in an otherwise solid stroke group."""
    return [
        start(left, bottom),
        line(left, top),
        line(right, top),
        line(right, bottom),
        END,
    ]


def shift(path, x, y):
    return remap(path, lambda a, b: (a + x, b + y))


def form(ch, variant, cid, caption, paths):
    return (ord(ch), 0xE0100 + variant), f"cid{cid:05} / {caption}", assembled(paths)


def donor(noto):
    cmap, uvs, glyphs = noto.getBestCmap(), unicode_map(noto), noto.getGlyphSet()

    def original(ch, cid, variant=None):
        name = cmap[ord(ch)] if variant is None else uvs[ord(ch), 0xE0100 + variant]
        check(name == f"cid{cid:05}", f"Unexpected donor for {ch}")
        return rings(glyphs[name])

    return original


def draw(original):
    yield from horizontals(original)
    yield from diagonals(original)
    yield from roofs(original)
    yield from people(original)
    yield from enclosed(original)
    yield from ice(original)


def horizontals(original):
    (p,) = original("万", 9520)
    # Continue the second horizontal on both sides of the sweep.
    bar = [
        curve((362, 624), (359, 551), (351, 476)),
        line(78, 476),
        line(87, 447),
        line(348, 447),
        curve((331, 270), (277, 90), (48, -64)),
    ]
    yield form("万", 2, 9520, "横画延長", [p[:3] + bar + p[4:]])

    low, p = original("与", 61988, 1)
    yield form(
        "与",
        4,
        61988,
        "横画延長",
        [
            low,
            p[:1]
            + [curve((268, 750), (229, 567), (205, 460)), line(91, 460), line(100, 431)]
            + p[4:],
        ],
    )

    # 丑. Keep the two uprights slightly oblique in MJ006318.
    # MJ006320 has a straight right stem.
    _, p, _ = original("丑", 9536)
    left = [
        curve((351, 654), (344, 576), (335, 484)),
        curve((290, 511), (233, 539), (164, 564)),
        line(153, 550),
        curve((208, 517), (275, 474), (330, 432)),
        curve((311, 268), (290, 103), (276, 4)),
    ]
    inner = [
        start(649, 4),
        line(341, 4),
        curve((357, 108), (375, 253), (389, 383)),
        curve((436, 344), (476, 301), (500, 261)),
        curve((570, 227), (589, 326), (397, 446)),
        curve((407, 550), (417, 643), (423, 725)),
        line(692, 725),
        END,
    ]
    outer = p[:3] + left + p[8:15] + p[21:]
    yield form("丑", 2, 9536, "斜めの右縦画", [outer, inner])
    outer = (
        p[:3]
        + left
        + p[8:14]
        + [line(763, 4), line(763, 718)]
        + shift(p[22:25], 4, 0)
        + [END]
    )
    yield form(
        "丑",
        4,
        9536,
        "垂直の右縦画",
        [outer, [start(696, 4)] + inner[1:-2] + [line(696, 725), END]],
    )

    low, slash, p = original("丒", 9538)
    fixed = (
        p[:2]
        + [line(478, 707), curve((469, 629), (455, 547), (421, 476))]
        + slash[2:10]
        + [
            curve((519, 533), (544, 626), (555, 707)),
            line(811, 707),
            curve((797, 385), (763, 132), (670, -12)),
            line(49, -12),
        ]
        + low[1:6]
        + [line(731, -12), curve((829, 103), (866, 386), (878, 698))]
        + p[11:]
    )
    yield form("丒", 3, 9538, "底辺に接続", [fixed])

    p, _, h1, h2 = original("且", 9541)
    outer = [
        p[0],
        line(255, 76),
        line(267, 76),
        curve((295, 76), (321, 91), (321, 100)),
        line(321, 229),
        line(683, 229),
        line(683, -7),
        line(537, -7),
        line(537, 137),
        curve((561, 141), (570, 150), (572, 164)),
        line(471, 174),
        line(471, -7),
    ] + p[2:]
    yield form("且", 2, 9541, "下部の縦画", [outer, h1, h2])

    (p,) = original("丙", 9549)
    legs = [
        curve((375, 199), (456, 282), (499, 406)),
        curve((522, 284), (594, 190), (716, 137)),
        curve((727, 167), (748, 187), (779, 195)),
        line(781, 206),
        curve((653, 245), (551, 329), (513, 455)),
        curve((518, 480), (521, 504), (522, 529)),
    ]
    yield form("丙", 4, 9549, "内側を払いに変更", [p[:14] + legs + p[18:]])

    _, hole, p = original("丹", 9590)
    upright = [
        line(481, 351),
        line(481, 115),
        line(493, 115),
        curve((518, 115), (547, 127), (547, 135)),
        line(547, 351),
    ]
    top = [
        line(547, 380),
        line(547, 581),
        curve((571, 586), (581, 595), (583, 608)),
        line(481, 619),
        line(481, 380),
    ]
    yield form(
        "丹", 3, 9590, "中央縦画", [p[:6] + upright + p[6:], hole[:3] + top + hole[3:]]
    )


def diagonals(original):
    (p,) = original("乁", 9599)
    # The kick of the final stroke is shorter and much steeper.
    bend = [
        curve((594, 393), (641, 136), (785, -38)),
        curve((799, -12), (831, 9), (858, 18)),
        line(861, 29),
        curve((691, 177), (627, 418), (620, 706)),
    ]
    yield form("乁", 2, 9599, "右払い", [shift(p[:3] + bend + p[7:], -66, 0)])

    (p,) = original("乂", 9600)
    # Shorter entry than the Japanese default, still crossing the left arm.
    head = [
        start(297, 725),
        line(332, 770),
        line(297, 782),
        line(276, 733),
        curve((253, 709), (211, 676), (182, 658)),
        line(228, 607),
        curve((236, 612), (239, 622), (234, 631)),
        curve((249, 648), (264, 672), (280, 698)),
    ]
    yield form("乂", 3, 9600, "短い起筆", [head + p[8:]])

    (p,) = original("久", 9605)
    junction = (
        [
            curve((365, 21), (553, 233), (613, 573)),
            curve((635, 310), (699, 81), (901, -78)),
        ]
        + p[10:12]
        + [curve((724, 135), (656, 375), (633, 630)), line(660, 627)]
    )
    yield form("久", 2, 9605, "上端から右払い", [p[:8] + junction + p[14:]])

    _, p, _ = original("乕", 9625)
    frame = (
        p[:23]
        + [line(596, 456)]
        + [
            line(858, 456),
            curve((853, 432), (842, 400), (832, 380)),
            line(845, 373),
            curve((875, 390), (914, 421), (935, 444)),
            curve((954, 445), (965, 448), (970, 455)),
            line(890, 531),
            line(849, 485),
        ]
        + [line(596, 485)]
        + p[29:35]
    )
    base = (
        p[36:44]
        + [curve((210, 66), (225, 270), (225, 456))]
        + [line(531, 456)]
        + p[46:]
    )
    lower = window(225, 485, 531, 581)
    for variant, desc, top in [
        (
            2,
            "上横画を貫く縦画",
            [
                line(596, 667),
                curve((618, 670), (626, 678), (628, 691)),
                line(531, 700),
                line(531, 610),
            ],
        ),
        (3, "上横画までの縦画", []),
    ]:
        tail = [
            line(225, 610),
            line(225, 704),
            curve((337, 708), (475, 720), (596, 738)),
        ]
        yield form("乕", variant, 9625, desc, [frame + top + tail + base, lower])

    p, hole = original("五", 9712)
    top = [
        line(490, 685),
        curve((511, 688), (526, 697), (533, 705)),
        line(457, 765),
        line(415, 723),
    ]
    yield form(
        "五",
        2,
        9712,
        "上横画を短縮",
        [p[:16] + [curve((457, 525), (475, 619), (490, 685))] + top[1:] + p[21:], hole],
    )


def roofs(original):
    h, p = original("亞", 9725)
    bridge = [
        line(638, 712),
        curve((657, 716), (673, 725), (680, 733)),
        line(600, 799),
        line(561, 759),
        line(433, 759),
        line(357, 791),
    ]
    yield form("亞", 2, 9725, "上部の左右を短縮", [h, p[:24] + bridge + p[32:]])

    (p,) = original("予", 9697)
    top = (
        [
            start(160, 755),
            line(169, 726),
            line(707, 726),
            line(707, 559),
            line(161, 559),
            line(170, 530),
            line(707, 530),
            line(707, 490),
            line(718, 490),
            curve((743, 490), (772, 503), (773, 513)),
            line(773, 712),
        ]
        + shift(p[21:24], -36, -9)
        + [END]
    )
    yield form("予", 2, 9697, "コ形の上部", [top, p[:18] + [END]])

    x, p, y = original("亥", 9740)
    (bar,) = original("一", 9511)
    cap = remap(
        bar, lambda x, y: (round((x - 500) * 0.7 + 500), round((y - 398) * 0.74 + 770))
    )
    yield form(
        "亥",
        2,
        9740,
        "上部の二横画",
        [
            x,
            [start(42, 651)]
            + remap(p[3:17], lambda x, y: (x, y - 27 if y >= 600 else y))
            + [END],
            y,
            cap,
        ],
    )

    # 交. Connect both upper strokes to the crossing pair below them.
    left, right, cap, x = original("交", 9738)
    body = (
        left[:3]
        + [
            curve((166, 361), (222, 398), (268, 434)),
            curve((320, 321), (390, 230), (461, 166)),
        ]
        + x[3:10]
        + [
            curve((633, 256), (693, 373), (736, 469)),
            curve((773, 435), (806, 401), (818, 373)),
        ]
        + right[3:4]
        + [
            line(602, 585),
            curve((628, 569), (656, 547), (682, 524)),
            curve((642, 401), (571, 288), (495, 200)),
            curve((414, 270), (341, 362), (287, 450)),
            curve((326, 484), (357, 516), (380, 547)),
        ]
        + left[4:]
    )
    yield form("交", 3, 9738, "上の二画を接続", [body, cap])

    # 亨 and 享. The two uprights span the distance between the two
    # surrounding horizontal strokes, enclosing three open counters.
    for ch, cid in (("亨", 9746), ("享", 9750)):
        cap, base, _, _ = original(ch, cid)
        top = 688 if ch == "亨" else 685
        bottom = 347 if ch == "亨" else 375
        left, right = 257, 742
        inside = left + 64, right - 64
        step = round((top - bottom - 56) / 3)
        holes = [
            window(
                inside[0],
                bottom + n * (step + 28),
                inside[1],
                bottom + n * (step + 28) + step,
            )
            for n in range(3)
        ]
        line_end = 13 if ch == "亨" else 24
        outer = (
            cap[:4]
            + [line(left, top), line(left, bottom)]
            + base[line_end:-1]
            + [line(*base[0][1][0])]
            + base[1:line_end]
            + [line(right, bottom), line(right, top)]
            + cap[4:]
        )
        yield form(ch, 2, cid, "中央の縦画を上下に接続", [outer, *holes])

    *bottom, cap, frame, _, _, _ = original("亶", 9772)
    counters = [
        window(243, 397, 365, 614),
        window(425, 397, 580, 452),
        window(425, 480, 580, 533),
        window(425, 561, 580, 614),
        window(640, 397, 752, 614),
    ]
    yield form("亶", 2, 9772, "囲みの中を目に変更", [*bottom, frame, cap, *counters])

    bar, r, body, hole, inside, _, center, *rest = original("亹", 9776)
    body = body[:22] + [line(348, 337)] + body[27:]
    stem = [
        start(152, 637),
        line(152, 384),
        line(163, 384),
        curve((185, 384), (208, 395), (208, 405)),
        line(208, 604),
        curve((222, 607), (230, 614), (232, 625)),
        END,
    ]
    yield form(
        "亹",
        3,
        9776,
        "左縦画",
        [body, stem, shift(stem, 100, 24), bar, r, hole, inside, center, *rest],
    )

    # 以. The upright in the left half is either vertical or slanted.
    _, p, q = original("以", 9836)
    for variant, stem in [
        (
            2,
            [
                line(244, 159),
                line(244, 751),
                curve((268, 755), (277, 765), (278, 779)),
                line(178, 788),
                line(178, 137),
            ],
        ),
        (
            3,
            [
                line(208, 144),
                line(316, 738),
                curve((344, 741), (352, 751), (355, 763)),
                line(255, 795),
                line(148, 125),
            ],
        ),
    ]:
        up = (
            p[:3]
            + [
                curve((232, 98), (371, 177), (461, 235)),
                curve((483, 207), (502, 174), (513, 145)),
                curve((573, 102), (616, 227), (376, 351)),
                line(365, 340),
                curve((394, 315), (422, 283), (446, 254)),
                curve((396, 228), (298, 185), *stem[0][1]),
            ]
            + stem[1:]
            + p[10:]
        )
        right = (
            [
                start(435, 744),
                line(444, 715),
                line(784, 715),
                curve((770, 364), (711, 127), (269, -58)),
            ]
            + q[2:6]
            + [
                curve((819, 352), (842, 526), (855, 701)),
                curve((877, 705), (891, 710), (899, 718)),
                line(821, 785),
                line(779, 744),
                END,
            ]
        )
        yield form("以", variant, 9836, "右上を折れに変更", [up, right])


def people(original):
    h, p, k, left = original("伊", 9890)
    yield form("伊", 2, 9890, "中の横画を短縮", [left, p[:19] + p[25:], h, k])

    left, _, p, h = original("佀", 9960)
    top = (
        [start(415, 653), line(415, -74)]
        + p[2:14]
        + [line(479, 463)]
        + p[15:23]
        + [
            line(381, 765),
            line(389, 737),
            line(802, 737),
            line(802, 493),
            line(479, 493),
            line(479, 613),
            curve((502, 617), (512, 628), (513, 641)),
            END,
        ]
    )
    yield form("佀", 2, 9960, "左上の開口", [left, top, h])

    left, p = original("体", 9986)
    cross = (
        p[:3]
        + [line(639, 325), curve((661, 330), (670, 338), (672, 350)), line(574, 362)]
        + p[24:]
    )
    upper = (
        [start(643, 601)]
        + p[5:13]
        + [
            line(587, 630),
            curve((602, 682), (618, 747), (627, 793)),
            curve((651, 797), (660, 806), (662, 819)),
            line(555, 839),
            curve((547, 761), (533, 694), (516, 630)),
        ]
        + p[18:20]
        + [
            line(509, 601),
            curve((455, 396), (370, 266), (233, 161)),
            line(246, 148),
            curve((424, 250), (522, 388), (580, 601)),
            END,
        ]
    )
    yield form("体", 2, 9986, "下部の十を分離", [left, upper, cross])

    r, l, stem, p, left = original("你", 10005)
    cover = (
        [
            start(380, 762),
            curve((380, 703), (354, 650), (323, 626)),
            curve((301, 611), (294, 590), (305, 571)),
            curve((318, 550), (346, 553), (364, 570)),
            curve((388, 593), (399, 633), (401, 690)),
            line(609, 690),
        ]
        + stem[1:8]
        + [line(674, 690), line(851, 690)]
        + shift(p[5:11], 0, 71)
        + [line(401, 718), line(398, 762), END]
    )
    yield form("你", 4, 10005, "小の縦画を冖に接続", [left, cover, r, l])

    bar, head, p, *holes = original("侖", 10086)
    body = (
        bar[:2]
        + [line(399, 504), line(349, 405)]
        + p[27:29]
        + [line(163, 405)]
        + p[1:27]
        + [line(378, 405), line(480, 504)]
        + bar[2:]
    )
    yield form("侖", 3, 10086, "横画からの左払い", [body, head, *holes])

    p, h, k, q, left = original("健", 10433)
    point = [
        line(742, 164),
        curve((780, 134), (831, 88), (855, 48)),
        curve((922, 20), (946, 119), (767, 164)),
    ]
    yield form("健", 3, 10433, "横画の下に点", [left, p[:7] + point + p[7:], h, k, q])

    r, bar, roof, tail, left, p = original("偷", 10462)
    top = (
        roof[:5]
        + [
            line(641, 798),
            line(566, 850),
            line(529, 817),
            line(358, 817),
            line(366, 788),
            line(525, 788),
            curve((475, 695), (359, 562), (221, 490)),
        ]
        + roof[8:]
    )
    body = p[:4] + [line(362, 158), line(503, 158)] + p[12:]
    yield form(
        "偷",
        1,
        10462,
        "上横画と月",
        [
            r,
            bar,
            top,
            tail,
            left,
            body,
            window(362, 188, 503, 288),
            window(362, 318, 503, 420),
        ],
    )

    left, p, h, lower = original("傍", 10497)
    upper = p[:20] + p[25:]
    cap = remap(
        original("一", 9511)[0],
        lambda x, y: (round((x - 500) * 0.59 + 654), round((y - 398) * 0.65 + 777)),
    )
    upper = remap(
        upper,
        lambda x, y: (x, y - round(max(0, y - 538) * 0.285) if y <= 698 else y - 46),
    )
    h = remap(
        h, lambda x, y: (x, y - round(max(0, y - 538) * 0.285) if y <= 698 else y - 46)
    )
    yield form("傍", 2, 10497, "上部の二横画", [left, upper, h, lower, cap])

    bar, head, box, r, q, l, a, b = original("僉", 10620)
    joined = (
        bar[:2]
        + [line(470, 531), line(470, 447)]
        + q[13:15]
        + [line(164, 447)]
        + q[1:5]
        + [line(772, 248)]
        + box[6:13]
        + [line(534, 447), line(534, 531)]
        + bar[2:]
    )
    yield form(
        "僉",
        2,
        10620,
        "二つの口を接続",
        [head, joined, window(226, 278, 470, 418), window(534, 278, 772, 418), a, b],
    )


def enclosed(original):
    yield from legs(original)
    yield from frames(original)
    # 僧. A short roof above 田, followed by the separate 曰.
    _, h, lower, k, _, p, _, _, _, left = original("僧", 10672)
    bottom = remap(p[4:12], lambda x, y: (x, round(336 + (y - 316) * 0.86)))
    top = (
        [
            start(918, 604),
            line(956, 589),
            curve((965, 612), (979, 626), (993, 629)),
            line(995, 642),
            curve((850, 683), (732, 752), (673, 793)),
            curve((680, 797), (686, 801), (690, 806)),
            line(621, 852),
            line(585, 816),
            line(455, 816),
            line(464, 788),
            line(649, 788),
            curve((689, 727), (743, 679), (806, 640)),
            line(432, 640),
            curve((468, 674), (489, 711), (502, 723)),
            curve((518, 727), (526, 736), (528, 745)),
            line(444, 769),
            curve((434, 723), (368, 637), (256, 551)),
            line(265, 538),
            line(339, 577),
        ]
        + bottom
        + [END]
    )
    yield form(
        "僧",
        3,
        10672,
        "田の上の屋根",
        [
            left,
            top,
            h,
            lower,
            k,
            window(404, 416, 593, 496),
            window(404, 525, 593, 610),
            window(657, 416, 853, 496),
            window(657, 525, 853, 610),
        ],
    )

    bar, _, _, a, b, _, _, roof, lower, left = original("儈", 10737)
    counters = [
        window(x, y, x + z, y + h)
        for x, z in [(413, 166), (636, 163)]
        for y, h in [(346, 62), (437, 62)]
    ]
    yield form(
        "儈", 2, 10737, "会の中を田に変更", [bar, a, b, roof, lower, left, *counters]
    )

    a, b, c, p, *rest = original("儐", 10751)
    dot = [
        curve((646, 437), (708, 473), (764, 502)),
        curve((810, 487), (858, 459), (885, 427)),
        curve((950, 401), (970, 490), (786, 514)),
        curve((818, 529), (844, 544), (852, 548)),
    ]
    yield form(
        "儐", 2, 10751, "右の点", [a, b, c, p[:18] + dot + p[19:21] + p[21:], *rest]
    )

    bar, dot, cap, middle, p, cover, left, h = original("儔", 10759)
    lower = (
        [start(277, 203), line(285, 174), line(770, 174)]
        + p[13:20]
        + [line(831, 174)]
        + shift(p[21:25], 0, 12)
        + [line(831, 203), line(831, 235)]
        + p[27:29]
        + [line(770, 203), END]
    )
    box = [
        start(292, 125),
        line(292, -72),
        line(303, -72),
        curve((330, -72), (351, -60), (351, -51)),
        line(351, -20),
        line(482, -20),
        line(482, -60),
        line(492, -60),
        curve((512, -60), (540, -47), (541, -42)),
        line(541, 94),
        curve((557, 97), (568, 104), (573, 111)),
        line(511, 160),
        line(475, 125),
        line(356, 125),
        line(292, 153),
        END,
    ]
    yield form(
        "儔",
        2,
        10759,
        "下の口と横画を分離",
        [bar, dot, cap, middle, lower, box, cover, left, window(351, 10, 482, 96)],
    )

    p, box, h, a, b, c, right, k, left, _ = original("儼", 10835)
    body = (
        p[:8]
        + [
            curve((948, 545), (957, 550), (958, 560)),
            curve((933, 584), (904, 604), (876, 619)),
            line(835, 573),
        ]
        + p[26:]
    )
    bridge = (
        [
            start(344, 816),
            line(344, 607),
            line(354, 607),
            curve((383, 607), (403, 616), (403, 627)),
            line(403, 643),
            line(832, 643),
            line(832, 608),
            line(843, 608),
            curve((860, 608), (892, 619), (893, 625)),
        ]
        + p[11:15]
        + [line(411, 798), line(344, 829), END]
    )
    bridge = shift(bridge, 0, 18)
    yield form(
        "儼",
        2,
        10835,
        "上部を日形に接続",
        [
            left,
            body,
            a,
            b,
            c,
            right,
            k,
            bridge,
            window(403, 691, 586, 787),
            window(648, 691, 832, 787),
        ],
    )
    p1 = remap(
        body, lambda x, y: (x, round(390 + (y - 390) * 0.985) if y >= 390 else y)
    )
    tall = [
        start(637, 550),
        line(637, 796),
        curve((656, 800), (667, 807), (669, 818)),
        line(579, 828),
        line(579, 570),
    ]
    p1 = p1[:11] + [line(637, 570)] + tall[1:] + [line(357, 570)] + p1[12:]
    bend = [
        start(810, 817),
        curve((778, 729), (737, 653), (675, 590)),
        line(685, 579),
        curve((744, 614), (785, 655), (818, 699)),
        curve((855, 674), (894, 641), (909, 596)),
        curve((971, 564), (1003, 671), (833, 717)),
        line(862, 771),
        curve((881, 770), (892, 777), (896, 786)),
        END,
    ]
    yield form(
        "儼",
        4,
        10835,
        "口と人",
        [
            left,
            p1,
            a,
            b,
            c,
            right,
            k,
            shift(box, -42, 0),
            shift(h, -42, 0),
            shift(bend, 0, 18),
        ],
    )


def legs(original):
    (p,) = original("兀", 10840)

    # Widen the detached pair. Keep the proportions of the original
    # mostly unchanged in the variant with a second horizontal.
    def right_leg(offset):
        return shift(p[9:11], offset, 0) + p[11:19] + shift(p[19:21], offset, 0)

    bar = p[:4] + p[22:]
    left = [
        start(249, 609),
        line(249, 533),
        curve((249, 293), (204, 104), (36, -67)),
        line(46, -79),
        curve((267, 62), (316, 285), (316, 533)),
        line(316, 609),
        END,
    ]
    right = [start(659, 609)] + right_leg(69) + [line(724, 609), END]
    yield form("兀", 2, 10840, "上横画と左右を分離", [shift(bar, 0, 10), left, right])
    leg = (
        [
            start(322, 608),
            curve((322, 316), (284, 102), (36, -67)),
            line(46, -79),
            curve((348, 61), (389, 285), (389, 545)),
            line(586, 545),
        ]
        + right_leg(-4)
        + [
            line(651, 531),
            curve((670, 534), (686, 543), (692, 552)),
            line(614, 614),
            line(573, 575),
            line(388, 575),
            END,
        ]
    )
    yield form("兀", 3, 10840, "中横画を追加", [shift(bar, 0, 24), leg])

    p, _ = original("兂", 10843)
    hook = [curve((337, 79), (490, 243), (519, 376))]
    body = [start(47, 405), line(56, 376), line(447, 376)] + p[3:5] + hook + p[22:37]
    right = (
        [start(564, 300)]
        + shift(p[6:18], 74, 0)
        + [line(629, 266), curve((648, 270), (658, 278), (659, 289)), END]
    )
    right = remap(
        right, lambda x, y: (round(564 + (x - 564) * 0.86) if x >= 650 else x, y)
    )
    left = (
        p[3:5]
        + hook
        + p[22:37]
        + [
            line(270, 683),
            line(196, 715),
            line(141, 239),
            curve((163, 232), (188, 231), (204, 236)),
            line(219, 376),
            line(447, 376),
        ]
    )
    yield form(
        "兂",
        3,
        10843,
        "左上を閉じる",
        [
            [start(447, 376)] + left[:-1] + [END],
            [
                start(221, 405),
                line(249, 654),
                line(485, 654),
                curve((483, 560), (471, 477), (458, 405)),
                END,
            ],
            right,
        ],
    )
    top = body + [
        line(84, 683),
        line(92, 654),
        line(485, 654),
        curve((484, 560), (473, 479), (458, 405)),
        line(251, 405),
        line(251, 542),
        curve((274, 545), (284, 553), (286, 568)),
        line(187, 578),
        line(187, 405),
        END,
    ]
    yield form("兂", 4, 10843, "横画の上に独立した縦画", [top, right])

    (p,) = original("兒", 10867)
    left = (
        [start(227, 357)]
        + p[5:22]
        + [
            curve((333, 124), (237, 23), (42, -63)),
            line(49, -79),
            curve((295, -5), (394, 99), (425, 324)),
            curve((438, 327), (452, 333), (456, 340)),
            line(388, 393),
            line(355, 357),
            END,
        ]
    )
    right = p[:4] + [line(528, 357), line(537, 328)] + p[25:]
    yield form("兒", 2, 10867, "臼の下を分離", [left, right])

    # 兓. Two separate left strokes project below the middle horizontal.
    p, _, inner, _ = original("兓", 10868)
    left = p[:2] + [
        line(40, 686),
        line(48, 657),
        line(310, 657),
        curve((309, 562), (302, 477), (291, 398)),
        line(163, 398),
        line(197, 568),
        curve((219, 570), (229, 581), (230, 595)),
        line(140, 619),
        line(73, 289),
        curve((91, 281), (113, 279), (133, 286)),
        line(156, 369),
    ]
    right = p[7:49] + [
        line(540, 686),
        line(549, 657),
        line(739, 657),
        curve((737, 561), (731, 475), (714, 398)),
        line(595, 398),
        line(628, 569),
        curve((646, 571), (658, 578), (660, 590)),
        line(571, 612),
        line(505, 285),
        curve((525, 276), (548, 277), (564, 284)),
        line(582, 369),
    ]
    end = [line(464, 369), curve((477, 369), (485, 374), (489, 388))] + p[53:]
    main = left + right + [line(708, 369)] + inner[1:-1] + end
    yield form("兓", 2, 10868, "左右の短い斜画", [main])
    dot, p, h, _, _ = original("兔", 10870)
    p = (
        p[:9]
        + [
            line(377, 312),
            curve((363, 135), (235, 15), (38, -60)),
            line(48, -77),
            curve(
                (288, -12),
                (427, 112),
                (447, 312),
            ),
        ]
        + p[13:]
    )
    yield form(
        "兔",
        4,
        10870,
        "中の縦画と払いを分離",
        [dot, p, h, window(235, 341, 466, 546), window(530, 341, 777, 546)],
    )

    _, _, h, k, inside, r, l = original("兜", 10882)
    a = original("兀", 10840)[0]
    lower = (
        [
            start(298, 286),
            line(298, 205),
            curve((298, 88), (204, 11), (35, -63)),
            line(44, -78),
            curve((249, -23), (365, 48), (365, 203)),
            line(365, 228),
            line(602, 228),
        ]
        + a[9:14]
        + [line(929, 130), line(915, 130), curve((902, 83), (888, 50), (880, 39))]
        + a[17:21]
        + [
            line(655, 213),
            curve((673, 215), (690, 223), (696, 231)),
            line(621, 294),
            line(581, 257),
            line(365, 257),
            END,
        ]
    )
    l = (
        l[:12]
        + [
            line(173, 503),
            line(279, 503),
            curve((292, 503), (303, 508), (306, 517)),
            line(247, 573),
            line(213, 532),
            line(173, 532),
        ]
        + l[12:]
    )
    r = (
        r[:13]
        + [line(825, 558), line(698, 558), line(707, 529), line(825, 529)]
        + r[13:]
    )
    lower = remap(lower, lambda x, y: (x + 8 if 580 <= x <= 603 else x, y))
    yield form(
        "兜", 2, 10882, "上部に横画、下部を几に変更", [lower, h, k, inside, r, l]
    )

    a, b, d, p, cap, *h = original("兤", 10896)
    foot = [
        line(247, 165),
        curve((247, 98), (267, 79), (315, 79)),
        line(326, 79),
        curve((349, 79), (359, 92), (359, 110)),
        line(349, 125),
        line(346, 223),
        line(333, 223),
        curve((327, 151), (324, 137), (318, 137)),
        curve((308, 137), (305, 140), (305, 164)),
    ]
    base = (
        p[:21]
        + foot
        + p[33:36]
        + [
            curve((405, 202), (398, 99), (308, -54)),
            line(320, -68),
            curve((462, 55), (469, 242), (469, 458)),
        ]
        + p[39:61]
        + [line(806, 488)]
        + p[73:88]
        + [line(469, 641)]
        + p[89:]
    )
    cap = window(627, 488, 749, 613)
    side = window(469, 488, 570, 613)
    yield form("兤", 3, 10896, "光の右下を短縮", [a, b, d, base, side, cap, *h])

    (p,) = original("养", 10935)
    left = [line(323, -79), line(333, -79), curve((355, -79), (388, -65), (388, -55))]
    yield form("养", 2, 10935, "左下を縦画に変更", [p[:49] + left + p[53:]])


def frames(original):
    dot, h, p, a, b, _, c = original("兼", 10937)
    # Both stems stop at the second bar on MJ007298.
    top = p[:4] + p[49:]
    bottom = [start(134, 541)] + p[7:48] + [END]
    yield form("兼", 3, 10937, "縦画の上を離す", [dot, top, bottom, h, a, b, c])
    # MJ056985 has two short obliques in place of the dots.
    first = [
        line(422, 763),
        line(485, 780),
        curve((504, 774), (515, 774), (526, 781)),
        line(453, 839),
        curve((378, 794), (229, 759), (101, 738)),
        line(107, 722),
        curve((183, 727), (302, 739), (358, 749)),
        line(358, 671),
    ]
    second = [
        line(621, 744),
        curve((720, 759), (832, 779), (907, 791)),
        curve((933, 785), (946, 788), (954, 797)),
        line(886, 850),
        curve((803, 817), (640, 773), (495, 753)),
        line(502, 737),
        line(556, 740),
        line(556, 671),
    ]
    main = (
        [start(66, 671)]
        + p[3:53]
        + [line(621, 671)]
        + second
        + [line(422, 671)]
        + first
        + [END]
    )
    yield form(
        "兼", 5, 10937, "二つの短い払い", [main, h, a, b, window(422, 541, 556, 641), c]
    )

    left, h, p, a, b, _, right, c = original("兼", 62023, 1)
    low = p[:7] + [line(361, 234)] + p[10:18] + [line(627, 234)] + p[23:38] + p[47:]
    middle = [start(245, 647)] + p[44:45] + p[39:43] + [END]
    dots = [
        [
            start(270, 203),
            curve((225, 127), (138, 30), (36, -33)),
            line(46, -48),
            curve((164, -1), (272, 87), (324, 147)),
            curve((341, 146), (353, 151), (358, 162)),
            END,
        ],
        [
            start(700, 205),
            line(690, 191),
            curve((767, 137), (855, 40), (881, -26)),
            curve((947, -77), (994, 65), (700, 205)),
            END,
        ],
    ]
    yield form(
        "兼", 6, 62023, "左右を分離", [left, middle, h, low, a, b, right, c, *dots]
    )

    (p,) = original("内", 10949)
    # The two sweeps pass through the surrounding box.
    shell = (
        p[:4]
        + [
            line(113, 186),
            curve((88, 172), (62, 160), (32, 148)),
            line(42, 131),
            line(113, 158),
        ]
        + p[4:7]
        + [
            line(179, 189),
            curve((347, 273), (443, 387), (488, 532)),
            curve((529, 382), (653, 257), (830, 167)),
        ]
        + p[16:23]
        + [
            line(896, 137),
            line(956, 111),
            curve((961, 143), (973, 163), (994, 173)),
            line(994, 184),
            line(896, 218),
        ]
        + p[23:]
    )
    first = [
        start(179, 628),
        line(461, 628),
        curve((434, 465), (356, 332), (179, 223)),
        END,
    ]
    second = [
        start(830, 628),
        line(830, 250),
        curve((659, 327), (553, 436), (517, 581)),
        line(527, 628),
        END,
    ]
    yield form("内", 2, 10949, "左右の払いを枠外に延長", [shell, first, second])

    p, a, b, c, d = original("再", 10958)
    # Middle horizontal projecting from both sides, and a longer centre.
    body = (
        p[:6]
        + [line(178, 414), line(51, 414), line(59, 385), line(178, 385)]
        + p[6:14]
        + [
            line(462, 198),
            line(462, -26),
            line(474, -26),
            curve((502, -26), (527, -12), (527, -6)),
            line(527, 198),
        ]
        + p[14:28]
        + [line(822, 385)]
        + shift(p[23:28], 0, 187)
        + p[28:]
    )
    yield form("再", 4, 10958, "中横画を延長", [body, a, b, c, d])
    tilted = (
        body[:3]
        + [line(434, 596)]
        + body[4:-6]
        + [line(472, 596), line(541, 726)]
        + body[-5:]
    )
    yield form("再", 5, 10958, "上を斜めに接続", [tilted, a, b, c, d])

    p, _, _ = original("冎", 10959)
    sweep = [
        start(493, 714),
        curve((476, 616), (422, 513), (340, 455)),
        line(351, 442),
        curve((432, 468), (500, 547), (525, 599)),
        curve((567, 564), (611, 504), (622, 461)),
        curve((681, 426), (724, 534), (536, 616)),
        line(557, 665),
        curve((576, 665), (587, 671), (591, 682)),
        END,
    ]
    yield form("冎", 2, 10959, "上部に人", [p, window(307, 391, 692, 749), sweep])
    shell = (
        p[:25]
        + [
            line(558, 777),
            line(560, 814),
            curve((577, 817), (589, 826), (592, 838)),
            line(495, 852),
            line(493, 777),
        ]
        + p[25:]
    )
    hole = [
        start(307, 391),
        line(307, 749),
        line(491, 749),
        curve((484, 635), (439, 536), (338, 434)),
        line(349, 421),
        curve((445, 483), (499, 558), (525, 633)),
        curve((572, 587), (617, 520), (628, 465)),
        curve((686, 429), (720, 558), (534, 654)),
        line(554, 749),
        line(692, 749),
        line(692, 391),
        END,
    ]
    yield form("冎", 3, 10959, "上部に大", [shell, hole])

    p, *h = original("冓", 10969)

    # A second cross stroke below the three upper strokes.
    def lower(p, bar):
        return (
            p[:1]
            + [line(205, 284), line(51, 284), line(59, 255), line(205, 255)]
            + p[1:23]
            + [line(797, 255)]
            + shift(p[18:23], 0, 126)
            + p[23:27]
            + bar
        )

    yield form("冓", 3, 10969, "下の中横画を延長", [lower(p, p[27:]), *h])
    outer = [start(68, 478)] + p[29:64] + [END]
    lower_part = lower(p, [line(276, 409), line(205, 441), END])
    lower_part = (
        lower_part[:13]
        + [
            line(463, 129),
            line(463, -38),
            line(477, -38),
            curve((502, -38), (528, -26), (528, -15)),
            line(528, 129),
        ]
        + lower_part[13:]
    )
    yield form("冓", 5, 10969, "下の中央縦画を延長", [outer, lower_part, *h])

    a, h, _, p, cap = original("冝", 10982)
    body = (
        p[:1]
        + [
            line(260, 132),
            line(272, 132),
            curve((301, 132), (324, 146), (324, 154)),
            line(324, 169),
            line(471, 169),
            line(471, -15),
        ]
        + p[2:]
    )
    yield form(
        "冝", 3, 10982, "下に二つの縦画", [a, h, body, cap, window(536, -15, 671, 169)]
    )

    a, b, p, h, k, bar, cap = original("冥", 10995)
    body = (
        p[:5]
        + [line(464, 333), line(464, 199)]
        + bar[2:8]
        + [line(756, 199), line(756, 606)]
        + p[10:]
    )
    yield form(
        "冥",
        2,
        10995,
        "日から二つの縦画",
        [a, b, body, h, k, window(529, 199, 690, 333), cap],
    )


def ice(original):
    # 凞 MJ059370 has the top left of the last component open.
    p = original("凞", 62034, 4)
    right = (
        [
            start(659, 775),
            line(668, 746),
            line(843, 746),
            line(843, 543),
            line(692, 543),
            line(692, 607),
            curve((709, 610), (719, 617), (721, 628)),
            line(632, 641),
        ]
        + p[10][1:22]
        + [END]
    )
    yield form("凞", 11, 62034, "右上を開く", p[:9] + [right] + p[11:])
