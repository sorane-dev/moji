"""Wool, vapors, wells, and the first water enclosures."""

from .alternates import curve, line, remap, shift, start, window
from .bends import flick
from .chives import joined
from .crossed_hands import again
from .crosses import upper
from .felt import rug
from .forests import crosses
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .singles import Drawing, ink
from .soils import cap
from .strides import veil
from .sunshine import legs, sun


def draw(original):
    s = Drawing(original)
    yield from wool(s)
    yield from gases(s)
    yield from clouds(s)
    yield from water(s)
    yield from ice(s)
    yield from sides(s)
    yield from creeks(s)
    yield from grooves(s)
    yield from boxes(s)
    yield from last(s)


def wool(s):
    yield s.finish(
        "𣰡",
        "囧を二つ並べて下に毛",
        *[s.part("囧", 13142, x, 374, x + 405, 813) for x in (78, 517)],
        s.part("毫", 22805, 72, -60, 931, 374, keep=(4,)),
    )
    yield s.finish(
        "𣰩",
        "毛、巛の下を木に重ねて両側に短い横",
        rug(s, -22),
        ink(s.part("巛", 16651, 419, 609, 925, 834), 6, 5),
        lower_tree(s),
        s.post(446, 375, 550, 52, True),
        s.bend(738, 854, 375, 549, 53),
        *[s.cross(452, 595, y, 0.31) for y in (393, 464)],
        *[solid(717, y, 882, y + 29) for y in (393, 464)],
    )
    yield s.finish(
        "𣰷",
        "毛と韱。韭の二本の縦画を戈の横画につなぐ",
        rug(s, -22),
        fit(joined(s), 400, 89, 953, 827),
    )
    yield s.finish("𣱀", "毛と羅", rug(s, -24), s.part("羅", 31856, 422, 85, 947, 809))


def lower_tree(s):
    p = s.part("森", 21412, 387, 72, 952, 411, keep=(2,))[0]
    p[0] = start(635, 596)
    p[1] = line(635, 318)
    p[7] = curve((489, 131), (574, 195), (635, 257))
    p[8] = line(635, 72)
    p[22:24] = shift(p[22:24], 0, 185)
    return p


def gases(s):
    yield s.finish(
        "𣱒",
        "氐、己と囲いの下に土",
        s.part("氐", 22869, 45, -63, 469, 834),
        s.part("己", 16684, 475, 554, 966, 807),
        s.part("囗", 13116, 503, 184, 936, 517),
        *crosses(s, 592, 235, 823, 463),
        s.part("土", 13234, 483, -37, 958, 201),
    )
    yield s.finish(
        "𣱕",
        "气と刀",
        s.part("气", 22880, 51, -74, 967, 841),
        s.part("刀", 11138, 68, -78, 647, 360),
    )
    yield s.finish(
        "𣱩",
        "气の下に米と日",
        s.part("氣", 22901, 44, -77, 965, 836, keep=(0, 3, 4)),
        rice(s),
        sun(s, -71, 204, 186, 623),
    )


def rice(s):
    a, b, p = s.part("米", 30372, 76, 156, 723, 465)
    p[8] = line(370, 221)
    p[9] = line(383, 221)
    p[10] = curve((404, 221), (427, 228), (427, 234))
    return [*ink(a, 4, 3), *ink(b, 4, 3), p]


def clouds(s):
    yield s.finish(
        "𣱪",
        "气の下を乙とし、票を包む",
        s.part("气", 22880, 48, 510, 498, 837, keep=(0, 1)),
        turn(s),
        s.part("票", 28775, 515, 124, 935, 814),
    )
    yield s.finish(
        "𣱯",
        "氣の折れと米を左に置き、票の下まで払う",
        wide(s),
        s.part("票", 28775, 554, 126, 965, 811),
    )


