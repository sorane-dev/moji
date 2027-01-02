"""Walking and early heart forms in the supplementary planes."""

from .alternates import END, line, remap, start
from .bends import flick
from .crossed_hands import mu
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink
from .sprouts import shelter
from .squares import box
from .strides import veil, walk
from .summer import foot


def draw(original):
    s = Drawing(original)
    yield from last(s)
    yield from drops(s)
    yield from roofed(s)
    yield from joined(s)
    yield from turns_below(s)
    yield from folded(s)
    yield from tall(s)


def mind(s, r=325):
    return s.part("性", 17673, 36, -78, r, 840, keep=(0, 1, 2))


def heart(s, t=278, x=59, r=946, b=-65):
    return s.part("忘", 17546, x, b, r, t, keep=(0, 1, 2, 3))


def compact_heart(s, x, b, r, t):
    # The bottom of 意 has all the dots and turns for a shallow 心.
    if t - b > 270:
        shape = heart(s, t, x, r, b)
        if r - x >= 550:
            return shape
        return [
            ink([path], 2 if i == 1 else 9, 0 if i == 1 else 4)[0]
            for i, path in enumerate(shape)
        ]
    shape = s.part("意", 18047, x, b, r, t, keep=(0, 1, 2, 3))
    return [
        ink([path], (3 if i == 1 else 11) if r - x < 550 else 1, 0 if i == 1 else 5)[0]
        for i, path in enumerate(shape)
    ]


def right(s, x=700):
    return s.part("術", 36621, x, -75, 960, 791, keep=(0, 5))


def last(s):
    yield s.finish(
        "𢕽",
        "彳と戈の間に白と凵に人",
        walk(s, 245),
        s.part("白", 27572, 285, 392, 577, 836),
        pit(s, 244, 592, 275, 74),
        ink(s.part("人", 9779, 251, -55, 557, 382), 9, 7),
        s.part("戈", 18525, 569, -74, 974, 845),
    )
    yield s.finish(
        "𢖋",
        "行の中に土、田と廾",
        walk(s, 297),
        s.part("土", 13234, 298, 559, 723, 845),
        s.part("田", 26957, 347, 209, 687, 533),
        s.part("弄", 17168, 286, -70, 742, 207, keep=(1,)),
        right(s, 735),
    )
    yield s.finish(
        "𢖎",
        "彳と西の下に大、さらに㠯",
        walk(s, 305),
        s.cross(342, 950, 776, 0.63),
        solid(523, 539, 578, 797),
        solid(722, 539, 777, 797),
        s.post(404, 520, 651, 53, True),
        s.bend(415, 835, 516, 667, 54),
        solid(446, 562, 858, 589),
        ink(s.part("大", 14054, 319, 255, 962, 536), 3, 5),
        s.part("㠯", 3622, 500, -78, 805, 267),
    )
    yield s.finish(
        "𢖡",
        "行の中に去、幺二つ、廾",
        walk(s, 271),
        s.part("去", 11836, 275, 465, 724, 835),
        *[s.part("幼", 16893, x, 192, x + 210, 450, keep=(0, 1)) for x in (284, 511)],
        s.part("弄", 17168, 283, -73, 736, 182, keep=(1,)),
        right(s, 738),
    )
    yield s.finish(
        "𢖣",
        "彳と臼に囟、下に火",
        walk(s, 282),
        s.part("𦥑", 60853, 339, 329, 495, 817, keep=(0,)),
        s.part("𦥑", 60853, 801, 329, 954, 817, keep=(1,)),
        s.part("囟", 13127, 513, 317, 778, 843),
        s.cross(304, 958, 282, 0.54),
        s.part("火", 24711, 298, -74, 964, 268),
    )


def drops(s):
    yield s.finish(
        "𢖩",
        "左右の点で乚を挟む",
        s.part("心", 17518, 58, 170, 258, 626, keep=(0,)),
        s.part("乚", 9634, 333, -49, 748, 848),
        drop(s, 726, 199, 957, 669),
    )
    yield s.finish(
        "𢗱",
        "心に肀を重ねる",
        fit(
            [
                remap(q, lambda x, y: (x, y + 333 if y < 60 else y))
                for q in s.glyph("肀", 32381)
            ],
            60,
            333,
            947,
            841,
        ),
        compact_heart(s, 59, -61, 932, 310),
    )
    yield s.finish(
        "𢘨",
        "忄に縦を貫く凵、下に二払い",
        mind(s, 307),
        pit(s, 352, 917, 739, 441),
        s.upright(614, -76, 835),
        s.part("川", 16653, 319, 1, 531, 364, keep=(0,)),
        ink(s.stroke("㇏", 779, 14, 967, 373), 8, 3),
    )
    yield s.finish(
        "𢘪",
        "忄の右に𠂇と土",
        mind(s, 312),
        s.part("𠂇", 59412, 297, -59, 952, 832),
        s.part("土", 13234, 579, -47, 953, 439),
    )
    yield s.finish(
        "𢘼",
        "内の二縦を下ろした冂に二横、下に心",
        box(s, 177, 315, 846, 815),
        *[solid(x, 327, x + 56, 791) for x in (398, 570)],
        *[s.cross(279, 751, b, 0.44) for b in (458, 595)],
        heart(s, 302),
    )
    p = s.glyph("了", 9694)[0]
    yield s.finish(
        "𢙎",
        "了の左右に又、下に心",
        fit([p], 182, 274, 844, 832),
        ink(s.part("又", 11858, 68, 345, 432, 656), 4, 3),
        ink(s.part("又", 11858, 567, 321, 970, 658), 4, 3),
        heart(s, 257),
    )


