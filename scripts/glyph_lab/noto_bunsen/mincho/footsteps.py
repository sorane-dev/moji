"""The inch, small and bent-leg radicals."""

from .alternates import END, curve, line, remap, start
from .chambers import cover, paired, sleeping
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .peaks import hill
from .pits import knife
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from cold(s)
    yield from measures(s)
    yield from short(s)
    yield from feet(s)
    yield from steps(s)
    yield from ends(s)
    yield from bodies(s)


def cold(s):
    yield s.finish(
        "𡬙",
        "爿、夢の上部と則",
        *sleeping(s),
        *cover(s, 234),
        s.part("則", 11238, 311, -75, 912, 219),
    )
    yield s.finish(
        "𡬚",
        "三つの客、上は広く下に左右二つ",
        s.part("客", 15487, 54, 394, 944, 841),
        *[s.part("客", 15487, x, -75, x + 440, 365) for x in (48, 513)],
    )
    yield s.finish(
        "𡬜",
        "寒を三つ置く",
        s.part("寒", 15582, 66, 374, 934, 839),
        *[s.part("寒", 15582, x, -78, x + 449, 377) for x in (31, 513)],
    )
    p = s.glyph("寸", 15671)[1]
    yield s.finish(
        "𡬝",
        "寸の点に上から左払いをつなぐ",
        p,
        ink(s.stroke("㇒", 184, 476, 413, 829), 5, 2),
        drop(s, 180, 259, 410, 496),
    )
    yield s.finish(
        "𡬞",
        "長さの異なる折れを三段重ね、下に寸",
        *[
            ink(s.part("丮", 9574, x, 393, r, t, keep=(0,)), 6, 3)
            for x, r, t in ((67, 945, 827), (105, 734, 710), (140, 526, 589))
        ],
        s.part("寸", 15671, 55, -76, 954, 387),
    )
    yield s.finish(
        "𡬥",
        "用の二横を左右に伸ばし右に寸を立てる",
        s.part("用", 26943, 64, -74, 594, 809),
        solid(31, 503, 172, 532),
        solid(31, 264, 166, 294),
        s.cross(542, 637, 503, 0.48),
        s.cross(542, 637, 264, 0.48),
        s.part("寸", 15671, 648, -79, 968, 837, keep=(1,)),
        ink(s.stroke("㇔", 639, 201, 752, 419), 16, 3),
    )


def crossing(s):
    a, p = s.glyph("又", 11858)

    def compress(x, y):
        return round(x * 0.49 + 23), round(-42 + 0.6 * y)

    left = remap(a, compress)
    outer = remap(p, compress)
    sweep = [
        curve((407, -25), (595, -43), (889, -43)),
        curve((895, -12), (930, 5), (957, 5)),
        line(963, 17),
        curve((660, 13), (451, 17), (296, 92)),
    ]
    return ink([left, outer[:7] + sweep + outer[11:]], 4, 6)


def measures(s):
    yield s.finish(
        "𡭆",
        "二つの十と囲、下の横の下に寸",
        *paired(s, 57, 963, 656, 840),
        mouth(s, 120, 256, 894, 642),
        s.part("井", 9713, 221, 326, 774, 576),
        s.cross(70, 933, 181, 0.59),
        s.part("寸", 15671, 50, -80, 951, 177),
    )
    p, a, b, c, d, e = s.glyph("扁", 18613)
    yield s.finish(
        "𡭒",
        "爫と尸と冊と寸、右に司",
        s.part("爫", 25632, 43, 599, 553, 835),
        fit(
            [p, [start(151, 748)] + a[3:16] + [line(216, 723), END], b, c, d, e],
            26,
            223,
            546,
            597,
        ),
        s.part("寸", 15671, 35, -80, 546, 208),
        s.part("司", 11925, 566, -69, 965, 807),
    )
    yield s.finish(
        "𡭙",
        "上に小、同の外側と一",
        ink(s.part("小", 15709, 87, 547, 906, 828), 3, 7),
        s.part("冂", 10946, 166, -80, 875, 535),
        s.cross(285, 710, 282, 0.62),
    )
    yield s.finish(
        "𡮖",
        "小と又の間から右に出と几を置く",
        s.part("小", 15709, 31, 471, 505, 836),
        crossing(s),
        s.part("出", 11127, 552, 460, 928, 832),
        s.part("几", 11093, 532, 84, 959, 421),
    )


def short(s):
    p = s.glyph("先", 10853)[0]
    yield s.finish(
        "𡮡",
        "小を二つ、下に折れと目と儿",
        *[ink(s.part("小", 15709, x, 500, x + 428, 833), 4, 4) for x in (48, 521)],
        s.part("目", 27746, 402, 192, 864, 480),
        solid(82, 218, 797, 245),
        s.upright(184, 225, 492),
        fit([[start(363, 382), *p[9:26], END]], 77, -74, 953, 242),
    )
    p = s.glyph("先", 10853)[0]
    yield s.finish(
        "𡮧",
        "囧の下に儿をつなぎ、下に尗",
        s.part("囧", 13142, 137, 429, 877, 818),
        fit([[start(363, 382), *p[9:26], END]], 52, 276, 928, 486),
        s.part("尗", 15721, 52, -76, 953, 306),
    )


def lame(s, x=410):
    return [
        s.part("尪", 15750, 35, -78, x, 837, keep=(1,)),
        s.part("尪", 15750, x - 130, -57, 963, 506, keep=(0,)),
    ]


