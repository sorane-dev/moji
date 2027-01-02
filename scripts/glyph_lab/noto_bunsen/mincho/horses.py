"""Scent, horse radicals and mounts."""

from .alternates import line, shift
from .boars import parade
from .canes import angle
from .forests import work
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .outstretched import broad
from .partners import people
from .pits import pit
from .post_forms import lance, narrow, opening, sloping_head
from .silk import cord
from .singles import Drawing, ink
from .soils import cap
from .towns import slope
from .walking import high, tight


def horse(s, r=474):
    return s.part("騎", 44809, 29, -69, r, 819, keep=(0, 1, 2, 3, 8, 9, 10, 11))


def mount(s, t=487, x=78, r=941):
    return s.part("罵", 31825, x, -75, r, t, keep=(0, 1, 2, 3, 8, 9, 10, 11))


from .trails import move


def halberd(s):
    a, p = s.part("㦶", 4028, keep=(0, 2))
    stem = (
        p[:7]
        + [line(80, 682), line(90, 653)]
        + p[9:11]
        + shift(p[11:13], 46, 0)
        + p[13:]
    )
    return fit([a, stem], 402, -75, 973, 842)


def scent(s):
    yield s.finish(
        "𩠟",
        "首と巳、その下に个",
        s.part("首", 44610, 50, 377, 492, 840),
        s.part("巳", 16686, 553, 399, 953, 792),
        ink(s.part("个", 9570, 44, -70, 964, 391), 4, 4),
    )
    yield s.finish(
        "𩠷",
        "镸の右に彡と犮、下は首",
        s.part("镸", 42685, 66, 403, 473, 842),
        ink(s.part("彡", 17356, 495, 671, 954, 839), 7, 8),
        ink(s.part("犮", 25857, 485, 401, 961, 628), 6, 4),
        s.part("首", 44610, 73, -78, 950, 373),
    )
    yield s.finish(
        "𩡀",
        "香の右に中の縦と二つの払い",
        s.part("香", 44613, 26, -62, 443, 833),
        pit(s, 506, 930, 771, 519),
        s.upright(688, -76, 836),
        ink(s.stroke("㇓", 442, -37, 613, 433), 8, 4),
        ink(s.stroke("㇏", 786, -39, 963, 451), 7, 4),
    )
    yield s.finish(
        "𩡍",
        "禾と日の間に水の四画、右は犬",
        s.part("禾", 28945, 33, 539, 516, 833),
        s.stroke("㇚", 107, 230, 326, 535),
        slope(s, 60, 231, 280, 344),
        drop(s, 93, 362, 221, 503),
        ink(s.stroke("㇒", 346, 385, 440, 497), 8, 5),
        drop(s, 319, 243, 478, 364),
        *high(s, 99, -73, 433, 203),
        s.part("犬", 25855, 449, -73, 965, 807),
    )
    yield s.finish(
        "𩡑",
        "亠と日と夕、右に香",
        bar(s, 39, 687, 454, 837),
        *high(s, 83, 314, 421, 650),
        s.part("夕", 14028, 39, -62, 471, 359),
        s.part("香", 44613, 453, -77, 966, 836),
    )
    yield s.finish(
        "𩡥",
        "香、右に横と中、缶の入る囲いと小",
        s.part("香", 44613, 30, -53, 448, 831),
        s.cross(426, 955, 733, 0.55),
        *tight(s, 481, 490, 911, 704),
        s.upright(669, 480, 838),
        *tight(s, 452, 155, 939, 485),
        s.part("缶", 31707, 542, 239, 832, 416),
        s.part("小", 15709, 428, -75, 969, 216),
    )


