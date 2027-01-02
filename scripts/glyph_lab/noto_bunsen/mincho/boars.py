"""Valley, bean and boar variants."""

from .alternates import END, curve, line, remap, start
from .bends import flick
from .chambers import paired
from .crossed_hands import again
from .farms import plot
from .folded import cloak
from .fragments import fit, solid
from .granaries import cross_piece
from .horns import said, word
from .jade import bar
from .lips import drop
from .moths import twin_bugs
from .mouths import mouth
from .partners import people
from .pits import pit
from .platters import surround
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .squares import box
from .sunshine import sun


def boar(s, r=414):
    return s.part("豤", 38680, 43, -73, r, 818, keep=(4,))


def beast(s, r=432):
    return s.part("貊", 38739, 39, -73, r, 834, keep=(0, 1, 2, 6))


def body(s, x, b, r, t):
    p = s.glyph("豕", 38651)[0]
    return fit(
        [[start(443, 710)] + p[10:30] + [END], p[:3] + [line(541, 710)] + p[31:]],
        x,
        b,
        r,
        t,
    )


def curved_hook(s, x, b, r, t):
    p = s.glyph("司", 11925)[1]
    return remap(
        p,
        lambda u, v: (
            (
                r + round((u - 872) * (0.70 if r - x < 210 and v < 300 else 0.89))
                if u >= 600
                else x + round((u - 89) * 0.91)
            ),
            (t + v - 822 if v > 300 else b + v + 77),
        ),
    )


def step(s, x, b, r, t):
    w = (r - x) // 3
    return [
        s.post(x, b, t),
        s.bend(x + 41, x + w, t - 367, t - 23, 54),
        s.post(r - w - 44, t - 366, t, 54),
        curved_hook(s, r - w - 13, b, r, t),
        solid(x + w + 17, t - 312, r - w - 12, t - 282),
    ]


