"""Folds, repeated marks and hooked forms."""

from .alternates import END, curve, line, remap, shift, start
from .boars import curved_hook
from .effort import horn
from .figures import man
from .fragments import fit, solid
from .lips import drop
from .partners import net
from .pits import knife, pit
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .towns import slope


def double(s, x, b, r, t):
    m = (x + r - 64) // 2
    return [
        s.upright(m, b, t),
        s.cross(x, r, b + (t - b) * 35 // 100, 0.49),
        s.cross(x + 4, r - 7, b + (t - b) * 71 // 100, 0.49),
    ]


def facing(s):
    ps = [
        s.bend(143, 786, 514, 779),
        s.post(119, 516, 777, 64, True),
        s.bend(151, 336, 380, 590),
        s.post(573, 381, 593, 64, True),
        solid(617, 557, 821, 586),
    ]
    ps.extend(
        [
            s.post(119, 74, 411, 64, True),
            s.bend(150, 334, 7, 197),
            solid(148, 377, 366, 407),
            s.bend(605, 786, 89, 408),
            s.post(574, 5, 201, 64, True),
            solid(604, 163, 812, 194),
            s.cross(41, 956, 0),
        ]
    )
    return ps


def book(s, x, b, r, t, c=1, base=None):
    if c:
        bar = s.bend(x, r - 109, b - 33, t, 62)
    else:
        bar = s.bend(x, r - 109, b - 73, t, 62)
    ps = [
        bar,
        solid(x + 10, b, r - 89, b + 29),
        solid(x + 10, (b + t) // 2, r - 89, (b + t) // 2 + 29),
    ]
    if base is not None:
        for a in base:
            ps.append(s.post(a, -76, t - 8, 59))
    return ps


def slanting(s, x, b, r, t):
    p = s.glyph("水", 22927)[0]
    return fit([p[:3] + [line(505, 722), line(531, 645)] + p[14:]], x, b, r, t)


def leaders(s):
    yield s.finish("𬻞", "亞の内側に切れ目、中央二つの横を省く", *facing(s))
    yield s.finish(
        "𬻥",
        "上に三本の横と縦を二組、下は丑の横を除く",
        *[
            u
            for x in (39, 501)
            for u in (*double(s, x, 443, x + 447, 837), s.cross(x, x + 448, 430, 0.5))
        ],
        s.cross(48, 955, -29),
        remap(
            s.bend(152, 705, -24, 311),
            lambda x, y: (x + (y - 160) // 6 if x >= 580 else x, y),
        ),
        [start(368, 303), line(307, -13), line(374, -13), line(435, 303), END],
    )
    yield s.finish(
        "𬻵",
        "上に夕、下にヨ、二本の縦と八",
        horn(s, 41, 454, 727, 841),
        drop(s, 336, 513, 593, 676),
        *book(s, 105, 260, 950, 553, 0, [378, 590]),
        ink(s.stroke("㇒", 45, -60, 331, 215), 8, 4),
        drop(s, 692, -24, 949, 205),
    )
    tail = s.glyph("辶", 40053)[2]
    yield s.finish(
        "𬻷",
        "左に口を開いた囲い、右はコと点と払い",
        s.post(82, -77, 776, 64, True),
        s.bend(113, 373, 439, 771),
        solid(116, 479, 399, 508),
        s.cross(106, 459, 264, 0.49),
        s.cross(108, 458, 77, 0.47),
        s.bend(518, 831, 459, 777),
        solid(517, 504, 871, 534),
        [
            remap(p, lambda x, y: (1245 - x, 616 - y))
            for p in drop(s, 533, 228, 712, 388)
        ],
        ink(s.stroke("㇒", 602, 5, 931, 448), 7, 4),
        fit(
            [
                [
                    start(36, 12),
                    line(94, -58),
                    curve((142, 20), (171, 97), (190, 183)),
                    line(211, 114),
                    line(245, 84),
                ]
                + tail[12:18]
                + [
                    curve((213, 149), (206, 201), (200, 245)),
                    line(175, 245),
                    curve((149, 157), (112, 94), (36, 12)),
                    END,
                ]
            ],
            424,
            -64,
            966,
            188,
        ),
    )
    yield s.finish(
        "𬻻",
        "主の左から下へ折れ",
        s.upright(92, -75, 822),
        s.cross(123, 968, -14, 0.79),
        s.part("主", 9592, 224, 106, 907, 834),
    )
    p = s.glyph("之", 9613)[0]
    yield s.finish(
        "𬻿",
        "上は点、下は之の払いを伸ばす",
        drop(s, 149, 523, 361, 725),
        [start(49, 226), line(63, 196), curve((140, 232), (184, 223), (211, 161))]
        + p[14:20]
        + [curve((203, 196), (201, 305), (49, 226)), END],
    )
    yield s.finish(
        "𬼀",
        "点と長い左払い",
        drop(s, 197, 347, 515, 580),
        ink(s.stroke("㇒", 81, -14, 898, 771), 8, 4),
    )


def folded_twice(s, short):
    p = s.glyph("乃", 9602)[0]
    if short:
        q = (
            [start(754, 783), line(588, 458), line(601, 445)]
            + p[10:22]
            + [line(662, 475), line(817, 765), END]
        )
    else:
        q = (
            [
                start(749, 771),
                line(576, 574),
                line(589, 556),
                line(778, 556),
                line(635, 390),
                line(648, 373),
            ]
            + shift(p[10:22], 0, -72)
            + [
                line(706, 403),
                line(853, 547),
                line(888, 560),
                line(817, 621),
                line(773, 585),
                line(646, 585),
                line(827, 765),
                END,
            ]
        )
    z = s.glyph("冖", 10973)[0]
    roof = fit([z[:6] + [line(909, 513)] + z[10:]], 82, 569, 903, 822)
    return roof, fit([q], 529 if short else 534, -77, 947, 757)


def oblique(s, x, b, r, t):
    p = s.stroke("㇒")
    return [
        start(x, b + 17),
        line(x + 8, b - 8),
        line(r - 37, t - 42),
        *shift(p[5:6], r - 635, t - 758),
        line(r - 98, t + 20),
        line(r - 118, t - 46),
        END,
    ]


def knots(s):
    for ch in "𬼁𬼄":
        yield s.finish(ch, "冖に斜めの折れと乃の鉤", *folded_twice(s, ch == "𬼁"))
    p = s.glyph("ん", 1549)[0]
    yield s.finish(
        "𬼂",
        "んの波形を下げ、左払いの起筆を立てる",
        fit(
            [
                p[:1]
                + [
                    curve((761, -32), (877, 96), (931, 146)),
                    line(917, 163),
                ]
                + p[3:4]
                + [
                    curve((565, 67), (449, 251), (354, 251)),
                    curve((311, 251), (283, 229), (235, 196)),
                    line(585, 730),
                    curve((607, 733), (620, 742), (625, 756)),
                    line(527, 794),
                    curve((421, 608), (236, 282), (141, 168)),
                    curve((96, 116), (53, 109), (53, 67)),
                    curve((53, 31), (98, 17), (126, 42)),
                    curve((174, 94), (238, 220), (330, 220)),
                    curve((439, 220), (513, -32), (666, -32)),
                    END,
                ]
            ],
            48,
            3,
            953,
            798,
        ),
    )
    yield s.finish(
        "𬼆",
        "同じ二つの交差を上下に置く",
        *[
            a
            for b in (389, -57)
            for a in (
                ink(s.stroke("㇒", 53, b, 916, b + 415), 2, 2),
                drop(s, 307, b + 54, 796, b + 344),
            )
        ],
    )
    yield s.finish(
        "𬼈",
        "千の縦を下の凵まで通す",
        s.part("千", 11663, 44, -10, 952, 835),
        pit(s, 125, 915, 365, -75),
    )
    yield s.finish(
        "𬼌",
        "水の上にヨと横画と払い",
        cap(s, 121, 855, 845),
        s.cross(38, 960, 641, 0.66),
        *book(s, 126, 325, 917, 572, 1),
        s.part("亅", 9693, 281, -78, 564, 783),
        ink(s.stroke("㇇", 50, -37, 451, 285), 5, 3),
        slanting(s, 504, -45, 964, 277),
    )
    yield s.finish(
        "𬼍",
        "二本の横が通る縦画を𠂆と勹に入れる",
        cap(s, 116, 462, 835),
        ink(s.stroke("㇓", 47, -63, 190, 765), 16, 0),
        *double(s, 193, -77, 447, 616),
        ink(s.stroke("㇒", 474, 443, 651, 839), 6, 0),
        curved_hook(s, 578, -73, 934, 730),
        *double(s, 524, -77, 836, 617),
    )
    q = s.glyph("匸", 11636)[0]
    yield s.finish(
        "𬼖",
        "匸の左上に起筆を立て、中に一",
        fit([[start(180, 718)] + q[3:-1] + [line(256, 688), END]], 88, -17, 929, 806),
        s.cross(217, 815, 369, 0.73),
    )
    yield s.finish(
        "𬼗",
        "左に𠂆の縦と提、右は乚",
        cap(s, 148, 849, 821),
        s.post(136, 21, 726, 68, True),
        slope(s, 53, -73, 487, 161),
        s.stroke("㇟", 525, -49, 921, 690),
    )
    yield s.finish(
        "𬼙",
        "七二つに長い乚を重ねる",
        s.upright(176, 86, 700),
        s.cross(38, 371, 486, 0.5),
        s.stroke("㇟", 428, -62, 964, 839),
        s.stroke("㇟", 608, 226, 894, 715),
        oblique(s, 192, 155, 874, 560),
    )
    yield s.finish(
        "𬼚",
        "長い乚の左右に匕",
        s.stroke("㇟", 423, -69, 971, 835),
        *[s.part("匕", 11567, x, 229, x + 293, 642) for x in (58, 563)],
    )
    yield s.finish(
        "𬼫",
        "乚の内に二点、上に一つ下に二つ",
        *[
            u
            for x, y in ((249, 400), (40, -68), (539, -68))
            for u in (
                s.stroke("㇟", x, y, x + 422, y + 402),
                ink(drop(s, x + 140, y + 181, x + 276, y + 325), 6, 3),
                ink(drop(s, x + 294, y + 272, x + 421, y + 406), 6, 3),
            )
        ],
    )


def marks(s):
    yield s.finish(
        "𬼺",
        "点と払い、ヨと冖に亅と左右の払い",
        drop(s, 242, 688, 407, 825),
        ink(s.stroke("㇒", 554, 651, 738, 837), 8, 4),
        s.bend(105, 787, 441, 674),
        solid(105, 487, 806, 517),
        veil(s, 47, 183, 971, 390),
        s.part("亅", 9693, 271, -77, 574, 500),
        ink(s.stroke("㇒", 51, -29, 491, 349), 7, 4),
    )
    yield s.finish(
        "𬼽",
        "丅の上に一",
        s.cross(123, 880, 697, 0.81),
        s.cross(44, 958, 437, 0.81),
        s.post(465, -75, 452, 69),
    )
    yield s.finish(
        "𬼾",
        "云に井、井の縦画は下を長く",
        s.part("云", 9707, 42, 415, 956, 826),
        s.cross(52, 949, 256, 0.67),
        s.cross(46, 958, 88, 0.67),
        s.upright(287, -74, 413),
        s.upright(590, -74, 413),
    )
    yield s.finish(
        "𬼿",
        "二の間に句と右払い",
        s.cross(52, 949, 735, 0.72),
        s.cross(41, 959, -42, 0.73),
        s.part("句", 11900, 55, 24, 625, 753),
        slanting(s, 552, 54, 956, 574),
    )
    yield s.finish(
        "𬽃",
        "亠と亅の左右に払いと乚",
        *head(s),
        s.part("亅", 9693, 237, -77, 544, 636),
        ink(s.stroke("㇇", 34, 0, 403, 555), 6, 2),
        s.stroke("㇟", 642, -31, 955, 578),
    )
    yield s.finish(
        "𬽆",
        "亠の下に夕と右払い",
        *head(s),
        s.part("夕", 14028, 36, -75, 563, 619),
        slanting(s, 478, -68, 960, 497),
    )
    a, b, p = s.glyph("乑", 9621)
    q = s.stroke("㇀")
    mid = (
        p[:5]
        + [
            curve((700, 782), (790, 834), (813, 864)),
            line(702, 903),
            curve((588, 763), (411, 627), (259, 566)),
            line(267, 529),
            curve((353, 558), (394, 596), (469, 652)),
            line(469, 12),
            line(535, 51),
        ]
        + p[14:]
    )
    yield s.finish(
        "𬽕",
        "亠に罒と乑、縦を提に収める",
        *head(s, 702),
        *net(s, 143, 385, 897, 644),
        fit([a], 49, -48, 401, 108),
        fit([b], 48, 128, 348, 284),
        fit([mid], 287, -38, 958, 360),
        fit([q], 344, -78, 665, 42),
    )
    for ch, part in (("𬽚", "月"), ("𬽝", "目")):
        ps = [
            s.part("月", 20657, x, 338 if x < 500 else 353, x + 350, 668)
            if part == "月"
            else s.part("目", 27746, x, 397, x + 259, 663)
            for x in ((95, 577) if part == "月" else (109, 557))
        ]
        if part == "月":
            p = s.glyph("㐱", 2497)
            a = p[-1]
            a = [*a[:9], curve((794, 525), (608, 642), (534, 798)), END]
            bottom = ink(fit([*p[:3], a], 53, -74, 936, 410), 2, 4)
        else:
            bottom = s.part("㐱", 2497, 53, -78, 953, 370)
        yield s.finish(
            ch,
            "亠と二つの" + part + "の下に㐱",
            *head(s, 719),
            *ps,
            bottom,
        )


def head(s, b=659):
    return [s.cross(46, 958, b, 0.7), s.upright(465, b + 18, 841)]


def persons(s):
    yield s.finish(
        "𬽡",
        "横折れと点を二組",
        *[
            v
            for x in (41, 512)
            for v in (
                ink(s.stroke("㇇", x, -54, x + 443, 793), 2, 1),
                drop(s, x + 261, -26, x + 454, 368),
            )
        ],
    )
    yield s.finish(
        "𬽤",
        "二に縦を通し左に人",
        s.cross(79, 917, 619, 0.71),
        s.cross(39, 959, 237, 0.7),
        s.upright(579, -78, 834),
        ink(s.stroke("㇒", 121, 286, 423, 574), 9, 3),
        drop(s, 290, 319, 485, 478),
    )
    a, p = s.glyph("飛", 44199)
    yield s.finish(
        "𬾘",
        "飛の羽の間に一つの縦の払い",
        man(s, 301),
        fit([a], 316, 368, 964, 816),
        fit([p[:7] + p[34:]], 607, -76, 954, 426),
        solid(272, 361, 704, 389),
        ink(s.stroke("㇓", 267, -65, 573, 680), 5, 2),
    )
    yield s.finish(
        "𬾮",
        "仝の下は日と刂",
        shelter(s, 574, 844),
        s.cross(306, 697, 603, 0.44),
        solid(467, 486, 532, 621),
        s.cross(114, 892, 463, 0.62),
        s.part("日", 20195, 154, -53, 493, 417),
        knife(s, 565, -78, 876, 432),
    )
    p = s.glyph("兼", 10937)[2]
    yield s.finish(
        "𬾹",
        "人偏に兼、上の横を短くする",
        man(s, 292),
        fit(
            [
                shift(s.glyph("兼", 10937)[0], 0, -64),
                [
                    start(660, 799),
                    curve((636, 730), (576, 612), (533, 529)),
                    line(573, 529),
                    curve((631, 599), (697, 709), (727, 750)),
                    curve((749, 752), (760, 759), (765, 771)),
                    END,
                ],
                [start(358, 541)] + p[6:48] + [END],
                *s.glyph("兼", 10937)[1:2],
                *s.glyph("兼", 10937)[3:5],
                *s.glyph("兼", 10937)[6:],
            ],
            264,
            -78,
            963,
            840,
        ),
    )
    yield s.finish(
        "𬿻",
        "人偏に車と二本の横と点、下に吋",
        man(s, 275),
        s.cross(311, 957, 732, 0.54),
        drop(s, 888, 537, 973, 677),
        s.part("車", 39684, 267, 264, 885, 698),
        s.upright(548, 656, 843, 50),
        s.part("吋", 11946, 291, -77, 942, 267),
    )


def draw(original):
    s = Drawing(original)
    yield from leaders(s)
    yield from knots(s)
    yield from marks(s)
    yield from persons(s)
