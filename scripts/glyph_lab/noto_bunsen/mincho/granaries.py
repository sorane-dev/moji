"""Dense bamboo forms and rice enclosed by hooks and verticals."""

from .alternates import END, line, remap, start
from .bends import flick
from .brine import cross_panel, salt_boxes
from .canes import angle, cane
from .compact import cell
from .crossed_hands import again
from .crosses import upper
from .fragments import fit, solid
from .groves import grass
from .hides import blue_moon
from .lips import drop
from .mansions import beam
from .mouths import mouth
from .outstretched import branches
from .partners import people
from .platters import dish, eye, surround
from .prods import knock
from .rails import hood
from .relics import weapon
from .roots import tail
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from starts(s)
    yield from shelves(s)
    yield from cover(s)
    yield from parallel(s)
    yield from crosswise(s)
    yield from wall(s)
    yield from square(s)
    yield from others(s)
    yield from last(s)


def starts(s):
    yield s.finish(
        "𥵭",
        "竹と亠、口から冂へ、内側で交差、下に王",
        cane(s, 636),
        s.upright(470, 563, 653, 56),
        s.cross(56, 932, 556, 0.44),
        *surround(s, 346, 579, 219, 814),
        solid(253, 471, 757, 494),
        box(s, 120, 177, 933, 392),
        *cross_piece(s, 289, 193, 704, 323),
        s.part("王", 26218, 48, -34, 965, 172),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𥵯",
        "竹の下、左は豕の左側、右に疌",
        cane(s, 619),
        fit(
            [[start(31, 740)] + p[8:30] + [line(711, 710), line(721, 740), END]],
            41,
            -74,
            445,
            554,
        ),
        s.part("疌", 27092, 337, -78, 964, 650),
    )
    yield s.finish(
        "𥵱",
        "竹、大と丷と折れ、右に勹と手",
        cane(s, 633),
        ink(s.part("大", 14054, 46, 311, 451, 604), 8, 6),
        drop(s, 127, 178, 262, 307),
        ink(s.stroke("㇒", 290, 205, 404, 301), 6, 4),
        s.cross(56, 432, 154, 0.43),
        s.cross(76, 421, 54, 0.44),
        ink(s.stroke("㇓", 47, -69, 309, 176), 5, 3),
        fit([hood(s, 27, -38)], 423, -76, 963, 611),
        s.part("手", 18640, 496, -17, 765, 406),
    )
    yield s.finish(
        "𥵸",
        "竹、自、冖と八、下は冋",
        cane(s, 658),
        s.part("自", 33151, 197, 387, 846, 664),
        veil(s, 48, 264, 949, 386),
        ink(fit(s.part("八", 10910), 43, 138, 965, 301), 5, 6),
        s.part("冋", 10956, 212, -79, 829, 176),
    )


def shelves(s):
    yield s.finish(
        "𥵽",
        "竹と士、右に斜め鉤、内側に折れと二つの口",
        cane(s, 676),
        s.part("士", 13958, 50, 520, 916, 682),
        s.cross(59, 850, 463, 0.46),
        s.stroke("㇂", 724, -72, 930, 489),
        s.bend(100, 597, 226, 410, 51),
        s.bend(118, 467, 256, 321, 46),
        solid(133, 253, 506, 273),
        s.post(113, 98, 219, 48, True),
        solid(140, 215, 534, 238),
        solid(139, 158, 549, 181),
        fit(
            [
                remap(
                    s.stroke("㇆"),
                    lambda x, y: (
                        x + round(max(0, 661 - x) * 0.57) if y < 99 else x,
                        y,
                    ),
                )
            ],
            143,
            -75,
            717,
            140,
        ),
        mouth(s, 114, -58, 498, 87),
    )
    yield s.finish(
        "𥶕",
        "竹、戸の下に比と舌の形",
        cane(s, 648),
        cap(s, 131, 847, 640),
        s.stroke("㇓", 54, -72, 239, 559),
        s.bend(175, 800, 392, 537),
        solid(188, 413, 846, 439),
        ink(s.part("比", 22767, 260, 230, 947, 391), 5, 5),
        ink(s.part("舌", 33215, 217, -71, 948, 205), 4, 4),
    )


