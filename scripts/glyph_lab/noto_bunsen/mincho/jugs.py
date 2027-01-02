"""Wine, sorting grain and gold."""

from .alternates import line, start
from .boars import curved_hook
from .brine import salt_boxes
from .crossed_hands import again
from .crosses import plus
from .forests import crosses
from .fragments import fit, solid
from .granaries import cross_piece
from .jade import bar
from .lips import drop
from .mouths import low, mouth
from .outstretched import broad
from .partners import net
from .pits import pit
from .platters import dish
from .shells import parted
from .silk import cord
from .singles import Drawing, collect, ink
from .skeins import hanging
from .soils import cap
from .sprouts import shelter
from .towns import slope


def wine(s, r=438):
    return s.part("酸", 41061, 38, -71, r, 824, keep=(5, 6, 7, 8, 9, 10))


def jug(s, t=390, x=60, b=-71, r=943):
    return s.part("酉", 40961, x, b, r, t)


def grain(s, b=463, x=42, r=957, t=835):
    return ink(s.part("悉", 17822, x, b, r, t, keep=(0, 5)), 1, 4)


def metal(s, r=447):
    return s.part("針", 41281, 24, -75, r, 838, keep=(0, 1, 3, 4))


def down(s, x, b, r, t):
    return fit(collect(low(s)), x, b, r, t)


def kind(s, t):
    return [grain(s, t), ink(down(s, 59, t - 268, 953, t + 24), 6, 5)]


def support(s, x, b, r, t):
    p, *holes = s.glyph("里", 41263)
    q = (
        p[:11]
        + [
            line(42, -55),
            line(59, -121),
            line(153, -87),
            line(941, 14),
            line(941, 35),
            line(532, -5),
        ]
        + p[18:]
    )
    return ink(fit([q, *holes], x, b, r, t), 2, 3)


