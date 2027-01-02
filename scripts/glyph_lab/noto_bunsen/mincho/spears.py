"""Spears, arrows, and stone."""

from .alternates import END, curve, line
from .bends import flick
from .brine import salt_boxes
from .crossed_hands import mu
from .crosses import plus
from .effort import horn
from .farms import plot
from .filaments import thread
from .first_strokes import twins_part
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import pit
from .platters import eye, intersect, side, surround
from .rails import case
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap, ground
from .sprouts import mountain, shelter
from .squares import box
from .strides import veil
from .sunshine import sun


def round_foot(s):
    bar, p = ink(s.part("辰", 40038, 312, -75, 970, 347), 1, 1)
    return [bar, p[:31] + [line(450, 345), line(391, 345), END]]


def draw(original):
    s = Drawing(original)
    yield from ends(s)
    yield from spears(s)
    yield from woodlands(s)
    yield from arrows(s)
    yield from centre(s)
    yield from twins(s)
    yield from first(s)
    yield from thick(s)
    yield from woodcut(s)
    yield from corners(s)
    yield from piles(s)
    yield from upper(s)
    yield from last(s)


def ends(s):
    yield s.finish(
        "𥍕",
        "目と光で霄を囲む",
        eye(s, 72, 512, 448, 819),
        s.part("霄", 43337, 456, 38, 975, 827),
        s.upright(222, 184, 502),
        drop(s, 71, 267, 165, 419),
        ink(s.stroke("㇒", 335, 267, 459, 435), 7, 5),
        s.cross(35, 482, 176, 0.43),
        ink(s.stroke("㇓", 48, -71, 208, 193), 6, 3),
        fit([wrap(s, 305, 189)], 307, -61, 970, 193),
    )
    yield s.finish(
        "𥍗",
        "目偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        side(s),
        *salt_boxes(s, 390, 954, 421, 838),
    )


def spear(s, r=455):
    return s.part("䂇", 5904, 36, -78, r, 815, keep=(0, 1))


def spears(s):
    yield s.finish(
        "𥎇",
        "矛偏、二本の横画を挟む二縦と日、亾",
        spear(s, 430),
        pit(s, 468, 938, 838, 631),
        solid(510, 731, 885, 760),
        sun(s, 293, 616, 486, 956),
        s.part("亾", 9783, 474, -73, 960, 267, keep=(0,)),
        people(s, 566, 6, 915, 274),
    )
    yield s.finish(
        "𥎚",
        "矛に廿と口、人と土",
        spear(s, 401),
        *grass(s, 390, 621, 970, 837),
        mouth(s, 468, 387, 919, 591),
        solid(633, 570, 690, 679),
        drop(s, 452, 288, 519, 355),
        ink(s.stroke("㇒", 852, 286, 946, 366), 6, 4),
        shelter(s, 161, 424, 364, 955),
        *plus(s, 464, 79, 900, 215, -19, 57),
        s.cross(389, 962, -39, 0.54),
    )
    yield s.finish(
        "𥎠",
        "矛偏、角の上部と蜀",
        spear(s, 389),
        horn_tip(s),
        s.part("蜀", 36000, 373, -77, 945, 651),
    )


def horn_tip(s):
    p = horn(s, 368, 511, 802, 837)[0]
    return (
        p[:6]
        + [
            curve((708, 686), (662, 635), (619, 608)),
            line(644, 603),
            curve((707, 638), (753, 672), (784, 706)),
        ]
        + p[9:]
    )


def woodlands(s):
    yield s.finish(
        "𥎢",
        "矛偏に木と冖、林と四点",
        spear(s, 354),
        ink(s.part("木", 20718, 377, 558, 956, 836), 3, 5),
        veil(s, 341, 381, 968, 559),
        s.part("林", 20875, 334, 160, 972, 462),
        s.part("灬", 24714, 358, -79, 951, 129),
    )


def arrow(s, r=397):
    return s.part("短", 28157, 33, -67, r, 836, keep=(5,))


