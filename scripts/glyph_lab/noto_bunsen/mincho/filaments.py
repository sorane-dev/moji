"""Textiles, horizontal strokes and pairs of short threads."""

from .alternates import END, curve, line, remap, shift, start
from .crossed_hands import again
from .effort import horn
from .fragments import fit, solid
from .linens import bolt, cloth_part, linked, long_middle
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter


def draw(original):
    s = Drawing(original)
    yield from frames(s)
    yield from cloth(s)
    yield from late(s)
    yield from bars(s)
    yield from small(s)
    yield from stacks(s)


def turns(s, stem=True):
    outer = [
        s.bend(370, 838, 463, 780, 56),
        s.post(379, 244, 492, 54, True),
        solid(412, 463, 868, 490),
        *fit(
            [
                [start(205, 334)]
                + remap(
                    s.glyph("弓", 17194)[0][8:21],
                    lambda x, y: (x + round((786 - x) * 0.29) if y < 45 else x, y),
                )
                + [END]
            ],
            391,
            -74,
            970,
            291,
        ),
        s.cross(485, 793, 659, 0.45) if stem else s.bend(493, 683, 529, 695, 55),
    ]
    if stem:
        outer.extend([solid(598, 578, 654, 673), s.cross(450, 788, 566, 0.48)])
    else:
        outer.append(solid(476, 554, 710, 582))
    return [
        *outer,
        solid(485 if not stem else 604, 309, 537 if not stem else 655, 408),
        *[s.cross(491, 816, y, 0.39) for y in (311, 389)],
        *mouth(s, 396, -32, 676, 187),
    ]


def frames(s):
    yield s.finish(
        "𢄛",
        "巾に互い違いの囲い、中の折れを左右に向ける",
        bolt(s, 348),
        *turns(s, False),
    )
    yield s.finish(
        "𢄥",
        "彐と角の頭に巾、右は彐に巾の縦を通す",
        ink(s.part("彐", 17321, 47, 494, 486, 800), 5, 6),
        horn(s, 49, 227, 424, 484),
        linked(s, 260, 117, 483, 353),
        s.bend(531, 812, 397, 765, 58),
        s.cross(482, 971, 581, 0.49),
        solid(543, 443, 837, 470),
        linked(s, 358, 509, 957, 802),
        s.upright(685, 706, 842),
    )
    yield s.finish(
        "𢄰",
        "巾と、丷を囲んだ夂の下に土と口",
        bolt(s, 323),
        ink(s.part("夂", 13988, 327, 399, 964, 833), 9, 9),
        drop(s, 379, 454, 491, 564),
        ink(s.stroke("㇒", 797, 514, 923, 650), 7, 5),
        s.cross(390, 900, 332, 0.48),
        s.cross(331, 965, 211, 0.5),
        s.upright(611, 214, 448),
        mouth(s, 413, -74, 895, 184),
    )
    yield s.finish(
        "𢅂", "巾の右に互い違いの枠と口、中央を工にする", bolt(s, 349), *turns(s)
    )
    yield s.finish(
        "𢅗",
        "巾の右は過、点二つのしんにょう",
        bolt(s, 318),
        s.part("辶", 40053, 318, -75, 966, 820),
        s.part("過", 40457, 533, 83, 962, 797, keep=(1, 2, 3, 4, 5)),
    )
    p = s.glyph("是", 20306)[3]
    yield s.finish(
        "𢅨",
        "是の上を狭めて、右に帚",
        s.part("日", 20195, 102, 448, 442, 810),
        [
            start(145, 332),
            curve((135, 177), (97, 18), (33, -59)),
            line(46, -71),
            curve((108, -22), (144, 47), (165, 117)),
            curve((283, -47), (455, -55), (634, -54)),
            *p[5:9],
            curve((505, 7), (408, 12), (299, 40)),
            line(299, 199),
            *shift(p[11:15], -423, 9),
            line(299, 228),
            line(299, 365),
            line(433, 365),
            curve((447, 365), (455, 371), (457, 380)),
            line(390, 433),
            line(352, 393),
            line(36, 393),
            line(47, 365),
            line(238, 365),
            line(238, 64),
            curve((210, 81), (189, 110), (173, 144)),
            line(194, 284),
            curve((211, 285), (222, 291), (225, 300)),
            END,
        ],
        s.part("帚", 16739, 446, 54, 963, 835),
    )


