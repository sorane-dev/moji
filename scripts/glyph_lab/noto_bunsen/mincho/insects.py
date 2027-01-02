"""Stroke distinctions of insects, clothing and enclosed forms, based on Noto Serif CJK."""

from noto_bunsen.mincho.herbs import split

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from herbs(original)
    yield from insects(original)
    yield from robes(original)
    yield from corners(original)


def herbs(original):
    h = original("蔾", 35048)[0]
    *dots, b, p, l, r, u, v = original("勲", 11512)

    def lower(t):
        return remap(t, lambda x, y: (x, round(131 + (y - 131) * 0.716)))

    pieces = h, *dots, lower(b)
    yield form(
        "𬟓",
        0,
        11512,
        "勲の上に草冠、蔾 cid35048",
        [*pieces, *map(lower, (p, l, r, u, v))],
    )
    left = [
        start(178, 543),
        line(170, 537),
        curve((192, 496), (201, 448), (198, 428)),
        curve((232, 397), (262, 484), (178, 543)),
        END,
    ]
    right = [
        start(383, 549),
        curve((372, 512), (356, 466), (332, 432)),
        line(341, 425),
        line(402, 511),
        curve((411, 509), (418, 515), (421, 521)),
        END,
    ]
    yield form(
        "𬟓",
        1,
        11512,
        "勲の上に草冠、田の中を左右の点に、蔾 cid35048",
        [
            *pieces,
            *map(
                lower,
                (
                    p,
                    window(157, 412, 260, 576),
                    window(319, 412, 425, 576),
                    left,
                    right,
                ),
            ),
        ],
    )

    a, l, p, _, _, _, _, *tail = original("蘒", 35580)
    yield form(
        "蘒",
        6,
        35580,
        "亀の上の縦画を途中で止める",
        [a, l, p, window(492, 442, 823, 498), window(492, 355, 823, 413), *tail],
    )

    a, b, p, *tail = original("蘘", 35593)
    outer = (
        [
            start(772, 156),
            curve((743, 118), (707, 87), (667, 58)),
            curve((603, 89), (562, 124), (535, 166)),
        ]
        + p[3:44]
        + [
            line(169, -8),
            line(186, -73),
            curve((198, -71), (208, -65), (214, -55)),
            line(560, -1),
            line(483, -39),
            line(488, -56),
            curve((537, -38), (587, -20), (639, 2)),
            curve((744, -51), (816, -67), (903, -82)),
        ]
        + p[54:56]
        + [
            curve((865, -8), (805, 3), (709, 38)),
            curve((761, 67), (794, 88), (825, 108)),
            curve((845, 105), (860, 109), (866, 119)),
            END,
        ]
    )
    opening = (
        [start(376, 0)] + p[50:53] + [curve((526, 106), (561, 64), (603, 34)), END]
    )
    yield form(
        "蘘",
        3,
        35593,
        "衣の下横を長くして払いを交差させる",
        [a, b, outer, opening, *tail],
    )

    a, b, c, d, p, l, r = original("蘙", 35596)
    q = (
        p[:1]
        + [line(108, 384), curve((108, 336), (123, 327), (186, 327))]
        + p[5:31]
        + [line(108, 648), END]
    )
    k = d[:9] + [line(190, 357), curve((173, 357), (168, 362), (168, 379))] + d[10:]
    yield form(
        "蘙", 3, 35596, "草冠を分け、匚の左下を丸める", [*split(a), b, c, k, q, l, r]
    )

    a, b, p, c, d, e, l, r, g = original("蘩", 35637)
    l = shift(l, -3, 9)
    left = (
        p[:7]
        + [
            line(461, 725),
            curve((475, 725), (484, 731), (487, 741)),
            line(433, 803),
            line(396, 754),
        ]
        + p[76:]
    )
    right = [start(514, 754), line(522, 725)] + p[7:76] + [END]
    yield form("蘩", 2, 35637, "草冠を分ける", [a, b, left, right, c, d, e, l, r, g])
    u = [start(198, 488), line(213, 544), line(287, 544), line(277, 488), END]
    v = [start(171, 392), line(190, 459), line(272, 459), line(261, 392), END]
    yield form(
        "蘩",
        3,
        35637,
        "母の点を縦画に",
        [
            a,
            b,
            p,
            c,
            u,
            v,
            window(341, 488, 391, 544),
            window(323, 392, 374, 459),
            l,
            r,
            g,
        ],
    )

    a, h, b, c, d, _, _, p, f, g, j, k, _, foot = original("蘰", 35652)
    q = (
        [start(463, 625), line(463, 396), line(472, 396)]
        + p[3:4]
        + [line(524, 596), line(794, 596)]
        + p[6:]
    )
    bar = [
        start(545, 555),
        line(553, 529),
        line(752, 529),
        curve((764, 529), (771, 535), (774, 544)),
        line(720, 587),
        line(692, 555),
        END,
    ]
    base = (
        foot[:3]
        + [
            curve((474, 114), (435, 84), (399, 56)),
            line(454, 7),
            curve((484, 17), (503, 59), (524, 90)),
            line(617, 32),
        ]
        + foot[4:]
    )
    hole = [
        start(539, 143),
        line(767, 143),
        curve((739, 113), (705, 83), (661, 57)),
        curve((615, 80), (572, 108), (539, 143)),
        END,
    ]
    yield form(
        "蘰",
        3,
        35652,
        "草冠を分け、冂の中に横二本、又の左に点",
        [
            *split(h),
            a,
            b,
            c,
            shift(d, -15, 0),
            q,
            bar,
            shift(bar, 0, -74),
            f,
            g,
            j,
            k,
            base,
            hole,
        ],
    )

    glyph = original("𡖂", 59764)
    yield form(
        "虁",
        3,
        59764,
        "草冠を下の横画につなぐ。目の下は八、夊で左払いを交差",
        crossed_top(glyph),
    )


