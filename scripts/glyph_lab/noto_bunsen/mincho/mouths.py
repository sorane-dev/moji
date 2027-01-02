"""Doubled hands, lips, and the first mouth variants."""

from .alternates import END, line, remap, start
from .bends import flick
from .crossed_hands import again, mu
from .first_strokes import twins_part
from .fragments import fit, solid
from .pits import pit
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from side(s)
    yield from doubled(s)
    yield from stacked(s)
    yield from mouths(s)
    yield from suffixes(s)


def low(s):
    return [
        s.upright(129, 62, 280),
        s.stroke("㇀", 43, 23, 344, 145),
        s.part("川", 16653, 108, -76, 411, 314, keep=(0,)),
        again(s, 402, -71, 961, 283),
    ]


def strings(s, left=95, y=529, r=945, t=839):
    return [
        s.part("受", 11878, left, y, r, t, keep=(0, 1, 2)),
        ink(s.stroke("㇒", r - 184, y - 5, r - 13, t - 87), 9, 3),
    ]


def side(s):
    yield s.finish(
        "𠭜",
        "左に横を三本ずつ、右は又",
        s.post(110, 443, 779, 61, True),
        *[s.cross(151, 435, y, 0.52) for y in (479, 607, 735)],
        s.upright(490, 344, 841, 57),
        solid(116, 344, 535, 373),
        s.part("川", 16653, 45, -75, 170, 387, keep=(0,)),
        s.bend(208, 450, -52, 250),
        *[solid(201, y, 491, y + 26) for y in (-7, 107)],
        again(s, 539, -71, 965, 737),
    )
    yield s.finish(
        "𠭝",
        "尸の左に二縦、内は反",
        s.part("尸", 15778, 187, -76, 939, 833),
        s.upright(109, 443, 782, 58),
        solid(125, 486, 318, 515),
        solid(54, 329, 317, 358),
        s.part("川", 16653, 45, 6, 184, 343, keep=(0,)),
        s.part("反", 11864, 340, -75, 977, 419),
    )
    yield s.finish(
        "𠭡",
        "短い払いの下に三人、下に二縦と又",
        s.part("乊", 9612, 99, 672, 855, 839, keep=(2,)),
        s.part("人", 9779, 57, 342, 966, 722),
        *[ink(fit(twins_part(s.glyph), x, 511, x + 241, 644), 4, 3) for x in (96, 693)],
        *low(s),
    )
    yield s.finish(
        "𠭧",
        "爫の下に厂、三点と払い、右に又",
        *strings(s, 109, 583, 856, 838),
        s.part("厂", 11750, 48, -74, 935, 601),
        *[ink(s.part("丶", 9586, 260, y, 395, y + 115), 11, 9) for y in (31, 192, 352)],
        s.part("川", 16653, 340, -77, 527, 513, keep=(0,)),
        again(s, 507, -75, 971, 435),
    )


def paired(s, x):
    return [
        *pit(s, x, x + 354, 580, 326),
        s.part("川", 16653, x - 33, 172, x + 215, 649, keep=(0,)),
    ]


def dipped(s, y, x=45):
    return [s.part("丷", 9587, 220, y - 11, 764, 842), s.cross(x, 952, y - 22, 0.8)]


