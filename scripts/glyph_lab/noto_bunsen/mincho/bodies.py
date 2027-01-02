"""Final flesh radicals and first forms with nose components."""

from .alternates import curve, line, remap, start
from .canes import angle
from .closed_turns import closed_bag
from .crossed_hands import again
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .lunar import bend, lower
from .moonlight import moon
from .partners import people
from .pits import pit
from .platters import eye, surround
from .rails import hood
from .singles import Drawing, collect, ink
from .skeins import hanging
from .soils import cap
from .strides import veil
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from early(s)
    yield from axe(s)
    yield from twice(s)
    yield from people_top(s)
    yield from crowded(s)
    yield from two_people(s)
    yield from two_trees(s)
    yield from several(s)
    yield from long(s)
    yield from signs(s)
    yield from high(s)


def blade(s, x=594):
    return s.part("析", 20863, x, -75, 971, 834, keep=(1,))


def early(s):
    yield s.finish(
        "𦟩",
        "月偏、大の下に臼と乚",
        moon(s, 37, 325),
        s.part("大", 14054, 364, 338, 965, 839),
        s.post(407, 18, 383, 54),
        s.cross(430, 568, 282, 0.45),
        s.cross(437, 561, 132, 0.4),
        s.post(810, 27, 418, 55),
        solid(695, 344, 834, 372),
        solid(697, 143, 824, 169),
        s.part("乚", 9634, 605, -58, 961, 541),
    )
    yield s.finish(
        "𦠀",
        "月と斤の間に丷と巿",
        moon(s, 35, 294),
        s.part("巾", 16701, 323, -77, 613, 482),
        s.upright(438, 444, 837, 57),
        s.cross(292, 624, 491, 0.51),
        drop(s, 312, 556, 392, 759),
        ink(s.stroke("㇒", 530, 567, 626, 762), 8, 5),
        blade(s, 633),
    )
    yield s.finish(
        "𦠒",
        "厂の中に丷と山形と欠、下に月",
        s.part("厥", 11794, keep=(3,)),
        s.part("厥", 11794, 227, 356, 569, 711, keep=(0, 1)),
        s.part("厥", 11794, 518, 373, 957, 713, keep=(2,)),
        lower(s, 362, 271, 858),
    )