def lame_eight(s, r=431):
    return [
        s.part("尩", 15749, 36, -78, r - 175, 561, keep=(0,)),
        s.part("尩", 15749, r - 135, -54, 956, 524, keep=(1,)),
        s.part("尩", 15749, 43, 514, r, 833, keep=(2, 3)),
    ]


def feet(s):
    yield s.finish("𡯇", "尢に刂", *lame(s, 544), knife(s, 574, 119, 893, 792))
    p = s.glyph("㐄", 2450)[0]
    yield s.finish(
        "𡯍",
        "尢の右に縦と二本の横を置き、下の横は左を折る",
        *lame(s, 468),
        fit([p[:3] + p[6:]], 472, 72, 940, 791),
    )
    yield s.finish(
        "𡯎",
        "尢の右に三本の払い",
        *lame(s, 523),
        s.part("彡", 17356, 538, 107, 905, 570),
    )
    yield s.finish(
        "𡯒",
        "尣の内に日、中央の横は右に届かない",
        *lame_eight(s, 480),
        s.part("曰", 20612, 541, 127, 904, 803),
    )
    p = s.glyph("力", 11384)[0]
    yield s.finish(
        "𡯔",
        "尢の右に八と力",
        *lame(s, 407),
        ink(s.stroke("㇒", 413, 555, 577, 827), 9, 6),
        drop(s, 743, 572, 929, 817),
        ink(fit([p[:2] + p[4:]], 434, 100, 869, 614), 5, 3),
    )
    yield s.finish(
        "𡯙",
        "尢の右は日、中の横画は右に開く",
        *lame(s, 456),
        s.part("曰", 20612, 498, 96, 880, 804),
    )


def steps(s):
    yield s.finish(
        "𡯛", "尣に左", *lame_eight(s, 407), s.part("左", 16668, 399, 121, 969, 838)
    )
    yield s.finish(
        "𡯜", "尢に穴", *lame(s, 408), s.part("穴", 29262, 422, 126, 948, 830)
    )
    yield s.finish(
        "𡯲",
        "尣に山形と王",
        *lame_eight(s, 391),
        s.part("㞷", 3488, 434, 122, 944, 831),
    )
    yield s.finish(
        "𡯾", "尢に酋", *lame(s, 384), s.part("酋", 40966, 398, 116, 951, 828)
    )
    yield s.finish(
        "𡯿", "尢に負", *lame(s, 393), s.part("負", 38778, 406, 114, 926, 839)
    )
    yield s.finish(
        "𡰂", "尣に畏", *lame_eight(s, 389), s.part("畏", 27000, 410, 104, 949, 825)
    )


def ends(s):
    yield s.finish(
        "𡰃", "尢の右は爫と缶", *lame(s, 372), s.part("䍃", 6643, 388, 113, 954, 837)
    )
    yield s.finish(
        "𡰕", "尣に童", *lame_eight(s, 377), s.part("童", 29539, 403, 123, 934, 841)
    )
    yield s.finish(
        "𡰖",
        "尢の右に爫と是",
        *lame(s, 376),
        s.part("爫", 25632, 379, 598, 943, 839),
        s.part("是", 20306, 386, 115, 947, 592),
    )
    yield s.finish(
        "𡰝",
        "尢の右は草冠、二口と隹",
        *lame(s, 340),
        *paired(s, 361, 956, 653, 837),
        s.part("雚", 43244, 350, 102, 944, 646, keep=(1, 2, 3, 4, 5, 6, 7)),
    )
    yield s.finish(
        "𡰟", "尣の右に羸", *lame_eight(s, 348), s.part("羸", 31949, 364, 109, 956, 838)
    )
    peak = hill(s, 372, 67, 889, 641)
    yield s.finish(
        "𡰡",
        "尣の右は爫と巂。隹は左払い、冏の中を分ける",
        *lame_eight(s, 342),
        ink(s.part("爫", 25632, 347, 644, 942, 840, keep=(2,)), 7, 7),
        ink(s.part("爫", 25632, 578, 668, 911, 758, keep=(0, 1)), 10, 6),
        peak,
    )


def body(s):
    return s.part("尸", 15778, 42, -77, 893, 816)


def bodies(s):
    p = s.glyph("尸", 15778)[1]
    yield s.finish(
        "𡰣",
        "尸の上の横画の左を開く",
        fit(
            [
                [start(166, 501)]
                + p[2:14]
                + [
                    line(165, 756),
                    line(173, 726),
                    line(807, 726),
                    line(807, 515),
                    line(228, 515),
                    line(166, 551),
                    END,
                ]
            ],
            52,
            -72,
            904,
            803,
        ),
    )
    yield s.finish("𡰨", "尸の下に丁", body(s), s.part("丁", 9512, 198, -77, 951, 414))
    p = s.glyph("夕", 14028)[0]
    yield s.finish(
        "𡱃",
        "尸の下は夕から点を除いた形と巾",
        s.part("㞔", 3453, 48, -78, 899, 823, keep=(2, 3)),
        ink(fit([p[:4] + p[6:]], 229, 197, 834, 569), 5, 6),
        s.part("巾", 16701, 294, -74, 925, 252),
    )
    yield s.finish(
        "𡱊",
        "尸の中に折れ、下に水",
        s.part("尸", 15778, 45, -77, 859, 817),
        s.stroke("㇆", 232, -79, 947, 387),
        s.part("水", 22927, 224, -47, 791, 303),
    )