def doubled(s):
    yield s.finish(
        "𠭳",
        "丷と下の縦、左に三つの払い、右に又と二",
        *dipped(s, 674),
        solid(465, -78, 529, 666),
        *paired(s, 83),
        *[s.stroke("㇒", 76, y, 411, y + 231) for y in (-61, 69)],
        again(s, 559, 225, 959, 584),
        s.cross(609, 916, 125, 0.56),
        s.cross(574, 961, -14, 0.63),
    )
    yield s.finish(
        "𠭵",
        "三横を交互に囲い、下は口と又",
        s.bend(65, 833, 437, 771),
        s.bend(197, 689, 541, 694, 53),
        solid(199, 555, 714, 579),
        s.post(112, 240, 488, 60, True),
        solid(140, 461, 892, 488),
        s.post(252, 321, 402, 52, True),
        s.cross(272, 758, 399, 0.41),
        s.cross(276, 775, 324, 0.38),
        s.cross(137, 918, 247, 0.45),
        s.part("口", 11898, 92, -60, 414, 215),
        again(s, 405, -72, 959, 218),
    )
    yield s.finish(
        "𠭶",
        "丷と細い田、厂の内に横と友",
        *dipped(s, 707, 138),
        s.part("川", 16653, 36, -79, 201, 726, keep=(0,)),
        s.bend(161, 779, 442, 597),
        solid(166, 464, 811, 493),
        *[solid(x, 478, x + 57, 704) for x in (370, 590)],
        s.stroke("㇖", 237, 235, 904, 386),
        s.part("友", 11862, 196, -75, 965, 344),
    )
    yield s.finish(
        "𠭻",
        "丷と縦の左右に凵と又、下半分は用",
        *dipped(s, 687),
        solid(489, 207, 542, 681),
        *pit(s, 97, 431, 566, 383),
        s.part("川", 16653, 57, 287, 306, 625, keep=(0,)),
        again(s, 556, 293, 947, 607),
        s.part("用", 26943, 77, -79, 917, 262),
    )


def halves(s, dotted=False):
    left = s.part("㕛", 2813, 49, 560, 456, 810, keep=(0,))
    right = again(s, 493, 564, 960, 807)
    out = [left, right]
    for index, x in enumerate((56, 519)):
        if dotted:
            out.append(ink(s.part("夕", 14028, x, 184, x + 410, 587), 6, 2))
        else:
            out.append(s.part("𠂊", 59414, x, 263, x + 409, 597))
        out.append(s.part("巾", 16701, x + 25, -75, x + 411, 244 if dotted else 338))
    return out


def stacked(s):
    yield s.finish("𠭾", "二つの又の下に斜めの折れと巾", *halves(s))
    yield s.finish(
        "𠮁",
        "杀の下を木に、右は上下に口と又",
        ink(s.part("杀", 20751, 54, 467, 461, 832, keep=(2,)), 7, 6),
        s.part("木", 20718, 40, -79, 459, 445),
        s.part("丶", 9586, 325, 337, 442, 446),
        s.post(492, 317, 783, 56, True),
        s.bend(507, 620, 419, 781, 51),
        s.post(748, 409, 779, 54, True),
        s.bend(764, 893, 327, 780, 55),
        solid(641, 451, 766, 478),
        again(s, 458, -74, 956, 300),
    )
    yield s.finish("𠮇", "二つの又の下に夕と巾", *halves(s, True))
    yield s.finish(
        "𠮋",
        "上を禾、下を止、右に取",
        s.part("禾", 28945, 49, 384, 402, 839),
        s.part("止", 22572, 45, -40, 408, 340),
        s.part("取", 11876, 404, -77, 974, 811),
    )
    yield s.finish(
        "𠮎",
        "工の内に人と口を二組、下に二縦と又",
        s.cross(89, 923, 748),
        solid(469, 366, 531, 759),
        s.cross(36, 969, 342),
        *[
            p
            for x in (98, 587)
            for p in (
                ink(fit(twins_part(s.glyph), x, 576, x + 300, 723), 6, 4),
                s.part("口", 11898, x + 19, 397, x + 281, 548),
            )
        ],
        *low(s),
    )
    yield s.finish(
        "𠮖",
        "䜌と下に短い又、二つの折れを交差",
        s.part("卛", 11693, 40, 291, 963, 837, keep=(*range(6), *range(7, 15))),
        s.part("㕛", 2813, 34, -79, 402, 253, keep=(0,)),
        s.upright(445, 66, 238, 56),
        s.cross(457, 897, 106, 0.61),
        s.part("乚", 9634, 588, -68, 959, 281),
    )
    yield s.finish(
        "𠮗",
        "爫の下に糸を三つ、下を又",
        s.part("爯", 25639, 91, 654, 874, 844, keep=(0, 1, 2)),
        *[ink(s.part("糸", 30661, x, 189, x + 285, 628), 6, 4) for x in (48, 356, 666)],
        again(s, 63, -77, 957, 177),
    )
    yield s.finish(
        "𠮘",
        "左は厶と山の下に不を囲い、右は上と旧と又",
        mu(s, 39, 590, 474, 839),
        s.part("山", 15875, 70, 364, 431, 572),
        box(s, 63, -76, 468, 332),
        ink(s.part("不", 9526, 139, -52, 357, 221), 8, 5),
        s.part("上", 9523, 489, 618, 968, 844),
        s.part("旧", 20197, 521, 269, 950, 587),
        again(s, 483, -77, 964, 239),
    )


