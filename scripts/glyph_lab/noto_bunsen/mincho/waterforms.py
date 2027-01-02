"""Terminals and small internal strokes in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from trunks(original)
    yield from guests(original)
    yield from sides(original)
    yield from stops(original)
    yield from drops(original)


def trunks(original):
    a, p, c, d, _, _, b, t = original("樮", 22002)
    yield form(
        "樮", 2, 22002, "中央を縦に開く", [a, p, c, d, window(599, 425, 697, 732), b, t]
    )

    bar, a, b, c, d, e, f, g, p, t = original("檜", 22195)
    top, q, *rest = original("檜", 62354, 1)
    yield form(
        "檜",
        5,
        62354,
        "會の上の横画を離す、檜 cid22195",
        [top, q[:13] + q[23:], bar, *rest],
    )
    body = (
        p[:25]
        + [line(668, 519), line(668, 578)]
        + bar[2:-1]
        + [line(501, 608), line(508, 578), line(612, 578), line(612, 519)]
        + p[25:]
    )
    yield form(
        "檜",
        3,
        22195,
        "會の上の横画と中央の縦画をつなぐ",
        [a, b, c, d, e, f, g, body, t],
    )

    *a, p, q, top = original("檸", 22247)
    yield form(
        "檸",
        2,
        22247,
        "皿の下の横画を短く、丁を長く",
        [
            *a,
            p[:1]
            + [
                line(415, 211),
                line(424, 211),
                curve((443, 211), (473, 223), (473, 230)),
                line(473, 239),
                line(815, 239),
                line(815, 217),
                line(825, 217),
                curve((846, 217), (873, 227), (873, 236)),
            ]
            + p[8:],
            shift(q[:2], -19, 0) + q[2:11] + shift(q[11:15], 20, 0) + [END],
            top,
        ],
    )

    a, b, c, p, e = original("櫞", 22317)
    # Branch from the curved interior, as in 彖.
    body = (
        p[21:45]
        + [
            curve((817, 21), (823, 131), (789, 250)),
            curve((823, 157), (881, 53), (922, 16)),
        ]
        + p[49:51]
        + [curve((905, 144), (847, 234), (815, 299))]
        + shift(p[52:54], -12, -12)
        + [
            line(901, 421),
            curve((884, 396), (844, 351), (800, 323)),
            curve((768, 367), (721, 400), (689, 404)),
        ]
        + p[46:47]
        + p[3:7]
    )
    yield form(
        "櫞",
        3,
        22317,
        "豕の右払いを中から分岐",
        [a, b, c, [start(844, 512)] + p[8:21] + body + [END], e],
    )
    cap = [
        line(857, 512),
        line(857, 722),
        curve((873, 724), (882, 729), (890, 736)),
        line(822, 793),
        line(788, 759),
        line(607, 759),
        line(615, 730),
        line(796, 730),
        line(796, 635),
        line(603, 635),
        line(611, 606),
        line(796, 606),
        line(796, 512),
        END,
    ]
    yield form(
        "櫞",
        2,
        22317,
        "右上を彐に",
        [a, b, c, [start(544, 512)] + p[22:-1] + [line(906, 435)] + p[1:7] + cap],
    )


def guests(original):
    dot = original("捄", 18999)[0]
    for ch, cid in (("檳", 22237), ("殯", 22687)):
        a, b, c, *r = original(ch, cid)
        j = 0 if ch == "檳" else 2
        p = r[j]

        k = 0 if ch == "檳" else -7
        side = remap(
            dot,
            lambda u, v, k=k: (
                819 + round(0.86 * (u - 743)),
                569 + k + round(0.95 * (v - 807)),
            ),
        )
        top = (
            p[:18]
            + shift(
                [
                    curve((662, 441), (718, 472), (773, 506)),
                    curve((792, 505), (805, 508), (813, 518)),
                    line(750, 566),
                    line(701, 523),
                ],
                0,
                k,
            )
            + p[22:31]
        )
        end = p[31:]
        yield form(
            ch,
            2,
            cid,
            "貝の上に点、捄 cid18999",
            [a, b, c, *r[:j], top + end, *r[j + 1 :], side],
        )
        middle = shift(
            [
                line(637, 482),
                curve((608, 509), (575, 513), (539, 512)),
                line(532, 498),
                curve((569, 482), (594, 463), (607, 454)),
            ],
            0,
            k,
        )
        yield form(
            ch,
            3,
            cid,
            "貝の上に二点、捄 cid18999",
            [a, b, c, *r[:j], top[:-1] + middle + end, *r[j + 1 :], side],
        )


def sides(original):
    a, p, c, d = original("欬", 22466)
    bar = original("言", 37503)[0]
    yield form(
        "欬",
        2,
        22466,
        "亥の上部を二横、言 cid37503",
        [
            a,
            [start(41, 681)] + p[3:17] + [END],
            c,
            d,
            remap(
                bar,
                lambda x, y: (
                    119 + round((x - 205) * 0.60),
                    780 + round((y - 739) * 0.82),
                ),
            ),
        ],
    )

    a, p, c, d = original("欮", 22469)
    left = (
        p[:11]
        + [
            line(267, 304),
            line(147, 304),
            line(174, 510),
            curve((197, 513), (211, 523), (215, 534)),
            line(115, 548),
            line(72, 188),
            line(86, 186),
            curve((110, 184), (132, 195), (136, 206)),
            line(144, 274),
            line(267, 274),
            line(267, -78),
            line(278, -78),
            curve((305, -78), (328, -65), (328, -56)),
            line(328, 274),
            line(521, 274),
            curve((535, 274), (545, 280), (548, 291)),
            line(475, 353),
            line(439, 304),
            line(328, 304),
        ]
        + p[34:]
    )
    yield form("欮", 1, 22469, "左の中央を縦画、両端を払いと横画に", [a, left, c, d])

    p, _, a, b, d = original("歎", 22531)
    dot = original("欮", 22469)[0]
    q = (
        [start(39, 661), line(47, 631), line(260, 631)]
        + p[15:60]
        + [
            line(321, 631),
            line(530, 631),
            curve((545, 631), (554, 637), (558, 647)),
            line(478, 712),
            line(438, 661),
            line(345, 661),
            curve((396, 702), (441, 751), (466, 791)),
            curve((482, 790), (499, 796), (505, 805)),
            line(408, 837),
            curve((388, 778), (353, 707), (316, 661)),
            END,
        ]
    )
    yield form(
        "歎",
        4,
        22531,
        "上は丷と一、欮 cid22469",
        [
            q,
            a,
            b,
            d,
            remap(
                dot,
                lambda x, y: (
                    96 + round((x - 120) * 1.04),
                    822 + round((y - 832) * 0.72),
                ),
            ),
        ],
    )

    (p,) = original("止", 22572)
    # Lift the long baseline, leaving a clear extension below the bar.
    extended = [
        start(213, -79),
        line(224, -79),
        curve((256, -79), (281, -67), (281, -56)),
        line(281, -36),
        *p[2:21],
        END,
    ]

    def foot(x, y):
        if -36 <= y <= 58:
            y += 64
        elif 421 <= y <= 520:
            y -= 35
        return x - 16 if x < 351 else x, y

    yield form(
        "止",
        2,
        22572,
        "左の縦画を下へ延ばし、横画との段差を広げる",
        [remap(extended, foot)],
    )

    *rest, p = original("歯", 22592)
    q = (
        [start(821, 22)]
        + p[2:10]
        + [line(924, -7), curve((938, -7), (948, -1), (951, 9)), line(870, 79), END]
    )
    yield form("歯", 2, 22592, "右の縦画を省く", [*rest, q])

    a, b, p, q = original("歰", 22595)
    left = (
        [start(79, 585), line(88, 556), line(208, 556)]
        + p[4:22]
        + [curve((244, 690), (234, 641), (218, 585)), END]
    )
    right = (
        q[:3]
        + [
            curve((675, 690), (663, 640), (647, 585)),
            line(516, 585),
            line(525, 556),
            line(637, 556),
        ]
        + q[9:]
    )
    yield form("歰", 2, 22595, "刀の中を短い横画に", [a, b, left, right])


def stops(original):
    a, d, p, b, c = original("歲", 22598)
    # Build 示 with its own right dot above the diagonal.
    dot = remap(
        d, lambda x, y: (448 + round((x - 669) * 0.67), 296 + round((y - 566) * 0.85))
    )
    body = p[:9] + [curve((398, 74), (428, 87), (428, 147))] + p[17:]
    rise = [
        start(219, -59),
        line(227, -76),
        curve((380, -36), (508, 36), (598, 150)),
        curve((615, 145), (625, 149), (632, 158)),
        line(562, 207),
        curve((493, 96), (372, 5), (219, -59)),
        END,
    ]
    yield form("歲", 2, 22598, "示の右に点を加える", [a, d, b, c, body, dot, rise])
    short = remap(
        p[:3]
        + [line(372, 143), line(382, 143), curve((409, 143), (428, 154), (428, 165))]
        + p[17:],
        lambda x, y: (x, y - 74),
    )
    bar = original("言", 37503)[0]
    top = remap(
        bar, lambda x, y: (260 + round((x - 205) * 0.47), 334 + round((y - 739) * 0.82))
    )
    yield form(
        "歲",
        3,
        22598,
        "示の横画二本、言 cid37503",
        [
            shift(a, 8, -70),
            d,
            b,
            c,
            short,
            top,
            shift(dot, 0, -72),
            shift(rise, 0, -32),
        ],
    )

    dot, p, e, _, q, lower, left, eye = original("殩", 22680)
    mid = (
        [start(480, 736), curve((458, 654), (413, 562), (357, 503))]
        + p[2:15]
        + [
            line(533, 662),
            line(558, 734),
            line(639, 734),
            curve((652, 734), (662, 740), (665, 750)),
            line(595, 812),
            line(556, 764),
            line(438, 764),
            line(446, 736),
            END,
        ]
    )
    last = (
        q[:2]
        + [
            line(856, 733),
            curve((843, 686), (821, 638), (786, 594)),
            curve((750, 622), (747, 637), (720, 649)),
            line(713, 632),
            curve((708, 614), (743, 587), (758, 552)),
        ]
        + q[4:7]
        + [
            curve((838, 462), (870, 425), (885, 392)),
            curve((939, 354), (1004, 431), (818, 563)),
        ]
        + q[11:]
    )
    yield form(
        "殩",
        1,
        22680,
        "米の上を横画と交差させる",
        [dot, mid, e, last, lower, left, eye],
    )

    _, _, a, b, c, p, d, e = original("毓", 22764)
    eyes = [
        window(x, y, r, t)
        for x, r in ((180, 242), (294, 347))
        for y, t in ((160, 357), (386, 568))
    ]
    eyes = [
        remap(path, lambda x, y: (x - round((568 - y) * 0.105), y)) for path in eyes
    ]
    yield form("毓", 2, 22764, "母の中を縦画に", [a, b, c, p, *eyes])

    _, _, a, _, b, p, c, d = original("毺", 22827)
    _, t, u, v, w, _, roof = original("兪", 10907)

    def side(x, y):
        return 665 + round((x - 525) * 0.64), 544 + round((y - 473) * 0.81)

    def head(x, y):
        return 380 + round((x - 38) * 0.63), 834 + round((y - 834) * 0.62)

    base = [a, remap(v, side), remap(w, side), remap(roof, head), d]
    yield form("毺", 1, 22827, "右は兪 cid10907、内側は横画", [*base, p, b, c])

    def small(x, y):
        return 486 + round((x - 225) * 0.52), 454 + round((y - 355) * 0.766)

    yield form(
        "毺",
        0,
        22827,
        "右は兪 cid10907、内側は点二つ",
        [
            *base,
            p[:1] + [line(474, 479), line(584, 479)] + p[3:],
            remap(t, small),
            remap(u, small),
        ],
    )


def drops(original):
    a, p, e = original("氐", 22869)
    dot = original("求", 22942)[0]
    yield form(
        "氐",
        2,
        22869,
        "氏の右上に点、求 cid22942",
        [
            a,
            p,
            e,
            remap(
                dot,
                lambda x, y: (
                    702 + round((x - 605) * 0.70),
                    704 + round((y - 805) * 0.645),
                ),
            ),
        ],
    )

    a, d, p = original("求", 22942)
    water = [
        start(54, 391),
        line(62, 361),
        line(310, 361),
        curve((259, 222), (157, 105), (40, 25)),
        line(50, 9),
        curve((193, 77), (306, 192), (390, 351)),
        curve((405, 353), (417, 358), (423, 365)),
        line(346, 431),
        line(306, 391),
        END,
    ]
    yield form("求", 3, 22942, "左下を水の形に", [a, water, p[:24] + p[29:]])
    yield form("求", 2, 22942, "右上の点を省く", [d, p])

    a, b, c, p = original("汶", 23019)
    q = (
        [
            start(459, 606),
            line(451, 570),
            curve((438, 550), (412, 513), (377, 469)),
            line(439, 432),
            curve((451, 441), (458, 457), (453, 469)),
            line(479, 537),
        ]
        + p[8:28]
        + [END]
    )
    eye = (
        [start(512, 606), line(765, 606)]
        + p[29:30]
        + [curve((561, 312), (515, 456), (497, 575)), END]
    )
    yield form("汶", 1, 23019, "文の右払いを上の横画から起こす", [a, b, c, q, eye])

    a, b, c, d, p = original("沈", 23047)
    yield form(
        "沈",
        2,
        23047,
        "右上に点、求 cid22942",
        [
            a,
            b,
            c,
            d,
            p,
            remap(
                dot,
                lambda x, y: (
                    687 + round((x - 605) * 0.76),
                    803 + round((y - 805) * 0.76),
                ),
            ),
        ],
    )
    a, b, p = original("沗", 23071)
    yield form(
        "沗",
        2,
        23071,
        "天の第一横画を長く",
        [
            a,
            b,
            shift(p[:2], -75, 0)
            + p[2:4]
            + shift(p[4:6], 70, 0)
            + p[6:18]
            + shift(p[18:22], -78, 0)
            + p[22:24]
            + shift(p[24:28], 61, 0)
            + [END],
        ],
    )
    *parts, p = original("没", 23086)
    first = p[:5] + [
        line(519, 789),
        curve((541, 792), (550, 801), (553, 813)),
        line(455, 824),
        END,
    ]
    last = (
        [start(701, 824)]
        + p[7:19]
        + [line(766, 787), curve((789, 791), (800, 801), (802, 813)), END]
    )
    yield form("没", 2, 23086, "殳の上を左右に分ける", [*parts, first, last])
