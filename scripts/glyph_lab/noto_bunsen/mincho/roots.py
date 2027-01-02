"""Turned feet under compounds with Ke, Yuan, Guang, Ru, and Ba."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .first_strokes import twins_part
from .fragments import fit, solid
from .initial_lines import small_cross
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from legs(s)
    yield from pairs(s)
    yield from eights(s)


def wrap(s, x, y):
    p = s.glyph("充", 10847)[0]
    return remap(
        p,
        lambda a, b: (
            a + x - 580 if a < 700 else a - 5 if a > 850 else 720,
            y
            if b > 320 and y < 500
            else b + y - 383
            if b > 320
            else b - 78
            if b > 136
            else b - 10,
        ),
    )


def around(s):
    return [
        s.part("古", 11899, 43, 251, 419, 836),
        s.part("川", 16653, 44, -76, 226, 329, keep=(0,)),
        wrap(s, 273, 329),
    ]


def legs(s):
    yield s.finish(
        "𠒊",
        "兀に縦、上に二つの厶",
        s.part("兀", 10840, 44, -74, 959, 424),
        s.upright(463, 361, 831),
        s.part("厶", 11826, 96, 470, 432, 804),
        s.part("厶", 11826, 580, 470, 922, 799),
    )
    p = s.glyph("叟", 11889)
    p0 = s.glyph("川", 16653)[0]
    a = [
        *shift(p0[:2], 277, 23),
        curve((459, 164), (321, 29), (55, -59)),
        line(62, -78),
        curve((348, -7), (524, 110), (524, 466)),
    ] + shift(p0[5:], 277, 23)
    yield s.finish(
        "𠒍",
        "臼の左右を離し、中に払いと乙",
        fit([p[3]], 88, 303, 398, 828),
        fit([p[0]], 606, 289, 908, 797),
        a,
        s.part("乙", 9633, 486, -55, 966, 256),
    )
    yield s.finish(
        "𠒘",
        "克の右は刀に短い二点",
        *around(s),
        s.part("刀", 11138, 443, 70, 916, 806),
        *[
            s.part("丶", 9586, x, y, x + 243, y + 186)
            for x, y in ((477, 426), (412, 219))
        ],
    )
    p = s.glyph("叟", 11889)
    yield s.finish(
        "𠒞",
        "元の下に左右を離した臼と鉤",
        s.part("元", 10845, 45, 426, 961, 841),
        fit([p[3]], 109, -33, 456, 420),
        fit([p[0]], 586, 32, 887, 367),
        wrap(s, 490, 434),
    )
    yield s.finish(
        "𠒢",
        "元の中に兔",
        s.cross(67, 455, 717, 0.63),
        s.cross(39, 475, 460, 0.69),
        s.part("川", 16653, 42, -75, 244, 477, keep=(0,)),
        wrap(s, 299, 484),
        s.part("兔", 10870, 452, 88, 949, 828),
    )
    yield s.finish(
        "𠒨",
        "充の右に京",
        s.part("充", 10847, 53, 310, 455, 836, keep=(2,)),
        s.part("充", 10847, 36, -69, 245, 288, keep=(1,)),
        wrap(s, 283, 290),
        s.part("京", 9752, 452, 77, 952, 839),
    )
    a, _, c = s.glyph("兆", 10850)
    yield s.finish(
        "𠒮",
        "兆の右に昔",
        fit([a, c], 32, -79, 252, 827),
        wrap(s, 299, 832),
        s.part("乊", 9612, 359, 478, 504, 772, keep=(0,)),
        s.part("丶", 9586, 348, 223, 491, 429),
        s.part("昔", 20267, 512, 108, 947, 804),
    )
    yield s.finish(
        "𠒰",
        "兒の右に男",
        s.part("臼", 33186, 64, 273, 449, 832),
        s.part("川", 16653, 49, -78, 224, 341, keep=(0,)),
        wrap(s, 273, 329),
        s.part("男", 26964, 469, 110, 948, 822),
    )
    for c, k in [("𠒲", "戔"), ("𠓈", "魚"), ("𠓎", "敦"), ("𠓏", "詹")]:
        src = {"戔": 18541, "魚": 45488, "敦": 19966, "詹": 37757}
        yield s.finish(
            c, "克の右に" + k, *around(s), s.part(k, src[k], 439, 96, 950, 836)
        )
    yield s.finish(
        "𠓊",
        "光の右に單",
        s.upright(200, 416, 840),
        s.part("光", 10854, 50, 506, 151, 752, keep=(0,)),
        s.part("光", 10854, 297, 502, 419, 757, keep=(1,)),
        s.cross(39, 428, 407, 0.64),
        s.part("川", 16653, 45, -81, 221, 425, keep=(0,)),
        wrap(s, 268, 425),
        s.part("單", 12585, 456, 53, 944, 812),
    )


def enter(s, y, *span):
    return s.part(
        "入", 10898, span[0] if span else 46, y, span[1] if span else 958, 840
    )


def pairs(s):
    yield s.finish(
        "𠓥",
        "入の下は短い横と攴",
        enter(s, 506),
        s.cross(314, 674, 457, 0.53),
        s.part("攴", 19896, 58, -75, 935, 473),
    )
    yield s.finish(
        "𠓪",
        "三つの入の下に縦画",
        ink(enter(s, 514), 3, 7),
        s.upright(463, 335, 593),
        *[ink(s.part("入", 10898, x, 138, x + 443, 465), 6, 6) for x in (43, 515)],
        *[s.upright(x, -79, 207, 58) for x in (240, 708)],
    )
    yield s.finish(
        "𠓮", "入の下に靣", enter(s, 555), s.part("靣", 43572, 168, -62, 842, 528)
    )
    yield s.finish(
        "𠓱",
        "入の下に二つの幺、下に大",
        ink(enter(s, 558), 3, 7),
        *[ink(s.part("幺", 16889, x, 267, x + 359, 548), 7, 6) for x in (122, 522)],
        ink(s.part("大", 14054, 59, -72, 944, 233), 2, 6),
    )
    yield s.finish(
        "𠓳",
        "入と王の下に折れ、払いと縦",
        enter(s, 566),
        s.cross(317, 681, 562, 0.59),
        s.cross(253, 752, 459, 0.62),
        s.cross(52, 947, 351, 0.64),
        solid(469, 369, 529, 587),
        s.post(165, 80, 300, 57, True),
        solid(204, 271, 357, 300),
        solid(178, 116, 356, 145),
        s.part("川", 16653, 130, -74, 427, 337, keep=(0,)),
        s.post(549, -73, 301, 62, True),
        s.bend(575, 786, 75, 301),
        solid(595, 122, 834, 151),
    )
    yield s.finish(
        "𠓵",
        "入と大の間の左右に二組の人",
        enter(s, 502),
        s.part("大", 14054, 60, -79, 950, 626),
        *[
            fit(twins_part(s.glyph), x, y, x + 268, y + 135)
            for x in (93, 686)
            for y in (249, 124)
        ],
    )
    yield s.finish(
        "𠓸",
        "入に兓と木",
        enter(s, 587),
        s.part("兓", 10868, 109, 214, 889, 563),
        s.part("木", 20718, 52, -79, 959, 198),
    )
    yield s.finish(
        "𠓿",
        "入の下に非と匪",
        enter(s, 571),
        s.part("非", 43557, 124, 343, 910, 601),
        s.part("匪", 11609, 95, -65, 919, 339),
    )


def tail(s, bottom=123):
    return (
        s.cross(44, 953, bottom, 0.74),
        s.stroke("㇒", 48, -78, 428, bottom - 19),
        s.part("丶", 9586, 560, -71, 949, bottom - 13),
    )


def eights(s):
    yield s.finish("𠔀", "八に長い横を通す", s.part("八", 10910), s.cross(87, 902, 331))
    p = s.glyph("亡", 9732)[0]
    yield s.finish(
        "𠔄",
        "亡の頭を丷に替える",
        p[:16] + [line(191, 612), END],
        s.part("乊", 9612, 298, 635, 828, 826, keep=(0, 1)),
    )
    yield s.finish(
        "𠔆",
        "上の八と横折れ、次の横から左払い",
        s.part("八", 10910, 41, 419, 959, 836),
        s.bend(215, 702, 233, 430),
        solid(287, 274, 756, 303),
        s.part("川", 16653, 151, -79, 369, 298, keep=(0,)),
    )
    p = s.glyph("戶", 18594)[0]
    yield s.finish(
        "𠔇",
        "丿の上は二点、下は之の末筆",
        s.part("彡", 17356, 103, 621, 388, 828, keep=(0,)),
        s.part("丶", 9586, 663, 639, 947, 819),
        fit(
            [p[:6] + [curve((226, 175), (244, 287), (244, 416))] + p[16:]],
            286,
            108,
            728,
            684,
        ),
        last(s),
    )
    yield s.finish(
        "𠔐",
        "二の内に折れと二本の短い横、下に八",
        s.cross(62, 888, 733),
        s.cross(47, 941, 301),
        s.post(287, 311, 748),
        s.post(663, 311, 747),
        s.cross(335, 615, 603, 0.59),
        s.cross(340, 620, 470, 0.59),
        s.part("八", 10910, 41, -73, 955, 247),
    )
    yield s.finish(
        "𠔓",
        "田の中を縦三列、下に八",
        s.part("口", 11898, 168, 204, 835, 817),
        solid(364, 325, 425, 781),
        solid(557, 325, 617, 781),
        solid(212, 497, 785, 526),
        *tail(s),
    )
    p, *r = s.glyph("束", 20789)
    q = s.glyph("亅", 9693)[0]
    p = p[:9] + shift(q[1:8], -9, 0) + p[12:]
    yield s.finish(
        "𠔗",
        "八の下の束に鉤",
        s.part("彡", 17356, 128, 645, 391, 828, keep=(0,)),
        s.part("丶", 9586, 593, 658, 888, 832),
        fit([p, *r], 46, -81, 955, 729),
    )
    yield s.finish(
        "𠔙",
        "上の冂の中に日、下は八",
        flick(s, 430, 712),
        s.post(166, 211, 734, 62, True),
        s.bend(197, 761, 211, 739),
        s.part("日", 20195, 346, 252, 671, 668),
        *tail(s),
    )
    yield s.finish(
        "𠔛",
        "凵に口と又、下に八",
        s.part("凵", 11117, 129, 156, 867, 802),
        s.part("口", 11898, 316, 544, 712, 819),
        fit([small_cross(s)], 266, 287, 736, 465),
        s.cross(265, 724, 479, 0.49),
        *tail(s, 106),
    )
    yield s.finish(
        "𠔝",
        "廿に二つの交差、下に八",
        s.cross(53, 951, 690, 0.69),
        s.upright(158, 187, 826),
        s.upright(782, 186, 833),
        solid(185, 207, 812, 238),
        *[fit([small_cross(s)], x, 272, x + 228, 651) for x in (242, 518)],
        *tail(s, 130),
    )
    p = s.glyph("叟", 11889)
    yield s.finish(
        "𠔧",
        "十の下に左右の臼を置き八を敷く",
        s.upright(466, 161, 840),
        s.cross(55, 960, 719),
        fit([p[3]], 149, 240, 421, 686),
        fit([p[0]], 570, 232, 864, 671),
        *tail(s, 154),
    )
    p = s.glyph("兼", 10937)
    q = [start(66, 671)] + p[2][3:54] + [END]
    yield s.finish(
        "𠔨",
        "乆と、頭を二つの短い払いにした兼",
        s.part("乆", 9606, 24, -71, 351, 843),
        fit([q, p[1], *p[3:]], 357, -79, 962, 716),
        s.part("彡", 17356, 291, 694, 600, 844, keep=(0,)),
        s.part("彡", 17356, 613, 680, 923, 840, keep=(0,)),
    )
    yield s.finish(
        "𠔬",
        "天と十の下を且と八に",
        s.part("天", 14057, 39, 473, 957, 843),
        s.upright(467, 363, 544),
        s.cross(351, 646, 436, 0.42),
        s.part("且", 9541, 55, 133, 947, 411),
        s.stroke("㇒", 46, -75, 432, 103),
        s.part("丶", 9586, 558, -76, 946, 106),
    )


def last(s):
    p = s.glyph("之", 9613)[0]
    return fit([[start(264, 113)] + p[6:20] + [END]], 64, -70, 968, 289)