def mouth(s, x=67, y=58, r=354, t=733):
    return s.part("口", 11898, x, y, r, t)


def mouths(s):
    yield s.finish(
        "𠮚",
        "口の内に点",
        mouth(s, 139, -62, 859, 777),
        s.part("丶", 9586, 312, 151, 622, 612),
    )
    yield s.finish(
        "𠮛", "横画の下は口", s.cross(57, 951, 712, 0.94), mouth(s, 146, -75, 850, 565)
    )
    yield s.finish(
        "𠮤",
        "口の右に二つの横折れはね",
        mouth(s),
        s.upright(444, 279, 768),
        s.part("𠃌", 59422, 377, 413, 904, 797),
        s.part("𠃌", 59422, 456, -78, 954, 366),
    )
    yield s.finish(
        "𠮪",
        "口の右に縦、右上がりの横、乚",
        mouth(s, 59, 79, 324, 736),
        s.upright(428, 54, 811),
        s.stroke("㇀", 338, -31, 690, 134),
        s.part("乚", 9634, 646, -58, 965, 838),
    )
    yield s.finish(
        "𠮼",
        "口の右を横と亅、内から右払い",
        mouth(s),
        s.part("亅", 9693, 467, -78, 719, 840),
        s.cross(365, 955, 572),
        s.stroke("㇏", 402, 87, 975, 489),
    )
    yield s.finish(
        "𠯃",
        "凵の中は口、下に亅",
        *pit(s, 108, 900, 834, 231),
        mouth(s, 264, 385, 752, 748),
        s.part("亅", 9693, 259, -77, 551, 327),
    )
    yield s.finish(
        "𠯕",
        "口の下は上の横が左に出る匹",
        mouth(s, 202, 420, 824, 801),
        s.cross(59, 957, 338),
        s.stroke("㇄", 149, -64, 906, 351),
        s.part("儿", 10839, 292, 61, 855, 352),
    )
    yield s.finish(
        "𠯛",
        "横と払いの内に古",
        s.cross(47, 955, 623),
        remap(
            s.stroke("㇓", 43, 164, 495, 838),
            lambda x, y: (
                x - round(min(81, max(0, (780 - y) * 0.32))) if x > 210 else x,
                y,
            ),
        ),
        s.part("古", 11899, 292, -75, 939, 571),
    )
    yield s.finish(
        "𠯮",
        "口の下に縦で二分した口",
        mouth(s, 227, 429, 791, 804),
        mouth(s, 122, -65, 901, 360),
        solid(459, 7, 527, 328),
    )
    yield s.finish(
        "𠯵",
        "口の下に折れと横、下端に八",
        mouth(s, 199, 504, 822, 820),
        s.bend(140, 733, 215, 412, 63),
        s.cross(52, 963, 211),
        s.part("只", 11905, 50, -78, 950, 152, keep=(0, 1)),
    )
    yield s.finish(
        "𠯶",
        "己の中央から横折れはね、内に口",
        s.bend(120, 757, 558, 783),
        s.post(135, 284, 610, 64, True),
        solid(139, 576, 788, 606),
        s.part("𠃌", 59422, 164, -76, 940, 479),
        s.cross(166, 680, 299, 0.6),
        mouth(s, 147, -42, 610, 218),
    )


