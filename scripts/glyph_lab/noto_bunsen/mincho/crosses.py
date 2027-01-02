"""Crosses in compounds and the first divination forms."""

from .alternates import END, curve, line, start
from .first_strokes import twins_part
from .fragments import fit, solid
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from crosses(s)
    yield from multiple(s)
    yield from crowns(s)
    yield from eyes(s)
    yield from alcoves(s)


def plus(s, x, y, r, t, bottom=-78, w=65):
    return [
        s.cross(x, r, y, 0.65 if r - x > 549 else 0.56),
        s.upright(round((x + r - w) / 2), bottom, t, w),
    ]


def crosses(s):
    yield s.finish(
        "𠦃",
        "三つの十、中央を上下に伸ばす",
        *plus(s, 105, 628, 885, 835),
        *plus(s, 52, 267, 409, 534, -46),
        *plus(s, 583, 267, 953, 534, -46),
    )
    p = s.glyph("豕", 38651)[0]
    p = (
        [start(608, 710)]
        + p[3:17]
        + [curve((542, 222), (514, 13), (474, 13))]
        + p[22:30]
        + [END]
    )
    yield s.finish(
        "𠦇",
        "横と二つの払い、弧の末を上げ、右に十",
        ink(fit([p], 44, -74, 570, 776), 5, 2),
        *plus(s, 475, 451, 962, 835),
    )
    yield s.finish(
        "𠦏",
        "十の上を二つの人が挟む",
        *plus(s, 62, 236, 947, 837),
        *[fit(twins_part(s.glyph), x, 322, x + 353, 756) for x in (89, 559)],
    )
    yield s.finish(
        "𠦐",
        "十を二つの几で挟み、左の末は中央で止める",
        *plus(s, 57, 665, 943, 834),
        s.part("川", 16653, 49, 10, 219, 580, keep=(0,)),
        s.bend(166, 331, 115, 558),
        s.stroke("㇀", 231, 48, 492, 201),
        s.part("几", 11093, 541, 18, 959, 598),
    )
    yield s.finish(
        "𠦑",
        "二縦に横、内外に四点、左を曲げて払う",
        s.part("川", 16653, 70, -72, 345, 835, keep=(0,)),
        s.upright(622, -79, 835),
        s.cross(57, 932, 489),
        *[
            ink(s.part("丶", 9586, x, y, x + 145, y + 192), 11, 7)
            for x, y in ((66, 562), (409, 225), (759, 149), (228, -47))
        ],
    )
    yield s.finish(
        "𠦒",
        "横三本に並ぶ三縦、下に十",
        *[
            s.cross(47 if i == 1 else 78, 963 if i == 1 else 935, y, 0.72)
            for i, y in enumerate((678, 502, 296))
        ],
        *[s.upright(x, 304, 840) for x in (251, 689)],
        solid(468, -79, 532, 687),
        s.cross(53, 943, 137),
    )
    yield s.finish(
        "𠦙",
        "十と右の折れ、中央を横断して下を左右に払う",
        *plus(s, 92, 728, 891, 842, 582),
        s.bend(192, 742, 288, 612),
        s.cross(41, 963, 458),
        solid(180, 335, 774, 365),
        ink(s.part("𠆢", 59434, 43, 10, 954, 345), 4, 6),
        solid(462, -75, 528, 344),
    )
    yield s.finish(
        "𠦚",
        "長い払いに縦、二つの力と一横",
        s.part("乊", 9612, 117, 703, 877, 837, keep=(2,)),
        s.cross(71, 948, 593),
        solid(465, -73, 532, 752),
        *[ink(s.part("力", 11384, x, 169, x + 306, 556), 9, 6) for x in (88, 590)],
        s.cross(46, 956, 67),
    )
    yield s.finish(
        "𠦜",
        "二つの廿の横画をそろえる",
        *[
            p
            for x in (31, 497)
            for p in (
                s.upright(x + 89, -70, 831),
                s.upright(x + 312, -70, 830),
                solid(x + 126, 3, x + 349, 33),
                s.cross(x, x + (497 if x == 31 else 462), 585, 0.56),
            )
        ],
    )
    yield s.finish(
        "𠦡",
        "十、龷、十の三段",
        *plus(s, 104, 699, 890, 837, 504),
        *[s.cross(43, 965, y, 0.72) for y in (494, 283)],
        *[s.upright(x, 296, 633) for x in (250, 691)],
        *plus(s, 107, 123, 894, 304),
    )