def roofed(s):
    yield s.finish(
        "𢚮",
        "忄と𠂉、下は一と三にまたがる左払い",
        mind(s),
        s.part("𠂉", 59413, 288, 506, 955, 847),
        s.cross(414, 947, 438, 0.51),
        ink(s.stroke("㇓", 323, -45, 558, 591), 6, 3),
        *[s.cross(x, 938, b, 0.54) for x, b in ((556, 305), (538, 160), (495, 7))],
    )
    yield s.finish(
        "𢛎", "忄の右に㡀", mind(s, 261), s.part("㡀", 3639, 281, -75, 965, 837)
    )
    yield s.finish(
        "𢜖",
        "亠の下に冋を置き左と下を囲んで心",
        s.part("亠", 9730, 79, 713, 925, 849),
        s.upright(126, 240, 664),
        s.cross(145, 948, 275, 0.56),
        s.part("冋", 10956, 289, 332, 840, 681),
        heart(s, 251),
    )
    yield s.finish(
        "𢜤",
        "㐄の下に冖、心、夊",
        s.part("㐄", 2450, 137, 546, 873, 832),
        veil(s, 43, 360, 949, 552),
        heart(s, 453, 132, 832, 216),
        foot(s, 195),
    )
    yield s.finish(
        "𢜾",
        "忄の右、戈の中に上から工と八",
        mind(s, 280),
        ink(s.part("戈", 18525, 318, -76, 966, 828), 4, 2),
        ink(s.part("工", 16667, 301, 262, 549, 476), 8, 5),
        ink(s.part("貝", 38774, 262, 68, 389, 226, keep=(1,)), 9, 6),
        ink(s.part("貝", 38774, 428, 98, 527, 211, keep=(0,)), 11, 5),
    )


def joined(s):
    a, b, c, e = s.glyph("耳", 32218)
    yield s.finish(
        "𢝉",
        "忄と大、下に耳",
        mind(s, 291),
        ink(s.part("大", 14054, 302, 434, 949, 835), 2, 5),
        fit([a, b, c, e[:12] + e[14:]], 365, -76, 895, 414),
    )
    p = s.glyph("兀", 10840)[0]
    yield s.finish(
        "𢝏",
        "上に払い、囲みの内で兀を二段重ね、下に心",
        flick(s, 484, 720),
        mouth(s, 136, 302, 882, 753),
        ink(fit([p], 239, 383, 764, 550), 4, 5),
        ink(s.part("儿", 10839, 255, 564, 760, 710), 4, 4),
        heart(s, 291),
    )
    yield s.finish(
        "𢝑",
        "丷と一の下に火、人、心",
        drop(s, 236, 637, 394, 816),
        ink(s.stroke("㇒", 603, 625, 799, 828), 6, 5),
        s.cross(77, 931, 636, 0.66),
        ink(s.part("火", 24711, 126, 424, 875, 611), 6, 6),
        shelter(s, 217, 420, 70, 936),
        heart(s, 207),
    )
    yield s.finish(
        "𢝕",
        "囲いに儿と口、末を左右に払い心を添える",
        mouth(s, 134, 383, 878, 814),
        ink(s.part("儿", 10839, 240, 618, 749, 761), 2, 4),
        mouth(s, 343, 419, 688, 597),
        ink(s.part("儿", 10839, 74, 244, 934, 411), 4, 5),
        heart(s, 223),
    )


def windy(s, x=368):
    p = s.glyph("風", 44099)[3]
    return fit([[start(114, 767), line(122, 738)] + p[6:18] + [END]], x, -78, 956, 825)


def sprouts(s, x, b, r, t):
    return s.part("屮", 15869, x, b, r, t)


