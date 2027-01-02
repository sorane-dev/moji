"""Extension A alternates from 㷱 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start


def draw(original):
    yield from flames(original)
    yield from clothing(original)
    yield from sounds(original)
    yield from winds(original)
    yield from animals(original)


def flames(original):
    a, b, c, d, p, e, f, g = original("㷱", 5193)

    def slant(x, y):
        return x + round(0.15 * (y - 540)), y + round(0.28 * (x - 690))

    angled = (
        remap(p[:13], slant)
        + [line(608, 441), line(569, 255)]
        + p[15:23]
        + [line(632, 258), line(679, 458)]
        + remap(p[27:32], slant)
        + [line(733, 660)]
        + remap(p[33:], slant)
    )
    yield form(
        "㷱", 1, 5193, "去の縦画を傾け横画を右上がりに", [a, b, c, d, angled, e, f, g]
    )

    a, b, _, p, c, d, e, f, g = original("㸏", 5230)
    alt = remap(a, lambda x, y: (round(416 + 0.68 * (x - 766)), y))
    q = (
        p[:5]
        + [line(586, 499)]
        + p[12:24]
        + [curve((865, 379), (829, 403), (829, 403))]
        + p[25:]
    )
    new = remap(
        b, lambda x, y: (round(558 + 0.69 * (x - 196)), round(498 + 0.80 * (y - 467)))
    )
    yield form(
        "㸏",
        1,
        5230,
        "广の下の左右に同じ曲がりを置く",
        [a, b, alt, q, c, d, e, f, g, new],
    )

    a, p, b, c, d = original("㸔", 5236)
    top = (
        [start(804, 837)]
        + p[12:14]
        + [curve((356, 699), (654, 736), (826, 764)), p[10], END]
    )
    mid = (
        p[:2]
        + [line(722, 495)]
        + shift(p[3:6], 97, -4)
        + [
            curve((808, 630), (736, 554), (686, 495)),
            line(460, 495),
            curve((504, 537), (538, 588), (568, 627)),
            curve((595, 629), (606, 635), (612, 643)),
            line(519, 685),
            curve((482, 617), (426, 545), (378, 495)),
        ]
        + p[16:]
    )
    dots = [
        remap(a, lambda x, y: (round(93 + 0.84 * (x - 163)), y)),
        remap(a, lambda x, y: (round(248 + 0.84 * (x - 163)), y + 4)),
    ]
    yield form(
        "㸔", 1, 5236, "上の払いを離し点と払いを二組に", [top, mid, *dots, b, c, d]
    )

    a, p, _ = original("㼛", 5520)
    left = (
        p[:6]
        + [
            line(153, 402),
            line(34, 377),
            line(77, 298),
            curve((89, 300), (96, 310), (99, 324)),
            line(152, 343),
            curve((144, 184), (123, 56), (33, -53)),
        ]
        + p[11:12]
        + [
            curve((155, 38), (200, 188), (210, 365)),
            line(285, 398),
            line(281, 418),
            line(211, 401),
            line(212, 731),
            line(306, 731),
            line(306, 349),
            line(237, 349),
            line(246, 320),
        ]
        + [line(306, 320)]
        + p[14:26]
        + [line(476, 758), p[61], END]
    )
    right = [
        start(512, 760),
        *p[26:29],
        line(458, 54),
        line(492, -37),
        curve((510, -36), (518, -27), (522, -13)),
        line(807, 99),
        curve((822, 29), (854, -27), (890, -60)),
        curve((937, -100), (977, -77), (945, -18)),
        line(960, 145),
        line(946, 146),
        curve((935, 83), (928, 50), (917, 36)),
        curve((910, 28), (902, 31), (898, 38)),
        curve((847, 124), (835, 325), (832, 518)),
        *p[50:59],
        line(512, 760),
        END,
    ]
    counter = [
        start(561, 77),
        p[35],
        line(771, 529),
        curve((773, 376), (784, 206), (801, 125)),
        END,
    ]
    yield form(
        "㼛",
        1,
        5520,
        "左の横画を分けて右上がりに、瓦の下を閉じて脚を曲げる",
        [a, left, right, counter],
    )

    a, _, _, p, _, _ = original("㿟", 5728)
    left = [
        start(157, 78),
        line(157, 356),
        line(303, 356),
        curve((316, 356), (323, 363), (327, 373)),
        line(269, 423),
        line(237, 385),
        line(157, 385),
        line(157, 615),
        line(359, 615),
        line(359, 78),
        END,
    ]
    right = [
        start(573, 49),
        line(573, 333),
        line(765, 333),
        curve((778, 333), (787, 338), (789, 349)),
        line(724, 403),
        line(688, 363),
        line(573, 363),
        line(573, 623),
        line(844, 623),
        line(844, 49),
        END,
    ]
    yield form("㿟", 1, 5728, "中の横画をどちらも右から離す", [a, p, left, right])


def clothing(original):
    from .banquets import dish
    from .rations import standing
    from .registered_forms import finish
    from .singles import Drawing

    s = Drawing(original)
    for variation in (0, 1):
        paths = s.glyph("䉵", 6425)
        p = paths[1]
        upper = p[:24] + p[47:]
        foot = dish(s, 357) if variation else standing(s, (34, -77, 968, 357))
        label = "横画" if variation else "縦画"
        yield finish(
            s,
            "䉵",
            "食の頭に" + label + "を置き、下を払う",
            upper,
            paths[6:],
            foot,
            variation=variation,
        )

    _, _, _, _, p, _, q, r, c, d, e, f = original("䌴", 6628)
    x, y, _, _, _, _, _, _, stem, knot, *_ = original("䜌", 7711)
    l = [remap(t, lambda x, y: (round(12 + 0.847 * x), y)) for t in (x, y, stem, knot)]
    cap = (
        p[:8]
        + [
            line(684, 735),
            line(684, 808),
            curve((707, 811), (716, 817), (719, 832)),
            line(625, 843),
            line(625, 735),
            line(464, 735),
            line(403, 767),
            line(403, 674),
            curve((403, 630), (419, 619), (481, 619)),
        ]
        + p[15:]
    )
    for v, body in [(0, q), (1, [start(796, 365)] + q[3:62] + [END])]:
        yield form(
            "䌴",
            v,
            6628,
            "糸と亡を直し"
            + ("、几の点を取る" if v else "、几に点を置く")
            + "、䜌 cid07711",
            [*l, cap, body, r, c, d, e, f],
        )

    a, p, b = original("䕃", 7221)
    foot = [
        line(447, 132),
        line(447, -1),
        line(349, -12),
        line(392, -83),
        curve((405, -82), (413, -74), (419, -62)),
        line(697, 2),
        line(693, 17),
        line(512, 2),
        line(512, 132),
        line(625, 132),
        curve((669, 32), (817, -58), (934, -78)),
        curve((938, -54), (949, -36), (973, -32)),
        line(978, -19),
        curve((911, -15), (842, 3), (789, 26)),
        line(891, 69),
        curve((916, 65), (929, 70), (933, 77)),
        line(859, 121),
        curve((831, 89), (805, 62), (765, 37)),
        curve((721, 61), (668, 107), (650, 132)),
    ]
    yield form("䕃", 2, 7221, "右下を長の下部の形に", [a, p[:15] + foot + p[27:], b])

    a, p, b = original("䖝", 7330)
    fork = [
        curve((908, 0), (839, 79), (795, 122)),
        line(888, 186),
        curve((910, 182), (921, 189), (928, 198)),
        line(850, 246),
        line(775, 138),
        line(701, 205),
    ]
    yield form(
        "䖝",
        1,
        7330,
        "右の点から上に短い払いを出す",
        [a, p[:18] + [curve((924, -89), (975, 3), (795, 122))] + fork[1:] + p[19:], b],
    )

    a, _, p, _, c, _ = original("䙲", 7551)
    shape = (
        p[:4]
        + [line(448, 747), line(408, 638)]
        + p[6:11]
        + [
            line(205, 609),
            line(356, 609),
            line(356, 366),
            line(368, 366),
            curve((391, 366), (419, 381), (419, 389)),
            line(419, 405),
            line(575, 405),
            line(575, 366),
            line(588, 366),
            curve((609, 366), (638, 380), (638, 390)),
            line(638, 609),
            line(791, 609),
        ]
        + p[13:20]
        + [line(429, 638), line(522, 747)]
        + p[22:]
    )
    yield form(
        "䙲",
        0,
        7551,
        "上は中央を払い一つ、左右の下を開ける",
        [remap(a, lambda x, y: (x, round(0.87 * y - 12))), shape, c],
    )


def sounds(original):
    a, b, c, d, _, e, f, g, h, i, j, k, l, m = original("䜌", 7711)
    bar = [
        start(55, 740),
        line(63, 711),
        line(929, 711),
        curve((943, 711), (953, 718), (957, 726)),
        line(876, 787),
        line(835, 740),
        line(529, 740),
        line(529, 802),
        curve((554, 806), (563, 815), (566, 827)),
        line(467, 838),
        line(467, 740),
        END,
    ]

    def trim(x, y):
        return x, round(475 + (y - 475) * 0.600) if y > 475 else y

    yield form(
        "䜌",
        2,
        7711,
        "上を亠に、両側の糸をその下に置く",
        [
            a,
            b,
            c,
            d,
            bar,
            remap(e, lambda x, y: (round(484 + 0.77 * (x - 484)), y)),
            f,
            g,
            remap(h, trim),
            remap(i, trim),
            remap(j, trim),
            remap(k, trim),
            l,
            m,
        ],
    )

    _, a, b, c, _, e, f, g, p, _q, r, h, i, j = original("䜚", 7728)
    head = [
        start(242, 816),
        line(203, 772),
        line(69, 772),
        line(78, 742),
        line(296, 742),
        curve((310, 742), (317, 746), (321, 757)),
        END,
    ]
    up = (
        r[:2]
        + [
            line(690, 556),
            line(690, 67),
            line(701, 67),
            curve((729, 67), (747, 82), (747, 90)),
            line(747, 536),
            curve((797, 348), (859, 211), (927, 135)),
            curve((940, 158), (951, 171), (974, 181)),
            line(974, 195),
            curve((881, 259), (792, 392), (747, 556)),
        ]
        + r[2:]
    )
    left = [
        start(618, 489),
        curve((596, 429), (553, 364), (505, 322)),
        line(520, 310),
        curve((578, 341), (625, 398), (655, 442)),
        curve((671, 444), (678, 450), (679, 459)),
        END,
    ]
    yield form(
        "䜚",
        1,
        7728,
        "言の上を横画に、しんにょうは一点、右下は払い",
        [
            head,
            a,
            b,
            c,
            shift(e, 33, 19),
            f,
            g,
            p,
            up,
            left,
            shift(left, 0, -179),
            h,
            i,
            j,
        ],
    )

    a, b, c, d, e, f, g, p, h = original("䜟", 7733)
    end = [
        curve((876, -51), (903, -71), (938, -81)),
        curve((944, -54), (958, -35), (979, -26)),
        line(981, -14),
        curve((931, 7), (900, 34), (879, 68)),
    ]
    yield form(
        "䜟",
        2,
        7733,
        "戈の右下をはねずに払う",
        [a, b, c, d, e, f, g, p[:31] + end + p[37:], h],
    )
    a, b, c, d, e, f, g, h = original("䪧", 8678)
    bar = [
        start(97, 798),
        line(106, 768),
        line(357, 768),
        curve((370, 768), (380, 774), (383, 783)),
        line(320, 839),
        line(283, 798),
        END,
    ]
    yield form("䪧", 1, 8678, "音の一画目を横画に", [bar, b, c, d, e, f, g, h])
    a, b, c, d, _, e, f, g, h, i, j, k = original("䪫", 8683)
    yield form(
        "䪫",
        1,
        8683,
        "音の一画目を横画に、䪧 cid08678",
        [bar, a, b, c, d, e, f, g, h, i, j, k],
    )


def winds(original):
    _, _, _, _, _, p, q, g, h = original("䬒", 8790)
    roof = p[:14] + [curve((501, -14), (473, 244), (478, 748))] + p[29:]
    cap = [
        start(547, 782),
        curve((544, 726), (529, 682), (504, 651)),
        curve((480, 591), (549, 577), (570, 697)),
        line(878, 697),
        line(851, 638),
        line(866, 632),
        line(939, 687),
        curve((955, 688), (964, 692), (971, 699)),
        line(909, 768),
        line(871, 727),
        line(736, 727),
        line(736, 804),
        curve((759, 809), (769, 816), (771, 827)),
        line(678, 841),
        line(678, 727),
        line(570, 727),
        line(565, 782),
        END,
    ]
    fork = [
        start(741, 619),
        line(659, 636),
        curve((654, 501), (601, 453), (493, 406)),
        line(498, 392),
        curve((622, 419), (674, 462), (694, 539)),
        curve((738, 457), (814, 398), (916, 376)),
        curve((923, 396), (938, 408), (961, 413)),
        line(964, 426),
        curve((872, 447), (838, 467), (818, 486)),
        line(911, 548),
        curve((925, 546), (940, 550), (946, 560)),
        line(869, 606),
        line(799, 498),
        curve((755, 521), (729, 547), (707, 576)),
        line(710, 594),
        curve((731, 598), (739, 604), (741, 619)),
        END,
    ]
    dot = [
        start(584, 608),
        curve((581, 564), (552, 528), (524, 515)),
        curve((490, 477), (598, 445), (602, 602)),
        END,
    ]
    cross = [
        start(507, 374),
        line(516, 345),
        line(567, 345),
        curve((583, 297), (613, 251), (667, 207)),
        line(566, 163),
        line(577, 148),
        curve((621, 156), (661, 171), (699, 186)),
        curve((754, 149), (826, 118), (893, 101)),
        curve((900, 125), (911, 138), (935, 145)),
        line(939, 156),
        curve((857, 165), (784, 186), (741, 210)),
        curve((794, 248), (835, 295), (860, 337)),
        curve((878, 338), (891, 342), (896, 351)),
        line(829, 406),
        line(795, 374),
        END,
    ]
    eye = [
        start(590, 345),
        line(793, 345),
        curve((772, 304), (747, 267), (702, 226)),
        curve((648, 264), (615, 300), (590, 345)),
        END,
    ]
    yield form(
        "䬒",
        1,
        8790,
        "右上を縦画のある宀、下を又に",
        [roof, cap, fork, dot, cross, eye, q, g, h],
    )

    a, _, b, p, c, d, e = original("䬙", 8797)
    top = (
        [
            start(535, 718),
            curve((512, 651), (504, 587), (485, 528)),
            line(498, 517),
            curve((543, 581), (568, 643), (589, 703)),
            curve((671, 714), (771, 731), (880, 757)),
        ]
        + b[5:6]
        + b[1:2]
        + [curve((791, 791), (658, 753), (580, 730)), line(535, 748), END]
    )
    mid = p[:40] + [line(588, 583)] + p[45:]
    yield form(
        "䬙",
        1,
        8797,
        "右上の二点を同じ向きに、左は上から払う",
        [a, shift(a, 137, -2), top, mid, c, d, e],
    )

    a, b, c, p, _, q, f, g, h = original("䬟", 8804)
    body = (
        p[:29]
        + [
            line(485, 597),
            line(469, 588),
            line(495, 532),
            line(584, 586),
            line(594, 547),
            curve((632, 525), (627, 604), (564, 682)),
            line(554, 675),
            curve((569, 651), (574, 626), (578, 607)),
        ]
        + p[38:]
    )
    base = (
        q[:6]
        + [line(638, 507), curve((650, 506), (658, 512), (664, 519)), line(605, 535)]
        + q[22:]
    )
    bow = [
        start(617, 732),
        line(624, 703),
        line(651, 703),
        curve((648, 643), (627, 577), (604, 553)),
        line(617, 541),
        curve((672, 586), (689, 651), (695, 703)),
        line(717, 703),
        line(717, 600),
        curve((717, 574), (709, 573), (678, 578)),
        line(678, 564),
        curve((698, 560), (701, 550), (701, 535)),
        curve((750, 537), (761, 558), (761, 588)),
        line(761, 697),
        curve((775, 701), (781, 704), (784, 709)),
        line(736, 761),
        line(712, 732),
        END,
    ]
    bow = remap(bow, lambda x, y: (round(632 + 0.736 * (x - 604)), y))
    yield form("䬟", 1, 8804, "金の上を刀に改める", [a, b, c, body, base, bow, f, g, h])

    side = (
        p[:33]
        + [
            line(558, 560),
            curve((558, 536), (545, 509), (515, 483)),
            line(528, 474),
            curve((583, 497), (598, 547), (601, 583)),
            line(601, 659),
            curve((613, 664), (623, 670), (627, 681)),
            line(558, 690),
            line(558, 592),
        ]
        + p[38:41]
        + [
            curve((558, 760), (579, 777), (603, 788)),
            line(622, 783),
            line(583, 825),
            line(532, 783),
        ]
        + p[45:]
    )
    doors = [
        start(638, 789),
        line(638, 489),
        line(648, 489),
        curve((664, 489), (682, 498), (682, 505)),
        line(682, 726),
        line(713, 726),
        line(713, 575),
        curve((713, 558), (709, 554), (689, 554)),
        line(689, 543),
        curve((702, 540), (706, 536), (708, 518)),
        curve((745, 520), (756, 532), (756, 565)),
        line(756, 722),
        curve((764, 727), (764, 731), (763, 738)),
        line(735, 778),
        line(710, 755),
        line(681, 755),
        END,
    ]
    yield form(
        "䬟",
        0,
        8804,
        "金の上を卯の形に",
        [
            a,
            b,
            remap(c, lambda x, y: (x, round((y - 180) * 0.742 + 171))),
            side,
            remap(base, lambda x, y: (x, round(90 + 0.891 * (y - 90)))),
            doors,
            f,
            g,
            h,
        ],
    )
    a, p, c, d, e, f, g = original("䭇", 8849)
    plain = (
        [start(259, 788)] + a[3:9] + [curve((162, 592), (215, 705), (259, 788)), END]
    )
    head = (
        p[:10]
        + [
            line(274, 518),
            line(274, 600),
            curve((293, 604), (300, 610), (302, 622)),
            line(213, 636),
            line(213, 518),
        ]
        + p[10:]
    )
    yield form("䭇", 1, 8849, "食偏の点を縦画に", [plain, head, c, d, e, f, g])

    lower = (
        p[:12]
        + [
            line(112, -61),
            line(121, -61),
            curve((145, -61), (172, -47), (172, -38)),
            line(172, 63),
            line(396, 63),
            curve((406, 63), (416, 69), (419, 79)),
            line(353, 138),
            line(314, 92),
            line(172, 92),
            line(172, 155),
            line(384, 155),
            curve((396, 155), (402, 160), (405, 171)),
            line(325, 213),
            line(297, 184),
            line(172, 184),
        ]
        + p[22:]
    )
    dash = [
        start(153, 608),
        line(162, 580),
        line(304, 580),
        curve((318, 580), (327, 585), (330, 595)),
        line(268, 645),
        line(237, 608),
        END,
    ]
    yield form(
        "䭇", 0, 8849, "食偏に短い横画、下を二横に", [plain, dash, lower, c, d, e, f, g]
    )


def animals(original):
    a, b, c, d, p, e, f, q = original("䳎", 9261)
    right = (
        q[:12]
        + [
            line(140, 80),
            line(248, 80),
            curve((263, 80), (269, 86), (271, 96)),
            line(208, 151),
            line(178, 109),
            line(140, 109),
        ]
        + q[30:]
    )
    side = (
        [start(399, 406)]
        + q[25:28]
        + [line(399, 109), line(291, 109), line(300, 80)]
        + q[13:24]
        + [END]
    )
    yield form(
        "䳎", 1, 9261, "臼の下も二つに分ける", [a, b, c, d, p, e, f, right, side]
    )

    _, p, a, b, c, d, q, e, f, g = original("䴟", 9345)
    roof = (
        q[:3]
        + [
            line(541, 800),
            curve((566, 804), (572, 814), (577, 827)),
            line(477, 838),
            line(477, 736),
        ]
        + q[7:]
    )
    leg = shift(p[7:23], 35, 0)
    shape = (
        [
            start(233, 221),
            line(453, 221),
            curve((452, 191), (448, 164), (438, 139)),
            line(278, 166),
            line(271, 151),
            curve((342, 129), (387, 113), (418, 97)),
            curve((376, 16), (294, -32), (158, -64)),
            line(163, -81),
            curve((312, -60), (422, -20), (479, 74)),
            curve((520, 48), (570, 19), (594, -3)),
            curve((665, -15), (646, 86), (496, 119)),
            line(513, 221),
            line(699, 221),
        ]
        + leg
        + [
            line(519, 248),
            line(521, 279),
            curve((545, 283), (552, 289), (555, 300)),
            line(455, 312),
            line(454, 248),
            line(224, 248),
            END,
        ]
    )
    yield form(
        "䴟", 1, 9345, "下の左払いと点を交差させる", [shape, a, b, c, d, roof, e, f, g]
    )

    a, _, b, c, p, d, e, f, q, g, h = original("䴪", 9356)
    roof = (
        q[:2]
        + [
            line(546, 755),
            line(546, 811),
            curve((568, 814), (575, 822), (577, 831)),
            line(480, 841),
            line(480, 755),
        ]
        + q[2:12]
        + [line(615, 528), line(557, 537)]
        + q[15:]
    )
    top = b[:10] + b[14:]
    line1 = [
        start(203, 310),
        line(212, 280),
        line(422, 280),
        curve((435, 280), (443, 284), (445, 294)),
        line(388, 345),
        line(357, 310),
        END,
    ]
    line2 = [
        start(176, 200),
        line(185, 171),
        line(282, 171),
        line(282, -77),
        line(293, -77),
        curve((317, -77), (340, -64), (340, -57)),
        line(340, 171),
        line(404, 171),
        curve((417, 171), (426, 177), (429, 187)),
        line(381, 239),
        line(350, 200),
        END,
    ]
    leg = [
        start(223, 144),
        line(215, 48),
        curve((213, 7), (201, -25), (175, -56)),
        line(186, -65),
        curve((247, -32), (260, 35), (264, 112)),
        line(275, 129),
        END,
    ]
    arm = [
        start(361, 145),
        line(361, -30),
        line(371, -30),
        curve((391, -30), (413, -17), (413, -9)),
        line(413, 115),
        curve((429, 118), (432, 124), (435, 133)),
        END,
    ]
    yield form(
        "䴪",
        0,
        9356,
        "下の左を示に、二つの脇点は縦画に",
        [roof, top, line1, line2, leg, arm, d, e, f, g, h, a, p],
    )
    marker = (
        c[:8]
        + [
            line(362, 304),
            line(362, 344),
            curve((381, 348), (390, 355), (391, 365)),
            line(302, 375),
            line(302, 304),
        ]
        + c[8:]
    )
    yield form(
        "䴪", 1, 9356, "下の左を縦画の礻に", [roof, top, marker, d, e, f, g, h, a, p]
    )

    a, b, c, p, d, e, f, g, q, h, i = original("䵃", 9382)
    y = [
        remap(t, lambda x, y: (x, round(836 + 0.851 * (y - 836))))
        for t in (a, b, c, p, d, e, f, g)
    ]
    y[1] = remap(y[1], lambda x, y: (round(599 + 0.76 * (x - 599)), y))
    boot = (
        q[:7]
        + [
            curve((267, 177), (230, 212), (198, 229)),
            line(187, 215),
            curve((210, 172), (237, 139), (263, 101)),
        ]
        + q[10:12]
        + [
            curve((145, -42), (239, 9), (306, 64)),
            curve((437, -58), (595, -64), (903, -64)),
            curve((909, -34), (925, -17), (952, -7)),
            line(952, 6),
            curve((644, 1), (473, 3), (342, 102)),
        ]
        + q[15:]
    )
    yield form(
        "䵃",
        1,
        9382,
        "麥の右払いを黃の下へ伸ばす",
        [
            boot,
            remap(h, lambda x, y: (x, round(836 + 0.851 * (y - 836)))),
            remap(i, lambda x, y: (x, round(836 + 0.851 * (y - 836)))),
            *y,
        ],
    )
