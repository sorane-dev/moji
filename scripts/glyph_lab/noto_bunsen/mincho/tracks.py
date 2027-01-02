"""Feet, bodies, and carriages."""

from .alternates import END, curve, line, start, window
from .boars import curved_hook, pace, parade
from .compact import cell
from .filaments import thread
from .fragments import fit, solid
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .pits import knife, pit
from .platters import surround
from .runners import feet
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .sunshine import sun


def trunk_side(s, r=495):
    return s.part("躬", 39621, 37, -77, r, 836, keep=(1, 2, 3, 4))


def carriage(s, r=495):
    return s.part("軟", 39708, 41, -77, r, 832, keep=(1, 2, 3, 4, 5))


def forward(s, x, b, r, t):
    return [
        s.part("𠂉", 59413, x, t - 252, r, t),
        cap(s, x + 70, r - 52, t - 182),
        ink(s.part("丿", 9597, x - 26, b, 694, t - 248), 5, 0),
        s.cross(x + 48, r - 40, t - 429, 0.6),
        s.cross(x + 25, r, t - 566, 0.65),
        ink(s.part("儿", 10839, x + 313, b + 4, r, t - 551, keep=(0,)), 9, 3),
    ]


def peak(s, x, b, r, t):
    return [
        s.cross(x + 127, r - 114, 645, 0.43),
        s.cross(x + 19, r - 9, 493, 0.57),
        ink(s.stroke("㇒", x + 32, 294, x + 310, t), 7, 3),
        ink(s.stroke("㇏", x + 340, 322, r, 657), 6, 3),
        mouth(s, x + 154, 204, r - 145, 387),
        pace(s, x + 5, b, r - 18, b + 300),
        ink(s.stroke("㇒", x + 40, t - 171, x + 161, t - 46), 8, 5),
        drop(s, r - 174, t - 160, r - 59, t - 45),
    ]


def slope(s, b=374):
    return [
        cap(s, 402, 927, 832),
        solid(635, b + 6, 692, 769),
        *parade(s, 346, b + 82, 966, 690, 49),
        s.cross(398, 955, b, 0.53),
    ]


def pair_pins(s, x, b, r, t):
    v = (x + r) // 2
    w = (t - b) // 2
    return [
        s.upright(x, b, t, 54),
        s.upright(r - 51, b, t, 51),
        solid(x + 21, b + w, r - 26, b + w + 27),
        solid(x + 21, b + 36, r - 26, b + 64),
        *[
            thread(s, u, z, u + v - x - 80, z + w - 86)
            for u in (x + 68, v + 17)
            for z in (b + 82, b + w + 42)
        ],
    ]


def wings(s, b=358, cross=False):
    inner = (
        s.part("囟", 13127, 558, b + 41, 785, 837)
        if cross
        else [
            *surround(s, b + 5, 813, 565, 792),
            *surround(s, b + 55, b + 251, 612, 744),
            s.cross(612, 733, b + 271, 0.31),
        ]
    )
    return [
        s.part("𦥑", 60853, 390, b + 11, 541, 828, keep=(0,)),
        s.part("𦥑", 60853, 811, b + 12, 949, 811, keep=(1,)),
        *inner,
        s.cross(381, 961, b, 0.58),
    ]


def folding(s, b=294):
    return [
        ink(s.stroke("㇒", 333, b - 141, 646, b + 83), 6, 6),
        ink(s.stroke("㇏", 700, b - 101, 964, b + 82), 6, 5),
        ink(s.stroke("㇆", 551, b - 231, 810, b - 88), 6, 3),
        ink(s.stroke("㇟", 506, -54, 915, b - 104), 6, 5),
    ]


def half(s, barred=False):
    p = s.glyph("身", 39619)[1]
    return p if barred else p[:9] + [line(687, 283)] + p[12:19] + p[24:]


def charge(s):
    p, *holes = s.glyph("車", 39684)
    return [
        fit([p[:10] + [line(530, 92)] + p[14:], *holes], 44, 179, 964, 843),
        ink(s.stroke("㇒", 266, -27, 442, 193), 6, 6),
        ink(s.stroke("㇀", 142, -46, 831, 52), 5, 4),
        drop(s, 632, -54, 912, 150),
    ]


