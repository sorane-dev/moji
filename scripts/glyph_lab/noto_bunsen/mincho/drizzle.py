"""Branches, 冊 and the six 水 variants of 𣼛, using Noto Serif CJK."""

from .alternates import END, curve, form, line, remap, shift, start, window
from .fragments import Strokes, fit, solid


def draw(original):
    yield from square(original)
    yield from trees(original)
    yield from rain(original)
    yield from towers(original)


def square(original):
    s = Strokes(original)
    _, top, side = original("旅", 20127)
    (p,) = original("衣", 36646)
    lower = (
        p[:3]
        + [
            line(916, 610),
            curve((934, 610), (946, 618), (948, 625)),
            line(865, 699),
            line(814, 638),
            line(90, 638),
            line(102, 610),
        ]
        + p[14:]
    )
    for v in (0, 1):
        extra = [] if v else [s.cross(495, 883, 465, 0.7)]
        yield form(
            "𣄆",
            v,
            20127,
            "旅の方偏と衣 cid36646、一 cid09511、右は" + ("二横" if v else "三横"),
            [
                fit([side], 25, -78, 404, 831)[0],
                fit([top], 379, 562 if v else 541, 954, 840)[0],
                *extra,
                *fit([lower], 400, -77, 973, 510 if v else 402),
            ],
        )
    a, b, *_, p, c, d, q = original("軄", 39672)
    body = p[:14] + p[19:]
    yield form(
        "𣄞",
        1,
        20127,
        "旅と軄 cid39672、立の上部は横画だけに",
        [
            fit([side], 24, -78, 371, 835)[0],
            fit([top], 331, 604, 966, 842)[0],
            *fit([a, b, body, c, d, q], 341, -91, 979, 680),
        ],
    )
    sun = original("日", 20195)
    (flag,) = original("巾", 16701)
    head = original("勿", 11533)
    sweep = [
        start(668, 529),
        curve((649, 454), (578, 353), (487, 292)),
        line(496, 277),
        curve((592, 313), (681, 401), (728, 474)),
        curve((744, 472), (761, 484), (761, 493)),
        END,
    ]
    for v in (0, 1):
        if v:
            frame = [
                s.bend(582, 813, 471, 783),
                [
                    start(578, 830),
                    line(537, 455),
                    line(600, 455),
                    line(639, 788),
                    curve((655, 795), (661, 802), (664, 814)),
                    END,
                ],
            ]
        else:
            frame = [s.bend(523, 805, 463, 792)]
        yield form(
            "𣊸",
            v,
            11533,
            "勿の下に日 cid20195、右は巾 cid16701 と一 cid09511・口 cid11898、二横の左を"
            + ("閉じる" if v else "開く"),
            [
                *fit(head, 29, 388, 458, 835),
                *fit(sun, 73, -72, 421, 360),
                *frame,
                solid(565, 619, 831, 647),
                s.cross(450, 971, 459, 0.75),
                *fit([sweep], 463, 246, 598, 485),
                *fit([sweep], 462, 131, 722, 480),
                *fit([flag], 566, -77, 956, 343),
            ],
        )

    u, v, p, *_ = original("骨", 45051)
    (q,) = original("冂", 10946)
    yield form(
        "𣍟",
        1,
        45051,
        "骨の下を冂 cid10946 と一 cid09511 に合わせる",
        [
            *fit(
                [
                    q[:1]
                    + [
                        line(113, 377),
                        line(128, 377),
                        curve((155, 377), (179, 390), (179, 402)),
                        line(179, 721),
                        line(819, 721),
                        line(819, 377),
                        line(829, 377),
                        curve((857, 377), (885, 393), (885, 407)),
                    ]
                    + q[13:]
                ],
                78,
                544,
                929,
                813,
            ),
            s.cross(238, 774, 623, 0.75),
            *fit([u, v, p], 210, -79, 819, 541),
        ],
    )
    a, p, *_ = original("朔", 20674)
    moon = original("月", 20657)
    right = (
        p[:3]
        + [line(325, 274), line(325, 601)]
        + p[5:18]
        + [line(263, 274)]
        + p[19:27]
        + [
            line(263, 244),
            line(263, -77),
            line(274, -77),
            curve((296, -77), (325, -62), (325, -55)),
            line(325, 244),
        ]
        + p[31:]
    )
    yield form(
        "𣍮",
        0,
        20674,
        "朔を左右逆に、月 cid20657 とまっすぐ下ろす中央の縦画",
        [*fit(moon, 21, -76, 372, 828), *fit([a, right], 383, -77, 975, 833)],
    )


