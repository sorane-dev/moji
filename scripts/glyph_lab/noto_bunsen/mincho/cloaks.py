"""Noto CJK forms of 月, 臼, 艹, 虫 and 衣 for supplementary characters."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import Strokes, fit, solid
from .nets import open_nest
from .rank_strokes import shoulders
from .singles import ink


def draw(original):
    yield from moon(original)
    yield from vessels(original)
    yield from mortar(original)
    yield from roots(original)
    yield from clothes(original)


def moon(original):
    s = Strokes(original)
    p, a, b, c, d, e = original("要", 37277)
    month = original("月", 20657)
    tile = month[1]
    lower = [
        start(251, 761),
        line(251, -78),
        line(262, -78),
        curve((280, -78), (316, -66), (316, -53)),
        line(316, 277),
    ] + tile[5:]
    for v in (0, 1):
        if v:
            head = [p, a, b, c, d, e]
        else:
            outer = (
                p[:21]
                + [
                    line(580, 431),
                    line(580, 377),
                    line(590, 377),
                    curve((609, 377), (637, 387), (637, 397)),
                    line(637, 617),
                    line(788, 617),
                ]
                + p[22:44]
                + [line(211, 617), line(359, 617), line(359, 431)]
                + p[45:]
            )
            head = [outer, a, c, e]
        yield form(
            "𦝫",
            v,
            37277,
            "要の両端を" + ("閉じる" if v else "開く") + "、月 cid20657",
            [
                *fit(head, 37, 210, 963, 833),
                *fit([month[0], lower, window(316, 306, 708, 507)], 202, -81, 815, 219),
            ],
        )
    crest = original("巤", 16665)
    p = original("風", 44099)[3]
    frame, _sharp = original("罓", 31773)
    mild = [
        start(565, 718),
        curve((505, 595), (372, 463), (223, 370)),
        line(233, 354),
        curve((346, 399), (438, 457), (505, 518)),
        curve((613, 482), (688, 424), (731, 359)),
        curve((816, 328), (840, 473), (524, 539)),
        curve((556, 568), (590, 602), (615, 636)),
        curve((637, 633), (650, 638), (654, 654)),
        END,
    ]
    for v in (0, 1):
        decor = (
            [s.cross(x - 23, x + 130, y, 0.55) for x in (474, 710) for y in (18, 108)]
            if v
            else fit(crest[3:7], 534, 0, 824, 275)
        )
        fork = (
            mild
            if not v
            else [
                start(541, 686),
                curve((464, 562), (365, 456), (218, 365)),
                line(229, 349),
                curve((357, 400), (432, 465), (493, 514)),
                curve((608, 487), (688, 416), (748, 363)),
                curve((823, 337), (845, 472), (519, 536)),
                line(580, 606),
                curve((602, 604), (612, 610), (624, 621)),
                END,
            ]
        )
        yield form(
            "𦡳",
            v,
            16665,
            "巤の上と月 cid20657・風 cid44099・罓 cid31773、一 cid09511・口 cid11898、下を"
            + ("四横" if v else "四点")
            + "に",
            [
                *fit(month, 27, -78, 352, 828),
                *fit(crest[:3], 399, 617, 928, 846),
                *fit([frame], 398, 357, 951, 616),
                *fit([fork], 472, 374, 882, 547),
                *fit([p], 348, -78, 971, 339),
                solid(641, -69, 699, 318),
                *decor,
            ],
        )
    allg = original("贏", 38954)
    p = allg[9]
    head = [start(38, 760), line(46, 730), line(138, 730)] + p[1:23] + [END]
    tail = original("鼠", 47110)[4]
    yield form(
        "𦢼",
        1,
        38954,
        "贏の亡を立て、右下は鼠 cid47110、一 cid09511 と口 cid11898",
        [
            *allg[:8],
            head,
            *allg[10:],
            *fit([tail], 775, -75, 974, 365),
            solid(677, -70, 736, 366),
            s.cross(622, 885, 345, 0.66),
            s.cross(612, 778, 214, 0.51),
            s.cross(616, 789, 85, 0.56),
        ],
    )


def upper_vessel(original):
    s = Strokes(original)
    p, _, a, b, c = original("臱", 33162)
    for v in (0, 1):
        h = p if v else p[:17] + p[35:]
        high = fit([h, a, b, c], 48, 322 if v else 387, 950, 839)
        if v:
            wall = fit([original("罓", 31773)[0]], 214, -78, 820, 299)
        else:
            wall = [
                s.post(219, -76, 247),
                s.post(744, -76, 245),
                s.cross(333, 701, 288, 0.61),
                solid(241, 177, 788, 206),
            ]
            give = [
                start(308, 435),
                curve((264, 334), (162, 234), (38, 168)),
                line(46, 149),
                curve((177, 198), (305, 279), (366, 385)),
                curve((385, 384), (399, 390), (407, 403)),
                END,
            ]
            side = [
                start(640, 306),
                curve((703, 224), (813, 161), (920, 132)),
                curve((936, 158), (954, 183), (979, 188)),
                line(982, 199),
                curve((843, 210), (717, 256), (653, 318)),
                END,
            ]
            wall.extend([give, side])
        yield [*high, *wall, *fit([original("罓", 31773)[0]], 354, -77, 684, 129)]


def vessels(original):
    for v, body in enumerate(upper_vessel(original)):
        yield form(
            "𦤝",
            v,
            33162,
            "臱に口 cid11898 と"
            + ("罓 cid31773 の外枠" if v else "左右の払い、一 cid09511"),
            body,
        )


def mortar(original):
    s = Strokes(original)
    a, _b, _c, d = original("叟", 11889)
    p = original("臼", 33186)[0]
    cap = original("垂", 13371)[2]
    top = (
        [start(782, 837)]
        + cap[1:3]
        + [curve((334, 710), (597, 728), (801, 771))]
        + cap[44:]
    )
    for v in (0, 1):
        if v:
            body = fit([a, d], 115, 5, 911, 535)
        else:
            body = fit([p], 125, 4, 905, 531)
        yield form(
            "𦥛",
            v,
            33186,
            "臼と垂 cid13371、叟 cid11889・一 cid09511 と口 cid11898、下の横を"
            + ("左右で離す" if v else "通す"),
            [
                top,
                s.cross(44, 940, 586 if v else 565, 0.86),
                solid(464, -78, 529, 761),
                *body,
            ],
        )
    head = original("臾", 33189)
    foot = original("㠯", 3622)
    stem = [
        start(496, 315),
        curve((483, 276), (459, 223), (423, 165)),
        line(482, 165),
        line(552, 268),
        curve((574, 267), (586, 278), (588, 288)),
        END,
    ]
    for v in (0, 1):
        yield form(
            "𦥳",
            v,
            33189,
            "臾と㠯 cid03622、下部の左払い" + ("あり" if v else "なし"),
            [
                *fit(head, 32, 230 if v else 320, 966, 841),
                *fit(foot, 218, -79, 819, 198 if v else 365),
                *([stem] if v else []),
            ],
        )
    bar, x, y, p, _, _, _, cap = original("興", 33206)
    cap = (
        cap[:1]
        + shift(cap[1:5], -11, 0)
        + cap[5:14]
        + shift(cap[14:18], -11, 0)
        + cap[18:]
    )
    p = (
        p[:11]
        + shift(p[11:13], 8, 0)
        + p[13:15]
        + shift(p[15:17], 8, 0)
        + p[17:19]
        + shift(p[19:21], 8, 0)
        + p[21:]
    )
    for v in (0, 1):
        if not v:
            cells = [
                window(378, 197, 620, 363),
                window(378, 392, 620, 555),
                window(378, 584, 620, 751),
            ]
        else:
            cells = [
                window(378, 197, 620, 751),
                *fit([bar], 401, 548, 598, 618),
                *fit([bar], 401, 357, 598, 427),
            ]
        yield form(
            "𦥷",
            v,
            33206,
            "興の中央の目の横画二本は"
            + ("両端を縦画から離す" if v else "両端とも縦画につなぐ"),
            [p, x, y, cap, *cells],
        )


def roots(original):
    s = Strokes(original)
    crown = original("芋", 33501)[0]
    p, q, r, t, side, _ = original("㤀", 3837)
    cross = original("罓", 31773)[1]
    base = (
        [
            start(135, 804),
            line(135, 300),
            line(144, 300),
            curve((169, 300), (200, 309), (200, 325)),
            line(200, 346),
        ]
        + side[10:13]
        + side[1:5]
        + [END]
    )
    yield form(
        "𦯌",
        1,
        3837,
        "㤀の交差を罓 cid31773 から、芋 cid33501 の草冠",
        [
            crown,
            *fit([base], 108, 271, 922, 635),
            *fit([cross], 298, 356, 784, 562),
            *fit([p, q, r, t], 56, -73, 962, 255),
        ],
    )
    a, b, d, e = original("𦰩", 60895)
    q = (
        a[:10]
        + [
            line(345, 578),
            line(355, 578),
            curve((379, 578), (406, 585), (406, 598)),
            line(406, 607),
            line(575, 607),
            line(575, 578),
            line(586, 578),
            curve((607, 578), (638, 585), (638, 598)),
        ]
        + a[18:]
    )
    link = solid(453, 507, 525, 627)
    yield form(
        "𦰩",
        2,
        60895,
        "上の縦二本を横でつなぎ、中央の縦画を上へ",
        [q, window(406, 636, 575, 701), *fit([b, d, e], 111, -79, 898, 557), link],
    )

    hat = original("䕾", 7294)[0]
    left = (
        hat[:7]
        + [
            line(369, 723),
            line(455, 723),
            curve((472, 723), (482, 731), (485, 739)),
            line(415, 796),
            line(373, 753),
            line(369, 753),
        ]
        + hat[23:]
    )
    right = [start(516, 753), line(524, 723)] + hat[8:22] + [END]
    cap = [left, right]
    d, e, _, _, h, _ = original("遂", 62796, 2)
    unit = original("隊", 62891, 1)
    yield form(
        "𦼯",
        2,
        62796,
        "䕾 cid07294 の草冠を分け、しんにょうは二点。隊 cid62891 の右側を置き右下は払い",
        [
            *fit(cap, 39, 661, 963, 840),
            *ink(fit([d, e, h], 41, -73, 958, 607), 0, 3),
            *shoulders(unit, 309, 39, 951, 636, 0, 2),
        ],
    )
    hand = original("扌", 18641)
    yield form(
        "𦾱",
        1,
        31835,
        "罺を左右に開き、叟 cid11889・一 cid09511・扌 cid18641・䕾 cid07294",
        [
            *fit(cap, 37, 647, 960, 841),
            *fit(hand, 34, -80, 358, 657),
            *fit(open_nest(original), 374, -79, 972, 649),
        ],
    )
    l, h, g, i, _ = original("彆", 17300)
    base = original("弁", 17161)[0]
    arch = (
        base[:6]
        + [
            line(685, 318),
            curve((704, 318), (715, 325), (720, 334)),
            line(651, 401),
            line(609, 347),
        ]
        + base[20:]
    )
    yield form(
        "𦿔",
        1,
        17300,
        "彆に䕾 cid07294 と弁 cid17161、廾の左右を離す",
        [
            *fit(cap, 48, 651, 957, 838),
            *fit([l, h, g, i], 32, 202, 971, 642),
            *fit([arch], 56, -79, 505, 190),
            s.post(694, -78, 160, 62, True),
            s.cross(524, 968, 42, 0.70),
        ],
    )
    a, b, _, p, q, _k, j, m = original("齏", 47224)
    lower_left = [start(194, 473)] + p[38:42] + [line(255, 437)] + p[17:18] + [END]
    lower_right = [start(773, 476), line(773, -62)] + p[9:13] + [END]
    lower = [
        lower_left,
        lower_right,
        s.post(400, 1, 436, 58, True),
        s.post(542, 1, 436, 58, True),
        solid(158, -13, 801, 18),
    ]
    for y in (93, 208, 325):
        lower.extend([solid(273, y, 430, y + 29), s.cross(568, 750, y, 0.54)])
    head = p[18:37]
    head = [start(287, 463)] + head[1:] + [END]
    yield form(
        "𧅱",
        1,
        47224,
        "一 cid09511・口 cid11898 と齏、䕾 cid07294 の草冠、韭は下で左右をつなぐ",
        [
            *fit(cap, 56, 682, 948, 840),
            *fit([a, b, head, j, m], 38, 285, 975, 666),
            *fit(lower, 63, -79, 887, 288),
        ],
    )
    bug = original("蛆", 35922)[4:]
    dot, fr = original("屰", 15873)
    straight = (
        fr[:2]
        + [line(530, 257), line(530, 597)]
        + fr[4:16]
        + [line(464, 257)]
        + fr[17:25]
        + [
            line(464, 228),
            line(464, -82),
            line(475, -82),
            curve((500, -82), (530, -67), (530, -60)),
            line(530, 228),
        ]
        + fr[29:]
    )
    yield form(
        "𧊜",
        0,
        15873,
        "屰の縦を下にまっすぐ引く、蛆 cid35922 の虫",
        [*fit(bug, 34, -57, 458, 832), *fit([dot, straight], 410, -78, 960, 834)],
    )
    for v, model in enumerate(night(original)):
        yield form(
            "𧌊",
            v,
            14038,
            "夜と蛆 cid35922、右のタの払いを" + ("交差" if v else "短く"),
            [*fit(bug, 34, -54, 440, 832), *fit(model, 358, -77, 977, 842)],
        )


def night(original):
    dot, w, z, c = original("夜", 14038)
    yield [dot, w, z[:5] + z[8:], c]
    yield [dot, w, z, c]


def clothes(original):
    s = Strokes(original)
    a, b, _, _, _, k, _, m = original("術", 36621)
    tid = original("童", 29539)
    f, g, h = original("立", 29488)
    k = k[:4] + remap(k[4:9], lambda x, y: (round(810 + (x - 810) * 0.65), y)) + k[9:]
    for v in (0, 1):
        if v:
            cap = [s.cross(303, 666, 661, 0.65), s.cross(343, 635, 767, 0.60)]
        else:
            cap = fit([g], 304, 675, 662, 841)
        head = cap + fit([f], 315, 532, 446, 637) + fit([h], 254, 467, 663, 640)
        yield form(
            "𧘂",
            v,
            29539,
            "童に術 cid36621・立 cid29488、一 cid09511、頭を"
            + ("二横" if v else "縦画")
            + "に",
            [
                *fit([a, b, k, m], 28, -73, 975, 840),
                *head,
                *fit(tid[:5], 261, -12, 681, 446),
            ],
        )
    lid = original("褒", 37009)[2]
    bottom = original("褎", 36998)[2]
    q = original("夸", 14078)[2]
    yield form(
        "𧘎",
        1,
        14078,
        "夸の横画を上に出す、褒 cid37009 と褎 cid36998・一 cid09511",
        [
            lid,
            s.cross(177, 845, 596, 0.69),
            *fit([q], 65, 238, 960, 562),
            [start(305, 477), line(365, 477), line(422, 616), line(359, 616), END],
            *fit([bottom], 37, -78, 968, 213),
        ],
    )
    left = [
        start(313, 610),
        curve((260, 454), (157, 323), (33, 219)),
        line(44, 204),
        curve((185, 277), (311, 409), (370, 552)),
        curve((389, 550), (402, 557), (408, 575)),
        END,
    ]
    right = [
        start(401, 612),
        line(410, 582),
        line(569, 582),
        curve((621, 441), (762, 295), (899, 258)),
        curve((919, 286), (941, 313), (974, 319)),
        line(977, 328),
        curve((833, 355), (689, 440), (621, 561)),
        line(685, 578),
        line(612, 646),
        line(572, 612),
        END,
    ]
    yield form(
        "𧘙",
        0,
        36998,
        "褎の衣の間に左右の払い、褒 cid37009・一 cid09511",
        [
            lid,
            left,
            right,
            s.cross(55, 955, 413, 0.85),
            *fit([bottom], 41, -76, 956, 323),
        ],
    )
    r, l = original("輩", 39825)[5:]
    v2 = (
        [start(54, 574), line(85, 503)]
        + l[2:3]
        + [
            curve((185, 533), (318, 567), (382, 579)),
            line(382, 436),
            line(390, 436),
            curve((420, 436), (444, 445), (444, 456)),
        ]
        + l[7:]
    )
    foot = original("裝", 36890)[2]
    for v in (0, 1):
        yield form(
            "𧜏",
            v,
            39825,
            "輩に褒 cid37009 と裝 cid36890、非の左を" + ("直立" if v else "払う"),
            [
                *fit([lid], 58, 736, 950, 839),
                *fit([v2 if v else l, r], 72, 332, 938, 715),
                *fit([foot], 29, -75, 965, 352),
            ],
        )
    a, b, c, d, *_, e, f = original("語", 37833)
    _a1, p, _b1, _c1 = original("冊", 10955)
    bar = p[:6] + [line(213, 375)]
    for x in (312, 466, 621):
        bar += [
            line(x, 375),
            line(x, -59),
            line(x + 9, -59),
            curve((x + 36, -59), (x + 62, -46), (x + 62, -38)),
            line(x + 62, 375),
        ]
    bar += p[17:]
    yield form(
        "𧧚",
        1,
        10955,
        "冊の内側に縦を一本足し、語 cid37833 の言",
        [
            *fit([a, b, c, d, e, f], 28, -78, 352, 829),
            *fit(
                [
                    bar,
                    window(213, 404, 312, 724),
                    window(374, 404, 466, 724),
                    window(528, 404, 621, 724),
                    window(683, 404, 792, 724),
                ],
                367,
                -75,
                968,
                829,
            ),
        ],
    )
