"""Noto Serif CJK forms of 亂, 爾, 田 and 目 for supplementary characters."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import Strokes, fit, solid


def draw(original):
    yield from top(original)
    yield from crosses(original)
    yield from fields(original)
    yield from eyes(original)


def top(original):
    s = Strokes(original)
    _, m, n, *_ = original("亟", 9727)
    dots = original("灬", 24714)
    hook = original("冂", 10946)[0]
    top = (
        [
            start(315, 787),
            line(321, 757),
            line(736, 757),
            curve((660, 713), (595, 684), (528, 659)),
            line(443, 691),
            line(443, 366),
        ]
        + shift(hook[6:13], -376, 290)
        + [
            line(509, 641),
            line(561, 653),
            curve((638, 448), (749, 351), (913, 289)),
            curve((932, 311), (953, 329), (975, 331)),
            line(977, 342),
            curve((860, 367), (793, 405), (719, 467)),
            curve((775, 490), (855, 536), (894, 567)),
            curve((917, 564), (927, 573), (931, 581)),
            line(845, 631),
            curve((809, 581), (764, 540), (703, 482)),
            curve((639, 550), (605, 607), (588, 660)),
            curve((675, 679), (786, 711), (852, 743)),
            curve((873, 744), (891, 750), (895, 757)),
            line(816, 824),
            line(772, 787),
            END,
        ]
    )
    yield form(
        "𤊅",
        2,
        9727,
        "亟の口、冂 cid10946 のはねと斜画、一 cid09511・灬 cid24714",
        [
            *fit([m, n], 49, 306, 375, 673),
            top,
            s.cross(65, 939, 164, 0.87),
            *fit(dots, 65, -83, 925, 132),
        ],
    )
    a, b, c, k, h, j = original("受", 11878)
    _, one, two, p, q, e = original("亂", 9686)
    old = [one, two, e]
    for v in (0, 1):
        if not v:
            head = fit(old, 36, 635, 898, 848) + fit(
                [[start(171, 519)] + k[3:16] + [END]], 60, 441, 944, 651
            )
        else:
            head = fit([a, b, c, k], 40, 430, 964, 847)
        central = [
            start(383, 591),
            curve((363, 572), (321, 535), (278, 506)),
            curve((245, 512), (211, 521), (173, 525)),
            line(166, 510),
            curve((237, 479), (302, 431), (341, 412)),
            curve((390, 391), (413, 463), (310, 495)),
            line(430, 543),
            curve((448, 541), (469, 552), (470, 565)),
            END,
        ]
        lower = fit([original("玄", 26205)[1]], 80, 226, 910, 492)
        central = fit([central], 182, 401, 470, 531 if v else 561)[0]
        z = lower[0]
        lower = [
            z[:3] + shift(z[3:6], 0, -14) + z[6:10] + shift(z[10:11], 0, 6) + z[11:]
        ]
        yield form(
            "𤔐",
            v,
            11878,
            "受と亂 cid09686、玄 cid26205 の下部、上は"
            + ("三点" if v else "左の払いと二点"),
            [*head, central, *lower, *fit([h, j], 36, -81, 955, 243)],
        )
        if v:
            shape = [p]
        else:
            fold = [
                start(113, 642),
                line(121, 613),
                line(496, 613),
                line(496, 553),
                line(157, 553),
                line(165, 524),
                line(496, 524),
                line(496, 487),
                line(512, 487),
                curve((536, 487), (554, 498), (554, 506)),
                line(554, 605),
                line(586, 626),
                line(516, 675),
                line(485, 642),
                END,
            ]
            frame = p[:9] + [line(356, 537), line(294, 537), line(249, 312), END]
            walls = [start(94, 432)] + p[37:41] + p[10:22] + p[35:37] + [END]
            shape = [frame, fold, walls]
        yield form(
            "𤔔",
            v,
            9686,
            "亂をもとに、中央に" + ("マ" if v else "折れと斜画"),
            [*fit(old, 37, 645, 930, 832), *fit([*shape, q], 125, -81, 923, 627)],
        )


def crosses(original):
    s = Strokes(original)
    _p, a, b, c, d = original("爾", 25662)
    bottom = original("共", 10923)[:2]
    x = [a, b, c, d]
    rise = [
        start(470, 253),
        curve((455, 109), (268, 1), (40, -49)),
        line(45, -69),
        curve((254, -41), (440, 19), (517, 151)),
        curve((590, 30), (714, -28), (908, -70)),
        curve((923, -43), (947, -20), (971, -16)),
        line(974, -4),
        curve((768, 6), (610, 60), (543, 224)),
        END,
    ]
    cap = original("会", 9909)[1]
    accent = [
        start(775, 660),
        curve((756, 610), (689, 537), (634, 498)),
        line(648, 486),
        curve((723, 515), (790, 567), (833, 605)),
        curve((853, 602), (863, 606), (871, 620)),
        END,
    ]
    mark = original("受", 11878)[0]
    gate = original("冂", 10946)[0]
    _, sprout = original("夾", 14086)
    for v in (0, 1):
        y = 185 if v else 232
        low = fit(bottom, 65, -66, 926, 140) if v else [rise]
        yield form(
            "𤕤",
            v,
            25662,
            "爾の四つの交差、一 cid09511・口 cid11898、下に"
            + ("共 cid10923 の二点" if v else "左右の払い"),
            [
                s.post(468, y + 6, 806, 66, True),
                s.cross(70, 931, 694, 0.86),
                s.cross(57, 965, y, 0.72),
                *fit(x, 101, y + 77, 860, 674),
                *low,
            ],
        )
        if v:
            inside = [
                *fit([sprout], 210, 221, 442, 425),
                *fit([sprout], 201, 1, 443, 212),
                *fit([sprout], 554, 221, 784, 425),
                *fit([sprout], 551, 28, 782, 212),
            ]
        else:
            inside = fit(x, 213, 15, 801, 437)
        yield form(
            "𤕨",
            v,
            25662,
            "爾の中央に"
            + ("夾 cid14086 の点と払い" if v else "四つの交差")
            + "、会 cid09909・冂 cid10946・受 cid11878・口 cid11898",
            [
                *fit([cap], 36, 600, 967, 847),
                *fit([gate], 129, -77, 933, 510),
                s.post(466, -69, 661, 62, True),
                *fit([mark], 247, 438, 400, 607),
                fit([accent], 602, 454, 765, 633)[0],
                *inside,
            ],
        )


def fields(original):
    s = Strokes(original)
    panel = original("田", 26957)
    a, _b, p, _c, _d, q = original("卑", 11680)
    for v in range(4):
        high = fit(panel, 172, 358, 837, 836)
        if v == 0:
            stroke = s.post(94, 78, 291, 61, True)
            vertical = s.post(454, -65, 420, 55)
            base = [stroke, vertical, s.cross(121, 920, 149, 0.86)]
        elif v == 1:
            base = [
                s.post(92, 80, 289, 61, True),
                s.post(464, -65, 285, 61, True),
                s.cross(115, 921, 149, 0.86),
            ]
        elif v == 2:
            base = [q]
        else:
            base = [
                [
                    start(272, 332),
                    curve((226, 212), (139, 89), (44, 6)),
                    line(56, -8),
                    curve((171, 55), (269, 166), (336, 280)),
                    curve((356, 281), (367, 286), (370, 298)),
                    END,
                ],
                s.post(518, -79, 300, 64, True),
                s.cross(226, 949, 148, 0.81),
            ]
        yield form(
            "𤰞",
            v,
            11680,
            "卑と田 cid26957、一 cid09511・口 cid11898、"
            + ("田の下をつなげる", "田の下を離す", "下の払いを短く", "下の払いを長く")[
                v
            ],
            [*high, *base],
        )
    a, *_ = original("人", 9779)
    mark = original("受", 11878)[2]
    yield form(
        "𤱫",
        0,
        11680,
        "卑の上と受 cid11878 の払い、一 cid09511・口 cid11898、人 cid09779",
        [
            *fit(original("卑", 11680)[:5], 163, 338, 828, 842),
            *fit([mark], 106, 221, 457, 352),
            s.post(115, -48, 265, 57, False),
            s.cross(136, 455, 87, 0.78),
            s.cross(140, 472, -28, 0.8),
            *fit([a], 424, -77, 972, 345),
        ],
    )
    for v in (0, 2):
        ext = v == 2
        low = [
            solid(466, -74, 528, 529 if ext else 410),
            s.cross(41, 960, 386, 0.56),
            s.cross(58, 921, 272, 0.64),
            solid(301, 145, 700, 172),
            s.post(261, 102, 533, 59),
            s.post(676, 102, 533, 59),
            s.cross(93, 904, 32, 0.68),
        ]
        yield form(
            "𤲃",
            v,
            26957,
            "田の下に横画四本、中央の縦画は"
            + ("田の底から" if ext else "最初の横画から"),
            [*fit(panel, 149, 478, 879, 830), *low],
        )
    cap = original("亂", 9686)
    p = original("甬", 26949)[0]
    right = original("米", 30372)
    for v in (0, 1):
        head = fit([cap[1], cap[2], cap[5]], 53, 618, 474, 845)
        corners = [s.bend(107, 391, 421, 560, 52), solid(114, 438, 426, 465)]
        frame = [start(232, 539)] + p[5:10] + [line(775, 171)] + p[16:27] + [END]
        frame = (
            frame[:6]
            + [line(219, 192), line(775, 192), line(775, 26)]
            + p[17:27]
            + [END]
        )
        if v:
            left = [
                frame,
                window(219, 221, 360, 510),
                window(422, 221, 574, 510),
                window(634, 221, 775, 510),
                solid(360, -37, 422, 207),
                solid(574, -37, 634, 207),
            ]
        else:
            left = [
                frame,
                window(219, 221, 360, 343),
                window(422, 221, 574, 343),
                window(634, 221, 775, 343),
                window(219, 373, 360, 510),
                window(422, 373, 574, 510),
                window(634, 373, 775, 510),
                solid(360, -37, 422, 207),
                solid(574, -37, 634, 207),
            ]
        yield form(
            "𤳿",
            v,
            26957,
            "田に米 cid30372、亂 cid09686 と甬 cid26949・一 cid09511・口 cid11898、左下は"
            + ("三室" if v else "六室"),
            [
                *head,
                *corners,
                *fit(left, 52, -76, 499, 401),
                *fit(right, 497, 390, 973, 841),
                *fit(panel, 526, -75, 960, 375),
            ],
        )


def eyes(original):
    s = Strokes(original)
    p, *_ = original("定", 15474)
    a = original("牟", 25735)[0]
    _, _, b, c, d, e, f, g = original("寅", 15558)
    hat = g[:12] + g[17:]
    for v in (0, 1):
        roof = fit([hat], 40, 545, 967, 692)
        box = fit([[start(467, 461)] + f[4:19] + [END], b, c, d, e], 190, 341, 799, 585)
        foot = (
            fit([original("寔", 15587)[0]], 36, -80, 972, 240)
            if v
            else fit(
                [p[:16] + [line(531, 513), line(466, 513)] + p[24:]], 28, -80, 971, 204
            )
        )
        tie = fit([a], 127, 219 if v else 149, 923, 393)
        t = tie[0]
        tie = [t[:3] + shift(t[3:6], 0, -12) + t[6:]]
        yield form(
            "𤴡",
            v,
            15558,
            "寅を中心に一 cid09511・口 cid11898 と牟 cid25735、下に"
            + ("寔 cid15587" if v else "定 cid15474"),
            [
                s.post(464, 624, 817, 66, True),
                s.cross(64, 931, 713, 0.9),
                *roof,
                *box,
                *tie,
                *foot,
            ],
        )
    _, p, *_ = original("直", 27755)
    cap = [start(469, 570)] + p[13:27] + [END]
    for v in (0, 1, 2):
        if not v:
            head = [
                [
                    start(467, 839),
                    line(467, 572),
                    line(533, 572),
                    line(533, 801),
                    curve((558, 803), (568, 811), (570, 828)),
                    END,
                ],
                s.cross(62, 925, 687, 0.89),
            ]
        else:
            head = [
                remap(
                    cap,
                    lambda x, y: (
                        x + round((y - 700) * 0.112) if 431 <= x <= 601 else x,
                        y,
                    ),
                )
            ]
        if v == 1:
            middle = [
                s.bend(257, 712, -24, 574, 65),
                s.post(235, -25, 574, 65, True),
                solid(277, 179, 749, 208),
                solid(273, 367, 742, 396),
            ]
        else:
            middle = fit(original("目", 27746), 245, 50, 798, 614)
        yield form(
            "𥄂",
            v,
            27755,
            "直の上部を"
            + ("斜め" if v else "垂直")
            + "に、一 cid09511 と"
            + (
                "口 cid11898 の縦画を底まで伸ばして中に二横"
                if v == 1
                else "目 cid27746 を下の横から離す"
            ),
            [*head, *middle, s.cross(54, 951, -37, 0.89)],
        )
    *_, p = original("眼", 27860)
    yield form(
        "𥆒",
        1,
        27860,
        "眼の目の内側の横画を短く、一 cid09511 と皃 cid27579",
        [
            p,
            window(137, 132, 294, 739),
            s.cross(115, 256, 322, 0.53),
            s.cross(115, 256, 531, 0.53),
            *fit(original("皃", 27579), 398, -75, 969, 838),
        ],
    )
