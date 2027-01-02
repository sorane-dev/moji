"""Gathering clouds, faces and hides."""

from .alternates import END, line, remap, start
from .boars import curved_hook
from .canes import angle, cane
from .chambers import paired
from .clouds import rain
from .crossed_hands import again
from .forests import crosses
from .fragments import fit, solid
from .groves import grass
from .hollows import good
from .jade import bar
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .outstretched import broad
from .partners import people, skirt
from .pinnacles import flight
from .pits import pit
from .rails import hood
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .summer import foot as late
from .towns import slope
from .walking import high, tight


def hide(s, r=446):
    return s.part("靴", 43595, 35, -78, r, 838, keep=(2, 3, 4, 5))


def braid(s, r=441):
    return s.part("韜", 43785, 41, -76, r, 833, keep=(4, 5, 6, 7, 8, 9))


def rack(s, x, b, r, t):
    m = (r + x) // 2
    split = b + (t - b) * 2 // 3
    y = (b + split) // 2
    return [
        bar(s, x, t - 84, r, t),
        *tight(s, x + 49, split + 14, r - 44, t - 87),
        s.part("回", 13126, x, y + 21, r, split),
        s.part("回", 13126, x, b + 34, r, y + 9),
        solid(m - 26, b, m + 25, b + 91),
    ]


def skies(s):
    yield s.finish(
        "𩇇",
        "雨冠と三つの老",
        rain(s, 567),
        s.part("老", 32122, 45, 253, 964, 560),
        *[ink(s.part("老", 32122, x, -61, x + 435, 224), 2, 2) for x in (43, 514)],
    )
    yield s.finish(
        "𩆱",
        "雨冠に虎と林、下を縦曲げ鉤で結ぶ",
        rain(s, 512),
        *tiger(s, 32, 461, 486, 138),
        s.part("林", 20875, 434, 33, 961, 474),
        s.stroke("㇓", 119, -76, 296, 106),
        ink(s.stroke("㇟", 314, -53, 964, 104), 5, 5),
    )
    yield s.finish(
        "𩇎",
        "霝の下、広がる払いの内に二口と土",
        rain(s, 540),
        *[p for x in (93, 391, 684) for p in tight(s, x, 360, x + 240, 533)],
        broad(s, 188, 36, 966, 380),
        *tight(s, 183, 98, 455, 248),
        *tight(s, 563, 98, 826, 248),
        s.upright(464, -37, 138),
        s.cross(128, 897, 54, 0.48),
        s.cross(48, 962, -40, 0.63),
    )
    yield s.finish(
        "𩇑",
        "雨冠に口の多い高と邑",
        rain(s, 570),
        *rack(s, 75, -74, 490, 570),
        s.part("邑", 40652, 542, -56, 966, 562),
    )
    yield s.finish(
        "𩇒",
        "雨冠、二つの爻で云、二つの火で鬲を挟む",
        rain(s, 584),
        *crosses(s, 42, 306, 298, 572),
        *crosses(s, 693, 306, 951, 572),
        s.part("云", 9707, 310, 302, 676, 571),
        s.part("鬲", 45386, 325, -70, 693, 290),
        *[ink(s.part("火", 24711, x, -61, x + 283, 277), 5, 4) for x in (26, 688)],
    )
    yield s.finish(
        "𩇓",
        "雨冠に田と回と田を二列並べる",
        rain(s, 598),
        *[
            p
            for x in (89, 532)
            for p in (
                s.part("田", 26957, x, 390, x + 374, 583),
                s.part("回", 13126, x, 154, x + 374, 384),
                s.part("田", 26957, x, -72, x + 374, 143),
            )
        ],
    )
    yield s.finish(
        "𩇔",
        "四つの雲",
        *[
            ink(s.part("雲", 43295, x, y, x + 450, y + 441), 1, 1)
            for x in (30, 509)
            for y in (397, -73)
        ],
    )


