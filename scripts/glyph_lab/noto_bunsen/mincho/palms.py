"""Tall and stacked doors, hand radicals, and the two variants of the robe."""

from .alternates import END, curve, line, remap, start, window
from .blades import door
from .closed_turns import loop as snake_loop
from .crossed_hands import again, mu
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .rails import hood
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from leaves(s)
    yield from pairs(s)
    yield from hands(s)
    yield from strikes(s)
    yield from lower(s)
    yield from grips(s)
    yield from columns(s)
    yield from motions(s)
    yield from lifts(s)


def shutter(s, x, b, r, t):
    return fit(door(s), x, b, r, t)


def hook(s, b):
    # The right leg alone of 𠘨.
    p = s.glyph("𠘨", 59511)[0]
    return fit([[start(195, 731), *p[6:18], line(186, 760), END]], 209, -79, 949, b)


def leaves(s):
    yield s.finish(
        "𢩂",
        "戶の下に折れと火",
        door(s),
        hook(s, 378),
        s.part("火", 24711, 197, -67, 769, 286),
    )
    yield s.finish(
        "𢩍",
        "左に戶と厶、右に古",
        shutter(s, 38, -69, 528, 835),
        mu(s, 143, -50, 499, 346),
        s.part("古", 11899, 514, -75, 965, 830),
    )
    yield s.finish(
        "𢩕",
        "戶の三段重ね",
        *[s.part("戶", 18594, 66, t - 327, 934, t) for t in (840, 553, 262)],
    )


def double(s):
    return [
        s.part("戶", 18594, x, t - 471, 948, t) for x, t in [(508, 838), (436, 395)]
    ]


def loop(s, *bounds):
    return fit([s.glyph("巴", 16687)[1], window(194, 432, 786, 712)], *bounds)


def pairs(s):
    yield s.finish(
        "𢩗",
        "尸と二の右に戸を二段",
        s.part("尸", 15778, 46, -68, 459, 789),
        s.cross(200, 462, 255, 0.49),
        s.cross(175, 476, 6, 0.48),
        *double(s),
    )
    yield s.finish(
        "𢩝",
        "啓の左と戸を二段",
        shutter(s, 35, -76, 484, 837),
        mouth(s, 154, -72, 469, 347),
        *double(s),
    )
    yield s.finish(
        "𢩡",
        "戸と巴、右に六と㒵",
        shutter(s, 33, -60, 440, 835),
        loop(s, 160, -44, 444, 347),
        s.part("六", 10916, 445, 538, 973, 834),
        s.part("㒵", 2638, 464, -76, 964, 541),
    )
    p, h = door(s)
    high = remap(p, lambda x, y: (x, y + round((835 - y) * 0.43) if y > 399 else y))
    yield s.finish(
        "𢩢",
        "戸の下に毚",
        high,
        fit([h], 264, 650, 824, 715),
        s.part("毚", 22781, 281, -72, 968, 580),
    )


def hand(s, r=347):
    return s.part("捍", 19012, 29, -77, r, 838, keep=(4,))


def hands(s):
    p = s.glyph("手", 18640)[0]
    yield s.finish(
        "𢩥",
        "手の下を左払いに作り横折れ鉤",
        p[:12]
        + [
            curve((456, 138), (254, 11), (51, -61)),
            line(60, -78),
            curve((327, -21), (518, 117), (538, 271)),
        ]
        + p[20:],
        ink(s.stroke("㇈", 457, -55, 947, 211), 5, 6),
    )
    yield s.finish(
        "𢩰",
        "扌に風の外構え、中央に縦",
        hand(s),
        s.part("𠘨", 59511, 299, -72, 970, 791),
        s.post(597, -58, 748),
    )
    yield s.finish(
        "𢩺",
        "扌と七、横画を水平にし上を払う",
        hand(s, 358),
        s.part("乚", 9634, 490, -41, 943, 745),
        cap(s, 504, 932),
        s.cross(385, 957, 362, 0.64),
    )


