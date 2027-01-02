"""Stroke variants of 彐, 忄, 心 and 戈 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from sweeps(original)
    yield from hearts(original)
    yield from lower(original)
    yield from spears(original)


def sweeps(original):
    (p,) = original("彐", 17321)
    q = (
        [
            start(54, 404),
            line(63, 374),
            line(697, 374),
            line(681, 19),
            line(173, 19),
            line(182, -10),
            line(680, -10),
            line(677, -75),
            line(689, -75),
            curve((716, -75), (743, -62), (746, -55)),
            line(765, 374),
        ]
        + shift(p[6:10], 11, 384)
        + [line(766, 404)]
        + p[11:]
    )
    yield form(
        "彐",
        3,
        17321,
        "二画目を左右に延ばす",
        [
            remap(
                q,
                lambda x, y: (
                    x - 59 if 550 < x < 801 else x,
                    y + 26 if 344 < y < 490 else y + 19 if y < 120 else y - 26,
                ),
            )
        ],
    )

    p, eye = original("彖", 17333)
    # The right sweep branches off from the curve of the hook.
    body = (
        p[6:27]
        + [
            curve((591, 1), (608, 117), (567, 234)),
            curve((667, 116), (786, 36), (903, -14)),
        ]
        + p[31:33]
        + [curve((827, 101), (691, 165), (593, 250))]
        + shift(p[34:38], -71, -17)
        + [curve((517, 338), (476, 387), (423, 424))]
        + p[28:29]
        + p[39:43]
    )
    yield form("彖", 3, 17333, "右払いを中央から分岐", [p[:6] + body + p[43:], eye])
    roof = original("彚", 17343)[0]
    yield form(
        "彖",
        2,
        17333,
        "右払いを中央から分岐、上は彚 cid17343",
        [
            [start(46, 509)]
            + body[1:]
            + [line(730, 509)]
            + roof[3:14]
            + [line(665, 509), END]
        ],
    )
    p, q, *eyes = original("彚", 17343)
    yield form(
        "彚",
        1,
        17343,
        "上部の三画目を冖と共有",
        [
            q[:15]
            + [line(730, 529)]
            + remap(p[3:14], lambda x, y: (x, 797 + round((y - 797) * 1.50)))
            + [line(665, 529)]
            + q[15:],
            *eyes,
        ],
    )

    a, b, p = original("御", 17458)
    foot = (
        [line(363, 104)]
        + p[21:24]
        + [line(307, 104), line(245, 104), line(253, 75)]
        + shift(p[32:36], 0, -215)
        + [line(503, 104)]
        + p[31:37]
        + [line(503, 385), curve((527, 388), (537, 397), (538, 411)), line(444, 421)]
    )
    yield form(
        "御",
        4,
        17458,
        "中央の縦画を分け、止の下を水平に",
        [
            a,
            b,
            p[:19]
            + [
                line(444, 446),
                line(454, 446),
                curve((479, 446), (503, 458), (503, 464)),
            ]
            + p[37:],
            [start(444, 104)] + foot + [END],
        ],
    )

    a, _, b, d, eye = original("微", 62194, 1)
    p = original("微", 17483)[1]
    foot = (
        [start(266, 330), line(274, 301), line(352, 301)]
        + remap(p[7:11], lambda x, y: (x, round(y * 0.784)))
        + p[11:18]
        + [
            line(561, 301),
            line(621, 301),
            curve((635, 301), (645, 306), (648, 316)),
            line(581, 374),
            line(545, 330),
            END,
        ]
    )
    yield form("微", 4, 62194, "下に横画二本、儿は微 cid17483", [a, b, d, eye, foot])


def hearts(original):
    *tail, p = original("忍", 17530)
    q = (
        p[:6]
        + [
            curve((555, 503), (652, 469), (750, 443)),
            curve((743, 429), (734, 420), (724, 412)),
        ]
        + p[11:17]
        + [
            curve((783, 368), (798, 390), (812, 427)),
            curve((855, 415), (895, 408), (925, 404)),
            curve((929, 434), (945, 454), (968, 461)),
            line(969, 472),
            curve((923, 475), (879, 481), (833, 489)),
            curve((852, 554), (863, 641), (871, 736)),
        ]
        + p[18:]
    )
    eye = (
        [start(484, 603)]
        + p[8:10]
        + [
            curve((798, 633), (786, 550), (771, 500)),
            curve((668, 521), (566, 559), (484, 603)),
            END,
        ]
    )
    yield form("忍", 3, 17530, "斜画を刀の右まで延ばす", [*tail, q, eye])

    *left, p = original("忰", 17589)
    yield form(
        "忰",
        2,
        17589,
        "九の末をはねない",
        [*left, p[:12] + [line(924, 405), line(924, 463), line(847, 460)] + p[19:]],
    )
    a, b, c, p, *rest = original("悟", 17859)
    yield form(
        "悟",
        2,
        17859,
        "五の上の横画を短く",
        [a, b, c, p[:17] + shift(p[17:21], -235, 0) + p[21:], *rest],
    )

    a, b, c, t, _, _, p = original("惇", 17932)
    # The top and bottom horizontal strokes are shared with the box.
    q = (
        t[:2]
        + [line(431, 692), line(431, 356)]
        + p[25:-1]
        + [line(611, 270)]
        + p[1:22]
        + [
            curve((854, 320), (887, 323), (922, 331)),
            line(847, 398),
            line(808, 356),
            line(785, 356),
            line(785, 692),
        ]
        + t[2:]
    )
    yield form(
        "惇",
        2,
        17932,
        "亠と子の間を二段に",
        [a, b, c, q, window(495, 540, 721, 692), window(495, 356, 721, 511)],
    )

    a, b, c, d, p, *eyes = original("惠", 17972)
    sweep = [line(422, 372), line(352, 278)]
    yield form(
        "惠",
        2,
        17972,
        "田の下を左払い",
        [
            a,
            b,
            c,
            d,
            p[:2] + sweep + p[4:12] + [line(384, 279), line(510, 372)] + p[14:],
            *eyes,
        ],
    )
    side = remap(
        d, lambda x, y: (815 + round(0.95 * (x - 436)), 836 + round(0.68 * (y - 208)))
    )
    q = (
        p[:3]
        + [line(466, 271), line(79, 271), line(88, 241), line(825, 241)]
        + p[8:11]
        + [curve((712, 311), (766, 284), (800, 271)), line(531, 271)]
        + p[13:24]
        + remap(p[24:28], lambda x, y: (x - 101, y - 8 if y > 740 else y))
        + p[28:]
    )
    yield form(
        "惠", 3, 17972, "右上に点、下の横画を水平に", [a, b, c, d, q, *eyes, side]
    )

    a, _, d, b, c, eye, p = original("愛", 18069)
    dot = remap(
        d, lambda x, y: (422 + round(0.68 * (x - 440)), 553 + round(0.82 * (y - 552)))
    )
    side = shift(dot, 247, -63)
    # Extend the leading stroke of 夂 through 心, with the additional dot inside.
    body = (
        p[:2]
        + [curve((338, 348), (352, 332), (448, 332))]
        + p[3:18]
        + [line(458, 254), line(529, 332)]
        + remap(p[23:31], lambda x, y: (x + 126, y))
        + [
            line(572, 384),
            curve((599, 419), (623, 471), (638, 502)),
            curve((658, 502), (671, 508), (679, 520)),
            line(584, 554),
            curve((559, 484), (529, 429), (487, 384)),
        ]
        + p[31:]
    )
    yield form(
        "愛",
        3,
        18069,
        "夂の初画が心を貫き、中に点二つ",
        [
            a,
            dot,
            side,
            b,
            c,
            [
                eye[0],
                eye[1],
                curve((474, 131), (438, 173), (413, 212)),
                line(430, 226),
                END,
            ],
            body,
        ],
    )

    a, b, c, d, p, *rest = original("慨", 58855, 1)
    yield form(
        "慨", 11, 58855, "既の上の短い払いを省く", [a, b, c, d, p[:28] + p[33:], *rest]
    )


def lower(original):
    a, b, c, p, d, *eyes = original("慺", 18254)
    field = p[:9] + p[50:64] + p[69:]
    box = (
        [start(599, 482)]
        + p[10:49]
        + [line(661, 448), curve((681, 450), (690, 459), (693, 472)), END]
    )
    yield form("慺", 3, 18254, "田の下で縦画を切る", [a, b, c, field, box, d, *eyes])
    q = (
        p[:1]
        + remap(p[5:10], lambda x, y: (x, y + 103))
        + [line(599, 548), line(376, 548), line(384, 519), line(599, 519)]
        + p[10:49]
        + [line(661, 519)]
        + shift(p[55:59], -2, -97)
        + [line(661, 548), line(661, 612)]
        + shift(p[50:54], 0, 103)
        + p[60:]
    )
    yield form(
        "慺",
        1,
        18254,
        "中央の長い横画を中の下へ移す",
        [
            a,
            b,
            c,
            q,
            d,
            window(455, 641, 599, 719),
            window(661, 641, 808, 719),
            *eyes[4:],
        ],
    )

    a, b, c, d, e, f, p, *eyes = original("慿", 18267)
    top = (
        [start(373, 420), line(384, 420), curve((409, 420), (437, 432), (437, 439))]
        + p[7:40]
        + [END]
    )
    feet = (
        p[:2]
        + [
            line(477, 347),
            line(477, 364),
            curve((497, 368), (507, 376), (509, 389)),
            line(418, 399),
            line(418, 347),
        ]
        + p[44:46]
        + [line(418, 323)]
        + shift(p[51:54], -179, 32)
        + [line(477, 323)]
        + p[50:]
    )
    yield form(
        "慿", 2, 18267, "馬の下の左払いを縦画に", [a, b, c, d, e, f, top, feet, *eyes]
    )

    dot, side, a, b, c, d, e, p, eye = original("憂", 18273)
    body = (
        [start(450, 241)]
        + p[3:17]
        + [
            curve((325, 253), (335, 241), (365, 241)),
            curve((272, 151), (165, 96), (72, 48)),
        ]
        + p[19:33]
        + [line(394, 179), END]
    )
    q = (
        body[:1]
        + shift(p[3:11], 28, 0)
        + [
            line(505, 289),
            line(593, 353),
            curve((614, 351), (628, 358), (633, 369)),
            line(550, 409),
            curve((526, 356), (502, 322), (462, 289)),
        ]
        + body[9:-1]
    )
    yield form(
        "憂",
        3,
        18273,
        "夂の初画が心を貫く",
        [
            remap(
                dot,
                lambda x, y: (
                    403 + round(0.76 * (x - 434)),
                    414 + round(0.84 * (y - 412)),
                ),
            ),
            side,
            a,
            b,
            c,
            d,
            e,
            q + [END],
            eye,
        ],
    )

    bar = original("言", 37503)[0]
    for ch, cid in (("憧", 18333), ("憶", 18366)):
        *rest, t, eye = original(ch, cid)
        top = remap(
            bar,
            lambda x, y: (453 + round(0.75 * (x - 205)), 786 + round(0.80 * (y - 739))),
        )
        edge = t[12][1][0][1]
        mid = (
            t[:11]
            + [line(t[11][1][0][0], 700)]
            + remap(
                t[12:16], lambda x, y, edge=edge: (x, 700 + round((y - edge) * 0.87))
            )
            + remap(
                t[21:],
                lambda x, y, edge=edge: (
                    (x, 700 + round((y - edge) * 0.87)) if y >= edge else (x, y)
                ),
            )
        )

        eye = remap(eye, lambda x, y: (x, min(700, y)))
        yield form(ch, 2, cid, "立の上を二横、言 cid37503", [*rest, mid, eye, top])

    _, a, b, c, p, e = original("懩", 18462)
    q = (
        p[:36]
        + [
            line(639, 354),
            line(639, 448),
            curve((662, 451), (672, 459), (675, 471)),
            line(578, 483),
            line(578, 354),
        ]
        + p[36:]
    )
    yield form("懩", 2, 18462, "食の中央を縦画に", [a, b, c, q, e])


def spears(original):
    *rest, p = original("戚", 18548)
    yield form(
        "戚",
        2,
        18548,
        "小の上を止に",
        [
            *rest,
            p[:17]
            + [
                line(300, 361),
                line(300, 500),
                curve((321, 503), (331, 512), (332, 524)),
                line(244, 533),
                line(244, 361),
                END,
            ],
        ],
    )

    dot, b, p, *eyes = original("戛", 18549)
    upper = (
        p[:8]
        + [
            line(200, 345),
            line(58, 345),
            line(67, 315),
            line(911, 315),
            curve((925, 315), (934, 321), (938, 331)),
            line(854, 402),
            line(808, 345),
            line(779, 345),
        ]
        + p[16:]
    )
    lower = remap(b, lambda x, y: (x, y - round(max(y - 200, 0) * 0.255)))
    yield form(
        "戛",
        2,
        18549,
        "目の下の横画を両側に延ばす",
        [
            remap(dot, lambda x, y: (x, 305 + round((y - 335) * 0.71))),
            lower,
            upper,
            *eyes,
        ],
    )

    dot, e, p, a, b, c, d, q = original("戢", 18560)
    cross = (
        p[:8]
        + [line(627, 472)]
        + q[15:27]
        + shift(q[27:-1], 0, -30)
        + [
            line(825, 454),
            q[1],
            curve((713, 329), (700, 394), (693, 472)),
            line(931, 472),
            curve((945, 472), (955, 478), (958, 488)),
            line(868, 562),
            line(820, 501),
            line(690, 501),
        ]
        + q[8:11]
        + [curve((613, 720), (616, 603), (624, 501))]
        + p[12:]
    )
    yield form(
        "戢", 2, 18560, "耳の上と戈の横画をつなげる", [dot, e, cross, a, b, c, d]
    )

    a, p, q, *eyes = original("戳", 18588)
    bars = [
        line(221, 745),
        line(221, 643),
        line(54, 643),
        line(62, 614),
        line(221, 614),
        line(221, 508),
        line(39, 508),
        line(47, 479),
        line(221, 479),
    ]
    first = (
        [start(221, 454), line(230, 454), curve((252, 454), (279, 465), (279, 471))]
        + p[49:55]
        + bars
        + [END]
    )
    yield form(
        "戳",
        2,
        18588,
        "羽の左右に横画二本ずつ",
        [
            a,
            p[:12]
            + [line(552, 521)]
            + q[7:13]
            + shift(bars, 270, 0)
            + q[4:7]
            + [line(552, 492)]
            + p[14:44]
            + [
                curve((210, 391), (216, 402), (222, 414)),
                curve((240, 414), (250, 419), (254, 429)),
                line(169, 451),
            ]
            + p[70:],
            first,
            *eyes,
        ],
    )

    a, b, c, d, p, *rest = original("戴", 18591)
    yield form(
        "戴",
        2,
        18591,
        "共の横画の中央にうろこ",
        [
            a,
            b,
            c,
            d,
            p[:7] + [line(364, 238), line(320, 286), line(282, 238)] + p[7:],
            *rest,
        ],
    )

    _, eye, p = original("戻", 18601)
    q = (
        p[:13]
        + [
            line(228, 651),
            line(228, 761),
            curve((420, 761), (672, 768), (823, 783)),
            curve((843, 775), (860, 777), (870, 785)),
            line(787, 846),
            curve((650, 821), (437, 798), (246, 787)),
            line(163, 824),
        ]
        + p[15:]
    )
    yield form("戻", 3, 18601, "戸の初画を斜めに", [eye, q])

    (p,) = original("才", 18642)
    dot = original("戢", 18560)[0]
    yield form("才", 2, 18642, "右上に点、戢 cid18560", [p, shift(dot, -102, 43)])

    p, eye, left = original("技", 18718)
    q = (
        p[:3]
        + [
            curve((461, 374), (429, 330), (391, 297)),
            line(463, 274),
            curve((478, 282), (482, 301), (477, 314)),
            line(499, 380),
        ]
        + p[3:]
    )
    yield form("技", 2, 18718, "又の右払いの起点を左へ折る", [q, eye, left])
