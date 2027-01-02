"""Supplementary selector forms with distinct caps, bars, enclosures and drops."""

from .alternates import END, curve, form, line, remap, shift, start
from .fragments import Strokes, fit, solid
from .grasslands import upright
from .singles import ink


def draw(original):
    yield from branches(original)
    yield from exchanges(original)
    yield from arches(original)
    yield from crossings(original)
    yield from water(original)
    yield from measures(original)


def branches(original):
    s = Strokes(original)
    feet = fit(original("共", 10923)[:2], 36, -78, 971, 140)
    for v in (0, 1, 2):
        if v < 2:
            left = [
                upright(114, 243 if not v else 155, 738 if not v else 794),
                upright(255, 154 if not v else 250, 799 if not v else 749),
            ]
            side = [s.bend(655, 800, 168, 773)]
        else:
            left = [
                s.post(120, 162, 729, 62, True),
                upright(267, 161, 656),
                [
                    start(164, 724),
                    line(171, 688),
                    curve((239, 707), (323, 737), (351, 753)),
                    line(384, 756),
                    line(313, 818),
                    curve((272, 778), (204, 747), (164, 724)),
                    END,
                ],
            ]
            side = [
                [
                    start(714, 832),
                    line(667, 752),
                    curve((735, 727), (794, 719), (807, 714)),
                    line(807, 162),
                    line(869, 162),
                    line(869, 710),
                    curve((885, 716), (895, 721), (902, 735)),
                    line(828, 799),
                    line(798, 758),
                    curve((778, 774), (739, 806), (714, 832)),
                    END,
                ]
            ]
        side.extend([solid(678, 399, 834, 429), solid(685, 578, 827, 608)])
        center = [
            upright(418, 468, 837),
            s.cross(443, 652, 698, 0.67),
            s.bend(439, 553, 160, 574),
            upright(418, 160, 419),
        ]
        yield s.form(
            "𫤰",
            v,
            "共 cid10923 の八。"
            + ("左の二縦は右が長い", "左の二縦は左が長い", "両側の上に斜線")[v],
            [*left, *center, *side, s.cross(40, 975, 151, 0.60), *feet],
        )
    a, p, c, *rest = original("傳", 10577)
    p = (
        p[:8]
        + [line(540, 324), line(633, 411)]
        + p[10:39]
        + [
            line(553, 411),
            line(510, 323),
            curve((434, 319), (365, 317), (300, 315)),
            END,
        ]
    )
    q = original("博", 11691)
    yield form(
        "𫧤",
        2,
        10577,
        "傳の專の下を斜めに、博 cid11691 の十と点",
        [
            *fit(q[8:], 35, -78, 341, 836),
            *fit([q[1]], 704, 752, 843, 830),
            *fit([a, p, c, *rest[:-1]], 311, -79, 969, 825),
        ],
    )