def turn(s):
    p = s.part("乙", 9633, 89, -59, 962, 545)[0]
    p[:3] = [start(407, 506), line(108, 506), line(119, 477)]
    p[3:5] = [
        line(367, 477),
        curve((262, 346), (64, 113), (64, 39)),
        curve((64, -47), (135, -59), (417, -59)),
    ]
    p[15:-1] = [
        curve((216, 139), (329, 322), (444, 448)),
        line(487, 471),
        line(427, 545),
    ]
    p[9:11] = shift(p[9:11], 10, -53)
    return p


def wide(s):
    a, b, c, p, q, d = s.part("氣", 22901, 41, -73, 486, 835)
    p[3:11] = [
        curve((385, 80), (501, -42), (867, -68)),
        curve((950, -74), (989, -56), (958, -15)),
        line(960, 95),
        line(948, 95),
        line(910, 0),
        curve((652, 21), (436, 40), p[10][1][-1]),
    ]
    return [a, b, c, p, q, d]


def river(s, r=309):
    return s.part("漢", 24112, 32, -78, r, 832, keep=(0, 1, 2))


def water(s):
    yield s.finish(
        "𣲁",
        "氵と卜、下に乙",
        river(s, 346),
        *upper(s, 573, 526, 917, 838),
        s.part("乙", 9633, 345, -48, 968, 595),
    )
    yield s.finish(
        "𣲊",
        "卜、下に気の折れと水",
        *upper(s, 398, 564, 916, 835),
        s.part("气", 22880, 72, -74, 964, 652, keep=(2,)),
        s.part("水", 22927, 48, -68, 642, 536),
    )
    yield s.finish(
        "𣲔",
        "氵に大と一",
        river(s, 319),
        s.part("大", 14054, 343, 43, 964, 831),
        s.cross(385, 892, -26, 0.51),
    )
    yield s.finish(
        "𣲜", "井の内側に水", well(s), s.part("水", 22927, 359, 238, 668, 588)
    )


def well(s):
    p, _h = s.glyph("井", 9713)
    p[2:5] = [line(255, 641), line(255, 386), line(250, 197)]
    p[5:8] = [line(44, 197), line(53, 168), line(248, 168)]
    p[8:12] = [
        curve((226, 68), (162, 4), (72, -68)),
        line(83, -79),
        curve((203, -18), (286, 50), (312, 168)),
        line(709, 168),
    ]
    p[12:16] = shift(p[12:16], 81, 0)
    p[15:21] = [
        line(776, 168),
        line(939, 168),
        curve((954, 168), (962, 173), (966, 184)),
        line(876, 242),
        line(824, 197),
        line(776, 197),
    ]
    p[21] = line(776, 641)
    p[22:26] = shift(p[22:26], 0, 62)
    p[26:31] = shift(p[26:31], 81, 0)
    p[26] = line(776, 671)
    p[30] = line(709, 671)
    p[31:36] = shift(p[31:36], -56, 0)
    p[31] = line(321, 671)
    p[35] = line(255, 671)
    p[0] = start(77, 671)
    p[1] = line(86, 641)
    return [p, window(321, 197, 709, 641)]


def ice(s):
    yield s.finish(
        "𣲿",
        "氵に向を添え、中を又の左払いと点にする",
        river(s, 333),
        s.part("向", 11953, 370, -78, 945, 839, keep=(0,)),
        s.stroke("㇇", 466, 83, 798, 536),
        drop(s, 511, 114, 812, 434),
    )
    yield s.finish(
        "𣳋",
        "氵、正の左右の縦を下ろす",
        river(s, 299),
        s.cross(322, 977, 749, 0.56),
        s.upright(414, 221, 677, 59),
        solid(438, 283, 705, 312),
        solid(640, 21, 703, 769),
        solid(351, 13, 851, 42),
        s.upright(825, -78, 454),
    )
    yield s.finish(
        "𣳞",
        "氵と冖の下に几、横を通す",
        river(s, 316),
        veil(s, 336, 604, 968, 799),
        s.part("几", 11093, 320, -76, 966, 567),
        s.cross(320, 951, 253, 0.5),
    )
    yield s.finish(
        "𣳴",
        "氵と止に払いと横画",
        river(s, 319),
        cap(s, 349, 883),
        s.cross(343, 956, 570, 0.53),
        join_cap(s),
    )


