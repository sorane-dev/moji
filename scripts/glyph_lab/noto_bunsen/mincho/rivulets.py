"""Mountain compounds, streams and the carpenter’s square."""

from .alternates import END, curve, line, remap, shift, start
from .chambers import paired
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import people
from .singles import Drawing, ink
from .soils import cap
from .sprouts import mountain, rocks, shelter


def draw(original):
    s = Drawing(original)
    yield from peaks(s)
    yield from peaks2(s)
    yield from hills(s)
    yield from streams(s)
    yield from turns(s)
    yield from nests(s)
    yield from tools(s)


def peaks(s):
    yield s.finish(
        "𡻾",
        "山に囲いと水、下に巾",
        mountain(s, 630),
        mouth(s, 212, 229, 818, 619),
        drop(s, 300, 436, 406, 532),
        ink(s.stroke("㇒", 591, 441, 696, 551), 9, 4),
        s.stroke("㇀", 303, 324, 501, 415),
        drop(s, 517, 337, 712, 419),
        solid(472, 173, 533, 585),
        fit(
            [[*s.glyph("巾", 16701)[0][:23], *s.glyph("巾", 16701)[0][26:]]],
            166,
            -79,
            875,
            216,
        ),
    )
    yield s.finish(
        "𡼘",
        "山が三つ、下に人と今",
        mountain(s, 660),
        *[s.part("山", 15875, x, 460, x + 391, 653) for x in (92, 517)],
        shelter(s, 224, 440),
        s.part("今", 9797, 50, -68, 943, 359),
    )
    yield s.finish(
        "𡼻",
        "左は千に井と凵、右は追の上部",
        cap(s, 57, 481, 825),
        solid(227, -23, 284, 758),
        *[s.cross(31, 508, b, 0.45) for b in (588, 410, 240)],
        *[solid(x, 254, x + 46, 596) for x in (111, 364)],
        s.upright(78, -64, 192, 55),
        s.upright(390, -64, 195, 56),
        solid(95, -29, 410, 1),
        s.part("𠂤", 59418, 527, -70, 937, 832),
    )
    yield s.finish(
        "𡽒",
        "山を二つ、本を二つ並べる",
        *[
            v
            for x in (51, 515)
            for v in (
                s.part("山", 15875, x + 20, 535, x + 408, 830),
                s.part("本", 20722, x, -77, x + 448, 524),
            )
        ],
    )
    yield s.finish(
        "𡽔",
        "山と囲い、四つの人と十",
        mountain(s, 659),
        mouth(s, 134, -76, 888, 628),
        *[people(s, x, y, x + 211, y + 153) for x in (234, 564) for y in (181, 374)],
        s.upright(469, 53, 526),
        s.cross(226, 761, 111, 0.49),
    )
    yield s.finish(
        "𡽭",
        "山の下に厶三つ、人と糸",
        mountain(s, 672),
        s.part("參", 11849, 54, 191, 952, 682, keep=(3, 4)),
        s.part("糸", 30661, 137, -73, 923, 299),
    )


def peaks2(s):
    yield s.finish(
        "𡽷",
        "山、阜と二組の元",
        mountain(s, 610),
        s.part("阜", 42919, 38, -77, 535, 644),
        *[s.part("元", 10845, 517, b, 956, b + 306, keep=(1,)) for b in (-57, 277)],
    )
    yield s.finish(
        "𡽼",
        "山と忄、右に棄",
        mountain(s, 601),
        ink(s.part("忄", 17520, 39, -79, 261, 583), 5, 2),
        s.part("棄", 21337, 290, 300, 946, 579, keep=(0,)),
        *[s.upright(x, 114, 283, 51) for x in (421, 725)],
        s.cross(301, 926, 205, 0.49),
        [
            remap(
                s.part("木", 20718, 286, -74, 961, 295)[0],
                lambda x, y: (x, y if y > 259 else round(y * 0.74 - 17)),
            )
        ],
    )
    yield s.finish(
        "𡾍",
        "山の下、左右に人と日、中央に縦と人",
        mountain(s, 643),
        *[
            v
            for x in (91, 557)
            for v in (
                people(s, x, 435, x + 359, 634),
                s.part("日", 20195, x + 31, 159, x + 319, 433),
            )
        ],
        s.upright(464, -78, 636),
        shelter(s, -53, 218),
    )
    yield s.finish(
        "𡾑",
        "山の右は短い払いと人二つと左",
        rocks(s, 326),
        cap(s, 376, 933, 827),
        solid(620, 382, 678, 749),
        *[people(s, x, b, x + 227, b + 147) for x in (362, 703) for b in (395, 558)],
        s.part("左", 16668, 343, -78, 956, 382),
    )
    yield s.finish(
        "𡿛",
        "山と厂の下に石が三つ、下を木とする",
        mountain(s, 667),
        s.part("厂", 11750, 46, -74, 946, 641),
        ink(s.part("石", 28171, 245, 367, 925, 537), 3, 3),
        *[ink(s.part("石", 28171, x, 172, x + 342, 357), 3, 3) for x in (234, 600)],
        s.part("木", 20718, 203, -74, 957, 210),
    )