def exchanges(original):
    s = Strokes(original)
    l = fit(original("並", 9565)[0:1], 211, 336, 390, 493)
    r = fit(original("並", 9565)[2:3], 598, 340, 776, 495)
    for v in range(4):
        hs = ((722, 609, 507), (722, 586, 435), (739, 643, 551, 461), (725, 603, 428))[
            v
        ]
        bars = [
            s.cross(
                96 if k == 0 else 172 if y > 530 else 55,
                907
                if k == 0
                else 853
                if y > 530
                else 898
                if v == 3
                else 875
                if v == 2
                else 948,
                y,
                0.65,
            )
            for k, y in enumerate(hs)
        ]
        cap = [
            *bars,
            upright(467, 309 if v % 2 == 0 else hs[-1] + 8, 839 if v != 2 else 847),
        ]
        if v == 1:
            cap.extend(fit(l, 196, 337, 373, 562) + fit(r, 579, 339, 777, 565))
        else:
            cap.extend([*l, *r] if v != 2 else fit([*l, *r], 211, 331, 739, 450))
        if v != 3:
            cap.append(s.cross(48, 956, 287, 0.56))
        else:
            cap[-2:] = fit([*l, *r], 219, 425, 742, 584)
            cap.extend(
                [
                    s.cross(114, 783, 291, 0.65),
                    [
                        start(811, 335),
                        line(823, 326),
                        line(927, 399),
                        line(959, 408),
                        line(897, 470),
                        line(821, 447),
                        END,
                    ],
                ]
            )
        if v == 2:
            cap[-2] = shift(cap[-2], -11, 2)
            cap.append(
                [
                    start(800, 422),
                    line(813, 412),
                    line(910, 466),
                    line(951, 474),
                    line(882, 537),
                    line(839, 493),
                    END,
                ]
            )
        yield s.form(
            "𭉠",
            v,
            "並 cid09565 の八、"
            + ("三横の下", "三横の末画を貫く", "四横の下", "三横の末画を鉤に")[v]
            + "、下に吋 cid11946",
            [*cap, *fit(original("吋", 11946), 142, -78, 923, 263)],
        )
    p, q = original("匂", 11537)
    body = (
        [start(299, 527)]
        + p[3:17]
        + [
            line(299, 339),
            line(601, 339),
            curve((614, 339), (624, 347), (627, 354)),
            line(554, 423),
            line(517, 369),
            line(299, 369),
            END,
        ]
    )
    yield form(
        "𭎀",
        1,
        11537,
        "匂の中を横画に、地 cid13253 の土",
        [
            *fit(original("地", 13253)[1:], 33, 35, 350, 816),
            *fit([body, q], 322, -80, 971, 838),
        ],
    )
    a, b, p, _, k = original("奥", 14153)
    for v in (0, 1):
        top = (
            [
                start(169, 760),
                line(169, 141 if not v else 180),
                line(233, 141 if not v else 180),
                line(233, 698),
                line(763, 698),
                line(763, 141 if not v else 180),
            ]
            + [line(828, 141 if not v else 180)]
            + p[21:25]
            + [line(244, 727), END]
        )
        inner = fit([a, b, k], 256, 265, 733, 668)
        if v:
            tail = [
                s.cross(43, 965, 163, 0.69),
                *fit(original("共", 10923)[:2], 40, -80, 962, 129),
            ]
        else:
            tail = fit(original("奧", 14157)[2:3], 43, -80, 965, 235)
        yield s.form(
            "𫯱",
            v,
            "奥の米 cid14153、上に卜、下は"
            + ("共 cid10923 の八" if v else "奧 cid14157 の大"),
            [top, *inner, *tail, upright(461, 712, 839), s.cross(490, 833, 786, 0.60)],
        )


def arches(original):
    s = Strokes(original)
    p, *holes = original("寓", 15584)
    inner = (
        [start(233, 643)]
        + p[11:16]
        + p[24:34]
        + p[48:55]
        + [line(728, 650), line(693, 612), line(302, 612), END]
    )
    for v in (0, 1):
        body = fit([inner, *holes], 110, -78, 929, 553)
        if not v:
            body.append(upright(485, 492, 639))
        yield form(
            "𭓱",
            v,
            15584,
            "寓から下の冂を取り、田の中を" + ("通す" if v else "上方に延ばす"),
            [*body, *fit(original("寧", 15631)[9:], 48, 565, 946, 835)],
        )
    p, _, _, a, b, c, *_ = original("嚴", 13050)
    for v in (0, 1):
        e = p[:8] + shift(p[8:12], -13, 0) + p[12:]
        if not v:
            e = p[:8] + shift(p[24:28], 0, -190) + p[12:]
        yield form(
            "𭗕",
            v,
            13050,
            "嚴に山 cid15875 と又 cid11858、耳の横画を" + ("短く" if v else "伸ばす"),
            [
                e,
                a,
                b,
                c,
                *fit(original("山", 15875), 172, 627, 846, 842),
                *fit(original("又", 11858), 547, -78, 973, 332 if v else 302),
            ],
        )
    left = original("行", 36612)[::2]
    h = original("序", 16929)[1]
    for v in (0, 1):
        corner = [start(396, 729), line(405, 700)] + shift(h[11:18], -5, 381) + [END]
        post = (
            solid(618, 17, 680, 713)
            if not v
            else [
                start(618, 712),
                line(618, 298),
                curve((618, 154), (594, 90), (512, 20)),
                line(533, 7),
                curve((658, 69), (680, 165), (680, 308)),
                line(680, 712),
                END,
            ]
        )
        yield s.form(
            "𭛝",
            v,
            "行 cid36612 の彳、序 cid16929 の鉤に" + ("左払い" if v else "縦画"),
            [*left, corner, post, s.cross(347, 964, -6)],
        )


