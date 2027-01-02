"""Forms of 黽, 米, 糸 and 罓 with Japanese Noto Serif CJK strokes."""

from .alternates import END, curve, form, line, shift, start
from .fragments import Strokes, fit, solid


def draw(original):
    yield from openings(original)
    yield from rice(original)
    yield from silk(original)
    yield from net(original)


def openings(original):
    s = Strokes(original)
    p, a, b, c, d, e, f = original("黽", 47041)
    q = p[:16] + [line(610, 6)] + p[23:]
    mid = [
        start(444, 52),
        line(444, 749),
        line(548, 749),
        line(548, 6),
        line(526, 6),
        curve((464, 6), (444, 12), (444, 52)),
        END,
    ]
    head = original("窓", 29342)[5]
    for v in (0, 1):
        if v:
            body = [q, mid, a, b, c, d, e, f]
        else:
            shell = [start(382, 580)] + p[6:16] + [line(610, 6)] + p[23:49] + [END]
            counter = [
                start(444, 52),
                line(444, 568),
                line(470, 587),
                line(405, 636),
                line(375, 610),
                line(214, 610),
                line(214, 749),
                line(780, 749),
                line(780, 610),
                line(615, 610),
                line(548, 639),
                *mid[3:],
            ]
            body = [
                shell,
                counter,
                c,
                d,
                s.post(113, 51, 426, 64, True),
                s.cross(129, 355, 116, 0.60),
                s.cross(129, 359, 266, 0.60),
                [
                    start(279, 532),
                    curve((252, 499), (201, 469), (152, 444)),
                    line(152, 413),
                    curve((214, 426), (267, 448), (317, 479)),
                    curve((332, 475), (343, 478), (352, 483)),
                    END,
                ],
            ]
        crown = [
            start(462, 647),
            curve((450, 609), (436, 565), (406, 509)),
            line(454, 509),
            line(526, 603),
            curve((552, 605), (558, 615), (562, 622)),
            END,
        ]
        yield form(
            "𥨫",
            v,
            47041,
            "黽と窓 cid29342 の穴、"
            + (
                "左下を閉じる"
                if v
                else "上の左右と中央は一つの空間、左下を開く、一 cid09511・口 cid11898"
            ),
            [crown, *fit([head], 48, 582, 963, 850), *fit(body, 94, -78, 950, 562)],
        )


def rice(original):
    bamboo = original("笑", 29624)[1:]
    a, b, c, d, z = original("夋", 14002)
    a = a[:13] + [line(612, 643), line(548, 639), END]
    b = [start(353, 645)] + b[1:4] + [line(425, 649), END]
    ext = [
        start(237, 317),
        line(229, 307),
        curve((264, 262), (305, 210), (360, 174)),
        line(391, 192),
        curve((327, 236), (276, 281), (237, 317)),
        END,
    ]
    yield form(
        "𥭟",
        0,
        14002,
        "夋の下で左右の払いを交差させる、笑 cid29624 の竹冠",
        [
            *fit(bamboo, 38, 602, 965, 842),
            *fit([a, b, c, d, z, ext], 61, -77, 955, 641),
        ],
    )
    walls = original("罔", 31774)[1]
    d, e, p = original("米", 30372)
    for v in (0, 1):
        row = p[:2] + [line(-288, 462), line(-279, 432)] if not v else p[:4]
        shape = (
            row
            + p[4:11]
            + [
                line(530, 412),
                curve((644, 355), (751, 228), (808, 116)),
                curve((909, 76), (955, 295), (565, 432)),
            ]
        )
        center = [
            d,
            e,
            shape
            + (
                p[16:20]
                if v
                else [
                    line(1207, 432),
                    curve((1232, 432), (1248, 439), (1251, 449)),
                    line(1130, 550),
                    line(1069, 462),
                ]
            )
            + p[20:],
        ]
        box = fit([walls], 164, -74, 872, 591)
        yield form(
            "𥮫",
            v,
            30372,
            "米と罔 cid31774 の外枠、笑 cid29624 の竹冠、横画を"
            + ("枠内に" if v else "左右に延ばす"),
            [
                *fit(bamboo, 35, 573, 965, 838),
                *box,
                *fit(center, 253 if v else 48, -44, 751 if v else 952, 508),
            ],
        )
    yield form(
        "𥲀",
        1,
        31835,
        "罺と笑 cid29624、叟 cid11889・一 cid09511、下の中央を開ける",
        [
            *fit(bamboo, 29, 616, 968, 844),
            *open_nest(original),
        ],
    )


