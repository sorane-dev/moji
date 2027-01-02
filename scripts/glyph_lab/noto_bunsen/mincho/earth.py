"""Stroke variants of 土, 夀, 夊 and 大 in Japanese Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window


def draw(original):
    yield from earth(original)
    yield from crowns(original)
    yield from longevity(original)
    yield from feet(original)
    yield from great(original)


def earth(original):
    low, p, eye = original("圣", 13238)
    a = p[:15] + [
        curve((237, 686), (208, 654), (166, 613)),
        line(242, 579),
        curve((252, 588), (253, 599), (250, 608)),
        line(292, 692),
        curve((348, 613), (404, 550), (473, 497)),
        END,
    ]
    yield form("圣", 2, 13238, "左上に短い斜画", [low, a, eye])

    top, btm = original("圭", 13250)
    dot = [
        start(844, 625),
        line(837, 610),
        curve((891, 577), (932, 548), (958, 498)),
        curve((1026, 462), (1068, 598), (844, 625)),
        END,
    ]
    yield form("圭", 2, 13250, "右上に点", [top, btm, shift(dot, -38, -4)])

    a, p, b, left = original("垓", 13391)
    q = (
        p[:4]
        + [
            curve((560, 505), (612, 551), (639, 576)),
            curve((659, 579), (672, 583), (678, 595)),
            line(581, 612),
            curve((565, 564), (524, 505), (490, 470)),
        ]
        + p[20:]
    )
    lower = shift(p[7:11], 0, -17)
    bar = [start(338, 652), line(350, 623), line(939, 623)] + lower[1:] + [END]
    tick = original("言", 37503)[0]
    top = remap(tick, lambda x, y: (418 + round((x - 205) * 0.765), 749 + y - 739))
    yield form(
        "垓", 2, 13391, "亥の上部を二本の横画に、言 cid37503", [a, q, b, left, bar, top]
    )

    a, b, c, eye, p, left = original("埈", 13463)
    # In 夊, the diagonal crosses the left arm.
    q = (
        p[:1]
        + [
            curve((527, 355), (503, 301), (474, 256)),
            line(429, 307),
            line(417, 298),
            line(453, 234),
            curve((400, 174), (350, 123), (307, 96)),
            p[2],
            curve((383, 113), (437, 165), (486, 210)),
            curve((535, 158), (578, 131), (605, 108)),
        ]
        + p[5:]
    )
    yield form("埈", 2, 13463, "左払いを交差", [a, b, c, eye, q, left])

    a, b, c, p = original("埸", 13544)
    wall = (
        p[:26]
        + [curve((940, 320), (948, 325), (959, 331)), line(893, 391), line(867, 367)]
        + p[37:]
    )
    counter = [
        start(514, 354),
        curve((544, 392), (574, 433), (593, 468)),
        line(803, 468),
        line(803, 354),
        END,
    ]
    yield form("埸", 2, 13544, "日の右端を下の横画へ延長", [a, b, c, wall, counter])

    _, p, _, eye, _, low = original("堅", 13564)
    left = [
        start(89, 770),
        line(89, 237),
        line(99, 237),
        curve((121, 237), (150, 250), (150, 258)),
        line(150, 315),
        line(458, 315),
        line(458, 281),
        line(469, 281),
        curve((491, 281), (521, 295), (521, 301)),
        line(521, 406),
        curve((540, 410), (550, 418), (554, 425)),
        line(485, 481),
        line(450, 445),
        line(441, 445),
        line(451, 567),
        curve((472, 570), (482, 576), (488, 585)),
        line(419, 638),
        line(390, 610),
        line(380, 610),
        line(394, 728),
        curve((411, 731), (422, 738), (430, 748)),
        line(361, 798),
        line(329, 770),
        line(165, 770),
        line(89, 802),
        END,
    ]
    a = [start(150, 638), line(150, 741), line(332, 741), line(321, 638), END]
    b = [start(150, 474), line(150, 581), line(388, 581), line(378, 474), END]
    right = (
        [
            start(692, 456),
            curve((646, 393), (594, 349), (537, 306)),
            line(545, 292),
            curve((625, 328), (679, 375), (719, 418)),
        ]
        + p[10:22]
        + [END]
    )
    yield form(
        "堅",
        2,
        13564,
        "左上に縦に並ぶ三つの口",
        [a, b, window(150, 344, 458, 445), left, right, eye, low],
    )

    a, b, c, d, e, p, t = original("塊", 13672)
    yield form("塊", 2, 13672, "鬼の上の払いなし", [a, b, c, d, e, p[:31] + p[36:], t])

    a, b, _, moon, _, low = original("塑", 13689)
    # Leave openings at the right-hand ends of both bars.
    p = (
        moon[:4]
        + [
            curve((592, 345), (628, 412), (645, 466)),
            line(782, 466),
            curve((796, 466), (806, 473), (809, 482)),
            line(749, 537),
            line(717, 495),
            line(649, 495),
            curve((654, 523), (657, 566), (657, 606)),
            line(782, 606),
            curve((796, 606), (806, 613), (809, 622)),
            line(749, 677),
            line(717, 634),
            line(657, 634),
            line(657, 741),
            line(835, 741),
        ]
        + moon[6:]
    )
    yield form("塑", 2, 13689, "月の横画の右端を開く", [a, b, p, low])

    a, b, p, c, d, e = original("塙", 62113, 1)
    cap = original("言", 37503)[0]
    upper = remap(
        cap, lambda x, y: (372 + round(0.80 * (x - 205)), 763 + round(0.83 * (y - 739)))
    )
    yield form(
        "塙",
        3,
        62113,
        "髙の上を横画、言 cid37503",
        [a, b, p[:44] + p[49:], c, d, e, upper],
    )

    a, b, c, d, e, f, _, g, h, i = original("墫", 13843)
    upper = [
        start(776, 835),
        line(757, 823),
        curve((804, 710), (857, 644), (936, 591)),
        curve((942, 614), (956, 632), (981, 639)),
        line(984, 650),
        curve((891, 681), (822, 747), (776, 835)),
        END,
    ]
    yield form("墫", 4, 13843, "八の右払いを単独に", [a, b, c, d, e, f, upper, g, h, i])


def crowns(original):
    _, p, *lower = original("壐", 13904)
    upper = (
        [start(526, 632)]
        + p[5:12]
        + [line(464, 754), line(464, 632), line(209, 632), line(145, 660)]
        + p[16:34]
        + [
            curve((873, 594), (888, 605), (888, 615)),
            line(814, 667),
            line(782, 632),
            END,
        ]
    )
    left = [
        start(257, 738),
        line(245, 726),
        curve((291, 700), (311, 684), (335, 648)),
        curve((409, 615), (443, 708), (257, 738)),
        END,
    ]
    right = [
        start(684, 749),
        curve((669, 717), (641, 681), (613, 649)),
        line(629, 638),
        curve((682, 657), (733, 691), (757, 714)),
        curve((779, 714), (786, 720), (789, 729)),
        END,
    ]
    yield form("壐", 2, 13904, "爾の上部に両点", [upper, left, right, *lower])

    _, a, b, p, c, d, e = original("壓", 13910)
    roof = original("歷", 22606)[0]
    q = (
        [start(524, 435)]
        + p[14:39]
        + [
            line(466, 218),
            line(476, 218),
            curve((498, 218), (524, 232), (524, 236)),
            END,
        ]
    )
    low = remap(
        p[:12] + [line(472, 197)] + p[46:],
        lambda x, y: (163 + round(0.87 * (x - 43)), y),
    )
    yield form(
        "壓",
        3,
        13910,
        "長い厂は歷 cid22606、月のはねなし",
        [roof, a, b, q, c, d, e, low],
    )

    top, p, a, b, c, d, e = original("壷", 13973)
    # Separate the roof from 亜. Keep a full stroke gap even at the right serif.
    roof = (
        [
            start(174, 471),
            line(833, 471),
            curve((827, 442), (816, 404), (809, 381)),
            line(821, 374),
            curve((858, 402), (892, 433), (908, 460)),
        ]
        + shift(p[29:39], 0, 20)
        + [END]
    )
    body = (
        p[:24]
        + [
            line(625, 387),
            line(745, 387),
            curve((763, 387), (770, 391), (774, 399)),
            line(709, 456),
            line(673, 416),
            line(253, 416),
            line(261, 387),
            line(376, 387),
        ]
        + p[40:]
    )
    b = remap(b, lambda x, y: (x, min(y, 387)))
    yield form("壷", 2, 13973, "冖と亜の横画を分離", [top, roof, body, a, b, c, d, e])


def longevity(original):
    p, right, _, left, sun, mouth, eye = original("夀", 13986)
    # The three vertical joins of the middle post (above, within or
    # below the box) are independent, as is the short right dot.
    base = (
        [line(726, 258)]
        + sun[6:-1]
        + [line(*sun[0][1][0])]
        + sun[1:3]
        + [line(789, 258)]
    )

    def tail(u):
        return u[:29] + base + u[29:]

    caps = [
        line(809, 481),
        line(745, 522),
        line(709, 478),
        line(531, 478),
        line(531, 628),
    ]

    def enlarge(x, y):
        if 288 < y < 628:
            y = 293 + round((y - 288) * 1.18)
        return x, y

    central = remap(p[:14] + p[18:40] + caps + p[49:], enlarge)
    # Move the lower join all the way down to the top of 寸.
    central = central[:25] + base + central[25:]
    common = [remap(left, enlarge), remap(right, enlarge), mouth, eye]
    yield form("夀", 0, 13986, "二横、中央の縦画が貫通", [central, *common])
    dot = [
        start(838, 642),
        line(831, 628),
        curve((882, 597), (923, 559), (943, 525)),
        curve((1011, 502), (1041, 609), (838, 642)),
        END,
    ]
    yield form("夀", 3, 13986, "二横、右に点", [central, *common, shift(dot, -11, -18)])
    bar = (
        p[:19]
        + [
            line(129, 478),
            line(139, 449),
            line(463, 449),
            line(463, 376),
            line(130, 376),
            line(139, 346),
        ]
        + p[25:40]
        + [
            line(756, 515),
            line(714, 478),
            line(531, 478),
            line(531, 534),
            line(850, 534),
        ]
        + p[41:]
    )
    yield form("夀", 1, 13986, "三横、左の縦画を開く", [tail(bar), right, mouth, eye])
    top = p[:17] + [line(850, 534)] + p[41:]
    lower = [start(51, 288)] + p[28:33] + [END]
    box = (
        [start(259, 346), line(720, 346)]
        + p[36:40]
        + [line(752, 513), line(712, 478)]
        + p[19:25]
        + [END]
    )
    yield form(
        "夀",
        4,
        13986,
        "中央の縦画を上で止める",
        [
            top,
            box,
            window(259, 376, 720, 449),
            lower[:2] + base + lower[2:],
            mouth,
            eye,
        ],
    )


def feet(original):
    p, low, eye = original("夌", 14004)
    top = p[:8] + p[26:]
    left = [
        start(114, 479),
        line(100, 472),
        curve((143, 315), (152, 248), (270, 412)),
        line(261, 423),
        curve((211, 379), (179, 361), (114, 479)),
        END,
    ]
    right = [
        start(714, 529),
        curve((681, 479), (606, 421), (533, 384)),
        line(542, 368),
        curve((629, 387), (719, 428), (770, 469)),
        curve((790, 463), (804, 465), (812, 473)),
        END,
    ]
    yield form("夌", 2, 14004, "土の下を両点に", [top, left, right, low, eye])

    p, eye, box, a, b, c = original("夏", 14014)
    q = (
        p[:13]
        + [
            curve((300, 254), (265, 209), (226, 165)),
            line(161, 204),
            line(151, 190),
            line(200, 141),
            curve((158, 101), (118, 61), (67, 32)),
            p[14],
            curve((133, 40), (188, 73), (234, 111)),
            curve((284, 74), (339, 46), (407, 21)),
            curve((298, -13), (175, -47), (39, -64)),
            p[18],
            curve((222, -63), (348, -43), (477, 0)),
            curve((593, -37), (750, -63), (909, -75)),
        ]
        + p[21:23]
        + [curve((798, 5), (690, 18), (559, 41))]
        + p[24:]
    )
    counter = [
        start(258, 132),
        curve((288, 156), (320, 186), (343, 209)),
        line(664, 209),
        curve((615, 154), (554, 104), (484, 64)),
        curve((397, 80), (315, 105), (258, 132)),
        END,
    ]
    yield form("夏", 2, 14014, "夊の交差を長く", [q, counter, box, a, b, c])
    yield form(
        "夏",
        3,
        14014,
        "目の内側を一横",
        [p, eye, box, window(265, 502, 718, 631), window(265, 344, 718, 472)],
    )

    p, a, b, c, d, eye = original("夒", 14019)
    # Split 頁 and 巳 apart at the lower crossbar. Recover two
    # independent diagonals at the base of 頁.
    top = (
        [start(582, 388)]
        + p[50:92]
        + [curve((405, 375), (434, 385), (434, 395))]
        + p[99:100]
        + [line(582, 403), END]
    )
    right = (
        [start(750, 371), p[43], curve((901, 371), (923, 380), (923, 405))]
        + p[22:43]
        + [END]
    )
    l = [
        start(382, 374),
        curve((338, 315), (250, 256), (157, 219)),
        line(166, 204),
        curve((265, 223), (373, 266), (432, 320)),
        curve((450, 314), (464, 316), (472, 326)),
        END,
    ]
    r = [
        start(556, 374),
        line(549, 360),
        curve((618, 336), (704, 281), (757, 225)),
        curve((846, 196), (858, 333), (556, 374)),
        END,
    ]
    low = (
        p[:3]
        + [
            curve((392, 253), (352, 213), (304, 178)),
            line(250, 201),
            line(240, 188),
            line(281, 159),
            curve((224, 123), (182, 95), (132, 75)),
            line(141, 60),
            curve((211, 79), (273, 105), (324, 130)),
            curve((363, 104), (412, 81), (459, 63)),
        ]
        + p[7:16]
        + [line(676, 254), line(618, 227), p[105], END]
    )
    counter = [
        start(421, 199),
        eye[1],
        eye[2],
        curve((443, 108), (392, 127), (353, 149)),
        END,
    ]
    yield form(
        "夒",
        2,
        14019,
        "頁の下を八、夊の左払いを交差",
        [top, a, b, c, right, d, l, r, low, counter],
    )

    p, _, _, _, _, eye, low = original("夔", 14024)
    # Open the two inside strokes of 目 and turn the right side
    # into a hooked vertical, keeping the extended base.
    q = (
        p[:19]
        + [
            line(740, 602),
            line(818, 602),
            line(818, 510),
            curve((818, 499), (815, 495), (802, 495)),
            line(755, 498),
            line(755, 484),
            curve((784, 479), (795, 474), (800, 447)),
            curve((861, 452), (874, 477), (874, 507)),
        ]
        + p[24:]
    )
    inner = [start(573, 604), line(573, 396), line(429, 396)]
    for y in (447, 526):
        inner += [
            line(429, y),
            line(541, y),
            curve((552, y), (556, y + 6), (558, y + 13)),
            line(510, y + 55),
            line(487, y + 29),
            line(429, y + 29),
        ]
    inner += [line(429, 604), END]
    z = (
        low[:3]
        + [
            curve((384, 214), (340, 176), (303, 148)),
            line(247, 170),
            line(238, 156),
            line(279, 131),
            curve((224, 94), (178, 67), (132, 49)),
            line(140, 34),
            curve((205, 53), (271, 74), (325, 102)),
            curve((365, 81), (407, 62), (460, 45)),
        ]
        + low[7:]
    )
    counter = eye[:3] + [curve((441, 84), (397, 97), (354, 118)), END]
    yield form("夔", 2, 14024, "目の内側を開き、右上をはねる", [q, inner, counter, z])

    a, p = original("外", 14030)
    yield form("外", 2, 14030, "卜の点を右に", [a, [start(675, 825)] + p[3:13] + [END]])

    a, eye, p, other = original("婈", 14705)
    q = (
        p[:1]
        + [
            curve((555, 352), (524, 304), (488, 261)),
            line(453, 306),
            line(440, 296),
            line(469, 239),
            curve((435, 198), (401, 165), (370, 141)),
            p[2],
            curve((419, 147), (464, 176), (494, 204)),
            curve((526, 155), (569, 120), (615, 89)),
        ]
        + p[5:]
    )
    yield form("婈", 2, 14705, "夊の左払いを交差", [a, eye, q, other])


def great(original):
    bar, a, b = original("夸", 14078)
    lower = (
        bar[:2]
        + [line(353, 452), line(317, 350)]
        + [line(117, 350)]
        + b[1:-1]
        + [line(388, 350), line(426, 452)]
        + bar[2:]
    )
    yield form("夸", 2, 14078, "下の斜画を上の横画に接続", [a, lower])

    left, p, c, d, e, f, right = original("奠", 14146)
    # Split the inner bar in 酉 and give it its own terminal.
    inner = (
        [start(758, 269), line(241, 269)]
        + e[2:11]
        + [
            curve((716, 424), (738, 431), (738, 447)),
            curve((738, 454), (735, 462), (720, 467)),
            line(718, 514),
            line(705, 514),
            curve((700, 493), (696, 482), (689, 479)),
            curve((683, 476), (671, 474), (660, 474)),
        ]
        + f[5:8]
        + [line(758, 537), END]
    )
    bar = [
        start(284, 368),
        line(292, 339),
        line(685, 339),
        curve((698, 339), (708, 343), (711, 355)),
        line(648, 408),
        line(614, 368),
        END,
    ]
    yield form("奠", 5, 14146, "酉の中に短い横画", [left, p, c, inner, bar, right])
    upper = (
        [start(682, 828), line(666, 818), curve((717, 704), (790, 625), (894, 568))]
        + right[4:6]
        + [curve((835, 681), (748, 743), (682, 828)), END]
    )
    yield form("奠", 4, 14146, "八の右払いを単独に", [left, p, c, d, e, f, upper])

    a, p, b, c, d = original("奣", 14151)
    # Top longer than the second bar.
    q = (
        [start(50, 791), line(59, 762)]
        + p[2:4]
        + [line(114, 653), line(123, 624)]
        + p[6:48]
        + shift(p[48:52], -64, 0)
        + p[52:54]
        + shift(p[54:-1], 64, 0)
        + [END]
    )
    yield form("奣", 2, 14151, "第一横画を長く、第二横画を短く", [a, q, b, c, d])

    p = original("奰", 14174)
    eye = original("四", 13121)[0]

    def four(x, y, w, h):
        counter = remap(
            eye,
            lambda a, b: (
                x + round(w * (a - 163) / 671),
                y + round(h * (b - 76) / 606),
            ),
        )
        # Compensate for the reduced size inside all three frames.
        dx = 3 if w > 300 else 8
        return (
            counter[:4]
            + shift(counter[4:5], -dx, 0)
            + shift(counter[5:6], 6, 6)
            + shift(counter[6:8], dx, 0)
            + shift(counter[8:10], -dx, 0)
            + shift(counter[10:14], -2, -6)
            + counter[14:15]
            + shift(counter[15:17], -5, 0)
            + shift(counter[17:20], 0, 5)
            + shift(counter[20:22], dx, 0)
            + [END]
        )

    yield form(
        "奰",
        1,
        14174,
        "三つの四、四 cid13121",
        [
            p[0],
            p[4],
            p[9],
            p[12],
            four(144, 348, 268, 147),
            four(583, 348, 267, 147),
            four(246, 630, 506, 129),
        ],
    )
