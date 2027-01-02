"""Fire, coals, dotted tails, and sloping halberds."""

from .alternates import END, curve, line, remap, shift, start
from .bowstrings import bar_hook, grip
from .chambers import paired
from .crossed_hands import again
from .effort import horn
from .filaments import thread
from .forests import work
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import knife, pit
from .prods import knock
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .sunshine import sun
from .yawns import stop


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from heat(s)
    yield from dots(s)
    yield from left(s)
    yield from flares(s)
    yield from sides(s)
    yield from bamboo(s)
    yield from rings(s)
    yield from last(s)


def flame(s, r=400):
    return s.part("炉", 24772, 31, -75, r, 828, keep=(1, 4))


def coal(s, x=53, b=-77, r=951, t=262):
    return ink(s.part("火", 24711, x, b, r, t), 3, 6)


def first(s):
    yield s.finish(
        "𤆙",
        "冂に横鉤、内側を火にする",
        s.post(198, 537, 794, 65, True),
        s.bend(242, 692, 528, 795, 65),
        long_hook(s),
        embers(s, 93, 12, 650, 473),
    )
    yield s.finish(
        "𤇛",
        "火、冖に几、横を通す",
        flame(s, 353),
        veil(s, 383, 596, 953, 802),
        s.part("几", 11093, 316, -74, 966, 571),
        s.cross(346, 958, 275, 0.54),
    )
    yield s.finish(
        "𤇟",
        "一と払いと点、左の縦と鉤の下に灬",
        s.cross(97, 904, 724, 0.74),
        s.stroke("㇓", 314, 389, 562, 750),
        drop(s, 502, 402, 826, 600),
        s.upright(179, 185, 680, 64),
        s.cross(215, 950, 330, 0.56),
        *embers_hook(s, False),
    )
    yield s.finish(
        "𤈩",
        "羊の縦を止め、左払いと火",
        sheep(s),
        ink(s.stroke("㇓", 52, -71, 349, 433), 4, 4),
        coal(s, 288, -79, 968, 397),
    )


def long_hook(s):
    p = s.stroke("㇆", 67, -79, 955, 603)
    p[3:6] = [
        line(809, 539),
        curve((807, 276), (797, 86), (767, 23)),
        curve((757, 8), (746, 4), (729, 4)),
    ]
    p[6:8] = [line(621, 20), line(616, 3)]
    p[8] = curve((673, -9), (688, -28), (696, -64))
    p[9] = line(699, -79)
    p[10] = curve((847, -75), (863, 32), (873, 529))
    p[11] = line(874, 529)
    return p


def sheep(s):
    a, p = s.glyph("羊", 31866)
    a, p = fit([a, p[:6] + p[11:]], 62, 412, 964, 839)
    return [shift(a, 0, 21), p]


def embers(s, x, b, r, t):
    a, b, p = s.part("㷉", 5144, x, b, r, t, keep=(3, 4, 8))
    return [shift(a, 10, 9), b, p]


def heat(s):
    yield s.finish(
        "𤈯",
        "火の右は左払いの下に二つの人、乇の終筆を曲げる",
        flame(s, 375),
        cap(s, 377, 881),
        *[people(s, x, 365, x + 237, 681) for x in (366, 704)],
        s.cross(326, 959, 285, 0.56),
        curve_leg(s),
    )
    yield s.finish(
        "𤈰",
        "火、払いに二つの人、縦と横鉤",
        flame(s, 368),
        cap(s, 376, 889),
        *[people(s, x, 450, x + 240, 693) for x in (337, 699)],
        s.cross(330, 951, 392, 0.56),
        s.upright(595, 202, 784),
        ink(fit([bar_hook(s)], 628, -76, 949, 313), 3, 4),
    )
    yield s.finish(
        "𤉑",
        "火、囘を上下の横画で挟む",
        flame(s, 361),
        s.cross(365, 941, 753, 0.56),
        s.post(409, 32, 694, 57, True),
        s.bend(440, 814, 31, 695, 58),
        s.part("巳", 16686, 521, 109, 780, 576),
        s.cross(352, 960, -37, 0.55),
    )


