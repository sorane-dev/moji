"""Feathers, farming tools and ear components."""

from .alternates import END, curve, line, shift, start, window
from .bends import flick
from .compact import cell
from .crossed_hands import again
from .crosses import upper
from .effort import horn
from .filaments import thread
from .fragments import fit, solid
from .jade import bar
from .mesh import earth, sheep
from .mouths import mouth
from .partners import people
from .pits import knife
from .relics import weapon
from .singles import Drawing, ink
from .squares import box
from .strides import veil
from .yawns import halt


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from plumes(s)
    yield from joined(s)
    yield from wings(s)
    yield from early(s)
    yield from rakes(s)
    yield from sense(s)
    yield from sound(s)
    yield from closing(s)


def horned(s):
    a, p = s.part("羊", 31866, 54, -73, 469, 339)
    return [shift(a, -7, -12), p]


def ridge(s):
    return s.part("𦍋", 60794, 65, 698, 946, 829, keep=(0, 1))


def first(s):
    yield s.finish(
        "𦏡",
        "卝と土、中央に我、下に兮",
        ridge(s),
        s.upright(461, 543, 704),
        s.cross(146, 856, 652, 0.44),
        s.cross(53, 948, 549, 0.53),
        ink(s.part("我", 18538, 53, 248, 944, 535), 4, 3),
        ink(s.part("兮", 10918, 51, -72, 950, 228), 4, 3),
    )
    yield s.finish(
        "𦏥",
        "羊偏、而の下に吕と大",
        sheep(s, 369),
        s.part("而", 32140, 353, 348, 950, 798),
        s.part("吕", 11960, 386, -69, 605, 333),
        s.part("大", 14054, 621, -74, 964, 333),
    )
    yield s.finish(
        "𦏧",
        "亠と口、日、羊の右に長い折れと二つの山形",
        bar(s, 58, 733, 462, 837),
        mouth(s, 134, 605, 424, 719),
        s.part("日", 20195, 104, 367, 447, 583),
        *horned(s),
        s.cross(482, 886, 750, 0.61),
        s.stroke("㇂", 797, -60, 969, 775),
        ink(s.stroke("㇓", 440, -70, 684, 696), 3, 3),
        *[
            v
            for y in (148, 427)
            for v in (
                s.upright(485, y - 53, y + 162, 47),
                solid(511, y, 729, y + 26),
                s.upright(712, y - 52, y + 159, 47),
            )
        ],
    )


def quill(s, r=461):
    return s.part("翍", 31999, 38, -77, r, 815, keep=(0, 1))


def fan(s, x=501, b=-76, r=956, t=809):
    return s.part("珝", 26323, x, b, r, t, keep=(1, 2))


def plumes(s):
    yield s.finish(
        "𦏲",
        "二つの折れにそれぞれ三本の払い",
        *[
            v
            for x in (45, 507)
            for v in (
                s.stroke("㇆", x, -73, x + 439, 811),
                *[
                    ink(s.stroke("㇒", x + 11, b, x + 287, b + 215), 13, 9)
                    for b in (489, 285, 85)
                ],
            )
        ],
    )
    yield s.finish(
        "𦐙",
        "羽の右に角と口と乚",
        quill(s, 477),
        crook(s, 481, 501, 909, 832),
        s.bend(585, 851, 215, 568),
        solid(610, 250, 896, 279),
        s.part("乚", 9634, 573, -51, 956, 614),
    )
    yield s.finish(
        "𦐫",
        "十の下に二縦と二横、右に羽",
        s.post(209, 305, 834, 57),
        s.cross(44, 434, 635, 0.54),
        s.upright(104, -72, 493, 57),
        s.upright(337, -71, 494, 57),
        solid(119, 25, 353, 52),
        s.cross(46, 493, 290, 0.56),
        fan(s, 436),
    )


def crook(s, *rect):
    p = horn(s, *rect)[0]
    return p[:6] + shift(p[6:8], -37, -85) + p[8:]


