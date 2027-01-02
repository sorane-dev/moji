"""Dishes, eyes and the compounds of 監."""

from .alternates import END, line, remap, shift, start
from .arches import pair
from .bowstrings import grip
from .brine import cross_panel
from .crossed_hands import again, mu
from .estuaries import mark
from .filaments import thread
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .partners import people
from .pits import pit
from .prods import tap
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .streams import river
from .yawns import halt


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from inside(s)
    yield from cases(s)
    yield from service(s)
    yield from hands(s)
    yield from last(s)
    yield from eyes(s)
    yield from pillars(s)
    yield from bends(s)
    yield from turns(s)
    yield from final(s)


def dish(s, t=248, x=45, r=965, b=-46):
    return s.part("監", 27724, x, b, r, t, keep=(5, 6, 7, 8))


def lower(s, *bounds):
    a, p = s.part("辛", 39999, *bounds, keep=(0, 1))
    return [shift(a, 0, 15), p]


def first(s):
    yield s.finish(
        "𥁖",
        "口から左へ長く払う川の初画と縦画、下は皿",
        mouth(s, 138, 421, 901, 745),
        remap(
            s.part("川", 16653, 75, 237, 469, 834, keep=(0,))[0],
            lambda x, y: (x - 39 if x >= 410 else x, y),
        ),
        s.upright(597, 268, 837),
        dish(s, 258),
    )
    yield s.finish(
        "𥁪",
        "龴の下に横鉤、个と皿",
        ink(s.part("龴", 47433, 244, 555, 797, 795), 6, 5),
        s.stroke("㇖", 112, 441, 928, 611),
        shelter(s, 287, 570),
        s.upright(469, 264, 569),
        dish(s, 251),
    )
    yield s.finish(
        "𥂒",
        "厶の下に𦥑と縦一画、下に皿",
        mu(s, 112, 619, 879, 833),
        *grip(s, 157, 867, 243, 619),
        s.upright(462, 227, 591),
        dish(s, 206),
    )
    yield s.finish(
        "𥂱",
        "大と辛の下を重ね、右に攴、下は皿",
        ink(s.part("大", 14054, 43, 527, 513, 834), 6, 4),
        *lower(s, 59, 222, 509, 552),
        fit(tap(s), 527, 211, 965, 835),
        dish(s, 195),
    )
    p, a, b = s.glyph("聿", 32380)
    yield s.finish(
        "𥂵",
        "さんずいに聿の上と彡、下は皿",
        fit(river(s), 43, 226, 307, 825),
        fit([p[:13] + p[21:24] + [line(530, 401)] + p[37:], a, b], 289, 204, 962, 834),
        s.cross(278, 965, 424, 0.53),
        ink(s.part("彡", 17356, 222, 197, 556, 407), 3, 6),
        dish(s, 197),
    )


def surround(s, b, t, x=129, r=901):
    return s.part("𠔿", 59492, x, b, r, t, keep=(0,))


def high(s):
    return bar(s, 67, 700, 955, 837)


def inside(s):
    yield s.finish(
        "𥂬",
        "亠と冂の内に人、下の口の中に小さい口、下は皿",
        high(s),
        surround(s, 461, 676, 226, 810),
        people(s, 303, 488, 690, 618),
        mouth(s, 116, 192, 923, 474),
        mouth(s, 307, 268, 734, 405),
        dish(s, 184),
    )
    yield s.finish(
        "𥂶",
        "亠、冂に凵、囲いに交差、下に皿",
        high(s),
        surround(s, 464, 678, 222, 821),
        pit(s, 354, 687, 625, 477),
        mouth(s, 132, 202, 890, 474),
        mark(s, 237, 282, 749, 399),
        dish(s, 191),
    )


def cases(s):
    yield s.finish(
        "𥃀",
        "亠と冂の内に人を二つ、次の口に又を入れ下に皿",
        high(s),
        surround(s, 435, 680, 155, 880),
        *[people(s, 257, y, 750, y + 90) for y in (441, 549)],
        mouth(s, 148, 164, 889, 425),
        again(s, 236, 229, 753, 371),
        dish(s, 162),
    )
    yield s.finish(
        "𥃂",
        "亠と口に仌、凵の中に口、下に皿",
        high(s),
        mouth(s, 226, 372, 804, 678),
        *[people(s, 306, y, 685, y + 76) for y in (447, 543)],
        pit(s, 113, 908, 399, 166),
        mouth(s, 330, 222, 713, 378),
        dish(s, 169),
    )
    canopy, (inside,) = tiger(s, 45, 969, 838, 512)
    yield s.finish(
        "𥃈",
        "虍の中を口と四点の交差、下に皿",
        canopy,
        remap(
            inside,
            lambda x, y: (
                x - 28 if 675 <= x < 865 and 598 < y < 684 else x,
                y - 11 if y >= 631 else y,
            ),
        ),
        *cross_panel(s, 286, 169, 912, 482),
        dish(s, 137, 158, 972),
    )


