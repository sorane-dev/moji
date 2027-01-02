"""Canopies, enclosures and horizontal hand forms."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, line, remap, start
from .crosses import crossed
from .filaments import thread
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from cotton(s)
    yield from halls(s)
    yield from deer(s)
    yield from shelters(s)
    yield from paired(s)
    yield from double(s)
    yield from steps(s)
    yield from hands(s)


def house(s):
    return s.part("座", 16969, keep=(3,))


def sheltering(s):
    p = s.glyph("廌", 17045)
    return [p[4][:5] + p[4][29:], *p[5:]]


def beam(s, t=353):
    return s.part("弄", 17168, 54, -77, 960, t, keep=(1,))


def cotton(s):
    dog = s.glyph("獄", 26089)[8]
    tail = ink(s.part("夭", 14064, 293, -74, 697, 288), 5, 3)[0]
    tail[11] = line(504, 116)
    yield s.finish(
        "𢇖",
        "幺を二つ、㐫の下の夭を左右の犬で挟む",
        *[thread(s, x, 590, x + 370, 840) for x in (107, 520)],
        s.upright(465, 505, 576),
        s.cross(77, 951, 509, 0.54),
        pit(s, 146, 868, 464, 289),
        ink(s.part("㐅", 2451, 260, 343, 755, 487), 5, 6),
        fit([dog], 35, -69, 312, 294),
        fit(
            [list(reversedContour(remap(dog, lambda x, y: (1000 - x, y))))],
            686,
            -69,
            965,
            287,
        ),
        tail,
    )
    yield s.finish(
        "𢇨",
        "广中に一と幺",
        house(s),
        s.cross(257, 901, 536, 0.69),
        ink(s.part("幺", 16889, 243, -55, 900, 511), 5, 5),
    )
    p = s.glyph("之", 9613)[0]
    yield s.finish(
        "𢇭",
        "广の内に二つの点と之の下部",
        house(s),
        drop(s, 253, 341, 396, 551),
        drop(s, 463, 411, 601, 625),
        ink(
            fit(
                [
                    [start(835, 627), curve((781, 450), (478, 201), (264, 113))]
                    + p[6:20]
                    + [
                        curve((525, 243), (803, 441), (904, 565)),
                        curve((934, 567), (942, 575), (948, 585)),
                        END,
                    ]
                ],
                197,
                -58,
                958,
                594,
            ),
            6,
            7,
        ),
    )
    yield s.finish(
        "𢈤",
        "広い七の下に甲",
        house(s),
        ink(s.part("七", 9515, 244, 358, 940, 631), 4, 7),
        s.part("甲", 26959, 259, -78, 894, 322),
    )
    yield s.finish(
        "𢉈",
        "士と凵の中に口",
        house(s),
        s.cross(241, 919, 511, 0.53),
        s.cross(314, 848, 397, 0.51),
        s.upright(539, 411, 630),
        pit(s, 258, 927, 301, -64),
        mouth(s, 403, 68, 768, 333),
    )


def halls(s):
    yield s.finish(
        "𢉓",
        "广の内側に短い払いと正、その下を右に曲げる",
        house(s),
        ink(s.stroke("㇒", 253, 456, 453, 646), 7, 4),
        s.cross(353, 884, 562, 0.51),
        s.cross(309, 959, 418, 0.53),
        s.cross(602, 869, 292, 0.46),
        solid(556, 170, 618, 573),
        s.cross(213, 957, 158, 0.56),
        s.stroke("㇄", 336, -60, 865, 340),
    )
    p, a, b = s.glyph("束", 20789)
    lower = fit(
        [p[:27] + [line(530, 643), line(464, 643)] + p[40:], a, b], 209, -76, 962, 324
    )
    yield s.finish(
        "𢉫",
        "束の上を横画三本の折れにする",
        house(s),
        s.upright(552, 302, 640),
        s.bend(276, 801, 315, 557),
        s.cross(219, 952, 415, 0.58),
        solid(273, 328, 853, 355),
        lower,
    )
    yield s.finish(
        "𢉺", "鹿の上に且", sheltering(s), s.part("且", 9541, 213, -30, 948, 372)
    )
    p = s.glyph("廌", 17045)[4]
    yield s.finish(
        "𢊁",
        "廌の下の横を一つとし左の払いを伸ばす",
        sheltering(s),
        ink(s.stroke("㇒", 189, 118, 487, 415), 7, 4),
        fit([[start(378, 230), line(370, 201)] + p[9:21] + [END]], 361, -78, 953, 353),
        s.part("廌", 17045, 210, -72, 830, 181, keep=(0, 1, 2, 3)),
    )
    yield s.finish(
        "𢊇",
        "鹿の上部と衣",
        sheltering(s),
        s.part("裂", 36829, 189, -76, 969, 410, keep=(3,)),
    )


def tiger(s, x, r, t, b):
    # Raise 虎 above an interior stack but leave the outer sweep long.
    p, h = s.glyph("虎", 35723)[2:]
    k = fit([p], x, -77, r, t)[0]
    top = fit([p], x, b - (t - b) // 2, r, t)[0]
    return [
        k[:5] + top[5:],
        ink(fit([h], x + (r - x) // 4, b, r - 28, b + round((t - b) * 0.51)), 4, 4),
    ]


def deer(s):
    yield s.finish(
        "𢊊",
        "广の中に丷と大、その下は申に曲がり",
        house(s),
        broad(s, 319, 216, 963, 652),
        drop(s, 260, 398, 342, 477),
        ink(s.stroke("㇒", 844, 439, 933, 493), 7, 6),
        s.part("日", 20195, 354, 45, 815, 319),
        s.stroke("㇟", 524, -60, 956, 438),
    )
    yield s.finish(
        "𢊐",
        "广に斤の頭、虎の下を人に替える",
        house(s),
        ink(s.part("𠂆", 59411, 174, -76, 930, 654), 4, 3),
        *tiger(s, 323, 960, 533, 256),
        ink(s.part("人", 9779, 432, -73, 967, 243), 9, 7),
    )
    yield s.finish(
        "𢊵",
        "白の下は田の左室に縦を延ばし十",
        house(s),
        ink(s.part("白", 27572, 317, 382, 873, 649), 2, 3),
        s.part("田", 26957, 287, 122, 897, 355),
        solid(418, 38, 471, 153),
        s.cross(208, 956, 33, 0.54),
        s.upright(582, -74, 160),
    )
    yield s.finish(
        "𢋌",
        "从の下に吅と交差する二払い",
        house(s),
        *[
            v
            for x in (223, 606)
            for v in (
                people(s, x, 440, x + 324, 646),
                mouth(s, x + 39, 239, x + 318, 424),
            )
        ],
        crossed(s, 201, -73, 965, 219),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𢋓",
        "上の廿に口と大、その両側の点の下に土",
        house(s),
        s.cross(241, 940, 560, 0.56),
        s.upright(422, 425, 648, 53),
        s.upright(719, 425, 648, 53),
        solid(449, 456, 744, 484),
        mouth(s, 328, 227, 854, 411),
        solid(550, 241, 605, 469),
        ink(
            fit([p[0:3] + p[5:13] + [line(521, 543)] + p[18:]], 211, 99, 963, 288), 5, 6
        ),
        drop(s, 229, 159, 327, 242),
        ink(s.stroke("㇒", 831, 176, 931, 238), 8, 5),
        s.cross(356, 815, 35, 0.43),
        s.upright(540, -36, 123),
        s.cross(235, 913, -56, 0.47),
    )


def shelters(s):
    yield s.finish(
        "𢋦",
        "上は土と人二つ、下の囲いに人二つ",
        house(s),
        s.cross(266, 891, 534, 0.52),
        s.upright(539, 312, 650),
        *[people(s, x, 378, x + 233, 511) for x in (258, 630)],
        s.cross(207, 963, 305, 0.58),
        mouth(s, 257, -81, 931, 280),
        *[people(s, x, 29, x + 203, 213) for x in (342, 620)],
        solid(545, -9, 601, 242),
    )
    q = s.glyph("史", 11917)[0]
    center = (
        [start(469, 492), line(469, 367)]
        + q[9:21]
        + [line(535, 451), curve((562, 454), (569, 465), (571, 479)), END]
    )
    yield s.finish(
        "𢋪",
        "鹿の上部と八、臼の中央に交差",
        sheltering(s),
        ink(s.part("貝", 38774, 219, 263, 935, 409, keep=(0, 1)), 4, 5),
        s.part("叟", 11889, 238, 35, 379, 247, keep=(3,)),
        s.part("叟", 11889, 747, 38, 912, 247, keep=(0,)),
        fit([center], 222, -73, 964, 268),
    )
    yield s.finish(
        "𢋮",
        "广に麻の林と月、右は攵",
        house(s),
        s.part("縻", 31332, 213, 340, 628, 644, keep=(2, 3, 4, 5, 9, 10)),
        s.part("月", 20657, 231, -77, 554, 320),
        s.part("攵", 19897, 573, -79, 967, 648),
    )
    yield s.finish(
        "𢋲",
        "麻と冖、二横と八",
        house(s),
        s.part("縻", 31332, 208, 344, 948, 642, keep=(2, 3, 4, 5, 9, 10)),
        s.part("帚", 16739, 204, 207, 962, 372, keep=(2,)),
        s.cross(355, 819, 177, 0.41),
        solid(548, 72, 609, 194),
        s.cross(204, 960, 65, 0.54),
        ink(s.part("貝", 38774, 241, -78, 932, 45, keep=(0, 1)), 4, 5),
    )
    yield s.finish(
        "𢋹",
        "止を二つ、下に林",
        house(s),
        *[s.part("止", 22572, x, 372, x + 346, 635) for x in (229, 598)],
        s.part("林", 20875, 211, -77, 970, 362),
    )


def right(s, x):
    return s.part("都", 40811, x, -74, 958, 638, keep=(4,))


def paired(s):
    yield s.finish(
        "𢋽",
        "虍の下に田と夕、右に阝",
        house(s),
        *tiger(s, 161, 682, 653, 376),
        s.part("田", 26957, 343, 159, 677, 354),
        ink(s.part("夕", 14028, 241, -71, 681, 135), 4, 4),
        right(s, 716),
    )
    yield s.finish(
        "𢌂",
        "百の両側に日、下を夊にする",
        house(s),
        *[s.part("日", 20195, x, 231, x + 213, 610) for x in (236, 721)],
        s.part("百", 27573, 471, 213, 699, 645),
        ink(s.part("夂", 13988, 196, -72, 955, 191), 5, 8),
    )
    yield s.finish(
        "𢌅",
        "广中に墨と右の阝",
        house(s),
        s.part("黑", 46944, 196, 150, 690, 641),
        s.part("坡", 13322, 212, -48, 679, 139, keep=(3,)),
        right(s, 717),
    )
    yield s.finish(
        "𢌇",
        "廌の下に法",
        [
            remap(q, lambda x, y: (x, y - 292 if x < 120 and y < 308 else y))
            for q in s.part("廌", 17045, 27, 219, 963, 837)
        ],
        ink(s.part("法", 23158, 195, -76, 953, 209), 3, 4),
    )
    yield s.finish(
        "𢌋",
        "广中に大、廿二つと林",
        house(s),
        broad(s, 431, 214, 966, 652),
        *[
            v
            for x in (302, 658)
            for v in (
                s.upright(x, 222, 430, 47),
                s.upright(x + 161, 222, 430, 49),
                s.cross(x - 57, x + 245, 325, 0.41),
                solid(x + 19, 247, x + 195, 273),
            )
        ],
        s.part("林", 20875, 200, -76, 963, 211),
    )


def double(s):
    _, h, q, *p = s.glyph("兼", 10937)
    q = [start(66, 671)] + q[3:53] + [END]
    yield s.finish(
        "𢌍",
        "广中の二つの兼の上を広い払いに替える",
        house(s),
        *[
            v
            for x in (213, 602)
            for v in (
                ink(fit([h, q, *p], x, -79, x + 359, 570), 2, 2),
                cap(s, x + 17, x + 328, 655),
            )
        ],
    )
    yield s.finish(
        "𢌒",
        "丙二つの下は鹿の初めの点を外す",
        house(s),
        *[ink(s.part("丙", 9549, x, 398, x + 351, 643), 3, 5) for x in (215, 599)],
        s.cross(274, 925, 334, 0.42),
        s.part("川", 16653, 171, -78, 325, 392, keep=(0,)),
        *[solid(x, 188, x + 49, 353) for x in (466, 652)],
        s.bend(293, 829, 149, 285, 56),
        solid(285, 166, 865, 193),
        s.part("鹿", 46714, 285, -69, 948, 151, keep=(4, 5)),
    )
    yield s.finish(
        "𢌕",
        "广に䜌と丱",
        house(s),
        s.part("䜌", 7711, 213, 244, 959, 651),
        s.part("丱", 9578, 244, -78, 908, 219),
    )


def stroll(s):
    return s.part("廻", 17152, keep=(0,))


def steps(s):
    yield s.finish(
        "𢌦",
        "廴の右に壬と攵",
        stroll(s),
        ink(s.part("壬", 13959, 372, 92, 600, 810), 5, 3),
        ink(s.part("攵", 19897, 628, 60, 964, 833), 9, 1),
    )
    yield s.finish(
        "𢌨",
        "廴内に止と目",
        stroll(s),
        s.part("止", 22572, 342, 563, 954, 841),
        s.part("目", 27746, 411, 57, 859, 528),
    )
    p = s.glyph("廾", 17158)[0]
    yield s.finish(
        "𢌬",
        "廾の右側の縦を右に払う",
        [
            *p[:7],
            curve((677, 186), (760, 20), (939, -69)),
            line(954, -53),
            curve((808, 69), (736, 228), (732, 438)),
            *p[11:],
        ],
    )
    yield s.finish(
        "𢌭", "廾の左縦を横切る点", s.part("廾", 17158), drop(s, 156, 133, 430, 372)
    )
    yield s.finish(
        "𢌳",
        "夕の中に点二つ、下は廾",
        ink(s.part("夕", 14028, 67, 369, 874, 840), 3, 5),
        drop(s, 240, 463, 339, 570),
        beam(s, 389),
    )


def hands(s):
    yield s.finish(
        "𢍐",
        "一と二本の縦から二つの折れを下ろし廾を添える",
        s.cross(85, 923, 743, 0.65),
        solid(371, 566, 426, 761),
        solid(571, 608, 628, 761),
        s.post(133, 344, 605, 52, True),
        solid(150, 583, 426, 612),
        s.bend(161, 331, 361, 474, 54),
        s.bend(577, 820, 460, 626, 59),
        solid(598, 485, 854, 510),
        s.post(565, 353, 510, 51, True),
        beam(s, 339),
    )
    yield s.finish(
        "𢍒",
        "広い払いと縦、左に二払い、右に二点と払い",
        cap(s, 84, 867, 838),
        s.upright(462, 333, 753),
        *[ink(s.stroke("㇒", 65, b, 402, b + 155), 9, 6) for b in (340, 523)],
        *[
            ink(s.stroke("㇒", x, b, x + 175, b + 144), 6, 6)
            for x, b in ((563, 531), (707, 428))
        ],
        ink(s.stroke("㇏", 511, 327, 957, 680), 4, 4),
        beam(s, 315),
    )
    yield s.finish(
        "𢍔",
        "冖の下を八の左と曲がり、下に日と廾",
        s.part("帚", 16739, 78, 612, 940, 841, keep=(2,)),
        ink(s.stroke("㇒", 65, 545, 452, 767), 9, 6),
        s.stroke("㇟", 589, 563, 897, 775),
        s.part("日", 20195, 205, 207, 828, 538),
        linked_beam(s),
    )


def linked_beam(s):
    p = s.glyph("弄", 17168)[1]
    return fit(
        [
            [start(306, 410)]
            + p[1:20]
            + [line(686, 410)]
            + p[21:26]
            + [line(372, 410), END]
        ],
        54,
        -77,
        960,
        261,
    )
