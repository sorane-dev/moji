"""Stacks of fire and paired torches."""

from .alternates import END, curve, line, remap, shift, start
from .brine import salt_boxes
from .chambers import paired
from .crossed_hands import again
from .estuaries import spice, top
from .forests import crosses, work
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import net, people
from .prods import knock
from .singles import Drawing, ink
from .soils import cap
from .strides import veil
from .sunshine import sun
from .tides import open_legs
from .torches import coal, embers, flame


def draw(original):
    s = Drawing(original)
    yield from higher(s)
    yield from oaths(s)
    yield from upper_fires(s)
    yield from gates(s)
    yield from jars(s)
    yield from blades(s)
    yield from new(s)
    yield from beams(s)
    yield from embers_below(s)
    yield from claws(s)


def higher(s):
    yield s.finish(
        "𤏀",
        "短い払いと縦、左右に二つずつ人を並べ、下を厂と火にする",
        cap(s, 144, 879),
        solid(457, 387, 525, 775),
        *[people(s, x, y, x + 322, y + 131) for x in (90, 575) for y in (435, 584)],
        s.part("厂", 11750, 47, -79, 935, 416),
        coal(s, 210, -75, 958, 331),
    )
    yield s.finish(
        "𤏾",
        "火と刑、その下に酉",
        flame(s, 305),
        s.part("刑", 11163, 323, 422, 942, 835),
        s.part("酉", 40961, 312, -77, 958, 390),
    )
    yield s.finish("𤐗", "火、昚の下に火", flame(s, 309), *sun_fire(s, 326))
    yield s.finish(
        "𤐲",
        "火、日と共に手を重ねる",
        flame(s, 344),
        sun(s, 597, 809, 397, 891),
        s.part("共", 10923, 316, 173, 964, 631, keep=(2, 3, 0, 1)),
        s.part("亅", 9693, 481, -78, 679, 331),
        cap(s, 438, 731, 280),
        *[s.cross(360, 944, y, 0.45) for y in (47, 132)],
    )


def sun_fire(s, x):
    a, p, h, j = s.part("昚", 20274, x, 270, 966, 838)
    return [[shift(a, -14, -9), p, h, j], coal(s, x + 7, -75, 966, 247)]


def coal_marks(s, x=73, r=931, t=160):
    return ink(s.part("灬", 24714, x, -74, r, t), 4, 3)


def oaths(s):
    yield s.finish(
        "𤐳",
        "二つの交差の下に有、右に攵、下に四点",
        *crosses(s, 83, 556, 506, 830),
        s.part("有", 20658, 55, 164, 536, 587),
        fit(knock(s), 460, 116, 969, 825),
        coal_marks(s, t=119),
    )
    yield s.finish(
        "𤑂",
        "厂に二つの火、右に夕と戈",
        s.part("厂", 11750, 43, -75, 570, 810),
        *[embers(s, 211, y, 514, y + 321) for y in (-38, 352)],
        s.part("夕", 14028, 508, 390, 953, 836),
        ink(s.part("戈", 18525, 496, -75, 967, 401), 4, 4),
    )
    yield s.finish(
        "𤑆",
        "火偏の横は廿に口。縦画を左右に払い、両側に点と短い払い。下は土",
        ink(flame(s, 312), 6, 2),
        *grass(s, 318, 580, 966, 836),
        ink(mouth(s, 393, 348, 898, 557), 1, 4),
        ink(fit([open_legs(s)], 327, 116, 965, 634), 6, 8),
        ink(drop(s, 414, 188, 502, 302), 11, 5),
        ink(s.stroke("㇒", 741, 205, 876, 303), 12, 7),
        ink(s.part("土", 13234, 355, -57, 876, 190), 0, 3),
    )
    yield s.finish(
        "𤑊",
        "左は彡の下に止、右に夆。その下は四点",
        *[ink(s.stroke("㇒", 41, y, 421, y + 145), 9, 12) for y in (420, 557, 696)],
        ink(s.part("止", 22572, 59, 175, 431, 426), 4, 6),
        ink(s.part("夆", 13994, 416, 157, 973, 839), 4, 4),
        ink(coal_marks(s, t=132), 5, 6),
    )


