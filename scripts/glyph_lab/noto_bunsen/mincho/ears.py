"""Variant forms of silk, sheep, ears and mortars in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from nest(original)
    yield from sheep(original)
    yield from ears(original)
    yield from bodies(original)
    yield from mortars(original)


def nest(original):
    a, b, l, m, g, k, _, _, _, _, p = original("繅", 31353)

    def posts(step=120):
        def cross(y):
            return [
                line(492, y),
                line(586, y),
                curve((599, y), (606, y + 6), (609, y + 15)),
                line(560, y + 58),
                line(532, y + 29),
                line(492, y + 29),
            ]

        left = (
            [start(431, 581)]
            + p[7:10]
            + cross(297)
            + cross(297 + step)
            + cross(297 + step * 2)
            + [line(431, 581), END]
        )
        right = (
            [
                start(847, 533),
                line(847, 444),
                line(745, 444),
                line(753, 414),
                line(847, 414),
                line(847, 321),
                line(734, 321),
                line(742, 292),
            ]
            + p[34:40]
            + [line(874, 581), line(838, 562), line(729, 562), line(738, 533), END]
        )
        center = (
            [start(635, 593)]
            + p[12:33]
            + [line(698, 557), curve((720, 561), (730, 568), (732, 583)), END]
        )
        return left, right, center

    yield form(
        "繅",
        2,
        31353,
        "巢の中を左右の短い横画に",
        [a, b, l, shift(m, 0, 15), shift(l, 356, 18), g, k, *posts()],
    )

    a, b, c, h, j, r, u, _, w, _, _, _ = original("罺", 31835)
    left, right, _ = posts()

    def flat(path):
        return remap(
            path,
            lambda x, y: (
                round(184 + (x - 431) * 1.32),
                round((y - 243) * 0.717) + 172,
            ),
        )

    middle = (
        w[:3]
        + [line(531, 371), curve((555, 374), (563, 382), (565, 395)), line(466, 402)]
        + w[19:]
    )
    yield form(
        "罺",
        1,
        31835,
        "巢の中を左右の短い横画に、繅 cid31353",
        [a, b, c, h, j, r, u, flat(left), flat(right), middle],
    )

    a, b, c, p, _, *tail = original("織", 31385)
    q = p[:29] + [
        line(562, 489),
        curve((585, 513), (607, 551), (628, 584)),
        curve((642, 585), (651, 590), (654, 601)),
        line(575, 622),
        curve((565, 580), (547, 527), (536, 489)),
        END,
    ]
    bar = [
        start(364, 681),
        line(372, 652),
        line(648, 652),
        curve((661, 652), (669, 658), (672, 668)),
        line(612, 725),
        line(577, 681),
        END,
    ]
    yield form(
        "織",
        2,
        31385,
        "音の上を横二画に",
        [
            remap(a, lambda x, y: (x, 500 + round((y - 500) * 0.826))),
            b,
            c,
            q,
            bar,
            shift(bar, 5, 105),
            *tail,
        ],
    )

    a, b, p, *tail = original("繫", 31438)
    q = p[:13] + p[19:50] + p[54:]
    yield form("繫", 2, 31438, "車の下横を省き凵につなぐ", [a, b, q, *tail])

    a, b, p, h, j, t, r, u = original("繹", 31466)
    q = p[:20] + [line(553, 357), curve((570, 315), (586, 265), (592, 228))] + p[26:]
    glass = [
        start(583, 357),
        line(765, 357),
        curve((757, 313), (740, 265), (722, 228)),
        line(631, 228),
        curve((656, 256), (649, 310), (583, 357)),
        END,
    ]
    yield form(
        "繹", 2, 31466, "下の二画を上下の横画につなぐ", [a, b, q, h, j, t, r, u, glass]
    )

    a, b, c, d, e, t, r, u, v, p, l = original("繽", 31475)
    dot = [
        start(842, 610),
        line(837, 600),
        curve((878, 567), (914, 511), (923, 471)),
        curve((979, 438), (1011, 521), (842, 610)),
        END,
    ]
    q = (
        p[:33]
        + [
            curve((715, 465), (770, 500), (798, 526)),
            curve((815, 525), (822, 531), (827, 540)),
            line(772, 580),
            curve((750, 558), (727, 536), (698, 508)),
            line(698, 619),
        ]
        + p[38:44]
    )
    clean = q + p[44:45] + [line(645, 492)] + p[46:]
    hooked = (
        q
        + [
            line(645, 619),
            line(645, 540),
            curve((645, 528), (640, 525), (626, 525)),
            line(578, 529),
            line(576, 518),
            curve((606, 511), (621, 503), (627, 483)),
        ]
        + p[46:]
    )
    yield form(
        "繽",
        3,
        31475,
        "賓の右に点を添え縦画にはねを付ける",
        [a, b, c, d, e, t, r, u, v, hooked, l, dot],
    )
    yield form(
        "繽",
        2,
        31475,
        "賓の右に点を添え縦画を止める",
        [a, b, c, d, e, t, r, u, v, clean, l, dot],
    )


def sheep(original):
    a, p, j, k = original("羞", 31900)
    q = (
        p[:4]
        + [line(434, 657), line(410, 559)]
        + p[6:8]
        + [line(402, 529), line(369, 427)]
        + p[10:12]
        + [
            line(357, 397),
            curve((292, 232), (185, 80), (46, -29)),
            line(59, -45),
            curve((166, 22), (270, 122), (365, 283)),
        ]
        + p[17:40]
        + [line(382, 312), line(420, 397)]
        + p[42:46]
        + [line(432, 427), line(466, 529)]
        + p[48:52]
        + [line(475, 559), line(507, 657)]
        + p[54:]
    )
    yield form("羞", 2, 31900, "羊の縦画を左払いにつなぐ", [a, q, j, k])

    q = (
        p[:12]
        + [
            line(535, 397),
            curve((400, 312), (227, 244), (40, 203)),
            line(47, 186),
            curve((139, 201), (274, 233), (386, 277)),
            line(468, 277),
            line(447, 148),
            line(321, 178),
            line(316, 164),
            line(440, 116),
            line(418, -25),
        ]
        + p[23:30]
        + p[36:40]
        + [line(458, 312), line(616, 397)]
        + p[42:46]
        + [
            line(665, 427),
            curve((755, 489), (834, 567), (901, 636)),
            curve((918, 632), (934, 640), (942, 651)),
            line(854, 681),
            line(745, 582),
            line(708, 614),
            line(663, 559),
        ]
        + p[52:54]
        + shift(p[54:58], -101, 0)
        + p[58:]
    )
    middle = [start(529, 427), line(529, 529), line(698, 529), line(585, 427), END]
    opening = [
        start(526, 277),
        line(694, 277),
        line(671, -25),
        line(486, -25),
        line(503, 103),
        curve((538, 94), (561, 51), (584, 54)),
        curve((639, 74), (591, 137), (511, 163)),
        END,
    ]
    yield form("羞", 3, 31900, "右から長く払い、丑の中を点に", [a, q, middle, opening])

    *before, p, tail = original("羭", 31925)
    arch = (
        [start(625, 827), curve((573, 698), (483, 589), (376, 508))]
        + p[4:10]
        + [curve((711, 765), (723, 772), (728, 783)), END]
    )
    yield form("羭", 2, 31925, "俞の頭を人に", [*before, arch, tail])

    a, b, c, p, _, left = original("羯", 31930)
    cross = remap(
        original("爾", 25662)[1],
        lambda x, y: (529 + round((x - 214) * 1.153), 120 + round((y - 287) * 0.897)),
    )
    yield form(
        "羯", 2, 31930, "曷の中を交差させる、爾 cid25662", [a, b, c, p, cross, left]
    )

    *_, a, b = original("羽", 31963)

    def bars(p):
        x = p[2][1][0][0]

        def stroke(y):
            return [
                line(x, y),
                line(x - 302, y),
                line(x - 293, y - 29),
                line(x, y - 29),
            ]

        return p[:3] + stroke(533) + stroke(297) + p[3:]

    yield form("羽", 4, 31963, "左右とも横二本に", [bars(a), bars(b)])

    _, p, b, c = original("耜", 32168)
    stem = (
        [start(495, 677)]
        + p[1:23]
        + [
            line(450, 763),
            line(458, 734),
            line(829, 734),
            line(829, 517),
            line(558, 517),
            line(558, 643),
            curve((578, 646), (588, 654), (591, 666)),
            END,
        ]
    )
    yield form("耜", 2, 32168, "右上の横画を左に伸ばす", [stem, b, c])


def ears(original):
    p, a, _, _, _ = original("耷", 32227)
    tooth = [
        line(334, 206),
        line(613, 206),
        curve((627, 206), (635, 212), (638, 221)),
        line(570, 275),
        line(530, 235),
        line(334, 235),
    ]
    h = (
        [start(334, 95)]
        + tooth
        + shift(tooth, 0, 135)
        + [line(334, 474), line(655, 474), line(655, 115), END]
    )
    yield form("耷", 2, 32227, "耳の中の横画を短く", [p, a, h])

    p, *tail = original("耽", 32240)
    dot = [
        start(777, 825),
        line(765, 817),
        curve((801, 782), (837, 729), (851, 691)),
        curve((910, 660), (946, 775), (777, 825)),
        END,
    ]
    yield form("耽", 2, 32240, "冘の右上に点を加える", [p, *tail, dot])

    a, b, h, j, k, _, p = original("聟", 32307)
    q = (
        [start(62, 45), line(71, 16), line(707, 16)]
        + p[4:7]
        + p[11:19]
        + [line(246, 45), END]
    )
    yield form(
        "聟",
        3,
        32307,
        "耳の下を水平にして縦画で止める",
        [a, b, h, j, k, window(310, 45, 707, 157), q],
    )

    a, b, c, d, p, *tail = original("聰", 32340)
    evening = (
        p[:2]
        + [
            curve((568, 538), (545, 511), (517, 487)),
            line(529, 476),
            line(578, 528),
            curve((595, 517), (619, 490), (624, 469)),
            curve((654, 453), (693, 496), (592, 541)),
            line(649, 595),
            line(746, 595),
            curve((714, 508), (646, 426), (535, 385)),
        ]
        + p[10:11]
        + [curve((692, 418), (755, 485), (799, 588))]
        + p[15:]
    )
    yield form("聰", 4, 32340, "囱の中を夕に", [a, b, c, d, evening, *tail[1:]])

    a, b, c, d, p, *tail = original("聲", 32347)
    yield form(
        "聲", 2, 32347, "耳の下横を右に出さない", [a, b, c, d, p[:7] + p[11:], *tail]
    )
    a, b, p, *tail = original("聳", 32350)
    yield form("聳", 3, 32350, "耳の下横を右に出さない", [a, b, p[:26] + p[30:], *tail])
    a, b, p, *tail = original("聾", 32376)
    yield form("聾", 4, 32376, "耳の下横を右に出さない", [a, b, p[:17] + p[21:], *tail])


def bodies(original):
    p, a, b = original("肅", 32388)
    yield form(
        "肅",
        2,
        32388,
        "中央の左右の横画を外す",
        [
            p[:13] + p[44:47] + p[75:],
            a,
            b,
            [start(198, 231)] + p[15:43] + [END],
            [start(793, 128)] + p[50:73] + [END],
        ],
    )

    t, a, p, b, _, _, _, _, frame = original("膈", 32926)
    border = (
        t[:2]
        + [line(510, 743), line(510, 399)]
        + frame[25:-1]
        + [line(403, 399)]
        + frame[1:5]
        + [line(862, 370)]
        + frame[14:25]
        + [line(816, 399), line(816, 743)]
        + t[2:]
    )
    bar = [
        start(467, 193),
        line(475, 164),
        line(622, 164),
        line(622, 69),
        line(491, 69),
        line(499, 40),
        line(622, 40),
        line(622, -70),
        line(632, -70),
        curve((656, -70), (679, -56), (679, -48)),
        line(679, 40),
        line(810, 40),
        curve((825, 40), (832, 46), (835, 56)),
        line(783, 114),
        line(740, 69),
        line(679, 69),
        line(679, 164),
        line(819, 164),
        curve((832, 164), (841, 170), (844, 180)),
        line(787, 234),
        line(752, 193),
        line(704, 193),
        curve((739, 229), (769, 269), (789, 301)),
        curve((807, 301), (819, 309), (823, 320)),
        line(734, 353),
        curve(
            (722, 302),
            (700, 243),
            (679, 193),
        ),
        END,
    ]
    dot = [
        start(519, 346),
        line(507, 338),
        curve((534, 304), (564, 249), (572, 209)),
        curve((628, 174), (663, 291), (519, 346)),
        END,
    ]
    yield form(
        "膈",
        2,
        32926,
        "右上を三段、下を半に",
        [
            a,
            p,
            b,
            border,
            window(570, 427, 756, 511),
            window(570, 540, 756, 627),
            window(570, 656, 756, 743),
            bar,
            dot,
        ],
    )

    a, p, *tail = original("臧", 33145)
    dot = [
        start(72, 607),
        line(60, 599),
        curve((101, 538), (143, 457), (147, 394)),
        curve((204, 352), (262, 490), (72, 607)),
        END,
    ]
    sweep = [
        start(42, 221),
        line(105, 148),
        curve((115, 152), (120, 164), (119, 181)),
        line(205, 331),
        line(195, 340),
        curve((144, 292), (97, 254), (42, 221)),
        END,
    ]
    yield form("臧", 2, 33145, "左の爿を冫に", [a, p[:33] + p[51:], *tail, dot, sweep])


def mortars(original):
    p, q = original("臽", 33187)
    head = (
        p[:5]
        + [
            curve((678, 642), (622, 567), (570, 509)),
            line(582, 497),
            curve((665, 553), (735, 621), (790, 698)),
        ]
        + p[13:]
    )
    left = (
        [
            start(238, 14),
            line(457, 14),
            curve((470, 14), (480, 20), (483, 30)),
            line(410, 90),
            line(369, 43),
            line(238, 43),
        ]
        + q[9:24]
        + [line(238, -15), END]
    )
    right = (
        q[:7] + [line(763, 43), line(544, 43), line(553, 14), line(763, 14)] + q[26:]
    )
    yield form("臽", 2, 33187, "上をク、臼の底を分ける", [head, left, right])

    p, q, r = original("臾", 33189)
    q = (
        [start(790, 285)]
        + q[3:17]
        + [line(790, 314), line(525, 314), line(525, 285), END]
    )
    frame = (
        [start(459, 837), line(459, 314)]
        + r[11:21]
        + r[1:7]
        + [line(459, 285), curve((430, 164), (304, 49), (45, -56))]
        + p[5:6]
        + [
            curve((293, 7), (434, 103), (498, 251)),
            curve((558, 95), (695, -13), (891, -79)),
        ]
        + p[8:10]
        + [curve((759, 51), (600, 148), (535, 285))]
        + q[1:15]
        + [line(790, 314), line(525, 314), line(525, 799)]
        + p[1:2]
        + [END]
    )
    yield form("臾", 2, 33189, "底の横画を一続きに", [frame])

    (p,) = original("臿", 33192)
    q = (
        p[:36]
        + [
            line(531, 703),
            curve((634, 716), (731, 734), (802, 756)),
            curve((828, 750), (842, 754), (851, 764)),
            line(767, 835),
            curve((637, 772), (374, 716), (143, 688)),
            line(145, 669),
            curve((250, 674), (359, 682), (466, 696)),
        ]
        + p[44:]
    )
    yield form("臿", 2, 33192, "千の初画を左払いに", [q])

    p, q, _ = original("舂", 33196)
    shell = (
        p[:17]
        + [
            line(310, 11),
            line(469, 11),
            curve((482, 11), (490, 17), (493, 27)),
            line(433, 77),
            line(395, 40),
            line(310, 40),
        ]
        + q[16:-1]
        + [line(435, 382)]
        + q[1:14]
        + [line(695, 40), line(535, 40), line(543, 11), line(695, 11)]
        + p[19:]
    )
    yield form("舂", 2, 33196, "臼の底を分ける", [shell])

    a, b, p = original("與", 33203)
    q = (
        p[:43]
        + [
            line(554, 398),
            line(382, 398),
            line(391, 369),
            line(554, 369),
            line(554, 208),
        ]
        + p[49:]
    )
    yield form("𫟋", 0, 33203, "與の中を横にして縦画を下まで通す", [a, b, q])
    edge = (
        p[:19] + [line(747, 392), line(756, 363)] + p[21:23] + [line(208, 208)] + p[50:]
    )
    inner = (
        [start(393, 831)]
        + p[38:43]
        + [
            line(554, 400),
            line(382, 400),
            line(391, 371),
            line(554, 371),
            line(554, 322),
            curve((554, 308), (550, 302), (534, 302)),
            line(445, 306),
            line(445, 292),
            curve((497, 285), (517, 263), (524, 233)),
            curve((605, 245), (613, 269), (613, 317)),
            line(613, 371),
            line(695, 371),
            curve((710, 371), (718, 378), (721, 388)),
            line(664, 442),
            line(628, 400),
        ]
        + p[24:38]
        + [END]
    )
    yield form("𫟋", 1, 33203, "與の中を十字にして縦画をはねる", [a, b, edge, inner])

    bar, a, b, p, _, box, _, u = original("興", 33206)
    middle = (
        [start(378, 197), line(378, 332), line(529, 332)]
        + box[6:13]
        + [line(378, 552), line(378, 631)]
        + bar[2:6]
        + [line(378, 661), line(378, 751), line(620, 751), line(620, 197), END]
    )
    yield form(
        "興",
        2,
        33206,
        "同の中の横と口を左縦画につなぐ",
        [a, b, p, middle, window(378, 362, 529, 523), u],
    )

    _, _, _, p = original("舟", 33254)
    top = [
        start(314, 676),
        line(715, 676),
        line(715, 398),
        line(536, 398),
        line(536, 567),
        curve((558, 571), (568, 581), (571, 592)),
        line(474, 604),
        line(474, 398),
        line(314, 398),
        END,
    ]
    q = (
        p[:12]
        + [
            line(474, 368),
            curve((474, 258), (456, 143), (390, 59)),
            line(402, 48),
            curve((506, 142), (536, 242), (536, 368)),
        ]
        + p[12:]
    )
    yield form("舟", 3, 33254, "中央を一続きの左払いに", [q, top])

    a, b, c, d, e, p, r, h, j, k, t, _ = original("艗", 33388)
    bottom = (
        r[:10]
        + [
            line(546, 239),
            curve(
                (587, 276),
                (608, 325),
                (612, 427),
            ),
            line(746, 427),
            line(746, 351),
            curve((746, 299), (758, 283), (810, 283)),
            line(882, 283),
            curve((938, 283), (967, 289), (967, 313)),
            curve((967, 324), (958, 327), (941, 336)),
            line(939, 402),
            line(928, 402),
            curve((921, 366), (914, 344), (908, 340)),
            curve((902, 333), (885, 333), (844, 333)),
            line(828, 333),
            curve((810, 333), (805, 336), (805, 350)),
            line(805, 421),
            curve((822, 423), (833, 429), (837, 438)),
            line(775, 491),
            line(739, 457),
            line(625, 457),
            line(554, 485),
            curve((554, 366), (534, 298), (391, 217)),
            line(403, 204),
        ]
        + r[17:]
    )
    yield form(
        "艗", 2, 33388, "益の下を曲がりと皿に", [a, b, c, d, e, p, bottom, h, j, k, t]
    )

    p, a, b = original("艮", 33452)
    q = (
        p[:14]
        + [
            curve((701, 184), (797, 218), (866, 247)),
            curve((882, 241), (901, 245), (907, 253)),
            line(831, 319),
            curve((777, 270), (680, 212), (605, 180)),
        ]
        + p[18:]
    )
    yield form("艮", 1, 33452, "最後の払いに接する斜めの画を浅く", [q, a, b])
