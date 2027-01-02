"""Variants with wood, bent hooks, and layered or paired enclosures."""

from .alternates import END, curve, line, start
from .bent_mouths import component
from .centre_boxes import pair as stacked_mouths
from .closed_turns import closed_bag, loop
from .crossed_hands import again
from .fragments import fit, solid
from .initial_lines import small_cross
from .lips import drop
from .moonlight import trunk, wheel, wood
from .mouths import mouth
from .palms import robe
from .partners import people
from .pits import pit
from .rails import hood
from .singles import Drawing, ink
from .strides import veil
from .sunshine import legs


def draw(original):
    s = Drawing(original)
    yield from water(s)
    yield from hooks(s)
    yield from groups(s)
    yield from poles(s)
    yield from stem(s)
    yield from knots(s)
    yield from shelters(s)
    yield from twins(s)
    yield from fine(s)
    yield from last(s)


def foot(s, t=300):
    return s.part("集", 43201, 39, -78, 967, t, keep=(4,))


def other(s, x=427, r=961):
    return s.part("林", 20875, x, -77, r, 836, keep=(0,))


def water(s):
    yield s.finish(
        "𣐫",
        "一の下に縦鉤、左に折れ、右に払いと点、木",
        s.cross(80, 514, 731, 0.53),
        s.part("亅", 9693, 81, -74, 332, 764),
        ink(s.stroke("㇇", 49, 10, 245, 622), 10, 2),
        ink(s.stroke("㇒", 299, 439, 471, 672), 10, 3),
        drop(s, 293, 200, 483, 450),
        other(s, 443),
    )
    yield s.finish(
        "𣐰",
        "木と乎の末尾を折れ鉤に変える",
        wood(s, 383),
        s.part("乊", 9612, 381, 735, 910, 840, keep=(2,)),
        s.part("平", 16878, 414, 510, 867, 713, keep=(0, 1)),
        s.cross(355, 969, 461, 0.56),
        s.upright(604, 200, 767),
        bent(s),
    )
    yield s.finish(
        "𣐶",
        "木と人を囲む冂、その下に冂",
        wood(s, 340),
        s.post(479, 400, 801, 58, True),
        s.bend(511, 810, 395, 803),
        people(s, 564, 451, 788, 749),
        s.part("冂", 10946, 369, -78, 960, 447),
    )


def bent(s):
    p = s.stroke("㇆", 626, -77, 943, 341)
    p[4:11] = [
        curve((868, 172), (851, 38), (827, 5)),
        curve((814, -9), (807, -12), (789, -12)),
        line(643, -4),
        line(643, -19),
        curve((722, -25), (754, -43), (762, -77)),
        curve((869, -68), (895, -14), (919, 286)),
    ]
    return p


def top(s, y):
    return s.part("尸", 15778, 79, y, 874, y + 337)


def horizontal(s):
    p = s.bend(421, 606, 305, 410, 58)
    p[6] = line(664, 373)
    return p


def hooks(s):
    yield s.finish(
        "𣐺",
        "木と二つの尸を重ねる",
        fit([trunk(s)], 42, -78, 959, 607),
        s.upright(465, 488, 836),
        s.cross(75, 950, 702, 0.64),
        top(s, 306),
        top(s, 64),
    )
    yield s.finish(
        "𣑀",
        "木偏、口の左に折れを置き、中央だけに縦画を通す",
        wood(s, 342),
        component(s, 348, False),
    )
    yield s.finish(
        "𣑄",
        "冖に縦を出し、下に兀と木",
        s.upright(462, 686, 836),
        veil(s, 54, 590, 962, 742),
        s.part("充", 10847, 68, 306, 901, 624, keep=(0, 1)),
        s.cross(68, 941, 485, 0.53),
        foot(s, 305),
    )


