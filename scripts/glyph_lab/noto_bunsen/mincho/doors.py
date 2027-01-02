"""Nested doors and the cliff radical on the left."""

from .alternates import remap
from .crossed_hands import again
from .felt import feathers
from .filaments import thread
from .fragments import fit, solid
from .gateways import gates
from .jade import bar
from .mouths import mouth
from .partners import people
from .pits import pit
from .pulses import heart
from .shells import parted
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .summer import foot as late
from .walking import low_hanging


def door(s):
    # Keep the long legs of 閨 and move the two upper boxes upward.
    return [
        remap(p, lambda x, y: (x, round(816 + (y - 816) * 0.79) if y > 400 else y))
        for p in gates(s)
    ]


def hill(s, r=382):
    return s.part("陶", 43049, 75, -78, r, 818, keep=(2,))


def pair_posts(s):
    return [
        s.part("川", 16653, 205, -38, 428, 217, keep=(0,)),
        s.upright(554, -44, 226, 54),
        s.cross(200, 784, 87, 0.42),
    ]


def stack(s, x, b, r, t):
    a, p, c, d = s.glyph("𨸏", 61341)
    wall = p[:30] + p[35:]
    crest = s.part("乊", 9612, x + 9, t - 108, r - 38, t, keep=(2,))
    return [*fit([a, wall, c, d], x, b, r, t - 61), *crest]


def plain(s, x, b, r, t):
    from fontTools.pens.reverseContourPen import reversedContour

    paths = stack(s, x, b, r, t)
    return [remap(list(reversedContour(p)), lambda a, y: (x + r - a, y)) for p in paths]


def walls(s, x, b, r, t):
    return s.part("門", 42696, x, b, r, t)


def hilt(s):
    return [
        s.part("豕", 38651, 263, 107, 468, 469),
        s.part("豕", 38651, 535, 105, 744, 467),
        pit(s, 197, 807, 507, 26),
        s.upright(476, 63, 553, 52),
    ]


def outside(s):
    return [
        cap(s, 351, 959, 836),
        s.upright(622, -24, 741),
        s.cross(351, 960, 533, 0.61),
        people(s, 363, 186, 598, 482),
        people(s, 721, 187, 959, 472),
        pit(s, 392, 907, 225, -63),
    ]


