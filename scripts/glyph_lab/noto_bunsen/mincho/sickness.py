"""Fields in groups of four and the shelter of 疒."""

from .alternates import END, curve, line, shift, start
from .cattle import returning
from .claws import claws
from .compact import lattice
from .crossed_hands import again, mu
from .effort import horn
from .farms import plot
from .fragments import fit, solid
from .groves import grove
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .outstretched import branches, broad
from .partners import net, people
from .prods import tap
from .roots import wrap
from .singles import Drawing, collect, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from boats(s)
    yield from corners(s)
    yield from enclosures(s)
    yield from under(s)
    yield from early(s)
    yield from strokes(s)
    yield from middle(s)
    yield from thickets(s)
    yield from crossings(s)
    yield from last(s)


def boats(s):
    yield s.finish(
        "𤳮",
        "舟、右の火と二つの手の下を田",
        s.part("船", 33316, 42, -79, 435, 838, keep=(2, 3, 6, 7)),
        ink(s.part("火", 24711, 428, 557, 966, 833), 4, 6),
        *hands(s),
        plot(s, 502, -76, 901, 253),
    )
    yield s.finish(
        "𤳶", "田と縦を挟む四人、下は左", plot(s, 42, 47, 334, 761), *left(s, 364, 839)
    )
    yield s.finish(
        "𤴄",
        "上下に田を二つずつ、中央を大とする",
        *four(s, 520, 226),
        ink(broad(s, 256, 49, 964, 502), 3, 4),
    )
    yield s.finish(
        "𤴋", "左上に爫、冖と厶、寸、右に東と田", *column(s, False), *east(s)
    )


def hands(s):
    return [
        s.upright(469, 300, 515, 50),
        s.stroke("㇀", 429, 305, 631, 393),
        s.stroke("㇓", 441, 243, 650, 533),
        again(s, 651, 268, 938, 524),
    ]


def left(s, x, t):
    m = (x + 952) // 2
    w = m - x - 62
    b = (t - 70) // 2
    h = (t - 142 - b) // 2 - 10
    return [
        cap(s, x, 912, t),
        solid(m - 24, b - 71, m + 38, t - 68),
        *[people(s, a, y, a + w, y + h) for a in (x, m + 61) for y in (b, b + h + 22)],
        s.part("左", 16668, x - 18, -74, 966, b + 16),
    ]


def four(s, b, t):
    return [
        plot(s, x, y, x + 373, z) for x in (89, 541) for y, z in ((b, 814), (-70, t))
    ]


def column(s, bars):
    return [
        claws(s, 682, 840, 55, 511),
        s.bend(101, 404, 541, 627, 56),
        solid(118, 561, 434, 588),
        *(
            [s.part("冊", 10955, 44, 242, 506, 520)]
            if bars
            else [veil(s, 47, 321, 511, 505), mu(s, 101, 224, 465, 410)]
        ),
        s.part("寸", 15671, 50, -76, 473, 229),
    ]


def east(s):
    return [s.part("東", 20812, 497, 260, 968, 840), plot(s, 553, -77, 926, 231)]


def corners(s):
    yield s.finish(
        "𤴌",
        "田を四隅に置いて中央に辰",
        *four(s, 576, 152),
        s.part("辰", 40038, 72, 171, 966, 557),
    )
    yield s.finish("𤴎", "爫、折れ、冊と寸、右に東と田", *column(s, True), *east(s))
    yield s.finish(
        "𤴐",
        "田を四隅、中央を二つの回",
        *four(s, 548, 207),
        *[s.part("回", 13126, x, 224, x + 380, 539) for x in (87, 536)],
    )
    p, a, b = s.glyph("囘", 13117)
    p = [
        *p[:6],
        line(825, -45),
        line(839, -45),
        curve((873, -45), (890, -37), (890, -20)),
        *p[13:],
    ]
    yield s.finish(
        "𤴒",
        "田を四隅に置く。中央の囘の右下は鉤を付けず、鳥の下は四点",
        *four(s, 609, 163),
        fit([p, a, b], 82, 209, 465, 582),
        ink(s.part("鳥", 46081, 472, 191, 956, 595), 2, 2),
    )


