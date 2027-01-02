"""Recomposed hanging and enclosed forms under grass radicals."""

from .alternates import END, line, remap, shift, start
from .boats import boat
from .canes import angle
from .centre_boxes import pair as stacked_mouths
from .crossed_hands import again, mu
from .farms import plot
from .flowers import separate
from .fragments import fit, solid
from .leaves import inner, leaf, leaves, three
from .linens import cloth_part
from .lips import drop
from .mansions import tiger
from .moonlight import wood
from .mouths import mouth
from .partners import people, skirt
from .pits import knife
from .platters import dish
from .pulses import heart
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .streams import river
from .strides import veil
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from sides(s)
    yield from cover(s)
    yield from air(s)
    yield from stems(s)
    yield from cross(s)
    yield from twin_caps(s)
    yield from red(s)
    yield from crossed(s)
    yield from flanked(s)
    yield from thickets(s)


def sides(s):
    yield s.finish(
        "𦺀",
        "草冠に木、右に一と厶と夫",
        *leaf(s),
        fit(wood(s), 32, -76, 399, 622),
        s.cross(426, 942, 538, 0.48),
        mu(s, 433, 302, 932, 563),
        ink(s.part("夫", 14061, 375, -77, 958, 354), 4, 6),
    )
    yield s.finish(
        "𦺌",
        "草冠に氵、宀、左右に開く点と人、又",
        *leaf(s),
        fit(river(s), 43, -69, 333, 614),
        s.part("宀", 15418, 343, 420, 963, 618),
        ink(s.stroke("㇒", 382, 251, 608, 461), 7, 5),
        drop(s, 689, 307, 887, 461),
        shelter(s, 133, 391, 286, 967),
        again(s, 309, -73, 948, 150),
    )
    yield s.finish("𦺚", "草冠と二段の工、左右に折れ、口", *leaf(s, 660), *storeyed(s))


def storeyed(s):
    return [
        s.bend(97, 797, 310, 584, 58),
        s.cross(225, 712, 485, 0.41),
        solid(465, 410, 525, 502),
        s.cross(158, 715, 408, 0.41),
        s.post(124, 88, 377, 57, True),
        solid(148, 342, 818, 366),
        s.part("壽", 13981, 222, 156, 774, 294, keep=(2,)),
        s.stroke("㇆", 140, -72, 915, 145),
        mouth(s, 184, -73, 483, 89),
    ]


def cover(s):
    yield s.finish(
        "𦺳",
        "草冠は左右に分け、立の下に中と口",
        *leaf(s, 694),
        *stacked_mouths(
            s, (63, 413, 960, 674), (198, 155, 828, 379), (144, -76, 887, 122), 497
        ),
    )
    yield s.finish(
        "𦻄",
        "草冠の下に氵と聿の上、三撇",
        *leaf(s),
        fit(river(s), 46, -74, 323, 609),
        fit(
            [
                remap(p, lambda x, y: (x, y + 165 if y > 200 else y))
                for p in s.glyph("肀", 32381)
            ],
            327,
            -78,
            957,
            643,
        ),
        s.cross(345, 945, 209, 0.48),
        *[ink(s.stroke("㇒", 342, y, 553, y + 95), 6, 6) for y in (-66, 12, 104)],
    )
    yield s.finish(
        "𦻇", "芔の下に思", three(s, 380), plot(s, 198, 137, 815, 363), heart(s, t=127)
    )
    yield s.finish(
        "𦻉",
        "草冠の下に舟、右は二分した口と又",
        *leaf(s),
        fit(boat(s), 49, -75, 427, 625),
        mouth(s, 471, 318, 911, 584),
        solid(663, 350, 721, 546),
        s.post(471, -72, 347, 58),
        again(s, 551, -75, 944, 311),
    )


