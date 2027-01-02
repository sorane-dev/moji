"""Stopped strokes, bony left components, clubs, and sweeping endings."""

from .alternates import END, curve, line, shift, start
from .chambers import paired
from .crossed_hands import again
from .crosses import upper
from .forests import work
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import pit
from .singles import Drawing, ink
from .strides import veil
from .yawns import halt, stop


def draw(original):
    s = Drawing(original)
    yield from feet(s)
    yield from hooks(s)
    yield from cases(s)
    yield from calendar(s)
    yield from flat(s)
    yield from bones(s)
    yield from shifts(s)
    yield from trunk(s)
    yield from strikes(s)
    yield from high(s)
    yield from last(s)


def leftfoot(s):
    return [
        solid(42, 25, 396, 55),
        s.post(368, -78, 659, 57, True),
        s.upright(191, 39, 829, 63),
        solid(60, 420, 222, 449),
    ]


def feet(s):
    yield s.finish(
        "𣥙",
        "冂に人、下は止",
        s.part("冂", 10946, 121, 336, 906, 792),
        people(s, 210, 420, 734, 751),
        halt(s, 57, -47, 945, 385),
    )
    yield s.finish(
        "𣥠",
        "左右で向きの異なる止を置く",
        *leftfoot(s),
        s.post(522, -78, 636, 58, True),
        s.upright(723, 24, 839),
        s.cross(755, 956, 452, 0.44),
        s.cross(559, 970, 20, 0.44),
    )
    yield s.finish(
        "𣥪",
        "止、風の囲いに斤",
        stop(s, 550),
        s.part("風", 44099, 43, -76, 963, 492, keep=(3,)),
        s.part("斤", 20069, 209, -77, 755, 360),
    )
    yield s.finish(
        "𣥫",
        "止と臼、二本の縦を上に出して左右へ折る",
        stop(s, 523),
        pit(s, 163, 844, 474, -73),
        *[s.upright(x, 267, 501, 59) for x in (379, 581)],
        solid(199, 295, 415, 321),
        solid(615, 295, 827, 321),
        s.cross(186, 469, 138, 0.45),
        solid(565, 138, 812, 168),
    )


def lines(s, b=350):
    return [s.cross(128, 400, b, 0.42), s.cross(637, 883, b, 0.42)]


def hooks(s):
    yield s.finish(
        "𣥿",
        "止の下に左右の二と一、少から点を除く",
        stop(s, 629),
        s.cross(133, 452, 510, 0.5),
        s.cross(566, 909, 510, 0.5),
        s.cross(52, 968, 395, 0.61),
        s.cross(93, 424, 280, 0.49),
        s.cross(624, 929, 280, 0.49),
        ink(s.part("少", 15713, 81, 39, 356, 242, keep=(1,)), 4, 4),
        ink(s.part("少", 15713, 330, 83, 574, 338, keep=(2,)), 1, 5),
        ink(s.part("少", 15713, 115, -77, 877, 198, keep=(3,)), 3, 7),
    )
    yield s.finish(
        "𣦂",
        "一の下に田、下に凪",
        s.cross(63, 955, 756, 0.52),
        s.part("田", 26957, 180, 456, 864, 715),
        s.part("凪", 11104, 52, -58, 965, 444),
    )
    yield s.finish(
        "𣦋",
        "止の下を儿、凵の内に二と二",
        stop(s, 586),
        s.part("充", 10847, 94, 370, 940, 609, keep=(0, 1)),
        pit(s, 162, 857, 356, -77),
        *[s.cross(195, 478, y, 0.44) for y in (233, 114)],
        *[solid(553, y, 814, y + 29) for y in (233, 114)],
    )


def cases(s):
    yield s.finish(
        "𣦏",
        "武の止を高く置き下を世の三縦に",
        s.part("武", 22578, keep=(0, 1, 2)),
        s.part("武", 22578, 75, 289, 576, 532, keep=(3,)),
        s.cross(80, 596, 152, 0.45),
        *[s.upright(x, -74 if x != 293 else -26, 266, 54) for x in (148, 293, 438)],
        solid(188, -38, 472, -10),
    )
    yield s.finish(
        "𣦗",
        "止、囲いの中に四つの人",
        stop(s, 581),
        s.part("囗", 13116, 146, -76, 880, 512),
        *[people(s, x, y, x + 204, y + 192) for x in (263, 518) for y in (45, 242)],
    )
    yield s.finish(
        "𣦞",
        "憂の上の冖までを用い、止と支を置く",
        s.part("憂", 18273, 54, 295, 954, 835, keep=(3, 4, 5, 6)),
        s.part("武", 22578, 44, -74, 502, 328, keep=(3,)),
        s.part("支", 19889, 445, -77, 955, 347),
    )


def ending(s):
    a, b, p = s.part("顪", 44023, keep=(2, 3, 4))
    a[40:47] = [
        curve((523, -17), (615, -66), (857, -67)),
        curve((933, -67), (980, -48), (951, 0)),
        line(962, 110),
        line(949, 112),
        line(921, 28),
        curve((915, 9), (902, -9), (832, -7)),
        curve((624, -4), (546, 25), (479, 141)),
    ]
    return [a, b, p]


