"""Noto Serif CJK contours from 鬘, 鬼, 鹿, 麥, 鼠 and 龍, and bronze vessels."""

from .alternates import END, curve, form, line, shift, start, window
from .fragments import Strokes, fit, solid


def draw(original):
    yield from hair(original)
    yield from ghosts(original)
    yield from antlers(original)
    yield from wheat(original)
    yield from vessels(original)
    yield from rats(original)
    yield from dragons(original)


def hair(original):
    s = Strokes(original)
    a, b, c, *_, p, h, j = original("鬘", 45331)
    cap = [a, b, c, p[:3] + [line(214, 481)] + p[18:], h, j]
    net = fit(original("鬘", 45331)[3:7], 89, 115, 908, 266)
    r = original("勇", 11443)[0]
    lower = fit([r], 44, -80, 859, 160)
    for v in (0, 1):
        if v:
            head = fit(original("日", 20195), 194, 261, 812, 452)
        else:
            head = [
                s.post(201, 254, 423, 61, True),
                s.bend(210, 739, 254, 423, 62),
                s.cross(290, 703, 337, 0.34),
                s.cross(290, 709, 280, 0.34),
            ]
        yield s.form(
            "𩮺",
            v,
            "鬘 cid45331 の髟と罒、勇 cid11443 の力、"
            + ("日 cid20195" if v else "内は二横"),
            [*cap, *head, *net, *lower],
        )


def ghosts(original):
    p, a, b, c, d, mark = original("鬼", 45410)

    def left(long):
        q, *w = fit([p, a, b, c, d], 26, -78, 396, 842)
        x = q[12][1][0][0]
        right = q[25][1][0][0]
        if long:
            q = (
                q[:12]
                + [
                    line(x, 344),
                    line(x, 8),
                    curve((x, -41), (x + 16, -58), (x + 58, -58)),
                ]
                + [
                    line(832, -58),
                    curve((931, -58), (972, -55), (972, -27)),
                    curve((972, -9), (952, -13), (945, 4)),
                    line(946, 44),
                    line(934, 44),
                    curve((921, 12), (905, 1), (883, 1)),
                    curve((848, -2), (831, -2), (801, -2)),
                    line(313, -2),
                ]
                + [curve((right + 17, -2), (right, 4), (right, 22))]
                + q[25:]
            )
        return [
            q,
            *w,
            *fit([mark], right + 14, 52 if long else 67, 439 if long else 393, 273),
        ]

    a0, b0, j, k = original("難", 43266)[:4]
    b0 = (
        b0[:8]
        + [
            line(63, 306),
            line(71, 277),
            line(225, 277),
            curve((214, 171), (171, 45), (35, -54)),
            line(44, -68),
            curve((173, 3), (226, 85), (261, 199)),
            curve((294, 85), (357, 12), (464, -39)),
            curve((472, -14), (501, 1), (519, 3)),
            line(520, 13),
            curve((399, 47), (316, 159), (294, 277)),
            line(476, 277),
        ]
        + b0[28:]
    )
    u = [
        start(48, 226),
        line(35, 217),
        curve((83, 176), (94, 141), (107, 97)),
        curve((170, 60), (195, 175), (48, 226)),
        END,
    ]
    v0 = [
        start(423, 225),
        curve((419, 195), (399, 151), (376, 127)),
        line(391, 116),
        curve((392, 133), (439, 164), (462, 184)),
        curve((482, 182), (491, 190), (495, 200)),
        END,
    ]
    for v in (0, 1):
        yield form(
            "𩴴",
            v,
            45410,
            "鬼の下を"
            + ("短く、難 cid43266" if v else "右下まで引く、難 cid43266")
            + "、右下は土 cid13234",
            [
                *left(not v),
                *fit(
                    [
                        a0,
                        b0,
                        j,
                        k,
                        shift(u, -19, 13),
                        shift(v0, 27, 17),
                        solid(233, 559, 293, 697),
                    ],
                    413,
                    192 if v else 255,
                    969,
                    837,
                ),
                *fit(
                    original("土", 13234),
                    423 if v else 465,
                    -51 if v else 44,
                    945 if v else 904,
                    262 if v else 326,
                ),
            ],
        )
    p0, *tail = original("夔", 14024)
    for v in (0, 1):
        if v:
            mid = (
                p0[:46]
                + [
                    curve((504, 669), (524, 726), (537, 749)),
                    curve((550, 750), (562, 757), (565, 769)),
                    line(469, 789),
                    line(450, 633),
                ]
                + p0[65:]
            )
            l = [
                start(62, 693),
                line(284, 693),
                line(284, 681),
                line(293, 681),
                curve((319, 681), (344, 685), (344, 689)),
                line(344, 802),
                curve((364, 806), (373, 815), (374, 827)),
                line(284, 838),
                line(284, 722),
                line(54, 722),
                END,
            ]
            r = (
                [
                    start(646, 656),
                    line(657, 656),
                    curve((677, 656), (705, 668), (705, 674)),
                    line(705, 690),
                ]
                + p0[47:51]
                + [
                    line(705, 719),
                    line(705, 802),
                    curve((725, 806), (734, 815), (735, 827)),
                    line(646, 838),
                    END,
                ]
            )
            cap = [mid, l, r]
        else:
            cap = [p0]
        yield form(
            "𩵉",
            v,
            45410,
            "鬼の下を延ばす、夔 cid14024 の上は" + ("左右に分ける" if v else "二点"),
            [*left(True), *fit([*cap, *tail], 406, 55, 947, 845)],
        )


