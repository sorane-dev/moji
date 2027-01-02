"""Supplementary forms with 广, 彳, 忄, 扌 and 斤 from Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start
from .centre_boxes import pair as stacked_mouths
from .fragments import Strokes, fit, solid
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    yield from shelter(original)
    yield from paired(original)
    yield from hearts(original)
    yield from hands(original)
    yield from strikes(original)


def shelter(original):
    s = Strokes(original)
    p, a = original("幺", 16889)
    sw = p[:2] + [line(278, 68)] + p[11:]
    yield form(
        "𢆰",
        1,
        16889,
        "幺の最後を一 cid09511 の横画に",
        [
            s.cross(86, 909, 732),
            s.cross(64, 963, 0, 1),
            *fit([a, sw], 144, 9, 771, 696),
        ],
    )
    *_, cover = original("庨", 16971)
    p, h, k = original("疌", 27092)
    body = (
        p[:32]
        + [line(534, 770), curve((555, 774), (566, 782), (567, 794)), line(468, 806)]
        + p[45:]
    )
    yield form(
        "𢈻",
        1,
        16971,
        "庨の广、疌 cid27092 最初の横画を除く",
        [cover, *fit([body, h, k], 206, -82, 966, 661)],
    )
    h, p, k, l, *_ = original("鹿", 46714)
    _, a, b = original("厽", 11839)
    left = [start(368, 370), line(368, 70), line(431, 70), line(431, 370), END]
    right = shift(left, 230, 0)
    feet = [[start(137, 52)] + a[2:11] + [END], [start(561, 50)] + b[2:11] + [END]]
    yield form(
        "𢉖",
        1,
        46714,
        "鹿の縦画を二本延長、厽 cid11839 の下部へつなぐ",
        [h, p, k, l, left, right, *fit(feet, 216, -72, 971, 244)],
    )
    *base, q = original("齋", 47210)
    tick = [
        start(915, 598),
        curve((897, 573), (856, 541), (806, 510)),
        line(815, 497),
        curve((870, 507), (919, 524), (949, 542)),
        curve((970, 541), (980, 549), (980, 554)),
        END,
    ]
    for v in (0, 1):
        body = [*base, q] + ([] if v else [tick])
        yield form(
            "𢋿",
            v,
            47210,
            "齋に庨 cid16971 の广、右上の短い払い" + ("なし" if v else "あり"),
            [cover, *fit(body, 228, -79, 974, 660)],
        )
    h, p = original("延", 17140)
    top = [
        start(447, 570),
        line(447, 214),
        curve((447, 127), (467, 111), (642, 111)),
        line(797, 111),
        curve((920, 111), (951, 119), (951, 152)),
        curve((951, 179), (918, 182), (874, 177)),
        curve((823, 170), (697, 169), (622, 169)),
        curve((533, 169), (509, 179), (509, 218)),
    ] + h[24:]
    yield form(
        "𢌛",
        0,
        17140,
        "延の左下を曲げ、上を一 cid09511 に",
        [
            p,
            top,
            s.cross(390, 920, 720, 0.89),
            solid(632, 145, 696, 736),
            s.cross(654, 894, 457, 0.79),
        ],
    )
    a, _, c, _ = original("㝍", 3377)
    *_, bow, _ = original("灷", 24734)
    box = original("㕀", 2785)[:5]
    side = (
        [start(39, 258)]
        + bow[15:20]
        + [
            line(480, 229),
            curve((496, 229), (503, 239), (505, 245)),
            line(437, 306),
            line(402, 258),
        ]
        + bow[7:14]
        + [END]
    )
    other = bow[:7] + [line(535, 258), line(543, 229)] + bow[20:]
    for ch, v, parts in (
        ("𢌱", 2, fit([a, c], 50, 341, 920, 838)),
        ("𢍁", 1, fit(box, 155, 376, 870, 835)),
    ):
        yield form(
            ch,
            v,
            24734,
            "灷の廾の横を分離し、上は"
            + ("㝍 cid03377 の与" if v == 2 else "㕀 cid02785 の由"),
            [*parts, *fit([side, other], 47, -79, 955, 342)],
        )


def paired(original):
    p, _, q = original("彷", 17392)
    *_, king = original("尪", 15750)
    _, dog = original("狂", 25882)
    (mountain,) = original("山", 15875)
    for v in (0, 1):
        cap = (
            mountain[:14]
            + [
                line(182, 46),
                line(462, 46),
                line(462, -149),
                line(529, -149),
                line(529, 46),
            ]
            + mountain[15:]
        )
        y = 443 if v else 463
        bottom = fit([king], 516, -47, 965, 414)
        if v:
            bottom = fit(
                [
                    king[:13]
                    + [
                        line(703, 650),
                        curve((731, 653), (737, 662), (739, 676)),
                        line(637, 691),
                    ]
                    + king[21:]
                ],
                520,
                -40,
                966,
                292,
            )
            bottom.extend(
                [
                    Strokes(original).cross(552, 934, 361, 0.69),
                    solid(727, 378, 781, 511),
                ]
            )
        yield form(
            "𢔷",
            v,
            17392,
            "彷の彳と狂 cid25882 の犭、山 cid15875・尪 cid15750 の王、縦画を"
            + ("中断" if v else "続ける"),
            [
                *fit([p, q], 26, -76, 253, 831),
                *fit([dog], 265, -80, 524, 816),
                *fit([cap], 574, y, 950, 830),
                *bottom,
            ],
        )
    s = Strokes(original)
    a, b = original("夂", 13988)
    c, d = original("夊", 14000)
    mouth = original("口", 11898)
    pair = fit(mouth, 388, 486, 900, 658) + fit(mouth, 389, 269, 903, 452)
    for v in (0, 1):
        if v:
            foot = fit([a, b], 279, -78, 968, 311)
        else:
            foot = fit(
                [
                    c,
                    [start(191, 661)]
                    + d[8:29]
                    + [curve((260, 555), (233, 630), (217, 688)), END],
                ],
                286,
                -79,
                966,
                312,
            )
        yield form(
            "𢕒",
            v,
            17392,
            "彷の彳と口 cid11898・一 cid09511、下は"
            + ("夂 cid13988" if v else "夊 cid14000"),
            [
                p,
                q,
                s.post(571, 703, 800, 64, True),
                s.cross(338, 967, 695, 0.83),
                *pair,
                *foot,
            ],
        )


def hearts(original):
    s = Strokes(original)
    for v in (0, 1):
        painter = Drawing(original)
        yield finish(
            painter,
            "𢡃",
            ("立の頭に縦画" if not v else "立の頭に横画二本")
            + "。下は中と口、その下に心",
            *stacked_mouths(
                painter,
                (62, 592, 949, 838),
                (220, 389, 804, 558),
                (146, 183, 884, 358),
                495,
                bar=v,
            ),
            painter.part("意", 18047, 60, -70, 939, 148, keep=(0, 1, 2, 3)),
            variation=v,
        )
    side = original("惱", 17993)[3:6]
    a, b, cap, *rest = original("贛", 38975)
    yield form(
        "𢦅",
        1,
        38975,
        "贛・惱 cid17993 の心偏・一 cid09511、上を横画に",
        [
            *fit(side, 22, -76, 285, 832),
            *fit(
                [
                    a,
                    b,
                    [start(68, 731)] + cap[3:8] + [END],
                    *rest,
                    s.cross(120, 439, 808, 0.59),
                ],
                268,
                -104,
                986,
                840,
            ),
        ],
    )


def hands(original):
    (side,) = original("扌", 18641)
    s = Strokes(original)
    fit([side], 29, -77, 304, 838)[0]
    short = fit([side], 27, -77, 278, 838)[0]
    _dot, p, fire, foot, c = original("叜", 11885)
    roof = (
        p[:14]
        + [
            line(532, 801),
            curve((552, 804), (566, 812), (569, 825)),
            line(466, 839),
            line(466, 721),
        ]
        + p[17:]
    )
    _, tick, _ = original("父", 25650)
    yield form(
        "𢯱",
        1,
        11885,
        "叜改め、扌 cid18641、冠の縦画と父 cid25650 の点",
        [
            short,
            *fit([roof], 301, 570, 967, 834),
            *fit([tick], 397, 442, 551, 601),
            *fit([fire], 289, 292, 947, 651),
            *fit([foot, c], 299, -76, 967, 291),
        ],
    )
    p, q = original("臽", 33187)
    left = (
        [start(238, 14)]
        + q[9:24]
        + [
            line(238, -15),
            line(415, -15),
            line(452, 32),
            line(385, 88),
            line(349, 14),
            END,
        ]
    )
    right = q[:8] + [line(549, 14), line(557, -15)] + q[25:]
    a, b = original("夂", 13988)
    c, d = original("夊", 14000)
    for v in (0, 1):
        if v:
            name = "夂 cid13988"
            cap = (
                p[:5]
                + [
                    curve((675, 644), (633, 575), (591, 532)),
                    line(605, 519),
                    curve((661, 553), (726, 615), (768, 700)),
                ]
                + p[13:]
            )
            bottom = [a, b]
        else:
            name = "夊 cid14000"
            cap = p
            bottom = [
                c,
                [start(191, 661)]
                + d[8:29]
                + [curve((260, 555), (233, 630), (217, 688)), END],
            ]
        yield form(
            "𢴼",
            v,
            33187,
            "臽と扌 cid18641、下に" + name,
            [
                short,
                *fit([cap, left, right], 300, 324, 938, 840),
                *fit(bottom, 270, -79, 973, 333),
            ],
        )
    _, _, top, c, d, roof = original("寒", 15582)
    original("口", 11898)
    for v in (0, 1):
        if not v:
            bottom = [original("㔾", 2783)[0]]
        else:
            bottom = original("巳", 16686)
        upper = fit([top, c, d, roof], 283, 104, 968, 830)
        yield form(
            "𢶊",
            v,
            15582,
            "寒と扌 cid18641、下を" + ("㔾 cid02783" if not v else "巳 cid16686"),
            [short, *upper, *fit(bottom, 441, -77, 918, 229)],
        )

    p, *_ = original("定", 15474)
    a = original("牟", 25735)[0]
    _, _, b, c, d, e, f, g = original("寅", 15558)
    hat = g[:12] + g[17:]
    for v in (0, 1):
        roof = fit([hat], 312, 548, 960, 701)
        box = fit([[start(467, 461)] + f[4:19] + [END], b, c, d, e], 386, 267, 893, 591)
        yield form(
            "𢷐",
            v,
            15558,
            "寅と扌 cid18641・一 cid09511、定 cid15474 と牟 cid25735、冠の縦画を"
            + ("通す" if v else "中央で止める"),
            [
                short,
                *roof,
                *box,
                s.cross(304, 941, 734, 0.73),
                [
                    start(585, 833),
                    line(585, 545 if v else 637),
                    line(649, 545 if v else 637),
                    line(649, 791),
                    curve((668, 795), (681, 801), (684, 824)),
                    END,
                ],
                *fit([a], 342, 95, 972, 281),
                *fit(
                    [p[:16] + [line(531, 496), line(466, 487)] + p[24:]],
                    282,
                    -79,
                    972,
                    139,
                ),
            ],
        )
    p = original("厲", 11818)[6]
    (m,) = original("毛", 22784)
    top = [
        start(575, 842),
        line(575, 525),
        curve((575, 459), (613, 452), (671, 452)),
        line(782, 452),
        curve((876, 452), (936, 454), (936, 488)),
        curve((936, 503), (932, 510), (909, 517)),
        line(909, 568),
        line(896, 568),
        curve((882, 530), (866, 514), (823, 513)),
        line(683, 513),
        curve((651, 513), (640, 516), (640, 536)),
        line(640, 802),
        curve((663, 805), (672, 813), (675, 831)),
        END,
    ]
    slash = fit([[start(422, 284)] + m[16:19] + m[31:37] + [END]], 420, 537, 831, 630)[
        0
    ]
    sun = original("日", 20195)
    for v in (0, 1):
        y = -32 if v else 57
        if v:
            bars = [s.cross(387, 977, -38, 0.55)]
        else:
            bars = [s.cross(359, 959, -43, 0.77)]
        frames = sun
        if v:
            a, b, c = sun
            frames = [
                remap(a, lambda x, y: (x, -34 if y == 48 else y)),
                b,
                remap(c, lambda x, y: (x, -63 if y == 19 else y)),
            ]
        inner = [*fit(frames, 437, y, 649, 415), *fit(frames, 685, y, 894, 415)]
        yield form(
            "𢸉",
            v,
            11818,
            "厲の厂と扌 cid18641、毛 cid22784・一 cid09511、二つの日 cid20195 を"
            + ("横画につなげる" if v else "離す"),
            [
                short,
                *fit([p], 266, -69, 966, 733),
                top,
                slash,
                s.cross(594, 875, 748, 0.75),
                *inner,
                *bars,
            ],
        )


def strikes(original):
    s = Strokes(original)
    p, h, q, *rest = original("𢿌", 60087)
    upper = [start(387, 652)] + [
        line(453, 652),
        curve((451, 604), (384, 547), (269, 539)),
        line(263, 552),
        curve((336, 576), (381, 617), (387, 652)),
        END,
    ]
    turn = [
        start(553, 652),
        line(553, 615),
        curve((553, 550), (579, 548), (640, 548)),
        line(693, 548),
        curve((735, 548), (755, 555), (755, 572)),
        curve((755, 592), (742, 594), (729, 598)),
        line(724, 622),
        line(711, 622),
        curve((698, 596), (691, 593), (679, 593)),
        line(633, 593),
        curve((620, 593), (610, 595), (610, 610)),
        line(610, 652),
        END,
    ]
    counter = [start(232, 652)] + q[4:10] + [END]
    yield form(
        "𢿌",
        0,
        60087,
        "上を左右に分け、右は曲げる",
        [p, h, counter, *rest, upper, turn],
    )
    a, eye, *_ = original("婁", 14684)
    mouth = original("口", 11898)
    left = [
        *fit(
            [[start(397, 302)] + a[21:42] + [line(439, 302), END], eye],
            35,
            -86,
            493,
            280,
        ),
        *fit(mouth, 123, 578, 486, 760),
        *fit(mouth, 110, 264, 487, 475),
        s.cross(40, 533, 492, 0.55),
        [start(465, 847), line(465, 288), line(529, 288)] + a[68:],
    ]
    left[-1] = shift(left[-1], -207, 0)
    *_, p, q = original("教", 19948)
    for v in (0, 1):
        strike = (
            p[:13]
            + [curve((906, 597), (921, 599), (929, 612)), line(835, 644)]
            + p[17:]
            if v
            else p
        )
        yield form(
            "𢿙",
            v,
            14684,
            "婁と一 cid09511・口 cid11898、教 cid19948 の攵は右肩を"
            + ("留める" if v else "伸ばす"),
            [*left, *fit([strike, q], 497, -78, 977, 848)],
        )
    x, y, z, _t, _ = original("采", 41256)
    *_, w = original("秋", 28966)
    tree = (
        [
            start(373, 497),
            line(332, 442),
            line(282, 442),
            line(282, 538),
            curve((303, 543), (315, 552), (318, 565)),
            line(218, 581),
            line(218, 442),
        ]
        + shift(w[11:14], 0, -105)
        + [
            curve((172, 300), (111, 184), (27, 94)),
            line(41, 78),
            curve((114, 144), (173, 219), (218, 310)),
        ]
        + remap(w[17:23], lambda x, y: (x, y - 72 if y > 50 else y))
        + shift(w[23:], 0, -105)
    )
    first = [
        start(106, 727),
        curve((97, 633), (72, 551), (33, 502)),
        line(47, 492),
        curve((110, 541), (133, 615), (164, 698)),
        END,
    ]
    left = [
        fit([tree], 32, -78, 442, 463)[0],
        *fit([x], 97, 708, 427, 837),
        first,
        *fit([y], 167, 490, 293, 686),
        *fit([z], 287, 496, 414, 705),
    ]

    a, b = original("文", 20020)
    slash = original("髟", 45205)[0]
    slash = slash[:3] + [
        curve((727, 637), (802, 697), (885, 735)),
        curve((908, 738), (915, 744), (925, 751)),
        END,
    ]
    for v in (0, 1):
        extra = [] if v else [fit([slash], 372, 422, 494, 567)[0]]
        yield form(
            "𣁝",
            v,
            41256,
            "采と秋 cid28966、文 cid20020、髟 cid45205 の払い"
            + ("三本" if v else "四本"),
            [
                *left,
                *fit([a, b], 411, -78, 957, 831),
                *extra,
                *[
                    fit(
                        [slash], 771 + 53 * j, 238 - 60 * j, 867 + 53 * j, 437 - 60 * j
                    )[0]
                    for j in range(3)
                ],
            ],
        )

    a, *part = original("斷", 20099)
    q = original("斬", 20078)[0]
    *_, d, e, f = original("渇", 23624)
    yield form(
        "𣂰",
        1,
        23624,
        "渇と斬 cid20078 の斤、一 cid09511 の横画を加える",
        [
            *fit([d, e, f], 46, -79, 522, 830),
            *fit([q], 480, -73, 968, 831),
            s.cross(646, 932, 597, 0.67),
        ],
    )
    body = [
        *fit(part, 35, 14, 476, 842),
        solid(54, 418, 504, 447),
        solid(49, -35, 498, -6),
    ]
    edge = original("躖", 39577)[6]
    bar = edge[:2] + [line(854, 420), line(916, 420)] + edge[13:]
    for i in (0, 1):
        body.append(
            fit([bar], 475, 402 if i == 0 else -73, 560, 820 if i == 0 else 378)[0]
        )
    yield form(
        "𣃔",
        1,
        20099,
        "斷の幺を四つに、躖 cid39577 の縦を二つに分け、斬 cid20078 の斤・一 cid09511",
        [*body, *fit([q], 554, -77, 969, 839)],
    )
