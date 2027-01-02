"""Noto Serif CJK variants with the 弓, 夕, 心, 大 and 口 radicals."""

from .alternates import END, curve, form, line, remap, shift, start
from .fragments import Strokes, fit, solid


def draw(original):
    yield from walls(original)
    yield from sleeves(original)
    yield from reach(original)
    yield from below(original)
    yield from rooms(original)
    yield from bows(original)
    yield from hearts(original)


def walls(original):
    Strokes(original)
    _, p, _ = original("乕", 9625)
    cap = (
        p[:29]
        + [line(225, 468), line(225, 581)]
        + p[30:34]
        + [line(225, 610), line(225, 701), curve((420, 709), (654, 739), (818, 772))]
        + p[37:]
    )
    left = original("號", 35758)[2:5]
    yield form(
        "𭈹",
        1,
        9625,
        "乕上の中央の縦を省く、號 cid35758 の左",
        [
            *left,
            [start(161, 545), line(142, 426), line(197, 426), line(222, 545), END],
            *fit([cap], 343, -77, 978, 836),
        ],
    )
    p, *q = original("嚴", 13050)
    head = original("口", 11898)
    for v in (0, 1):
        word = (
            p
            if not v
            else p[:13]
            + [
                line(453, 440),
                curve((467, 442), (478, 446), (485, 453)),
                line(418, 511),
                line(385, 476),
            ]
            + p[18:20]
            + [line(392, 446), line(370, 370)]
            + p[22:]
        )
        yield form(
            "𫝝",
            v,
            13050,
            "上は口 cid11898 に一本の縦画、敢の上は" + ("折れ" if v else "工"),
            [*fit(head, 200, 610, 862, 836), solid(463, 640, 528, 809), word, *q[:5]],
        )


def sleeves(original):
    s = Strokes(original)
    _, p, a, b, c, *_ = original("襄", 37135)
    hood = original("帯", 16772)[4]
    for v in (0, 1):
        stem = fit(original("口", 11898), 235 if v else 273, 555, 828, 709)
        stem.append(s.cross(75, 935, 734))
        if v:
            stem.append(
                [
                    start(465, 841),
                    line(465, 667),
                    line(529, 667),
                    line(529, 804),
                    curve((548, 808), (557, 815), (561, 830)),
                    END,
                ]
            )
        else:
            stem.append(
                [
                    start(442, 843),
                    curve((310, 712), (202, 655), (49, 609)),
                    line(56, 593),
                    curve((237, 622), (402, 701), (506, 794)),
                    curve((527, 793), (538, 801), (542, 810)),
                    END,
                ]
            )
        yield s.form(
            "𭋛",
            v,
            "襄 cid37135 と帯 cid16772、上は" + ("縦" if v else "斜めに払う"),
            [
                *stem,
                *fit([hood], 46, 421, 970, 547),
                *fit([p, a, b, c], 31, -78, 925, 430),
            ],
        )
    t = original("乞", 9639)[0]
    a, b = original("夂", 13988)
    for v in (0, 1):
        y = 417 if v else 457
        head = fit([t], 77, 523, 930, 838)
        rows = [
            solid(249, y, 312, 687),
            [
                start(652, 823),
                line(652, y),
                line(716, y),
                line(716, 782),
                curve((738, 785), (745, 797), (749, 810)),
                END,
            ],
            solid(277, 560 if v else 543, 684, 590 if v else 573),
            s.cross(52, 966, y - 12),
        ]
        if v:
            rows.append(solid(278, 475, 676, 502))
        yield s.form(
            "𭐣",
            v,
            "乞 cid09639 と夂 cid13988、間に" + ("二横" if v else "一横"),
            [*head, *rows, *fit([a, b], 56, -79, 943, y + 7)],
        )


