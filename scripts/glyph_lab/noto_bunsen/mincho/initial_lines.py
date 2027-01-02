"""Single code points with an initial bar, an enclosure or a left sweep."""

from .alternates import END, curve, line, remap, shift, start
from .first_strokes import twins_part
from .fragments import fit, solid
from .paired_hundreds import hundreds
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    yield from horizontals(s)
    yield from loops(s)
    yield from centers(s)
    yield from hooks(s)


def horizontals(s):
    p = s.glyph("与", 9527)[0]
    broken = (
        p[:5]
        + [curve((669, 231), (638, 69), (600, 19))]
        + p[10:16]
        + [curve((690, 10), (730, 215), (750, 426))]
        + p[23:27]
        + p[33:]
    )
    broken = remap(
        broken,
        lambda x, y: (
            x + 103 if y >= 783 else x + 33 if x < 330 else x,
            y - 59 if 365 <= y < 520 else y,
        ),
    )
    yield s.finish("𠀁", "与の上の横を左右に通す", broken, s.cross(63, 943, 611))
    for c in "𠀃𠀇":
        extra = [s.cross(318, 618, 354)] if c == "𠀇" else []
        yield s.finish(
            c,
            "冂の下を一で閉じる" + ("、中に一" if extra else ""),
            s.post(286, 4, 748, 64, True),
            s.bend(311, 662, 3, 748, 67),
            s.cross(74, 951, -13),
            *extra,
        )
    yield s.finish(
        "𠀅",
        "丂の中から左払い",
        s.part("丂", 9513),
        [
            start(482, 727),
            curve((475, 333), (406, 117), (166, -62)),
            line(183, -78),
            curve((445, 81), (537, 289), (548, 727)),
            END,
        ],
    )
    p = s.glyph("斤", 20069)[0]
    left = p[:3] + [line(203, -5), line(268, -5), line(268, 684)] + p[19:]
    sl = [
        start(253, 538),
        line(262, 508),
        line(501, 508),
        line(448, 243),
        line(516, 233),
        line(526, 285),
        line(751, 285),
        line(751, 2),
        line(816, 2),
        line(816, 276),
        line(851, 299),
        line(770, 360),
        line(733, 315),
        line(532, 315),
        line(569, 502),
        line(603, 522),
        line(524, 582),
        line(490, 538),
        END,
    ]
    yield s.finish(
        "𠀈", "斤を直立させ、右は二段の折れに", left, sl, s.cross(55, 960, -15)
    )
    p = s.glyph("世", 9545)[0]
    yield s.finish(
        "𠀍",
        "世の内側の二縦を底まで延ばす",
        p[:13] + p[22:],
        solid(449, 23, 514, 553),
        solid(706, 24, 772, 552),
    )
    yield s.finish(
        "𠀐",
        "中の縦画を下の一に接続",
        s.part("中", 9573, 121, 4, 888, 823),
        s.cross(66, 949, -9),
    )
    a, p, b = s.glyph("亥", 9740)
    top = [start(42, 678)] + p[3:17] + [END]
    low = (
        b[:4]
        + [
            curve((705, 39), (812, -29), (899, -64)),
            curve((909, -34), (937, -5), (969, 3)),
            line(969, 17),
            curve((816, 45), (682, 118), (624, 177)),
        ]
        + b[6:]
    )
    yield s.finish(
        "𠀔",
        "亥の上から縦画を省き、右下は払いに",
        fit([a, top, low], 43, -78, 963, 823),
    )
    f = s.glyph("至", 33166)[0]
    d, p = s.glyph("不", 9526)
    base = [start(527, 724)] + p[3:12] + [line(621, 724), END]
    yield s.finish(
        "𠀚", "至の上に不の縦画をつなぐ", f, fit([d, base], 59, -78, 932, 493)
    )
    yield s.finish(
        "𠀠",
        "廿に交差する二画",
        s.part("廿", 17159, 46, -77, 948, 837),
        s.part("风", 44186, 352, 104, 650, 492, keep=(0,)),
    )


