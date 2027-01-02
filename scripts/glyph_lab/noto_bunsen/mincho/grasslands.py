"""Distinguish the closures, strokes and dots in supplementary kanji."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .first_strokes import twins_part
from .fragments import Strokes, fit, solid
from .singles import ink


def draw(original):
    yield from writing(original)
    yield from ranking(original)
    yield from heads(original)
    yield from stores(original)
    yield from lattices(original)
    yield from roofs(original)
    yield from robes(original)
    yield from frames(original)
    yield from hides(original)


def upright(x, bottom, top):
    return [
        start(x, top),
        line(x, bottom),
        line(x + 62, bottom),
        line(x + 62, top - 36),
        curve((x + 85, top - 32), (x + 94, top - 24), (x + 98, top - 10)),
        END,
    ]


def writing(original):
    s = Strokes(original)
    p, a, b = original("肅", 32388)
    for v in (0, 1):
        upper = [p[:13] + p[44:47] + p[75:], a, b]
        level = 419 if not v else 343
        cap = fit(upper, 43, -79, 952, 840)
        if v:
            cap.append(s.cross(100, 892, 398, 0.51))
        frame = [s.post(103, -72, level, 60, True), s.bend(128, 818, -73, level, 60)]
        for x in (178, 542):
            frame.extend(
                [
                    upright(x + 85, level - 161, level - 56),
                    s.cross(x, x + 260, level - 177, 0.55),
                    s.cross(x, x + 260, level - 262, 0.55),
                    solid(x + 85, -57, x + 147, level - 246),
                ]
            )
        yield s.form(
            "𮌆",
            v,
            "肅 cid32388、四つの丁、中央の横画を" + ("増やす" if v else "省く"),
            [*cap, *frame],
        )
    f = original("冂", 10946)
    p = original("久", 9605)[0]
    for v in (0, 1):
        arm = [
            curve((754, 384), (850, 242), (900, 116)),
            curve((1030, 19), (1043, 308), (631, 492)),
        ]
        if v:
            body = (
                [
                    start(440, 1320),
                    line(321, 1360),
                    curve((270, 940), (180, 619), (55, 297)),
                ]
                + p[3:9]
                + arm
                + p[13:18]
                + [
                    curve((388, 837), (377, 1060), (405, 1236)),
                    curve((427, 1238), (438, 1281), (440, 1320)),
                    END,
                ]
            )
        else:
            body = (
                [start(78, 681), line(90, 638)]
                + p[5:9]
                + arm
                + p[13:17]
                + [line(573, 681), END]
            )
        inner = fit([body], 186, 71, 816, 834 if v else 511)
        if not v:
            inner.append(upright(464, 455, 839))
        yield form(
            "𮌇",
            v,
            10946,
            "冂に久 cid09605、初めを" + ("払う" if v else "縦画に"),
            [*fit(f, 109, -78, 916, 739), *inner],
        )


def ranking(original):
    s = Strokes(original)
    a, b, *_ = original("共", 10923)
    for v in (0, 1, 2):
        arms = [upright(136, 335, 771), upright(307, 255, 838), upright(641, 267, 834)]
        strokes = []
        for y in (477, 667):
            if v == 1 or v == 0 and y == 667:
                strokes.append(
                    [
                        start(427, y - 13),
                        line(424, y - 32),
                        curve((603, y - 22), (776, y + 10), (883, y + 46)),
                        curve((897, y + 42), (911, y + 43), (918, y + 51)),
                        line(855, y + 107),
                        curve((748, y + 51), (601, y + 5), (427, y - 13)),
                        END,
                    ]
                )
            else:
                strokes.append(s.cross(421, 939, y + (23 if v == 2 else -33), 0.74))
            if v == 1 or v == 0 and y == 667:
                strokes[-1] = remap(
                    strokes[-1],
                    lambda x, y, v=v: (
                        x,
                        y + round(10 * (x - 659) / 36) - (37 if v else 0),
                    ),
                )
        yield s.form(
            "𭁈",
            v,
            "共 cid10923 の八、右上は" + ("一斜一横", "二斜", "二横")[v],
            [*arms, *strokes, s.cross(61, 963, 175), *fit([a, b], 45, -74, 966, 141)],
        )


def grass(p, split):
    if not split:
        return [p]
    return [
        p[:7]
        + [
            line(457, 704),
            curve((470, 704), (482, 708), (486, 719)),
            line(429, 773),
            line(394, 734),
        ]
        + p[21:],
        [start(521, 704)] + p[7:21] + [line(511, 734), END],
    ]


def heads(original):
    s = Strokes(original)
    a, b, c, p, _ = original("荒", 33937)
    for v in (0, 1, 2):
        top = grass(p, v == 2)
        person = original("人", 9779)[0]
        body = (
            fit(
                [
                    [
                        start(485, 832),
                        line(346, 843),
                        curve((319, 504), (219, 230), (24, -22)),
                        line(40, -67),
                        curve((261, 130), (399, 335), (475, 612)),
                        curve((538, 347), (652, 87), (859, -66)),
                        *remap(
                            person[7:9],
                            lambda x, y: (x, 125 + (y + 21) * 2 + 2 * (x - 963)),
                        ),
                        curve((752, 243), (590, 427), (494, 716)),
                        curve((534, 736), (550, 748), (566, 787)),
                        END,
                    ]
                ],
                244,
                412,
                782,
                632,
            )
            if not v
            else fit(original("爻", 25658)[1:], 256, 413, 779, 605)
        )
        yield s.form(
            "𮎰",
            v,
            "荒 cid33937 の上に"
            + ("人 cid09779" if not v else "爻 cid25658 の上部")
            + "、草冠は"
            + ("二つ" if v == 2 else "一続き"),
            [
                *top,
                a,
                b,
                c,
                s.post(160, 300, 615, 61),
                s.cross(187, 916, 347, 0.67),
                *body,
            ],
        )
    for v in range(4):
        # The opening in the two-part grass radical must survive reduction.
        # Retain the dot terminals of the two people when fitting them.
        if not v:
            left, right = fit(grass(p, True), 55, 606, 948, 839)
            base = [
                remap(left, lambda x, y: (x - round(max(0, x - 380) * 0.33), y)),
                remap(right, lambda x, y: (x + round(max(0, 620 - x) * 0.26), y)),
            ]
            people = ink(
                [
                    *fit(twins_part(original), 93, 248, 418, 551),
                    *fit(twins_part(original), 555, 253, 872, 551),
                ],
                5,
                5,
            )
            spine = upright(461, -72, 622)
            bars = [s.cross(67, 933, 182, 0.64), s.cross(48, 955, 70)]
        else:
            base = fit(grass(p, False), 55, 662, 948, 839)
            top, lower, middle, extra = (
                (687, -4, 5, 1),
                (570, 3, 13, 5),
                (398, 12, -16, 1),
            )[v - 1]
            people = ink(
                [
                    *fit(twins_part(original), 94, 272 + lower, 418, 498 + middle),
                    *fit(twins_part(original), 565, 276 + lower, 889, 501 + middle),
                ],
                extra,
                extra,
            )
            spine = upright(461, -72, top)
            bars = [
                s.cross(67, 933, 211 + lower, 0.64),
                s.cross(48, 955, 99 + lower),
                s.cross(78, 934, 540 + middle),
            ]
        yield s.form(
            "𬜻",
            v,
            "荒 cid33937 の草冠と人 cid09779 二つ、"
            + (
                "草冠を分け横二本",
                "横三本、初めの横に縦を通す",
                "初めの横から縦を下ろす",
                "人の中から縦を下ろす",
            )[v],
            [*base, *people, spine, *bars],
        )


def stores(original):
    s = Strokes(original)
    p = original("藏", 35409)[5]
    mark = original("藏", 35409)[0]
    pts = original("弱", 17259)[:2]
    for v in (0, 1):
        if not v:
            cap = p[:41]
        if v:
            cap = p[:21] + [line(513, 739), line(519, 710), line(594, 710)] + p[33:41]
            left = (
                [
                    start(42, 739),
                    line(48, 710),
                    line(335, 710),
                    line(335, 629),
                    line(345, 629),
                    curve((365, 629), (396, 639), (398, 645)),
                    line(398, 710),
                    line(457, 710),
                    curve((468, 710), (480, 716), (482, 725)),
                    line(429, 770),
                    line(404, 739),
                    line(398, 739),
                ]
                + p[22:26]
                + [END]
            )
        body = (
            cap
            + [line(229, 255)]
            + p[59:64]
            + [
                curve((654, 392), (677, 233), (697, 163)),
                curve((624, 58), (535, -20), (465, -65)),
            ]
            + p[75:]
        )

        def corner(right, y):
            return [
                start(350, y),
                line(359, y - 28),
                line(right - 3, y - 28),
                line(right - 21, y - 135),
                line(right + 34, y - 135),
                line(right + 59, y - 41),
                line(right + 80, y - 28),
                line(right + 25, y + 30),
                line(right - 8, y),
                END,
            ]

        frame = [
            s.post(331, -35, 463, 55, True),
            corner(476, 463),
            corner(519, 329),
            corner(564, 196),
            solid(344, 58, 589, 86),
        ]
        yield s.form(
            "𮐼",
            v,
            "藏 cid35409 の草冠を"
            + ("分ける" if v else "通す")
            + "、弱 cid17259 の二点、左下の囲みを三段に",
            [
                body,
                mark,
                *([left] if v else []),
                *ink(fit(pts, 19, 176, 204, 552), 6, 6),
                *frame,
            ],
        )


def grid(original, s, v):
    a = original("尿", 15787)[3]
    top = [s.cross(62, 930, 738)]
    p = (
        [start(154, 594), line(154, 384)]
        + a[2:5]
        + [
            line(807, 310),
            line(807, 264),
            line(816, 264),
            curve((837, 264), (871, 276), (871, 287)),
            line(871, 552),
            curve((890, 555), (903, 562), (911, 571)),
            line(832, 634),
            line(800, 594),
            line(225, 594),
            line(154, 626),
            END,
        ]
    )
    p[4] = curve((201, 87), (215, 192), (215, 310))
    cells = [
        p,
        window(215, 339, 475, 442),
        window(539, 339, 807, 442),
        window(215, 471, 475, 565),
        window(539, 471, 807, 565),
    ]
    if not v:
        cells.append(solid(475, 574, 539, 758))
    return [*top, *cells]


def lattices(original):
    s = Strokes(original)
    a, b = original("虎", 35723)[:2]
    for v in (0, 1):
        top = grid(original, s, v)
        legs = (
            [a, b]
            if v
            else [
                [start(389, 256)]
                + b[1:4]
                + [line(600, 233)]
                + a[1:13]
                + [
                    line(665, 221),
                    curve((685, 226), (698, 232), (704, 242)),
                    line(626, 303),
                    line(591, 263),
                    line(453, 263),
                    line(389, 294),
                    END,
                ]
            ]
        )
        yield s.form(
            "𮓙",
            v,
            "尿 cid15787 の尸を田に、虎 cid35723 の下"
            + ("は二つに" if v else "を結ぶ"),
            [*top, *fit(legs, 199, -81, 939, 238)],
        )
        yield s.form(
            "𮓜",
            v,
            "尿 cid15787 の尸に巾 cid16701、上の横画を" + ("離す" if v else "つなぐ"),
            [*top, *fit(original("巾", 16701), 261, -78, 933, 255)],
        )


def roofs(original):
    s = Strokes(original)
    t = original("冖", 10973)[0]
    foot = fit(original("勿", 11533), 197, -80, 890, 421)
    sl = [
        start(407, 289),
        curve((523, 131), (706, 30), (894, 4)),
        curve((916, 36), (942, 54), (965, 61)),
        line(966, 72),
        curve((751, 82), (557, 151), (419, 301)),
        END,
    ]
    for v in (0, 1):
        top = grid(original, s, False)
        if v:

            def raise_part(x, y):
                return x, round(424 + (y - 310) * 0.84) if y > 240 else y

            cap = [
                top[0],
                *[remap(k, raise_part) for k in top[1:6]],
                solid(475, 626, 539, 756),
            ]
        else:
            arch = (
                [start(154, 671), line(154, 451)]
                + top[1][2:4]
                + [
                    curve((201, 89), (217, 265), (217, 451)),
                    line(217, 626),
                    line(855, 626),
                ]
                + shift(t[7:9], 0, 149)
                + shift(t[9:13], 0, 113)
                + [line(226, 656), line(154, 688), END]
            )
            cap = [
                top[0],
                arch,
                solid(475, 418, 539, 754),
                s.cross(278, 795, 519, 0.63),
                s.cross(254, 902, 402, 0.53),
            ]
        yield s.form(
            "𠁅",
            v,
            "尿 cid15787、冖 cid10973 の折れ"
            + ("を田に" if v else "に二横")
            + "、勿 cid11533 に右払い",
            [*cap, *foot, sl],
        )
    _, b, _, p, u, _ = original("宻", 15541)
    c, d = original("密", 15560)[:2]
    cap = original("寧", 15631)[9]
    yield form(
        "𮔉",
        1,
        15541,
        "宻の又、密 cid15560 の二点、寧 cid15631 の宀に虫 cid35789",
        [
            cap,
            *fit([p, u, b], 59, 276, 954, 667),
            *fit([d], 756, 410, 913, 545),
            *fit([c], 388, 470, 563, 586),
            *fit(original("虫", 35789), 64, -79, 936, 331),
        ],
    )
    a, b, p, d, h, *rest = original("𫟘", 61603)
    top = (
        [start(408, 793)]
        + shift(p[1:5], 0, -42)
        + shift(p[5:22], 0, -28)
        + shift(p[22:28], 0, -42)
        + [line(466, 793), END]
    )
    counter = shift(h[:2], 0, -28) + shift(h[2:-1], 0, -42) + [END]
    yield s.form(
        "𫟘",
        2,
        "𫟘 cid61603 の五の上に横一画",
        [
            a,
            b,
            top,
            d,
            counter,
            *fit(rest, 307, -70, 701, 523),
            s.cross(313, 650, 772, 0.62),
        ],
    )


def robes(original):
    p = original("艮", 33452)[0]
    arch = original("厂", 11750)[0]
    for v in (0, 1):
        inner = (
            [p, window(279, 398, 722, 740)]
            if not v
            else [
                [start(213, 420)]
                + p[1:27]
                + [
                    line(262, 769),
                    line(271, 741),
                    line(722, 741),
                    line(722, 398),
                    line(279, 398),
                    END,
                ]
            ]
        )
        yield form(
            "𫝕",
            v,
            11750,
            "厂、艮 cid33452 を一段に" + ("して左上を開く" if v else ""),
            [arch, *fit(inner, 170, -80, 944, 622)],
        )
    trail = original("迩", 40180)[2::3]
    head = fit(original("白", 27572), 409, 465, 853, 840)
    for v in (0, 1, 2):
        a = original("空", 29278)[1]
        if v == 2:
            bend = a[:31] + a[36:]
            mid = fit([bend], 286, 227, 928, 470)
        else:
            mid = fit(original("冖", 10973), 287, 338, 948, 476)
            if v:
                l, r = original("八", 10910)
                r = [
                    start(307, 773),
                    line(314, 682),
                    line(551, 682),
                    curve((624, 338), (704, 112), (881, -42)),
                    curve((902, 52), (938, 126), (981, 149)),
                    line(982, 179),
                    curve((780, 300), (701, 505), (629, 723)),
                ] + r[7:]
                mid.extend(fit([l, r], 284, 191, 946, 370))
            else:
                l, r = original("穴", 29262)[:2]
                r = [
                    r[0],
                    line(569, 464),
                    curve((631, 211), (718, 25), (887, -95)),
                    curve((898, -36), (937, 36), (990, 58)),
                    line(992, 86),
                    r[5],
                    END,
                ]
                mid.extend(fit([l, r], 289, 185, 940, 377))
        yield form(
            "𫟪",
            v,
            40180,
            "迩の辶、白 cid27572 と"
            + (
                "冖 cid10973、穴 cid29262 の両払い",
                "冖 cid10973 に八 cid10910",
                "空 cid29278 の儿",
            )[v]
            + "に口 cid11898",
            [
                *trail,
                *head,
                solid(592, 433, 653, 513),
                *mid,
                *fit(original("口", 11898), 413, 52, 838, 240 if v != 2 else 221),
            ],
        )


def frames(original):
    s = Strokes(original)
    p = original("面", 43571)[0]
    lid = fit([p, window(180, 33, 817, 554)], 47, 310, 948, 828)
    yield form(
        "𮧊",
        0,
        43571,
        "面の内側に口 cid11898、下は且 cid09541",
        [
            *lid,
            *fit(original("口", 11898), 322, 412, 698, 600),
            *fit(original("且", 9541), 51, -42, 960, 296),
        ],
    )
    p = original("荒", 33937)[3]
    p = remap(p, lambda x, y: (x, y - 50 if y < 660 else y + 6))
    yield s.form(
        "𮧓",
        1,
        "荒 cid33937 の草冠に一、口と十 cid11661",
        [
            p,
            s.cross(83, 914, 551, 0.69),
            *fit(original("口", 11898), 191, 223, 821, 516),
            *fit(original("十", 11661), 43, -80, 952, 277),
        ],
    )
    for v in (0, 1):
        p = original("韋", 43743)
        cap = [
            upright(437, 398, 835),
            s.bend(169, 765, 478, 727),
            solid(188, 494, 783, 523),
        ]
        if not v:
            cap[0] = upright(437, 257, 835)
        foot = (
            [
                start(568, 187),
                line(568, 74),
                line(199, 74),
                line(220, 124),
                curve((241, 127), (251, 133), (253, 146)),
                line(159, 165),
                line(94, -7),
                line(159, -15),
                line(187, 45),
                line(568, 45),
                line(568, -78),
                line(581, -78),
                curve((605, -78), (632, -63), (635, -57)),
                line(635, 45),
            ]
            + shift(p[1][12:17], 24, -44)
            + [line(635, 187), END]
        )
        yield s.form(
            "𮧰",
            v,
            "韋 cid43743 の下を左に折る、口の中央を" + ("空ける" if v else "通す"),
            [*cap, *fit(p[4:], 163, 232, 879, 468), s.cross(67, 909, 171, 0.68), foot],
        )


def hides(original):
    s = Strokes(original)
    g = grid(original, s, True)
    p = (
        [start(154, 685), line(154, 397)]
        + g[1][2:4]
        + [curve((201, 87), (215, 208), (215, 354)), line(215, 654), END]
    )
    head = [
        p,
        upright(436, 645, 845),
        s.cross(186, 944, 639, 0.80),
        s.bend(180, 827, 268, 497, 61),
        solid(186, 309, 855, 338),
        upright(382, 323, 594),
        upright(611, 323, 594),
    ]
    for v in (0, 1):
        legs = (
            fit(original("魚", 45488)[:4], 194, -75, 938, 231)
            if v
            else [
                *fit(twins_part(original), 171, -65, 540, 239),
                *fit(twins_part(original), 561, -65, 952, 239),
            ]
        )
        yield s.form(
            "𮭱",
            v,
            "尿 cid15787 の左払い、下に"
            + ("魚 cid45488 の四点" if v else "人 cid09779 二組"),
            [*head, *legs],
        )
    bounds = original("丙", 9549)
    top = [*fit(bounds, 42, 543, 476, 834), *fit(bounds, 498, 543, 951, 834)]
    g = grid(original, s, True)
    arch = (
        [start(145, 499), line(145, 308)]
        + g[1][2:4]
        + [curve((206, 79), (208, 223), (208, 306)), line(208, 457), END]
    )
    p = original("來", 10063)[0]
    for v in (0, 1):
        l = 400 if v else 385
        r = 635 if v else 600
        bars = [
            s.cross(175, 942, 455, 0.61),
            s.bend(179, 816, 155, 360, 61),
            solid(186, 170, 850, 199),
            solid(l, -73, l + 61, 470),
            solid(r, -73, r + 61, 470),
        ]
        if not v:
            lower = [
                *fit([[start(464, 429)] + p[17:20] + [END]], 85, -75, 413, 190),
                *fit(
                    [
                        [start(530, 361)]
                        + p[24:27]
                        + [curve((718, 92), (604, 212), (565, 377)), END]
                    ],
                    641,
                    -73,
                    961,
                    190,
                ),
            ]
        else:
            lower = [
                *fit(original("丶", 9586), 434, -39, 618, 135),
                *fit(original("丶", 9586), 677, -39, 901, 139),
            ]
        yield s.form(
            "𮭹",
            v,
            "丙 cid09549 二組、尿 cid15787 の左払いと"
            + ("丶 cid09586 二点" if v else "來 cid10063 の両払い"),
            [*top, arch, *bars, *lower],
        )