def open_nest(original):
    s = Strokes(original)
    a, b, c, *_, p, _, _, _ = original("罺", 31835)
    branch = [start(466, 293), line(466, 151)] + p[20:]
    branch = branch[:-1] + [
        line(816, 151),
        line(531, 151),
        line(531, 259),
        curve((554, 261), (564, 271), (566, 284)),
        END,
    ]
    side = (
        [start(184, 173), line(195, 173)]
        + p[16:17]
        + [line(249, 210)]
        + [
            line(249, 240),
            line(249, 384),
            line(459, 384),
            curve((477, 384), (489, 390), (490, 400)),
            line(422, 449),
            line(386, 414),
            line(255, 414),
            line(185, 446),
            END,
        ]
    )
    rside = original("叟", 11889)[0]
    return [
        *fit([a, b, c], 141, 402, 860, 629),
        *fit([side], 163, 153, 416, 396),
        s.cross(190, 410, 183, 0.56),
        s.cross(190, 417, 273, 0.56),
        *fit([rside], 589, 149, 854, 399),
        *fit([branch], 32, -76, 962, 272),
    ]


def silk(original):
    s = Strokes(original)
    d, e, *_, dot, bar = original("細", 30774)

    def thread(w):
        return fit([d, e, dot, bar], 33, -79, w, 838)

    p = original("糾", 30671)[2]
    r = original("糺", 30664)[0]
    for v in (0, 1):
        if not v:
            stem = (
                p[:1]
                + [
                    line(478, 135),
                    curve(
                        (494, 139),
                        (503, 148),
                        (509, 161),
                    ),
                    line(765, 231),
                    line(765, 267),
                ]
                + p[16:]
            )
        else:
            stem = p[:2] + [line(945, 268)] + p[8:11] + p[16:]
        yield form(
            "𥾆",
            v,
            30671,
            "糾と糺 cid30664、細 cid30774 の糸、右の横画を"
            + ("突き出す" if v else "内で止める"),
            [
                *thread(432),
                *fit([stem], 422, 113, 967 if v else 731, 706),
                *fit([r], 693, -48, 976, 839),
            ],
        )
    p, c, q, t = original("叟", 11889)
    tip = [
        start(258, 264),
        line(206, 189),
        line(141, 115),
        line(156, 103),
        curve((211, 134), (265, 199), (296, 233)),
        END,
    ]
    for v in (0, 1):
        if v:
            cut = [q, tip]
        else:
            cut = [
                [start(464, 838)]
                + [
                    line(464, 331),
                    line(475, 331),
                    curve((501, 331), (529, 343), (529, 348)),
                ]
                + q[18:],
                [start(72, 281)] + q[3:17] + [END],
            ]
        yield form(
            "𦃈",
            v,
            11889,
            "叟と細 cid30774 の糸、中央の縦を"
            + ("通し、又の左端を折る" if v else "離す"),
            [*thread(396), *fit([t, p, c, *cut], 397, -78, 979, 844)],
        )
    frame, cross = original("罓", 31773)
    blade = original("剡", 11278)
    for v in (0, 1):
        top = (
            cross
            if not v
            else [
                start(620, 679),
                curve((542, 574), (400, 470), (208, 373)),
                line(216, 342),
                curve((353, 395), (465, 447), (548, 504)),
                curve((662, 473), (743, 425), (779, 389)),
                curve((871, 354), (879, 494), (576, 525)),
                curve((614, 553), (654, 585), (680, 610)),
                curve((695, 607), (711, 613), (716, 621)),
                END,
            ]
        )
        yield form(
            "𦆢",
            v,
            31773,
            "罓の中を"
            + ("払いと点" if v else "交差")
            + "に、細 cid30774 の糸と剡 cid11278",
            [
                *thread(382),
                *fit([frame], 382, 600 if v else 540, 969, 834),
                *fit(
                    [top],
                    442 if v else 476,
                    594 if v else 547,
                    931 if v else 891,
                    812 if v else 769,
                ),
                *fit(blade, 363, -74, 955, 563 if v else 510),
            ],
        )

    a, b, h, j, k, l, m, n, r, t, u = original("選", 62818, 1)
    p = original("選", 40577)[3]
    for v in (0, 1):
        pos = (
            fit([h], 379, 590, 526, 802) + fit([p], 358, -71, 973, 485)
            if v
            else fit([h, j], 376, 443, 520, 825) + fit([u], 348, -71, 975, 412)
        )
        yield form(
            "𦇗",
            v,
            62818,
            "選 cid40577・細 cid30774 の糸、しんにょうは" + ("一点" if v else "二点"),
            [*thread(379), *pos, *fit([a, b, k, l, m, n, r, t], 534, 44, 972, 826)],
        )
    h, e, q, *_ = original("彙", 17341)
    rice = original("米", 30372)
    bend = original("弁", 17161)[0]
    i, j, gem, bar = original("糸", 30661)
    bar = bar[:3] + shift(bar[3:5], 0, -33) + bar[5:]
    gem = (
        gem[:3]
        + shift(gem[3:5], 0, -22)
        + [line(465, 308)]
        + gem[6:9]
        + [line(533, 314)]
        + shift(gem[10:12], 0, -18)
        + gem[12:]
    )
    silk = [i, j, gem, bar]
    for v in (0, 1):
        if v:
            head = [
                s.cross(45, 952, 592, 0.78),
                s.bend(192, 751, 598, 789),
                solid(197, 688, 788, 717),
            ]
        else:
            head = fit([h, q], 45, 592, 953, 843)
        yield form(
            "𦇚",
            v,
            17341,
            "彙と一 cid09511・口 cid11898、米 cid30372・弁 cid17161・糸 cid30661、上を"
            + ("折る" if v else "傾ける"),
            [
                *head,
                *fit(rice, 48, 189, 489, 563),
                *fit([bend], 34, -79, 467, 167),
                s.cross(540, 937, 483, 0.61),
                s.cross(569, 926, 389, 0.60),
                s.cross(514, 958, 292, 0.63),
                s.post(703, 268, 534, 56, True),
                *fit(silk, 493, -76, 961, 252),
            ],
        )