def molars(s):
    return [
        s.part("止", 22572, 341, 376, 660, 544),
        pit(s, 350, 657, 347, -65),
        solid(387, 150, 618, 174),
        *parade(s, 425, 38, 589, 334, 7),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨁳",
        "足に日と方を載せた鉤",
        feet(s, 342),
        s.part("日", 20195, 438, 507, 920, 819),
        s.stroke("㇆", 451, -72, 962, 553),
        s.part("方", 20103, 376, -53, 827, 447),
    )
    yield s.finish(
        "𨁺",
        "足偏に且の中の短い横三つと八",
        feet(s, 385),
        *surround(s, 139, 815, 463, 867),
        s.cross(409, 960, 119, 0.6),
        *[s.cross(498, 771, y, 0.54) for y in (269, 416, 567)],
        *out(s, 346, -77, 973, 94),
    )
    yield s.finish(
        "𨂇",
        "足偏の横の戸の中に止",
        feet(s, 373),
        s.part("尸", 15778, 328, -74, 951, 758),
        cap(s, 448, 907, 831),
        s.part("止", 22572, 443, -36, 964, 387),
    )
    yield s.finish(
        "𨂟",
        "足偏の右にノと一。左払いの下の横画は下を長くして儿につなぐ",
        feet(s, 377),
        *forward(s, 378, -68, 963, 841),
    )
    p = s.glyph("眷", 27851)
    crown = [
        *p[5][:6],
        line(252, 92),
        line(317, 99),
        line(317, 143),
        line(682, 143),
        line(682, 96),
        line(747, 111),
        *p[5][14:],
    ]
    foot = s.glyph("足", 39197)[1]
    yield s.finish(
        "𨃗",
        "月偏の中は二点。右は春の上部に似た二本の斜めと口、足の下半分",
        s.part("倗", 10291, 33, -77, 343, 820, keep=(2, 3, 5)),
        fit([crown, p[6], p[7], window(317, 173, 682, 329)], 330, 177, 970, 836),
        ink(fit([foot[:17] + foot[31:]], 324, -73, 970, 221), 1, 4),
        ink([s.stroke("㇒", 379, 576, 495, 804)], 17, 1),
        ink(s.part("丶", 9586, 789, 612, 945, 798), 14, 9),
    )
    yield s.finish(
        "𨄛",
        "足の右に癶と求",
        feet(s, 359),
        ink(s.stroke("㇇", 369, 442, 659, 803), 7, 6),
        drop(s, 378, 599, 508, 729),
        s.stroke("㇇", 784, 631, 959, 815),
        ink(s.stroke("㇏", 671, 444, 971, 841), 5, 2),
        s.part("人", 9779, 376, 283, 945, 508),
        s.stroke("㇚", 465, -65, 677, 385),
        s.stroke("㇀", 357, 42, 627, 160),
        drop(s, 373, 149, 492, 258),
        ink(s.stroke("㇒", 694, 181, 839, 251), 6, 4),
        drop(s, 683, 5, 952, 150),
    )
    yield s.finish(
        "𨄪",
        "足偏の横の撇に虎の上部と巾",
        feet(s, 323),
        cap(s, 349, 927, 845),
        ink(s.stroke("㇓", 265, -72, 444, 764), 9, 4),
        *tiger(s, 353, 954, 689, 347),
        s.part("巾", 16701, 495, -77, 899, 310),
    )
    yield s.finish(
        "𨄫",
        "足偏に亼の下の舟と刂。舟の横画は右上がり",
        feet(s, 335),
        ink(s.part("兪", 10907, 335, 501, 971, 834, keep=(6,)), 6, 3),
        s.part("兪", 10907, 536, 532, 776, 615, keep=(0,)),
        ink(s.part("舸", 33313, 344, -74, 710, 461, keep=(0, 1, 5, 6)), 4, 2),
        knife(s, 733, -67, 946, 430),
    )
    yield s.finish(
        "𨅡",
        "足偏にコと王を二つ、下に口",
        feet(s, 347),
        s.bend(401, 870, 444, 791),
        s.part("王", 26218, 446, 513, 818, 709),
        solid(449, 470, 911, 497),
        s.post(412, 187, 507),
        s.part("王", 26218, 525, 276, 867, 437),
        s.stroke("㇆", 431, -73, 965, 223),
        mouth(s, 428, -9, 796, 156),
    )
    yield s.finish(
        "𨅫",
        "足偏に龶と去の間に又",
        feet(s, 324),
        s.part("丰", 9576, 349, 368, 631, 837),
        s.cross(680, 961, 665, 0.49),
        s.cross(637, 961, 480, 0.52),
        ink(s.stroke("㇓", 592, 97, 833, 834), 8, 4),
        ink(s.stroke("㇀", 604, 69, 893, 163), 5, 1),
        drop(s, 812, 57, 952, 332),
        ink(s.stroke("㇇", 332, -79, 621, 329), 7, 5),
        ink(s.stroke("㇏", 423, -61, 967, 320), 6, 5),
        ink(s.stroke("㇓", 322, 175, 473, 427), 8, 3),
    )
    yield s.finish(
        "𨆐",
        "足偏の右、春の上部に似た二本の斜めと口、足の下半分",
        feet(s, 332),
        *peak(s, 334, -76, 967, 831),
    )
    yield s.finish(
        "𨆨",
        "足偏に縦と由に一、貝、横画",
        feet(s, 325),
        s.post(367, -67, 838),
        s.part("由", 26958, 469, 501, 893, 839),
        s.cross(384, 971, 442, 0.61),
        s.part("貝", 38774, 466, 39, 944, 429),
        s.cross(396, 959, -29, 0.59),
    )
    yield s.finish(
        "𨇋",
        "足偏に撇と四人、月",
        feet(s, 342),
        *slope(s, 345),
        *month(s, 449, -71, 864, 304),
    )
    yield s.finish(
        "𨇏",
        "足偏に撇と四人、左",
        feet(s, 314),
        *slope(s, 288),
        s.part("左", 16668, 337, -77, 959, 287),
    )
    yield s.finish(
        "𨇔",
        "足偏に縦と二つの横、四つの幺",
        feet(s, 381),
        *pair_pins(s, 414, -75, 951, 826),
    )
    yield s.finish(
        "𨇫",
        "足偏の右は興の上半分。中央の一の下に小さい口。下には巻の脚",
        feet(s, 321),
        s.part("興", 33206, 328, 349, 972, 838, keep=(0, 3, 4, 5, 6, 7)),
        ink(s.stroke("㇒", 320, 147, 570, 371), 10, 6),
        ink(s.stroke("㇏", 722, 163, 959, 370), 11, 6),
        ink(s.stroke("㇆", 523, 59, 764, 227), 5, 7),
        ink(s.stroke("㇟", 498, -51, 909, 217), 5, 4),
    )
    (roof,) = s.part("广", 16900, 44, -75, 952, 841)
    roof[0] = start(roof[0][1][0][0], 743)
    roof[5:11] = [
        line(211, 715),
        line(931, 715),
        line(958, 727),
        line(876, 801),
        line(818, 743),
        line(558, 743),
    ]
    roof[14:17] = [line(493, 743), line(222, 743), line(146, 770)]
    (luck,) = ink(s.part("幸", 16886, 248, 303, 571, 689), 3, 1)
    luck[8:12] = [
        line(312, 547),
        line(308, 542),
        curve((322, 527), (336, 506), (340, 491)),
        curve((368, 470), (395, 520), (328, 547)),
    ]
    yield s.finish(
        "𨇭",
        "广の中に幸と艮、下に足。幸は土の下に丷",
        roof,
        luck,
        ink(s.part("艮", 33452, 595, 314, 946, 675), 2, 2),
        cell(s, 299, 145, 791, 262),
        ink(pace(s, 179, -73, 961, 150), 3, 3),
    )

    yield s.finish(
        "𨇳",
        "足偏に爾と右端の鉤",
        feet(s, 294),
        s.part("爾", 25662, 312, -76, 716, 811),
        s.cross(652, 951, 565, 0.64),
        ink(s.stroke("㇓", 700, -77, 812, 838), 9, 2),
        drop(s, 826, 659, 951, 793),
        ink(s.stroke("㇟", 829, -49, 973, 423), 4, 5),
    )
    yield s.finish(
        "𨇴",
        "足偏に興の中の囟、下に巻の脚",
        feet(s, 355),
        *wings(s, 388, True),
        *folding(s, 336),
    )
    yield s.finish(
        "𨈄",
        "足の右に齒と戈",
        feet(s, 288),
        ink(s.part("戈", 18525, 676, -68, 970, 829), 4, 2),
        *molars(s),
        s.cross(306, 768, 553, 0.49),
        s.cross(351, 631, 696, 0.49),
        s.upright(485, 583, 831),
    )
    p = half(s)
    yield s.finish(
        "𨈏",
        "身の内に点を一つ、斜めを省く",
        p,
        [start(306, 251), line(306, 684), line(687, 684), line(687, 309), END],
        drop(s, 369, 362, 575, 562),
    )
    yield s.finish(
        "𨈐",
        "身の内の横二本を省く",
        half(s, True),
        [
            start(306, 251),
            line(306, 684),
            line(687, 684),
            line(687, 309),
            line(680, 302),
            END,
        ],
    )
    a, _, c, d = s.glyph("身", 39619)
    yield s.finish("𨈑", "身の下の払いを省く", half(s), a, c, d)
    p = s.glyph("躬", 39621)[2]
    a = s.glyph("躬", 39621)
    yield s.finish(
        "𨈝",
        "身に丹の中の点と縦",
        fit(
            [p[:20] + [line(483, 359), line(419, 428)] + p[24:], a[1], a[3], a[4]],
            36,
            -75,
            486,
            839,
        ),
        s.upright(511, -71, 814),
        curved_hook(s, 548, -74, 903, 831),
        s.cross(468, 976, 385, 0.6),
        drop(s, 624, 477, 771, 706),
    )
    yield s.finish(
        "𨉂",
        "身の右に申と丂",
        trunk_side(s, 426),
        s.part("申", 26960, 474, 263, 932, 839),
        s.part("丂", 9513, 432, -74, 974, 334),
    )
    yield s.finish(
        "𨉽",
        "身の右に国と王",
        trunk_side(s, 462),
        s.part("国", 13174, 513, 364, 889, 820),
        s.part("王", 26218, 441, -43, 969, 367),
    )
    yield s.finish(
        "𨊗",
        "身の右に厂と二つの匕、下の言の中央に縦",
        trunk_side(s, 381),
        s.part("厂", 11750, 331, -69, 968, 699),
        ink(s.stroke("㇒", 372, 594, 629, 841), 7, 5),
        ink(s.stroke("㇇", 520, 624, 812, 792), 4, 4),
        s.upright(531, 419, 648),
        s.cross(560, 710, 519, 0.39),
        s.stroke("㇀", 497, 404, 714, 481),
        ink(s.stroke("㇟", 748, 432, 958, 641), 5, 5),
        ink(s.stroke("㇒", 778, 483, 916, 565), 6, 6),
        s.cross(485, 956, 328, 0.58),
        s.cross(461, 971, 207, 0.52),
        mouth(s, 559, -74, 908, 168),
        solid(681, 218, 737, 347),
    )
    yield s.finish("𨊢", "車の縦を横で止め、下に厶", *charge(s))
    yield s.finish(
        "𨋇",
        "車に横と斜めの点、厶",
        carriage(s, 448),
        s.cross(449, 962, 747),
        ink(s.stroke("㇒", 536, 387, 789, 779), 7, 3),
        drop(s, 458, 251, 659, 478),
        ink(s.stroke("㇒", 537, -39, 933, 591), 4, 2),
        ink(s.stroke("㇀", 463, -64, 913, 45), 6, 3),
        drop(s, 803, -54, 964, 207),
    )
    yield s.finish(
        "𨌅",
        "羊の下の車の左に払い",
        drop(s, 222, 705, 389, 834),
        ink(s.stroke("㇒", 589, 670, 757, 836), 7, 6),
        s.cross(78, 922, 654, 0.65),
        s.cross(135, 853, 563, 0.55),
        s.cross(61, 943, 474, 0.55),
        ink(s.stroke("㇒", 47, 277, 407, 505), 7, 4),
        solid(484, 394, 548, 683),
        s.upright(484, -74, 406),
        s.cross(295, 916, 382, 0.46),
        sun(s, 133, 361, 287, 826),
        s.cross(112, 960, 53, 0.61),
    )


def month(s, x, b, r, t):
    return [
        s.post(x, b, t),
        curved_hook(s, x + 21, b, r, t),
        *[
            solid(x + 25, y, r - 36, y + 24)
            for y in (b + (t - b) // 3, b + (t - b) * 2 // 3)
        ],
    ]
