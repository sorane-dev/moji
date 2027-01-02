"""Forms of 釁, the metal and rain radicals, and 頁 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from vessels(original)
    yield from metal(original)
    yield from banks(original)
    yield from rain(original)
    yield from pages(original)


def vessels(original):
    p, box, h, j, k, l, m = original("釁", 41238)
    # Open the near contacts in the three-part crown and under 冖.
    p = (
        p[:5]
        + [line(699, 531), line(660, 491)]
        + p[7:78]
        + [line(681, 790), line(690, 762)]
        + p[81:93]
        + [curve((642, 772), (647, 776), (651, 785))]
        + p[94:]
    )
    short = p[:17] + [line(750, 203)] + p[54:]
    # The two diagonals of 分 can start together under 酉 or well apart.
    gap = (
        [
            start(277, 181),
            curve((233, 127), (136, 78), (41, 49)),
            line(51, 34),
            curve((111, 43), (168, 58), (222, 79)),
        ]
        + p[31:45]
        + [
            curve((758, 48), (770, 53), (776, 60)),
            line(756, 74),
            curve((808, 54), (862, 35), (904, 25)),
            curve((913, 47), (936, 68), (961, 75)),
            line(962, 87),
            curve((865, 98), (753, 136), (682, 179)),
            line(668, 165),
            line(716, 114),
            line(672, 81),
            line(227, 81),
            curve((265, 96), (285, 113), (308, 129)),
            curve((332, 127), (351, 133), (359, 141)),
            END,
        ]
    )
    both = (
        p[:17]
        + [
            line(334, 203),
            curve((270, 134), (136, 71), (41, 44)),
            line(51, 29),
            curve((113, 40), (177, 60), (227, 80)),
        ]
        + p[31:45]
        + [curve((758, 48), (770, 53), (776, 60)), line(766, 68)]
        + p[47:50]
        + [curve((853, 87), (742, 140), (677, 203))]
        + p[53:]
    )
    same = original("釁", 62866, 1)[:3]
    door = window(397, 561, 607, 773)
    # Keep the short horizontal separate from 酉. The right turn
    # inside 酉 joins the side in one variant and hooks up in the others.
    curl = l[:9] + [
        line(682, 323),
        curve((702, 323), (720, 330), (721, 346)),
        line(703, 381),
        line(693, 381),
        line(675, 357),
        line(610, 357),
        curve((593, 357), (588, 362), (588, 385)),
        line(588, 391),
        line(750, 391),
        line(750, 297),
        END,
    ]
    gap = (
        gap[:-8]
        + [
            curve((865, 98), (752, 134), (695, 180)),
            line(664, 194),
            line(635, 161),
            line(360, 161),
            line(369, 132),
            line(662, 132),
            line(705, 111),
        ]
        + gap[-5:]
    )
    yield form(
        "釁",
        3,
        41238,
        "上は同、酉の中をはねる、釁 cid62866",
        [short, door, *same, h, k, curl, gap],
    )
    yield form(
        "釁",
        6,
        41238,
        "上は同、酉の中を右に接続、釁 cid62866",
        [short, door, *same, h, k, l, m, gap],
    )
    eye = [
        start(279, 81),
        line(402, 203),
        line(644, 203),
        line(709, 114),
        line(672, 81),
        END,
    ]
    yield form(
        "釁",
        4,
        41238,
        "上は巨、分の払いを酉から下ろす",
        [both, box, h, j, k, curl, eye],
    )
    wide = (
        p[:13]
        + shift(p[13:16], 0, 13)
        + p[16:17]
        + [
            line(369, 203),
            line(333, 164),
            line(43, 164),
            line(52, 135),
            line(298, 135),
            curve((220, 80), (109, 52), (48, 37)),
            line(55, 20),
            curve((121, 28), (180, 46), (229, 80)),
        ]
        + p[31:50]
        + [
            curve((855, 84), (748, 105), (702, 135)),
            line(911, 135),
            curve((924, 135), (935, 141), (939, 151)),
            line(878, 202),
            line(836, 164),
            line(665, 164),
            line(614, 203),
        ]
        + p[53:]
    )
    first = window(419, 718, 584, 773)
    second = [
        start(419, 561),
        line(419, 690),
        line(584, 690),
        line(584, 561),
        line(525, 561),
        line(525, 635),
        line(478, 635),
        line(478, 561),
        END,
    ]
    low = [
        start(274, 81),
        line(353, 135),
        line(657, 135),
        line(701, 110),
        line(672, 81),
        END,
    ]
    high = [start(416, 164), line(447, 203), line(577, 203), line(614, 164), END]
    yield form(
        "釁",
        5,
        41238,
        "上の中央を縦二つに分け、分の上に長い横画",
        [wide, first, second, h, k, curl, low, high],
    )


def metal(original):
    a, b, _, p, t = original("釈", 41257)
    q = (
        [
            start(493, 759),
            line(502, 729),
            line(835, 729),
            line(835, 459),
            line(581, 459),
            line(511, 492),
        ]
        + p[1:18]
        + [END]
    )
    yield form("釈", 2, 41257, "尺の左上を開く", [a, b, q, t])
    _, a, b, p, t = original("釩", 41295)
    q = (
        p[:7]
        + [
            line(542, 441),
            line(662, 441),
            curve((675, 441), (685, 446), (688, 457)),
            line(639, 510),
            line(602, 470),
            line(542, 470),
        ]
        + p[7:27]
        + [line(480, 470), line(400, 470), line(409, 441), line(480, 441)]
        + p[27:]
    )
    yield form("釩", 2, 41295, "凡の中を横画に", [a, b, q, t])
    a, b, h, j, p, t, g = original("鋘", 41658)
    q = (
        [start(617, 398), line(606, 235)]
        + p[2:17]
        + [
            line(679, 235),
            line(688, 390),
            curve((705, 392), (718, 399), (723, 409)),
            line(657, 466),
            line(625, 428),
        ]
        + p[22:30]
        + [END]
    )
    yield form("鋘", 2, 41658, "呉の下の折れを中央に", [a, b, h, j, q, t, g])
    a, b, p, h, j, k, l = original("鋻", 41717)
    q = p[:26] + [line(91, 502), curve((91, 427), (112, 409), (191, 409))] + p[30:]
    yield form("鋻", 2, 41717, "臣の左下を曲げる", [a, b, q, h, j, k, l])
    a, b, p, t, *tail = original("鑶", 42413)
    left = (
        p[:10]
        + [
            line(611, 700),
            curve((624, 700), (632, 705), (634, 716)),
            line(596, 767),
            line(579, 729),
        ]
        + p[106:]
    )
    right = (
        [
            start(674, 729),
            line(682, 700),
            line(715, 700),
            line(715, 636),
            line(726, 636),
            curve((746, 636), (769, 646), (769, 655)),
            line(769, 700),
        ]
        + p[97:101]
        + shift(p[101:105], 17, 0)
        + [END]
    )
    body = (
        [start(742, 654)]
        + p[14:93]
        + [line(796, 621), curve((815, 622), (825, 630), (828, 644)), END]
    )
    right = shift(right, -24, 12)
    yield form(
        "鑶", 2, 42413, "藏の草冠を左右に分ける", [a, b, left, right, body, t, *tail]
    )
    *b, t = original("钄", 42439)
    left = (
        t[:7]
        + [
            line(621, 714),
            curve((633, 714), (641, 720), (643, 731)),
            line(598, 785),
            line(573, 752),
        ]
        + t[22:]
    )
    right = [start(659, 744), line(667, 714)] + t[7:21] + [END]
    yield form("钄", 2, 42439, "蘭の草冠を左右に分ける", [*b, left, right])


def banks(original):
    a, p, b, *tail = original("閡", 42742)
    q = [start(230, 420)] + p[3:15] + [END]
    bar = [
        start(304, 495),
        line(312, 466),
        line(638, 466),
        curve((651, 466), (661, 472), (664, 482)),
        line(623, 521),
        line(556, 495),
        END,
    ]
    yield form(
        "閡",
        2,
        42742,
        "亥の上を横画二本に",
        [shift(a, 0, -28), b, shift(q, 0, -31), shift(bar, 0, -45), *tail],
    )
    a, b, p, t = original("陔", 42992)
    q = p[:12] + p[16:]
    yield form(
        "陔",
        2,
        42992,
        "亥の上を横画二本に、閡 cid42742",
        [a, b, q, t, shift(bar, 151, 278)],
    )
    a, p = original("隂", 43070)
    q = (
        p[:4]
        + [
            line(461, 195),
            line(461, 19),
            line(344, 7),
            line(383, -71),
            curve((398, -67), (407, -60), (408, -47)),
            line(672, 32),
            line(669, 47),
            line(523, 27),
            line(523, 195),
            line(632, 195),
            curve((681, 51), (796, -41), (916, -76)),
            curve((925, -47), (943, -30), (971, -26)),
            line(973, -14),
            curve((891, 4), (822, 31), (767, 72)),
            curve((813, 87), (869, 113), (900, 131)),
            curve((919, 126), (931, 129), (940, 138)),
            line(870, 189),
            curve((840, 159), (780, 108), (746, 87)),
            curve((708, 116), (674, 152), (654, 195)),
        ]
        + p[16:]
    )
    yield form("隂", 2, 43070, "右下を長の下の形に", [a, q])
    a, b, _, _, *tail = original("隘", 43110)
    first = [
        start(688, 821),
        line(672, 814),
        curve((711, 691), (808, 584), (911, 536)),
        curve((920, 562), (946, 582), (969, 586)),
        line(971, 598),
        curve((863, 634), (751, 721), (688, 821)),
        END,
    ]
    other = remap(first, lambda x, y: (round(x * 0.881 + 119), y - 257))
    yield form("隘", 5, 43110, "益の上と中段を八に", [a, b, first, other, *tail])
    a, b, c, p, _h, r, _j, m, n = original("險", 43146)
    q = (
        p[:5]
        + r[5:13]
        + [line(664, 457), line(664, 536)]
        + a[2:-1]
        + [line(472, 565), line(480, 536), line(605, 536), line(605, 457)]
        + p[13:]
    )
    yield form(
        "險",
        2,
        43146,
        "僉の中をひと続きの二つの口に",
        [b, c, q, window(433, 286, 605, 428), window(664, 286, 838, 428), m, n],
    )
    _, a, p, b = original("隶", 43169)
    q = [start(465, 421)] + p[4:50] + [END]
    water = [
        start(351, 343),
        line(314, 309),
        line(60, 309),
        line(69, 280),
        line(310, 280),
        curve((264, 178), (167, 77), (33, 24)),
        line(41, 7),
        curve((208, 48), (321, 149), (388, 268)),
        curve((407, 271), (419, 277), (425, 287)),
        END,
    ]
    yield form("隶", 2, 43169, "左下を水の折れに", [a, q, b, water])


def rain(original):
    *t, p, _ = original("雹", 43311)
    q = (
        p[:5]
        + [
            curve((108, 200), (150, 220), (184, 246)),
            line(534, 246),
            line(534, 161),
            line(273, 161),
            line(200, 190),
        ]
        + p[6:27]
        + [line(209, 275)]
        + p[29:]
    )
    yield form("雹", 2, 43311, "包の己の左を開き上の払いに接続", [*t, q])
    *t, p, h, r = original("霶", 43463)
    q = (
        p[:8]
        + [
            line(617, 200),
            curve((649, 200), (658, 247), (563, 273)),
            line(553, 266),
            line(578, 200),
        ]
        + p[13:49]
        + p[53:]
    )
    bar = [
        start(455, 475),
        line(464, 446),
        line(785, 446),
        curve((798, 449), (809, 454), (811, 464)),
        line(756, 497),
        line(726, 478),
        END,
    ]
    # Raise the short rain strokes as a group.
    yield form(
        "霶",
        2,
        43463,
        "旁の頭は横二本、方の上は点",
        [*(shift(c, 0, 22) for c in t[:4]), *t[4:], q, h, shift(r, 0, 22), bar],
    )
    a, _, b, c, d, _u, h, r, x, y, j, p, l, f, g, w, z = original("靉", 43513)
    roof = [start(508, 588)] + p[3:16] + [END]
    left = [
        start(528, 777),
        line(524, 714),
        curve((526, 680), (512, 648), (503, 628)),
        line(515, 626),
        curve((535, 651), (569, 682), (587, 723)),
        curve((703, 739), (791, 750), (869, 777)),
        curve((894, 771), (913, 770), (923, 780)),
        line(855, 835),
        curve((791, 796), (709, 768), (582, 747)),
        END,
    ]
    yield form(
        "靉",
        2,
        43513,
        "愛の左を払い、右に二点",
        [
            a,
            b,
            c,
            shift(d, 109, 3),
            shift(d, 3, -19),
            h,
            r,
            x,
            y,
            j,
            roof,
            l,
            f,
            g,
            w,
            shift(z, -13, -12),
            left,
        ],
    )
    p, _, a, b = original("革", 43580)
    q = (
        p[:30]
        + [
            line(943, 568),
            curve((957, 568), (967, 574), (970, 584)),
            line(897, 650),
            line(851, 597),
            line(689, 597),
        ]
        + p[34:52]
        + [line(307, 597), line(48, 597), line(57, 568)]
        + p[56:]
    )
    yield form(
        "革",
        2,
        43580,
        "廿の下の横画を左右に通す",
        [q, window(372, 597, 625, 695), a, b],
    )
    p, a, b, c, d, t, *tail = original("鞾", 43715)
    both = (
        t[:64]
        + [
            line(649, 688),
            curve((661, 688), (669, 693), (671, 703)),
            line(624, 754),
            line(611, 734),
        ]
        + t[79:]
    )
    right = [start(682, 718), line(691, 688)] + t[64:78] + [END]
    q = p[:6] + [line(438, 417), line(446, 388)] + p[8:]
    inside = [
        start(556, 252),
        line(556, 388),
        line(607, 388),
        curve((618, 388), (623, 392), (626, 402)),
        line(581, 450),
        line(556, 417),
        line(556, 549),
        line(636, 549),
        line(636, 252),
        END,
    ]
    yield form(
        "鞾",
        2,
        43715,
        "華の草冠と中央の横画を左右に分ける",
        [q, inside, c, d, both, right, *tail],
    )
    a, p, h, r, k, t = original("韋", 43743)
    q = (
        t[:5]
        + [
            line(544, 357),
            line(544, 251),
            line(115, 251),
            line(123, 222),
            line(195, 222),
        ]
        + p[4:23]
        + [line(611, 357)]
        + t[5:]
    )
    yield form("韋", 3, 43743, "口の下につなぎ、下の横画を左に伸ばす", [a, q, h, r, k])


def pages(original):
    *t, _, p, h = original("頠", 43903)
    cap = [
        start(236, 699),
        line(361, 699),
        curve((352, 657), (347, 631), (337, 624)),
        curve((331, 618), (325, 617), (319, 617)),
        line(255, 621),
        line(254, 605),
        curve((296, 599), (307, 590), (310, 563)),
        line(194, 563),
        line(163, 576),
        curve((192, 609), (216, 649), (236, 699)),
        END,
    ]
    q = p[:14] + [curve((398, 568), (406, 591), (425, 692))] + p[15:]
    yield form("頠", 2, 43903, "危の左上をはねる", [*t, cap, q, h])
    a, b, p, h, *t = original("頲", 43929)
    left = (
        [start(90, 373), line(70, 369), curve((89, 287), (124, 201), (160, 155))]
        + p[9:12]
        + [
            curve((321, -64), (424, -72), (772, -72)),
            line(946, -72),
            curve((947, -46), (956, -27), (974, -21)),
            line(975, -7),
            line(767, -13),
            curve((432, -14), (313, -4), (206, 138)),
        ]
        + p[18:61]
        + [curve((139, 245), (107, 301), (90, 373)), END]
    )
    b = remap(b, lambda x, y: (x, round(52 + y * 0.63)))
    a = remap(a, lambda x, y: (x, round(55 + y * 0.63)))
    rising = (
        left[:16]
        + [
            line(398, 197),
            line(264, 172),
            line(300, 103),
            curve((314, 107), (322, 117), (327, 126)),
            line(576, 228),
            line(572, 243),
            line(456, 211),
        ]
        + left[24:]
    )
    yield form(
        "頲", 2, 43929, "廷の末を頁の下まで延ばす、右上がり", [a, b, rising, h, *t]
    )
    yield form("頲", 3, 43929, "廷の末を頁の下まで延ばす、横画", [a, b, left, h, *t])
    a, b, c, p, *t = original("顎", 43976)
    across = (
        p[:2]
        + [line(164, 320)]
        + p[3:20]
        + p[20:-1]
        + [line(250, 349), line(272, 432)]
        + a[2:-1]
        + [line(98, 462), line(105, 432), line(209, 432), line(189, 349), END]
    )
    yield form("顎", 2, 43976, "咢の折れを最初の横画から下ろす", [b, c, across, *t])
    a, b, h, p, _k, *t = original("顰", 44034)
    q = (
        p[:5]
        + [line(352, 134), line(311, 65)]
        + p[8:36]
        + [
            curve((302, 403), (351, 442), (394, 474)),
            curve((412, 469), (425, 474), (429, 482)),
            line(364, 516),
            line(316, 476),
        ]
        + p[40:]
    )
    eye = [start(349, 65), line(411, 134), line(535, 134), line(535, 65), END]
    dot = [
        start(364, 586),
        line(355, 569),
        curve((405, 550), (443, 520), (465, 489)),
        curve((523, 476), (542, 557), (364, 586)),
        END,
    ]
    yield form(
        "顰",
        2,
        44034,
        "歩の右に点を打ち、卑の下の払いを横画まで延ばす",
        [a, b, h, q, eye, *t, dot],
    )
    dot, _, _, _, _, p, *t = original("颶", 44127)
    q = p[:24] + p[32:]
    eye = (
        [
            start(601, 790),
            line(601, 345),
            line(612, 345),
            curve((636, 345), (658, 355), (658, 363)),
            line(658, 389),
            line(818, 389),
            line(818, 349),
            line(827, 349),
            curve((851, 349), (877, 360), (877, 369)),
        ]
        + p[25:30]
        + [END]
    )
    yield form(
        "颶",
        2,
        44127,
        "具の目の下を離す",
        [
            dot,
            q,
            eye,
            window(658, 418, 818, 507),
            window(658, 536, 818, 625),
            window(658, 654, 818, 740),
            *t,
        ],
    )
    a, b, c, d, e, p, h, *t = original("颾", 44148)
    q = (
        p[:8]
        + [
            line(814, 656),
            curve((853, 622), (889, 571), (907, 532)),
            curve((966, 504), (984, 608), (830, 672)),
            line(872, 742),
        ]
        + p[9:]
    )
    yield form("颾", 1, 44148, "蚤の右上に点を加える", [a, b, c, d, e, q, h, *t])