def air(s):
    yield s.finish(
        "𦻋",
        "草冠と横、二口を縦に結び吊に",
        *leaf(s, 675),
        s.cross(76, 930, 576, 0.49),
        mouth(s, 187, 332, 825, 517),
        solid(466, 504, 534, 591),
        solid(466, 296, 534, 367),
        s.part("吊", 11945, 126, -78, 898, 319),
    )
    yield s.finish(
        "𦻍",
        "草冠の下に一と八、日を通る縦、下に土と八",
        *leaf(s, 674),
        s.cross(82, 929, 590, 0.52),
        ink(s.stroke("㇒", 39, 463, 423, 570), 6, 4),
        drop(s, 559, 489, 902, 566),
        sun(s, 196, 452),
        s.post(468, -18, 553),
        ink(s.stroke("㇒", 53, 41, 495, 250), 5, 6),
        ink(s.stroke("㇏", 515, 68, 955, 251), 6, 5),
        s.cross(285, 705, 64, 0.41),
        s.cross(68, 957, -37, 0.58),
    )
    yield s.finish(
        "𦻦",
        "草冠と勹に缶、下の廾を左右に分ける",
        *leaf(s, 677),
        s.part("勹", 11526, 64, 221, 932, 670),
        s.part("缶", 31707, 149, 249, 637, 534),
        *separate(s, 218),
    )
    yield s.finish(
        "𦻨",
        "草冠と狐の下に左右の離れた廾",
        *leaf(s, 658),
        ink(s.part("狐", 25903, 84, 236, 906, 624), 4, 4),
        *separate(s, 217),
    )
    yield s.finish(
        "𦻩",
        "草冠に冖、下は又の左右に点と虫",
        *leaf(s, 655),
        veil(s, 44, 431, 964, 648),
        ink(s.part("又", 11858, 65, 210, 924, 505), 4, 5),
        ink(s.stroke("㇓", 109, 275, 222, 450), 17, 6),
        ink(s.stroke("㇒", 733, 295, 924, 449), 9, 4),
        s.part("虫", 35789, 125, -74, 876, 254),
    )


def stems(s):
    yield s.finish(
        "𦼡",
        "草冠に幺と又、下に巾を二つ",
        *leaf(s),
        ink(s.part("幺", 16889, 66, 266, 452, 609), 5, 4),
        again(s, 517, 265, 959, 551),
        ink(s.stroke("㇒", 551, 409, 728, 604), 8, 5),
        cloth_part(s, 259, 84, 461),
        cloth_part(s, 253, 530, 909),
    )
    yield s.finish(
        "𦽗",
        "草冠に丷、冂に中を貫く縦と点、右に攵",
        *leaf(s),
        s.part("敝", 19953, 44, -75, 952, 605),
        drop(s, 161, 239, 224, 329),
        ink(s.stroke("㇒", 350, 245, 420, 300), 10, 5),
    )
    yield s.finish(
        "𦽚",
        "草冠に阝と妾、下に女",
        *leaf(s, 658),
        s.part("阝", 42920, 103, 225, 370, 593),
        s.part("立", 29488, 421, 444, 928, 641),
        ink(s.part("女", 14180, 389, 255, 940, 431), 4, 4),
        skirt(s, 254),
    )


def cross(s):
    yield s.finish(
        "𦽬",
        "草冠、癶の下に二つの㐄、左の縦は撇",
        *leaf(s),
        s.part("葵", 34562, 54, 291, 952, 622, keep=(1, 3)),
        *[v for x in (68, 517) for v in crossed_feet(s, x)],
    )
    yield s.finish(
        "𦽱",
        "二段の艸の間に撇と口、卩と一",
        leaves(s, 530),
        ink(s.stroke("㇒", 137, 380, 395, 567), 6, 4),
        mouth(s, 168, 273, 436, 468),
        s.part("卩", 11711, 562, 275, 835, 496),
        s.cross(77, 937, 207, 0.46),
        s.part("艸", 33467, 79, -73, 926, 200),
    )


def crossed_feet(s, x):
    a = x + 207
    return [
        s.cross(x + 16, x + 353, 242, 0.41),
        s.cross(x, x + 416, 103, 0.4),
        s.upright(x + 97, 118, 221, 53),
        s.part("丿", 9597, x, -71, a + 63, 250) if x < 100 else s.post(a, -72, 251, 60),
    ]


