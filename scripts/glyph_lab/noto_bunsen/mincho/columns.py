"""Opposed arms, forms of 𠔥, mouths and earth in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start
from .bent_mouths import component
from .centre_boxes import pair as stacked_mouths
from .fragments import Strokes, fit, solid


def draw(original):
    yield from opposed(original)
    yield from parallel(original)
    yield from mouths(original)
    yield from soil(original)


def opposed(original):
    _, _, p = original("與", 33203)
    *_, mark = original("㐫", 2489)
    a, eye = original("巳", 16686)
    (b,) = original("㔾", 2783)
    *_, side = original("佃", 9963)
    s = Strokes(original)
    left = (
        [start(145, 208), line(159, 208), curve((176, 208), (206, 218), (208, 228))]
        + remap(p[50:68], lambda x, y: (x - 25 if x > 345 else x, y))
        + [END]
    )
    right = (
        [start(850, 208)]
        + remap(p[7:23], lambda x, y: (x + 43 if x <= 675 else x, y))
        + [
            line(788, 178),
            line(800, 178),
            curve((828, 178), (850, 194), (850, 208)),
            END,
        ]
    )
    mark = mark[:2] + [
        curve((366, 485), (418, 407), (473, 335)),
        mark[3],
        mark[4],
        curve((356, 127), (470, 201), (538, 271)),
        curve((576, 215), (611, 151), (626, 96)),
        curve((747, 48), (791, 178), (614, 353)),
        curve((654, 414), (694, 476), (719, 537)),
        curve((743, 536), (752, 541), (756, 552)),
        line(603, 588),
        curve((583, 522), (556, 466), (517, 412)),
        mark[12],
        END,
    ]
    center = [
        s.post(378, 201, 739, 54, True),
        s.bend(396, 598, 192, 746, 54),
        solid(397, 265, 619, 294),
        [
            start(458, 733),
            line(486, 847),
            line(578, 826),
            curve((576, 804), (562, 801), (543, 802)),
            line(491, 732),
            END,
        ],
        *fit([mark], 441, 305, 589, 699),
    ]
    sweep = [
        start(430, 390),
        curve((369, 303), (215, 172), (37, 111)),
        line(45, 98),
        curve((220, 131), (395, 227), (484, 346)),
        curve((505, 343), (516, 350), (521, 362)),
        END,
    ]
    trail = [
        start(610, 310),
        curve((660, 204), (791, 109), (919, 56)),
        curve((925, 81), (944, 105), (966, 110)),
        line(968, 123),
        curve((812, 154), (683, 234), (629, 309)),
        END,
    ]
    for ch, useside in [("𠑗", True), ("𠨧", False)]:
        l = 259 if useside else 26
        right_edge = 975
        box = fit([left, right, *center], l + 58, 444, right_edge - 62, 844)
        arms = fit([sweep, trail], l, 99, right_edge, 451)
        cross = s.cross(l + 26, right_edge - 14, 350, 0.70)
        for v in (0, 1):
            full = bool(v) != useside
            low = fit(
                [a, eye] if full else [b],
                l + round((960 - l) * 0.218),
                -73,
                right_edge - 82,
                251,
            )
            low = [
                remap(
                    t,
                    lambda x, y: (
                        x,
                        y if y < -53 or y > 108 else y + round(0.14 * (108 - y)),
                    ),
                )
                for t in low
            ]
            if not full:
                low = [
                    low[0][:15]
                    + [line(low[0][14][1][0][0], 113)]
                    + remap(
                        low[0][16:22], lambda x, y: (x, round(112 + (y - 98) * 1.40))
                    )
                    + low[0][22:]
                ]
            yield form(
                ch,
                v,
                33203,
                "與と㐫 cid02489 の上部、一 cid09511・口 cid11898、"
                + ("佃 cid09963 の人偏、" if useside else "")
                + ("下を巳 cid16686" if full else "下を㔾 cid02783"),
                ([remap(side, lambda x, y: (round(x * 0.84), y))] if useside else [])
                + [*box, *arms, cross, *low],
            )


def parallel(original):
    a, _, p, *_ = original("兼", 10937)
    s = Strokes(original)
    _, left, _ = original("公", 10913)
    dots = fit(original("灬", 24714), 54, -80, 952, 163)
    pair = fit([left], 30, 533, 354, 810)
    angle = [
        start(396, 797),
        line(404, 768),
        line(594, 768),
        curve((656, 646), (786, 554), (910, 510)),
        curve((919, 534), (940, 556), (965, 559)),
        line(969, 574),
        curve((842, 597), (693, 677), (629, 756)),
        curve((648, 759), (670, 763), (681, 773)),
        line(603, 840),
        line(564, 797),
        END,
    ]
    top = [a, [start(656, 839)] + p[1:4] + p[49:]]
    right = [
        start(160, 172),
        curve((129, 90), (81, 6), (24, -50)),
        line(38, -64),
        curve((94, -27), (146, 27), (182, 92)),
        curve((234, 53), (299, 0), (331, -58)),
        curve((403, -80), (430, 58), (195, 108)),
        line(208, 132),
        curve((225, 133), (238, 139), (239, 151)),
        END,
    ]
    for v in (0, 1, 2, 3, 4, 5, 8):
        arch = v in (2, 3, 4)
        fire = v in (0, 3, 4, 5)
        long = v in (3, 5, 8)
        if arch:
            head = [*pair, angle, s.cross(253, 641, 615, 0.72)]
        else:
            head = top
        x = 305 if not arch else 318
        y = 466 if arch else 511
        cap = 634 if arch else 646
        lines = [
            s.bend(110 if not arch else 183, 795, 164, y),
            solid(130 if not arch else 153, 220, 837, 249),
            solid(x, 222, x + 59, cap),
            solid(x + 214, 222, x + 273, cap),
        ]
        if long:
            lines.append(s.cross(54, 960, 325 if arch else 349, 0.7))
        else:
            lines.append(
                solid(
                    136 if not arch else 167,
                    325 if arch else 349,
                    826,
                    354 if arch else 378,
                )
            )
        foot = dots if fire else [shift(right, 36, -1), shift(right, 493, -1)]
        if v == 1:
            lines = [
                s.bend(91, 790, 154, 539),
                solid(112, 377, 810, 406),
                solid(112, 223, 810, 252),
                solid(318, 227, 379, 530),
                solid(535, 227, 596, 530),
            ]
        yield form(
            "𠔥",
            v,
            10937,
            ("公 cid10913 の払いと折れ" if arch else "兼の二点と横画")
            + "、中央は一 cid09511・口 cid11898、"
            + ("下を灬 cid24714" if fire else "下を二組の払いに"),
            [*head, *lines, *foot],
        )


def mouths(original):
    _a, p, _, _, b, c, _ = original("䣜", 8196)
    upper = [
        start(287, 245),
        line(408, 245),
        curve((418, 245), (427, 252), (429, 261)),
        line(374, 305),
        line(342, 275),
        line(287, 275),
        line(287, 320),
        line(483, 320),
        line(483, 51),
        line(287, 28),
        line(287, 130),
        line(422, 130),
        curve((431, 130), (437, 136), (440, 145)),
        line(385, 194),
        line(351, 160),
        line(287, 160),
        END,
    ]
    d, e = original("㕡", 2819)[3:5]
    yield form(
        "𠭯",
        1,
        8196,
        "䣜と㕡 cid02819、且の横画を右から離す",
        [*fit([p, upper, b, c], 31, -77, 561, 836), *fit([d, e], 494, -79, 965, 786)],
    )
    mouth = original("口", 11898)

    from .registered_forms import finish
    from .singles import Drawing

    for v in (0, 1):
        painter = Drawing(original)
        yield finish(
            painter,
            "𠱐",
            "口偏。右上の口の下は"
            + ("中央と右に縦画を通す" if v else "中央だけに縦画を通す"),
            painter.part("口", 11898, 68, 68, 302, 763),
            component(painter, 320, v),
            variation=v,
        )

    for v in (0, 1):
        painter = Drawing(original)
        yield finish(
            painter,
            "𠶷",
            ("立の頭に縦画" if not v else "立の頭に横画二本") + "。下は中と口",
            *stacked_mouths(
                painter,
                (59, 541, 951, 841),
                (192, 222, 837, 510),
                (136, -68, 897, 188),
                496,
                bar=v,
            ),
            variation=v,
        )

    dot, _ = original("戋", 18529)
    box = fit(mouth, 107, 409, 303, 604)
    second = fit(mouth, 724, 428, 918, 604)
    p0 = original("大", 14054)[0]
    roof = (
        p0[:2]
        + [
            curve((454, 807), (454, 735), (446, 680)),
            line(50, 680),
            line(57, 650),
            line(443, 650),
            curve((410, 465), (330, 350), (42, 245)),
            line(51, 227),
            curve((373, 297), (478, 451), (513, 630)),
            curve((551, 421), (704, 313), (915, 233)),
            curve((927, 261), (942, 275), (972, 282)),
            line(974, 293),
            curve((701, 376), (573, 486), (532, 650)),
        ]
        + shift(p0[13:18], 0, 136)
        + [curve((524, 711), (526, 760), (528, 796)), p0[19], END]
    )
    gate = [
        start(171, 279),
        line(171, 17),
        curve((171, -56), (207, -64), (312, -64)),
        line(883, -64),
        curve((933, -64), (943, -47), (943, -27)),
        curve((943, -7), (929, -1), (859, 1)),
        line(291, 1),
        curve((249, 1), (236, 4), (236, 28)),
        line(236, 240),
        curve((261, 245), (267, 252), (272, 268)),
        END,
    ]
    foot = [
        start(574, 337),
        curve((533, 244), (432, 122), (299, 72)),
        line(312, 54),
        curve((396, 81), (476, 121), (531, 182)),
        curve((615, 141), (704, 77), (734, 36)),
        curve((811, 3), (865, 128), (547, 201)),
        line(619, 286),
        curve((637, 285), (652, 293), (658, 304)),
        END,
    ]
    for v in (0, 1):
        yield form(
            "𠷔",
            v,
            14054,
            "大と口 cid11898 二つ、下に曲がり"
            + ("、上は戋 cid18529 の点" if v else ""),
            [
                roof,
                *box,
                *second,
                remap(gate, lambda x, y: (x, y if y < 100 else y - 45)),
                foot,
                *([fit([dot], 596, 711, 758, 836)[0]] if v else []),
            ],
        )

    left = fit(original("喬", 12581), 33, -78, 514, 832)
    p, q = original("亢", 9735)
    for v in (0, 1):
        if v:
            legs = [p]
        else:
            legs = [
                p[:5]
                + [
                    line(353, 475),
                    curve((378, 480), (388, 487), (390, 502)),
                    line(287, 514),
                    END,
                ],
                [start(625, 509)]
                + p[7:20]
                + [curve((716, 467), (725, 473), (726, 488)), END],
            ]
        yield form(
            "𠿕",
            v,
            12581,
            "喬と亢 cid09735、几の横画" + ("あり" if v else "なし"),
            [
                *left,
                *fit(legs, 514, -80, 971, 566),
                *[
                    remap(
                        q,
                        lambda x, y: (
                            (
                                531 + round((x - 45) * 0.48),
                                y - 14 if y > 769 else y - 34,
                            )
                            if 100 < x < 800
                            else (
                                x + 485 if x <= 100 else 970 + round(0.73 * (x - 956)),
                                y - 34,
                            )
                        ),
                    )
                ],
            ],
        )


def soil(original):
    *_, side = original("坂", 13275)
    (corner,) = original("乚", 9634)
    (spoon,) = original("匕", 11567)
    (earth,) = original("土", 13234)
    for ch in ("𡉵", "𡊥"):
        for v in (0, 1):
            low = fit(
                [earth] if v else [spoon], 518, 169, 887, 678 if ch == "𡊥" else 826
            )
            wall = corner
            edge = side
            if ch == "𡊥":
                top = [
                    start(803, 843),
                    curve((730, 804), (496, 750), (349 if v else 58, 724)),
                    line(351 if v else 60, 706),
                    curve((494, 719), (678, 733), (824, 782)),
                    curve((839, 776), (867, 782), (871, 791)),
                    END,
                ]
                edge = side if v else fit([side], 32, 101, 391, 665)[0]
                wall = [start(220, 726)] + corner[1:13] + [line(287, 725), END]
                extras = [top]
            else:
                extras = []
            yield form(
                ch,
                v,
                13275,
                "坂の土偏と乚 cid09634、右に"
                + ("土 cid13234" if v else "匕 cid11567")
                + ("、上に払い" if extras else ""),
                [
                    edge,
                    *fit([wall], 406, -74, 966, 735 if extras else 838),
                    *low,
                    *extras,
                ],
            )

    a, _ = original("牟", 25735)
    (p,) = original("山", 15875)
    s = Strokes(original)
    for v in (0, 1):
        body = fit([p], 151, 233 if v else 264, 834, 554 if v else 582) + [
            s.cross(56, 948, -39, 0.88),
            s.cross(146, 841, 122, 0.79),
        ]
        if not v:
            body[0] = remap(
                body[0], lambda x, y: (x, y + 48 if 413 < x < 544 and y > 520 else y)
            )
        body.append(s.post(441, -20, 216, 61, True) if v else solid(446, -20, 504, 326))
        yield form(
            "𡊏",
            v,
            25735,
            "牟の上部、山 cid15875・一 cid09511・口 cid11898 の縦画を"
            + ("切る" if v else "つなぐ"),
            [a, *body],
        )

    a, b, c, d, p, _ = original("佃", 9963)
    frame = fit([a, b, c, d, p], 362, 356, 970, 833)
    s = Strokes(original)
    stem = s.post(689, -72, 422, 61)
    for v in (0, 1):
        left = (
            [
                [
                    start(438, 308),
                    line(438, 189),
                    curve((438, 84), (409, 9), (275, -60)),
                    line(289, -75),
                    curve((453, -25), (499, 69), (499, 191)),
                    line(499, 268),
                    curve((517, 275), (531, 282), (531, 297)),
                    END,
                ]
            ]
            if v
            else [
                [
                    start(444, 160),
                    line(504, 160),
                    line(504, 272),
                    curve((525, 279), (535, 285), (535, 299)),
                    line(444, 308),
                    END,
                ]
            ]
        )
        yield form(
            "𡌨",
            v,
            9963,
            "佃の田に坂 cid13275 の土偏、一 cid09511・口 cid11898、下を"
            + ("払う" if v else "止める"),
            [
                fit([side], 32, 74, 345, 794)[0],
                *frame,
                s.cross(347, 954, 147),
                stem,
                *left,
            ],
        )