def reach(original):
    s = Strokes(original)
    p, q = original("外", 14030)
    mark = original("丶", 9586)[0]
    for ch, v in (("𫝣", 0), ("𫝣", 1), ("𫝣", 2), ("𭐳", 0), ("𭐳", 1)):
        short = ch == "𭐳"
        full = v == 1 if not short else v == 0
        left = p[:4] + p[6:] if full else p
        cross = (386 if v else 397) if short else (425, 461, 361)[v]
        body = [
            left,
            s.cross(205 if full else 510, 953, cross, 0.72),
            [start(666, 827)] + shift(q[3:6] + q[11:13], -9, 0) + [END],
        ]
        if not short:
            body.append(
                s.cross(
                    508 if v == 1 else 529,
                    940,
                    283 if v == 1 else 562 if v == 2 else 617,
                    0.71,
                )
            )
        body.extend(
            fit(
                [mark],
                702,
                65 if v == 2 else 140 if short else 91,
                961,
                211 if v == 2 else 323 if short else 238,
            )
        )
        if short:
            body.extend(
                fit([mark], 461, 102 if not v else 152, 628, 283 if not v else 294)
            )
            if v:
                body.append(
                    [
                        start(420, 179),
                        line(410, 177),
                        curve((415, 67), (454, 16), (482, 16)),
                        curve((515, 16), (534, 49), (552, 123)),
                        line(542, 126),
                        curve((505, 61), (462, 76), (420, 179)),
                        END,
                    ]
                )
        yield s.form(
            ch,
            v,
            "外 cid14030 と丶 cid09586、"
            + ("横画を通す" if full else "横は右に置く")
            + ("、下に折れ" if short and v else ""),
            body,
        )


def below(original):
    s = Strokes(original)
    p = original("大", 14054)[0]
    q = original("号", 11923)[2]
    for v in (0, 1):
        cap = [
            s.cross(56, 940, 680),
            s.bend(144 if not v else 193, 758, 330, 589),
            solid(185 if v else 158, 381, 778, 410),
        ]
        if v:
            cap.append(s.post(169, 334, 584, 62, True))
        legs = (
            p[:3]
            + [
                line(445, 374),
                curve((445, 192), (379, 24), (45, -67)),
                line(54, -82),
                curve((376, -26), (478, 81), (499, 206)),
                curve((555, 42), (705, -43), (892, -71)),
                curve((902, -41), (936, -27), (966, -23)),
                line(966, -11),
                curve((749, 39), (581, 102), (518, 265)),
            ]
            + p[18:]
        )
        low = (
            [
                start(156, 321),
                line(90, 95),
                line(143, 81),
                line(203, 267),
                line(819, 267),
                curve((815, 221), (803, 178), (783, 161)),
            ]
            + remap(q[8:14], lambda x, y: (x + 168 if x < 566 else x + 135, y + 160))
            + [curve((860, 162), (875, 208), (883, 260))]
            + shift(q[15:18], 68, 30)
            + [line(229, 296), END]
        )
        yield s.form(
            "𭑅",
            v,
            "大 cid14054 と号 cid11923 の下部、上の左を"
            + ("閉じる" if v else "開ける"),
            [*cap, legs, low],
        )
    a, b = original("刄", 11144)
    q = (
        [start(158, 543), line(145, 532)]
        + b[8:33]
        + [curve((304, 465), (224, 508), (158, 543)), END]
    )
    yield form(
        "𭑕",
        1,
        11144,
        "刄の斜線を一点で起こす、甧 cid26942 と大 cid14054",
        [
            *fit(original("甧", 26942)[4:], 37, 341, 487, 838),
            *fit([q, a], 484, 365, 969, 829),
            *fit([p], 45, -78, 956, 348),
        ],
    )