def multiple(s):
    yield s.finish(
        "𠦣",
        "縦と二横を曲がった脚で囲み、その下に月、右に十",
        s.stroke("㇄", 87, 451, 518, 819),
        s.part("口", 11898, 222, 543, 478, 845),
        s.part("⺝", 1371, 113, -73, 516, 415),
        *plus(s, 476, 405, 968, 835),
    )
    yield s.finish(
        "𠦤",
        "上の口の中央に縦、下は甲に一",
        s.part("口", 11898, 124, 564, 904, 835),
        solid(465, 613, 530, 800),
        s.part("田", 26957, 187, 171, 838, 538),
        solid(462, -79, 518, 227),
        s.cross(42, 967, 114),
    )
    yield s.finish(
        "𠦨",
        "夕の頭の下に䶹、右に勿、下に十",
        ink(s.part("⺈", 1362, 64, 538, 494, 834), 6, 5),
        ink(s.part("䶹", 61744, 78, 265, 479, 503), 6, 6),
        s.part("勹", 11526, 501, 277, 942, 841),
        ink(s.stroke("㇒", 466, 334, 755, 718), 6, 3),
        *plus(s, 51, 151, 954, 315),
    )
    yield s.finish(
        "𠦴",
        "二つの世を縦横三本で挟む",
        *[s.cross(63, 940, y) for y in (700, 111)],
        s.upright(464, -76, 834),
        *[s.part("世", 9545, x, 168, x + 380, 650) for x in (55, 565)],
    )
    yield s.finish(
        "𠦵",
        "中央の人の左右に口、下に人と十",
        s.cross(52, 933, 704),
        s.upright(466, 718, 840),
        s.part("人", 9779, 52, 249, 952, 723),
        *[s.part("口", 11898, x, 425, x + 233, 677) for x in (113, 654)],
        s.part("𠆢", 59434, 40, 80, 958, 384),
        *plus(s, 278, 52, 727, 178),
    )
    yield s.finish(
        "𠦶",
        "中央の縦を廿の下から臼の中へ通す",
        s.part("廿", 17159, 91, 557, 913, 837),
        s.part("臾", 33189, 149, 172, 879, 542, keep=(1, 2)),
        s.cross(51, 947, 110),
        solid(464, -79, 531, 602),
    )
    yield s.finish(
        "𠦸",
        "言の第一画を横にし左右に二点、下に十",
        *[
            s.cross(500 - w, 500 + w, y, 0.59)
            for w, y in ((172, 768), (221, 641), (162, 527), (164, 407))
        ],
        s.part("口", 11898, 295, 183, 746, 371),
        ink(s.part("丶", 9586, 84, 544, 266, 747), 8, 5),
        s.stroke("㇀", 70, 218, 268, 416),
        ink(s.stroke("㇒", 732, 549, 928, 749), 9, 6),
        ink(s.part("丶", 9586, 771, 219, 957, 421), 8, 5),
        solid(465, -76, 530, 211),
        s.cross(53, 955, 100),
    )


def mouth_pair(s, x):
    return [
        s.part("口", 11898, x + d, y, x + 255 - d, y + 155)
        for y, d in ((394, 25), (218, 0))
    ]


def silk(s, x):
    return ink(s.part("幺", 16889, x, 216, x + 241, 565), 9, 7)


def crowns(s):
    for ch, left in [("𠧎", True), ("𠧏", False)]:
        pieces = (
            [silk(s, 51), *mouth_pair(s, 365), silk(s, 694)]
            if left
            else [*mouth_pair(s, 79), silk(s, 386), *mouth_pair(s, 676)]
        )
        yield s.finish(
            ch,
            "爫の下に二つの幺と呂" if left else "爫の下に二つの呂と幺",
            s.part("舀", 33193, 64, 577, 939, 839, keep=(0, 1, 2)),
            *pieces,
            s.cross(49, 957, 142),
            solid(465, -77, 530, 252 if left else 192),
        )
    yield s.finish(
        "𠧑",
        "臼の中に古、八と人の下は隼",
        s.part("臾", 33189, 106, 580, 338, 814, keep=(2,)),
        s.part("臾", 33189, 653, 579, 901, 805, keep=(1,)),
        s.part("古", 11899, 362, 567, 629, 835),
        ink(s.part("㒶", 2639, 119, 442, 858, 551, keep=(0, 1)), 2, 6),
        ink(s.part("𠆢", 59434, 42, 354, 961, 479), 3, 5),
        s.part("隼", 43182, 56, -76, 949, 356),
    )


