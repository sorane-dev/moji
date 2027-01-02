"""Frames, supporting strokes and pole arms."""

from .alternates import END, curve, line, start
from .centre_boxes import pair as stacked_mouths
from .crooks import dyad, page
from .crossed_hands import again
from .filaments import thread
from .fragments import fit, solid
from .linens import cloth_part
from .lips import drop
from .mansions import house
from .partners import people
from .pits import pit
from .prods import knock
from .pulses import heart, mind
from .singles import Drawing, collect, ink
from .soils import cap
from .squares import box
from .strides import veil
from .towns import slope


def court(s):
    yield s.finish(
        "𭙧",
        "广と縦に三横、下は匆",
        house(s),
        s.bend(302, 806, 348, 602, 57),
        solid(278, 377, 832, 405),
        s.cross(207, 947, 467, 0.51),
        s.upright(554, 391, 661, 57),
        s.part("匆", 11542, 216, -77, 928, 360),
    )
    yield s.finish(
        "𭙺",
        "广と二つの廿と冖に巾",
        house(s),
        *[
            v
            for x in (337, 642)
            for v in (
                s.upright(x, 389, 657, 51),
                s.upright(x + 156, 388, 657, 51),
                solid(x + 17, 421, x + 184, 447),
            )
        ],
        s.cross(243, 943, 535, 0.5),
        veil(s, 213, 172, 965, 367),
        cloth_part(s, 300, 311, 864),
    )
    yield s.finish(
        "𭚀",
        "广の中は北、下に三つの又と提",
        house(s),
        s.part("北", 11571, 232, 394, 951, 652),
        *[
            ink(again(s, x, y, x + 321, y + 193), 4, 4)
            for x, y in ((226, 174), (599, 176), (592, -68))
        ],
        s.upright(345, 0, 145, 60),
        slope(s, 185, -61, 554, 34),
    )
    yield s.finish(
        "𭚃",
        "广の中に尸と亻と衣の裾、下に日",
        house(s),
        s.part("尸", 15778, 218, 241, 467, 640),
        ink(s.part("亻", 9780, 479, 274, 619, 644), 7, 3),
        cap(s, 615, 925, 656),
        s.post(675, 306, 592, 52),
        slope(s, 630, 250, 794, 347),
        ink(s.stroke("㇒", 807, 436, 948, 546), 7, 4),
        ink(s.stroke("㇏", 770, 276, 960, 593), 9, 4),
        s.part("日", 20195, 280, -73, 875, 250),
    )
    yield s.finish(
        "𭚑",
        "广の下に亻と隹と髙",
        house(s),
        s.part("亻", 9780, 196, 382, 420, 667),
        s.part("隹", 43176, 378, 381, 931, 676),
        s.part("髙", 45194, 196, -78, 939, 399),
    )
    p = s.glyph("廴", 17137)[0]
    yield s.finish(
        "𭚒",
        "廴に一と乚と二つの点",
        fit(
            [
                [
                    start(126, 357),
                    line(101, 349),
                    curve((143, 265), (196, 187), (247, 148)),
                ]
                + p[9:35]
                + [curve((225, 214), (170, 293), (126, 357)), END]
            ],
            42,
            -77,
            955,
            789,
        ),
        s.cross(489, 943, 720, 0.58),
        s.stroke("㇟", 489, 94, 867, 585),
        drop(s, 590, 254, 710, 397),
        drop(s, 731, 384, 905, 558),
    )


def bow(s, r=381):
    return s.part("引", 17198, 52, -74, r, 804, keep=(1,))


def left_bar(s):
    return [
        s.cross(48, 950, 562, 0.69),
        s.stroke("㇂", 451, -70, 943, 838),
        drop(s, 651, 613, 838, 786),
    ]