def strikes(s):
    yield s.finish(
        "𢫂",
        "扌と屮の上、下は左右の払い",
        hand(s, 334),
        pit(s, 374, 946, 753, 379),
        s.upright(614, -77, 835),
        s.stroke("㇇", 339, -46, 594, 314),
        ink(s.stroke("㇏", 706, 1, 976, 335), 6, 5),
    )
    yield s.finish(
        "𢫑",
        "外の卜を横画に",
        hand(s, 286),
        s.part("夕", 14028, 267, -61, 699, 841),
        s.upright(730, -76, 815),
        s.cross(747, 971, 409, 0.56),
    )
    yield s.finish(
        "𢫽",
        "扌と斤の屋根に尹",
        hand(s, 300),
        s.part("𠂆", 59411, 274, -76, 950, 836),
        s.part("尹", 15779, 399, -47, 974, 638),
    )
    yield s.finish(
        "𢬪",
        "扌と平、上に短い縦",
        hand(s, 299),
        s.part("平", 16878, 379, 311, 909, 554, keep=(0, 1)),
        s.cross(314, 972, 613, 0.62),
        s.cross(298, 961, 264, 0.63),
        s.upright(605, -78, 576),
        s.upright(605, 625, 837),
    )
    yield s.finish(
        "𢬹",
        "扌の隣に土と縦曲げ、右に土",
        hand(s, 304),
        s.part("坡", 13322, 299, 69, 590, 780, keep=(3,)),
        wrap(s, 599, 831),
        s.part("土", 13234, 688, 102, 964, 778),
    )


def lower(s):
    yield s.finish(
        "𢬽",
        "扌に甲と十の左縦",
        hand(s),
        [
            remap(p, lambda x, y: (x, y if y < 120 else y + round(0.25 * (817 - y))))
            for p in s.part("甲", 26959, 371, -78, 931, 817)
        ],
        s.cross(276, 969, 131, 0.59),
        s.upright(390, 139, 310),
    )
    yield s.finish(
        "𢭈",
        "扌に横折れと二横、一の下に山",
        hand(s, 320),
        s.bend(389, 790, 419, 789),
        solid(438, 623, 818, 653),
        solid(428, 480, 817, 510),
        s.cross(346, 969, 358, 0.64),
        pit(s, 383, 919, 305, -74),
        solid(589, -8, 654, 374),
    )
    yield s.finish(
        "𢭥",
        "横に手、風構えの内側に毛の上と三横",
        s.part("手", 18640, 26, -77, 339, 841),
        s.part("𠘨", 59511, 295, -65, 978, 791),
        cap(s, 503, 775, 672),
        solid(590, -56, 649, 597),
        *[s.cross(502, 773, b, 0.42) for b in (452, 282, 104)],
    )
    p = s.glyph("与", 9527)[0]
    upper = (
        [start(200, 843), line(200, 435)]
        + p[4:5]
        + p[9:16]
        + [curve((698, 26), (725, 190), (750, 426))]
        + p[23:26]
        + [line(275, 463), line(275, 822), line(309, 832), line(309, 845), END]
    )
    yield s.finish(
        "𢮠",
        "二つの与の縦を直立させ手を置く",
        *[
            part
            for x in (56, 545)
            for part in (
                fit([upper], x + 67, 399, x + 399, 837),
                s.cross(x, x + 295, 514, 0.42),
                s.cross(x + 88, x + 351, 729, 0.45),
            )
        ],
        s.part("手", 18640, 74, -79, 947, 387),
    )