def parade(s, x, b, r, t, sep):
    return [
        people(s, u, y, u + (r - x) // 2 - sep, y + (t - b) // 2 - 14)
        for u in (x, (r + x) // 2 + sep)
        for y in (b, (b + t) // 2)
    ]


def pace(s, x, b, r, t):
    p = s.glyph("足", 39197)[1]
    return fit([p[:16] + [line(533, 442), line(467, 442)] + p[32:]], x, b, r, t)


def arms(s, x, b, r, t):
    return [
        s.part("彑", 17323, x, (b + t) // 2, r, t),
        *out(s, x, b, r, (b + t) // 2 + 14),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧭩",
        "言偏の横の難の左に土を足す",
        said(s, 362),
        s.part("廿", 17159, 384, 594, 921, 825),
        mouth(s, 430, 333, 864, 582),
        ink(s.stroke("㇓", 376, 99, 708, 646), 9, 5),
        ink(s.stroke("㇏", 648, 144, 938, 329), 10, 6),
        ink(s.stroke("㇒", 399, 190, 536, 308), 8, 6),
        s.part("土", 13234, 374, -47, 955, 124),
    )
    yield s.finish(
        "𧭪",
        "言偏に艹と一、四人に二縦",
        said(s, 338),
        s.part("艹", 33469, 345, 649, 938, 837),
        s.cross(359, 951, 577),
        *parade(s, 362, 158, 951, 554, 9),
        *[s.upright(x, -72, 174) for x in (461, 765)],
    )
    yield s.finish(
        "𧭭",
        "爿の右の厂に倠と言",
        s.upright(69, 387, 755),
        solid(91, 428, 241, 459),
        ink(s.stroke("㇓", 95, -67, 292, 836), 10, 6),
        ink(s.stroke("㇓", 32, -22, 172, 445), 6, 7),
        s.cross(262, 956, 737),
        s.part("倠", 10308, 302, 292, 943, 678),
        word(s, 274, 256, -78, 953),
    )
    yield s.finish(
        "𧭳",
        "三つの可の下に言",
        *[
            ink(s.part("可", 11913, x, y, x + w, y + 228), 4, 5)
            for x, y, w in ((177, 593, 654), (52, 345, 415), (500, 345, 432))
        ],
        word(s, 322),
    )
    yield s.finish(
        "𧮉",
        "言偏に二つの十と四つの人、下に丂",
        said(s, 343),
        *paired(s, 361, 948, 684, 837),
        cap(s, 411, 915, 684),
        solid(631, 278, 688, 638),
        *parade(s, 351, 297, 969, 596, 53),
        s.part("丂", 9513, 348, -68, 953, 258),
    )
    yield s.finish(
        "𧮏",
        "言偏に臼と囟と禸",
        said(s, 371),
        s.part("臼", 33186, 419, 633, 907, 834),
        mouth(s, 448, 313, 910, 592),
        *cross_piece(s, 543, 375, 779, 525),
        flick(s, 626, 553),
        s.part("禸", 28931, 414, -67, 946, 361),
    )
    yield s.finish(
        "𧮙",
        "丷と廾、田の右に殳の下に言",
        drop(s, 87, 736, 180, 821),
        ink(s.stroke("㇒", 401, 730, 499, 820), 6, 5),
        *[s.upright(x, 692, 838, 51) for x in (189, 326)],
        s.cross(41, 526, 690, 0.55),
        drop(s, 126, 605, 220, 709),
        ink(s.stroke("㇒", 351, 593, 440, 695), 5, 4),
        s.cross(67, 508, 600, 0.51),
        s.cross(40, 527, 535, 0.48),
        plot(s, 96, 316, 487, 519),
        solid(260, 503, 309, 607),
        s.part("殳", 22694, 537, 318, 944, 812),
        word(s, 301),
    )
    yield s.finish(
        "𧮥",
        "三口に二つの舌、下に言",
        *[sun(s, 638, 812, x, x + 234) for x in (75, 378, 683)],
        *[ink(s.part("舌", 33215, x, 278, x + 416, 615), 3, 4) for x in (55, 524)],
        word(s, 282),
    )
    yield s.finish(
        "𧮨",
        "言偏に𧞻。中央は左に工を挟む折れ、右に爻",
        said(s, 318),
        *cloak(s, 341),
    )

    yield s.finish(
        "𧮷",
        "谷に曲がりと出の内の縦",
        ink(s.part("谷", 38595, 34, -54, 442, 825), 6, 3),
        ink(s.part("⺄", 1360, 441, -63, 962, 832), 6, 5),
        pit(s, 503, 757, 600, 357),
        pit(s, 494, 756, 334, 69),
        ink(s.stroke("㇓", 391, -75, 669, 722), 7, 6),
    )
    yield s.finish(
        "𧮼",
        "亠と凶の下の冂に谷",
        bar(s, 58, 704, 934, 833),
        s.part("凶", 11119, 166, 384, 817, 683),
        box(s, 117, -65, 896, 410),
        s.part("谷", 38595, 197, -43, 788, 330),
    )
    yield s.finish(
        "𧯽",
        "凵の内に二つの丰を置き豆を添える",
        pit(s, 94, 895, 752, 348),
        *[s.part("丰", 9576, x, 403, x + 325, 837) for x in (170, 509)],
        s.part("豆", 38628, 51, -51, 945, 326),
    )
    yield s.finish(
        "𧰌",
        "釆の下に二組の払いと豆",
        s.part("釆", 41255, 63, 448, 941, 827),
        ink(s.stroke("㇇", 79, 248, 392, 431), 6, 6),
        ink(s.stroke("㇓", 48, 192, 205, 448), 8, 5),
        ink(s.stroke("㇒", 683, 302, 887, 417), 6, 4),
        ink(s.stroke("㇏", 557, 228, 957, 470), 6, 6),
        s.cross(425, 623, 318, 0.56),
        s.part("豆", 38628, 60, -48, 950, 282, keep=(1, 2, 3, 4)),
    )
    yield s.finish(
        "𧰍",
        "儿の両側に凵。下に夕、豆、又を並べる",
        ink(s.part("儿", 10839, 529, 536, 946, 838, keep=(0,)), 0, 6),
        ink(s.part("儿", 10839, 63, 477, 448, 833, keep=(1,)), 1, 10),
        *[ink(pit(s, x, x + 183, 832, 638), 9, 7) for x in (108, 680)],
        ink(s.part("夕", 14028, 39, -66, 278, 445), 10, 5),
        s.cross(257, 718, 441, 0.48),
        mouth(s, 310, 140, 592, 376),
        ink(s.part("豆", 38628, 233, -42, 612, 115, keep=(1, 2)), 8, 5),
        ink(again(s, 634, -66, 966, 408), 4, 4),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𧰧",
        "豕の中の払いを一つ省く",
        p[:13] + [curve((420, 507), (461, 432), (489, 363))] + p[18:],
    )
    yield s.finish(
        "𧰨",
        "豕の横を撇にする",
        *body(s, 40, -68, 957, 746),
        ink(
            remap(
                cap(s, 102, 824, 835)[0], lambda x, y: (x, y + round((x - 730) * 0.095))
            ),
            3,
            3,
        ),
    )
    yield s.finish(
        "𧰶", "豕偏に中央を折り下げる門構え", boar(s, 403), *step(s, 469, -74, 921, 818)
    )
    yield s.finish(
        "𧰽",
        "凹に豕の脚をつなぐ",
        s.part("凹", 11125, 150, 555, 836, 806),
        *body(s, 50, -71, 946, 617),
    )
    yield s.finish(
        "𧱆",
        "豕偏に横二画と二組の縦鉤",
        boar(s, 365),
        *[
            v
            for x in (411, 709)
            for v in (
                ink(s.stroke("㇓", x - 58, -76, x + 74, 808), 9, 0),
                curved_hook(s, x + 36, -73, x + 224, 818),
            )
        ],
        *[s.cross(334, 965, y, 0.7) for y in (248, 508)],
    )
    p = s.part("豕", 38651, 73, -78, 942, 429)[0]
    yield s.finish(
        "𧱈",
        "彑の下で左右に短く払い、下に豕",
        ink(s.part("彑", 17323, 46, 515, 967, 835), 2, 3),
        ink(s.stroke("㇒", 42, 378, 401, 526), 8, 10),
        ink(s.stroke("㇏", 578, 368, 957, 524), 10, 15),
        ink(
            [
                *p[:3],
                line(674, 367),
                curve((689, 367), (696, 370), (700, 382)),
                line(622, 425),
                line(588, 394),
                line(263, 394),
                line(272, 367),
                *p[9:],
            ],
            4,
            4,
        ),
    )
    yield s.finish(
        "𧱊",
        "豕偏に門構えの内の又",
        boar(s, 372),
        *step(s, 401, -75, 918, 820),
        again(s, 489, 43, 818, 417),
    )
    yield s.finish(
        "𧱖",
        "豕偏に上下の横を添えた囬",
        boar(s, 390),
        s.cross(429, 948, 747),
        *surround(s, 44, 675, 449, 899),
        ink(s.stroke("㇟", 569, 122, 805, 484), 12, 4),
        s.bend(603, 724, 308, 492, 51),
        solid(608, 336, 743, 364),
        s.cross(409, 960, -42),
    )
    yield s.finish(
        "𧱢",
        "豕の横は、尸の内側に上の横画に接しない令",
        boar(s, 392),
        s.part("尸", 15778, 367, -68, 952, 819),
        ink(s.part("令", 9833, 533, -73, 962, 476), 2, 2),
    )
    yield s.finish(
        "𧱤",
        "彖の下に个二つ",
        s.part("彖", 17333, 43, 208, 953, 838),
        *[s.part("个", 9570, x, -79, x + 423, 233) for x in (50, 520)],
    )
    yield s.finish(
        "𧱯",
        "豕の下に月と巾と又",
        s.part("豕", 38651, 57, 405, 949, 820),
        s.part("月", 20657, 51, -75, 357, 361),
        s.part("巾", 16701, 359, -75, 618, 371),
        again(s, 602, -61, 958, 341),
    )
    yield s.finish(
        "𧲁",
        "左の彑と八と豕を聿の中の巾に並べる",
        *arms(s, 43, 357, 490, 815),
        ink(s.part("豕", 38651, 71, -67, 456, 341), 4, 3),
        s.part("巾", 16701, 499, -77, 930, 335),
        s.bend(500, 839, 362, 780),
        s.upright(690, 233, 841),
        solid(512, 395, 844, 426),
        s.cross(516, 963, 579),
    )
    yield s.finish(
        "𧲒",
        "豕偏に草と横一画の下に四人二縦",
        boar(s, 359),
        *paired(s, 396, 940, 667, 839),
        s.cross(401, 939, 552, 0.65),
        *parade(s, 374, 147, 947, 531, 9),
        *[s.upright(x, -75, 162) for x in (455, 779)],
    )
    yield s.finish(
        "𧲓",
        "豕偏に彳と四人と足の下",
        boar(s, 337),
        s.part("後", 17425, 346, -74, 543, 828, keep=(0, 1)),
        *parade(s, 555, 336, 964, 835, 13),
        pace(s, 510, -68, 963, 302),
    )
    yield s.finish(
        "𧲟",
        "豕二つと祘の下に虫二つ",
        s.part("豩", 38689, 59, 535, 940, 820),
        s.part("祘", 28744, 42, 257, 952, 508),
        *twin_bugs(s, 234),
    )
    yield s.finish(
        "𧲶",
        "豸の右の撇と犬",
        beast(s, 477),
        cap(s, 427, 887, 823),
        s.part("犬", 25855, 428, -75, 966, 701),
    )
    yield s.finish(
        "𧴇",
        "豸と爪の下の縦に横を重ねる",
        beast(s, 416),
        s.part("爫", 25632, 432, 613, 946, 829),
        s.cross(470, 924, 549, 0.56),
        s.bend(497, 811, 249, 490),
        solid(501, 272, 829, 302),
        s.cross(422, 950, 370, 0.67),
        solid(652, 202, 708, 574),
        pace(s, 405, -79, 961, 250),
    )
