"""Slants, hooks and horizontal strokes in Noto Serif CJK variation sequences."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from slants(original)
    yield from cloth(original)
    yield from shelter(original)
    yield from steps(original)
    yield from bows(original)


def slants(original):
    dot, p = original("差", 16679)
    # Replace the descending stem by an oblique crossing, as in 者.
    head = p[:12] + [
        line(525, 362),
        curve((370, 228), (184, 125), (51, 75)),
        line(59, 58),
        curve((188, 97), (300, 149), (412, 209)),
    ]
    tail = (
        [line(464, 238), curve((525, 278), (585, 322), (633, 362))]
        + p[33:37]
        + [
            line(665, 391),
            curve((739, 461), (820, 552), (881, 649)),
            curve((899, 643), (912, 648), (924, 658)),
            line(837, 712),
            curve((814, 662), (763, 585), (713, 526)),
            line(663, 582),
            line(625, 541),
        ]
        + p[43:45]
        + shift(p[45:49], -126, 0)
        + p[49:]
    )
    hole = [
        start(530, 391),
        line(530, 512),
        line(702, 512),
        curve((657, 468), (618, 430), (562, 391)),
        END,
    ]
    yield form(
        "差", 2, 16679, "斜めの長い払い、下は工", [dot, head + p[17:31] + tail, hole]
    )
    q = (
        head
        + [line(644, 209), line(644, -23)]
        + p[19:25]
        + [
            line(709, -23),
            line(709, 196),
            curve((730, 199), (744, 206), (748, 215)),
            line(675, 277),
            line(637, 238),
        ]
        + tail
    )
    yield form("差", 3, 16679, "斜めの長い払い、下は折れ", [dot, q, hole])

    a, p, eye = original("巻", 16695)
    lower = p[23:44]
    counter = window(314, 192, 611, 316)
    first = p[:17] + [curve((116, 216), (189, 258), (249, 306))] + lower + p[44:]
    yield form("巻", 3, 16695, "下の巳を閉じる", [a, first, eye, counter])
    second = (
        p[:3]
        + [
            line(531, 631),
            line(531, 803),
            curve((555, 806), (564, 815), (566, 828)),
            line(462, 839),
            line(462, 631),
        ]
        + p[8:10]
        + [line(462, 603), line(462, 479)]
        + p[12:14]
        + [
            line(375, 450),
            curve((287, 331), (159, 226), (39, 181)),
            line(46, 164),
            curve((125, 187), (189, 223), (249, 254)),
        ]
        + lower[:18]
        + [
            curve((738, 258), (836, 206), (905, 179)),
            curve((913, 208), (933, 227), (973, 239)),
            line(975, 250),
            curve((789, 288), (656, 358), (571, 450)),
        ]
        + p[51:55]
        + [line(531, 479), line(531, 603)]
        + p[57:]
    )
    upper = [
        start(322, 346),
        curve((367, 379), (419, 415), (465, 450)),
        line(545, 450),
        curve((570, 411), (606, 372), (635, 346)),
        END,
    ]
    yield form(
        "巻", 2, 16695, "中央を縦画、下の巳を閉じる", [a, second, upper, counter]
    )


def cloth(original):
    a, b, p = original("帓", 16729)
    hook = [
        line(640, 30),
        curve((640, 15), (633, 10), (615, 10)),
        line(515, 16),
        line(515, -1),
        curve((566, -9), (586, -19), (595, -77)),
        curve((664, -71), (704, -50), (704, 23)),
    ]
    yield form("帓", 1, 16729, "末の縦画にはね", [a, b, p[:17] + hook + p[20:]])

    p, a, z, b = original("師", 16766)
    left = [start(152, 685)] + z[3:26] + [END]
    right = (
        [start(430, 702), line(438, 672), line(650, 672)]
        + p[3:28]
        + [line(713, 672)]
        + shift(p[29:33], 0, -55)
        + [
            line(713, 702),
            line(713, 796),
            curve((737, 799), (746, 808), (749, 823)),
            line(650, 834),
            line(650, 702),
            END,
        ]
    )
    yield form("師", 3, 16766, "左上の払いなし、右は市", [a, b, left, right])

    p, _, _, a, b = original("帯", 16772)
    crown = (
        shift(p[:2], -76, 0)
        + p[2:28]
        + shift(p[28:-1], 76, 0)
        + [line(544, 838), line(544, 715), line(457, 715)]
        + shift(p[29:-1], -76, 0)
        + [END]
    )
    eyes = [window(x, 575, r, 686) for x, r in ((301, 392), (457, 544), (609, 701))]
    yield form("帯", 2, 16772, "上部の縦画を四本に", [crown, *eyes, a, b])

    p, _ = original("年", 16879)
    bar = original("言", 37503)[0]
    yield form(
        "年",
        2,
        16879,
        "短い横画、言 cid37503",
        [
            p[:6]
            + [line(189, 476), line(198, 446), line(507, 446), line(507, 215)]
            + p[9:],
            remap(
                bar,
                lambda x, y: (
                    143 + round((x - 205) * 0.45),
                    307 + round((y - 739) * 0.90),
                ),
            ),
        ],
    )


def shelter(original):
    a, p, c, d = original("底", 16937)
    dot = [
        start(765, 552),
        line(755, 538),
        curve((815, 506), (857, 483), (888, 449)),
        curve((967, 420), (992, 522), (765, 552)),
        END,
    ]
    yield form("底", 2, 16937, "氏の右に点", [a, p, c, d, dot])

    b, _, z, _, p = original("度", 16967)
    # Continue the 广 wall to the single horizontal on top of 又.
    body = (
        p[:4]
        + [
            curve((158, 5), (196, 161), (201, 306)),
            line(375, 306),
            curve((410, 215), (459, 128), (516, 78)),
        ]
        + b[4:10]
        + [
            curve((827, 10), (711, 38), (610, 84)),
            curve((700, 143), (750, 222), (799, 306)),
        ]
        + [
            line(911, 306),
            curve((924, 306), (936, 313), (939, 321)),
            line(854, 395),
            line(804, 335),
            line(711, 335),
        ]
        + z[11:-1]
        + [
            line(241, 548),
            line(249, 518),
            line(390, 518),
            line(390, 335),
            line(202, 335),
        ]
        + p[5:]
    )
    eye = [
        start(557, 109),
        curve((501, 151), (449, 220), (401, 306)),
        line(716, 306),
        curve((671, 219), (622, 153), (557, 109)),
        END,
    ]
    yield form(
        "度", 2, 16967, "下の横画を又と共有", [body, window(453, 335, 647, 518), eye]
    )

    a, b, c, d, t, p = original("庬", 16978)
    q = (
        p[:8]
        + [
            line(396, 50),
            curve((367, 36), (333, 22), (292, 14)),
            line(299, -3),
            line(398, 16),
            curve((403, -41), (436, -55), (524, -55)),
        ]
        + p[10:20]
        + [
            line(458, 72),
            curve((610, 110), (776, 179), (906, 206)),
            d[4],
            line(862, 261),
            curve((755, 188), (601, 128), (458, 109)),
        ]
        + p[20:]
    )
    yield form("庬", 3, 16978, "彡の下を左へ延長", [a, b, c, t, q])

    p, t = original("庭", 16981)
    body = (
        [start(439, 397)] + p[3:30] + [curve((491, 326), (506, 332), (513, 341)), END]
    )
    right = (
        [
            start(674, 452),
            line(490, 452),
            line(498, 423),
            line(674, 423),
            line(674, 291),
            line(497, 291),
            line(505, 262),
            line(674, 262),
            line(674, 96),
            line(684, 96),
            curve((708, 96), (736, 108), (736, 119)),
            line(736, 262),
        ]
        + shift(p[41:46], 0, -74)
        + [line(736, 423)]
        + shift(p[41:46], 0, 87)
        + p[46:53]
        + [END]
    )
    yield form("庭", 3, 16981, "右に二横、縦画を下へ延長", [body, right, t])

    p, *_ = original("庳", 16993)
    top = [start(197, 680)] + p[16:31] + [END]
    body = (
        [start(296, 612)]
        + p[36:40]
        + [
            line(539, 280),
            line(539, 144),
            line(393, 144),
            line(393, 198),
            curve((412, 200), (423, 206), (428, 218)),
            line(332, 227),
            line(332, 144),
        ]
        + p[43:45]
        + [
            line(539, 115),
            line(539, -80),
            line(551, -80),
            curve((573, -80), (604, -67), (604, -59)),
            line(604, 115),
        ]
        + p[50:54]
        + [line(604, 144), line(604, 280)]
        + p[4:12]
        + [line(365, 580), END]
    )
    eyes = [
        window(x, y, r, y + 110)
        for x, r in ((359, 539), (604, 780))
        for y in (309, 441)
    ]
    yield form("庳", 2, 16993, "田の中央を貫いて左下に短い縦画", [top, body, *eyes])

    a, b, c, d, p, e = original("庶", 16999)
    # The ruled frame is contiguous with 广 on all four sides.
    body = (
        p[:4]
        + [
            curve((138, 33), (181, 115), (193, 258)),
            line(934, 258),
            curve((947, 258), (957, 265), (959, 274)),
            line(872, 348),
            line(825, 288),
            line(730, 288),
        ]
        + p[15:21]
        + [line(730, 665)]
        + p[32:]
    )
    eyes = [
        window(x, y, r, h)
        for x, r in ((201, 388), (452, 666))
        for y, h in ((288, 471), (500, 665))
    ]
    yield form("庶", 2, 16999, "广の内側を四区画に", [a, b, c, d, body, *eyes])

    _, c, p, d = original("康", 17001)
    low = [
        start(229, 215),
        line(237, 186),
        line(389, 186),
        curve((342, 92), (242, 2), (155, -38)),
        line(163, -55),
        curve((307, -3), (416, 94), (461, 177)),
        curve((478, 178), (493, 184), (497, 194)),
        line(425, 253),
        line(385, 215),
        END,
    ]
    yield form("康", 2, 17001, "左下を折れ払いに", [low, c, p[:10] + p[15:], d])

    a, p, _, *parts = original("庸", 17005)
    top = p[:5] + [line(200, 687)] + p[55:]
    body = (
        [
            start(516, 673),
            line(516, 614),
            line(266, 614),
            line(275, 585),
            line(516, 585),
            line(516, 516),
            line(226, 516),
            line(235, 487),
        ]
        + p[6:53]
        + [curve((604, 655), (613, 664), (614, 667)), END]
    )
    dot = [
        start(830, 659),
        line(824, 650),
        curve((865, 638), (903, 612), (925, 578)),
        curve((979, 551), (1007, 642), (830, 659)),
        END,
    ]
    yield form("庸", 2, 17005, "右上に点", [a, top, body, dot, *parts])

    p, e, a, b = original("庹", 17008)
    u = (
        p[:4]
        + [
            curve((180, 76), (200, 290), (200, 427)),
            line(907, 427),
            curve((926, 427), (935, 433), (938, 442)),
            line(859, 505),
            line(818, 456),
            line(727, 456),
        ]
        + p[15:30]
        + [
            line(240, 584),
            line(248, 556),
            line(391, 556),
            line(391, 456),
            line(200, 456),
        ]
        + p[31:]
    )
    yield form("庹", 2, 17008, "甘の下の横画を左右へ延長", [u, e, a, b])

    _, _, l, *_ = original("庻", 17012)
    r = remap(l, lambda x, y: (x + 342, y))
    top = remap(
        u,
        lambda x, y: (
            x,
            341 + round(1.22 * (y - 427)) if y >= 427 else round(y * 0.80),
        ),
    )
    yield form(
        "庻",
        0,
        17008,
        "庹 cid17008 の上部に庻 cid17012 の両払い",
        [top, remap(e, lambda x, y: (x, 341 + round(1.22 * (y - 427)))), l, r],
    )

    a, b, p, c, d, e = original("廉", 17037)
    body = p[:6] + p[68:]
    q = (
        [start(276, 607), line(282, 593), line(417, 610), line(417, 571)]
        + p[13:64]
        + [
            line(660, 571),
            line(660, 610),
            curve((705, 619), (748, 631), (770, 641)),
            curve((787, 635), (801, 637), (811, 645)),
            line(731, 687),
            curve((700, 663), (623, 634), (551, 608)),
            line(557, 594),
            line(598, 599),
            line(598, 571),
            line(479, 571),
            line(479, 623),
            line(518, 628),
            curve((535, 624), (548, 627), (554, 636)),
            line(478, 682),
            curve((429, 655), (352, 624), (276, 607)),
            END,
        ]
    )
    yield form("廉", 3, 17037, "兼の上を二つの払いに", [a, b, body, q, c, d, e])


def steps(original):
    p, a = original("廷", 17143)
    # The lower horizontal of 壬 extends farther than the middle one.
    right = (
        [start(317, 165), line(325, 136)]
        + p[2:8]
        + shift(p[8:12], -42, 0)
        + p[12:21]
        + [line(431, 482), line(439, 452)]
        + p[23:]
    )
    yield form("廷", 3, 17143, "壬は下の横画を長く", [right, a])

    a, p, b, c = original("建", 17150)
    dot = [
        line(630, 143),
        curve((724, 115), (776, 76), (815, 30)),
        curve((895, 0), (941, 130), (630, 161)),
    ]
    yield form("建", 3, 17150, "聿の右下に点", [a, p[:24] + dot + p[24:], b, c])

    (p,) = original("廾", 17158)
    first = (
        p[:6]
        + [
            line(491, 438),
            curve((506, 438), (516, 444), (519, 454)),
            line(443, 519),
            line(403, 468),
        ]
        + p[20:]
    )
    second = [start(538, 468), line(547, 438)] + p[6:20] + [END]
    yield form("廾", 2, 17158, "横画を二分", [first, second])


def bows(original):
    (p,) = original("弓", 17194)
    first = (
        p[:2]
        + [
            line(310, 732),
            curve((280, 600), (211, 355), (154, 222)),
            curve((179, 216), (200, 215), (219, 223)),
            line(243, 304),
        ]
        + p[9:21]
        + [line(253, 334), line(306, 510)]
        + p[23:]
    )
    yield form(
        "弓",
        2,
        17194,
        "左の斜画を上まで",
        [first, [start(313, 540), line(378, 732), line(754, 732), line(754, 540), END]],
    )
    upper = (
        p[:4]
        + [
            line(65, 540),
            line(74, 510),
            line(231, 510),
            curve((207, 421), (179, 308), (140, 215)),
            curve((175, 204), (192, 209), (209, 216)),
            line(239, 304),
        ]
        + p[9:21]
        + [
            line(248, 334),
            line(299, 510),
            line(903, 510),
            curve((918, 510), (926, 516), (930, 526)),
            line(853, 593),
            line(821, 552),
        ]
        + p[27:]
    )
    yield form("弓", 3, 17194, "第二横画を左右へ延長", [upper])

    a, p, _ = original("弔", 17196)
    q = (
        p[:4]
        + [
            line(138, 548),
            line(147, 518),
            line(464, 518),
            line(464, 348),
            line(263, 348),
            line(190, 381),
            curve((174, 294), (133, 160), (97, 53)),
            curve((114, 46), (144, 41), (163, 52)),
            line(246, 319),
        ]
        + p[9:]
    )
    yield form("弔", 2, 17196, "斜画は第三横画から", [a, q])

    b, p = original("弖", 17200)
    q = (
        p[:9]
        + [line(692, 346), line(692, -12), line(40, -12)]
        + b[1:-1]
        + [
            line(759, -12),
            line(759, 332),
            curve((781, 336), (797, 345), (803, 353)),
            line(727, 414),
            line(683, 374),
        ]
        + p[21:]
    )
    yield form("弖", 2, 17200, "折れの縦画を下の一につなぐ", [q])

    a, p, b, _, c = original("弗", 17202)
    q = (
        p[:6]
        + [
            line(100, 486),
            line(109, 456),
            line(357, 456),
            curve((356, 406), (353, 353), (346, 307)),
            line(227, 307),
            line(155, 345),
            curve((139, 268), (112, 182), (82, 101)),
            curve((101, 88), (130, 85), (146, 94)),
            line(218, 278),
        ]
        + p[11:]
    )
    yield form("弗", 2, 17202, "斜画は第三横画から", [a, q, b, c])

    p, a, b, c, left, d = original("彌", 17313)
    frame = p[:20] + [line(893, 605)] + p[24:36] + [line(361, 592), END]
    l = [
        start(408, 722),
        line(400, 712),
        curve((439, 682), (464, 647), (473, 601)),
        curve((542, 565), (598, 682), (408, 722)),
        END,
    ]
    r = [
        start(805, 732),
        curve((788, 699), (760, 643), (723, 604)),
        line(737, 594),
        curve((779, 615), (840, 660), (861, 686)),
        curve((879, 684), (890, 689), (896, 699)),
        END,
    ]

    def inner(path):
        x, y = path[0][1][0]
        return [
            start(x, y),
            curve((x - 14, y - 69), (x - 41, y - 143), (x - 96, y - 204)),
            line(x - 85, y - 213),
            curve((x - 42, y - 185), (x - 14, y - 147), (x + 5, y - 109)),
            curve((x + 28, y - 139), (x + 32, y - 166), (x + 36, y - 184)),
            curve((x + 58, y - 202), (x + 88, y - 140), (x + 12, y - 94)),
        ] + path[10:]

    yield form(
        "彌",
        2,
        17313,
        "爾の上を両点、下を人の形に",
        [left, frame, l, r, *[inner(k) for k in (a, b, c, d)]],
    )
