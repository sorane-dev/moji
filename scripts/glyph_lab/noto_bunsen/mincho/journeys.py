"""Noto Serif CJK forms of 言, 辶 and 阝 for supplementary characters."""

from .alternates import END, curve, form, line, remap, shift, start
from .cloaks import night, upper_vessel
from .fragments import Strokes, fit


def draw(original):
    yield from reports(original)
    yield from books(original)
    yield from roads(original)
    yield from walled(original)
    yield from flanks(original)


def reports(original):
    s = Strokes(original)
    a, b, c, d, *_, e, f = original("語", 37833)
    word = fit([a, b, c, d, e, f], 28, -73, 364, 823)
    low = original("望", 62308, 2)[0]
    _, a, p, b, cap = original("望", 20689)
    for v in (0, 1):
        if v:
            right = [a, p, b]
        else:
            cut = (
                p[:4]
                + [
                    curve((604, 446), (632, 628), (638, 755)),
                    line(842, 755),
                    line(825, 525),
                ]
                + p[6:]
            )
            tick = original("受", 11878)[0]
            right = [
                cut,
                *fit([tick], 593, 570, 846, 733),
                *fit([tick], 567, 446, 815, 610),
            ]
        top, flank, *inside = fit([cap, *right], 332, 327, 968, 840)
        if v:
            top = shift(top, 17, 0)
            month = [
                remap(q, lambda x, y: (x - 13 if x > 817 else x, y))
                for q in (flank, *inside)
            ]
        else:
            top = shift(top, 16, 22)
            month = [flank, *[shift(q, 6, -1) for q in inside]]
        yield form(
            "𧫢",
            v,
            20689,
            "語 cid37833 の言、望 cid62308 の下に"
            + ("横二本" if v else "受 cid11878 の二点"),
            [
                *[shift(q, 0, -18 if v else -17) for q in word],
                top,
                *month,
                *fit([low], 364, -52, 965, 311),
            ],
        )
    m, p, a, b = original("寋", 15568)
    top = (
        p[:18]
        + [
            line(535, 732),
            line(535, 802),
            curve((553, 804), (565, 813), (568, 829)),
            line(469, 842),
            line(469, 732),
        ]
        + p[23:72]
        + [
            line(614, 143),
            line(382, 143),
            line(382, 114),
            line(614, 114),
            line(614, 82),
            line(625, 82),
            curve((650, 82), (674, 91), (674, 101)),
        ]
        + p[79:]
    )
    yield form(
        "𧬯",
        1,
        15568,
        "寋の下を閉じる、語 cid37833 の言",
        [*word, *fit([top, m, a, b], 357, -73, 970, 841)],
    )
    a, b, c, d, e, f, g, _h, i, j, k, _l, m = original("識", 38276)
    yield form(
        "𧹹",
        1,
        38276,
        "識の上を二横に、赤 cid39051・一 cid09511",
        [
            *fit(original("赤", 39051), 37, -80, 395, 826),
            *fit([a, b, g, i, j, k], 406, -76, 967, 828),
            s.cross(434, 686, 691, 0.60),
            s.cross(445, 677, 779, 0.55),
        ],
    )


def books(original):
    a, b, c, h = original("扁", 18613)[2:]
    _, d, e, f, _g, k = original("亂", 9686)
    u, v, w, q, *_ = original("受", 11878)
    for n in (0, 1):
        top = (
            fit([d, e, k], 48, 583, 509, 834)
            if not n
            else fit(
                [u, v, w, [start(751, 725)] + q[1:2] + [line(671, 519)] + q[17:]],
                68,
                596,
                523,
                837,
            )
        )
        bonnet = [start(406, 432)] + f[23:35] + [END]
        yield form(
            "𨐲",
            n,
            18613,
            "扁の下と亂 cid09686、辛 cid39999、上は"
            + ("受 cid11878 の三点" if n else "亂の左払いと二点"),
            [
                *top,
                *fit([bonnet], 89, 373, 531, 570),
                *fit([a, b, c, h], 81, -79, 556, 426),
                *fit(original("辛", 39999), 548, -76, 973, 836),
            ],
        )


def walk(original):
    a, b, c = original("辶", 40053)
    _d, _e, p, _w, _t, q = original("迩", 40180)
    return ([p, q], [a, b, c])