def trees(original):
    s = Strokes(original)
    (p,) = original("屮", 15869)
    top = (
        p[:1]
        + [line(806, 382), line(532, 382), line(532, 788)]
        + p[5:8]
        + [line(466, 382), line(195, 382)]
        + p[10:13]
        + shift(p[13:16], 0, 110)
        + [line(195, 353), line(806, 353)]
        + shift(p[22:25], 0, 110)
        + p[25:]
    )
    (b,) = original("木", 20718)
    leaves = [
        [
            start(443, 377),
            curve((363, 222), (194, 74), (33, 3)),
            line(44, -13),
            curve((243, 51), (421, 189), (496, 293)),
            curve((578, 172), (729, 53), (903, -7)),
            curve((921, 22), (934, 37), (971, 48)),
            line(971, 60),
            curve((802, 94), (606, 224), (536, 365)),
            END,
        ]
    ]
    (hook,) = original("冂", 10946)
    for v in (0, 1):
        stem = (
            [start(465, 368)] + b[13:16] + [line(531, 368), END]
            if v
            else [start(465, 368)] + shift(hook[6:13], -354, 0) + [line(531, 368), END]
        )
        yield form(
            "𣎵",
            v,
            15869,
            "屮に木 cid20718、縦画は" + ("まっすぐ" if v else "冂 cid10946 のはね"),
            [top, stem, *leaves],
        )
    (p,) = original("𣏒", 60145)
    right = (
        p[:28]
        + [
            curve((544, 280), (483, 68), (299, -58)),
            line(312, -76),
            curve((538, 44), (591, 242), (603, 351)),
            line(754, 351),
        ]
        + p[39:]
    )
    yield form(
        "𣏒",
        2,
        60145,
        "丸の点を一 cid09511 の横画に",
        [
            right,
            solid(579, 351, 927, 380),
            s.cross(787, 966, 351, 0.68),
            window(607, 380, 754, 559),
        ],
    )
    side = original("柣", 20985)[0]
    p, q, r = original("册", 10957)
    a, b, c, d = original("冊", 10955)
    for v in (0, 1):
        body = [a, b, c, d] if v else [p, q, r]
        yield form(
            "𣑭",
            v,
            20985,
            "柣の木偏、" + ("冊 cid10955" if v else "册 cid10957") + "を二横に",
            [
                fit([side], 21, -76, 336, 835)[0],
                *fit(body, 309, -78, 972, 830),
                s.cross(312, 984, 213, 0.67),
            ],
        )
    p, h, k = original("疌", 27092)
    yield form(
        "𣓉",
        0,
        20985,
        "柣の木偏と疌 cid27092、中央の横画を右肩までで止める",
        [
            fit([side], 24, -77, 357, 827)[0],
            *fit([p[:22] + p[27:], h, k], 319, -78, 963, 833),
        ],
    )
    a, _, b, q = original("步", 22576)
    yield form(
        "𣥩",
        2,
        22576,
        "步と一 cid09511、横画を左右に一つずつ",
        [
            *fit([q], 55, 539, 952, 841),
            s.cross(147, 473, 393, 0.63),
            s.cross(515, 875, 393, 0.67),
            s.cross(69, 955, 265, 0.79),
            solid(466, 60, 529, 275),
            *fit([a], 75, 36, 380, 236),
            *fit([b], 106, -75, 873, 218),
        ],
    )