def curve_leg(s):
    p = s.stroke("㇟", 602, -57, 958, 770)
    p[7:9] = shift(p[7:9], 0, -75)
    return p


def embers_hook(s, slash=True):
    a, b, c, d, p = s.glyph("焉", 25010)
    p = [start(205, 243), line(214, 215)] + p[8:20] + [END]
    if slash:
        p[0] = start(239, 243)
        p[1] = line(247, 215)
        return [a, b, c, d, p, ink(s.stroke("㇒", 64, 135, 398, 394), 7, 3)]
    return [a, b, c, d, p]


def dots(s):
    yield s.finish(
        "𤉡",
        "凹の下に左払い、横鉤と四点",
        s.part("凹", 11125, 154, 384, 863, 811),
        *embers_hook(s),
    )
    yield s.finish(
        "𤉢",
        "⺈と二つの口の下に払い、鉤と四点",
        tip(s),
        mouth(s, 206, 373, 881, 628),
        solid(501, 403, 563, 612),
        *embers_hook(s),
    )
    yield s.finish(
        "𤉫",
        "火、戈の中に天",
        flame(s, 349),
        spear(s, 347),
        s.cross(360, 605, 428, 0.39),
        s.cross(313, 646, 249, 0.41),
        fork(s),
    )


def tip(s):
    p = horn(s, 62, 433, 691, 839)[0]
    p[6:8] = [curve((557, 632), (511, 615), (495, 593)), line(549, 590)]
    return p


def spear(s, x):
    d, p = s.part("戈", 18525, 338, -78, 967, 838)
    p[0:4] = [
        start(947, 441),
        line(865, 477),
        curve((841, 388), (814, 309), (772, 231)),
        curve((750, 314), (731, 421), (721, 532)),
    ]
    p[4:8] = [
        line(941, 532),
        curve((956, 532), (964, 536), (968, 548)),
        line(907, 609),
        line(868, 562),
    ]
    p[8:16] = [
        line(718, 562),
        curve((710, 644), (706, 725), (706, 797)),
        curve((725, 802), (733, 811), (734, 825)),
        line(638, 838),
        line(656, 562),
        line(x, 562),
        line(x + 9, 532),
        line(660, 532),
    ]
    p[16] = curve((674, 387), (696, 276), (735, 176))
    p[17] = curve((655, 61), (570, -16), (440, -61))
    p[18] = line(451, -76)
    p[19] = curve((581, -37), (673, 23), (757, 130))
    p[20] = curve((795, 56), (839, -8), (892, -46))
    p[21] = curve((934, -76), (984, -78), (962, -42))
    p[27:30] = [
        curve((831, 83), (813, 133), (793, 181)),
        curve((844, 247), (884, 333), (918, 433)),
        curve((931, 430), (943, 435), (947, 441)),
    ]
    return [shift(d, 96, -4), p]


def fork(s):
    p = s.part("㷉", 5144, 312, 12, 604, 457, keep=(8,))[0]
    return ink(p, 4, 2)


def left(s):
    yield s.finish(
        "𤉯", "⺈と冂、内に二つの人、下に火", *fish(s, False), coal(s, t=215)
    )
    yield s.finish(
        "𤉺",
        "左を交差と厂と火、右に攵",
        *mark(s),
        s.part("厂", 11750, 64, -73, 604, 535),
        embers(s, 200, -50, 590, 392),
        knock(s, 562),
    )
    yield s.finish(
        "𤊚",
        "火、上に爫、下を几と二横にする",
        flame(s, 347),
        s.part("爫", 25632, 377, 558, 965, 839),
        s.part("几", 11093, 314, -78, 954, 531),
        *[s.cross(329, 954, y, 0.52) for y in (193, 332)],
    )
    yield s.finish(
        "𤋅",
        "左の払いと折れた縦長の囲い、巳の下に火",
        s.part("熈", 25271, 48, 268, 199, 814, keep=(0,)),
        s.post(263, 233, 798, 56, True),
        s.bend(286, 396, 595, 794, 56),
        solid(277, 594, 455, 623),
        s.bend(279, 457, 406, 624, 55),
        solid(283, 420, 487, 449),
        s.bend(283, 519, 249, 450, 55),
        solid(281, 269, 540, 297),
        s.part("巳", 16686, 640, 281, 959, 798),
        coal(s, t=231),
    )