def crown(p):
    """Both uprights meet the bar above 目 without a gap."""
    b, c, r = p[1], p[2], p[9]
    return [
        *r[:2],
        line(634, 675),
        *c[5:13],
        line(667, 840),
        c[1],
        line(570, 675),
        line(438, 675),
        *b[9:11],
        line(470, 842),
        *b[1:6],
        line(373, 675),
        *r[2:],
    ]


def cross_end(p, extra=False):
    a = p[3]
    left = [
        start(443, 211),
        curve((460, 212), (472, 218), (477, 229)),
        line(396, 243),
        curve((370, 205), (336, 173), (289, 141)),
    ]
    if extra:
        left.extend(
            [
                line(263, 157),
                line(284, 188),
                line(247, 200),
                curve((230, 172), (199, 147), (156, 133)),
                line(194, 102),
                line(182, 71),
            ]
        )
    else:
        left.extend([line(217, 171), line(206, 157), line(262, 120)])
    join = (
        curve((159, 56), (135, 42), (98, 33))
        if extra
        else curve((221, 91), (171, 61), (98, 33))
    )
    return [
        *left,
        join,
        line(106, 18),
        curve((186, 39), (245, 67), (299, 99)),
        line(471, 39),
        *a[13:],
    ]


def crossed_top(p, extra=False):
    arm = [
        start(468, 289),
        curve((487, 289), (498, 294), (503, 302)),
        line(446, 331),
        curve((396, 285), (319, 252), (238, 234)),
        line(249, 218),
        curve((325, 231), (411, 257), (468, 289)),
        END,
    ]
    ring = [start(227, 100), line(207, 123), line(234, 147), line(259, 123), END]
    return [p[0], arm, crown(p), cross_end(p, extra), *p[4:9], *p[10:]] + (
        [ring] if extra else []
    )


