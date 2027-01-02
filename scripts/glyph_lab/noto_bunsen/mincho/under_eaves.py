"""Compounds of 尸, enclosures and sprouts."""

from .alternates import remap
from .brine import cross_panel
from .crossed_hands import again
from .fragments import fit, solid
from .lips import drop
from .mouths import low, mouth
from .partners import people
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from under(s)
    yield from under2(s)
    yield from sides(s)
    yield from lines(s)
    yield from steps(s)
    yield from chambers(s)
    yield from growth(s)


def shelter(s, x=34, b=-78, r=913, t=818):
    return s.part("㞔", 3453, x, b, r, t, keep=(2, 3))


def jets(s):
    return s.part("犀", 25784, keep=(0, 1, 2, 3, 4, 5, 6))


def twos(s, x=244, y=343, r=944, t=568):
    return s.part("犀", 25784, x, y, r, t, keep=(0, 1, 2, 3))


def under(s):
    yield s.finish(
        "𡱓",
        "尸の中に云と几",
        shelter(s),
        s.part("云", 9707, 220, 208, 955, 562),
        s.part("几", 11093, 175, -77, 963, 208),
    )
    yield s.finish(
        "𡱕",
        "四つの短い横、中央を長く曲げて一を通す",
        shelter(s),
        twos(s),
        s.cross(145, 962, 194, 0.61),
        s.stroke("㇟", 515, -53, 952, 579),
    )
    yield s.finish("𡱡", "尸に耳", shelter(s), s.part("耳", 32218, 203, -76, 964, 557))
    yield s.finish(
        "𡱦",
        "尸の中に二点のしんにょう。止の左の縦画は曲げて右へ",
        shelter(s),
        ink(s.part("辿", 40077, 217, -64, 968, 562, keep=(0, 1, 3)), 4, 2),
        s.stroke("㇄", 466, 92, 926, 483),
        s.upright(645, 99, 565, 58),
        s.cross(680, 927, 338, 0.59),
    )
    yield s.finish(
        "𡱧", "犀の下を九にする", jets(s), s.part("九", 9638, 204, -74, 953, 342)
    )
    yield s.finish(
        "𡱲",
        "尸に从、下を凢",
        shelter(s),
        people(s, 214, 259, 555, 560),
        people(s, 575, 264, 942, 574),
        s.part("凢", 11096, 220, -77, 967, 240),
    )


def under2(s):
    yield s.finish(
        "𡱴",
        "尸の下に三つのく、その下に水",
        shelter(s),
        s.part("巛", 16651, 224, 339, 919, 572),
        s.part("水", 22927, 206, -75, 964, 334),
    )
    yield s.finish(
        "𡲂",
        "上部を開いた囲いと尸、右に且",
        s.upright(119, 535, 833, 55),
        s.upright(385, 535, 833, 57),
        solid(146, 640, 398, 670),
        shelter(s, 51, -77, 474, 492),
        s.part("且", 9541, 415, -44, 964, 821),
    )
    yield s.finish(
        "𡲖",
        "尸の中に囲いと交差、四点",
        shelter(s),
        *cross_panel(s, 269, -75, 956, 584),
    )
    yield s.finish(
        "𡲗",
        "尸に犬と出",
        shelter(s),
        s.part("犬", 25855, 235, 265, 956, 586),
        s.part("出", 11127, 307, -77, 873, 307),
    )
    yield s.finish(
        "𡲘", "犀の下を水とする", jets(s), s.part("水", 22927, 183, -76, 954, 344)
    )


def sides(s):
    yield s.finish(
        "𡲞",
        "上に丷と尸と几、右に古",
        drop(s, 98, 666, 187, 814),
        ink(s.stroke("㇒", 270, 648, 420, 827), 7, 4),
        shelter(s, 40, -74, 466, 647),
        s.part("几", 11093, 158, -70, 501, 379),
        s.part("古", 11899, 476, -75, 954, 830),
    )
    yield s.finish(
        "𡲠",
        "左に尸と口、右に戸と又",
        s.part("尸", 15778, 35, -72, 444, 792),
        mouth(s, 166, -71, 429, 343),
        s.part("戸", 18596, 451, 97, 958, 831),
        again(s, 557, -68, 963, 292),
    )
    yield s.finish(
        "𡲡",
        "左に凵と尸と刀、右に人の下を横で受ける曲がり",
        *[s.upright(x, 598, 826, 56) for x in (112, 376)],
        solid(129, 621, 425, 648),
        shelter(s, 51, -74, 477, 530),
        s.part("刀", 11138, 132, -80, 457, 249),
        s.stroke("㇄", 500, -46, 957, 833),
        ink(s.part("人", 9779, 619, 213, 961, 807), 6, 3),
        s.cross(606, 941, 109, 0.58),
    )
    yield s.finish(
        "𡲮",
        "上を一画突き出した囲いに交差、下に比",
        shelter(s),
        mouth(s, 275, 244, 889, 533),
        ink(s.stroke("㇒", 400, 485, 560, 597), 8, 3),
        ink(s.part("㐅", 2451, 356, 301, 766, 454), 6, 6),
        s.part("比", 22767, 208, -77, 964, 223),
    )


def narrow(s, y=244):
    return [
        shelter(s),
        people(s, 224, y + 81, 518, 570),
        people(s, 636, y + 82, 931, 572),
        s.upright(556, y + 16, 578, 56),
        s.cross(219, 945, y + 5, 0.61),
    ]