def servant(s, x, b, r, t):
    return s.part("監", 27724, x, b, r, t, keep=(1, 2, 3, 4))


def service(s):
    yield s.finish(
        "𥃉",
        "臣に短い払いと三、下に必と皿",
        servant(s, 88, 513, 526, 822),
        s.part("𠂉", 59413, 506, 663, 958, 834),
        s.cross(592, 902, 623, 0.43),
        s.cross(543, 955, 531, 0.48),
        s.part("必", 17521, 60, 185, 955, 523),
        dish(s, 197),
    )
    yield s.finish(
        "𥃎",
        "幺の下に大と辛の下、右を攴とする",
        thread(s, 75, 611, 511, 834),
        ink(s.part("大", 14054, 40, 458, 517, 614), 4, 6),
        *lower(s, 74, 166, 504, 425),
        fit(tap(s), 534, 223, 967, 821),
        dish(s, 141),
    )


def flanks(s):
    return [*grip(s, 117, 915, 525), *grip(s, 117, 915, 185, 526)]


def hands(s):
    yield s.finish(
        "𥃖",
        "上下に𦥑、中央を亏とし下に皿",
        *flanks(s),
        ink(s.part("亏", 9704, 345, 193, 672, 819), 13, 4),
        ink(s.stroke("㇓", 447, 622, 526, 764), 10, 3),
        dish(s, 174),
    )
    yield s.finish(
        "𥃜",
        "上下に𦥑、中央を米とし下に皿",
        *flanks(s),
        ink(s.part("米", 30372, 338, 188, 680, 835), 8, 3),
        dish(s, 174),
    )
    yield s.finish(
        "𥃟",
        "殸の下に人と二つの口、下に皿",
        s.part("殸", 22704, 43, 460, 963, 832),
        shelter(s, 294, 517),
        s.cross(348, 664, 350, 0.34),
        *pair(s, 216, 174, 795, 302, 39),
        dish(s, 158),
    )


def all_men(s):
    p = s.part("僉", 10620, 387, 167, 976, 689)
    return [
        shift(v, 0, 19 if i == 1 else -3 if 1 < i < 6 else 0) for i, v in enumerate(p)
    ]


def cover(s, x, b, r, t):
    p = s.part("盖", 27704, x, b, r, t)
    p[0] = shift(p[0], 0, 14)
    return p


def last(s):
    yield s.finish(
        "𥃡",
        "臣の右に払いと一、僉、下に皿",
        servant(s, 56, 220, 395, 794),
        s.part("𠂉", 59413, 371, 598, 957, 836),
        *all_men(s),
        dish(s, 179, 88, 911),
    )
    p = cover(s, 42, -37, 479, 340)
    yield s.finish(
        "𥃣",
        "三つの盖を置き左下の底を斜めにする",
        s.part("盖", 27704, 75, 362, 936, 838),
        *[
            remap(k, lambda x, y: (x, y + round((x - 260) * 0.17) if y < 30 else y))
            for k in p
        ],
        cover(s, 510, -41, 968, 340),
    )


def eye(s, x=173, b=334, r=879, t=797):
    return s.part("目", 27746, x, b, r, t)


def side(s):
    return s.part("眼", 27860, 57, -5, 347, 794, keep=(3, 4, 5, 6))


def intersect(s, x=76, b=-69, r=930, t=301):
    p = s.glyph("乂", 9600)[0]
    return ink(
        fit([[start(259, 745), line(279, 703)] + p[8:21] + [END]], x, b, r, t), 3, 7
    )


def eyes(s):
    yield s.finish(
        "𥄀",
        "目の下に縦と上がり、右は曲げ",
        eye(s, 193, 286, 848),
        s.upright(193, 15, 259),
        s.stroke("㇀", 56, -74, 485, 75),
        fit([wrap(s, 546, 275)], 545, -64, 966, 254),
    )
    yield s.finish(
        "𥄁",
        "目を左と下から囲い、下に乂",
        eye(s, 307, 368, 821, 822),
        s.upright(110, 194, 787),
        s.cross(122, 937, 281, 0.71),
        intersect(s),
    )