def rain(original):
    a, b, c, p, eye = original("満", 23819)
    water = [a, b, c]
    q = original("滿", 24047)[3]
    top1 = [[start(640, 506)] + p[39:66] + [END], eye]
    top2 = [[start(576, 587)] + q[41:67] + [END], window(504, 615, 711, 711)]
    *dots, body = original("雨", 43272)
    _, l, r, m, n, *_ = original("雲", 43295)
    for v in (0, 1, 2, 3, 4, 5):
        high = v in (2, 5)
        arch = fit(top2 if high else top1, 330, 469 if high else 523, 956, 836)
        join = v != 3
        split = v in (0, 1, 2)
        y = 484 if not high else 456
        main = fit([body[:23] + body[31:]], 346, -77, 956, y)
        if join:
            main.append(solid(606, 403, 662, 543 if not high else 562))
        if split:
            branch = [
                start(441, 61),
                line(402, 137),
                curve((475, 173), (551, 225), (615, 268)),
                line(624, 250),
                line(465, 93),
                curve((463, 78), (450, 68), (441, 61)),
                END,
            ]
            rising = [
                start(775, 372),
                curve((749, 330), (708, 285), (654, 243)),
                line(667, 232),
                curve((711, 251), (784, 297), (812, 315)),
                curve((832, 311), (837, 319), (840, 328)),
                END,
            ]
            extra = [
                fit(dots[:1], 423, 211, 579, 346)[0],
                branch,
                rising,
                fit(dots[2:3], 643, 34, 842, 256)[0],
            ]
            desc = "斜めの払い"
        elif v == 4:
            extra = [*fit([l, r], 419, 98, 577, 337), *fit([m, n], 674, 98, 829, 337)]
            desc = "雲 cid43295 の横画"
        else:
            extra = [*fit(dots, 412, 29, 840, 364 if not high else 339)]
            desc = "四点"
        yield form(
            "𣼛",
            v,
            23819,
            ("満と滿 cid24047 の上部" if high else "満の上部")
            + "、雨 cid43272 の中央を"
            + ("つなぐ" if join else "空ける")
            + "、"
            + desc,
            [*water, *arch, *main, *extra],
        )
    a, b, c, d, *dish, top, e, f = original("盡", 27722)
    fire = original("火", 24711)
    letter, g, h, *_ = original("書", 20625)
    for v in (0, 1):
        head = fit(
            [letter, g, h] if v else [top, e, f], 320, 533 if v else 550, 968, 833
        )
        points = fit([a, b, c, d], 329, 392 if v else 412, 932, 524 if v else 536)
        mid = fit(dish, 316, 211 if v else 236, 953, 393 if v else 415)
        bottom = [
            start(659, 185),
            curve((668, 141), (694, 106), (738, 82)),
            curve((792, 116), (826, 153), (856, 192)),
            line(940, 148),
            curve((933, 133), (922, 131), (906, 135)),
            curve((865, 110), (809, 88), (750, 69)),
            curve((817, 34), (888, 8), (973, -4)),
            line(971, -17),
            curve((937, -21), (919, -42), (910, -66)),
            curve((751, -17), (689, 45), (635, 129)),
            curve((606, 26), (500, -37), (288, -78)),
            line(281, -60),
            curve((513, -1), (580, 69), (586, 212)),
            line(691, 204),
            curve((687, 190), (679, 187), (659, 185)),
            END,
        ]
        low = fit([fire[0]], 351, 16, 490, 178 if v else 195) + fit(
            [bottom], 281, -78, 973, 192 if v else 221
        )
        yield form(
            "𤄸",
            v,
            27722,
            "盡に満 cid23819 のさんずいと火 cid24711"
            + ("、上は書 cid20625" if v else ""),
            [*water, *head, *points, *mid, *low],
        )


