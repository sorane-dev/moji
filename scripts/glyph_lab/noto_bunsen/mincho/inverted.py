"""Inverted hooks, enclosed dots, pairs of short horizontals, and crowned forms."""

from .alternates import END, curve, line, remap, shift, start
from .first_strokes import twins_part
from .fragments import fit, solid
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    yield from hooks(s)
    yield from roofs(s)
    yield from nights(s)
    yield from crowns(s)
    yield from people(s)


def hooks(s):
    yield s.finish(
        "𠄓",
        "左から川の払いと斜めの提、縦を交差する右払い",
        s.part("川", 16653, 51, -80, 251, 831, keep=(0,)),
        s.stroke("㇙", 292, 34, 602, 807),
        s.upright(736, -67, 836),
        s.stroke("㇏", 370, 89, 947, 681),
    )
    p = s.glyph("予", 9697)[0]
    yield s.finish("𠄔", "予を倒置", remap(p, lambda x, y: (1000 - x, 737 - y)))
    yield s.finish(
        "𠄕",
        "了を上に一つ、下に二つ",
        *[
            remap(
                s.glyph("了", 9694)[0],
                lambda a, b, x=x, y=y: (
                    x + round((a - 500) * (0.55 if y < 0 else 0.73))
                    if a < 425 or a > 577
                    else x + a - 500,
                    y + round((b + 77) * 0.47 + (10 if b >= 758 else 0)),
                ),
            )
            for x, y in ((500, 405), (263, -77), (733, -77))
        ],
    )
    p, *r = s.glyph("事", 9700)
    yield s.finish("𠄙", "事の縦画を上の横画で止める", p[:57] + p[60:], *r)
    a = s.glyph("矟", 28134)[3]
    b = s.glyph("野", 41265)[6]
    top = [
        s.bend(478, 821, 411, 730),
        s.post(478, 444, 729, 57, True),
        s.part("乊", 9612, 560, 697, 722, 842, keep=(0,)),
    ]
    yield s.finish(
        "𠄛",
        "予の右、冂に短い払いを二つ、下に巾",
        fit([a], 51, 462, 438, 790),
        fit([b], 25, -54, 418, 452),
        *top,
        s.stroke("㇒", 537, 474, 792, 685),
        s.stroke("㇒", 403, 316, 789, 546),
        s.part("巾", 16701, 478, -79, 950, 414),
    )
    for c, l, r in zip("𠄞𠄟𠄠", (167, 66, 66), (66, 167, 66)):

        def flat(a, y):
            bar = s.cross(a, 1000 - a, y)
            return [start(1000 - a, y + 30), *bar[2:4], line(1000 - a, y), END]

        yield s.finish(
            c,
            "横画二本。" + {"𠄞": "上を短く", "𠄟": "下を短く", "𠄠": "同じ長さに"}[c],
            flat(l, 575),
            flat(r, 112),
        )
    p = s.glyph("𠘨", 59511)[0]
    yield s.finish(
        "𠄣",
        "丅の中に二つの払いと折れ",
        s.cross(91, 912, 729),
        s.cross(68, 966, -21),
        shift(p[:2], 112, 0)
        + [
            curve((281, 382), (276, 210), (139, 60)),
            line(154, 47),
            curve((335, 181), (347, 385), (347, 537)),
            line(347, 758),
            END,
        ],
        s.bend(310, 721, -13, 579),
        s.stroke("㇒", 369, 305, 675, 519),
        s.stroke("㇒", 317, 89, 674, 310),
    )
    yield s.finish(
        "𠄨",
        "外の右を横に、上下に一",
        s.cross(91, 934, 720),
        s.cross(77, 955, -22),
        s.part("夕", 14028, 90, 48, 582, 676),
        s.upright(631, 44, 681),
        s.cross(671, 909, 369),
    )
    yield s.finish(
        "𠄱",
        "二の下、左が縦で右は臣",
        s.cross(134, 865, 736),
        s.cross(42, 963, 614),
        s.upright(110, -74, 576),
        s.part("臣", 33137, 296, -42, 949, 564),
    )

    left = [
        start(207, 456),
        line(207, 275),
        curve((207, 145), (177, 37), (69, -61)),
        line(83, -77),
        curve((240, 18), (270, 142), (270, 271)),
        line(270, 456),
        END,
    ]

    def diamond(x, y):
        return shift(
            [start(0, 106), line(-114, 0), line(0, -106), line(114, 0), END], x, y
        ), shift([start(0, 58), line(62, 0), line(0, -58), line(-62, 0), END], x, y)

    yield s.finish(
        "𠄷",
        "三つの菱に縦、下に二横",
        *diamond(239, 548),
        *diamond(500, 705),
        *diamond(765, 548),
        left,
        solid(466, 392, 528, 624),
        s.post(733, -68, 461),
        solid(236, 372, 763, 402),
        solid(236, 186, 763, 216),
    )