def crossings(original):
    s = Strokes(original)
    side = fit(original("性", 17673)[:3], 31, -78, 355, 838)
    p, a, _ = original("伍", 9894)
    p = (
        p[:17]
        + [
            line(650, 721),
            line(584, 773),
            line(547, 728),
            line(396, 728),
            line(405, 698),
            line(549, 698),
        ]
        + p[24:]
    )
    yield form("𭜐", 0, 9894, "伍の五の上を短く、性 cid17673 の忄", [*side, p, a])
    dot, p = original("䝉", 7777)
    p = (
        p[:24]
        + [line(595, 271), curve((654, 178), (765, 64), (900, 3))]
        + p[26:28]
        + [curve((815, 125), (696, 196), (621, 293))]
        + p[29:]
    )
    yield form(
        "𭞾",
        0,
        7777,
        "䝉の右払いを中ほどから、性 cid17673 の忄",
        [*fit(side, 37, -78, 299, 839), *fit([dot, p], 277, -79, 971, 840)],
    )
    dot, p = original("戈", 18525)
    l = fit(original("並", 9565)[1:2], 185, 634, 348, 833)
    r = fit(original("並", 9565)[2:3], 547, 653, 721, 842)
    a = original("厂", 11750)[0]
    arc = p[:4] + [line(435, 566)] + p[9:13] + [line(374, 532)] + p[16:]
    for v in (0, 1):
        if v:
            base = fit([a], 109, -79, 947, 680)
            base.append(s.cross(218, 936, 396))
            cap = ink(fit([*l, *r], 242, 649, 714, 808), 7, 6) + ink(
                fit([dot], 619, 452, 815, 580), 9, 7
            )
        else:
            base = fit([a], 51, -79, 948, 533)
            base.append(s.cross(50, 941, 606))
            cap = [*l, *r, *fit([dot], 725, 705, 881, 837)]
        yield s.form(
            "𭟱",
            v,
            "厂 cid11750 と戈 cid18525、並 cid09565 の八と点を"
            + ("上下" if v else "上だけ")
            + "に",
            [
                *base,
                *cap,
                *fit(
                    [arc],
                    221 if v else 271,
                    -76 if v else -75,
                    956 if v else 935,
                    593 if v else 592,
                ),
            ],
        )
    p, h = original("斉", 20024)[2:]
    a, b, d = original("日", 20195)
    for v in (0, 1):
        lower = fit([a, b, d], 215, 7 if v else 18, 823, 362)
        if v:
            lower = [
                *lower[:2],
                remap(lower[2], lambda x, y: (x, -52 if y < 33 else y)),
            ]
        yield s.form(
            "𭤘",
            v,
            "斉の文 cid20024 の下に日 cid20195 を置き、脚を"
            + ("つなぐ" if v else "離す"),
            [p, h, *lower, s.cross(44, 963, -62)],
        )