def twin_caps(s):
    yield s.finish(
        "𦾓",
        "草冠と撇と中央の縦、両側に人二つ、下に丂",
        *leaf(s),
        cap(s, 96, 887, 618),
        solid(476, 251, 539, 528),
        *[people(s, x, y, x + 294, y + 141) for x in (117, 604) for y in (257, 390)],
        s.part("丂", 9513, 42, -75, 949, 253),
    )
    yield s.finish(
        "𦾗",
        "草冠に横と折れ、中央で左右に払い、下に皿",
        *leaf(s),
        s.cross(75, 919, 429, 0.47),
        s.bend(189, 703, 299, 557, 59),
        s.cross(136, 902, 308, 0.5),
        ink(s.stroke("㇓", 48, 119, 539, 649), 8, 6),
        ink(s.stroke("㇏", 534, 134, 947, 320), 7, 6),
        drop(s, 169, 185, 351, 292),
        s.stroke("㇒", 679, 183, 863, 298),
        dish(s, 143),
    )
    yield s.finish(
        "𦿀",
        "草冠の下に禾と者、者には点を加える",
        *leaf(s),
        fit(wood(s), 42, -72, 357, 558),
        cap(s, 44, 387, 622),
        s.part("者", 58883, 349, -72, 960, 629),
    )


def red(s):
    yield s.finish(
        "𦿉",
        "草冠に莫の下部、中央に良",
        *leaf(s, 670),
        sun(s, 441, 649),
        s.cross(79, 942, 358, 0.53),
        ink(s.stroke("㇒", 49, 156, 414, 470), 6, 3),
        ink(s.stroke("㇏", 576, 161, 952, 374), 6, 5),
        ink(s.part("良", 33454, 130, -77, 828, 331), 3, 3),
    )

    yield s.finish(
        "𦿊",
        "草冠に虍の下、三つの折れ、田",
        *leaf(s, 672),
        *tiger(s, 60, 953, 703, 327),
        *[ink(s.stroke("㇛", x, 181, x + 149, 295), 23, 10) for x in (282, 467, 681)],
        plot(s, 248, -72, 848, 156),
    )
    yield s.finish(
        "𦿑",
        "艸の二段に二つの日",
        leaves(s, 504),
        *[sun(s, 204, 480, x, x + 288) for x in (133, 584)],
        s.part("艸", 33467, 59, -73, 941, 181),
    )
    yield s.finish(
        "𦿙",
        "草冠にノと冖、比と夬",
        *leaf(s, 663),
        s.bend(192, 813, 359, 490, 59),
        s.post(194, 347, 487, 53),
        ink(s.stroke("㇒", 71, 423, 436, 643), 6, 5),
        drop(s, 394, 362, 698, 475),
        ink(s.stroke("㇒", 251, 355, 575, 544), 5, 3),
        ink(s.part("比", 22767, 125, 160, 907, 336), 4, 6),
        ink(s.part("夬", 14062, 57, -76, 942, 143), 3, 5),
    )


def crossed(s):
    yield s.finish(
        "𦿥",
        "草冠に卜と口、外に折れ、下に廾",
        *leaf(s, 639),
        *angle(s, 139, 177, 910, 585),
        s.upright(501, 470, 663),
        s.cross(537, 875, 531, 0.42),
        mouth(s, 296, 231, 842, 492),
        people(s, 384, 366, 753, 440),
        people(s, 383, 286, 744, 352),
        *separate(s, 148),
    )
    yield s.finish(
        "𧀅",
        "外に向く横、罒の下に戈と禾",
        *inner(s, b=647),
        s.part("罒", 31772, 155, 380, 868, 621),
        *late_spear(s),
        s.part("禾", 28945, 57, -78, 432, 202),
    )
    yield s.finish(
        "𧀍",
        "艸、囲いの内に王と左右の短い横",
        leaves(s, 529),
        *[s.post(x, -73, 501, 58, True) for x in (134, 813)],
        solid(176, 11, 845, 36),
        s.bend(162, 264, 136, 479, 54),
        solid(161, 275, 321, 299),
        s.bend(668, 814, 150, 479, 55),
        solid(693, 275, 854, 299),
        s.post(665, 139, 480, 54, True),
        s.part("王", 26218, 381, 162, 642, 486),
        solid(263, 125, 694, 149),
        [start(158, 28), line(211, 28), line(342, 147), line(271, 161), END],
        [start(643, 150), line(794, 25), line(847, 31), line(695, 151), END],
    )