def cover(s):
    yield s.finish(
        "𥶢",
        "竹、三つの曲がり、口に交差、几の中に氺",
        cane(s, 655),
        *[
            ink(fit([p], x, 498, x + 167, 636), 4, 5)
            for x, p in zip((650, 414, 163), s.glyph("巛", 16651), strict=True)
        ],
        mouth(s, 111, 242, 880, 478),
        *cross_piece(s, 238, 286, 727, 435),
        s.part("風", 44099, 45, -74, 967, 237, keep=(3,)),
        ink(s.part("氺", 22934, 213, -71, 745, 166), 6, 4),
    )
    yield s.finish(
        "𥷂",
        "竹、工の左右に人と口、下に廾",
        cane(s, 670),
        s.cross(61, 945, 586, 0.55),
        s.cross(63, 944, 245, 0.55),
        solid(468, 254, 529, 605),
        *[
            q
            for x in (108, 576)
            for q in (
                people(s, x, 445, x + 332, 566),
                mouth(s, x + 43, 291, x + 276, 433),
            )
        ],
        beam(s, 234),
    )
    yield s.finish(
        "𥷞",
        "竹、冂の内に二つの糸、下は横と八",
        cane(s, 656),
        *surround(s, 137, 601, 142, 875),
        *[ink(s.part("糸", 30661, x, 171, x + 262, 554), 6, 4) for x in (224, 521)],
        *tail(s, 116),
    )
    yield s.finish(
        "𥷟",
        "竹、二つの水と欠の下に皿",
        cane(s, 649),
        *[ink(s.part("水", 22927, x, 248, x + 278, 633), 4, 3) for x in (36, 329)],
        ink(s.part("欠", 22445, 621, 257, 970, 635), 6, 4),
        dish(s, 234),
    )


def cross_piece(s, x, b, r, t):
    return [
        ink(s.stroke("㇒", x, b, r, t), 4, 5),
        ink(s.stroke("㇔", x + 23, b, r - 18, t - 14), 4, 4),
    ]


def parallel(s):
    yield s.finish(
        "𥷠",
        "竹、⺊、囗の内に二つの交差と各四点",
        cane(s, 669),
        s.upright(467, 460, 661),
        s.cross(490, 914, 559, 0.51),
        *cross_panel(s, 123, -73, 909, 505, twice=True),
    )
    yield s.finish(
        "𥷣",
        "竹、工の両側にそれぞれ人と口。下の二画は左に払う",
        cane(s, 658),
        s.cross(57, 952, 598, 0.54),
        s.cross(54, 956, 244, 0.49),
        solid(464, 257, 530, 610),
        *[
            v
            for x in (72, 573)
            for v in (
                people(s, x, 429, x + 365, 572),
                cell(s, x + 55, 326, x + 298, 424, stem=52),
            )
        ],
        ink(s.stroke("㇓", 95, 47, 190, 195), 7, 4),
        ink(s.stroke("㇀", 42, 25, 343, 130), 1, 7),
        ink(s.stroke("㇒", 86, -76, 415, 212), 11, 10),
        ink(again(s, 442, -67, 951, 191), 5, 5),
    )

    yield s.finish(
        "𥷭",
        "竹に林と肉、右に攵",
        cane(s, 647),
        s.part("林", 20875, 35, 266, 581, 641),
        ink(s.part("肉", 32396, 65, -67, 505, 261), 4, 4),
        fit(knock(s), 489, -74, 974, 623),
    )


