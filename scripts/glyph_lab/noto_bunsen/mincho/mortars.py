"""Nose, extremity and mortar components."""

from .alternates import END, curve, remap, start
from .bends import flick
from .bowstrings import grip
from .crossed_hands import again
from .fragments import fit, solid
from .granaries import cross_piece
from .lips import drop
from .mesh import mortar
from .mouths import low
from .outstretched import branches
from .pits import pit
from .platters import surround
from .roots import tail
from .silk import cord
from .singles import Drawing, collect, ink
from .soils import cap, floor
from .sprouts import shelter
from .squares import box
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from spread(s)
    yield from bowls(s)
    yield from tongue(s)
    yield from repeated(s)
    yield from tall(s)
    yield from offset(s)
    yield from hands(s)
    yield from ear(s)
    yield from nested(s)
    yield from bottom(s)


def first(s):
    yield s.finish(
        "𦤍",
        "自の下に二横、凵、中央に縦",
        s.part("自", 33151, 205, 340, 844, 837),
        s.cross(128, 848, 277, 0.56),
        s.cross(42, 950, 144, 0.57),
        pit(s, 204, 808, 97, -71),
        solid(465, -12, 530, 294),
    )
    p = s.part("覺", 37373, 56, -71, 652, 837)
    p[2] = (
        p[2][:12]
        + remap(p[2][12:20], lambda x, y: (x + 312, y - 33 if y > 65 else y))
        + p[2][20:]
    )
    yield s.finish(
        "𦤲", "覺の右下を延ばして自を収める", p, s.part("自", 33151, 671, 100, 951, 838)
    )
    yield s.finish(
        "𦤴",
        "凵の内に交差と一、下に土",
        pit(s, 116, 899, 813, 231),
        s.part("㐅", 2451, 238, 438, 727, 816),
        s.cross(211, 786, 359, 0.5),
        *floor(s, 211),
    )
    p = s.glyph("瓜", 26766)[0]
    p = (
        remap(p[:19], lambda x, y: (round(x * 0.59) + 21, y))
        + [curve((460, 203), (483, 35), (887, -74))]
        + p[20:22]
        + [curve((557, 74), (478, 252), (468, 754))]
        + remap(p[23:], lambda x, y: (round(x * 0.59) + 37, y))
    )
    yield s.finish(
        "𦤻", "瓜の右側の斜画を延ばし上に至", p, s.part("至", 33166, 601, 185, 964, 793)
    )


def spread(s):
    yield s.finish(
        "𦥆",
        "丰に撇、左右に払い、下は至",
        cap(s, 122, 872, 832),
        solid(465, 508, 531, 769),
        s.cross(164, 847, 645, 0.47),
        s.cross(61, 943, 534, 0.54),
        ink(s.stroke("㇒", 52, 205, 514, 554), 6, 7),
        ink(s.stroke("㇏", 475, 223, 951, 514), 4, 4),
        drop(s, 138, 343, 287, 458),
        *[
            ink(s.stroke("㇒", x, b, x + 142, b + 132), 9, 4)
            for x, b in ((579, 393), (705, 302))
        ],
        s.part("至", 33166, 141, -53, 866, 297),
    )
    yield s.finish(
        "𦥒",
        "凵の中に二本の短い縦、それぞれの側に横二本",
        pit(s, 115, 918, 827, -72),
        *[s.upright(x, 435, 826) for x in (351, 604)],
        solid(139, 482, 387, 510),
        solid(633, 482, 889, 510),
        s.cross(131, 449, 275, 0.53),
        solid(567, 278, 895, 306),
    )


def bucket(s, x=132, b=-77, r=904, t=786):
    p = s.glyph("臼", 33186)[0]
    return fit([p[:19] + p[21:24] + p[29:]], x, b, r, t)


