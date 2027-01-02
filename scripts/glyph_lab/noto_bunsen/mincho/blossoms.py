"""Finely stacked grass forms and enclosed trees."""

from .alternates import curve, remap
from .arches import pair
from .bowstrings import grip
from .brine import salt_boxes
from .chambers import paired
from .chives import crowned, upper
from .farms import plot
from .flowers import separate
from .folded import folded
from .forests import foot, work
from .fragments import fit, solid
from .leaves import leaf
from .linens import cloth_part
from .lips import drop
from .moonlight import wood
from .mouths import mouth
from .outstretched import broad
from .partners import people
from .platters import dish, intersect
from .silk import cord
from .singles import Drawing, ink
from .streams import river
from .sunshine import sun
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from lefts(s)
    yield from doubled(s)
    yield from spoke(s)
    yield from wheels(s)
    yield from branches_near(s)
    yield from encircled(s)
    yield from upper_sides(s)
    yield from lower_sides(s)
    yield from strokes(s)
    yield from small(s)


def lefts(s):
    yield s.finish(
        "𧂓",
        "日と二組の彡に巾、右に草冠と弋",
        sun(s, 545, 804, 78, 423),
        *[
            ink(s.stroke("㇒", x, y, x + 189, y + 102), 11, 6)
            for x in (43, 272)
            for y in (224, 315, 416)
        ],
        cloth_part(s, 242, 89, 409),
        *paired(s, 485, 968, 568, 838),
        s.part("弋", 17182, 454, -75, 957, 601),
    )
    yield s.finish(
        "𧂘",
        "左右に分けた草冠に口が二つ、下は己と工、右は爻",
        *leaf(s, 664),
        *[ink(p, 2, 8) for p in pair(s, 107, 473, 898, 647, 54)],
        *folded(s, 53, -55, 485, 454),
        ink(s.part("爻", 25658, 528, 224, 948, 441, keep=(1,)), 7, 6),
        intersect(s, 495, -70, 943, 202),
    )

    yield s.finish(
        "𧂪",
        "草冠と冫、戊の内に横二本と貝",
        *leaf(s, 665),
        drop(s, 46, 335, 149, 555),
        s.stroke("㇀", 42, 111, 184, 277),
        *pike(s),
        s.cross(319, 617, 401, 0.42),
        s.cross(332, 606, 341, 0.39),
        s.part("貝", 38774, 271, 9, 568, 313),
    )


def pike(s):
    a, p = s.glyph("戊", 18528)
    return [
        fit([a], 780, 520, 889, 611),
        remap(
            fit([p], 112, -75, 961, 653)[0],
            lambda x, y: (x + round(min(max(0, x - 338), max(0, 955 - x)) * 0.38), y),
        ),
    ]


def doubled(s):
    yield s.finish(
        "𧂴",
        "草冠に二人、隹の下に分かれた廾",
        *leaf(s, 677),
        *[people(s, x, 511, x + 373, 659) for x in (97, 521)],
        s.part("隹", 43176, 68, 203, 923, 489),
        *separate(s, 197),
    )
    yield s.finish(
        "𧃉",
        "草冠の下に氵、右は大に二点と日、火",
        *leaf(s, 658),
        fit(river(s), 40, -75, 288, 608),
        *flames(s),
    )
    yield s.finish(
        "𧃓",
        "草冠の下に大と丷と干、右は訇",
        *leaf(s),
        s.part("大", 14054, 49, 295, 437, 594),
        drop(s, 103, 192, 190, 281),
        ink(s.stroke("㇒", 278, 193, 399, 274), 8, 5),
        s.cross(61, 437, 141, 0.4),
        s.cross(48, 450, 36, 0.43),
        s.stroke("㇓", 68, -77, 318, 155),
        s.part("勹", 11526, 448, -76, 951, 615),
        s.part("言", 37503, 515, 9, 809, 480),
    )
    yield s.finish(
        "𧃡",
        "草冠、氵と巛、臼の間に木",
        *leaf(s),
        fit(river(s), 45, -76, 307, 609),
        s.part("巛", 16651, 368, 420, 933, 604),
        *[
            fit([p], x, 165, x + 204, 419)
            for x, p in zip((354, 713), s.glyph("𦥑", 60853))
        ],
        s.cross(326, 937, 114, 0.45),
        s.upright(591, -76, 387),
        ink(s.stroke("㇒", 296, -51, 570, 129), 7, 4),
        ink(s.stroke("㇏", 647, -40, 972, 131), 6, 5),
    )


def flames(s):
    return [
        broad(s, 339, 320, 949, 654),
        drop(s, 338, 420, 409, 491),
        s.stroke("㇒", 830, 417, 934, 485),
        sun(s, 159, 407, 410, 856),
        ink(s.part("火", 24711, 305, -78, 955, 149), 4, 4),
    ]


