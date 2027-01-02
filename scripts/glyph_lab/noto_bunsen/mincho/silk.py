"""Last rice forms and silk radicals with a vertical stroke."""

from .alternates import END, curve, line, shift
from .bowstrings import grip
from .brine import salt_boxes
from .canes import angle
from .crossed_hands import again
from .estuaries import mark
from .forests import foot, work
from .fragments import fit, solid
from .granaries import cross_piece, grains, rice
from .hides import blue_moon
from .linens import linked
from .lips import drop
from .mansions import beam
from .mouths import mouth
from .partners import people
from .pits import pit
from .platters import surround
from .prods import knock
from .relics import weapon
from .roots import tail, wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import mountain, shelter
from .squares import box
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from fall(s)
    yield from sheets(s)
    yield from seats(s)
    yield from counts(s)
    yield from light(s)
    yield from woof(s)
    yield from rising(s)
    yield from weaving(s)
    yield from other_forms(s)


def spray(s, b):
    a, c, p = rice(s, 49, b + 50, 709, b + 287)
    return ink([a, c, p[:16] + shift(p[16:20], 241, 1) + p[20:]], 5, 5)


def first(s):
    yield s.finish(
        "𥻪",
        "米と中央の縦、左右は縦に二横、下は一と八",
        rice(s, 50, 473, 954, 838),
        solid(469, 167, 533, 520),
        *[
            v
            for x in (98, 549)
            for v in (
                s.upright(x + 126, 164, 484),
                s.cross(x, x + 344, 373, 0.4),
                s.cross(x, x + 330, 262, 0.4),
            )
        ],
        *tail(s, 148),
    )
    yield s.finish(
        "𥻫",
        "横折れの中に米を入れ、同じ形を上下に置く",
        *[
            v
            for b in (-41, 402)
            for v in (
                s.bend(108, 736, b, b + 356),
                s.cross(76, 961, b, 0.5),
                spray(s, b),
            )
        ],
    )
    yield s.finish(
        "𥻯",
        "米偏、折れと口の下に耳",
        grains(s, 367),
        *angle(s, 433, 516, 949, 836),
        mouth(s, 594, 596, 889, 813),
        s.part("耳", 32218, 385, -76, 964, 483),
    )
    p, *v = s.glyph("夏", 14014)
    g = fit([p, *v], 41, -79, 520, 812)
    a = g[0]
    yield s.finish(
        "𥻴",
        "夏の払いを長く伸ばし右に米",
        a[:20]
        + [
            curve((441, -34), (645, -66), (921, -63)),
            curve((930, -23), (948, -3), (971, 3)),
            line(972, 11),
            curve((666, 2), (453, -3), (310, 55)),
        ]
        + a[24:],
        g[1:],
        rice(s, 462, 95, 966, 825),
    )


def fall(s):
    yield s.finish(
        "𥼅",
        "上は牙と攵、その下は厂に米",
        s.part("牙", 25722, 58, 447, 502, 838),
        fit(knock(s), 462, 445, 957, 835),
        s.part("厂", 11750, 38, -74, 943, 436),
        rice(s, 218, -77, 930, 366),
    )
    for c in ("𥼇", "𥼈"):
        yield s.finish(
            c,
            "米と癶、山の下に" + ("巾" if c == "𥼇" else "䶹"),
            rice(s, 45, 513, 962, 838),
            ink(s.part("癶", 27563, 55, 251, 959, 484), 4, 4),
            fit(mountain(s), 217, 148, 810, 350),
            solid(479, 105, 528, 249),
            linked(s, 158, 166, 877, 223)
            if c == "𥼇"
            else s.part("䶹", 61744, 61, -78, 887, 157),
        )
    yield s.finish(
        "𥼉",
        "米偏、右に共と冉",
        grains(s, 369),
        ink(s.part("共", 10923, 376, 374, 962, 834), 4, 5),
        s.part("冉", 10954, 360, -74, 973, 463),
        s.cross(367, 956, 249, 0.44),
    )


def sheets(s):
    yield s.finish(
        "𥽊",
        "米偏、右は釆、左右に向く払いと己",
        grains(s, 365),
        s.part("釆", 41255, 343, 493, 973, 836),
        ink(s.part("夕", 14028, 346, 180, 662, 461), 5, 4),
        again(s, 647, 216, 960, 453),
        s.part("己", 16684, 493, -71, 945, 178),
    )
    top = ink(rice(s, 52, 580, 956, 835), 4, 6)
    top[:2] = fit(top[:2], 170, 751, 852, 828)
    yield s.finish(
        "𥽒",
        "米と木の間に丗を二段。三本の縦画はそれぞれの段で分ける",
        top,
        *[
            p
            for b in (198, 392)
            for p in (
                s.cross(54, 959, b + 83, 0.47),
                s.upright(239, b, b + 166, 55),
                s.upright(474, b + 18, b + 151, 56),
                s.upright(699, b, b + 166, 55),
                solid(260, b + 18, 733, b + 44),
            )
        ],
        foot(s, 197),
    )

    yield s.finish(
        "𥽲",
        "业に八と冂、内側は縦を挟んで四つの交差、右に米",
        s.part("业", 9550, 38, 602, 555, 838),
        s.part("八", 10910, 46, 457, 495, 595),
        box(s, 65, -72, 491, 442),
        *[mark(s, x, b, x + 82, b + 133) for x in (152, 319) for b in (34, 199)],
        solid(257, -73, 305, 616),
        rice(s, 499, -76, 973, 827),
    )