def lowered_field(s):
    *holes, frame = ink(s.part("田", 26957, 220, 207, 815, 498), 6, 6)
    frame[0] = start(214, 486)
    frame[10:15] = [line(790, 486)]
    return [*holes, frame]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨢀",
        "酉偏、爻に左払い、横と子",
        wine(s),
        *crosses(s, 462, 518, 945, 831),
        s.cross(419, 965, 411, 0.56),
        ink(s.stroke("㇒", 419, 170, 726, 537), 7, 4),
        ink(s.part("子", 15340, 474, -79, 959, 348), 6, 4),
    )
    yield s.finish(
        "𨢃",
        "酉偏の右は宀、正と横",
        wine(s),
        s.part("宀", 15418, 453, 558, 970, 837),
        s.part("正", 22573, 457, -41, 957, 556),
        s.cross(454, 951, 350, 0.5),
    )
    yield s.finish(
        "𨢒",
        "臣、短い左払いと三横、下に酉",
        s.part("臣", 33137, 92, 391, 481, 801),
        s.part("𠂉", 59413, 477, 558, 950, 834),
        s.cross(574, 883, 553, 0.53),
        s.cross(548, 925, 419, 0.56),
        jug(s, 382),
    )
    yield s.finish(
        "𨢫",
        "酉偏、背中合わせの折れに口",
        wine(s),
        s.bend(457, 827, 429, 794),
        s.bend(484, 715, 524, 683, 52),
        solid(490, 566, 749, 594),
        solid(510, 435, 852, 462),
        s.post(466, 231, 524),
        s.cross(496, 792, 332, 0.41),
        s.post(569, 260, 382),
        s.cross(590, 822, 268, 0.39),
        curved_hook(s, 485, -78, 947, 292),
        mouth(s, 471, 27, 722, 213),
    )
    yield s.finish(
        "𨢹",
        "皮と刑の下に酉",
        s.part("皮", 27646, 41, 388, 475, 838),
        s.part("刑", 11163, 474, 382, 942, 811),
        jug(s, 363),
    )
    yield s.finish(
        "𨢺",
        "酉偏の右に厶と胥",
        wine(s, 431),
        ink(s.part("酸", 41061, 438, 669, 970, 845, keep=(2,)), 3, 4),
        s.part("胥", 32583, 441, -76, 975, 611),
    )
    yield s.finish(
        "𨣎",
        "酉偏の右は短い払いと横、田、皿",
        wine(s, 420),
        s.part("𠂉", 59413, 414, 523, 963, 837),
        s.part("田", 26957, 508, 312, 916, 641),
        dish(s, 295, 429, 968, -40),
    )
    yield s.finish(
        "𨣜",
        "酉偏の右に朿、貝",
        wine(s, 437),
        s.part("朿", 20750, 444, 371, 968, 835),
        s.part("貝", 38774, 449, -78, 962, 381),
    )
    yield s.finish(
        "𨣠",
        "酉偏の右に罒、二つの交差と干",
        wine(s),
        *net(s, 474, 630, 934, 819),
        s.cross(452, 956, 491, 0.54),
        ink(s.stroke("㇒", 442, 245, 695, 636), 8, 4),
        drop(s, 451, 245, 633, 474),
        *cross_piece(s, 693, 243, 974, 454),
        ink(s.part("干", 16877, 465, -80, 971, 229), 5, 4),
    )
    yield s.finish(
        "𨣩",
        "四つの人と撇、兀、下に酉",
        *hanging(s, 73, 538, 916, 840),
        s.cross(37, 960, 492, 0.62),
        *parted(s, 68, 351, 931, 529),
        s.cross(573, 819, 411, 0.38),
        jug(s, 336),
    )
    yield s.finish(
        "𨣬",
        "酉偏の右に雨、厂と巴",
        wine(s, 419),
        s.part("雷", 43306, 430, 488, 966, 827, keep=(0, 1, 2, 3, 9)),
        s.part("厚", 11780, 403, -78, 953, 483, keep=(4,)),
        s.part("巴", 16687, 553, -41, 967, 358),
    )
    yield s.finish(
        "𨣳",
        "酉偏の右は亠、口二つと三横、真ん中を縦に通す",
        wine(s, 413),
        bar(s, 419, 721, 966, 844),
        mouth(s, 505, 537, 880, 713),
        mouth(s, 476, 346, 915, 534),
        s.cross(420, 959, 305, 0.55),
        s.post(571, 169, 330, 55),
        s.post(776, 159, 331, 55),
        s.cross(430, 957, 176, 0.54),
        s.cross(474, 921, 43, 0.5),
        s.upright(655, -78, 161),
    )
    yield s.finish(
        "𨤁",
        "酉偏の右に山、中央を縦に分けた口と炎",
        wine(s, 417),
        pit(s, 461, 926, 819, 662),
        s.upright(659, 409, 835),
        mouth(s, 464, 376, 943, 630),
        drop(s, 527, 436, 603, 562),
        ink(s.stroke("㇒", 748, 424, 852, 564), 7, 3),
        ink(s.part("炎", 24782, 423, -80, 961, 376), 6, 5),
    )
    yield s.finish(
        "𨤅",
        "三撇に酉、鬲を重ね、下の脚は三つに分け右に彳",
        *[ink(s.stroke("㇒", 33, y, 219, y + 276), 11, 5) for y in (0, 279, 549)],
        jug(s, 811, 236, 535, 693),
        s.part("鬲", 45386, 236, 125, 680, 535),
        *[s.upright(x, -71, 87, 54) for x in (455, 614)],
        ink(s.stroke("㇓", 154, -79, 327, 112), 9, 4),
        s.part("彳", 17387, 675, -74, 958, 836),
    )
    yield s.finish(
        "𨤊",
        "酉偏の右に撇と二点、罒の下に爻、匕と又",
        wine(s, 402),
        ink(s.stroke("㇓", 388, 579, 526, 817), 6, 3),
        cap(s, 502, 910, 837),
        drop(s, 594, 617, 708, 764),
        drop(s, 808, 613, 957, 733),
        *net(s, 478, 386, 952, 616),
        s.post(444, 43, 434),
        *crosses(s, 523, 185, 684, 410),
        solid(478, 120, 695, 149),
        ink(s.stroke("㇒", 497, 4, 687, 105), 7, 2),
        ink(s.stroke("㇟", 444, -65, 681, 117), 5, 4),
        again(s, 682, -76, 974, 357),
    )
    yield s.finish(
        "𨤌",
        "酉偏の右上は交差と四点を囲んだ鹵。日と口の下から縦画を出す",
        wine(s, 397),
        *salt_boxes(s, 431, 958, 423, 835),
    )
    yield s.finish(
        "𨤏",
        "上と下の横を右の縦でつなぎ、中に釆",
        s.bend(59, 767, -20, 774),
        s.cross(36, 964, -41, 0.78),
        s.part("釆", 41255, 87, 41, 690, 695),
    )
    yield s.finish(
        "𨤓",
        "釆の縦を延ばし、左右に双手、下に目",
        cap(s, 115, 867, 840),
        s.cross(54, 947, 517, 0.65),
        s.upright(465, 232, 751),
        s.part("釆", 41255, 210, 560, 779, 735, keep=(0, 1)),
        s.post(127, 361, 480),
        slope(s, 44, 294, 339, 411),
        ink(s.stroke("㇓", 78, 193, 417, 502), 7, 5),
        again(s, 563, 219, 935, 463),
        s.part("目", 27746, 190, -76, 824, 245),
    )
    yield s.finish(
        "𨤖", "釆と双手、下に巴", *kind(s, 562), s.part("巴", 16687, 158, -54, 926, 306)
    )
    yield s.finish(
        "𨤗",
        "釆、大と目",
        grain(s, 490),
        ink(broad(s, 213, 52, 949, 531), 4, 5),
        s.part("目", 27746, 196, -72, 826, 310),
    )
    yield s.finish(
        "𨤙",
        "釆と大、下に糸",
        grain(s, 527),
        ink(broad(s, 267, 56, 945, 538), 4, 4),
        ink(cord(s, 141, -74, 886, 345), 6, 4),
    )
    yield s.finish(
        "𨤝",
        "釆の下に三縦四横、左右に撇と十",
        grain(s, 487),
        s.upright(466, -80, 472),
        *[s.cross(49, 950, y, 0.65) for y in (411, 306, 197, 96)],
        *[s.upright(x, 199, 508) for x in (278, 661)],
        s.cross(64, 397, 1, 0.5),
        ink(s.stroke("㇓", 51, -76, 275, 93), 7, 4),
        *plus(s, 622, 4, 943, 83, -77, 57),
    )
    yield s.finish(
        "𨤦",
        "凵の内に口、里",
        pit(s, 93, 897, 814, 485),
        mouth(s, 294, 576, 716, 830),
        s.part("里", 41263, 64, -48, 947, 479),
    )
    yield s.finish(
        "𨤬",
        "上は共。田から下の横画三本まで縦画を一本通す",
        *[s.upright(x, 593, 837) for x in (305, 621)],
        s.cross(87, 946, 718, 0.68),
        s.cross(49, 968, 598, 0.79),
        ink(s.stroke("㇒", 32, 381, 369, 626), 7, 4),
        ink(s.stroke("㇏", 595, 385, 950, 618), 9, 5),
        lowered_field(s),
        solid(469, -44, 531, 297),
        s.cross(90, 927, 138, 0.58),
        s.cross(150, 852, 42, 0.54),
        s.cross(44, 963, -56, 0.68),
    )
    yield s.finish(
        "𨤺",
        "來の下に厂と里、右に支",
        ink(s.part("來", 10063, 30, 469, 571, 831), 4, 2),
        s.part("厚", 11780, 34, -76, 555, 460, keep=(4,)),
        support(s, 165, -74, 559, 379),
        s.part("支", 19889, 557, -77, 966, 832),
    )
    yield s.finish(
        "𨤾",
        "人の下に三横、左縦を二本、下に丷",
        shelter(s, 418, 841),
        s.post(292, 255, 576),
        s.cross(317, 708, 528, 0.57),
        s.cross(323, 784, 390, 0.59),
        s.cross(102, 899, 249, 0.66),
        s.upright(470, -25, 280),
        s.part("金", 41269, 214, 6, 806, 211, keep=(0, 1)),
        s.cross(59, 949, -48, 0.7),
    )
    yield s.finish(
        "𨥀",
        "人の下に点、木の上に短い払いと点、下に一",
        shelter(s, 426, 842),
        ink(s.part("丶", 9586, 243, 344, 407, 532), 15, 11),
        ink(s.stroke("㇒", 477, 342, 661, 588), 19, 7),
        ink(s.part("丶", 9586, 634, 313, 827, 462), 16, 8),
        s.cross(115, 907, 243, 0.63),
        s.upright(465, -38, 355),
        ink(s.stroke("㇒", 133, 4, 381, 218), 17, 8),
        ink(s.part("丶", 9586, 609, -2, 849, 202), 16, 11),
        s.cross(72, 939, -41, 0.7),
    )
    yield s.finish(
        "𨥃",
        "金偏に縦二本、右下にはね",
        metal(s, 447),
        s.cross(393, 963, 402, 0.71),
        s.part("川", 16653, 350, -78, 610, 836, keep=(0,)),
        s.stroke("㇟", 719, -54, 962, 817),
    )
    yield s.finish(
        "𨥄",
        "人の下に丷を三重にし縦、下に一",
        shelter(s, 424, 836),
        drop(s, 312, 380, 471, 535),
        ink(s.stroke("㇒", 495, 354, 692, 551), 11, 4),
        drop(s, 186, 261, 355, 460),
        ink(s.stroke("㇒", 656, 273, 807, 447), 12, 4),
        s.cross(95, 889, 225, 0.65),
        s.upright(461, -29, 399),
        s.part("金", 41269, 207, -1, 806, 197, keep=(0, 1)),
        s.cross(63, 948, -51, 0.69),
    )
    yield s.finish(
        "𨥩",
        "金偏に風構え、二横と縦",
        metal(s, 376),
        s.part("風", 44099, 324, -80, 971, 814, keep=(3,)),
        s.cross(444, 790, 547, 0.55),
        s.cross(429, 773, 343, 0.56),
        s.upright(611, -72, 367),
    )