def bows(s):
    yield s.finish(
        "𭚟",
        "弋の左に短い横を二つ",
        *left_bar(s),
        s.cross(145, 437, 694, 0.42),
        s.cross(109, 484, 283, 0.54),
    )
    yield s.finish(
        "𭚡",
        "弋の左に二画の折れ",
        *left_bar(s),
        s.bend(101, 339, 46, 352, 64),
        solid(92, 77, 360, 104),
    )
    p = s.stroke("㇡")
    q = (
        [
            start(233, 407),
            line(189, 382),
            line(241, 309),
            line(285, 337),
            line(751, 443),
        ]
        + p[5:16]
        + [
            line(322, 375),
            line(776, 665),
            line(815, 677),
            line(725, 729),
            line(690, 690),
            line(72, 603),
            line(113, 510),
            line(141, 546),
            line(636, 644),
            END,
        ]
    )
    yield s.finish(
        "𭚥",
        "点と二度の折れの先を鉤にする",
        drop(s, 208, 665, 441, 826),
        fit([q], 95, -79, 891, 683),
    )
    yield s.finish(
        "𭚨",
        "弓に一と長い鉤、左下に力",
        s.cross(54, 959, 742, 0.6),
        s.part("弓", 17194, 124, 200, 899, 681),
        s.stroke("㇂", 441, -75, 951, 846),
        s.part("力", 11384, 55, -78, 477, 342),
    )
    for ch in "𭚹𭚼":
        p = (
            s.part("𠂉", 59413, 375, 506, 965, 843)
            if ch == "𭚹"
            else s.part("口", 11898, 425, 592, 920, 835)
        )
        yield s.finish(
            ch,
            "弓と" + ("𠂉" if ch == "𭚹" else "口") + "の下に縦を通した口と山",
            bow(s, 348),
            p,
            s.part("口", 11898, 425, 242, 931, 589 if ch == "𭚹" else 547),
            s.post(621, -36, 632 if ch == "𭚹" else 604),
            pit(s, 387, 953, 169, -79),
        )
    yield s.finish(
        "𭛅",
        "弓と丅の下に四つの交差",
        bow(s, 303),
        s.cross(322, 954, 739, 0.64),
        box(s, 359, -77, 963, 603),
        s.post(615, -38, 762, 57),
        *[
            ink(s.part("㐅", 2451, x, y, x + 151, y + 173), 9, 8)
            for x in (442, 696)
            for y in (59, 301)
        ],
    )


def ridge(s, x=46, r=948):
    return [fit(collect(page(s)), x, -76, r, 835)]


def thoughts(s):
    yield s.finish(
        "𭜎",
        "左の折れの中に二、下に心",
        s.stroke("㇄", 123, 329, 898, 839),
        s.cross(292, 833, 708, 0.61),
        s.cross(274, 841, 515, 0.64),
        heart(s, 286),
    )
    yield s.finish(
        "𭜤",
        "𠂉の下にコと縦、下に心",
        s.part("𠂉", 59413, 47, 507, 951, 843),
        s.bend(246, 768, 274, 536),
        solid(237, 305, 786, 332),
        solid(481, 318, 542, 525),
        heart(s, 277),
    )
    yield s.finish(
        "𭜧",
        "半に似た上部の下に心",
        *dyad(s, 166, 588, 810, 793),
        s.cross(129, 897, 540, 0.62),
        s.cross(37, 952, 335, 0.65),
        s.upright(456, 350, 842),
        heart(s, 284),
    )
    yield s.finish(
        "𭝢",
        "二つの丰の間に縦の払い、下に心",
        ink(s.stroke("㇓", 93, 270, 286, 834), 14, 4),
        s.cross(68, 393, 702, 0.49),
        s.cross(52, 383, 555, 0.5),
        slope(s, 53, 367, 380, 488),
        ink(s.stroke("㇓", 313, 268, 536, 822), 13, 5),
        s.upright(706, 275, 838),
        *[s.cross(557, 933, y, 0.5) for y in (362, 521, 680)],
        heart(s, 253),
    )
    yield s.finish(
        "𭝷",
        "心偏と大、日と小",
        mind(s, 274),
        s.part("大", 14054, 279, 421, 959, 838),
        s.part("日", 20195, 410, 204, 838, 477),
        ink(s.part("小", 15709, 319, -78, 949, 167), 4, 4),
    )
    yield s.finish(
        "𭞐", "尸に十、内側に思", *ridge(s), s.part("思", 17656, 210, -71, 951, 366)
    )
    yield s.finish(
        "𭞥",
        "心偏と尸と十の下に匆",
        mind(s, 279),
        *ridge(s, 262, 962),
        s.part("匆", 11542, 408, -74, 951, 368),
    )
    yield s.finish(
        "𭟁",
        "心偏に文と冖、その中に見",
        mind(s, 263),
        s.part("文", 20020, 305, 474, 927, 842),
        veil(s, 288, 295, 958, 457),
        s.part("見", 37298, 322, -74, 963, 355),
    )
    yield s.finish(
        "𭟄",
        "言の左右に幺と下に心",
        thread(s, 36, 279, 279, 822),
        thread(s, 728, 279, 969, 822),
        s.part("言", 37503, 302, 281, 712, 840),
        heart(s, 243),
    )
    yield s.finish(
        "𭟞",
        "心偏。右の立の頭に横画二本。下は中と口、その下に心",
        mind(s, 275),
        *stacked_mouths(
            s,
            (309, 573, 963, 842),
            (403, 385, 895, 539),
            (365, 180, 920, 352),
            626,
            bar=True,
        ),
        s.part("億", 10730, 304, -75, 969, 146, keep=(0, 1, 2, 3)),
    )