def cloth(s):
    yield s.finish(
        "𢅮",
        "左は土の間を儿でつなぎ、右は炎、下は巾",
        s.cross(71, 456, 737, 0.46),
        s.cross(38, 481, 647, 0.5),
        s.upright(209, 661, 839),
        ink(s.part("儿", 10839, 43, 493, 470, 666), 5, 6),
        s.cross(95, 467, 427, 0.48),
        s.upright(211, 340, 538),
        s.stroke("㇀", 54, 303, 515, 418),
        s.part("炎", 24782, 465, 278, 962, 838),
        cloth_part(s, 274),
    )
    yield s.finish(
        "𢅱",
        "右に工を含む囲いと口、下に四つの点",
        bolt(s, 338),
        fit(turns(s), 351, 217, 952, 823),
        s.part("灬", 24714, 336, -73, 961, 163),
    )
    yield s.finish(
        "𢅿",
        "巾に大と二組の廿、その下は林",
        bolt(s, 313),
        broad(s, 531, 319, 966, 837),
        *[
            v
            for x in (421, 689)
            for v in (
                s.upright(x, 359, 559, 46),
                s.upright(x + 146, 359, 558, 45),
                s.cross(x - 31, x + 211, 454, 0.36),
                solid(x + 17, 383, x + 162, 409),
            )
        ],
        s.part("林", 20875, 318, -77, 967, 342),
    )
    yield s.finish(
        "𢆀",
        "巾の右は圓と全",
        bolt(s, 319),
        s.part("圓", 13215, 337, 327, 941, 829),
        s.part("全", 10904, 313, -51, 972, 341),
    )
    yield s.finish(
        "𢆂",
        "巾と立に月、右は俞と立刀",
        bolt(s, 253),
        ink(s.part("立", 29488, 254, 447, 481, 831), 9, 6),
        s.part("能", 32633, 281, -73, 474, 417, keep=(1, 2, 3)),
        shelter(s, 507, 832, 489, 795),
        s.cross(528, 751, 452, 0.41),
        s.part("能", 32633, 492, -77, 657, 413, keep=(1, 2, 3)),
        *[
            ink(s.part("巛", 16651, x, -49, x + 48, 400, keep=(1,)), 12, 3)
            for x in (666, 740)
        ],
        s.part("㓱", 2702, 814, -75, 967, 812, keep=(0, 1)),
    )
    yield s.finish(
        "𢆇",
        "白と癶に巾、右を槖とする",
        s.part("白", 27572, 83, 515, 437, 839),
        ink(s.part("癶", 27563, 33, 247, 463, 501), 7, 6),
        cloth_part(s, 272, 113, 421),
        s.part("槖", 21840, 467, -76, 967, 838),
    )


def late(s):
    parts = [
        s.cross(46, 955, 764, 0.74),
        *long_middle(s),
        *ink([s.stroke("㇒", 67, b, 429, b + 136) for b in (514, 607)], 6, 5),
        *ink(s.part("夕", 14028, 44, 143, 432, 501), 7, 3),
        *again(s, 569, 310, 953, 700),
    ]
    yield s.finish(
        "𢆈",
        "衛の下の巾を貫く縦の左に夕、右に又",
        s.part("衛", 36633, 34, 403, 963, 837),
        ink(fit(parts, 51, -77, 956, 381), 4, 5),
    )
    yield s.finish(
        "𢆋",
        "允の曲がりの内に干",
        s.part("允", 10841, 36, -74, 353, 444, keep=(1,)),
        s.part("允", 10841, 57, 464, 506, 815, keep=(2,)),
        s.stroke("㇟", 403, -62, 965, 449),
        s.part("干", 16877, 565, 66, 944, 831),
    )
    yield s.finish(
        "𢆌",
        "上の下に厂を延ばして干",
        s.cross(158, 955, 573, 0.67),
        s.cross(487, 838, 708, 0.58),
        s.upright(463, 586, 836),
        s.part("川", 16653, 49, -73, 215, 623, keep=(0,)),
        s.part("干", 16877, 219, -76, 944, 522),
    )
    yield s.finish(
        "𢆍",
        "千の縦を日に貫く",
        cap(s, 133, 836, 828),
        s.cross(55, 952, 595, 0.68),
        s.post(468, -79, 761, 66),
        s.part("日", 20195, 173, 117, 854, 514),
    )