def pillars(s):
    for ch, desc in (("𥄙", "横画から縦と丿、曲げ"), ("𥄚", "横画から縦と丿、右払い")):
        yield s.finish(
            ch,
            "目偏、右は" + desc,
            side(s),
            s.cross(353, 969, 738, 0.64),
            s.post(624, -76, 751, 65),
            s.part("川", 16653, 322, -38, 530, 626, keep=(0,)),
            fit([wrap(s, 603, 607)], 757, 23, 963, 636)
            if ch == "𥄙"
            else ink(s.stroke("㇏", 786, -27, 955, 626), 12, 4),
        )
    yield s.finish(
        "𥄛",
        "目偏にコと丁の横鉤",
        side(s),
        s.bend(414, 804, 506, 761),
        solid(412, 539, 845, 566),
        s.stroke("㇖", 360, 276, 948, 455),
        fit([s.glyph("亅", 9693)[0]], 494, -79, 683, 414),
    )


def falling(s, x, b, r, t):
    return ink(s.stroke("㇓", x, b, r, t), 5, 3)


def mounts(s, stem):
    return [
        pit(s, 416, 915, 650 if stem else 466, -69),
        solid(622, 42 if stem else 17, 685, 768 if stem else 609),
    ]


def bends(s):
    yield s.finish(
        "𥄝",
        "目偏、一と山の中央を接続",
        side(s),
        s.cross(357, 973, 751, 0.67),
        *mounts(s, True),
    )
    yield s.finish(
        "𥄽",
        "二と目を弋で囲み右に点",
        s.cross(55, 955, 640, 0.77),
        s.stroke("㇂", 571, -78, 969, 838),
        drop(s, 766, 352, 898, 506),
        s.cross(132, 504, 518, 0.49),
        s.cross(60, 558, 424, 0.52),
        eye(s, 145, -72, 573, 374),
    )
    yield s.finish(
        "𥄾",
        "屮、一、払いから目",
        s.part("屮", 15869, 188, 527, 847, 838),
        s.cross(51, 954, 455, 0.66),
        ink(s.stroke("㇒", 49, 149, 421, 480), 7, 4),
        eye(s, 250, -71, 830, 386),
    )
    yield s.finish(
        "𥅀",
        "目の下に二つの縦、左右に払いと短い撇",
        eye(s, 193, 391, 825),
        ink(s.stroke("㇇", 40, -29, 361, 300), 6, 3),
        *[s.upright(x, -75, 383) for x in (391, 558)],
        ink(s.stroke("㇏", 606, -23, 951, 350), 8, 6),
        ink(s.stroke("㇒", 695, 169, 921, 348), 7, 6),
    )


def turns(s):
    yield s.finish(
        "𥅒",
        "目偏、千の中央から凵の下まで通す",
        side(s),
        cap(s, 382, 937),
        s.cross(362, 971, 581, 0.64),
        *mounts(s, False),
        solid(622, 597, 685, 773),
    )
    yield s.finish(
        "𥅱",
        "上に屮と縦、厂の内に目",
        ink(s.part("屮", 15869, 112, 510, 665, 834), 3, 6),
        s.upright(759, 461, 840),
        solid(156, 492, 793, 520),
        s.part("川", 16653, 46, -69, 212, 531, keep=(0,)),
        eye(s, 303, -78, 894, 430),
    )


def final(s):
    yield s.finish(
        "𥅵",
        "止と八の間に短い一、下は目",
        *halt(s, 72, 594, 954, 831),
        ink(s.stroke("㇒", 46, 281, 401, 553), 7, 5),
        s.cross(413, 694, 509, 0.41),
        ink(s.stroke("㇏", 614, 291, 954, 531), 6, 7),
        eye(s, 228, -75, 815, 395),
    )
    yield s.finish(
        "𥅸",
        "目偏、右は上に払いをつけた正",
        side(s),
        cap(s, 378, 937),
        s.part("正", 22573, 349, -26, 971, 628),
        solid(642, 560, 701, 759),
    )

    yield s.finish(
        "𥆗",
        "大と目の下に攴を重ねる",
        s.part("奈", 14099, 37, 422, 970, 837, keep=(4,)),
        eye(s, 231, 243, 806, 576),
        solid(456, 108, 519, 284),
        s.cross(471, 900, 183, 0.47),
        s.cross(105, 828, 91, 0.54),
        intersect(s, 62, -69, 952, 104),
    )
