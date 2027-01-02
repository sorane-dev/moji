"""Silk and repeated clusters of four 人."""

from .alternates import line, remap
from .chambers import paired
from .crosses import plus, upper
from .first_strokes import twins_part
from .forests import work
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .palms import hand
from .partners import people
from .silk import cord, silk
from .singles import Drawing, ink
from .soils import cap
from .squares import box
from .strides import walk
from .sunshine import sun
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from posts(s)
    yield from cupboards(s)
    yield from deer(s)
    yield from light(s)
    yield from waiting(s)
    yield from bottom(s)
    yield from tall(s)
    yield from later(s)
    yield from tucked(s)


def hanging(s, x, b, r, t, cap=True):
    m = (x + r) // 2
    base = t - (t - b) // 4 if cap else t
    w = (r - x) // 2
    h = (base - b) // 2
    return [
        *([s.part("乊", 9612, x + 32, base - 16, r - 23, t, keep=(2,))] if cap else []),
        solid(m - 27, b - 4, m + 27, base + 11 if cap else base),
        *[
            ink(fit(twins_part(s.glyph), a, y, a + w - 56, y + h - 33), 9, 4)
            for a in (x, m + 46)
            for y in (b, b + h)
        ],
    ]


def paired_people(s, x, b, r, t):
    m = (x + r) // 2
    step = (t - b - 116) // 2
    return [
        *ink(s.part("乊", 9612, x + 6, t - 83, r - 8, t, keep=(2,)), 4, 5),
        solid(m - 28, b - 14, m + 28, t - 53),
        *[
            ink(s.part("巫", 16676, a, y, z, y + step - 12, keep=(1,)), 11, 8)
            for a, z in ((x, m - 37), (m + 66, r + 44))
            for y in (b + 9, b + step + 10)
        ],
    ]


def tied(s, r=447):
    return [*hanging(s, 56, 388, r, 832), ink(cord(s, 45, -74, r, 367), 3, 3)]


def out(s, x, b, r, t):
    w = (r - x) // 2
    return [
        ink(s.stroke("㇒", x, b, x + w - 88, t), 6, 6),
        ink(s.stroke("㇏", x + w + 48, b, r, t), 6, 6),
    ]


def first(s):
    yield s.finish(
        "𦂵",
        "糸偏、彳に丷と横、点と二つの払い",
        silk(s, 358),
        fit(walk(s), 318, -79, 537, 829),
        drop(s, 592, 596, 696, 783),
        ink(s.stroke("㇒", 738, 532, 899, 828), 11, 5),
        s.cross(508, 964, 529, 0.46),
        drop(s, 536, 259, 668, 436),
        s.stroke("㇒", 489, -65, 910, 466),
        ink(s.stroke("㇏", 629, -42, 963, 207), 8, 6),
    )
    yield s.finish(
        "𦃃",
        "四つの人の間に縦、上に払い、下に糸",
        *hanging(s, 107, 390, 920, 834),
        cord(s, 77, -77, 948, 390),
    )
    yield s.finish(
        "𦃙",
        "日、廾、八、糸",
        sun(s, 561, 819, 183, 833),
        s.cross(127, 923, 480, 0.47),
        s.cross(56, 965, 372, 0.5),
        *[solid(x, 388, x + 58, 605) for x in (343, 599)],
        *out(s, 51, 221, 964, 395),
        ink(cord(s, 103, -70, 899, 264), 6, 4),
    )
    yield s.finish(
        "𦃚",
        "人の左右に人が二つずつ、下に糸",
        s.part("人", 9779, 51, 322, 952, 836),
        *[people(s, x, y, x + 310, y + 165) for x in (82, 598) for y in (492, 667)],
        cord(s, 97, -78, 907, 418),
    )


