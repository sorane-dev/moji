"""Pots, nets, sheep and related forms."""

from .alternates import END, curve, line, shift, start
from .bowstrings import grip
from .brine import cross_panel
from .canes import angle
from .compact import lattice
from .crossed_hands import again
from .effort import horn
from .extension_a import double_slant
from .farms import plot
from .filaments import thread
from .forests import foot
from .fragments import fit, solid
from .granaries import cross_piece
from .jade import bar
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import net, people
from .platters import surround
from .prods import tap
from .rails import hood
from .silk import cord
from .singles import Drawing, ink
from .skeins import hanging, paired_people
from .squares import box
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from turning(s)
    yield from double(s)
    yield from wrapped(s)
    yield from whole(s)
    yield from below(s)
    yield from goat(s)
    yield from second(s)
    yield from cups(s)
    yield from last(s)


def pot(s, r=449):
    return s.part("缸", 31712, 43, -43, r, 837, keep=(1,))


def side_tree(s):
    p = hanging(s, 433, 244, 945, 830)
    p[1] = solid(662, 241, 716, 728)
    return p


def first(s):
    yield s.finish(
        "𦈇",
        "臼の間に矛、下に冏と左右の糸",
        *grip(s, 80, 937, 454, 833),
        ink(s.part("矛", 28125, 279, 397, 742, 808), 6, 4),
        s.part("冏", 10961, 322, -75, 691, 396),
        *[ink(cord(s, x, -60, x + 268, 426), 3, 3) for x in (33, 705)],
    )
    yield s.finish(
        "𦈮",
        "缶偏、横二本に縦三本、右の縦は下へ出す",
        pot(s, 430),
        s.cross(439, 958, 763, 0.63),
        s.cross(409, 889, 6, 0.4),
        solid(661, 11, 727, 773),
        s.upright(482, 168, 681),
        s.upright(845, -72, 438),
        solid(511, 247, 677, 277),
    )
    p = s.glyph("缶", 31707)[0]
    p = [
        *p[:15],
        line(333, 766),
        line(240, 793),
        curve((218, 685), (162, 564), (58, 507)),
        line(74, 486),
        curve((161, 500), (236, 587), (273, 660)),
        *p[21:],
    ]
    yield s.finish(
        "𦉈",
        "縦の両側に二人ずつ。その下は缶の左払いを大きく取る",
        *paired_people(s, 113, 438, 885, 837),
        ink(fit([p], 43, -75, 957, 412), 2, 4),
    )
    yield s.finish(
        "𦉖",
        "缶偏、四つの人と土",
        pot(s, 407),
        *side_tree(s),
        solid(661, -15, 715, 245),
        s.cross(452, 938, 169, 0.56),
        s.cross(417, 966, -31, 0.64),
    )


def turning(s):
    yield s.finish(
        "𦉦",
        "王に貝二つ、下に缶",
        s.part("王", 26218, 54, 421, 309, 810),
        *[ink(s.part("貝", 38774, x, 387, x + 309, 818), 2, 2) for x in (323, 650)],
        s.part("缶", 31707, 51, -76, 943, 369),
    )
    yield s.finish(
        "𦉩",
        "上下に田を二つずつ、中段に缶と回",
        *[plot(s, x, y, x + 392, y + 261) for x in (96, 541) for y in (-74, 549)],
        s.part("缶", 31707, 51, 206, 508, 535),
        s.part("回", 13126, 534, 206, 948, 532),
    )
    yield s.finish(
        "𦉭",
        "二口を上の横画でつなぎ、下へ儿",
        s.post(119, 398, 766, 66, True),
        s.bend(145, 803, 402, 759),
        solid(153, 454, 394, 483),
        solid(589, 454, 845, 483),
        ink(s.stroke("㇓", 84, -73, 424, 746), 4, 4),
        s.part("乚", 9634, 568, -47, 948, 742),
    )
    yield s.finish(
        "𦊤",
        "罒、冂の中に山",
        *net(s, 133, 548, 889, 808),
        s.part("冂", 10946, 117, -75, 930, 531),
        s.part("山", 15875, 263, 23, 736, 432),
    )


