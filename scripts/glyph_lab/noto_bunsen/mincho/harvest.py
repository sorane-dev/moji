"""Rice, stacked fields and the ancient form of 穴."""

from .altars import stalk
from .alternates import END, line, remap, start
from .bends import flick
from .clapping import twin
from .crossed_hands import again
from .crosses import plus
from .farms import plot
from .first_strokes import twins_part
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .paired_hundreds import divide
from .pits import knife
from .platters import intersect
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import mountain, shelter
from .squares import box
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from dots(s)
    yield from boards(s)
    yield from leaves(s)
    yield from deep(s)
    yield from hills(s)
    yield from pairings(s)
    yield from grain(s)
    yield from deaths(s)
    yield from island(s)
    yield from enclosing(s)
    yield from caves(s)
    yield from last(s)


def crop(s, *bounds):
    return s.part("禾", 28945, *bounds)


def dots(s):
    yield s.finish(
        "𥟔",
        "禾偏、右に日、縦と折れ、下に大",
        stalk(s, 370),
        sun(s, 475, 825, 572, 918),
        s.upright(439, 297, 733),
        s.bend(460, 827, 176, 406, 57),
        s.cross(337, 963, 211, 0.5),
        ink(divide(s, 336, 963, -73, 397, 211)[1], 5, 4),
    )
    yield s.finish(
        "𥟙",
        "日と横鉤、彡の右に禾",
        sun(s, 442, 817, 123, 479),
        s.stroke("㇖", 64, 262, 550, 436),
        ink(s.part("彡", 17356, 69, -72, 465, 337), 5, 6),
        crop(s, 489, -79, 955, 812),
    )
    yield s.finish(
        "𥟯",
        "禾偏、右の払いから曲げ、両側に土",
        stalk(s, 375),
        cap(s, 421, 881),
        wrap(s, 602, 772),
        s.upright(429, 174, 632, 56),
        s.cross(373, 589, 443, 0.4),
        s.stroke("㇀", 334, 118, 578, 247),
        s.part("土", 13234, 697, 127, 946, 651),
    )


def boards(s):
    yield s.finish(
        "𥟸",
        "巛と冂、横と鉤、右に刂、下に禾",
        ink(s.part("巛", 16651, 98, 634, 543, 839), 6, 4),
        box(s, 122, 337, 514, 607),
        s.cross(210, 397, 456, 0.4),
        knife(s, 611, 365, 908, 830),
        crop(s, 39, -76, 954, 319),
    )
    yield s.finish(
        "𥠇",
        "禾偏、白の下に横と三つの払い",
        stalk(s, 365),
        s.part("白", 27572, 427, 506, 931, 838),
        s.cross(366, 965, 414, 0.53),
        *[
            ink(s.stroke("㇒", x, y, r, t), 6, 4)
            for x, y, r, t in (
                (316, 161, 659, 528),
                (409, 60, 766, 344),
                (355, -74, 942, 283),
            )
        ],
    )
    yield s.finish(
        "𥠌",
        "人と横、その下に三つの区画、禾の右に曲げ",
        shelter(s, 578, 835),
        s.cross(317, 710, 617, 0.45),
        solid(390, 415, 444, 636),
        solid(582, 415, 636, 636),
        s.post(206, 390, 536, 55, True),
        s.bend(227, 766, 390, 529, 56),
        solid(234, 409, 789, 437),
        s.cross(122, 757, 324, 0.46),
        s.stroke("㇂", 669, -53, 943, 349),
        crop(s, 64, -73, 685, 293),
    )
    p, *a = s.glyph("鬼", 45410)
    yield s.finish(
        "𥠎",
        "禾偏、右は鬼の頭の払いを除く",
        stalk(s, 377),
        fit([[start(427, 715)] + p[2:35] + [END], *a], 361, -79, 969, 801),
    )


def leaves(s):
    yield s.finish(
        "𥡤",
        "禾と酉の下に四点",
        fit(stalk(s, 421), 43, 169, 449, 835),
        s.part("酉", 40961, 425, 133, 941, 804),
        s.part("灬", 24714, 80, -77, 946, 127),
    )
    yield s.finish(
        "𥡰",
        "龴と口に米、右は禾",
        ink(s.part("龴", 47433, 60, 591, 450, 819), 6, 4),
        mouth(s, 80, -64, 485, 568),
        ink(s.part("米", 30372, 147, 66, 373, 503), 4, 4),
        crop(s, 480, -72, 977, 818),
    )
    yield s.finish(
        "𥢈",
        "禾偏、右に一と払い、且の下に戈",
        stalk(s, 376),
        s.cross(379, 959, 752, 0.5),
        fit([flick(s, 672, 710)], 616, 633, 705, 770),
        s.part("且", 9541, 409, 338, 960, 663),
        s.part("戛", 18549, 344, -77, 965, 326, keep=(0, 1)),
    )
    yield s.finish(
        "𥢓",
        "禾偏、夂の下に風",
        stalk(s, 341),
        ink(s.part("夂", 13988, 348, 496, 959, 838), 4, 3),
        s.part("風", 44099, 321, -80, 963, 535),
    )