def loops(s):
    p = s.glyph("从", 9805)[1]
    upper = [start(442, 736), line(442, 624)] + [
        curve((442, 470), (372, 387), (253, 303)),
        line(264, 289),
        curve((379, 337), (456, 393), (490, 504)),
        curve((561, 454), (639, 394), (690, 325)),
        curve((781, 276), (798, 429), (500, 532)),
        line(513, 739),
        END,
    ]
    yield s.finish(
        "𠀬",
        "上の人を初画に接続、口の中は人を上下に",
        s.cross(121, 891, 731),
        s.part("口", 11898, 130, -78, 872, 612),
        upper,
        fit([p], 253, 115, 705, 331),
    )
    a, b, p = s.glyph("釆", 41255)
    top = p[:20] + [
        line(530, 724),
        line(916, 724),
        curve((930, 724), (940, 731), (944, 740)),
        line(853, 812),
        line(804, 754),
        line(75, 754),
        line(84, 724),
        line(464, 724),
        line(464, 413),
        END,
    ]
    h = s.glyph("勹", 11526)[0]
    bend = [start(228, 656), line(238, 627)] + h[5:17] + [line(228, 656), END]
    yield s.finish(
        "𠀭",
        "釆の初画を一に替え、下は勹の鉤",
        fit([a, b, top], 39, 220, 963, 817),
        fit([bend], 213, -77, 778, 212),
    )
    yield s.finish(
        "𠀸",
        "一の下に冂と夕、右は乞",
        s.cross(45, 934, 742),
        s.part("冂", 10946, 53, -78, 473, 635),
        s.part("夕", 14028, 119, 98, 368, 546),
        s.part("乞", 9639, 463, -47, 963, 714),
    )
    p = s.glyph("几", 11093)[0]
    p = (
        [
            *p[:5],
            line(318, 739),
            line(723, 739),
            curve((725, 298), (751, 133), (895, 7)),
            curve((926, -18), (963, -26), (975, 1)),
            curve((981, 13), (978, 29), (966, 62)),
            line(979, 298),
            line(965, 300),
            line(931, 116),
            curve((836, 259), (784, 526), (789, 724)),
        ]
        + shift(p[20:23], 96, 0)
        + p[23:]
    )
    p = remap(
        p, lambda x, y: (x - 66 if x <= 318 else x + 26 if 700 < x < 903 else x, y)
    )
    yield s.finish(
        "𠁈",
        "丅を冠に、几の中は平と口",
        s.cross(74, 914, 728),
        solid(441, 593, 507, 740),
        fit([p], 45, -74, 966, 652),
        s.part("平", 16878, 327, 214, 700, 523),
        s.part("口", 11898, 324, -57, 698, 178),
    )
    yield s.finish(
        "𠁗",
        "上下の横画を中央の縦画が貫く。左右に百を一つずつ",
        *hundreds(s),
    )
    yield s.finish(
        "𠁠",
        "且を上下左右に並べる",
        *[
            s.part("且", 9541, x, y, x + 432, y + 428)
            for x in (53, 519)
            for y in (402, -51)
        ],
    )
    yield s.finish(
        "𠁡",
        "縦の中ほどに右折れ",
        s.upright(233, -78, 835),
        s.bend(262, 726, 125, 618, 66),
    )
    yield s.finish(
        "𠁤",
        "儿の縦を口の上に出す",
        s.part("口", 11898, 118, -76, 909, 656),
        s.part("儿", 10839, 213, 122, 765, 835),
    )
    yield s.finish(
        "𠁥",
        "入と人の下に縦画",
        s.stroke("㇀", 43, 502, 352, 694),
        s.part("丶", 9586, 217, 498, 478, 850),
        fit(twins_part(s.glyph), 504, 473, 961, 836),
        s.upright(460, -75, 457),
    )


def centers(s):
    for c in "𠁦𠁧𠁩":
        if c == "𠁩":
            center = s.part("中", 9573, 136, -81, 850, 699)
            bars = [
                s.cross(50, 370, 750, 0.7),
                s.cross(50, 370, 644, 0.7),
                s.cross(594, 928, 127, 0.7),
                s.cross(594, 928, 18, 0.7),
            ]
        else:
            a, p, b = s.glyph("中", 9573)
            # The full upright extends well below the shallow box. The
            # lower pair of arms on 𠁦 and the two bends on 𠁧 are independent.
            center = fit([a, p, b], 111, -80, 884, 843)

            def raise_box(x, y):
                return x, round(469 + (y - 305) * 0.63) if 60 < y < 748 else y

            center = [remap(r, raise_box) for r in center]
            if c == "𠁦":
                bars = [s.cross(476, 886, 239, 0.65), s.cross(477, 927, 88, 0.70)]
            else:
                p = center[1]
                x, _y = p[9][1][0]
                z = p[13][1][0][0]
                center[1] = p[:10] + [line(x, 208), line(z, 208)] + p[13:]
                bars = [
                    s.bend(x + 12, 801, 58, 264),
                    solid(x, 87, 830, 115),
                    s.post(x, -77, 115, 63, True),
                ]
        yield s.finish(
            c,
            "中の下方に右折れ"
            if c == "𠁧"
            else "中の" + ("左上と右下" if c == "𠁩" else "右下") + "に二横",
            center,
            *bars,
        )
    yield s.finish(
        "𠁭",
        "上に一つ、下に二つの个",
        s.part("个", 9570, 46, 345, 950, 838),
        s.part("个", 9570, 40, -75, 494, 464),
        s.part("个", 9570, 513, -75, 970, 464),
    )
    p = twins_part(s.glyph)
    yield s.finish(
        "𠁮",
        "人を三つ、下の折れに縦画を重ねる",
        fit(p, 40, 478, 324, 835),
        fit(p, 337, 474, 621, 837),
        s.part("个", 9570, 618, 484, 965, 830, keep=(0,)),
        s.upright(448, -78, 448),
        s.stroke("㇆", 147, -8, 895, 245),
        [
            start(175, 351),
            line(174, 324),
            curve((402, 334), (615, 356), (794, 394)),
            line(830, 391),
            line(746, 458),
            curve((596, 408), (373, 370), (175, 351)),
            END,
        ],
        [start(166, 392), line(112, 153), line(175, 139), line(234, 344), END],
    )
    yield s.finish(
        "𠁰",
        "中を縦に通し、左右に三つずつの横画",
        s.upright(459, -78, 839),
        s.cross(69, 937, 698),
        s.cross(120, 852, 530),
        s.post(274, 61, 377, 61, True),
        *[solid(68 if y != 249 else 110, y, 301, y + 29) for y in (104, 238, 368)],
        s.post(611, 57, 376, 62, True),
        *[s.cross(641, 938, y, 0.62) for y in (100, 238, 369)],
    )
    yield s.finish(
        "𠁴",
        "中の中に交わる筆画を四組",
        s.upright(458, -78, 835),
        s.part("口", 11898, 110, 66, 918, 734),
        *[
            fit([small_cross(s)], x, y, x + 228, y + 174)
            for x in (191, 559)
            for y in (419, 215)
        ],
    )

    yield s.finish(
        "𠁱",
        "口と二横を貫き、左は折れ、右は払い",
        s.upright(454, -77, 840),
        s.cross(86, 897, 704),
        s.part("口", 11898, 193, 417, 833, 649),
        s.cross(43, 942, 361),
        s.stroke("㇇", 49, 4, 410, 289),
        s.stroke("㇏", 579, -4, 973, 326),
        s.stroke("㇒", 681, 142, 886, 315),
        s.cross(351, 656, 85, 0.59),
    )


