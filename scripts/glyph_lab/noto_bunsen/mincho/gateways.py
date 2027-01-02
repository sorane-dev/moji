"""Gold and length variants, and figures within doors."""

from .alternates import remap
from .brine import salt_boxes
from .crossed_hands import again, mu
from .forests import crosses
from .fragments import fit
from .jade import bar
from .lips import drop
from .metals import gold, metal
from .mouths import mouth
from .partners import people
from .pits import pit
from .relics import slant
from .singles import Drawing, collect, ink
from .skeins import hanging, out
from .soils import cap
from .sprouts import shelter
from .squares import box
from .sunshine import sun
from .towns import slope
from .tracks import wings


def length(s, r=398):
    return s.part("肆", 32390, 36, -45, r, 820, keep=(0,))


def gates(s):
    return s.part("閨", 42755, keep=(2, 3, 4, 5, 6, 7))


def tier(s, x, b, r, t, join):
    w = (r - x) // 8
    y = b + 174 if join else b + 151
    left = x + 3 * w - 22
    right = x + 5 * w - 25
    return [
        bar(s, x, t - 109, r, t),
        mouth(s, x + w, t - 253, r - w + 8, t - 116),
        sun(s, t - 442, t - 266, x + 26, r - 26),
        *[
            s.post(j, y + 8 if join else y + 47, t - 395 if join else t - 466, 48)
            for j in (left, right)
        ],
        s.cross(x, r, y, 0.49),
        s.cross(x + 26, r - 20, b + 47, 0.44),
        s.upright((x + r) // 2 - 26, b - 97, y + 5, 53),
        *([s.cross(x, r, y - 56, 0.35)] if join else []),
    ]


def chair(s):
    p = s.glyph("長", 42683)[0]
    return [p[:28] + p[40:]]


def melon(s):
    p = s.glyph("瓜", 26766)[0]
    return [
        ink(fit([p[:12] + p[16:]], 345, -5, 782, 459), 3, 4),
        ink(s.stroke("㇒", 694, 177, 802, 314), 7, 4),
    ]


def master(s, x, b, r, t):
    return [
        ink(shelter(s, b + (t - b) // 2, t, x, r), 5, 4),
        s.upright((x + r) // 2 - 30, b, b + (t - b) * 59 // 100),
    ]


def wall(s):
    return [
        ink(s.stroke("㇓", 132, -76, 307, 812), 9, 4),
        s.cross(197, 863, 754, 0.69),
        s.cross(38, 960, 356, 0.8),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨰆",
        "金偏の右に穴と三つの瓜",
        metal(s, 372),
        s.part("穴", 29262, 382, 612, 963, 841, keep=(0, 2)),
        ink(s.stroke("㇟", 707, 638, 917, 770), 6, 4),
        ink(s.part("瓜", 26766, 421, 311, 950, 606), 3, 3),
        *[ink(s.part("瓜", 26766, x, -74, x + 280, 296), 4, 3) for x in (381, 691)],
    )
    yield s.finish(
        "𨰵", "轟の下に金を重ねる", s.part("轟", 39933, 45, 240, 942, 840), gold(s, 317)
    )
    yield s.finish(
        "𨱳",
        "镸、撇の下を犮",
        length(s),
        cap(s, 423, 915, 834),
        s.part("犮", 25857, 375, -75, 949, 687),
    )
    yield s.finish(
        "𨰐",
        "金偏、𦥑で囟を挟み、横と火",
        metal(s, 356),
        fit(collect(wings(s, 448, True)), 389, 391, 963, 843),
        ink(s.part("火", 24711, 366, -78, 970, 350), 7, 3),
    )
    yield s.finish(
        "𨰩",
        "亠、口と日に二本の縦、右に攵、下に金",
        fit(collect(tier(s, 40, 96, 578, 836, True)), 41, 310, 551, 840),
        ink(s.part("攵", 19897, 514, 324, 966, 821), 5, 4),
        gold(s, 347),
    )
    yield s.finish(
        "𨰮",
        "金偏、亠と口と日、間を空けた二縦、右に卜と又",
        metal(s, 344),
        *tier(s, 359, 38, 710, 840, False),
        s.post(803, 441, 831, 57),
        s.cross(819, 961, 663, 0.43),
        again(s, 686, -76, 971, 490),
        s.cross(345, 491, 277, 0.36),
        s.cross(576, 695, 277, 0.42),
    )
    yield s.finish(
        "𨰯",
        "亠と口と日、間を空けた二縦、右に支と金",
        *tier(s, 38, 19, 512, 837, False),
        ink(s.part("支", 19889, 523, 435, 960, 829), 5, 3),
        gold(s, 417, 503, -43, 963),
        s.cross(41, 210, 277, 0.34),
        s.cross(321, 505, 277, 0.42),
    )
    yield s.finish(
        "𨰳",
        "金偏の右上は交差と四点を囲んだ鹵。日と口の下から縦画を出す",
        metal(s, 411),
        *salt_boxes(s, 427, 958, 421, 837),
    )
    yield s.finish("𨱗", "長の内側に人", *chair(s), people(s, 406, 413, 765, 702))
    yield s.finish(
        "𨱘",
        "長の脚を払いに替え、中を逆の八にする",
        *wall(s),
        remap(
            fit([slant(s)], 299, 355, 494, 764)[0],
            lambda x, y: (x + round((551 - y) * 0.81), y),
        ),
        fit([slant(s)], 474, 351, 697, 765),
        ink(s.stroke("㇏", 489, -76, 948, 386), 5, 4),
    )
    yield s.finish(
        "𨱶",
        "镸に縦二本と横二つ、下を右にはねる",
        length(s, 393),
        s.upright(473, 197, 828),
        s.cross(381, 622, 557, 0.46),
        slope(s, 401, 151, 623, 303),
        s.stroke("㇟", 635, -53, 944, 833),
        ink(s.stroke("㇟", 795, 134, 961, 774), 7, 6),
        s.cross(721, 957, 535, 0.47),
    )
    yield s.finish(
        "𨱸",
        "镸、囲みと二縦、横を二本通す",
        length(s, 372),
        box(s, 450, -76, 951, 733),
        *[s.upright(x, -44, 834, 53) for x in (585, 740)],
        *[s.cross(396, 958, y, 0.49) for y in (456, 210)],
    )
    yield s.finish(
        "𨲄",
        "镸、厶、小と又",
        length(s),
        mu(s, 419, 573, 960, 834),
        s.upright(659, 245, 601),
        ink(s.stroke("㇒", 411, 290, 605, 536), 7, 5),
        drop(s, 761, 287, 941, 538),
        again(s, 354, -80, 966, 281),
    )
    yield s.finish(
        "𨲑",
        "镸、刀と又、下に云",
        length(s),
        ink(s.part("刀", 11138, 437, 582, 931, 807), 6, 4),
        again(s, 411, 267, 949, 558),
        ink(s.part("云", 9707, 432, -65, 944, 253), 4, 5),
    )
    yield s.finish(
        "𨲥",
        "镸、八と田、下に牛",
        length(s),
        s.cross(552, 882, 763, 0.42),
        *out(s, 409, 533, 972, 813),
        s.part("田", 26957, 464, 265, 894, 637),
        ink(s.part("牛", 25730, 419, -78, 961, 307), 4, 3),
    )
    yield s.finish(
        "𨲶",
        "镸の右に出、方と折れた又",
        length(s, 374),
        s.part("出", 11127, 401, 365, 658, 829),
        ink(s.part("方", 20103, 356, -78, 651, 356), 6, 3),
        ink(s.stroke("㇒", 655, 398, 842, 838), 10, 5),
        again(s, 628, -74, 964, 645),
    )
    yield s.finish(
        "𨲻",
        "镸、縦と撇を四つの人に重ねて、下に左",
        length(s),
        *hanging(s, 411, 405, 951, 837),
        s.part("左", 16668, 386, -69, 960, 419),
    )
    yield s.finish(
        "𨲼",
        "镸、人、囲いの中に縦と四つの交差",
        length(s, 377),
        shelter(s, 570, 843, 362, 970),
        s.upright(641, -75, 675),
        ink(s.stroke("㇒", 375, 471, 583, 598), 7, 5),
        drop(s, 751, 450, 945, 625),
        box(s, 453, -72, 922, 473),
        *[p for x in (519, 712) for p in crosses(s, x, 24, x + 121, 385)],
    )
    yield s.finish(
        "𨳡",
        "門に二本のうち左が撇になった縦、左右に横",
        gates(s),
        s.part("川", 16653, 204, -76, 441, 431, keep=(0,)),
        s.upright(544, -60, 434),
        s.cross(202, 408, 220, 0.4),
        s.cross(584, 789, 221, 0.49),
    )
    yield s.finish(
        "𨳥",
        "門、折れと払い、左右に点と撇",
        gates(s),
        ink(s.stroke("㇇", 214, -40, 543, 433), 5, 4),
        ink(s.stroke("㇏", 488, 29, 791, 384), 6, 4),
        drop(s, 191, 149, 355, 314),
        ink(s.stroke("㇒", 627, 182, 781, 353), 8, 4),
    )
    yield s.finish(
        "𨴓", "門の中に危", gates(s), ink(s.part("危", 11723, 189, -36, 774, 461), 3, 4)
    )
    yield s.finish(
        "𨴘",
        "門の中に厶と丑",
        gates(s),
        mu(s, 249, 261, 764, 476),
        ink(s.part("丑", 9536, 212, 21, 777, 254), 5, 4),
    )
    yield s.finish(
        "𨴟",
        "門の中に人偏三つ",
        gates(s),
        *[ink(s.part("亻", 9780, x, -49, x + 188, 458), 5, 3) for x in (186, 371, 552)],
    )
    yield s.finish(
        "𨴳",
        "門の中に人偏と瓜に似た払い",
        gates(s),
        s.part("亻", 9780, 190, -47, 398, 466),
        *melon(s),
    )
    yield s.finish(
        "𨵊", "門の中に戔", gates(s), ink(s.part("戔", 18541, 210, 20, 807, 470), 3, 3)
    )
    yield s.finish(
        "𨵐", "門の中に股", gates(s), ink(s.part("股", 32441, 201, 15, 801, 465), 3, 3)
    )
    yield s.finish(
        "𨵑",
        "門の中に横二つと二つの山、一方を払いにする",
        gates(s),
        *[
            p
            for x in (199, 531)
            for p in (s.cross(x, x + 264, 394, 0.47), pit(s, x + 16, x + 236, 312, 76))
        ],
        ink(s.stroke("㇓", 213, -46, 378, 421), 7, 4),
        s.upright(624, -21, 426),
    )
    yield s.finish("𨵜", "門の中に黾", gates(s), s.part("黾", 47043, 253, 24, 809, 468))
    yield s.finish("𨵨", "門の中に洫", gates(s), s.part("洫", 23278, 183, 19, 779, 474))
    yield s.finish("𨵬", "門の中に限", gates(s), s.part("限", 42987, 217, 16, 778, 462))
    yield s.finish(
        "𨵭", "門の中に建", gates(s), ink(s.part("建", 17150, 200, 22, 782, 470), 2, 3)
    )
    yield s.finish(
        "𨵰",
        "門の中に下を三つ",
        gates(s),
        ink(s.part("下", 9524, 275, 227, 717, 460), 4, 5),
        *[ink(s.part("下", 9524, x, -55, x + 259, 206), 5, 5) for x in (203, 499)],
    )
    yield s.finish(
        "𨵼",
        "門の中に人と縦を三組",
        gates(s),
        *master(s, 208, 228, 790, 518),
        *[p for x in (176, 515) for p in master(s, x, -54, x + 293, 305)],
    )
    yield s.finish(
        "𨶃", "門の中に託", gates(s), ink(s.part("託", 37549, 189, 29, 784, 465), 3, 3)
    )
