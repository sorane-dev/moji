"""Stroke variants of 氵 and 羽 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from waters(original)
    yield from fullness(original)
    yield from wings(original)
    yield from dragons(original)
    yield from hearth(original)


def waters(original):
    a, b, c, d, p = original("泻", 23218)
    q = (
        p[:1]
        + [
            curve((469, 654), (461, 606), (449, 558)),
            line(327, 558),
            line(335, 528),
            line(442, 528),
            curve((421, 440), (397, 361), (379, 313)),
        ]
        + p[2:]
    )
    yield form("泻", 2, 23218, "与の上の横画を左へ延ばす", [a, b, c, d, q])

    a, b, c, d, p, h = original("津", 23270)
    dot = remap(
        a, lambda x, y: (833 + round((x - 110) * 0.84), 845 + round((y - 828) * 0.92))
    )
    yield form("津", 2, 23270, "右上に点を添える", [a, b, c, d, p, h, dot])

    a, b, c, *_ = original("淃", 23498)
    d, e, _, p, h = original("捲", 61854, 0)
    # Use the upper part with its flared left and right strokes joined to the box.
    body = p[:53] + [curve((349, 232), (393, 265), (431, 302)), END]
    yield form(
        "淃",
        1,
        23498,
        "巻の下を巳に、捲 cid61854",
        [a, b, c, d, e, body, window(493, 185, 713, 301), h],
    )

    a, b, c, p = original("淵", 23595)
    q = p[:15] + p[42:]
    right = [start(851, 280)] + p[17:40] + [END]
    yield form(
        "淵",
        3,
        23595,
        "中の横画を除き左を垂直に",
        [
            a,
            b,
            c,
            right,
            q[:1]
            + [
                line(333, -63),
                line(346, -63),
                curve((366, -63), (394, -49), (394, -41)),
                line(394, 251),
            ]
            + q[5:13]
            + [line(394, 280)]
            + q[15:],
        ],
    )
    yield form("淵", 4, 23595, "中の横画を除き左を払いに", [a, b, c, right, q])

    a, b, p, h, k = original("港", 23685)
    q = (
        p[:22]
        + [curve((286, 224), (339, 262), (386, 306))]
        + p[27:39]
        + [
            line(449, 339),
            line(687, 339),
            line(687, 169),
            curve((687, 156), (682, 151), (666, 151)),
            curve((646, 151), (550, 158), (550, 158)),
            line(550, 141),
            curve((595, 135), (620, 128), (634, 120)),
            curve((646, 112), (649, 96), (652, 80)),
            curve((740, 88), (750, 115), (750, 164)),
        ]
        + p[44:]
    )
    yield form(
        "港",
        4,
        23685,
        "巳の中の横画は入れず、右下は左へはねる",
        [a, b, q, h, k],
    )

    a, b, c, h, k, l, p = original("湛", 23764)
    cross = remap(
        original("㚃", 3134)[2],
        lambda x, y: (441 + round((x - 274) * 0.995), 66 + round((y - 195) * 0.813)),
    )
    q = (
        p[:14]
        + [
            line(339, 48),
            curve((339, -5), (362, -23), (450, -23)),
            line(665, -23),
            curve((906, -23), (931, -18), (931, 10)),
            curve((931, 26), (920, 32), (879, 50)),
            line(833, 13),
            line(456, 13),
            curve((411, 13), (401, 21), (401, 44)),
        ]
        + p[23:24]
        + p[42:]
    )
    yield form(
        "湛",
        4,
        23764,
        "下を交差させて底を曲げる、㚃 cid03134",
        [a, b, c, h, k, l, q, cross],
    )


def fullness(original):
    a, b, c, p, h = original("満", 23819)
    q = (
        p[:39]
        + [
            line(688, 506),
            line(688, 457),
            line(700, 457),
            curve((721, 457), (752, 470), (752, 477)),
            line(752, 506),
        ]
        + p[43:63]
        + [
            line(463, 506),
            line(463, 452),
            line(473, 452),
            curve((498, 452), (526, 465), (526, 475)),
            line(526, 506),
        ]
        + p[65:]
    )
    yield form(
        "満",
        2,
        23819,
        "上部の縦二本を下へ出し、二本目の横画は両端の縦画の内側で止める",
        [a, b, c, q, h],
    )

    a, b, c, p, _, h = original("滿", 24047)
    lower = p[:6] + p[21:24] + [line(638, 457), line(850, 457)] + p[28:41]
    upper = p[45:63] + [
        line(442, 633),
        line(453, 633),
        curve((474, 633), (504, 644), (504, 654)),
        line(504, 711),
        line(711, 711),
        line(711, 636),
        line(723, 636),
        curve((745, 636), (773, 647), (773, 657)),
        line(773, 711),
    ]
    cap = [start(773, 711)] + upper[1:-1] + [END]
    q = (
        lower
        + [
            line(930, 587),
            curve((944, 587), (955, 592), (958, 603)),
            curve((928, 632), (877, 672), (877, 672)),
            line(832, 617),
            line(314, 617),
            line(322, 587),
        ]
        + p[67:]
    )
    enter = [
        start(443, 338),
        line(443, 312),
        curve((435, 232), (416, 177), (375, 114)),
        line(386, 103),
        curve((426, 136), (456, 184), (469, 238)),
        curve((480, 178), (498, 135), (534, 103)),
        curve((538, 121), (550, 130), (566, 134)),
        line(566, 145),
        curve((518, 184), (490, 237), (482, 317)),
        line(482, 332),
        curve((499, 334), (508, 341), (513, 349)),
        line(465, 393),
        line(441, 367),
        line(386, 367),
        line(393, 338),
        END,
    ]
    yield form(
        "滿",
        3,
        24047,
        "草冠と横画を離す",
        [a, b, c, q, cap, enter, shift(enter, 272, 0)],
    )
    closed = lower + p[41:42] + p[45:63] + [line(442, 587)] + p[67:]
    cross = [
        start(484, 405),
        curve((481, 360), (475, 309), (466, 275)),
        curve((443, 298), (416, 317), (389, 331)),
        line(379, 319),
        curve((409, 292), (435, 258), (453, 232)),
        curve((436, 178), (411, 133), (378, 96)),
        line(389, 85),
        curve((432, 119), (460, 158), (483, 195)),
        curve((504, 161), (515, 136), (523, 113)),
        curve((565, 84), (599, 142), (505, 239)),
        curve((521, 284), (531, 328), (540, 366)),
        curve((554, 368), (562, 376), (565, 385)),
        END,
    ]
    single = [
        start(449, 402),
        curve((441, 299), (419, 175), (376, 91)),
        line(388, 82),
        curve((431, 126), (467, 206), (481, 253)),
        curve((502, 219), (515, 169), (518, 135)),
        curve((557, 94), (603, 168), (487, 276)),
        line(505, 364),
        curve((524, 366), (533, 375), (536, 385)),
        END,
    ]
    for var, motif, hint in (
        (2, cross, "内を二つの交差に"),
        (4, single, "内を二つの人に"),
    ):
        yield form(
            "滿", var, 24047, hint, [a, b, c, closed, h, motif, shift(motif, 272, 0)]
        )


def wings(original):
    a, b, c, h, k, p, q, _ = original("漑", 24079)
    left = [
        start(298, 369),
        line(306, 369),
        curve((327, 369), (359, 381), (359, 390)),
    ] + p[16:]
    side = (
        [
            start(298, 342),
            line(298, 81),
            curve((298, 38), (311, 20), (385, 20)),
            line(431, 20),
            curve((488, 20), (528, 24), (528, 51)),
            curve((528, 65), (514, 71), (501, 84)),
            curve((491, 79), (471, 78), (423, 78)),
            line(394, 78),
            curve((364, 78), (359, 82), (359, 95)),
            line(359, 188),
        ]
        + shift(p[11:16], 0, -72)
        + [line(359, 308), curve((379, 310), (390, 321), (394, 332)), END]
    )
    right = (
        q[:29]
        + [
            curve((829, 491), (835, 530), (838, 576)),
            curve((856, 578), (866, 586), (868, 596)),
            line(822, 603),
            curve((860, 635), (897, 685), (912, 709)),
            curve((934, 714), (945, 717), (952, 727)),
            line(876, 790),
            line(837, 753),
        ]
        + q[34:]
    )
    inner = [
        start(754, 432),
        line(685, 432),
        line(685, 724),
        line(843, 724),
        curve((834, 689), (816, 641), (800, 608)),
        line(778, 611),
        curve((774, 547), (767, 489), (754, 432)),
        END,
    ]
    yield form(
        "漑",
        8,
        24079,
        "白の下を離し、右上に折れ",
        [a, b, c, h, k, left, side, right, inner],
    )

    a, b, c, d, e, f, p, q = original("漻", 24154)
    tip = [
        line(510, 531),
        curve((510, 519), (506, 515), (492, 515)),
        curve((476, 515), (438, 518), (411, 520)),
        line(411, 503),
        curve((447, 496), (459, 493), (469, 486)),
        curve((481, 477), (486, 464), (486, 451)),
    ]
    left = (
        shift(p[:4], -25, 0)
        + p[4:5]
        + tip
        + [
            curve((505, 454), (519, 458), (534, 466)),
            curve((459, 372), (356, 298), (245, 241)),
        ]
        + p[9:]
    )
    right = (
        q[:5]
        + shift(tip, 339, -18)
        + [curve((899, 445), (910, 462), (910, 517))]
        + q[9:]
    )
    yield form("漻", 2, 24154, "羽の両方をはねる", [a, b, c, d, e, f, left, right])
    bars = [
        line(510, 762),
        line(510, 657),
        line(317, 657),
        line(325, 628),
        line(510, 628),
        line(510, 520),
        line(298, 520),
        line(306, 491),
        line(510, 491),
    ]
    yield form(
        "漻",
        3,
        24154,
        "羽の両側に横画を二本ずつ",
        [
            a,
            b,
            c,
            d,
            e,
            f,
            [start(510, 491)] + p[5:23] + bars[:-1] + [END],
            [start(849, 491)]
            + q[5:14]
            + shift(bars[:-3], 339, 0)
            + [line(682, 520)]
            + [line(690, 491)]
            + [END],
        ],
    )

    a, b, c, h, k, d, p, q = original("潛", 24212)
    lower = remap(p[8:23], lambda x, y: (459 + round(0.555 * (x - 751)), y + 1))
    yield form(
        "潛",
        7,
        24212,
        "左も縦画の下を曲げる",
        [a, b, c, h, k, d, p, q[:8] + lower + q[18:]],
    )

    _, _, a, b, c, d, e, p = original("澀", 24272)
    # Follow the swept blade through the sloping dot on each side.
    dot = [
        curve((399, 721), (398, 679), (387, 642)),
        curve((352, 664), (311, 682), (279, 695)),
        line(272, 681),
        curve((309, 659), (351, 620), (376, 594)),
        curve((357, 524), (316, 457), (244, 394)),
        line(260, 378),
        curve((344, 433), (388, 501), (412, 554)),
        curve((427, 536), (437, 520), (447, 502)),
        curve((495, 477), (526, 545), (429, 615)),
        curve((446, 667), (454, 716), (460, 761)),
    ]
    q = (
        p[:7]
        + dot
        + p[10:22]
        + shift(dot[:4], 327, 0)
        + [curve((684, 524), (649, 460), (582, 398)), line(596, 382)]
        + shift(dot[6:9], 327, 0)
        + [curve((775, 665), (783, 713), (789, 761))]
        + p[25:]
    )
    yield form("澀", 2, 24272, "刃の点で左払いを横切る", [a, b, c, d, e, q])

    a, b, c, p, _, h, k, d, e = original("澤", 24332)
    q = (
        p[:2]
        + [
            line(452, 374),
            curve((467, 339), (476, 301), (478, 279)),
            curve((509, 248), (553, 279), (517, 374)),
            line(713, 374),
            curve((702, 334), (689, 300), (670, 272)),
            line(686, 263),
            curve((721, 290), (751, 332), (772, 374)),
        ]
        + p[31:35]
        + [
            line(789, 404),
            line(799, 424),
            curve((816, 423), (829, 431), (834, 440)),
            line(743, 472),
            line(723, 404),
        ]
        + p[35:-1]
        + [
            line(501, 404),
            curve((484, 422), (456, 443), (424, 460)),
            line(414, 451),
            line(438, 404),
            END,
        ]
    )
    bar = [start(293, 248)] + p[7:27] + [END]
    yield form("澤", 2, 24332, "丷を横画の上まで伸ばす", [a, b, c, q, bar, h, k, d, e])


def dragons(original):
    dot = original("捄", 18999)[0]
    a, b, c, d, e, f, p, *r = original("濱", 24473)
    side = remap(
        dot, lambda u, v: (804 + round(0.86 * (u - 743)), 567 + round(0.93 * (v - 807)))
    )
    top = (
        p[:18]
        + [
            curve((650, 448), (701, 477), (757, 508)),
            curve((777, 504), (790, 508), (797, 517)),
            line(737, 566),
            line(687, 526),
        ]
        + p[22:31]
    )
    mid = [
        line(621, 482),
        curve((593, 509), (560, 514), (524, 512)),
        line(517, 498),
        curve((554, 482), (582, 463), (592, 454)),
    ]
    for n, t, memo in [(2, top, "点"), (3, top[:-1] + mid, "二点")]:
        yield form(
            "濱",
            n,
            24473,
            "貝の上に" + memo + "、捄 cid18999",
            [a, b, c, d, e, f, t + p[31:], *r, side],
        )

    *x, _, h, _, p, k = original("濵", 24480)
    yield form(
        "濵", 2, 24480, "戸の中を開く", [*x, h, p, k, window(411, 503, 809, 595)]
    )

    a, b, _, c, p, q, *r = original("瀧", 62404, 1)
    yield form("瀧", 4, 62404, "右下に横画二本", [a, b, c, p, q, *r])
    top = remap(
        original("言", 37503)[0],
        lambda x, y: (296 + round((x - 205) * 0.5), 780 + round((y - 739) * 0.814)),
    )
    lower = p[:28] + [curve((855, -7), (842, -7), (823, -7)), line(823, 200)] + p[32:]
    yield form(
        "瀧",
        7,
        62404,
        "立の上を横画、右下を縦画、言 cid37503",
        [a, b, c, lower, q[:6] + [END], *r, top, window(693, -7, 766, 200)],
    )

    a, b, c, _, _, _, p, _, _, _, q, *_ = original("灄", 24636)
    # The counters of the three ears are open behind the horizontal strokes.
    upper = [
        start(747, 509),
        line(462, 497),
        line(462, 568),
        line(700, 568),
        curve((714, 568), (721, 574), (724, 583)),
        line(661, 633),
        line(627, 596),
        line(462, 596),
        line(462, 656),
        line(697, 656),
        curve((711, 656), (720, 661), (723, 671)),
        line(666, 722),
        line(629, 686),
        line(462, 686),
        line(462, 747),
        line(747, 747),
        END,
    ]
    down = [
        start(492, 81),
        line(360, 67),
        line(360, 150),
        line(447, 150),
        curve((460, 150), (467, 156), (470, 166)),
        line(420, 215),
        line(391, 179),
        line(360, 179),
        line(360, 250),
        line(447, 250),
        curve((460, 250), (467, 257), (470, 266)),
        line(419, 315),
        line(392, 280),
        line(360, 280),
        line(360, 352),
        line(492, 352),
        END,
    ]
    yield form(
        "灄",
        2,
        24636,
        "耳の内側の短い二横にうろこ",
        [
            a,
            b,
            c,
            p[:8] + p[11:],
            upper,
            q[:8] + q[11:],
            down,
            remap(down, lambda x, y: (836 if x == 492 else x + 340, y)),
        ],
    )

    *r, p = original("灇", 24642)
    side = (
        p[:3]
        + [
            line(638, 200),
            curve((623, 176), (604, 150), (579, 124)),
            line(587, 113),
            curve((614, 129), (638, 144), (658, 160)),
            curve((675, 118), (697, 85), (728, 51)),
        ]
        + p[4:]
    )
    yield form("灇", 2, 24642, "又の左払いを加える", [*r, side])

    a, b, _, *r = original("灨", 24706)
    bar = remap(
        original("言", 37503)[0],
        lambda x, y: (293 + round((x - 205) * 0.435), 782 + round((y - 739) * 0.83)),
    )
    yield form(
        "灨",
        1,
        24706,
        "章の上部を二横、言 cid37503",
        [
            a,
            b,
            bar,
            *r[:8],
            remap(r[8], lambda x, y: (x, 581 + round(0.85 * (y - 576)))),
            *r[9:],
        ],
    )


def hearth(original):
    a, _, b, c, _, *r = original("燻", 25525)
    yield form(
        "燻",
        2,
        25525,
        "中央を二横で貫く",
        [
            a,
            b,
            c,
            *r[:-2],
            window(431, 378, 605, 449),
            window(431, 477, 605, 548),
            window(659, 378, 840, 449),
            window(659, 477, 840, 548),
        ],
    )

    a, _, p, _, h, d, e, f = original("爨", 25624)
    long = [
        curve((737, 354), (782, 306), (806, 277)),
        curve((873, 257), (863, 341), (686, 403)),
    ]
    # Place a detached horizontal over 丁, and extend the second sweep of 林.
    box = [
        start(590, 776),
        line(590, 542),
        line(528, 542),
        line(528, 641),
        line(557, 641),
        curve((570, 641), (577, 645), (579, 655)),
        line(535, 695),
        line(511, 669),
        line(434, 669),
        line(441, 641),
        line(481, 641),
        line(481, 542),
        line(420, 542),
        line(420, 776),
        END,
    ]
    bar = [
        start(437, 743),
        line(444, 715),
        line(555, 715),
        curve((568, 715), (575, 719), (579, 729)),
        line(534, 768),
        line(509, 743),
        END,
    ]
    yield form(
        "爨",
        3,
        25624,
        "上の中央に丁、林の右払いを長く",
        [
            a,
            p,
            h,
            d[:28] + shift(d[28:30], 22, 0) + d[30:],
            e,
            f[:12] + long + f[14:],
            box,
            bar,
        ],
    )
    a, b, h, k, e, p, d, f, g, j = original("爨", 25625, 0)
    yield form(
        "爨",
        5,
        25625,
        "中央の口を離して、林の右払いを長く",
        [
            a,
            b,
            h,
            k,
            e,
            p,
            shift(d[:2], 22, 0) + d[2:41] + shift(d[41:44], 22, 0) + [END],
            f[:17] + long + f[19:],
            g,
            j,
        ],
    )