def cap(s, base=677):
    return s.part("亭", 9754, 48, base, 956, 840, keep=(0,))


def roofs(s):
    yield s.finish(
        "𠅂",
        "亠の下に鉤と斜画、右が折れ",
        cap(s),
        s.part("丮", 9574, 93, -69, 948, 609, keep=(0,)),
        s.part("亅", 9693, 166, -80, 537, 513),
        s.stroke("㇒", 47, 19, 672, 446),
    )
    yield s.finish(
        "𠅟",
        "亠の下、四つの縦画を二本の横画で貫く",
        cap(s, 699),
        *[s.upright(x, 303, 663, 58) for x in (177, 365, 570, 765)],
        s.cross(51, 945, 530, 0.68),
        solid(198, 361, 405, 389),
        solid(607, 361, 799, 389),
        s.part("几", 11093, 49, -78, 940, 276),
    )
    yield s.finish(
        "𠅠",
        "亠の内に二つの口、下に鉤",
        cap(s, 706),
        s.upright(129, 111, 655),
        s.upright(794, 110, 652),
        solid(156, 161, 837, 190),
        s.part("吕", 11960, 267, 234, 742, 655),
        s.part("亅", 9693, 294, -77, 533, 175),
    )
    yield s.finish(
        "𠅪",
        "亠の下の几を二つの王で挟む",
        cap(s, 716),
        s.part("玨", 26257, 34, 134, 313, 642, keep=(1,)),
        remap(
            s.glyph("几", 11093)[0],
            lambda x, y: (
                x + 94 if x < 350 else x - 42 if x <= 732 else x,
                y - 57 if y in (185, 183) else y if y < 230 else round(y * 0.78) + 35,
            ),
        ),
        s.part("王", 26218, 699, 141, 951, 638),
    )
    yield s.finish(
        "𠅰",
        "亠の下に土、矢、匕",
        cap(s, 704),
        s.upright(157, 98, 652),
        s.cross(35, 278, 355, 0.55),
        s.stroke("㇀", 27, 21, 371, 201),
        s.part("矢", 28139, 272, -78, 649, 642),
        s.part("匕", 11567, 688, -43, 964, 645),
    )
    a, b, c = s.glyph("㼌", 5505)
    b = [
        start(424, 112),
        line(289, 84),
        *b[4:17],
        line(154, 58),
        line(183, -18),
        line(204, 5),
        line(427, 92),
        END,
    ]
    c = [
        start(806, 93),
        line(698, 70),
        *c[4:22],
        line(560, 51),
        line(597, -24),
        line(615, 1),
        line(809, 74),
        END,
    ]
    yield s.finish(
        "𠆁",
        "亩に縦、二つの瓜の下を水平に近く",
        cap(s, 707),
        s.part("田", 26957, 144, 401, 852, 670),
        fit([a, b, c], 45, -79, 954, 365),
    )


def night(s, left):
    a, b, c, d, e, _ = s.glyph("棭", 21410)
    e = e[:4] + [curve((663, 185), (765, 1), (914, -75))] + e[9:]
    return fit([a, b, c, d, e], left, -77, 967, 832)


def nights(s):
    yield s.finish(
        "𠅗",
        "丁の右に払いが交差しない夜",
        s.part("丁", 9512, 56, -30, 390, 730),
        night(s, 413),
    )
    yield s.finish(
        "𠅱",
        "勾の右に払いが交差しない夜",
        s.part("勾", 11531, 39, -68, 419, 820),
        night(s, 433),
    )
    yield s.finish(
        "𠆓",
        "享の右に払いが交差しない夜",
        s.part("享", 9750, 31, -78, 433, 832),
        night(s, 451),
    )
    yield s.finish(
        "𠆕",
        "幷の右に払いが交差しない夜",
        s.part("腁", 32769, 33, -78, 443, 829, keep=(3,)),
        night(s, 462),
    )
    yield s.finish(
        "𠆙",
        "亭の右に払いが交差しない夜",
        s.part("亭", 9754, 30, -34, 434, 831),
        night(s, 453),
    )