def flat(s):
    p = s.glyph("戈", 18525)[1]
    q = (
        p[:4]
        + [
            line(916, 537),
            curve((931, 537), (941, 544), (943, 553)),
            curve((913, 578), (881, 608), (853, 628)),
            line(810, 566),
        ]
        + p[8:13]
        + [line(47, 566), line(55, 537)]
        + p[15:]
    )
    return q


def pikes(s):
    q = flat(s)
    yield s.finish(
        "𭟮",
        "戈の横を水平にし左に一",
        q,
        s.glyph("戈", 18525)[0],
        s.cross(59, 398, 254, 0.52),
    )
    p = s.glyph("戈", 18525)[1]
    yield s.finish(
        "𭟶",
        "左は折れと口と月、右は戈の横を省く",
        s.upright(92, 410, 829),
        s.cross(119, 558, 455, 0.49),
        s.part("口", 11898, 220, 507, 566, 798),
        s.part("月", 20657, 132, -75, 485, 405),
        fit([p[:4] + p[8:13] + p[15:], s.glyph("戈", 18525)[0]], 537, -78, 973, 830),
    )
    yield s.finish(
        "𭟹",
        "冫の右に丷と戊を置き、中は㠯",
        ink(drop(s, 46, 394, 201, 601), 14, 3),
        slope(s, 28, 91, 259, 274),
        *[ink(p, 13, 5) for p in dyad(s, 298, 658, 545, 814)],
        s.part("戊", 18528, 206, -76, 965, 842),
        ink(s.part("㠯", 3622, 362, 87, 565, 552), 2, 5),
    )
    yield s.finish(
        "𭟾",
        "尸に十と豆、右は戈",
        *ridge(s, 43, 543),
        s.cross(192, 529, 309, 0.42),
        s.part("口", 11898, 228, 117, 516, 271),
        drop(s, 245, 17, 329, 102),
        ink(s.stroke("㇒", 397, 6, 495, 116), 5, 2),
        slope(s, 156, -60, 545, 46),
        s.part("戈", 18525, 490, -71, 967, 832),
    )
    yield s.finish(
        "𭠉",
        "肩の上部と令、下は山",
        s.part("肩", 32456, keep=(0, 1, 2)),
        s.part("令", 9833, 192, 106, 946, 414),
        s.part("山", 15875, 232, -72, 911, 103),
    )
    yield s.finish("𭠍", "戈の横を水平にし点を省く", flat(s))
    yield s.finish(
        "𭠠",
        "左右に干、左は提、右は下",
        s.cross(67, 451, 737, 0.47),
        s.cross(60, 466, 515, 0.54),
        slope(s, 61, 143, 440, 324),
        ink(s.stroke("㇓", 123, -75, 317, 757), 13, 3),
        s.cross(495, 951, 738, 0.56),
        s.cross(520, 948, 542, 0.52),
        s.cross(481, 964, 345, 0.53),
        s.post(686, -75, 757),
        drop(s, 729, 81, 912, 278),
    )


