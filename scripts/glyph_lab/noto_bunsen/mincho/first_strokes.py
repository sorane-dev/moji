"""Individual Noto Serif CJK strokes and components for later CJK extensions."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import Strokes, fit, solid
from .singles import ink


def draw(original):
    yield from tables(original)
    yield from rows(original)
    yield from gables(original)
    yield from fins(original)
    yield from twins(original)
    yield from stacked(original)
    yield from outside(original)
    yield from crossing(original)


def tables(original):
    s = Strokes(original)
    p = original("丌", 9525)[0]
    flick = original("叔", 11874)[0]
    for v in (0, 1):
        bar = remap(
            p,
            lambda x, y: (
                x + 38 if 240 < x < 390 else x - 46 if 600 < x < 710 else x,
                y,
            ),
        )
        ring = [
            s.post(127, 246 if v else 279, 541 if v else 561, 62, True),
            s.bend(158, 778, 245 if v else 271, 541 if v else 561, 62),
            solid(179, 304 if v else 339, 797, 333 if v else 368),
        ]
        yield s.form(
            "𫝁",
            v,
            "丌 cid09525 に口" + ("" if v else "、叔 cid11874 の点を右下に"),
            [bar, *ring, *([] if v else fit([flick], 695, 12, 902, 268))],
        )
    hook = original("亅", 9693)[0]
    cap = s.cross(60, 945, 734)
    b = original("竹", 29579)[1]
    c = original("斤", 20069)[0]
    l = [
        start(346, 687),
        curve((346, 320), (252, 88), (74, -44)),
        line(86, -60),
        curve((313, 78), (405, 315), (419, 644)),
        curve((436, 648), (448, 656), (449, 667)),
        END,
    ]
    dash = original("来", 20797)[0]
    for v in (0, 1, 2):
        if v == 1:
            left = [
                [
                    start(x, 580),
                    line(x, 150),
                    line(x + 65, 150),
                    line(x + 65, 538),
                    curve((x + 88, 543), (x + 96, 557), (x + 99, 568)),
                    END,
                ]
                for x in (119, 288)
            ] + [shift(hook, -22, 0)[:8] + [line(520, 752), line(452, 752), END]]
            left[-1][0] = start(452, 752)
            right = fit([b], 520, -74, 958, 665)
        else:
            left = [
                l,
                *fit([dash], 44, 326, 195, 606),
                *fit([dash], 173, 361, 337, 645),
            ]
            right = (
                fit([b], 446, -75, 965, 678)
                if v
                else fit(
                    [
                        [start(198, 674)]
                        + c[3:18]
                        + [
                            line(268, 637),
                            curve((287, 642), (301, 651), (306, 662)),
                            END,
                        ]
                    ],
                    434,
                    -75,
                    966,
                    682,
                )
            )
        yield s.form(
            "𫝂",
            v,
            ("亅 cid09693 と二縦" if v == 1 else "来 cid20797 の二点と左払い")
            + "、右に"
            + ("竹 cid29579 の右" if v else "斤 cid20069 の下"),
            [cap, *left, *right],
        )
    r = original("日", 20195)[2]
    e = original("耳", 32218)[3]
    day = (
        [start(202, 739), line(202, 80), curve((163, 73), (117, 68), (44, 66))]
        + shift(e[5:7], 0, -56)
        + [curve((314, 24), (571, 82), (735, 128))]
        + r[6:]
    )
    yield s.form(
        "𬻐",
        0,
        "日 cid20195 の下に耳 cid32218 の右上がりと竹 cid29579 の右",
        [
            cap,
            *fit(
                [
                    day,
                    window(268, 427, 735, 710),
                    [
                        start(268, 88),
                        line(268, 398),
                        line(735, 398),
                        line(735, 151),
                        END,
                    ],
                ],
                50,
                -68,
                402,
                649,
            ),
            *fit([b], 412, -76, 963, 657),
        ],
    )


def rows(original):
    s = Strokes(original)
    for v in (0, 1):
        cap = (
            [s.cross(207, 783, 737)]
            if not v
            else [
                [
                    start(463, 840),
                    line(463, 663),
                    line(528, 663),
                    line(528, 801),
                    curve((552, 805), (562, 815), (565, 828)),
                    END,
                ]
            ]
        )
        up = 664 if v else 598
        stems = [solid(x, 216, x + 61, up) for x in (209, 382, 556, 729)]
        yield s.form(
            "𬻜",
            v,
            "四つの縦画、上は" + ("縦画" if v else "横画"),
            [
                *cap,
                *stems,
                s.cross(67, 938, up - 25),
                s.cross(89, 929, 393 if not v else 424),
                s.cross(42, 966, 204),
                s.cross(133, 871, 10),
            ],
        )
    a, b, p = original("来", 20797)
    t, *_ = original("為", 24869)
    for v in range(4):
        cap = [s.cross(65, 943, 655)]
        if not v:
            cap.extend(fit([t], 331, 702, 589, 849))
        else:
            cap.append(
                [
                    start(461, 839),
                    line(461, 665),
                    line(526, 665),
                    line(526, 796),
                    curve((550, 803), (559, 814), (562, 828)),
                    END,
                ]
            )
        if not v:
            lower = [start(464, 673)] + p[5:25] + [line(530, 673), END]
            body = [lower, a, b, s.cross(45, 960, 504)]
        elif v in (1, 2):
            q = original("乗", 9630)[0]
            mid = q[7:19]
            lower = (
                [start(464, 613), line(464, 273), line(401, 273)]
                + mid
                + [
                    line(561, 290),
                    line(529, 290),
                    line(529, 576),
                    curve((548, 580), (560, 590), (563, 599)),
                    END,
                ]
            )
            if v == 2:
                lower = (
                    [start(464, 480), line(464, 273), line(401, 273)]
                    + mid
                    + [line(561, 290), line(529, 290), line(529, 480), END]
                )
            body = [s.cross(72, 927, 455), s.cross(39, 966, 272), lower]
            for x in (250, 688):
                body.append(
                    [
                        start(x, 610),
                        line(x, 289),
                        line(x + 63, 289),
                        line(x + 63, 576),
                        curve((x + 84, 580), (x + 97, 591), (x + 99, 601)),
                        END,
                    ]
                )
        else:
            l, r = original("父", 25650)[:2]
            body = [
                s.post(235, 318, 616),
                s.post(691, 318, 616),
                s.post(468, -78, 609, 66),
                s.cross(64, 418, 454, 0.67),
                s.cross(571, 936, 454, 0.67),
                s.cross(43, 963, 260),
                *fit([l], 49, -53, 392, 226),
                *fit([r], 541, -57, 999, 213),
            ]
        yield s.form(
            "𬽌",
            v,
            (
                "来 cid20797、為 cid24869 の点",
                "乗 cid09630、中央は上から縦画",
                "乗 cid09630、中央は中から縦画",
                "父 cid25650 と中央で分けた横画",
            )[v],
            [*cap, *body],
        )


def gables(original):
    a, b, p = original("𫝆", 61581)
    q = p[:3] + [line(339, -62), line(409, -89), line(565, 292)] + p[6:]
    yield form("𫝆", 1, 61581, "下の横画からまっすぐ左下へ払う", [a, b, q])


def fins(original):
    s = Strokes(original)
    p = original("乞", 9639)[0]
    t = original("魚", 45488)
    cap = (
        t[5][:3]
        + [
            curve((178, 543), (268, 635), (337, 726)),
            line(553, 726),
            curve((542, 702), (497, 638), (454, 600)),
            line(469, 584),
            curve((536, 623), (616, 679), (654, 716)),
            curve((674, 720), (690, 725), (699, 739)),
            line(612, 800),
            line(572, 754),
            line(354, 754),
        ]
        + t[5][22:]
    )
    mark = original("為", 24869)[0]
    for ch in ("𭵈", "𭆢", "𭵄"):
        for v in (0, 1):
            fish = ch == "𭵈"
            legs = ch == "𭆢"
            if fish:
                crown = [
                    *fit([cap], 53, 478, 701, 840),
                    *fit([mark], 369, 490, 614, 673),
                ]
                top = 535
            else:
                crown = fit([p], 40, 503, 944, 841)
                crown.append(s.cross(209, 917, 579, 0.52))
                top = 477
            body = [
                s.bend(152 if fish else 170, 804, 158 if fish else 171, top, 65),
                solid(128, 192, 831, 220),
            ]
            lo = 158 if legs else 216
            if (fish or legs) and not v:
                mid = solid(52, 344, 829, 372)
            else:
                mid = solid(133, 344, 828, 372)
            if not legs:
                body.extend(
                    [
                        solid(x, lo, x + 61, top - 12 if fish else 591)
                        for x in (328, 560)
                    ]
                )
                bottom = (
                    t[:4]
                    if v
                    else [
                        *fit(twins_part(original), 58, -79, 486, 164),
                        *fit(twins_part(original), 474, -79, 934, 164),
                    ]
                )
            else:
                bottom = []
                for x in (332, 562):
                    if not v:
                        body.append(s.post(x, -75, 590, 63))
                    else:
                        body.append(
                            [
                                start(x, 589),
                                line(x, 24),
                                line(x - 82, 16),
                                line(x - 53, -58),
                                curve((x - 42, -56), (x - 33, -48), (x - 31, -39)),
                                line(x + 123, 20),
                                line(x + 118, 36),
                                line(x + 63, 31),
                                line(x + 63, 589),
                                END,
                            ]
                        )
                    bottom.extend(
                        fit(
                            [mark],
                            x + 67 if v else x + 76,
                            -59 if v else -31,
                            x + 246 if v else x + 260,
                            146,
                        )
                    )
            yield s.form(
                ch,
                v,
                "魚 cid45488、"
                + ("為 cid24869 の点" if fish else "乞 cid09639")
                + "、下は"
                + (
                    ("縦の端を左へ" if v else "二縦") + "と為 cid24869 の点"
                    if legs
                    else ("四点" if v else "二つの人 cid09779")
                ),
                [*crown, *body, mid, *bottom],
            )


def twins_part(original):
    p = original("人", 9779)[0]
    return [
        remap(p[:3], lambda x, y: (437 + round((x - 437) * 2.05), y))
        + [
            curve((374, 492), (244, 165), (21, -47)),
            line(45, -79),
            curve((277, 60), (415, 233), (507, 465)),
            curve((634, 359), (764, 211), (826, 38)),
            curve((992, -60), (1109, 276), (525, 533)),
            line(583, 778),
            END,
        ]
    ]


def twins(original):
    s = Strokes(original)
    a, b, p, _ = original("免", 10861)
    cap = original("乞", 9639)[0]
    q = (
        [start(174, 563)]
        + p[4:8]
        + [
            line(429, 289),
            curve((392, 143), (301, 8), (44, -59)),
            line(52, -76),
            curve((341, -17), (447, 113), (500, 289)),
        ]
        + p[12:34]
        + [line(237, 564), line(174, 594), END]
    )
    for v in (0, 1):
        head = fit([cap], 43, 455, 916, 836)
        div = [
            start(461, 545),
            curve((461, 485), (451, 384), (423, 308)),
            line(495, 306),
            curve((516, 394), (528, 460), (528, 545)),
            END,
        ]
        if v:
            div = [start(461, 651), line(461, 545)] + div[1:-1] + [line(528, 651), END]
        yield form(
            "𭀠",
            v,
            10861,
            "免の上に乞 cid09639、中央は" + ("上の横まで" if v else "口の中から"),
            [*head, q, window(238, 318, 770, 535), div],
        )
    a, b, *_ = original("頁", 43856)
    p = original("夫", 14061)[0]
    for v in (0, 1):
        body = [
            *fit(twins_part(original), 94, 440, 403, 664),
            *fit(twins_part(original), 561, 440, 871, 664),
            *fit(twins_part(original), 97, 258, 401, 466),
            *fit(twins_part(original), 560, 258, 866, 466),
        ]
        if v:
            base = [
                s.cross(74, 930, 702),
                [
                    start(464, 834),
                    line(464, 193),
                    line(530, 193),
                    line(530, 793),
                    curve((551, 797), (560, 810), (564, 824)),
                    END,
                ],
            ]
            base.extend(fit([p[:16] + [END]], 48, -78, 960, 240))
        else:
            base = [
                s.cross(56, 946, 185),
                s.cross(60, 938, 688),
                *fit([b, a], 68, -78, 1019, 148),
                [
                    start(464, 834),
                    line(464, 204),
                    line(530, 204),
                    line(530, 794),
                    curve((552, 801), (560, 813), (563, 823)),
                    END,
                ],
            ]
        yield s.form(
            "𠁊",
            v,
            "人 cid09779 を四つ、下は" + ("夫 cid14061" if v else "頁 cid43856 の八"),
            [*body, *base],
        )


def stacked(original):
    s = Strokes(original)
    a, b = original("世", 9545)
    i, r, j = original("冄", 10948)
    for ch, v in (("𭁫", 1), ("𭁯", 0), ("𭁯", 1), ("𭁯", 2)):
        cap = (
            [a, b]
            if v == 2
            else [
                a[:11] + [line(772, 35), line(772, 534)] + a[23:],
                window(262, 35, 449, 534),
                window(514, 35, 706, 534),
            ]
        )
        mid = ch == "𭁯"
        bottom = fit([i, r, j], 47, -82, 959, 390)
        if mid:
            bottom.append(
                s.post(459, 5, 363, 63) if v != 1 else solid(459, 113, 522, 359)
            )
        yield s.form(
            ch,
            v,
            "世 cid09545 と冄 cid10948、上を"
            + ("短く" if v == 2 else "下の横に付ける")
            + "、下は"
            + (("縦を止める" if v == 1 else "縦を出す") if mid else "横二本"),
            [*fit(cap, 65, 436, 944, 836), *bottom],
        )


def outside(original):
    s = Strokes(original)
    a, r = original("外", 14030)
    mark = original("丶", 9586)[0]
    for v in (1, 2, 4):
        if v == 1:
            right = [
                [
                    start(659, 830),
                    line(659, 545),
                    line(724, 545),
                    line(724, 790),
                    curve((742, 793), (750, 800), (753, 816)),
                    END,
                ],
                s.cross(487, 960, 529),
                [
                    start(655, 504),
                    line(655, -79),
                    line(666, -79),
                    curve((688, -79), (720, -70), (720, -59)),
                    line(720, 461),
                    curve((738, 465), (750, 473), (751, 486)),
                    END,
                ],
                *fit([mark], 699, 202, 985, 391),
            ]
        else:
            right = [
                [start(675, 825)] + r[3:6] + r[11:13] + [END],
                s.cross(230 if v == 2 else 524, 960, 382 if v == 2 else 426),
                *fit([mark], 763, 90 if v == 2 else 567, 971, 321 if v == 2 else 768),
            ]
        left = a if v != 2 else a[:4] + a[6:]
        yield s.form(
            "𫝢",
            v,
            "外 cid14030 と丶 cid09586、"
            + {1: "縦画を分ける", 2: "横画を夕の中まで通す", 4: "点は右上"}[v],
            [left, *right],
        )


def crossing(original):
    s = Strokes(original)
    h = original("率", 26212)[6]
    x = original("言", 37503)
    w = original("幽", 16895)[1:3]
    for v in (0, 1):
        body = fit(x[1:3] + x[4:], 333, 260, 650, 660 if v else 695)
        body.extend(
            [
                s.cross(59, 950, 686),
                [
                    start(469, 841),
                    line(469, 697),
                    line(534, 697),
                    line(534, 799),
                    curve((552, 802), (564, 815), (566, 828)),
                    END,
                ],
            ]
            if v
            else [s.cross(326, 653, 699, 0.57), s.cross(355, 627, 778, 0.53)]
        )
        yield s.form(
            "𭅩",
            v,
            "幽 cid16895 の幺・言 cid37503・率 cid26212、上は"
            + ("亠" if v else "横画"),
            [
                *body,
                h,
                *fit(w, 47, 271, 361, 651 if v else 801),
                *fit(w, 638, 271, 958, 651 if v else 801),
            ],
        )
    p, _ = original("友", 11862)
    q = (
        p[:7]
        + [
            curve((204, 36), (288, 162), (348, 292)),
            curve((383, 243), (441, 186), (509, 143)),
        ]
        + p[9:15]
        + [
            curve((807, 23), (685, 81), (608, 139)),
            curve((669, 193), (702, 252), (745, 336)),
            line(654, 375),
            curve((632, 306), (596, 238), (556, 173)),
            curve((464, 220), (411, 278), (366, 349)),
            curve((392, 414), (401, 467), (420, 622)),
        ]
        + p[22:]
    )
    mark = original("丶", 9586)[0]
    cap = original("弁", 17161)[1]
    yield form(
        "𭆙",
        1,
        11862,
        "友の二横目を省き丶 cid09586 を加え、上に弁 cid17161 の厶",
        [
            *fit([cap], 116, 494, 893, 839),
            *ink(
                fit(
                    [
                        remap(
                            q,
                            lambda x, y: (
                                x
                                + (
                                    round((y - 230) * 0.15)
                                    if 198 < x < 506 and y > 230
                                    else -107
                                    if x > 805 and y > 400
                                    else 0
                                ),
                                y,
                            ),
                        )
                    ],
                    39,
                    -76,
                    949,
                    499,
                ),
                2,
                3,
            ),
            *ink(fit([mark], 838, 273, 966, 465), 14, 4),
        ],
    )
