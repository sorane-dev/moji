"""Forms of 黽 with a closed centre and, separately, a sloping left shoulder."""

from .alternates import END, curve, line, shift, start, window
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def closed(p):
    # Route the inside of the long hook to the foot of the other upright.
    return [
        p[:16] + [line(610, 6)] + p[23:],
        [
            start(444, 52),
            line(444, 749),
            line(548, 749),
            line(548, 6),
            line(526, 6),
            curve((456, 6), (444, 18), (444, 52)),
            END,
        ],
    ]


def body(s, l=84, b=-63, r=965, t=454):
    p, *holes = s.glyph("黽", 47041)
    return fit([*closed(p), *holes], l, b, r, t)


def lower(s, t=439, l=83, r=966):
    return s.part("竈", 29479, l, -63, r, t, keep=range(1, 9))


def frog(s, rising=False):
    p, *q = s.glyph("鼀", 47046)
    if rising:
        p[67:69] = [
            line(392, 242),
            line(316, 282),
            curve((280, 273), (224, 255), (184, 248)),
        ]
        q[2] = [
            start(392, 165),
            line(171, 165),
            line(171, 214),
            curve((263, 221), (329, 223), (364, 226)),
            line(392, 225),
            END,
        ]
    return [
        [start(593, 46), *p[2:84], line(593, -15), END],
        [
            start(450, 26),
            line(450, 406),
            line(532, 406),
            line(532, -15),
            *p[84:86],
            END,
        ],
        *q,
    ]


def draw(original):
    s = Drawing(original)
    yield finish(s, "鼀", "土の下は儿。黽の中央を下の曲がりまで通す", frog(s))
    yield finish(
        s,
        "𣤶",
        "左の横画を右上がりにして中央を閉じた鼀の右に欠",
        fit(frog(s, True), 37, -61, 544, 838),
        s.part("歙", 22553, 542, -71, 969, 837, keep=(7,)),
    )
    yield finish(
        s,
        "𥩋",
        "穴の下に鼀。黽の中央を下まで通す",
        s.part("窓", 29342, 44, 583, 953, 836, keep=(5,)),
        fit(frog(s), 54, -67, 940, 598),
    )

    a, b, p, *q = s.glyph("鼇", 47061)
    base = p[:15] + [line(602, -13)] + p[22:]
    base[43:47] = shift(base[43:47], 10, 0)
    middle = [
        start(450, 28),
        line(450, 382),
        line(541, 382),
        line(541, -13),
        *p[15:17],
        END,
    ]
    a[1:3] = shift(a[1:3], -32, -31)
    yield finish(
        s,
        "鼇",
        "敖の三本目の横と攵の左払いが接する。黽の中央を下の曲がりまで通す",
        a,
        b,
        base,
        middle,
        q,
        variation=2,
    )
    a, b, p, *q = s.glyph("鼊", 47070)
    mid = [
        start(450, 30),
        line(450, 383),
        line(530, 383),
        line(530, -11),
        *p[73:75],
        END,
    ]
    yield finish(
        s,
        "鼊",
        "辛の頭は縦画。黽の中央を底まで通す",
        a,
        b,
        [start(591, 49), *p[2:73], line(591, -11), END],
        mid,
        q,
    )
    yield finish(
        s,
        "𪓛",
        "央の下に中央を閉じた黽",
        s.part("央", 14065, 44, 447, 958, 840),
        lower(s, 448),
    )
    yield finish(
        s,
        "𪓧",
        "辰の下に中央を閉じた黽",
        s.part("辱", 40041, 48, 431, 951, 841, keep=(0, 2)),
        lower(s, 413),
    )
    yield finish(
        s,
        "𪓭",
        "四つの又の下に中央を閉じた黽",
        *[
            ink(s.part("叕", 11875, x, b, x + 425, b + 202, keep=(0,)), 3, 3)
            for b in (636, 423)
            for x in (57, 511)
        ],
        lower(s, 396),
    )
    yield finish(
        s,
        "𪓲",
        "日と皿の下に中央を閉じた黽",
        s.part("昷", 20318, 52, 419, 961, 839),
        lower(s, 402),
    )
    yield finish(
        s,
        "𪓵",
        "酋の頭を八にする。下は中央を閉じた黽",
        s.part("酋", 40966, 50, 414, 957, 839),
        lower(s, 397),
    )
    yield finish(
        s,
        "𪓶",
        "出、攵の下に中央を閉じた黽",
        s.part("出", 11127, 95, 458, 448, 834),
        ink(s.part("攵", 19897, 470, 445, 947, 838), 4, 4),
        lower(s, 438),
    )
    yield from shoulders(s)
    p, *q = s.glyph("黽", 47041)

    yield finish(
        s,
        "僶",
        "人偏に黽。下の左上は斜めの払い、中央は下端まで通す",
        s.part("亻", 9780, 29, -76, 282, 837),
        fit([*closed(sloping(p)), *q[:5]], 279, -67, 969, 819),
        variation=2,
    )