def rows(s):
    for k, ch in enumerate("𩇦𩇧𩇨"):
        l, r = s.glyph("非", 43557)
        yield s.finish(
            ch,
            ("非の横画を一組増やす", "非の内側を山形でつなぐ", "非に二段の点と払い")[k],
            l[:14] + l[22:]
            if not k
            else [start(350, 826), line(350, 366), line(345, 279), line(340, 240)]
            + l[4:7]
            + l[9:14]
            + [END],
            r[:5] + r[22:],
            *(
                [
                    *[solid(74, y, 389, y + 30) for y in (652, 499, 347)],
                    *[s.cross(607, 949, y, 0.67) for y in (655, 495, 337, 174)],
                ]
                if k == 0
                else [
                    *[solid(70, y, 396, y + 30) for y in (600, 191)],
                    *[s.cross(604, 949, y, 0.65) for y in (600, 191)],
                    *[
                        remap(
                            solid(x, 395, x + 209, 423),
                            lambda a, b, d=d, x=x: (
                                a,
                                b + d * ((a - x) if x < 400 else x + 209 - a),
                            ),
                        )
                        for x in (145, 613)
                        for d in (-1, 1)
                    ],
                ]
                if k == 1
                else [
                    *[
                        p
                        for y in (161, 501)
                        for p in (
                            drop(s, 89, y + 162, 297, y + 299),
                            slope(s, 57, y, 291, y + 124),
                            ink(s.stroke("㇒", 673, y + 167, 920, y + 300), 9, 4),
                            drop(s, 679, y, 939, y + 126),
                        )
                    ]
                ]
            ),
        )
    yield s.finish(
        "𩇿",
        "艸の下、屋根を張って斐を置く",
        *[
            p
            for x in (81, 564)
            for p in (pit(s, x, x + 355, 792, 660), s.upright(x + 147, 607, 837))
        ],
        shelter(s, 496, 684, 37, 962),
        s.part("斐", 20035, 46, -77, 964, 512),
    )
    yield s.finish(
        "𩈞",
        "面の下で口を囲い、乂で結ぶ",
        s.part("面", 43571, 81, 405, 943, 833),
        *angle(s, 128, 177, 905, 396),
        *tight(s, 287, 215, 756, 391),
        ink(s.stroke("㇒", 51, -79, 865, 191), 4, 6),
        ink(s.stroke("㇏", 187, -76, 956, 188), 6, 6),
    )
    yield s.finish(
        "𩈽",
        "面の下に叕、女",
        s.part("面", 43571, 75, 506, 934, 839),
        s.part("叕", 11875, 94, 190, 929, 502),
        skirt(s, 239),
    )
    yield s.finish(
        "𩉆",
        "二つの面の間に女",
        *[s.part("面", 43571, 65, b, 950, b + 333) for b in (501, -75)],
        s.part("女", 14180, 62, 235, 955, 546),
    )