def calendar(s):
    yield s.finish(
        "𣦧",
        "歲の右払いを延ばし出を載せる",
        ending(s),
        s.part("出", 11127, 613, 113, 927, 831),
    )
    yield s.finish(
        "𣦯",
        "厂の下に禾二つ、その下に厶三つと止",
        s.part("厤", 11793, 64, 294, 968, 836, keep=(1,)),
        ink(s.part("厤", 11793, 223, 491, 956, 727, keep=(0,)), 1, 4),
        *[
            ink(s.part("厶", 11826, *b), 10, 14)
            for b in ((365, 325, 732, 457), (144, 152, 501, 298), (544, 152, 919, 298))
        ],
        s.cross(87, 950, -57, 0.58),
        s.upright(263, -51, 77),
        s.upright(518, -50, 129),
        s.cross(553, 856, 32, 0.44),
    )


def roof(s, x=131, r=876):
    return [
        *upper(s, (x + r) // 2 - 46, 534, r - 57, 837),
        s.part("冂", 10946, x, -76, r, 575),
        s.cross(
            x + (28 if r - x < 450 else 120),
            r - (90 if r - x < 450 else 119),
            219,
            0.39 if r - x < 450 else 0.61,
        ),
    ]


def flat(s):
    yield s.finish("𣦵", "卜と冂に横を離して置く", *roof(s))
    yield s.finish(
        "𣦶",
        "上の横画から左を斜めに下ろし、右側を払う",
        s.cross(95, 934, 708, 0.67),
        slant(s),
        s.stroke("㇀", 96, 117, 672, 232),
        s.stroke("㇇", 384, -80, 876, 602),
    )
    yield s.finish(
        "𣦻",
        "卜、冂の内に短い横、右に又",
        *roof(s, 88, 474),
        again(s, 440, -77, 968, 729),
    )


def slant(s):
    p = s.stroke("㇓", 254, 192, 481, 743)
    return [
        p[0],
        line(367, 729),
        line(272, 174),
        line(332, 179),
        line(435, 721),
        p[-2],
        END,
    ]


def bone(s, r=434):
    return s.part("残", 22634, 36, -76, r, 807, keep=(2,))


def crook(s, x):
    p = s.stroke("㇖", x, 583, x + 265, 814)
    p[4] = curve((x + 194, 701), (x + 160, 627), (x + 127, 578))
    p[5] = line(x + 143, 568)
    p[6] = curve((x + 185, 604), (x + 217, 666), (x + 253, 736))
    return [p, s.part("亅", 9693, x - 18, -77, x + 196, 618)]


def strip(s):
    p = s.part("巾", 16701, 475, -76, 954, 835)[0]
    p[1:4] = shift(p[1:4], 0, 250)
    p[11:18] = shift(p[11:18], 0, 102)
    p[6:9] = [
        line(673, 41),
        curve((673, 21), (662, 12), (648, 12)),
        line(520, 21),
        line(520, 4),
        curve((594, -10), (610, -19), (624, -74)),
        curve((697, -61), (729, -40), (729, 12)),
    ]
    return p


def bones(s):
    yield s.finish(
        "𣧒",
        "歹に丁の鉤をなくし横と短い縦を添える",
        bone(s, 436),
        s.cross(445, 950, 742, 0.48),
        s.upright(690, -79, 767),
        s.upright(488, 220, 664, 58),
        s.cross(417, 975, 222, 0.54),
    )
    yield s.finish(
        "𣧓",
        "歹の右に二つの丁、横を折り返す",
        bone(s, 379),
        *[p for x in (376, 680) for p in crook(s, x)],
    )
    yield s.finish(
        "𣧨",
        "歹と巾、上を払い下に斜めの払いを加える",
        bone(s, 414),
        strip(s),
        s.part("乊", 9612, 439, 719, 934, 801, keep=(2,)),
        ink(s.stroke("㇒", 266, -15, 689, 417), 7, 4),
    )
    yield s.finish(
        "𣧺",
        "歹、冂の中に二本の縦横を通す",
        bone(s, 423),
        fold(s),
        *[s.upright(x, -55, 759, 56) for x in (583, 705)],
        *[solid(482, y, 883, y + 27) for y in (508, 278)],
    )


def fold(s):
    p = s.part("冂", 10946, 444, -79, 945, 815)[0]
    p[8:10] = shift(p[8:10], 28, 0)
    return p


def shifts(s):
    yield s.finish(
        "𣨃",
        "歹と申、最後に点を添える",
        bone(s, 432),
        s.part("申", 26960, 464, -76, 959, 831),
        drop(s, 746, -28, 944, 210),
    )
    yield s.finish(
        "𣨜", "歹と夜", bone(s, 360), s.part("夜", 14038, 354, -79, 971, 839)
    )
    yield s.finish(
        "𣨦",
        "卜と冂の右に二人、一つの戈",
        *roof(s, 72, 389),
        *[people(s, x, 517, x + 205, 831) for x in (449, 738)],
        s.part("戈", 18525, 413, -77, 966, 461),
    )


def trunk(s):
    from .tides import open_legs

    yield s.finish(
        "𣩬",
        "歹、朿の下に貝",
        bone(s, 388),
        s.part("朿", 20750, 354, 367, 972, 833),
        s.part("貝", 38774, 392, -79, 931, 399),
    )
    yield s.finish(
        "𣩲",
        "歹の横は廿に口。縦画を左右に払い、両側に点と短い払い。下は土",
        ink(bone(s, 378), 3, 1),
        *grass(s, 401, 580, 958, 836),
        ink(mouth(s, 431, 357, 903, 556), 1, 3),
        ink(fit([open_legs(s)], 342, 119, 971, 630), 5, 8),
        ink(s.part("土", 13234, 382, -57, 897, 193), 1, 3),
        ink(drop(s, 455, 207, 547, 308), 10, 6),
        ink(s.stroke("㇒", 777, 213, 910, 325), 15, 10),
    )
    yield s.finish(
        "𣩾",
        "荅の下に二つの横と冖、死を置く",
        *paired(s, 71, 946, 698, 837),
        s.part("合", 11943, 67, 407, 943, 727),
        *paired(s, 115, 926, 238, 385),
        veil(s, 51, 135, 963, 290),
        s.part("斃", 20012, 68, -78, 932, 155, keep=(4, 5)),
    )


def weapon(s, x=460):
    return s.part("設", 37597, x, -77, 971, 837, keep=(4, 5, 6))


def strikes(s):
    yield s.finish(
        "𣪂",
        "殳に二本の縦と折れ鉤、横画を通す",
        s.part("冂", 10946, 98, -75, 492, 825),
        solid(253, 303, 305, 780),
        s.cross(51, 506, 284, 0.51),
        weapon(s, 486),
    )
    yield s.finish(
        "𣪃",
        "片の上を折り、右に殳",
        s.bend(92, 409, 486, 812),
        solid(168, 548, 453, 577),
        s.part("川", 16653, 41, -77, 246, 624, keep=(0,)),
        s.bend(176, 395, -74, 332),
        weapon(s, 462),
    )
    yield s.finish(
        "𣪐",
        "左右の三横と縦、右に殳",
        s.bend(59, 418, 385, 796, 56),
        s.bend(79, 267, 456, 669, 55),
        solid(89, 466, 300, 495),
        s.post(92, -76, 466, 57, True),
        solid(106, 362, 452, 392),
        s.post(202, 36, 309, 50, True),
        s.cross(207, 436, 193, 0.42),
        s.cross(218, 410, 55, 0.41),
        s.cross(114, 504, -19, 0.42),
        weapon(s, 462),
    )


def high(s):
    yield s.finish(
        "𣪪",
        "疒の中を一と口に変えて殳を置く",
        s.part("疾", 27175, 49, -76, 512, 831, keep=(0, 2)),
        s.cross(235, 512, 509, 0.42),
        mouth(s, 237, 22, 491, 373),
        weapon(s, 499),
    )
    yield s.finish(
        "𣪾",
        "折れに二つの工と口、右に殳",
        s.bend(56, 414, 460, 789, 53),
        *work(s, 126, 543, 337, 697),
        s.post(114, 230, 506, 53, True),
        solid(144, 452, 451, 479),
        *work(s, 209, 324, 386, 407),
        s.stroke("㇆", 130, -75, 533, 300),
        mouth(s, 173, -7, 339, 218),
        weapon(s, 501),
    )


def open_mortar(s):
    p = s.part("臼", 33186, 97, -69, 495, 322)[0]
    p[0] = start(202, 321)
    p[1] = curve((187, 303), (167, 280), (143, 266))
    p[15:17] = shift(p[15:17], 40, 0)
    p[19:21] = shift(p[19:21], 36, 0)
    p[25:29] = shift(p[25:29], -44, 0)
    p[31:33] = [
        curve((184, 250), (215, 270), (222, 277)),
        curve((234, 274), (239, 278), (243, 283)),
    ]
    return p


def last(s):
    yield s.finish(
        "𣫚",
        "辛の横を二つ増し、下に豕、殳を添える",
        s.part("辛", 39999, 49, 294, 565, 837),
        s.cross(83, 550, 366, 0.43),
        s.part("豕", 38651, 38, -77, 561, 351),
        weapon(s, 540),
    )
    yield s.finish(
        "𣫞",
        "业の下に羊、内に臼の折れ二つ、右に殳",
        s.part("业", 9550, 53, 627, 561, 838),
        s.part("平", 16878, 129, 481, 469, 610, keep=(0, 1)),
        solid(259, -29, 317, 471),
        s.cross(45, 577, 445, 0.46),
        s.cross(95, 525, 349, 0.43),
        open_mortar(s),
        weapon(s, 540),
    )