def tree(s, x, b, r, t):
    return [
        cap(s, x + 24, r - 20, t),
        s.upright((x + r) // 2 - 30, b, t - 62),
        *parade(s, x, b + 13, r, t - 130, 51),
    ]


def mounted(s):
    yield s.finish(
        "𩤺", "臾の下に馬", s.part("臾", 33189, 54, 437, 949, 835), mount(s, 497)
    )
    yield s.finish(
        "𩥽",
        "馬偏に二点のしんにょうと余",
        horse(s, 372),
        fit(move(s), 390, -69, 968, 804),
        s.part("余", 9994, 547, 92, 969, 841),
    )
    yield s.finish(
        "𩦡", "與の下に馬", s.part("與", 33203, 32, 360, 961, 839), mount(s, 444)
    )
    yield s.finish(
        "𩡧",
        "馬の四点を卌に置き換える",
        s.part("馬", 44660, 144, -69, 961, 825, keep=(4, 5, 6, 7)),
        *[s.upright(x, -71, 193, 55) for x in (109, 249, 391, 532)],
        s.cross(38, 757, 66, 0.57),
    )
    yield s.finish(
        "𩡨",
        "馬の左上に短い払い",
        s.part("馬", 44660, 56, -76, 932, 723),
        ink(s.stroke("㇒", 52, 551, 283, 829), 8, 5),
    )
    yield s.finish(
        "𩡬",
        "馬の右に斜めの屋根と長い払い",
        horse(s, 431),
        cap(s, 447, 893, 824),
        ink(s.stroke("㇏", 552, -76, 961, 746), 10, 5),
    )
    for k, ch in enumerate("𩡱𩡷𩢙"):
        yield s.finish(
            ch,
            "大に馬"
            if k == 0
            else "犬を馬の上に置く"
            if k == 1
            else "大と左右の点を馬に被せる",
            broad(s, 451, 42, 964, 835),
            *(
                [drop(s, 613, 698, 811, 834)]
                if k == 1
                else [
                    drop(s, 103, 505, 259, 654),
                    ink(s.stroke("㇒", 709, 525, 855, 654), 8, 4),
                ]
                if k
                else []
            ),
            mount(s, 548),
        )
    yield s.finish(
        "𩣁",
        "馬偏に内と亏の下の部分",
        horse(s, 445),
        s.part("内", 10949, 465, 367, 940, 826),
        s.part("亏", 9704, 454, -77, 953, 339, keep=(1,)),
    )
    yield s.finish(
        "𩣄",
        "馬偏、厂に匕を二つ重ねる",
        horse(s, 403),
        s.part("厂", 11750, 380, -71, 952, 828),
        *[s.part("匕", 11567, 590, y, 952, y + 341) for y in (-52, 352)],
    )
    yield s.finish(
        "𩣌",
        "馬偏、二本の縦の左右に縦と横",
        horse(s, 440),
        s.upright(503, 173, 672),
        s.upright(633, -29, 832),
        s.upright(764, -31, 832),
        s.upright(892, 175, 668),
        solid(536, 215, 666, 244),
        solid(808, 215, 921, 244),
        s.cross(442, 969, -45, 0.72),
    )
    yield s.finish(
        "𩣛",
        "馬偏、上を払い、左に土、右は匕に縦曲げ",
        horse(s, 401),
        cap(s, 392, 923, 834),
        s.upright(498, 169, 626),
        s.cross(403, 611, 434, 0.42),
        slope(s, 410, 56, 680, 207),
        s.stroke("㇟", 644, -55, 963, 754),
        s.part("匕", 11567, 779, 285, 957, 659),
    )
    yield s.finish(
        "𩣴",
        "馬偏と广に去",
        horse(s, 425),
        s.part("广", 16900, 391, -76, 953, 832),
        s.part("去", 11836, 547, -49, 948, 636),
    )
    yield s.finish(
        "𩤪",
        "馬偏、千に二人と凵",
        horse(s, 433),
        cap(s, 439, 919, 837),
        s.upright(666, -26, 764),
        s.cross(420, 960, 574, 0.54),
        people(s, 435, 222, 641, 552),
        people(s, 749, 232, 964, 548),
        pit(s, 480, 920, 199, -68),
    )
    yield s.finish(
        "𩤫",
        "馬偏、上下の工と折れ",
        horse(s, 440),
        s.bend(433, 844, 407, 784),
        *work(s, 544, 501, 759, 660),
        s.post(451, 139, 456),
        solid(486, 415, 866, 442),
        *work(s, 573, 236, 818, 332),
        s.stroke("㇆", 501, -68, 939, 217),
    )
    yield s.finish(
        "𩤭",
        "馬偏、甲と戈を重ねる",
        horse(s, 396),
        s.part("甲", 26959, 449, -23, 686, 561),
        halberd(s),
    )
    yield s.finish(
        "𩤻",
        "馬偏、爫の下に二横と夫",
        horse(s, 426),
        s.part("爫", 25632, 443, 585, 948, 838),
        s.part("夫", 14061, 417, -70, 969, 614),
        s.cross(424, 961, 521, 0.53),
    )
    for k, ch in enumerate("𩥗𩦁"):
        yield s.finish(
            ch,
            "馬偏、四人を中央の縦の両側に置く"
            if not k
            else "馬偏、四人を中央の縦で分け、下に一",
            horse(s, 404),
            *tree(s, 433, 38 if k else -66, 953, 833),
            *([s.cross(391, 966, -34, 0.67)] if k else []),
        )
    yield s.finish(
        "𩦑",
        "馬偏、二つの工を折れの内側に置く",
        horse(s, 415),
        s.bend(430, 843, 530, 777),
        s.cross(526, 802, 666, 0.44),
        solid(639, 562, 696, 684),
        s.post(458, 134, 576),
        solid(478, 548, 860, 575),
        *work(s, 564, 364, 802, 482),
        s.stroke("㇆", 474, -67, 944, 330),
        *tight(s, 546, 38, 810, 246),
    )
    yield s.finish(
        "𩦛",
        "左の四人に土の横、右に馬",
        *tree(s, 31, 165, 485, 839),
        s.cross(48, 461, 120, 0.48),
        s.upright(224, 23, 215),
        slope(s, 37, -55, 441, 57),
        s.part("馮", 44662, 473, -70, 960, 825, keep=(0, 3, 4, 5, 6, 7, 8, 9)),
    )
    yield s.finish(
        "𩦳",
        "馬偏、立の下に臼と縦曲げ",
        horse(s, 419),
        s.part("立", 29488, 441, 485, 948, 842),
        s.part("𦥑", 60853, 482, -7, 651, 466, keep=(0,)),
        s.part("𦥑", 60853, 742, 33, 906, 454, keep=(1,)),
        s.stroke("㇟", 661, -68, 967, 446),
    )


def ending(s):
    yield s.finish(
        "𩦻",
        "羸の上に人を入れ、下の中央を馬にする",
        *angle(s, 139, 631, 934, 839),
        s.part("銀", 41517, 297, 672, 791, 834, keep=(5,)),
        *tight(s, 210, 431, 852, 607),
        s.part("羸", 31949, 39, -74, 320, 416, keep=(4, 5, 6)),
        s.part("羸", 31949, 682, -74, 960, 416, keep=(2, 3)),
        mount(s, 416, 312, 679),
    )
    yield s.finish(
        "𩧀",
        "馬偏。戈の左上は大。口の下は王で、上を水平、下を右上がりにする",
        horse(s, 352),
        sloping_head(s, 395, 650, 672, 832),
        opening(s, 410, 327, 686, 515),
        narrow(s, 385, -9, 679, 295, False),
        lance(s, 375, -75, 973, 836),
    )
    yield s.finish(
        "𩧕",
        "石と車と石の下に馬",
        *[ink(s.part("石", 28171, x, 390, x + 251, 815), 5, 3) for x in (56, 668)],
        s.part("車", 39684, 325, 386, 652, 834),
        mount(s, 362),
    )
    yield s.finish(
        "𩧖",
        "馬偏に千、左右の四人に糸を付ける",
        horse(s, 389),
        cap(s, 433, 904, 838),
        s.cross(394, 967, 670, 0.56),
        s.upright(648, 342, 782),
        *parade(s, 406, 331, 960, 659, 43),
        cord(s, 399, -76, 955, 351),
    )


def draw(original):
    s = Drawing(original)
    yield from scent(s)
    yield from mounted(s)
    yield from ending(s)