def twin(s, x=126, b=-72, r=917, t=465):
    h = (t - b) // 4
    m = (x + r) // 2
    return [
        bucket(s, x, b, r, t),
        *[
            v
            for y in (b + h + 30, b + 2 * h + 25)
            for v in (
                s.cross(x + 38, m - 36, y, 0.43),
                solid(m + 34, y, r - 49, y + 26),
            )
        ],
    ]


def bowls(s):
    yield s.finish(
        "𦥓",
        "臼の内側を交差に",
        bucket(s, 155, -72, 881, 827),
        ink(s.part("㐅", 2451, 246, 82, 731, 651), 3, 3),
    )
    yield s.finish(
        "𦥔",
        "臼の間に縦を一本通す",
        *mortar(s, 121, 893, 97, 824),
        s.upright(465, -76, 836),
    )
    yield s.finish(
        "𦥙",
        "臼の間を通した斜画と払いが交差",
        *mortar(s, 105, 898, 314, 812),
        s.stroke("㇂", 458, -59, 951, 837),
        ink(s.stroke("㇒", 89, -63, 819, 230), 4, 6),
    )
    yield s.finish(
        "𦥠",
        "臼の下に二縦と又",
        s.part("舃", 33198, 126, 429, 907, 831, keep=(5,)),
        fit(collect(low(s)), 64, -68, 951, 408),
    )


def tongue(s):
    p = s.glyph("勹", 11526)[0]
    yield s.finish(
        "𦥢",
        "短い勹の下で臼の内を二横ずつにする",
        remap(
            fit([p], 54, 535, 873, 838)[0],
            lambda x, y: (x, y - (110 if x < 155 and y < 720 else 0)),
        ),
        *twin(s, t=555),
    )
    yield s.finish(
        "𦥥",
        "臼の左上を狭くし右は朿の右払いを除く",
        s.part("臼", 33186, 60, -63, 406, 813),
        s.cross(416, 957, 666, 0.55),
        s.upright(686, -78, 837),
        s.part("冂", 10946, 482, 237, 934, 584),
        ink(s.stroke("㇒", 408, -45, 714, 491), 11, 4),
    )
    yield s.finish(
        "𦥫",
        "二本の横と縦、臼の内側には二横ずつ",
        s.cross(126, 877, 773, 0.65),
        s.cross(48, 967, 640, 0.6),
        solid(468, -9, 532, 780),
        *twin(s, t=597),
    )
    yield s.finish(
        "𦥮",
        "上は向き合う両側に縦を加え、下に臼の両側",
        *open_sides(s, 137, 897, 399, 837, 438, 580),
        *[s.upright(x, 364, 732, 56) for x in (369, 590)],
        *mortar(s, 139, 891, -66, 329),
    )


def open_sides(s, x, r, b, t, a, c):
    p, q = s.glyph("𦥑", 60853)
    return [fit([p[:13] + p[17:]], x, b, a, t), fit([q[:14] + q[16:]], c, b, r, t - 12)]


def repeated(s):
    yield s.finish(
        "𦥲",
        "撇と止、上に横一、下に臼",
        cap(s, 120, 899, 835),
        s.cross(61, 936, 609, 0.63),
        s.cross(46, 955, 421, 0.53),
        s.cross(488, 826, 511, 0.48),
        solid(468, 439, 531, 787),
        s.upright(204, 440, 570),
        s.part("臼", 33186, 124, -71, 914, 390),
    )
    yield s.finish(
        "𦥴",
        "人の下に十を交え、臼の上へ払う",
        shelter(s, 534, 829),
        s.upright(467, 407, 688),
        s.cross(173, 841, 568, 0.54),
        s.cross(74, 928, 432, 0.5),
        ink(s.stroke("㇒", 73, 228, 374, 557), 5, 4),
        ink(s.stroke("㇏", 622, 237, 944, 534), 5, 4),
        s.part("臼", 33186, 133, -75, 887, 358),
    )
    yield s.finish(
        "𦥸",
        "與の上部の下に二つの十",
        *with_hands(s, 416),
        s.stroke("㇓", 36, -65, 356, 353),
        s.upright(649, -72, 348),
        s.cross(65, 452, 177, 0.55),
        s.cross(543, 972, 181, 0.54),
    )


