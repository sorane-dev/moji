"""Brush terminals, rising strokes and open counters in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from hands(original)
    yield from presses(original)
    yield from taps(original)
    yield from axes(original)
    yield from ends(original)


def hands(original):
    p, eye, left = original("抆", 18727)
    q = (
        p[:6]
        + [
            curve((489, 550), (451, 500), (415, 467)),
            line(487, 447),
            curve((500, 452), (507, 470), (500, 480)),
            line(518, 551),
        ]
        + p[6:]
    )
    yield form("抆", 0, 18727, "文の右払いの起点を左へ折る", [q, eye, left])

    _, eye, b, c = original("投", 18749)
    p = original("夕", 14028)[0]
    cap = (
        [
            start(594, 842),
            curve((548, 708), (463, 552), (390, 462)),
            line(404, 449),
            curve((460, 502), (538, 587), (600, 696)),
            line(824, 696),
            curve((799, 651), (762, 591), (724, 545)),
            curve((676, 568), (622, 597), (579, 610)),
            line(570, 596),
            curve((659, 549), (746, 504), (783, 468)),
            curve((845, 430), (905, 482), (753, 528)),
            curve((821, 581), (872, 639), (911, 686)),
            curve((932, 689), (942, 692), (950, 700)),
            line(868, 764),
            line(824, 725),
            line(618, 725),
        ]
        + [curve((629, 748), (649, 781), (660, 791))]
        + shift(p[16:17], 143, 7)
        + [END]
    )
    yield form("投", 2, 18749, "上は夕 cid14028 から折れと点", [cap, eye, b, c])

    a, b, p, d = original("拐", 18829)
    q = (
        [
            start(481, 399),
            line(481, 316),
            curve((481, 179), (447, 40), (331, -59)),
            line(341, -74),
            curve((499, 17), (546, 166), (546, 316)),
            line(546, 339),
        ]
        + p[6:18]
        + [line(550, 367), END]
    )
    yield form("拐", 4, 18829, "右下の左払いを縦に起こす", [a, b, q, d])

    _, *parts = original("捄", 18999)
    yield form("捄", 2, 18999, "求の右上の点を省く", parts)

    *rest, p = original("捍", 19012)
    yield form(
        "捍",
        2,
        19012,
        "手偏のはねをとめる",
        [
            *rest,
            p[:4]
            + [
                line(185, -78),
                line(196, -78),
                curve((222, -78), (248, -66), (248, -55)),
            ]
            + p[11:],
        ],
    )

    a, b, c, d, p, _, e = original("捔", 19024)
    q = (
        p[:4]
        + [
            line(439, -69),
            line(450, -69),
            curve((476, -69), (502, -57), (502, -46)),
            line(502, 185),
        ]
        + p[8:]
    )
    yield form(
        "捔", 2, 19024, "角の左を縦画に", [a, b, c, d, q, window(502, 214, 644, 367), e]
    )

    p, _, *bits = original("掩", 19159)
    # Three short horizontals from each side, leaving the vertical independent.
    q = (
        p[:12]
        + [
            line(555, 141),
            curve((568, 141), (578, 147), (581, 157)),
            line(522, 211),
            line(489, 170),
            line(450, 170),
            line(450, 290),
            line(555, 290),
            curve((568, 290), (578, 296), (581, 306)),
            line(522, 360),
            line(489, 319),
            line(450, 319),
            line(450, 431),
            line(555, 431),
            curve((568, 431), (578, 437), (581, 447)),
            line(522, 501),
            line(489, 461),
            line(448, 461),
        ]
        + [
            curve((503, 519), (548, 588), (587, 666)),
            line(701, 666),
            curve((728, 590), (768, 519), (804, 473)),
            line(804, 461),
            line(702, 461),
            line(710, 431),
            line(804, 431),
            line(804, 319),
            line(702, 319),
            line(710, 290),
            line(804, 290),
            line(804, 170),
            line(702, 170),
            line(710, 141),
        ]
        + p[26:]
    )
    hook = (
        [start(593, 576)]
        + p[13:25]
        + [line(656, 541), curve((679, 545), (687, 555), (689, 566)), END]
    )
    yield form("掩", 2, 19159, "中央の曲がりを左右から離す", [q, hook, bits[-1]])

    *rest, p, eye = original("摭", 19502)
    q = (
        p[:3]
        + [line(528, 294), line(434, 294), line(442, 264)]
        + shift(p[12:16], 0, -189)
        + [line(820, 293)]
        + p[11:]
    )
    yield form("摭", 2, 19502, "甘の下の横画を左右へ延ばす", [*rest, q, eye])


def presses(original):
    a, b, c, p, *_ = original("摷", 19521)
    hook = (
        [start(610, 595)]
        + p[25:-1]
        + p[1:3]
        + [line(672, 559), curve((695, 562), (705, 571), (707, 584)), END]
    )
    left = (
        [start(397, 597)]
        + p[20:24]
        + [
            line(546, 291),
            curve((558, 291), (568, 295), (571, 307)),
            line(509, 357),
            line(481, 320),
            line(458, 320),
            line(458, 417),
            line(544, 417),
            curve((558, 417), (568, 423), (571, 433)),
            line(509, 488),
            line(481, 446),
            line(458, 446),
            line(458, 541),
            line(554, 541),
            curve((566, 541), (576, 547), (578, 557)),
            line(516, 610),
            line(481, 570),
            line(463, 570),
            END,
        ]
    )
    right = (
        [
            start(723, 570),
            line(731, 541),
            line(826, 541),
            line(826, 446),
            line(716, 446),
            line(724, 417),
            line(826, 417),
            line(826, 321),
            line(716, 321),
            line(724, 291),
        ]
        + p[4:18]
        + [END]
    )
    yield form("摷", 1, 19521, "果の上の縦画を離す", [a, b, c, hook, left, right])

    a, _, p, *eyes = original("撹", 19635)
    crown = (
        p[:78]
        + [
            line(679, 648),
            line(679, 797),
            curve((702, 801), (712, 809), (714, 823)),
            line(616, 834),
            line(616, 648),
        ]
        + p[78:]
    )
    yield form("撹", 2, 19635, "中央の点を縦画に", [a, crown, *eyes])

    a, b, c, d, e, p, _, _, f = original("擪", 19735)
    yield form(
        "擪",
        2,
        19735,
        "厂の中の上は口",
        [a, b, c, d, e, p, window(304, 609, 483, 691), f],
    )

    a, b, c, d, p, _, e, f = original("擯", 19746)
    # Replace the short rising stroke with a broad sweep and a high right dot.
    q = (
        p[:2]
        + [
            curve((668, 445), (698, 465), (741, 497)),
            curve((761, 495), (774, 496), (781, 508)),
            line(716, 549),
            line(672, 507),
        ]
        + p[6:]
    )
    dot = remap(
        original("捄", 18999)[0],
        lambda x, y: (787 + round((x - 743) * 0.94), 554 + round((y - 807) * 0.89)),
    )
    yield form(
        "擯",
        2,
        19746,
        "貝の上に点、捄 cid18999",
        [a, b, c, d, q, window(490, 332, 813, 398), e, f, dot],
    )

    dot, p, *rest = original("擲", 62261, 1)
    p = p[:40] + [line(336, 578)] + p[41:72] + shift(p[72:76], -36, 0) + [END]
    yield form("擲", 4, 62261, "酉の上は左払いと点", [dot, p, *rest])
    side = original("擲", 19752)[0]
    # End the stroke with the same flair as the Japanese default.
    q = (
        [start(552, 823), curve((572, 729), (611, 639), (653, 599))]
        + shift(side[75:77], -16, 0)
        + [curve((634, 695), (598, 747), (571, 830)), END]
    )
    yield form("擲", 5, 62261, "酉の上は左右に払い、終筆は擲 cid19752", [q, p, *rest])


def taps(original):
    eye, p = original("支", 19889)
    tick = [
        curve((269, 407), (234, 357), (195, 319)),
        line(273, 295),
        curve((285, 304), (289, 321), (281, 332)),
        line(303, 391),
    ]
    yield form("支", 2, 19889, "右払いの起点を左へ折る", [eye, p[:7] + tick + p[7:]])

    _, p = original("攴", 19896)
    q = (
        [
            start(319, 841),
            curve((307, 679), (261, 474), (224, 351)),
            line(233, 349),
            curve((251, 343), (280, 344), (293, 352)),
            line(315, 451),
            line(730, 451),
            curve((685, 348), (617, 248), (524, 165)),
            curve((453, 218), (379, 294), (337, 346)),
            line(319, 338),
            curve((359, 272), (416, 196), (484, 136)),
        ]
        + p[6:13]
        + remap(p[13:17], lambda x, y: (x + 41, y + 16))
        + [line(322, 479), line(357, 644)]
        + shift(p[19:23], 0, 9)
        + [
            line(363, 674),
            line(384, 798),
            curve((408, 799), (420, 806), (425, 819)),
            END,
        ]
    )
    yield form("攴", 2, 19896, "上を左へ払い、下の右払いを離す", [q])

    e, p = original("攵", 19897)
    q = (
        p[:1]
        + [
            curve((351, 687), (296, 563), (211, 444)),
            line(225, 430),
            curve((252, 453), (276, 480), (298, 511)),
        ]
        + p[4:17]
        + [line(362, 615), curve((392, 669), (417, 725), (441, 780))]
        + p[19:]
    )
    yield form("攵", 3, 19897, "初画の左払いを短く", [e, q])

    p, *rest = original("敢", 19959)
    yield form(
        "敢",
        3,
        19959,
        "耳の上を折れに",
        [
            p[:13]
            + [
                line(329, 739),
                curve((346, 741), (355, 746), (362, 753)),
                line(295, 813),
                line(255, 772),
                line(77, 772),
                line(86, 743),
                line(268, 743),
                line(248, 619),
            ]
            + p[22:],
            *rest,
        ],
    )

    t, _, _, p, *rest = original("敦", 19966)
    q = (
        t[:4]
        + [line(110, 671), line(110, 356)]
        + p[24:-1]
        + [line(248, 257)]
        + p[1:21]
        + [
            curve((469, 321), (484, 325), (497, 331)),
            line(428, 395),
            line(398, 356),
            line(377, 356),
            line(377, 671),
        ]
        + t[4:]
    )
    yield form(
        "敦",
        2,
        19966,
        "亠と子の間を二段に",
        [q, window(170, 526, 317, 671), window(170, 356, 317, 497), *rest],
    )

    _, p, b, eye = original("斉", 20024)
    q = (
        b[:6]
        + [curve((104, 401), (180, 418), (242, 429))]
        + p[1:4]
        + [curve((211, -14), (256, 31), (283, 76)), line(702, 76)]
        + p[6:9]
        + [line(768, 428), curve((814, 421), (855, 414), (905, 410))]
        + b[8:]
    )
    cap = [
        start(308, 320),
        line(308, 448),
        curve((369, 462), (435, 487), (503, 516)),
        curve((558, 489), (629, 465), (702, 446)),
        line(702, 320),
        END,
    ]
    yield form(
        "斉",
        3,
        20024,
        "下をつなぎ、中の横画を三本に",
        [
            q,
            cap,
            window(308, 212, 702, 291),
            [start(291, 106), line(303, 183), line(702, 183), line(702, 106), END],
            eye,
        ],
    )

    _, a, b, _, p, e, d = original("斎", 20032)
    q = (
        p[:11]
        + [line(261, 252)]
        + d[2:11]
        + [
            line(760, 252),
            line(760, -78),
            line(772, -78),
            curve((800, -78), (825, -62), (825, -55)),
            line(825, 443),
            curve((850, 438), (877, 434), (905, 431)),
        ]
        + p[16:]
    )
    eye = [
        start(261, 400),
        line(261, 458),
        curve((350, 483), (429, 501), (504, 532)),
        curve((595, 492), (691, 468), (760, 454)),
        line(760, 400),
        END,
    ]
    yield form(
        "斎",
        2,
        20032,
        "示の横画を両側につなぐ",
        [a, b, q, e, eye, window(261, 282, 760, 370)],
    )


def axes(original):
    (p,) = original("斥", 20070)
    q = (
        p[:9]
        + [line(573, 258), line(357, 258), line(366, 229), line(573, 229)]
        + p[13:16]
        + [line(640, 229)]
        + shift(p[20:24], -67, -237)
        + [line(640, 258)]
        + p[19:]
    )
    yield form("斥", 2, 20070, "斤の下に横画", [q])

    a, p, e = original("斲", 20089)
    q = p[:62] + [
        line(267, 700),
        curve((285, 704), (294, 710), (299, 715)),
        line(235, 765),
        line(206, 728),
        line(140, 728),
        END,
    ]
    yield form(
        "斲", 2, 20089, "左上を二つの口に", [a, q, e, window(133, 564, 212, 699)]
    )

    a, p, _, b = original("斴", 20094)
    q = (
        p[:11]
        + [
            curve((300, 290), (307, 291), (315, 294)),
            line(296, 62),
            line(352, 55),
            line(356, 101),
        ]
        + p[15:56]
        + [line(373, 306), line(318, 335), line(317, 307)]
        + p[59:]
    )
    yield form(
        "斴",
        2,
        20094,
        "舛の左の縦画を下へ延ばす",
        [
            a,
            q,
            [start(358, 130), line(373, 277), line(429, 277), line(429, 130), END],
            b,
        ],
    )

    p, a, e = original("斵", 20096)
    foot = original("斲", 20089)[1]
    q = p[:6] + [line(213, 48)] + shift(foot[15:21], -3, 0) + p[34:]
    # A gap remains between the foot and the sweep of 斤.
    right = (
        [start(599, 762)]
        + p[29:30]
        + [curve((599, 250), (586, 64), (494, -64)), line(510, -77)]
        + p[12:28]
        + [END]
    )

    yield form(
        "斵",
        2,
        20096,
        "下の横画を右上がりに、斲 cid20089",
        [q, right, a, e[:1] + [line(339, 71), line(268, 59)] + e[3:]],
    )


def ends(original):
    p, eye = original("旡", 62276, 1)
    q = p[:32] + [line(92, 753), line(101, 724), line(182, 724)] + p[34:]
    yield form("旡", 5, 62276, "上の横画を左へ延長", [q, eye])

    a, b, c, p, _ = original("既", 58859, 0)
    q = (
        [
            start(553, 643),
            curve((542, 552), (527, 431), (507, 351)),
            line(516, 347),
            curve((539, 345), (564, 350), (571, 357)),
            line(579, 401),
        ]
        + p[2:34]
        + [
            line(759, 744),
            curve((753, 631), (737, 528), (703, 430)),
            line(585, 430),
            line(613, 604),
            curve((635, 606), (646, 616), (649, 630)),
            END,
        ]
    )
    yield form("既", 3, 58859, "旡の左の縦画を上から離す", [a, b, c, q])

    _, _, p = original("日", 20195)
    eye = [
        start(268, 48),
        line(268, 370),
        line(637, 370),
        curve((651, 370), (661, 376), (664, 386)),
        line(582, 456),
        line(535, 400),
        line(268, 400),
        line(268, 710),
        line(735, 710),
        line(735, 48),
        END,
    ]
    yield form("日", 2, 20195, "中央の横画を右から離す", [eye, p])
