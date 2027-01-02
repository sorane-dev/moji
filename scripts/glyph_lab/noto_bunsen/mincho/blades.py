"""Halberds, enclosures, and first forms of the door."""

from .alternates import END, curve, line, remap, shift, start
from .crossed_hands import mu
from .filaments import thread
from .fragments import fit, solid
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .partners import people
from .pits import pit
from .polearms import halberd, slash
from .post_forms import narrow, opening, sloping_head
from .pulses import windy
from .singles import Drawing, ink
from .soils import cap
from .squares import box


def fitted(s, lower=False):
    # Keep the four counters in 田, the central opening of 共, and
    # both final sweeps clear of the diagonals of 戈.
    p = s.glyph("異", 27054)
    field = fit(p[2:7], 75, 238 if lower else 281, 518, 479 if lower else 578)
    gap = 154 if lower else 172
    return [
        field,
        *[
            solid(x, 85 if lower else 110, x + 54, 261 if lower else 302)
            for x in (164, 370)
        ],
        s.cross(75, 348, gap + 17, 0.43),
        s.cross(317, 531, gap + 17, 0.43),
        s.cross(42, 563, 70 if lower else 90, 0.43),
        ink(fit(p[0:1], 323, -26 if lower else -13, 500, 46 if lower else 67), 6, 10),
        ink(fit(p[1:2], 36, -65 if lower else -58, 250, 54 if lower else 74), 9, 9),
    ]


def draw(original):
    s = Drawing(original)
    yield from beginnings(s)
    yield from water(s)
    yield from enclosures(s)
    yield from pieces(s)
    yield from repeated(s)
    yield from variations(s)
    yield from doors(s)


def edge(s, x=572):
    return s.part("戈", 18525, x, -77, 961, 835)


def shield(s):
    return s.part("咸", 12203, 38, -77, 963, 837, keep=(0, 2))


def weapon(s, y=615):
    dot, p = s.glyph("或", 18544)[1::3]
    shift_bar = y - 614
    q = remap(p, lambda x, v: (x, v + shift_bar if 605 <= v < 741 else v))
    q[11:14] = [
        curve((588, 86), (514, 9), (412, -59)),
        line(426, -75),
        curve((516, -31), (589, 45), (654, 133)),
    ]
    q[22:27] = remap(p[22:27], lambda x, v: (x, v + round((v - 207) * shift_bar / 407)))
    return [shift(dot, 0, round(shift_bar * 0.4)), q]


def cold(s):
    return [
        drop(s, 63, 445, 197, 661),
        s.stroke("㇀", 42, 79, 246, 316),
        s.part("咸", 12203, 99, -77, 963, 837, keep=(0, 2)),
    ]


def beginnings(s):
    yield s.finish(
        "𢦬",
        "冫と戊の内側の交差",
        *cold(s),
        s.stroke("㇇", 269, 29, 565, 525),
        drop(s, 280, 162, 552, 397),
    )
    yield s.finish(
        "𢦶",
        "戈の横画の下に工と八",
        *weapon(s),
        s.part("工", 16667, 59, 253, 533, 534),
        *[q for q in (slash(s, 53, -30, 287, 204), drop(s, 347, 44, 516, 193))],
    )
    yield s.finish(
        "𢦹",
        "戌の内側に水",
        shield(s),
        s.cross(244, 540, 486, 0.42),
        ink(s.part("水", 22927, 213, 1, 514, 459), 2, 5),
    )
    yield s.finish(
        "𢦺",
        "从と二、右に戈",
        *[people(s, x, 386, x + 194, 829) for x in (58, 286)],
        s.cross(75, 523, 235, 0.48),
        s.cross(53, 562, 48, 0.54),
        edge(s, 562),
    )
    yield s.finish(
        "𢦻",
        "戈の右に風の外側と二つの山",
        s.part("戈", 18525, 42, -75, 443, 827),
        windy(s, 485),
        s.part("川", 16653, 521, -76, 663, 695, keep=(0,)),
        pit(s, 512, 753, 663, 415),
        pit(s, 492, 739, 371, 107),
    )
    yield s.finish(
        "𢦽",
        "戊の内側に召",
        shield(s),
        ink(s.part("刀", 11138, 224, 342, 558, 557), 6, 4),
        mouth(s, 245, 37, 524, 302),
    )