def join_cap(s):
    p = s.part("止", 22572, 324, -44, 959, 732)[0]
    p[13:16] = [line(691, 768), line(633, 761)]
    return p


def sides(s):
    yield s.finish(
        "𣴁",
        "氵、冂の上に払い、下に横と儿",
        river(s, 312),
        flick(s, 542, 710),
        s.post(377, 332, 756, 60, True),
        s.bend(405, 818, 328, 747),
        s.part("充", 10847, 274, -78, 960, 404, keep=(0, 1)),
        solid(396, 362, 538, 390),
        solid(704, 362, 845, 390),
        s.cross(292, 957, 197, 0.54),
    )
    yield s.finish(
        "𣴧",
        "氵に二本の十、提と乚",
        river(s, 304),
        s.upright(395, 194, 754),
        s.cross(322, 548, 519, 0.45),
        s.stroke("㇀", 287, 140, 568, 253),
        short_hook(s),
        s.upright(778, 196, 745),
        s.cross(691, 958, 531, 0.44),
        s.cross(697, 966, 181, 0.43),
    )
    yield s.finish(
        "𣴩",
        "氵、宀の下に丏",
        river(s, 316),
        veil(s, 325, 605, 974, 774),
        s.upright(608, 695, 836),
        partial(s),
    )


def partial(s):
    p, _ = s.part("丏", 9530, 354, -74, 952, 600)
    p[12:13] = [
        line(799, 177),
        curve((812, 177), (817, 183), (819, 191)),
        line(763, 253),
        line(732, 204),
        line(683, 204),
        line(683, 359),
        line(869, 359),
        curve((867, 302), (864, 250), (859, 177)),
    ]
    return p


def short_hook(s):
    p = s.stroke("㇟", 601, -55, 956, 829)
    return remap(p, lambda x, y: (x, round(y * 0.52) if x > 820 and y > 0 else y))


def creeks(s):
    yield s.finish(
        "𣴪",
        "氵、田と十、左に短い縦画",
        river(s, 315),
        extended(s),
        s.cross(323, 957, 126, 0.51),
        s.upright(393, 134, 275, 56),
    )
    yield s.finish(
        "𣴮",
        "氵の横を戈に通し左に二横と縦",
        river(s, 308),
        halberd(s),
        s.upright(474, 399, 821, 57),
        *[s.cross(359, 660, y, 0.46) for y in (531, 674)],
    )
    yield s.finish(
        "𣵬",
        "氵と外の折れ、内側に二つの折れ",
        river(s, 328),
        s.bend(330, 802, 399, 813),
        s.bend(407, 664, 483, 676, 55),
        solid(417, 502, 698, 529),
        s.post(368, -76, 463, 59, True),
        solid(397, 409, 849, 437),
        s.cross(397, 942, -15, 0.52),
        s.post(516, 59, 318, 56, True),
        *[s.cross(538, 808, y, 0.44) for y in (275, 127)],
    )


def extended(s):
    ps = s.part("甲", 26959, 388, 82, 890, 807)
    ps[1][6:9] = shift(ps[1][6:9], 0, -160)
    return ps


def halberd(s):
    d, p = s.part("戈", 18525, 348, -77, 964, 838)
    p[3:16] = remap(
        p[3:16],
        lambda x, y: (x + 126 if 517 < x < 652 else x, y - (95 if y < 700 else 0)),
    )
    d = shift(d, 103, -48)
    p[:3] = [start(963, 346), line(875, 390), curve((857, 329), (829, 262), (776, 206))]
    p[3] = curve((757, 276), (749, 356), (741, 448))
    p[16] = curve((709, 317), (722, 238), (740, 162))
    p[17] = curve((661, 78), (552, 4), (390, -60))
    p[18] = line(400, -74)
    p[19] = curve((551, -32), (665, 33), (758, 120))
    p[20] = curve((795, 77), (837, 17), (883, -33))
    p[27] = curve((852, 63), (829, 110), (793, 158))
    p[28] = curve((865, 225), (900, 284), (934, 337))
    p[29] = curve((950, 333), (959, 337), (963, 346))
    return [d, p]


