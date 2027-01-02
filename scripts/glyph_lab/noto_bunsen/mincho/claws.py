"""Claws, fathers and split boards."""

from .alternates import END, curve, line, remap, shift, start
from .arches import pair
from .crossed_hands import again
from .filaments import thread
from .folded import folded
from .forests import crosses
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .prods import tap
from .roots import wrap
from .singles import Drawing, ink
from .squares import box
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from movement(s)
    yield from roofs(s)
    yield from interior(s)
    yield from under(s)
    yield from first(s)
    yield from walls(s)
    yield from more(s)
    yield from shells(s)
    yield from fathers(s)
    yield from sides(s)
    yield from tables(s)


def claws(s, b=524, t=838, x=60, r=941):
    return s.part("爫", 25632, x, b, r, t)


def claw(s):
    p = s.glyph("爬", 25634)[0]
    return (
        p[:11]
        + [
            line(394, 763),
            curve((398, 191), (424, -32), (891, -77)),
            *p[13:15],
            curve((493, 13), (423, 182), (414, 767)),
        ]
        + shift(p[16:19], -44, 0)
        + p[19:]
    )


def narrow(s, x=45, r=506):
    return s.part("爪", 25630, x, -78, r, 837)


def movement(s):
    yield s.finish(
        "𤓴",
        "爫の下に乙と又",
        claws(s, 552),
        ink(s.part("乙", 9633, 144, 253, 911, 533), 3, 8),
        again(s, 52, -76, 960, 221),
    )
    yield s.finish(
        "𤓷",
        "爪の内に折れと交差",
        claw(s),
        s.bend(542, 867, 570, 787),
        s.cross(562, 914, 592, 0.26),
        ink(s.stroke("㇒", 508, 421, 646, 660), 11, 5),
        ink(s.part("㐅", 2451, 577, 136, 949, 487), 6, 5),
        s.cross(535, 933, 464, 0.41),
    )
    yield s.finish(
        "𤓸",
        "爫の下に外へはねる横折れと三",
        claws(s, 555),
        s.part("⺄", 1360, 91, -76, 958, 559),
        *[
            s.cross(x, r, y, 0.69)
            for x, r, y in ((158, 628, 355), (186, 613, 180), (134, 697, 8))
        ],
    )
    yield s.finish(
        "𤓽",
        "爫の下に了と一、左右に八",
        claws(s, 548),
        s.part("了", 9694, 195, -75, 807, 560),
        s.cross(61, 944, 295),
        s.part("示", 28686, 89, -8, 935, 250, keep=(1, 2)),
    )


def roofs(s):
    p = s.glyph("万", 9520)[0]
    p = [start(175, 476), line(187, 447)] + p[6:18] + [END]
    yield s.finish(
        "𤔁",
        "爫の下に木と横折れ鉤",
        claws(s, 551),
        ink(s.part("采", 41256, 45, 206, 967, 526, keep=(4,)), 2, 6),
        fit([p], 175, -78, 822, 181),
    )
    yield s.finish(
        "𤔇",
        "爫と爭の下半分の間に横画を一本置く",
        ink(claws(s, 602, 837, 35, 966), 3, 6),
        s.cross(209, 828, 534, 0.52),
        s.part("爭", 25636, 50, -79, 961, 501, keep=(2, 3, 4)),
    )
    yield s.finish("𤔈", "爪と且", claw(s), s.part("且", 9541, 571, 142, 952, 783))
    yield s.finish("𤔉", "爪と田", claw(s), s.part("田", 26957, 547, 172, 941, 737))
    yield s.finish("𤔋", "爪と巨", claw(s), s.part("巨", 16671, 533, 155, 967, 790))


def interior(s):
    yield s.finish(
        "𤔍",
        "爫の下を予と小の左右にする",
        claws(s, 597),
        s.part("予", 9697, 69, -77, 951, 567),
        s.part("小", 15709, 88, -38, 886, 128, keep=(0, 1)),
    )
    yield s.finish("𤔑", "爪の脇に呂", claw(s), s.part("呂", 12035, 561, 164, 952, 808))
    yield s.finish(
        "𤔘",
        "爫の下に臼、左右に短い横画を足す",
        claws(s, 575),
        double(s, 133, -76, 881, 550),
    )
    yield s.finish(
        "𤔚",
        "戶の下に水を入れ、右に爪",
        hut(s),
        ink(s.part("水", 22927, 153, -70, 475, 355), 5, 3),
        narrow(s, 488, 964),
    )
    yield s.finish("𤔜", "爪と畐", claw(s), s.part("畐", 27002, 556, 148, 962, 821))


def hut(s):
    p, h = s.glyph("戶", 18594)
    return fit(
        [
            p[:6]
            + [curve((175, 54), (244, 240), (244, 432))]
            + shift(p[7:11], 0, 154)
            + p[11:],
            [start(767, 461), line(244, 461)] + h[3:],
        ],
        43,
        -75,
        505,
        830,
    )