def branch(s, x, b, r, t):
    _a, p = s.glyph("支", 19889)
    q = (
        [start(268, 362), line(338, 347), line(372, 442), line(703, 442)]
        + p[15:19]
        + [line(382, 471), line(435, 645)]
        + p[21:25]
        + [
            line(443, 674),
            line(482, 790),
            curve((509, 792), (518, 803), (521, 817)),
            line(426, 837),
            line(375, 674),
            line(57, 674),
            line(66, 645),
            line(365, 645),
            END,
        ]
    )
    v = (
        [start(291, 307), line(275, 295), curve((314, 259), (387, 198), (470, 154))]
        + p[8:16]
        + [
            line(703, 442),
            curve((662, 348), (575, 228), (510, 188)),
            curve((438, 227), (349, 277), (291, 307)),
            END,
        ]
    )
    return fit([q, v, drop(s, 586, 709, 775, 812)[0]], x, b, r, t)


def marks(s):
    yield s.finish(
        "𭢅",
        "與の中にヨと縦、下は手",
        s.upright(145, 431, 775),
        s.upright(271, 541, 689),
        s.upright(394, 520, 816),
        s.cross(418, 646, 694, 0.43),
        s.upright(394, 424, 496),
        s.bend(428, 568, 420, 583, 52),
        s.bend(703, 806, 414, 759, 55),
        solid(732, 550, 821, 575),
        solid(732, 642, 820, 668),
        s.cross(36, 960, 424, 0.57),
        ink(s.stroke("㇒", 53, 217, 366, 438), 9, 6),
        ink(s.stroke("㇏", 664, 231, 956, 425), 8, 8),
        s.part("手", 18640, 144, -78, 821, 298),
    )
    yield s.finish("𭣔", "支の横を払う形にして上に点", branch(s, 43, -72, 957, 838))
    yield s.finish(
        "𭣚",
        "左は昔、右は支に点",
        s.part("昔", 20267, 43, 25, 503, 825),
        branch(s, 489, -76, 964, 826),
    )
    yield s.finish(
        "𭤂",
        "右に攵、左は白に一と夂",
        s.part("白", 27572, 83, 369, 463, 839),
        s.cross(47, 496, 298, 0.49),
        fit(
            [s.glyph("夕", 14028)[0][:4] + s.glyph("夕", 14028)[0][6:]],
            37,
            -78,
            489,
            330,
        ),
        drop(s, 169, -29, 448, 142),
        knock(s, 486),
    )
    yield s.finish(
        "𭤋",
        "果の上を口にして下に女、右は支と点",
        s.part("口", 11898, 64, 548, 474, 780),
        solid(225, 448, 279, 839),
        s.part("木", 20718, 36, 268, 492, 545),
        ink(s.part("女", 14180, 46, -69, 496, 235), 4, 3),
        branch(s, 491, -74, 959, 839),
    )
    p, *q = s.glyph("嚴", 13050)
    p = (
        p[:13]
        + [
            line(453, 440),
            curve((467, 442), (478, 446), (485, 453)),
            line(418, 511),
            line(385, 476),
        ]
        + p[18:20]
        + [line(392, 446), line(370, 370)]
        + p[22:]
    )
    yield s.finish(
        "𭤏",
        "縦二本と广、下は嚴に似た折れ",
        p,
        *q[:5],
        s.upright(239, 631, 790),
        s.upright(368, 634, 836),
        s.upright(499, 530, 829),
        people(s, 627, 581, 890, 808),
    )


def draw(original):
    s = Drawing(original)
    yield from court(s)
    yield from bows(s)
    yield from thoughts(s)
    yield from pikes(s)
    yield from marks(s)