def enclosures(s):
    p, h, a = s.glyph("疌", 27092)
    yield s.finish(
        "𤴗",
        "屮の下に疌の下半分",
        s.part("屮", 15869, 136, 527, 875, 835),
        fit(
            [p[:32] + [line(534, 726), line(468, 740)] + p[45:], h, a],
            40,
            -78,
            957,
            612,
        ),
    )
    yield s.finish(
        "𤴞",
        "士と罒、厶の下に是の脚",
        ink(s.part("士", 13958, 62, 628, 934, 835), 2, 3),
        *net(s, 111, 417, 870, 607),
        mu(s, 76, 284, 916, 464),
        s.part("是", 20306, 49, -77, 958, 349, keep=(3,)),
    )
    yield s.finish(
        "𤴴",
        "やまいだれの中を二つの払いと縦曲げにする",
        sick(s),
        ink(s.stroke("㇓", 388, 222, 578, 626), 8, 5),
        s.stroke("㇀", 329, 218, 753, 326),
        ink(s.stroke("㇒", 223, -74, 795, 597), 6, 5),
        fit([wrap(s, 566, 398)], 674, -57, 960, 312),
    )


def sick(s):
    return s.part("病", 27190, 34, -78, 962, 836, keep=(0, 2))


def under(s):
    yield s.finish(
        "𤵇",
        "やまいだれと分",
        sick(s),
        s.part("八", 10910, 292, 353, 967, 614),
        s.part("刀", 11138, 310, -72, 863, 333),
    )
    yield s.finish(
        "𤵞",
        "やまいだれ、人と土",
        sick(s),
        shelter(s, 339, 616, 279, 951),
        s.part("土", 13234, 342, -48, 938, 394),
    )
    yield s.finish(
        "𤵧",
        "やまいだれ、内に尸と又",
        sick(s),
        s.part("尸", 15778, 241, -75, 915, 620),
        again(s, 412, -75, 961, 289),
    )
    yield s.finish(
        "𤵵", "やまいだれ、申の左縦を開き下を左右に払う", sick(s), *open_box(s)
    )


def open_box(s):
    p = s.glyph("更", 20617)[0]
    m = p[10:23]
    base = (
        [start(472, 803), line(472, 395)]
        + m
        + [
            line(537, 611),
            line(537, 763),
            curve((560, 767), (574, 776), (581, 790)),
            END,
        ]
    )
    return [
        fit([base], 244, -77, 953, 609),
        s.bend(338, 813, 208, 503, 56),
        s.cross(308, 949, 369, 0.57),
        solid(336, 234, 835, 263),
    ]


def early(s):
    yield s.finish(
        "𤵷",
        "やまいだれ、内に横画と縦を通した尸と又",
        sick(s),
        s.part("尸", 15778, 253, -76, 949, 609),
        solid(609, 343, 669, 568),
        again(s, 422, -73, 963, 282),
    )
    yield s.finish(
        "𤶉",
        "やまいだれに申と点",
        sick(s),
        s.part("申", 26960, 360, -77, 911, 627),
        drop(s, 701, -36, 868, 122),
    )
    yield s.finish(
        "𤸕",
        "やまいだれに二点のしんにょう。止の左の縦画は下に突き出す",
        sick(s),
        s.part("辶", 40053, 286, -76, 969, 613),
        cap(s, 509, 911, 623),
        s.upright(707, 105, 559, 60),
        s.upright(515, 50, 339, 54),
        s.cross(489, 949, 394, 0.55),
        s.cross(732, 921, 232, 0.54),
        s.cross(544, 956, 105, 0.52),
    )


def strokes(s):
    yield s.finish(
        "𤸿",
        "やまいだれに出、又と横折れと縦曲げ",
        sick(s),
        s.part("出", 11127, 353, 331, 923, 625),
        *reach(s),
        fit([wrap(s, 562, 343)], 723, 93, 963, 290),
    )
    yield s.finish(
        "𤹲",
        "やまいだれと共の払い、下に田",
        sick(s),
        s.part("共", 10923, 284, 360, 946, 638, keep=(2, 3)),
        ink(s.stroke("㇒", 264, 154, 526, 384), 6, 4),
        ink(s.stroke("㇏", 687, 183, 971, 381), 6, 3),
        plot(s, 390, -75, 830, 273),
    )
    yield s.finish(
        "𤹶",
        "やまいだれの内に雨と大",
        sick(s),
        s.part("雨", 43272, 312, 235, 937, 614),
        branches(s, 259, -71, 972, 252),
    )
    yield s.finish(
        "𤹹",
        "やまいだれに免の上部と支",
        sick(s),
        horn(s, 292, 416, 737, 635),
        mouth(s, 341, 301, 893, 467),
        *[solid(x, 327, x + 47, 447) for x in (516, 694)],
        s.part("支", 19889, 269, -77, 958, 302),
    )


