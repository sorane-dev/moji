"""Women, children and shelter."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, line, remap, start
from .brine import column, salt_boxes
from .closed_turns import loop as snake_loop
from .crosses import upper
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .outstretched import branches, broad
from .partners import net, people, skirt, woman
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from more(s)
    yield from women(s)
    yield from last(s)
    yield from sons(s)
    yield from children(s)
    yield from house(s)
    yield from eaves(s)


def more(s):
    yield s.finish(
        "𡢜",
        "広い屋根の下に祢と女を置く",
        s.part("广", 16900, 38, -75, 953, 838),
        s.part("礻", 28688, 207, 258, 482, 630),
        s.part("尔", 15717, 451, 263, 939, 630),
        skirt(s, 298, 214, 968),
    )
    yield s.finish(
        "𡢯",
        "女に二組の十、折れから出る三横と土、下に女",
        woman(s, 325),
        *[
            v
            for x in (348, 673)
            for v in (s.upright(x + 96, 632, 840, 50), s.cross(x, x + 261, 711, 0.46))
        ],
        s.post(398, 396, 615, 54, True),
        *[s.cross(437, 910, y, 0.45) for y in (415, 493, 574)],
        ink(s.part("土", 13234, 354, 244, 954, 449), 1, 3),
        skirt(s, 229, 328, 951),
    )
    yield s.finish(
        "𡢴",
        "横と大の払い、内に丷、日、下に火",
        woman(s, 313),
        broad(s, 515, 290, 965, 842),
        drop(s, 314, 590, 379, 659),
        ink(s.stroke("㇒", 783, 574, 900, 662), 8, 7),
        s.part("日", 20195, 432, 294, 838, 535),
        ink(s.part("火", 24711, 277, -73, 965, 278), 5, 5),
    )
    yield s.finish(
        "𡣀",
        "左に阝、右に広い屋根と夾、下に女",
        s.part("限", 42987, 70, 244, 319, 815, keep=(3,)),
        s.part("广", 16900, 304, 275, 938, 838),
        s.part("夾", 14086, 434, 261, 962, 617),
        skirt(s, 224),
    )
    yield s.finish(
        "𡣃",
        "女、上の囲いに交差と四点、下は月",
        woman(s, 360),
        *column(s, 394, 391, 955, 826, -77),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡣣",
        "女と八、内に丷と折れと二横と人、下に目",
        woman(s, 347),
        ink(s.stroke("㇒", 344, 647, 523, 834), 6, 5),
        drop(s, 779, 651, 931, 820),
        drop(s, 472, 627, 562, 716),
        ink(s.stroke("㇒", 702, 637, 808, 730), 5, 4),
        s.bend(367, 853, 378, 611, 54),
        s.cross(351, 966, 476, 0.54),
        solid(422, 397, 897, 427),
        ink(fit([p[:3] + p[5:13] + p[17:]], 326, 271, 974, 847), 1, 2),
        s.part("目", 27746, 447, -77, 870, 329),
    )


def women(s):
    yield s.finish(
        "𡣬",
        "女の右に二つの罒、下を厂と大にする",
        woman(s, 368),
        *net(s, 436, 572, 938, 823),
        s.part("厂", 11750, 306, -71, 965, 550),
        *net(s, 535, 271, 934, 454),
        branches(s, 455, -76, 963, 281),
    )
    yield s.finish(
        "𡣯",
        "女の右、小と隹、戈を右に添える",
        woman(s, 314),
        s.part("小", 15709, 354, 569, 677, 834),
        s.part("隹", 43176, 302, -80, 663, 522),
        s.part("戡", 18557, 672, -74, 961, 842, keep=(0, 6)),
    )
    yield s.finish(
        "𡣼",
        "左上に亠と从、二横と丿、右に曲がりと出、下に女",
        s.part("亠", 9730, 47, 738, 457, 835),
        *[people(s, x, 548, x + 181, 713) for x in (65, 263)],
        s.cross(68, 451, 477, 0.43),
        s.cross(38, 470, 382, 0.45),
        s.part("川", 16653, 58, 243, 309, 483, keep=(0,)),
        s.part("丮", 9574, 490, 300, 959, 825, keep=(0,)),
        s.part("出", 11127, 512, 303, 766, 709),
        skirt(s, 267),
    )
    yield s.finish(
        "𡣿",
        "臼の間に古、八と人を経て下を女とする",
        s.part("叟", 11889, 82, 512, 313, 827, keep=(3,)),
        s.part("古", 11899, 342, 509, 665, 840),
        s.part("叟", 11889, 690, 505, 934, 822, keep=(0,)),
        ink(s.part("八", 10910, 91, 337, 917, 465), 6, 6),
        ink(s.part("𠆢", 59434, 49, 207, 961, 411), 4, 6),
        skirt(s, 210),
    )


def last(s):
    yield s.finish(
        "𡤲",
        "女偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        woman(s, 326),
        *salt_boxes(s, 375, 949, 427, 834),
    )
    yield s.finish(
        "𡤸",
        "女の右に豐と刀、下に巴",
        woman(s, 316),
        s.part("艷", 33465, 313, -61, 675, 841, keep=(0, 1, 2, 3, 4, 5)),
        s.part("刀", 11138, 696, 538, 962, 817),
        s.part("巴", 16687, 711, -61, 966, 489),
    )


def sons(s):
    yield s.finish(
        "𡤼",
        "左に一、右に了",
        [start(47, 371), line(55, 341), line(510, 341), line(510, 371), END],
        s.part("了", 9694, 189, -73, 863, 793),
    )
    yield s.finish(
        "𡤾",
        "子の右下に二つの横画",
        s.part("子", 15340),
        s.cross(600, 895, 251, 0.61),
        s.cross(595, 918, 122, 0.67),
    )
    yield s.finish(
        "𡥀",
        "子の両側に八",
        s.part("子", 15340),
        ink(s.stroke("㇒", 46, -9, 355, 312), 5, 4),
        drop(s, 622, 38, 932, 277),
    )
    a = s.glyph("子", 15340)[0]
    yield s.finish(
        "𡥇",
        "上に十、子を両側から丿と縦で挟む",
        s.upright(464, 566, 838),
        s.cross(43, 954, 706, 0.74),
        s.part("川", 16653, 48, -75, 223, 505, keep=(0,)),
        s.upright(806, -70, 509),
        fit([a[:17] + [line(917, 371), line(917, 401)] + a[21:]], 161, -79, 869, 617),
    )
    yield s.finish(
        "𡥉",
        "交差の下に左払い、横から子をつなぐ",
        ink(s.part("㐅", 2451, 215, 616, 830, 824), 3, 7),
        s.cross(38, 954, 516, 0.72),
        ink(s.stroke("㇒", 36, 121, 536, 625), 4, 4),
        s.part("子", 15340, 162, -75, 932, 449),
    )
    yield s.finish(
        "𡥋",
        "卜と厂の中に子",
        *upper(s, 447, 591, 858, 839),
        s.part("厂", 11750, 55, -73, 931, 650),
        s.part("子", 15340, 286, -74, 910, 511),
    )


def sons_row(s, b, t):
    return [
        *[
            ink(s.part("孫", 15378, x, b, x + 295, t, keep=(4,)), 0, 5)
            for x in (39, 344)
        ],
        ink(s.part("子", 15340, 663, b, 965, t), 1, 5),
    ]


def children(s):
    yield s.finish(
        "𡥗",
        "乃の中に夕を入れ、下に子を置く",
        s.part("乃", 9602, 51, 342, 964, 839),
        s.part("夕", 14028, 337, 354, 629, 683),
        s.part("子", 15340, 61, -80, 937, 297),
    )
    yield s.finish(
        "𡥷",
        "尸の中に子を置き二つ並べ、左のみ横画を上げる",
        s.part("尸", 15778, 43, -71, 488, 823),
        s.part("孫", 15378, 146, -77, 435, 404, keep=(4,)),
        s.part("㞌", 3445, 482, -80, 958, 816),
    )
    yield s.finish(
        "𡦷",
        "三つずつの子で日を挟む",
        *sons_row(s, 569, 832),
        s.part("日", 20195, 148, 273, 876, 553),
        *sons_row(s, -75, 232),
    )
    yield s.finish(
        "𡦹",
        "点と外枠、その中は「の」の輪を二つつなぐ",
        s.upright(461, 670, 837),
        s.part("風", 44099, 50, -79, 977, 724, keep=(3,)),
        *loops(s),
    )


def loops(s):
    p, h = s.glyph("の", 1512)

    def lean(x, y):
        return x - round((y - 300) * 0.26), y

    pl = [
        start(532, 695),
        curve((528, 780), (410, 910), (302, 954)),
        line(274, 937),
        curve((347, 873), (398, 786), (427, 683)),
        curve((351, 676), (296, 641), (240, 588)),
        *p[5:9],
        line(527, 653),
        line(629, 653),
        line(629, 695),
        END,
    ]
    paths = ink(
        fit([remap(pl, lean), remap(h, lean)], 264, 89, 503, 612, keep=False), 9, 1
    )
    return [
        *paths,
        *[list(reversedContour(remap(q, lambda x, y: (989 - x, y)))) for q in paths],
    ]


def roof(s, b=541, t=839):
    return s.part("宀", 15418, 39, b, 962, t)


def eight(s, b=-75, t=586):
    return [
        ink(s.stroke("㇒", 41, b, 402, t - 108), 4, 4),
        s.cross(45, 966, 232, 0.8),
        s.cross(341, 663, t - 65, 0.6),
        ink(s.stroke("㇏", 609, b, 963, t - 43), 5, 4),
    ]


def house(s):
    yield s.finish("𡦿", "宀と短い横からの払い、中央に一を通す", roof(s), *eight(s))
    p = s.glyph("丐", 9533)[0]
    yield s.finish(
        "𡧎",
        "宀の下に丐、左を垂直にする",
        roof(s),
        fit(
            [
                [
                    start(273, 617),
                    line(177, 637),
                    line(177, 235),
                    line(190, 235),
                    line(241, 251),
                    line(241, 319),
                ]
                + p[4:33]
                + [line(241, 587), END]
            ],
            147,
            -78,
            924,
            510,
        ),
    )
    p = s.glyph("木", 20718)[0]
    yield s.finish(
        "𡧖",
        "宀と子、中央から左右に払う",
        roof(s),
        s.part("子", 15340, 53, -78, 950, 543),
        ink(
            fit(
                [[start(416, 575)] + p[10:13] + [line(531, 569)] + p[17:21] + [END]],
                43,
                -32,
                961,
                246,
            ),
            5,
            5,
        ),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𡧘",
        "宀と豕の左側、三つの払いを重ねる",
        roof(s),
        fit([[start(559, 710)] + p[3:30] + [END]], 84, -78, 838, 551),
    )
    yield s.finish(
        "𡧥",
        "宀の中に中を置き、その下に鉤を伸ばす",
        roof(s),
        mouth(s, 178, 281, 815, 545),
        s.upright(464, 198, 629),
        s.stroke("㇆", 83, -76, 918, 230),
    )
    yield s.finish(
        "𡧬",
        "宀の内に折れと交差、下に川と曲がり",
        roof(s),
        s.post(153, 255, 513, 63, True),
        s.cross(191, 932, 290, 0.64),
        ink(s.part("㐅", 2451, 302, 350, 780, 590), 6, 4),
        s.part("㠩", 3616, 67, -75, 932, 228, keep=(0, 1, 2)),
    )


def eaves(s):
    yield s.finish(
        "𡨈",
        "宀と二本の横、冂に巳を入れる",
        roof(s, 583),
        s.cross(155, 847, 506, 0.6),
        s.post(142, 46, 430, 62, True),
        s.bend(182, 791, 46, 435),
        snake_loop(s, 298, 83, 730, 353, 58),
        s.cross(48, 954, -39, 0.78),
    )
    yield s.finish(
        "𡨉",
        "宀、尺と乇を重ねる",
        roof(s),
        s.part("尺", 15780, 27, 172, 969, 554),
        cap(s, 199, 578, 273),
        s.stroke("㇟", 418, -63, 869, 240),
        s.stroke("㇀", 141, 69, 744, 183),
    )
    yield s.finish(
        "𡨔",
        "宀に十と从と一",
        roof(s),
        s.cross(85, 898, 485, 0.58),
        s.upright(463, -79, 673),
        people(s, 99, 132, 408, 427),
        people(s, 580, 138, 901, 434),
        s.cross(39, 953, 61, 0.69),
    )
    yield s.finish(
        "𡨜",
        "宀の下に二縦と横、左右に点",
        roof(s),
        s.part("川", 16653, 77, -74, 380, 607, keep=(0,)),
        s.upright(647, -78, 611),
        s.cross(36, 963, 374, 0.75),
        drop(s, 114, 421, 229, 528),
        *[ink(s.stroke("㇔", x, 39, x + 124, 293), 16, 4) for x in (357, 497, 781)],
    )
    yield s.finish(
        "𡨨",
        "宀の下の大に丷を添え、下を夕とする",
        roof(s),
        broad(s, 303, 32, 965, 647),
        drop(s, 124, 341, 247, 447),
        ink(s.stroke("㇒", 821, 407, 912, 481), 6, 5),
        s.part("夕", 14028, 93, -75, 797, 411),
    )
