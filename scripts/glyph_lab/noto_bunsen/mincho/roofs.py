"""Roofs, internal stems and enclosures in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from roofs(original)
    yield from melons(original)
    yield from crowns(original)
    yield from small(original)
    yield from hills(original)
    yield from streams(original)


def roofs(original):
    a, b, c, d, p, *parts = original("媿", 14994)
    yield form(
        "媿",
        2,
        14994,
        "鬼の上の払いなし",
        [a, b, c, d, [start(399, 734)] + p[4:34] + [line(465, 702), END], *parts],
    )

    p, t, _, _, z = original("孰", 15389)
    right = (
        p[:6]
        + [curve((575, 224), (525, 56), (376, -60))]
        + p[10:14]
        + [
            curve((658, 441), (662, 521), (663, 606)),
            line(766, 606),
            curve((767, 185), (784, 3), (893, -58)),
            curve((922, -77), (959, -85), (972, -53)),
            curve((981, -31), (975, -15), (954, 19)),
            line(962, 189),
            line(949, 189),
            curve((940, 135), (928, 66), (917, 40)),
            curve((851, 85), (827, 260), (830, 593)),
        ]
        + p[29:]
    )
    left = (
        t[:4]
        + [line(128, 689), line(128, 367), line(65, 367)]
        + z[25:-1]
        + [line(240, 280)]
        + z[1:23]
        + [line(389, 375), line(389, 689)]
        + t[4:]
    )
    yield form(
        "孰",
        2,
        15389,
        "左上は二段、丸は曲がりはね",
        [right, left, window(188, 541, 328, 689), window(188, 367, 328, 512)],
    )

    a, b = original("宅", 15429)
    dot = original("尤", 15740)[0]
    dot = remap(
        dot, lambda x, y: (600 + round((x - 587) * 0.84), 237 + round((y - 802) * 0.92))
    )
    yield form("宅", 2, 15429, "右点は尤 cid15740", [a, b, dot])

    c, p, roof = original("宐", 15453)
    body = (
        [start(119, 601), line(127, 572), line(315, 572)]
        + p[1:18]
        + [
            line(384, 572),
            line(871, 572),
            curve((886, 572), (893, 576), (896, 588)),
            line(823, 651),
            line(784, 601),
            END,
        ]
    )
    roof = remap(roof, lambda x, y: (x, y + round(0.33 * max(0, 839 - y))))
    yield form("宐", 2, 15453, "ウ冠の下に一横", [c, body, roof])

    a, p, z, roof = original("寇", 15562)
    side = (
        p[:1]
        + [
            line(619, 311),
            line(629, 311),
            curve((654, 311), (683, 324), (683, 331)),
            line(683, 359),
        ]
        + p[4:]
    )
    foot = z[:20] + shift(z[20:24], 64, 0) + [END]
    yield form("寇", 2, 15562, "元の横画を長く、右の縦画を下へ", [a, side, foot, roof])

    *head, p, a, b, c, d = original("寗", 15593)
    p = (
        p[:13]
        + [
            line(465, 91),
            line(465, -37),
            line(475, -37),
            curve((498, -37), (528, -24), (528, -17)),
            line(528, 91),
        ]
        + p[13:]
    )
    yield form("寗", 4, 15593, "冉の中央の縦画を下へ延長", [*head, p, a, b, c, d])


def melons(original):
    a, r, p = original("寙", 15598)
    # Both forms have an open gap above the two inner strokes.
    # In the second they also curve to the left near the foot.
    l = [start(455, 597)] + p[6:15] + [curve((290, 560), (373, 576), (455, 597)), END]
    top = [start(806, 589)] + r[6:38] + [curve((655, 559), (740, 575), (806, 589)), END]
    left = (
        p[:4]
        + [line(323, 465), curve((341, 469), (353, 474), (356, 487)), line(268, 501)]
        + p[16:]
    )
    right = (
        r[:4]
        + [line(706, 465), curve((724, 469), (736, 474), (739, 487)), line(651, 501)]
        + r[39:]
    )
    yield form("寙", 1, 15598, "瓜の中央に直線の縦画", [l, top, left, right, a])
    left = (
        p[:3]
        + [
            line(283, 48),
            curve((310, 166), (321, 340), (328, 468)),
            curve((346, 471), (356, 478), (358, 490)),
            line(274, 502),
            curve((268, 326), (260, 155), (239, 41)),
            curve((208, 36), (177, 31), (159, 29)),
        ]
        + p[18:]
    )
    right = (
        r[:3]
        + [
            line(667, 43),
            curve((694, 187), (703, 352), (711, 465)),
            curve((729, 468), (740, 473), (743, 490)),
            line(657, 502),
            curve((653, 312), (640, 149), (621, 37)),
            curve((595, 33), (562, 29), (546, 25)),
        ]
        + r[41:]
    )
    yield form("寙", 2, 15598, "瓜の中央に曲がった縦画", [l, top, left, right, a])


def crowns(original):
    p, a, b, c, _ = original("寛", 15603)
    head = (
        p[:22]
        + [
            line(365, 500),
            line(60, 500),
            line(69, 471),
            line(916, 471),
            curve((931, 471), (940, 476), (943, 485)),
            line(865, 547),
            line(820, 500),
            line(632, 500),
        ]
        + p[56:]
    )

    def compact(x, y):
        return x, y - round(max(0, y - 75) * 0.20)

    seen = remap([start(365, 483)] + p[23:55] + [END], compact)
    yield form(
        "寛",
        4,
        15603,
        "艹の下に独立した横画",
        [
            head,
            window(427, 500, 570, 560),
            seen,
            *[remap(u, compact) for u in (a, b, c)],
        ],
    )

    dot, p, a, b, c, _ = original("寬", 15644)
    # The bottom of 艹 is clear of 見. Move the dot to its upper right.
    head = (
        p[:3]
        + [
            line(362, 509),
            line(372, 509),
            curve((398, 509), (425, 521), (425, 528)),
            line(425, 558),
            line(575, 558),
            line(575, 509),
            line(585, 509),
            curve((611, 509), (639, 521), (639, 528)),
        ]
        + p[37:]
    )
    side = remap(
        dot, lambda x, y: (814 + round((x - 661) * 0.84), 496 + round((y - 121) * 1.20))
    )

    def reduce(x, y):
        return x, y - round(max(0, y - 110) * 0.10)

    seen = remap([start(362, 483)] + p[4:36] + [END], reduce)
    yield form(
        "寬",
        3,
        15644,
        "点を見の右上へ",
        [head, side, seen, *[remap(u, reduce) for u in (a, b, c)]],
    )

    p, *rest = original("寵", 15665)
    cap = original("言", 37503)[0]
    top = remap(
        cap, lambda x, y: (180 + round((x - 205) * 0.41), 624 + round((y - 739) * 0.76))
    )
    bar = [
        start(81, 554),
        line(90, 525),
        line(501, 525),
        curve((514, 525), (522, 530), (524, 539)),
        line(454, 598),
        line(418, 554),
        END,
    ]
    lower = (
        [start(61, 414)]
        + p[20:26]
        + [
            curve((378, 435), (398, 465), (415, 478)),
            curve((435, 477), (446, 482), (449, 494)),
            line(361, 516),
            curve((352, 483), (337, 441), (321, 414)),
            END,
        ]
    )
    dot = [
        start(169, 507),
        line(157, 497),
        curve((176, 476), (190, 453), (196, 427)),
        curve((246, 397), (286, 476), (169, 507)),
        END,
    ]
    yield form(
        "寵", 3, 15665, "龍の左上を二横、言 cid37503", [top, bar, lower, dot, *rest]
    )

    a, b, p, *eyes = original("寶", 15668)
    q = (
        p[:49]
        + [line(577, 481), curve((595, 486), (598, 493), (599, 499)), line(521, 507)]
        + p[52:60]
        + [
            line(862, 472),
            curve((879, 477), (886, 480), (887, 489)),
            line(805, 495),
            line(805, 469),
            line(720, 469),
            line(720, 510),
            line(850, 510),
            curve((862, 510), (870, 515), (873, 522)),
            line(830, 555),
            line(804, 537),
            line(720, 537),
            line(720, 577),
        ]
        + shift(p[66:71], 0, 32)
        + [line(720, 653)]
        + shift(p[72:74], -18, 32)
        + [line(822, 685)]
        + p[75:]
    )
    # Allow room for three horizontal strokes above the lower 凵.
    q = (
        q[:32]
        + [
            line(826, 691),
            line(787, 719),
            line(755, 682),
            line(589, 682),
            curve((611, 682), (623, 689), (626, 698)),
            line(556, 712),
            curve((540, 678), (522, 646), (499, 623)),
            line(512, 613),
            curve((537, 622), (554, 641), (568, 653)),
        ]
        + shift(q[42:47], 0, 32)
        + q[47:]
    )
    yield form("寶", 2, 15668, "缶の右に短い横画を追加", [a, b, q, *eyes])

    a, b, p, z = original("將", 15693)
    right = p[:6] + [curve((531, 649), (569, 682), (597, 714))] + p[10:]
    left = (
        [start(119, 370)]
        + z[3:14]
        + [line(154, 508)]
        + z[15:18]
        + [
            line(93, 497),
            line(44, 489),
            line(73, 408),
            curve((82, 410), (92, 422), (93, 432)),
            curve((184, 468), (226, 486), (276, 503)),
            line(276, 343),
            line(185, 343),
            END,
        ]
    )
    yield form("將", 2, 15693, "爿の上下を斜画と折れ、右上に一点", [a, b, right, left])

    a, l, c, u, b, f, p, _, r = original("尊", 62152, 2)
    eye = original("尊", 15699)[4]
    inner = (
        u[:8]
        + [line(536, 494), curve((536, 454), (545, 442), (600, 442))]
        + shift(eye[11:13], -19, 0)
        + shift(eye[13:16], -19, -23)
        + shift(eye[16:20], -19, 0)
        + [
            curve((595, 487), (595, 491), (595, 504)),
            line(595, 554),
            line(756, 554),
            END,
        ]
    )
    yield form(
        "尊", 4, 62152, "酉の内部を独立、尊 cid15699", [a, l, c, inner, b, f, p, r]
    )


def small(original):
    _, p, a, b = original("尙", 15723)
    right = [
        start(655, 785),
        line(644, 775),
        curve((711, 634), (813, 576), (910, 529)),
        curve((918, 555), (943, 577), (970, 587)),
        line(972, 598),
        curve((846, 623), (738, 692), (655, 785)),
        END,
    ]
    yield form("尙", 2, 15723, "右上を払いに", [right, p, a, b])

    dot, a, b, c, p = original("尨", 62154, 1)
    q = (
        remap(p[:7], lambda x, y: (x - 61 if 310 <= x <= 345 else x, y))
        + [curve((268, 76), (326, 330), (339, 628)), line(383, 628)]
        + remap(p[8:21], lambda x, y: (x + round(max(0, 840 - x) * 0.064), y))
        + [line(443, 628)]
        + p[24:28]
        + shift(p[28:], -61, 0)
    )

    def sweeps(x, y):
        return 488 + round((x - 468) * 0.90), y

    yield form(
        "尨",
        4,
        62154,
        "横画とつなげ、彡は外側に",
        [dot, remap(a, sweeps), remap(b, sweeps), remap(c, sweeps), q],
    )

    a, p, b = original("尹", 15779)
    yield form("尹", 2, 15779, "中央横画を右縦画で止める", [a, p[:15] + p[21:], b])

    a, p, b, z = original("屏", 15813)
    # The two crossbars now close two counters at the left of 并.
    body = (
        p[:4]
        + [curve((112, 1), (164, 92), (191, 194))]
        + z[14:-1]
        + [line(691, 570)]
        + z[1:7]
        + [line(218, 411), curve((221, 459), (223, 503), (223, 545))]
        + p[5:]
    )
    left = (
        [start(195, 224), curve((204, 273), (211, 328), (216, 382))] + z[9:12] + [END]
    )
    yield form("屏", 2, 15813, "并の横画二本を厂につなぐ", [a, body, b, left])

    a, p, b = original("展", 15823)
    q = (
        p[:45]
        + [
            line(402, 242),
            curve((349, 170), (278, 110), (190, 67)),
            line(199, 52),
            curve((262, 71), (311, 96), (359, 123)),
        ]
        + p[46:53]
        + [line(422, 167), curve((453, 193), (476, 219), (494, 242))]
        + p[54:]
    )
    yield form("展", 2, 15823, "左下に払いを追加", [a, q, b])

    a, b, c, d, p, e, f, g = original("履", 15852)
    q = (
        p[:12]
        + [
            curve((524, 201), (511, 178), (490, 158)),
            line(455, 203),
            line(442, 195),
            line(473, 135),
            curve((444, 96), (418, 68), (396, 53)),
            line(407, 39),
            curve((436, 53), (473, 77), (501, 101)),
            curve((537, 69), (582, 47), (616, 34)),
        ]
        + p[16:]
    )
    counter = (
        [start(538, 128)] + e[1:4] + [curve((619, 78), (577, 99), (538, 128)), END]
    )
    yield form("履", 2, 15852, "復の左払いを交差", [a, b, c, d, q, counter, f, g])


def hills(original):
    a, b, p = original("崆", 16179)
    head = p[:4] + p[22:]
    left = [
        start(558, 553),
        curve((532, 461), (463, 359), (396, 307)),
        line(407, 292),
        curve((500, 342), (584, 422), (625, 504)),
        curve((647, 505), (660, 513), (663, 526)),
        END,
    ]
    right = [
        start(590, 608),
        line(599, 579),
        line(717, 579),
        curve((747, 452), (816, 358), (910, 309)),
        curve((915, 332), (936, 359), (968, 365)),
        line(970, 376),
        curve((851, 415), (766, 491), (743, 578)),
        curve((770, 580), (784, 586), (792, 597)),
        line(727, 650),
        line(693, 608),
        END,
    ]
    yield form("崆", 2, 16179, "穴の下を八に", [a, b, head, left, right])

    a, p, b, c = original("嵆", 16321)
    yield form(
        "嵆",
        2,
        16321,
        "禾の上を縦画で止める",
        [a, p[:1] + [curve((378, 810), (324, 786), (268, 768))] + p[4:], b, c],
    )

    *head, e, p = original("巎", 16621)
    low = (
        p[:3]
        + [
            curve((557, 272), (531, 244), (503, 216)),
            line(467, 231),
            line(455, 222),
            line(481, 193),
            curve((435, 144), (378, 102), (323, 73)),
            p[4],
            curve((392, 80), (449, 107), (505, 145)),
            curve((532, 110), (568, 81), (610, 60)),
        ]
        + p[7:]
    )
    yield form("巎", 2, 16621, "夊の左払いを交差", [*head, e, low])

    p, a, b, c, s, z, d, e, *_ = original("巖", 16638)
    # Both forms have one divided enclosure below 山. The two differ
    # in the location of the upright immediately above 耳.
    hill = (
        [
            start(190, 675),
            line(190, 694),
            line(807, 694),
            line(807, 666),
            line(819, 666),
        ]
        + p[13:30]
        + [END]
    )
    box = [
        start(189, 658),
        line(189, 496),
        line(198, 496),
        curve((220, 496), (246, 506), (246, 514)),
        line(246, 529),
        line(766, 529),
        line(766, 501),
        line(775, 501),
        curve((794, 501), (825, 514), (825, 522)),
        line(825, 604),
        curve((843, 609), (853, 617), (857, 624)),
        line(799, 664),
        line(766, 644),
        line(248, 644),
        END,
    ]
    head = [hill, box, window(246, 558, 472, 615), window(531, 558, 766, 615)]
    left = (
        z[:12]
        + [
            line(508, 357),
            curve((523, 360), (534, 367), (537, 377)),
            line(468, 427),
            line(437, 396),
        ]
        + z[18:20]
        + [line(448, 367), line(448, 305)]
        + z[22:]
    )
    yield form(
        "巖",
        2,
        16638,
        "山の下に田の上半、耳の上は折れ",
        [*head, a, b, c, s, left, d, e],
    )
    yield form(
        "巖", 3, 16638, "山の下に田の上半、耳の上は工", [*head, a, b, c, s, z, d, e]
    )


def streams(original):
    a, b, p, *_ = original("巢", 16663)
    top = remap(
        p[:3] + [curve((790, 572), (837, 634), (659, 721))] + p[41:],
        lambda x, y: (x, y + round(max(0, 839 - y) * 0.10)),
    )
    center = (
        [start(464, 569)]
        + p[11:32]
        + [line(529, 528), curve((550, 532), (562, 540), (566, 554)), END]
    )
    left = [start(196, 555)] + p[6:10]
    for y in (284, 412):
        left += [
            line(400, y),
            curve((416, y), (423, y + 5), (426, y + 15)),
            line(364, y + 67),
            line(326, y + 29),
            line(261, y + 29),
        ]
    left += [
        line(261, 524),
        curve((302, 528), (358, 536), (390, 545)),
        curve((410, 539), (423, 544), (430, 552)),
        line(369, 598),
        curve((338, 581), (284, 557), (245, 547)),
        line(196, 568),
        END,
    ]
    right = (
        [
            start(578, 565),
            line(586, 536),
            line(735, 536),
            line(735, 441),
            line(573, 441),
            line(581, 412),
            line(735, 412),
            line(735, 313),
            line(571, 313),
            line(579, 284),
        ]
        + p[33:40]
        + [p[3], END]
    )
    yield form(
        "巢", 3, 16663, "木の縦画と両側の三横を分離", [a, b, top, left, right, center]
    )

    a, b, c, *_, r, _x, y, p, _l, m = original("巤", 16665)
    roof = p[:5] + [line(212, 564), line(795, 564), line(795, 344)] + p[8:]
    inside = [
        start(489, 548),
        curve((453, 483), (369, 409), (267, 369)),
        line(277, 353),
        curve((351, 372), (423, 399), (487, 448)),
        curve((562, 427), (636, 382), (671, 344)),
        curve((744, 327), (756, 446), (506, 465)),
        line(552, 506),
        curve((575, 507), (587, 514), (590, 523)),
        END,
    ]
    left = [
        start(170, 300),
        curve((170, 161), (149, 28), (42, -58)),
        line(54, -73),
        curve((196, 9), (233, 127), (233, 284)),
        curve((253, 288), (261, 295), (264, 309)),
        line(170, 321),
        END,
    ]
    middle = (
        [
            start(453, 310),
            line(453, -67),
            line(463, -67),
            curve((483, -67), (514, -54), (514, -46)),
        ]
        + m[6:9]
        + [END]
    )
    bars = [
        [start(v, h), line(v + 8, h - 29), line(v + 149, h - 29), line(v + 149, h), END]
        for v in (264, 554)
        for h in (275, 153, 32)
    ]
    yield form(
        "巤",
        2,
        16665,
        "框を下で開き、下部は六本の短い横画",
        [a, b, c, roof, inside, left, middle, r, *bars],
    )

    (p,) = original("左", 16668)
    q = (
        p[:8]
        + [line(338, 333), line(653, 333), line(653, -11)]
        + p[11:17]
        + [
            line(720, -11),
            line(720, 314),
            curve((740, 317), (751, 324), (756, 338)),
            line(681, 403),
            line(645, 363),
        ]
        + p[23:]
    )
    yield form("左", 2, 16668, "工の縦画を右端へ", [q])