def upper_fires(s):
    yield s.finish(
        "𤑌",
        "上に左払いを出した人と工。その下は二点ずつの朋と四点",
        broad(s, 558, 43, 961, 843),
        *work(s, 317, 510, 698, 621),
        ink(s.part("朋", 62301, 77, 127, 931, 485, variant=1), 0, 4),
        coal_marks(s, x=54, r=954, t=105),
    )

    yield s.finish(
        "𤑣",
        "火、丙の下に二つの内と一",
        flame(s, 339),
        s.part("丙", 9549, 312, 417, 956, 821),
        s.cross(342, 971, 350, 0.45),
        *[ink(s.part("内", 10949, x, -80, x + 261, 373), 4, 3) for x in (391, 694)],
    )
    yield s.finish(
        "𤑤",
        "厂の内側に亻と鳥、下を火とする",
        s.part("厂", 11750, 46, -74, 934, 828),
        s.part("亻", 9780, 219, 222, 411, 719),
        s.part("鳥", 46081, 391, 241, 965, 730),
        coal(s, 202, -79, 954, 227),
    )
    yield s.finish(
        "𤑥",
        "火、日と出の下を八と丰にする",
        flame(s, 332),
        *upright(s),
        *[
            ink(fit([q], x, 218, x + 277, 387), 6, 5)
            for x, q in zip((324, 688), s.glyph("共", 10923)[1::-1])
        ],
        s.part("丰", 9576, 337, -77, 948, 258),
    )


def upright(s):
    return [
        sun(s, 602, 829, 403, 889),
        *[s.upright(x, 489, 573, 52) for x in (410, 829)],
        solid(420, 516, 868, 542),
        s.upright(608, 384, 582),
        *[s.upright(x, 345, 471, 55) for x in (377, 852)],
        solid(390, 376, 880, 403),
    ]


def gates(s):
    yield s.finish(
        "𤑨",
        "者の両脇に弓、下に火",
        *[s.part("弓", 17194, x, 275, x + 259, 807) for x in (46, 702)],
        s.part("者", 32129, 277, 259, 694, 845),
        coal(s, t=234),
    )
    yield s.finish(
        "𤑴",
        "火、亠と口に日を重ね下に二縦と干",
        flame(s, 325),
        s.part("衰", 36671, 344, 721, 946, 842, keep=(0,)),
        mouth(s, 431, 530, 858, 696),
        sun(s, 275, 508, 406, 908),
        *[s.upright(x, 135, 262, 52) for x in (452, 747)],
        *[s.cross(343, 963, y, 0.41) for y in (46, 173)],
        s.upright(607, -78, 186, 56),
    )
    yield s.finish(
        "𤑼",
        "火と日、縦の左右に人を二つずつ、下を亏とする",
        flame(s, 349),
        sun(s, 579, 818, 407, 896),
        *stack(s, False),
    )
    yield s.finish(
        "𤒁",
        "火、日と出と大、下は縦鉤と三点",
        flame(s, 337),
        *upright(s),
        ink(broad(s, 127, 321, 963, 403), 3, 4),
        s.part("小", 15709, 371, -75, 794, 132),
        drop(s, 809, -26, 926, 121),
    )


def stack(s, slash):
    return [
        *[
            people(s, x, y, x + 227, y + 120)
            for x in (353, 691)
            for y in ((235, 367) if slash else (314, 451))
        ],
        solid(602, 174 if slash else 226, 659, 481 if slash else 624),
        s.part("亏", 9704, 324, -77, 953, 206 if slash else 263, keep=(1,)),
    ]


def jars(s):
    yield s.finish(
        "𤒂",
        "左は止と日と火、右は隹",
        s.part("止", 22572, 37, 588, 439, 837),
        sun(s, 287, 554, 68, 407),
        embers(s, 41, -64, 416, 235),
        s.part("隹", 43176, 416, -79, 965, 836),
    )
    yield s.finish(
        "𤒉", "上は或、下に逆向きの払いと口、四点", *double(s), coal_marks(s, t=106)
    )
    yield s.finish("𤒓", "上は或、下に逆向きの払いと口、火", *double(s), coal(s, t=110))


