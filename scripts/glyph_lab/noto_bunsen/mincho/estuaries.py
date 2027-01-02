"""Dense water forms, nested enclosures, and fire marks."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .brine import salt_boxes
from .chambers import paired
from .compact import lattice
from .crossed_hands import again
from .crosses import crossed
from .folded import cloak
from .fragments import fit, solid
from .groves import grass
from .initial_lines import small_cross
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .outstretched import broad
from .partners import net, people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .streams import river
from .strides import veil
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from under(s)
    yield from leading(s)
    yield from shops(s)
    yield from hooks(s)
    yield from birds(s)
    yield from slopes(s)
    yield from inside(s)
    yield from enclosures(s)
    yield from sides(s)
    yield from gowns(s)


def mark(s, *b):
    return ink(fit([small_cross(s)[:-2] + [END]], *b), 6, 5)


def under(s):
    yield s.finish(
        "𤁶",
        "氵、人と丷の下に冂、十字の左右に四つの交差",
        river(s, 311),
        shelter(s, 576, 836, 283, 965),
        drop(s, 400, 462, 526, 583),
        ink(s.stroke("㇒", 704, 448, 838, 599), 10, 8),
        box(s, 357, -79, 957, 483),
        s.upright(589, -43, 655, 56),
        *[mark(s, x, y, x + 128, y + 166) for x in (434, 684) for y in (36, 234)],
    )
    yield s.finish(
        "𤁺",
        "氵、上に短い払い、左右に二つずつ人、下を左にする",
        river(s, 283),
        cap(s, 351, 900),
        solid(589, 327, 647, 776),
        s.cross(286, 934, 311, 0.48),
        *[people(s, x, y, x + 253, y + 175) for x in (305, 674) for y in (351, 534)],
        short_left(s),
    )
    yield s.finish(
        "𤁿",
        "氵、書の上と胃",
        river(s, 305),
        s.part("書", 20625, 289, 468, 966, 837, keep=(0, 1, 2)),
        s.part("胃", 32509, 357, -77, 926, 454),
    )
    yield s.finish(
        "𤂃",
        "洎の下に人、冂の中に人を重ね横を通す",
        ink(s.part("洎", 23241, 89, 433, 893, 834), 5, 4),
        shelter(s, 233, 413),
        box(s, 168, -77, 872, 306),
        *[people(s, 259, y, 698, y + 117) for y in (14, 159)],
        s.cross(40, 957, 119, 0.56),
    )


def short_left(s):
    p = s.part("左", 16668, 266, -78, 967, 337)[0]
    p[:6] = [start(528, 328), curve((485, 145), (394, 28), (266, -67))]
    p[-9:-1] = [curve((571, 237), (581, 281), (589, 328))]
    return p


def leading(s):
    yield s.finish(
        "𤂡",
        "氵、艹の下に夫と日、末に厶",
        river(s, 270),
        *paired(s, 300, 956, 658, 842),
        lord(s),
        s.cross(339, 915, 598, 0.48),
        s.cross(519, 732, 353, 0.29),
        sun(s, 125, 311, 420, 864),
        ink(s.part("牟", 25735, 316, -71, 942, 118, keep=(0,)), 6, 7),
    )
    yield s.finish(
        "𤂦",
        "氵、丷を横に載せ、二つの口と隹",
        river(s, 319),
        drop(s, 420, 730, 558, 829),
        ink(s.stroke("㇒", 674, 729, 842, 840), 8, 4),
        s.cross(333, 934, 676, 0.48),
        mouth(s, 371, 420, 891, 631),
        solid(595, 448, 652, 616),
        s.part("隹", 43176, 272, -78, 969, 429),
    )
    yield s.finish(
        "𤃄",
        "刀と灰、易を並べて下に水",
        ink(s.part("刀", 11138, 76, 594, 491, 822), 5, 6),
        ink(s.part("灰", 24720, 45, 261, 475, 557), 4, 6),
        s.part("易", 20266, 485, 244, 955, 818),
        water(s),
    )
    yield s.finish(
        "𤃊",
        "氵、业の下を丷と干と三つの十にする",
        river(s, 311),
        *shop(s, 284),
        *[s.upright(x, -74, 258, 56) for x in (381, 596, 809)],
        *[s.cross(x, x + 218, 103, 0.36) for x in (276, 504, 736)],
    )


def lord(s):
    p = s.part("夫", 14061, 258, 303, 973, 714)[0]
    p[3] = curve((510, 413), (389, 330), (256, 294))
    p[4] = line(268, 280)
    p[5] = curve((421, 304), (553, 384), (616, 492))
    p[7] = curve((681, 390), (801, 329), (920, 305))
    return p[:16] + [line(636, 715), line(578, 715), line(564, 518), END]


def water(s, t=263):
    return ink(s.part("水", 22927, 69, -78, 956, t), 4, 7)


def shop(s, x):
    y = 646
    r = 959
    m = (x + r) // 2 - 24
    return [
        ink(s.part("业", 9550, x, y, r, 835), 4, 6),
        drop(s, x + 104, 499, x + 205, 628),
        ink(s.stroke("㇒", r - 193, 483, r - 91, 615), 10, 6),
        s.cross(x + 36, r - 47, 462, 0.47),
        solid(m, 283, m + 56, 474),
        s.cross(x + 58, r - 63, 321, 0.48),
    ]


def shops(s):
    yield s.finish(
        "𤃕",
        "氵、士に二つの折れと口と又を重ねる",
        river(s, 284),
        s.part("士", 13958, 280, 662, 938, 839),
        ink(s.stroke("㇒", 281, 447, 396, 588), 8, 6),
        s.bend(355, 824, 390, 597, 54),
        s.bend(468, 687, 435, 517, 50),
        solid(470, 448, 720, 472),
        s.stroke("㇄", 314, 223, 921, 422),
        solid(347, 387, 862, 413),
        s.post(461, 281, 371, 53, True),
        *[s.cross(496, 849, y, 0.29) for y in (287, 335)],
        mouth(s, 335, -60, 594, 199),
        again(s, 608, -69, 958, 211),
    )
    yield s.finish(
        "𤃙",
        "氵、亻に业と丷と干、中央の縦を左右の十の間へ通す",
        river(s, 247),
        s.part("亻", 9780, 218, -80, 434, 837),
        *shop(s, 459),
        solid(685, -77, 741, 327),
        *[s.upright(x, -76, 255, 55) for x in (554, 785)],
        *[s.cross(x, x + 242, 109, 0.38) for x in (459, 714)],
    )
    yield s.finish(
        "𤃻",
        "刀の下に畾と水",
        ink(s.part("刀", 11138, 121, 641, 856, 825), 5, 6),
        s.part("畾", 27072, 91, 216, 918, 606),
        water(s, 195),
    )
    yield s.finish(
        "𤃼",
        "氵、戌の中に臣、下は肉",
        river(s, 301),
        fortress(s),
        s.part("臣", 33137, 416, 389, 625, 654),
        ink(s.part("肉", 32396, 341, -79, 929, 299), 3, 4),
    )


def fortress(s):
    d, p = s.part("戌", 18530, 265, 283, 961, 835, keep=(1, 2))
    p[8] = curve((668, 400), (632, 372), (564, 333))
    p[9] = line(576, 324)
    p[10] = curve((652, 344), (691, 379), (728, 421))
    return [d, p]


def top(s, b, t=839):
    a, p = s.glyph("𦥑", 60853)
    a = fit([a], 313, b, 477, t - 24)
    p = fit([p], 790, b, 936, t - 15)
    d = s.part("囗", 13116, 491, b + 1, 774, t - 69)
    return [a, p, d, flick(s, 609, t - 106), mark(s, 565, b + 81, 685, t - 125)]


def hooks(s):
    yield s.finish(
        "𤄓",
        "氵、上を二つの十にして取と衆の下を重ねる",
        river(s, 260),
        *paired(s, 277, 952, 650, 839),
        s.part("藂", 35375, 251, -78, 963, 669, keep=tuple(range(1, 10))),
    )
    yield s.finish(
        "𤄔",
        "氵、山と雀を左に置き、右に戈",
        river(s, 249),
        s.part("山", 15875, 274, 578, 576, 834),
        s.part("雀", 43188, 241, -75, 627, 562),
        blade(s),
    )
    yield s.finish(
        "𤄘",
        "氵、穴の下に二つの目と夊",
        river(s, 292),
        cave(s),
        *[s.part("目", 27746, x, 265, x + 233, 560) for x in (361, 674)],
        crossed(s, 274, -78, 954, 257),
    )
    yield s.finish(
        "𤄚",
        "氵、𦥑の中に囟、下を一と火にする",
        river(s, 280),
        *top(s, 376),
        s.cross(269, 940, 304, 0.5),
        ink(s.part("火", 24711, 318, -79, 933, 275), 4, 6),
    )


def blade(s):
    d, p = s.part("戈", 18525, 548, -77, 967, 839)
    p[17] = curve((714, 84), (666, 17), (602, -60))
    p[18] = line(610, -76)
    p[19] = curve((698, -17), (745, 64), (777, 133))
    return [d, *ink(p, 4, 1)]


def cave(s):
    return s.part("空", 29278, 312, 575, 961, 837, keep=(1,))


def birds(s):
    yield s.finish(
        "𤄦",
        "氵、虍の中に口と思",
        river(s, 282),
        *tiger(s, 233, 958, 837, 568),
        mouth(s, 443, 362, 896, 529),
        s.part("思", 17656, 362, -78, 948, 356),
    )
    yield s.finish(
        "𤄨",
        "氵、冂の内側に二つの交差、下を厂と剡にする",
        river(s, 288),
        s.post(353, 564, 805, 53, True),
        s.bend(371, 833, 560, 800, 55),
        *[mark(s, x, 609, x + 163, 746) for x in (441, 641)],
        cut(s),
    )
    yield s.finish(
        "𤄪",
        "氵、釆の下は廿と二横、左に井の半分、右に又",
        river(s, 280),
        ink(s.part("釆", 41255, 293, 548, 962, 839), 3, 4),
        *[solid(x, 273, x + 53, 566) for x in (434, 771)],
        *[s.cross(302, 953, y, 0.46) for y in (233, 315, 400, 487)],
        solid(589, -76, 644, 610),
        s.upright(315, 27, 192, 57),
        s.cross(323, 558, 32, 0.35),
        s.part("川", 16653, 329, -69, 496, 185, keep=(0,)),
        again(s, 668, -72, 963, 206),
    )
    yield s.finish(
        "𤄴",
        "氵、夫の払いを冏の上の左右に沿わせ下は貝",
        river(s, 304),
        ink(s.part("夫", 14061, 296, 552, 957, 842), 3, 4),
        s.part("冏", 10961, 351, 337, 928, 549),
        s.part("貝", 38774, 316, -76, 949, 318),
    )


def cut(s):
    a, b, c, d, e, f, p, _h, _j, _k, l, m = s.glyph("罽", 31841)
    p = p[:9] + p[24:]
    return fit([a, b, c, d, e, f, p, l, m], 260, -79, 960, 548)


def slopes(s):
    yield s.finish(
        "𤄻",
        "氵、𦥑の中に囟、下は大と巳",
        river(s, 296),
        *top(s, 434),
        broad(s, 157, 262, 972, 467),
        s.part("巳", 16686, 454, -60, 878, 210),
    )
    yield s.finish(
        "𤅅",
        "氵、亠の下に二つの曲の半分と大、下に林",
        river(s, 245),
        s.part("衰", 36671, 288, 712, 926, 837, keep=(0,)),
        *[s.upright(x, 345, 682, 53) for x in (341, 461, 742, 848)],
        solid(360, 389, 488, 415),
        solid(767, 389, 864, 415),
        hall(s),
        s.part("林", 20875, 255, -77, 956, 243),
    )
    yield s.finish(
        "𤅌",
        "氵、𦥑の中に囟、下は厂に二と止と鉤",
        river(s, 288),
        *top(s, 460),
        s.part("厂", 11750, 245, -79, 953, 445),
        s.cross(394, 921, 276, 0.43),
        s.upright(608, -21, 235, 54),
        s.upright(426, -41, 204, 54),
        s.stroke("㇀", 363, -69, 800, 58),
        ink(s.stroke("㇂", 753, -76, 959, 218), 5, 6),
        s.cross(641, 792, 136, 0.31),
    )
    yield s.finish(
        "𤅝",
        "氵、亠と三つの口、右に阝",
        river(s, 276),
        *tower(s, 273, 676),
        s.part("都", 40811, 712, -79, 962, 827, keep=(4,)),
    )


def hall(s):
    p = s.part("大", 14054, 232, 245, 966, 710)[0]
    p[0:2] = shift(p[0:2], 34, -23)
    p[3:5] = shift(p[3:5], 0, 1)
    p[6] = curve((554, 398), (434, 320), (244, 269))
    p[7] = line(249, 255)
    p[8] = curve((425, 285), (555, 379), (600, 504))
    p[9] = curve((678, 386), (791, 286), (915, 247))
    p[12] = curve((774, 336), (698, 427), (646, 540))
    p[2] = line(580, 565)
    p[5] = line(576, 540)
    p[17:20] = shift(p[17:20], 34, -23)
    p[17] = line(641, 565)
    return p


def tower(s, x, r):
    m = (x + r) // 2
    return [
        s.part("衰", 36671, x, 714, r, 842, keep=(0,)),
        mouth(s, x + 52, 533, r - 33, 685),
        mouth(s, x + 88, 283, r - 77, 455),
        mouth(s, x + 89, 73, r - 74, 248),
        s.post(x, 230, 490, 50, True),
        s.bend(x + 36, r - 54, 231, 507, 48),
        pit(s, x, r - 4, 198, 12),
        s.upright(m - 36, -78, 71, 53),
    ]


def inside(s):
    yield s.finish(
        "𤅦",
        "氵の右に鹵。下の凵の内は日と口。底から縦画を出す",
        river(s, 310),
        *salt_boxes(s, 337, 942, 426, 836),
    )
    yield s.finish(
        "𤅨",
        "氵、木と尸の下に鬯と又",
        river(s, 271),
        ink(s.part("木", 20718, 268, 525, 953, 840), 5, 4),
        *high(s),
        spice(s, 392, -68, 658, 362),
        again(s, 680, -73, 968, 318),
    )
    yield s.finish(
        "𤅪",
        "氵、短い払いと丷に罒、下に鬯と寸",
        river(s, 277),
        cap(s, 320, 887),
        ink(s.stroke("㇒", 281, 552, 396, 785), 7, 4),
        drop(s, 530, 634, 627, 739),
        drop(s, 787, 658, 922, 741),
        *net(s, 353, 431, 945, 617),
        spice(s, 311, -70, 647, 403),
        s.part("寸", 15671, 651, -79, 963, 412),
    )
    yield s.finish(
        "𤅭",
        "さんずいに𧞻。中央は左に工を挟む折れ、右に爻",
        river(s, 275),
        *cloak(s, 293),
    )


def spice_inner(s, x, b, r, t):
    ps = fit(
        s.glyph("鬯", 45379)[:4] + [s.glyph("鬯", 45379)[5]], x, b, r, t, keep=False
    )
    dots = ps[:4]
    # Keep the four small marks clear of the crossing.
    dy = 3 if r - x > 200 else 2
    dots[0] = shift(dots[0], 0, -dy - 6)
    dots[1] = shift(dots[1], 14 - dy, 0)
    dots[2] = shift(dots[2], dy, 0)
    dots[3] = shift(dots[3], 0, dy)
    return [*ink(dots, 2, 1), *ink(ps[4], 2, 1)]


def spice(s, x, b, r, t):
    h = b + (t - b) * 4 // 10
    c = spice_inner(s, x + 62, h + 56, r - 50, t - 8)
    return [
        *c,
        *s.part("鬯", 45379, x, h, r, t, keep=(4,)),
        *ink(s.part("鬯", 45379, x, b, r, h - 11, keep=(6,)), 4, 3),
    ]


def high(s):
    h, p = s.part("尸", 15778, 234, -77, 942, 548)
    p[4:9] = shift(p[4:9], 0, 83)
    h = remap(h, lambda x, y: (x, round(493 + (y - 493) * 0.44)))
    return [[h, p], *[solid(x, 394, x + 53, 559) for x in (509, 704)]]


def enclosures(s):
    yield s.finish(
        "𤅳",
        "氵、上を戸と戈、冖の中に交差、下に角",
        river(s, 261),
        s.part("戸", 18596, 259, 571, 610, 818),
        *bent(s),
        veil(s, 253, 407, 573, 547),
        mark(s, 312, 323, 605, 427),
        sun(s, 329, 524, 667, 914),
        s.cross(259, 961, 266, 0.4),
        s.part("角", 37403, 236, -77, 945, 279),
    )
    yield s.finish(
        "𤅹",
        "氵の右に罒と大を三組。上に一組、下に二組",
        river(s, 223),
        lattice(s, 311, 642, 906, 795, 54),
        ink(s.part("大", 14054, 245, 413, 971, 618), 3, 8),
        *[
            unit
            for x in (268, 642)
            for unit in (
                lattice(s, x, 147, x + 305, 350, 43),
                ink(s.part("大", 14054, x - 25, -71, x + 311, 121), 9, 8),
            )
        ],
    )

    yield s.finish(
        "𤅻",
        "氵、亠と三つの口、その右に邑",
        river(s, 238),
        *tower(s, 230, 598),
        s.part("邑", 40652, 646, -43, 964, 814),
    )


def bent(s):
    p = s.stroke("㇂", 631, 544, 960, 837)
    return [
        s.cross(618, 915, 724, 0.35),
        ink(p, 4, 2),
        ink(s.stroke("㇒", 543, 562, 853, 716), 5, 6),
        drop(s, 781, 771, 866, 835),
    ]


def sides(s):
    yield s.finish(
        "𤅼",
        "氵、廿と口の下に左右の払いと土、右に鳥",
        river(s, 229),
        *grass(s, 244, 575, 585, 841),
        mouth(s, 281, 306, 584, 536),
        split(s),
        s.upright(392, -26, 193, 51),
        s.cross(276, 559, 98, 0.4),
        s.stroke("㇀", 245, -61, 555, 42),
        s.part("鳥", 46081, 575, -76, 969, 837),
    )


def split(s):
    p = s.part("大", 14054, 238, 150, 602, 605)[0]
    return [
        start(386, 644),
        line(386, 381),
        p[6],
        p[7],
        curve((345, 181), (407, 254), (422, 327)),
        curve((481, 295), (521, 255), (550, 197)),
        curve((611, 169), (635, 278), (430, 347)),
        line(440, 644),
        END,
    ]


def gowns(s):
    yield s.finish(
        "𤆒",
        "起筆は払い、了の下に灬",
        ink(s.stroke("㇒", 93, 464, 370, 840), 6, 6),
        s.part("了", 9694, 248, 208, 869, 733),
        s.part("灬", 24714, 75, -76, 943, 164),
    )