def late_spear(s):
    a, p = s.glyph("戈", 18525)
    return [
        fit([a], 692, 269, 830, 371),
        remap(
            fit([p], 450, -67, 945, 378)[0],
            lambda x, y: (46 if x < 481 and y > 132 else x, y),
        ),
    ]


def flanked(s):
    yield s.finish(
        "𧀕",
        "草冠に阝、しんにょうの内に辛",
        *leaf(s),
        s.part("阝", 42920, 47, -76, 293, 591),
        s.part("迺", 40227, 268, -61, 962, 588, keep=(0, 1, 6)),
        s.part("辛", 39999, 448, 51, 931, 624),
    )
    yield s.finish(
        "𧀚",
        "草冠に禾、司と火",
        *leaf(s),
        s.part("禾", 28945, 44, -74, 307, 609),
        s.part("司", 11925, 324, -59, 612, 571),
        ink(s.part("火", 24711, 594, -77, 946, 617), 4, 4),
    )
    yield s.finish(
        "𧀳",
        "草冠、镸、肀の縦の左右に点二つずつ",
        *leaf(s),
        s.part("肆", 32390, 40, -50, 416, 596, keep=(0,)),
        hooked(s),
        *[ink(s.stroke("㇒", 371, y, 600, y + 102), 6, 6) for y in (44, 137)],
        *[drop(s, 742, y, 938, y + 119) for y in (-16, 82)],
    )


def hooked(s):
    p, a, b = s.glyph("肀", 32381)
    k = s.glyph("亅", 9693)[0]
    return fit([p[:23] + shift(k[1:8], -23, 0) + p[26:], a, b], 414, -75, 966, 618)


def thickets(s):
    yield s.finish(
        "𧁄",
        "草冠に氵、厂と舟、右に刂",
        *leaf(s),
        fit(river(s), 40, -74, 240, 613),
        s.part("厂", 11750, 219, -76, 711, 516),
        s.upright(396, 451, 625),
        s.cross(422, 701, 551, 0.43),
        s.part("舟", 33254, 341, -69, 740, 437),
        knife(s, 756, -76, 946, 615),
    )
    yield s.finish(
        "𧁅",
        "草冠は横画を二つに分ける。その下に乃と正、下に金",
        *leaf(s, 655),
        ink(s.part("乃", 9602, 64, 320, 448, 624), 9, 6),
        s.cross(491, 939, 583, 0.4),
        solid(686, 385, 742, 605),
        s.cross(717, 927, 485, 0.39),
        s.upright(524, 385, 512, 54),
        s.cross(472, 965, 381, 0.45),
        ink(s.part("金", 41269, 45, -56, 953, 337), 1, 5),
    )
    yield s.finish(
        "𧁇",
        "屮の下に小さな屮を三つ、横と三つの部品",
        s.part("屮", 15869, 141, 557, 850, 822),
        s.part("屮", 15869, 52, 343, 326, 586),
        s.part("艸", 33467, 358, 348, 934, 591),
        s.cross(67, 944, 282, 0.47),
        s.upright(141, 69, 220),
        s.stroke("㇀", 77, 39, 298, 110),
        s.part("丿", 9597, 72, -68, 350, 246),
        s.part("屮", 15869, 362, -70, 635, 242),
        again(s, 645, -67, 948, 237),
    )

    a, b, p, q = s.glyph("䑞", 6950)
    yield s.finish(
        "𧂌",
        "草冠と䑞、匚の左下を縦に伸ばす",
        *leaf(s),
        fit(
            [
                a,
                b,
                p[:37]
                + [line(151, 295), line(160, 295), line(214, 314), line(214, 355)]
                + p[41:],
                q,
            ],
            68,
            -76,
            937,
            593,
        ),
    )
