"""Noto Serif CJK forms of 頁, 風, 飛, 飠, 馬 and 骨 for supplementary characters."""

from .alternates import END, curve, form, line, remap, start
from .fragments import Strokes, fit, solid
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    yield from pages(original)
    yield from gusts(original)
    yield from flight(original)
    yield from rice(original)
    yield from horses(original)


def pages(original):
    s = Strokes(original)
    _, d, h, j, p = original("歩", 22582)
    a, b, c, _, _, _, _, m, q, r, t = original("䫓", 8725)
    page = [b, c, m, q, r, t]
    for v in (0, 1):
        gap = 340 if v else 294
        lower = fit([h], 142, 122 if v else 97, 349, gap + 9)
        parent = fit([p], 35, 548 if v else 530, 494, 839)
        if v:
            bars = [s.cross(111, 459, 434, 0.63), s.cross(44, 498, 333, 0.70)]
        else:
            bars = [
                s.cross(110, 468, 454, 0.65),
                s.cross(111, 473, 375, 0.63),
                s.cross(45, 499, 292, 0.64),
            ]
        yield form(
            "𩔤",
            v,
            22582,
            "歩の横画を" + ("三本" if v else "四本") + "に、一 cid09511 と䫓 cid08725",
            [
                *fit(page, 449, -79, 978, 832),
                *parent,
                *bars,
                *lower,
                *fit([d], 48, 151 if v else 62, 198, gap - 34),
                *fit([j], 43, -73, 512, 238 if v else 260),
            ],
        )
    _, _, p, a = original("虎", 35723)
    for v in (0, 1):
        if v:
            low = fit(original("田", 26957), 186, 3, 565, 335)
        else:
            low = [
                s.post(195, -65, 312, 55, True),
                s.post(471, -65, 300, 54, True),
                s.post(330, 1, 304, 55, True),
                s.cross(269, 461, 208, 0.46),
                s.cross(272, 461, 97, 0.48),
                solid(239, -10, 517, 19),
            ]
        yield form(
            "𩔺",
            v,
            35723,
            "虎と䫓 cid08725、下を"
            + ("田 cid26957" if v else "一 cid09511 と口 cid11898 で開く"),
            [
                *fit([p], 34, -70, 563, 833),
                *fit([a], 176, 367, 473, 491),
                *low,
                *fit(page, 568, -80, 978, 824),
            ],
        )


