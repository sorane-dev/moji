"""Grass crowns and stroke distinctions in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from herbs(original)
    yield from shoots(original)
    yield from flowers(original)
    yield from reeds(original)


def split(p):
    # The two crosses have independent horizontal strokes.
    y = p[1][1][-1][1]
    left = (
        p[:7]
        + [
            line(461, y),
            curve((475, y), (484, y + 6), (487, y + 16)),
            line(433, y + 78),
            line(396, y + 29),
        ]
        + p[21:]
    )
    right = [start(509, y + 29), line(517, y)] + p[7:21] + [END]
    return left, right


def horns():
    dot = [
        start(259, 838),
        line(248, 831),
        curve((288, 790), (328, 734), (338, 697)),
        curve((399, 658), (446, 773), (259, 838)),
        END,
    ]
    sweep = [
        start(620, 838),
        curve((607, 793), (580, 724), (558, 691)),
        line(574, 680),
        curve((628, 708), (663, 754), (691, 792)),
        curve((712, 791), (723, 800), (728, 811)),
        END,
    ]
    return dot, sweep


def herbs(original):
    a, _, p = original("芃", 33488)
    q = (
        p[:7]
        + [
            curve((659, 239), (687, 72), (840, -47)),
            curve((911, -100), (968, -90), (942, -26)),
            curve((923, 0), (933, 84), (944, 172)),
            line(930, 174),
            curve((913, 106), (901, 62), (889, 37)),
            curve((882, 24), (875, 22), (860, 33)),
            curve((737, 119), (725, 283), (723, 500)),
        ]
        + p[20:]
    )
    bar = [
        start(340, 287),
        line(349, 258),
        line(625, 258),
        curve((638, 258), (647, 264), (650, 274)),
        line(576, 339),
        line(536, 287),
        END,
    ]
    yield form("芃", 3, 33488, "草冠を分け、几を丸め、中を横画に", [*split(a), q, bar])

    bar, p = original("芍", 62616, 1)
    l = (
        p[:25]
        + [
            line(467, 689),
            curve((482, 689), (490, 695), (493, 705)),
            line(425, 766),
            line(386, 717),
        ]
        + p[39:]
    )
    r = [start(509, 717), line(516, 689)] + p[25:39] + [END]
    yield form("芍", 3, 62616, "勺の中を横画にして草冠を分ける", [bar, l, r])

    _, a, b, p = original("芦", 61921, 0)
    q = (
        p[:13]
        + [
            line(325, 433),
            curve((512, 462), (690, 518), (777, 548)),
            curve((805, 542), (819, 545), (827, 557)),
            line(740, 624),
            curve((635, 560), (430, 487), (270, 441)),
        ]
        + p[14:]
    )

    def door(path, x_offset, y_offset):
        # Vary the width and bottom of the opening to keep all 戸 forms legible at text sizes.
        return remap(
            path,
            lambda x, y: (
                x + (x_offset if x < 300 else -x_offset),
                round(y + y_offset * max(0, 1 - abs(y - 208) / 260)),
            ),
        )

    yield form(
        "芦", 9, 61921, "戸の初画を左払いに", [a, door(b, 34, -40), door(q, 34, -40)]
    )
    down = [
        start(328, 573),
        line(321, 558),
        curve((409, 545), (550, 503), (609, 461)),
        curve((691, 424), (727, 522), (328, 573)),
        END,
    ]
    yield form(
        "芦",
        8,
        61921,
        "戸の初画を長い点に",
        [a, door(b, -34, -36), door(p, -34, -36), door(down, -34, -36)],
    )

    p, b, c = original("苟", 33679)
    bar = [
        start(39, 666),
        line(47, 637),
        line(926, 637),
        curve((940, 637), (948, 643), (951, 653)),
        line(869, 721),
        line(822, 666),
        END,
    ]
    q = [start(258, 617)] + p[5:22] + [curve((342, 575), (361, 587), (364, 594)), END]
    yield form("苟", 2, 33679, "句の上を丷と横画に", [*horns(), bar, q, b, c])

    a, p, _, b = original("苢", 33687)
    q = (
        [start(201, 494)]
        + p[1:23]
        + [
            line(161, 566),
            line(169, 537),
            line(723, 537),
            line(723, 373),
            line(266, 373),
            line(266, 455),
            curve((289, 459), (299, 468), (301, 481)),
            END,
        ]
    )
    yield form("苢", 3, 33687, "草冠を分け、下の左縦画を離す", [*split(a), q, b])

    a, p, l, r = original("英", 33723)
    q = [start(460, 495)] + p[2:25] + [line(524, 495), END]
    yield form("英", 2, 33723, "央の中央の縦画を上横で止める", [a, q, l, r])

    a, p, l, r, h, j = original("茰", 33858)
    q = (
        [start(472, 574)]
        + p[2:9]
        + [
            curve((432, 126), (323, 7), (45, -64)),
            line(50, -81),
            curve((311, -38), (439, 52), (487, 220)),
            curve((554, 73), (696, -30), (897, -81)),
            curve((905, -43), (930, -20), (965, -13)),
            line(966, -1),
            curve((757, 20), (602, 120), (522, 248)),
        ]
        + p[27:36]
        + [END]
    )
    yield form(
        "茰", 3, 33858, "申の下を左右に払い、縦画は上横で止める", [a, q, l, r, h, j]
    )

    a, h, p, j, k = original("茸", 33877)
    yield form(
        "茸", 3, 33877, "耳の下横を右端の縦画で止める", [a, h, p[:7] + p[11:], j, k]
    )

    a, b, q, p = original("荂", 33900)
    q = (
        a[:2]
        + [line(374, 388), line(332, 298), line(127, 298), line(136, 268)]
        + [
            line(317, 268),
            line(239, 78),
            curve((257, 65), (281, 64), (305, 74)),
            line(334, 146),
        ]
        + q[6:18]
        + [line(346, 175), line(383, 268)]
        + q[20:-1]
        + [line(396, 298), line(438, 388)]
        + a[2:]
    )
    yield form(
        "荂", 3, 33900, "草冠を分け、下の斜線を上横まで延ばす", [*split(b), q, p]
    )

    p, a, _, b, c = original("荅", 33909)
    # Join the apex of 合 to the top horizontal.
    top = (
        [start(38, 666), line(46, 637), line(461, 637)]
        + p[7:10]
        + p[1:5]
        + [
            line(565, 619),
            line(544, 637),
            line(924, 637),
            curve((938, 637), (946, 643), (949, 653)),
            line(870, 722),
            line(824, 666),
            END,
        ]
    )
    yield form("荅", 2, 33909, "合の頭を丷の下の横に接続", [*horns(), top, a, b, c])


def shoots(original):
    a, b, c, h, p = original("荒", 33937)
    sweep = (
        p[:2]
        + [
            line(407, 541),
            line(305, 396),
            line(118, 392),
            line(147, 306),
            curve((161, 308), (170, 316), (176, 331)),
            curve((382, 349), (630, 363), (806, 380)),
            curve((828, 359), (855, 332), (863, 313)),
            curve((928, 276), (980, 407), (678, 502)),
            line(669, 490),
            curve((702, 470), (748, 441), (781, 405)),
            line(349, 397),
            line(490, 541),
        ]
        + p[16:20]
    )
    yield form(
        "荒",
        5,
        33937,
        "中を長く払って横画を斜めに",
        [
            a,
            b,
            c,
            h,
            sweep
            + [
                line(494, 569),
                line(539, 624),
                curve((560, 621), (573, 631), (579, 642)),
                line(479, 677),
                line(425, 569),
                END,
            ],
        ],
    )
    yield form(
        "荒",
        7,
        33937,
        "草冠を分け、下に縦画と右点",
        [*split(h), a, b, c, sweep + p[20:]],
    )

    head, p, q = original("莽", 34137)
    left = (
        q[:4]
        + [
            line(46, 188),
            line(82, 103),
            curve((93, 106), (104, 114), (107, 128)),
            line(317, 182),
            curve((302, 69), (228, -14), (86, -66)),
        ]
        + q[8:9]
        + [
            curve((279, -31), (367, 59), (383, 199)),
            line(465, 228),
            line(461, 247),
            line(389, 239),
        ]
        + q[25:]
    )
    right = [start(501, 233), line(510, 204)] + q[10:24] + [END]
    dot = [
        start(560, 645),
        line(550, 633),
        curve((579, 611), (597, 591), (608, 568)),
        curve((665, 543), (681, 586), (560, 645)),
        END,
    ]
    yield form("莽", 6, 34137, "草冠をつなぎ、下を払いと十に", [head, p, left, right])
    yield form(
        "莽",
        5,
        34137,
        "大に点を加え、下を払いと十に",
        [head, p, left, right, dot],
    )

    a, p, b, c, d = original("菟", 62630, 1)
    head = original("菟", 62631, 2)[0]
    head[:7] = shift(head[:7], -79, 0)
    head[21:-1] = shift(head[21:-1], -79, 0)
    head[0] = start(40, 740)
    head[1] = line(47, 710)
    q = [
        start(408, 642),
        curve((431, 641), (447, 649), (452, 659)),
        line(357, 682),
    ] + p[28:]
    yield form(
        "菟",
        9,
        62630,
        "草冠を分け、下を曲がりと点に、菟 cid62631",
        [*split(head), a, q, b, c, d],
    )

    a, p, *_ = original("華", 34251)
    l = [
        start(317, 263),
        line(317, 398),
        line(425, 398),
        curve((439, 398), (447, 404), (450, 414)),
        line(391, 468),
        line(354, 427),
        line(317, 427),
        line(317, 555),
        line(465, 555),
        line(465, 263),
        END,
    ]
    r = [
        start(529, 263),
        line(529, 555),
        line(682, 555),
        line(682, 427),
        line(556, 427),
        line(565, 398),
        line(682, 398),
        line(682, 263),
        END,
    ]
    yield form("華", 3, 34251, "中の横画を中央で切る", [a, p, l, r])
    yield form("華", 2, 34251, "中の横画と草冠を中央で切る", [*split(a), p, l, r])
    a, b, p = original("萄", 34303)
    q = (
        p[:18]
        + [
            line(711, 64),
            curve((725, 64), (733, 69), (736, 79)),
            line(664, 139),
            line(624, 93),
            line(471, 93),
            line(471, 166),
            line(668, 166),
            curve((682, 166), (690, 172), (693, 182)),
            line(628, 236),
            line(589, 195),
            line(471, 195),
        ]
        + p[27:]
    )
    yield form("萄", 3, 34303, "缶の右下を横二本に", [a, b, q])
    a, p, h, j, k = original("萋", 34319)
    q = (
        p[:22]
        + [line(457, 251), curve((478, 251), (490, 258), (493, 269))]
        + p[25:39]
        + [line(528, 506)]
        + p[46:49]
        + p[53:]
    )
    yield form("萋", 3, 34319, "妻の上の横を一本省く", [a, q, h, j, k])


def flowers(original):
    p, _, a, b, c, d = original("葚", 34490)
    q = (
        p[:9]
        + [line(198, 50), curve((198, -13), (220, -26), (285, -26))]
        + p[13:17]
        + [line(296, 4), curve((268, 4), (263, 7), (263, 28))]
        + p[18:48]
        + [
            line(643, 602),
            line(349, 602),
            line(349, 645),
            curve((367, 648), (378, 655), (382, 668)),
            END,
        ]
    )
    q = remap(q, lambda x, y: (x, round(598 + (y - 598) * 0.704) if y > 598 else y))
    h = shift(original("蔾", 35048)[0], 0, 14)
    yield form(
        "葚",
        3,
        34490,
        "草冠を分け、左下を丸める、蔾 cid35048",
        [*split(h), q, a, b, c, d],
    )

    a, b, c, p, h, d, e = original("葦", 34522)
    q = (
        p[:3]
        + [
            line(185, 204),
            line(125, 26),
            curve(
                (151, 15),
                (172, 16),
                (192, 23),
            ),
            line(201, 51),
        ]
        + p[7:]
    )
    opening = [start(212, 80), line(239, 158), line(492, 158), line(492, 80), END]
    yield form(
        "葦", 5, 34522, "下の左を斜めにして横画で止める", [a, b, c, q, opening, d, e]
    )
    q = p[:3] + [line(110, 187), line(118, 158), line(175, 158)] + p[4:]
    yield form("葦", 6, 34522, "左下を工にして横画を左に出す", [a, b, c, q, h, d, e])

    a, h, b, p, *tail = original("葺", 34575)
    yield form(
        "葺", 4, 34575, "耳の下横を右縦画で止める", [a, h, b, p[:11] + p[15:], *tail]
    )

    a, b, c, p = original("蔾", 35048)
    q = (
        p[:8]
        + [
            line(465, 11),
            curve((465, -1), (462, -6), (445, -6)),
            line(350, 1),
            line(350, -15),
            curve((423, -26), (440, -40), (448, -80)),
            curve((519, -70), (532, -56), (532, 0)),
        ]
        + p[11:]
    )
    yield form("蔾", 3, 35048, "木の縦画にはねを付ける", [a, b, c, q])

    a, b, c, d, e, p, *tail = original("蕙", 35111)
    q = (
        p[:23]
        + [line(528, 608), curve((549, 611), (560, 620), (563, 633)), line(464, 643)]
        + p[36:]
    )
    yield form("蕙", 4, 35111, "草冠の下の横画を省く", [a, b, c, d, e, q, *tail])

    _, p, b, h, c, d = original("蕣", 62646, 1)
    top = original("蕣", 35136)[3]
    middle = remap(
        original("蕣", 35136)[0], lambda x, y: (x + 14, round(471 + (y - 453) * 0.785))
    )
    left = [
        start(303, 556),
        curve((288, 529), (267, 487), (232, 463)),
        line(265, 463),
        curve((300, 469), (346, 514), (365, 529)),
        curve((382, 527), (395, 532), (398, 543)),
        END,
    ]
    dark = shift(middle, 209, 16)
    yield form(
        "蕣",
        5,
        62646,
        "冖の上を払い・点・点に、蕣 cid35136",
        [top, [start(647, 446)] + p[2:16] + [END], b, h, c, d, left, middle, dark],
    )

    a, b, p, d = original("蕨", 35150)
    q = (
        p[:10]
        + [line(352, 193)]
        + p[12:20]
        + [
            line(352, 165),
            line(352, -74),
            line(364, -74),
            curve((393, -74), (409, -60), (409, -52)),
            line(409, 165),
            line(568, 165),
            curve((581, 165), (590, 171), (593, 181)),
            line(531, 238),
            line(500, 193),
        ]
        + p[32:]
    )
    yield form(
        "蕨",
        3,
        35150,
        "厂の上を一文字にし、中の縦画を下まで通す",
        [a, [start(121, 578)] + b[1:10] + [line(72, 608), line(80, 578), END], q, d],
    )

    a, p, h, q, *tail = original("蕫", 35157)
    p = [start(143, 598)] + p[3:21] + [END]
    bar = [
        start(401, 650),
        line(409, 621),
        line(584, 621),
        curve((597, 621), (604, 627), (607, 637)),
        line(550, 687),
        line(516, 650),
        END,
    ]
    yield form(
        "蕫", 3, 35157, "草冠を分け、立の点を横画に", [*split(a), bar, p, h, q, *tail]
    )


def reeds(original):
    a, b, c, d, p, s = original("薇", 35227)
    q = (
        p[:6]
        + [
            line(479, 214),
            line(479, 59),
            curve((479, 12), (491, -3), (530, -3)),
            line(579, -3),
            curve((639, -3), (659, 6), (659, 29)),
            curve((659, 41), (652, 46), (639, 51)),
            line(637, 119),
            line(625, 119),
            curve((619, 90), (613, 67), (610, 62)),
            curve((598, 53), (583, 52), (568, 52)),
            line(553, 52),
            curve((541, 52), (537, 55), (537, 66)),
            line(537, 207),
        ]
        + shift(p[15:18], -29, 0)
        + p[18:]
    )
    q = remap(
        q,
        lambda x, y: (
            round(478 + (x - 478) * 0.784) if x > 478 else x,
            y + 19 if y < 141 and x > 465 else y,
        ),
    )
    yield form("薇", 5, 35227, "山の下を几に", [a, b, c, d, q, s])
    a, b, c, d, p, h, j, k, l = original("薽", 35363)
    q = (
        p[:4]
        + [
            curve((811, -15), (854, -53), (906, -78)),
            curve((940, -94), (969, -69), (955, -35)),
            curve((944, -14), (951, 79), (958, 144)),
            line(945, 145),
            curve((929, 72), (917, 32), (907, 20)),
            curve((901, 12), (892, 18), (887, 26)),
            curve((851, 90), (854, 261), (854, 420)),
        ]
        + p[17:]
    )
    k = remap(k, lambda x, y: (x, round(199 + (y - 199) * 0.81) if y > 199 else y))
    yield form(
        "薽",
        2,
        35363,
        "草冠を分け、瓦の右を丸めてはね上げる",
        [*split(a), b, c, d, q, h, j, k, l],
    )
    _, *rest, p = original("藍", 35404)
    q = (
        p[:14]
        + [
            line(741, 482),
            curve((733, 382), (688, 290), (606, 226)),
            line(617, 214),
            curve((754, 292), (792, 384), (812, 482)),
        ]
        + p[14:]
    )
    yield form("藍", 2, 35404, "皿の右上を左払いに", [*rest, q])

    a, b, c, d, e, p = original("藏", 35409)
    q = p[:21] + [line(516, 739), line(524, 710)] + p[33:40] + p[59:]
    left = (
        [start(42, 739)]
        + p[27:33]
        + [
            line(463, 710),
            curve((476, 710), (484, 716), (487, 726)),
            line(433, 785),
            line(398, 743),
        ]
        + p[22:26]
        + [END]
    )
    dot = [
        start(63, 561),
        line(50, 553),
        curve((96, 501), (130, 426), (135, 372)),
        curve((194, 334), (252, 464), (63, 561)),
        END,
    ]
    sweep = [
        start(36, 215),
        line(96, 140),
        curve((108, 146), (112, 158), (111, 177)),
        line(205, 313),
        line(195, 325),
        curve((150, 284), (88, 241), (36, 215)),
        END,
    ]
    yield form(
        "藏", 4, 35409, "草冠を分け、左を冫に", [a, b, c, d, e, q, left, dot, sweep]
    )

    p, _, _, h, j, _, _, a, b, c = original("藪", 35479)
    q = (
        p[:8]
        + shift(p[12:17], 0, 101)
        + [line(274, 445), line(36, 445), line(45, 416), line(274, 416)]
        + p[17:54]
        + [
            line(332, 416),
            line(541, 416),
            curve((554, 416), (563, 422), (566, 432)),
            line(506, 482),
            line(468, 445),
            line(332, 445),
        ]
        + shift(p[54:59], 0, 101)
        + p[65:]
    )
    yield form(
        "藪",
        3,
        35479,
        "中の横画を口の下に置く",
        [q, window(176, 541, 274, 584), window(332, 541, 434, 584), h, j, a, b, c],
    )
