"""Rising strokes, white, and hides."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .cattle import returning
from .chambers import paired
from .crossed_hands import again, mu
from .crosses import plus
from .effort import horn
from .estuaries import spice
from .fragments import fit, solid
from .lips import drop
from .moonlight import moon
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .pits import pit
from .relics import weapon
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap, ground
from .sprouts import shelter
from .squares import box
from .strides import veil
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from rises(s)
    yield from whites(s)
    yield from bends(s)
    yield from stems(s)
    yield from many(s)
    yield from hides(s)
    yield from lower(s)
    yield from turtle(s)


def rise(s, b=462):
    return s.part("癸", 27565, 44, b, 961, 835, keep=(0, 2, 3))


def rises(s):
    yield s.finish(
        "𤼳",
        "癶の内に十、横と二つの曲線、下に十と一",
        rise(s, 444),
        *plus(s, 317, 489, 694, 670, 402),
        s.cross(84, 924, 384, 0.64),
        ink(s.stroke("㇓", 40, 181, 422, 402), 3, 10),
        fit([wrap(s, 579, 414)], 588, 209, 941, 402),
        *plus(s, 203, 129, 812, 288),
        s.cross(52, 962, 4, 0.69),
    )
    yield s.finish(
        "𤼺",
        "癶の下を貝と殳にする",
        rise(s, 548),
        s.part("貝", 38774, 44, -75, 497, 540),
        fit(weapon(s), 500, -78, 969, 517),
    )
    p = s.glyph("乆", 9606)[0]
    yield s.finish(
        "𤼼",
        "癶の下に乆の左、豆と又",
        rise(s, 498),
        ink(fit([p[:12] + p[16:]], 39, -73, 299, 442), 7, 4),
        s.part("豆", 38628, 278, -29, 675, 543),
        again(s, 653, -75, 968, 482),
    )


def white(s, x=165, b=406, r=862, t=838):
    return s.part("白", 27572, x, b, r, t)


def side(s):
    return s.part("皓", 27604, 58, -24, 345, 835, keep=(3, 4, 5))


def whites(s):
    yield s.finish(
        "𤼽", "白の下に縦画", white(s, 146, 297, 905), s.upright(467, -79, 303)
    )
    yield s.finish(
        "𤽓",
        "白の下に縦と右への二横画、下に一",
        white(s),
        s.upright(433, -14, 401),
        s.cross(464, 862, 269, 0.63),
        s.cross(463, 813, 126, 0.58),
        s.cross(54, 955, -35, 0.69),
    )
    yield s.finish(
        "𤽚",
        "白の下を口から上に伸びる二縦画",
        white(s),
        mouth(s, 106, -78, 932, 316),
        *[s.upright(x, 0, 404, 62) for x in (354, 592)],
    )
    yield s.finish(
        "𤽛",
        "二つの冂に二本の横画",
        white(s, 165, 425, 877),
        *[box(s, x, -78, x + 339, 410) for x in (155, 539)],
        *[s.cross(46, 960, y, 0.64) for y in (259, 114)],
    )
    yield s.finish(
        "𤽬",
        "白の下は大、さらに人を二つ重ねる",
        white(s, 170, 501, 869),
        ink(fit(broad(s), 48, 218, 959, 507), 3, 7),
        *[ink(shelter(s, y, y + 211, 84, 917), 4, 6) for y in (-72, 76)],
    )


def basket(s):
    # 工 sits inside each bend, with a second short horizontal beneath.
    p = s.glyph("旬", 20203)[3]
    hook = [
        start(126, 285),
        line(134, 256),
        line(857, 256),
        curve((853, 150), (835, 55), (803, 23)),
        curve((791, 12), (779, 8), (760, 8)),
        curve((745, 8), (692, 12), (651, 17)),
        line(651, 1),
        curve((696, -5), (713, -15), (730, -25)),
        curve((744, -36), (749, -58), (749, -79)),
        curve((801, -79), (837, -61), (867, -23)),
        curve((905, 31), (917, 170), (922, 244)),
        *shift(p[13:16], 17, -387),
        END,
    ]
    return [
        s.bend(65, 838, 514, 822),
        s.cross(139, 790, 721, 0.43),
        solid(417, 640, 478, 736),
        s.cross(127, 801, 632, 0.43),
        solid(122, 540, 879, 567),
        s.post(91, 210, 566, 61, True),
        s.cross(211, 807, 441, 0.46),
        solid(435, 359, 496, 464),
        s.cross(200, 795, 354, 0.48),
        hook,
    ]


def bends(s):
    yield s.finish(
        "𤾊",
        "二つの折れにそれぞれ工。下は白を囲う",
        basket(s),
        white(s, 140, -75, 650, 261),
    )
    yield s.finish(
        "𤾐",
        "白に土偏、丰と匕",
        white(s, 163, 418, 881),
        fit(ground(s), 47, -64, 303, 388),
        s.upright(461, -79, 402),
        *[s.cross(315, 639, y, 0.4) for y in (289, 174, 58)],
        ink(s.part("匕", 11567, 673, -59, 964, 381), 6, 6),
    )
    p = s.glyph("之", 9613)[0]
    yield s.finish(
        "𤾤",
        "白と一に之の下半分、内側に帝",
        white(s, 81, 445, 462),
        s.cross(49, 471, 365, 0.48),
        ink(
            fit(
                [
                    [
                        start(83, 607),
                        line(90, 561),
                        line(357, 561),
                        curve((339, 414), (306, 264), (264, 113)),
                    ]
                    + p[6:20]
                    + [curve((350, 212), (387, 392), (423, 548))]
                    + shift(p[21:24], -406, 0)
                    + [END]
                ],
                32,
                -55,
                960,
                320,
            ),
            4,
            6,
        ),
        s.part("帝", 16743, 457, 31, 968, 832),
    )
    yield s.finish(
        "𤾦",
        "白偏と二組の工、下に口と鉤",
        side(s),
        *returning(s, True),
        solid(631, 265, 687, 372),
    )


def persons(s, b, t):
    return [
        people(s, x, y, x + 242, y + (t - b) // 2 - 8)
        for x in (385, 712)
        for y in (b, (b + t) // 2 + 6)
    ]


def twice(s):
    p = s.glyph("旡", 20184)[0]
    return [
        ink(fit([p[:8] + p[22:]], 361, 486, 628, 815), 6, 5),
        ink(fit([p], 645, 486, 964, 813), 6, 5),
    ]


def stems(s):
    yield s.finish(
        "𤾴",
        "白偏に艹、中央に縦と左右二対の人、下に二横画",
        side(s),
        *paired(s, 371, 968, 638, 840),
        *persons(s, 238, 631),
        s.upright(633, -80, 637, 60),
        s.cross(378, 970, 184, 0.54),
        s.cross(403, 941, 45, 0.54),
    )
    yield s.finish(
        "𤾶",
        "白偏に兓と貝",
        side(s),
        *twice(s),
        s.part("貝", 38774, 365, -79, 963, 463),
    )
    yield s.finish(
        "𤾼",
        "白偏に艹、払いから縦と左右二対の人、下に亏の折れ",
        side(s),
        *paired(s, 362, 971, 676, 839),
        cap(s, 390, 937, 665),
        *persons(s, 246, 549),
        solid(638, 189, 697, 602),
        s.cross(385, 955, 171, 0.55),
        ink(s.part("亏", 9704, 386, -72, 939, 126, keep=(1,)), 4, 6),
    )
    yield s.finish(
        "𤿃",
        "白偏に爫と冖、下に鬯と寸",
        side(s),
        s.part("采", 41256, 367, 638, 928, 835, keep=(0, 1, 2, 3)),
        veil(s, 344, 517, 969, 649),
        spice(s, 372, -61, 695, 504),
        ink(s.part("寸", 15671, 717, -71, 954, 491), 6, 4),
    )


def many(s):
    yield s.finish(
        "𤿄",
        "三つの白の下に巜と巛をそれぞれ左右に配置",
        white(s, 201, 617, 821),
        *[ink(s.part("巜", 16652, x, 405, x + 384, 602), 7, 4) for x in (83, 528)],
        *[white(s, x, 153, x + 369, 394) for x in (102, 552)],
        *[ink(s.part("巛", 16651, x, -78, x + 404, 142), 7, 4) for x in (67, 520)],
    )


def skin(s, x=443):
    return s.part("坡", 13322, x, -77, 971, 835, keep=(0, 1, 2))


def ox(s, b, t):
    return s.part("丑", 9536, 36, b, 462, t)


def upper_horn(s):
    p = horn(s, 34, 446, 387, 832)[0]
    return [
        p[:6]
        + [
            curve((310, 615), (288, 526), (228, 469)),
            line(255, 468),
            curve((310, 518), (344, 611), (379, 692)),
        ]
        + p[9:]
    ]


def hides(s):
    yield s.finish(
        "𤿥", "左は角の払いに丑、右は皮", *upper_horn(s), ox(s, -18, 507), skin(s)
    )
    yield s.finish("𤿿", "丑を二段と皮", ox(s, 451, 791), ox(s, -14, 357), skin(s))
    yield s.finish(
        "𥀉",
        "千に凵を重ね、左右に一対の点と払い、右に皮",
        cap(s, 51, 469),
        *plus(s, 35, 562, 505, 774, 28, 57),
        pit(s, 65, 480, 480, -42),
        *[
            p
            for x in (142, 321)
            for p in (
                ink(s.stroke("㇓", x, 101, x + 62, 428), 10, 5),
                ink(drop(s, x + 31, 113, x + 78, 277), 4, 3),
            )
        ],
        skin(s, 463),
    )


def blue_moon(s, *bounds):
    return s.part("青", 43532, *bounds, keep=(0, 1, 2))


def lower(s):
    yield s.finish(
        "𥀙",
        "肉と皮の下に大きな皮",
        ink(s.part("肉", 32396, 68, 421, 481, 831), 6, 4),
        s.part("皮", 27646, 502, 420, 968, 831),
        s.part("皮", 27646, 51, -78, 947, 389),
    )
    yield s.finish(
        "𥀦",
        "日と月、右は横と払いと曲げに二撇、下に皮",
        sun(s, 455, 804, 71, 393),
        blue_moon(s, 73, -73, 402, 426),
        s.cross(419, 969, 714, 0.49),
        s.stroke("㇓", 374, 440, 622, 838),
        fit([wrap(s, 580, 699)], 569, 441, 956, 707),
        *[ink(s.stroke("㇒", 655, y, 874, y + 73), 5, 7) for y in (517, 619)],
        s.part("皮", 27646, 421, -76, 973, 419),
    )
    yield s.finish(
        "𥀧",
        "厶と月に㐬、下に皮",
        mu(s, 45, 674, 477, 837),
        blue_moon(s, 112, 347, 445, 654),
        s.part("㐬", 2490, 482, 381, 964, 839),
        s.part("皮", 27646, 48, -78, 952, 354),
    )


def turtle(s):
    q = s.glyph("黽", 47041)
    p = q[0]
    yield s.finish("𥀩", "黽の中央の縦画を下へ延ばし皮を囲う", *enclose(s, p, q))
    yield s.finish(
        "𥀮",
        "月偏に巛と夕を包む囲い、右を皮",
        moon(s, 29, 267),
        ink(s.part("巛", 16651, 283, 517, 603, 832), 5, 3),
        s.part("囗", 13116, 273, -71, 625, 439),
        fit([flick(s, 458, 404)], 416, 425, 503, 501),
        ink(s.part("夕", 14028, 344, 23, 538, 364), 7, 4),
        skin(s, 627),
    )

    a, b, p, c = s.part("皿", 27671, 37, 68, 516, 752)
    yield s.finish(
        "𥁔",
        "皿の下をはね上げ右に乏を置く",
        *[
            remap(
                k, lambda x, y: (x, round(y + (x - 268) * 0.28 - 9) if y < 310 else y)
            )
            for k in (a, b, c, [start(467, 80)] + p[7:-1] + [line(83, 74), END])
        ],
        s.stroke("㇀", 34, -28, 513, 167),
        ink(s.part("乏", 9618, 500, -71, 971, 828), 7, 3),
    )


def enclose(s, p, q):
    h, *c = fit([p[:7] + [line(444, 40)] + p[18:], *q[1:]], 48, 42, 525, 808)
    a = h[6][1][0][0]
    d = h[7][1][0][0]
    return [
        h[:7]
        + [curve((a, -39), (a + 32, -64), (a + 108, -64))]
        + shift(p[8:16], -9, -12)
        + [line(d + 72, -6), curve((d + 15, -6), (d, 3), (d, 51))]
        + h[8:],
        *c,
        s.part("皮", 27646, 530, 137, 966, 827),
    ]
