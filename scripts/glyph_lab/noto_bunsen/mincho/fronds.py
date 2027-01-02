"""Grass roofs, boats and tigers."""

from .alternates import curve, line, remap, shift, window
from .bends import flick
from .boats import boat
from .bowstrings import grip
from .crooks import dyad, page
from .crossed_hands import again
from .effort import horn
from .fins import fish
from .fragments import fit, solid
from .leaves import leaf
from .lips import drop
from .mansions import tiger
from .partners import people
from .pits import knife
from .singles import Drawing, collect, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .tiers import crossing, plates
from .tigers import bug
from .torches import coal
from .towns import slope
from .tracks import month
from .walking import tight


def cover(s, b=632):
    return s.part("英", 33723, 53, b, 951, 834, keep=(0,))


def head(s, t=402):
    return [
        ink(s.stroke("㇓", 45, -73, 301, t), 12, 4),
        s.upright(459, -61, t),
        s.stroke("㇟", 694, -61, 947, t),
    ]


def first(s):
    yield s.finish(
        "𮍲",
        "𦥑と同の下に冖、一と目と分",
        *grip(s, 119, 874, 548, 839),
        s.part("同", 11947, 335, 550, 657, 828),
        veil(s, 36, 394, 970, 607),
        s.cross(184, 808, 424, 0.43),
        fit([flick(s, 436, 368)], 426, 350, 564, 442),
        s.part("目", 27746, 213, 139, 821, 373),
        ink(s.part("分", 11147, 38, -72, 968, 109), 4, 2),
    )
    yield s.finish(
        "𮍹",
        "丷の下は厂、比と舌を縦に並べる",
        *dyad(s, 288, 693, 796, 834),
        s.part("厂", 11750, 46, -78, 955, 741),
        s.part("比", 22767, 237, 396, 966, 643),
        s.part("舌", 33215, 236, -75, 960, 392),
    )
    yield s.finish(
        "𮎅",
        "舟と左払い、右に厶と曲げ",
        boat(s, 371),
        s.cross(396, 951, 607, 0.57),
        ink(s.stroke("㇓", 364, -63, 570, 833), 8, 4),
        s.stroke("㇟", 583, -53, 963, 525),
        ink(s.part("厶", 11826, 683, 185, 922, 495), 7, 5),
    )
    yield s.finish(
        "𮎗",
        "舟と尸、二つの田と皿",
        boat(s, 336),
        fit(collect(plates(s)), 335, -71, 968, 813),
    )
    yield s.finish(
        "𮎛",
        "角の頭に巳",
        horn(s, 68, 274, 687, 838),
        s.part("巳", 16686, 198, -58, 932, 531),
    )
    yield s.finish(
        "𮎣",
        "草冠に日、下に横に長い曲げ",
        cover(s),
        s.part("巳", 16686, 148, -55, 926, 576),
        solid(197, 394, 740, 424),
    )
    yield s.finish(
        "𮎦",
        "草冠、大と二つの点",
        cover(s, 578),
        s.part("大", 14054, 42, -78, 965, 568),
        *dyad(s, 183, 390, 780, 534),
    )
    yield s.finish(
        "𮎪",
        "芙の二つの払いに点と撇",
        s.part("芙", 33528),
        drop(s, 121, 8, 365, 202),
        ink(s.stroke("㇒", 601, 9, 820, 183), 11, 5),
    )
    yield s.finish(
        "𮎻",
        "草冠と区、下に三つの縦画",
        cover(s, 653),
        s.part("区", 11641, 103, 255, 930, 664, keep=(1,)),
        ink(s.part("㐅", 2451, 300, 329, 717, 568), 10, 5),
        *head(s, 220),
    )
    yield s.finish(
        "𮎿",
        "草冠を二つに分け、縦と横で天と丷を包む",
        *leaf(s, 661),
        s.upright(111, -76, 632),
        s.cross(136, 950, 1, 0.6),
        s.part("天", 14057, 230, 65, 952, 608),
        *dyad(s, 304, 411, 838, 511),
    )
    yield s.finish(
        "𮏐",
        "草冠と勹、共を中に置く",
        cover(s, 652),
        s.part("勹", 11526, 35, -78, 942, 697),
        s.part("共", 10923, 112, -13, 666, 456),
    )
    p = s.stroke("㇄")
    yield s.finish(
        "𮏞",
        "草冠の下に亡、内に交差、下に三縦",
        cover(s, 669),
        s.cross(55, 956, 524, 0.58),
        s.upright(474, 535, 681),
        fit(
            [p[:4] + [line(858, 42)] + shift(p[5:12], 290, 0) + p[12:]],
            197,
            225,
            881,
            547,
        ),
        ink(s.part("㐅", 2451, 296, 305, 739, 476), 8, 6),
        *head(s, 176),
    )