def hills(s):
    yield s.finish(
        "𡿤",
        "左に卝と八、日、八、土、右に山と口を二組",
        *paired(s, 47, 510, 693, 840),
        ink(s.part("貝", 38774, 51, 548, 470, 668, keep=(0, 1)), 5, 4),
        s.part("日", 20195, 95, 282, 458, 558),
        ink(s.part("貝", 38774, 44, 122, 491, 262, keep=(0, 1)), 5, 4),
        s.part("圦", 13241, 39, -64, 495, 174, keep=(0,)),
        *[
            v
            for b in (-75, 389)
            for v in (
                s.part("山", 15875, 526, b + 228, 927, b + 433),
                mouth(s, 542, b, 927, b + 203),
            )
        ],
    )
    yield s.finish(
        "𡿦",
        "三つの短い払いと三つの点",
        *[
            v
            for x in (99, 364, 626)
            for v in (
                ink(s.stroke("㇒", x, 455, x + 210, 788), 12, 5),
                drop(s, x + 31, -63, x + 230, 363),
            )
        ],
    )
    yield s.finish(
        "𡿰",
        "上を開いた二横と縦、横の下に巛",
        s.post(222, 366, 773, 66, True),
        s.cross(254, 816, 691, 0.69),
        s.cross(254, 814, 513, 0.6),
        s.cross(46, 953, 356, 0.7),
        ink(s.part("巛", 16651, 93, -76, 916, 299), 6, 9),
    )
    p = s.glyph("用", 26943)
    q = s.glyph("几", 11093)[0]
    yield s.finish(
        "𡿳",
        "巛と用、右の縦を几の曲がりにする",
        current(s),
        fit(
            [*p[:2], p[2][:11] + shift(q[7:19], 157, 1) + p[2][18:], *p[3:]],
            76,
            -76,
            944,
            592,
        ),
    )


def current(s, b=612):
    return s.part("巤", 16665, 101, b, 909, 839, keep=(0, 1, 2))


def streams(s):
    p = s.glyph("止", 22572)[0]
    yield s.finish(
        "𡿽",
        "彡と止の横を上げて右に巛",
        ink(s.part("彡", 17356, 43, 448, 438, 822), 6, 8),
        fit(
            [remap(p, lambda x, y: (x, y + round(x * 0.225) if y < 110 else y))],
            57,
            -72,
            476,
            461,
        ),
        ink(s.part("巛", 16651, 475, -75, 953, 831), 7, 2),
    )
    paths = s.glyph("或", 18544)
    yield s.finish(
        "𡿿",
        "或の左下に巛",
        *paths[1:2],
        fit(paths[:1] + paths[2:4], 66, 307, 513, 581),
        [paths[4][0]]
        + paths[4][1:11]
        + [
            curve((591, 65), (532, -15), (433, -57)),
            line(445, -75),
            curve((549, -26), (611, 48), (654, 133)),
        ]
        + paths[4][14:],
        ink(s.part("巛", 16651, 46, -71, 444, 246), 7, 5),
    )
    yield s.finish(
        "𢀀",
        "巛と臼、中央の縦を曲げて右に出す",
        current(s),
        s.part("叟", 11889, 94, 94, 381, 575, keep=(3,)),
        s.part("叟", 11889, 603, 118, 872, 534, keep=(0,)),
        s.stroke("㇟", 444, -55, 957, 617),
    )
    yield s.finish(
        "𢀂",
        "巛に冂と人、下の囲いに米の上半と左右の払い",
        current(s, 641),
        s.post(165, 367, 591, 58, True),
        s.bend(181, 795, 366, 564),
        people(s, 269, 383, 739, 509),
        s.part("風", 44099, 47, -75, 967, 361, keep=(3,)),
        s.upright(471, -75, 291, 54),
        drop(s, 267, 156, 393, 274),
        ink(s.stroke("㇒", 585, 177, 707, 290), 7, 3),
        ink(s.stroke("㇒", 228, 5, 412, 131), 8, 6),
        drop(s, 578, 31, 727, 132),
    )


