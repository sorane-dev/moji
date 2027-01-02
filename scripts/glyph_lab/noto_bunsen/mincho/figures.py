"""Figures with a person radical, paired strokes, and nested crowns."""

from .alternates import curve, line, shift
from .first_strokes import twins_part
from .fragments import fit, solid
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from heads(s)
    yield from hands(s)
    yield from centers(s)
    yield from sides(s)
    yield from toes(s)


def man(s, x=327):
    return s.part("亻", 9780, 33, -80, x, 838)


def heads(s):
    yield s.finish(
        "𠆺",
        "人偏に幺と縦画",
        man(s, 340),
        s.part("糸", 30661, 300, -80, 952, 821, keep=(2, 3)),
    )
    yield s.finish(
        "𠇂",
        "人偏と囗の中に一点",
        man(s, 346),
        s.part("囗", 13116, 392, -62, 936, 821),
        s.part("丶", 9586, 535, 209, 762, 584),
    )
    p = s.glyph("彡", 17356)[0]
    yield s.finish(
        "𠇊",
        "長い払いの下の二画を離す",
        man(s, 316),
        fit([p], 277, 471, 868, 832),
        s.upright(445, 23, 563),
        s.stroke("㇀", 306, -69, 669, 85),
        s.stroke("㇏", 551, -53, 962, 505),
        s.stroke("㇒", 624, 263, 921, 563),
    )
    yield s.finish(
        "𠇒",
        "人偏に入を二段",
        man(s),
        s.part("入", 10898, 300, 374, 958, 832),
        s.part("入", 10898, 285, -76, 963, 358),
    )
    p = s.glyph("丱", 9578)[1]
    yield s.finish(
        "𠇿",
        "丱の左を縦に止め、下に人",
        fit([p], 539, 382, 889, 842),
        s.upright(354, 369, 827),
        s.upright(127, 426, 757),
        solid(141, 492, 394, 521),
        s.part("人", 9779, 81, -77, 941, 359),
    )
    yield s.finish(
        "𠈎",
        "人偏に折れと縦二段",
        man(s, 294),
        *[
            r
            for y in (478, 2)
            for r in (
                s.bend(321, 855, y, 334 + y),
                s.post(559, y + 32, y + 329),
                solid(326, y + 45, 881, y + 74),
            )
        ],
    )
    p = s.glyph("夫", 14061)[0]
    yield s.finish(
        "𠈖",
        "夫の上に左右の点を分けて置く",
        man(s, 286),
        fit(
            [
                p[:16]
                + [line(524, 543)]
                + shift(p[17:21], -110, -67)
                + [line(524, 572)]
                + p[22:25]
                + [line(455, 572)]
                + [line(180, 572), line(189, 543), line(455, 543)]
                + p[29:]
            ],
            293,
            -79,
            971,
            835,
        ),
        s.part("𠔉", 59491, 314, 550, 515, 807, keep=(1,)),
        s.part("𠔉", 59491, 745, 580, 946, 814, keep=(0,)),
    )
    yield s.finish(
        "𠈧",
        "人偏、上は二つの折れ、下に又",
        man(s),
        *[
            r
            for x in (394, 721)
            for r in (
                s.bend(x + 24, x + 129, 476 if x == 394 else 398, 775, 56),
                s.post(x, 476 if x == 721 else 398, 775, 56, True),
            )
        ],
        solid(566, 491, 755, 520),
        s.part("又", 11858, 343, -80, 953, 371),
    )