def upper(s, x=454, y=490, r=879, t=837):
    return [s.upright(x, y, t), s.cross(x + 38, r, (t + y) // 2, 0.67)]


def crossed(s, *bounds):
    a, p = s.glyph("夊", 14000)
    return ink(fit([a, [start(236, 673), line(222, 651)] + p[8:]], *bounds), 4, 6)


def eyes(s):
    yield s.finish(
        "𠧒",
        "卜の下に乙",
        *upper(s, 378, 532, 848),
        s.part("乙", 9633, 106, -39, 865, 583),
    )
    yield s.finish(
        "𠧖",
        "卜の下に浅い冂を置き、人を下へ",
        *upper(s, 466, 541, 911),
        s.part("冂", 10946, 111, 222, 911, 601),
        s.part("人", 9779, 59, -78, 957, 522),
    )
    yield s.finish(
        "𠧜",
        "卜の下の冂に女",
        *upper(s, 432, 586, 881),
        box(s, 104, -76, 927, 651),
        ink(s.part("女", 14180, 209, 30, 742, 535), 6, 4),
    )
    yield s.finish(
        "𠧝",
        "卜の下に折れと六、右の縦を上に返す",
        *upper(s, 420, 521, 852),
        s.cross(60, 717, 511, 0.54),
        s.part("乳", 9665, 621, 65, 945, 597, keep=(2,)),
        ink(s.part("六", 10916, 62, 9, 556, 436), 4, 6),
    )
    yield s.finish(
        "𠧣",
        "卜の下の厂に斤",
        *upper(s, 431, 627, 836),
        s.part("厂", 11750, 45, -77, 961, 716),
        s.part("斤", 20069, 213, -74, 933, 600),
    )
    yield s.finish(
        "𠧫",
        "卜に日、下は夊",
        *upper(s, 447, 645, 879),
        s.part("日", 20195, 181, 282, 857, 705),
        crossed(s, 63, -68, 944, 351),
    )
    yield s.finish(
        "𠧰",
        "卜の下に同、内に横画を一本足す",
        *upper(s, 438, 629, 842),
        box(s, 129, -78, 915, 694),
        s.cross(287, 701, 484, 0.57),
        s.cross(258, 743, 368, 0.67),
        s.part("口", 11898, 295, 27, 718, 328),
    )
    yield s.finish(
        "𠧲",
        "卜の下に冂と丷、下に干",
        *upper(s, 461, 606, 899),
        box(s, 106, -78, 930, 678),
        ink(s.part("丷", 9587, 282, 371, 662, 552), 4, 3),
        s.cross(231, 765, 342, 0.64),
        s.cross(216, 785, 168, 0.66),
        solid(459, -75, 517, 359),
    )
    yield s.finish(
        "𠧶",
        "卜を冖につなぎ、左右を分け、水を下へ",
        *upper(s, 479, 626, 883),
        s.part("冖", 10973, 48, 479, 960, 690),
        s.stroke("㇒", 59, 349, 476, 587),
        s.part("乳", 9665, 530, 364, 923, 607, keep=(2,)),
        s.part("水", 22927, 56, -77, 956, 346),
    )
    yield s.finish(
        "𠧺",
        "卜と囗の中に二つの払いと短い縦、下は夊",
        *upper(s, 416, 619, 850),
        s.part("囗", 13116, 117, 249, 863, 683),
        *[s.part("乊", 9612, 221, y, 737, y + 96, keep=(2,)) for y in (460, 349)],
        s.upright(453, 288, 599),
        crossed(s, 54, -67, 947, 307),
    )


def alcoves(s):
    for ch, kind, hook in [
        ("𠧟", 0, False),
        ("𠧡", 1, False),
        ("𠧤", 0, True),
        ("𠧴", 2, False),
        ("𠧷", 2, True),
    ]:
        low = 252 if hook else 111
        frame = [
            s.upright(111, 124 if hook else -63, 708),
            ink(
                fit(
                    [[start(85, 443), line(91, 413), *s.stroke("㇉")[6:18], END]],
                    155,
                    -74,
                    941,
                    230,
                ),
                1,
                4,
            )
            if hook
            else s.cross(157, 938, 5),
        ]
        if kind == 0:
            inner = [s.part("卤", 11704, 270, low + 13, 901, 835)]
        else:
            inner = [
                *upper(s, 519, 613, 910),
                s.part(
                    "目" if kind == 1 else "囗",
                    27746 if kind == 1 else 13116,
                    275,
                    low,
                    864,
                    673,
                ),
            ]
        if kind == 2:
            inner.extend(
                ink(
                    fit(twins_part(s.glyph), 374, y, 739, y + (103 if hook else 129)),
                    4,
                    5,
                )
                for y in ((339, 469) if hook else (245, 412))
            )
        yield s.finish(
            ch,
            ("下の横を鉤に" if hook else "下を長く横に")
            + (
                "、卤を内側に"
                if not kind
                else "、卜と目"
                if kind == 1
                else "、枠に二つの人"
            ),
            *frame,
            *inner,
        )
