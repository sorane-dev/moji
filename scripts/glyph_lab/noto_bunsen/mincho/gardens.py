"""Plants and unusual forms in Extensions C and D."""

from .alternates import END, curve, line, shift, start
from .blood import cloth
from .cattle import hound
from .crossed_hands import again, mu
from .fins import fish
from .fragments import fit, solid
from .ghosts import ghost
from .jade import bar
from .jugs import metal
from .leaves import leaf
from .lips import drop
from .moonlight import wood
from .partners import people
from .platters import surround
from .quills import prongs
from .shells import parted
from .singles import Drawing, ink
from .sprouts import shelter
from .streams import river
from .tigers import bug
from .views import footed
from .waterfowl import tail


def bars(s, y):
    return [
        ink(s.stroke("㇓", 274, y, 514, y + 308), 9, 5),
        s.cross(334, 963, y + 165, 0.5),
        *[s.upright(x, y, y + 307, 52) for x in (577, 713, 843)],
    ]


def grass(s):
    yield s.finish(
        "𫉰",
        "分けた草冠、水、両段に一と四つの縦画",
        *leaf(s, 624),
        fit(river(s), 32, -71, 331, 622),
        *bars(s, -72),
        *bars(s, 258),
    )
    yield s.finish(
        "𫊀",
        "草に宀、夕と又を開いて中は且",
        *leaf(s, 668),
        s.part("宀", 15418, 74, 520, 961, 689),
        ink(s.part("夕", 14028, 40, 193, 482, 502), 7, 5),
        again(s, 514, 243, 957, 500),
        s.part("且", 9541, 90, -37, 934, 224),
    )
    yield s.finish(
        "𫊦",
        "虫に丷と縦鉤",
        bug(s, 493),
        drop(s, 497, 490, 678, 774),
        ink(s.stroke("㇒", 722, 489, 953, 825), 9, 6),
        s.stroke("㇚", 564, -74, 837, 545),
    )
    yield s.finish(
        "𫊫",
        "又に丷、下は虫",
        again(s, 42, 411, 966, 821),
        ink(s.stroke("㇔", 162, 390, 309, 596), 14, 6),
        ink(s.stroke("㇒", 650, 397, 821, 626), 5, 4),
        s.part("虫", 35789, 73, -76, 933, 436),
    )
    yield s.finish(
        "𫋾",
        "衣偏と夸、左右に丷",
        cloth(s, 367),
        s.part("夸", 14078, 371, -82, 954, 837),
        drop(s, 379, 484, 488, 620),
        ink(s.stroke("㇒", 831, 480, 955, 598), 6, 5),
    )
    yield s.finish(
        "𫌧", "見と顏", *footed(s, 404), s.part("顏", 43978, 411, 65, 957, 834)
    )
    ps = s.part("电", 26962, 77, -62, 548, 843)
    ps[4] = ps[4][:5] + shift(ps[4][5:13], 411, 0) + ps[4][13:]
    yield s.finish(
        "𫌷", "电の曲がりの上に言", ps, s.part("言", 37503, 541, 68, 945, 843)
    )


