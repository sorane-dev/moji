"""Recessed forms, doubled legs, and crossed hands."""

from .alternates import END, line, remap, shift, start
from .chives import crowned
from .cliffs import cliff
from .crosses import upper
from .first_strokes import twins_part
from .fragments import fit, solid
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from shelters(s)
    yield from private(s)
    yield from hands(s)
    yield from lower_hands(s)


def again(s, x=501, b=-76, r=964, t=765):
    return ink(s.part("又", 11858, x, b, r, t), 5, 3)


def arch(s):
    p, q = s.glyph("〇", 1410)
    return [
        start(53, -181),
        line(96, -181),
        line(96, 380),
        *q[2:4],
        line(904, -181),
        line(947, -181),
        line(947, 380),
        *p[3:5],
        END,
    ]


def shelters(s):
    yield s.finish(
        "𠪔",
        "厂に古と又を収め、古の上に爫の左三画",
        cliff(s),
        ink(s.part("爯", 25639, 225, 437, 589, 675, keep=(1, 2)), 5, 2),
        s.part("丶", 9586, 469, 447, 573, 565),
        s.part("古", 11899, 210, -54, 581, 419),
        again(s, 571, -73, 965, 620),
    )
    yield s.finish(
        "𠪘",
        "厂の下は横三本、右を縦で止める。その下は月、右は殳",
        cliff(s),
        s.bend(174, 466, 440, 642, 54),
        solid(175, 473, 480, 501),
        solid(171, 556, 480, 584),
        s.part("冂", 10946, 243, -75, 521, 417),
        *[solid(270, y, 468, y + 27) for y in (95, 225)],
        ink(s.part("殳", 22694, 538, -74, 967, 682), 4, 4),
    )

    p = s.glyph("原", 11787)
    yield s.finish(
        "𠪥",
        "原の中の小の下に水",
        cliff(s),
        [
            remap(
                path,
                lambda x, y: (
                    x + 38 if x < 338 and y < 225 else x,
                    249 + round(0.56 * y),
                ),
            )
            for path in p[:4]
        ],
        remap(
            [start(511, 733), *p[4][7:34], line(559, 733), END],
            lambda x, y: (x, 249 + round(0.56 * y) if y < 656 else y),
        ),
        s.part("水", 22927, 188, -73, 967, 187),
    )
    yield s.finish(
        "𠪪",
        "重ねた人の中央を縦で貫く",
        cliff(s),
        s.part("乊", 9612, 246, 551, 861, 683, keep=(2,)),
        solid(523, -6, 583, 591),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 251, y + 192), 5, 5)
            for x in (237, 604)
            for y in (145, 341)
        ],
        s.cross(247, 882, 81, 0.56),
        s.cross(188, 954, -43, 0.77),
    )
    yield s.finish(
        "𠪳",
        "細い田の下に臼の両側と上下の円弧",
        cliff(s),
        s.part("口", 11898, 281, 401, 902, 606),
        *[s.upright(x, 439, 679, 55) for x in (454, 662)],
        s.part("叟", 11889, 245, 145, 448, 398, keep=(3,)),
        s.part("叟", 11889, 730, 146, 933, 392, keep=(0,)),
        ink(s.part("〇", 1410, 474, 187, 705, 377), 17, 7),
        ink(fit([arch(s)], 421, -74, 744, 211), 16, 3),
    )
    yield s.finish(
        "𠫄",
        "羊の縦の左右に丷、下に口、右は令",
        cliff(s),
        s.part("羊", 31866, 227, 142, 571, 682),
        s.part("丷", 9587, 239, 188, 561, 277),
        s.part("口", 11898, 248, -74, 586, 165),
        s.part("令", 9833, 587, -77, 976, 673),
    )
    yield s.finish(
        "𠫈",
        "厂の中の左から糸、炎、毛",
        cliff(s),
        ink(s.part("糸", 30661, 215, -79, 452, 662), 6, 3),
        ink(s.part("炎", 24782, 464, -52, 685, 671), 10, 5),
        s.part("毛", 22784, 678, -62, 968, 682),
    )
    yield s.finish(
        "𠫎",
        "二つの目と犬、下に金",
        cliff(s),
        s.part("䀠", 5796, 241, 354, 616, 667),
        s.part("犬", 25855, 637, 354, 967, 678),
        s.part("金", 41269, 216, -53, 970, 334),
    )


def mu(s, x=100, y=512, r=914, t=841):
    return s.part("牟", 25735, x, y, r, t, keep=(0,))