def double(s):
    p = s.glyph("或", 18544)
    return [
        fit(p, 62, 508, 957, 837),
        [remap(q, lambda x, y: (1000 - x, 590 - y)) for q in fit(p, 62, 104, 957, 432)],
    ]


def blades(s):
    yield s.finish(
        "𤒧",
        "左に炙、右に昚と火",
        ink(s.part("炙", 24807, 51, -71, 403, 836), 5, 3),
        *sun_fire(s, 422),
    )
    yield s.finish(
        "𤒫",
        "火、日の下に払い、縦の左右に人を二つずつ、下は亏",
        flame(s, 329),
        sun(s, 614, 827, 370, 923),
        cap(s, 356, 895, 587),
        *stack(s, True),
    )
    yield s.finish(
        "𤒾",
        "火と𦥑、内に囟、下は一と火",
        flame(s, 280),
        *top(s, 376),
        s.cross(288, 940, 304, 0.5),
        coal(s, 318, -79, 933, 275),
    )
    yield s.finish(
        "𤓄",
        "火、木の下に冖、鬯と又",
        flame(s, 291),
        s.part("木", 20718, 329, 558, 961, 841),
        veil(s, 339, 405, 962, 563),
        spice(s, 329, -72, 627, 412),
        again(s, 633, -75, 964, 418),
    )


def new(s):
    yield s.finish(
        "𤓅",
        "左に囲いと丷、その下に二つの火、右に尸と二つの几",
        mouth(s, 59, 516, 456, 825),
        solid(228, 547, 282, 785),
        drop(s, 141, 606, 201, 742),
        ink(s.stroke("㇒", 302, 604, 363, 746), 7, 2),
        *[embers(s, 41, y, 462, y + 258) for y in (-71, 229)],
        *adjacent(s),
    )
    yield s.finish(
        "𤓊",
        "火、日の下に出と大、短い横を重ね、下は口",
        flame(s, 288),
        *upright(s),
        ink(broad(s, 209, 313, 960, 367), 2, 4),
        *[s.cross(436, 873, y, 0.39) for y in (108, 165, 222)],
        mouth(s, 399, -77, 905, 78),
    )
    yield s.finish(
        "𤓐",
        "是の下部を左に寄せ、右に㷦",
        is_part(s),
        sun(s, 437, 827, 82, 386),
        s.part("㷦", 5179, 438, 71, 932, 832),
    )
    yield s.finish(
        "𤓚",
        "火、羊の下に秀と戈の鉤、下は四点",
        flame(s, 267),
        *grain(s),
        coal_marks(s, 312, 945, 102),
    )


def grain(s):
    d, p = s.glyph("羊", 31866)
    a, q = fit([d, p[:6] + p[11:]], 278, 517, 949, 839)
    p = ink(s.stroke("㇒", 597, 121, 902, 301), 6, 4)
    return [
        [shift(a, 0, 13), q],
        s.part("秀", 28948, 290, 132, 655, 536),
        ink(s.stroke("㇂", 697, 103, 964, 528), 4, 4),
        s.cross(577, 947, 321, 0.41),
        p,
        drop(s, 812, 391, 889, 455),
    ]


def adjacent(s):
    h, p = s.part("尸", 15778, 448, 277, 949, 827)
    p[4:9] = shift(p[4:9], 0, -35)
    h = remap(h, lambda x, y: (x, y - 33 if y < 719 else y))
    return [
        [h, p],
        s.part("几", 11093, 546, 253, 965, 564),
        s.part("几", 11093, 484, -72, 961, 226),
    ]