def iron(s):
    yield s.finish(
        "𫒜",
        "金に亡、右下に土",
        metal(s, 378),
        s.part("亡", 9732, 374, -49, 958, 839),
        s.part("土", 13234, 572, 63, 941, 538),
    )
    yield s.finish(
        "𫒯",
        "金に厶、下は横並びの二つの口と儿",
        metal(s, 382),
        mu(s, 419, 521, 941, 840),
        s.part("口", 11898, 425, 231, 928, 506),
        solid(638, 280, 675, 464),
        *parted(s, 361, -73, 960, 281),
    )
    yield s.finish(
        "𫓃",
        "金に宀、下に目、一、八",
        metal(s, 364),
        s.part("宀", 15418, 348, 555, 952, 830),
        s.part("目", 27746, 448, 117, 882, 631),
        s.cross(371, 959, 95, 0.49),
        s.part("八", 10910, 354, -77, 957, 69),
    )
    yield s.finish(
        "𫓊",
        "金に止、コ、下に矢の左と又",
        metal(s, 359),
        s.part("止", 22572, 366, 433, 716, 835),
        s.bend(736, 878, 458, 782, 56),
        solid(733, 492, 910, 520),
        s.cross(375, 662, 331, 0.45),
        s.cross(368, 681, 179, 0.46),
        ink(s.stroke("㇓", 333, -76, 572, 359), 9, 4),
        drop(s, 520, 40, 641, 144),
        again(s, 610, -74, 972, 406),
    )
    yield s.finish(
        "𫔟", "門構えに代", s.part("門", 42696), s.part("代", 9832, 189, 3, 810, 436)
    )
    yield s.finish("𫙈", "鬼と八", ghost(s), s.part("八", 10910, 540, 101, 977, 795))
    yield s.finish(
        "𫙪",
        "魚と刀、冂の中に人、下は大",
        fish(s, 404),
        s.part("刀", 11138, 432, 506, 929, 805),
        *surround(s, 282, 519, 475, 950),
        people(s, 546, 282, 858, 460),
        s.part("大", 14054, 394, -76, 963, 314),
    )
    yield s.finish(
        "𫚅",
        "魚と巛、冈、珧",
        fish(s, 409),
        s.part("巛", 16651, 429, 609, 961, 829),
        s.part("冈", 10953, 404, 339, 953, 608),
        s.part("珧", 26341, 404, -79, 961, 363),
    )
    yield s.finish(
        "𫛙",
        "宀と儿の下に禾と萬の下部。鳥の鉤の内側には三点",
        ink(s.part("宀", 15418, 42, 652, 958, 837), 0, 5),
        *parted(s, 66, 615, 920, 735),
        ink(s.part("禾", 28945, 46, 319, 423, 587), 7, 6),
        ink(s.part("萬", 34381, 469, 318, 950, 585, keep=(1, 2, 3, 4, 5)), 5, 1),
        ink(tail(s, 299), 2, 0),
    )


def roof(s):
    return [shelter(s, 532, 839, 39, 963), s.cross(327, 683, 564, 0.54)]


def second(s):
    p = s.glyph("人", 9779)[0]
    return (
        p[:2]
        + [
            line(467, 817),
            curve((429, 481), (342, 162), (41, -60)),
            line(55, -77),
            curve((319, 68), (454, 268), (491, 498)),
            curve((533, 292), (681, 69), (891, -77)),
        ]
        + p[7:9]
        + [curve((612, 183), (525, 370), (505, 546)), line(508, 778), END]
    )


def simple(s):
    p, h = s.glyph("五", 9712)
    q = p[:16] + [
        curve((465, 566), (487, 705), (501, 780)),
        curve((533, 785), (538, 795), (541, 808)),
        line(435, 829),
        curve((417, 681), (392, 553), (368, 426)),
        END,
    ]
    yield s.finish("𫝀", "五の最初の横を省き、中央は斜めの払い", q, h)
    yield s.finish(
        "𫝄", "人の左上に払い", ink(s.stroke("㇒", 64, 303, 371, 840), 14, 7), second(s)
    )
    p = s.glyph("夫", 14061)[0]
    body = (
        [start(449, 443), line(433, 370)]
        + p[3:11]
        + [
            line(510, 373),
            line(523, 454),
            curve((543, 451), (565, 464), (566, 482)),
            line(459, 499),
            END,
        ]
    )
    yield s.finish(
        "𫝅",
        "亠の下、厶の横画を人が貫く",
        bar(s, 40, 623, 946, 837),
        mu(s, 99, 266, 943, 648),
        body,
    )
    yield s.finish(
        "𫝇",
        "人と一、下に中と点",
        *roof(s),
        s.part("中", 9573, 183, -77, 855, 584),
        drop(s, 598, -18, 834, 173),
    )
    yield s.finish(
        "𫝉",
        "人と一、ヨに左払いと口",
        *roof(s),
        *prongs(s, 127, 221, 864, 503),
        ink(s.stroke("㇒", 42, 45, 494, 516), 12, 4),
        s.part("口", 11898, 310, -79, 855, 208),
    )
    yield s.finish(
        "𫝖",
        "厂の上に短い勹、内部は二本の縦画と八",
        s.part("厂", 11750, 60, -73, 949, 607),
        s.stroke("㇒", 37, 473, 335, 836),
        s.stroke("㇆", 270, 621, 755, 789),
        s.bend(201, 797, 220, 471, 61),
        solid(196, 252, 831, 281),
        *[s.upright(x, -74, 482) for x in (390, 570)],
        s.stroke("㇒", 145, -56, 350, 217),
        ink(s.stroke("㇏", 695, 12, 943, 215), 8, 4),
    )
    yield s.finish(
        "𫝗",
        "厂の中に白と子",
        s.part("厂", 11750, 40, -73, 962, 814),
        s.part("白", 27572, 299, 373, 888, 742),
        s.part("子", 15340, 222, -73, 948, 353),
    )
    yield s.finish(
        "𫝲",
        "尸に九と点",
        s.part("尸", 15778, 39, -76, 952, 824),
        s.part("九", 9638, 216, -69, 957, 478),
        drop(s, 736, 234, 935, 457),
    )
    yield s.finish(
        "𫞊",
        "木に厂と方",
        wood(s, 335),
        s.part("𠂆", 59411, 289, -73, 952, 838),
        s.part("方", 20103, 422, -71, 967, 688),
    )
    yield s.finish(
        "𫞕",
        "氏の右上に点",
        s.part("氏", 22867, 59, -77, 946, 820),
        drop(s, 672, 527, 883, 703),
    )
    yield s.finish(
        "𫞖",
        "民の右に点",
        s.part("民", 22872, 48, -75, 942, 829),
        drop(s, 859, 400, 979, 560),
    )