def double(s, x, b, r, t):
    p = s.glyph("臼", 33186)[0]
    return fit(
        [
            p[:18]
            + shift(p[18:22], 0, 65)
            + p[22:24]
            + shift(p[24:30], 0, 65)
            + p[30:],
            solid(545, 226, 858, 254),
            s.cross(163, 486, 226, 0.65),
        ],
        x,
        b,
        r,
        t,
    )


def three(s, b, t):
    return [thread(s, x, b, x + 266, t) for x in (79, 376, 674)]


def under(s):
    yield s.finish(
        "𤔪",
        "爫、三つの幺、下に又",
        claws(s, 587),
        *three(s, 242, 564),
        again(s, 60, -77, 951, 229),
    )
    yield s.finish(
        "𤔬",
        "爫、口の下に囲いと口、交差",
        claws(s, 568),
        mouth(s, 218, 414, 777, 618),
        solid(468, 290, 532, 446),
        box(s, 126, -76, 905, 446),
        mouth(s, 299, 165, 728, 344),
        ink(s.part("又", 11858, 213, -75, 699, 153), 6, 9),
    )
    yield s.finish(
        "𤔮",
        "爪と山の下に未、右に攴",
        narrow(s, 33, 323),
        s.part("山", 15875, 355, 532, 631, 838),
        s.part("未", 20720, 345, -76, 626, 538),
        tap(s, 646),
    )
    yield s.finish(
        "𤔰",
        "爫の下に尸と昜",
        claws(s, 622),
        lid(s),
        s.part("昜", 20277, 239, -75, 960, 359),
    )


def lid(s):
    h, p = s.glyph("尸", 15778)
    return fit(
        [h[:1] + shift(h[1:3], 0, 70) + h[3:], p[:4] + shift(p[4:9], 0, 70) + p[9:]],
        37,
        -72,
        866,
        612,
    )


def first(s):
    yield s.finish("𤔶", "爪と當", claw(s), hall(s))
    yield s.finish(
        "𤔹",
        "爫、二つの不と二つの个",
        claws(s, 558),
        *[
            s.part(ch, cid, x, b, x + 429, t)
            for x in (58, 515)
            for ch, cid, b, t in (("不", 9526, 281, 582), ("个", 9570, -81, 263))
        ],
    )
    yield s.finish(
        "𤕀",
        "爫、三つの幺の下に安",
        claws(s, 613),
        *three(s, 322, 598),
        s.part("安", 15438, 55, -78, 957, 315),
    )
    yield s.finish(
        "𤕄",
        "爫、臼と几、几の両脇を日にする",
        claws(s, 586),
        s.part("臼", 33186, 170, 377, 827, 633),
        sun(s, 21, 361, 59, 282),
        sun(s, 42, 365, 662, 898),
        knee(s),
    )


def hall(s):
    a, *q = s.part("當", 27062, 506, 163, 964, 839)
    return [shift(a, -6, 19), *q]


def knee(s):
    p = s.glyph("几", 11093)[0]
    p[:7] = [
        start(349, 762),
        line(349, 465),
        curve((349, 229), (319, 49), (136, -66)),
        line(146, -80),
        curve((379, 4), (415, 210), (415, 467)),
        line(415, 739),
        line(522, 739),
    ]
    p[7:9] = [line(522, 37), curve((522, -21), (549, -39), (649, -39))]
    p[17:20] = [line(635, 25), curve((600, 25), (590, 34), (590, 55)), line(590, 726)]
    p[20:25] = shift(p[20:23], -103, 0) + [line(428, 769), line(349, 803)]
    return fit([p], 135, -73, 965, 364)


def walls(s):
    yield s.finish(
        "𤕈",
        "爫、呂を両脇に置き中央を丸二つと縦にする",
        claws(s, 638),
        *[s.part("呂", 12035, x, -75, x + 276, 577) for x in (60, 668)],
        *[ink(s.part("〇", 1410, 390, y, 618, y + 228), 17, 14) for y in (114, 380)],
        s.upright(474, -80, 128),
    )
    yield s.finish("𤕊", "爪と舋", claw(s), s.part("舋", 33213, 503, 143, 972, 839))
    yield s.finish(
        "𤕋",
        "右に折れ、上下の横画は中央の縦画でつなぎ、下に白",
        s.post(86, 691, 839, 60, True),
        s.upright(402, 702, 841),
        ink(drop(s, 220, 732, 304, 831), 8, 7),
        *[ink(s.stroke("㇒", x, 718, x + 109, 834), 10, 7) for x in (514, 672)],
        s.cross(114, 920, 694, 0.52),
        s.part("⺄", 1360, 87, -70, 969, 644),
        ink(claws(s, 477, 562, 79, 659), 6, 7),
        *slabs(s),
    )


def slabs(s):
    return [
        s.bend(115, 582, 236, 449, 54),
        s.cross(156, 538, 365, 0.35),
        s.cross(128, 549, 308, 0.38),
        solid(348, 316, 399, 383),
        solid(119, 250, 610, 276),
        s.post(83, 63, 271, 54, True),
        s.cross(180, 565, 187, 0.39),
        s.cross(163, 573, 131, 0.37),
        solid(348, 143, 399, 204),
        s.cross(112, 710, 74, 0.44),
        solid(348, 17, 399, 81),
        ink(sun(s, -80, 54, 143, 654), 1, 6),
    ]