def antlers(original):
    s = Strokes(original)
    _, p, *w = original("麎", 46764)

    def upper(short):
        fold = (
            p[53:57]
            if not short
            else [
                line(118, 609),
                curve((118, 518), (108, 424), (70, 341)),
                line(83, 328),
                curve((152, 408), (179, 513), (181, 594)),
            ]
        )
        q = (
            [start(201, 418), line(238, 355)]
            + p[70:79]
            + shift(p[79:82], 0, -16)
            + p[82:83]
            + [END]
        )
        body = (
            [start(664, 384), line(828, 384)]
            + p[22:53]
            + fold
            + p[57:61]
            + shift(p[61:64], 0, -15)
            + p[64:65]
            + [curve((573, 396), (586, 384), (664, 384)), END]
        )
        return [body, q, *w[:5]]

    a, b = original("开", 17160)
    for v in (0, 1):
        cap = upper(False)
        if v:
            body = [
                a[:13]
                + [
                    line(496, 386),
                    curve((510, 386), (520, 393), (526, 402)),
                    line(460, 463),
                    line(419, 415),
                    line(372, 415),
                    line(373, 723),
                    line(622, 723),
                    line(622, 415),
                    line(549, 415),
                    line(558, 386),
                ]
                + a[13:]
            ]
        else:
            body = [a, b]
        yield form(
            "𪊑",
            v,
            46764,
            "鹿の下の开 cid17160 は" + ("横画を分ける" if v else "一続き"),
            [*cap, *fit(body, 169, -79, 962, 360)],
        )
    _, b, c, d = original("旨", 20198)
    for v in (0, 1):
        body = [
            [
                start(336, 335),
                line(238, 329),
                line(238, 250),
                curve((238, 211), (254, 203), (346, 203)),
                line(730, 203),
                curve((888, 203), (925, 209), (925, 233)),
                curve((925, 244), (913, 250), (894, 254)),
                line(892, 299),
                line(881, 299),
                curve((867, 260), (857, 254), (841, 254)),
                line(362, 254),
                curve((311, 254), (301, 254), (301, 271)),
                line(301, 278),
                curve((483, 286), (687, 305), (791, 321)),
                curve((819, 319), (842, 320), (854, 327)),
                line(775, 342),
                curve((658, 337), (447, 312), (301, 297)),
                line(301, 318),
                curve((324, 321), (332, 327), (336, 335)),
                END,
            ]
        ]
        if v:
            body.extend(
                [
                    s.post(215, -75, 152, 65, True),
                    s.bend(227, 778, -73, 152, 64),
                    s.cross(263, 736, 44, 0.55),
                    solid(257, -38, 793, -9),
                ]
            )
        else:
            body.extend(fit([b, c, d], 236, -77, 849, 185))
        yield s.form(
            "𪊨",
            v,
            "麎 cid46764 の鹿と旨 cid20198、左の払いを"
            + ("短く、内の横を切る" if v else "長く、横を通す"),
            [*upper(v), *body],
        )


def wheat(original):
    _, p, r = original("麥", 46829)
    b, a, *_ = original("麦", 46832)
    for v in (0, 1):
        low = (
            [a, b]
            if v
            else [
                a,
                b[:10]
                + [
                    curve((743, -54), (1190, -65), (1756, -58)),
                    curve((1774, -30), (1845, -2), (1907, 1)),
                    line(1907, 14),
                    curve((1150, -4), (821, 11), (559, 89)),
                ]
                + b[14:],
            ]
        )
        yield form(
            "𪍇",
            v,
            46829,
            "麥の來と麦 cid46832 の下部、隹 cid43176 の下"
            + ("をあける" if v else "まで払う"),
            [
                *fit([p, r], 23, 179, 489, 839),
                *fit(low, 26, -74, 474 if v else 960, 315),
                *fit(original("隹", 43176), 459, -71 if v else 117, 959, 836),
            ],
        )


