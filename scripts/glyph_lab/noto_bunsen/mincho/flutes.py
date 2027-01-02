"""Turtle enclosures, pipes and timber."""

from .alternates import curve, line, remap, shift, start, window
from .arches import pair
from .fragments import fit, solid
from .leaves import leaf
from .mansions import tiger
from .moonlight import moon, wood
from .platters import surround
from .singles import Drawing, ink
from .trails import move


def turtle(s, wide=530, b=-69, t=839):
    ps = s.part("龜", 47400, 40, b, wide, t)
    ps[1] = ps[1][:89] + shift(ps[1][89:96], 959 - wide, 0) + ps[1][96:]
    left, right = [points[0][0] for op, points in ps[2][:2]]
    (ps[0],) = ink(fit([ps[0]], left + 12, 152, right - 12, 334), 2, 0)
    ps[1] = ink([ps[1]], 3, 0)[0]
    return ps


def frame(s, t=839):
    _, p, _, _, _, _, g, h = s.glyph("龜", 47400)
    outer = p[:1] + [line(455, 513)] + p[17:42] + [line(395, 401)] + p[43:]
    return fit([outer, g, h, window(455, 543, 778, 643)], 35, -69, 962, t)


from .prods import knock
from .towns import slope


def side(s):
    a, p, c = s.glyph("冄", 10948)
    q = (
        p[:9]
        + [
            curve((201, 142), (156, 31), (5, -65)),
            line(24, -78),
            curve((217, -12), (268, 116), (272, 277)),
        ]
        + p[13:]
    )
    return ink(fit([a, q, c], 33, -78, 376, 817), 3, 0)


def lower_shell(s, y):
    group = s.part("龜", 47400, 62, -69, 966, y)
    box = group[2]
    l, r = [points[0][0] for op, points in box[:2]]
    b, t = sorted(points[0][1] for op, points in box[1:3])
    (group[0],) = fit([group[0]], l + 22, b + 9, r - 21, t - 9)
    return group