def suffixes(s):
    yield s.finish(
        "𠯷",
        "乃の内に厶、左は口",
        mouth(s, 59, 85, 333, 739),
        s.part("乃", 9602, 271, -76, 954, 831),
        ink(s.part("勾", 11531, 497, 82, 746, 385, keep=(0,)), 6, 4),
    )
    yield s.finish(
        "𠰆",
        "口の右に二横と縦、下に乙",
        mouth(s, 60, 71, 343, 738),
        s.post(473, 460, 763, 63, True),
        s.cross(492, 933, 758),
        s.cross(495, 896, 631),
        s.cross(393, 955, 461),
        s.part("乙", 9633, 395, -63, 965, 393),
    )
    yield s.finish(
        "𠰗",
        "口の右は払いに八と丂",
        mouth(s, 52, 66, 321, 750),
        s.part("乊", 9612, 365, 701, 876, 835, keep=(2,)),
        ink(s.stroke("㇒", 343, 424, 573, 751), 6, 4),
        ink(s.stroke("㇏", 667, 479, 965, 747), 5, 5),
        s.part("丂", 9513, 424, -75, 856, 471),
    )
    yield s.finish(
        "𠰜",
        "口の右に亅、丷と横、上に払い",
        mouth(s, 58, 76, 321, 735),
        s.part("亅", 9693, 483, -79, 700, 845),
        s.part("乊", 9612, 378, 622, 897, 773, keep=(2,)),
        s.part("丷", 9587, 380, 344, 895, 578),
        s.cross(344, 963, 267),
    )
    yield s.finish(
        "𠰲",
        "口の右に木の横と縦、点と離れた払い",
        mouth(s, 58, 84, 317, 751),
        s.upright(622, -78, 837),
        s.cross(364, 962, 554),
        s.part("丶", 9586, 732, 659, 864, 793),
        s.part("川", 16653, 321, -76, 548, 482, keep=(0,)),
        ink(s.stroke("㇏", 735, -9, 968, 489), 11, 3),
    )
    yield s.finish(
        "𠱣",
        "口の右は弓の中に土",
        mouth(s, 61, 87, 315, 762),
        remap(
            s.part("弓", 17194, 374, -77, 960, 832)[0],
            lambda x, y: (x, y + 85 if 174 < y < 672 else y),
        ),
        s.upright(561, 57, 305),
        s.cross(417, 794, 154, 0.64),
        s.stroke("㇀", 365, 13, 784, 129),
    )
    yield s.finish(
        "𠱨",
        "口の右に横から曲がる画、その内に凵二つと縦",
        mouth(s, 57, 75, 316, 726),
        fit(
            [[start(333, 765), line(340, 736)] + s.glyph("凬", 11106)[1][6:18] + [END]],
            358,
            -56,
            969,
            813,
        ),
        *[s.part("凵", 11117, 393, y, 741, y + 264) for y in (38, 368)],
        s.upright(537, -77, 679, 59),
    )
    yield s.finish(
        "𠱩",
        "兀と冂を重ね、中に一と口",
        s.cross(56, 955, 740),
        s.part("儿", 10839, 231, 382, 800, 753),
        box(s, 110, -78, 922, 663),
        s.cross(263, 748, 284, 0.6),
        mouth(s, 287, 8, 696, 230),
    )
    yield s.finish(
        "𠱫",
        "立と口の間に短い払い",
        s.part("立", 29488, 58, 373, 956, 848),
        mouth(s, 182, -79, 853, 263),
        fit([flick(s, 360, 264)], 346, 224, 506, 389),
    )