def more(s):
    yield s.finish(
        "𤕍",
        "爫と二つの糸、中央に呂形の口を重ね下に十",
        claws(s, 631),
        *[ink(s.part("糸", 30661, x, 186, x + 245, 606), 7, 5) for x in (65, 687)],
        *[mouth(s, 356, y, 655, y + 205) for y in (192, 417)],
        s.cross(42, 962, 114),
        s.upright(470, -77, 228),
    )
    yield s.finish(
        "𤕕",
        "父の下に邑",
        s.part("斧", 20073, 46, 506, 957, 836, keep=(0, 1, 3)),
        s.part("邑", 40652, 128, -70, 938, 513),
    )
    yield s.finish(
        "𤕚",
        "亠と隹の下に父",
        s.part("衰", 36671, 55, 684, 946, 835, keep=(0,)),
        small_bird(s),
        ink(s.part("父", 25650, 47, -76, 969, 218), 4, 8),
    )


def small_bird(s):
    a, p, h, j = s.glyph("隹", 43176)
    return fit([a, p, h, j], 49, 226, 949, 667)


def shells(s):
    yield s.finish(
        "𤕣",
        "囲いの中に四つの交差、中央の縦を右へ曲げる",
        mouth(s, 81, 46, 822, 728),
        *[q for x in (189, 523) for q in crosses(s, x, 190, x + 205, 608)],
        wrap(s, 417, 837),
    )
    yield s.finish(
        "𤕦",
        "二つの口の下に工を挟む折れと爻",
        *[ink(p, 2, 7) for p in pair(s, 93, 567, 924, 819, 51)],
        *folded(s, 65, -73, 492, 549),
        ink(s.part("爻", 25658, 537, 266, 958, 539, keep=(1,)), 7, 6),
        ink(wide(s, 501, -72, 955, 242), 3, 5),
    )

    yield s.finish(
        "𤕧",
        "二つの口、下に工と交差を挟み、両側に払う",
        *pair(s, 104, 586, 906, 816, 66),
        s.cross(67, 276, 424, 0.39),
        s.upright(162, 125, 437),
        ink(s.stroke("㇀", 52, 72, 362, 204)),
        wide(s, 85, -75, 965, 540),
        *crosses(s, 794, 247, 968, 536),
    )


def wide(s, x, b, r, t):
    p = s.glyph("乂", 9600)[0]
    return ink(
        fit([[start(247, 746)] + p[8:20] + [line(299, 753), END]], x, b, r, t), 6, 3
    )


def fathers(s):
    yield s.finish(
        "𤕩",
        "二つの木に交差二つ、下は又の交差と折れ",
        s.part("燓", 25442, 37, 356, 962, 840, keep=(2, 3, 4)),
        s.cross(87, 437, 279, 0.55),
        ink(s.part("㐅", 2451, 84, -78, 471, 315), 6, 4),
        s.upright(543, 29, 321),
        s.cross(575, 948, 98, 0.49),
        fit([wrap(s, 583, 349)], 689, -71, 965, 332),
    )
    yield s.finish(
        "𤕪",
        "㠯を左右逆に開く",
        s.post(147, 461, 788, 62, True),
        s.bend(164, 787, -70, 772),
        s.cross(157, 650, 494),
        s.post(145, -75, 361, 63, True),
        s.cross(155, 650, 309),
        solid(156, 0, 834, 30),
    )


def sides(s):
    p = s.glyph("爿", 25663)[0]
    yield s.finish("𤕫", "横画から縦を左へ払う爿", *wall(s, p))
    p = s.glyph("爿", 25663)[0]
    yield s.finish(
        "𤕺", "爿の内に矢", *wall(s, p), s.part("矢", 28139, 380, -77, 967, 722)
    )


def wall(s, p):
    q = [start(470, 341)] + p[1:7] + [line(470, 311), END]
    u = [start(470, 548)] + shift(p[15:23], -36, 0) + [line(470, 518), END]
    q = remap(q, lambda x, y: (x - 158, y))
    p = [
        start(281, 792),
        line(281, 383),
        curve((281, 187), (254, 65), (148, -69)),
        line(161, -80),
        curve((296, 39), (345, 157), (345, 385)),
        line(345, 775),
        line(281, 814),
        END,
    ]
    return [p, s.cross(299, 952, 749, 0.78), q, shift(u, -158, 0)]


def tables(s):
    yield s.finish(
        "𤕿",
        "爿と二つの土、右の縦を下に曲げる",
        s.part("爿", 25663, 40, -79, 368, 841),
        s.cross(391, 608, 546, 0.39),
        s.cross(385, 618, 190, 0.39),
        s.upright(475, 204, 824),
        s.cross(765, 950, 555, 0.39),
        s.cross(758, 950, 190, 0.39),
        s.upright(834, 194, 799),
        fit([wrap(s, 583, 834)], 661, -67, 957, 832),
    )