def spoke(s):
    yield s.finish(
        "𧃣",
        "草冠と罒、左右に二横と中央の縦、下に弟",
        *leaf(s, 663),
        s.part("罒", 31772, 144, 455, 883, 636),
        s.post(468, 282, 491),
        s.cross(127, 392, 391, 0.31),
        s.cross(133, 391, 335, 0.3),
        solid(575, 390, 860, 412),
        solid(575, 335, 848, 357),
        s.part("弟", 17219, 80, -73, 915, 329),
    )
    yield s.finish(
        "𧃥",
        "草冠に六、冏の下に衣の払い",
        *leaf(s, 666),
        s.part("亠", 9730, 57, 521, 942, 674),
        ink(s.stroke("㇒", 38, 369, 415, 555), 7, 4),
        ink(s.stroke("㇏", 585, 376, 944, 549), 7, 5),
        s.part("冏", 10961, 194, 229, 824, 493),
        s.part("衣", 36646, 57, -78, 961, 213),
    )
    yield s.finish(
        "𧃦",
        "草冠と大、二口の下に隹",
        *leaf(s, 666),
        broad(s, 423, t=655),
        *pair(s, 242, 355, 783, 467, 37),
        s.part("隹", 43176, 132, -76, 896, 322),
    )
    yield s.finish(
        "𧃧",
        "草冠の下に鹿の上と比、糸",
        *leaf(s, 668),
        *deer(s),
        ink(cord(s, 231, -75, 931, 205), 3, 3),
    )


def deer(s):
    a, p, b, c, d, e = s.glyph("鹿", 46714)
    k = fit([a, p, b, c], 56, 131, 931, 678)
    sweep = fit([p], 56, -70, 931, 676)[0]
    k[1] = (
        k[1][:1]
        + sweep[1:4]
        + [curve((192, 76), (205, 172), k[1][4][1][-1])]
        + k[1][5:]
    )
    return [k, fit([d, e], 222, 235, 937, 361)]


def wheels(s):
    yield s.finish(
        "𧃬",
        "草冠の下の木、右に大と日と火",
        *leaf(s, 655),
        fit(wood(s), 40, -74, 315, 608),
        *flames(s),
    )
    yield s.finish(
        "𧄋",
        "左に草冠と折れ、冂と支、右は卜に困",
        *paired(s, 48, 476, 675, 829),
        s.bend(74, 396, 443, 584, 53),
        solid(93, 474, 415, 496),
        s.part("冂", 10946, 59, -76, 476, 431),
        s.part("支", 19889, 138, 37, 380, 359),
        s.upright(675, 486, 810),
        s.cross(692, 948, 626, 0.41),
        s.part("困", 13154, 518, -78, 945, 534),
    )
    yield s.finish(
        "𧄖",
        "草冠と臼の間に囟、下に一と火",
        *leaf(s, 640),
        *grip(s, 118, 894, 245, 598),
        s.part("囟", 13127, 343, 251, 677, 650),
        s.cross(77, 923, 168, 0.47),
        coal(s, t=171),
    )
    yield s.finish(
        "𧄡",
        "草冠に缶と隹、下に木",
        *leaf(s, 646),
        s.part("缶", 31707, 43, 226, 434, 581),
        s.part("隹", 43176, 437, 237, 950, 651),
        foot(s, t=213),
    )


def branches_near(s):
    yield s.finish(
        "𧄣",
        "焱の下に草冠と早",
        s.part("焱", 25092, 62, 439, 945, 837),
        *paired(s, 67, 923, 309, 422),
        s.part("早", 20200, 61, -77, 937, 308),
    )
    yield s.finish(
        "𧄩",
        "草冠に氵、三つの折れと果、下は廾",
        *leaf(s, 687),
        fit(river(s), 68, 139, 311, 626),
        *[ink(s.stroke("㇛", x, 539, x + 130, 661), 18, 9) for x in (353, 560, 757)],
        s.part("果", 20881, 292, 143, 971, 523),
        *separate(s, 193),
    )
    yield s.finish(
        "𧄪",
        "左は草冠、二口に冊、右の勹に横と日",
        *paired(s, 29, 479, 665, 844),
        *pair(s, 77, 437, 451, 656, 28),
        s.part("冂", 10946, 56, -74, 457, 420),
        s.post(163, -76, 389, 51),
        s.post(273, -73, 390, 52),
        solid(189, 124, 409, 152),
        s.part("勹", 11526, 467, -65, 947, 835),
        s.cross(582, 898, 742, 0.48),
        sun(s, 48, 457, 543, 781),
    )