def arrows(s):
    yield s.finish(
        "𥎨",
        "二つの横画の端に縦、下は矢",
        solid(111, 738, 725, 768),
        solid(100, 628, 710, 658),
        s.upright(683, 619, 845),
        s.part("矢", 28139, 54, -74, 962, 596),
    )
    yield s.finish(
        "𥎲",
        "左にコと矢、右に曲げと二つの縦",
        s.bend(85, 359, 638, 779),
        s.cross(44, 503, 622, 0.46),
        fit(arrow(s), 36, -78, 469, 591),
        fit([wrap(s, 561, 814)], 556, -58, 956, 808),
        s.upright(720, 410, 783),
        s.cross(569, 968, 397, 0.55),
    )
    yield s.finish(
        "𥏈",
        "風の外側の内に一と幺、下に矢",
        s.part("𠘨", 59511, 55, 306, 962, 805),
        s.cross(248, 705, 661, 0.41),
        thread(s, 275, 430, 733, 647),
        s.part("矢", 28139, 51, -76, 948, 397),
    )
    yield s.finish(
        "𥏟",
        "矢と小、冂の中に縦と左右の点",
        arrow(s),
        ink(s.part("小", 15709, 396, 506, 957, 830), 5, 4),
        box(s, 444, -38, 965, 479),
        s.upright(637, -80, 464, 53),
        ink(s.stroke("㇓", 532, 89, 605, 360), 12, 4),
        s.upright(755, 79, 361, 47),
    )


def centre(s):
    yield s.finish(
        "𥏰",
        "尹の下に土偏、矢、匕",
        s.part("尹", 15779, 48, 437, 968, 814),
        fit(ground(s), 47, -43, 320, 413),
        fit(arrow(s), 321, -77, 648, 466),
        ink(s.part("匕", 11567, 688, -58, 955, 439), 6, 4),
    )


def twins(s):
    for c, m in zip("𥏴𥏼𥏾", "廿白丘", strict=True):
        yield s.finish(
            c,
            "矢と亏の間を口と" + m,
            arrow(s, 357),
            mouth(s, 394, 383, 667, 805),
            *middle(s, m),
            s.cross(699, 936, 743, 0.5),
            ink(s.part("亏", 9704, 683, -70, 962, 637, keep=(1,)), 11, 3),
        )


def middle(s, m):
    if m == "白":
        return [s.part("白", 27572, 385, -55, 660, 391)]
    if m == "丘":
        return [s.part("丘", 9548, 344, -28, 671, 349)]
    return [pit(s, 397, 634, 336, -58), s.cross(353, 681, 181, 0.42)]


def stone(s, r=368):
    return s.part("砌", 28202, 27, -36, r, 803, keep=(0, 1))


def base(s, t=293):
    return s.part("岩", 15991, 49, -77, 961, t, keep=(1, 2))


def first(s):
    yield s.finish(
        "𥐖",
        "石の上の横画と口の間に一を加える",
        s.part("石", 28171),
        s.cross(296, 942, 559, 0.61),
    )
    yield s.finish(
        "𥐺",
        "石に一と幺",
        stone(s, 371),
        s.cross(410, 961, 728, 0.65),
        ink(s.part("幺", 16889, 392, -76, 966, 743), 5, 3),
    )
    yield s.finish(
        "𥑓",
        "石、右は凵に縦、下に払いと縦",
        stone(s, 335),
        pit(s, 405, 935, 757, 435),
        s.upright(621, -75, 838),
        s.part("川", 16653, 337, -73, 509, 391, keep=(0,)),
        s.upright(846, -67, 392),
    )
    yield s.finish(
        "𥑯",
        "石に冖、冂に曲げを通す",
        stone(s, 349),
        veil(s, 352, 508, 968, 734),
        box(s, 438, 112, 932, 485),
        wrap(s, 609, 801),
    )


def thick(s):
    yield s.finish(
        "𥒛",
        "石、右に斜めの横画を受ける縦と払い、下に一と厶",
        stone(s, 361),
        cap(s, 424, 913),
        s.post(450, 462, 744, 57, True),
        s.stroke("㇀", 382, 421, 735, 561),
        ink(s.stroke("㇏", 655, 441, 954, 767), 7, 4),
        s.cross(367, 958, 329, 0.58),
        ink(mu(s, 394, -73, 950, 346), 5, 3),
    )
    yield s.finish(
        "𥒩",
        "石、二縦の外に点と払い",
        stone(s, 335),
        s.part("丬", 9572, 363, -78, 621, 837),
        s.upright(728, -77, 839),
        ink(s.stroke("㇒", 779, 449, 937, 698), 9, 4),
        drop(s, 781, 147, 949, 385),
    )
    yield s.finish(
        "𥓓",
        "石偏に田と二つの縦、一つ目を払う",
        stone(s, 349),
        plot(s, 426, 363, 926, 819),
        *plus(s, 436, 161, 968, 340),
        ink(s.stroke("㇒", 349, 53, 547, 328), 8, 4),
    )