def inner_person(original, kind):
    p = original("从", 9805)[1]
    if kind == "交差":
        left = remap(p[:4], lambda x, y: (x + round((y - 400) * 0.1), y))
        left[0] = start(326, 810)
        left[1] = curve((275, 540), (183, 161), (-19, -59))
        left[3] = curve((269, 129), (309, 215), (366, 378))
        cross = [
            start(9, 642),
            line(-6, 574),
            curve((140, 420), (310, 242), (389, 88)),
            curve((552, -54), (678, 355), (9, 642)),
            END,
        ]
        return [
            left
            + [
                curve((418, 546), (459, 638), (469, 729)),
                curve((499, 755), (514, 797), (521, 810)),
                END,
            ],
            cross,
        ]
    if kind == "横":
        return [
            [
                start(57, 760),
                line(68, 664),
                line(191, 664),
                curve((180, 363), (127, 121), (13, -33)),
                line(38, -70),
                curve((168, 29), (241, 235), (264, 389)),
                curve((278, 207), (355, 43), (413, -41)),
                line(502, 106),
                curve((405, 210), (330, 382), (313, 652)),
                line(362, 694),
                line(256, 838),
                line(193, 760),
                END,
            ]
        ]
    return [
        [
            start(173, 821),
            curve((183, 542), (134, 170), (21, -47)),
            *p[2:3],
            curve((184, 45), (268, 225), (282, 391)),
            curve((346, 311), (355, 180), (379, 87)),
            curve((493, -51), (611, 254), (309, 465)),
            line(340, 732),
            curve((368, 757), (397, 789), (405, 806)),
            END,
        ]
    ]