def roads(original):
    s = Strokes(original)
    one, two = walk(original)
    d, e, f, g, h, i = original("遂", 62796, 2)
    yield form(
        "𧸙",
        0,
        62796,
        "遂の二点と貝 cid38774",
        [
            *fit(original("貝", 38774), 35, -59, 296, 806),
            *fit([d, e, f, g, h, i], 306, -63, 977, 844),
        ],
    )
    yield form(
        "𨒌",
        0,
        22573,
        "正と辶 cid40053、二点",
        [*two, *fit(original("正", 22573), 290, 95, 939, 813)],
    )
    a, b = original("比", 22767)
    c = original("乚", 9634)[0]
    p = original("垂", 13371)[2]
    lid = (
        [start(782, 837)]
        + p[1:3]
        + [curve((334, 710), (597, 728), (801, 771))]
        + p[44:]
    )
    for v, road in enumerate((one, two)):
        right = (
            [
                s.post(770, 292, 661, 58, True),
                s.cross(642, 947, 485, 0.63),
                s.cross(673, 931, 301, 0.58),
            ]
            if v
            else fit([a], 716, 336, 973, 694)
        )
        yield form(
            "𨓱",
            v,
            22767,
            "比と乚 cid09634・垂 cid13371、"
            + ("辶 cid40053 に一 cid09511・口 cid11898" if v else "迩 cid40180 の一点"),
            [
                *road,
                *fit([lid], 324, 704, 928, 843),
                *fit(
                    [c[:6] + remap(c[6:9], lambda x, y: (x, min(y, 166))) + c[9:]],
                    563,
                    92,
                    938,
                    767,
                ),
                *fit([b], 303, 230, 553, 670),
                *right,
            ],
        )
    r, q = original("水", 22927)
    r = r[:3] + [line(532, 760), line(466, 760)] + r[6:]
    yield form(
        "𨔯",
        0,
        22927,
        "水の縦を日 cid20195 につなぐ、辶 cid40053 の二点",
        [
            *two,
            *fit(original("日", 20195), 353, 465, 928, 846),
            *fit([r, q], 273, 64, 959, 524),
        ],
    )
    a, b, p, d, e = original("䚻", 7629)
    q = [start(471, 502)] + p[4:25] + [END]
    bar = p[:2] + p[27:]
    yield form(
        "𨖈",
        0,
        7629,
        "䚻の上を横画から離し、一 cid09511・迩 cid40180 の一点",
        [
            *one,
            *fit([q], 310, 548, 945, 846),
            s.cross(404, 865, 493, 0.61),
            *fit([a, b, bar, d, e], 314, 61, 959, 474),
        ],
    )
    a, b, c = original("臾", 33189)
    turn = [
        start(494, 427),
        curve((462, 369), (352, 290), (282, 256)),
        line(293, 244),
        curve((387, 271), (469, 315), (544, 383)),
        line(558, 402),
        END,
    ]
    support = [
        start(579, 835),
        line(579, 402),
        line(590, 402),
        curve((610, 402), (633, 408), (638, 416)),
        line(638, 486),
        curve((676, 394), (792, 314), (914, 267)),
        curve((932, 292), (951, 310), (972, 317)),
        line(976, 329),
        curve((826, 360), (703, 418), (638, 510)),
        line(638, 795),
        curve((657, 800), (667, 810), (670, 826)),
        END,
    ]
    yield form(
        "𨗭",
        1,
        33189,
        "臾の中央で左の払いを切る、辶 cid40053 と土 cid13234",
        [
            *two,
            *fit([b, c], 322, 414, 948, 824),
            turn,
            support,
            *fit(original("土", 13234), 299, 82, 952, 335),
        ],
    )
    for v, road in enumerate((two, one)):
        yield form(
            "𨗱",
            v,
            38634,
            "豋と" + ("迩 cid40180 の一点" if v else "辶 cid40053 の二点"),
            [*road, *fit(original("豋", 38634), 303, 80, 973, 827)],
        )
    lower = list(upper_vessel(original))[1]
    for v, road in enumerate((two, one)):
        yield form(
            "𨘢",
            v,
            33162,
            "臱の下に罓 cid31773、"
            + ("迩 cid40180 の一点" if v else "辶 cid40053 の二点"),
            [*road, *fit(lower, 286, 77, 959, 844)],
        )