def deep(s):
    yield s.finish(
        "𥢰",
        "禾偏、壬と四人。壬の下の横画を長くする",
        stalk(s, 352),
        cap(s, 374, 916),
        s.cross(390, 941, 604, 0.52),
        solid(624, -27, 687, 774),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 227, y + 267), 5, 3)
            for x in (371, 725)
            for y in (6, 311)
        ],
        s.cross(343, 972, -49, 0.55),
    )
    yield s.finish(
        "𥣌",
        "禾偏、右の山の下に二つの用",
        stalk(s, 329),
        fit(mountain(s), 393, 579, 949, 837),
        *[s.part("用", 26943, x, -75, x + 295, 541) for x in (341, 664)],
    )


def hills(s):
    yield s.finish(
        "𥣠",
        "人と一、十の左右に夕と又、下に禾を二つ",
        shelter(s, 587, 839),
        s.cross(306, 709, 626, 0.41),
        *plus(s, 75, 507, 934, 640, 261, 58),
        ink(s.part("夕", 14028, 54, 252, 434, 499), 6, 4),
        ink(again(s, 567, 253, 956, 467), 4, 3),
        *[sheaf(s, x) for x in (49, 524)],
    )
    yield s.finish(
        "𥣨",
        "左は禾と二組の三横画、右に弓の折れと縦、曲げの内に交差",
        crop(s, 53, 403, 440, 835),
        *double(s, 78, 325, 456, -65, 336, 50),
        *bars(s),
    )