def grips(s):
    yield s.finish(
        "𢮮",
        "扌に耳の左と横折れ",
        hand(s, 297),
        s.post(357, 105, 777, 56, True),
        s.cross(388, 633, 753, 0.45),
        *[solid(397, y, 551, y + 29) for y in (321, 540)],
        s.post(533, -78, 778),
        s.stroke("㇀", 265, 50, 574, 194),
        s.bend(661, 861, -21, 702),
        *[solid(659, y, 882, y + 29) for y in (81, 369)],
    )
    yield s.finish(
        "𢯇",
        "扌の右は横に突き出す口と月",
        hand(s, 300),
        s.post(367, 424, 821, 59, True),
        mouth(s, 485, 516, 901, 821),
        s.cross(393, 963, 457, 0.54),
        s.part("肙", 32426, 399, -79, 920, 426, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𢯪",
        "扌と广、点を縦、下を屰の直立形",
        hand(s, 287),
        s.part("厂", 11750, 244, -69, 972, 779),
        s.upright(616, 694, 841),
        drop(s, 451, 469, 579, 634),
        ink(s.stroke("㇒", 740, 455, 905, 633), 8, 6),
        s.cross(405, 951, 411, 0.51),
        pit(s, 458, 917, 354, 63),
        solid(636, -76, 700, 427),
    )
    yield s.finish(
        "𢯳",
        "爫に口の折れを曲げて下に又",
        hand(s, 289),
        cap(s, 377, 916),
        ink(s.stroke("㇒", 315, 555, 447, 747), 7, 7),
        drop(s, 550, 582, 674, 703),
        drop(s, 728, 566, 934, 718),
        loop(s, 415, 305, 951, 553),
        again(s, 300, -79, 966, 272),
    )


def columns(s):
    p, *h = s.glyph("車", 39684)
    wheel = p[:9] + [line(931, 92)] + p[15:]
    yield s.finish(
        "𢰁",
        "車の縦を下で止め厶を置く",
        hand(s),
        fit([wheel, *h], 317, 180, 970, 841),
        mu(s, 359, -73, 929, 197),
    )
    yield s.finish(
        "𢰎",
        "三縦に横、下に一と井",
        hand(s, 310),
        *[s.upright(x, 533, 839, 52) for x in (405, 592, 780)],
        s.cross(297, 972, 654, 0.54),
        s.cross(349, 936, 459, 0.45),
        s.part("井", 9713, 312, -74, 969, 481),
    )
    yield s.finish(
        "𢰔",
        "上に二横と中縦、下に両側の払い",
        hand(s, 291),
        cap(s, 332, 893),
        s.cross(285, 964, 549, 0.56),
        pit(s, 327, 936, 437, -77),
        solid(584, 25, 645, 758),
        *[
            part
            for x in (404, 657)
            for part in (
                s.part("川", 16653, x, 87, x + 129, 412, keep=(0,)),
                drop(s, x + 74, 112, x + 150, 263),
            )
        ],
    )
    yield s.finish(
        "𢰚",
        "扌と己の下二横、而",
        hand(s, 333),
        s.cross(389, 936, 740, 0.56),
        s.stroke("㇄", 367, 418, 917, 767),
        s.cross(394, 866, 560, 0.49),
        s.part("而", 32140, 313, -77, 973, 395),
    )


def robe(s):
    p = s.glyph("衣", 36646)[0]
    return fit([p[:3] + [line(435, 610)] + p[15:]], 300, -78, 969, 372)


def motions(s):
    yield s.finish(
        "𢰛",
        "扌に出と尢、出の上を払う",
        hand(s, 325),
        cap(s, 375, 929),
        s.part("出", 11127, 350, 244, 951, 764),
        s.part("尢", 15737, 310, -71, 969, 264),
    )
    yield s.finish(
        "𢰜",
        "扌の隣に京の上、下は小と衣の脚",
        hand(s, 310),
        s.part("京", 9752, 318, 677, 956, 840, keep=(4,)),
        s.part("小", 15709, 326, 393, 942, 686),
        robe(s),
    )
    yield s.finish(
        "𢱂",
        "扌に大と二点、下に二と縦",
        hand(s, 295),
        s.part("大", 14054, 296, 334, 965, 838),
        drop(s, 336, 466, 472, 604),
        ink(s.stroke("㇒", 785, 478, 943, 617), 6, 5),
        s.cross(438, 815, 343, 0.43),
        solid(596, -76, 660, 359),
        s.cross(383, 883, 192, 0.49),
        s.cross(305, 957, 52, 0.54),
    )
    yield s.finish(
        "𢱅",
        "扌に庚、下に小さい縦曲げ",
        hand(s, 279),
        s.part("庚", 16947, 250, 64, 977, 838),
        ink(s.stroke("㇄", 507, -58, 946, 79), 4, 6),
    )


def lifts(s):
    q = s.glyph("東", 20812)[2]
    # Break the field into two mouths, retaining the feet of 東.
    base = [
        start(190, 391),
        *q[1:21],
        line(810, 349),
        line(852, 368),
        line(770, 431),
        line(733, 391),
        line(530, 391),
        *q[26:39],
        line(464, 391),
        line(262, 391),
        line(190, 422),
        END,
    ]
    yield s.finish(
        "𢱠",
        "東の田を上下二つの口に分ける",
        hand(s, 303),
        fit(
            [base, window(256, 288, 464, 363), window(530, 288, 743, 363)],
            319,
            -78,
            967,
            839,
        ),
        s.bend(428, 815, 446, 605, 54),
        s.post(407, 449, 605, 56, True),
        solid(428, 474, 838, 503),
    )
    yield s.finish(
        "𢱬",
        "左に幸、右は手を包む",
        s.part("幸", 16886, 30, -73, 415, 838),
        fit([hood(s)], 429, -77, 962, 840),
        s.part("手", 18640, 447, -31, 807, 532),
    )
    yield s.finish(
        "𢱱",
        "扌と宀、一の下に冂と巳。下に横画を引く",
        hand(s, 299),
        s.part("宀", 15418, 320, 596, 962, 835),
        s.cross(381, 891, 541, 0.48),
        s.post(393, -31, 446, 58, True),
        s.bend(410, 821, -31, 452),
        s.cross(296, 966, -36, 0.49),
        snake_loop(s, 498, 43, 780, 375, 48),
    )
