"""Alternate stroke connections for blades, boxes and related MJ forms."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from knives(original)
    yield from wrapping(original)
    yield from rolls(original)
    yield from cliffs(original)


def knives(original):
    (p,) = original("凢", 11096)
    rise = (
        [start(270, 785)]
        + p[4:26]
        + [
            line(335, 642),
            line(335, 718),
            curve((497, 736), (688, 762), (792, 793)),
            curve((820, 783), (832, 786), (842, 793)),
            line(768, 849),
            curve((664, 805), (480, 764), (346, 751)),
            END,
        ]
    )
    yield form("凢", 2, 11096, "上部の払い", [rise])

    x, p, h, box, base = original("凾", 11135)
    upper = (
        p[:2]
        + [
            line(423, 756),
            line(386, 552),
            curve((407, 541), (440, 541), (451, 551)),
            line(458, 594),
            line(470, 594),
        ]
        + p[5:12]
        + [
            line(532, 578),
            curve((554, 584), (566, 591), (574, 601)),
            line(506, 656),
            line(470, 622),
            line(463, 622),
            line(491, 756),
            line(838, 756),
            curve((850, 756), (861, 761), (864, 772)),
            line(786, 838),
            line(746, 785),
            END,
        ]
    )
    upper = remap(
        upper, lambda x, y: (round(465 + (x - 465) * 1.19) if 380 < x < 463 else x, y)
    )
    yield form(
        "凾",
        2,
        11135,
        "了の上を折れに変更",
        [x, upper, shift(h, -22, -65), shift(box, -22, -65), base],
    )

    a, b, c, p, d = original("刻", 11221)
    p = (
        [start(36, 679)]
        + remap(p[3:17], lambda x, y: (x, y - 19 if y >= 622 else y))
        + [END]
    )
    top = [
        start(102, 800),
        line(111, 771),
        line(526, 771),
        curve((541, 771), (550, 776), (553, 786)),
        line(476, 845),
        line(433, 800),
        END,
    ]
    yield form("刻", 2, 11221, "上部の二横画", [a, b, c, p, d, top])

    a, b, c, d, p, q = original("劉", 11350)
    # Upper right folds down into a hook; the left leg curves back.
    cap = (
        [
            start(349, 795),
            line(349, 550),
            line(360, 550),
            curve((382, 550), (403, 563), (403, 574)),
            line(403, 752),
        ]
        + p[14:26]
        + [line(414, 781), END]
    )
    turn = (
        [start(255, 837)]
        + q[1:3]
        + [
            line(90, 602),
            line(33, 588),
            line(68, 522),
            curve((76, 524), (85, 534), (87, 545)),
            line(215, 603),
            curve((196, 531), (143, 490), (43, 464)),
            line(51, 448),
            curve((223, 470), (280, 532), (280, 654)),
            line(280, 700),
            curve((299, 704), (308, 711), (310, 723)),
            line(222, 735),
            line(222, 626),
            line(148, 607),
        ]
        + q[13:]
    )
    peak = [start(286, 554)] + p[6:12] + [line(313, 528), END]
    yield form("劉", 2, 11350, "上部を二つに分離", [a, b, c, d, cap, turn, peak])

    a, b, h, base, p, c, r, l = original("劑", 11362)
    r = (
        r[:8]
        + [
            curve((609, 414), (634, 366), (667, 342)),
            line(680, 357),
            curve((629, 433), (611, 510), (601, 598)),
            line(544, 594),
            curve((543, 554), (555, 518), (577, 492)),
        ]
        + r[12:]
    )
    yield form("劑", 2, 11362, "右の払い", [a, b, h, base, p, c, r, l])

    p, a, b, r = original("勆", 11441)
    cap = [
        start(55, 812),
        line(64, 783),
        line(515, 783),
        curve((529, 783), (539, 789), (542, 798)),
        line(460, 860),
        line(418, 812),
        END,
    ]
    yield form("勆", 2, 11441, "上部を横画に変更", [p[:15] + p[20:], a, b, r, cap])

    p, *h = original("勘", 11468)
    # Keep the crossing free of the baseline.
    right = [p[0]] + p[1:5] + [curve((654, 307), (626, 92), (459, -60))] + p[61:]
    body = (
        [start(154, 314)]
        + p[28:55]
        + [
            line(92, 78),
            curve((92, 12), (113, -5), (203, -5)),
            line(423, -5),
            curve((484, -5), (501, -1), (501, 22)),
            curve((501, 47), (463, 53), (436, 49)),
            line(212, 49),
            curve((166, 49), (154, 53), (154, 85)),
            END,
        ]
    )
    cross = [
        start(425, 297),
        curve((407, 258), (384, 228), (354, 199)),
        curve((315, 226), (258, 249), (198, 263)),
        line(190, 251),
        curve((246, 230), (295, 200), (328, 175)),
        curve((288, 142), (231, 113), (169, 87)),
        line(176, 72),
        curve((248, 90), (317, 116), (363, 147)),
        curve((395, 124), (420, 102), (435, 80)),
        curve((491, 56), (534, 121), (391, 168)),
        curve((422, 194), (449, 218), (466, 248)),
        curve((486, 247), (494, 253), (498, 262)),
        END,
    ]
    yield form("勘", 2, 11468, "下の交差", [body, *h, cross, right])


def wrapping(original):
    (p,) = original("勹", 11526)
    tail = [
        curve((822, 302), (796, 132), (724, 62)),
        curve((698, 34), (655, 5), (581, -23)),
        line(591, -39),
        curve((611, -36), (631, -48), (643, -74)),
        curve((714, -60), (769, -30), (800, 11)),
        curve((868, 103), (888, 347), (902, 619)),
    ]
    yield form("勹", 2, 11526, "下を左払いに変更", [p[:6] + tail + p[14:]])

    p, _ = original("匆", 11542)
    # The long oblique intersects three strokes and closes two counters.
    # The top projects directly to the folded right edge.
    main = (
        p[:5]
        + [
            curve((407, 588), (384, 521), (348, 448)),
            curve((317, 499), (297, 542), (273, 607)),
            line(260, 587),
            curve((271, 521), (291, 461), (328, 407)),
        ]
        + p[9:12]
        + [curve((407, 311), (475, 246), (518, 213))]
        + p[13:16]
        + [
            curve((614, 181), (677, 137), (772, 103)),
            curve((770, 65), (766, 37), (750, 24)),
        ]
        + p[21:27]
        + [
            curve((828, -10), (841, 34), (850, 74)),
            line(892, 58),
            curve((902, 84), (925, 104), (953, 108)),
            line(955, 119),
            line(864, 146),
            curve((887, 287), (896, 468), (901, 625)),
        ]
        + p[28:]
    )
    hole1 = [
        start(398, 413),
        curve((448, 493), (478, 560), (495, 634)),
        line(625, 634),
        curve((615, 504), (599, 393), (552, 256)),
        curve((495, 295), (443, 350), (398, 413)),
        END,
    ]
    hole2 = [
        start(704, 634),
        line(836, 634),
        curve((831, 468), (817, 294), (797, 169)),
        curve((738, 186), (671, 212), (610, 244)),
        curve((663, 384), (690, 507), (704, 634)),
        END,
    ]
    yield form("匆", 2, 11542, "斜画を延長", [main, hole1, hole2])

    p, wrap = original("匋", 11549)
    bottom = (
        p[:12]
        + [
            line(658, 106),
            curve((671, 106), (681, 111), (684, 122)),
            line(612, 182),
            line(577, 135),
            line(479, 135),
            line(479, 224),
            line(691, 224),
            curve((705, 224), (713, 229), (716, 239)),
            line(646, 299),
            line(607, 253),
            line(479, 253),
        ]
        + p[21:]
    )
    bottom = remap(
        bottom, lambda x, y: (x - 48 if x >= 620 and 325 <= y <= 415 else x, y)
    )
    short = remap(
        bottom, lambda x, y: (x if y not in (358, 329) or x >= 180 else x + 65, y)
    )
    short = remap(
        short, lambda x, y: (x + 47 if x >= 570 and 325 <= y <= 415 else x, y)
    )
    yield form("匋", 2, 11549, "缶の右下を横画に変更", [bottom, wrap])
    yield form("匋", 3, 11549, "中央から右へ二横画", [short, wrap])

    parts = original("匬", 11614)
    p = parts[4]
    cap = (
        [start(577, 660)]
        + p[14:18]
        + [
            curve((629, 664), (640, 671), (645, 682)),
            line(525, 716),
            curve((469, 634), (324, 532), (198, 469)),
        ]
        + p[4:13]
        + [END]
    )
    yield form("匬", 2, 11614, "人の上の横画を除く", parts[:4] + [cap] + parts[5:])

    (p,) = original("匹", 11638)
    frame = (
        [
            start(111, 697),
            line(111, 56),
            curve((111, -15), (141, -31), (284, -31)),
            line(760, -31),
            curve((924, -31), (948, -24), (948, 5)),
            curve((948, 19), (938, 28), (909, 35)),
            line(836, 29),
            line(285, 29),
            curve((187, 29), (177, 34), (177, 65)),
        ]
        + p[10:33]
        + [line(42, 725), line(51, 697), END]
    )
    yield form("匹", 3, 11638, "左下を丸める", [frame])

    bar, p, box, h = original("匼", 11646)
    frame = (
        [start(191, 734)]
        + p[9:13]
        + [line(199, 764), line(125, 799)]
        + p[16:26]
        + [END]
    )
    inside = p[:7] + [
        curve((468, 642), (336, 516), (218, 441)),
        line(229, 426),
        curve((356, 477), (491, 582), (569, 676)),
        END,
    ]
    yield form("匼", 3, 11646, "左上を角に変更", [bar, frame, inside, box, h])
    p, *rest = original("匽", 11648)
    bottom = (
        [p[0], line(107, 82), curve((107, 11), (129, -11), (244, -11))]
        + p[5:9]
        + [line(245, 19), curve((180, 19), (171, 27), (171, 76))]
        + p[10:]
    )
    yield form("匽", 2, 11648, "左下を丸める", [bottom, *rest])


def rolls(original):
    r, p = original("卯", 11718)
    l = (
        [
            start(305, 415),
            line(294, 405),
            curve((336, 348), (365, 290), (386, 236)),
            line(194, 188),
        ]
        + p[5:11]
        + [
            line(131, 172),
            line(43, 152),
            line(86, 70),
            curve((97, 72), (106, 83), (110, 99)),
            line(392, 219),
            curve((406, 188), (417, 157), (423, 132)),
            curve((483, 91), (550, 228), (305, 415)),
            END,
        ]
    )
    yield form("卯", 2, 11718, "左下を点に変更", [r, l])

    dot, slash, p, h = original("卷", 11732)
    # Upper vertical in place of a sweeping stroke. The central pocket
    # can end with a hook, a simple downstroke, or a closed counter.
    crown = (
        [
            start(465, 838),
            line(465, 623),
            line(97, 623),
            line(106, 593),
            line(465, 593),
            line(465, 475),
        ]
        + p[6:8]
        + [
            line(429, 445),
            curve((341, 336), (203, 239), (38, 178)),
            line(45, 164),
            curve((143, 188), (224, 223), (289, 263)),
        ]
    )
    back = (
        [
            curve((377, 292), (452, 366), (495, 445)),
            line(527, 445),
            curve((599, 339), (741, 252), (903, 194)),
            curve((912, 218), (937, 239), (967, 241)),
            line(968, 253),
            curve((789, 292), (644, 359), (561, 445)),
        ]
        + p[45:49]
        + [line(532, 475), line(532, 593)]
        + shift(p[51:55], 67, 0)
        + [
            line(532, 623),
            line(532, 798),
            curve((555, 801), (564, 811), (567, 825)),
            END,
        ]
    )
    # Shape of the two small upper strokes is reversed.
    top_dot = remap(
        dot, lambda x, y: (round((x - 664) * 0.85 + 171), round((y - 556) * 0.73 + 644))
    )
    top_slash = remap(
        slash,
        lambda x, y: (round((x - 110) * 0.75 + 586), round((y - 565) * 0.75 + 641)),
    )
    sill = [line(354, 231), line(610, 231)]
    end = [
        line(610, 151),
        curve((610, 141), (607, 136), (593, 136)),
        line(464, 143),
        line(464, 125),
        curve((526, 120), (550, 109), (556, 75)),
        curve((658, 87), (675, 115), (675, 154)),
        line(675, 221),
        curve((693, 226), (699, 230), (706, 238)),
        line(632, 293),
        line(601, 260),
        line(365, 260),
        line(312, 285),
    ]
    straight = [
        line(610, 71),
        line(621, 71),
        curve((646, 71), (675, 81), (675, 91)),
    ] + end[6:]
    join = [curve((378, 332), (443, 370), (495, 445))] + back[1:]
    for vs, tail in [(2, end), (6, straight)]:
        body = crown + p[12:24] + sill + tail + join
        yield form("卷", vs, 11732, "下の折れを変更", [top_dot, top_slash, body])
    under = (
        p[:24]
        + [
            line(354, 139),
            line(634, 139),
            line(634, 106),
            line(646, 106),
            curve((668, 106), (695, 118), (696, 126)),
        ]
        + p[33:]
    )
    yield form(
        "卷",
        4,
        11732,
        "下部を巴に変更",
        [dot, slash, under, h, window(354, 169, 634, 307)],
    )


def cliffs(original):
    dot, p, r, frame = original("厥", 11794)
    bar = (
        p[:5]
        + [
            line(362, 194),
            line(362, -67),
            line(373, -67),
            curve((397, -67), (420, -54), (420, -45)),
            line(420, 194),
            line(520, 194),
            curve((531, 194), (541, 200), (544, 211)),
            line(488, 268),
            line(457, 222),
            line(420, 222),
        ]
        + p[29:]
    )
    bar = (
        p[:5]
        + [
            line(362, 222),
            line(282, 222),
            line(304, 379),
            curve((321, 382), (333, 391), (335, 403)),
            line(252, 426),
            line(214, 135),
            curve((231, 129), (253, 130), (269, 135)),
            line(278, 194),
        ]
        + bar[5:]
    )
    yield form("厥", 2, 11794, "左下を縦画に変更", [dot, bar, r, frame])

    p, h, l, k, _, frame = original("厩", 11801)
    body = [start(543, 361)] + p[3:34]
    top = [
        line(556, 635),
        line(565, 606),
        line(761, 606),
        curve((755, 523), (746, 434), (730, 361)),
    ]
    hook = [
        line(556, 635),
        line(565, 606),
        line(761, 606),
        curve((755, 523), (746, 434), (730, 361)),
        line(647, 361),
        line(687, 506),
        curve((704, 506), (715, 513), (718, 523)),
        line(629, 546),
        line(586, 361),
    ]
    yield form("厩", 8, 11801, "右の短い払い", [frame, h, l, k, body + hook + [END]])
    yield form("厩", 13, 11801, "右上の横画", [frame, h, l, k, body + top + [END]])

    h, p = original("又", 11858)
    head = p[:2] + [
        line(237, 697),
        curve((224, 661), (187, 610), (157, 587)),
        line(207, 544),
        curve((217, 550), (218, 559), (215, 570)),
        line(254, 660),
        curve((283, 500), (362, 343), (471, 224)),
    ]
    yield form("又", 2, 11858, "上部の短い払い", [h, head + p[4:]])

    h, r, p = original("収", 11866)
    yield form(
        "収", 2, 11866, "左下を角に変更", [[start(104, 87)] + p[3:15] + [END], h, r]
    )