def double(s, x, v, r, b, t, w):
    return [
        g
        for y in (b, (b + t) // 2 + 25)
        for g in (
            s.bend(x, v, y - 8, y + (t - b) // 2 - 43 if w == 50 else y + 111, w),
            s.cross(x - 31, r, y + (t - b) // 4 - 24, 0.36)
            if w == 50
            else solid(x - 35, y + 53, r - 33, y + 79),
            solid(x, y, v + 29, y + 26),
        )
    ]


def sheaf(s, x):
    p = crop(s, x, -72, x + 438, 234)[0]
    return ink([p[:10] + p[11:]], 5, 5)


def bars(s):
    return [
        s.bend(460, 851, 559, 739, 51),
        solid(465, 595, 875, 621),
        s.bend(472, 871, 82, 521, 51),
        wrap(s, 570, 834),
        s.upright(691, 97, 819, 48),
        ink(intersect(s, 752, 195, 849, 450), 5, 4),
        solid(719, 113, 913, 140),
        s.stroke("㇓", 398, 357, 524, 631),
    ]


def pairings(s):
    yield s.finish(
        "𥣲",
        "両側の禾の間に二段の田",
        stalk(s, 346),
        plot(s, 353, 437, 640, 817),
        plot(s, 363, 33, 640, 400),
        crop(s, 651, -78, 979, 811),
    )


def mark_pair(s, lo, hi):
    return [
        v
        for x in (380, 718)
        for v in (
            s.post(x + 77, lo, hi, 51, True),
            s.cross(x, x + 224, (lo + hi) // 2 - 11, 0.37),
        )
    ]


def grain(s):
    for c, m in (("𥤅", "米"), ("𥤈", "釆")):
        yield s.finish(
            c,
            "禾偏、右上に" + m + "、左右一対の十と縦、下に左の払いと又",
            stalk(s, 329),
            s.part(m, 30372 if m == "米" else 41255, 333, 534, 972, 838),
            *([s.cross(371, 945, 477, 0.39)] if c == "𥤅" else []),
            *mark_pair(s, 322, 436 if c == "𥤅" else 471),
            solid(628, -77, 682, 544),
            s.cross(362, 966, 261, 0.44),
            *(
                ink(s.part("夕", 14028, 347, -60, 582, 238), 5, 3)
                if c == "𥤈"
                else [
                    solid(395, 46, 450, 214),
                    s.stroke("㇀", 335, 12, 556, 115),
                    ink(s.stroke("㇓", 394, -64, 587, 234), 7, 5),
                ]
            ),
            again(s, 704, -62, 973, 237),
        )
    yield s.finish(
        "𥤑",
        "禾偏、釆から田に縦を通し両側に十を二段",
        stalk(s, 333),
        s.part("釆", 41255, 352, 534, 968, 839),
        s.post(458, 233, 459, 53, True),
        s.bend(469, 802, 231, 458, 53),
        solid(481, 252, 827, 280),
        solid(632, -75, 685, 549),
        s.cross(341, 975, 335, 0.45),
        s.cross(358, 961, 161, 0.42),
        *mark_pair(s, -63, 111),
    )


def deaths(s):
    from .flutes import frame

    yield s.finish(
        "𥤔",
        "左は刹と禾、右は不と束",
        s.part("刹", 11218, 39, 407, 463, 838),
        crop(s, 36, -71, 473, 398),
        ink(s.part("不", 9526, 488, 421, 960, 797), 4, 4),
        s.part("束", 20789, 494, -74, 967, 381),
    )
    yield s.finish(
        "𥤛",
        "禾偏、右に龜の首と目。左の横画は中央の縦画に届く。下に四点",
        stalk(s, 322),
        ink(fit(frame(s), 351, 143, 971, 836), 3, 1),
        s.part("目", 27746, 684, 219, 907, 517),
        ink(s.part("灬", 24714, 302, -75, 962, 112), 8, 2),
    )


def inside(s):
    return [
        s.part("冂", 10946, 116, -78, 932, 724),
        ink(
            remap(
                s.stroke("㇓", 205, 106, 504, 838),
                lambda x, y: (x + round(max(0, y - 657) * 0.36), y),
            ),
            3,
            3,
        ),
        fit([wrap(s, 597, 665)], 621, 149, 807, 666),
    ]


def island(s):
    yield s.finish("𥤢", "冂の上から長い払い、右側は曲げ", *inside(s))
    yield s.finish(
        "𥤬",
        "冂の上から払い、右に曲げ、下に廾",
        s.part("冂", 10946, 114, -70, 939, 734),
        ink(s.stroke("㇓", 218, 379, 520, 840), 3, 3),
        fit([wrap(s, 531, 669)], 556, 408, 798, 677),
        *twin(s, 219, -43, 749, 342),
    )


def hollow(s, b=509):
    return s.part("穵", 29265, 49, b, 955, 839, keep=(0,))


def enclosing(s):
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𥥒",
        "穴の下に豕の左と中央の折れ",
        hollow(s, 510),
        ink(
            fit(
                [[start(65, 740)] + p[8:30] + [line(914, 710), *p[4:7], END]],
                54,
                -75,
                949,
                507,
            ),
            4,
            4,
        ),
    )
    yield s.finish(
        "𥥢",
        "穴に二横画と二縦、右の縦の下に長い横と点",
        hollow(s),
        s.cross(76, 920, 442, 0.61),
        s.cross(57, 965, 218, 0.62),
        solid(219, 235, 281, 451),
        solid(476, 14, 537, 451),
        s.stroke("㇀", 84, -46, 882, 91),
        drop(s, 761, -44, 926, 164),
    )


def caves(s):
    yield s.finish(
        "𥥼",
        "穴の下は冊に通る二横と中央の縦",
        hollow(s, 574),
        s.post(134, -75, 458, 60, True),
        fit(
            [
                remap(
                    s.stroke("㇆"),
                    lambda x, y: (
                        x + round(max(0, 661 - x) * 0.73) if y < 99 else x,
                        y,
                    ),
                )
            ],
            167,
            -72,
            941,
            503,
        ),
        *[s.cross(45, 962, y, 0.6) for y in (293, 133)],
        *[
            s.upright(x, -78, top, 57)
            for x, top in ((298, 464), (476, 609), (621, 468))
        ],
    )
    yield s.finish(
        "𥦁",
        "穴の下に折れと用",
        hollow(s, 569),
        s.bend(223, 758, 351, 535),
        solid(234, 382, 784, 410),
        s.part("用", 26943, 69, -79, 918, 348),
    )
    yield s.finish(
        "𥦐",
        "穴の下に三つの縦と二横、右端に折れ",
        hollow(s, 563),
        s.cross(75, 941, 476, 0.68),
        solid(386, 4, 449, 496),
        solid(557, 4, 621, 495),
        s.post(160, 1, 372, 63, True),
        s.bend(575, 821, 124, 352),
        solid(598, 160, 862, 188),
        s.cross(42, 960, -9, 0.68),
    )


def last(s):
    yield s.finish(
        "𥦣",
        "穴の下に𦥑と曲げ",
        hollow(s, 549),
        *[
            fit([p], x, 31, x + 302, 485)
            for x, p in zip((102, 562), s.glyph("𦥑", 60853), strict=True)
        ],
        wrap(s, 463, 509),
    )