def final(s):
    yield s.finish(
        "𫞙",
        "水と共、廾の下に点",
        river(s, 302),
        s.part("共", 10923, 311, 338, 957, 831, keep=(2, 3)),
        ink(s.stroke("㇒", 294, 159, 531, 376), 10, 4),
        s.stroke("㇏", 729, 166, 974, 374),
        s.part("卄", 11664, 341, -76, 925, 233),
        drop(s, 775, -12, 925, 110),
    )
    a, b, c, d, e, p, g, h = s.glyph("為", 24869)
    q = p[:2] + [line(390, 594)] + p[5:30] + [line(472, 624)] + p[31:]
    yield s.finish(
        "𫞟",
        "為の上部、横を省き払いを加える",
        a,
        b,
        c,
        d,
        e,
        q,
        g,
        h,
        ink(s.stroke("㇒", 542, 607, 808, 833), 14, 5),
    )
    p = s.glyph("亥", 9740)[1]
    q = s.glyph("衣", 36646)[0]
    bottom = (
        q[:2]
        + [
            curve((596, 384), (573, 463), (564, 523)),
            line(660, 633),
            line(577, 686),
            curve((472, 521), (201, 344), (35, 257)),
        ]
        + q[16:26]
        + [curve((417, 459), (466, 495), (518, 540))]
        + q[27:]
    )
    yield s.finish(
        "𫞤",
        "犬偏に二つの横画、下は亥と衣の右払い",
        hound(s, 309),
        s.cross(360, 879, 742, 0.61),
        fit([p], 302, 269, 966, 808),
        fit([bottom], 322, -76, 971, 536),
    )
    yield s.finish(
        "𫟎",
        "つながった草冠の下に横に長い折れと川",
        s.part("草", 33916, 48, 641, 951, 838, keep=(0,)),
        s.cross(207, 854, 559, 0.58),
        s.cross(211, 846, 422, 0.52),
        s.stroke("㇄", 180, 289, 896, 615),
        ink(s.stroke("㇓", 53, -72, 287, 238), 9, 5),
        s.upright(461, -43, 238),
        ink(s.stroke("㇟", 668, -60, 944, 222), 13, 10),
    )
    yield s.finish(
        "𫟓",
        "つながった草冠、人と払いと三画の下に口",
        s.part("草", 33916, 48, 654, 951, 838, keep=(0,)),
        shelter(s, 314, 676),
        s.part("乊", 9612, 289, 351, 674, 459, keep=(2,)),
        ink(drop(s, 230, 166, 354, 313), 8, 5),
        ink(drop(s, 400, 166, 525, 319), 9, 5),
        ink(s.stroke("㇒", 602, 131, 757, 336), 12, 7),
        ink(s.part("口", 11898, 222, -74, 803, 172), 10, 6),
    )


def draw(original):
    s = Drawing(original)
    yield from grass(s)
    yield from iron(s)
    yield from simple(s)
    yield from final(s)