def rooms(original):
    s = Strokes(original)
    p, _, _, base = original("學", 15403)
    for v in (0, 1):
        head = (
            p
            if not v
            else p[:16]
            + [line(686, 816), line(645, 775)]
            + p[18:30]
            + [line(327, 544), line(327, 573)]
            + p[34:]
        )
        upr = [start(417, 837), line(417, 629), line(476, 629), line(476, 691)]
        if not v:
            upr = upr[:3] + [
                line(476, 750),
                line(591, 750),
                curve((605, 750), (610, 755), (614, 766)),
                line(561, 814),
                line(527, 779),
                line(476, 779),
            ]
        else:
            upr.extend(
                [
                    curve((548, 712), (585, 732), (609, 750)),
                    curve((623, 747), (632, 749), (638, 755)),
                    line(587, 805),
                    curve((557, 775), (515, 742), (476, 716)),
                ]
            )
        upr.extend([line(476, 805), curve((494, 810), (505, 817), (506, 827)), END])
        if v:
            foot = [
                start(375, 568),
                line(382, 539),
                line(535, 539),
                line(535, 453),
                line(596, 453),
                line(596, 630),
                curve((604, 632), (616, 638), (623, 645)),
                line(560, 687),
                line(526, 658),
                line(442, 658),
                line(442, 632),
                line(535, 632),
                line(535, 568),
                END,
            ]
        else:
            foot = [
                start(413, 459),
                line(475, 459),
                line(475, 573),
                line(548, 573),
                line(548, 453),
                line(607, 453),
                line(607, 677),
                curve((619, 680), (631, 686), (637, 695)),
                line(573, 723),
                line(540, 701),
                line(477, 707),
                line(477, 679),
                line(548, 679),
                line(548, 602),
                line(413, 602),
                END,
            ]
        yield form(
            "𫝯",
            v,
            15403,
            "學の中を" + ("斜めに渡し、下を左に出す" if v else "右向きの横と折れ"),
            [head, base, upr, foot],
        )
    t = original("乞", 9639)[0]
    for v in (0, 1):
        top = fit([t], 48, 375, 923, 838)
        posts = [solid(547, -66, 613, 626), s.cross(48, 972, 174)]
        if v:
            posts.extend(
                [
                    s.cross(142, 500, 515, 0.58),
                    s.cross(155, 498, 305, 0.57),
                    solid(277, 314, 337, 536),
                ]
            )
        else:
            posts.extend([s.cross(211, 482, 449, 0.6), s.cross(189, 482, 298, 0.61)])
        yield s.form(
            "𭘾", v, "乞 cid09639 の下に" + ("工" if v else "二横"), [*top, *posts]
        )


def bows(original):
    s = Strokes(original)
    w = original("幽", 16895)[1:3]
    fold = original("氏", 22867)[0]
    q = original("号", 11923)[2]
    stem = (
        [start(455, 833), line(477, 410)]
        + shift(fold[12:20], -16, 3)
        + [
            line(526, 417),
            line(526, 789),
            curve((549, 794), (559, 803), (564, 819)),
            END,
        ]
    )
    for v in (0, 1, 2):
        hook = fit([q], 29, -77, 501, 413)[0]
        end = [line(357, 230)] + shift(hook[7:18], -37, 29)
        if v:
            leg = (
                [
                    start(192, 220),
                    curve((183, 82), (135, 16), (44, -55)),
                    line(54, -74),
                    curve((192, -7), (242, 67), (255, 230)),
                ]
                + end
                + [line(257, 256)]
            )
            if v == 1:
                leg.extend(
                    [
                        line(257, 318),
                        curve((275, 322), (285, 331), (288, 344)),
                        line(192, 355),
                        line(192, 256),
                        line(43, 256),
                        line(52, 230),
                        line(192, 230),
                        END,
                    ]
                )
            else:
                leg.extend([line(257, 415), line(192, 415), END])
        else:
            leg = (
                [start(147, 418), line(75, 160), line(132, 142), line(159, 230)]
                + end
                + [line(168, 256), line(211, 418), END]
            )
        yield s.form(
            "𭙌",
            v,
            "幽 cid16895 の幺と氏 cid22867、号 cid11923 の下は"
            + ("折れ", "横から離す", "横から払う")[v],
            [
                *fit(w, 70, 443, 410, 831),
                *fit(w, 562, 467, 912, 816),
                s.cross(38, 953, 397),
                stem,
                leg,
            ],
        )
    p = original("彌", 17313)[4]
    a, b, _ = original("来", 20797)
    left, right = original("父", 25650)[:2]
    hook = original("冂", 10946)[0]
    for v in range(6):
        cap = (
            s.cross(364, 943, 742, 0.73)
            if v != 1
            else [
                start(359, 711),
                line(362, 692),
                curve((519, 702), (773, 738), (884, 767)),
                curve((911, 760), (930, 764), (943, 779)),
                line(868, 839),
                curve((740, 791), (538, 741), (359, 711)),
                END,
            ]
        )
        if v == 4:
            dots = [
                *fit([left], 316, 505, 558, 720),
                *fit([right], 698, 549, 1007, 699),
            ]
        else:
            dots = [*fit([a], 397, 564, 584, 722), *fit([b], 703, 565, 922, 713)]
        body = [s.post(416, -75, 519, 61, True)]
        if v == 5:
            body.append(s.bend(427, 855, -77, 520))
        else:
            body.append(
                [start(439, 520), line(439, 491), line(852, 491)]
                + remap(
                    hook[6:13],
                    lambda x, y: (852 + round((x - 819) * (0.64 if x < 819 else 1)), y),
                )
                + [line(918, 472)]
                + shift(hook[14:17], 33, -230)
                + [END]
            )
        body.append(solid(453, 323, 886, 352))
        body.append(
            s.cross(356, 968, 162, 0.60) if v < 2 else solid(432, 162, 883, 191)
        )
        body.append(
            solid(621, 177 if v in (0, 1, 3) else -61, 683, 752 if v != 1 else 738)
        )
        yield s.form(
            "𭚶",
            v,
            "彌 cid17313 の弓、"
            + ("父 cid25650" if v == 4 else "来 cid20797")
            + " の二点、"
            + ("冂 cid10946 の鉤" if v != 5 else "縦を立てる")
            + "、"
            + (
                "下の横を出す",
                "上の横を斜めに",
                "中央の縦を下へ",
                "中を田に",
                "点を外に",
                "鉤なし",
            )[v],
            [p, cap, *dots, *body],
        )