def is_part(s):
    p = s.part("是", 20306, 49, -76, 958, 445, keep=(3,))[0]
    p[:4] = [
        start(144, 265),
        curve((143, 148), (118, 21), (49, -66)),
        line(63, -76),
        curve((112, -33), (157, 32), (175, 127)),
    ]
    p[4] = curve((231, -34), (372, -52), (633, -52))
    p[9:26] = [
        curve((486, 7), (386, 13), (314, 31)),
        line(314, 169),
        line(389, 169),
        curve((405, 169), (415, 172), (418, 185)),
        line(359, 238),
        line(332, 198),
        line(314, 198),
        line(314, 342),
        line(391, 342),
        curve((405, 342), (416, 349), (419, 357)),
        line(356, 413),
        line(324, 371),
        line(56, 371),
        line(66, 342),
        line(256, 342),
        line(256, 57),
        curve((224, 82), (196, 116), (184, 156)),
    ]
    p[26:28] = [line(198, 233), curve((219, 233), (231, 238), (235, 253))]
    return p


def beams(s):
    yield s.finish(
        "𤓠",
        "火偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        flame(s, 311),
        *salt_boxes(s, 356, 945, 427, 836),
    )
    yield s.finish(
        "𤓡",
        "火、爫と罒、下に鬯と又",
        flame(s, 311),
        s.part("爫", 25632, 324, 653, 956, 839),
        *net(s, 364, 427, 926, 636),
        spice(s, 342, -68, 651, 383),
        again(s, 670, -72, 973, 383),
    )
    yield s.finish(
        "𤓤",
        "虍に夂と几を左右に並べ、下に火",
        *[s.part("處", 35739, x, 189, x + 413, 834) for x in (59, 519)],
        coal(s, t=155),
    )


def embers_below(s):
    yield s.finish(
        "𤓥",
        "亠に目を二つ、冖と林、下は四点",
        s.part("衰", 36671, 107, 730, 891, 843, keep=(0,)),
        *[s.part("目", 27746, x, 436, x + 300, 710) for x in (181, 550)],
        veil(s, 58, 308, 951, 466),
        s.part("林", 20875, 84, 99, 938, 372),
        coal_marks(s, 112, 885, 95),
    )
    yield s.finish(
        "𤓦",
        "火、艹と日、横に大、下は里の上に丷と四点",
        flame(s, 286),
        *paired(s, 293, 932, 684, 839),
        sun(s, 459, 665, 393, 859),
        ink(broad(s, 320, 302, 968, 498), 2, 3),
        ink(s.part("黑", 46944, 342, -72, 934, 322), 3, 3),
    )
    yield s.finish(
        "𤓫",
        "中に豕。外側の縦画に左右三つずつの囲みをつなぎ、内側の縦画を分ける",
        ink(s.part("豕", 38651, 302, 261, 685, 620), 4, 4),
        ink(s.stroke("㇒", 266, 605, 416, 792), 13, 3),
        s.cross(447, 614, 771, 0.54),
        ink(s.stroke("㇏", 538, 629, 713, 790), 8, 8),
        s.post(56, 228, 770, 54, True),
        s.part("乊", 9612, 70, 744, 267, 817, keep=(2,)),
        s.bend(741, 889, 225, 783, 54),
        *[block(s, x, y) for x in (56, 741) for y in (268, 436, 606)],
        ink(s.part("火", 24711, 38, -76, 965, 229), 4, 12),
    )


def block(s, x, y):
    return [
        s.bend(x + 20, x + 130, y - 14, y + 91, 47)
        if x < 500
        else s.post(x, y - 14, y + 102, 48, True),
        *([] if x < 500 else [solid(x + 27, y + 76, x + 167, y + 102)]),
        solid(x + 24, y, x + 157, y + 26),
    ]


def claws(s):
    p = s.part("丂", 9513, 62, -75, 934, 478)[0]
    yield s.finish(
        "𤓳",
        "爫の下に縦と丂",
        s.part("爫", 25632, 81, 560, 909, 839),
        s.cross(65, 947, 410, 0.65),
        s.upright(464, 419, 525, 61),
        [start(326, 384)] + p[3:19] + [line(410, 356), END],
    )
