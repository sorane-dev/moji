"""Several small dot, bar and post contrasts within compounds."""

from .alternates import END, curve, start, window
from .compact import cell
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink
from .towns import slope


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𢑱",
        "上は右を縦に折る彐。米の右の分は右上に短い横画を置く。下の大は左右につなげる",
        s.bend(198, 751, 586, 795, 65),
        solid(211, 685, 771, 714),
        solid(188, 586, 774, 615),
        s.part("𢑱", 59970, 34, 210, 403, 569, keep=(6,)),
        s.part("𢑱", 59970, 55, 416, 185, 550, keep=(2,)),
        s.part("𢑱", 59970, 274, 438, 386, 570, keep=(1,)),
        ink(s.part("分", 11147, 413, 366, 586, 518, keep=(0,)), 10, 3),
        ink(s.part("兮", 10918, 608, 388, 968, 566, keep=(2,)), 2, 2),
        ink(s.part("分", 11147, 377, 209, 849, 413, keep=(2,)), 7, 3),
        ink(s.part("大", 14054, 41, -77, 971, 227), 3, 10),
    )
    yield finish(
        s,
        "籏",
        "竹冠の下は縦画で始まる方。右は𠂉の下に丷を置き、其の横画に接する",
        s.part("笆", 29600, 36, 586, 961, 837, keep=(3, 4)),
        s.part("籏", 30284, 41, -78, 422, 589, keep=(6,)),
        s.part("旃", 20122, 405, 394, 946, 613, keep=(4,)),
        ink(s.part("羊", 31866, 543, 307, 688, 445, keep=(0,)), 6, 3),
        ink(s.stroke("㇒", 708, 312, 832, 449), 12, 4),
        s.cross(467, 918, 321, 0.47),
        s.cross(422, 967, 93, 0.61),
        *[solid(x, 105, x + 59, 337) for x in (550, 770)],
        solid(577, 177, 793, 202),
        solid(577, 249, 793, 274),
        ink(s.part("旗", 20163, 410, -77, 977, 70, keep=(0, 1)), 0, 4),
        variation=2,
    )
    p = s.glyph("旃", 20122)
    y = [p[0], window(535, 264, 808, 502), s.upright(631, 294, 467, 74)]
    yield finish(
        s,
        "𩔣",
        "旃の中は短い縦画、その下の横画とは離す。右は頁",
        fit([p[3]], 23, -78, 258, 835),
        fit([p[4]], 245, 540, 603, 838),
        fit(y, 252, -76, 614, 545),
        s.part("䫓", 8725, 579, -76, 974, 828, keep=(1, 2, 7, 8, 9, 10)),
    )
    yield finish(
        s,
        "𣟳",
        "木の右は一点しんにょうの還。口の下は衣の右払いと左の折れを保つ",
        s.part("櫣", 22327, keep=(1,)),
        s.part("櫣", 22327, 21, -77, 359, 840, keep=(7,)),
        s.part("還", 40615, 307, 573, 493, 811, keep=(1,)),
        ink(s.part("睘", 27905, 459, 43, 976, 829), 3, 0),
        variation=0,
    )
    hole, crossed = s.glyph("夊", 14000)
    crossed = (
        [start(222, 651)]
        + crossed[8:-2]
        + [curve((268, 569), (238, 619), (222, 651)), END]
    )
    yield finish(
        s,
        "𢥝",
        "忄の右は夒。頁の左に止、右に上を閉じた巳、下は夊",
        s.part("㦬", 4019, 18, -77, 225, 838, keep=(5, 6)),
        s.part("㦬", 4019, 233, 444, 333, 655, keep=(4,)),
        s.cross(322, 968, 757, 0.68),
        ink(s.stroke("㇒", 581, 644, 680, 775), 14, 1),
        cell(s, 540, 392, 748, 670, (485, 576), stem=50),
        s.upright(346, 370, 637, 46),
        s.upright(439, 394, 705, 47),
        s.cross(458, 565, 528, 0.31),
        slope(s, 317, 331, 585, 439),
        s.part("𡖂", 59764, 798, 349, 979, 697, keep=(5, 6)),
        ink(s.part("頁", 43856, 383, 219, 880, 351, keep=(0, 1)), 3, 6),
        ink(fit([hole, crossed], 307, -77, 975, 272), 6, 6),
    )
    yield finish(
        s,
        "𫰁",
        "旗の下に大。大の頭を左の払いにつなぐ",
        s.part("旗", 20163, 39, 244, 959, 838),
        ink(s.part("大", 14054, 37, -80, 968, 285), 2, 7),
    )
    p, q, a, b, c = s.glyph("臱", 33162)
    body = [start(169, 409)] + p[11:42] + [END]
    face = p[:8] + p[46:]
    yield finish(
        s,
        "𥵨",
        "竹冠。自の下に縦画を置き冖につなぐ。下の儿は右をはね、方は縦画",
        s.part("籩", 30344, 41, 593, 958, 835, keep=(3,)),
        ink(fit([face, a, b, c], 189, 380, 857, 680), 0, 1),
        s.upright(466, 297, 361),
        fit([body], 42, 185, 954, 338),
        fit([q], 59, -77, 936, 197),
    )