def reach(s):
    a, p = s.part("及", 11860, 266, -78, 759, 314)
    p[10:14] = [
        curve((652, -37), (756, -60), (912, -60)),
        curve((918, -25), (937, -14), (961, -11)),
        line(964, 3),
        curve((718, -8), (641, 4), (581, 35)),
    ]
    return [a, p]


def middle(s):
    yield s.finish("𤺜", "やまいだれと二つの工、口と鉤", sick(s), *bridge(s))
    yield s.finish(
        "𤺝",
        "やまいだれと虍、その下は二本の横画を出した縦と几",
        sick(s),
        *tiger(s, 218, 949, 643, 303),
        s.post(413, -69, 249, 52, True),
        fit(cap(s, 430, 573, 800), 419, 208, 589, 285),
        *[s.cross(429, 611, y, 0.42) for y in (-7, 142)],
        s.part("几", 11093, 606, -59, 976, 258),
    )
    yield s.finish(
        "𤻚",
        "やまいだれに林と肉",
        sick(s),
        fit(grove(s), 295, 304, 944, 624),
        s.part("肉", 32396, 369, -76, 911, 334),
    )


def bridge(s):
    return [
        fit(
            collect([*returning(s, True), solid(631, 265, 687, 372)]),
            306,
            -76,
            951,
            607,
        )
    ]


def thickets(s):
    yield s.finish(
        "𤻢",
        "やまいだれの中を医と殳にする",
        sick(s),
        s.part("医", 11643, 318, -49, 630, 607),
        s.part("几", 11093, 668, 379, 974, 625),
        mouth(s, 666, 193, 938, 368),
        again(s, 631, -75, 962, 174),
    )
    yield s.finish(
        "𤻣",
        "やまいだれと縦の両脇に人二つ、下に一と日",
        sick(s),
        *[people(s, x, y, x + 233, y + 134) for x in (326, 681) for y in (305, 462)],
        s.upright(587, 306, 614),
        s.cross(307, 943, 242, 0.43),
        sun(s, -75, 208, 430, 875),
    )
    yield s.finish(
        "𤻸", "やまいだれに縦の両脇に人二つずつ、下に左", sick(s), *left(s, 318, 631)
    )


def crossings(s):
    yield s.finish(
        "𤼍",
        "やまいだれに林と香",
        sick(s),
        fit(grove(s), 277, 384, 948, 631),
        s.part("香", 44613, 301, -79, 960, 421),
    )
    yield s.finish(
        "𤼗",
        "やまいだれに鹿と足",
        sick(s),
        s.part("鹿", 46714, 252, 213, 960, 616),
        s.part("足", 39197, 306, -74, 962, 209),
    )
    yield s.finish(
        "𤼜",
        "やまいだれ、上は卑形で左に払い、下に虫二つ",
        sick(s),
        s.part("卑", 11680, 411, 377, 875, 656, keep=(0, 1, 2, 3, 4)),
        ink(s.stroke("㇒", 348, 291, 600, 437), 7, 5),
        s.cross(290, 930, 238, 0.42),
        s.upright(610, 194, 332),
        *[s.part("虫", 35789, x, -73, x + 297, 217) for x in (313, 652)],
    )


def birds(s):
    a, *g = s.part("倠", 10308, 302, 352, 939, 627)
    return [shift(a, 0, 14), *g]


def last(s):
    yield s.finish(
        "𤼡",
        "やまいだれに倠、その下に鳥",
        sick(s),
        birds(s),
        s.part("鳥", 46081, 252, -74, 944, 329),
    )
    yield s.finish(
        "𤼤",
        "疒の中に罒と大を三組。上に一組、下に二組",
        sick(s),
        lattice(s, 368, 492, 890, 637, 55),
        ink(s.part("大", 14054, 293, 313, 971, 467), 2, 8),
        *[
            unit
            for x in (298, 669)
            for unit in (
                lattice(s, x, 130, x + 294, 254, 43),
                ink(s.part("大", 14054, x - 25, -72, x + 301, 106), 9, 8),
            )
        ],
    )

    yield s.finish(
        "𤼧",
        "癶の下に攴",
        s.part("癶", 27563, 49, 447, 950, 827),
        fit(tap(s), 67, -77, 948, 552),
    )