def gusts(original):
    s = Strokes(original)
    p, a, b, q = original("風", 44099)
    tick, l, r, t = original("朮", 20725)
    rim = fit([q], 30, -79, 620, 828)[0]
    outer = (
        rim[:6]
        + [
            line(455, 758),
            curve((454, 297), (480, 9), (865, -61)),
            curve((933, -74), (965, -49), (939, -5)),
            line(945, 93),
            line(933, 95),
            curve((919, 46), (902, 13), (885, 6)),
            curve((873, 0), (848, 6), (829, 13)),
            curve((573, 85), (510, 300), (518, 745)),
            curve((536, 748), (547, 755), (551, 762)),
            line(478, 824),
            line(447, 785),
        ]
        + rim[18:]
    )
    for v in (0, 1):
        right = (
            [l]
            if not v
            else [
                [
                    start(710, 522),
                    curve((721, 289), (771, 107), (857, 3)),
                    line(942, 44),
                    curve((840, 140), (774, 295), (734, 523)),
                    END,
                ]
            ]
        )
        yield form(
            "𩖶",
            v,
            44099,
            "風の払いを長く、朮 cid20725 の右下を" + ("払う" if v else "折る"),
            [
                outer,
                *fit([p, a, b], 147, -52, 444, 705),
                *fit([tick, r, t, *right], 546, 126, 978, 841),
            ],
        )
    draw = Drawing(original)
    for v in (0, 1):
        frame = draw.part("風", 44099, 427, -83, 979, 824, keep=(3,))[0]
        frame[:6] = remap(frame[:6], lambda x, y: (x - 11 if x < 527 else x + 8, y))
        frame[19:20] = remap(frame[19:20], lambda x, y: (x - 11, y))
        frame[6:14] = remap(frame[6:14], lambda x, y: (x - 12 if x < 926 else x, y))
        frame[8:10] = remap(frame[8:10], lambda x, y: (x + 5, y))
        inside = ink(draw.part("風", 44099, 584, -65, 857, 703, keep=(0, 1, 2)), 5, 1)
        if v:
            label = "左上の羽は左右とも二本ずつ払い、下に人と心の四画。右は風"
            wing = draw.part("戮", 18579, 40, 189, 471, 824, keep=(4, 5, 6))
            for i in (0, 1):
                wing[i][14:16] = remap(wing[i][14:16], lambda x, y: (x - 8, y))
                wing[i][17:20] = remap(wing[i][17:20], lambda x, y: (x - 9, y))
                wing[i][3:6] = remap(wing[i][3:6], lambda x, y: (x - 3, y))
                wing[i][7:11] = remap(wing[i][7:11], lambda x, y: (x + 7, y))
            wing[1] = remap(wing[1], lambda x, y: (x + 18, y))
            wing[2] = ink([wing[2]], 11, 3)[0]
            base = ink(
                draw.part("忝", 17557, 40, -74, 447, 247, keep=(0, 1, 2, 3)), 8, 2
            )
        else:
            label = "左上の羽は左右とも横画二本。下に人と小。右は風"
            wing = [
                draw.bend(46, 164, 434, 783, 54),
                draw.bend(269, 373, 434, 783, 54),
                *[solid(x, y, x + 136, y + 29) for x in (55, 273) for y in (469, 610)],
                *ink(draw.part("会", 9909, 44, 193, 442, 466, keep=(1,)), 9, 6),
            ]
            base = ink(draw.part("小", 15709, 51, -77, 450, 292), 11, 4)
            base[2][1:7] = remap(base[2][1:7], lambda x, y: (x - 12, y + 26))
            base[2][6:7] = remap(base[2][6:7], lambda x, y: (x, y - 26))
        yield finish(draw, "𩘸", label, frame, inside, wing, base, variation=v)
    corner = original("爾", 25662)[1]
    l1, _m1, _q1, r1 = original("叟", 11889)
    for v in (0, 1):
        lid = fit([r1], 45, 384, 161, 817) + fit([l1], 403, 385, 491, 808)
        center = [
            s.post(168, 386, 753, 44, True),
            s.bend(184, 300, 376, 763, 48),
            *fit([corner], 218, 439, 282, 696),
            [start(246, 845), line(222, 744), line(245, 744), line(286, 814), END],
        ]
        yield form(
            "𩙞",
            v,
            44099,
            "風と火 cid24711、叟 cid11889・爾 cid25662 と一 cid09511・口 cid11898、横画を"
            + ("右に通す" if v else "風の手前で止める"),
            [
                *fit([p, a, b, q], 460, -76, 980, 826),
                *lid,
                *center,
                s.cross(38, 595 if v else 500, 309, 0.51),
                *fit(original("火", 24711), 46, -74, 417, 285),
            ],
        )


def flight(original):
    s = Strokes(original)
    flying = fit(original("飛", 44199), 44, 392, 973, 840)
    a, b, c, d, e, f, g, _p, _q = original("異", 27054)
    for v in (0, 1):
        frame = fit([c, d, e, f, g], 158, 166, 841, 402)
        if v:
            horizontal = [s.cross(115, 507, 114, 0.43), s.cross(575, 890, 114, 0.43)]
        else:
            horizontal = [s.cross(115, 887, 114, 0.53)]
        low = [
            *frame,
            *fit([a, b], 69, -79, 925, 12),
            s.cross(57, 934, 30, 0.52),
            solid(287, 45, 345, 196),
            solid(627, 45, 687, 196),
            *horizontal,
        ]
        yield form(
            "𩙺",
            v,
            27054,
            "飛 cid44199 と異、一 cid09511、下の横を"
            + ("中央で分ける" if v else "通す"),
            [*flying, *low],
        )