def parcel(s, x, b, r, t):
    a, c = s.glyph("包", 11541)
    v = fit([a], x, b + (t - b) // 5, r - 49, t)[0]
    v = (
        v[:7]
        + remap(v[7:9], lambda xx, yy: (xx + max(0, (x + 392 - xx) // 2), yy))
        + v[9:]
    )
    return [v, fit([c], x + 93, b, r - 38, t - (t - b) // 3)]


def top_axe(s):
    return [
        moon(s, 36, 284),
        s.part("山", 15875, 321, 554, 596, 830),
        s.cross(304, 627, 481, 0.46),
        blade(s, 628),
    ]


def axe(s):
    yield s.finish(
        "𦠔",
        "月と斤の間に山、二と小",
        *top_axe(s),
        s.cross(309, 621, 345, 0.46),
        s.stroke("㇚", 363, -74, 518, 374),
        ink(s.stroke("㇓", 300, 5, 411, 276), 5, 3),
        drop(s, 527, 39, 607, 274),
    )
    yield s.finish(
        "𦠖",
        "月の右に橐の上と包",
        moon(s, 41, 310),
        ink(s.part("橐", 22058, 318, 303, 964, 834, keep=(0, 1, 2)), 6, -2),
        closed_bag(s, 344, -53, 900, 386),
    )
    yield s.finish(
        "𦠟", "月と斤の間に山と巿", *top_axe(s), s.part("巿", 16702, 301, -77, 625, 497)
    )
    yield s.finish(
        "𦠠",
        "月と斤の間に山と二、屮",
        *top_axe(s),
        s.cross(310, 626, 376, 0.47),
        s.part("屮", 15869, 313, -74, 613, 345),
    )


def twice(s):
    yield s.finish(
        "𦠩",
        "厂の中に禾を二つと肉",
        s.part("厤", 11793, keep=(1,)),
        s.part("厤", 11793, 196, 360, 947, 706, keep=(0,)),
        s.part("肉", 32396, 268, -73, 905, 394),
    )
    yield s.finish(
        "𦠼",
        "月偏、丷と払い、冂と人の下に三横と三縦",
        moon(s, 43, 337),
        *[ink(drop(s, x, 684, x + 122, 815), 6, 3) for x in (397, 568)],
        ink(s.stroke("㇒", 755, 674, 897, 833), 5, 4),
        surround(s, 382, 673, 369, 935),
        people(s, 464, 406, 840, 596),
        ink(s.stroke("㇓", 346, -66, 546, 373), 11, 3),
        s.stroke("㇂", 767, -73, 972, 392),
        s.post(626, -72, 343, 58),
        s.cross(504, 853, 339, 0.48),
        *[solid(501, y, 823, y + 26) for y in (225, 111)],
    )


def shared(s, b):
    p = s.glyph("與", 33203)[2]
    p = [start(129, 208), line(137, 178), line(860, 178), line(860, 208)] + p[6:]
    return [fit([p], 114, b + 31, 887, 834), veil(s, 44, b - 86, 953, b + 70)]


def people_top(s):
    yield s.finish(
        "𦡈",
        "亠と幺の右に隹、下に肉",
        bar(s, 61, 733, 941, 838),
        ink(s.part("雍", 43217, 74, 356, 466, 703, keep=(4, 5)), 3, 5),
        s.part("雍", 43217, 445, 375, 955, 718, keep=(0, 1, 2, 3)),
        s.part("肉", 32396, 138, -75, 867, 361),
    )
    yield s.finish(
        "𦡌", "與の上部と冖、下に月", *shared(s, 436), lower(s, 357, 191, 817)
    )
    p = s.glyph("歲", 22598)[4]
    p = remap(
        p,
        lambda x, y: (
            (round(x * 0.67), y) if x < 660 else (round(448 + (x - 660) * 0.47), y)
        ),
    )
    p = (
        p[:11]
        + [
            curve((601, -47), (785, -77), (909, -65)),
            curve((949, -62), (964, -47), (962, -20)),
            curve((961, 1), (947, 8), (946, 22)),
            line(949, 114),
            line(935, 115),
            curve(
                (908, 4),
                (898, 2),
                (875, 1),
            ),
            curve((703, 0), (587, 15), (522, 107)),
        ]
        + p[19:]
    )
    yield s.finish(
        "𦡖",
        "左の歲の払いを延ばし、右に月",
        s.part("歲", 22598, 39, 595, 590, 837, keep=(3,)),
        p,
        s.part("歲", 22598, 139, -72, 382, 410, keep=(0, 2)),
        drop(s, 467, 500, 529, 565),
        s.part("月", 20657, 575, 92, 938, 808),
    )


def tier(s):
    a = hanging(s, 369, 127, 926, 735, False)
    a[0] = solid(621, 94, 675, 761)
    return [
        cap(s, 387, 948, 827),
        a[0],
        *[
            fit(v, x, b, x + 221, b + 199)
            for v, (x, b) in zip(
                a[1:], [(371, 144), (371, 369), (701, 144), (701, 369)]
            )
        ],
    ]


def crowded(s):
    yield s.finish(
        "𦡘",
        "月の右に𠂹を置き、上下の横画で挟む",
        moon(s, 44, 343),
        *tier(s),
        *[s.cross(350, 957, y, 0.58) for y in (604, 78, -29)],
        solid(621, -11, 675, 142),
    )
    yield s.finish(
        "𦡭",
        "與の上に対応する形と冖、下に肉",
        *shared(s, 418),
        s.part("肉", 32396, 146, -77, 864, 358),
    )
    yield s.finish(
        "𦢅",
        "月偏、火の下に左右の払いと又、虫",
        moon(s, 37, 317),
        coal(s, 364, 572, 956, 838),
        fit(collect(bend(s)), 339, 298, 592, 556),
        again(s, 578, 305, 961, 557),
        s.part("虫", 35789, 385, -77, 935, 284),
    )
    yield s.finish(
        "𦢑",
        "月偏、戚の下に心",
        moon(s, 39, 306),
        s.part("慼", 18260, 319, -71, 955, 829),
    )
    yield s.finish(
        "𦢕",
        "月偏、右に𦟝の形",
        moon(s, 38, 335),
        *hanging(s, 346, 421, 943, 829),
        s.cross(333, 966, 367, 0.51),
        lower(s, 325, 391, 895),
    )


def two_people(s):
    yield s.finish(
        "𦢖",
        "爿と厂、内側に倠と月",
        s.upright(106, 383, 785, 57),
        solid(128, 432, 327, 462),
        s.cross(38, 289, 257, 0.39),
        ink(s.stroke("㇓", 43, -60, 191, 278), 9, 4),
        s.part("厥", 11794, 179, -73, 963, 821, keep=(3,)),
        s.part("倠", 10308, 377, 358, 941, 714),
        lower(s, 348, 411, 906),
    )
    yield s.finish(
        "𦢭",
        "月偏、橐の上と包、木",
        moon(s, 39, 306),
        ink(s.part("橐", 22058, 313, 398, 965, 834, keep=(0, 1, 2)), 6, 0),
        closed_bag(s, 348, 247, 868, 460),
        ink(s.part("木", 20718, 323, -74, 957, 220), 7, 6),
    )
    yield s.finish(
        "𦢻",
        "左に二つの人、右に广と倠と肉",
        *[people(s, 47, y, 315, y + 370) for y in (8, 444)],
        s.part("广", 16900, 244, -76, 969, 836),
        s.part("倠", 10308, 410, 366, 569, 638, keep=(1,)),
        s.part("隹", 43176, 572, 373, 948, 636),
        s.part("肉", 32396, 435, -69, 930, 354),
    )


def two_trees(s):
    yield s.finish(
        "𦣁",
        "月偏、臼の間に囟、下は火",
        moon(s, 38, 296),
        *[
            fit([p], x, 297, x + 152, 761)
            for x, p in zip((350, 777), s.glyph("𦥑", 60853))
        ],
        s.cross(325, 957, 280, 0.5),
        ink(s.part("囟", 13127, 516, 338, 757, 831), 3, 3),
        coal(s, 338, -73, 964, 246),
    )
    yield s.finish(
        "𦣉",
        "吂の下は月と叟と折れ",
        *wrap_top(s),
        s.part("叟", 11889, 355, -72, 651, 388),
    )
    yield s.finish(
        "𦣌",
        "月偏、夾の二つの人を中に替え、下に林",
        moon(s, 38, 292),
        s.part("大", 14054, 277, 321, 969, 831),
        *[s.part("中", 9573, x, 456, x + 186, 618) for x in (320, 759)],
        s.part("林", 20875, 321, -78, 963, 324),
    )


def wrap_top(s):
    return [
        s.part("羸", 31949, 118, 415, 895, 843, keep=(7, 8, 9)),
        s.part("羸", 31949, 51, -76, 343, 384, keep=(4, 5, 6)),
        s.part("羸", 31949, 668, -74, 963, 394, keep=(2, 3)),
    ]


def marked(s):
    p = s.glyph("肋", 32399)[2]
    p = p[:5] + [curve((172, 346), (170, 576), (170, 753)), line(316, 753)] + p[6:]
    return [
        fit([p], 49, -77, 426, 325),
        ink([s.stroke("㇔", 202, 145, 297, 242)], 14, 10),
        ink([s.stroke("㇀", 197, 43, 346, 135)], 5, 9),
    ]


def several(s):
    yield s.finish(
        "𦣓",
        "来の右は勹に豆。下の左は点と右上がりの横画、右は月に二本の横画",
        s.part("来", 20797, 35, 318, 472, 825),
        fit([hood(s, 19, -62)], 425, 353, 962, 834),
        ink(s.part("豆", 38628, 517, 418, 860, 687), 3, 4),
        *marked(s),
        s.part("月", 20657, 450, -74, 945, 346),
    )

    yield s.finish(
        "𦣖",
        "吂の下に月、晶、折れ",
        *wrap_top(s),
        *[
            s.part("日", 20195, x, y, x + w, y + 214)
            for x, y, w in ((375, 173, 260), (353, -72, 139), (515, -72, 136))
        ],
    )
    yield s.finish(
        "𦣚",
        "左上の墓の右に隹、下に肉",
        s.part("墓", 13805, 46, 348, 507, 837),
        s.part("隹", 43176, 497, 367, 954, 823),
        s.part("肉", 32396, 146, -74, 870, 332),
    )


def long(s):
    yield s.finish(
        "𦣜",
        "月偏、二つの目の下に爿と疾",
        moon(s, 39, 287),
        *[eye(s, x, 512, x + 263, 803) for x in (351, 658)],
        s.part("爿", 25663, 300, -67, 512, 486),
        s.part("疾", 27175, 504, -75, 959, 487),
    )
    yield s.finish(
        "𦣤",
        "左は臣の内に縦、右は折れに二横",
        s.part("巸", 16691, 57, -72, 520, 832, keep=(0, 1, 2)),
        s.bend(580, 849, 438, 749),
        s.upright(574, -72, 528),
        solid(606, 467, 891, 496),
        s.bend(607, 843, -69, 256),
        solid(596, 6, 889, 34),
    )
    yield s.finish(
        "𦣷",
        "臣の右に𠂉と三つの人、下は古三つ",
        s.part("臣", 33137, 49, -74, 317, 802),
        ink(s.stroke("㇓", 295, 612, 485, 830), 10, 6),
        s.cross(405, 957, 698, 0.52),
        *[
            v
            for x in (339, 548, 755)
            for v in (
                people(s, x, 381, x + 173, 629),
                s.part("古", 11899, x, -69, x + 201, 362),
            )
        ],
    )


def signs(s):
    yield s.finish(
        "𦣺",
        "自の下に縦画",
        s.part("自", 33151, 228, 268, 814, 838),
        s.upright(469, -76, 226),
    )
    yield s.finish(
        "𦣼",
        "凵の内側に大と二",
        pit(s, 127, 913, 660, -72),
        ink(s.stroke("㇓", 244, 354, 533, 832), 5, 5),
        s.cross(74, 934, 712, 0.68),
        drop(s, 460, 392, 773, 676),
        s.cross(233, 747, 272, 0.59),
        s.cross(224, 740, 134, 0.56),
    )
    yield s.finish(
        "𦣽",
        "一と自を左下から囲む",
        *angle(s, 129, 10, 932, 632),
        s.cross(66, 965, 757, 0.61),
        s.part("自", 33151, 301, 96, 832, 784),
    )


def high(s):
    yield s.finish(
        "𦤌",
        "自の下に二本の払いと縦と乀",
        s.part("自", 33151, 181, 329, 840, 837),
        *[ink(s.stroke("㇒", 51, b, 387, b + 221), 7, 4) for b in (-39, 116)],
        solid(427, 5, 492, 377),
        s.stroke("㇀", 376, -68, 628, 92),
        ink(s.stroke("㇏", 526, -65, 951, 377), 3, 3),
        ink(s.stroke("㇒", 662, 168, 897, 324), 6, 5),
    )