def sides(s):
    yield s.finish(
        "𩈿",
        "面の右に共の上部と奄",
        s.part("面", 43571, 36, -61, 417, 797),
        *[s.upright(x, 478, 839) for x in (537, 786)],
        s.cross(425, 942, 671, 0.58),
        s.part("奄", 14093, 423, -52, 967, 597),
    )
    yield s.finish(
        "𩉟",
        "革偏と卜の下に乙",
        hide(s),
        s.upright(624, 495, 835),
        s.cross(649, 952, 679, 0.64),
        s.part("乙", 9633, 446, -46, 960, 554),
    )
    yield s.finish(
        "𩉶",
        "革偏、乃に点を入れて横画を引く",
        hide(s, 435),
        s.part("乃", 9602, 399, 31, 948, 811),
        drop(s, 420, 240, 669, 577),
        s.cross(379, 959, -46, 0.75),
    )
    yield s.finish(
        "𩊤",
        "革偏、犮に上の払い",
        hide(s),
        cap(s, 457, 915, 838),
        s.part("犮", 25857, 384, -74, 965, 757),
    )
    yield s.finish(
        "𩊲",
        "革偏、縦曲げの左右に土",
        hide(s, 413),
        s.upright(470, 142, 805),
        s.cross(427, 608, 495, 0.46),
        slope(s, 403, 50, 616, 188),
        ink(s.stroke("㇟", 626, -58, 969, 830), 6, 3),
        s.upright(775, 171, 804),
        s.cross(712, 961, 530, 0.51),
        s.cross(706, 924, 173, 0.47),
    )
    yield s.finish(
        "𩌳",
        "革偏、彡と三本の縦に走る足",
        hide(s, 392),
        s.part("彡", 17356, 400, 456, 682, 832),
        s.upright(575, 85, 565),
        s.upright(721, 125, 670),
        s.upright(845, 125, 843),
        s.cross(863, 974, 450, 0.4),
        s.cross(597, 697, 269, 0.4),
        s.cross(612, 976, 116, 0.54),
        ink(s.stroke("㇓", 355, -78, 532, 418), 9, 3),
        ink(s.stroke("㇏", 468, -65, 975, 245), 6, 4),
    )
    yield s.finish(
        "𩍋",
        "革偏に覀、下に日と几",
        hide(s, 404),
        s.part("覀", 37276, 397, 410, 964, 827),
        *high(s, 425, 32, 628, 379),
        s.part("几", 11093, 595, -69, 981, 385),
    )
    yield s.finish(
        "𩍔",
        "革偏に勹、内に木と二人、夕",
        hide(s, 403),
        fit([hood(s, 71, -37)], 354, -73, 969, 838),
        s.cross(429, 795, 546, 0.58),
        s.upright(575, 262, 681),
        *[people(s, x, 312, x + 157, 510) for x in (397, 660)],
        s.part("夕", 14028, 379, -58, 766, 304),
        drop(s, 540, -7, 787, 149),
    )
    yield s.finish(
        "𩍞",
        "廿の下で二つの三を向かい合わせ、右は尸と出",
        *grass(s, 39, 562, 436, 834),
        s.upright(215, -78, 625),
        s.cross(41, 457, 96, 0.53),
        s.post(53, 207, 511, 49),
        s.bend(300, 359, 219, 508, 48),
        *[solid(x, y, x + 87, y + 25) for x in (83, 291) for y in (232, 338)],
        s.cross(81, 193, 449, 0.47),
        s.part("尸", 15778, 424, -71, 957, 834),
        s.upright(715, 317, 493),
        *[s.cross(x, x + 104, y, 0.37) for x in (587, 819) for y in (351, 455)],
        s.part("出", 11127, 564, -73, 957, 312),
    )
    for k, ch in enumerate("𩍫𩍱"):
        yield s.finish(
            ch,
            "革偏、爫に口二つと了、下に又" if k else "革偏、爫と左右の折れの下に夊",
            hide(s, 422),
            s.part("爫", 25632, 386, 589, 955, 838),
            *(
                [
                    mouth(s, 435, 277, 587, 548),
                    mouth(s, 824, 273, 960, 545),
                    s.part("了", 9694, 600, 227, 804, 587),
                    again(s, 405, -66, 974, 205),
                ]
                if k
                else [
                    s.upright(483, 275, 558, 49),
                    s.cross(416, 562, 428, 0.44),
                    slope(s, 392, 226, 572, 357),
                    s.part("几", 11093, 551, 254, 784, 566),
                    s.part("㔾", 2783, 802, 249, 969, 548),
                    late(s, 237, 395, -73, 966),
                ]
            ),
        )
    yield s.finish(
        "𩍲",
        "革偏、人と縦、左右に二つずつの交差",
        hide(s, 386),
        shelter(s, 567, 842, 346, 969),
        s.stroke("㇒", 373, 451, 613, 610),
        drop(s, 728, 462, 972, 611),
        s.part("冂", 10946, 439, -77, 954, 519),
        s.upright(661, -42, 666, 53),
        *crosses(s, 506, 29, 632, 399),
        *crosses(s, 737, 74, 850, 406),
    )
    yield s.finish(
        "𩍳",
        "革偏、木に尸と此、下は夊",
        hide(s, 388),
        ink(s.part("木", 20718, 374, 663, 969, 837), 1, 5),
        s.part("尸", 15778, 331, -73, 951, 642),
        s.part("此", 22574, 546, 187, 964, 337),
        late(s, 162, 430, -74, 966),
    )
    yield s.finish(
        "𩍸",
        "竹冠、幸の右に勹と革",
        cane(s, 618),
        good(s, 41, -72, 399, 629),
        fit([hood(s, 66, -30)], 409, -78, 955, 676),
        ink(s.part("革", 43580, 433, -48, 812, 487), 2, 2),
    )