def double(s):
    yield s.finish(
        "𦊦",
        "冂の中に交差、冖と巳",
        surround(s, 414, 809, 195, 831),
        *cross_piece(s, 297, 485, 725, 704),
        veil(s, 50, 302, 952, 482),
        s.part("巳", 16686, 217, -54, 944, 362),
    )
    yield s.finish(
        "𦊻",
        "囗の中に又、折れの内に木",
        mouth(s, 168, 440, 865, 822),
        s.part("邓", 40654, 268, 522, 758, 731, keep=(0,)),
        s.cross(52, 849, 363, 0.63),
        s.stroke("㇂", 697, -64, 957, 388),
        ink(s.part("木", 20718, 42, -76, 675, 346), 5, 5),
    )
    yield s.finish(
        "𦋅",
        "罒の下に勹と圭",
        *net(s, 128, 567, 887, 816),
        fit([hood(s, 8, -64)], 52, -73, 939, 592),
        s.part("圭", 13250, 122, 36, 739, 411),
    )
    yield s.finish(
        "𦋌",
        "冂の中に又、下に兒",
        surround(s, 526, 817, 138, 889),
        s.part("邓", 40654, 239, 507, 787, 725, keep=(0,)),
        s.part("兒", 10867, 53, -76, 957, 501),
    )


def mortar(s, x, r, b, t):
    a, c = s.glyph("𦥑", 60853)
    return [fit([a], x, b, 428, t), fit([c], 560, b, r, t - 22)]


def wrapped(s):
    yield s.finish(
        "𦋍",
        "罒の下に臼の両側と乚",
        *net(s, 134, 573, 884, 813),
        *mortar(s, 127, 886, 77, 551),
        s.part("乚", 9634, 458, -54, 956, 580),
    )
    yield s.finish(
        "𦋟",
        "冂に交差が二つ、下に糸と亾",
        box(s, 108, -77, 926, 809),
        *[v for x in (213, 532) for v in cross_piece(s, x, 521, x + 247, 715)],
        ink(cord(s, 190, -31, 480, 500), 4, 4),
        *angle(s, 516, 44, 812, 481),
        people(s, 594, 136, 806, 440),
    )
    yield s.finish(
        "𦋴",
        "罒の下に勹と炎",
        *net(s, 135, 578, 893, 819),
        fit([hood(s, 4, -60)], 50, -74, 941, 591),
        ink(s.part("炎", 24782, 110, -29, 605, 428), 5, 5),
    )


def whole(s):
    yield s.finish(
        "𦌃",
        "罒の下に交差と四点を囲み、下に十",
        s.part("罒", 31772, 140, 628, 872, 835),
        *cross_panel(s, 159, 67, 875, 605),
        s.post(467, -76, 153),
        s.cross(57, 951, 23, 0.68),
    )
    yield s.finish(
        "𦌅",
        "罒の下に糸と氐の横画の形",
        *net(s, 133, 551, 882, 817),
        ink(cord(s, 47, -70, 432, 510), 4, 4),
        s.part("羝", 31897, 446, -67, 955, 542, keep=(1, 2, 3)),
    )
    p = foot(s, 225)[0]
    yield s.finish(
        "𦌆",
        "冂と交差、下に臼の両側と木",
        surround(s, 535, 807, 171, 858),
        *cross_piece(s, 298, 531, 718, 726),
        *mortar(s, 136, 878, 231, 522),
        [start(470, 515)]
        + p[1:22]
        + [line(536, 482)]
        + shift(p[23:24], 0, 284)
        + [END],
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𦌖",
        "罒、左は八と横画、豕の左側と点、右は支",
        *net(s, 141, 642, 878, 816),
        fit(
            [[start(31, 740)] + p[8:30] + [line(711, 710), line(721, 740), END]],
            45,
            -56,
            451,
            395,
        ),
        ink(s.stroke("㇒", 50, 415, 209, 537), 11, 5),
        ink(s.stroke("㇏", 300, 419, 452, 615), 9, 5),
        s.cross(243, 385, 530, 0.46),
        drop(s, 194, 67, 330, 249),
        s.part("支", 19889, 448, -75, 957, 591),
    )