def water(s):
    yield s.finish(
        "𢦾",
        "戈と幺に土、下を提にする",
        *weapon(s),
        thread(s, 68, 287, 532, 573),
        s.part("坡", 13322, 69, 88, 529, 274, keep=(3,)),
    )
    yield s.finish(
        "𢧆", "戈の左に含", *weapon(s), s.part("含", 11994, 39, 76, 543, 589)
    )
    yield s.finish(
        "𢧌",
        "戈に口、右上がりの横画、壬。壬の頭は左払いで、下は右上がり",
        *weapon(s),
        opening(s, 94, 374, 469, 573),
        ink(s.stroke("㇀", 42, 267, 516, 354), 0, 9),
        narrow(s, 54, 3, 506, 242),
    )
    yield s.finish(
        "𢧝",
        "广の点を卜にして㠯を入れ右に戈",
        s.part("厂", 11750, 45, -72, 541, 682),
        s.upright(281, 622, 844),
        s.cross(302, 513, 712, 0.45),
        s.part("㠯", 3622, 238, -61, 503, 586),
        edge(s, 542),
    )
    yield s.finish(
        "𢧞", "冫と戊の中に舟", *cold(s), s.part("舟", 33254, 270, 34, 587, 612)
    )
    yield s.finish(
        "𢧟",
        "戈に二つの折れと三点、縦画を貫く",
        *weapon(s),
        s.bend(96, 445, 384, 563, 48),
        solid(165, 416, 469, 442),
        s.post(152, 258, 433, 48, True),
        s.bend(180, 485, 149, 292, 48),
        solid(161, 168, 506, 192),
        s.part("川", 16653, 49, -65, 186, 214, keep=(0,)),
        s.post(289, -79, 551, 54),
        *[
            drop(s, x, y, x + 63, y + 54)
            for x, y in ((366, 441), (214, 305), (372, 204))
        ],
    )


def enclosures(s):
    yield s.finish(
        "𢧠",
        "戈の上に縦と日、下に月",
        *weapon(s, 472),
        s.upright(105, 475, 818),
        s.part("日", 20195, 217, 532, 521, 794),
        s.part("月", 20657, 66, -41, 405, 417),
    )
    yield s.finish(
        "𢧤",
        "大を戈の横画の上に置く。下は口と壬で、壬の頭は左払い、下は水平",
        *weapon(s, 484),
        sloping_head(s, 68, 541, 496, 835),
        opening(s, 110, 273, 480, 446),
        narrow(s, 65, 12, 486, 247, level=True),
    )
    p, *q = s.glyph("要", 37277)
    yield s.finish(
        "𢧦",
        "戊の中に要。上の西と下の女の間を空ける",
        shield(s),
        fit([[start(211, 431), *p[21:45], END], *q[:4]], 222, 322, 566, 602),
        ink(fit([[*p[:21], p[46], END], q[4]], 216, 63, 543, 316), 5, 4),
    )

    yield s.finish(
        "𢧰",
        "軍の左と下を囲んで右に戈",
        s.post(62, -43, 831, 54, True),
        s.cross(77, 511, 12, 0.44),
        s.part("軍", 39687, 161, 87, 519, 817),
        edge(s, 513),
    )
    yield s.finish(
        "𢧸",
        "上に十と一、下に屯と日",
        *weapon(s, 512),
        s.upright(289, 529, 839),
        s.cross(81, 515, 712, 0.47),
        s.cross(115, 490, 617, 0.44),
        s.part("屯", 15871, 77, 231, 546, 486),
        s.part("日", 20195, 113, -66, 394, 212),
    )


def tier(s):
    # Insert the uprights below the sloping base of 厶.
    (m,) = mu(s, 47, 337, 563, 604)
    (q,) = s.part("韱", 43822, keep=(3,))
    v = remap(q, lambda x, y: (round((x - 53) * 0.9) + 48, round((y - 20) * 0.73) + 12))
    v[3:5] = shift(v[3:5], -32, 9)
    dot, p = weapon(s, 634)
    lower = (
        m[1:5]
        + [line(204, 406)]
        + v[32:46]
        + v[1:24]
        + [line(387, 423), line(454, 430)]
        + m[6:12]
    )
    main = p[:9] + [line(233, 634)] + lower + [line(313, 634)] + p[9:]
    slot = [start(259, 35), line(259, 411), line(332, 418), line(332, 44), END]
    return dot, main, slot


def pieces(s):
    yield s.finish(
        "𢧹",
        "戈の横画の上に止、下を木にする",
        *weapon(s, 512),
        s.part("止", 22572, 63, 517, 544, 825),
        s.part("步", 22576, 81, 269, 495, 497, keep=(0, 1, 2)),
        s.part("木", 20718, 35, -51, 479, 257),
    )
    yield s.finish(
        "𢧿",
        "戊と臣、内",
        shield(s),
        s.part("臣", 33137, 224, 314, 531, 585),
        ink(s.part("内", 10949, 219, 33, 521, 287), 3, 2),
    )
    yield s.finish(
        "𢨁",
        "戈の内側の韭は上を厶につなぎ、下の横画を右上がりにする",
        *tier(s),
    )
    yield s.finish(
        "𢨂",
        "幺二つと戈の下に正",
        *[thread(s, x, 428, x + 406, 843) for x in (51, 536)],
        s.part("或", 18544, 26, -78, 965, 406, keep=(1, 4)),
        s.part("武", 22578, 43, 27, 486, 175, keep=(3,)),
        s.cross(62, 492, 180, 0.45),
    )
    yield s.finish(
        "𢨇",
        "戈と異。田の下の横画二本の間に空きを確保する",
        *weapon(s, 643),
        *fitted(s),
    )
    p = s.glyph("或", 18544)
    yield s.finish(
        "𢨋",
        "上の或と下で上下左右を反転した或",
        fit(p, 66, 386, 928, 844),
        [remap(q, lambda x, y: (1000 - x, 421 - y)) for q in fit(p, 66, 61, 928, 498)],
    )


