"""Local CFF revisions of the second round of GJ proofs.

Start with named Noto contours. Join and adjust the terminals in the
1000-em source. Never trace reference outlines or copy points from them.
"""

from __future__ import annotations

from noto_parts import check

from ..mincho.names import line


def transform(ops, fn):
    return [(op, tuple(fn(*p) for p in pts)) for op, pts in ops]


def fit(ops, start, extent, goal, size):
    x0, y0 = start
    tx, ty = goal

    def point(x, y):
        return tx + round((x - x0) * size[0] / extent[0]), ty + round(
            (y - y0) * size[1] / extent[1]
        )

    return transform(ops, point)


def months(paths, extra):
    # Remove the attached 艹 of JP 萉. Both counters and the curved edge of
    # the 月 remain in JP position. Above it the separate crown comes from 莒.
    p = paths[0]
    check(p[15] == line(348, 608) and p[43] == line(314, 570), "Unexpected 萉 crown")
    paths[0] = p[:16] + p[43:]


def vertical(paths, extra):
    # Undo the seagull-shaped lean in the top box of 慣, with both counters.
    check(paths[9][1] == line(328, 658), "Unexpected 毌")
    for j in range(5, 10):
        paths[j] = transform(
            paths[j],
            lambda x, y: (
                (x - round((y - 673) * (115 if x < 760 else 78) / 1000), y)
                if 377 <= x <= 860
                else (x, y)
            ),
        )


def level(paths, extra):
    p = paths[2]
    check(p[5] == line(659, 339) and p[36] == line(720, 348), "Unexpected 毛")
    for i in (slice(5, 13), slice(25, 37)):
        p[i] = transform(p[i], lambda x, y: (x, y + round((690 - x) * 14 / 100)))


def wood(original, j, x, y, width, height, extra):
    # The last stroke of the right-hand 木 in 森.
    p = extra[1]
    check(
        p[11] == line(726, 271) and p[15][1][-1] == (746, 278), "Unexpected sweep in 森"
    )
    sweep = fit(p[11:16], (726, 278), (247, 290), (x, y), (width, height))
    return original[:j] + sweep + original[j + 4 :]


def tree(paths, extra):
    paths[4] = wood(paths[4], 29, 307, 296, 184, 269, extra)


def plough(paths, extra):
    paths[0] = wood(paths[0], 23, 304, 358, 188, 283, extra)


def grove(paths, extra):
    paths[1] = wood(paths[1], 16, 791, 652, 172, 218, extra)


def rice(paths, extra):
    # Replace the loose dot beside 米 with a separate sweep from 森.
    sweep = fit(extra[1][11:16], (726, 278), (247, 290), (730, 597), (219, 164))
    sweep[1:3] = transform(sweep[1:3], lambda x, y: (x - 11, y - 3))
    paths[0] = [("moveTo", sweep[0][1]), *sweep[1:], ("closePath", ())]


def capital(paths, extra):
    p = paths[2]
    check(p[2] == line(671, 468) and p[18] == line(580, 559), "Unexpected 景")
    p[2:4] = [line(671, 468), line(671, 559)]
    p[18:21] = [line(609, 559), line(609, 468)]


def roof(paths, extra):
    # Use the connected right sweep from the Japanese form of 全 in 兪.
    p = paths[6]
    check(p[5][1][-1] == (321, 767), "Unexpected 歈")
    p[6:8] = fit(extra[0][1:5], (524, 784), (451, 374), (321, 767), (247, 218))
    p[9:10] = transform(p[9:10], lambda x, y: (x + 8, y + 13))


def car(paths, extra):
    p = paths[0]
    check(p[13] == line(482, 321), "Unexpected 珲")
    p[10:14] = [
        ("curveTo", ((479, 465), (428, 367), (397, 303))),
        line(453, 289),
        line(469, 321),
    ]


def dot(paths, extra):
    p = paths[1]
    check(p[35][1][-1] == (890, 204), "Unexpected 車")
    # Restore the point on the right of 車 with the terminal from 犬.
    p[36:36] = [
        line(890, 268),
        *fit(extra[0][2:4], (604, 779), (210, 160), (890, 306), (87, 131)),
    ]


def stone(paths, extra):
    # A short stroke beside 石 must be a dot. Omit the unrelated slash
    # accidentally nominated with 頁 and take the dog radical's dot.
    paths[2] = fit(extra[0], (595, 770), (210, 160), (302, 680), (116, 152))


def use(paths, extra):
    p = paths[4]
    check(p[2] == line(774, 140) and p[10] == line(839, 427), "Unexpected 用")
    p[3:10] = [line(774, -79), *transform(p[17:19], lambda x, y: (x + 612, y))]


def square(paths, extra):
    p = paths[3]
    check(p[1] == line(392, 22), "Unexpected 匚 corner")
    p[1:5] = [
        line(392, -48),
        line(404, -48),
        ("curveTo", ((430, -48), (456, -35), (456, -28))),
        line(456, -11),
    ]


def mountain(paths, extra):
    a, b = paths[0], paths[1]
    check(a[12] == line(77, 580) and b[7] == line(104, 39), "Unexpected 凯")
    a[12:16] = [
        line(77, 509),
        *transform(a[18:20], lambda x, y: (x - 331, y)),
        line(137, 547),
    ]
    # Take the left foot of 比, complete with its projecting baseline.
    check(extra[1][1] == line(167, 51), "Unexpected 比")
    b[7:14] = transform(
        extra[1][1:8],
        lambda x, y: (
            104 + round((x - 167) * (0.63 if x < 167 else 60 / 65)),
            32 + round((y - 51) * 0.9),
        ),
    )