def sloping(p):
    return p[:49] + [
        line(382, 318),
        line(179, 318),
        line(179, 442),
        curve((238, 448), (315, 460), (346, 468)),
        line(359, 489),
        line(310, 536),
        curve((281, 515), (222, 492), (171, 478)),
        line(115, 502),
        END,
    ]


def shoulder(p):
    # The cut is at the upper left of the lower pair, not in the hook.
    return [
        start(488, 539),
        curve((478, 520), (466, 501), (454, 487)),
        *p[2:-2],
        line(563, 325),
        line(456, 325),
        line(456, 455),
        curve((474, 460), (495, 470), (511, 480)),
        curve((522, 477), (531, 478), (538, 485)),
        END,
    ]


def shoulders(s):
    ps = s.glyph("繩", 31431)
    ps[3] = [
        start(488, 544),
        curve((477, 524), (465, 506), (449, 491)),
        *ps[3][2:51],
        line(562, 338),
        line(455, 338),
        line(455, 463),
        curve((472, 468), (495, 479), (511, 489)),
        curve((521, 486), (531, 487), (537, 494)),
        END,
    ]
    yield finish(
        s, "繩", "黽の左上の払いを中央の縦画から離す", ps[:8] + ps[9:], variation=1
    )

    ps = s.glyph("蠅", 61933, 0)
    ps[2] = shoulder(ps[2])
    yield finish(
        s, "蠅", "黽の左上の払いを中央の縦画から離す", ps[:4] + ps[5:], variation=3
    )

    ps = s.glyph("蠅", 62667, 1)
    ps[2] = shoulder(ps[2])
    yield finish(
        s,
        "𡢘",
        "女偏に黽。下の左上の払いを中央の縦画から離す",
        s.part("妡", 14293, 33, -79, 401, 835, keep=(0, 2)),
        fit(ps[:4] + ps[5:8], 412, -59, 973, 813),
        variation=0,
    )
    ps = s.glyph("蠅", 61933, 0)
    ps[2] = shoulder(ps[2])
    yield finish(
        s,
        "𥀨",
        "皮と黽。下の左上の払いを中央の縦画から離す",
        s.part("㿸", 5754, 25, -76, 438, 835, keep=(9, 10)),
        fit(ps[:4] + ps[5:7], 443, -61, 971, 801),
    )

    ps = s.glyph("鼂", 47051)
    ps[1] = ps[1][:42] + [line(392, 261), line(183, 261), END]
    yield finish(
        s,
        "鼂",
        "黽の左上を横画にして中央の縦画につなぐ",
        ps,
        window(179, 178, 392, 232),
        variation=2,
    )

    yield from shelled(s)

    top, p, l, r, m, *q = s.glyph("竈", 29479)
    p = p[:35] + [
        line(545, 411),
        line(505, 436),
        *m[1:5],
        line(444, 371),
        line(470, 395),
        line(404, 445),
        line(374, 411),
        *p[35:],
    ]
    yield finish(
        s,
        "𢥼",
        "立心偏に竈。黽の中央は上が開き、縦画は下端まで通す",
        s.part("㦕", 3992, 27, -78, 311, 835, keep=(0, 1, 2)),
        fit([top, p, l, r, *q], 280, -62, 978, 841),
    )

    ps = s.glyph("澠", 24326)
    p = ps[3]
    m = [start(562, 30), line(562, 747), line(640, 747), line(640, -9), *p[16:18], END]
    ps[3] = (
        p[:16]
        + [line(701, -9)]
        + p[23:49]
        + [
            line(501, 491),
            line(449, 534),
            curve((421, 514), (378, 492), (347, 483)),
            line(294, 505),
            END,
        ]
    )
    ps[9] = [
        start(501, 311),
        line(355, 311),
        line(355, 450),
        curve((395, 453), (459, 471), (477, 476)),
        line(501, 474),
        END,
    ]
    yield finish(
        s, "澠", "黽の左の払いを中央につなぎ、右の縦画は底まで通す", ps, m, variation=2
    )