def hearts(original):
    s = Strokes(original)
    p, q = original("彦", 17364)[3:]
    a, b, c = original("亥", 9740)
    lower = original("久", 9605)[0]
    for v in (0, 1):
        sweep = original("人", 9779)[0]
        main = (
            c[:4]
            + [curve((701, 45), (813, -29), (923, -66))]
            + shift(sweep[7:9], 32, 11)
            + [curve((857, 38), (726, 98), (623, 173))]
            + c[6:]
        )
        body = (
            fit([lower], 195, -78, 923, 483)
            if not v
            else fit([a, main], 198, -81, 962, 463)
        )
        yield form(
            "𫝸",
            v,
            17364,
            "彦の下は" + ("亥 cid09740 と人 cid09779 の払い" if v else "久 cid09605"),
            [p, q, *body],
        )
    a, b, c, d, p, *_ = original("慧", 18213)
    for v in (0, 1):
        cap = [
            s.cross(93, 925, 745),
            s.cross(483, 837, 624, 0.63),
            solid(442, 526 if v else 490, 508, 759),
            [
                start(160 if not v else 245, 679),
                line(160 if not v else 245, 455 if not v else 526),
                line(222 if not v else 306, 455 if not v else 526),
                line(222 if not v else 306, 644),
                line(251 if not v else 335, 666),
                END,
            ],
        ]
        middle = fit([p], 172, 192, 856, 548)
        if v:
            cap.append(s.cross(61, 956, 514))
            middle = fit([p], 112, 188, 838, 438) + [s.cross(63, 961, 293, 0.62)]
        yield s.form(
            "𭜳",
            v,
            "慧 cid18213 の心、上は" + ("中の横を通す" if v else "縦画の左をあける"),
            [a, b, c, d, *cap, *middle],
        )
    a, p, b, c = original("慕", 18178)[4:]
    h, i, j, k = original("泰", 23204)[:4]
    l = original("為", 24869)[0]
    for v in (0, 1):
        head = (
            [a]
            if not v
            else [
                a[:8]
                + [
                    line(452, 715),
                    curve((465, 715), (475, 720), (479, 730)),
                    line(426, 779),
                    line(398, 744),
                ]
                + a[22:],
                [start(517, 715)] + a[8:22] + [line(509, 744), END],
            ]
        )
        yield form(
            "𪷂",
            v,
            18178,
            "慕の下に泰 cid23204 と為 cid24869 の点、草冠を"
            + ("分ける" if v else "つなぐ"),
            [
                *head,
                p,
                b,
                c,
                *fit([h], 322, -80, 567, 281),
                i,
                j,
                *fit([k], 547, 114, 735, 224),
                *fit([l], 187, 116, 411, 225),
            ],
        )
