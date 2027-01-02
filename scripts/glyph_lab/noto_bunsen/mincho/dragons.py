"""Forms of 鹿, 鼠, 齋, 龍 and 龜 in Japanese Noto Serif CJK."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, form, line, remap, shift, start, window
from .frog_forms import closed, sloping


def draw(original):
    yield from birds(original)
    yield from deer(original)
    yield from dark(original)
    yield from frogs(original)
    yield from mouse(original)
    yield from even(original)
    yield from dragons(original)
    yield from turtle(original)


def birds(original):
    *a, p, h, j, t = original("鵥", 46266)
    # Continue the left stroke of 判 to the upper-left corner of 鳥.
    q = (
        t[:5]
        + [
            line(285, 567),
            line(83, 551),
            line(115, 484),
            curve((130, 486), (138, 493), (143, 504)),
            line(277, 534),
            curve((256, 467), (184, 396), (60, 352)),
            line(71, 335),
            curve((118, 344), (172, 366), (218, 395)),
        ]
        + p[34:-1]
        + p[1:32]
        + [
            line(319, 424),
            curve((333, 461), (345, 503), (348, 548)),
            line(586, 603),
            line(583, 617),
            line(348, 574),
        ]
        + t[18:]
    )
    yield form("鵥", 2, 46266, "判の横画を斜めに上げ下を左払いに", [*a, q, h, j])
    a, b, c, d, _, p, j, k, _, m, t, u = original("鶡", 46365)
    left = (
        p[:9]
        + [
            line(97, 168),
            curve((97, 113), (112, 100), (177, 100)),
            line(294, 100),
            curve((324, 100), (341, 106), (346, 119)),
            line(300, 166),
            line(269, 129),
            line(178, 129),
            curve((158, 129), (153, 132), (153, 153)),
            line(153, 261),
            curve((171, 263), (181, 271), (184, 282)),
            line(121, 299),
            line(179, 366),
            line(425, 366),
        ]
        + p[15:]
    )
    cross = [
        start(306, 354),
        curve((294, 327), (278, 300), (255, 273)),
        line(186, 305),
        line(179, 292),
        line(233, 248),
        line(164, 184),
        line(175, 171),
        line(264, 218),
        line(321, 161),
        curve((354, 153), (382, 209), (291, 253)),
        line(342, 307),
        curve((362, 305), (372, 311), (375, 322)),
        END,
    ]
    bar = [
        start(49, 49),
        line(58, 21),
        line(301, 21),
        curve((314, 21), (325, 26), (328, 37)),
        line(272, 85),
        line(244, 49),
        END,
    ]
    yield form(
        "鶡",
        2,
        46365,
        "曷の中を交差させ、下に横画",
        [a, b, c, d, left, j, k, cross, bar, m, t, u],
    )
    p, *t = original("鷀", 62982, 1)
    both = p[:21] + [line(310, 720), line(260, 775), line(219, 729)] + p[22:]
    yield form("鷀", 4, 62982, "草冠の横画に二つの山を付ける", [both, *t])
    first = (
        [
            start(43, 651),
            line(51, 622),
            line(254, 622),
            curve((268, 622), (275, 628), (278, 639)),
            line(229, 697),
            line(187, 651),
        ]
        + shift(p[22:25], -28, 0)
        + [line(133, 651), END]
    )
    second = shift(first, 242, 0)
    yield form("鷀", 3, 62982, "草冠の左右を上に延ばして下で切る", [first, second, *t])


def deer(original):
    p, *t = original("麀", 46717)
    q = p[:2] + [line(305, 62)] + p[5:]
    yield form("麀", 2, 46717, "下の匕の払いを縦画で止める", [q, *t])
    _, p, *t = original("麁", 46721)
    q = p[:20] + [line(546, 625)] + p[21:]
    h = [
        start(471, 582),
        line(234, 582),
        line(182, 605),
        curve((221, 631), (295, 693), (330, 732)),
        line(565, 732),
        line(498, 668),
        line(466, 681),
        END,
    ]
    yield form("麁", 2, 46721, "初めの折れから縦画を下ろす", [q, h, *t])
    h = [
        start(455, 582),
        line(234, 582),
        line(182, 605),
        curve((221, 631), (295, 693), (330, 732)),
        line(565, 732),
        END,
    ]
    q = p[:19] + [line(494, 582)] + p[21:]
    yield form("麁", 3, 46721, "初めの折れを斜めに下ろす", [q, h, *t])
    a, p, *t = original("麎", 46764)
    q = (
        p[:53]
        + [
            line(119, 387),
            curve((119, 185), (93, 51), (28, -56)),
            line(41, -64),
            curve((143, 41), (181, 178), (181, 387)),
        ]
        + p[57:61]
        + shift(p[61:64], 0, -14)
        + p[64:79]
        + shift(p[79:82], 0, -14)
        + p[82:83]
        + [line(200, 416), line(228, 351)]
        + p[85:]
    )
    yield form("麎", 2, 46764, "鹿の左を辰と並べて長く払う", [a, q, *t])
    p, a, b, c, d, e, f, h, j, k, *t = original("麞", 46809)
    q = (
        p[:44]
        + [
            line(139, 401),
            curve((139, 212), (111, 71), (46, -53)),
            line(62, -64),
            curve((165, 41), (200, 207), (200, 408)),
            line(200, 594),
        ]
        + p[48:50]
        + [line(209, 486), line(243, 429), line(254, 446)]
        + p[53:71]
        + [line(243, 412), line(251, 382)]
        + p[73:]
    )
    q = [start(221, 317), line(229, 288)] + q[2:]
    k = k[:7] + [line(181, 36), line(189, 7)] + k[9:26] + [line(742, 276)] + k[27:]
    yield form(
        "麞", 2, 46809, "章の左を厂の中に入れる", [q, a, b, c, d, e, f, h, j, k, *t]
    )
    a, b, c, p, h, *t = original("麟", 62987, 2)
    q = (
        p[:9]
        + [line(723, 311), line(672, 58), line(690, 48), line(728, 56), line(738, 101)]
        + p[13:]
    )
    eye = [start(822, 129), line(743, 129), line(780, 296), line(822, 296), END]
    yield form("麟", 4, 62987, "舛の左下の縦画を斜めに延ばす", [a, b, c, q, eye, *t])


def dark(original):
    a, b, c, _, d, e, f, g, t, r, _, p, *_ = original("黴", 47014)
    q = (
        [
            start(297, 547),
            line(297, 283),
            line(307, 283),
            curve((332, 283), (352, 294), (352, 300)),
            line(352, 310),
            line(434, 310),
        ]
        + p[6:10]
        + [
            line(434, 162),
            line(238, 146),
            line(270, 86),
            curve((287, 87), (296, 97), (300, 107)),
            line(679, 184),
            line(676, 201),
            line(492, 168),
        ]
        + p[18:22]
        + [
            line(563, 244),
            line(492, 244),
            line(492, 310),
            line(574, 310),
            line(574, 283),
            line(583, 283),
            curve((602, 283), (631, 297), (631, 302)),
            line(631, 510),
            curve((649, 513), (660, 518), (666, 528)),
            line(600, 580),
            line(572, 547),
            line(357, 547),
            line(297, 575),
            END,
        ]
    )
    yield form(
        "黴",
        2,
        47014,
        "山の下を田にし黒の下を右上がりに",
        [
            a,
            b,
            c,
            d,
            e,
            f,
            g,
            t,
            r,
            q,
            window(352, 339, 434, 414),
            window(492, 339, 574, 414),
            window(352, 443, 434, 518),
            window(492, 443, 574, 518),
        ],
    )
    _, _, _, p = original("黹", 47028)
    q = folded_head(p)
    left = [
        start(330, 363),
        curve((319, 294), (290, 156), (251, 76)),
        line(266, 65),
        curve((318, 127), (363, 230), (397, 313)),
        curve((414, 315), (425, 322), (429, 335)),
        END,
    ]
    right = [
        start(589, 342),
        line(578, 333),
        curve((622, 270), (672, 173), (681, 93)),
        curve((748, 39), (815, 214), (589, 342)),
        END,
    ]
    yield form("黹", 3, 47028, "上を二つの折れに、中を八に", [q, left, right])


def folded_head(p):
    """The two outward folds in the crown of 黹."""
    q = (
        p[:42]
        + [
            line(621, 631),
            line(621, 680),
            line(724, 680),
            line(724, 661),
            line(740, 661),
            curve((757, 661), (785, 673), (785, 684)),
            line(785, 798),
            curve((800, 801), (813, 808), (816, 821)),
            line(724, 832),
            line(724, 709),
            line(621, 709),
        ]
        + p[48:]
    )
    q = q[:-2] + [
        line(376, 709),
        line(274, 709),
        line(274, 797),
        curve((290, 800), (302, 809), (304, 819)),
        line(211, 830),
        line(211, 662),
        line(223, 662),
        curve((249, 662), (274, 673), (274, 681)),
        line(376, 681),
        line(376, 631),
        END,
    ]
    return q


def frogs(original):
    p, a, b, c, d, e, _ = original("黽", 47041)
    q, mid = closed(sloping(p))
    yield form(
        "黽",
        2,
        47041,
        "下の左の横画を傾け、右の縦画を底まで通す",
        [q, mid, a, b, c, d, e],
    )
    p, m, *t = original("鼅", 47058)
    top = p[:22] + [curve((141, 461), (236, 502), (303, 568))] + p[68:]
    low = (
        [start(164, 429)]
        + p[23:64]
        + [line(760, 424), line(233, 424), line(164, 453), END]
    )
    yield form("鼅", 1, 47058, "知と黽の左上を切り離す", [top, low, m, *t])
    a, b, p, *t = original("鼇", 47061)
    q = p[:15] + [line(602, -13)] + p[22:]
    mid = [
        start(450, 28),
        line(450, 382),
        line(541, 382),
        line(541, -13),
        line(513, -13),
        curve((470, -13), (450, -6), (450, 28)),
        END,
    ]
    yield form("鼇", 3, 47061, "右の縦画を底まで通す", [a, b, q, mid, *t])


def mouse(original):
    a, b, c, d, e, f, g, p, h, _ = original("鼥", 47122)
    tail = [
        start(368, 428),
        curve((370, 52), (442, -62), (781, -62)),
        line(901, -62),
        curve((949, -62), (973, -52), (973, -36)),
        curve((973, -20), (951, -15), (947, -6)),
        line(948, 69),
        line(936, 69),
        curve((921, 12), (907, -4), (872, -4)),
        line(799, -4),
        curve((519, -4), (417, 47), (421, 393)),
        curve((440, 398), (450, 405), (453, 416)),
        END,
    ]
    q = (
        p[:10]
        + [
            curve((585, 340), (575, 178), (500, 99)),
            line(515, 87),
            curve((580, 113), (617, 255), (635, 421)),
            curve((659, 332), (680, 263), (706, 219)),
            curve((661, 142), (622, 94), (570, 60)),
            line(580, 47),
            curve((656, 84), (710, 141), (738, 184)),
            curve((774, 133), (836, 79), (910, 46)),
            curve((916, 66), (939, 84), (963, 88)),
            line(964, 97),
            curve((884, 125), (819, 170), (766, 227)),
            curve((817, 301), (848, 401), (882, 471)),
            curve((897, 469), (912, 477), (917, 488)),
            line(827, 520),
            curve((816, 433), (778, 333), (735, 265)),
            curve((696, 319), (659, 416), (640, 504)),
            line(651, 585),
        ]
        + p[38:]
    )
    yield form(
        "鼥",
        1,
        47122,
        "鼠の右を長く引き、犮の上に点を置く",
        [a, b, c, d, shift(e, 10, 0), shift(f, 10, 0), g, tail, q, h],
    )
    _, b, _, c, d, e, f, h, j, k, l, r = original("鼨", 47129)
    last = [
        start(571, 99),
        line(609, 40),
        curve((624, 43), (630, 49), (631, 61)),
        line(893, 169),
        line(887, 183),
        END,
    ]
    yield form(
        "鼨",
        1,
        47129,
        "鼠の右を長く引き、冬の末を上げる、鼥 cid47122",
        [shift(b, 0, 12), c, d, e, f, h, j, k, l, r, shift(tail, 34, 0), last],
    )
    p, a, b, h = original("鼮", 47146)
    q = (
        [start(504, 41), line(518, 35), line(578, 94)]
        + [
            curve((624, 5), (751, 24), (854, 24)),
            line(919, 24),
            curve((924, 47), (936, 61), (955, 65)),
            line(955, 77),
            line(842, 76),
            curve((697, 74), (610, 90), (574, 116)),
        ]
        + p[13:60]
        + [curve((511, 81), (507, 67), (504, 41)), END]
    )
    q = remap(q, lambda x, y: (x, round(94 + y * 0.79) if y < 425 else y))
    yield form(
        "鼮",
        1,
        47146,
        "鼠の右払いを廷の下に延ばす、鼥 cid47122",
        [a, b, h, q, shift(tail, -19, -7)],
    )
    a, b, c, *t = original("鼺", 47179)
    p = t[13]
    leg = (
        p[:21]
        + [
            curve((381, -15), (538, -67), (819, -67)),
            line(916, -67),
            curve((961, -67), (973, -54), (973, -39)),
            line(955, -19),
            line(950, 63),
            line(938, 63),
            curve((928, 14), (918, -12), (898, -12)),
            line(816, -12),
            curve((529, -12), (399, 0), (406, 399)),
        ]
        + p[29:]
    )
    t[7] = t[7][:10] + [curve((697, 339), (706, 345), (707, 352))] + t[7][11:]

    def raised(path):
        return remap(path, lambda x, y: (x, round(145 + y * 0.59)))

    yield form(
        "鼺",
        2,
        47179,
        "鼠の払いを三つの田の下に延ばす",
        [a, b, c, *t[:2], *(raised(r) for r in t[2:12]), t[12], leg, *t[14:]],
    )


def even(original):
    a, b, h, m, w, r, _, t = original("齋", 62998, 1)
    m = remap(m, lambda x, y: (x, y - 10 if y > 675 else y))
    left = t[:5] + [line(261, 350)] + t[20:]
    right = [start(754, 385)] + t[11:17] + [END]
    bar = [
        start(325, 308),
        line(333, 279),
        line(653, 279),
        curve((665, 279), (674, 285), (677, 295)),
        line(614, 348),
        line(580, 308),
        END,
    ]
    arm = [
        line(686, 208),
        curve((699, 208), (709, 213), (712, 225)),
        line(641, 278),
        line(601, 237),
        line(292, 237),
        line(301, 208),
        END,
    ]
    hook = [
        start(467, 208),
        line(467, 17),
        curve((467, 4), (460, 0), (445, 0)),
        line(367, 6),
        line(367, -12),
        curve((427, -19), (446, -39), (451, -78)),
        curve((514, -70), (528, -46), (528, 8)),
        line(528, 208),
    ] + arm
    bottom = [a, b, left, right, bar, hook]
    yield form(
        "齋", 4, 62998, "中段を刀・了・氏に、下は小のはね", [h, m, w, r, *bottom]
    )
    plain = (
        [
            start(638, 637),
            line(638, 380),
            line(650, 380),
            curve((670, 380), (697, 391), (697, 401)),
            line(697, 588),
            line(774, 600),
        ]
        + r[4:13]
        + [END]
    )
    yield form("齋", 3, 62998, "中段の氏の左下を縦画で止める", [h, m, plain, *bottom])
    _, _, p, _, _, k, j = original("齋", 47210)
    post = [start(467, 208)] + t[6:10] + arm
    yield form(
        "齋",
        6,
        47210,
        "示の両側を離し下を縦画に、齋 cid62998",
        [p, k, j, a, b, left, right, bar, post],
    )
    moon = [
        start(229, 698),
        curve((204, 622), (127, 525), (45, 469)),
        line(55, 456),
        line(161, 520),
        curve((195, 491), (217, 466), (227, 437)),
        curve((178, 392), (120, 359), (50, 327)),
        line(59, 310),
        curve((206, 352), (337, 453), (390, 579)),
        curve((410, 581), (422, 586), (427, 596)),
        line(357, 649),
        line(328, 617),
        line(247, 617),
        line(283, 654),
        curve((300, 652), (315, 658), (319, 669)),
        END,
    ]
    eye = [
        start(181, 539),
        line(225, 589),
        line(329, 589),
        line(254, 473),
        curve((240, 499), (209, 535), (181, 539)),
        END,
    ]
    mid = m[:15] + [line(370, 676), line(379, 647)] + m[36:]
    base = (
        [start(197, 351)]
        + t[1:5]
        + [line(467, 208)]
        + hook[1:8]
        + t[10:19]
        + [line(261, 328), END]
    )
    yield form(
        "齋",
        5,
        62998,
        "刀を夕に、中に了、下の示の横をつなぐ",
        [a, b, h, mid, w, r, moon, eye, base, window(261, 237, 754, 305)],
    )


def dragons(original):
    a, b, p, h, j, k = original("龍", 47367)
    q = p[:13] + shift(p[13:19], 0, 55) + shift(p[19:25], 0, 82) + p[31:]
    yield form("龍", 6, 47367, "右下の横画を二本に", [a, b, q, h, j, k])
    *t, p = original("龍", 63002, 2)
    q = (
        [start(549, 791)]
        + p[1:36]
        + [
            line(886, 753),
            curve((909, 758), (923, 766), (929, 777)),
            line(847, 840),
            line(814, 791),
            line(617, 791),
            line(549, 818),
            END,
        ]
    )
    yield form(
        "龍", 14, 63002, "左上は二横、右上は口に", [*t, q, window(612, 460, 823, 762)]
    )
    p, h, a, b, j, k, l = original("龑", 47377)
    q = (
        p[:24]
        + [
            line(489, 741),
            curve((501, 741), (510, 747), (514, 757)),
            line(456, 794),
            line(421, 770),
            line(68, 770),
        ]
        + p[34:]
    )
    bar = [
        start(113, 835),
        line(120, 806),
        line(412, 806),
        curve((422, 806), (432, 812), (434, 822)),
        line(369, 866),
        line(336, 835),
        END,
    ]
    yield form("龑", 2, 47377, "龍の左上を二横に", [q, h, a, b, j, k, l, bar])
    a, b, p, *tail = original("龓", 47383)
    q = p[:3] + p[7:]
    bar = [
        start(396, 807),
        line(404, 778),
        line(599, 778),
        curve((615, 778), (624, 783), (628, 794)),
        line(564, 849),
        line(530, 807),
        END,
    ]
    yield form("龓", 1, 47383, "龍の立の上を二横に", [a, b, q, *tail, bar])
    a, p, c, *tail = original("龘", 47395)
    # Remove the three initial dots. The small forms retain their own terminals.
    top = [
        start(109, 816),
        line(117, 788),
        line(344, 788),
        curve((358, 788), (370, 793), (372, 803)),
        line(311, 849),
        line(275, 816),
        END,
    ]
    bar = [
        start(65, 378),
        line(73, 351),
        line(224, 351),
        curve((239, 351), (247, 356), (250, 366)),
        line(198, 387),
        line(165, 378),
        END,
    ]
    q = (
        p[:1]
        + [line(410, 768)]
        + p[7:16]
        + [line(132, 397), curve((149, 397), (179, 406), (179, 417))]
        + p[86:]
    )
    small = [start(65, 331)] + p[19:23] + p[24:83] + [END]
    right = a[:2] + a[6:]
    tail[18] = tail[18][:4] + [END]
    yield form(
        "龘",
        1,
        47395,
        "三つの龍の左上を二横に",
        [q, right, small, c, top, bar, shift(bar, 425, -2), *tail],
    )


def turtle(original):
    a, p, h, j, k, u, v, w = original("龜", 47400)
    # A short diagonal or a full hooked top. The first left crossbar
    # is lower than the top edge of the box with a diagonal cross.
    short = (
        p[:25]
        + [
            line(510, 672),
            line(599, 786),
            curve((626, 789), (637, 796), (640, 810)),
            line(541, 843),
            curve((530, 798), (501, 713), (481, 672)),
            line(246, 672),
            line(180, 703),
        ]
        + p[37:]
    )

    def tall(t):
        return (
            t[:11]
            + [
                line(884, 396),
                curve((903, 400), (916, 408), (921, 417)),
                line(851, 472),
                line(812, 437),
                line(600, 437),
            ]
            + t[16:]
        )

    box = window(600, 135, 821, 408)
    yield form(
        "龜",
        2,
        47400,
        "首を長くし、右の囲みを上に広げる",
        [a, tall(p), box, j, k, u, v, w],
    )
    mid = [
        start(455, 25),
        line(455, 643),
        line(542, 643),
        line(542, -4),
        line(519, -4),
        curve((474, -4), (455, 6), (455, 25)),
        END,
    ]

    # Bring the right upright down to the curved foot.
    def release(t):
        return [start(600, -4)] + t[6:-3] + [line(600, -4), END]

    yield form(
        "龜",
        5,
        47400,
        "長い首、中央の二横を離し、右の縦を底まで通す",
        [a, release(tall(p)), box, mid, u, v, w],
    )
    yield form(
        "龜",
        3,
        47400,
        "短い首、中央の二横を離し、右の縦を底まで通す",
        [a, release(tall(short)), box, mid, u, w],
    )
    bottom = [
        start(455, 25),
        line(455, 105),
        line(542, 105),
        line(542, -4),
        line(519, -4),
        curve((474, -4), (455, 6), (455, 25)),
        END,
    ]
    yield form(
        "龜",
        4,
        47400,
        "短い首、中央の二横をつなぎ、右の縦を底まで通す",
        [a, release(tall(short)), box, j, k, u, w, bottom],
    )
    head = [
        start(467, 25),
        line(467, 480),
        line(242, 480),
        line(242, 451),
        line(233, 451),
        curve((211, 451), (180, 461), (180, 470)),
        line(180, 632),
        line(55, 565),
        line(44, 578),
        curve((153, 652), (263, 760), (323, 843)),
        line(428, 820),
        curve((424, 809), (408, 805), (385, 804)),
        line(354, 771),
        line(555, 771),
        line(595, 812),
        line(668, 744),
        curve((662, 737), (649, 735), (629, 735)),
        line(530, 672),
        line(768, 672),
        line(803, 709),
        line(879, 652),
        curve((874, 641), (862, 636), (840, 633)),
        line(840, 463),
        curve((840, 453), (811, 442), (789, 442)),
        line(778, 442),
        line(778, 480),
        line(530, 480),
        line(530, 24),
        curve((530, 3), (546, -4), (589, -4)),
        line(831, -4),
    ] + [
        curve((879, -4), (896, 8), (910, 61)),
        line(922, 61),
        line(926, 3),
        curve((949, -3), (960, -12), (961, -19)),
        curve((953, -49), (908, -55), (824, -55)),
        line(534, -55),
        curve((486, -55), (467, -39), (467, 25)),
        END,
    ]
    top1 = [
        start(90, 406),
        line(98, 377),
        line(310, 377),
        line(310, 338),
        line(47, 338),
        line(55, 309),
        line(310, 309),
        line(310, 269),
        line(99, 269),
        line(107, 240),
        line(310, 240),
        line(310, 224),
        line(321, 224),
        curve((341, 224), (368, 234), (368, 244)),
        line(368, 364),
        curve((382, 368), (395, 375), (398, 384)),
        line(337, 439),
        line(303, 406),
        END,
    ]
    side = [
        start(592, 379),
        line(592, 44),
        line(602, 44),
        curve((625, 44), (650, 53), (650, 62)),
        line(650, 91),
        line(856, 91),
        line(856, 55),
        line(866, 55),
        curve((886, 55), (914, 68), (914, 76)),
        line(914, 344),
        curve((932, 347), (944, 352), (948, 361)),
        line(884, 420),
        line(848, 379),
        line(657, 379),
        line(592, 410),
        END,
    ]
    yield form(
        "龜",
        9,
        47400,
        "頭を横長の口に、左側の三横を二組独立させる",
        [
            list(reversedContour(head)),
            v,
            window(242, 509, 778, 643),
            top1,
            shift(top1, 0, -214),
            side,
            window(650, 120, 856, 350),
            remap(a, lambda x, y: (round(751 + (x - 711) * 0.869), y - 18)),
        ],
    )
    p, h, _, _, _, _, _, _, m, n = original("龝", 47403)
    q = (
        p[:9]
        + [
            line(558, 423),
            line(414, 423),
            line(349, 448),
            line(349, 70),
            line(360, 70),
            curve((384, 70), (405, 80), (405, 89)),
            line(405, 111),
            line(558, 111),
        ]
        + p[79:]
    )
    # The right-hand component has a three-storey box instead of two groups of horizontals.
    left = [start(325, 384)] + p[20:47] + [line(325, 356), END]
    mid = [
        start(614, 21),
        line(614, 632),
        line(680, 632),
        line(680, -11),
        line(667, -11),
        curve((623, -11), (614, -2), (614, 21)),
        END,
    ]
    yield form(
        "龝",
        5,
        47403,
        "龜の左を縦の目にし、中央の縦画二本を離す、龜 cid47400",
        [
            q,
            h,
            left,
            m,
            n,
            mid,
            window(405, 140, 558, 218),
            window(405, 247, 558, 312),
            window(405, 341, 558, 394),
            window(734, 123, 878, 410),
            remap(a, lambda x, y: (round(803 + (x - 711) * 0.63), y + 16)),
        ],
    )