def private(s):
    yield s.finish(
        "𠫕",
        "乙の内に厶",
        remap(
            s.glyph("乙", 9633)[0],
            lambda x, y: (x - 146 if y > 300 and x > 380 else x, y),
        ),
        s.part("勾", 11531, 365, 134, 819, 546, keep=(0,)),
    )
    yield s.finish(
        "𠫙",
        "左と下を囲い、厶の下は人",
        s.stroke("㇄", 83, -64, 902, 813),
        mu(s, 216, 548, 873, 837),
        s.part("人", 9779, 220, 68, 942, 538),
    )
    yield s.finish(
        "𠫜",
        "厶の下を力と横から曲がる縦",
        mu(s, 103, 586, 906, 841),
        fit(
            [remap(s.stroke("㇈"), lambda x, y: (x + 121 if x > 400 else x - 381, y))],
            56,
            -56,
            957,
            558,
        ),
        s.part("力", 11384, 65, -74, 630, 434),
    )
    yield s.finish(
        "𠫟",
        "厶の上に短い払いと工",
        s.part("𠂉", 59413, 65, 502, 877, 838),
        solid(465, 422, 531, 676),
        s.cross(36, 962, 400),
        mu(s, 78, -76, 939, 396),
    )
    yield s.finish(
        "𠫨",
        "厸の下は右脚の長い凡",
        mu(s, 33, 509, 502, 841),
        mu(s, 515, 513, 967, 831),
        s.part("凬", 11106, 34, -73, 964, 471, keep=(1,)),
        s.part("丶", 9586, 390, 69, 652, 328),
    )
    p, a, b = s.glyph("束", 20789)
    yield s.finish(
        "𠫩",
        "束の上の横を省いて厶を加える",
        mu(s, 73, 565, 925, 832),
        fit([p[:27] + p[33:36] + p[40:], a, b], 42, -78, 961, 551),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𠫪",
        "口の中央を大の縦で分け、上に厶",
        mu(s, 81, 592, 933, 842),
        s.part("口", 11898, 171, 298, 842, 484),
        fit([p[:2] + shift(p[2:18], 0, -258) + p[18:]], 37, -77, 959, 571),
    )
    yield s.finish(
        "𠫱",
        "三つの厶の下に川のような三画",
        mu(s, 190, 621, 842, 840),
        mu(s, 65, 403, 419, 597),
        mu(s, 600, 414, 962, 609),
        s.upright(456, -22, 618),
        s.part("儿", 10839, 49, -71, 959, 386),
    )
    yield s.finish(
        "𠬆",
        "㕕の下に三本、小の横は糸",
        s.part("㕕", 2806, 41, 305, 468, 840),
        s.part("小", 15709, 37, -24, 478, 249, keep=(0, 1)),
        s.upright(224, -75, 287, 58),
        s.part("糸", 30661, 480, -77, 962, 833),
    )
    yield s.finish(
        "𠬘",
        "厽の下を冂で囲み、中は韭の二縦を横画で結ぶ",
        mu(s, 258, 650, 769, 836),
        mu(s, 87, 460, 498, 632),
        mu(s, 503, 459, 916, 626),
        s.post(125, -67, 406, 63, True),
        s.bend(160, 812, -69, 406),
        crowned(s, 168, -24, 831, 328, frame=True),
    )


def left_two(s):
    return [
        s.upright(104, 192, 752),
        s.stroke("㇀", 39, 131, 353, 289),
        s.part("川", 16653, 97, -77, 409, 832, keep=(0,)),
    ]