def posts(s):
    yield s.finish(
        "𦃥",
        "糸偏、匋と三本の流れる縦画",
        silk(s, 373),
        s.part("匋", 11549, 371, 266, 966, 837),
        s.part("巟", 16656, 422, -76, 955, 255, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𦄐",
        "鹿の中に糸",
        *[
            remap(p, lambda x, y: (x, round(158 + y * 0.81) if y > 220 else y))
            for p in s.part("鹿", 46714, keep=(0, 1, 2, 3))
        ],
        ink(s.part("比", 22767, 251, 250, 937, 393), 4, 4),
        ink(cord(s, 212, -73, 920, 226), 5, 5),
    )
    yield s.finish(
        "𦄖",
        "糸偏、右側に一と凹形、大の下に二点",
        silk(s, 367),
        s.cross(398, 944, 752, 0.52),
        mouth(s, 432, 469, 913, 669),
        solid(643, 585, 705, 771),
        ink(s.part("大", 14054, 392, 166, 959, 503), 5, 5),
        drop(s, 531, 94, 649, 208),
        s.stroke("㇀", 474, -48, 867, 117),
    )
    yield s.finish(
        "𦄚",
        "糸偏、三つの払い、走の下と二縦",
        silk(s, 321),
        *[fit(cap(s, 100, 800, 827), 330, y, 607, y + 91) for y in (486, 607, 734)],
        s.upright(421, 58, 510, 54),
        s.cross(458, 584, 303, 0.39),
        s.stroke("㇓", 313, -77, 448, 370),
        ink(s.stroke("㇏", 368, -72, 945, 183), 8, 6),
        ink(s.stroke("㇓", 545, 180, 694, 823), 8, 5),
        s.stroke("㇓", 633, 83, 860, 831),
        s.stroke("㇏", 786, 106, 969, 795),
    )


def cupboards(s):
    yield s.finish(
        "𦄲",
        "糸偏、うかんむりを縦画にした㝛",
        silk(s, 357),
        s.part("㝛", 3391, 350, -75, 965, 754, keep=(1, 2, 3)),
        s.upright(627, 698, 838, 59),
    )
    yield s.finish(
        "𦅬",
        "大と羊の下、右は斜め鉤、下は糸",
        ink(s.part("大", 14054, 41, 528, 528, 834), 3, 4),
        drop(s, 123, 407, 226, 519),
        s.stroke("㇒", 365, 415, 473, 525),
        s.cross(51, 484, 417, 0.4),
        *plus(s, 88, 293, 488, 435, 271, 55),
        s.cross(532, 860, 766, 0.4),
        s.stroke("㇓", 486, 302, 727, 778),
        s.stroke("㇂", 772, 279, 949, 791),
        *[s.cross(530, 759, y, 0.32) for y in (507, 641)],
        ink(cord(s, 86, -71, 942, 239), 6, 6),
    )
    yield s.finish(
        "𦅸",
        "左は夕と缶、右に⺊と糸",
        ink(s.part("夕", 14028, 51, 423, 469, 829), 7, 3),
        s.part("缶", 31707, 43, -77, 473, 432),
        *upper(s, 687, 502, 932, 838),
        s.stroke("㇀", 483, 429, 936, 544),
        cord(s, 451, -75, 951, 456),
    )
    yield s.finish(
        "𦅽",
        "縦の両側に二人ずつ。下は一と八に糸",
        *paired_people(s, 90, 479, 924, 842),
        s.cross(36, 961, 414, 0.51),
        solid(479, 413, 535, 482),
        *[ink(v, 0, 4) for v in out(s, 46, 247, 958, 428)],
        *[
            remap(
                p,
                lambda x, y: (
                    x + 73 if x < 255 and y > 194 else x,
                    y - 22
                    if x < 420 and y < 88
                    else y + 5
                    if 134 < y < 225 and x < 400
                    else y,
                ),
            )
            for p in ink(cord(s, 107, -71, 902, 324), 6, 10)
        ],
    )


def deer(s):

    yield s.finish(
        "𦆍",
        "糸偏、广に車と止",
        silk(s, 356),
        s.part("广", 16900, 344, -73, 965, 838),
        s.part("車", 39684, 459, 103, 957, 692),
        s.part("走", 39077, 414, -77, 970, 165, keep=(1,)),
    )
    yield s.finish(
        "𦆏",
        "糸偏、左右に分かれた草冠と未、下に口",
        silk(s, 369),
        *paired(s, 358, 954, 612, 836),
        s.part("未", 20720, 362, 213, 971, 649),
        s.cross(377, 957, 199, 0.41),
        mouth(s, 465, -78, 865, 184),
    )
    yield s.finish(
        "𦆖",
        "糸偏、点を左右に置き横と日、下は火",
        silk(s, 325),
        s.cross(356, 960, 664, 0.43),
        ink(s.stroke("㇒", 318, 494, 687, 811), 6, 6),
        ink(s.stroke("㇏", 728, 495, 952, 681), 7, 5),
        drop(s, 387, 541, 479, 647),
        ink(s.stroke("㇒", 798, 565, 916, 643), 5, 5),
        sun(s, 307, 551, 408, 864),
        coal(s, 338, -76, 967, 284),
    )
    yield s.finish(
        "𦆗",
        "四人と糸の右に勺の形、内側は横",
        *tied(s),
        s.part("勹", 11526, 483, -69, 967, 836),
        s.cross(515, 786, 291, 0.47),
    )


def light(s):
    yield s.finish(
        "𦆡",
        "糸偏、厂の中に炎と毛",
        silk(s, 321),
        s.part("厂", 11750, 286, -75, 954, 812),
        ink(s.part("炎", 24782, 432, -36, 642, 689), 10, 5),
        s.part("毛", 22784, 657, -45, 970, 702),
    )
    yield s.finish(
        "𦆣",
        "糸偏、二点のしんにょうと遟の内側",
        silk(s, 312),
        s.part("辶", 40053, 337, 413, 503, 818, keep=(0, 1)),
        s.part("辶", 40053, 296, -74, 974, 357, keep=(2,)),
        s.part("遟", 40508, 520, 80, 963, 811, keep=(1, 2, 3, 4)),
    )
    for c in ("𦆧", "𦇈"):
        yield s.finish(
            c,
            "糸偏、四人の上に" + ("短い払い" if c == "𦇈" else "縦画") + "、下に左",
            silk(s, 343),
            *hanging(s, 369, 357, 970, 821, c == "𦇈"),
            s.cross(348, 967, 303, 0.44),
            ink(s.stroke("㇓", 279, -61, 604, 321), 5, 4),
            *work(s, 581, -27, 870, 243),
        )


def waiting(s):
    yield s.finish(
        "𦆫",
        "掽と斗、下は糸",
        fit(hand(s), 39, 415, 281, 819),
        s.part("並", 9565, 242, 425, 637, 831),
        s.part("斗", 20049, 635, 396, 966, 839),
        cord(s, 68, -74, 947, 435),
    )
    yield s.finish(
        "𦆰",
        "左に䶹と二人、䶹、右に斤と糸",
        *[s.part("䶹", 61744, 39, y, 473, y + 312) for y in (-77, 527)],
        *[people(s, 56, y, 475, y + 174) for y in (229, 397)],
        s.part("斤", 20069, 460, 377, 952, 836),
        cord(s, 462, -69, 969, 417),
    )
    yield s.finish(
        "𦇅",
        "糸偏、東と貝",
        silk(s, 318),
        *east(s),
        s.part("貝", 38774, 368, -77, 951, 341),
    )


def east(s):
    g = s.part("東", 20812, 338, 259, 973, 835)
    p = g[2]
    g[2] = p[:9] + [line(p[12][1][0][0], p[8][1][2][1])] + p[12:]
    return g


def bottom(s):
    yield s.finish(
        "𦇂",
        "左右に分かれた草冠、一と八、冂の中に糸と虫",
        *paired(s, 55, 948, 692, 835),
        s.cross(57, 954, 592, 0.55),
        *out(s, 48, 459, 949, 554),
        solid(462, 444, 522, 612),
        s.part("繭", 31441, 107, -76, 917, 486, keep=(0, 2, 3, 4, 5, 6, 7)),
    )
    yield s.finish(
        "𦇵",
        "上に幽、下は冂と二つの糸",
        s.part("幽", 16895, 154, 411, 841, 822),
        box(s, 117, -74, 902, 394),
        *[ink(cord(s, x, -26, x + 233, 321), 6, 4) for x in (215, 538)],
        solid(474, -74, 531, 374),
    )


def tall(s):
    yield s.finish(
        "𦇶",
        "糸偏と二点のしんにょう。臾の中央に縦画。その下は短い払いと二段の口",
        ink(s.part("縺", 31329, 35, -74, 346, 835, keep=(2, 3, 10, 11)), 4, 0),
        ink(s.part("辶", 40053, 338, -72, 966, 802), 6, 0),
        [
            remap(p, lambda x, y, i=i: (x + (0, 13, -11)[i], y))
            for i, p in enumerate(ink(s.part("臾", 33189, 520, 441, 953, 836), 7, 3))
        ],
        ink(s.part("追", 40236, 564, 63, 930, 472, keep=(1, 2, 3)), 8, 4),
    )


def later(s):
    yield s.finish(
        "𦇻", "四人と糸の右に爰", *tied(s, 423), s.part("爰", 25641, 424, -78, 966, 839)
    )


def tucked(s):
    yield s.finish(
        "𦈀",
        "四人と糸の右に⺊と日、宁",
        *tied(s, 429),
        *upper(s, 638, 584, 949, 835),
        sun(s, 348, 626, 494, 914),
        s.part("宁", 15420, 453, -72, 974, 339),
    )
    yield s.finish(
        "𦈁", "四人と糸の右に率", *tied(s, 431), s.part("率", 26212, 457, -78, 966, 833)
    )