def vessels(original):
    s = Strokes(original)
    a, b, c, p, d, e = original("鼎", 47076)
    hook = original("冂", 10946)[0]
    for v in (0, 1, 2):
        left = shift(p[7:10], 0, 184)
        frame = (
            p[10:18]
            + [
                line(138, 292),
                line(149, 292),
                curve((175, 292), (201, 301), (201, 312)),
            ]
            + p[21:23]
            + [line(368, 216), line(166, 216), line(166, 188), line(368, 188)]
        )
        if v == 1:
            leg = [
                start(147, 251),
                line(147, 216),
                curve((143, 96), (127, 13), (95, -74)),
                line(107, -79),
                curve((170, -19), (208, 88), (208, 216)),
                END,
            ]
        else:
            leg = s.post(135, -77, 216, 61, True)
        corner = [start(368, 106), *left[1:], *frame, END]
        right = [start(563, 352), *shift(a[1:4], 0, 183), line(628, 188)]
        right += (
            (
                [line(810, 188)]
                + shift(hook[6:13], -9, 2)
                + [line(876, 166)]
                + shift(hook[14:17], -9, -534)
            )
            if v != 2
            else [line(810, 188)] + shift(a[6:9], 39, 0) + [line(873, 216)]
        )
        right += [line(628, 216), *a[15:]]
        yield s.form(
            "𪔂",
            v,
            "鼎 cid47076、"
            + ("右は垂直" if v == 2 else "冂 cid10946 の鉤")
            + "、左を"
            + ("払う" if v == 1 else "立てる"),
            [b, c, d, e, leg, corner, right],
        )
    cap = [
        s.cross(78, 937, 621, 0.74),
        s.cross(165, 857, 715, 0.69),
        [
            start(463, 840),
            line(463, 629),
            line(528, 629),
            line(528, 803),
            curve((548, 805), (559, 817), (562, 829)),
            END,
        ],
    ]
    body = [
        s.post(296, 330, 554, 61, True),
        s.bend(316, 651, 330, 554, 61),
        s.cross(326, 614, 471, 0.42),
        s.cross(326, 614, 417, 0.42),
        solid(346, 361, 671, 390),
    ]
    left = (
        p[:15]
        + [line(201, 534), curve((222, 539), (231, 548), (233, 559)), line(138, 569)]
        + p[18:]
    )
    right = (
        a[:20]
        + [line(862, 538), curve((883, 543), (895, 551), (896, 562)), line(798, 574)]
        + a[23:]
    )
    yield s.form(
        "𪔄",
        1,
        "鼎 cid47076 に土、内側の二横を右で切る",
        [*cap, *body, *fit([left, right], 47, -80, 959, 512)],
    )
    yield form(
        "𪔍",
        1,
        47086,
        "鼓の下に丰 cid09576、縦画の末をはねない",
        [
            *fit(original("鼓", 47086), 34, 351, 966, 836),
            *fit(original("丰", 9576), 96, -76, 914, 338),
        ],
    )


def rats(original):
    a, b, _, d, e, f, g, _, h, _ = original("鼥", 47122)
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
    left = [a, b, d, shift(e, 10, 0), shift(f, 10, 0), g, tail, h]
    for ch, desc, parts, box in [
        ("𪕍", "絅 cid30814 の冋", original("絅", 30814)[2:5], (492, 99, 956, 827)),
        ("𪕤", "妟 cid14288", original("妟", 14288), (465, 111, 997, 822)),
        ("𪖅", "賁 cid38826", original("賁", 38826), (464, 111, 980, 835)),
    ]:
        yield form(
            ch, 1, 47122, "鼥の鼠の右を下に引き、" + desc, [*left, *fit(parts, *box)]
        )


def dragons(original):
    s = Strokes(original)
    a, b, _c, d, e, f = original("齊", 47207)
    head = fit([a, b, e, f], 43, 466, 966, 837)
    for v in (0, 1):
        left = d[:4] + [curve((251, -9), (292, 93), (292, 202))] + d[14:]
        right = [start(728, -76), *d[7:12], END]
        legs = fit([left, right], 82, -80, 860, 434)
        if v:
            legs = [
                shift(d[:1], 0, 116)
                + d[1:4]
                + [curve((279, -8), (292, 112), (292, 283)), line(728, 283)]
                + d[6:9]
                + shift(d[9:13], 0, 116)
                + [line(292, 387)]
                + shift(d[14:], 0, 116),
                window(292, 312, 728, 358),
            ]
        core = original("月", 20657) if v else original("肙", 32426)[:3]
        yield form(
            "𪗇",
            v,
            47207,
            "齊の下に" + ("月 cid20657" if v else "肙 cid32426、二横を除く"),
            [*head, *legs, *fit(core, 235 if v else 332, -72, 703, 239 if v else 391)],
        )
    a, b, p, h, j, k = original("龍", 47367)
    t, r, z = original("今", 9797)
    bar = original("令", 9833)[2]
    for ch in ("𪚕", "𪚙"):
        second = ch == "𪚙"
        cover = fit([r, t], 39, 536, 972, 849)
        if second:
            cap = fit([bar], 198, 432, 834, 563)
        else:
            cap = fit([z], 186, 421, 828, 571)
        for v in (0, 1):
            top = (
                [a, b]
                if not v
                else [
                    a,
                    [start(53, 726)] + b[3:20] + [END],
                    s.cross(95, 460, 790, 0.59),
                ]
            )
            yield s.form(
                ch,
                v,
                "今 cid09797 の下に龍 cid47367、左上は"
                + ("二横" if v else "立")
                + ("、令 cid09833 の折れ" if second else ""),
                [
                    *cover,
                    *cap,
                    *fit([*top, j, h, k], 64, -80, 497, 396),
                    *fit([p], 532, -64, 959, 399),
                ],
            )