def crowns(s):
    yield s.finish(
        "𠆂",
        "亠と口の下に、人と个の組を二組",
        s.part("亯", 9759, 55, 537, 947, 842, keep=(0, 1, 2)),
        *[fit(twins_part(s.glyph), x, 290, x + 462, 514) for x in (48, 513)],
        *[fit(twins_part(s.glyph), x, 115, x + 459, 317) for x in (47, 514)],
        *[s.upright(x, -79, 147, 56) for x in (246, 709)],
    )
    yield s.finish(
        "𠆉",
        "亠と厶の下に交差する横と縦、脇の縦を切る",
        cap(s, 746),
        s.part("厶", 11826, 101, 582, 902, 757),
        s.upright(467, -76, 559),
        *[s.upright(x, 181, 562, 60) for x in (228, 712)],
        *[
            s.cross(107 if k in (0, 3) else 44, 899 if k in (0, 3) else 955, y, 0.57)
            for k, y in enumerate((505, 406, 314, 220))
        ],
        s.cross(35, 963, 129, 0.61),
        s.upright(227, -61, 93, 61),
        s.cross(78, 414, 25, 0.51),
        s.upright(710, -61, 94, 61),
        s.cross(603, 941, 25, 0.51),
    )
    yield s.finish(
        "𠆋",
        "亠の下に癶、中央に丫と合",
        cap(s, 727),
        s.part("癶", 27563, 44, 333, 415, 646, keep=(0, 1)),
        s.part("癶", 27563, 611, 343, 953, 646, keep=(2,)),
        s.part("乊", 9612, 361, 568, 496, 697, keep=(1,)),
        s.part("乊", 9612, 478, 568, 619, 702, keep=(0,)),
        s.post(465, 452, 605, 68),
        s.part("合", 11943, 36, -79, 966, 414),
    )
    yield s.finish(
        "𠆌",
        "亯の下に八と白を寄せて置く",
        s.part("亯", 9759, 56, 341, 949, 839),
        s.part("㒶", 2639, 51, -79, 959, 369),
    )
    yield s.finish(
        "𠆏",
        "亠と口の下、十字に交差する二段の个を左右に",
        s.part("亯", 9759, 55, 553, 947, 839, keep=(0, 1, 2)),
        s.cross(236, 761, 454, 0.54),
        *[
            s.part("𠆢", 59434, x, y, x + 417, y + 209)
            for x in (62, 524)
            for y in (201, 11)
        ],
        *[s.post(x, -79, 460, 61) for x in (251, 711)],
    )
    yield s.finish(
        "𠆑",
        "亠の下、甲の両脇に口、下に八",
        cap(s, 716),
        s.part("田", 26957, 147, 427, 854, 674),
        s.post(464, 147, 467),
        *[s.part("口", 11898, x, 214, x + 302, 389) for x in (89, 609)],
        s.cross(53, 947, 131, 0.60),
        s.stroke("㇒", 57, -74, 444, 103),
        s.part("丶", 9586, 548, -67, 940, 84),
    )
    yield s.finish(
        "𠆝",
        "亠に二つの目、八と人、下に戊",
        cap(s, 732),
        s.part("目", 27746, 104, 457, 475, 704),
        s.part("目", 27746, 521, 457, 888, 702),
        s.stroke("㇒", 91, 291, 403, 434),
        s.part("丶", 9586, 596, 310, 902, 425),
        s.part("𠆢", 59434, 46, 232, 957, 429),
        s.part("戊", 18528, 69, -73, 933, 300),
    )


def people(s):
    yield s.finish(
        "𠆪",
        "人の下に縦画と匕",
        s.part("𠆢", 59434, 43, 437, 955, 845),
        s.upright(231, -72, 467),
        s.part("匕", 11567, 461, -45, 926, 477),
    )
    p = s.glyph("乙", 9633)[0]
    loop = p[:2] + [
        line(622, 712),
        curve((530, 510), (270, 131), (226, 233)),
        curve((194, 317), (364, 476), (691, 545)),
        line(692, 582),
        curve((298, 560), (35, 315), (134, 178)),
        curve((235, 44), (542, 364), (713, 680)),
        line(763, 695),
        line(694, 780),
        line(642, 741),
        END,
    ]
    tail = [
        start(671, 558),
        curve((980, 594), (703, 439), (675, 344)),
        curve((645, 243), (851, 288), (759, 203)),
        curve((563, 22), (653, -23), (764, -23)),
        line(932, -23),
        curve((994, -23), (977, 45), (906, 45)),
        line(776, 45),
        curve((699, 45), (683, 59), (805, 185)),
        curve((971, 354), (654, 298), (728, 386)),
        curve((887, 546), (922, 623), (680, 584)),
        line(646, 580),
        line(647, 544),
        END,
    ]
    yield s.finish(
        "𠆭",
        "亼の下、乙を折り返し小さく二度曲げる",
        s.part("𠆢", 59434, 45, 499, 962, 841),
        s.cross(349, 650, 588, 0.50),
        fit([loop, tail], 113, -77, 885, 483),
    )
    yield s.finish(
        "𠆰",
        "人偏に、中央に縦を通した几",
        s.part("亻", 9780, 40, -80, 344, 835),
        s.part("𠘨", 59511, 310, -75, 971, 780),
        s.post(571, -68, 738),
    )
    yield s.finish(
        "𠆹",
        "人の中に乚と三つの払い",
        s.part("𠆢", 59434, 43, 450, 956, 840),
        s.part("乚", 9634, 179, -62, 917, 485),
        s.part("彡", 17356, 289, 35, 832, 508),
    )