def below(s):
    yield s.finish(
        "𦌤",
        "冂に从、亠と丷と丁の内に夕、右は攴",
        surround(s, 563, 808, 119, 904),
        *[people(s, x, 566, x + 284, 742) for x in (213, 521)],
        bar(s, 40, 464, 480, 555),
        drop(s, 104, 306, 212, 454),
        ink(s.stroke("㇒", 291, 293, 411, 447)),
        s.part("丁", 9512, 45, -69, 510, 300),
        ink(s.part("夕", 14028, 54, -23, 232, 239), 6, 5),
        fit(tap(s), 497, -77, 962, 547),
    )
    yield s.finish(
        "𦌩",
        "罒と大に羊、下に左右の縦と又",
        *net(s, 139, 653, 876, 816),
        broad(s, 460, 42, 964, 696),
        drop(s, 284, 370, 413, 494),
        ink(s.stroke("㇒", 591, 372, 698, 489)),
        s.cross(126, 880, 335, 0.48),
        s.cross(163, 835, 260, 0.49),
        s.cross(67, 953, 177, 0.5),
        s.post(466, -75, 362),
        s.upright(128, 14, 158, 54),
        solid(154, 43, 374, 68),
        s.part("川", 16653, 110, -68, 401, 165, keep=(0,)),
        ink(again(s, 557, -67, 935, 150), 7, 6),
    )
    p, q, a, b, c = s.glyph("臱", 33162)
    p[42:46] = [line(527, 409), line(527, 471)]
    yield s.finish(
        "𦍇",
        "罒の下に辰と臱。自と冖を中央の縦画でつなぐ",
        lattice(s, 126, 635, 876, 790, 58),
        ink(s.part("辰", 40038, 33, -75, 414, 598), 2, 0),
        ink(fit([p, a, b, c], 418, 192, 966, 614), 1, 0),
        ink(fit([q], 418, -76, 948, 199), 2, 0),
    )

    p = s.glyph("永", 22931)[2]
    yield s.finish(
        "𦍛",
        "𦍌と二横に永の左側と乚",
        s.part("𦍌", 60795, 69, 409, 934, 835),
        s.cross(202, 778, 329, 0.61),
        s.part("永", 22931, 50, -49, 368, 193, keep=(1,)),
        fit([[start(540, 573)] + p[3:17] + [END]], 222, -76, 576, 296),
        s.part("乚", 9634, 638, -46, 948, 247),
    )


def sheep(s, r=413):
    return s.part("羝", 31897, 39, -73, r, 836, keep=(0, 4))


def narrow(s, r=413):
    return s.part("䖹", 7359, 36, -75, r, 837, keep=(0, 4, 5))


def goat(s):
    yield s.finish(
        "𦍝",
        "羊偏、右は一と幺",
        sheep(s, 394),
        s.cross(432, 956, 766, 0.73),
        thread(s, 392, -51, 950, 745),
    )
    yield s.finish(
        "𦍮",
        "卝と土、下は縦が上下の横画をつなぐ丑の形",
        s.part("𦍋", 60794, 69, 610, 960, 834, keep=(0, 1)),
        s.cross(170, 872, 552, 0.63),
        s.cross(71, 939, 448, 0.59),
        s.upright(472, 397, 703),
        s.bend(136, 697, -71, 372, 63),
        s.cross(51, 949, 150, 0.61),
        solid(116, -17, 730, 12),
        solid(374, 7, 435, 356),
    )
    yield s.finish(
        "𦍿",
        "羊偏、右は勹の中に一と幺",
        sheep(s, 399),
        fit([hood(s, 73, -64)], 403, -75, 952, 835),
        s.cross(491, 817, 529, 0.5),
        thread(s, 413, 50, 816, 503),
    )