def old(paths, extra):
    # Put back the short sloping stroke in 老. Fit the contour of JP 老
    # between the original two joins in the TC drawing.
    p = paths[0]
    check(p[29] == line(554, 445) and p[34] == line(554, 474), "Unexpected 嗜")
    check(extra[0][22] == line(314, 20), "Unexpected 老")
    p[17:35] = transform(
        extra[0][22:39],
        lambda x, y: (
            491 + round((x - 314) * 63 / 65)
            if x <= 379
            else 554 + round((x - 379) * 374 / 523),
            318 + round((y + 56) * 211 / 422),
        ),
    )


def hook(paths, extra):
    p = paths[0]
    check(p[2] == line(827, 345) and len(p) == 21, "Unexpected 壭")
    p[3:11] = [
        ("curveTo", ((827, 149), (822, 124), (806, 115))),
        *transform(p[4:9], lambda x, y: (x + 20, y - 8)),
        ("curveTo", ((821, 35), (893, 39), (893, 119))),
        line(893, 337),
    ]


def shrine(paths, extra):
    # The short extra stroke of 衤 is fused to the last dot. Close the
    # return curve at the old join on the vertical to leave 礻.
    p = paths[2]
    check(p[2] == line(226, 398) and p[24][1][-1] == (269, 379), "Unexpected 袵")
    paths[2] = [
        ("moveTo", p[2][1]),
        *p[3:24],
        ("curveTo", (*p[24][1][:2], (226, 398))),
        p[-1],
    ]


def hermit(paths, extra):
    p = paths[0]
    check(p[12] == line(377, 49) and p[17] == line(829, -60), "Unexpected 苮")
    p[12:16] = [*transform(p[17:20], lambda x, y: (x - 452, y)), line(440, 13)]


def full(paths, extra):
    p = paths[4]
    check(p[18] == line(466, 142) and p[23] == line(713, 61), "Unexpected 満")
    p[18:22] = [*transform(p[23:26], lambda x, y: (x - 247, y)), line(512, 109)]


def foot(paths, extra):
    # Identical construction in 缶, 屯, 岩 and 鸟. Translate the left foot
    # of Japanese 山, matching the original stem width and the lower edge
    # of its horizontal. All placements refer to the source-side CFF.
    for j, start, x, width, edge, drop in (
        (4, 32, 176, 63, -27, 53),
        (0, 4, 376, 62, -23, 52),
        (2, 12, 401, 62, 590, 47),
        (2, 4, 378, 57, 471, 21),
        (5, 25, 410, 63, -12, 56),
        (4, 22, 484, 59, 252, 60),
        (1, 7, 435, 61, 545, 43),
        (2, 5, 555, 59, 295, 47),
    ):
        if j >= len(paths):
            continue
        p = paths[j]
        if len(p) <= start + 4 or p[start][1][-1][0] != x:
            continue
        check(
            p[start + 3][1][-1][1] == edge and extra[0][11] == line(115, -75),
            "Unexpected foot",
        )
        new = fit(extra[0][11:15], (115, 46), (67, 121), (x, edge), (width, drop))
        p[start : start + 4] = new
        return
    raise ValueError("Unknown corner")


def inside(paths, extra):
    p = paths[2]
    check(p[3][1][-1] == (453, 177), "Unexpected 讷")
    p[3:5] = transform(p[3:5], lambda x, y: (x + 14 if x < 501 else x, y))


def eight(paths, extra):
    p = paths[2]
    check(p[2] == line(571, 826) and len(p) == 9, "Unexpected 兊")
    paths[2] = [
        ("moveTo", p[2][1]),
        *p[3:6],
        ("curveTo", (*p[6][1][:2], (586, 838))),
        p[-1],
    ]


def moon(paths, extra):
    # Join the left and right upper corners of the inner 月 without
    # the two serifs rising into the bottom of 文.
    p = paths[5]
    check(p[4] == line(761, 409) and p[7] == line(531, 372), "Unexpected 緕")
    paths[5] = [
        ("moveTo", ((531, 426),)),
        ("curveTo", ((570, 442), (615, 464), (643, 482))),
        ("curveTo", ((684, 456), (728, 429), (761, 424))),
        *p[5:7],
        p[-1],
    ]
    a = paths[4]
    a[21:23] = [line(826, 402)]


def frame(paths, extra):
    foot(paths, extra)
    p = paths[1]
    check(p[13] == line(494, 176), "Unexpected 榧")
    p[12:16] = [line(461, 275), line(470, 245), line(582, 245)]


def husband(paths, extra):
    p = paths[0]
    check(p[17][1][-1] == (294, 244) and extra[0][6] == line(515, 370), "Unexpected 邞")
    p[17] = ("curveTo", ((207, 10), (284, 165), (301, 315)))
    last = fit(extra[0][7:11], (515, 370), (449, 445), (301, 315), (236, 310))
    last[0:2] = transform(last[0:2], lambda x, y: (x - 10, y - 4))
    last[-1:] = transform(last[-1:], lambda x, y: (x, y + 13))
    p[18:20] = last


def favour(paths, extra):
    p = paths[8]
    check(p[3] == line(624, 308) and p[12] == line(686, 309), "Unexpected 繐")
    p[3:13] = [
        line(624, 302),
        line(420, 302),
        line(428, 272),
        *transform(extra[4][22:26], lambda x, y: (x + 14, y - 434)),
        line(686, 302),
    ]


def high(paths, extra):
    p = paths[1]
    check(p[1] == line(809, 841) and p[31][1][-1] == (679, 754), "Unexpected 嶠")
    bar = fit(extra[0][4:10], (56, 710), (895, 94), (411, 750), (476, 88))
    paths[1] = [
        ("moveTo", bar[0][1]),
        *bar[1:],
        line(599, 750),
        *p[5:31],
        ("curveTo", ((654, 692), (668, 722), (679, 750))),
        p[-1],
    ]