def hands(s):
    yield s.finish(
        "𠬜",
        "左に又、右は折れを交差",
        again(s, 38, -71, 504, 751),
        remap(
            s.stroke("㇗", 512, 169, 955, 751),
            lambda x, y: (x, y + round((x - 524) * 0.188) if y < 400 else y),
        ),
        s.part("乚", 9634, 694, -64, 967, 833),
    )
    yield s.finish(
        "𠬞", "左に縦、右上がりの横、縦から払い、右は又", *left_two(s), again(s)
    )
    yield s.finish(
        "𠬡",
        "厂に横画、下に又",
        cliff(s),
        s.cross(178, 871, 571),
        again(s, 158, -77, 968, 482),
    )
    p = s.glyph("弓", 17194)[0]
    yield s.finish(
        "𠬣",
        "弓の下半に横画を加え、内に又",
        s.cross(224, 902, 635),
        fit(
            [[start(316, 656), line(229, 666)] + p[6:22] + [line(316, 656), END]],
            119,
            -76,
            916,
            838,
        ),
        again(s, 50, -52, 570, 316),
    )
    yield s.finish(
        "𠬩",
        "細い口の左辺を伸ばし、上に短い縦、内に又",
        s.post(139, -77, 770, 64, True),
        s.bend(160, 764, 563, 770),
        solid(167, 585, 813, 614),
        solid(466, 604, 528, 765),
        again(s, 232, -72, 960, 510),
    )
    yield s.finish(
        "𠬫",
        "乜と叚の右半分",
        ink(s.part("乜", 9636, 55, -40, 470, 825), 7, 3),
        s.part("叚", 11881, 462, -75, 962, 818, keep=(2, 3, 4)),
    )
    yield s.finish(
        "𠬯",
        "又の下の糸は左右の払いを省く",
        again(s, 46, 422, 964, 810),
        s.part("糸", 30661, 84, -79, 937, 452, keep=(2, 3)),
    )
    yield s.finish(
        "𠬼",
        "中央を縦で通し、上に二横、下の左右に千と又",
        s.upright(474, -78, 839),
        s.cross(133, 853, 660),
        s.cross(47, 957, 525),
        s.part("乊", 9612, 45, 385, 420, 466, keep=(2,)),
        s.part("川", 16653, 75, -76, 301, 402, keep=(0,)),
        s.cross(40, 450, 211, 0.64),
        again(s, 564, -75, 954, 433),
    )


def lower_hands(s):
    yield s.finish(
        "𠬿",
        "丘の下に縦と払い、右に又",
        s.part("丘", 9548, 54, 368, 954, 841),
        s.upright(131, 65, 319),
        s.stroke("㇀", 46, 17, 350, 159),
        s.part("川", 16653, 111, -76, 409, 356, keep=(0,)),
        again(s, 405, -71, 958, 306),
    )
    yield s.finish(
        "𠭉",
        "左上に卜、下に縦と二横を通した冂、右に又",
        *upper(s, 226, 620, 474),
        box(s, 68, -77, 491, 491),
        s.upright(242, -78, 573, 58),
        *[solid(105, y, 435, y + 27) for y in (143, 288)],
        again(s, 481, -74, 969, 752),
    )
    yield s.finish(
        "𠭌",
        "三つの又の下は二横と儿",
        s.part("叒", 11871, 51, 318, 952, 809),
        s.part("儿", 10839, 43, -73, 962, 305),
        s.cross(110, 901, 177, 0.61),
        s.cross(45, 963, 61, 0.6),
    )
    yield s.finish(
        "𠭕",
        "左に干と二つの人、右に短い払いから横画と又",
        s.cross(48, 557, 734),
        solid(277, -74, 338, 749),
        s.cross(49, 582, 213, 0.59),
        *[ink(fit(twins_part(s.glyph), x, 301, x + 150, 640), 7, 3) for x in (67, 355)],
        s.part("𠂉", 59413, 531, 417, 942, 838),
        again(s, 498, -76, 967, 406),
    )
    yield s.finish(
        "𠭗",
        "上に卜、左を払い、内は一と井、右に又",
        *upper(s, 246, 568, 481),
        s.part("川", 16653, 31, -77, 174, 634, keep=(0,)),
        s.cross(149, 550, 604, 0.56),
        s.cross(203, 478, 460, 0.58),
        s.part("井", 9713, 180, -73, 549, 406),
        again(s, 490, -72, 963, 729),
    )
    yield s.finish(
        "𠭙",
        "互い違いの枠に横画、下は又",
        s.post(166, 570, 768, 61, True),
        *[s.cross(185, 800, y, 0.57) for y in (582, 669, 756)],
        s.upright(824, 493, 838),
        solid(161, 483, 870, 513),
        s.part("川", 16653, 39, -71, 186, 519, keep=(0,)),
        s.bend(286, 795, 174, 399),
        *[solid(283, y, 833, y + 26) for y in (199, 286)],
        again(s, 199, -77, 968, 165),
    )
    yield s.finish(
        "𠭛",
        "囪の下に二縦と払い、右に又",
        s.part("囪", 13147, 188, 319, 849, 834),
        s.upright(131, 65, 279),
        s.stroke("㇀", 46, 17, 350, 159),
        s.part("川", 16653, 111, -76, 409, 303, keep=(0,)),
        again(s, 417, -71, 962, 266),
    )
