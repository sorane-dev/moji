"""Food forms in compounds with spreading roofs."""

from .alternates import curve, line, remap, shift
from .chambers import paired
from .crossed_hands import again, mu
from .doors import hill
from .forests import work
from .fragments import fit, solid
from .lips import drop
from .pulses import heart
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .storms import meal


def compact(s, right):
    return s.part("饌", 44494, 19, -79, right, 839, keep=(8, 9, 10, 11))


from .towns import slope
from .tracks import month
from .trails import move
from .walking import tight


def dish(s, t=446, x=34, r=968, b=-77):
    return fit(s.glyph("饗", 44527)[:6], x, b, r, t, keep=False)


def upper(s, x=45, b=476, r=949, t=835):
    return s.part("宀", 15418, x, b, r, t)


def bread(s):
    yield s.finish(
        "𩚞",
        "食偏、横から二つの払い、下は厶",
        *meal(s, 401),
        s.cross(431, 949, 749, 0.66),
        s.stroke("㇒", 504, 417, 718, 765),
        drop(s, 433, 289, 646, 538),
        ink(s.stroke("㇒", 509, -13, 872, 550), 7, 6),
        slope(s, 413, -65, 885, 66),
        drop(s, 764, -59, 960, 249),
    )
    yield s.finish(
        "𩚻",
        "止と九の下に食",
        ink(s.part("此", 22574, 41, 451, 459, 836, keep=(1,)), 2, 4),
        ink(s.part("九", 9638, 468, 461, 952, 839), 4, 7),
        dish(s, 431),
    )
    yield s.finish(
        "𩛀",
        "食偏に勹と二画、下に横",
        *meal(s, 399),
        s.part("勹", 11526, 407, 67, 942, 838),
        s.stroke("㇒", 453, 44, 751, 689),
        drop(s, 523, 257, 791, 536),
        s.cross(417, 954, -46, 0.76),
    )
    yield s.finish(
        "𩛐",
        "食偏に尸、下は工",
        compact(s, 384),
        ink(s.part("尸", 15778, 362, -76, 959, 811), 9, 1),
        *work(s, 566, -21, 937, 380),
    )
    yield s.finish(
        "𩛓",
        "食偏に二点のしんにょう、内は卩",
        *meal(s, 403),
        fit(move(s), 387, -61, 972, 800),
        s.part("卩", 11711, 656, 60, 935, 788),
    )
    yield s.finish(
        "𩛬",
        "分けた草冠と二横、人の下に百と厶",
        s.part("卝", 11696, 56, 653, 949, 837),
        s.upright(454, 490, 699),
        s.cross(119, 885, 602, 0.56),
        s.cross(48, 955, 516, 0.61),
        shelter(s, 307, 547, 32, 964),
        s.part("百", 27573, 200, 89, 841, 452),
        mu(s, 95, -77, 918, 114),
    )
    yield s.finish(
        "𩛶",
        "食偏に斜めの厂と古",
        compact(s, 380),
        ink(s.part("𠂆", 59411, 380, -74, 921, 831), 8, 1),
        ink(s.part("古", 11899, 489, -57, 961, 707), 9, 1),
    )
    yield s.finish(
        "𩛹",
        "食偏の右に气と土",
        *meal(s, 394),
        s.part("气", 22880, 372, -67, 982, 837),
        s.part("土", 13234, 400, -32, 780, 385),
    )
    yield s.finish(
        "𩛻",
        "尸の下に縦画と、左右に短い横画を二本ずつ。その下に食",
        *[
            remap(p, lambda x, y: (x, y + round((832 - y) * 0.36) if y >= 446 else y))
            for p in s.part("尸", 15778, 26, -76, 950, 827)
        ],
        s.upright(534, 395, 572),
        *[s.cross(a, a + 212, y, 0.32) for a in (267, 657) for y in (436, 512)],
        ink(dish(s, 442, 238, 960), 4, 2),
    )
    yield s.finish(
        "𩝘",
        "食偏に厶、三横と反の払い",
        compact(s, 382),
        ink(mu(s, 414, 574, 937, 827), 6, 3),
        s.upright(648, 407, 684, 60),
        *[s.cross(424, 967, y, 0.53) for y in (490, 397)],
        s.part("厂", 11750, 390, -69, 930, 376),
        again(s, 475, -79, 966, 279),
    )
    yield s.finish(
        "𩝟",
        "食偏と臿、縦を臼の間に通す",
        compact(s, 394),
        cap(s, 466, 893, 834),
        s.cross(403, 966, 611, 0.61),
        s.upright(654, -77, 789),
        ink(s.part("𦥑", 60853, 429, -45, 619, 512, keep=(0,)), 5, 2),
        ink(s.part("𦥑", 60853, 755, -45, 953, 466, keep=(1,)), 6, 2),
    )
    yield s.finish(
        "𩝨",
        "食偏に卝、下は北の中を一本の縦で分ける",
        *meal(s, 393),
        s.part("卝", 11696, 394, 592, 959, 840),
        s.upright(481, -59, 545),
        s.upright(626, -70, 587),
        s.cross(388, 538, 358, 0.44),
        slope(s, 393, 36, 532, 155),
        s.part("匕", 11567, 752, -50, 956, 546),
    )
    yield s.finish(
        "𩝰",
        "食偏、爫にマと木",
        compact(s, 376),
        ink(s.part("爫", 25632, 370, 559, 958, 829), 6, 4),
        s.cross(442, 882, 483, 0.53),
        ink(s.stroke("㇒", 658, 363, 852, 497), 8, 4),
        drop(s, 514, 301, 709, 456),
        ink(s.part("木", 20718, 374, -73, 967, 328), 6, 2),
    )