def net(original):
    s = Strokes(original)
    p = original("𦈢", 60784)[0]
    a = original("亡", 9732)[0]
    left = (
        [start(194, 346), line(194, 100)]
        + shift(a[1:11], 3, -18)
        + [line(261, 307), line(297, 331), END]
    )
    body = [start(481, 4), line(547, 4)] + p[9:38] + [END]
    yield form("𦈢", 2, 60784, "縦画の下を亡 cid09732 の折れに", [left, body])
    q = [start(274, 691)] + p[27:33] + p[22:26] + [END]
    main = (
        p[:2]
        + [
            line(213, -80),
            line(224, -80),
            curve((249, -80), (276, -66), (276, -56)),
            line(276, -33),
        ]
        + p[4:15]
        + [line(547, 493), line(481, 493), line(481, -5)]
        + p[39:]
    )
    yield form(
        "𦈢",
        3,
        60784,
        "上の払いを開き、左下を突き出す、一 cid09511",
        [q, main, s.cross(195, 875, 474, 0.86)],
    )
    b = original("罔", 31774)[1]
    a = original("罓", 31773)[0]
    blade = [
        start(228, 620),
        line(237, 591),
        line(411, 591),
        curve((379, 431), (301, 227), (185, 103)),
        line(197, 88),
        curve((323, 212), (419, 386), (474, 581)),
        curve((496, 583), (508, 594), (509, 602)),
        line(439, 660),
        line(401, 620),
        END,
    ]
    tip = [
        start(221, 495),
        line(213, 483),
        curve((306, 393), (381, 264), (417, 158)),
        curve((483, 97), (577, 244), (221, 495)),
        END,
    ]
    for v in (0, 1):
        edge = fit([a], 88, 90, 960, 753) if v else [b]
        yield form(
            "𦉳",
            v,
            31774,
            "罔の中をふた組の交差に、" + ("罓 cid31773 の外枠" if v else "外枠に鉤"),
            [
                *edge,
                *fit([blade, tip], 196, 116 if v else 46, 481, 656),
                *fit([blade, tip], 486, 123 if v else 102, 785, 657),
            ],
        )
    a, b, c = original("羀", 31848)[:3]
    h = original("奄", 14093)[4]
    cap = (
        [start(441, 844)]
        + h[1:8]
        + [
            line(271, 466),
            curve((323, 517), (383, 571), (432, 650)),
            line(585, 650),
            curve((619, 575), (668, 520), (729, 472)),
            line(791, 419),
        ]
        + h[31:]
    )
    tail = (
        [start(467, 574)]
        + h[13:25]
        + [line(530, 538), curve((551, 542), (563, 553), (564, 563)), END]
    )
    t = original("叟", 11889)
    yield form(
        "𦋙",
        1,
        14093,
        "奄の中央を分け、叟 cid11889 と羀 cid31848 の上部",
        [
            *fit([a, b, c], 141, 603, 897, 832),
            *fit([cap], 31, 180, 967, 580),
            *fit([tail], 462, -75, 957, 388),
            *fit([t[0]], 575, 14, 795, 269),
            *fit([t[3]], 185, 0, 406, 318),
        ],
    )
    h = original("会", 9909)[1]
    yield form(
        "𦐈",
        0,
        11147,
        "分の八を会 cid09909 の上部に、羽 cid31963",
        [
            *fit([h], 23, 492, 976, 844),
            *fit([original("分", 11147)[2]], 106, 377, 762, 616),
            *fit(original("羽", 31963), 62, -77, 924, 351),
        ],
    )
    p, q = original("耂", 32124)
    for v in (0, 1):
        lower = (
            [
                [
                    start(321, 211),
                    line(331, 182),
                    line(635, 182),
                    line(621, -27),
                    line(681, -27),
                    line(698, 176),
                    line(731, 191),
                    line(654, 254),
                    line(611, 211),
                    END,
                ]
            ]
            if not v
            else [s.cross(315, 872, 194, 0.71), solid(507, -30, 571, 212)]
        )
        yield form(
            "𦒳",
            v,
            32124,
            "耂と一 cid09511、下は" + ("工" if v else "折れ"),
            [*fit([p, q], 33, 75, 960, 840), *lower, s.cross(181, 941, -42, 0.80)],
        )