def seats(s):
    yield s.finish(
        "𥽳",
        "米を𦥑で挟んで冖と口、耳",
        *grip(s, 119, 893, 595, 835),
        rice(s, 327, 587, 679, 838),
        veil(s, 52, 464, 958, 563),
        s.part("咠", 12163, 50, -79, 954, 449),
    )
    yield s.finish(
        "𥽿",
        "业、丷、臼の間を縦が貫き、右に殳と米",
        s.part("业", 9550, 47, 593, 458, 835),
        drop(s, 106, 478, 197, 580),
        ink(s.stroke("㇒", 297, 455, 400, 571), 5, 4),
        s.cross(65, 458, 440, 0.41),
        s.cross(74, 452, 327, 0.4),
        solid(235, -78, 284, 467),
        *narrow(s),
        fit(weapon(s), 481, 273, 976, 817),
        ink(rice(s, 497, -72, 967, 248), 5, 5),
    )
    yield s.finish(
        "𥾁",
        "米偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        grains(s, 360),
        *salt_boxes(s, 398, 955, 422, 834),
    )


def narrow(s):
    return [
        fit([p], x, -47, x + 159, 280)
        for x, p in zip((37, 312), s.glyph("𦥑", 60853), strict=True)
    ]


def inner(s, x, b, r, t):
    return [
        *cross_piece(s, x, b + 5, r, t - 7),
        drop(s, x - 12, b + 43, x + 54, b + 90),
        drop(s, r - 55, t - 98, r + 28, t - 49),
    ]


def slants(s, x, r, b, t):
    m = (r + x) // 2
    y = t - 69
    return [
        s.upright(m - 25, y - 25, t, 48),
        s.cross(m, r - 9, t - 42, 0.3),
        mouth(s, x, b, r, y),
        ink(s.stroke("㇒", x + 68, b + 55, m + 24, y - 43), 5, 4),
        drop(s, m + 36, b + 99, r - 59, y - 60),
        drop(s, m - 20, b + 42, r - 94, b + 89),
    ]


def counts(s):
    yield s.finish(
        "𥾄",
        "三組の⺊に口と斜めの点、下は米",
        *slants(s, 170, 863, 541, 846),
        *slants(s, 49, 486, 232, 517),
        *slants(s, 521, 956, 232, 517),
        ink(rice(s, 51, -70, 945, 210), 4, 4),
    )


def silk(s, r=425):
    return s.part("紡", 30748, 32, -77, r, 838, keep=(0, 1, 3, 4))


def cord(s, *bounds):
    return s.part("糸", 30661, *bounds)


def light(s):
    yield s.finish(
        "𥾓",
        "糸偏、右は人と縦",
        silk(s, 416),
        ink(s.part("人", 9779, 404, 383, 954, 831), 8, 4),
        s.upright(640, -77, 492),
    )
    p = s.glyph("牙", 25722)[0]
    yield s.finish(
        "𥾙",
        "糸偏、牙の横画に下から右払い",
        silk(s, 404),
        fit([p[:4] + [line(591, 427)] + p[8:33] + [END]], 413, -66, 953, 807),
        ink(s.stroke("㇏", 455, 86, 970, 344), 6, 6),
    )
    yield s.finish(
        "𥾬",
        "糸偏、右は一、二つの払いと点と跳ね",
        silk(s, 395),
        s.cross(445, 951, 738, 0.56),
        ink(s.stroke("㇒", 509, 450, 740, 698), 7, 5),
        drop(s, 423, 331, 624, 545),
        ink(s.stroke("㇒", 489, 35, 859, 521), 9, 4),
        s.stroke("㇀", 411, -40, 932, 149),
    )
    yield s.finish(
        "𥾻",
        "二つの横と八の下に糸",
        s.cross(127, 873, 761, 0.61),
        s.cross(43, 956, 613, 0.6),
        ink(fit(s.part("八", 10910), 52, 456, 965, 629), 6, 5),
        cord(s, 75, -76, 920, 454),
    )