def grooves(s):
    yield s.finish(
        "𣶒",
        "片と爿の間に横、左右の縦は内寄りで止める",
        s.part("川", 16653, 46, -77, 221, 832, keep=(0,)),
        s.upright(775, -78, 837),
        *[s.upright(x, 512, 807, 58) for x in (342, 583)],
        solid(163, 570, 392, 598),
        solid(613, 570, 820, 598),
        solid(157, 415, 820, 444),
        s.bend(151, 337, -54, 288),
        s.post(590, -57, 297, 59, True),
        solid(607, 260, 806, 289),
    )
    yield s.finish(
        "𣶔",
        "氵と戈、内側を又と二縦に変える",
        river(s, 318),
        s.part("戎", 18534, 318, -79, 966, 834, keep=(0, 1)),
        again(s, 311, 249, 609, 531),
        s.part("川", 16653, 312, -76, 450, 221, keep=(0,)),
        s.post(472, -26, 223, 56, True),
    )


def spread(s):
    l, r = fit(legs(s), 287, 223, 964, 503)
    l[0] = start(599, 503)
    l[1] = curve((582, 383), (455, 294), (280, 241))
    l[2] = line(286, 224)
    l[3] = curve((473, 267), (630, 360), (658, 503))
    r[0] = start(633, 503)
    r[1] = curve((676, 382), (781, 291), (902, 231))
    r[2] = curve((908, 261), (930, 282), (959, 287))
    r[3] = line(961, 297)
    r[4] = curve((827, 329), (710, 403), (653, 503))
    return [l, r]


def boxes(s):
    yield s.finish(
        "𣶡",
        "氵と囗、歺を中に入れる",
        river(s, 310),
        s.part("囗", 13116, 349, -71, 947, 812),
        s.part("歺", 22611, 434, 93, 827, 705),
    )
    yield s.finish(
        "𣶤",
        "氵、共に縦、下に口",
        river(s, 306),
        s.post(389, 485, 743, 56, True),
        s.bend(433, 822, 476, 718),
        s.cross(330, 976, 483, 0.49),
        s.upright(600, 460, 840),
        *spread(s),
        mouth(s, 416, -76, 846, 263),
    )
    yield s.finish(
        "𣷢",
        "氵、口と折れ、下に月",
        river(s, 327),
        mouth(s, 514, 577, 880, 829),
        s.post(378, 452, 786, 58, True),
        s.cross(408, 958, 460, 0.52),
        s.part("肙", 32426, 419, -79, 908, 407, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𣷤",
        "氵、冂の左に折れ、下を日とする",
        river(s, 323),
        s.post(396, 419, 790, 58, True),
        s.bend(421, 830, 416, 796),
        s.bend(434, 665, 472, 656, 56),
        solid(436, 500, 685, 525),
        sun(s, -78, 369, 410, 898),
    )


def brush(s):
    return ink(
        [
            remap(p, lambda x, y: (x, round(254 + (y - 106) * 0.79) if y >= 106 else y))
            for p in s.part("聿", 32380, 320, -77, 977, 835)
        ],
        5,
        3,
    )


def last(s):
    yield s.finish(
        "𣷼",
        "氵に車と厶",
        river(s, 314),
        s.part("車", 39684, 329, 223, 970, 838),
        ink(s.part("厶", 11826, 388, -72, 931, 235), 4, 6),
    )
    yield s.finish(
        "𣸁",
        "氵に横画五本の聿。縦画の左下に三本の払い",
        river(s, 305),
        brush(s),
        *[ink(s.stroke("㇒", 309, y, 578, y + 105), 10, 10) for y in (-65, 30, 131)],
    )