def insects(original):
    p, l, t, k = original("虎", 35723)
    legs = (
        [start(600, 201)]
        + p[1:13]
        + [
            line(665, 190),
            curve((682, 194), (696, 204), (706, 217)),
            line(629, 269),
            line(591, 230),
            line(458, 230),
            line(389, 255),
        ]
        + l[1:3]
        + [curve((374, -8), (449, 81), (459, 201)), END]
    )
    # Allow the vertical of the upper cross to reach the long bottom bar.
    base = (
        t[:4]
        + [
            curve((158, 35), (198, 159), (207, 280)),
            line(921, 280),
            curve((935, 280), (946, 286), (949, 296)),
            line(865, 367),
            line(817, 309),
            line(505, 309),
            line(505, 441),
            line(763, 441),
            curve((776, 441), (786, 445), (789, 455)),
            line(712, 521),
            line(670, 470),
            line(505, 470),
            line(505, 535),
        ]
        + k[22:24]
        + [
            line(441, 470),
            line(236, 470),
            line(244, 441),
            line(441, 441),
            line(441, 309),
            line(208, 309),
            line(211, 410),
        ]
        + t[5:]
    )
    yield form("虎", 8, 35723, "上を土の形、下を几に", [base, legs])
    _d, a, b, c, *tail = original("蚤", 35876)
    dot = [
        start(158, 689),
        line(147, 680),
        curve((182, 649), (216, 595), (230, 547)),
        curve((289, 513), (337, 618), (158, 689)),
        END,
    ]
    extra = [
        start(741, 635),
        line(731, 623),
        curve((783, 594), (831, 553), (863, 497)),
        curve((927, 475), (966, 586), (741, 635)),
        END,
    ]
    yield form("蚤", 2, 35876, "又の中と左右に点", [a, b, c, dot, extra, *tail])

    a, p, b, c = original("蚩", 35883)
    q = (
        p[:2]
        + [curve((681, 82), (731, 49), (764, 33))]
        + p[3:31]
        + [
            curve((933, -84), (967, -40), (852, 28)),
            curve((891, 50), (928, 72), (949, 90)),
            curve((962, 88), (972, 92), (976, 105)),
            line(906, 157),
            curve((893, 130), (863, 83), (826, 47)),
            curve((782, 73), (713, 94), (654, 114)),
            END,
        ]
    )
    yield form("蚩", 3, 35883, "虫の右下に左払いを加える", [a, q, b, c])

    _, p, a, b, k, h = original("蛩", 35967)
    q = (
        k[:2]
        + [
            line(479, 630),
            line(362, 630),
            line(371, 601),
            line(473, 601),
            curve((463, 516), (410, 451), (294, 397)),
            line(304, 383),
            curve((430, 439), (504, 521), (528, 601)),
            line(661, 601),
            curve((674, 601), (683, 607), (685, 617)),
            line(622, 666),
            line(585, 630),
            line(534, 630),
            line(542, 673),
        ]
        + k[5:]
    )
    yield form("蛩", 3, 35967, "几の中央の横画を左へ出す", [p, a, b, q, h])

    a, b, p, h, j, *tail = original("蝳", 36193)

    def narrow(t):
        return remap(t, lambda x, y: (round(x * 0.917), y))

    yield form(
        "蝳",
        2,
        36193,
        "母の下横を縦画で止める",
        [
            a,
            b,
            p[:25] + p[31:],
            h,
            j,
            narrow(tail[0]),
            tail[1],
            narrow(tail[2]),
            narrow(tail[3]),
        ],
    )

    a, b, p, _, *tail = original("蠍", 36480)
    q = (
        p[:10]
        + [
            line(431, 110),
            curve((431, 134), (433, 146), (434, 157)),
            curve((481, 177), (526, 201), (547, 220)),
            curve((566, 216), (573, 221), (581, 234)),
            line(518, 281),
            curve((503, 255), (474, 215), (431, 180)),
        ]
        + p[16:]
    )
    heel = [
        start(384, 78),
        curve((384, 39), (395, 24), (445, 24)),
        line(518, 24),
        curve((565, 24), (586, 35), (586, 55)),
        curve((586, 67), (584, 72), (567, 77)),
        line(565, 139),
        line(554, 139),
        curve((546, 102), (540, 83), (535, 78)),
        curve((529, 74), (524, 73), (506, 73)),
        line(449, 73),
        curve((435, 73), (431, 76), (431, 90)),
        END,
    ]
    q = p[:7] + [line(384, 78)] + heel[1:-1] + q[10:]
    yield form("蠍", 3, 36480, "曷の内側を匕に", [a, b, q, *tail])

    *rest, p, a, b, _ = original("蠟", 36520)
    border = p[:9] + [line(447, 543), line(826, 543)] + p[11:]
    person = [
        start(602, 523),
        curve((575, 456), (523, 386), (465, 337)),
        line(475, 325),
        curve((537, 360), (587, 405), (622, 446)),
        curve((672, 428), (736, 379), (764, 344)),
        curve((826, 325), (851, 410), (635, 464)),
        line(652, 482),
        curve((669, 482), (680, 489), (685, 499)),
        END,
    ]
    yield form("蠟", 2, 36520, "右上を人と冂に", [*rest[:-1], border, a, b, person])

    *rest, p = original("蠫", 36549)
    head = (
        p[:30]
        + [
            curve((333, 799), (222, 759), (118, 727)),
            line(73, 749),
            curve((68, 702), (57, 637), (35, 563)),
            line(51, 555),
            curve((91, 600), (122, 653), (137, 705)),
        ]
        + p[32:]
    )
    yield form("蠫", 1, 36549, "初画を左へ下ろす", [*rest, head])


