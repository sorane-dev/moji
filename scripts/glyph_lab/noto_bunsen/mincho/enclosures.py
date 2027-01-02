"""Registered stroke forms in the components 又, 口 and 囗."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from crosses(original)
    yield from mouths(original)
    yield from squares(original)
    yield from enclosures(original)


def crosses(original):
    p, counter = original("叐", 11869)
    dot = original("冬", 11004)[0]
    plain = (
        p[:25]
        + [
            curve((675, 176), (733, 251), (779, 335)),
            curve((800, 338), (811, 344), (817, 357)),
            line(721, 398),
            curve((680, 304), (626, 207), (555, 142)),
            curve((480, 194), (419, 261), (379, 343)),
        ]
        + p[30:]
    )
    down = remap(
        dot, lambda x, y: (569 + round(0.47 * (x - 374)), 684 + round(0.86 * (y - 299)))
    )
    yield form("叐", 1, 11869, "下の横画なし", [plain])
    yield form("叐", 2, 11869, "下の横画なし、冬 cid11004 の点", [plain, down])
    shoulder = (
        p[:3]
        + [
            curve((439, 575), (446, 615), (451, 653)),
            curve((474, 655), (484, 662), (490, 674)),
            line(434, 692),
        ]
        + p[4:]
    )
    yield form(
        "叐",
        3,
        11869,
        "縦画に肩、冬 cid11004 の点",
        [shoulder, counter, shift(down, 14, -3)],
    )

    a, b, k, h, c, d = original("叔", 11874)
    post = [
        line(120, 485),
        line(120, 685),
        curve((140, 690), (149, 699), (151, 710)),
        line(56, 723),
        line(56, 402),
        line(68, 402),
        curve((94, 402), (120, 415), (120, 426)),
        line(120, 456),
        line(260, 456),
    ]
    cap = h[:2] + post + k[1:8] + [line(324, 456)] + h[4:]
    yield form("叔", 2, 11874, "左上に縦画", [a, b, cap, c, d])

    _, cap, _, foot, eye = original("叜", 11885)
    roof = (
        cap[:13]
        + [
            line(536, 721),
            line(536, 804),
            curve((557, 809), (566, 817), (568, 828)),
            line(472, 842),
            line(472, 721),
        ]
        + cap[17:]
    )
    right = remap(
        dot, lambda x, y: (593 + round(0.73 * (x - 374)), 666 + round(1.03 * (y - 299)))
    )
    left = remap(
        original("公", 10913)[1],
        lambda x, y: (148 + round(0.642 * (x - 42)), 656 + round(0.44 * (y - 809))),
    )
    mid = remap(
        original("介", 9800)[0], lambda x, y: (x, 578 + round(0.69 * (y - 838)))
    )
    foot, eye = (
        remap(v, lambda x, y: (x, -78 + round(0.855 * (y + 78)))) for v in (foot, eye)
    )
    yield form(
        "叜",
        1,
        11885,
        "公 cid10913、冬 cid11004、介 cid09800 を上部に配置",
        [roof, right, left, mid, foot, eye],
    )

    p, eye, left = original("叝", 11886)
    top = (
        p[:21]
        + [line(828, 506), line(841, 506), curve((879, 506), (893, 522), (893, 527))]
        + p[28:]
    )
    yield form("叝", 2, 11886, "右上のはねなし", [top, eye, left])

    _, eye, p, _ = original("叟", 11889)
    bars = [start(72, 281)] + p[3:17] + [END]
    cap = original("申", 26960)

    def post(x, y):
        return (
            x,
            round(390 + (y - 233) * 0.645)
            if y >= 233
            else 319
            if y < 100
            else 338 + round((y - 147) * 0.6),
        )

    q = [remap(u, post) for u in cap]
    q[1] = (
        q[1][:6]
        + [line(464, 318), line(478, 318), curve((514, 318), (530, 330), (530, 338))]
        + q[1][9:]
    )
    yield form("叟", 4, 11889, "申 cid26960 の上部と又", [bars, eye, *q])


def mouths(original):
    p, eye, k = original("号", 11923)
    loop = (
        p[:5]
        + [line(323, 531), line(287, 417)]
        + [line(43, 417)]
        + k[1:24]
        + [line(358, 417), line(397, 531)]
        + p[5:]
    )
    yield form("号", 2, 11923, "下の斜画を口に接続", [loop, eye])

    p, *q = original("君", 11967)
    left = (
        p[:9]
        + [curve((156, 130), (235, 176), (291, 222))]
        + p[10:22]
        + [line(333, 264), curve((358, 305), (383, 362), (399, 415))]
        + p[25:]
    )
    yield form("君", 2, 11967, "口の左上を斜画につなぐ", [left, *q])

    a, b, eye, p = original("含", 11994)
    turn = p[:2] + [
        line(475, 431),
        curve((452, 365), (401, 319), (318, 292)),
        line(324, 278),
        curve((434, 293), (519, 349), (554, 431)),
        line(831, 431),
        curve((845, 431), (855, 436), (857, 447)),
        line(772, 513),
        line(726, 460),
        END,
    ]
    lower = [start(277, 247)] + p[5:18] + [END]
    yield form("含", 2, 11994, "今の下を左払い", [a, b, eye, lower, turn])

    p, _, _, eye, low = original("咼", 12209)
    inside = [
        start(472, 719),
        curve((455, 607), (404, 529), (337, 480)),
        line(346, 467),
        curve((407, 489), (449, 534), (488, 587)),
        curve((536, 556), (590, 504), (607, 465)),
        curve((673, 433), (690, 550), (497, 601)),
        curve((507, 619), (521, 651), (531, 677)),
        curve((552, 680), (561, 689), (566, 700)),
        END,
    ]
    yield form(
        "咼",
        2,
        12209,
        "上の囲みの内側に人",
        [p, window(314, 430, 688, 748), inside, eye, low],
    )
    top = (
        p[:25]
        + [
            line(530, 777),
            line(530, 806),
            curve((549, 812), (562, 818), (565, 830)),
            line(468, 844),
            line(468, 777),
        ]
        + p[25:]
    )
    upper = [
        start(468, 748),
        curve((462, 615), (421, 533), (337, 474)),
        line(346, 461),
        curve((415, 484), (468, 521), (498, 597)),
        curve((550, 553), (590, 494), (614, 465)),
        curve((682, 438), (680, 550), (504, 611)),
        curve((520, 651), (528, 702), (530, 748)),
        line(688, 748),
        line(688, 430),
        line(314, 430),
        line(314, 748),
        END,
    ]
    yield form("咼", 3, 12209, "中央の縦画を上に伸ばす", [top, upper, eye, low])

    a, p, eye, low = original("哉", 12225)
    simple = (
        p[:9]
        + [curve((627, 213), (731, 39), (833, -33))]
        + p[14:21]
        + [curve((689, 258), (673, 360), (661, 494))]
        + p[26:]
    )
    yield form("哉", 2, 12225, "戈の左払いを省く", [a, simple, eye, low])

    a, b, c, p = original("哲", 12278)
    bend = (
        p[:8]
        + [
            line(713, 392),
            curve((713, 324), (731, 313), (802, 313)),
            line(898, 313),
            curve((945, 313), (969, 322), (969, 340)),
            curve((969, 365), (944, 375), (908, 363)),
            line(805, 363),
            curve((786, 363), (779, 367), (779, 393)),
        ]
        + p[11:]
    )
    yield form("哲", 2, 12278, "斤の終端を右に曲げる", [a, b, c, bend])


def squares(original):
    a, p, eye, low = original("商", 12414)
    loop = p[:5] + p[22:]
    points = [
        start(298, 477),
        line(287, 468),
        curve((322, 443), (371, 385), (390, 340)),
        curve((461, 300), (477, 435), (298, 477)),
        END,
    ]
    right = (
        low[:13]
        + [
            line(532, 291),
            curve((568, 326), (614, 388), (650, 444)),
            curve((673, 445), (686, 453), (689, 466)),
            line(591, 500),
            curve((577, 439), (546, 360), (506, 291)),
        ]
        + low[13:]
    )
    yield form("商", 4, 12414, "内側に丷", [a, loop, eye, points, right])

    p, b, _, _, _, cap = original("啚", 12445)
    w = (
        p[:5]
        + [line(450, 601), line(421, 503)]
        + p[7:13]
        + [
            line(485, 503),
            line(506, 567),
            curve((525, 571), (538, 577), (539, 589)),
            line(483, 601),
        ]
        + p[15:]
    )
    # A sloping left partition meets both bars of the enclosure.
    # The through stroke crosses the long horizontal rule.
    w = (
        w[:9]
        + [line(413, 474), line(393, 397)]
        + b[13:-1]
        + [line(158, 397)]
        + b[1:13]
        + [line(457, 397), line(477, 474)]
        + w[9:]
    )
    lower = [
        window(222, 15, 392, 367),
        window(456, 15, 568, 113),
        window(456, 143, 568, 238),
        window(456, 268, 568, 367),
        window(632, 15, 783, 367),
    ]
    yield form("啚", 3, 12445, "斜めの縦画と目", [w, cap, *lower])

    p, q, a, b, _, w = original("喜", 12549)
    full = (
        p[:8]
        + [line(464, 603), line(464, 533)]
        + w[13:-1]
        + [line(223, 533)]
        + w[1:13]
        + [line(531, 533), line(531, 603)]
        + p[8:]
    )
    # Carry both dots through the lower bar.
    q = (
        [
            start(320, 348),
            line(311, 339),
            curve((323, 318), (332, 284), (341, 253)),
            line(49, 253),
            line(58, 224),
            line(344, 224),
            line(351, 194),
            curve((381, 170), (411, 183), (406, 224)),
            line(538, 224),
            line(522, 179),
            line(539, 173),
            line(587, 224),
        ]
        + q[9:13]
        + [
            line(612, 253),
            line(657, 303),
            curve((677, 302), (688, 310), (697, 321)),
            line(601, 357),
            curve((590, 322), (577, 282), (554, 253)),
            line(397, 253),
            curve((382, 288), (362, 320), (320, 348)),
            END,
        ]
    )
    a, b = (remap(r, lambda x, y: (x, round((y + 79) * 0.883) - 79)) for r in (a, b))
    yield form(
        "喜",
        4,
        12549,
        "中央を貫く縦画",
        [full, window(288, 396, 464, 504), window(531, 396, 707, 504), q, a, b],
    )

    p, *more = original("喪", 12576)
    top = (
        [start(529, 442)]
        + p[8:21]
        + [
            line(464, 419),
            line(474, 419),
            curve((507, 419), (529, 435), (529, 442)),
            END,
        ]
    )
    bottom = p[:7] + p[22:]
    yield form("喪", 2, 12576, "上部の縦画を短く", [top, bottom, *more])

    p, *more = original("單", 12585)
    side = (
        p[:7]
        + [
            line(129, 134),
            line(129, 252),
            curve((149, 257), (161, 265), (162, 278)),
            line(65, 291),
            line(65, 28),
            line(76, 28),
            curve((102, 28), (129, 40), (129, 50)),
            line(129, 104),
        ]
        + p[9:]
    )
    yield form("單", 2, 12585, "左下に縦画", [side, *more])

    p = original("器", 12911)[0]
    # Two connected boxes above and below the central strokes.
    top = (
        [start(144, 774)]
        + p[55:59]
        + [
            line(796, 548),
            line(796, 493),
            line(806, 493),
            curve((837, 493), (859, 508), (859, 513)),
            line(859, 733),
        ]
        + shift(p[50:53], 416, 0)
        + p[53:55]
        + [END]
    )
    top = remap(top, lambda x, y: (x, round(600 + (y - 548) * 0.84)))
    bottom = (
        p[:10]
        + p[30:36]
        + p[36:44]
        + [
            line(433, 418),
            curve((454, 440), (474, 463), (494, 486)),
            curve((511, 487), (528, 493), (531, 504)),
            line(443, 535),
            curve((418, 494), (384, 454), (351, 418)),
            END,
        ]
    )
    inner = [
        start(219, 227),
        curve((293, 270), (369, 337), (408, 388)),
        line(591, 388),
        curve((637, 313), (705, 265), (778, 227)),
        END,
    ]
    shared = [
        top,
        window(205, 626, 467, 765),
        window(529, 626, 796, 765),
        bottom,
        inner,
        window(217, 12, 467, 197),
        window(529, 12, 790, 197),
    ]
    yield form("器", 4, 12911, "二つの口を上下で連結", shared)
    dot = remap(
        original("冬", 11004)[0],
        lambda x, y: (592 + round((x - 374) * 0.49), 552 + round((y - 299) * 0.67)),
    )
    yield form("器", 5, 12911, "二つの口を上下で連結、冬 cid11004 の点", [*shared, dot])


def enclosures(original):
    p, a, b, c, d, h, *mouth = original("嚔", 12991)
    left = [start(591, 621), line(591, 561)] + h[4:-1] + [END]
    right = h[:4] + [line(654, 561), line(654, 621), END]
    yield form(
        "嚔", 2, 12991, "中の縦画を田まで下ろす", [p, a, b, c, d, left, right, *mouth]
    )

    p = original("囎", 13101)
    # Draw a separate short rule above the grid on the right.
    rule = [
        start(641, 657),
        line(650, 631),
        line(807, 631),
        curve((818, 631), (824, 635), (826, 643)),
        line(777, 688),
        line(751, 657),
        END,
    ]
    yield form("囎", 5, 13101, "右上に短い横画", [*p, rule])

    p, a, b, t, c, d = original("囓", 13109)
    end = t[27:30]
    hook = (
        [
            start(491, 562),
            line(605, 562),
            curve((618, 562), (627, 568), (630, 578)),
            line(568, 628),
            line(533, 590),
            line(491, 590),
            line(491, 655),
            line(592, 655),
            curve((604, 655), (614, 660), (617, 670)),
            line(557, 717),
            line(526, 683),
            line(491, 683),
            line(491, 735),
        ]
        + t[8:19]
        + [
            line(434, 683),
            line(329, 683),
            line(337, 655),
            line(434, 655),
            line(434, 590),
            line(312, 590),
            line(320, 562),
            line(434, 562),
        ]
        + end
        + [END]
    )
    yield form("囓", 3, 13109, "上の払いと二本の横画", [p, a, b, hook, c, d])
    upright = (
        [
            start(491, 585),
            line(491, 650),
            line(596, 650),
            curve((610, 650), (617, 655), (620, 665)),
            line(562, 718),
            line(528, 679),
            line(491, 679),
            line(491, 747),
            line(609, 747),
            curve((623, 747), (630, 752), (632, 763)),
            line(573, 813),
            line(539, 776),
            line(491, 776),
        ]
        + t[12:15]
        + [
            line(434, 776),
            line(313, 776),
            line(321, 747),
            line(434, 747),
            line(434, 679),
            line(332, 679),
            line(341, 650),
            line(434, 650),
            line(434, 579),
            line(309, 565),
            line(343, 500),
            curve((356, 503), (363, 507), (367, 520)),
            line(434, 536),
        ]
        + end
        + [line(491, 551), line(637, 591), line(633, 605), END]
    )
    yield form("囓", 2, 13109, "二本の横画と右上がりの末画", [p, a, b, upright, c, d])

    inner, frame = original("四", 13121)
    yield form(
        "四",
        2,
        13121,
        "二本の縦画",
        [
            frame,
            window(163, 76, 355, 682),
            window(418, 76, 582, 682),
            window(645, 76, 834, 682),
        ],
    )

    _, p, _, _, base = original("囶", 13163)
    two = remap(inner[4:-1], lambda x, y: (x, 751 + round((y - 682) * 0.6)))
    inside = (
        [start(838, 751), line(838, 19), line(161, 19), line(161, 751)] + two + [END]
    )
    yield form("囶", 2, 13163, "四 cid13121 の中と土", [p, inside, base])

    a, b, *body = original("圈", 13192)
    yield form(
        "圈",
        2,
        13192,
        "丷の左右を入れ替える",
        [
            remap(
                a,
                lambda x, y: (
                    202 + round(0.8 * (x - 617)),
                    716 + round(0.80 * (y - 701)),
                ),
            ),
            remap(
                b,
                lambda x, y: (
                    680 + round(0.72 * (x - 228)),
                    720 + round(0.64 * (y - 707)),
                ),
            ),
            *body,
        ],
    )

    a, b, p, *rest = original("圍", 13203)
    stem = (
        p[:5]
        + [
            line(514, 160),
            line(330, 160),
            line(330, 199),
            curve((348, 202), (359, 209), (361, 222)),
            line(271, 232),
            line(271, 160),
            line(187, 160),
            line(195, 131),
            line(514, 131),
        ]
        + p[14:17]
        + [
            line(574, 131),
            line(774, 131),
            curve((787, 131), (796, 137), (799, 148)),
            line(731, 207),
            line(691, 160),
            line(574, 160),
        ]
        + p[23:]
    )
    yield form("圍", 5, 13203, "下の横画を左へ延長", [a, b, stem, *rest])

    a, b, _, _, _, p, *frame = original("圖", 13219)
    yield form(
        "圖",
        3,
        13219,
        "中に目",
        [
            a,
            b,
            p,
            window(317, 123, 384, 369),
            window(435, 123, 563, 184),
            window(435, 214, 563, 274),
            window(435, 303, 563, 369),
            window(614, 123, 680, 369),
            *frame,
        ],
    )