def mark(s):
    return [s.stroke("㇇", 68, 554, 527, 816), drop(s, 92, 551, 525, 704)]


def castle(s):
    d, p = s.part("戌", 18530, 35, -78, 968, 836, keep=(1, 2))
    p[6] = line(559, 594)
    p[7] = curve((577, 431), (610, 305), (657, 202))
    p[8] = curve((597, 89), (524, -6), (414, -62))
    p[9] = line(426, -76)
    p[10] = curve((553, -37), (622, 53), (681, 147))
    p[11] = curve((731, 78), (763, 30), (827, -22))
    p[18:19] = [curve((806, 94), (765, 152), (728, 208))]
    p[19:23] = shift(p[19:23], 35, 0)
    p[23] = curve((668, 382), (646, 461), (624, 594))
    p[28:33] = shift(p[28:33], 31, 0)
    return [d, p]


def flares(s):
    yield s.finish(
        "𤋆",
        "戊の内側に火を二つ重ねる",
        castle(s),
        *[embers(s, 224, y, 518, y + 253) for y in (2, 306)],
    )
    yield s.finish("𤋳", "⺈、囲いに二つの人、下に火", *fish(s, True), coal(s, t=184))
    yield s.finish(
        "𤌎",
        "二の下を門にし内側に火",
        s.cross(83, 930, 756, 0.58),
        s.cross(152, 866, 639, 0.64),
        s.part("門", 42696, 127, -77, 936, 598),
        embers(s, 249, 1, 693, 275),
    )
    yield s.finish(
        "𤌑",
        "𦥑と幺、下を一と火にする",
        *grip(s, 112, 900, 322, 829),
        thread(s, 338, 394, 647, 840),
        s.cross(42, 950, 312, 0.62),
        coal(s, t=246),
    )


def fish(s, closed):
    p = horn(s, 68, 443, 694, 842)[0]
    p[6:8] = [curve((551, 647), (529, 631), (506, 620)), line(557, 619)]
    body = fish_box(s, closed)
    return [p, body, *[people(s, 316, y, 740, y + 136) for y in (297, 454)]]


def fish_box(s, closed):
    p = s.post(194, 214, 602, 61, False)
    q = s.bend(226, 804, 212, 649, 58)
    return [p, q] + ([solid(227, 246, 828, 275)] if closed else [])


def sides(s):
    yield s.finish(
        "𤌛",
        "火の右は横画四本の聿に、中央の縦画を挟んで二つの刀",
        flame(s, 302),
        *brush_top(s),
        *[ink(s.part("刀", 11138, x, -72, x + 264, 255), 10, 4) for x in (294, 694)],
    )
    yield s.finish(
        "𤌻",
        "火、中に横一つ、二つの口を重ねる",
        coal(s, 53, 567, 952, 837),
        mouth(s, 168, 296, 834, 559),
        solid(466, 144, 527, 625),
        mouth(s, 176, 132, 832, 294),
        mouth(s, 124, -68, 898, 98),
    )
    yield s.finish(
        "𤍍",
        "亠の下を四つの縦と二組の廿、四点",
        s.part("衰", 36671, 101, 669, 897, 842, keep=(0,)),
        *[s.upright(x, 174, 622, 62) for x in (151, 344, 566, 769)],
        s.cross(68, 936, 442, 0.62),
        solid(180, 209, 367, 239),
        solid(584, 209, 801, 239),
        s.part("灬", 24714, 85, -72, 938, 145),
    )


def brush_top(s):
    p, *h = s.part("聿", 32380, 322, -77, 972, 835)
    # The bottom horizontal in 聿 is replaced by the tops of the two 刀.
    p = p[:17] + p[21:24] + p[30:]
    return ink(
        [
            remap(q, lambda x, y: (x, round(319 + (y - 259) * 0.89) if y > 205 else y))
            for q in [p, *h]
        ],
        5,
        1,
    )