def prongs(s, x, b, r, t):
    return [
        s.bend(x, r - 83, b, t, 56),
        *[solid(x + 24, y, r - 69, y + 26) for y in (b + 36, (b + t) // 2 - 9)],
    ]


def joined(s):
    yield s.finish(
        "𦐯",
        "二つのヨの下に内、内側に二",
        *[v for x in (54, 520) for v in prongs(s, x, 491, x + 415, 817)],
        box(s, 136, -77, 889, 442),
        people(s, 221, 207, 776, 513),
        s.cross(312, 678, 153, 0.45),
        s.cross(258, 751, 62, 0.45),
    )
    yield s.finish(
        "𦐷",
        "羽の右に撇と冊",
        quill(s, 391),
        s.part("冊", 10955, 386, -73, 969, 741),
        flick(s, 633, 679),
    )
    yield s.finish(
        "𦒇",
        "左に二つの逆向きの折れ、右に殳、下に羽",
        *bends(s, 47, 341, 461, 819),
        fit(weapon(s), 476, 331, 962, 820),
        s.part("翦", 32053, 64, -75, 940, 306, keep=(6, 7)),
    )
    yield s.finish(
        "𦒕",
        "止の下に舟と刂、下に羽。舟の中は上が点で下が縦画",
        *halt(s, 53, 678, 953, 836),
        s.part("歬", 22587, 280, 503, 374, 565, keep=(0,)),
        ink(s.part("歬", 22587, 51, 304, 647, 651, keep=(1, 2, 3)), 8, 1),
        knife(s, 701, 284, 939, 639),
        s.part("翦", 32053, 73, -74, 934, 272, keep=(6, 7)),
    )


def bends(s, x, b, r, t, hook=False):
    x0 = 1
    h = b + round((t - b) * 0.48)
    u = t - 43
    w = 50 if r - x < 620 else 59
    gap = 63
    a = x + x0 + 28
    return [
        s.bend(a, r - 94, h - 27, u, w),
        fit(
            [s.bend(a + 37, r - 202, h + gap, u - 49, w)],
            a + 41,
            h + gap - 21,
            r - 151,
            u - 58,
            keep=False,
        ),
        solid(a + 43, h + gap - 4, r - 174, h + gap + 14),
        s.post(x + 23, b - 20 if not hook else b - 55, h + 47, w, True),
        solid(x + 45, h, r - 62, h + 25),
        s.post(x + 120, b + gap - 20, h - 36, w, True),
        s.cross(x + 134, r - 83, h - 65, 0.38),
        s.cross(x + 143, r - 81, b + gap, 0.41),
        s.stroke("㇆", x + 51, -75, r, b + 37) if hook else s.cross(x + 46, r, b, 0.49),
    ]


def nested(s, x, r):
    return [*bends(s, x, 287, r, 826, True), mouth(s, x + 96, 1, r - 132, 234)]


def wings(s):
    yield s.finish("𦒞", "羽、右側の折れの下に口", quill(s, 444), *nested(s, 459, 940))
    yield s.finish(
        "𦒫",
        "左の折れの下に口、右に殳と羽",
        *nested(s, 77, 510),
        fit(weapon(s), 510, 351, 965, 818),
        fan(s, 498, -74, 950, 351),
    )
    p = s.glyph("龍", 47367)[2]
    p = fit([p], 359, -63, 602, 836)[0]
    yield s.finish(
        "𦒮",
        "龍の右側の曲がりを延ばし、内側に羽",
        s.part("龍", 47367, 43, -77, 351, 836, keep=(0, 1, 3, 4, 5)),
        p[:3] + shift(p[3:11], 358, 0) + p[11:],
        fan(s, 571, 54, 932, 801),
    )


def elder(s, b=228):
    return s.part("耂", 32124, 48, b, 955, 832)


def early(s):
    yield s.finish(
        "𦒱", "耂と丁", elder(s, 147), s.part("丁", 9512, 330, -72, 942, 348)
    )
    yield s.finish(
        "𦒶",
        "耂に勿",
        elder(s, 252),
        s.part("忽", 17611, 117, -73, 926, 399, keep=(4,)),
    )
    yield s.finish(
        "𦓆",
        "耂の下の折れを二段に分け、鉤の左に口を添える",
        ink(elder(s, 490), 4, 8),
        s.bend(493, 841, 288, 530, 57),
        fit([s.bend(310, 680, 352, 465, 54)], 303, 361, 753, 483),
        solid(309, 373, 698, 396),
        solid(155, 308, 865, 333),
        s.post(124, 96, 328, 57, True),
        s.post(273, 162, 246, 52, True),
        s.cross(299, 794, 228, 0.33),
        s.cross(302, 785, 167, 0.33),
        [
            start(156, 139),
            line(166, 113),
            line(850, 113),
            curve((847, 42), (840, 17), (821, 8)),
            curve((814, 2), (807, 0), (791, 0)),
            line(696, 2),
            line(696, -13),
            curve((759, -26), (785, -31), (787, -71)),
            curve((865, -64), (902, -48), (909, 105)),
            line(947, 119),
            line(874, 177),
            line(842, 139),
            END,
        ],
        s.post(255, -52, 63, 54, True),
        fit([s.bend(270, 616, -54, 62, 55)], 274, -52, 688, 90),
        solid(277, -26, 637, -2),
    )
    yield s.finish(
        "𦓐",
        "撇と下に四縦、右をはねる",
        box(s, 117, -71, 922, 692),
        *[s.post(x, -15, 658) for x in (343, 581)],
        ink(s.stroke("㇒", 433, 632, 573, 832), 11, 4),
    )
    yield s.finish(
        "𦓢",
        "而を三つ重ね、右に犬",
        s.part("而", 32140, 52, 419, 631, 804),
        *[s.part("而", 32140, x, -76, x + 272, 383) for x in (39, 339)],
        s.part("犬", 25855, 622, -74, 975, 837),
    )


def plough(s, r=415):
    return s.part("頛", 43894, 36, -77, r, 837, keep=(6,))


def rakes(s):
    yield s.finish(
        "𦓪",
        "耒偏、⺊の下に乙",
        plough(s, 393),
        *upper(s, 563, 423, 930, 833),
        s.part("乙", 9633, 402, -57, 958, 481),
    )
    p, _counter = s.part("戶", 18594, 342, -67, 939, 837)
    p = (
        p[:6]
        + [curve((479, 128), (500, 333), (498, 451))]
        + shift(p[7:11], 0, 166)
        + p[11:]
    )
    yield s.finish(
        "𦔁",
        "耒偏、戶に勾",
        plough(s, 374),
        p,
        window(498, 478, 852, 542),
        s.part("勾", 11531, 496, -74, 956, 388),
    )
    yield s.finish(
        "𦔪",
        "耒。右は二本の横画と、三つの口を貫く縦画。下に女",
        plough(s, 370),
        s.upright(645, 227, 834, 58),
        s.cross(408, 954, 673, 0.43),
        s.cross(404, 956, 390, 0.47),
        cell(s, 471, 602, 889, 776),
        cell(s, 471, 451, 889, 538),
        cell(s, 471, 238, 889, 330),
        ink(s.part("女", 14180, 393, -70, 954, 211), 5, 6),
    )


def thin_mouth(s, x, b, r, t):
    return [
        s.post(x, b, t + 9, 52, True),
        fit([s.bend(x + 19, r - 79, b, t, 53)], x + 20, b, r, t + 31, keep=False),
        solid(x + 40, b + 23, r - 53, b + 45),
    ]


def ear(s, r=448):
    return s.part("刵", 11212, 41, -76, r, 820, keep=(2, 3, 4, 5))


def sense(s):
    yield s.finish(
        "𦕇",
        "耳に一と幺",
        ear(s, 438),
        s.cross(448, 945, 751, 0.65),
        thread(s, 412, -53, 950, 739),
    )
    yield s.finish(
        "𦕊",
        "耳に口と下へ折れる縦画",
        ear(s, 433),
        mouth(s, 465, 185, 952, 691),
        s.upright(650, 53, 833),
        s.stroke("㇆", 668, -74, 943, 173),
    )
    yield s.finish(
        "𦕔",
        "耳に角と尸",
        ear(s, 387),
        crook(s, 353, 487, 875, 835),
        s.part("尸", 15778, 415, -76, 943, 581),
        [start(488, 531), line(542, 531), line(542, 593), line(488, 639), END],
    )


def higher(s):
    return [*upper(s, 226, 581, 483, 835), fit(ear(s), 34, -77, 468, 636)]


def sound(s):
    yield s.finish(
        "𦕡", "⺊と耳の右に井", *higher(s), s.part("井", 9713, 482, -77, 961, 831)
    )
    yield s.finish(
        "𦕢",
        "⺊と耳の右に壬。下の横画が長い",
        *higher(s),
        ink(s.part("𡈼", 59712, 461, -39, 963, 835), 11, 0),
    )
    yield s.finish("𦖅", "耳に縦と二横、右は土と乚", ear(s, 331), *earth(s))


def closing(s):
    yield s.finish(
        "𦗶",
        "臼の両側と縦、下は冖に咠",
        *[
            fit([p], x, 554, x + 309, 832)
            for x, p in zip((117, 564), s.glyph("𦥑", 60853))
        ],
        s.upright(451, 475, 831),
        veil(s, 50, 365, 957, 541),
        s.part("咠", 12163, 56, -74, 944, 461),
    )
    yield s.finish(
        "𦗻",
        "耳に二点のしんにょう、内側に口と二つの口",
        ear(s, 355),
        s.part("逞", 40327, 370, 441, 535, 825, keep=(0, 1)),
        s.part("逞", 40327, 325, -71, 957, 433, keep=(5,)),
        mouth(s, 623, 502, 917, 816),
        *[mouth(s, x, 90, x + 176, 475) for x in (538, 759)],
    )
    yield s.finish(
        "𦘃",
        "草冠の横は一続きで右に又。月に二点ずつ、下は耳",
        ink(s.part("萠", 34363, 48, 341, 654, 839), 2, 2),
        again(s, 623, 338, 972, 806),
        ink(s.part("耳", 32218, 39, -77, 957, 316), 0, 3),
    )