def hooks(s):
    yield s.finish(
        "𠁼",
        "上に一点、左右に二点",
        s.part("丶", 9586, 320, 513, 637, 811),
        s.part("丶", 9586, 83, -52, 352, 310),
        s.part("丶", 9586, 629, -52, 940, 314),
    )
    p = s.glyph("兀", 10840)[0]
    yield s.finish(
        "𠁽",
        "兀を右折れに、中央に点",
        [start(158, 735), line(167, 706)]
        + p[4:22]
        + [line(708, 695), line(744, 716), line(661, 784), line(621, 735), END],
        s.part("丶", 9586, 413, 202, 585, 515),
    )
    yield s.finish(
        "𠁾",
        "口の下は右上がり、縦画を下へ",
        s.post(285, 97, 740, 65, True),
        s.bend(299, 697, -75, 740, 66),
        s.part("丶", 9586, 418, 321, 600, 554),
        s.stroke("㇀", 116, 19, 714, 183),
    )
    yield s.finish(
        "𠁿",
        "左右の縦画を上下に伸ばし、中央に点",
        s.upright(224, -71, 821),
        s.upright(660, -71, 821),
        solid(266, 574, 695, 603),
        solid(260, 19, 699, 49),
        s.part("丶", 9586, 387, 211, 590, 458),
    )
    p = s.glyph("廾", 17158)[0]
    yield s.finish(
        "𠂂",
        "冂の中に廾、上に点",
        s.part("丶", 9586, 366, 692, 613, 844),
        s.post(153, 352, 639, 63, True),
        s.bend(179, 798, 352, 639),
        solid(185, 417, 382, 446),
        solid(600, 417, 825, 446),
        fit([p], 94, -75, 928, 481),
    )
    yield s.finish(
        "𠂈",
        "短い縦と斜画、右は左払い",
        s.stroke("㇓", 330, -80, 795, 845),
        s.stroke("㇀", 112, 186, 681, 368),
        [
            start(279, 784),
            line(211, 243),
            line(276, 249),
            line(346, 743),
            curve((368, 749), (380, 756), (383, 770)),
            END,
        ],
    )
    p = s.glyph("乃", 9602)[0]
    yield s.finish(
        "𠂍",
        "乃の上に短い左払いを足す",
        fit([p], 45, -79, 922, 616),
        [
            start(122, 713),
            line(125, 691),
            curve((362, 705), (591, 737), (780, 777)),
            line(821, 779),
            line(738, 843),
            curve((596, 787), (294, 731), (122, 713)),
            END,
        ],
        solid(350, 555, 415, 732),
    )
    p = s.glyph("乃", 9602)[0]
    yield s.finish(
        "𠂏",
        "乃の左払いに横と折れ",
        p,
        s.cross(340, 560, 530, 0.69),
        remap(
            s.bend(306, 437, -49, 301, 62),
            lambda x, y: (x + round((y - 300) * 0.125), y),
        ),
    )
    yield s.finish(
        "𠂐",
        "乃の左払いに二点",
        s.part("乃", 9602),
        s.part("丶", 9586, 172, 367, 533, 591),
        s.part("丶", 9586, 119, 118, 461, 334),
    )


def small_cross(s):
    p = s.glyph("冈", 10953)[0]
    return [
        start(797, 610),
        line(606, 710),
        curve((577, 617), (540, 535), (495, 451)),
        line(248, 609),
        line(216, 557),
        line(439, 366),
        curve((368, 249), (307, 163), (198, 75)),
        line(237, 33),
        curve((349, 95), (461, 184), (535, 276)),
        curve((610, 205), (645, 146), (691, 65)),
        curve((829, 12), (863, 181), (602, 379)),
        line(750, 564),
        p[12],
        END,
    ]