def fills(s):
    yield s.finish(
        "𩝦",
        "韲の上半分と食",
        ink(s.part("韲", 43823, 44, 428, 956, 845, keep=(0, 2, 3, 4)), 1, 3),
        dish(s, 417),
    )
    yield s.finish(
        "𩞁",
        "广の中は𣏟と食",
        s.part("靡", 43566, keep=(4,)),
        s.part("靡", 43566, 207, 415, 952, 680, keep=(0, 1, 2, 3, 6, 7)),
        ink(dish(s, 409, 193, 971), 2, 1),
    )
    yield s.finish(
        "𩞇",
        "鹿の広い屋根を下ろして食を中に置く",
        *[
            p[:25]
            + [
                curve((138, 355), (132, 75), (34, -61)),
                line(48, -74),
                curve((177, 76), (184, 305), (200, 567)),
            ]
            + p[28:30]
            + shift(p[30:33], 38, 4)
            + p[33:]
            if i == 0
            else p
            for i, p in enumerate(
                s.part("麋", 46753, 43, 301, 962, 838, keep=(0, 1, 2, 3, 4, 5))
            )
        ],
        dish(s, 379, 187, 967),
    )
    yield s.finish(
        "𩞚",
        "皀と旡の下に食",
        ink(s.part("旣", 20190, 92, 451, 421, 838, keep=(0, 1, 2, 3)), 2, 4),
        ink(s.part("旡", 20184, 428, 442, 954, 832), 4, 3),
        dish(s, 418),
    )
    yield s.finish(
        "𩝶",
        "彳と縦、夂と彡の下に食",
        ink(s.part("徧", 17466, 33, 339, 294, 837, keep=(0, 6)), 5, 3),
        s.upright(334, 457, 759, 56),
        ink(s.part("修", 10223, 439, 586, 965, 843, keep=(4, 5)), 2, 4),
        ink(s.part("修", 10223, 458, 390, 900, 603, keep=(0, 1, 2)), 4, 5),
        dish(s, 354),
    )
    yield s.finish(
        "𩞣",
        "号と斜めの厂、巾と二横、下は食",
        ink(s.part("号", 11923, 56, 427, 402, 820), 3, 3),
        ink(s.part("𠂆", 59411, 373, 462, 907, 829), 6, 5),
        ink(s.part("巾", 16701, 528, 417, 922, 616), 3, 4),
        s.cross(487, 953, 660, 0.54),
        s.upright(673, 608, 802),
        dish(s, 387),
    )
    yield s.finish(
        "𩞨",
        "厂と二つの禾に食",
        s.part("歷", 22606, keep=(0,)),
        ink(s.part("歷", 22606, 220, 412, 950, 710, keep=(2,)), 1, 2),
        dish(s, 400, 198, 962),
    )
    yield s.finish(
        "𩞶",
        "食偏、草冠の下に阜と厶と夫",
        compact(s, 335),
        *paired(s, 361, 949, 670, 836),
        fit(hill(s), 352, -79, 571, 633),
        ink(mu(s, 578, 432, 959, 642), 4, 3),
        ink(s.part("夫", 14061, 567, -67, 963, 443), 7, 4),
    )
    for ch, g, cid in [("𩞺", "欠", 22445), ("𩟨", "谷", 38595)]:
        yield s.finish(
            ch,
            "食の上に周と" + g + "。周の中の縦画を口に接続",
            ink(s.part("周", 12088, 47, 402, 474, 829), 1, 0),
            solid(237, 578, 292, 650),
            ink(s.part(g, cid, 512, 436, 958, 840), 8, 6),
            dish(s, 407),
        )
    yield s.finish(
        "𩟌",
        "食偏、草冠の下に土と厶、夭",
        compact(s, 359),
        *paired(s, 385, 959, 666, 836),
        ink(s.part("地", 13253, 372, 424, 614, 637, keep=(1,)), 3, 7),
        ink(mu(s, 650, 411, 955, 638), 8, 6),
        ink(s.part("夭", 14064, 373, -68, 957, 388), 6, 5),
    )
    yield s.finish(
        "𩟍",
        "食偏に氣を囲う",
        compact(s, 353),
        s.part("囗", 13116, 386, -67, 965, 833),
        ink(s.part("氣", 22901, 483, 72, 844, 709), 6, 3),
    )
    yield s.finish(
        "𩟑",
        "食偏、三つの山を介の上に置く",
        compact(s, 384),
        ink(s.part("山", 15875, 452, 635, 915, 834), 8, 3),
        *[s.part("山", 15875, x, 416, x + 257, 604) for x in (403, 682)],
        ink(s.part("介", 9800, 364, 113, 970, 393, keep=(0,)), 5, 4),
        ink(s.part("介", 9800, 407, -75, 831, 167, keep=(1, 2)), 1, 1),
    )
    yield s.finish(
        "𩟒",
        "食偏、穴を夌に載せる",
        *meal(s, 399),
        s.part("穴", 29262, 390, 533, 958, 846),
        s.part("夌", 14004, 394, -70, 963, 574),
    )
    yield s.finish(
        "𩟜",
        "山のある食偏、出と横、厶と川",
        s.part("山", 15875, 55, 598, 437, 840),
        s.part("饌", 44494, 31, -74, 425, 590, keep=(8, 9, 10, 11)),
        s.part("出", 11127, 542, 488, 931, 831),
        s.cross(461, 959, 397, 0.56),
        mu(s, 493, 233, 929, 420),
        s.part("巟", 16656, 419, -69, 955, 213, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𩟳",
        "食偏、余と田に心",
        compact(s, 341),
        ink(s.part("余", 9994, 361, 412, 971, 837), 5, 3),
        ink(s.part("田", 26957, 429, 163, 905, 386), 1, 1),
        heart(s, 151, 372, 954, -69),
    )
    yield s.finish(
        "𩟴",
        "食偏、林と卜の下に月と又",
        compact(s, 343),
        ink(s.part("森", 21412, 363, 508, 740, 825, keep=(0, 1)), 7, 6),
        s.upright(795, 413, 836),
        s.cross(843, 972, 648, 0.41),
        *month(s, 371, -55, 641, 420),
        ink(s.part("馭", 44661, 679, -68, 963, 450, keep=(4, 5)), 8, 3),
    )
    yield s.finish(
        "𩟸",
        "食の上、宀と工と口を二つ",
        *[
            p
            for x in (40, 513)
            for p in (
                ink(upper(s, x + 8, 673, x + 444, 836), 5, 3),
                s.upright(x + 192, 619, 755, 56),
                s.cross(x + 42, x + 402, 609, 0.39),
                *tight(s, x + 65, 426, x + 385, 566),
            )
        ],
        dish(s, 413),
    )


def draw(original):
    s = Drawing(original)
    yield from bread(s)
    yield from fills(s)