def page(s, x):
    p = s.part("冂", 10946, x, 274, x + 311, 691)[0]
    p[6:13] = [
        line(x + 243, 363),
        curve((x + 243, 347), (x + 237, 343), (x + 217, 343)),
        line(x + 112, 347),
        line(x + 112, 331),
        curve((x + 186, 319), (x + 194, 311), (x + 196, 278)),
        curve((x + 271, 285), (x + 296, 302), (x + 296, 355)),
    ]
    return p


def groups(s):
    yield s.finish(
        "𣑨",
        "一と二つの冂を横に通し、木を置く",
        s.cross(85, 924, 761, 0.54),
        *[page(s, x) for x in (153, 548)],
        s.cross(41, 960, 517, 0.55),
        foot(s, 253),
    )
    yield s.finish(
        "𣑪",
        "木と冖、几の中に十",
        wood(s, 354),
        veil(s, 354, 664, 953, 804),
        s.part("气", 22880, 375, -73, 965, 648, keep=(2,)),
        s.part("川", 16653, 356, -77, 571, 609, keep=(0,)),
        s.upright(615, -78, 593),
        s.cross(331, 968, 335, 0.53),
    )
    yield s.finish(
        "𣒉",
        "木、止の下に縦折れと払い、又",
        wood(s, 341),
        s.part("止", 22572, 356, 506, 963, 837),
        s.post(402, 131, 427, 57, True),
        solid(435, 191, 582, 218),
        s.part("川", 16653, 383, -76, 614, 478, keep=(0,)),
        again(s, 605, -76, 973, 448),
    )
    yield s.finish(
        "𣒬",
        "木に匕と本",
        wood(s, 361),
        s.part("比", 22767, 426, 510, 947, 821, keep=(0,)),
        s.part("本", 20722, 351, -77, 971, 475),
    )


def poles(s):
    yield s.finish(
        "𣒯",
        "木と二、内側に冂と巳",
        ink(wood(s, 344), 8, 0),
        s.cross(359, 952, 746, 0.56),
        s.cross(337, 974, -48, 0.56),
        s.part("冂", 10946, 444, 18, 914, 688),
        loop(s, 551, 177, 820, 575, 50),
    )
    yield s.finish(
        "𣒻",
        "木と气の下に土",
        wood(s, 346),
        s.part("气", 22880, 341, -77, 970, 839),
        s.part("土", 13234, 345, -33, 756, 395),
    )
    yield s.finish(
        "𣓙",
        "木に二本の縦、左の縦は下を払い、点を五つ",
        wood(s, 313),
        s.part("川", 16653, 327, -78, 604, 827, keep=(0,)),
        s.upright(743, -78, 829),
        s.cross(365, 968, 467, 0.55),
        ink(s.part("火", 24711, 335, 172, 454, 379, keep=(0,)), 8, 2),
        *[
            drop(s, *box)
            for box in (
                (334, 570, 478, 750),
                (595, 143, 718, 390),
                (834, 154, 963, 366),
                (510, 12, 720, 179),
            )
        ],
    )


def stem(s):
    yield s.finish(
        "𣓝",
        "口に二つの縦を通し、冖と木",
        mouth(s, 174, 399, 860, 659),
        *[s.upright(x, 342, 833, 62) for x in (365, 589)],
        s.cross(60, 948, 711, 0.53),
        veil(s, 55, 246, 960, 385),
        foot(s, 285),
    )
    yield s.finish(
        "𣓧",
        "車の上部、厶の横画を平らにして木",
        wheel(s),
        ink(s.stroke("㇒", 268, 284, 474, 469), 6, 3),
        solid(151, 275, 783, 301),
        s.post(115, 224, 304, 56, True),
        drop(s, 629, 232, 871, 407),
        foot(s, 251),
    )
    yield s.finish(
        "𣔎",
        "木に点のない甫",
        wood(s, 342),
        s.part("甫", 26948, 351, -78, 960, 836, keep=(1, 2, 3, 4, 5)),
    )
    yield s.finish(
        "𣔳",
        "木と广、丷の下を凵に通す",
        wood(s, 334),
        s.part("㡿", 3705, 321, -70, 970, 776, keep=(3,)),
        s.upright(638, 697, 837, 59),
        s.part("平", 16878, 528, 498, 873, 669, keep=(0, 1)),
        s.cross(465, 968, 457, 0.52),
        pit(s, 503, 913, 408, 98),
        s.upright(682, -78, 485, 61),
    )