def reptiles(s):
    yield s.finish("𪚮", "冄と龜", side(s), s.part("龜", 47400, 390, -59, 972, 836))
    yield s.finish(
        "𪚳",
        "龜の曲がりの上に冄",
        turtle(s, 555),
        s.part("冄", 10948, 557, 43, 971, 808),
    )
    inner, outer = s.part("勾", 11531, 42, 566, 966, 838)
    inner = ink([inner], 1, 5)[0]
    inner[3:5] = shift(inner[3:5], 6, -16)
    yield s.finish(
        "𪚵",
        "勾を龜の上に置き、厶の折れを立てる",
        inner,
        ink([outer], 0, 5),
        lower_shell(s, 542),
    )
    hook, box, hole = s.part("句", 11900, 499, 64, 959, 841)
    hook[4:5] = shift(hook[4:5], -16, 0)
    hook[5:7] = shift(hook[5:7], -26, 0)
    hook[14:15] = shift(hook[14:15], -8, 0)
    hook[15:16] = shift(hook[15:16], -14, 0)
    yield s.finish(
        "𪚶",
        "龜の曲がりの上に句",
        turtle(s, 528),
        ink([hook], 7, 2),
        fit([box, hole], 602, 183, 817, 552),
    )
    yield s.finish(
        "𪚺", "龜の右下に丘", frame(s), s.part("丘", 9548, 505, 86, 878, 458)
    )
    a, center, c = s.part("央", 14065, 53, 549, 960, 835)
    center[23:26] = shift(center[23:26], 39, 0)
    center[5] = curve((372, 631), (251, 594), (54, 549))
    center[6] = line(64, 532)
    center[7] = curve((364, 567), (463, 616), (504, 657))
    center[9] = curve((604, 600), (723, 565), (890, 530))
    center[12] = curve((810, 590), (667, 613), (544, 663))
    yield s.finish(
        "𪚻",
        "央と龜",
        ink([a, center, c], 0, 6),
        lower_shell(s, 528),
    )
    (grain,) = s.part("禾", 28945, 41, 559, 969, 834)
    grain[3:5] = shift(grain[3:5], 0, -19)
    grain[11:14] = shift(grain[11:14], 0, -16)
    yield s.finish(
        "𪚼",
        "禾の右を払い、龜を下に置く",
        ink([grain], 0, 9),
        lower_shell(s, 533),
    )
    yield s.finish(
        "𪚽",
        "龜の右は冬、下の点は右上がり",
        turtle(s, 586),
        ink(s.part("冬", 11004, 612, 218, 963, 825, keep=(0, 2, 3)), 7, 3),
        slope(s, 616, 60, 938, 204),
    )
    yield s.finish(
        "𪚾", "龜の右下に貝", frame(s), s.part("貝", 38774, 506, 38, 906, 450)
    )
    yield s.finish(
        "𪚿", "龜の右下に車", frame(s), s.part("車", 39684, 480, 39, 918, 485)
    )
    # 𪛀 has 百 and a separate right stem, with a short gap above the base.
    _, p, _, _, _, _, g, h = s.glyph("龜", 47400)
    lower = [
        start(455, 25),
        line(455, 513),
        line(542, 513),
        *p[3:6],
        line(600, 513),
        *p[17:42],
        line(395, 401),
        *p[43:],
    ]
    tail = fit([lower, g, h, window(455, 543, 778, 643)], 32, -73, 967, 494)

    left, dot, roof, cross = s.part("交", 9738, 35, 496, 483, 835)
    cross[0:2] = shift(cross[0:2], 18, -34)
    cross[14:15] = shift(cross[14:15], 18, -34)
    cross[10:13] = shift(cross[10:13], -10, -10)
    yield s.finish(
        "𪛀",
        "交と几の下に龜と百。中央を空け、右の縦画の下を離す",
        ink([shift(left, 0, -8), shift(dot, 4, -8), roof, cross], 1, 4),
        ink(s.part("几", 11093, 509, 499, 951, 816), 1, 6),
        tail,
        ink(s.part("百", 27573, 623, 15, 922, 251), 9, 5),
    )
    yield s.finish(
        "𪛃", "龜の右下に區", frame(s), s.part("區", 11658, 489, 78, 905, 460)
    )


def flutes(s):
    ps = s.part("龠", 47409, 54, -72, 944, 472)
    ps[0] = shift(ps[0], 0, -8)
    return ps


def flute(s):
    yield s.finish(
        "𪛍",
        "龠に虍と丁",
        s.part("龠", 47409, 30, -77, 444, 840),
        *tiger(s, 446, 964, 830, 339),
        s.part("丁", 9512, 574, -76, 959, 322),
    )
    yield s.finish(
        "𪛑",
        "火に彡と儿、その下に龠",
        s.part("火", 24711, 36, 458, 425, 832),
        ink(s.part("彡", 17356, 474, 625, 913, 836), 8, 4),
        s.stroke("㇒", 481, 492, 659, 604),
        s.stroke("㇟", 698, 487, 953, 614),
        flutes(s),
    )
    yield s.finish(
        "𪞵",
        "外側に風の構え、中に雪",
        s.part("𠘨", 59511, 50, -75, 962, 825),
        s.part("雪", 43277, 257, -28, 726, 690),
    )
    yield s.finish(
        "𪠈",
        "厂の中に口を二つ、下の口を折れが貫く",
        s.part("厂", 11750, 37, -77, 958, 824),
        s.part("口", 11898, 286, 354, 858, 673),
        s.part("口", 11898, 248, 38, 903, 340),
        s.stroke("㇟", 527, -65, 971, 631),
    )
    yield s.finish(
        "𪡅",
        "王に二つの口",
        s.cross(48, 969, -11, 0.7),
        s.cross(63, 960, 739, 0.7),
        s.cross(138, 862, 171, 0.61),
        solid(466, -5, 530, 751),
        *pair(s, 108, 278, 916, 641, 87),
    )
    yield s.finish(
        "𪧟", "宓と用", s.part("宓", 15459, 36, 406, 958, 837), upright_use(s)
    )
    yield s.finish(
        "𪯙",
        "啻に攵",
        s.part("啻", 12487, 36, -64, 563, 774),
        s.cross(55, 566, 756, 0.51),
        knock(s, 508),
    )
    yield s.finish(
        "𪨡",
        "尸と報の下に足",
        awning(s),
        news(s),
        s.part("足", 39197, 167, -75, 951, 227),
    )
    yield s.finish(
        "𪱶", "井の中に木", wells(s), s.part("木", 20718, 340, 229, 638, 559)
    )