def joined(s):
    yield s.finish(
        "𮏳",
        "草冠と申、下は从",
        cover(s, 648),
        s.part("申", 26960, 120, 165, 880, 671),
        s.cross(57, 959, 439, 0.47),
        people(s, 52, -76, 459, 217),
        s.part("人", 9779, 479, -78, 962, 217),
    )
    dot, chamber = s.part("戊", 18528, 177, -78, 967, 650)
    chamber[2:8] = shift(chamber[2:8], 0, 66)
    chamber[8:12] = remap(
        chamber[8:12], lambda x, y: (x, 546 + round((y - 480) * 0.55))
    )
    chamber[12:14] = shift(chamber[12:14], 0, 66)
    chamber[18:20] = shift(chamber[18:20], 0, 66)
    yield s.finish(
        "𮐻",
        "草冠と冫。戊の横画の下を空け、㠯を独立させる",
        cover(s, 650),
        ink(drop(s, 50, 304, 176, 523), 9, 4),
        slope(s, 49, 104, 219, 274),
        shift(dot, 7, 53),
        chamber,
        s.part("㠯", 3622, 358, 70, 558, 450),
    )

    yield s.finish(
        "𮑊",
        "草冠と魚の頭、下に大と刂",
        cover(s, 650),
        s.part("𠂉", 59413, 34, 327, 644, 653),
        s.part("田", 26957, 145, 155, 597, 458),
        s.cross(86, 651, 67, 0.54),
        ink(s.stroke("㇓", 58, -74, 389, 126), 12, 4),
        drop(s, 316, -71, 625, 53),
        knife(s, 701, -77, 930, 655),
    )
    yield s.finish(
        "𮒋",
        "草冠と禾、自と寸",
        cover(s, 669),
        s.part("穂", 29171, 48, -75, 427, 667, keep=(9,)),
        s.part("自", 33151, 445, 216, 869, 655),
        s.part("寸", 15671, 392, -76, 954, 224),
    )
    yield s.finish(
        "𮒚",
        "分けた草冠の左下に夫と二つの人、右下に系",
        *leaf(s, 646),
        fit(
            [
                remap(
                    s.glyph("夫", 14061)[0],
                    lambda x, y: (x, y - 73 if y < 543 else y + 57 if y < 708 else y),
                )
            ],
            40,
            -73,
            477,
            617,
        ),
        *[people(s, x, 319, x + 132, 428) for x in (60, 329)],
        s.part("系", 30666, 497, -78, 965, 643),
    )
    yield s.finish(
        "𮒫",
        "分けた草冠、左上を坴、右上を丮、下に火",
        *leaf(s, 662),
        s.part("坴", 13348, 53, 360, 440, 637, keep=(1,)),
        s.cross(53, 434, 290, 0.4),
        s.upright(207, 200, 382, 56),
        slope(s, 60, 145, 434, 256),
        s.cross(510, 862, 565, 0.35),
        s.stroke("㇟", 778, 205, 961, 597),
        s.cross(534, 732, 447, 0.35),
        s.cross(497, 755, 326, 0.43),
        ink(s.stroke("㇓", 451, 192, 663, 585), 8, 3),
        coal(s, 51, -78, 961, 173),
    )
    yield s.finish(
        "𮒹",
        "二つの横と縦、左右に横四本と口",
        s.upright(306, 613, 836),
        s.upright(671, 613, 834),
        solid(50, 679, 352, 710),
        s.cross(707, 966, 681, 0.55),
        s.upright(467, -76, 729),
        s.cross(136, 859, 561, 0.57),
        s.cross(61, 960, 461, 0.57),
        *[
            v
            for x in (52, 584)
            for v in (
                s.cross(x + 44, x + 354, 368, 0.4),
                s.cross(x - 6, x + 379, 288, 0.48),
                s.cross(x + 38, x + 348, 211, 0.4),
                s.cross(x + 39, x + 349, 134, 0.4),
                *tight(s, x + 27, -78, x + 364, 106),
            )
        ],
    )
    yield s.finish(
        "𮓋",
        "分かれた草冠と二つの辛で歹を包み、左の縦を払う",
        *leaf(s, 651),
        s.upright(181, 492, 621),
        s.cross(60, 351, 478, 0.46),
        *dyad(s, 81, 332, 322, 460),
        s.cross(45, 334, 275, 0.39),
        slope(s, 46, 83, 392, 196),
        ink(s.stroke("㇓", 52, -67, 251, 301), 11, 4),
        s.part("辛", 39999, 661, -76, 965, 618),
        s.part("歹", 22610, 360, -72, 660, 652),
    )
    yield s.finish(
        "𮓖",
        "草冠、魚と虍、下に且",
        *leaf(s, 668),
        fit(fish(s), 42, -49, 432, 642),
        *tiger(s, 419, 961, 643, 334),
        s.part("且", 9541, 555, -61, 946, 315),
    )


def covered(s, bar=True):
    p = s.glyph("尸", 15778)[1]
    return [
        fit(
            [
                p[:4] + [curve((142, 13), (233, 214), (231, 482))] + p[5:],
                window(232, 516, 808, 727),
                solid(222, 613, 834, 642),
            ],
            43,
            -75,
            897,
            687,
        ),
        s.cross(73, 937, 746, 0.66),
        solid(495, -15 if bar else 420, 560, 767),
    ]