def hands(s):
    for k, ch in enumerate("𠈯𠈼"):
        head = (
            [s.part("乊", 9612, 405, 683, 847, 836, keep=(0, 1))]
            if k
            else [s.cross(312, 885, 752), solid(572, 510, 635, 769)]
        )
        yield s.finish(
            ch,
            "下は提のある縦画と払い、右に又",
            man(s, 307),
            *head,
            s.cross(286, 953, 606 if k else 601, 0.71),
            s.part("川", 16653, 305, -78, 574, 619 if k else 473, keep=(0,)),
            s.upright(355, 92, 505 if k else 438),
            s.stroke("㇀", 268, 56, 488, 203),
            s.part("又", 11858, 566, -73, 961, 526 if k else 462),
        )
    p = s.glyph("凥", 11099)
    yield s.finish(
        "𠈽",
        "凥に⺈を添え、右に人",
        s.part("乊", 9612, 70, 533, 285, 840, keep=(0,)),
        s.stroke("㇖", 167, 563, 450, 796),
        fit(
            [
                *p[1:],
                p[0][:7]
                + [
                    line(664, 102),
                    line(538, 43),
                    line(587, -25),
                    line(839, 134),
                    line(831, 150),
                    line(730, 124),
                ]
                + p[0][19:],
            ],
            47,
            -67,
            567,
            625,
        ),
        s.part("人", 9779, 442, -78, 960, 803),
    )
    yield s.finish(
        "𠉔",
        "干の下は左を払い、右を縦画",
        man(s),
        s.cross(358, 924, 759, 0.71),
        s.cross(276, 966, 580, 0.74),
        solid(586, -78, 646, 778),
        s.part("川", 16653, 276, -72, 501, 534, keep=(0,)),
        s.upright(776, -72, 541, 57),
        s.cross(270, 563, 343, 0.57),
        s.cross(666, 963, 343, 0.59),
    )
    p = s.glyph("肉", 32396)
    yield s.finish(
        "𠉦",
        "一の下に肉の二つの人、外は囗",
        man(s, 287),
        s.cross(305, 942, 750),
        s.part("囗", 13116, 344, -56, 922, 649),
        fit([p[1]], 409, 291, 859, 779),
        fit([p[1]], 403, 66, 850, 365),
    )
    yield s.finish(
        "𠋓",
        "人と小の下に、肩が右に長い冊",
        s.part("𠆢", 59434, 44, 534, 962, 844),
        s.part("小", 15709, 117, 402, 881, 641),
        s.part("川", 16653, 56, -77, 285, 319, keep=(0,)),
        s.upright(411, -11, 360),
        s.upright(647, -13, 360),
        s.bend(65, 859, 130, 274, 59),
        solid(193, 145, 887, 174),
        solid(452, 50, 678, 79),
    )
    yield s.finish(
        "𠋗",
        "人偏に左右の幺と工",
        man(s, 283),
        s.part("工", 16667, 310, -16, 946, 812),
        s.part("幺", 16889, 261, 68, 587, 705),
        s.part("幺", 16889, 672, 82, 970, 679),
    )
    a, b, c = s.glyph("⺝", 1371)
    yield s.finish(
        "𠋛",
        "中の縦の右に攴と月",
        man(s, 293),
        s.upright(312, 35, 681, 55),
        s.part("攴", 19896, 392, 313, 960, 839),
        fit([a, b, c], 449, -79, 901, 295),
    )
    yield s.finish(
        "𠋜",
        "言の頭を三画に",
        man(s),
        s.part("言", 37503, 293, -63, 967, 640, keep=(1, 2, 3, 4, 5)),
        s.upright(590, 570, 836),
        s.part("乊", 9612, 328, 663, 535, 814, keep=(0,)),
        s.part("乊", 9612, 724, 664, 934, 810, keep=(1,)),
    )


def centers(s):
    yield s.finish(
        "𠋮",
        "在の下に内",
        man(s),
        s.part("在", 13244, 291, 385, 961, 830),
        s.part("内", 10949, 370, -76, 927, 359),
    )
    a, b, p = s.glyph("赤", 39051)
    d, e = s.glyph("戈", 18525)
    e = e[:4] + [line(435, 566)] + e[9:13] + e[15:]
    p = p[:21] + [line(804, 471), line(804, 500)] + p[25:]
    yield s.finish(
        "𠋰",
        "赤の点を左払いに、右に戈",
        man(s, 276),
        fit([a, b, p], 269, -79, 665, 838),
        fit([e], 568, -78, 979, 835),
        fit([d], 826, 593, 944, 810),
        s.cross(550, 981, 472, 0.57),
    )
    for k, ch in enumerate("𠋾𠌀"):
        head = (
            s.part("王", 26218, 318, 541, 927, 832)
            if not k
            else [
                s.part("乊", 9612, 318, 681, 903, 838, keep=(2,)),
                s.part("乊", 9612, 279, 522, 427, 706, keep=(0,)),
                s.part("丶", 9586, 526, 546, 650, 679),
                s.part("丶", 9586, 742, 528, 928, 720),
            ]
        )
        yield s.finish(
            ch,
            "王に龴と小" if not k else "爫に龴と小",
            man(s, 302),
            *head,
            s.part("矟", 28134, 358, 287, 869, 502, keep=(3,)),
            s.stroke("㇖", 306, 149, 959, 303),
            solid(601, -80, 665, 258),
            s.part("小", 15709, 285, -29, 946, 183, keep=(0, 1)),
        )
    yield s.finish(
        "𠌕",
        "介三つを二段に",
        s.part("介", 9800, 66, 414, 959, 837),
        s.part("介", 9800, 55, -78, 493, 391),
        s.part("介", 9800, 509, -78, 958, 391),
    )
    yield s.finish(
        "𠌚",
        "人偏、縦と短い払い。壬は下の横画を長くし、その下に縦を通す冂",
        man(s, 250),
        s.upright(283, 50, 683, 55),
        s.part("乊", 9612, 354, 480, 517, 840, keep=(0,)),
        ink(s.part("朢", 20704, 419, 414, 969, 817, keep=(4,)), 9, 0),
        s.part("冂", 10946, 434, -78, 895, 374),
        s.cross(372, 968, 132, 0.61),
        solid(632, 146, 691, 344),
    )
    yield s.finish(
        "𠌞",
        "人偏、払いと且の下に友",
        man(s),
        s.part("自", 33151, 352, 432, 883, 830),
        s.cross(265, 971, 431, 0.56),
        s.part("友", 11862, 253, -77, 959, 407),
    )
    yield s.finish(
        "𠌶",
        "人を四つ、短い縦に払い、下に亏",
        s.part("乊", 9612, 85, 693, 866, 841, keep=(2,)),
        solid(469, 355, 531, 761),
        *[
            fit(twins_part(s.glyph), x, y, x + 376, y + 184)
            for x in (104, 573)
            for y in (496, 302)
        ],
        s.part("亏", 9704, 32, -79, 964, 211, keep=(1,)),
        s.cross(121, 908, 243, 0.57),
    )