def canopy(s):
    return [
        s.upright(465, 586, 839, 61),
        s.cross(95, 934, 713, 0.54),
        veil(s, 42, 486, 964, 637),
    ]


def knots(s):
    yield s.finish(
        "𣕿",
        "十と冖、出の下に木",
        *canopy(s),
        s.part("出", 11127, 179, 246, 851, 500),
        foot(s, 218),
    )
    yield s.finish(
        "𣖇",
        "亠の下に囧、木を置く",
        s.part("京", 9752, 73, 706, 936, 841, keep=(4,)),
        s.part("囧", 13142, 143, 294, 889, 685),
        foot(s, 276),
    )
    yield s.finish(
        "𣖣",
        "木、勹に出と左へ曲がる縦",
        wood(s, 343),
        fit([hood(s)], 299, -77, 960, 836),
        pit(s, 469, 809, 618, 407),
        pit(s, 462, 806, 278, 40),
        s.cross(393, 828, 340, 0.45),
        s.part("川", 16653, 446, -77, 674, 656, keep=(0,)),
    )


def crown(s):
    return [s.part("橐", 22058, 41, 381, 964, 839, keep=(0, 1, 2))]


def crosses(s, x, b, r, t):
    return [
        fit([small_cross(s)[:-2] + [END]], x, y, r, y + (t - b) // 2 - 18)
        for y in (b, (b + t) // 2 + 10)
    ]


def reach(s):
    p, q = s.part("厷", 11828, 65, 228, 892, 521)
    p[0:15] = [
        start(367, 515),
        line(338, 428),
        line(196, 428),
        line(205, 401),
        line(322, 401),
        curve((263, 324), (152, 250), (55, 218)),
        line(65, 203),
        curve((210, 239), (319, 317), (389, 401)),
        line(782, 401),
        curve((793, 401), (802, 405), (807, 415)),
        line(740, 461),
        line(704, 428),
        line(411, 428),
        line(440, 487),
        curve((454, 488), (461, 490), (462, 496)),
    ]
    q = ink(fit([q], 253, 180, 935, 361), 4, 9)[0]
    return [p, q]


def shelters(s):
    yield s.finish(
        "𣖴",
        "木の上に折れと口、内側に夕と上",
        s.post(146, 357, 796, 60, True),
        s.cross(171, 959, 392, 0.55),
        mouth(s, 289, 440, 929, 714),
        s.upright(535, 650, 837),
        s.cross(559, 943, 785, 0.45),
        s.part("夕", 14028, 385, 492, 806, 664),
        ink(s.stroke("㇔", 516, 496, 814, 601), 5, 5),
        foot(s, 339),
    )
    yield s.finish(
        "𣗂",
        "木と木の間に二横と爻",
        wood(s, 323),
        s.cross(342, 646, 756, 0.48),
        *crosses(s, 342, 60, 647, 725),
        s.cross(343, 654, -5, 0.45),
        other(s, 630, 980),
    )
    yield s.finish(
        "𣘯",
        "橐の上部に厷と木を重ねる",
        *crown(s),
        ink(fit(reach(s), 56, 160, 940, 458), 4, 6),
        ink(foot(s, 142), 4, 5),
    )
    yield s.finish(
        "𣘰",
        "木に忄、二の間に舟",
        wood(s, 280),
        s.part("忙", 17549, 262, -77, 517, 835, keep=(0, 1, 2)),
        s.cross(504, 956, 727, 0.49),
        s.part("舟", 33254, 487, 47, 980, 702),
        s.cross(484, 977, -46, 0.5),
    )


def twins(s):
    yield s.finish(
        "𣙡",
        "木と冂、縦の両側に爻",
        s.part("森", 21412, 52, 465, 959, 840, keep=(2,)),
        s.part("冂", 10946, 135, -78, 906, 501),
        s.upright(461, -69, 467, 63),
        *[p for x in (226, 562) for p in crosses(s, x, 41, x + 191, 440)],
    )
    yield s.finish(
        "𣙶",
        "木、弗の下に二縦を通した口と一",
        wood(s, 333),
        s.part("弗", 17202, 328, 362, 956, 829),
        mouth(s, 414, 61, 922, 322),
        s.cross(348, 970, -43, 0.48),
        *[s.upright(x, -25, 343, 54) for x in (558, 723)],
    )
    yield s.finish(
        "𣚆",
        "木と三つの屯",
        wood(s, 341),
        *[
            s.part("屯", 15871, *box)
            for box in (
                (374, 408, 953, 841),
                (340, -51, 652, 361),
                (661, -51, 972, 361),
            )
        ],
    )
    yield s.finish(
        "𣚇",
        "橐の上部に包と木を重ねる",
        *crown(s),
        closed_bag(s, 82, 171, 861, 458),
        ink(foot(s, 145), 4, 6),
    )


def comb(s, x):
    return [
        s.bend(x, x + 184, 444, 801, 53),
        *[solid(x + 12, y, x + 210, y + 28) for y in (617, 486)],
    ]


def arms(s):
    l, r = fit(legs(s), 324, 188, 963, 481)
    l[0:4] = [
        start(577, 501),
        curve((565, 396), (473, 292), (317, 201)),
        line(326, 184),
        curve((497, 247), (587, 319), (627, 460)),
    ]
    r[0] = start(613, 461)
    r[1] = curve((690, 339), (788, 241), (919, 200))
    r[4] = curve((795, 335), (702, 409), (644, 483))
    return [l, r]


def fine(s):
    yield s.finish(
        "𣚉",
        "木、二つのヨから八、下に小と点",
        wood(s, 345),
        *[p for x in (389, 686) for p in comb(s, x)],
        *arms(s),
        s.part("小", 15709, 367, -77, 843, 302),
        drop(s, 815, 11, 954, 227),
    )
    yield s.finish(
        "𣚍",
        "木と立、中の下に口",
        wood(s, 342),
        *stacked_mouths(
            s, (362, 554, 952, 843), (422, 225, 910, 523), (386, -68, 932, 194), 644
        ),
    )


def work(s, x, b, r, t):
    m = (x + r) // 2 - 28
    return [
        s.cross(x, r, t - 28, 0.31),
        s.cross(x - 20, r + 30, b, 0.32),
        solid(m, b, m + 54, t),
    ]


def last(s):
    yield s.finish(
        "𣚑",
        "木と折れの間に二つの工と口",
        wood(s, 340),
        s.bend(356, 849, 478, 800),
        *work(s, 424, 576, 773, 705),
        s.post(409, 208, 515, 51, True),
        solid(436, 480, 876, 508),
        *work(s, 512, 325, 884, 430),
        s.stroke("㇆", 420, -78, 975, 289),
        mouth(s, 475, 5, 757, 221),
    )
    yield s.finish(
        "𣚝",
        "木と馬の上部、下に衣",
        wood(s, 344),
        s.part("馬", 44660, 415, 353, 970, 829, keep=(4, 5, 6, 7)),
        s.cross(350, 967, 272, 0.42),
        s.upright(609, 268, 447),
        ink(fit(robe(s), 348, -79, 973, 297), 3, 4),
    )
    yield s.finish(
        "𣚢",
        "木に二点の辶と叀",
        wood(s, 299),
        s.part("道", 40473, 313, -71, 981, 302, keep=(6,)),
        *[drop(s, 326, y, 482, y + 164) for y in (605, 398)],
        ink(s.part("叀", 11843, 514, 52, 959, 834), 10, 2),
    )