def shelters(s):
    yield s.finish(
        "𮓗",
        "虍の最初の四画の中に土",
        s.part("虎", 35723, 42, -75, 962, 837, keep=(2,)),
        s.upright(542, 284, 560),
        s.cross(303, 872, 417, 0.52),
        s.cross(199, 942, 261, 0.54),
    )
    yield s.finish(
        "𮓘", "一の下に田と匕", *page(s), s.part("匕", 11567, 300, -48, 918, 373)
    )
    p = s.glyph("尸", 15778)[1]
    yield s.finish(
        "𮓚",
        "尸に卜と横、下は又",
        fit(
            [
                p[:4] + [curve((142, 4), (233, 153), (231, 487))] + p[5:],
                window(231, 517, 805, 726),
                solid(213, 601, 853, 633),
            ],
            47,
            -75,
            892,
            625,
        ),
        s.upright(480, 364, 834),
        s.cross(518, 901, 705, 0.57),
        again(s, 192, -78, 964, 311),
    )
    yield s.finish(
        "𮓞",
        "田の縦を下の月の中央に通す",
        *covered(s, False),
        *month(s, 296, -77, 848, 347),
        s.post(495, -77, 437, 65),
    )
    p = s.stroke("㇟")
    yield s.finish(
        "𮓠",
        "田の縦を下の横まで引き、丷と点を入れる",
        *covered(s),
        s.cross(156, 936, -32, 0.57),
        drop(s, 254, 64, 387, 333),
        fit(
            [
                p[:2]
                + [
                    line(240, 212),
                    curve((240, 75), (278, 43), (344, 43)),
                    curve((399, 43), (431, 80), (396, 125)),
                    line(443, 236),
                    line(431, 243),
                    curve((357, 135), (316, 154), (313, 216)),
                    line(306, 695),
                ]
                + p[15:]
            ],
            604,
            139,
            737,
            330,
        ),
        ink(s.stroke("㇒", 688, -16, 900, 289), 12, 6),
    )
    yield s.finish(
        "𮓡",
        "田の下に业",
        *page(s),
        drop(s, 240, 51, 387, 274),
        s.upright(464, -33, 366),
        s.upright(628, -39, 363),
        ink(s.stroke("㇒", 754, 49, 905, 292), 9, 5),
        s.cross(204, 957, -51, 0.57),
    )
    yield s.finish(
        "𮓢",
        "虍の頭に短い横、下に八と月",
        s.part("虎", 35723, 45, -75, 960, 839, keep=(2,)),
        s.cross(460, 697, 459, 0.39),
        ink(s.stroke("㇒", 226, 252, 421, 481), 8, 3),
        ink(s.stroke("㇏", 724, 252, 956, 482), 10, 4),
        *month(s, 384, -76, 764, 321),
    )
    yield s.finish(
        "𮓣",
        "虍に撇と丷、下を丂に作る",
        *tiger(s, 43, 967, 837, 526),
        cap(s, 243, 857, 511),
        drop(s, 288, 304, 417, 376),
        *dyad(s, 455, 303, 845, 397),
        s.part("丂", 9513, 215, -74, 952, 280),
    )
    yield s.finish(
        "𮓥",
        "田と口の下を天とする",
        *page(s),
        *tight(s, 300, 217, 826, 375),
        s.part("天", 14057, 199, -73, 950, 200),
    )


def worms(s):
    yield s.finish(
        "𮓰",
        "中の下に横、右に点",
        s.part("中", 9573, 172, 18, 858, 839),
        s.cross(95, 932, 7, 0.64),
        drop(s, 581, 95, 793, 310),
    )
    yield s.finish(
        "𮓱",
        "上の払いから中の縦を下まで延ばして横につなぐ",
        cap(s, 129, 927, 834),
        s.part("中", 9573, 179, -1, 870, 774),
        s.cross(95, 931, 3, 0.6),
    )
    yield s.finish(
        "𮓺",
        "虫と厂、丂を中に入れる",
        bug(s, 402),
        s.part("厂", 11750, 329, -78, 963, 797),
        s.part("丂", 9513, 524, -70, 966, 622),
    )
    yield s.finish(
        "𮔇",
        "交差する払いの下を虫にする",
        *crossing(s, 384)[:-1],
        drop(s, 83, 425, 238, 509),
        s.part("虫", 35789, 73, -53, 920, 391),
    )
    yield s.finish(
        "𮔈",
        "虫と人の下に撇、中と曲げ",
        bug(s, 383),
        shelter(s, 449, 838, 376, 955),
        cap(s, 422, 849, 557),
        s.upright(423, 48, 362),
        s.upright(794, 61, 358),
        solid(461, 105, 820, 133),
        s.stroke("㇟", 625, -67, 962, 488),
    )
    yield s.finish(
        "𮕈",
        "虫の右に一、目と冖と叐",
        bug(s, 338),
        s.cross(369, 954, 772, 0.61),
        fit([flick(s, 580, 710)], 516, 702, 631, 796),
        s.part("目", 27746, 433, 397, 882, 727),
        veil(s, 331, 239, 970, 414),
        s.part("叐", 11869, 324, -78, 953, 278),
    )


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from joined(s)
    yield from shelters(s)
    yield from worms(s)