def robes(original):
    a, b, p, l, r, h = original("衆", 36602)
    roof = p[:7] + p[28:]
    q = (
        [
            start(560, 481),
            curve((477, 330), (310, 131), (38, -23)),
            line(49, -39),
            curve((213, 37), (345, 148), (469, 257)),
        ]
        + p[11:14]
        + [line(535, 330), line(572, 381)]
        + p[16:24]
        + [
            line(587, 401),
            line(618, 427),
            curve((643, 422), (656, 429), (664, 440)),
            END,
        ]
    )
    arrow = [
        start(297, 477),
        curve((275, 429), (237, 362), (180, 312)),
        curve((144, 331), (93, 349), (56, 360)),
        line(47, 346),
        curve((116, 305), (194, 229), (207, 193)),
        curve((279, 172), (298, 249), (205, 300)),
        curve((264, 331), (327, 382), (363, 418)),
        curve((383, 415), (397, 423), (402, 432)),
        END,
    ]
    yield form("衆", 3, 36602, "下の左を点と払いに", [roof, l, r, h, q, arrow])
    q = (
        [
            start(468, 493),
            line(468, 16),
            line(400, 0),
            line(444, -79),
            curve((456, -75), (467, -65), (472, -46)),
            line(698, 65),
            line(690, 82),
            line(535, 37),
            line(535, 407),
        ]
        + p[16:25]
        + [line(559, 483), END]
    )
    yield form(
        "衆", 4, 36602, "下の中央を縦画と右上がりの画に", [a, b, roof, l, r, h, q]
    )
    box = (
        p[:5]
        + [
            line(170, 422),
            line(180, 422),
            curve((202, 422), (234, 433), (234, 443)),
            line(234, 494),
            line(762, 494),
            line(762, 422),
            line(773, 422),
            curve((795, 422), (827, 434), (827, 443)),
        ]
        + p[33:]
    )
    q = (
        [
            start(615, 479),
            curve((537, 416), (394, 330), (294, 310)),
            line(301, 296),
            line(469, 356),
        ]
        + p[11:25]
        + [curve((666, 455), (681, 458), (688, 463)), END]
    )
    yield form(
        "衆",
        5,
        36602,
        "上の皿の横を中に納める",
        [shift(a, -24, -57), b, box, l, r, h, q],
    )

    a, b, p, d, e, h, k, _j, l = original("衛", 36633)
    d = [start(696, 514), line(704, 486)] + d[2:]
    q = k[:2] + [line(386, 243), line(318, 275), line(318, 101)] + k[6:]
    yield form(
        "衛",
        4,
        36633,
        "中央の下を口にし左上に角を付ける",
        [a, b, p, d, e, h, q, window(377, 101, 489, 214), l],
    )

    a, p, b, c = original("衰", 62677, 1)
    q = p[:44] + [
        line(753, 580),
        line(909, 580),
        curve((921, 580), (931, 587), (934, 596)),
        line(850, 665),
        line(806, 610),
        END,
    ]
    yield form("衰", 4, 62677, "中を横三本と左右の縦画に", [a, q, b, c])

    a, p, k, h = original("袴", 36799)
    q = (
        a[:2]
        + [line(612, 456), line(562, 362), line(434, 362)]
        + k[1:2]
        + [
            line(547, 332),
            line(459, 126),
            curve((481, 118), (505, 117), (525, 125)),
            line(555, 195),
        ]
        + k[6:18]
        + [line(569, 225), line(612, 332)]
        + k[20:-1]
        + [line(626, 362), line(676, 456)]
        + a[2:]
    )
    yield form("袴", 2, 36799, "右下の斜めの画を上の横画につなぐ", [p, h, q])

    a, p, _, *_ = original("裺", 36956)
    arch = (
        p[:12]
        + [
            curve((492, 447), (561, 549), (606, 658)),
            line(728, 658),
            curve((763, 536), (843, 438), (928, 381)),
        ]
        + p[38:]
    )
    l = [
        start(448, 457),
        line(448, 70),
        line(456, 70),
        curve((479, 70), (507, 82), (507, 93)),
        line(507, 148),
        line(594, 148),
        curve((606, 148), (613, 154), (616, 164)),
        line(567, 208),
        line(538, 177),
        line(507, 177),
        line(507, 307),
        line(589, 307),
        curve((600, 307), (610, 313), (612, 323)),
        line(561, 365),
        line(534, 336),
        line(507, 336),
        line(507, 398),
        line(582, 441),
        curve((595, 438), (605, 441), (611, 450)),
        line(552, 495),
        line(495, 432),
        END,
    ]
    q = (
        [start(631, 554), line(631, 3)]
        + p[19:30]
        + [line(691, 517), curve((712, 521), (721, 529), (724, 544)), END]
    )
    r = [
        start(717, 452),
        line(726, 423),
        line(828, 423),
        line(828, 336),
        line(727, 336),
        line(736, 307),
        line(828, 307),
        line(828, 177),
        line(715, 177),
        line(724, 148),
        line(828, 148),
        line(828, 99),
        line(837, 99),
        curve((862, 99), (886, 113), (886, 120)),
        line(886, 412),
        curve((901, 414), (913, 423), (917, 430)),
        line(855, 482),
        line(819, 452),
        END,
    ]
    l = remap(l, lambda x, y: (x, round(62 + (y - 62) * 0.831)))
    r = remap(r, lambda x, y: (x - 29, round(102 + (y - 102) * 0.814)))
    yield form("裺", 1, 36956, "奄の下を縦画と左右の短い横画に", [a, arch, l, q, r])

    a, p, h, b, k, _, l, _, r = original("襄", 37135)
    shell = l[:5] + r[5:13] + l[13:]
    yield form(
        "襄",
        2,
        37135,
        "上の口二つを中央の縦画で分ける",
        [a, p, h, b, k, shell, window(227, 541, 466, 631), window(529, 541, 771, 631)],
    )