def shelled(s):
    for v, cid, n, offset in ((3, 47065, 1, 0), (5, 62995, 3, 11), (7, 62995, 3, 11)):
        ps = s.glyph("鼈", cid, 2 if n == 3 else None)
        p = ps[n]
        # Noto connects the slant to the middle of the frame. Separate
        # it from the stem, as well as the upper dot from the corner.
        diag = [
            start(199, 646),
            curve((193, 607), (182, 559), (171, 528)),
            line(184, 519),
            curve((204, 540), (226, 573), (237, 604)),
            curve((248, 604), (254, 611), (256, 620)),
            END,
        ]
        point = [
            start(381, 802),
            line(373, 790),
            curve((402, 783), (455, 765), (483, 738)),
            curve((529, 720), (565, 798), (381, 802)),
            END,
        ]
        ps[n] = (
            p[: 72 - offset]
            + p[78 - offset : 92 - offset]
            + [line(466, 736)]
            + p[96 - offset :]
        )
        note = "上の点と冂の中の払いを離す"
        if v == 7:
            ps[n] = (
                ps[n][:19]
                + [
                    line(392, 174),
                    line(172, 174),
                    line(172, 226),
                    *s.glyph("鼈", 47065)[1][22:26],
                ]
                + ps[n][21:]
            )
            ps.pop(1)
            note += "。黽の左上を払って縦画から離す"
        yield finish(s, "鼈", note, ps, diag, point, variation=v)

    for v in (4, 6, None):
        p = s.glyph("鄨", 40887)[6]
        p = p[:22] + p[28:]
        p[27:33] = shift(p[27:33], 0, -25)
        p[29:31] = shift(p[29:31], -21, -5)
        if v == 6:
            outside = [
                s.part("幣", 16849, 112, 663, 246, 814, keep=(1,)),
                s.part("幣", 16849, 353, 673, 491, 819, keep=(2,)),
            ]
            p = [start(461, 741), *p[3:10], line(100, 731), *p[17:-3], END]
        else:
            outside = [
                [
                    start(386, 811),
                    line(377, 798),
                    curve((407, 789), (465, 763), (492, 735)),
                    curve((550, 716), (561, 801), (386, 811)),
                    END,
                ]
            ]
            p = [start(473, 731), *p[3:-3], END]
        arm = s.part("蹩", 39489, 529, 442, 966, 841, keep=(4, 5))
        if v is None:
            inner = [
                ink(s.part("雨", 43272, x, y, x + 78, y + 60, keep=(0,)), 6, 4)
                for x in (179, 350)
                for y in (502, 589)
            ]
            yield finish(
                s, "𪔀", "上に四点と攵、下に黽", p, *outside, arm, *inner, lower(s, 424)
            )
        else:
            left = (
                s.upright(184, 504, 643, 50)
                if v == 4
                else [
                    start(198, 643),
                    curve((198, 592), (191, 533), (181, 492)),
                    line(200, 484),
                    curve((222, 509), (239, 563), (241, 610)),
                    line(251, 627),
                    END,
                ]
            )
            note = "左払いと点" if v == 4 else "丷"
            yield finish(
                s,
                "鼈",
                "頭は" + note + "。冂の内は縦画を三本",
                p,
                *outside,
                arm,
                left,
                s.upright(358, 519, 643, 50),
                lower(s, 421),
                variation=v,
            )