def sides(s):
    yield s.finish(
        "𠌹",
        "止の下に日、下は步",
        man(s, 303),
        s.part("步", 22576, 256, 499, 961, 836, keep=(3,)),
        s.part("日", 20195, 389, 157, 866, 475),
        s.part("步", 22576, 350, -82, 935, 196, keep=(0, 1, 2)),
    )
    for k, ch in enumerate("𠌺𠍳"):
        top = (
            [s.part("𠆢", 59434, 44, 492, 962, 840), s.cross(381, 622, 565, 0.42)]
            if not k
            else [
                s.cross(114, 879, 714),
                s.cross(42, 951, 571),
                *[s.upright(x, 591, 842) for x in (334, 622)],
            ]
        )
        yield s.finish(
            ch,
            "共の上と二組の人" if k else "人の下に一と二組の人",
            *top,
            *[
                fit(twins_part(s.glyph), x, y, x + 440, y + 211)
                for x in (68, 508)
                for y in ((330, 158) if not k else (327, 147))
            ],
            *[s.upright(x, -79, 155) for x in (245, 681)],
        )
    a = s.glyph("斲", 20089)
    p = a[1]
    p = (
        p[:15]
        + [
            line(40, 48),
            line(48, 18),
            line(567, 18),
            curve((583, 18), (591, 19), (594, 31)),
            line(531, 95),
            line(489, 48),
            line(396, 48),
        ]
        + p[21:50]
        + [line(341, 48), line(267, 48)]
        + p[52:]
    )
    yield s.finish(
        "𠍄", "斲の左を横で受ける", man(s, 306), fit([p, a[2]], 301, -29, 968, 832)
    )
    yield s.finish(
        "𠍛",
        "百の下に冂と女",
        man(s),
        s.part("百", 27573, 343, 370, 964, 831),
        s.part("冂", 10946, 341, -78, 949, 344),
        s.part("女", 14180, 412, 9, 806, 269),
    )
    yield s.finish(
        "𠍝",
        "卜の下に勹と木、底に土",
        man(s),
        [s.upright(555, 587, 841), s.cross(586, 883, 702, 0.65)],
        s.part("勹", 11526, 279, 197, 942, 695),
        s.part("木", 20718, 321, 216, 755, 532),
        s.part("土", 13234, 286, -40, 964, 177),
    )
    yield s.finish(
        "𠍧",
        "人と獣偏、山の中を上へ伸ばし王につなぐ",
        man(s, 264),
        s.part("狄", 25885, 269, -78, 533, 819, keep=(2,)),
        s.part("山", 15875, 561, 382, 942, 822),
        s.part("王", 26218, 533, -41, 965, 349),
    )


def toes(s):
    yield s.finish(
        "𠍩",
        "百に横を一つ足し、下は介",
        man(s),
        s.part("百", 27573, 333, 398, 960, 821),
        s.cross(269, 969, 315, 0.73),
        s.part("介", 9800, 279, -78, 958, 326),
    )
    yield s.finish(
        "𠍮",
        "人偏、二組の人の間を縦に通し土とする",
        man(s, 278),
        *[
            fit(twins_part(s.glyph), x, y, x + 313, y + 269)
            for x in (257, 672)
            for y in (511, 238)
        ],
        s.upright(571, -9, 840),
        s.cross(289, 918, 176, 0.69),
        s.cross(260, 973, -26),
    )
    yield s.finish(
        "𠍸",
        "血の下に短い払いを挟んで三列",
        man(s, 296),
        s.part("血", 36591, 289, 468, 952, 833),
        s.part("川", 16653, 272, -69, 503, 408, keep=(0,)),
        s.part("丶", 9586, 382, 18, 565, 252),
        s.part("彡", 17356, 492, 277, 801, 434, keep=(0,)),
        solid(621, -73, 676, 351),
        s.part("人", 9779, 705, -77, 966, 357),
    )
    p = s.glyph("足", 39197)[1]
    yield s.finish(
        "𠍺",
        "人と罒の下に厶と足の下",
        s.part("𠆢", 59434, 35, 530, 957, 841),
        s.cross(346, 676, 609, 0.49),
        s.part("罒", 31772, 182, 356, 820, 562),
        s.part("厶", 11826, 105, 196, 918, 379),
        fit([p[:17] + [line(467, 484)] + p[32:]], 52, -74, 946, 242),
    )
