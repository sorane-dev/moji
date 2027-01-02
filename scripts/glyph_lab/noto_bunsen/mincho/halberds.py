"""Noto Serif CJK forms with 戈, 戸, 父, 豆 and 羊 in the supplementary planes."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import Strokes, fit, solid


def draw(original):
    yield from doors(original)
    yield from timbers(original)
    yield from slants(original)
    yield from halberds(original)
    yield from showers(original)
    yield from field(original)
    yield from winter(original)
    yield from spears(original)
    yield from caves(original)
    yield from fleeces(original)


def doors(original):
    Strokes(original)
    p, w = original("叐", 11869)
    u, a, _b = original("戸", 18596)
    t = original("户", 18595)[0]
    for v in (0, 1):
        cap = [
            a[:1]
            + [
                line(176, 402),
                curve((176, 198), (148, 47), (29, -68)),
                line(41, -80),
                curve((197, 61), (228, 241), (239, 472)),
                line(765, 472),
                line(765, 429),
                line(776, 429),
                curve((799, 429), (833, 440), (833, 451)),
            ]
            + shift(a[9:15], 0, 44)
            + [END],
            window(244, 501, 765, 603),
        ]
        cap[0][0] = start(176, 632)
        head = fit([u], 57, 728, 940, 815) if v else fit([t], 276, 617, 618, 817)
        body = fit([p, w], 253, -79, 951, 413)
        if v:
            body = [
                *fit(
                    [
                        p[:18]
                        + [
                            curve((288, -26), (220, -41), (177, -63)),
                            line(184, -78),
                            curve((364, -53), (501, 6), (558, 81)),
                        ]
                        + p[21:25]
                        + [
                            curve((670, 162), (727, 231), (784, 323)),
                            line(694, 357),
                            curve((650, 277), (612, 217), (553, 166)),
                            curve((483, 211), (403, 297), (383, 365)),
                            curve((393, 396), (417, 459), (423, 499)),
                        ]
                        + p[31:]
                    ],
                    250,
                    -78,
                    895,
                    418,
                ),
                *fit([t], 804, 301, 987, 391),
            ]
        yield form(
            "𭠅",
            v,
            18596,
            "戸と叐 cid11869、户 cid18595 の点を" + ("右に" if v else "上に"),
            [*head, *cap, *body],
        )
    r = original("男", 26964)[0]
    cap = fit(original("暑", 20449)[4:7], 190, 537, 843, 827)
    plate = original("皿", 27671)[2]
    outer = (
        [start(41, 355), line(50, 326)]
        + shift(plate[2:6], 0, 337)
        + [line(829, 355), line(829, 455)]
        + shift(plate[8:14], 0, -221)
        + [line(155, 355), END]
    )
    tray = [outer, *[window(x, 355, x + 142, 463) for x in (215, 420, 625)]]
    for v in (0, 1):
        force = r if v else r[:2] + [line(427, 243)] + r[5:]
        yield form(
            "𭦗",
            v,
            26964,
            "暑 cid20449 の日 と皿 cid27671 の下、力の横を"
            + ("左へ" if v else "中央から"),
            [*cap, *tray, *fit([force], 63, -74, 903, 345)],
        )


def timbers(original):
    s = Strokes(original)
    t = original("𫞉", 61591)
    mark = original("丶", 9586)[0]
    main = t[0][:40] + [line(863, 733)] + shift(t[0][41:44], -74, 0) + t[0][44:]
    yield form(
        "𫞉",
        2,
        61591,
        "右上に丶 cid09586 を置く",
        [main, *t[1:], *fit([mark], 849, 657, 998, 830)],
    )
    *base, l, r, _, _ = original("欝", 22437)
    a = original("桀", 21124)[2]
    body = [*base, *fit([l], 25, 531, 353, 843), *fit([r], 589, 528, 973, 840)]
    head = fit([a], 357, 517, 579, 760)
    yield s.form(
        "𬅕",
        1,
        "欝 cid22437 の中央に桀 cid21124 の夕 と横画",
        [*body, *head, s.cross(347, 648, 768, 0.55)],
    )
    a, _b, c = original("欵", 22478)
    cap = fit(original("峠", 16103)[1:2], 92, 535, 471, 839)
    post = [
        start(87, 752),
        line(87, 498),
        line(97, 498),
        curve((117, 498), (148, 509), (148, 518)),
        line(148, 714),
        curve((166, 715), (176, 725), (179, 739)),
        END,
    ]
    yield form(
        "𭭎", 1, 22478, "欵の左上を峠 cid16103 の上と縦画にする", [*cap, post, a, c]
    )


def slants(original):
    s = Strokes(original)
    p = original("尤", 15740)[1]
    for v in (0, 1):

        def rod(x, y, end):
            return [
                start(x, y),
                line(x, end),
                line(x + 61, end),
                line(x + 61, y - 37),
                curve((x + 81, y - 34), (x + 94, y - 28), (x + 95, y - 9)),
                END,
            ]

        arms = [
            rod(94, 677 if v else 669, 75 if v else 58),
            rod(244, 822, 145 if v else 121),
        ]
        if v:
            arms.extend([s.post(464, 52, 675, 60), s.cross(279, 427, 506, 0.62)])
            cross = [
                start(45, 29),
                line(83, -58),
                curve((99, -51), (104, -47), (105, -30)),
                line(918, 478),
                curve((944, 477), (954, 482), (962, 494)),
                line(872, 531),
                line(871, 472),
                END,
            ]
        else:
            arms.append(rod(396, 667, 170))
            cross = [
                start(34, 41),
                line(74, -39),
                curve((86, -35), (94, -28), (97, -11)),
                line(915, 333),
                curve((940, 332), (950, 336), (957, 350)),
                line(877, 389),
                line(868, 345),
                END,
            ]
        tail = remap(
            p, lambda x, y: (x + 76 if x < 659 else x + 10, y + 341 if y > 400 else y)
        )
        yield s.form(
            "𬼘",
            v,
            "尤 cid15740 の右下、" + ("左に短い横画" if v else "左は三縦"),
            [*arms, cross, tail],
        )


def halberds(original):
    s = Strokes(original)
    a, l, r, p, cap, q = original("歳", 22600)
    for v in (0, 1, 2):
        top = cap
        if v:
            top = (
                cap[:6]
                + shift(cap[6:8], -98, 0)
                + [
                    line(543, 712),
                    curve((561, 712), (570, 718), (573, 729)),
                    line(515, 777),
                    line(489, 742),
                ]
                + shift(cap[12:17], -98, 0)
                + shift(cap[17:-1], -45, 0)
                + [END]
            )
        if v != 1:
            top = [start(157, 615), line(157, 586)] + top[2:-1] + [END]
        left = [start(135, 605 if v == 1 else 649)] + p[1:5] + [line(197, 604), END]
        if not v:
            upper = (
                [start(565, 417)]
                + p[7:24]
                + [
                    line(622, 470),
                    curve((642, 473), (656, 483), (660, 499)),
                    line(555, 515),
                    END,
                ]
            )
        else:
            upper = (
                [start(593, 834), curve((592, 684), (581, 535), (575, 442))]
                + p[7:24]
                + [
                    curve((634, 570), (649, 682), (658, 793)),
                    curve((679, 796), (692, 804), (694, 816)),
                    END,
                ]
            )
            if v == 2:
                upper = remap(upper, lambda x, y: (x, y - 146 if y > 660 else y))
        mark = fit([a], 738, 671 if v == 1 else 401, 934, 812 if v == 1 else 532)
        body = fit([q, l, r], 213, -75, 587, 343)
        yield s.form(
            "𫞓",
            v,
            "歳 cid22600 の小を示に、戈の上は"
            + ("横の下", "右上まで通す", "止の途中まで")[v],
            [top, left, upper, *mark, *body, s.cross(242, 537, 375, 0.60)],
        )


def showers(original):
    Strokes(original)
    water = original("満", 23819)[:3]
    m, p = original("业", 9550)
    top = fit([m, p], 304, 525, 969, 843)
    a, b, c, d, q = original("雨", 43272)
    _l, j, h, k = original("泰", 23204)[:4]
    for v in (0, 1):
        frame = fit(
            [q[:23] + [line(529, 734), line(464, 734)] + q[31:]], 330, -83, 954, 540
        )
        if v:
            body = fit([a, b, c, d], 392, 16, 858, 369)
        else:
            body = [*fit([a], 387, 192, 597, 351), *fit([j, h, k], 424, 48, 849, 359)]
        yield form(
            "𫞜",
            v,
            43272,
            "満 cid23819 の氵、业 cid09550 の下は"
            + ("雨の四点" if v else "泰 cid23204 の下部"),
            [*water, *top, *frame, *body],
        )


def field(original):
    s = Strokes(original)
    p = original("甲", 26959)
    for v in (0, 1, 2):
        top = fit(
            [
                remap(
                    t,
                    lambda x, y: (x, round(465 + (y - 200) * 0.61) if y >= 200 else y),
                )
                for t in p
            ],
            139,
            -75,
            886,
            821,
        )

        def rod(x, base):
            return [
                start(x, 417),
                line(x, base),
                line(x + 62, base),
                line(x + 62, 381),
                curve((x + 81, 385), (x + 91, 394), (x + 93, 407)),
                END,
            ]

        if v == 1:
            bars = [s.cross(79, 439, 277, 0.59), s.cross(551, 933, 277, 0.59)]
        else:
            bars = [s.cross(82, 932, 277)]
        posts = [rod(263, 176 if v == 1 else 124), rod(671, 176 if v == 1 else 124)]
        if v == 2:
            posts = [rod(254, 124), rod(659, 124), rod(457, -76)]
            top = fit(original("異", 27054)[2:7], 132, 442, 899, 833)
        yield s.form(
            "𭺾",
            v,
            "甲 cid26959 の下を"
            + (
                "二縦、一横",
                "二縦、横を二分",
                "異 cid27054 の田に三縦。中央は下に突き出る",
            )[v],
            [*top, *bars, *posts, s.cross(45, 956, 110)],
        )


def winter(original):
    a, p = original("冬", 11004)[2:]
    l = original("為", 24869)[0]
    r = original("来", 20797)[1]
    bean = original("登", 27569)
    altar = original("祭", 28783)
    for ch in ("𭼽", "𭽁", "𮁨"):
        single = ch == "𭼽"
        for v in (0, 1):
            direct = single and v
            cap = (
                [p, a]
                if direct
                else [
                    p[:13]
                    + [
                        line(704, 720),
                        curve((647, 628), (574, 546), (516, 485)),
                        curve((455, 535), (399, 596), (367, 679)),
                    ]
                    + p[17:]
                ]
            )
            cap.extend(fit([l], 217, 367, 463, 562))
            cap.extend(fit([r], 714, 325, 954, 526))
            if v:
                cap.extend(fit([r], 604, 390, 797, 561))
            if single:
                yield form(
                    ch,
                    v,
                    11004,
                    "冬、為 cid24869 と来 cid20797 の点、上の横を"
                    + ("残す" if v else "省く"),
                    fit(cap, 62, 70, 951, 755),
                )
            else:
                lower = (
                    bean[:2] + bean[3:4] + bean[5:7]
                    if ch == "𭽁"
                    else altar[:3] + altar[4:5]
                )
                yield form(
                    ch,
                    v,
                    11004,
                    "冬の上部に為 cid24869 と来 cid20797 の"
                    + ("三点" if v else "二点")
                    + "、下は"
                    + ("登 cid27569 の豆" if ch == "𭽁" else "祭 cid28783 の示"),
                    [*fit(cap, 38, 368, 965, 845), *fit(lower, 67, -78, 942, 414)],
                )


def spears(original):
    s = Strokes(original)
    p = original("矛", 28125)[0]
    for v in (0, 1):
        bar = (
            p[:22] + [END]
            if not v
            else [start(109, 529), line(61, 289), line(121, 271), line(159, 452)]
            + p[2:22]
            + [line(174, 482), END]
        )
        yield s.form(
            "𭿵",
            v,
            "矛 cid28125 の上を二横に、左の端" + ("を下げる" if v else "は水平"),
            [s.bend(136, 743, 528, 755), solid(146, 595, 773, 624), bar],
        )


def caves(original):
    s = Strokes(original)
    a, b, c = original("穴", 29262)
    roof = original("空", 29278)[1]
    arm = original("八", 10910)[1]
    for v in (0, 1, 2):
        if v == 1:
            body = fit([roof], 51, 310, 950, 842)
        else:
            body = fit([c], 39, 458, 973, 837)
            body.extend(fit([a], 75, 289, 442, 505))
            body.extend(
                fit([b], 560, 290, 930, 506)
                if not v
                else fit([arm], 360, 289, 944, 554)
            )
        lower = [
            start(202, 231),
            line(210, 202),
            line(562, 202),
            line(516 if v != 1 else 562, -19),
            line(579 if v != 1 else 628, -19),
            line(628, 186),
            curve((646, 189), (660, 195), (666, 205)),
            line(589, 266),
            line(554, 231),
            END,
        ]
        yield s.form(
            "𫞹",
            v,
            "空 cid29278 の下を縦に"
            if v == 1
            else "穴 cid29262 の下を斜めに" + ("、右は八 cid10910" if v else ""),
            [*body, lower, s.cross(51, 959, -44)],
        )


def fleeces(original):
    s = Strokes(original)
    a = original("義", 31919)[1]
    p = original("人", 9779)[0]
    l, r = original("父", 25650)[:2]
    for v in (0, 1):
        cap = fit([a], 45, 427 if v else 345, 948, 836)
        base = (
            [
                start(440, 450),
                curve((449, 221), (384, 67), (41, -58)),
                line(48, -77),
                curve((355, 2), (471, 102), (498, 251)),
                curve((586, 45), (695, -17), (891, -73)),
            ]
            + p[7:9]
            + [curve((757, 52), (609, 107), (516, 327)), line(519, 450), END]
        )
        if v:
            cap.append(s.cross(54, 958, 263))
        else:
            base = remap(base, lambda x, y: (x + 8, min(y, 367)))
        marks = [*fit([l], 582, 4, 929, 226)]
        if v:
            marks.append(
                [
                    start(167, 194),
                    curve((239, 94), (340, 17), (463, -47)),
                    line(479, -31),
                    curve((389, 42), (291, 138), (259, 200)),
                    line(277, 233),
                    END,
                ]
            )
        else:
            marks.extend(fit([r], 163, -57, 509, 218))
        yield s.form(
            "𫟈",
            v,
            "義 cid31919 の羊、人 cid09779 と父 cid25650、横画は"
            + ("四本" if v else "三本"),
            [*cap, base, *marks],
        )
    a, h, w = original("羲", 31937)
    q = original("禾", 28945)[0]
    grain = fit(
        [
            [start(464, 468), line(408, 468)]
            + q[3:10]
            + [
                curve((586, 408), (698, 283), (738, 203)),
                curve((854, 110), (908, 368), (530, 472)),
            ]
            + q[20:]
        ],
        45,
        -80,
        517,
        457,
    )
    corner = [start(555, 454)] + w[69:70] + w[44:61] + w[65:69] + [END]
    for v in (0, 1):
        if v:
            bar = s.cross(58, 949, 238, 0.73)
        else:
            bar = s.cross(61, 484, 238, 0.64)
        yield s.form(
            "𮊫",
            v,
            "羲 cid31937 と禾 cid28945、横を" + ("通す" if v else "短く"),
            [h, a, *grain, corner, bar],
        )