def woodcut(s):
    yield s.finish(
        "𥓨",
        "石と开、下に手",
        s.part("石", 28171, 47, 537, 967, 838),
        s.part("开", 17160, 58, 257, 964, 517),
        s.part("手", 18640, 49, -78, 963, 240),
    )
    yield s.finish(
        "𥔫",
        "石、右は未に二つの十と縦鉤",
        stone(s, 351),
        s.cross(371, 972, 689, 0.56),
        s.part("亅", 9693, 524, -79, 718, 839),
        *[
            q
            for x in (384, 736)
            for q in (s.upright(x + 58, 374, 636, 52), s.cross(x, x + 221, 501, 0.41))
        ],
        s.cross(345, 963, 295, 0.52),
        ink(s.stroke("㇒", 333, 13, 678, 316), 5, 5),
        ink(s.stroke("㇏", 691, 34, 961, 318), 5, 4),
    )


def corners(s):
    yield s.finish(
        "𥕇",
        "石と匚、内は山と口の中に交差",
        stone(s, 343),
        fit(case(s), 391, -77, 966, 818),
        fit(mountain(s), 531, 522, 900, 711),
        mouth(s, 527, 94, 916, 482),
        ink(intersect(s, 604, 173, 801, 402), 5, 3),
    )
    yield s.finish(
        "𥕈",
        "石と二点の辶、中は𠂆と歹",
        stone(s, 329),
        s.part("辶", 40053, 297, -77, 967, 805),
        s.part("𠂆", 59411, 540, 98, 963, 830),
        ink(s.part("歹", 22610, 649, 120, 958, 655), 6, 4),
    )


def piles(s):
    yield s.finish(
        "𥕙",
        "石に点、右に生、下にも石",
        s.part("石", 28171, 51, 376, 470, 804),
        ink(drop(s, 347, 595, 476, 672), 5, 4),
        s.part("生", 26931, 480, 368, 962, 830),
        base(s, 328),
    )
    yield s.finish(
        "𥖌",
        "石、上は払いと縦を挟む四人、下に二本の横画",
        stone(s, 340),
        cap(s, 362, 940),
        solid(625, -27, 684, 761),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 236, y + 219), 4, 3)
            for x in (366, 716)
            for y in (212, 462)
        ],
        s.cross(363, 975, 127, 0.54),
        s.cross(343, 970, -39, 0.55),
    )
    yield s.finish(
        "𥗶",
        "香と鬼の下に石",
        s.part("香", 44613, 46, 552, 489, 831, keep=(0,)),
        sun(s, 353, 541, 127, 434),
        s.part("鬼", 45410, 495, 354, 970, 839),
        base(s, 327),
    )


def upper(s):
    yield s.finish(
        "𥖷",
        "石の右に角の上と厂の中に比と吉",
        stone(s, 336),
        horn(s, 341, 578, 751, 838),
        s.part("厂", 11750, 347, -70, 974, 720),
        s.part("比", 22767, 528, 375, 951, 602),
        s.part("吉", 11944, 502, -76, 957, 347),
    )
    yield s.finish(
        "𥗸",
        "石偏の右上は両側に𦥑。中央に短い払いと、冂に細長い交差。下に辰",
        stone(s, 282),
        *[
            ink(fit([p], x, 333, x + 130, 804), 5, 1)
            for x, p in zip((324, 813), s.glyph("𦥑", 60853), strict=True)
        ],
        surround(s, 328, 755, 476, 802),
        ink(intersect(s, 560, 395, 710, 642), 6, 3),
        ink(fit([flick(s, 662, 738)], 585, 688, 701, 838), 5, 1),
        s.cross(319, 972, 329, 0.35),
        round_foot(s),
    )


def last(s):
    yield s.finish(
        "𥘾",
        "大の左右下に一対の点と払い、下に示",
        s.part("奈", 14099, 44, 416, 960, 834, keep=(4,)),
        drop(s, 105, 506, 230, 642),
        ink(s.stroke("㇒", 785, 539, 911, 656), 7, 5),
        s.cross(326, 676, 405, 0.48),
        s.part("示", 28686, 81, -79, 920, 349, keep=(1, 2, 3)),
    )