def bars(s):
    yield s.finish(
        "𢆎",
        "大に丷と干",
        broad(s, 392),
        drop(s, 89, 475, 223, 601),
        ink(s.stroke("㇒", 737, 534, 864, 630), 9, 8),
        s.part("干", 16877, 44, -78, 959, 363),
    )
    yield s.finish(
        "𢆛",
        "左は二横と払い、右は干、下に并",
        *[s.cross(57, 477, b, 0.57) for b in (603, 746)],
        s.part("川", 16653, 56, 438, 343, 762, keep=(0,)),
        s.part("干", 16877, 469, 484, 957, 817),
        s.part("并", 16883, 60, -76, 940, 457),
    )
    a, b = s.glyph("幷", 16884)
    left = [
        start(40, 308),
        line(48, 279),
        line(275, 279),
        *a[4:6],
        curve((286, 17), (330, 149), (342, 279)),
        line(477, 279),
        curve((491, 279), (500, 284), (503, 295)),
        line(420, 368),
        line(378, 308),
        line(343, 308),
        *a[10:24],
        line(277, 308),
        END,
    ]

    def narrow(path):
        return remap(
            path,
            lambda x, y: (
                x - round(max(0, y - 609) * 0.29),
                y + round(max(0, y - 609) * 0.42),
            ),
        )

    eve = s.glyph("夕", 14028)[0]
    stroke = [
        start(311, 481),
        curve((454, 422), (720, 233), (785, 110)),
        curve((926, 49), (973, 271), (325, 497)),
        END,
    ]
    yield s.finish(
        "𢆢",
        "夕の点を右下まで伸ばし、右に巨。下は二つの左払い、上段と下段の横画を左右に分ける",
        ink(fit([eve[:4] + eve[6:], stroke], 48, 429, 453, 839), 6, 8),
        s.part("巨", 16671, 508, 421, 937, 824),
        ink(
            fit(
                [
                    narrow(left),
                    narrow(b[:6] + [line(532, 308), line(539, 279), *b[8:]]),
                ],
                49,
                -76,
                945,
                406,
            ),
            2,
            2,
        ),
    )
    yield s.finish(
        "𢆯",
        "糸から両脇の点を外す",
        s.part("糸", 30661, 61, -74, 953, 834, keep=(2, 3)),
    )
    yield s.finish(
        "𢆲",
        "幺と力",
        ink(s.part("幺", 16889, 62, 365, 940, 834), 4, 7),
        s.part("力", 11384, 50, -79, 897, 389),
    )


def thread(s, x, b, r, t):
    return ink(s.part("幼", 16893, x, b, r, t, keep=(0, 1)), 3, 2)


def small(s):
    p = s.glyph("了", 9694)[0]
    yield s.finish(
        "𢆴",
        "幺の右に上下を返した了",
        thread(s, 44, 14, 503, 814),
        fit([remap(p, lambda x, y: (1000 - x, 730 - y))], 473, -72, 953, 821),
    )
    yield s.finish(
        "𢆸",
        "幺を二つ囲むように左から折れる",
        s.upright(101, -69, 799),
        s.cross(142, 952, 1, 0.64),
        *[thread(s, x, 38, x + 330, 823) for x in (199, 563)],
    )
    yield s.finish(
        "𢆺",
        "横の下に横切る払いと曲がり、幺",
        s.cross(43, 955, 735, 0.8),
        s.part("川", 16653, 31, -76, 362, 757, keep=(0,)),
        s.stroke("㇟", 307, -52, 961, 361),
        s.cross(102, 475, 408, 0.54),
        remap(
            s.upright(114, 346, 673, 61), lambda x, y: (x + round((y - 482) * 0.17), y)
        ),
        thread(s, 472, 80, 878, 697),
    )
    yield s.finish(
        "𢇆",
        "囟に糸の中央部を添える",
        s.part("囟", 13127, 152, 388, 884, 836),
        ink(s.part("糸", 30661, 52, -73, 960, 393, keep=(2, 3)), 5, 9),
    )


def stacks(s):
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𢇈",
        "左右の幺に縦、大の両側に丷",
        *[thread(s, x, 422, x + 344, 807) for x in (84, 569)],
        s.upright(469, 393, 839),
        ink(
            fit([p[:3] + p[5:13] + [line(521, 543)] + p[18:]], 43, -79, 960, 359), 6, 5
        ),
        s.cross(44, 967, 296, 0.65),
        drop(s, 151, 104, 318, 245),
        ink(s.stroke("㇒", 700, 117, 861, 248), 9, 6),
    )
    yield s.finish(
        "𢇍",
        "二つの幺を下と右で受けて二組",
        *[
            v
            for b in (-75, 411)
            for v in (
                s.upright(823, b, b + 434),
                solid(80, b + 51, 842, b + 79),
                *[thread(s, x, b + 111, x + 305, b + 421) for x in (130, 479)],
            )
        ],
    )
    yield s.finish(
        "𢇏",
        "左は爪を二つ、右は幺を二つ",
        *[ink(s.part("爪", 25630, 45, b, 419, b + 440), 9, 3) for b in (-74, 390)],
        *[thread(s, x, -55, x + 245, 808) for x in (432, 713)],
    )