def woof(s):
    yield s.finish(
        "𦀞",
        "糸偏、二横の中の冂、内側に口と曲げ",
        silk(s, 374),
        s.cross(385, 937, 733, 0.51),
        *surround(s, 42, 654, 416, 930),
        s.bend(594, 736, 278, 497, 56),
        solid(593, 291, 761, 321),
        fit([wrap(s, 533, 632)], 558, 106, 838, 518),
        s.cross(377, 973, -43, 0.57),
    )
    yield s.finish(
        "𦀣",
        "上の二つの幺の左に払いを加え、下に糸",
        cap(s, 61, 476, 829),
        ink(s.part("幺", 16889, 60, 373, 469, 708), 6, 4),
        ink(s.part("幺", 16889, 486, 381, 954, 818), 6, 4),
        cord(s, 82, -77, 938, 362),
    )
    yield s.finish(
        "𦁒",
        "冂の内側に丷と一、その下に糸と亾",
        s.post(113, -77, 760, 62, True),
        s.bend(152, 824, -75, 764, 61),
        drop(s, 282, 498, 420, 704),
        ink(s.stroke("㇒", 637, 525, 767, 709), 7, 5),
        s.cross(202, 816, 515, 0.45),
        ink(cord(s, 197, -8, 476, 464), 5, 3),
        *angle(s, 520, 40, 807, 532),
        people(s, 600, 137, 806, 473),
    )


def rising(s):
    p = s.glyph("戈", 18525)[0]
    yield s.finish(
        "𦁓",
        "戈の中に八と人と糸",
        fit([p], 704, 708, 859, 814),
        s.stroke("㇂", 597, -59, 965, 829),
        s.stroke("㇒", 569, -72, 968, 482),
        s.cross(71, 967, 617, 0.55),
        ink(s.part("八", 10910, 59, 426, 576, 582), 8, 6),
        fit(shelter(s, 546, 834), 45, 286, 603, 493),
        ink(cord(s, 77, -61, 566, 290), 7, 6),
    )
    yield s.finish(
        "𦁚",
        "糸偏、右の折れに二つの幺と縦",
        silk(s, 346),
        *angle(s, 373, 3, 946, 812),
        solid(682, 22, 736, 831),
        ink(s.part("幺", 16889, 456, 103, 657, 780), 5, 2),
        ink(s.part("幺", 16889, 752, 103, 947, 780), 5, 2),
    )
    yield s.finish(
        "𦁟",
        "糸偏、右は厂と工、下に縦、跳ね、点と払い",
        silk(s, 351),
        s.part("厂", 11750, 338, -74, 951, 824),
        *work(s, 527, 394, 931, 653),
        solid(570, -26, 631, 417),
        s.stroke("㇀", 495, -71, 783, 79),
        ink(s.stroke("㇏", 701, -69, 963, 416), 7, 3),
        s.stroke("㇒", 780, 125, 947, 332),
    )


def weaving(s):
    yield s.finish(
        "𦁥",
        "糸偏、一、八と冂に縦画と二本の短い縦",
        silk(s, 354),
        s.cross(380, 963, 761, 0.5),
        s.part("八", 10910, 357, 504, 945, 728),
        box(s, 403, -75, 951, 574),
        solid(635, -78, 686, 787),
        ink(s.stroke("㇓", 487, 69, 590, 441), 9, 4),
        s.upright(742, 78, 437, 49),
    )
    yield s.finish(
        "𦁰",
        "糸偏、右は口を開いた由と廾",
        silk(s, 365),
        pit(s, 403, 931, 810, 397),
        solid(627, 433, 689, 836),
        s.cross(471, 805, 671, 0.38),
        s.cross(487, 816, 558, 0.4),
        fit(beam(s), 364, -77, 969, 354),
    )
    yield s.finish(
        "𦁱",
        "糸偏、士、口と儿",
        silk(s, 371),
        s.part("士", 13958, 394, 564, 968, 839),
        mouth(s, 431, 179, 876, 486),
        s.stroke("㇓", 342, -77, 669, 531),
        fit([wrap(s, 533, 692)], 702, -71, 970, 532),
    )


def other_forms(s):
    yield s.finish(
        "𦁴",
        "糸偏、𦥑の間に縦",
        silk(s, 336),
        *[
            fit([p], x, 94, x + 197, 772)
            for x, p in zip((365, 750), s.glyph("𦥑", 60853), strict=True)
        ],
        s.upright(623, -72, 832),
    )
    yield s.finish(
        "𦂂",
        "糸偏、耂と宁",
        silk(s, 367),
        s.part("耂", 32124, 344, 359, 974, 840),
        s.part("宁", 15420, 366, -70, 968, 476),
    )
    yield s.finish(
        "𦂝",
        "糸偏、右は折れに口、下に月",
        silk(s, 392),
        *angle(s, 411, 509, 946, 836),
        mouth(s, 565, 595, 899, 815),
        blue_moon(s, 452, -77, 910, 472),
    )
