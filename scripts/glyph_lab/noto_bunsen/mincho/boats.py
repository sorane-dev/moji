"""Mortar, tongue, boat and colour radicals."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .bowstrings import grip
from .canes import angle
from .canopies import roof
from .chambers import paired
from .compact import cell
from .crossed_hands import again
from .forests import work
from .fragments import fit, solid
from .granaries import rice
from .lips import drop
from .mouths import mouth
from .outstretched import branches
from .partners import people
from .roots import tail
from .singles import Drawing, ink
from .sprouts import shelter
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from flanks(s)
    yield from repeated(s)
    yield from groups(s)
    yield from strokes(s)
    yield from ribs(s)
    yield from uprights(s)
    yield from stacks(s)
    yield from more(s)
    yield from colours(s)
    yield from tips(s)


def flanks(s):
    yield s.finish(
        "𦦭",
        "両側に二段ずつの臼、人の下に亡",
        *[
            fit([p], x, b, x + 224, b + 222)
            for b in (345, 597)
            for x, p in zip((103, 688), s.glyph("𦥑", 60853))
        ],
        ink(s.stroke("㇓", 60, 217, 548, 842), 5, 4),
        ink(s.stroke("㇏", 465, 216, 954, 456), 8, 5),
        s.part("亡", 9732, 77, -65, 923, 248),
    )
    p = s.glyph("𦈢", 60784)[0]
    yield s.finish(
        "𦦯",
        "學の上部と缶の下を正に",
        s.part("學", 15403, 44, 347, 959, 836, keep=(0, 1, 2)),
        fit([p[:1] + [line(213, -33)] + p[4:]], 84, -73, 937, 411),
    )
    p = s.glyph("与", 9527)[0]
    yield s.finish(
        "𦦲",
        "臼の間に与の上部、下に臼と一八",
        *grip(s, 123, 902, 517, 825),
        ink(fit([p[:6] + p[8:17] + p[21:]], 365, 517, 653, 847), 8, 5),
        s.part("臼", 33186, 135, 239, 895, 506),
        *tail(s, 169),
    )
    yield s.finish(
        "𦦶",
        "臼の間に古、下に臣と左右の払い",
        *grip(s, 101, 909, 426, 809),
        s.part("古", 11899, 328, 459, 680, 839),
        *[ink(s.stroke("㇒", 54, y, 337, y + 221), 11, 5) for y in (-50, 129)],
        s.part("臣", 33137, 355, -73, 700, 408),
        *[drop(s, 720, y, 937, y + 214) for y in (-33, 160)],
    )


def repeated(s):
    yield s.finish(
        "𦦺",
        "春の上と臼の両側、下に壽の中と口",
        s.part("𡗗", 59767, 46, 482, 957, 842),
        *[
            fit([p], x, 429, x + 177, 588)
            for x, p in zip((263, 570), s.glyph("𦥑", 60853))
        ],
        solid(289, 444, 683, 463),
        s.bend(80, 774, 226, 375, 53),
        s.cross(231, 685, 292, 0.31),
        solid(464, 238, 520, 313),
        solid(116, 237, 807, 258),
        s.post(112, 89, 248, 56, True),
        s.part("壽", 13981, 227, 135, 735, 236, keep=(2,)),
        mouth(s, 163, -72, 504, 79),
        remap(
            s.stroke("㇆", 273, -69, 915, 133), lambda x, y: (128 if x < 340 else x, y)
        ),
    )
    yield s.finish(
        "𦦼",
        "臼の間に米と冖、宀の下に八、人、夕",
        *grip(s, 141, 892, 570, 823),
        ink(rice(s, 352, 598, 658, 835), 4, 4),
        veil(s, 51, 476, 951, 599),
        roof(s, 351, 515),
        ink(s.stroke("㇒", 131, 248, 365, 405), 6, 5),
        drop(s, 599, 244, 870, 384),
        shelter(s, 120, 358),
        ink(s.part("夕", 14028, 128, -76, 802, 186), 5, 4),
    )
    yield s.finish(
        "𦧁",
        "臼の間に同、冖に夕と又、下に奉",
        *grip(s, 137, 889, 543, 822),
        s.part("同", 11947, 359, 554, 653, 827),
        veil(s, 50, 470, 949, 581),
        ink(s.part("夕", 14028, 111, 287, 489, 528), 5, 4),
        again(s, 540, 294, 902, 464),
        s.part("奉", 14101, 54, -77, 947, 346),
    )
    yield s.finish(
        "𦧂",
        "二段の臼、囟を二段、下に大",
        *[
            v
            for b in (246, 545)
            for v in (
                *grip(s, 122, 885, b, b + 279),
                s.part("囟", 13127, 339, b + 28, 673, b + 303),
            )
        ],
        branches(s, t=245),
    )


def rake(s, x, b, r, t):
    m = (b + t) // 2
    n = (x + r) // 2
    return [
        s.post(x + 34, m + 23, t - 27, 49, True),
        s.post(r - 74, m + 20, t - 32, 49, True),
        s.post(n - 67, m + 123, t - 6, 45),
        s.post(n + 18, m + 128, t - 5, 45),
        *[
            v
            for y in (m + 33, m + 86, m + 135)
            for v in (
                s.cross(x + 54, n - 12, y, 0.27),
                solid(n + 28, y, r - 48, y + 23),
            )
        ],
        s.part("开", 17160, x, b, r, m + 8),
    ]


def shift_pair(pair, dy):
    return [shift(z, 0, dy) for z in ink(pair, 3, 7)]


def triple(s, x, b, r, t):
    p = s.glyph("興", 33206)
    q = p[3]
    p = [*p[:3], q[:11] + shift(q[11:13], 24, 0) + q[13:], *p[4:]]
    bar, dot1, dot2, q, _, _, window, left = fit(p, x, b, r, t)
    # In all three instances the bar and the mouth share the left vertical
    # of 同, so the space on their right can remain open at this size.
    if x == 103:
        bar = fit([bar], 366, 682, 560, 733)[0]
        mouth = cell(s, 360, 550, 540, 626, stem=42)
        dy = -12
    else:
        bar = fit([bar], x + 138, 258, x + 257, 303)[0]
        mouth = cell(s, x + 129, 95, x + 241, 203, stem=35)
        dy = -20
    return [q, window, left, bar, *shift_pair([dot1, dot2], dy), mouth[1], mouth[2]]


def groups(s):
    yield s.finish(
        "𦧄",
        "圥の間と下の両側に向き合う三横と开",
        *[s.part("圥", 13240, x, 443, x + 255, 833) for x in (36, 703)],
        *[
            v
            for a in ((306, 430, 695, 810), (49, -72, 494, 384), (506, -72, 959, 385))
            for v in rake(s, *a)
        ],
    )
    yield s.finish(
        "𦧅",
        "興を三つ品字形に重ねる",
        triple(s, 103, 394, 961, 824),
        *[triple(s, x, -82, x + 468, 355) for x in (39, 505)],
    )
    p = s.glyph("㐁", 2446)
    yield s.finish(
        "𦧖",
        "舌に㐁、上に長横、次を短く折る",
        s.part("刮", 11202, 40, -74, 415, 837, keep=(2, 3)),
        s.cross(435, 948, 765, 0.58),
        fit(
            [
                p[0],
                p[1][:13]
                + [line(520, 717)]
                + shift(p[1][14:17], -322, 0)
                + [line(201, 746), line(209, 717)]
                + p[1][19:],
            ],
            449,
            -72,
            944,
            690,
        ),
    )
    yield s.finish(
        "𦨃",
        "匚の中に火を二つ、舛、右は屮と土",
        s.part("䑞", 6950, 25, -71, 587, 809),
        s.part("屮", 15869, 566, 366, 935, 833),
        s.part("土", 13234, 581, -44, 972, 373),
    )
    yield s.finish(
        "𦨄",
        "䑞の右に山と王",
        s.part("䑞", 6950, 25, -71, 587, 811),
        s.part("山", 15875, 609, 452, 946, 837),
        s.part("王", 26218, 593, -43, 972, 432),
    )


def strokes(s):
    yield s.finish(
        "𦨅",
        "大の両側に廿、林の下に舛",
        s.cross(90, 934, 737, 0.56),
        ink(s.stroke("㇓", 54, 480, 535, 839), 7, 6),
        ink(s.stroke("㇏", 475, 471, 961, 756), 7, 6),
        *[s.part("廿", 17159, x, 584, x + 276, 714) for x in (67, 682)],
        s.part("林", 20875, 40, 249, 957, 468),
        s.part("舛", 33241, 47, -78, 952, 238),
    )
    yield s.finish(
        "𦨆",
        "北の下に穴と瓦、右に粦",
        s.part("北", 11571, 51, 551, 514, 831),
        s.part("穵", 29265, 46, 246, 496, 535, keep=(0,)),
        s.part("瓦", 26794, 41, -67, 497, 227),
        s.part("粦", 30474, 515, -76, 973, 826),
    )
    yield s.finish(
        "𦨊",
        "舟偏に撇と乚",
        boat(s, 466),
        ink(s.stroke("㇒", 450, 495, 865, 837), 9, 5),
        s.part("乚", 9634, 611, -40, 957, 616),
    )
    a, p, b = s.glyph("月", 20657)
    yield s.finish(
        "𦨸",
        "舟偏に撇と月を貫く縦と横二本",
        boat(s, 414),
        fit([p[:5] + b[3:4] + a[3:4] + [line(708, 731)] + p[6:]], 387, -77, 908, 742),
        flick(s, 664, 690),
        s.upright(611, 14, 682, 57),
        s.cross(410, 962, 290, 0.48),
        s.cross(413, 957, 506, 0.48),
    )


def boat(s, r=430):
    return s.part("舸", 33313, 35, -76, r, 838, keep=(0, 1, 5, 6))


def upriver(s, t):
    return s.part("歬", 22587, 46, -75, 958, t, keep=(0, 1, 2, 3))


def ribs(s):
    yield s.finish(
        "𦨺",
        "永に舟、舟の側から下に折れる",
        ink(s.part("永", 22931, 46, -77, 433, 806), 6, 3),
        *angle(s, 469, -16, 957, 821),
        s.part("舟", 33254, 544, 54, 950, 843),
    )
    p, a, b = s.glyph("吳", 12008)
    yield s.finish(
        "𦨼",
        "舟の右に吳、下の大は横から起こす",
        boat(s, 428),
        fit([[start(458, 229)] + p[3:33] + [END], a, b], 384, -75, 957, 829),
    )
    yield s.finish(
        "𦩄",
        "舟の右に土、乚と土",
        boat(s, 415),
        *[s.upright(x, b, 804, 55) for x, b in ((486, 129), (808, 198))],
        s.cross(422, 648, 528, 0.45),
        s.cross(721, 953, 523, 0.45),
        s.stroke("㇀", 413, 83, 623, 260),
        s.cross(723, 920, 185, 0.4),
        s.part("乚", 9634, 650, -52, 967, 836),
    )

    yield s.finish(
        "𦩦",
        "舟の右に聿、左下に撇三つ",
        boat(s, 395),
        fit(
            [
                remap(p, lambda x, y: (x, y + 69 if y > 200 else y))
                for p in s.glyph("肀", 32381)
            ],
            409,
            -77,
            967,
            835,
        ),
        s.cross(415, 962, 310, 0.48),
        *[ink(s.stroke("㇒", 399, y, 619, y + 127), 8, 6) for y in (-74, 40, 167)],
    )


def uprights(s):
    yield s.finish(
        "𦩧",
        "子を三つ、下に舟",
        *[s.part("子", 15340, x, 460, x + 286, 818) for x in (43, 341, 636)],
        upriver(s, 443),
    )
    yield s.finish(
        "𦪮",
        "舟に人四つ、丆と工",
        boat(s, 386),
        *[people(s, x, y, x + 249, y + 213) for y in (390, 608) for x in (403, 683)],
        s.cross(373, 950, 313, 0.52),
        ink(s.stroke("㇒", 357, -55, 618, 334), 6, 4),
        *work(s, 467, -22, 953, 198),
    )
    yield s.finish(
        "𦪱",
        "臣と妻の下に舟",
        s.part("臣", 33137, 93, 446, 456, 831),
        s.part("妻", 14358, 454, 439, 956, 840),
        upriver(s, 422),
    )
    p, a, b = s.glyph("肅", 32388)
    p = remap(p, lambda x, y: (x, int(y * 0.88 - 15) if y < 460 else y + 18))
    yield s.finish(
        "𦪲",
        "舟の右に肅、上から八を重ねる",
        boat(s, 368),
        fit([p, shift(a, 0, 18), shift(b, 0, 18)], 344, -72, 957, 842),
        ink(s.stroke("㇒", 383, 371, 656, 526), 8, 4),
        ink(s.stroke("㇏", 651, 360, 960, 515), 7, 4),
    )


def paired_fire(s):
    return [
        boat(s, 363),
        ink(s.part("火", 24711, 381, 602, 941, 841), 7, 6),
        ink(s.part("夕", 14028, 372, 319, 654, 594), 5, 4),
        again(s, 678, 330, 963, 566),
    ]


def stacks(s):
    yield s.finish(
        "𦫁",
        "舟の右に火と夕、又、下に言",
        *paired_fire(s),
        s.part("言", 37503, 406, -77, 934, 315),
    )
    yield s.finish(
        "𦫂",
        "舟の右に火と夕、又、下に貝",
        *paired_fire(s),
        s.part("貝", 38774, 393, -78, 947, 315),
    )


def more(s):
    yield s.finish(
        "𦫓",
        "色の乚を延ばし夕を収める",
        *colour(s),
        s.part("夕", 14028, 551, 75, 966, 807),
    )
    yield s.finish(
        "𦫖",
        "色の乚を延ばし白を収める",
        *colour(s),
        s.part("白", 27572, 570, 146, 939, 840),
    )


def colour(s):
    a, p, b, c = s.part("色", 33459, 32, -50, 590, 827)
    return [a, p[:6] + shift(p[6:13], 372, 0) + p[13:], b, c]


def colours(s):
    yield s.finish(
        "𦫤",
        "色の乚を延ばし頁を収める",
        *colour(s),
        s.part("頁", 43856, 507, 81, 950, 808),
    )
    yield s.finish(
        "𦫳",
        "向き合う縦を外へ横で結び、下に縦",
        s.upright(298, 533, 838),
        s.upright(597, 537, 829),
        solid(50, 654, 318, 683),
        s.cross(618, 953, 655, 0.55),
        s.upright(459, -77, 537),
    )
    yield s.finish(
        "𦫹",
        "屮に横、右の縦画をまっすぐに",
        s.part("屮", 15869, 87, -72, 459, 832),
        s.cross(43, 489, 135, 0.54),
        s.part("山", 15875, 554, 342, 922, 701),
        s.upright(704, -77, 835),
        s.cross(519, 973, 151, 0.54),
    )


def tips(s):
    p = s.glyph("才", 18642)[0]
    yield s.finish(
        "𦬁",
        "離した草冠の下に才、縦のはねを除く",
        *paired(s, 58, 948, 614, 837),
        fit(
            [
                p[:9]
                + [
                    line(506, -72),
                    line(515, -72),
                    curve((542, -72), (571, -58), (573, -52)),
                ]
                + p[16:]
            ],
            68,
            -76,
            919,
            641,
        ),
    )
    yield s.finish(
        "𦬗",
        "離した草冠の下に戈",
        *paired(s, 55, 952, 618, 836),
        s.part("戈", 18525, 69, -79, 942, 603),
    )
