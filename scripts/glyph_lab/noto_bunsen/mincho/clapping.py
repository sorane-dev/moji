"""Stacked forms with a hand on the left or below."""

from .alternates import END, curve, line, remap, shift, start
from .chambers import paired
from .crossed_hands import again
from .fragments import fit, solid
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .palms import hand, robe
from .partners import people
from .pits import knife, pit
from .pulses import heart
from .rails import hood
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .step_fork import cut


def draw(original):
    s = Drawing(original)
    yield from extensions(s)
    yield from cliff(s)
    yield from crests(s)
    yield from slopes(s)
    yield from trees(s)
    yield from roofs(s)
    yield from stacks(s)
    yield from frames(s)
    yield from wings(s)
    yield from joints(s)


def palm(s, b=319):
    return s.part("手", 18640, 59, -76, 946, b)


def twin(s, x=341, y=267, r=948, t=579):
    return [
        s.upright(a, y, t, 55) for a in (x + (r - x) // 5, r - (r - x) // 5 - 59)
    ] + [s.cross(x, r, (y + t) // 2 - 15, 0.49)]


def extensions(s):
    yield s.finish(
        "𢱳",
        "扌と勹の内側に廿と火",
        hand(s, 288),
        fit([hood(s, 41)], 272, -78, 965, 840),
        *twin(s, 401, 360, 812, 610),
        solid(505, 380, 702, 409),
        ink(s.part("火", 24711, 337, 26, 789, 351), 6, 4),
    )
    yield s.finish(
        "𢱴",
        "扌に十、廿と木",
        hand(s, 294),
        s.cross(362, 929, 704, 0.48),
        s.upright(612, 564, 838),
        *twin(s, 305, 413, 963, 639),
        s.cross(298, 962, 357, 0.52),
        s.part("木", 20718, 294, -79, 966, 327),
    )
    yield s.finish(
        "𢱵",
        "歹、上と横画、又の下に手",
        s.part("歹", 22610, 38, 294, 411, 815),
        s.part("上", 9523, 320, 514, 627, 824),
        s.cross(318, 644, 422, 0.45),
        again(s, 637, 354, 969, 810),
        palm(s, 340),
    )
    p, *h = s.glyph("車", 39684)
    top = p[:6] + [line(463, 179), line(477, 179), line(530, 193)] + p[19:]
    yield s.finish(
        "𢱿",
        "扌に甫の上、下は払いと人",
        hand(s, 312),
        fit([top, *h], 304, 323, 973, 838),
        ink(s.stroke("㇒", 369, 57, 530, 301), 9, 7),
        s.stroke("㇀", 307, 2, 691, 147),
        s.part("人", 9779, 426, -76, 973, 301),
    )


def cliff(s):
    yield s.finish(
        "𢲽",
        "扌、虒の中を巾に",
        hand(s, 285),
        s.part("𠂆", 59411, 245, -71, 929, 841),
        *tiger(s, 374, 972, 695, 333),
        s.part("巾", 16701, 562, -77, 963, 323),
    )
    yield s.finish(
        "𢳒",
        "扌と戊に大と女",
        hand(s, 292),
        s.part("咸", 12203, 274, -74, 969, 837, keep=(0, 2)),
        ink(s.part("大", 14054, 434, 318, 662, 569), 6, 4),
        ink(s.part("女", 14180, 405, 45, 627, 288), 4, 3),
    )
    yield s.finish(
        "𢳕",
        "扌の隣に山、八、人と月",
        hand(s, 316),
        s.part("山", 15875, 366, 583, 928, 834),
        s.part("㒵", 2638, 339, 428, 941, 564, keep=(0, 1)),
        shelter(s, 279, 506, 279, 981),
        s.part("肙", 32426, 461, -76, 852, 326, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𢳖",
        "扌、忄の右に一と舟と一",
        hand(s, 270),
        s.part("性", 17673, 271, -78, 533, 834, keep=(0, 1, 2)),
        s.cross(536, 965, 742, 0.5),
        s.part("舟", 33254, 481, 15, 970, 724),
        s.cross(478, 974, -34, 0.53),
    )


def crests(s):
    _, a, b, p = s.glyph("㝛", 3391)
    yield s.finish(
        "𢴀",
        "宿の屋根を短い縦に、下を丙に",
        hand(s, 268),
        fit([a, b, p, solid(460, 710, 528, 854)], 280, -75, 976, 844),
    )
    p = s.glyph("用", 26943)[2]
    u = s.glyph("𠘨", 59511)[0]
    bottom = (
        p[:11]
        + [curve((796, 138), (814, 42), (875, -27))]
        + u[8:14]
        + [curve((849, 149), (857, 483), (860, 721))]
        + p[19:]
    )
    yield s.finish(
        "𢴫",
        "扌と巛、冂に人、下を曲げた用",
        hand(s, 291),
        ink(s.part("巛", 16651, 384, 668, 910, 838), 4, 4),
        s.post(378, 427, 629, 56, True),
        s.bend(402, 853, 427, 628),
        people(s, 489, 427, 789, 581),
        fit([bottom, *s.part("用", 26943, keep=(0, 1, 3, 4))], 281, -75, 974, 389),
    )
    yield s.finish(
        "𢴴",
        "扌、夕に卜の頭と刀、下に衣",
        hand(s, 293),
        s.part("夕", 14028, 286, 338, 668, 732),
        s.upright(491, 654, 838, 52),
        s.cross(496, 654, 751, 0.4),
        knife(s, 682, 413, 921, 830),
        s.cross(302, 969, 287, 0.58),
        s.upright(589, 295, 429),
        fit(robe(s), 298, -74, 971, 305),
    )


def horse(s):
    a, p, h, k = s.part("馬", 44660, 385, 238, 966, 674, keep=(4, 5, 6, 7))
    p[8] = curve((794, 269), (774, 270), (755, 271))
    p[9] = line(755, 259)
    p[10] = curve((780, 257), (799, 254), (807, 250))
    p[11] = curve((814, 247), (816, 241), (817, 238))
    return [a, p, h, k]


def coat(s):
    p = robe(s)[0]
    # Shorten the rising stroke to clear the returning hook.
    p[0] = start(764, 232)
    p[1] = curve((755, 217), (735, 198), (722, 190))
    p[20:22] = [
        curve((755, 189), (776, 197), (795, 201)),
        curve((806, 198), (812, 201), (819, 204)),
    ]
    return fit([p], 307, -79, 967, 406)


def slopes(s):
    yield s.finish(
        "𢴶",
        "京の頭と馬の上部に衣の脚",
        hand(s, 296),
        s.part("京", 9752, 310, 692, 969, 841, keep=(4,)),
        horse(s),
        coat(s),
    )
    yield s.finish(
        "𢴷",
        "大、丷、二と縦の右に風構え、下に手",
        ink(s.part("大", 14054, 39, 623, 505, 840), 7, 5),
        drop(s, 144, 522, 235, 614),
        ink(s.stroke("㇒", 304, 519, 412, 614), 6, 5),
        s.cross(95, 466, 479, 0.41),
        s.cross(50, 466, 379, 0.43),
        s.upright(214, 293, 493, 55),
        s.part("𠘨", 59511, 451, 308, 966, 823),
        s.cross(517, 776, 647, 0.4),
        s.cross(500, 759, 512, 0.4),
        palm(s, 306),
    )


def stacked(s, first=391, b=254, t=764):
    return [
        s.post(603, b, t, 57),
        *[
            people(s, x, y, x + 253, y + 223)
            for x in (335, 696)
            for y in (first, first - 221)
        ],
    ]


def trees(s):
    yield s.finish(
        "𢴹",
        "扌に垂の縦と払い、四つの人",
        hand(s, 306),
        cap(s, 324, 955),
        *stacked(s, 467, -12),
        s.cross(360, 931, 134, 0.53),
        s.cross(319, 974, -28, 0.56),
    )
    yield s.finish(
        "𢴻",
        "扌に二つの小さい川の上を十、右に攴",
        hand(s, 229),
        *[
            part
            for x in (324, 532)
            for part in (
                s.post(x, -71, 828, 50, True),
                s.cross(x - 40, x + 132, 612, 0.38),
                s.part("川", 16653, x - 76, 14, x - 20, 498, keep=(0,)),
                s.upright(x + 75, 32, 495, 40),
            )
        ],
        ink(s.part("攴", 19896, 677, -79, 972, 837), 7, 4),
    )
    yield s.finish(
        "𢵂",
        "扌の右に人。廴は交差の左上に短い払いを付けない。右は上とヨと上",
        hand(s, 283),
        shelter(s, 559, 843, 307, 961),
        ink(fit([cut(s.glyph("廴", 17137)[0])], 301, -73, 912, 553), 6, 4),
        ink(s.part("上", 9523, 555, 425, 918, 613), 12, 9),
        s.bend(600, 835, 161, 341, 57),
        s.cross(589, 968, 251, 0.47),
        solid(596, 177, 842, 205),
        s.upright(673, 37, 200, 62),
        s.cross(696, 954, 96, 0.49),
    )
    yield s.finish(
        "𢵍",
        "扌に歹を二つ並べて木を置く",
        hand(s, 301),
        *[s.part("歹", 22610, x, 327, x + 346, 810) for x in (297, 607)],
        s.part("木", 20718, 293, -75, 966, 308),
    )


def roofs(s):
    yield s.finish(
        "𢵎",
        "扌と分けた艹の下に于と永",
        hand(s, 291),
        *paired(s, 353, 955, 679, 845),
        s.part("于", 9703, 326, 414, 963, 674),
        s.part("永", 22931, 298, -77, 971, 396),
    )
    yield s.finish(
        "𢵏",
        "手偏の右は止の下に舟と刂。舟の横画は右上がり",
        hand(s, 299),
        ink(s.part("止", 22572, 340, 620, 965, 839), 7, 7),
        ink(s.part("舸", 33313, 312, -76, 703, 590, keep=(0, 1, 5, 6)), 2, 2),
        knife(s, 733, -73, 923, 546),
    )
    yield s.finish(
        "𢶈",
        "扌にコを上下に置き内側に工、下は口",
        hand(s, 291),
        s.bend(406, 858, 482, 804),
        s.cross(407, 825, 658, 0.44),
        solid(579, 557, 636, 673),
        s.cross(411, 830, 549, 0.43),
        solid(395, 495, 880, 522),
        s.post(358, 220, 516, 49, True),
        s.part("工", 16667, 457, 276, 824, 476),
        s.stroke("㇆", 336, -73, 967, 260),
        mouth(s, 415, 4, 789, 184),
    )


def stacks(s):
    yield s.finish(
        "𢷇",
        "扌に土と四人、下を八",
        hand(s, 286),
        s.cross(320, 971, 715, 0.53),
        *stacked(s, 457, 173, 840),
        s.cross(287, 968, 171, 0.54),
        s.part("㒵", 2638, 337, -73, 927, 139, keep=(0, 1)),
    )
    yield s.finish(
        "𢷎",
        "扌と三つの屮、下に大と十",
        hand(s, 301),
        *twin(s, 335, 614, 897, 806),
        s.upright(592, 584, 835, 54),
        *[pit(s, x, x + 275, 571, 412) for x in (308, 675)],
        s.part("川", 16653, 344, 290, 517, 633, keep=(0,)),
        s.upright(763, 384, 580, 49),
        ink(s.part("大", 14054, 307, 133, 971, 364), 7, 5),
        s.cross(419, 913, 79, 0.46),
        s.upright(602, -78, 192),
    )
    yield s.finish(
        "𢷛",
        "扌の隣に雨の冠と二つの夕、右に払い",
        hand(s, 252),
        s.part("雪", 43277, 269, 413, 972, 840, keep=(0, 1, 2, 3, 5)),
        *[s.part("夕", 14028, x, -67, x + 370, 399) for x in (278, 561)],
        s.stroke("㇏", 746, -66, 983, 116),
    )
    yield s.finish(
        "𢷝",
        "扌に二つの用と心",
        hand(s, 283),
        *[s.part("用", 26943, x, 247, x + 325, 804) for x in (292, 623)],
        heart(s, 218, 299, 957),
    )
    yield s.finish(
        "𢷼",
        "扌に払った四人と左の下部",
        hand(s, 291),
        cap(s, 342, 932),
        *stacked(s, 497, 224),
        s.cross(319, 968, 217, 0.54),
        ink(s.stroke("㇓", 305, -63, 545, 243), 6, 4),
        s.part("工", 16667, 558, -33, 941, 187),
    )


def crossed(s, *bounds):
    x, h, p = s.part("囟", 13127, *bounds)
    return [*ink([x], 6, 3), h, p]


def frames(s):
    p = s.glyph("輿", 39866)[7]
    yield s.finish(
        "𢸂",
        "輿の内側を幺にして火を置く",
        hand(s, 287),
        fit([p], 280, 369, 968, 843),
        ink(s.part("幺", 16889, 518, 416, 757, 801), 6, 5),
        s.part("火", 24711, 307, -74, 974, 359),
    )
    yield s.finish(
        "𢸯",
        "扌に輿の車を囟に替える",
        hand(s, 287),
        s.part("輿", 39866, 277, 168, 976, 789, keep=(7,)),
        crossed(s, 548, 212, 754, 842),
        s.part("㒵", 2638, 321, -72, 929, 134, keep=(0, 1)),
    )
    yield s.finish(
        "𢹎",
        "扌の隣に一と自、止と二縦、巳の下に夊",
        hand(s, 293),
        s.cross(334, 950, 762, 0.51),
        s.part("自", 33151, 395, 478, 915, 778),
        s.part("止", 22572, 310, 199, 537, 444),
        s.post(550, 175, 442, 43),
        s.post(665, 209, 443, 45),
        s.part("巳", 16686, 757, 212, 979, 456),
        ink(s.part("夊", 14000, 307, -73, 973, 167), 7, 5),
    )


def wings(s):
    yield s.finish(
        "𢹑",
        "扌の隣に穴と登",
        hand(s, 289),
        s.part("穴", 29262, 303, 630, 970, 837, keep=(2,)),
        ink(s.stroke("㇒", 321, 531, 601, 701), 6, 5),
        s.part("充", 10847, 649, 545, 959, 694, keep=(0,)),
        s.part("登", 27569, 294, -47, 972, 543),
    )
    yield s.finish(
        "𢹗",
        "扌と二点しんにょうに達の内側と攵",
        hand(s, 265),
        s.part("辶", 40053, 278, 449, 443, 822, keep=(0, 1)),
        s.part("辶", 40053, 253, -67, 979, 412, keep=(2,)),
        ink(s.part("達", 40476, 471, 98, 722, 839, keep=(2,)), 10, 2),
        ink(s.part("攵", 19897, 719, 61, 978, 822), 6, 4),
    )


def low_palm(s):
    p = s.part("手", 18640, 85, -78, 891, 314)[0]
    for a, b in [(0, 4), (31, len(p) - 1)]:
        p[a:b] = remap(p[a:b], lambda x, y: (round(500 + 0.62 * (x - 500)), y))
    return p


def joints(s):
    def with_palm(ch, cid, keep):
        # Keep the left and right sweeps from 舉 at their native angles.
        p = s.glyph("舉", 33207)[1]
        wings = [[start(271, 392), *p[35:38], END], [start(666, 392), *p[39:43], END]]
        return [
            s.part(ch, cid, 45, 381, 950, 835, keep=keep),
            shift(wings[0], 0, 1),
            shift(wings[1], 0, 1),
            low_palm(s),
        ]

    yield s.finish(
        "𢸁", "興と手、八を上の横につなぐ", *with_palm("興", 33206, (0, 3, 4, 5, 6, 7))
    )
    yield s.finish(
        "𢹏", "輿と手、八を上の横につなぐ", *with_palm("輿", 39866, (2, 3, 4, 5, 6, 7))
    )
    yield s.finish(
        "𢹳",
        "扌に舉の上と皿",
        hand(s, 281),
        s.part("舉", 33207, 273, 171, 974, 841, keep=(1,)),
        s.part("皿", 27671, 332, -34, 944, 270),
    )
    yield s.finish(
        "𢹰",
        "扌の右に輿の外側と囟、下は火",
        hand(s, 289),
        s.part("輿", 39866, 286, 309, 975, 788, keep=(7,)),
        crossed(s, 548, 353, 753, 842),
        s.part("火", 24711, 306, -72, 971, 282),
    )