def pack(s, x, b, r, t):
    return [ink(s.part("失", 14069, x, b, r, t), 4, 4)]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨶘",
        "門の中に二つの巴と廾",
        door(s),
        *[ink(s.part("巳", 16686, x, 277, x + 258, 512), 4, 4) for x in (208, 517)],
        s.cross(213, 771, 209, 0.48),
        *pair_posts(s),
    )
    yield s.finish(
        "𨶚",
        "門の中に幺を二つ、下に離れた縦と横",
        door(s),
        *[thread(s, x, 219, x + 290, 529) for x in (187, 489)],
        s.part("川", 16653, 205, -44, 439, 208, keep=(0,)),
        s.upright(552, -35, 210, 56),
        s.cross(202, 404, 95, 0.4),
        s.cross(591, 793, 89, 0.41),
    )
    yield s.finish(
        "𨶞",
        "門の中に二つの折れと月、右は殳",
        door(s),
        s.bend(204, 377, 320, 491, 50),
        solid(213, 391, 403, 415),
        solid(218, 325, 404, 349),
        s.part("月", 20657, 221, -24, 441, 286),
        ink(s.part("殳", 22694, 465, 25, 791, 509), 4, 3),
    )
    yield s.finish(
        "𨶟",
        "門の中に羽、人とヨ",
        door(s),
        ink(feathers(s, 208, 322, 779, 529), 4, 4),
        shelter(s, 151, 350, 188, 807),
        ink(s.part("彐", 17321, 291, 9, 693, 176), 7, 5),
    )
    yield s.finish(
        "𨶡",
        "門の中に言と心",
        door(s),
        s.part("言", 37503, 189, 161, 788, 538),
        ink(heart(s, 167, 215, 761, 21), 4, 4),
    )
    yield s.finish("𨶨", "門の中に側", door(s), s.part("側", 10458, 192, 23, 775, 519))
    yield s.finish("𨶬", "門の中に畫", door(s), s.part("畫", 27045, 191, 20, 785, 546))
    yield s.finish("𨶮", "門の中に壹", door(s), s.part("壹", 13975, 203, 11, 793, 563))
    yield s.finish(
        "𨶳",
        "門の中に示と見",
        door(s),
        s.cross(229, 447, 460, 0.4),
        s.cross(179, 474, 325, 0.43),
        s.upright(320, -26, 340, 48),
        s.upright(217, 36, 284, 47),
        s.upright(411, 58, 293, 43),
        s.part("見", 37298, 465, 19, 788, 523),
    )
    yield s.finish(
        "𨶼",
        "亠と二点、凵の下に閤",
        bar(s, 84, 727, 929, 833),
        s.part("丷", 9587, 291, 582, 749, 721),
        pit(s, 112, 889, 707, 559),
        s.part("閤", 42748, 106, -79, 922, 545),
    )
    yield s.finish(
        "𨶾",
        "門の中に折れの下に口と夂、土",
        door(s),
        s.bend(212, 669, 375, 518, 50),
        solid(235, 395, 704, 419),
        s.post(210, 284, 446, 47),
        s.stroke("㇆", 319, 90, 803, 376),
        mouth(s, 255, 150, 625, 365),
        late(s, 317, 317, 211, 578),
        ink(s.part("土", 13234, 205, 18, 762, 186), 4, 4),
    )
    yield s.finish("𨷁", "門の中に堯", door(s), s.part("堯", 13636, 194, 17, 784, 565))
    yield s.finish("𨷂", "門の中に報", door(s), s.part("報", 13640, 202, 9, 778, 544))
    yield s.finish(
        "𨷅",
        "門の中に里の変形と儿、土",
        door(s),
        s.part("黑", 46944, 220, 213, 754, 526, keep=(0, 1, 6, 7, 8)),
        *parted(s, 198, 146, 765, 238),
        ink(s.part("土", 13234, 213, 23, 760, 143), 4, 3),
    )
    yield s.finish("𨷆", "門の中に䪞", door(s), s.part("䪞", 8668, 193, 20, 794, 550))
    yield s.finish("𨷒", "門の内に二つの豕と山", door(s), *hilt(s))
    yield s.finish("𨷔", "門の中に熏", door(s), s.part("熏", 25287, 192, 18, 786, 558))
    yield s.finish("𨷕", "門の中に毁", door(s), s.part("毁", 22724, 191, 29, 794, 518))
    yield s.finish("𨷙", "門の中に塾", door(s), s.part("塾", 13763, 191, 29, 792, 541))
    yield s.finish("𨷤", "門の中に瞏", door(s), s.part("瞏", 27998, 197, 16, 779, 551))
    yield s.finish(
        "𨷥",
        "門の中に失が三つ",
        door(s),
        *pack(s, 190, 285, 798, 534),
        *pack(s, 193, -39, 494, 294),
        *pack(s, 510, 17, 798, 312),
    )
    yield s.finish("𨷩", "門の中に頭", door(s), s.part("頭", 43923, 189, 21, 799, 521))
    yield s.finish(
        "𨷬",
        "門の中に人と爾",
        door(s),
        shelter(s, 364, 586, 197, 802),
        s.part("爾", 25662, 239, -8, 769, 424),
    )
    yield s.finish(
        "𨷮",
        "門を上に一つ、下に二つ",
        walls(s, 161, 391, 863, 832),
        *[walls(s, x, -71, x + 418, 388) for x in (57, 536)],
    )
    yield s.finish("𨷰", "門の中に霝", door(s), s.part("霝", 43400, 193, 12, 792, 532))
    yield s.finish(
        "𨷸", "門の中に夕と糸を持つ䌛", door(s), s.part("䌛", 6601, 188, 11, 797, 534)
    )
    yield s.finish("𨷽", "門の中に鹽", door(s), s.part("鹽", 46711, 196, 25, 792, 527))
    yield s.finish(
        "𨷾",
        "門を二つずつ二段に配置",
        *[walls(s, x, y, x + 420, y + 430) for x in (51, 530) for y in (-76, 401)],
    )
    yield s.finish(
        "𨸞",
        "こざとに横と幺",
        hill(s),
        s.cross(399, 957, 730, 0.68),
        thread(s, 376, -63, 965, 752),
    )
    yield s.finish(
        "𨹡",
        "こざとに又と九、下に土",
        hill(s, 362),
        again(s, 339, 443, 976, 847),
        ink(s.part("九", 9638, 354, 202, 912, 479), 5, 4),
        ink(s.part("土", 13234, 330, -47, 955, 260), 4, 4),
    )
    yield s.finish(
        "𨺅",
        "三つの口を縦につないだ阜の上部を左右反転して並べる",
        stack(s, 79, -65, 457, 821),
        plain(s, 546, -65, 929, 821),
    )
    yield s.finish(
        "𨺘",
        "こざとに廴と撇、縦二つの右に横",
        hill(s, 342),
        *raised(s),
        s.cross(539, 914, 575, 0.42),
    )
    yield s.finish(
        "𨺪", "こざとに下を凵とした垂", hill(s), *low_hanging(s, 341, -74, 959, 838)
    )
    yield s.finish(
        "𨺫",
        "臾の下に三つの口を縦につないだ部分",
        ink(s.part("臾", 33189, 42, 407, 964, 832), 5, 5),
        s.part("𨸏", 61341, 193, -75, 815, 505),
    )
    yield s.finish("𨺭", "こざとに四つの払いと千と凵", hill(s), *outside(s))
    yield s.finish(
        "𨺿",
        "こざとに耳と女",
        hill(s, 358),
        s.part("耳", 32218, 362, 326, 959, 787),
        ink(s.part("女", 14180, 360, -79, 953, 337), 6, 4),
    )


def raised(s):
    p, q = s.glyph("延", 17140)
    return fit([p[:9] + p[15:], q], 300, -67, 960, 821)