def turns_below(s):
    yield s.finish(
        "𢝭",
        "工と風の外側、中に屮と凵、下に心",
        s.part("功", 11388, 44, 236, 338, 751, keep=(1,)),
        fit(windy(s), 373, 244, 957, 837),
        sprouts(s, 406, 255, 733, 724),
        pit(s, 421, 732, 674, 527),
        heart(s, 231),
    )
    yield s.finish(
        "𢝼",
        "忄の右、横画と払い、月を囲む鉤の下に子",
        mind(s, 298),
        s.part("乛", 9635, 344, 654, 776, 837),
        ink(s.stroke("㇓", 316, 340, 471, 789), 5, 2),
        s.stroke("㇆", 687, 383, 951, 709),
        s.part("日", 20195, 498, 443, 724, 625),
        s.part("子", 15340, 381, -77, 957, 364),
    )
    yield s.finish(
        "𢞛",
        "忄と勹の中に日、下は兮の折れ",
        mind(s, 286),
        s.part("勹", 11526, 289, 292, 953, 841),
        s.part("日", 20195, 400, 376, 653, 630),
        s.part("兮", 10918, 311, -78, 964, 262),
    )
    yield s.finish(
        "𢞢",
        "广の下に横画が四本の聿。下は八と心",
        s.part("座", 16969, 32, -65, 961, 844, keep=(3,)),
        ink(s.part("肀", 32381, 229, 341, 950, 653), 1, 2),
        solid(763, 314, 822, 500),
        s.cross(214, 954, 355, 0.57),
        ink(s.part("貝", 38774, 223, 150, 922, 310, keep=(0, 1)), 4, 7),
        ink(heart(s, 183, 192, 939), 4, 6),
    )
    yield s.finish(
        "𢟃",
        "工と心、風の中に屮と凵",
        s.part("工", 16667, 43, 444, 496, 806),
        heart(s, 401, 42, 460, -64),
        windy(s, 483),
        *[q for b in (-25, 369) for q in sprouts(s, 519, b, 779, b + 345)],
    )


def folded(s):
    yield s.finish(
        "𢠀",
        "𠃊に商、下に心",
        s.upright(113, 252, 833),
        s.cross(140, 944, 295, 0.61),
        s.part("商", 12414, 219, 357, 937, 847),
        heart(s, 279),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𢠟",
        "忄と正、下に豕の初画を重ねる",
        mind(s),
        s.part("正", 22573, 350, 531, 945, 818),
        fit([p[:3] + [line(567, 736), line(442, 736)] + p[9:]], 332, -77, 936, 551),
    )
    yield s.finish(
        "𢠬",
        "尸に大、横の日と又、下に心",
        s.part("居", 15796, 64, 146, 449, 823, keep=(2, 3)),
        s.part("大", 14054, 143, 171, 488, 535),
        s.part("日", 20195, 522, 486, 895, 831),
        ink(s.part("又", 11858, 482, 135, 937, 477), 6, 4),
        heart(s, 140),
    )
    yield s.finish(
        "𢠮",
        "忄と氺、縦に二つの口を貫く",
        mind(s, 318),
        *[mouth(s, 409, b, 883, b + 194) for b in (278, 510)],
        s.part("氺", 22934, 319, -79, 951, 310),
        s.upright(613, 199, 835),
    )
    a, p, b = s.part("庚", 16947, 294, 190, 966, 845)
    bend = (
        p[:2]
        + remap(p[2:5], lambda x, y: (x, y - round(max(0, 419 - y) * 1.1)))
        + p[5:10]
        + remap(p[10:13], lambda x, y: (max(x, 417) if y < 232 else x, y))
        + p[13:]
    )
    yield s.finish(
        "𢡒",
        "忄の右に庚を上げて下に止",
        mind(s, 272),
        [a, bend, b],
        s.part("止", 22572, 414, -36, 943, 171),
    )


def tall(s):
    yield s.finish(
        "𢡘",
        "卉と田、厶の下に心",
        s.part("卉", 11669, 82, 563, 934, 851),
        s.part("田", 26957, 201, 303, 805, 582),
        mu(s, 99, 118, 906, 342),
        heart(s, 127),
    )
    yield s.finish(
        "𢡤",
        "忄の右は耳の形にし、中に横画二本。下に冂と儿、干",
        mind(s, 294),
        solid(464, 393, 524, 777),
        solid(746, 394, 807, 780),
        s.cross(312, 953, 767, 0.59),
        solid(500, 637, 787, 663),
        solid(500, 523, 787, 549),
        s.part("冂", 10946, 323, -77, 958, 433),
        ink(s.part("儿", 10839, 426, 205, 810, 402), 3, 3),
        s.cross(464, 764, 143, 0.49),
        s.cross(435, 812, 44, 0.52),
        solid(591, -58, 649, 155),
    )

    yield s.finish(
        "𢢟",
        "忄に屮と二つの山、下に凵二つ",
        mind(s, 294),
        pit(s, 359, 906, 718, 589),
        s.upright(588, 509, 845),
        pit(s, 354, 583, 457, 264),
        pit(s, 689, 911, 457, 264),
        s.part("川", 16653, 349, -78, 511, 522, keep=(0,)),
        pit(s, 351, 593, 198, 18),
        pit(s, 684, 916, 206, 11),
        s.upright(774, -79, 509, 56),
    )