def upright_use(s):
    _a, b, p, c, d = s.glyph("用", 26943)
    q = (
        p[:1]
        + [
            line(168, -71),
            line(179, -71),
            curve((210, -71), (234, -58), (234, -49)),
            line(234, 263),
        ]
        + p[5:]
    )
    return fit([window(234, 293, 472, 503), b, q, c, d], 194, -78, 846, 388)


def news(s):
    ps = s.part("報", 13640, 235, 239, 952, 569)
    ps[0] = shift(ps[0], 0, 11)
    return ps


def awning(s):
    a, p = s.glyph("尸", 15778)
    return [
        remap(q, lambda x, y: (x, round(621 + (y - 487) * 0.64) if y > 400 else y))
        for q in (a, p)
    ]


def wells(s):
    def adjust(x, y):
        x = x - 66 if 280 < x < 440 else x + 64 if 590 < x < 740 else x
        return x, y - 135 if 283 < y < 429 else y + 29 if 500 < y < 705 else y

    return [remap(p, adjust) for p in s.glyph("井", 9713)]


def water(s):
    a, p, b = s.glyph("氺", 22934)
    return fit(
        [
            a,
            p[:7]
            + [line(467, 53), line(478, 53), curve((507, 53), (530, 67), (530, 76))]
            + p[14:],
            b,
        ],
        394,
        57,
        959,
        405,
    )


def timber(s):
    yield s.finish(
        "𪳢",
        "木と山、下に二と氺と一",
        wood(s, 362),
        s.part("山", 15875, 443, 616, 886, 837),
        s.cross(416, 920, 504, 0.53),
        s.cross(376, 970, 387, 0.58),
        water(s),
        s.cross(381, 970, -26, 0.58),
    )
    yield s.finish(
        "𪳱",
        "木の横に中を三つ",
        wood(s, 344),
        s.part("中", 9573, 383, 396, 939, 842),
        *[s.part("中", 9573, x, -77, x + 278, 396) for x in (383, 686)],
    )
    for ch, c, cid in (("𪴐", "雪", 43277), ("𪴠", "需", 43327)):
        yield s.finish(
            ch,
            f"木と二点のしんにょうの中に{c}",
            wood(s, 307),
            fit(move(s), 321, -66, 964, 811),
            s.part(c, cid, 502, 64, 958, 817),
        )
    yield s.finish(
        "𪴡",
        "木と𠂉、旲と亰",
        wood(s, 270),
        ink(s.stroke("㇒", 247, 572, 407, 839), 7, 5),
        s.cross(353, 568, 684, 0.39),
        s.part("旲", 20209, 311, -70, 582, 616),
        s.part("亰", 9761, 615, -79, 960, 830),
    )
    yield s.finish(
        "𫆷",
        "月と文、下は示と弓",
        moon(s, r=332),
        s.part("文", 20020, 344, 404, 960, 837),
        s.part("示", 28686, 352, -76, 635, 388),
        s.part("弓", 17194, 635, -77, 939, 397),
    )
    yield s.finish(
        "𫈂",
        "分けた草冠、冂の中に禾",
        *leaf(s, 620),
        *surround(s, -76, 583, 130, 906),
        s.part("禾", 28945, 209, -31, 774, 467),
    )
    yield s.finish(
        "𫉠",
        "分けた草冠、𠔉と耳",
        *leaf(s, 637),
        s.part("𠔉", 59491, 40, 234, 957, 638),
        s.part("耳", 32218, 133, -76, 926, 244),
    )


def draw(original):
    s = Drawing(original)
    yield from reptiles(s)
    yield from flute(s)
    yield from timber(s)