def walled(original):
    s = Strokes(original)
    one, two = walk(original)
    a, _m, p, b = original("叟", 11889)
    cross = original("爾", 25662)[1]
    r = original("奄", 14093)[4]
    frame = (
        r[:8]
        + [
            line(271, 466),
            curve((323, 517), (383, 571), (432, 650)),
            line(585, 650),
            curve((619, 575), (668, 520), (729, 472)),
            line(791, 419),
        ]
        + r[31:]
    )
    aa, bb = original("巳", 16686)
    pr = original("寋", 15568)[1]
    lower = (
        [start(317, 252)]
        + pr[58:80]
        + [
            line(709, 281),
            line(642, 323),
            line(604, 285),
            line(382, 285),
            line(317, 308),
            END,
        ]
    )
    for v, road in enumerate((two, one, two)):
        geom = [
            s.post(500, 469, 766, 47, True),
            s.bend(517, 688, 466, 758, 52),
            *fit([cross], 560, 508, 684, 697),
        ]
        sprout = [
            start(621, 846),
            curve((614, 809), (606, 782), (586, 746)),
            line(622, 746),
            line(668, 813),
            line(690, 826),
            END,
        ]
        foot = (
            fit([lower], 429, 64, 954, 303)
            if v == 2
            else fit([aa, bb], 438, 59, 936, 292)
        )
        yield form(
            "𨙙",
            v,
            11889,
            "叟に爾 cid25662 の交差・奄 cid14093、一 cid09511・口 cid11898 と"
            + ("迩 cid40180" if v == 1 else "辶 cid40053")
            + ("、寋 cid15568 の下" if v == 2 else "、巳 cid16686"),
            [
                *road,
                *fit([b], 320, 458, 465, 837),
                *fit([a], 765, 462, 929, 827),
                *geom,
                sprout,
                *fit([frame], 310, 224, 978, 488),
                *foot,
            ],
        )
    cap, a, b, c, d, p, e, f = original("蠆", 36470)
    full = [cap, a, b, c, d, p, e, f]
    joint = [
        start(207, 550),
        curve((180, 515), (143, 479), (100, 450)),
        line(114, 437),
        curve((178, 457), (240, 497), (267, 522)),
        END,
    ]
    for v in (0, 2):
        yield form(
            "𨙚",
            v,
            36470,
            "蠆と辶 cid40053 の二点、萬の左を" + ("つなぐ" if v else "離す"),
            [*two, *fit(full + ([joint] if v else []), 289, 33, 977, 841)],
        )
    hat, *rest = original("藺", 35519)
    for v in (0, 2):
        if v:
            left = (
                hat[:7]
                + [line(455, 723), line(480, 740), line(421, 788), line(384, 752)]
                + hat[21:]
            )
            right = [start(518, 752), line(526, 723)] + hat[7:21] + [END]
            crown = [left, right]
        else:
            crown = [hat]
        yield form(
            "𨙟",
            v,
            35519,
            "藺の草冠を" + ("分ける" if v else "続ける") + "、辶 cid40053 の二点",
            [
                *fit(two[:2], 53, 435, 282, 813),
                two[2],
                *fit([*crown, *rest], 311, 49, 957, 840),
            ],
        )


def flanks(original):
    s = Strokes(original)
    side = original("部", 40776)[5]
    hat = original("厶", 11826)[0]
    hat = (
        hat[:3]
        + shift(hat[3:6], 0, -40)
        + hat[6:10]
        + shift(hat[10:11], 0, 21)
        + hat[11:]
    )
    base = original("囬", 13149)
    for v in (0, 1):
        if not v:
            cap = s.cross(42, 634, 425, 0.68)
            stem = s.post(293, 436, 518, 61, True)
        else:
            cap = s.cross(49, 636, 480, 0.65)
            stem = [
                start(339, 612),
                curve((326, 538), (298, 430), (273, 366)),
                line(307, 366),
                line(412, 554),
                curve((431, 553), (443, 562), (445, 578)),
                END,
            ]
        yield form(
            "𨝣",
            v,
            13149,
            "囬と厶 cid11826、部 cid40776・一 cid09511・口 cid11898、上を"
            + ("斜画" if v else "縦画")
            + "に",
            [
                *fit([hat], 49, 626 if v else 562, 604, 843),
                cap,
                stem,
                *fit(base, 85, -49, 623, 403 if v else 390),
                *fit([side], 653, -74, 964, 814),
            ],
        )
    a, b, _, c, d = original("針", 41281)
    seen = original("丈", 9521)
    tick = original("受", 11878)[0]
    yield form(
        "𨥅",
        1,
        9521,
        "丈の右上に受 cid11878 の点、針 cid41281 の金",
        [
            *fit([a, b, c, d], 27, -61, 447, 835),
            *fit(seen, 389, -80, 969, 826),
            *fit([tick], 784, 640, 931, 800),
        ],
    )
    a, b, p, *up = original("聚", 32295)
    left = original("院", 43014)[3]
    for v in (0, 1):
        if v:
            low = [a, b, p]
        else:
            sweep = [
                start(642, 408),
                curve((599, 364), (520, 327), (485, 317)),
                line(495, 303),
                line(573, 308),
            ] + p[9:]
            walk = shift(
                [start(464, 337)] + p[4:7] + [line(529, 302), line(560, 322), END],
                -47,
                0,
            )
            low = [a, b, sweep, walk]
        yield form(
            "𨽁",
            v,
            32295,
            "聚と院 cid43014 のこざと、下の縦を" + ("払いにつなぐ" if v else "離す"),
            [*fit([left], 52, -77, 310, 812), *fit([*up, *low], 296, -79, 972, 835)],
        )
    bird = original("隹", 43176)
    for v, left in enumerate(night(original)):
        yield form(
            "𨿤",
            v,
            14038,
            "夜と隹 cid43176、下の払いを" + ("交差" if v else "短く"),
            [*fit(left, 27, -75, 586, 831), *fit(bird, 561, -75, 979, 833)],
        )
