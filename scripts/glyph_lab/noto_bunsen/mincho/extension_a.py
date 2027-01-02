"""Extension A alternates through 㴄 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from roofs(original)
    yield from boxes(original)
    yield from silk(original)
    yield from spears(original)
    yield from fish(original)


def roofs(original):
    _, p, a, b, c = original("㐮", 2493)
    sweep = [
        line(550, 718),
        curve((629, 621), (765, 583), (874, 565)),
        curve((883, 595), (904, 614), (936, 619)),
        line(937, 634),
        curve((789, 641), (642, 675), (582, 718)),
    ]
    yield form(
        "㐮",
        2,
        2493,
        "一画目の横画から払う",
        [
            p[:8] + sweep + p[8:],
            remap(
                a,
                lambda x, y: (
                    x,
                    y - 29
                    if x > 760 and y > 535
                    else y - 25
                    if x > 572 and y > 560
                    else y,
                ),
            ),
            b,
            c,
        ],
    )

    t, a, b, c, d, p, f, q, g = original("㑹", 2573)
    base = [start(251, 522)] + p[7:21] + [END]
    bar = p[:4] + p[23:]
    yield form("㑹", 1, 2573, "田の上の横画を離す", [t, a, b, c, d, base, bar, f, q, g])
    high = [
        line(527, 610),
        line(527, 662),
        curve((552, 665), (562, 675), (563, 689)),
        line(467, 700),
        line(467, 610),
    ]
    yield form(
        "㑹",
        2,
        2573,
        "田中央の縦画を上に出す",
        [t, a, b, c, d, p[:2] + high + p[2:], f, q, g],
    )

    _, _, h, a, p, b, c, d, e = original("㒧", 2623)
    bar = [
        line(462, 709),
        line(462, 798),
        curve((489, 802), (499, 811), (501, 825)),
        line(403, 836),
        line(403, 709),
    ]
    yield form(
        "㒧",
        1,
        2623,
        "離の頭は縦画と左払い",
        [
            h[:2] + bar + h[2:],
            a[:24]
            + [line(395, 401), line(395, 320)]
            + a[26:33]
            + [line(395, 175), line(350, 169)]
            + a[35:39]
            + [curve((520, 53), (564, 150), (449, 242)), line(449, 290)]
            + a[44:56]
            + [line(449, 320), line(449, 401)]
            + a[58:],
            [start(804, 620)]
            + p[1:35]
            + [
                line(822, 620),
                line(883, 776),
                curve((903, 776), (911, 782), (915, 794)),
                line(832, 826),
                END,
            ],
            b,
            c,
            d,
            e,
        ],
    )

    a, p = original("㓞", 2683)
    left = [
        line(234, 231),
        curve((151, 221), (77, 215), (33, 212)),
        line(71, 127),
        curve((85, 129), (94, 138), (98, 151)),
        line(234, 185),
    ]
    right = [
        line(296, 200),
        curve((391, 221), (454, 238), (504, 255)),
        line(500, 274),
        line(296, 239),
    ]
    yield form(
        "㓞",
        2,
        2683,
        "三本目の横画を右上がりに",
        [a, p[:14] + left + p[18:21] + right + p[27:]],
    )

    p, a = original("㔟", 2750)
    hook = [
        line(774, 397),
        curve((774, 340), (787, 327), (852, 327)),
        line(878, 327),
        curve((961, 327), (983, 340), (983, 368)),
        curve((983, 382), (979, 387), (961, 393)),
        line(958, 503),
        line(944, 503),
        curve((935, 452), (931, 411), (920, 399)),
        curve((916, 393), (906, 390), (872, 390)),
        line(852, 390),
        curve((841, 390), (837, 391), (837, 406)),
        line(837, 667),
        curve((854, 670), (871, 674), (875, 681)),
        line(802, 742),
        line(765, 703),
    ]
    yield form(
        "㔟",
        2,
        2750,
        "右上を点のない几の形に",
        [
            a,
            [start(429, 317)]
            + p[4:29]
            + [curve((633, 403), (686, 481), (703, 674)), line(774, 674)]
            + hook
            + p[45:53]
            + [curve((629, 534), (580, 405), (429, 317)), END],
        ],
    )

    a, b, _, p, t, f, g, h, i, q = original("㔴", 2773)
    _, k = original("匠", 11590)
    joined = (
        [start(340, 403), line(340, 417), line(387, 417)]
        + p[17:27]
        + p[1:9]
        + [line(693, 417)]
        + q[2:]
    )
    inside = [
        start(449, 294),
        line(549, 294),
        curve((561, 294), (568, 301), (570, 307)),
        line(510, 361),
        line(480, 323),
        line(449, 323),
        line(449, 417),
        line(630, 417),
        line(630, 323),
        line(589, 323),
        line(598, 294),
        line(630, 294),
        line(630, 197),
        line(449, 197),
        END,
    ]

    def place(x, y):
        return round(539 + (x - 539) * 0.98), round(44 + 0.904 * y)

    base = [k] + [remap(o, place) for o in (a, b, joined, f, g, h, i)]
    yield form(
        "㔴",
        0,
        2773,
        "田と共の縦画をつなぎ、中の横画を通す、匠 cid11590",
        base
        + [remap(window(449, y, 630, t), place) for y, t in ((197, 294), (323, 417))],
    )
    yield form(
        "㔴",
        1,
        2773,
        "田と共の縦画をつなぐ、匠 cid11590",
        base + [remap(inside, place)],
    )


def boxes(original):
    a, b, c, d, e, f, g, h, p = original("㕡", 2819)
    short = d[:12] + [
        line(545, 717),
        line(554, 688),
        line(626, 688),
        line(599, 578),
        line(568, 567),
        line(621, 535),
        line(641, 612),
        curve((653, 459), (677, 320), (717, 219)),
        END,
    ]
    tip = [
        line(490, 548),
        line(504, 544),
        curve((518, 553), (554, 592), (580, 619)),
        line(603, 624),
        line(546, 678),
    ]
    yield form(
        "㕡",
        1,
        2819,
        "冖の右端を下折れに",
        [a, b, c, short, e, f, g, h, p[:9] + tip + p[14:]],
    )

    p, a, b = original("㕯", 2835)
    left = [
        start(178, 599),
        line(452, 599),
        curve((408, 479), (323, 382), (178, 306)),
        END,
    ]
    right = [
        start(522, 599),
        line(822, 599),
        line(822, 328),
        curve((680, 396), (581, 474), (522, 599)),
        END,
    ]
    final = (
        [
            start(178, -64),
            line(178, 261),
            curve((322, 316), (436, 401), (502, 551)),
            curve((560, 421), (700, 307), (822, 266)),
        ]
        + p[11:18]
        + [
            line(887, 240),
            line(925, 226),
            curve((934, 245), (949, 260), (971, 266)),
            line(973, 278),
            curve((945, 282), (912, 291), (887, 300)),
        ]
        + p[18:33]
        + [
            line(114, 269),
            curve((90, 255), (66, 243), (37, 230)),
            line(46, 212),
            line(114, 235),
        ]
        + p[33:]
    )
    yield form("㕯", 1, 2835, "内側の両払いを冂から出す", [final, left, right, a, b])

    q, p = original("㚈", 3139)
    inner = [
        start(229, 625),
        line(400, 625),
        curve((390, 557), (373, 470), (352, 423)),
        line(152, 423),
        curve((184, 500), (207, 554), (229, 625)),
        END,
    ]
    bracket = [
        curve((89, 343), (117, 370), (133, 394)),
        line(344, 394),
        curve((297, 231), (213, 48), (81, -63)),
        p[10],
        curve((244, 34), (361, 213), (412, 394)),
    ]
    top = [line(421, 423), curve((446, 505), (458, 551), (468, 615))]
    yield form(
        "㚈",
        1,
        3139,
        "十の横画を左の払いまで延ばす",
        [
            inner,
            p[:4]
            + bracket
            + [line(681, 394)]
            + q[10:13]
            + [line(747, 394)]
            + shift(q[14:17] + q[1:3], 0, -70)
            + q[3:6]
            + [line(681, 423)]
            + top
            + p[12:],
        ],
    )


def silk(original):
    p, a, b, t, c, d = original("㝸", 3425)
    head = (
        p[:2]
        + [
            line(468, 624),
            curve((468, 612), (463, 607), (448, 607)),
            line(330, 616),
            line(329, 600),
            curve((410, 591), (440, 570), (445, 532)),
            curve((511, 540), (533, 558), (533, 614)),
        ]
        + p[5:]
    )
    link = (
        t[:28]
        + [line(425, 426), line(481, 541), curve((521, 553), (533, 575), (533, 614))]
        + head[8:10]
        + head[1:6]
        + [curve((412, 591), (437, 574), (436, 532)), line(417, 531), line(387, 426)]
        + t[33:]
    )
    yield form(
        "㝸",
        0,
        3425,
        "小のはね、見の上に点を置かない",
        [head, a, b, t[:28] + t[33:], c, d],
    )
    yield form("㝸", 1, 3425, "小のはねから見へつなぐ", [a, b, link, c, d])

    a, p, _ = original("㠯", 3622)
    for v in [2, 1]:
        end = [
            line(247, 586),
            curve((271, 591), (280, 600), (283, 612)),
            line(181, 624),
        ]
        new = p[:20] + [line(172, 763), line(181, 734), line(714, 734), line(714, 499)]
        new += (
            [line(247, 499)] + end if v == 1 else [line(247, 499), line(181, 531)]
        ) + p[22:]
        yield form(
            "㠯",
            v,
            3622,
            "左上の縦画を切る" if v == 1 else "左上の縦画を省く",
            [a, new],
        )

    p, a = original("㠶", 3629)
    r = p[:5] + [
        line(554, 649),
        curve((637, 662), (735, 696), (803, 722)),
        line(844, 726),
        line(769, 799),
        curve((716, 758), (616, 713), (552, 686)),
        line(492, 715),
        END,
    ]
    q = (
        [start(744, 663), line(744, 1)]
        + shift(p[8:19], -15, 0)
        + [
            line(809, 632),
            curve((836, 637), (844, 646), (848, 659)),
            line(746, 667),
            END,
        ]
    )
    yield form("㠶", 2, 3629, "右上を払いに", [r, q, a])

    *_, p = original("㡭", 3686)
    _, a, b, _, _ = original("幾", 16897)

    def groups():
        return [
            remap(
                g,
                lambda x, y, left=left, bottom=bottom: (
                    left + round(0.898 * (x - 63)),
                    bottom + round(0.80 * (y - 385)),
                ),
            )
            for left in (183, 521)
            for bottom in (447, 21)
            for g in (a, b)
        ]

    upper = p[:6] + [line(94, 468), curve((94, 408), (113, 398), (165, 398))] + p[16:]
    lower = (
        [start(94, 344), line(94, 29), curve((94, -25), (106, -35), (169, -35))]
        + p[10:14]
        + [
            line(187, -5),
            curve((164, -5), (158, -1), (158, 21)),
            line(158, 309),
            curve((185, 313), (192, 321), (194, 334)),
            END,
        ]
    )
    whole = (
        p[:6]
        + [line(94, 29), curve((94, -25), (106, -35), (169, -35))]
        + p[10:14]
        + [line(187, -5), curve((164, -5), (158, -1), (158, 21)), line(158, 398)]
        + p[16:]
    )
    # Compensate the different heights of the two left-hand strokes at small sizes.
    lower = remap(lower, lambda x, y: (x, y - 24 if y > 190 else y))

    def first(x, y):
        return round((x - 500) * 1.044) + 500, round(
            y + (39) * min(1, (835 - y) / 300, max(0, (y + 60) / 300))
        )

    def second(x, y):
        return x, round(y + (-43) * min(1, (835 - y) / 450, max(0, (y + 65) / 450)))

    yield form(
        "㡭",
        0,
        3686,
        "左の縦画を二本に分ける、幾 cid16897",
        [remap(o, first) for o in [upper, lower, *groups()]],
    )
    yield form(
        "㡭",
        1,
        3686,
        "左をひと続きの縦画に、幾 cid16897",
        [remap(o, second) for o in [whole, *groups()]],
    )

    yield form(
        "㢴",
        0,
        3760,
        "内側を急な二本の左払いに",
        double_slant(original),
    )


def double_slant(original, *, small=False):
    """The 㢴 with two steep falling strokes, also in its compounds."""
    p, _, _, q = original("㢴", 3760)
    bottom = crossed_mark()
    if small:
        # Keep both falling strokes off the rim in short stacks.
        bottom = remap(bottom, lambda x, y: (x, 236 + round((y - 236) * 0.90)))
    return [p, q, window(200, 99, 628, 373), bottom]


def crossed_mark():
    return [
        start(264, 310),
        line(258, 295),
        line(325, 272),
        curve((300, 229), (271, 198), (226, 165)),
        line(235, 151),
        curve((295, 173), (347, 227), (370, 255)),
        line(435, 226),
        curve((411, 193), (377, 151), (336, 119)),
        line(346, 109),
        curve((416, 133), (461, 182), (482, 204)),
        line(554, 161),
        curve((612, 136), (614, 213), (510, 241)),
        line(573, 312),
        line(593, 316),
        line(528, 354),
        line(461, 257),
        line(394, 282),
        line(433, 338),
        line(377, 365),
        line(343, 296),
        END,
    ]


def spears(original):
    a, p = original("㦮", 4021)

    def level(x, y):
        return x, round(
            y + (482 - x) * (0.107 if y < 420 else 0.096 if y < 570 else 0.082)
        )

    q = p[:3] + remap(p[3:21], level) + p[21:24] + remap(p[24:36], level) + p[36:]
    yield form("㦮", 2, 4021, "三本の横画を水平に", [a, q])

    def small(x, y):
        return round(732 + 0.82 * (x - 563)), round(704 + 0.90 * (y - 832))

    dot = remap(a, small)
    yield form(
        "㦮",
        1,
        4021,
        "右側の点を二つに",
        [
            p[:4]
            + shift(p[4:8], -36, 0)
            + p[8:10]
            + shift(p[10:14], -146, -14)
            + p[14:16]
            + shift(p[16:20], -185, -17)
            + p[20:],
            remap(a, lambda x, y: (small(x, y)[0] - 28, small(x, y)[1] + 129)),
            shift(dot, 4, -23),
        ],
    )
    a, b, c, p = original("㦶", 4028)
    bar = [
        line(264, 38),
        line(37, 38),
        line(46, 8),
        line(487, 8),
        curve((501, 8), (507, 15), (511, 24)),
        line(445, 86),
        line(406, 38),
        line(327, 38),
    ]
    yield form(
        "㦶",
        1,
        4028,
        "至の下を水平に",
        [
            a,
            b[:4]
            + [line(223, 541), line(162, 395), line(92, 389)]
            + b[7:15]
            + [line(193, 389), line(294, 541)]
            + b[18:],
            c,
            p[:6] + bar + p[13:],
        ],
    )
    a, p, b, c, d = original("㦸", 4030)
    yield form("㦸", 2, 4030, "戈の横画を省く", [a, p[:3] + p[8:12] + p[15:], b, c, d])

    p, q = original("㩮", 4225)
    hand = (
        [start(583, 363), line(583, 214)]
        + q[5:12]
        + [line(583, -77), line(595, -77), curve((620, -77), (645, -62), (645, -55))]
        + q[19:31]
        + [line(645, 324), curve((667, 328), (675, 337), (677, 349)), END]
    )
    yield form(
        "㩮",
        2,
        4225,
        "手の上の払いを省き縦画を下に通す",
        [p[:10] + shift(p[10:14], -16, 0) + p[14:], hand],
    )
    _, p, q = original("㫄", 4313)
    left = [
        start(174, 567),
        curve((152, 470), (107, 383), (36, 308)),
        line(49, 292),
        curve((116, 337), (177, 406), (210, 493)),
        line(452, 493),
        line(452, 522),
        line(223, 522),
        curve((249, 525), (257, 535), (261, 547)),
        END,
    ]
    body = (
        p[:2]
        + [
            line(452, 618),
            line(452, 522),
            line(223, 522),
            curve((249, 525), (257, 535), (261, 547)),
        ]
        + [line(174, 567)]
        + left[1:4]
        + p[6:18]
        + [line(517, 522), line(517, 618)]
        + p[20:24]
        + [
            line(517, 646),
            line(517, 802),
            curve((543, 806), (551, 816), (554, 829)),
            line(452, 838),
            line(452, 646),
            END,
        ]
    )
    yield form("㫄", 2, 4313, "上を十の形に", [body, q])
    a, p, c, valley, d, _, f = original("㫷", 4370)
    bottom = [start(44, 427)] + p[17:40] + [END]
    posts = (
        p[:15]
        + [
            line(278, 465),
            line(292, 465),
            curve((319, 465), (343, 478), (343, 484)),
            line(343, 503),
            line(656, 503),
            line(656, 463),
            line(672, 463),
            curve((700, 463), (722, 477), (722, 485)),
        ]
        + p[41:]
    )
    yield form(
        "㫷", 0, 4370, "上の二本の縦画を下から離す", [a, bottom, c, valley, d, f, posts]
    )


def fish(original):

    a, b, c, d, e, f, g, h, i, j, p, k, l, m, n, q, o, r, s = original("㱎", 4738)
    upper = (
        q[:2] + [line(276, 639), line(276, 401)] + p[33:35] + [line(334, 639)] + q[2:]
    )
    over = (
        [start(42, 639), line(50, 610), line(276, 610), line(276, 401)]
        + p[33:35]
        + [
            line(334, 610),
            line(550, 610),
            curve((562, 610), (570, 615), (574, 623)),
            line(542, 677),
            line(520, 649),
        ]
        + q[6:12]
        + [line(95, 639), END]
    )
    tail = (
        [start(195, 433)] + p[10:32] + [curve((256, 384), (263, 389), (267, 399)), END]
    )
    left = remap(e, lambda x, y: (x - 16, round(469 + 0.84 * (y - 503))))
    low = shift(e, -14, -131)

    def lower(x, y):
        return x, round(y * 0.875 - 5) if y > 68 else y - 13

    body = [remap(t, lower) for t in (a, b, c, d, tail, j, k, l, m, n)]
    for v, head in [(2, upper), (0, over)]:
        yield form(
            "㱎",
            v,
            4738,
            "罒の下は縦画と四つの点"
            + ("、横画を左右に出す" if v == 0 else "、両端の縦画を出す"),
            [head, o, r, s, left, low, shift(f, 0, -26), shift(g, 2, -39), h, i, *body],
        )
    water, _ = original("水", 22927)

    def squeeze(x, y):
        return round(21 + 0.57 * x), round(433 + 0.40 * y)

    top = (
        q[:2]
        + [line(272, 639), line(272, 447)]
        + remap(water[7:13], squeeze)
        + [
            line(326, 557),
            curve((371, 462), (419, 411), (476, 392)),
            curve((485, 413), (501, 426), (516, 431)),
            line(516, 444),
            curve((464, 458), (436, 486), (392, 535)),
            line(495, 569),
            curve((513, 568), (525, 572), (530, 582)),
            line(462, 598),
            line(382, 550),
            curve((351, 583), (340, 607), (334, 639)),
        ]
        + q[2:]
    )
    yield form(
        "㱎",
        1,
        4738,
        "罒の下を水に、水 cid22927",
        [
            top,
            o,
            r,
            s,
            [
                start(48, 562),
                line(57, 537),
                line(158, 537),
                curve((132, 477), (84, 432), (48, 410)),
                line(56, 398),
                curve((142, 430), (191, 480), (219, 531)),
                curve((235, 534), (246, 538), (253, 545)),
                line(194, 597),
                line(164, 562),
                END,
            ],
            h,
            i,
            *body,
        ],
    )

    a, p = original("㱏", 4739)
    yield form(
        "㱏",
        1,
        4739,
        "左の縦画を下に出す",
        [
            a,
            p[:10]
            + [
                line(196, -76),
                line(206, -76),
                curve((230, -76), (262, -60), (262, -51)),
                line(262, -31),
            ]
            + p[13:],
        ],
    )
    _, a, b, c, d, e, f, g = original("㳤", 4892)
    lower = remap(b, lambda x, y: (x - 19, round(10 + 0.73 * (y - 152))))
    upper = remap(b, lambda x, y: (x + 13, round(188 + 0.80 * (y - 152))))
    yield form("㳤", 1, 4892, "二つの点を中央に置く", [a, lower, upper, c, d, e, f, g])
    _, _, a, b, c, p, q, h = original("㴄", 4924)
    pair = [
        start(393, 43),
        line(393, 735),
        line(534, 735),
        curve((534, 609), (506, 504), (412, 409)),
        line(425, 396),
        curve((553, 482), (590, 580), (590, 735)),
        line(666, 735),
        line(666, 543),
        curve((666, 495), (681, 480), (727, 480)),
        line(775, 480),
        curve((811, 480), (822, 490), (822, 510)),
        curve((822, 523), (819, 529), (807, 533)),
        line(804, 614),
        line(790, 614),
        curve((781, 544), (779, 530), (758, 530)),
        line(741, 530),
        curve((725, 530), (722, 532), (722, 549)),
        line(722, 735),
        line(839, 735),
        line(839, 43),
    ]
    yield form(
        "㴄",
        1,
        4924,
        "内側を儿と下に接する口に",
        [a, b, c, p[:2] + [line(393, 43)] + pair[1:] + p[6:], q, h],
    )
    box = (
        [
            start(474, 86),
            line(482, 86),
            curve((506, 86), (532, 100), (532, 108)),
            line(532, 128),
            line(698, 128),
            line(698, 99),
            line(705, 99),
            curve((727, 99), (756, 110), (756, 120)),
        ]
        + p[7:12]
        + [line(474, 390), END]
    )
    yield form(
        "㴄",
        0,
        4924,
        "内側を儿と離れた口に",
        [a, b, c, pair + [END], q, box, window(532, 158, 698, 327)],
    )