def emblem(s, x=147, b=405, r=859, t=841):
    return [
        s.part("巤", 16665, x, b + (t - b) // 2, r, t, keep=(0, 1, 2)),
        ink(s.part("龱", 47430, x, b, r, b + (t - b) // 2 - 14), 2, 6),
    ]


def lower(s):
    return [
        ink(s.part("北", 11571, 73, 241, 927, 404), 1, 5),
        shelter(s, 64, 246),
        s.part("几", 11093, 98, -67, 949, 97),
    ]


def turns(s):
    yield s.finish("𢀇", "巛の下の交差を囲い、北と人と几", *emblem(s, b=434), *lower(s))
    yield s.finish(
        "𢀈",
        "巛の下の交差を囲い、北と縦、その下に冗",
        *emblem(s, b=454),
        ink(s.part("北", 11571, 49, 227, 947, 428), 1, 6),
        s.upright(471, 219, 418, 44),
        s.part("冗", 10974, 40, -68, 960, 196),
    )
    yield s.finish(
        "𢀉",
        "巛と北、中央に囲いと交差、下に向",
        current(s, 644),
        s.part("北", 11571, 39, 341, 279, 605, keep=(0,)),
        s.part("北", 11571, 724, 333, 961, 614, keep=(1,)),
        ink(s.part("龱", 47430, 306, 334, 700, 604), 2, 5),
        s.part("向", 11953, 114, -80, 910, 314),
    )
    yield s.finish(
        "𢀊",
        "巢の右に虍と人",
        s.part("巢", 16663, 29, -77, 448, 838),
        s.part("虎", 35723, 462, -49, 964, 837, keep=(2, 3)),
        ink(s.part("人", 9779, 563, -69, 956, 264), 9, 6),
    )


def nests(s):
    yield s.finish(
        "𢀎",
        "白と巛を組み、上に一つ、下に二つ並べる",
        *[
            v
            for x, b, r, t in (
                (146, 403, 867, 840),
                (62, -77, 479, 380),
                (520, -77, 930, 380),
            )
            for v in (
                ink(s.part("白", 27572, x, b + 184, r, t), 1, 4),
                *[
                    ink(
                        s.part(
                            "巤", 16665, u, b, u + (r - x) // 3 - 12, b + 150, keep=(0,)
                        ),
                        10,
                        8,
                    )
                    for u in (x, x + (r - x) // 3, x + 2 * ((r - x) // 3))
                ],
            )
        ],
    )
    yield s.finish(
        "𢀐",
        "巛の下の囲いの両脇に糸、下は北と人と几",
        *emblem(s, 334, 432, 669),
        *[ink(s.part("糸", 30661, x, 428, x + 251, 814), 4, 3) for x in (54, 694)],
        *lower(s),
    )


def tools(s):
    p, h = s.glyph("五", 9712)
    yield s.finish("𢀑", "五の左の払いを上の横から始める", [start(362, 397)] + p[3:], h)
    yield s.finish(
        "𢀒",
        "工の横から縦を下ろして右に曲げる",
        s.part("工", 16667, 55, 389, 954, 799),
        s.stroke("㇟", 198, -48, 934, 423),
    )
    yield s.finish(
        "𢀓",
        "工に右と左から回る折れを交互に架ける",
        s.part("工", 16667, 70, -34, 929, 788),
        *links(s),
    )
    yield s.finish(
        "𢀝",
        "工と丷、中央の縦を鉤にして右から払う",
        s.cross(106, 872, 755, 0.68),
        s.part("亅", 9693, 292, -74, 565, 779),
        s.cross(61, 950, 443, 0.62),
        drop(s, 174, 502, 333, 690),
        ink(s.stroke("㇒", 635, 526, 860, 712), 8, 5),
        ink(s.stroke("㇒", 49, 55, 721, 399), 4, 1),
    )
    yield s.finish(
        "𢀞",
        "工の下は下の横だけ残す月",
        s.cross(126, 843, 748, 0.65),
        solid(469, 590, 533, 772),
        s.cross(50, 957, 578, 0.68),
        s.part("川", 16653, 62, -76, 315, 502, keep=(0,)),
        s.bend(260, 785, 131, 468),
        solid(242, 303, 812, 331),
        solid(248, 176, 808, 205),
    )


def links(s):
    p = s.stroke("㇟")

    def corner(seq, cx, cy, sx, sy):
        return remap(
            seq, lambda x, y: (cx + round((x - 240) * sx), cy + round((y - 43) * sy))
        )

    a = [
        start(489, 370),
        line(731, 370),
        curve((784, 370), (801, 382), (801, 432)),
        line(801, 523),
        *corner(p[3:4], 801, 588, -0.494, -0.72),
        line(490, 588),
        line(490, 557),
        line(703, 557),
        *corner(p[13:14], 772, 596, -0.52, -0.62),
        line(738, 426),
        curve((738, 409), (731, 402), (703, 402)),
        line(489, 402),
        END,
    ]
    return [a, remap(a, lambda x, y: (1000 - x, 740 - y))]