def encircled(s):
    yield s.finish(
        "𧅇",
        "草冠と二人の下、冂に糸と虫",
        *leaf(s, 646),
        *[people(s, x, 461, x + 356, 612) for x in (93, 525)],
        s.part("繭", 31441, 128, -77, 913, 449, keep=(0, 2, 3, 4, 5, 6, 7)),
    )
    yield s.finish(
        "𧅉",
        "草冠に穴、下に身と色",
        *leaf(s, 679),
        s.part("穵", 29265, 57, 444, 965, 692, keep=(0,)),
        s.part("身", 39619, 55, -78, 492, 483),
        mouth(s, 564, 248, 875, 411),
        s.part("巴", 16687, 538, -56, 930, 221),
    )
    yield s.finish(
        "𧅍",
        "草冠と二つの口、左に二つの工、右は交差",
        *leaf(s, 664),
        *[ink(p, 2, 8) for p in pair(s, 107, 473, 898, 647, 54)],
        s.bend(55, 409, 143, 399, 55),
        *work(s, 100, 237, 357, 346),
        solid(100, 163, 429, 189),
        s.post(90, -67, 185, 52, True),
        s.cross(103, 453, -44, 0.40),
        *work(s, 198, 28, 357, 126),
        ink(s.part("爻", 25658, 528, 224, 948, 441, keep=(1,)), 7, 6),
        intersect(s, 495, -70, 943, 202),
    )
    yield s.finish(
        "𧅡",
        "草冠に二点入りの囲いと炎、右に吉",
        *leaf(s, 652),
        mouth(s, 95, 389, 513, 607),
        solid(272, 443, 327, 585),
        drop(s, 179, 459, 237, 549),
        ink(s.stroke("㇒", 341, 472, 408, 546), 7, 5),
        ink(s.part("炎", 24782, 38, -70, 540, 375), 7, 6),
        s.part("吉", 11944, 565, -72, 934, 627),
    )


def upper_sides(s):
    yield s.finish(
        "𧅲",
        "草冠の下に田、四室に木",
        *leaf(s, 672),
        plot(s, 125, -83, 917, 653),
        *[
            ink(s.part("木", 20718, x, y, x + 224, y + 211), 4, 4)
            for x in (213, 551)
            for y in (62, 342)
        ],
    )
    yield s.finish(
        "𧅳",
        "草冠に丙を二つ、下は鹿",
        *leaf(s, 668),
        *[s.part("丙", 9549, x, 371, x + 388, 610) for x in (91, 531)],
        s.part("鹿", 46714, 98, -72, 925, 354),
    )
    yield s.finish(
        "𧅴",
        "草冠の下に韲。韭の二縦を横画で結ぶ",
        *leaf(s, 700),
        upper(s, 55, 311, 952, 707),
        s.cross(206, 798, 267, 0.48),
        crowned(s, 49, -60, 956, 253),
    )


def lower_sides(s):
    yield s.finish(
        "𧅸",
        "草冠の下に鹵。下の凵の内は日と口。底から縦画を出す",
        *leaf(s, 691),
        *salt_boxes(s, 131, 878, 385, 689),
    )
    yield s.finish(
        "𧅽",
        "草冠、卜と囲いに交差と点、右に有、下は皿",
        *leaf(s, 642),
        s.part("鹵", 46699, 69, 157, 461, 627),
        s.part("有", 20658, 467, 158, 947, 611),
        dish(s, 143),
    )
    yield s.finish(
        "𧆃",
        "草冠の下に亡と口、月と軍と凡を並べる",
        *leaf(s, 666),
        s.part("亡", 9732, 78, 472, 908, 670),
        mouth(s, 166, 291, 854, 459),
        s.part("月", 20657, 44, -75, 268, 271),
        s.part("軍", 39687, 284, -75, 652, 289),
        s.part("凡", 11094, 669, -54, 960, 266),
    )


def strokes(s):
    yield s.finish(
        "𧆉",
        "雚の右に凡、下に糸",
        s.part("雚", 43244, 65, 327, 592, 827),
        s.part("凡", 11094, 615, 366, 952, 800),
        ink(cord(s, 86, -75, 914, 314), 4, 3),
    )


def small(s):
    yield s.finish(
        "𧆕",
        "草冠の下に田、四室に禾",
        *leaf(s, 672),
        plot(s, 125, -83, 917, 653),
        *[grain(s, x, y) for x in (212, 557) for y in (53, 341)],
    )


def grain(s, x, y):
    p = s.part("禾", 28945, x, y, x + 227, y + 227)[0]
    return ink([p[:10] + p[11:]], 5, 4)