def corners(original):
    p, h, _ = original("西", 37274)
    yield form(
        "西",
        2,
        37274,
        "中の二画を真っ直ぐに下ろす",
        [
            p,
            h,
            window(175, 55, 359, 528),
            window(423, 55, 551, 528),
            window(614, 55, 828, 528),
        ],
    )

    p, t, a, b, c, d = original("覃", 37282)
    q = (
        p[:7]
        + [
            line(111, 112),
            line(111, 333),
            curve((128, 336), (140, 345), (144, 357)),
            line(47, 368),
            line(47, 34),
            line(57, 34),
            curve((82, 34), (111, 47), (111, 57)),
            line(111, 83),
        ]
        + p[9:]
    )
    box = t[:4] + [line(190, 498), line(808, 498)] + t[16:]
    yield form(
        "覃",
        3,
        37282,
        "上を西、下の左に縦画を加える",
        [
            q,
            box,
            a,
            b,
            c,
            window(190, 528, 349, 638),
            window(410, 528, 583, 638),
            window(645, 528, 808, 638),
        ],
    )

    a, b, p, *tail = original("覍", 37300)
    small = (
        p[:1]
        + [
            line(465, 720),
            curve((465, 705), (460, 701), (443, 701)),
            line(338, 706),
            line(338, 690),
            curve((406, 680), (433, 667), (439, 633)),
            curve((512, 642), (531, 659), (531, 717)),
        ]
        + p[35:]
    )
    right = remap(a, lambda x, y: (x + 23, round(627 + (y - 564) * 0.864)))
    left = remap(
        b, lambda x, y: (round((x - 40) * 0.882) + 39, round(612 + (y - 529) * 0.79))
    )

    def low(k):
        return remap(
            k, lambda x, y: (x, round(166 + (y - 175) * 0.795) if y > 175 else y)
        )

    q = (
        [start(220, 464)]
        + low(p[4:34])
        + [
            line(361, 487),
            curve((523, 540), (653, 611), (729, 671)),
            curve((749, 664), (762, 670), (771, 682)),
            line(684, 734),
            curve((554, 607), (295, 509), (58, 445)),
            line(65, 427),
            END,
        ]
    )
    yield form(
        "覍", 2, 37300, "小の下から長く払う", [right, left, small, q, *map(low, tail)]
    )
    a, b, c, p, d, e = original("角", 37403)
    q = (
        p[:4]
        + [
            line(207, -76),
            line(216, -76),
            curve((244, -76), (272, -60), (272, -54)),
            line(272, 179),
            line(484, 179),
            line(484, -21),
            line(496, -21),
            curve((521, -21), (547, -6), (547, 4)),
            line(547, 179),
        ]
        + p[8:]
    )
    yield form(
        "角",
        3,
        37403,
        "左と中央の縦画を真っ直ぐに下ろす",
        [a, b, window(272, 209, 484, 363), q, d, e],
    )

    *upper, p, k, h, q = original("詤", 37713)
    arch = [
        start(575, 748),
        line(583, 719),
        line(667, 719),
        curve((644, 641), (601, 560), (509, 491)),
        line(521, 478),
        curve((619, 528), (664, 589), (700, 669)),
        curve((722, 600), (798, 522), (895, 483)),
        curve((903, 513), (921, 532), (948, 539)),
        line(950, 552),
        curve((849, 583), (760, 628), (710, 719)),
        curve((731, 724), (746, 737), (752, 749)),
        line(697, 791),
        line(663, 748),
        END,
    ]
    edge = (
        [start(493, 494)]
        + k[3:6]
        + [
            line(434, 491),
            curve((434, 428), (458, 409), (554, 409)),
            line(807, 409),
            curve((910, 409), (955, 411), (955, 440)),
            curve((955, 451), (938, 460), (916, 468)),
            line(555, 464),
            curve((505, 464), (493, 472), (493, 494)),
            END,
        ]
    )
    yield form("詤", 1, 37713, "右上を入、左下を丸める", [*upper, arch, edge, h, q])

    a, b, c, d, e, p, *tail = original("該", 37743)
    high = [
        start(488, 776),
        line(496, 747),
        line(813, 747),
        curve((827, 747), (835, 753), (838, 763)),
        line(762, 830),
        line(717, 776),
        END,
    ]
    yield form(
        "該",
        2,
        37743,
        "亥の上を横二本に",
        [a, b, c, d, e, p[:11] + p[16:], high, *tail],
    )