def crosswise(s):
    yield s.finish(
        "𥷯",
        "竹、廿を二つ、人の下に目と于",
        cane(s, 680),
        *[v for x in (51, 530) for v in grass(s, x, 417, x + 416, 666)],
        fit(shelter(s, 512, 803), 46, 280, 956, 421),
        eye(s, 112, -74, 453, 286),
        s.part("于", 9703, 470, -70, 936, 273),
    )
    yield s.finish(
        "𥸃",
        "竹に臼と米、右に殳",
        cane(s, 671),
        ink(s.part("臼", 33186, 90, 311, 499, 631), 4, 3),
        s.cross(67, 537, 234, 0.46),
        solid(271, 248, 328, 349),
        ink(s.part("米", 30372, 49, -70, 523, 208), 5, 5),
        fit(weapon(s), 513, -76, 967, 639),
    )
    yield s.finish(
        "𥸅",
        "竹と二点のしんにょう。自と冖を離し、八の下は内外とも下を開く",
        ink(cane(s, 673), 0, 4),
        ink(s.part("邉", 40629, 58, 328, 263, 616, keep=(0, 1)), 5, 6),
        s.part("邉", 40629, 48, -75, 958, 272, keep=(2,)),
        s.part("邉", 40629, 357, 415, 875, 672, keep=(3, 4, 5, 6)),
        veil(s, 285, 265, 961, 394),
        ink(fit(s.part("八", 10910), 292, 162, 968, 315), 3, 8),
        s.post(437, 23, 220, 50),
        s.post(797, 23, 220, 50),
        solid(452, 192, 819, 219),
        s.post(536, 35, 134, 50, True),
        [
            remap(
                s.bend(556, 691, 38, 143, 50),
                lambda x, y: (x, 143 + (y - 143) // 2 if y > 143 else y),
            )
        ],
    )


def wall(s):
    a, _p = s.glyph("穵", 29265)
    yield s.finish(
        "𥸑",
        "竹、二口と隹、下は冂と儿に口",
        cane(s, 701),
        *[mouth(s, x, 478, x + 289, 661) for x in (144, 550)],
        s.part("隹", 43176, 41, 181, 948, 459),
        mouth(s, 134, -71, 901, 176),
        fit(
            [[start(364, 686)] + a[6:9] + [END], [start(569, 686)] + a[10:23] + [END]],
            201,
            29,
            793,
            138,
        ),
        mouth(s, 337, -28, 690, 69),
    )
    yield s.finish(
        "𥸖",
        "竹冠の下に鹵。下の凵の内は日と口。底から縦画を出す",
        ink(cane(s, 699), 0, 7),
        *salt_boxes(s, 134, 875, 383, 679),
    )


def rice(s, *bounds):
    return s.part("米", 30372, *bounds)


def square(s):
    yield s.finish(
        "𥸥",
        "横鉤の中に米",
        fit(
            [
                remap(
                    s.stroke("㇆"),
                    lambda x, y: (
                        x + round(max(0, 661 - x) * 0.72) if y < 99 else x,
                        y,
                    ),
                )
            ],
            94,
            -70,
            969,
            787,
        ),
        rice(s, 53, -78, 711, 661),
    )
    yield s.finish(
        "𥸨",
        "折れと下の横の中に米、中央の横画が外へ通る",
        s.bend(82, 774, -74, 753),
        solid(98, 17, 797, 48),
        rice(s, 58, 81, 736, 676),
        s.cross(507, 964, 409, 0.62),
    )
    yield s.finish(
        "𥸫",
        "払い、几の内側に米",
        fit([flick(s, 498, 696)], 391, 700, 533, 845),
        s.part("風", 44099, 43, -71, 970, 765, keep=(3,)),
        rice(s, 175, -72, 758, 666),
    )
    yield s.finish(
        "𥸸",
        "左の払い下ろしに横と米、下に大",
        *angle(s, 136, 324, 922, 831),
        rice(s, 241, 380, 955, 841),
        branches(s, 47, -74, 965, 341),
    )


def others(s):
    yield s.finish(
        "𥹟",
        "⺊に冂、内に又の二画と米",
        *upper(s, 440, 537, 909, 839),
        *surround(s, -75, 627, 122, 929),
        *cross_piece(s, 206, 304, 778, 464),
        s.cross(205, 740, 437, 0.41),
        rice(s, 229, -73, 820, 304),
    )
    yield s.finish(
        "𥺋",
        "出の下に人と米",
        s.part("出", 11127, 155, 343, 853, 838),
        fit(shelter(s, 417, 826), 42, 177, 962, 408),
        ink(rice(s, 60, -70, 943, 198), 3, 5),
    )
    yield s.finish(
        "𥺠",
        "二縦三横と冖、下は米",
        s.cross(57, 949, 714, 0.53),
        mouth(s, 152, 423, 875, 640),
        *[s.upright(x, 378, 833, 56) for x in (339, 581)],
        veil(s, 51, 221, 945, 415),
        rice(s, 94, -75, 917, 292),
    )


def grains(s, r=415):
    return s.part("粋", 30425, 36, -74, r, 831, keep=(0, 1, 4))


def last(s):
    yield s.finish(
        "𥺳",
        "米偏、右の折れに口、下は月",
        grains(s, 385),
        *angle(s, 427, 514, 955, 836),
        mouth(s, 587, 597, 898, 824),
        blue_moon(s, 468, -74, 906, 464),
    )
    yield s.finish(
        "𥻎",
        "米の下に共と土",
        rice(s, 54, 492, 956, 838),
        s.part("共", 10923, 54, 27, 964, 468),
        s.cross(363, 674, 64, 0.36),
        solid(472, -41, 531, 197),
        s.cross(88, 930, -48, 0.54),
    )
    yield s.finish(
        "𥻔",
        "米の下は三横、中央と右を縦が通り、左は払い",
        rice(s, 54, 513, 956, 838),
        *[
            s.cross(x, r, y, 0.52)
            for x, r, y in ((74, 936, 394), (93, 909, 292), (60, 949, 184))
        ],
        *[s.upright(x, 203, 512, 57) for x in (294, 687)],
        ink(s.stroke("㇓", 46, -69, 374, 152), 5, 5),
        solid(473, -76, 533, 417),
        s.upright(689, -72, 149, 57),
        s.cross(46, 951, 52, 0.53),
    )