def rice(original):

    s = Strokes(original)
    _, _, _, _, a, b, shape, cap = original("餃", 44294)
    l, m, n = original("飠", 44206)
    food = [shape, a, b, cap]
    plain = [l, m, n]
    p, q = original("丮", 9574)
    hook = (
        q[:8]
        + [
            line(358, 241),
            curve((351, 101), (280, -8), (185, -65)),
            line(197, -80),
            curve((351, -12), (413, 106), (424, 241)),
        ]
        + q[13:]
    )
    bird = [
        start(70, 730),
        line(78, 702),
        line(475, 702),
        curve((494, 702), (506, 711), (507, 718)),
        line(430, 781),
        line(389, 730),
        END,
    ]
    arm = [
        start(420, 663),
        curve((326, 622), (184, 583), (46, 554)),
        line(53, 532),
        curve((186, 545), (349, 581), (474, 605)),
        curve((489, 600), (502, 603), (513, 614)),
        END,
    ]
    for v in (0, 1):
        under = [l[:26] + [line(161, 555), END], m, n] if v else [a, b, shape]
        extra = [] if v else [s.cross(184, 351, 340, 0.41)]
        yield form(
            "𩛥",
            v,
            44294,
            "会 cid09909・餃と飠 cid44206、丮 cid09574・一 cid09511・口 cid11898、左の下は"
            + ("点" if v else "二横"),
            [
                *ink(fit([p, hook], 495, -71, 971, 814), 4, 2),
                bird,
                arm,
                s.post(260, 444, 820, 61, True),
                *ink(fit([original("会", 9909)[1]], 32, 320, 524, 520), 5, 8),
                *extra,
                *ink(fit(under, 54 if v else 99, -76, 441, 382 if v else 304), 3, 1),
            ],
        )
    a, b, _c, _d, e = original("采", 41256)
    _, x, y, *_, z = original("亂", 9686)
    lid = fit([x, y, z], 430, 564, 960, 839)
    mark = [
        start(459, 506),
        line(467, 478),
        line(712, 478),
        curve((698, 447), (615, 415), (559, 372)),
        line(571, 357),
        curve((652, 381), (787, 438), (816, 472)),
        curve((838, 472), (850, 481), (854, 483)),
        line(783, 537),
        line(747, 506),
        END,
    ]
    for v in (0, 1):
        left = fit(plain if v else food, 40, -80, 423, 842)
        yield form(
            "𩜿",
            v,
            41256,
            "采に亂 cid09686 と" + ("飠 cid44206" if v else "餃 cid44294") + "の食偏",
            [*left, *lid, mark, *fit([e], 421, -76, 969, 349)],
        )


def horses(original):
    s = Strokes(original)
    horse = fit(original("馬", 44660), 25, -70, 475, 829)
    p = original("片", 25679)[0]
    bent = (
        p[:11]
        + [
            line(616, -79),
            line(627, -79),
            curve((650, -79), (683, -68), (683, -59)),
            line(683, 323),
            line(930, 323),
            curve((942, 323), (952, 331), (955, 339)),
            line(867, 407),
            line(818, 353),
        ]
        + p[18:]
    )
    yield form(
        "𩢝",
        1,
        25679,
        "片の下を突き出す、馬 cid44660",
        [*horse, *fit([bent], 434, -76, 968, 841)],
    )
    crest = original("巛", 16651)
    cross = original("㛴", 3272)[4]
    yield form(
        "𩤘",
        0,
        44660,
        "馬と巛 cid16651、口 cid11898 に㛴 cid03272 の交差を入れる",
        [
            *horse,
            *fit(crest, 476, 452, 969, 842),
            *fit(original("口", 11898), 499, -74, 950, 441),
            *fit([cross], 575, 61, 840, 307),
        ],
    )
    left = fit(original("骨", 45051), 34, -80, 476, 827)
    field = original("田", 26957)
    for v in (0, 1):
        if v:
            pieces = [s.post(575, 92, 341, 58, True), s.post(736, -76, 365, 60, True)]
        else:
            pieces = [s.post(556, 97, 301, 58, True), s.post(712, -76, 414, 59)]
        yield form(
            "𩩙",
            v,
            45051,
            "骨と田 cid26957、一 cid09511・口 cid11898、中央を"
            + ("離す" if v else "つなげる"),
            [
                *left,
                *fit(field, 494, 379 if v else 341, 967, 843),
                *pieces,
                s.cross(483, 973, 137, 0.69),
            ],
        )
