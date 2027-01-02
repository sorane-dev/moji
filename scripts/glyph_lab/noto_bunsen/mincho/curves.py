"""Frames, terminals and repeated bends in supplementary forms from Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start
from .bent_mouths import component
from .fragments import Strokes, fit, solid
from .singles import ink


def draw(original):
    yield from bent(original)
    yield from covers(original)
    yield from feet(original)
    yield from feathers(original)
    yield from rivers(original)


def bent(original):
    *_, a, r, p = original("㴑", 4937)
    h, *_ = original("墻", 13870)
    q = (
        p[:2]
        + [line(699, 232), line(699, 486)]
        + p[5:18]
        + [line(636, 232)]
        + p[19:28]
        + [
            line(636, -75),
            line(647, -75),
            curve((668, -75), (699, -64), (699, -56)),
            line(699, 203),
        ]
        + p[31:]
    )
    yield form(
        "𡍩",
        0,
        4937,
        "㴑と墻 cid13870 の土偏、中の縦画はまっすぐに下ろす",
        [h, *fit([a, r, q], 287, -78, 971, 841)],
    )
    (p,) = original("㐄", 2450)
    s = Strokes(original)
    edge = [
        start(166, 760),
        line(166, 353),
        curve((166, 269), (212, 261), (459, 261)),
        line(665, 261),
        curve((843, 261), (887, 269), (887, 297)),
        curve((887, 332), (861, 339), (810, 333)),
        curve((765, 327), (633, 323), (498, 323)),
        curve((246, 323), (231, 325), (231, 363)),
        line(231, 720),
        curve((250, 724), (260, 734), (263, 749)),
        END,
    ]
    yield form(
        "𡕒",
        0,
        2450,
        "㐄の中央と一 cid09511、左に曲がり",
        [
            edge,
            s.cross(196, 911, 586, 0.98),
            [start(512, 606)] + p[20:23] + [line(578, 606), END],
        ],
    )
    yield form(
        "𡕒",
        1,
        2450,
        "㐄の縦画を横画で止め、下の横画の左端は斜めに",
        [
            shift(p[:3] + p[6:7], 0, 96)
            + [line(103, 718), line(112, 688)]
            + [line(512, 688)]
            + p[10:14]
            + [
                line(208, 561),
                curve((192, 424), (158, 266), (117, 158)),
                line(181, 143),
                curve((192, 167), (200, 198), (209, 229)),
            ]
            + p[19:29]
            + shift(p[29:-1], 0, 96)
            + [END]
        ],
    )
    p, q, _ = original("史", 11917)
    for v in (0, 1):
        left = (
            p[:2]
            + [
                line(212, 659),
                line(222, 631),
                line(470, 631),
                line(469, 396),
                line(117 if not v else 177, 396),
                line(126 if not v else 185, 367),
            ]
            + p[8:21]
        )
        if v:
            right = p[21:]
        else:
            right = (
                [
                    line(907, 367),
                    curve((923, 367), (930, 373), (934, 381)),
                    line(872, 450),
                    line(835, 396),
                    line(817, 396),
                    line(817, 617),
                ]
                + shift(p[26:29], -42, 0)
                + p[29:]
            )
        yield form(
            "𡗒",
            v,
            11917,
            "史の左の縦画を除き、下の横画を右端で" + ("止める" if v else "伸ばす"),
            [
                left + right,
                q if v else remap(q, lambda x, y: (x - 42 if x > 700 else x, y)),
            ],
        )

    a, b, c = original("夸", 14078)
    mark, *_ = original("受", 11878)
    dot = fit([mark], 80, 444, 248, 624)
    stroke = [
        start(808, 633),
        curve((786, 596), (744, 542), (714, 517)),
        line(723, 504),
        curve((768, 519), (820, 547), (858, 576)),
        curve((878, 575), (890, 582), (893, 593)),
        END,
    ]
    for v in (0, 1):
        if not v:
            tail = [c]
        else:
            tail = [
                [start(117, 350), line(126, 320), line(851, 320)] + c[21:],
                [
                    start(383, 470),
                    curve((349, 363), (281, 203), (212, 75)),
                    curve((230, 63), (255, 61), (280, 66)),
                    line(334, 192),
                ]
                + c[6:18]
                + [line(348, 221), line(451, 473), END],
            ]
        yield form(
            "𡘆",
            v,
            14078,
            "夸と受 cid11878 の点、上の二点と下の折れの始点を"
            + ("上げる" if v else "離す"),
            [a, b, *dot, stroke, *tail],
        )
    p, counter, *_ = original("婁", 14684)
    mouth = original("口", 11898)
    low, counter = fit(
        [[start(397, 302)] + p[21:42] + [line(439, 302), END], counter],
        37,
        -94,
        963,
        272,
    )
    for v in (0, 1):
        boxes = fit(mouth, 178, 542, 826, 770) + fit(mouth, 149, 276, 850, 456)
        yield form(
            "𡝤",
            v,
            14684,
            "婁と口 cid11898・一 cid09511、中央の縦を下の口"
            + ("の上で止める" if v else "まで通す"),
            [
                low,
                counter,
                *boxes,
                s.cross(48, 951, 483, 0.72),
                [
                    start(465, 847),
                    line(465, 436 if v else 319),
                    line(529, 436 if v else 319),
                ]
                + p[68:],
            ],
        )


def covers(original):
    *_, roof = original("安", 15438)
    *_, person = original("寑", 15580)
    *_, eye, center, top, tip, bottom = original("薓", 35260)
    foot = [
        start(410, 158),
        curve((398, 130), (380, 95), (331, 64)),
        line(389, 42),
        line(449, 139),
        END,
    ]
    yield form(
        "𡪢",
        1,
        35260,
        "薓に寑 cid15580 の人偏、安 cid15438 の冠、又の払いを増やす",
        [
            *fit([roof], 41, 625, 957, 844),
            person,
            center,
            eye,
            *fit([top], 333, 406, 947, 652),
            tip,
            bottom,
            foot,
        ],
    )
    dot, point, p, low, road, *windows = original("導", 15706)
    crest = original("災", 24746)[:3]
    p = p[:19] + p[29:]
    for v in (0, 1):
        one = (
            [point]
            if v
            else [*fit([point], 86, 705, 298, 835), *fit([point], 58, 566, 263, 697)]
        )
        path = road if v else [start(249, 490)] + shift(road[1:7], 0, -52) + road[7:]
        yield form(
            "𡭎",
            v,
            15706,
            "導の首に災 cid24746 の三曲、しんにょうは" + ("一点" if v else "二点"),
            [
                dot,
                *one,
                *ink(fit([p, *windows], 300, 317, 956, 701), 2, 1),
                low,
                path,
                *ink(fit(crest, 354, 649, 884, 839), 7, 4),
            ],
        )


def feet(original):
    corner, leg, king = original("尪", 15750)
    corner = remap(corner, lambda x, y: (x, y - 23 if x > 900 and y > 100 else y))
    (mountain,) = original("山", 15875)
    s = Strokes(original)
    for v in (0, 1):
        if v:
            cap = (
                mountain[:2]
                + [
                    line(529, 76),
                    line(529, 774),
                    mountain[4],
                    mountain[5],
                    line(462, 76),
                ]
                + mountain[7:14]
                + [
                    line(182, 46),
                    line(454, 46),
                    curve((445, -70), (356, -139), (155, -191)),
                    line(164, -214),
                    curve((390, -186), (494, -107), (524, 46)),
                ]
                + mountain[15:]
            )
        else:
            cap = (
                mountain[:2]
                + [line(529, 76)]
                + mountain[3:15]
                + [
                    line(462, 46),
                    line(462, -144),
                    line(475, -144),
                    curve((500, -144), (529, -128), (529, -113)),
                    line(529, 46),
                ]
                + mountain[15:]
            )
        yield form(
            "𡯭",
            v,
            15750,
            "尪と山 cid15875、山の中央は" + ("左に払う" if v else "下に出す"),
            [
                corner,
                fit([leg], 26, -77, 423, 837)[0],
                *fit([cap], 445, 448 if v else 478, 933, 836),
                *fit([king], 409, 131, 900, 439 if not v else 402),
            ],
        )
    *body, head, counter = original("童", 29539)
    for v in (0, 1):
        if v:
            cap = [head[:14] + head[19:], counter, s.cross(204, 781, 838, 0.7)]
        else:
            cap = [head, counter]
        yield form(
            "𡰒",
            v,
            15750,
            "尪と童 cid29539・一 cid09511、上を"
            + ("二横にする" if v else "縦画にする"),
            [
                corner,
                fit([leg], 26, -77, 410, 837)[0],
                *fit(body, 389, 108, 890, 493),
                *fit(cap, 427, 526, 946, 843),
            ],
        )
    cap = original("尸", 15778)
    yield form(
        "𡰱",
        0,
        15778,
        "尸と一 cid09511、下に斜めの折れ",
        [
            *cap,
            s.cross(211, 979, -33, 0.9),
            [
                start(341, 291),
                line(348, 262),
                line(704, 262),
                line(682, -20),
                line(748, -20),
                line(771, 249),
                curve((789, 253), (803, 258), (807, 265)),
                line(731, 328),
                line(699, 291),
                END,
            ],
        ],
    )
    from .registered_forms import finish
    from .singles import Drawing

    for v in (0, 1):
        painter = Drawing(original)
        yield finish(
            painter,
            "𡷤",
            "山偏。口の下は"
            + ("中央と右に縦画を通す" if v else "中央だけに縦画を通す"),
            painter.part("岵", 16019, 52, 12, 350, 820, keep=(0,)),
            component(painter, 366, v),
            variation=v,
        )


def feathers(original):
    _, sprout = original("夾", 14086)
    sprout = (
        sprout[:3]
        + [
            curve((148, 288), (201, 332), (242, 416)),
            curve((279, 390), (318, 340), (331, 291)),
            curve((408, 242), (461, 397), (259, 464)),
        ]
        + sprout[6:]
    )
    _, _, sweep, *_ = original("受", 11878)
    s = Strokes(original)
    stem = [
        start(465, 221),
        line(529, 221),
        line(529, 708),
        curve((581, 720), (643, 739), (707, 768)),
        curve((725, 763), (739, 764), (752, 782)),
        line(672, 844),
        curve((634, 799), (581, 760), (516, 725)),
        line(465, 748),
        END,
    ]
    peak = [*fit([sweep], 126, 684, 896, 835), solid(465, 218, 529, 751)]

    def leaves(v):
        top = peak if v else [stem]
        return [
            *top,
            *fit([sprout], 74, 496, 415, 683 if v else 781),
            *fit([sprout], 56, 267, 414, 475 if v else 494),
            *fit([sprout], 554, 480, 928, 685 if v else 736),
            *fit([sprout], 545, 299, 910, 497 if v else 493),
            s.cross(97, 927, 210, 0.64),
        ]

    cap, *_ = original("崋", 16188)
    *_, hook = original("夸", 14078)
    for v in (0, 1):
        upper = leaves(v)
        desc = "夾の点と払い、一 cid09511 の横画、" + (
            "受 cid11878 の横長の払い" if v else "中央から右の短い払い"
        )
        yield form(
            "𡍮",
            v,
            14086,
            desc + "、下は土",
            [
                *upper[:-5],
                *ink(fit([sprout], 69, 431, 431, 648 if v else 753), 2, 4),
                *ink(fit([sprout], 69, 186, 431, 423), 2, 4),
                *ink(fit([sprout], 574, 431, 940, 688 if v else 744), 2, 3),
                *ink(fit([sprout], 570, 209, 936, 438), 2, 4),
                s.cross(99, 919, 137, 0.62),
                solid(465, -21, 529, 245),
                s.cross(38, 965, -33, 0.87),
            ],
        )
        if not v:
            upper = upper.copy()
            upper[0] = [
                start(465, 230),
                line(529, 230),
                line(529, 732),
                curve((556, 736), (566, 742), (570, 762)),
                line(465, 789),
                END,
            ]
        yield form(
            "𡼙",
            v,
            14086,
            "夾の点と払い、一 cid09511 の横画、"
            + ("受 cid11878 の払い" if v else "中央を縦画に")
            + "、崋 cid16188 の山と夸 cid14078 の下部",
            [
                *fit([cap], 121, 651, 908, 838),
                *fit(upper, 61, 265, 932, 639 if v else 615),
                *fit([hook], 52, -76, 955, 239),
            ],
        )
        upper = leaves(v)
        bend = [
            start(329, 231),
            curve((295, 101), (194, -4), (34, -58)),
            line(46, -71),
            curve((211, -36), (354, 74), (413, 222)),
            END,
        ]
        yield form(
            "𢀩",
            v,
            14086,
            desc + "、下を左に",
            [
                *fit(upper, 50, 286, 937, 843),
                fit([bend], 37, -66, 394, 298)[0],
                s.cross(277, 839, 133, 0.76),
                solid(547, -32, 611, 156),
                s.cross(191, 946, -49, 0.87),
            ],
        )


def rivers(original):
    p = original("巛", 16651)
    s = Strokes(original)
    for v in (0, 1):
        body = fit(p, 114, -79, 929, 803)
        bar = solid(141, 374, 620, 404) if v else s.cross(40, 965, 374, 1)
        yield form(
            "𡿧",
            v,
            16651,
            "巛と一 cid09511、中央の横画を" + ("左右で止める" if v else "左右に出す"),
            [*body, bar],
        )
    (q,) = original("冂", 10946)
    a, b, c = original("災", 24746)[:3]
    wave = fit([a, b], 95, 482, 615, 845) + fit([c], 618, 406, 892, 841)
    for v in (0, 1):
        middle = solid(143, 201, 819, 231) if v else s.cross(293, 719, 201, 0.88)
        yield form(
            "𡿩",
            v,
            24746,
            "災と冂 cid10946・一 cid09511、内の横画を"
            + ("左右につなぐ" if v else "左右から離す"),
            [*wave, *fit([q], 108, -77, 900, 469), middle],
        )
    *_, a = original("充", 10847)
    bottom = fit(p, 98, -77, 938, 396)
    for v in (0, 1, 2):
        if v == 1:
            top = a
        else:
            stem = (
                [
                    curve((349, 522), (486, 660), (566, 786)),
                    curve((587, 787), (601, 797), (605, 807)),
                    line(512, 843),
                    curve((484, 788), (447, 735), (403, 690)),
                ]
                if v == 2
                else [
                    curve((380, 560), (450, 688), (490, 784)),
                    curve((505, 786), (527, 794), (532, 809)),
                    line(421, 841),
                ]
            )
            join = [line(350, 660)]
            top = [start(367, 690)] + join + a[5:15] + stem + [END]
            if v == 2:
                top[0] = start(403, 690)
                top[1] = line(380, 660)
                top[2] = curve((320, 585), (244, 501), (187, 463))
                top[11] = curve((575, 478), (424, 469), (240, 463))
        extras = [] if v == 1 else [s.cross(65, 952, 663, 1)]
        yield form(
            "𡿮",
            v,
            10847,
            "充と巛 cid16651・一 cid09511、上は" + ("短い払い", "縦画", "長い払い")[v],
            [*bottom, *fit([top, *extras], 49, 397, 951, 842)],
        )