def towers(original):
    s = Strokes(original)
    cap = original("尸", 15778)
    p, q, r = original("殳", 22694)
    for v in (0, 1):
        mid = fit([p], 163, 233, 465, 475)
        if v:
            mid.append(s.cross(189, 505, 430, 0.61))
        yield form(
            "𣪍",
            v,
            22694,
            "殳を尸 cid15778 の下にも置き、上の横画を"
            + ("一 cid09511 で延ばす" if v else "独立させる"),
            [
                *fit(cap, 23, -79, 499, 837),
                *mid,
                *fit([p], 138, -79, 491, 222),
                *fit([p, q, r], 470, -68, 975, 831),
            ],
        )
    (m,) = original("毛", 22784)
    dot, p, t, u, k = original("叜", 11885)
    bent = (
        [
            start(465, 839),
            line(465, 722),
            line(174, 722),
            line(173, 764),
            line(160, 764),
            curve((147, 690), (109, 639), (46, 629)),
            curve((44, 561), (86, 553), (130, 573)),
            curve((159, 588), (177, 634), (174, 692)),
            line(837, 692),
        ]
        + p[7:13]
        + [
            line(529, 722),
            line(529, 801),
            curve((555, 806), (562, 815), (564, 830)),
            END,
        ]
    )
    wall = (
        [
            start(384, 839),
            curve((318, 785), (181, 717), (46, 678)),
            line(52, 657),
            curve((111, 668), (185, 686), (228, 699)),
            line(228, 522),
            line(45, 479),
            line(57, 450),
            line(228, 492),
            line(228, 314),
            line(37, 267),
            line(47, 237),
            line(228, 283),
            line(228, 45),
            curve((228, -40), (241, -54), (382, -54)),
            line(594, -54),
        ]
        + m[22:29]
        + [
            line(336, 16),
            curve((309, 16), (295, 25), (295, 51)),
            line(295, 301),
            line(446, 337),
            curve((458, 340), (470, 349), (471, 358)),
            line(399, 402),
            line(365, 347),
            line(295, 330),
            line(295, 507),
            line(407, 533),
            curve((423, 537), (432, 543), (432, 555)),
            line(363, 597),
            line(328, 545),
            line(295, 538),
            line(295, 719),
            curve((340, 733), (399, 755), (434, 775)),
            curve((448, 773), (469, 774), (473, 787)),
            END,
        ]
    )
    wall = remap(wall, lambda x, y: (x, y - 48 if x > 870 and y > 91 else y))
    for v in (0, 1):
        if v:
            core = fit([dot, t], 88, 332, 922, 666) + fit([u, k], 65, -81, 856, 301)
        else:
            tick = original("父", 25650)[1]
            center = [
                start(464, 641),
                curve((401, 473), (273, 371), (52, 269)),
                line(67, 251),
                curve((321, 327), (428, 424), (527, 553)),
                curve((634, 438), (763, 333), (892, 291)),
                curve((917, 329), (943, 351), (970, 355)),
                line(970, 366),
                curve((827, 385), (652, 490), (553, 583)),
                line(574, 599),
                END,
            ]
            base = [
                start(316, 279),
                line(324, 250),
                line(670, 250),
                curve((660, 199), (621, 136), (542, 72)),
                curve((478, 96), (415, 115), (351, 130)),
                line(342, 115),
                curve((394, 94), (453, 67), (501, 42)),
                curve((419, -6), (322, -44), (202, -66)),
                line(209, -80),
                curve((348, -71), (495, -26), (563, 9)),
                curve((626, -25), (666, -53), (697, -82)),
                curve((758, -94), (809, -23), (609, 42)),
                curve((664, 84), (734, 171), (749, 239)),
                curve((762, 240), (777, 246), (781, 254)),
                line(710, 316),
                line(664, 279),
                END,
            ]
            core = [
                center,
                base,
                fit(original("父", 25650)[:1], 43, 423, 382, 683)[0],
                *fit([tick], 674, 477, 945, 693),
            ]
        yield form(
            "𣮬",
            v,
            22784,
            "毛・叜 cid11885、内側に"
            + ("火と又" if v else "父 cid25650 と交差する払い"),
            [wall, *fit([bent], 433, 625, 962, 841), *fit(core, 490, 63, 887, 687)],
        )