def lines(s):
    yield s.finish(
        "𡲯",
        "从の中央に縦と横、下は収の下の形",
        *narrow(s, 261),
        *fit(
            [u for p in low(s) for u in ([p] if p[0][0] == "moveTo" else p)],
            182,
            -77,
            956,
            227,
        ),
    )
    yield s.finish(
        "𡲱",
        "从の中央に縦と横、下は廾",
        *narrow(s),
        s.part("川", 16653, 178, -76, 452, 219, keep=(0,)),
        s.upright(677, -76, 223, 59),
        s.cross(184, 544, 70, 0.53),
        s.cross(559, 968, 70, 0.52),
    )
    yield s.finish(
        "𡲶",
        "犀の上部の中央を曲げて下を出とする",
        shelter(s),
        twos(s, 229, 406, 891, 568),
        s.stroke("㇟", 508, 265, 964, 573),
        s.part("出", 11127, 256, -79, 916, 229),
    )
    yield s.finish(
        "𡲻",
        "尸に一と口、下に吊",
        shelter(s),
        s.cross(215, 954, 532, 0.52),
        mouth(s, 302, 330, 860, 482),
        s.part("吊", 11945, 242, -77, 958, 313),
    )
    yield s.finish(
        "𡲼",
        "左上の尸の下に毛と亥",
        s.part("尾", 15786, 38, -79, 468, 820, keep=(0, 1)),
        s.stroke("㇟", 315, -60, 946, 376),
        cap(s, 178, 490, 425),
        *[s.stroke("㇀", 172, y, 474, y + 99) for y in (66, 187)],
        s.part("亥", 9740, 500, 112, 941, 833),
    )


def four(s, b=129):
    return [people(s, x, y, x + 254, y + 175) for x in (245, 656) for y in (b, b + 191)]


def steps(s):
    yield s.finish(
        "𡳐",
        "履の右に舟の一部と夊",
        s.part("履", 15852, keep=(0, 1, 2, 3)),
        s.part("舟", 33254, 448, 232, 968, 564),
        ink(s.part("夊", 14000, 382, -74, 960, 211), 4, 5),
    )
    yield s.finish(
        "𡳑",
        "中央に縦、四人と壬",
        shelter(s),
        cap(s, 243, 873, 568),
        solid(552, -47, 612, 502),
        *four(s, 80),
        s.cross(211, 944, 6, 0.53),
        s.cross(151, 961, -64, 0.58),
    )
    yield s.finish(
        "𡳘",
        "一の下に四人を置き山で囲う",
        shelter(s),
        s.cross(219, 951, 523, 0.59),
        s.part("山", 15875, 242, -70, 946, 486),
        *[people(s, x, y, x + 181, y + 178) for x in (320, 660) for y in (77, 267)],
    )
    p = s.stroke("㇆")
    yield s.finish(
        "𡳚",
        "尸の下に折れ、國を収める",
        shelter(s),
        fit(
            [
                remap(
                    p,
                    lambda x, y: (
                        x + round((675 - x) * 0.48) if 450 < x < 675 and y < 111 else x,
                        y,
                    ),
                )
            ],
            215,
            -71,
            962,
            561,
        ),
        s.part("國", 13200, 249, 4, 775, 425),
    )


def chambers(s):
    yield s.finish(
        "𡳟",
        "局の下を短くし、下部に三横、曲げと日",
        shelter(s),
        s.stroke("㇆", 205, 246, 953, 563),
        mouth(s, 267, 300, 612, 440),
        s.upright(248, -78, 239, 60),
        s.cross(279, 465, 172, 0.46),
        *[s.cross(278, 468, y, 0.42) for y in (9, 90)],
        s.stroke("㇟", 496, -47, 965, 262),
        s.part("日", 20195, 636, 33, 871, 226),
    )
    yield s.finish(
        "𡳡",
        "从を縦と横で分けて下に艸",
        *narrow(s),
        s.part("艸", 33467, 202, -78, 966, 214),
    )
    yield s.finish(
        "𡳴",
        "亡と口、左に月、中央に廿と尸、右は凡",
        s.part("羸", 31949, keep=(7, 8, 9)),
        s.part("月", 20657, 45, -68, 332, 365),
        s.part("廿", 17159, 351, 182, 632, 376),
        s.part("尸", 15778, 351, -56, 625, 166),
        s.part("凡", 11094, 610, -69, 964, 366),
    )
    yield s.finish(
        "𡳻",
        "尸と目を三つ置く",
        shelter(s),
        s.part("目", 27746, 309, 299, 835, 583),
        *[
            v
            for x in (173, 562)
            for v in (
                s.part("尸", 15778, x, -74, x + 369, 270),
                s.part("目", 27746, x + 121, -79, x + 347, 94),
            )
        ],
    )


def growth(s):
    yield s.finish(
        "𡳾",
        "左右と中央の縦、中央を右に曲げる",
        s.upright(157, 172, 738),
        s.upright(791, 172, 738),
        solid(201, 276, 828, 306),
        s.stroke("㇟", 465, -60, 948, 834),
    )
    yield s.finish(
        "𡳿",
        "中央の縦と左右に高さの異なる横、下に一",
        s.upright(467, 10, 840),
        s.upright(141, 160, 745),
        s.upright(784, 319, 731),
        solid(178, 207, 493, 237),
        solid(496, 387, 831, 418),
        s.cross(44, 960, 5, 0.78),
    )
    yield s.finish(
        "𡴂",
        "左の䶹に右の曲がりを配す",
        s.part("䶹", 61744, 45, -79, 465, 836),
        s.upright(538, 203, 711, 55),
        s.upright(869, 203, 715, 54),
        solid(566, 264, 893, 291),
        s.stroke("㇟", 684, -55, 965, 828),
    )
