"""Grain, bamboo and silk variants from Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from grain(original)
    yield from bamboo(original)
    yield from nets(original)
    yield from cloth(original)


def grain(original):
    a, p, b, c = original("禽", 28942)
    q = (
        p[:8]
        + [line(535, 117), line(535, 220)]
        + p[10:22]
        + [line(535, 249), line(535, 332)]
        + p[24:40]
        + [line(471, 332), line(471, 249)]
        + p[42:48]
        + [line(471, 220), line(471, 115), END]
    )
    yield form("禽", 2, 28942, "中央を禸の下まで垂直に降ろす", [a, q, b, c])

    _, p, *tail = original("稽", 29162)
    q = (
        p[:34]
        + [
            line(676, 669),
            curve((715, 578), (788, 527), (913, 481)),
            curve((921, 509), (939, 524), (963, 530)),
            line(964, 543),
            curve((847, 567), (756, 610), (701, 669)),
        ]
        + p[48:]
    )
    yield form("稽", 3, 29162, "尤を大に", [q, *tail])

    a, p, _, _, _, _, *tail = original("穐", 29198)
    q = p[:7] + [line(470, 402), line(828, 402)] + p[41:]
    base = [start(617, 329)] + p[10:39] + [END]
    yield form(
        "穐",
        2,
        29198,
        "角の中を一横に、下部の田を離す",
        [a, q, base, window(470, 432, 828, 510), window(470, 539, 828, 618), *tail],
    )

    a, b, c, d, e, p, h, left = original("穜", 29215)
    short = [
        start(457, 785),
        line(466, 756),
        line(832, 756),
        curve((846, 756), (855, 762), (858, 772)),
        line(778, 836),
        line(734, 785),
        END,
    ]
    bar = (
        [start(383, 703)]
        + shift(p[3:8], 0, -42)
        + [line(412, 548), line(420, 519)]
        + shift(p[10:22], 0, -42)
        + [END]
    )
    body = [
        remap(t, lambda x, y: (x, -44 + round((y + 44) * 0.92)))
        for t in (a, b, c, d, e)
    ]
    yield form(
        "穜", 2, 29215, "童の頭を一に", [*body, bar, shift(h, 0, -42), left, short]
    )

    a, p, left = original("穢", 29227)
    sweep = p[:24] + [curve((708, 323), (720, 213), (753, 140))] + p[47:]
    bar = (
        [start(464, 370)]
        + p[33:35]
        + [
            line(547, 49),
            line(556, 49),
            curve((577, 49), (598, 61), (598, 69)),
            line(598, 342),
        ]
        + p[28:32]
        + [END]
    )
    dash = (
        [start(478, 281)] + p[37:40] + [curve((530, 252), (536, 257), (537, 264)), END]
    )
    dot = [
        start(626, 280),
        line(615, 274),
        curve((643, 231), (668, 170), (674, 124)),
        curve((721, 85), (772, 185), (626, 280)),
        END,
    ]
    yield form(
        "穢", 3, 29227, "歲の下を小、中央を縦画に", [a, sweep, bar, dash, dot, left]
    )

    a, p, b, t, u, _, v, _, left = original("穰", 29256)
    top = u[:5] + v[5:13] + u[13:]
    yield form(
        "穰",
        2,
        29256,
        "横に並ぶ二つの口をつなぐ",
        [a, p, b, t, top, window(448, 553, 613, 632), window(674, 553, 838, 632), left],
    )

    a, b, c, d, e, f, p = original("窬", 29399)
    arch = (
        [start(460, 573), curve((365, 463), (195, 375), (42, 314))]
        + p[4:12]
        + [curve((376, 416), (445, 461), (502, 515))]
        + p[14:18]
        + [curve((552, 532), (557, 541), (561, 553)), END]
    )
    yield form("窬", 2, 29399, "俞の頭を人に", [a, b, c, d, e, f, arch])


def bamboo(original):
    right, left, a, b, p, h = original("箞", 29908)
    wide = (
        [start(435, 610)]
        + p[1:2]
        + [line(129, 480), line(137, 451)]
        + p[4:51]
        + shift(p[51:55], 105, 0)
        + p[55:]
    )
    head = (
        wide[:9]
        + [
            curve((229, 244), (139, 176), (34, 118)),
            line(42, 106),
            curve((154, 149), (279, 226), (359, 325)),
        ]
        + p[40:51]
        + shift(p[51:55], 105, 0)
        + p[55:]
    )
    lo = (
        [start(266, 137)]
        + p[12:24]
        + [
            line(329, 88),
            line(623, 88),
            line(623, 62),
            line(633, 62),
            curve((652, 62), (680, 77), (683, 83)),
            line(683, 207),
        ]
        + p[34:37]
        + [
            line(302, 241),
            line(311, 213),
            line(623, 213),
            line(623, 117),
            line(334, 117),
            END,
        ]
    )
    full = (
        p[:12]
        + p[12:24]
        + [
            line(329, 88),
            line(623, 88),
            line(623, 62),
            line(633, 62),
            curve((652, 62), (680, 77), (683, 83)),
            line(683, 207),
        ]
        + p[34:37]
        + [line(319, 241), line(294, 255)]
        + p[39:]
    )
    box = window(329, 117, 623, 213)
    dot = [
        start(180, 629),
        line(168, 621),
        curve((198, 588), (235, 543), (246, 505)),
        curve((298, 467), (347, 565), (180, 629)),
        END,
    ]
    out = (
        head[:23]
        + [
            line(817, 451),
            curve((828, 451), (838, 456), (841, 467)),
            line(763, 532),
            line(720, 480),
            line(625, 480),
            curve((651, 507), (677, 535), (701, 555)),
            curve((716, 555), (726, 562), (729, 571)),
            line(650, 604),
            curve((641, 568), (611, 514), (593, 480)),
        ]
        + head[27:]
    )
    yield form("箞", 2, 29908, "巻の上部を丷にし下を己に", [a, b, dot, out, lo, h])
    narrow = (
        head[:2]
        + p[2:4]
        + head[4:11]
        + [curve((154, 149), (279, 226), (359, 325))]
        + p[40:]
    )
    yield form("箞", 3, 29908, "下部を己に", [a, b, left, right, narrow, h, lo])
    yield form("箞", 4, 29908, "下部を巳に", [a, b, left, right, full, h, box])
    high = (
        p[:2]
        + [line(144, 480), line(153, 451)]
        + p[4:51]
        + shift(p[51:55], 105, 0)
        + p[55:]
    )
    yield form("𮅒", 0, 29908, "箞の中の二画を除く", [a, b, high, h])
    contracted = remap(p, lambda x, y: (x, round(y * 0.828) - 10))
    contracted = (
        contracted[:1]
        + [curve((422, 466), (406, 423), (385, 387)), line(121, 387), line(130, 359)]
        + contracted[4:51]
        + shift(contracted[51:55], 108, 0)
        + contracted[55:]
    )
    top = [
        start(555, 614),
        curve((544, 589), (530, 565), (515, 546)),
        line(89, 546),
        line(97, 517),
        line(873, 517),
        curve((886, 517), (895, 523), (898, 533)),
        line(825, 594),
        line(787, 546),
        line(580, 546),
        line(610, 564),
        curve((626, 565), (636, 570), (640, 580)),
        END,
    ]
    center = (
        top[:4]
        + [line(434, 517)]
        + contracted[1:56]
        + [curve((483, 423), (508, 479), (519, 517))]
        + top[4:]
    )
    yield form(
        "𮅒",
        1,
        29908,
        "箞の両払いを一横に",
        [a, b, center, remap(h, lambda x, y: (x, round(y * 0.828) - 10))],
    )

    a, p, *tail = original("箠", 29912)
    table = [remap(t, lambda x, y: (x, round(440 + (y - 440) * 0.766))) for t in tail]

    def side(t):
        return remap(t, lambda x, y: (x, round(440 + (y - 440) * 0.766)))

    q = (
        p[:23]
        + side(p[23:32])
        + [line(466, 104), line(107, 104), line(115, 75), line(466, 75)]
        + p[32:40]
        + [
            line(532, 75),
            line(850, 75),
            curve((863, 75), (873, 81), (876, 91)),
            line(810, 147),
            line(775, 104),
            line(532, 104),
        ]
        + side(p[40:53])
        + p[53:]
    )
    yield form("箠", 2, 29912, "垂の下に横画を加える", [a, q, *table])

    a, b, c, d, p, _, _, u, v = original("篳", 30085)
    split = (
        [start(670, 354)]
        + p[2:3]
        + [
            line(587, 283),
            line(595, 253),
            line(670, 253),
            line(670, 163),
            line(531, 163),
        ]
        + p[4:20]
        + [
            line(467, 163),
            line(329, 163),
            line(329, 253),
            line(422, 253),
            curve((436, 253), (443, 259), (446, 269)),
            line(386, 321),
            line(354, 283),
        ]
        + p[21:60]
        + [END]
    )
    yield form("篳", 2, 30085, "畢の上横を左右に分ける", [a, b, c, d, split, u, v])

    _, _, a, b, p, *tail = original("簾", 61912, 0)
    left = [
        start(204, 463),
        line(204, 556),
        line(385, 556),
        curve((376, 518), (366, 493), (349, 463)),
        END,
    ]
    right = [
        start(377, 463),
        curve((401, 479), (427, 502), (441, 519)),
        curve((463, 519), (475, 524), (480, 534)),
        line(423, 556),
        line(640, 556),
        curve((628, 522), (612, 487), (591, 463)),
        END,
    ]
    yield form("簾", 5, 61912, "兼の上を左払い二つに", [left, right, a, b, p, *tail])

    a, b, c, p, *tail = original("籑", 30289)
    tail[0] = tail[0][:3] + [line(506, 726)] + tail[0][4:]
    q = (
        p[:6]
        + [
            line(538, 236),
            line(538, 276),
            curve((558, 280), (566, 289), (568, 300)),
            line(476, 309),
            line(476, 236),
        ]
        + p[6:9]
        + p[16:]
    )
    yield form("籑", 2, 30289, "食の上を縦画に", [a, b, c, q, *tail])


def nets(original):
    a, p, b, c, d, e = original("籠", 30326)
    bar = [
        line(622, 100),
        line(622, 205),
        line(887, 205),
        curve((901, 205), (909, 211), (912, 221)),
        line(849, 275),
        line(809, 234),
        line(622, 234),
    ]
    foot = [
        line(622, 100),
        line(817, 100),
        curve((831, 100), (840, 106), (843, 116)),
        line(779, 171),
        line(743, 129),
        line(622, 129),
    ]
    d = d[:8] + [curve((356, -5), (300, -1), (290, 0))] + d[9:]
    layout = p[:10] + [line(775, -9), line(775, 100)] + foot[1:] + bar[1:] + p[31:]
    yield form(
        "籠",
        2,
        30326,
        "龍の下を縦画に",
        [a, layout, b, c, d, e, window(622, -9, 716, 100)],
    )
    layout = (
        p[:10]
        + [
            line(753, -9),
            curve((777, 11), (808, 44), (827, 68)),
            curve((839, 68), (846, 72), (851, 80)),
            line(777, 140),
            line(743, 100),
            line(622, 100),
        ]
        + bar[1:]
        + p[31:]
    )
    yield form(
        "籠",
        3,
        30326,
        "龍の下を左払いに",
        [
            a,
            layout,
            b,
            c,
            d,
            e,
            [start(622, -9), line(622, 71), line(760, 71), line(717, -9), END],
        ],
    )

    a, b, p, *tail = original("糂", 30531)
    q = (
        p[:13]
        + [
            line(416, 19),
            curve((416, -43), (441, -60), (544, -60)),
            line(783, -60),
            curve((923, -60), (953, -56), (953, -26)),
            curve((953, -9), (939, 0), (913, 6)),
            curve((867, -1), (825, -3), (778, -3)),
            line(543, -3),
            curve((487, -3), (477, 3), (477, 25)),
        ]
        + p[22:]
    )
    yield form("糂", 2, 30531, "甚の下を曲げて払う", [a, b, q, *tail])

    a, b, p, c, d = original("純", 30717)
    q = (
        [
            start(872, 822),
            curve((772, 766), (574, 706), (412, 677)),
            line(416, 657),
            curve((492, 663), (574, 677), (649, 690)),
        ]
        + p[9:41]
        + [
            line(710, 702),
            curve((785, 716), (851, 738), (898, 756)),
            curve((921, 748), (939, 750), (948, 757)),
            END,
        ]
    )
    yield form("純", 2, 30717, "屯の縦画を上に出さない", [a, b, q, c, d])

    a, b, _, c, d, p = original("絚", 30855)
    q = (
        p[:3]
        + [
            curve((528, 555), (486, 304), (448, 140)),
            line(459, 137),
            curve((476, 134), (501, 141), (512, 150)),
            line(518, 187),
            line(757, 187),
            line(735, -15),
        ]
        + p[12:]
    )
    h = [start(523, 216), line(597, 541), line(797, 541), line(760, 216), END]
    dot = [
        start(616, 465),
        line(605, 459),
        curve((636, 418), (665, 357), (671, 308)),
        curve((728, 262), (791, 383), (616, 465)),
        END,
    ]
    yield form("絚", 2, 30855, "右下を横に閉じ中を一点に", [a, b, c, d, q, h, dot])

    _, a, b, p, q, c = original("絝", 30864)
    bend = (
        q[:2]
        + [
            line(583, 342),
            line(478, 138),
            curve((497, 131), (524, 130), (545, 138)),
            line(578, 212),
        ]
        + q[6:18]
        + [line(592, 241), line(639, 342)]
        + q[20:]
    )
    top = [
        start(518, 498),
        line(526, 468),
        line(648, 468),
        line(599, 370),
        line(654, 370),
        line(704, 468),
        line(788, 468),
        curve((802, 468), (811, 474), (814, 484)),
        line(745, 544),
        line(708, 498),
        END,
    ]
    united = (
        bend[:24]
        + [line(654, 370)]
        + top[5:-1]
        + [line(518, 498), line(526, 468), line(648, 468), line(599, 370), END]
    )
    yield form("絝", 2, 30864, "夸の左下を上の横画につなぐ", [a, b, p, united, c])

    a, b, p, c, h, j, k, l = original("綞", 30992)

    def lift(x, y):
        return x, round(568 + (y - 568) * 0.783)

    q = (
        p[:8]
        + remap(p[8:10], lift)
        + shift(p[10:30], 0, 37)
        + [line(468, 411)]
        + remap(p[31:35], lift)
        + [line(625, 128), line(400, 128), line(409, 99), line(625, 99)]
        + p[35:43]
        + [
            line(689, 99),
            line(906, 99),
            curve((917, 99), (926, 104), (929, 115)),
            line(860, 176),
            line(819, 128),
            line(689, 128),
        ]
        + remap(p[43:56], lift)
        + p[56:]
    )
    yield form(
        "綞",
        2,
        30992,
        "垂の下に横画を加える",
        [a, b, q, c, *(remap(t, lift) for t in (h, j, k, l))],
    )

    a, b, c, p, *tail = original("綱", 31035)
    right = [
        line(680, 338),
        line(756, 338),
        curve((769, 338), (780, 344), (783, 354)),
        line(732, 411),
        line(694, 367),
        line(680, 367),
    ]
    q = (
        [
            start(501, 149),
            line(508, 119),
            line(802, 119),
            curve((814, 119), (823, 125), (826, 135)),
            line(772, 199),
            line(737, 149),
            line(680, 149),
        ]
        + right
        + p[3:21]
        + [line(516, 149), END]
    )
    yield form("綱", 2, 31035, "岡の中を止に", [a, b, c, q, *tail])

    a, b, c, p, *tail = original("網", 62529, 1)
    bar = [
        line(599, 225),
        line(765, 225),
        curve((778, 225), (787, 231), (790, 241)),
        line(729, 299),
        line(691, 254),
        line(599, 254),
    ]
    tail[-1] = tail[-1][:8] + [curve((815, 4), (734, 12), (722, 13))] + tail[-1][9:]
    yield form("網", 6, 62529, "右下を二横に", [a, b, c, p[:19] + bar + p[19:], *tail])
    a, b, c, _, _, d, e, f, t = original("網", 62530, 2)
    d = d[:8] + [curve((816, 4), (735, 12), (723, 13))] + d[9:]
    xshape = remap(
        original("爾", 25662)[1],
        lambda x, y: (587 + round((x - 214) * 0.982), 207 + round((y - 287) * 1.01)),
    )
    post = [
        start(512, 442),
        line(512, 67),
        line(520, 67),
        curve((540, 67), (566, 79), (566, 88)),
        line(566, 125),
        line(799, 125),
        curve((812, 125), (820, 131), (823, 141)),
        line(759, 190),
        line(727, 154),
        line(566, 154),
        line(566, 409),
        curve((586, 412), (593, 420), (596, 430)),
        END,
    ]
    yield form(
        "網", 5, 62530, "右下を区に、爾 cid25662", [a, b, c, post, xshape, d, e, f, t]
    )


def cloth(original):
    _, u, bar, a, b, _, v, *tail = original("縊", 31223)
    left = [
        start(537, 792),
        curve((510, 704), (453, 610), (371, 542)),
        line(381, 530),
        curve((482, 587), (546, 658), (592, 744)),
        curve((610, 743), (623, 749), (626, 758)),
        END,
    ]
    right = [
        start(728, 789),
        line(711, 781),
        curve((754, 672), (824, 584), (913, 526)),
        curve((922, 551), (943, 568), (966, 575)),
        line(968, 586),
        curve((877, 624), (795, 695), (728, 789)),
        END,
    ]
    yield form(
        "縊",
        3,
        31223,
        "益を二対の払いに",
        [
            left,
            right,
            shift(bar, 0, -33),
            a,
            b,
            shift(u, 0, -12),
            [start(722, 506), line(707, 500)] + v[3:7] + [END],
            *tail,
        ],
    )

    a, b, p, _, _, h, j, _, _, *tail = original("縷", 31320)
    q = (
        p[:14]
        + [
            line(684, 546),
            line(949, 546),
            curve((963, 546), (972, 552), (975, 562)),
            line(908, 620),
            line(867, 575),
            line(684, 575),
            line(684, 640),
        ]
        + shift(p[15:19], 0, 118)
        + p[25:36]
        + [
            line(439, 599),
            line(450, 599),
            curve((475, 599), (501, 613), (501, 622)),
            line(501, 640),
            line(622, 640),
            line(622, 575),
            line(393, 575),
            line(401, 546),
            line(622, 546),
        ]
        + p[45:]
    )
    yield form(
        "縷",
        2,
        31320,
        "婁の横画を上の口から下に移す",
        [a, b, q, h, j, window(501, 669, 622, 730), window(684, 669, 806, 730), *tail],
    )