def wedge(s):
    a = horn(s, 322, 492, 599, 832)[0]
    return (
        a[:6]
        + [
            curve((540, 647), (498, 587), (480, 549)),
            line(499, 549),
            curve((531, 577), (565, 657), (589, 706)),
        ]
        + a[9:]
    )


def second(s):
    a, p = s.glyph("羍", 31872)
    yield s.finish(
        "𦎃",
        "大の下に羊偏、右は丸",
        fit([a], 39, 467, 524, 840),
        fit(
            [
                p[:1]
                + [
                    line(210, 250),
                    line(464, 250),
                    line(464, 115),
                    line(61, 79),
                    line(78, 15),
                    line(463, 93),
                    curve((453, -41), (407, -126), (205, -208)),
                    line(224, -226),
                    curve((419, -177), (534, -76), (534, 104)),
                    line(913, 160),
                    line(917, 178),
                    line(531, 127),
                ]
                + p[16:]
            ],
            53,
            -69,
            498,
            606,
        ),
        ink(s.stroke("㇓", 398, -69, 728, 833), 5, 3),
        s.stroke("㇔", 438, 186, 786, 440),
        s.cross(525, 899, 576, 0.46),
        s.stroke("㇂", 768, -66, 966, 600),
    )
    yield s.finish("𦎉", "羊偏、縦に二横を添え、右は土と乚", sheep(s, 366), *earth(s))
    yield s.finish(
        "𦏂",
        "羊偏、角の下に肉月、右に几と口",
        sheep(s, 304),
        wedge(s),
        ink(s.stroke("㇓", 290, -65, 449, 566), 9, 4),
        s.stroke("㇆", 377, -74, 655, 594),
        ink(drop(s, 465, 301, 556, 479), 9, 5),
        ink(s.stroke("㇀", 430, 118, 555, 255), 12, 6),
        s.part("几", 11093, 638, 306, 954, 801),
        mouth(s, 670, -67, 935, 272),
    )


def land(s):
    return [
        s.upright(628, -12, 167, 58),
        s.cross(467, 876, 58, 0.5),
        s.cross(370, 964, -38, 0.62),
    ]


def cups(s):
    yield s.finish(
        "𦏍",
        "羊偏、右に㢴と土",
        sheep(s, 384),
        fit(double_slant(s.glyph), 382, 138, 937, 816),
        *land(s),
    )
    yield s.finish(
        "𦏙",
        "卝と干の右に朿と貝",
        narrow(s, 361),
        s.part("朿", 20750, 346, 395, 955, 832),
        s.part("貝", 38774, 321, -80, 963, 377),
    )
    yield s.finish(
        "𦏚",
        "卝と干の右に㢴と土",
        narrow(s, 380),
        fit(double_slant(s.glyph), 388, 138, 935, 816),
        *land(s),
    )


def last(s):
    yield s.finish(
        "𦏞",
        "吂の下に月と羊、右の折れに二本の横と点",
        s.part("羸", 31949, 128, 413, 889, 841, keep=(7, 8, 9)),
        s.part("羸", 31949, 45, -76, 350, 401, keep=(4, 5, 6)),
        s.part("羸", 31949, 326, -74, 602, 406, keep=(0, 1)),
        s.part("羸", 31949, 566, -73, 958, 398, keep=(2, 3)),
        drop(s, 726, 216, 791, 319),
    )


def earth(s):
    return [
        s.upright(424, 128, 797, 55),
        s.cross(346, 548, 555, 0.4),
        s.stroke("㇀", 330, 91, 536, 219),
        s.part("乚", 9634, 565, -56, 958, 839),
        s.upright(738, 109, 795, 55),
        s.cross(654, 940, 555, 0.4),
        s.cross(652, 899, 102, 0.5),
    ]