def repeated(s):
    yield s.finish(
        "𢨍",
        "合と冈、十、戈",
        s.part("合", 11943, 32, 349, 404, 841),
        s.part("冈", 10953, 64, -62, 395, 321),
        s.upright(461, -79, 822, 57),
        s.cross(373, 604, 509, 0.44),
        edge(s, 627),
    )
    yield s.finish(
        "𢨎",
        "十と戈の間に艸と屯",
        *weapon(s, 539),
        s.upright(272, 547, 841),
        s.cross(76, 478, 686, 0.46),
        s.part("艸", 33467, 41, 267, 533, 527),
        s.part("屯", 15871, 70, 59, 471, 244),
    )
    yield s.finish(
        "𢨏",
        "世の下に冊、右に二払いの戈",
        s.part("世", 9545, 36, 441, 550, 835),
        s.part("冊", 10955, 38, -78, 557, 424),
        fit(halberd(s, 585)[1:], 556, -76, 968, 838),
        drop(s, 837, 674, 943, 805),
        slash(s, 574, 192, 926, 524),
        slash(s, 570, -62, 940, 365),
    )
    yield s.finish(
        "𢨖",
        "卅に横と伐、右に戈",
        s.part("曲", 20615, 96, 488, 522, 828),
        s.cross(49, 562, 448, 0.46),
        s.part("伐", 9897, 46, -76, 537, 416),
        edge(s, 542),
    )
    yield s.finish(
        "𢨗",
        "大と馬、右に戈",
        s.part("大", 14054, 47, 483, 550, 840),
        s.part("馬", 44660, 68, -77, 552, 454),
        edge(s, 556),
    )


def variations(s):
    yield s.finish(
        "𢨛",
        "虒の下を一と豆にし、右に戈",
        s.part("𠂆", 59411, 26, -72, 539, 838),
        *tiger(s, 144, 546, 692, 356),
        s.part("豆", 38628, 259, -31, 552, 315),
        edge(s, 569),
    )
    yield s.finish(
        "𢨜",
        "戈の中に工。下は虫を二つ横に並べる",
        *weapon(s, 632),
        s.cross(69, 515, 553, 0.43),
        solid(258, 455, 319, 581),
        s.cross(44, 550, 439, 0.51),
        *[ink(s.part("虫", 35789, x, 16, x + 241, 401), 8, 4) for x in (28, 292)],
    )

    yield s.finish(
        "𢨞",
        "二横と丷、下に異、右に戈",
        *weapon(s, 526),
        s.cross(125, 469, 765, 0.46),
        s.cross(68, 509, 667, 0.5),
        ink(s.part("丶", 9586, 130, 549, 259, 651), 10, 9),
        ink(s.stroke("㇒", 350, 537, 476, 652), 21, 8),
        *fitted(s, True),
    )
    yield s.finish(
        "𢨟",
        "左は卜の下に囲んだ各、右は咸",
        s.upright(181, 568, 835),
        s.cross(197, 378, 701, 0.47),
        mouth(s, 64, -76, 372, 599),
        ink(s.part("各", 11939, 129, 72, 298, 514), 3, 1),
        s.part("咸", 12203, 394, -75, 967, 839),
    )
    yield s.finish(
        "𢨣",
        "十と戈、左は二つの虫に口",
        *weapon(s, 557),
        s.upright(267, 566, 838),
        s.cross(136, 529, 702, 0.44),
        *[s.part("虫", 35789, x, 135, x + 215, 507) for x in (58, 318)],
        mouth(s, 85, -49, 405, 122),
    )


def door(s):
    p, h = s.part("戶", 18594, 37, 246, 942, 835)
    p[4] = curve((193, 300), (193, 90), (37, -62))
    p[5] = line(52, -75)
    p[6] = curve((224, 68), (250, 256), (258, 469))
    return [p, h]


def doors(s):
    yield s.finish(
        "𢨾",
        "戶の下に横払いと大に点",
        door(s),
        cap(s, 279, 848, 382),
        s.part("大", 14054, 262, -73, 964, 339),
        drop(s, 705, 214, 829, 287),
    )
    yield s.finish(
        "𢩀",
        "戶の下に丹と縦の鉤",
        door(s),
        box(s, 286, -78, 860, 365),
        s.cross(219, 951, 134, 0.54),
        drop(s, 492, 206, 652, 298),
        s.upright(529, -73, 121, 58),
    )