def water(original):
    s = Strokes(original)
    a, b, c, p, _, _hole = original("滿", 24047)
    side = fit([a, b, c], 29, -77, 262, 822)
    # Open the two bays to set separate strokes inside the shell.
    frame = (
        p[:6]
        + p[21:24]
        + [line(638, 457), line(850, 457)]
        + p[28:39]
        + [line(372, 487), line(305, 518), END]
    )
    frame = remap(
        frame, lambda x, y: (x + 18 if x > 724 else x - 24 if x <= 366 else x, y)
    )
    pair = original("並", 9565)
    for ch, n in (("𭱽", 2), ("𭲞", 2), ("𭳓", 5)):
        for v in range(n):
            if ch == "𭳓":
                wide = v in (1, 2, 3)
                # The fifth registration has a separate bar below the narrow crown.
                lower, upper, dx, weight = (
                    (22, -6, 14, 4),
                    (17, 15, -6, 4),
                    (13, -1, 22, 0),
                    (16, 16, 3, 4),
                    (1, 1, -20, 3),
                )[v]
                extra = v == 4
                if wide:
                    lid = [
                        upright(464 + dx, 597 + lower, 840),
                        upright(705 + dx, 597 + lower, 840),
                        s.cross(287, 953, 711 + upper, 0.64),
                        s.cross(266, 959, 584 + lower, 0.67),
                        solid(576, 437, 638, 610 + lower),
                    ]
                else:
                    base = 565 + lower + (22 if extra else 0)
                    tie = 593 + lower + (20 if extra else 0)
                    lid = [
                        upright(464 + dx, base, 840),
                        upright(705 + dx, base, 840),
                        s.cross(287, 953, 711 + lower // 2, 0.64),
                        solid(481 + dx, tie, 739 + dx, tie + 29),
                    ]
                    if extra:
                        lid.extend(
                            [
                                s.cross(266, 959, 523 + upper, 0.65),
                                solid(576, 407, 638, 540 + upper),
                            ]
                        )
                    else:
                        lid.append(solid(576, 414, 638, 611 + lower))
                tall = 505
                if v in (2, 4):
                    kind = "交差"
                elif v == 1:
                    kind = "横"
                else:
                    kind = "人"
            else:
                wide = ch == "𭲞"
                tall = 453 if wide else 534
                lid = [
                    *fit([pair[1]], 281, 592, 458, 795),
                    *fit([pair[2]], 764, 588, 934, 798),
                    upright(493, 552 if wide else 475, 844),
                    upright(660, 552 if wide else 475, 844),
                ]
                if wide:
                    lid.extend(
                        [s.cross(261, 966, 543, 0.63), solid(576, 391, 638, 560)]
                    )
                kind = ("人", "横")[v] if wide else ("交差", "人")[v]
            shell = fit([frame], 296, -78, 956, tall)
            inner = inner_person(original, kind)
            counters = []
            for x in (359, 653):
                if ch == "𭳓":
                    counters.extend(fit(inner, x, 224, x + 194, 397))
                    counters.extend(fit(inner, x, 37, x + 194, 205))
                else:
                    counters.extend(fit(inner, x, 50, x + 194, tall - 114))
            water_side = side
            if ch == "𭳓":
                water_side = [
                    remap(q, lambda x, y: (x - 18 if x > 138 and y > 350 else x, y))
                    for q in side
                ]
                rise = upper // 2 - (38 if extra else 0)
                shell = [
                    remap(
                        shell[0],
                        lambda x, y, rise=rise: (x, y + rise if y >= 390 else y),
                    )
                ]
                counters = ink(
                    [
                        remap(
                            q,
                            lambda x, y, rise=rise: (
                                x + (12 if x < 598 else 2),
                                y + round((y - 37) * rise / 360),
                            ),
                        )
                        for q in counters
                    ],
                    weight,
                    weight,
                )
                if v == 1:
                    counters = [
                        remap(q, lambda x, y: (x - 9 if x > 815 else x, y))
                        for q in counters
                    ]
            yield s.form(
                ch,
                v,
                "滿 cid24047、"
                + (
                    "草冠の下を"
                    + (
                        "広く"
                        if wide
                        else "狭くし、下に独立した横画"
                        if v == 4
                        else "狭く"
                    )
                    if ch == "𭳓"
                    else "並 cid09565 の業頭" + ("に横画" if wide else "")
                )
                + "、从 cid09805 を基に"
                + kind,
                [*water_side, *lid, *shell, *counters],
            )
    d, e, p, t, q, l, r = original("齋", 47210)
    h = original("亅", 9693)[0]
    q = (
        q[:6]
        + [line(467, 26)]
        + remap(h[2:8], lambda x, y: (528 + round((x - 542) * 0.68), y))
        + q[9:]
    )
    e = shift(e, -36, 16)
    r = r[:3] + [curve((702, 438), (751, 454), (792, 474)), line(790, 490)] + r[5:]
    yield form(
        "𭳯",
        1,
        47210,
        "齋の下を亅 cid09693 に、滿 cid24047 の氵",
        [*side, *fit([d, e, p, t, q, l, r], 254, -81, 963, 841)],
    )


def measures(original):
    s = Strokes(original)
    p = original("匕", 11567)[0]
    pre = remap(p[:12], lambda x, y: (x, y * 2 if y < 15 else y))
    roof = pre + [line(282, 726), line(344, 791), line(214, 839), END]
    a, b, c, *_ = original("真", 27818)
    frame = fit(original("直", 27755)[1:], 52, 153, 910, 601)
    for v in (0, 1):
        top = fit([roof], 189, 593, 839, 844)
        if v:
            top.append(s.cross(205, 772, 711, 0.83))
        else:
            top.append(
                fit(
                    [
                        [
                            start(164, 695),
                            line(167, 675),
                            curve((377, 681), (720, 724), (817, 756)),
                            line(853, 753),
                            line(776, 822),
                            curve((617, 765), (329, 708), (164, 695)),
                            END,
                        ]
                    ],
                    225,
                    681,
                    768,
                    804,
                )[0]
            )
        yield s.form(
            "𠤤",
            v,
            "匕 cid11567 の中を"
            + ("横" if v else "斜め")
            + "に、直 cid27755 の目は真 cid27818 の横画から離す",
            [
                *top,
                *frame,
                upright(145, 95, 466),
                *fit([a], 53, 78, 966, 167),
                *fit([b, c], 54, -80, 937, 60),
            ],
        )
    p = original("程", 29068)[3]
    h = original("亅", 9693)[0]
    stem = p[:11] + shift(h[1:8], -268, 0) + p[14:]
    stem = remap(stem, lambda x, y: (x - round(max(0, x - 290) * 0.34), y))
    yield form(
        "𮂺",
        1,
        29068,
        "程の禾に亅 cid09693、右は叐 cid11869",
        [stem, *fit(original("叐", 11869), 395, -78, 968, 843)],
    )
