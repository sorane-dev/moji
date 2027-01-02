"""Sun and moon forms with variant horizontals, dots and tree radicals."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from days(original)
    yield from middle(original)
    yield from moons(original)
    yield from trees(original)
    yield from branches(original)


def days(original):
    dot = original("曵", 20618)[0]
    *a, p = original("昇", 20244)
    yield form(
        "昇",
        2,
        20244,
        "升の右に点、曵 cid20618",
        [
            *a,
            p,
            remap(
                dot,
                lambda x, y: (
                    739 + round((x - 570) * 0.86),
                    136 + round((y - 821) * 1.20),
                ),
            ),
        ],
    )
    a, b, c, p, d = original("昏", 20257)
    yield form(
        "昏",
        2,
        20257,
        "氏の右上に点、曵 cid20618",
        [a, b, c, p[:16] + shift(p[16:20], -118, 0) + p[20:], d, shift(dot, 225, -76)],
    )
    a, b, p, c, d = original("昬", 20302)
    yield form(
        "昬",
        2,
        20302,
        "民の右上に点、曵 cid20618",
        [
            a,
            b,
            remap(p, lambda x, y: (x - 72 if x >= 733 and y >= 594 else x, y)),
            remap(c, lambda x, y: (x - 72 if x >= 733 else x, y)),
            d,
            shift(dot, 229, -68),
        ],
    )
    a, b, p, *_ = original("昼", 20323)
    eye = [
        start(324, 138),
        line(324, 268),
        line(561, 268),
        curve((574, 268), (584, 274), (587, 284)),
        line(512, 351),
        line(471, 298),
        line(324, 298),
        line(324, 419),
        line(658, 419),
        line(658, 138),
        END,
    ]
    yield form("昼", 2, 20323, "日の中央の横画を短く", [a, b, p, eye])

    p, t, *rest = original("晇", 20337)
    q = (
        t[:4]
        + [line(556, 474), line(525, 383)]
        + p[2:4]
        + [
            line(516, 354),
            line(448, 160),
            line(459, 155),
            curve((480, 147), (503, 150), (516, 158)),
            line(536, 216),
        ]
        + p[9:22]
        + [line(585, 354)]
        + p[23:-1]
        + [line(784, 383), line(595, 383), line(625, 474)]
        + t[4:]
    )
    yield form("晇", 1, 20337, "夸の斜画を上下の横画につなぐ", [q, *rest])

    t, p, _, a, d, b = original("暁", 20423)
    title = (
        t[:5]
        + [line(597, 561), line(609, 561), curve((632, 561), (659, 577), (659, 584))]
        + t[8:]
    )
    top = (
        d[:9]
        + [
            line(322, 486),
            line(450, 486),
            line(450, 341),
            line(459, 341),
            curve((482, 341), (512, 354), (512, 361)),
            line(512, 373),
            line(741, 373),
            line(741, 344),
            line(751, 344),
            curve((775, 344), (802, 356), (802, 362)),
        ]
        + shift(p[36:42], 0, 25)
        + p[42:-1]
        + [line(741, 629), line(741, 515), line(512, 515)]
        + p[3:6]
        + [line(450, 515), line(322, 515)]
        + d[9:]
    )
    lower = (
        [start(342, 293), line(350, 264)]
        + remap(p[13:35], lambda x, y: (x, y - 15 if y >= 264 else y))
        + [END]
    )
    yield form(
        "暁",
        3,
        20423,
        "日の右と共有する横画、下の一を離す",
        [title, top, lower, a, b, window(512, 403, 741, 486)],
    )

    p, *eyes = original("暎", 20443)
    left = p[:44] + p[58:]
    right = [start(724, 677)] + p[45:57] + [END]
    yield form("暎", 3, 20443, "草冠を中央で分ける", [left, right, *eyes])


def middle(original):
    t, a, b, c, _, p, *_ = original("曅", 20536)
    top = (
        t[:8]
        + [
            line(530, 451),
            curve((544, 451), (554, 457), (556, 467)),
            line(486, 526),
            line(449, 480),
        ]
        + t[22:]
    )
    right = [start(578, 480), line(586, 451)] + t[8:22] + [END]
    q = p[:24] + [line(67, 279), line(76, 249)] + p[26:]
    yield form(
        "曅",
        1,
        20536,
        "艹を分け、中段にうろこ二つ",
        [
            top,
            right,
            a,
            b,
            c,
            q,
            [
                start(317, 169),
                line(317, 249),
                line(414, 249),
                curve((427, 249), (436, 254), (439, 264)),
                line(383, 319),
                line(352, 279),
                line(317, 279),
                line(317, 364),
                line(465, 364),
                line(465, 169),
                END,
            ],
            [
                start(529, 169),
                line(529, 364),
                line(682, 364),
                line(682, 279),
                line(556, 279),
                line(565, 249),
                line(682, 249),
                line(682, 169),
                END,
            ],
        ],
    )

    dot, *rest = original("曵", 62294, 1)
    yield form(
        "曵",
        3,
        62294,
        "右上の点を下へ",
        [
            *rest,
            remap(
                dot,
                lambda x, y: (
                    819 + round((x - 587) * 0.8),
                    234 + round((y - 822) * 0.63),
                ),
            ),
        ],
    )
    a, b, c, d, p, *rest = original("曾", 20633)
    top = (
        [start(632, 800), curve((670, 736), (719, 659), (756, 618))]
        + p[4:25]
        + [curve((861, 627), (732, 729), (651, 810)), END]
    )
    yield form("曾", 3, 20633, "右の払いを独立させる", [a, b, c, d, top, *rest])
    t, a, b, c, p, *rest = original("會", 20648)
    top = (
        p[:22]
        + [line(530, 524), line(530, 582)]
        + t[2:-1]
        + [
            line(555, 611),
            line(335, 611),
            line(343, 582),
            line(470, 582),
            line(470, 524),
        ]
        + p[22:]
    )
    yield form("會", 3, 20648, "横画の中央から下へつなぐ", [top, a, b, c, *rest])


def moons(original):
    a, p, b, q, c = original("朔", 20674)
    left = (
        [start(321, 274)]
        + p[3:19]
        + [
            line(138, 274),
            line(167, 470),
            curve((191, 476), (201, 484), (204, 498)),
            line(107, 518),
            line(63, 150),
            line(75, 148),
            curve((104, 147), (127, 159), (129, 167)),
            line(135, 244),
        ]
        + p[27:31]
        + [
            line(530, 244),
            curve((544, 244), (555, 250), (557, 261)),
            line(479, 331),
            line(437, 274),
            END,
        ]
    )
    yield form("朔", 3, 20674, "左下を斜画と横画に", [a, left, b, q, c])

    a, b, c, d, p, _, _ = original("朙", 20685)
    inside = (
        [start(142, 128)]
        + p[3:13]
        + [
            curve((423, 471), (456, 485), (456, 505)),
            curve((456, 514), (452, 519), (441, 526)),
            line(438, 596),
            line(425, 596),
            line(411, 534),
            curve((401, 517), (387, 517), (387, 536)),
            line(387, 738),
            line(479, 738),
            line(479, 128),
            END,
        ]
    )
    mouth = [
        start(212, 382),
        line(212, 177),
        line(221, 177),
        curve((242, 177), (264, 188), (264, 195)),
        line(264, 215),
        line(351, 215),
        line(351, 183),
        line(359, 183),
        curve((379, 183), (403, 195), (403, 203)),
    ] + p[17:]
    yield form(
        "朙",
        2,
        20685,
        "囧の内側に独立した口",
        [a, b, c, d, inside, mouth, window(264, 244, 351, 356)],
    )

    _, _, p, _, a = original("望", 20689)
    crown = (
        [start(140, 727)]
        + a[5:-1]
        + [line(244, 836), line(244, 695), line(205, 695), END]
    )
    bar = original("朢", 20704)[4]
    cap = (
        p[:5]
        + [
            line(778, 525),
            curve((792, 525), (802, 531), (804, 541)),
            line(741, 591),
            line(708, 555),
            line(616, 555),
            line(633, 641),
            line(786, 641),
            curve((800, 641), (809, 647), (812, 656)),
            line(747, 709),
            line(715, 671),
            line(636, 671),
            line(639, 755),
            line(842, 755),
            line(825, 525),
        ]
        + p[6:]
    )
    yield form(
        "望", 7, 20689, "亡の左は縦から、月にうろこ、下は朢 cid20704", [crown, cap, bar]
    )

    p, a, b, c, d, _, _ = original("朞", 20696)
    moon = (
        p[:17]
        + [
            line(288, -76),
            line(299, -76),
            curve((324, -76), (351, -65), (351, -54)),
            line(351, 113),
            line(587, 113),
            curve((601, 113), (610, 119), (613, 129)),
            line(554, 183),
            line(522, 142),
            line(351, 142),
            line(351, 212),
            line(587, 212),
            curve((601, 212), (610, 218), (613, 228)),
            line(554, 282),
            line(522, 241),
            line(351, 241),
            line(351, 307),
            line(650, 307),
            line(650, 113),
        ]
        + p[22:]
    )
    yield form("朞", 2, 20696, "月の左を縦画にし、横画を短く", [moon, a, b, c, d])

    a, p, b, c, d, _, _ = original("朢", 20704)
    q = (
        p[:23]
        + [line(93, 407), curve((93, 351), (107, 341), (188, 341)), line(499, 341)]
        + p[29:32]
        + [
            line(772, 502),
            curve((784, 502), (793, 508), (795, 518)),
            line(730, 572),
            line(697, 530),
            line(617, 530),
            line(620, 627),
            line(772, 627),
            curve((784, 627), (793, 633), (795, 643)),
            line(730, 698),
            line(697, 656),
            line(620, 656),
            line(620, 750),
            line(826, 750),
        ]
        + p[33:]
    )
    yield form("朢", 2, 20704, "臣の末尾を曲げ、月の横画を短く", [q, a, b, c, d])


def trees(original):
    p, _, tree = original("枅", 20846)
    right = (
        [
            start(663, 760),
            line(671, 731),
            line(734, 731),
            line(734, 422),
            line(600, 422),
            line(608, 393),
        ]
        + p[6:21]
        + [END]
    )
    left = [
        start(456, 763),
        line(456, 434),
        line(344, 384),
        line(385, 300),
        curve((398, 306), (403, 317), (401, 331)),
        line(450, 362),
        curve((424, 215), (380, 65), (272, -64)),
        line(285, -78),
        curve((435, 52), (483, 194), (500, 413)),
        line(621, 491),
        line(614, 505),
        line(501, 460),
        line(521, 705),
        curve((563, 729), (621, 758), (667, 783)),
        curve((689, 776), (710, 782), (716, 790)),
        line(627, 842),
        line(503, 735),
        END,
    ]
    yield form(
        "枅",
        3,
        20846,
        "左に斜画を含む開いた幵",
        [
            remap(
                tree,
                lambda x, y: (x - round(max(0, x - 257) * 0.34) if y < 448 else x, y),
            ),
            left,
            right,
        ],
    )

    a, p, c = original("柳", 21009)
    q = (
        p[:7]
        + [
            line(552, 258),
            curve((562, 228), (568, 201), (569, 177)),
            curve((611, 132), (701, 215), (512, 404)),
            line(501, 396),
            curve((516, 365), (531, 321), (543, 287)),
            line(437, 235),
        ]
        + p[17:]
    )
    yield form("柳", 2, 21009, "卯の左を短い点に", [a, q, c])

    a, e, p, *_ = original("栖", 21059)
    yield form(
        "栖",
        2,
        21059,
        "西の内側を縦画二本に",
        [
            a,
            e,
            p,
            window(471, 58, 558, 571),
            window(614, 58, 694, 571),
            window(752, 58, 850, 571),
        ],
    )

    a, p, c, d = original("核", 21112)
    bar = original("言", 37503)[0]
    yield form(
        "核",
        2,
        21112,
        "亥の頭を二横、言 cid37503",
        [
            a,
            p[:11] + p[16:],
            c,
            d,
            remap(
                bar,
                lambda x, y: (
                    461 + round((x - 205) * 0.74),
                    778 + round((y - 739) * 0.82),
                ),
            ),
        ],
    )

    t, p, b = original("桒", 21157)
    first = (
        t[:5]
        + [line(464, 494)]
        + p[7:9]
        + [
            line(938, 465),
            curve((952, 465), (961, 471), (962, 481)),
            line(881, 551),
            line(836, 494),
            line(531, 494),
        ]
        + t[8:]
    )
    drop = [
        start(187, 616),
        line(174, 606),
        curve((218, 548), (278, 422), (281, 345)),
        curve((343, 284), (427, 410), (187, 616)),
        END,
    ]
    sweep = [
        start(699, 635),
        curve((680, 548), (631, 415), (581, 333)),
        line(596, 324),
        curve((662, 389), (736, 503), (778, 582)),
        curve((798, 582), (810, 588), (816, 600)),
        END,
    ]
    yield form("桒", 3, 21157, "上を土、左右に点と払い", [first, drop, sweep, b])
    q = (
        t[:5]
        + [line(464, 494)]
        + p[2:10]
        + [line(239, 278)]
        + b[2:21]
        + [line(756, 278)]
        + p[18:26]
        + [line(689, 622), line(689, 494), line(531, 494)]
        + t[8:]
    )
    eye = (
        [start(305, 465), line(689, 465), line(689, 278), line(531, 278)]
        + b[22:-1]
        + [line(464, 404), line(464, 278), line(305, 278), END]
    )
    yield form("桒", 5, 21157, "上の縦を延ばし、左右を木につなぐ", [q, eye])

    a, b, c, e, p, d = original("梭", 21300)
    q = (
        p[:1]
        + [
            curve((547, 339), (507, 270), (478, 232)),
            line(444, 286),
            line(428, 277),
            line(462, 211),
            curve((425, 165), (379, 131), (349, 111)),
            p[2],
            curve((400, 116), (448, 144), (486, 175)),
            curve((543, 112), (584, 94), (630, 86)),
        ]
        + p[5:]
    )
    yield form("梭", 2, 21300, "下で斜画を交差させる", [a, b, c, e, q, d])

    _, p, a, b = original("梵", 21319)
    yield form(
        "梵",
        2,
        21319,
        "凡の中を横画に",
        [
            p[:4] + [curve((303, 47), (323, 130), (324, 188)), line(643, 188)] + p[7:],
            window(325, 217, 643, 294),
            a,
            b,
        ],
    )


def branches(original):
    p, _, _, c, d, t, tree = original("椑", 21491)
    q = (
        t[:8]
        + [
            line(628, 361),
            line(628, 159),
            line(485, 159),
            line(485, 255),
            curve((508, 258), (517, 267), (519, 279)),
            line(425, 291),
            line(425, 159),
        ]
        + p[2:4]
        + [
            line(628, 129),
            line(628, -77),
            line(640, -77),
            curve((665, -77), (691, -62), (691, -55)),
            line(691, 129),
        ]
        + p[9:13]
        + [line(691, 159), line(691, 361)]
        + t[12:]
    )
    yield form(
        "椑",
        2,
        21491,
        "田の中央を縦に貫き、左下に短い縦画",
        [q, c, d, tree, window(691, 390, 844, 525), window(691, 555, 844, 686)],
    )

    p, b, c = original("楔", 21594)
    q = (
        p[:19]
        + [line(464, 495), line(342, 495), line(351, 466), line(464, 466)]
        + p[24:27]
        + [line(524, 466)]
        + shift(p[32:36], 0, -115)
        + [line(524, 495)]
        + p[31:38]
        + [
            line(624, 712),
            curve((643, 706), (657, 711), (663, 719)),
            line(587, 774),
            line(524, 748),
        ]
        + p[43:46]
        + [line(464, 730), line(320, 697), line(326, 678), line(464, 690)]
        + p[50:]
    )
    yield form("楔", 4, 21594, "上は斜画、下は二横", [q, b, c])

    dot, p, q, *eyes = original("槫", 21879)
    body = (
        [start(488, 372)]
        + p[38:39]
        + [
            line(730, 400),
            line(730, 268),
            line(355, 268),
            line(363, 239),
            line(730, 239),
        ]
        + q[5:12]
        + [line(794, 239)]
        + shift(q[13:17], 0, 83)
        + [line(794, 268), line(794, 400)]
        + p[10:38]
        + [END]
    )
    yield form("槫", 2, 21879, "寸を上の二本の縦画につなぐ", [dot, body, *eyes])

    tree, _, _, a, b, p, *rest = original("樓", 21951)
    q = (
        p[:14]
        + [line(668, 515)]
        + shift(p[20:24], 0, -101)
        + [line(668, 543), line(668, 596)]
        + shift(p[15:19], 0, 84)
        + p[25:36]
        + shift(p[40:44], 0, 84)
        + [
            line(608, 596),
            line(608, 543),
            line(340, 543),
            line(349, 515),
            line(608, 515),
        ]
        + p[45:]
    )
    yield form("樓", 2, 21951, "婁の中の下に長い横画", [tree, a, b, q, *rest])

    a, b, p, c, *rest = original("横", 21997)
    body = p[:15] + [line(349, 573), curve((362, 573), (371, 579), (375, 589))] + p[61:]
    q = (
        [start(506, 835), line(506, 721)]
        + p[55:58]
        + [
            line(506, 529),
            line(516, 529),
            curve((542, 529), (568, 541), (568, 548)),
            line(568, 556),
            line(609, 556),
        ]
        + p[18:34]
        + [
            line(669, 556),
            line(705, 556),
            line(705, 527),
            line(715, 527),
            curve((740, 527), (766, 539), (766, 548)),
        ]
        + p[40:54]
        + [END]
    )
    yield form(
        "横",
        2,
        21997,
        "黄の上の横画を短く",
        [a, b, body, q, window(568, 585, 705, 692), *rest],
    )