def with_hands(s, b):
    a, p = s.glyph("𦥑", 60853)
    q = s.glyph("與", 33203)[2]
    return [
        fit([a], 137, b, 352, 818),
        fit([p], 668, b, 875, 813),
        fit([[start(613, 208)] + q[24:44] + [END]], 392, b, 636, 832),
        fit([[start(450, 208)] + q[45:49] + [END]], 389, b, 477, b + (812 - b) // 3),
    ]


def tall(s):
    yield s.finish(
        "𦥹",
        "臼の下に横、間から左に払い、下に手",
        *[
            fit([p], x, 501, x + 244, 814)
            for x, p in zip((117, 652), s.glyph("𦥑", 60853))
        ],
        s.cross(89, 925, 442, 0.48),
        ink(s.stroke("㇓", 46, 271, 547, 842), 7, 3),
        ink(s.stroke("㇏", 625, 289, 954, 460), 7, 4),
        s.part("手", 18640, 112, -76, 826, 285),
    )
    yield s.finish(
        "𦥺",
        "冂と撇、臼の両側から長い縦画を交差",
        surround(s, 569, 746, 150, 876),
        flick(s, 484, 708),
        *[
            fit([p], x, 114, x + 237, 548)
            for x, p in zip((120, 664), s.glyph("𦥑", 60853))
        ],
        solid(179, 573, 409, 600),
        solid(556, 573, 831, 600),
        s.stroke("㇓", 50, -66, 648, 640),
        ink(s.stroke("㇏", 367, -64, 958, 615), 6, 3),
    )
    yield s.finish(
        "𦥼",
        "上の冂と左右の三横、下で払う",
        surround(s, 591, 801, 129, 909),
        *[
            fit([p], x, 237, x + 245, 569)
            for x, p in zip((109, 654), s.glyph("𦥑", 60853))
        ],
        s.bend(151, 405, 236, 637, 54),
        s.post(548, 229, 640, 54, True),
        solid(570, 589, 865, 615),
        ink(s.stroke("㇒", 59, -66, 793, 221), 7, 7),
        ink(s.stroke("㇏", 220, -69, 939, 212), 8, 6),
    )


def offset(s):
    yield s.finish(
        "𦥽",
        "午に二縦と又を添え、下に臼",
        *noon(s),
        *split(s),
        s.part("臼", 33186, 125, -73, 910, 280),
    )
    yield s.finish(
        "𦥾",
        "屰の下に二横ずつの臼",
        s.part("屰", 15873, 45, 355, 957, 831),
        *twin(s, t=396),
    )
    yield s.finish(
        "𦦀",
        "上と下に臼の両側、間を一つの縦画が通る",
        *mortar(s, 133, 871, 379, 822),
        *mortar(s, 128, 883, -45, 363),
        s.upright(470, -76, 835),
    )
    yield s.finish(
        "𦦁",
        "上の臼の両側の下に同形と乚",
        *mortar(s, 132, 902, 432, 824),
        *mortar(s, 122, 889, 39, 416),
        s.part("乚", 9634, 467, -61, 960, 441),
    )


def noon(s):
    return [
        ink(s.stroke("㇒", 91, 599, 305, 820), 7, 5),
        s.cross(225, 900, 723, 0.6),
        s.cross(48, 954, 593, 0.52),
    ]


def split(s):
    return [
        solid(468, 297, 527, 754),
        s.upright(165, 407, 556, 58),
        s.stroke("㇀", 43, 382, 365, 490),
        ink(s.stroke("㇓", 84, 279, 383, 564), 6, 3),
        again(s, 551, 295, 943, 541),
    ]


def hands(s):
    yield s.finish(
        "𦦂",
        "臼の下の八が二つ目の臼にかかる",
        s.part("臼", 33186, 129, 495, 883, 814),
        ink(s.stroke("㇒", 33, 202, 362, 490), 6, 3),
        ink(s.stroke("㇏", 635, 225, 961, 480), 5, 5),
        s.part("臼", 33186, 146, -78, 884, 336),
    )
    yield s.finish(
        "𦦆",
        "臼の下に大と糸",
        s.part("臼", 33186, 117, 515, 894, 813),
        s.cross(57, 954, 457, 0.54),
        ink(s.stroke("㇒", 46, 272, 435, 543), 8, 5),
        ink(s.stroke("㇏", 570, 262, 954, 483), 7, 6),
        ink(cord(s, 136, -74, 886, 379), 3, 3),
    )
    yield s.finish(
        "𦦉",
        "臼の間に囟、下に大",
        *grip(s, 108, 904, 266, 818),
        s.part("囟", 13127, 342, 310, 662, 843),
        branches(s, t=275),
    )


def ear(s):
    yield s.finish(
        "𦦊",
        "左の臼に横二本ずつ、右に男",
        *twin(s, 53, -68, 384, 813),
        s.part("男", 26964, 381, -67, 969, 811),
    )
    yield s.finish(
        "𦦓",
        "人の下に十と又、臼には二横ずつ",
        shelter(s, 543, 829),
        s.cross(201, 827, 613, 0.43),
        *split(s),
        *twin(s, t=270),
    )
    yield s.finish(
        "𦦝",
        "臼に冂と二横と縦、下は冂の内に交差と丅",
        *centre(s),
        box(s, 121, -71, 927, 382),
        *cross_piece(s, 260, 132, 738, 315),
        s.cross(215, 760, 86, 0.46),
        s.post(460, -72, 105),
    )


def centre(s):
    return [
        *grip(s, 167, 862, 373, 822),
        surround(s, 401, 825, 382, 631),
        solid(402, 657, 602, 685),
        solid(406, 569, 608, 598),
        solid(472, 408, 523, 581),
    ]


def nested(s):
    yield s.finish(
        "𦦞",
        "臼の中に二横と縦、下は冖と儿に丅",
        *centre(s),
        veil(s, 46, 210, 959, 437),
        s.part("儿", 10839, 204, 154, 825, 387),
        s.cross(112, 908, 98, 0.55),
        s.post(469, -75, 119),
    )
    yield s.finish(
        "𦦥",
        "臼の間に囟、冖に甘",
        *grip(s, 113, 909, 423, 813),
        s.part("囟", 13127, 353, 470, 659, 840),
        veil(s, 47, 325, 954, 466),
        s.part("甘", 26920, 70, -76, 929, 360),
    )
    yield s.finish(
        "𦦩",
        "臼の間に缶、冖に夗",
        *grip(s, 137, 889, 469, 814),
        s.part("缶", 31707, 340, 481, 666, 836),
        veil(s, 43, 313, 953, 496),
        s.part("夗", 14032, 45, -68, 942, 378),
    )


def bottom(s):
    yield s.finish(
        "𦦫",
        "二つ重ねた臼の間に亏、下に一と八",
        *[v for y in (264, 554) for v in grip(s, 145, 890, y, y + 274)],
        ink(s.part("亏", 9704, 345, 288, 671, 816), 5, 3),
        *tail(s, 166),
    )
    yield s.finish(
        "𦦬",
        "臼の間に古、下に月と左右の払い",
        *grip(s, 99, 925, 441, 814),
        s.part("古", 11899, 326, 467, 677, 837),
        *[ink(s.stroke("㇒", 52, y, 349, y + 233), 8, 5) for y in (-41, 107)],
        s.part("月", 20657, 332, -77, 704, 410),
        *[drop(s, 705, y, 939, y + 220) for y in (-31, 164)],
    )