def shrub(s, x, b, r, t):
    v = (x + r) // 2 - 27
    return [
        cap(s, x, r, t),
        s.upright(v, b, t - 67),
        *[
            people(s, a, y, (a + v - x - 25), y + (t - b - 159) // 2)
            for a in (x, v + 90)
            for y in (b + 4, b + (t - b - 136) // 2)
        ],
    ]


def rest(s):
    for k, ch in enumerate("𩎁𩏬"):
        yield s.finish(
            ch,
            "韋に枝葉と弓形の下部" if k else "革偏、草冠の下に枝葉と弓形の下部",
            braid(s, 424) if k else hide(s, 419),
            *([*paired(s, 427, 958, 703, 837)] if not k else []),
            *shrub(s, 436, 336, 948, 836 if k else 695),
            ink(s.part("亏", 9704, 391, -76, 959, 307), 3, 3),
        )
    yield s.finish(
        "𩎋",
        "革偏。爫の下に罒。韭の下は夊",
        hide(s, 393),
        ink(s.part("爫", 25632, 390, 661, 960, 840, keep=(2,)), 4, 5),
        ink(s.part("爫", 25632, 607, 656, 956, 768, keep=(0, 1)), 5, 2),
        ink(s.part("罒", 31772, 441, 511, 915, 638), 2, 4),
        s.part("䪞", 8668, 410, 168, 955, 489, keep=(0,)),
        late(s, 144, 373, -77, 965),
    )
    yield s.finish(
        "𩎏",
        "革偏、二段の回を持つ高の横に邑",
        hide(s, 330),
        *rack(s, 348, -77, 699, 839),
        ink(s.part("邑", 40652, 733, -45, 971, 831), 2, 3),
    )
    yield s.finish(
        "𩎩",
        "韋に二つの折れ、縦を長くして下を払う",
        braid(s, 421),
        s.cross(414, 958, 709, 0.68),
        *[curved_hook(s, 402, b, 929, b + 231) for b in (341, 95)],
        s.post(433, 346, 566),
        solid(459, 382, 654, 409),
        s.upright(642, -78, 836),
        s.stroke("㇒", 361, 4, 684, 284),
        s.stroke("㇏", 663, -37, 964, 295),
    )
    yield s.finish(
        "𩏸",
        "木の左右に点と払い、下に韋と隹を並べて四点",
        drop(s, 188, 742, 352, 832),
        s.stroke("㇒", 627, 735, 797, 825),
        s.upright(465, 552, 838),
        s.cross(80, 953, 704, 0.57),
        ink(s.stroke("㇒", 32, 577, 490, 724), 6, 4),
        ink(s.stroke("㇏", 511, 572, 963, 726), 7, 5),
        ink(s.part("韋", 43743, 57, 91, 488, 575), 1, 2),
        flight(s, 573, 442, 951, 102),
        ink(s.part("灬", 24714, 62, -74, 944, 86), 5, 5),
    )


def draw(original):
    s = Drawing(original)
    yield from skies(s)
    yield from rows(s)
    yield from sides(s)
    yield from rest(s)
