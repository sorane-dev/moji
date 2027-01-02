"""Nested frames, grids, roofs, and ice radicals."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .first_strokes import twins_part
from .fragments import fit, solid
from .roots import tail, wrap
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from columns(s)
    yield from cases(s)
    yield from frames(s)
    yield from covers(s)
    yield from cold(s)


def columns(s):
    yield s.finish(
        "𠔰",
        "二つの厶の下、四列三段の区切り",
        *[ink(s.part("厶", 11826, x, 599, x + 365, 831), 11, 9) for x in (88, 514)],
        s.post(197, 115, 553, 56, True),
        s.bend(222, 742, 120, 551, 58),
        *[s.upright(x, 120, 602, 58) for x in (332, 473, 611)],
        *[solid(213, y, 760, y + 28) for y in (376, 242)],
        *tail(s, 109),
    )
    yield s.finish(
        "𠔱",
        "甲の左右を三つの縦画で挟み、下に八",
        s.part("田", 26957, 164, 512, 836, 819),
        solid(466, 124, 531, 547),
        *[s.part("山", 15875, x, 218, x + 299, 485) for x in (102, 589)],
        *tail(s, 115),
    )
    yield s.finish(
        "𠔲",
        "八の下に人、公、夫と儿",
        s.part("㒶", 2639, 68, 624, 942, 845, keep=(0, 1)),
        s.part("𠆢", 59434, 49, 493, 950, 759),
        ink(s.part("厶", 11826, 193, 371, 816, 575), 6, 9),
        s.part("川", 16653, 56, -73, 295, 332, keep=(0,)),
        s.part("夫", 14061, 298, -76, 694, 330),
        s.part("乳", 9665, 724, -50, 942, 331, keep=(2,)),
    )
    yield s.finish(
        "𠔻",
        "興を四つ。各々の同に横画と口を置き、口の内側を残す",
        *[small_xing(s, x, y) for x in (39, 511) for y in (399, -74)],
    )


def small_xing(s, x, y):
    # At this size the two inner stems and the mouth need separate widths.
    bar, r, l, body, inside, mouth, frame, left = s.glyph("興", 33206)
    body = [
        *body[:23],
        *shift(body[23:28], 43, 0),
        *shift(body[28:31], -40, 0),
        *body[31:],
    ]
    body[11:13] = shift(body[11:13], 45, 0)
    for i in (15, 16, 19, 20):
        body[i] = line(742, body[i][1][-1][1])
    left = remap(left, lambda a, b: (round(190 + (a - 190) * 0.70), b))
    left[1:3] = shift(left[1:3], -15, 0)
    left[14:16] = shift(left[14:16], -15, 0)
    left[3] = line(232, 627)
    left[16] = line(231, 431)
    frame = [start(344, 746), line(658, 746), line(658, 206), line(344, 206), END]
    a = [
        *fit([bar], 383, 615, 617, 702),
        r,
        l,
        body,
        *fit([inside], 466, 363, 540, 513),
        *fit([mouth], 401, 260, 622, 568, keep=False),
        frame,
        left,
    ]
    return ink(fit(a, x, y, x + 448, y + 437, keep=False), 1, 4)


def box(s, *bounds):
    p = s.glyph("冂", 10946)[0]
    return fit([p[:8] + shift(p[8:11], 79, 0) + p[11:]], *bounds)


def cases(s):
    yield s.finish("𠔼", "冂の中央に横画", s.part("冂", 10946), s.cross(280, 747, 377))
    p = s.glyph("冂", 10946)[0]
    p = (
        p[:1]
        + [
            line(113, 419),
            curve((113, 244), (94, 87), (-19, -53)),
            line(-2, -75),
            curve((124, 46), (179, 218), (179, 419)),
        ]
        + p[4:]
    )
    yield s.finish(
        "𠔾",
        "冂の上に短い払い、中央に横画",
        fit([p], 64, -78, 859, 728),
        flick(s, 406, 671),
        s.cross(41, 977, 343),
    )
    yield s.finish(
        "𠕁",
        "冂の中に卄",
        box(s, 97, -76, 909, 816),
        s.post(327, -37, 764),
        s.post(593, -36, 760),
        solid(132, 362, 832, 391),
    )
    yield s.finish(
        "𠕂",
        "一と二横の冂、中の横は短く",
        s.cross(89, 923, 748),
        s.part("冂", 10946, 169, -72, 862, 658),
        s.cross(255, 681, 415),
        s.cross(59, 960, 232),
    )
    yield s.finish(
        "𠕄",
        "凹を上下に返し、左右の縦を下へ",
        s.post(124, -71, 750, 64, True),
        s.bend(166, 808, -76, 750, 66),
        s.post(363, -40, 515, 64, True),
        s.bend(407, 565, -36, 514, 65),
        solid(145, 9, 405, 38),
        solid(602, 9, 842, 38),
    )
    yield s.finish(
        "𠕈",
        "冂の中に亾",
        s.part("冂", 10946),
        s.stroke("㇄", 298, 117, 758, 616),
        ink(s.part("人", 9779, 415, 216, 754, 623), 11, 8),
    )
    yield s.finish(
        "𠕍",
        "冂の上に短い縦、内に儿と横画",
        s.part("冂", 10946, 100, -76, 921, 728),
        s.upright(456, 668, 844),
        s.part("儿", 10839, 247, 50, 769, 586),
        s.cross(226, 790, 373, 0.66),
    )
    yield s.finish(
        "𠕒",
        "中央の縦を通し冂の内に四画",
        s.part("冂", 10946, 114, -70, 908, 721),
        s.upright(469, -76, 841),
        ink(s.part("丶", 9586, 213, 345, 399, 572), 6, 5),
        s.part("乊", 9612, 572, 347, 769, 566, keep=(0,)),
        s.stroke("㇀", 207, 115, 439, 298),
        ink(s.part("丶", 9586, 564, 122, 773, 327), 6, 5),
    )
    yield s.finish(
        "𠕔",
        "冂に一と月",
        box(s, 113, -76, 919, 803),
        s.cross(246, 745, 599),
        s.part("⺝", 1371, 297, 19, 700, 514),
    )


def frames(s):
    yield s.finish(
        "𠕞",
        "二つの人、下に三重の冂",
        *[fit(twins_part(s.glyph), x, 608, x + 423, 837) for x in (68, 515)],
        box(s, 98, -80, 926, 579),
        s.post(285, 5, 454, 58, True),
        s.bend(313, 689, 7, 454, 58),
        s.post(424, 37, 348, 51, True),
        s.bend(451, 562, 35, 348, 54),
    )
    yield s.finish(
        "𠕢",
        "冂の中で二画を折り、縦を上下に通す",
        box(s, 94, -77, 932, 724),
        s.upright(455, -77, 834),
        s.part("丿", 9597, 174, 490, 422, 688),
        s.part("乳", 9665, 578, 518, 793, 672, keep=(2,)),
        s.post(248, 45, 437, 54, True),
        s.bend(273, 692, 54, 438, 54),
        *[s.post(x, 64, 420, 46) for x in (354, 584)],
        *[solid(282, y, 713, y + 26) for y in (285, 151)],
    )
    yield s.finish(
        "𠕫",
        "短い払いと冂の中に三つの心",
        s.part("冂", 10946, 97, -78, 932, 715),
        flick(s, 421, 658),
        ink(s.part("心", 17518, 201, 351, 752, 617), 7, 8),
        ink(s.part("心", 17518, 193, 48, 455, 293), 10, 9),
        ink(s.part("心", 17518, 493, 54, 784, 297), 10, 9),
    )
    yield s.finish(
        "𠕬",
        "冂に丷と横、下に囧",
        s.part("冂", 10946),
        s.part("乊", 9612, 306, 502, 641, 674, keep=(0, 1)),
        s.cross(226, 745, 466, 0.64),
        solid(456, 335, 516, 476),
        s.stroke("㇒", 202, 302, 411, 470),
        ink(s.part("丶", 9586, 558, 330, 784, 455)),
        s.part("囧", 13142, 261, 53, 709, 353),
    )
    yield s.finish(
        "𠕲",
        "冂の中に横十六本を四行、短い縦を四本",
        s.part("冂", 10946),
        *[
            solid(x, y, x + 95, y + 26)
            for x in (230, 379, 526, 671)
            for y in (615, 536, 457, 378)
        ],
        *[s.upright(x, 67, 328, 55) for x in (251, 395, 542, 685)],
    )


def cover(s):
    return s.part("冖", 10973, 63, 650, 954, 838)


def lattice(s, x, y, r, t, flat=False):
    a = x + 73
    b = r - 87
    h = y + 54
    u = t - 60

    def bar(l, k, w, z, d):
        return [start(l, k), line(w, z), line(w, z + d), line(l, k + d), END]

    if flat:
        return [
            s.part("口", 11898, x, y, r, t),
            bar(a + 12, u - 37, b, h + 8, 25),
            *[
                ink(s.part("乊", 9612, a + q, h, a + 129 + q, u, keep=(0,)), 8, 5)
                for q in (41, 195)
            ],
        ]
    return [
        s.part("口", 11898, x, y, r, t),
        *[ink(s.part("丶", 9586, z, h, z + 139, u), 7, 5) for z in (a + 7, b - 130)],
        *[bar(a, k, b, k + 63, 22) for k in (h, u - 88)],
    ]


def covers(s):
    yield s.finish(
        "𠖂",
        "冖の中に九と幺",
        cover(s),
        s.cross(70, 404, 449, 0.65),
        s.part("川", 16653, 66, -70, 302, 660, keep=(0,)),
        wrap(s, 338, 476),
        ink(s.part("幺", 16889, 463, 98, 870, 610), 6, 6),
    )
    yield s.finish(
        "𠖜",
        "冖の中は弓の左を直立させ、下に網と土",
        cover(s),
        s.bend(164, 669, 464, 625),
        s.post(134, 382, 548, 59),
        solid(164, 475, 698, 504),
        s.part("𠃌", 59422, 153, -72, 923, 451),
        *lattice(s, 130, 143, 706, 375, True),
        s.part("土", 13234, 60, 9, 702, 195),
    )
    yield s.finish(
        "𠖠",
        "冖の下は巛と口と土、右に古",
        cover(s),
        ink(s.part("巛", 16651, 105, 396, 492, 681), 8, 5),
        s.part("口", 11898, 132, 182, 503, 385),
        s.part("土", 13234, 50, -42, 533, 184),
        s.part("古", 11899, 525, -70, 950, 687),
    )
    yield s.finish(
        "𠖣",
        "冖の下は卜と網と土、右に火",
        cover(s),
        s.upright(214, 493, 685),
        s.cross(246, 490, 565, 0.52),
        *lattice(s, 77, 213, 550, 528),
        s.part("土", 13234, 48, -17, 509, 272),
        s.part("火", 24711, 522, -75, 961, 634),
    )
    yield s.finish(
        "𠖦",
        "弓の下に網と土、右に示",
        cover(s),
        s.part("弓", 17194, 95, 403, 487, 652),
        *lattice(s, 87, 112, 509, 395),
        solid(268, 2, 327, 145),
        s.cross(105, 464, 61, 0.43),
        s.stroke("㇀", 50, -62, 488, 50),
        s.part("示", 28686, 497, -68, 957, 680),
    )
    yield s.finish(
        "𠖧",
        "冖の下に丆と罒と土、右に入と虫",
        cover(s),
        s.cross(122, 495, 603, 0.62),
        s.stroke("㇒", 213, 510, 325, 619),
        s.part("罒", 31772, 65, 232, 513, 542),
        s.part("土", 13234, 51, -48, 503, 281),
        s.part("入", 10898, 529, 395, 963, 699),
        s.part("虫", 35789, 519, -74, 964, 430),
    )


def ice(s):
    return s.part("冷", 11021, 39, -62, 309, 806, keep=(1, 2))


def cold(s):
    p = wrap(s, 659, 771)
    p[3] = line(813, -67)
    p[10] = curve((852, -7), (823, -7), (801, -7))
    yield s.finish(
        "𠖵",
        "二点の右に払い、乚と二横",
        ice(s),
        s.part("川", 16653, 234, -78, 476, 770, keep=(0,)),
        p,
        solid(421, 742, 688, 771),
        s.cross(518, 943, 484),
        s.cross(517, 942, 241),
    )
    yield s.finish(
        "𠖸",
        "二点の右に人、内に横と乚",
        ice(s),
        s.part("𠆢", 59434, 269, 369, 975, 844),
        s.cross(447, 784, 435, 0.61),
        s.stroke("㇄", 460, -38, 915, 341),
        s.cross(486, 920, 186),
    )
    p = s.glyph("了", 9694)[0]
    q = p[:5] + [line(467, 41), line(534, 41)] + p[12:]
    yield s.finish(
        "𠗙",
        "函の中に折れと四点",
        ice(s),
        s.part("凵", 11117, 308, -76, 959, 654),
        fit([q], 374, 24, 886, 803),
        *[
            ink(s.part("丶", 9586, x, y, x + 116, y + 127), 10, 6)
            for x in (407, 683)
            for y in (310, 125)
        ],
    )
    yield s.finish(
        "𠗩",
        "申の四区画に点を一つずつ",
        ice(s),
        s.part("申", 26960, 323, -74, 952, 840),
        *[
            ink(s.part("丶", 9586, x, y, x + 116, y + 114), 9, 6)
            for x in (418, 686)
            for y in (480, 282)
        ],
    )
    yield s.finish(
        "𠘀",
        "二段の口の間をつなぎ、下を払いと斜画に",
        s.part("日", 20195, 198, 477, 792, 840),
        solid(463, 323, 530, 532),
        s.part("口", 11898, 186, 293, 820, 466),
        s.part("大", 14054, 43, 79, 962, 341),
        ink(s.part("丶", 9586, 329, 12, 611, 163), 5, 8),
        ink(s.stroke("㇀", 272, -76, 816, 59), 2, 7),
    )
    yield s.finish(
        "𠘦",
        "二点の右に三つの虫、皿を下へ",
        ice(s),
        s.part("乊", 9612, 303, 723, 858, 846, keep=(2,)),
        s.part("虫", 35789, 289, 446, 911, 777),
        s.part("䖵", 7355, 281, 157, 947, 471),
        s.part("皿", 27671, 230, -36, 965, 147),
    )
    p = s.glyph("几", 11093)[0]
    p = p[:6] + shift(p[6:9], 75, 0) + p[9:17] + shift(p[17:23], 75, 0) + p[23:]
    yield s.finish(
        "𠘷",
        "勺の下に几と乙",
        ink(s.part("勹", 11526, 49, 479, 952, 830), 1, 6),
        s.cross(262, 702, 617, 0.65),
        fit([p], 61, -71, 938, 446),
        ink(s.part("乙", 9633, 349, 12, 626, 317), 5, 5),
    )
    yield s.finish(
        "𠘽",
        "凵の中央に縦と二点、下に几",
        s.part("凵", 11117, 130, 334, 883, 769),
        s.upright(463, 366, 832),
        ink(s.part("丶", 9586, 232, 482, 380, 705), 9, 6),
        s.part("乊", 9612, 579, 456, 758, 714, keep=(0,)),
        s.part("几", 11093, 72, -77, 934, 318),
    )
    yield s.finish(
        "𠙂",
        "几の左を払い、右の中に只",
        s.part("川", 16653, 73, -79, 268, 817, keep=(0,)),
        solid(196, 769, 446, 799),
        wrap(s, 393, 815),
        s.part("只", 11905, 496, 122, 931, 788),
    )
