"""Supplementary forms of 𠀀 through 𠫓 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start
from .fragments import Strokes, fit, solid
from .singles import ink


def draw(original):
    yield from first(original)
    yield from gates(original)
    yield from river(original)
    yield from people(original)
    yield from books(original)
    yield from hooks(original)


def first(original):
    (p,) = original("正", 22573)
    (mark,) = original("・", 1651)
    left = [
        line(198, 382),
        line(198, -74),
        line(210, -74),
        curve((236, -74), (264, -58), (264, -48)),
        line(264, -29),
    ]
    for v, y in [(0, 718), (1, 588), (2, 527)]:
        head = shift(p[16:23], 0, y - 718)
        if v == 1:
            head = (
                head[:4]
                + [
                    line(542, y + 29),
                    line(542, 797),
                    curve((569, 802), (577, 812), (580, 825)),
                    line(474, 837),
                    line(474, y + 29),
                ]
                + head[4:]
            )
        q = (
            [start(474, y - 277), line(266, y - 277), line(198, y - 245)]
            + left[1:]
            + p[4:8]
            + [
                line(264, 0),
                line(264, y - 306),
                line(474, y - 306),
                line(474, y - 380),
                line(486, y - 380),
                curve((508, y - 380), (542, y - 365), (542, y - 356)),
                line(542, y),
            ]
            + head
            + [END]
        )
        yield form(
            "𠀀",
            v,
            22573,
            ["正の中央を左に折る", "正の上の縦画を出す", "正の上に丸い点、・ cid01651"][
                v
            ],
            [q] + (fit([mark], 443, 688, 567, 812) if v == 2 else []),
        )

    a, p = original("𠀋", 59404)
    tick = [
        curve((344, 310), (292, 410), (261, 535)),
        line(225, 540),
        curve((209, 494), (180, 448), (148, 420)),
        line(216, 397),
        curve((217, 411), (231, 454), (241, 490)),
        curve((270, 366), (322, 273), (392, 185)),
    ]
    yield form("𠀋", 1, 59404, "左に小さな払いを出す", [a, p[:6] + tick + p[9:]])

    (p,) = original("𠂢", 59417)
    top = (
        [start(716, 838), curve((630, 783), (483, 749), (304, 722)), line(237, 753)]
        + p[13:17]
        + [line(301, 692)]
        + p[8:10]
        + [END]
    )
    foot = [
        line(405, 47),
        line(250, 26),
        line(298, -67),
        curve((313, -65), (323, -55), (324, -40)),
        line(654, 73),
        line(650, 94),
        line(468, 57),
        line(468, 492),
    ]
    inner = (
        p[:6]
        + [curve((673, 598), (566, 559), (473, 535)), line(405, 568)]
        + foot
        + p[23:24]
        + [
            curve((622, 258), (715, 54), (863, -49)),
            curve((874, -18), (892, 0), (915, 9)),
            line(915, 21),
            curve((807, 64), (720, 162), (680, 287)),
            *p[28:],
        ]
    )
    yield form(
        "𠂢", 2, 59417, "内側の縦画に下の横画を添え、右下へ長く払う", [top, inner]
    )

    (p,) = original("𠄌", 59428)
    straight = (
        shift(p[:2], -36, 0)
        + [
            line(413, 45),
            line(247, 20),
            line(294, -72),
            curve((307, -70), (316, -60), (320, -44)),
            curve((478, 4), (663, 63), (813, 118)),
            line(807, 136),
            line(478, 55),
        ]
        + shift(p[9:], -36, 0)
    )
    yield form("𠄌", 0, 59428, "縦画の下を横切る払い", [straight])
    (a,) = original("㇂", 1838)
    yield form("𠄌", 1, 1838, "斜鈎の曲がり、㇂", [fit([a], 258, -80, 737, 837)[0]])


def gates(original):
    s = Strokes(original)
    # Each pair of short ticks marks a separate opening in the vertical column.
    base = s.cross(42, 966, -32, 0.89)
    upper_left = [
        s.post(132, 477, 737, 62, True),
        s.bend(148, 369, 313, 737),
        solid(164, 535, 387, 565),
    ]
    lower_left = [
        s.post(132, 93, 389, 62, True),
        solid(145, 359, 390, 389),
        s.bend(151, 366, -8, 181),
    ]
    upper_right = [
        s.post(575, 317, 737, 62, True),
        s.bend(606, 816, 473, 737),
        solid(584, 535, 831, 565),
    ]
    lower_right = [
        s.bend(601, 817, 90, 389),
        s.post(575, -5, 180, 62, True),
        solid(582, 150, 849, 180),
    ]
    yield s.form(
        "𠁁",
        0,
        "上下で向かい合う二組の折れ",
        [base, *upper_left, *lower_left, *upper_right, *lower_right],
    )
    left = [
        s.post(132, 477, 737, 62, True),
        s.cross(157, 459, 707, 0.62),
        s.bend(156, 350, 312, 565),
    ]
    right = [
        s.bend(538, 817, 473, 737),
        s.post(575, 306, 560, 62, True),
        solid(582, 530, 851, 560),
    ]
    yield s.form(
        "𠁁",
        2,
        "一段目の左右を開ける",
        [base, *left, *lower_left, *right, *lower_right],
    )
    top = [
        s.post(120, 477, 737, 62, True),
        s.bend(145, 815, 480, 737),
        solid(146, 530, 365, 560),
        solid(634, 530, 848, 560),
    ]
    bottom = [
        s.post(120, 96, 388, 62, True),
        solid(146, 358, 365, 388),
        solid(146, 150, 365, 180),
        s.bend(598, 815, 90, 388),
        solid(634, 150, 831, 180),
    ]
    yield s.form(
        "𠁁",
        3,
        "中央の二本を上下に通す",
        [base, *top, *bottom, solid(337, -10, 399, 726), solid(594, -10, 656, 726)],
    )


def river(original):
    s = Strokes(original)
    *_, stem, bend, end, _ = original("流", 23312)
    low = fit([bend, stem, end], 59, -83, 948, 346)
    left = [
        start(129, 787),
        line(129, 363),
        line(143, 363),
        curve((168, 363), (194, 377), (194, 386)),
        line(194, 737),
        curve((401, 744), (673, 767), (823, 794)),
        line(861, 794),
        line(776, 853),
        curve((615, 800), (339, 771), (198, 753)),
        END,
    ]
    yield s.form(
        "𠃤",
        0,
        "流 cid23312 の下に対応する三画と上の払い",
        [left, s.cross(147, 946, 562), s.cross(150, 867, 402), *low],
    )
    u = [
        start(147, 842),
        line(147, 477),
        curve((147, 411), (170, 396), (241, 396)),
        line(812, 396),
        curve((891, 396), (904, 414), (903, 437)),
        curve((902, 467), (857, 470), (783, 462)),
        line(241, 458),
        curve((215, 458), (211, 462), (211, 488)),
        line(211, 802),
        curve((232, 807), (247, 815), (247, 831)),
        END,
    ]
    yield s.form(
        "𠃤",
        1,
        "流 cid23312 の下に対応する三画と上の曲がり",
        [u, s.cross(283, 868, 730), s.cross(283, 868, 571), *low],
    )
    p, a, q = original("囘", 13117)
    h = s.cross(94, 904, 725, 0.85)
    b = s.cross(56, 952, -22, 0.87)
    for v in (0, 1):
        if v == 1:
            mid = remap(
                q, lambda x, y: (x if x < 570 else x + 23, y + 32 if y < 140 else y)
            )
            frame = (
                [
                    start(110, 761),
                    line(110, 11),
                    line(122, 11),
                    curve((144, 11), (175, 22), (175, 32)),
                ]
                + p[4:6]
                + [line(825, 7), line(838, 7), curve((859, 7), (890, 21), (890, 28))]
                + p[13:]
            )
        else:
            mid = (
                q[:4]
                + [
                    line(858, 88),
                    line(858, 126),
                    line(406, 126),
                    curve((378, 126), (368, 133), (368, 161)),
                ]
                + q[13:]
            )
            frame = (
                [start(110, 761), line(110, -84), line(175, -84)]
                + p[4:6]
                + [line(825, 9), line(838, 9), curve((859, 9), (890, 21), (890, 28))]
                + p[13:]
            )
        core = fit(
            [frame, a, mid], *((142, -11, 902, 637) if v == 0 else (165, 108, 823, 580))
        )
        frame, hole, turn = core
        if v == 0:
            # The first form joins the bottom-left corner to the long bar.
            frame = remap(
                frame,
                lambda x, y: (
                    x + (20 if x < 600 else -20),
                    y + (12 if x > 500 and y < 120 else 24 if y > 480 else 0),
                ),
            )
            turn = remap(
                turn,
                lambda x, y: (x + 6 if x < 735 else x - 20, y + 16 if y < 230 else y),
            )
            core = ink([frame, shift(hole, 6, 0), turn], 5, 2)
        else:
            # Keep both feet clear. Widen the counter with its enclosure.
            frame = remap(
                frame,
                lambda x, y: (x + (-8 if x < 430 else 8), y + (6 if y < 259 else -6)),
            )
            turn[5] = curve((684, 211), (676, 211), (660, 216))
            inner = [
                remap(
                    q,
                    lambda x, y: (
                        x - 8,
                        y + round(4.62 * (531 - y) / 427 - 6 * (y - 108) / 427),
                    ),
                )
                for q in (hole, turn)
            ]
            core = [
                frame,
                *[
                    remap(q, lambda x, y: (x + round((x - 352) * 0.0112), y))
                    for q in inner
                ],
            ]
        yield s.form(
            "𠄢",
            v,
            "囘 cid13117 "
            + ("の左下と内側の折れを接続" if v == 0 else "を上下の横画から離す"),
            [h, b, *core],
        )
    p, q = original("舛", 33241)
    stand, cap = original("亢", 9735)
    base = fit([stand], 139, -79, 922, 249)
    q = q[:4] + q[6:]
    slash = [
        start(173, 504),
        line(161, 479),
        curve((251, 382), (323, 251), (369, 129)),
        curve((447, 59), (486, 297), (173, 504)),
        END,
    ]
    for v, first in [
        (0, p),
        (
            1,
            [start(520, 536), line(520, 254)]
            + p[4:28]
            + [line(581, 284), line(581, 496)]
            + p[30:],
        ),
    ]:
        yield form(
            "𠅞",
            v,
            33241,
            "亢 cid09735 の上下に舛を入れ、右の縦画は" + ("斜め" if v == 0 else "垂直"),
            [cap, *fit([first, q, slash], 36, 253, 939, 629), *base],
        )


def people(original):
    a, b, c, d, p, side = original("佃", 9963)
    side = remap(side, lambda x, y: (round(x * 0.86), y))
    td = fit([a, b, c, d, p], 337, 359, 946, 828)
    stem = [
        start(589, 337),
        line(589, -76),
        line(602, -76),
        curve((623, -76), (652, -63), (652, -55)),
        line(652, 304),
        curve((679, 309), (685, 316), (688, 333)),
        END,
    ]
    bar = Strokes(original).cross(394, 949, 136, 0.77)
    left = [
        start(398, 307),
        curve((393, 236), (365, 138), (328, 76)),
        line(394, 56),
        curve((437, 133), (447, 213), (458, 268)),
        curve((476, 269), (490, 279), (492, 291)),
        END,
    ]
    yield form(
        "𠈷", 0, 9963, "佃の下、左を斜めに、一 cid09511", [side, *td, stem, left, bar]
    )
    through = [
        start(595, 397),
        line(595, -76),
        line(606, -76),
        curve((627, -76), (656, -63), (656, -55)),
        line(656, 397),
        END,
    ]
    short = [
        start(393, 314),
        line(393, 153),
        line(455, 153),
        line(455, 275),
        curve((477, 279), (490, 288), (490, 303)),
        END,
    ]
    yield form(
        "𠈷",
        1,
        9963,
        "佃の下、左を垂直に中央を通す、一 cid09511",
        [side, *td, through, short, Strokes(original).cross(291, 959, 137, 0.78)],
    )
    p, a, b, c = original("叓", 11873)
    for v, path in [
        (1, p),
        (
            0,
            p[:9]
            + [line(263, 281), line(199, 184), line(266, 159), line(284, 228)]
            + p[10:],
        ),
    ]:
        yield form(
            "𠉕",
            v,
            11873,
            "佃 cid09963 の人偏に叓、" + ("左の払いを加える" if not v else "払いなし"),
            [side, *fit([path, a, b, c], 297, -79, 972, 841)],
        )
    a, b, c, p, _, d, e = original("愛", 18069)
    roof = [start(179, 606)] + p[8:21] + [END]
    s = Strokes(original)
    common = [
        s.cross(398, 904, 639, 0.66),
        solid(584, 540, 645, 831),
        [
            start(584, 831),
            line(584, 784),
            line(645, 784),
            curve((668, 791), (678, 799), (679, 821)),
            END,
        ],
    ]
    for v, upper in [
        (0, [s.cross(396, 914, 744, 0.66), s.post(373, 609, 774, 58, True)]),
        (
            1,
            [
                s.cross(347, 915, 751, 0.66),
                [
                    start(424, 723),
                    line(408, 603),
                    line(463, 592),
                    line(476, 690),
                    curve((487, 693), (502, 701), (504, 710)),
                    END,
                ],
            ],
        ),
    ]:
        if v:
            base = (
                e[:3]
                + [
                    curve((371, 302), (347, 270), (313, 241)),
                    line(236, 282),
                    line(221, 267),
                    line(291, 219),
                    curve((218, 150), (134, 92), (64, 59)),
                ]
                + e[4:]
            )
        else:
            base = e
        yield form(
            "𠎹",
            v,
            18069,
            "愛の上を三横に、佃 cid09963・一 cid09511・口 cid11898",
            [side, *common, *upper, *fit([roof, a, b, c, d, base], 277, -78, 975, 595)],
        )


def books(original):
    s = Strokes(original)
    _, f = original("冈", 10953)
    p = [
        start(227, 587),
        line(236, 558),
        line(638, 558),
        curve((618, 487), (572, 415), (502, 340)),
        line(285, 444),
        line(276, 429),
        curve((340, 380), (416, 333), (465, 292)),
        curve((401, 226), (309, 159), (215, 123)),
        line(224, 107),
        curve((324, 130), (441, 196), (508, 258)),
        curve((579, 206), (632, 147), (674, 88)),
        curve((769, 58), (732, 214), (551, 305)),
        curve((595, 348), (654, 424), (711, 534)),
        curve((738, 536), (748, 542), (754, 557)),
        line(667, 626),
        line(632, 587),
        END,
    ]
    roof = (
        f[:3]
        + [line(818, -47), line(828, -47), curve((858, -47), (883, -33), (883, -23))]
        + f[10:]
    )
    yield form(
        "𠕀", 1, 10953, "冈の冂を垂直に止め、中を又に", fit([roof, p], 86, 63, 941, 674)
    )

    a, p, b, c = original("冊", 10955)
    u, q, v = original("册", 10957)
    k, _, _, _, _ = original("刪", 11197)
    yield form(
        "𠕋",
        0,
        10955,
        "冊の横画を二本に、一 cid09511",
        [
            *[
                remap(t, lambda x, y: (x, y - 92 if 366 <= y <= 471 else y))
                for t in (a, p, b, c)
            ],
            s.cross(38, 952, 535, 0.71),
        ],
    )

    def trim(x, y):
        return (
            149 + round(0.83 * (x - 149)) if x < 149 else x,
            y - 97 if 371 <= y <= 471 else y,
        )

    single = [remap(t, trim) for t in (a, p, b, c)]
    single.append(solid(173, 502, 823, 531))
    yield form("𠕋", 1, 10955, "冊の横画を二本に。上は左右の縦画で止める", single)
    book = [
        *[
            remap(t, lambda x, y: (x, y - 102 if 396 <= y <= 495 else y))
            for t in (u, q, v)
        ],
        s.cross(29, 973, 542, 0.70),
    ]
    yield form("𠕋", 2, 10957, "册の横画を二本に、一 cid09511", book)
    joined = book.copy() + [solid(200, 0, 380, 27), solid(576, -10, 789, 17)]
    joined[1] = (
        book[1][:3]
        + [line(152, -65), line(163, -65), curve((187, -65), (216, -49), (216, -39))]
        + book[1][5:15]
        + [
            line(542, 298),
            line(542, -65),
            line(553, -65),
            curve((579, -65), (606, -52), (606, -43)),
        ]
        + book[1][18:]
    )
    for v, parts in enumerate([joined, book]):
        stroke = [
            start(690, 739),
            line(690, 117),
            line(700, 117),
            curve((721, 117), (750, 132), (750, 139)),
            line(750, 700),
            curve((776, 703), (784, 713), (786, 727)),
            END,
        ]
        yield form(
            "𠛹",
            v,
            11197,
            "刪の旁に册 cid10957 の二横形、一 cid09511・"
            + ("払いを残す" if v else "縦画をそろえる"),
            [k, stroke, *fit(parts, 22, -67, 675, 792)],
        )


def hooks(original):
    *_, p = original("風", 44099)
    (q,) = original("𠫓", 59544)
    core = [
        start(520, 830),
        curve((491, 643), (426, 303), (340, 107)),
        line(215, 100),
        line(258, 15),
        curve((270, 18), (276, 24), (279, 38)),
        line(655, 113),
        curve((672, 71), (683, 40), (691, 4)),
        curve((753, -48), (792, 104), (567, 273)),
        line(552, 264),
        curve((588, 220), (621, 181), (645, 135)),
        line(377, 109),
        line(579, 784),
        curve((606, 786), (613, 800), (617, 811)),
        END,
    ]
    for v in (0, 1):
        frame = fit([p], 31, -77, 969, 704)[0]
        if v:
            frame = (
                [start(156, 641)]
                + frame[1:18]
                + [
                    line(220, 667),
                    line(220, 787),
                    curve((242, 791), (251, 800), (253, 814)),
                    line(156, 824),
                    line(156, 667),
                    line(43, 667),
                    line(52, 641),
                    END,
                ]
            )
        yield form(
            "𠘯",
            v,
            44099,
            "風の外側に厶、左上を" + ("突き出す" if v else "そろえる"),
            [frame, core],
        )

    (p,) = original("力", 11384)
    left = [
        start(232, 813),
        line(135, 836),
        curve((128, 725), (104, 607), (78, 511)),
        line(145, 498),
        line(166, 554),
    ]
    sweep = [
        start(314, 802),
        line(203, 834),
        curve((169, 693), (99, 514), (35, 427)),
        line(50, 415),
        curve((109, 470), (144, 508), (177, 554)),
    ]
    for v, t in enumerate([left, sweep]):
        head = [
            line(183 if not v else 199, 583),
            line(204 if not v else 273, 782),
            curve(
                (225 if not v else 295, 785), (230 if not v else 311, 793), t[0][1][0]
            ),
        ]
        yield form(
            "𠚣",
            v,
            11384,
            "力の左上を" + ("長い払いに" if v else "短い斜画に"),
            [t + p[4:20] + head + [END]],
        )

    _a, roof = original("勺", 11527)
    p, b = original("豖", 38653)
    outer = (
        roof[:2]
        + [
            curve((219, 641), (134, 500), (35, 396)),
            line(49, 382),
            curve((160, 461), (207, 503), (272, 614)),
        ]
        + roof[5:7]
        + [
            curve((758, 9), (745, 5), (721, 5)),
            line(702, 12),
            line(701, -9),
            curve((708, -12), (718, -35), (738, -80)),
        ]
        + roof[12:]
    )
    for v in (1, 0):
        body = p
        if not v:
            body = (
                p[:30]
                + [
                    curve((623, 175), (577, 420), (435, 564)),
                    line(498, 608),
                    line(551, 494),
                    curve((589, 362), (706, 204), (833, 81)),
                    curve((902, 57), (963, 171), (714, 311)),
                    line(670, 346),
                ]
                + p[37:41]
                + [line(636, 453), line(525, 624), line(570, 710)]
                + p[42:]
            )
        yield form(
            "𠣥",
            v,
            38653,
            "勺 cid11527 と豖、右の払いを" + ("横画" if v else "曲がり") + "から出す",
            [outer, *fit([body, b], 137, -43, 775, 544)],
        )

    tip = (
        q[:4]
        + [line(484, 454)]
        + q[5:9]
        + [
            line(502, 484),
            line(562, 633),
            curve((583, 636), (595, 646), (599, 659)),
            line(494, 680),
            line(431, 484),
        ]
        + q[14:16]
        + [line(418, 454), line(267, 201)]
        + q[18:]
    )
    yield form("𠫓", 2, 59544, "斜画を上へ延ばす", [fit([tip], 46, -54, 960, 836)[0]])