def bamboo(s):
    yield s.finish(
        "𤎗",
        "二つの十、厂と句の下に四点",
        *paired(s, 69, 932, 649, 841),
        s.part("厂", 11750, 55, 147, 942, 635),
        s.part("句", 11900, 227, 168, 926, 526),
        s.part("灬", 24714, 108, -75, 938, 142),
    )
    yield s.finish(
        "𤎚",
        "山と丷の上に大、下を日と火にする",
        s.part("山", 15875, 146, 603, 847, 819),
        drop(s, 92, 456, 230, 553),
        ink(s.stroke("㇒", 845, 485, 945, 547), 7, 5),
        shelter(s, 346, 651),
        sun(s, 207, 404, 237, 796),
        coal(s, t=186),
    )
    yield s.finish(
        "𤎞",
        "火に巛、冂の中に人、下に用と鉤",
        flame(s, 349),
        ink(s.part("巛", 16651, 375, 683, 903, 832), 6, 5),
        s.post(392, 432, 628, 56, True),
        s.bend(428, 830, 432, 626, 56),
        people(s, 476, 439, 798, 565),
        used(s),
    )


def used(s):
    a, b, p, h, k = s.part("用", 26943, 306, -76, 922, 408)
    p = (
        p[:11]
        + [
            curve((835, 8), (862, -56), (932, -74)),
            curve((976, -82), (975, -53), (958, -29)),
            line(964, 55),
            line(950, 55),
            line(931, -4),
            curve((905, 0), (891, 83), (891, 139)),
        ]
        + p[18:]
    )
    return [a, b, p, h, k]


def small_hook(s):
    p = fit([bar_hook(s)], 175, 241, 934, 393)[0]
    p[3:11] = [
        curve((820, 305), (807, 285), (782, 285)),
        line(716, 291),
        line(715, 276),
        curve((755, 270), (768, 255), (770, 232)),
        curve((838, 232), (865, 265), (895, 358)),
    ]
    p[1] = line(181, 353)
    p[2] = line(830, 353)
    return p


def rings(s):
    yield s.finish(
        "𤎧",
        "工を二つの折れに収め、口の下に火",
        s.bend(120, 791, 535, 811, 60),
        *work(s, 210, 637, 750, 731),
        s.post(162, 338, 590, 62, True),
        solid(206, 560, 823, 590),
        *work(s, 331, 415, 783, 511),
        small_hook(s),
        mouth(s, 237, 219, 674, 328),
        coal(s, t=190),
    )
    yield s.finish(
        "𤎬",
        "火と火の間に屰の上部と中、下は又",
        fit(flame(s), 32, 255, 299, 826),
        s.part("䒑", 7005, 305, 598, 707, 826),
        s.part("中", 9573, 327, 224, 669, 584),
        fit(flame(s), 688, 259, 967, 832),
        again(s, 90, -77, 936, 202),
    )
    yield s.finish(
        "𤎵",
        "止の下に舟と刂、下に火。舟の横画は右上がり",
        *stop(s, 636),
        s.part("搫", 19384, 51, 190, 539, 611, keep=(0, 1, 2, 3)),
        knife(s, 608, 192, 891, 605),
        ink(s.part("焚", 25042, 52, -78, 958, 165, keep=(0, 1)), 2, 3),
    )


def last(s):
    yield s.finish(
        "𤎷",
        "戈、二横の下に丷、日と火",
        spear(s, 68),
        s.cross(150, 575, 773, 0.45),
        s.cross(96, 604, 674, 0.54),
        drop(s, 193, 579, 283, 658),
        ink(s.stroke("㇒", 384, 586, 504, 653), 6, 3),
        sun(s, 214, 465, 119, 556),
        embers(s, 66, -44, 498, 184),
    )
    yield s.finish(
        "𤎸",
        "二つの凵に二縦を立て、それぞれの下に火",
        *[
            u
            for x in (60, 515)
            for u in (
                pit(s, x, x + 373, 812, 336),
                s.upright(x + 118, 468, 839, 52),
                s.upright(x + 211, 469, 834, 54),
                coal(s, x - 16, -74, x + 421, 317),
            )
        ],
    )
