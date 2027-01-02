"""Variant forms for 食, 骨, 髟, 鬮, 鬼 and 魚 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import fit


def draw(original):
    yield from nourish(original)
    yield from feast(original)
    yield from bone(original)
    yield from fish(original)


def nourish(original):
    p, h, k, j = original("養", 44313)

    # The centre falls through the three crossbars.
    def slant(p):
        return (
            p[:2]
            + [
                line(521, 709),
                line(543, 799),
                curve((566, 803), (577, 811), (581, 825)),
                line(482, 842),
                line(455, 709),
            ]
            + p[2:9]
            + [line(447, 680), line(422, 604)]
            + p[11:13]
            + [line(411, 574), line(376, 496)]
            + p[15:17]
            + [
                line(361, 467),
                curve((260, 329), (161, 269), (30, 225)),
                line(39, 205),
                curve((119, 220), (195, 258), (255, 295)),
            ]
            + p[21:53]
            + [
                line(678, 496),
                line(632, 570),
                line(613, 565),
                line(638, 496),
                line(442, 496),
                line(480, 574),
            ]
            + p[55:59]
            + [line(490, 604), line(513, 680)]
            + p[61:]
        )

    q = slant(p)
    middle = h[:4] + [line(424, 467)] + h[5:]
    yield form("養", 3, 44313, "羊の中央を上から払い、食の頭は縦画", [q, middle, k, j])
    bar, t, u, v = original("養", 62940, 1)
    # Match the height of the roof before inserting the detached horizontal.
    crown = t[43:48] + [
        line(332, 376),
        curve((368, 408), (395, 443), (424, 467)),
        line(648, 467),
        curve((682, 392), (803, 305), (920, 242)),
    ]
    q = q[:25] + [curve((119, 220), (205, 258), (275, 306))] + t[21:43] + crown + q[51:]
    yield form(
        "養",
        5,
        62940,
        "羊の中央を上から払い、食の頭は横画、養 cid44313",
        [q, remap(bar, lambda x, y: (round(490 + (x - 490) * 0.73), y - 14)), u, v],
    )

    a, _, *rest = original("餔", 44336)
    p = rest[-2]
    q = (
        p[:1]
        + [
            line(114, 2),
            line(44, -8),
            line(81, -77),
            curve((96, -74), (105, -67), (109, -55)),
            line(327, 31),
            curve((337, 2), (348, -30), (353, -55)),
            curve((403, -107), (476, 12), (256, 180)),
            line(243, 171),
            curve((266, 135), (299, 92), (317, 52)),
            line(176, 13),
        ]
        + p[16:25]
        + [
            line(259, 513),
            line(259, 613),
            curve((274, 616), (285, 624), (289, 633)),
            line(202, 647),
            line(202, 513),
        ]
        + p[25:]
    )
    yield form(
        "餔", 2, 44336, "食の上に縦画、下に右点を置く", [a, *rest[:-2], q, rest[-1]]
    )

    a, b, _, c, k, j, p, h, u = original("餮", 44409)
    q = (
        p[:11]
        + [
            line(517, 326),
            line(517, 411),
            curve((536, 413), (549, 422), (551, 433)),
            line(459, 446),
            line(459, 326),
        ]
        + p[11:]
    )
    yield form("餮", 2, 44409, "食の頭を縦画に", [a, b, c, k, j, q, h, u])
    a, p, *t = original("饑", 44508)
    q = (
        p[:12]
        + [line(512, 242), line(512, 286)]
        + p[14:55]
        + [
            line(512, 315),
            line(512, 354),
            curve((523, 356), (535, 361), (536, 374)),
            line(449, 388),
            line(449, 315),
            line(375, 315),
            line(382, 286),
            line(449, 286),
            line(449, 241),
        ]
        + p[58:]
    )
    yield form("饑", 3, 44508, "幾の下の左払いを横画の上から始める", [a, q, *t])
    _, a, b, p, h, *tail = original("饕", 44521)
    q = (
        p[:3]
        + [
            line(526, 287),
            line(526, 350),
            curve((542, 352), (553, 357), (557, 368)),
            line(469, 381),
            line(469, 287),
        ]
        + p[3:]
    )
    yield form("饕", 2, 44521, "食の頭を縦画に", [a, b, q, h, *tail])


def feast(original):
    bar, low, k, h, right, ear, j, m, _, p, d = original("饗", 62948, 2)
    q = (
        [start(370, 812)]
        + p[4:20]
        + [
            line(370, 490),
            line(313, 475),
            line(349, 418),
            line(377, 440),
            line(573, 515),
            curve((591, 486), (604, 447), (625, 435)),
            curve((681, 422), (691, 523), (524, 593)),
            line(512, 584),
            line(559, 535),
            line(427, 504),
            line(427, 616),
            line(584, 616),
            line(584, 594),
            line(594, 594),
        ]
        + p[33:38]
        + [line(427, 774), END]
    )
    yield form(
        "饗",
        9,
        62948,
        "郷の中を良に作り、食の下を点に",
        [bar, low, k, h, right, ear, j, m, q, d],
    )
    bar2, j2, m2, p, u, k2, h2, b, c, ear2, d2 = original("饗", 62949, 3)
    q = (
        p[:27]
        + [curve((110, 250), (180, 269), (268, 302)), line(268, 7)]
        + low[-2:-1]
        + low[1:14]
        + p[44:]
    )
    adjusted = [
        start(508, 416),
        curve((543, 381), (599, 350), (667, 316)),
        line(644, 283),
        line(342, 283),
        line(296, 307),
        curve((360, 329), (467, 384), (508, 416)),
        END,
    ]
    yield form(
        "饗",
        6,
        62949,
        "郷の中は皀、食は横画と点、饗 cid62948",
        [
            remap(bar2, lambda x, y: (round(490 + (x - 490) * 0.8), y - 6)),
            j2,
            m2,
            q,
            adjusted,
            k,
            h,
            right,
            ear2,
            d2,
        ],
    )

    def stem(u):
        return (
            u[:3]
            + [
                line(522, 278),
                line(522, 329),
                curve((540, 332), (551, 338), (555, 350)),
                line(466, 360),
                line(466, 278),
            ]
            + u[3:]
        )

    yield form(
        "饗",
        7,
        62949,
        "郷の中は皀、食の頭は縦画",
        [j2, m2, p, stem(u), k2, h2, b, c, ear2, d2],
    )
    _, p, *tail = original("饗", 44527)
    q = (
        p[:6]
        + [
            line(521, 271),
            line(521, 321),
            curve((541, 324), (552, 330), (555, 341)),
            line(464, 351),
            line(464, 271),
        ]
        + p[6:]
    )
    yield form("饗", 8, 44527, "郷の中は白と二横、食の頭は縦画", [q, *tail])
    a, h, b, k, p, j, r, m, n, u, l, c, d = original("饜", 44540)
    r = (
        r[:1]
        + [
            line(115, 511),
            curve((115, 298), (104, 153), (35, 14)),
            line(48, 5),
            curve((149, 132), (176, 275), (176, 507)),
        ]
        + r[5:]
    )
    p = (
        p[:12]
        + [
            curve((367, 275), (245, 212), (161, 186)),
            line(167, 167),
            curve((191, 171), (227, 185), (259, 196)),
        ]
        + p[15:]
    )
    q = (
        p[:23]
        + [
            line(704, 51),
            line(704, 41),
            line(714, 41),
            curve((736, 41), (759, 48), (759, 52)),
        ]
        + p[32:]
    )
    end = remap(right, lambda x, y: (x + 30, round(y * 0.81) - 28))
    yield form(
        "饜",
        3,
        44540,
        "厭の左下は二横、食の下を点に、饗 cid62948",
        [a, h, b, q, j, r, m, n, u, l, c, d, end],
    )
    q = p[:44] + [line(502, 576), line(473, 551), line(274, 551), line(210, 578), END]
    head = (
        [
            start(227, 724),
            line(227, 579),
            line(238, 579),
            curve((256, 579), (284, 586), (284, 594)),
            line(284, 604),
            line(455, 604),
            line(455, 584),
            line(464, 584),
            curve((484, 584), (513, 591), (513, 602)),
        ]
        + p[46:52]
        + [END]
    )
    yield form(
        "饜",
        2,
        44540,
        "厭の左上を口に、食の下を払う",
        [a, h, b, k, q, j, r, head, window(284, 634, 455, 695), l, c, d],
    )


def bone(original):
    a, b, c, _, p, _ = original("骨", 45051)
    arm = [
        start(483, 750),
        curve((478, 688), (421, 595), (342, 553)),
        line(351, 540),
        curve((411, 563), (467, 604), (501, 648)),
        curve((553, 627), (596, 583), (621, 547)),
        curve((682, 531), (692, 624), (511, 661)),
        line(545, 710),
        curve((566, 712), (575, 720), (579, 729)),
        END,
    ]
    yield form(
        "骨", 2, 45051, "冂の中を人に", [a, b, c, p, window(322, 528, 676, 763), arm]
    )
    crown = (
        p[:16]
        + [
            line(666, 792),
            line(551, 792),
            line(558, 806),
            curve((576, 809), (586, 813), (590, 828)),
            line(493, 846),
            line(484, 792),
        ]
        + p[17:]
    )
    shape = (
        [start(322, 529), line(322, 763), line(478, 763)]
        + arm[1:6]
        + [line(544, 763), line(676, 763), line(676, 528), END]
    )
    yield form("骨", 3, 45051, "人の左払いを冂の上から起こす", [a, b, c, crown, shape])
    a, _, _, _, _, b, c, d, p, t, *tail = original("鬛", 45339)

    def legs(x, base, y):
        return [
            line(x, y),
            line(x + 146, y),
            curve((x + 161, y), (x + 168, y + 6), (x + 171, y + 15)),
            line(x + 109, y + 62),
            line(x + 78, y + 29),
            line(x, y + 29),
            line(x, y + 81),
            line(x + 146, y + 81),
            curve((x + 161, y + 81), (x + 168, y + 87), (x + 171, y + 96)),
            line(x + 109, y + 143),
            line(x + 78, y + 110),
            line(x, y + 110),
            line(x, base),
        ]

    yield form(
        "鬛",
        2,
        45339,
        "下の二組の点を横画に",
        [
            a,
            b,
            c,
            d,
            p[:14] + legs(247, 215, 52) + p[15:],
            t[:6] + legs(538, 215, 52) + t[7:],
            *tail,
        ],
    )
    a, b, c, d, r, p, *tail = original("鬣", 45355)
    first = (
        p[:18]
        + p[30:54]
        + [line(536, 512)]
        + p[55:64]
        + [curve((474, 468), (503, 523), (427, 573))]
        + p[65:]
    )
    tail[0] = tail[0][:4] + [line(287, 244)] + tail[0][5:]
    second = r[:6] + r[18:]
    dots = original("鬛", 45339)[1:5]
    yield form(
        "鬣",
        2,
        45355,
        "下の二組の横画を点に、鬛 cid45339",
        [a, b, c, d, first, second, *tail, *(shift(t, 0, -42) for t in dots)],
    )
    a, b, h, p, t, u, v, w, m, n = original("鬮", 45376)
    # The foot joins both uprights. In two forms only the lower two
    # horizontal strokes cross the gap, in one the bar under 田 crosses it.
    foot = p[82:]
    body = p[:17] + [line(579, -11)] + p[24:43]
    gap = window(472, -11, 529, 60)
    (cross,) = fit([h[:12] + [END]], 591, 117, 710, 270)
    box = window(579, 105, 722, 286)
    yield form(
        "鬮",
        5,
        45376,
        "龜の頭は長い。中央は横画二本、右の縦画は底に届き、右の囲みを上げる",
        [a, b, box, cross, body + p[43:], t, u, v, w, m, n, gap],
    )
    right = (
        body
        + [
            line(545, 476),
            curve((576, 490), (589, 508), (623, 514)),
            line(559, 574),
            line(529, 545),
            line(391, 545),
            line(406, 563),
            curve((426, 564), (439, 571), (446, 578)),
        ]
        + p[51:79]
        + [line(309, 476), line(264, 504)]
        + foot
    )
    yield form(
        "鬮",
        4,
        45376,
        "龜の頭は短い。田の下だけ横画を通し、右の縦画は底に届く",
        [
            a,
            b,
            box,
            cross,
            right,
            window(472, 398, 529, 446),
            window(472, -11, 529, 369),
            t,
            window(315, 398, 422, 446),
            w,
            [start(351, 476), line(389, 516), line(511, 516), line(468, 476), END],
        ],
    )
    top = (
        p[43:49]
        + [line(412, 570), curve((438, 571), (444, 574), (446, 578))]
        + p[51:79]
        + [
            line(306, 501),
            line(326, 493),
            line(367, 517),
            line(509, 517),
            line(476, 476),
            line(328, 476),
            line(264, 497),
        ]
    )
    yield form(
        "鬮",
        3,
        45376,
        "龜の左払いは短く下を離す。田の下と中央を空け、右の縦画は底に届く",
        [a, b, box, cross, body + top + foot, t, v, w, window(472, -11, 529, 446)],
    )

    def squeeze(path):
        return remap(path, lambda x, y: (x, round(y * 0.86) + 1))

    long = (
        body[:18]
        + [line(579, 60), line(722, 60)]
        + squeeze(p[26:33])
        + [line(579, 276)]
        + p[34:96]
        + [line(218, 276), line(227, 246)]
        + p[98:118]
        + [line(216, 90), line(225, 60)]
        + p[120:]
    )
    yield form(
        "鬮",
        6,
        45376,
        "龜の頭は長い。中央の横画二本は右の囲みまで同じ高さにし、右の縦画は底に届く",
        [a, b, window(579, 90, 722, 246), squeeze(cross), long, t, u, v, w, m, n, gap],
    )
    p, *rest = original("鬼", 45410)
    yield form(
        "鬼",
        2,
        45410,
        "鬼の頭の斜画を省く",
        [[start(752, 715)] + p[2:33] + [END], *rest],
    )
    _, p, h, *tail = original("魃", 45427)
    q = (
        [start(624, 723)]
        + p[1:8]
        + [curve((686, 444), (701, 359), (722, 313))]
        + p[9:17]
        + [
            curve((879, 529), (891, 536), (898, 546)),
            line(830, 602),
            line(798, 567),
            line(694, 567),
            line(686, 616),
        ]
        + p[22:27]
        + [
            line(696, 735),
            curve((769, 746), (858, 768), (906, 783)),
            curve((935, 777), (945, 777), (957, 788)),
            line(880, 847),
            curve((779, 800), (625, 759), (492, 730)),
            line(496, 710),
            END,
        ]
    )
    inside = [
        start(691, 537),
        line(797, 537),
        curve((784, 454), (768, 395), (746, 354)),
        curve((726, 392), (703, 463), (691, 537)),
        END,
    ]
    yield form("魃", 2, 45427, "犮の頭を左払い、下を又に", [q, inside, h, *tail])


def fish(original):
    def foot(dot):
        q = [
            start(248, 192),
            line(241, 108),
            line(48, 108),
            line(57, 79),
            line(235, 79),
            curve((207, 8), (142, -31), (40, -66)),
            line(48, -81),
            curve((162, -58), (242, -28), (284, 53)),
        ]
        if dot:
            q += [
                curve((338, 22), (393, -27), (423, -71)),
                curve((491, -88), (513, 4), (290, 69)),
            ]
        else:
            q += [
                curve((323, 2), (381, -51), (445, -78)),
                curve((452, -56), (470, -42), (493, -37)),
                line(493, -26),
                curve((404, -15), (331, 23), (296, 79)),
            ]
        return q + [
            line(493, 79),
            curve((503, 79), (512, 86), (515, 95)),
            line(445, 153),
            line(406, 108),
            line(303, 108),
            line(310, 159),
            curve((331, 162), (344, 171), (348, 183)),
            END,
        ]

    _, _, _, _, a, b, c, p, h, k, _, _ = original("鮎", 45569)
    q = (
        p[:7]
        + [
            line(166, 383),
            line(257, 383),
            line(257, 229),
            line(268, 229),
            curve((287, 229), (312, 238), (312, 247)),
            line(312, 383),
            line(413, 383),
        ]
        + p[9:]
    )
    yield form(
        "鮎",
        3,
        45569,
        "魚の田の下を開き、四点を払いと点に",
        [a, b, c, q, h, k, foot(True)],
    )
    a, b, c, d, h, p, *tail = original("鮠", 45591)
    q = p[:19] + [curve((783, 588), (803, 611), (823, 704))] + p[20:]
    cap = [
        start(748, 712),
        curve((737, 654), (733, 640), (719, 640)),
        line(675, 643),
        line(675, 627),
        curve((692, 622), (693, 608), (683, 580)),
    ] + h[2:]
    yield form("鮠", 2, 45591, "危の初めの折れをはねる", [a, b, c, d, cap, q, *tail])
    a, b, c, d, h, *t = original("鮬", 45607)
    p = t.pop()
    q = (
        p[:-1]
        + [line(638, 358), line(669, 456)]
        + h[2:-1]
        + [line(552, 486), line(560, 456), line(609, 456), line(578, 358), END]
    )
    yield form("鮬", 2, 45607, "夸の下の折れを横画から下ろす", [a, b, c, d, q, *t])
    _, _, _, _, *t = original("鮱", 45613)
    for v, caption in [(2, "点"), (3, "払い")]:
        leg = remap(foot(v == 2), lambda x, y: (round(x * 0.83 + 13), y))
        yield form("鮱", v, 45613, "魚の下を" + caption + "に", [*t, leg])
    a, b, c, d, e, p, h, k, j, _, *tail = original("鰌", 45757)
    q = (
        p[:15]
        + [
            line(787, 569),
            curve((799, 569), (806, 574), (807, 585)),
            line(751, 633),
            line(720, 598),
        ]
        + p[30:]
    )
    right = [
        start(722, 816),
        line(705, 809),
        curve((755, 660), (839, 545), (934, 498)),
        curve((942, 522), (961, 543), (982, 547)),
        line(983, 559),
        curve((863, 610), (779, 693), (722, 816)),
        END,
    ]
    eye = (
        k[:5]
        + [
            line(790, 261),
            curve((810, 261), (829, 266), (829, 281)),
            line(820, 349),
            line(811, 349),
            line(798, 306),
            line(781, 306),
            curve((773, 306), (769, 311), (769, 316)),
            line(769, 431),
            line(848, 431),
        ]
        + k[7:]
    )
    yield form(
        "鰌",
        2,
        45757,
        "酋の上を八にして中をはねる",
        [a, b, c, d, e, q, h, eye, j, right, *tail],
    )
    a, b, c, d, e, f, p, s, *tail = original("鱁", 45863)
    q = (
        [start(944, 742)]
        + p[4:28]
        + [
            curve((822, 137), (829, 329), (802, 422)),
            curve((862, 380), (902, 301), (917, 232)),
            curve((978, 189), (1017, 340), (829, 453)),
            line(805, 468),
            curve((858, 511), (899, 555), (940, 580)),
            curve((962, 578), (971, 583), (978, 595)),
            line(907, 650),
            curve((885, 604), (842, 547), (790, 497)),
            curve((761, 568), (719, 607), (683, 628)),
            p[29],
            END,
        ]
    )
    yield form("鱁", 2, 45863, "逐の右を点に", [a, b, c, d, e, f, q, s, *tail])
    a, _, _, _, _, h, _, p, s, j, k, _, *tail = original("鱒", 45898)
    top = (
        [start(442, 679), line(451, 649)]
        + p[5:19]
        + [
            line(878, 608),
            line(838, 574),
            line(761, 574),
            line(761, 649),
            line(927, 649),
            curve((941, 649), (950, 655), (953, 666)),
            line(884, 723),
            line(845, 679),
            END,
        ]
    )
    curl = k[:10] + [
        line(792, 432),
        curve((807, 432), (826, 438), (826, 448)),
        line(818, 496),
        line(806, 496),
        line(797, 471),
        line(778, 471),
        curve((765, 471), (759, 478), (759, 489)),
        line(759, 546),
        line(847, 546),
        END,
    ]
    first = [
        start(541, 826),
        line(529, 815),
        curve((568, 785), (604, 737), (615, 705)),
        curve((672, 672), (710, 777), (541, 826)),
        END,
    ]
    last = [
        start(769, 840),
        curve((758, 798), (731, 730), (704, 695)),
        line(721, 688),
        curve((761, 710), (804, 756), (830, 788)),
        curve((848, 784), (865, 791), (871, 802)),
        END,
    ]
    yield form(
        "鱒",
        4,
        45898,
        "魚の下を払いと点に、尊の上を丷に",
        [
            a,
            h,
            top,
            s,
            j,
            curl,
            first,
            last,
            *tail,
            remap(foot(True), lambda x, y: (round(x * 0.744 + 13), y)),
        ],
    )
    _, a, b, c, d, h, p, j, *t = original("鱶", 45964)
    q = (
        p[:39]
        + [
            line(697, 352),
            line(697, 421),
            curve((712, 424), (723, 432), (727, 444)),
            line(641, 456),
            line(641, 352),
        ]
        + p[39:]
    )
    yield form("鱶", 2, 45964, "食の頭は縦画、下は点", [a, b, c, d, h, q, j, *t])
    sweep = (
        q[:18]
        + [
            line(661, 42),
            line(657, 56),
            line(570, 24),
            line(570, 155),
            line(617, 155),
            curve((684, 38), (786, -37), (932, -77)),
            curve((938, -48), (958, -30), (977, -25)),
            line(978, -12),
            curve((912, 0), (858, 17), (814, 35)),
        ]
        + q[22:26]
        + [curve((718, 115), (666, 139), (646, 155))]
        + q[31:]
    )
    yield form("鱶", 3, 45964, "食の頭は縦画、下は払い", [a, b, c, d, h, sweep, j, *t])
