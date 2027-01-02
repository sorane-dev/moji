"""Stroke variants of 直 and 示 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from eyes(original)
    yield from stones(original)
    yield from offerings(original)
    yield from harvest(original)


def lower_eye(variant, paths):
    """Make room for the lower tick or cross while preserving both types of foot."""
    rise, dx, mid, rake = {
        5: (25, 29, 14, 4),
        8: (29, -24, 0, 33),
        9: (10, 61, -7, 31),
    }[variant]

    def position(x, y):
        if 424 <= x <= 606 and y >= 570:
            x += round((y - 684) * rake / 240)
        elif (
            286 <= x <= 829
            and y < 650
            and not (variant == 9 and x > 692 or y <= 82 and x >= 800)
        ):
            x += dx
        if y in (127, 157):
            y += rise
        elif y in (268, 298):
            y += round(rise * 0.63) + mid // 2
        elif y in (406, 434):
            y += round(rise * 0.35) + mid // 3
        elif variant in (5, 8) and 286 <= x - dx <= 405 and 56 <= y <= 104:
            y += round(rise * 0.68)
        elif variant == 9 and 102 <= x < 259 and y > 204:
            y += mid
        return x, y

    return [remap(q, position) for q in paths]


def eyes(original):
    a, b, c, p = original("皂", 27577)
    q = (
        [start(60, 221), line(68, 192), line(377, 192)]
        + p[3:15]
        + [
            line(443, 192),
            line(888, 192),
            curve((902, 192), (912, 197), (915, 208)),
            line(827, 283),
            line(779, 221),
            line(443, 221),
        ]
        + p[21:24]
        + [line(377, 221), END]
    )
    yield form("皂", 2, 27577, "下部を七に", [a, b, c, q])

    p, *tail = original("盈", 27682)
    e = [
        start(403, 685),
        curve((379, 592), (330, 515), (268, 461)),
        line(279, 451),
        curve((319, 473), (349, 497), (375, 525)),
        curve((391, 500), (403, 472), (407, 441)),
        curve((442, 423), (479, 475), (387, 538)),
        line(425, 589),
        line(529, 589),
        curve((498, 457), (418, 365), (277, 314)),
        line(284, 300),
        curve((451, 345), (535, 421), (589, 579)),
        curve((605, 581), (613, 585), (618, 593)),
        line(554, 648),
        line(523, 616),
        line(441, 616),
        line(457, 648),
        curve((478, 647), (486, 656), (489, 664)),
        END,
    ]
    q = p[:5] + [curve((209, 383), (321, 543), (353, 734))] + p[22:]
    yield form("盈", 2, 27682, "中を夕に", [q, e, *tail])

    a, b, c, d, p = original("益", 27686)
    q = (
        p[:4]
        + [
            line(316, 588),
            curve((259, 456), (153, 335), (28, 253)),
            line(38, 239),
            curve((182, 306), (312, 412), (383, 540)),
            curve((405, 537), (416, 544), (420, 554)),
            line(345, 588),
        ]
        + p[23:]
    )
    rim = [start(201, 321)] + p[8:20]
    rim += [
        line(413, 293),
        curve((443, 328), (473, 376), (496, 409)),
        curve((515, 407), (529, 414), (533, 426)),
        line(436, 456),
        curve((427, 410), (410, 348), (389, 293)),
        line(269, 293),
        END,
    ]
    yield form("益", 4, 27686, "上の左払いを短くし皿の上にノ", [a, b, c, d, q, rim])

    base, p, h, j, k = original("直", 27755)
    bar = [start(47, 16), line(56, -14)] + base[5:9]
    # The Japanese default has a projecting stem at lower left. MJ018124
    # instead rests on the baseline. Use the common SC/TC CID for MJ056839
    # in the regional manifest, with a fourth closed interval below 目.
    foot = [
        start(47, -8),
        line(56, -38),
        *shift(base[5:9], 0, -24),
        line(174, -8),
        *shift(base[10:12], -12, -8),
        line(109, 547),
        line(109, -8),
        END,
    ]
    head = remap(
        p,
        lambda x, y: (
            x + (round((y - 700) * 30 / 250) if 428 <= x <= 602 and y >= 566 else 0),
            y,
        ),
    )
    yield form(
        "直", 3, 27755, "左の縦を横画までに留めて水平に結ぶ", [foot, head, h, j, k]
    )

    r = (
        [start(47, 16), line(56, -14)]
        + base[5:9]
        + [line(786, 16)]
        + p[9:30]
        + p[1:6]
        + [line(721, 16), END]
    )
    yield form("直", 5, 27755, "右縦画だけを下の横画に結ぶ", lower_eye(5, [r, h, j, k]))
    yield form(
        "直",
        8,
        27755,
        "右縦画をつなぎ下にノ",
        lower_eye(
            8,
            [
                r[:-1]
                + [
                    line(521, 16),
                    curve((543, 41), (559, 63), (574, 81)),
                    curve((589, 79), (600, 83), (603, 91)),
                    line(515, 111),
                    curve((512, 81), (507, 49), (496, 16)),
                    END,
                ],
                h,
                j,
                k,
            ],
        ),
    )
    u = (
        bar
        + [line(786, 16)]
        + p[9:30]
        + [line(324, 16), line(184, 16)]
        + shift(base[10:12], -2, -144)
        + [line(119, 411), line(119, 16), END]
    )
    yield form(
        "直",
        9,
        27755,
        "下を十字に、左に短い縦画",
        lower_eye(
            9, [u, h, k, j, window(387, 16, 524, 127), window(588, 16, 721, 127)]
        ),
    )

    _, _, a, b, c, d, p = original("眔", 27805)
    left, _, _ = original("彡", 17356)
    hook = [start(468, 545)] + p[6:13] + p[3:5] + [END]
    sweep = remap(
        left, lambda x, y: (92 + round((x - 179) * 0.6), 229 + round((y - 506) * 0.789))
    )
    fall = [
        start(594, 455),
        curve((647, 330), (737, 263), (887, 213)),
        curve((896, 245), (919, 261), (945, 266)),
        line(948, 278),
        curve((805, 307), (698, 357), (609, 464)),
        END,
    ]
    yield form(
        "眔",
        2,
        27805,
        "下を鉤と二対の払いに、彡 cid17356",
        [a, b, c, d, hook, sweep, shift(sweep, -14, -248), fall, shift(fall, 0, -253)],
    )

    a, b, l, _, p, _, _, top = original("眞", 27817)
    l = [start(137, 552), line(137, 137), line(43, 137), line(52, 108)] + l[5:]

    def tooth(y):
        return [
            line(381, y),
            line(662, y),
            curve((674, y), (683, y + 6), (686, y + 15)),
            line(627, y + 64),
            line(592, y + 29),
            line(381, y + 29),
        ]

    inside = (
        [start(381, 236)]
        + tooth(312)
        + tooth(415)
        + [line(381, 516), line(701, 516), line(701, 236), END]
    )
    yield form(
        "眞",
        6,
        27817,
        "目の内部を短い横二画に、下の横画を左に出す",
        [
            shift(a, 0, -2),
            remap(b, lambda x, y: (x, round(y * 0.88) - 5)),
            l,
            p,
            inside,
            top,
        ],
    )

    p, *tail = original("着", 27867)
    q = (
        p[:8]
        + [line(437, 674), line(407, 587)]
        + p[10:12]
        + [line(397, 558), line(359, 468)]
        + p[14:16]
        + [
            line(345, 439),
            curve((273, 290), (153, 133), (34, 41)),
            line(46, 26),
            curve((138, 88), (236, 189), (297, 275)),
        ]
        + p[20:33]
        + [line(376, 366), line(420, 439)]
        + p[35:39]
        + [line(435, 468), line(475, 558)]
        + p[41:45]
        + [line(487, 587), line(518, 674)]
        + p[47:]
    )
    yield form("着", 2, 27867, "中央の縦を左払いにつなぐ", [q, *tail])

    a, b, t, p, _, *tail = original("矌", 28096)
    t = (
        t[:10]
        + [
            line(721, 729),
            line(721, 804),
            curve((744, 807), (753, 816), (756, 828)),
            line(659, 838),
            line(659, 729),
        ]
        + t[15:]
    )
    q = (
        t[:5]
        + [line(448, 399), line(668, 399), line(668, 342)]
        + remap(p[11:25], lambda x, y: (x, 117 + round((y - 117) * 0.81)))
        + [
            line(724, 342),
            line(724, 399),
            line(938, 399),
            curve((949, 399), (958, 403), (961, 414)),
            line(903, 465),
            line(869, 428),
            line(448, 428),
            line(448, 494),
        ]
        + shift(p[27:31], -3, 41)
        + [line(808, 523)]
        + shift(p[32:38], 0, 17)
        + p[38:41]
        + shift(p[41:43], 0, 17)
        + p[43:45]
        + p[1:2]
        + shift(p[2:6], 0, 17)
        + [line(584, 523), line(448, 523)]
        + t[5:]
    )
    table = [
        remap(r, lambda x, y: (x, 117 + round((y - 117) * 0.81))) for r in tail[:4]
    ]
    yield form(
        "矌",
        1,
        28096,
        "广の頭を縦に、黄の上部を三横に",
        [a, b, q, window(638, 523, 754, 582), *table, *tail[4:]],
    )


def stones(original):
    strokes = list(original("矗", 28116))
    for idx, x, y, w in ((4, 151, 408, 63), (9, 83, -36, 56), (14, 509, -36, 57)):
        p = strokes[idx]
        strokes[idx] = (
            p[:1]
            + [line(x, y + 68), curve((x, y + 17), (x + 14, y), (x + 99, y))]
            + p[5:9]
            + [
                line(x + 120, y + 29),
                curve((x + w + 10, y + 29), (x + w, y + 35), (x + w, y + 64)),
            ]
            + p[10:]
        )
    yield form("矗", 2, 28116, "三つの直の左下を丸める", strokes)

    a, _, p, j, h = original("硎", 28296)
    stone = (
        p[:16]
        + [line(281, 484)]
        + j[3:7]
        + [line(352, 713), curve((364, 713), (372, 718), (375, 729))]
        + p[44:]
    )
    side = [start(722, 752)] + p[28:34] + [END]
    left = (
        [
            start(428, 725),
            line(428, 447),
            line(357, 417),
            line(381, 340),
            curve((383, 342), (389, 353), (391, 369)),
            line(428, 388),
        ]
        + p[18:20]
        + [
            curve((461, 60), (483, 244), (485, 416)),
            line(553, 453),
            line(549, 473),
            line(485, 463),
            line(485, 725),
            line(494, 725),
            curve((508, 725), (514, 730), (516, 740)),
            line(464, 804),
            line(429, 755),
            line(387, 755),
            line(396, 725),
            END,
        ]
    )
    right = (
        [
            start(580, 725),
            line(580, 437),
            line(543, 437),
            line(551, 409),
            line(580, 409),
        ]
        + shift(p[22:25], 20, 0)
        + [
            line(638, 409),
            line(689, 409),
            curve((701, 409), (706, 414), (709, 423)),
            line(669, 484),
            line(638, 448),
            line(638, 725),
        ]
        + p[38:42]
        + [line(540, 755), line(551, 725), END]
    )
    yield form(
        "硎",
        2,
        28296,
        "刑の上横を分け左下を斜めの横画に",
        [a, stone, h, side, left, right],
    )

    a, b, h, j, k, p, _, r = original("确", 28337)
    q = (
        p[:4]
        + [
            line(462, -78),
            line(472, -78),
            curve((493, -78), (524, -62), (524, -55)),
            line(524, 190),
        ]
        + p[8:]
    )
    yield form(
        "确",
        2,
        28337,
        "角の左を縦画に",
        [a, b, h, j, k, q, window(524, 220, 655, 374), r],
    )

    a, b, p, h, j, _ = original("碣", 28419)
    q = (
        p[:16]
        + [
            curve((475, 365), (422, 281), (369, 228)),
            line(381, 216),
            curve((406, 232), (428, 251), (451, 275)),
            line(451, 116),
            curve((451, 56), (468, 43), (556, 43)),
            line(677, 43),
            curve((781, 43), (810, 51), (810, 76)),
            curve((810, 90), (802, 95), (782, 102)),
            line(780, 189),
            line(767, 189),
            curve((758, 149), (751, 120), (744, 111)),
            curve((738, 102), (726, 98), (670, 98)),
            line(566, 98),
            curve((518, 98), (509, 100), (509, 119)),
            line(509, 171),
            curve((597, 187), (685, 217), (737, 244)),
            curve((753, 240), (766, 242), (773, 250)),
            line(708, 308),
            curve((668, 272), (587, 225), (509, 193)),
            line(509, 339),
            line(528, 361),
        ]
        + p[32:]
    )
    yield form("碣", 2, 28419, "曷の中を匕に", [a, b, q, h, j])

    a, b, c, d, p, *tail = original("礴", 62475, 1)
    tail[0] = tail[0][:7] + [curve((705, -5), (623, 1), (616, 2))] + tail[0][8:]
    left = p[:21] + [line(350, 713), curve((362, 713), (373, 719), (376, 728))] + p[89:]
    grass = (
        [start(399, 746)]
        + p[23:29]
        + [
            line(645, 716),
            curve((656, 716), (663, 721), (666, 732)),
            line(625, 778),
            line(600, 746),
        ]
        + p[82:87]
        + [END]
    )
    herb = (
        [start(725, 746), line(678, 746), line(687, 716)] + p[29:69] + p[70:82] + [END]
    )
    yield form(
        "礴", 3, 62475, "薄の草冠を左右に分ける", [a, b, c, d, left, grass, herb, *tail]
    )


def offerings(original):
    def pair(x, y):
        return round(500 + 1.012 * (x - 500)) + round(
            -36 * (1 - abs(500 - x) / 500)
        ), round(380 + 0.931 * (y - 380)) + round(
            (-5 if x > 488 else 39) * min(1, (840 - y) / 200)
        )

    def wide(x, y):
        return round(500 + 1.012 * (x - 500)), round(380 + 0.931 * (y - 380))

    def tall(x, y):
        return round(500 + 0.9630000000000001 * (x - 500)) - 2, round(
            380 + 1.019 * (y - 380)
        )

    _, _, _, p, altar = original("祖", 28739)
    yield form(
        "祖",
        4,
        28739,
        "且の中を一横に",
        [p, altar, window(536, -21, 790, 345), window(536, 374, 790, 734)],
    )

    a, b, c, _, _, d, l, r = original("祘", 28744)
    _, dot, sweep, hook = original("示", 28686)
    hook = remap(
        hook, lambda x, y: (715 + round((x - 501) * 0.94), round((y + 78) * 1.148) - 78)
    )
    hook = r[:3] + hook[3:10] + r[6:]
    dot = remap(dot, lambda x, y: (791 + round((x - 666) * 0.6), round(y * 1.19) + 34))
    sweep = remap(
        sweep, lambda x, y: (457 + round((x - 35) * 0.675), round(y * 1.23) + 11)
    )
    yield form(
        "祘",
        4,
        28744,
        "右下を小に、示 cid28686",
        [remap(path, pair) for path in [a, b, c, d, l, hook, dot, sweep]],
    )

    a, b, c, *tail = original("禝", 28877)
    left = [a, b, c, tail[-1]]
    u, v, p, head, _ = original("祢", 28764)
    lcompact = [remap(t, lambda x, y: (round(x * 0.923), y)) for t in left]
    yield form(
        "祢",
        5,
        28764,
        "示偏、右上を一に、禝 cid28877",
        [remap(path, wide) for path in [*lcompact, u, shift(v, -7, 0), p, head]],
    )
    u, v, p, _, head = original("祢", 62479, 1)
    straight = (
        p[:1]
        + [line(640, -78), line(650, -78), curve((677, -78), (706, -63), (706, -55))]
        + p[8:]
    )
    yield form(
        "祢",
        3,
        62479,
        "示偏、右下を縦画に、禝 cid28877",
        [
            remap(path, tall)
            for path in [
                *left,
                u,
                shift(v, 28, 0),
                straight,
                head[:1]
                + [
                    curve((515, 713), (461, 546), (395, 444)),
                    line(410, 433),
                    curve((453, 473), (503, 560), (528, 622)),
                ]
                + head[4:],
            ]
        ],
    )

    a, b, c, d, p, _, _, _, tail = original("禀", 28817)
    yield form(
        "禀",
        2,
        28817,
        "囲みの中を縦三段に",
        [
            a,
            b,
            c,
            d,
            p,
            window(232, 392, 337, 624),
            window(400, 392, 598, 449),
            window(400, 478, 598, 538),
            window(400, 567, 598, 624),
            window(661, 392, 767, 624),
            tail,
        ],
    )

    _, p, _ = original("禄", 28827)
    bend = [
        start(396, 331),
        line(405, 302),
        line(515, 302),
        curve((488, 190), (444, 116), (368, 45)),
        line(380, 30),
        curve((482, 95), (537, 175), (578, 295)),
        curve((599, 298), (606, 303), (609, 313)),
        line(548, 367),
        line(511, 331),
        END,
    ]
    left2 = [remap(t, lambda x, y: (round(x * 0.913), y)) for t in left]
    yield form(
        "禄", 2, 28827, "示偏、右下を水に、禝 cid28877", [*left2, p[:24] + p[29:], bend]
    )

    p, _, _, u, v, left3 = original("禍", 28843)
    person = [
        start(637, 706),
        curve((631, 626), (601, 551), (539, 484)),
        line(549, 474),
        curve((617, 519), (659, 569), (683, 630)),
        curve((706, 594), (728, 553), (738, 514)),
        curve((786, 481), (799, 585), (689, 646)),
        line(699, 671),
        curve((716, 675), (724, 680), (727, 690)),
        END,
    ]
    yield form(
        "禍",
        4,
        28843,
        "右上を人に",
        [p, window(524, 450, 782, 742), person, u, v, left3],
    )

    bar, _, _, h, j, k, l, p, _ = original("福", 28848)
    u = (
        p[:9]
        + [line(917, 323)]
        + p[10:13]
        + [line(843, 357), line(843, 742)]
        + bar[2:6]
        + [line(390, 771), line(398, 742), line(485, 742), line(485, 357)]
        + p[13:]
    )
    yield form(
        "福",
        4,
        28848,
        "示偏、上を三段にして田に接続、禝 cid28877",
        [
            *left2,
            h,
            j,
            k,
            l,
            u,
            window(548, 386, 780, 483),
            window(548, 512, 780, 613),
            window(548, 642, 780, 742),
        ],
    )

    a, b, c, d, e, _, f, g = original("禘", 28866)
    yield form("禘", 3, 28866, "帝の頭を一に", [a, b, c, d, e, shift(d, 447, 4), f, g])

    *whole, p, _ = original("禩", 28902)
    l = (
        [start(544, 444)]
        + p[6:10]
        + [line(544, 161)]
        + p[11:18]
        + p[18:-1]
        + [
            line(727, 444),
            line(727, 333),
            line(727, 161),
            line(604, 161),
            line(604, 304),
            line(685, 304),
            curve((696, 304), (704, 310), (707, 320)),
            line(653, 373),
            line(615, 333),
        ]
        + p[2:6]
        + [END]
    )
    yield form("禩", 3, 28902, "共の上横を分ける", [*whole, l])

    _, _, _, p, u, _, h, j, k, l, v, _, _ = original("禪", 28904)
    upper = u[:5] + v[5:13] + u[13:]
    yield form(
        "禪",
        3,
        28904,
        "示偏の右を払い、二つの口をつなぐ、祖 cid28739",
        [
            remap(altar, lambda x, y: (round(x * 0.932), y)),
            p,
            upper,
            window(476, 635, 643, 757),
            window(704, 635, 872, 757),
            h,
            j,
            k,
            l,
        ],
    )

    a, _, _, p, t, _ = original("禭", 28911)
    top = [
        start(790, 837),
        line(759, 796),
        line(659, 796),
        line(667, 767),
        line(779, 767),
        curve((801, 684), (861, 601), (928, 561)),
        curve((936, 590), (956, 605), (976, 611)),
        line(978, 623),
        curve((896, 660), (834, 719), (810, 765)),
        curve((835, 768), (851, 774), (856, 782)),
        END,
    ]
    roof = [
        start(580, 769),
        curve((567, 696), (536, 626), (481, 562)),
        line(492, 552),
        line(556, 605),
        line(563, 585),
        line(677, 585),
    ]
    hog = (
        roof
        + shift(p[10:28], 3, -23)
        + [
            curve((805, 113), (818, 199), (803, 296)),
            curve((828, 216), (876, 142), (924, 112)),
            curve((933, 139), (950, 157), (972, 162)),
            line(974, 173),
            curve((883, 215), (821, 318), (780, 392)),
        ]
        + shift(p[32:37], -6, -23)
        + [
            line(748, 585),
            line(816, 585),
            curve((831, 585), (837, 590), (840, 601)),
            line(789, 654),
            line(757, 614),
            line(566, 614),
            line(636, 716),
            curve((656, 719), (666, 727), (668, 735)),
            END,
        ]
    )
    walk = t[:12] + [
        line(470, 318),
        curve((492, 323), (503, 330), (511, 339)),
        line(445, 392),
        line(405, 351),
        line(329, 351),
        line(329, 446),
        curve((349, 448), (356, 455), (360, 467)),
        line(274, 476),
        line(274, 83),
        line(284, 83),
        curve((306, 83), (329, 97), (329, 104)),
        line(329, 322),
        line(411, 322),
        END,
    ]
    marks = [
        remap(
            a,
            lambda x, y: (
                369 + round((x - 340) * 0.906),
                652 + round((y - 563) * 0.73),
            ),
        ),
        remap(
            a,
            lambda x, y: (
                376 + round((x - 340) * 0.906),
                434 + round((y - 563) * 0.73),
            ),
        ),
    ]
    yield form(
        "禭",
        2,
        28911,
        "示偏、右上を八の形に、二点のしんにょう、禝 cid28877",
        [
            remap(left[0], lambda x, y: (round(x * 0.86), y)),
            remap(left[2], lambda x, y: (round(x * 0.89), y)),
            remap(left[3], lambda x, y: (round(x * 0.835), y)),
            *marks,
            walk,
            top,
            hog,
        ],
    )


def harvest(original):
    (p,) = original("禸", 28931)
    q = (
        [start(468, 839), line(468, 645)]
        + p[2:8]
        + [line(468, 617), line(468, 308)]
        + p[10:18]
        + [line(533, 312), line(533, 617)]
        + p[20:32]
        + [
            line(533, 645),
            line(533, 799),
            curve((555, 802), (566, 812), (568, 826)),
            END,
        ]
    )
    yield form("禸", 2, 28931, "中を通る画を垂直に", [q])

    a, p, b = original("离", 28938)
    q = (
        p[:3]
        + [line(535, 147), line(535, 279)]
        + p[5:17]
        + [line(535, 308), line(535, 397)]
        + p[19:35]
        + [line(471, 397), line(471, 308)]
        + p[37:43]
        + [line(471, 279), line(471, 142)]
        + p[45:]
    )
    yield form("离", 2, 28938, "中央を禸の下まで垂直に降ろす", [a, q, b])
