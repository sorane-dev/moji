"""Left-falling strokes, folds, paired figures, and turned hooks."""

from .alternates import END, curve, line, remap, shift, start, window
from .first_strokes import twins_part
from .fragments import fit, solid
from .initial_lines import small_cross
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    yield from angled(s)
    yield from edge(s)
    yield from repeats(s)
    yield from corners(s)
    yield from hanging(s)


def flick(s, x, y):
    p = s.glyph("鳥", 46081)[4]
    return shift(p[:2] + [line(464, 722)] + p[37:], x - 433, y - 725)


def angled(s):
    yield s.finish(
        "𠂖",
        "縦画に斜めの二画を交差",
        s.upright(451, -77, 838),
        s.part("乊", 9612, 110, 627, 849, 785, keep=(2,)),
        s.cross(49, 959, 502),
        s.cross(142, 830, 344),
        s.stroke("㇒", 79, 2, 849, 329),
    )
    yield s.finish(
        "𠂜",
        "初画の下を二本の縦と短い横に",
        s.part("乊", 9612, 96, 672, 876, 818, keep=(2,)),
        s.upright(449, -6, 630),
        s.upright(814, -74, 556),
        solid(115, 351, 484, 380),
        solid(60, -10, 834, 19),
    )
    a, b, p = s.glyph("乎", 9617)
    tail = (
        p[:14]
        + [
            curve((451, 101), (380, 12), (168, -62)),
            line(179, -78),
            curve((440, -13), (521, 120), (532, 327)),
        ]
        + p[21:]
    )
    yield s.finish("𠂟", "乎の鉤を左払いに", a, b, tail)
    p = s.glyph("与", 9527)[0]
    fold = (
        [
            start(396, 627),
            curve((356, 491), (282, 309), (224, 193)),
            line(294, 175),
            line(326, 246),
        ]
        + shift(p[4:5], 0, -189)
        + [curve((669, 137), (638, 50), (600, 19))]
        + p[10:16]
        + [curve((691, 27), (730, 148), (750, 237))]
        + shift(p[23:26], 0, -189)
        + [line(338, 274), line(459, 589), line(500, 606), END]
    )
    yield s.finish(
        "𠂠",
        "与の折れを斜めに、上に乊",
        s.part("乊", 9612, 99, 504, 840, 829, keep=(0, 2)),
        s.part("乊", 9612, 154, 475, 316, 671, keep=(1,)),
        s.cross(49, 938, 416),
        fold,
    )
    a = s.glyph("斤", 20069)[0]
    p = a[:7] + a[18:]
    yield s.finish(
        "𠂣",
        "斤の左払いの両側に縦画と二段",
        fit([p], 138, -78, 871, 840),
        s.upright(117, 161, 681),
        s.bend(311, 774, 316, 615),
        solid(308, 477, 797, 506),
        solid(308, 342, 799, 372),
        s.part("𠃌", 59422, 142, -71, 894, 274),
    )
    p = s.glyph("冊", 10955)[1]
    shell = (
        [start(149, 754)]
        + p[3:6]
        + [line(213, 724), line(792, 724)]
        + p[18:25]
        + p[31:37]
        + [END]
    )
    yield s.finish(
        "𠂥",
        "冊の横画は外へ出さず、上に短い払い",
        fit([shell], 115, -78, 914, 713),
        s.post(340, -55, 662),
        s.post(565, -55, 662),
        solid(144, 340, 834, 370),
        flick(s, 421, 665),
    )
    yield s.finish(
        "𠂧",
        "儿の頭に短い払い、右の中に云の下",
        s.part("乊", 9612, 62, 712, 530, 841, keep=(2,)),
        s.part("川", 16653, 39, -76, 241, 668, keep=(0,)),
        s.part("乚", 9634, 317, -49, 951, 662),
        s.part("云", 9707, 433, 144, 889, 715, keep=(1,)),
    )
    p = s.glyph("冂", 10946)[0]
    p = (
        p[:1]
        + [
            line(113, 419),
            curve((113, 244), (94, 87), (-19, -53)),
            line(-2, -75),
            curve((124, 46), (179, 218), (179, 419)),
        ]
        + p[4:]
    )
    yield s.finish(
        "𠂨",
        "左端は払い、横画を左右に出す",
        fit([p], 45, -79, 887, 710),
        s.post(374, -68, 661),
        s.post(594, -68, 661),
        s.cross(38, 974, 366),
        flick(s, 425, 661),
    )


def edge(s):
    a = s.glyph("斤", 20069)[0]
    r = s.glyph("丮", 9574)[0]
    yield s.finish(
        "𠂮",
        "斤の中を口と折れに",
        a[:7]
        + [line(268, 570), line(917, 570)]
        + shift(a[14:17], 0, 125)
        + [line(268, 600)]
        + a[18:],
        s.upright(347, 73, 479),
        solid(389, 127, 893, 156),
        solid(538, 145, 598, 585),
        fit([r], 555, -65, 971, 469),
    )
    yield s.finish(
        "𠂯",
        "払いの下に土と三本の縦画",
        s.part("乊", 9612, 102, 694, 905, 845, keep=(2,)),
        s.upright(460, -80, 748),
        s.upright(224, 322, 647),
        s.upright(715, 323, 651),
        s.cross(99, 919, 478),
        s.cross(41, 949, 307),
        s.cross(42, 941, 118),
    )
    yield s.finish(
        "𠂳",
        "凶の下は二つの払いと縦画",
        s.part("凶", 11119, 111, 416, 901, 840),
        s.part("糸", 30661, 59, -80, 945, 435, keep=(2, 3)),
    )
    yield s.finish(
        "𠂵",
        "川の中に四横",
        s.part("川", 16653, 36, -79, 929, 832, keep=(0, 2)),
        s.upright(478, 551, 827),
        s.upright(478, -71, 501),
        *[s.cross(275, 790, y, 0.62) for y in (127, 315, 534, 678)],
    )
    p = s.glyph("鳥", 46081)
    u = p[4]
    yield s.finish(
        "𠂶",
        "鳥の下に上がる一画と左払い",
        u,
        [window(267, 488, 707, 693)],
        s.stroke("㇀", 59, 9, 490, 184),
        s.stroke("㇒", 391, -73, 711, 168),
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
        p,
        lambda x, y: (
            x - 74 if 165 < x <= 330 else x + 14 if 700 < x < 903 else x,
            y - 93 if y >= 720 else y,
        ),
    )
    yield s.finish(
        "𠂸",
        "几の上に短い払い、内側を土と廾に",
        p,
        flick(s, 412, 654),
        s.upright(450, 354, 598, 57),
        s.cross(292, 679, 451, 0.63),
        s.cross(266, 711, 331, 0.64),
        s.part("卄", 11664, 248, -75, 738, 298),
    )


def repeats(s):
    for v, c in enumerate("𠂹𠂿"):
        marks = [
            fit(twins_part(s.glyph), x, y, x + 333, y + (271 if not v else 232))
            for x in (97, 576)
            for y in ((349, 32) if not v else (422, 197))
        ]
        top = s.part("乊", 9612, 136, 678 if not v else 723, 858, 835, keep=(2,))
        center = (
            [solid(464, -66, 531, 742)]
            if not v
            else [s.part("亅", 9693, 311, -80, 533, 753), s.cross(56, 942, 123)]
        )
        yield s.finish(
            c,
            "短い払い、四つの人に" + ("一と鉤" if v else "縦画"),
            top,
            *center,
            *marks,
        )
    p = s.glyph("川", 16653)[0]
    left = remap(p, lambda x, y: (x + 137, y + 18))
    bars = [
        s.post(143, 347, 665, 60, True),
        solid(168, 635, 334, 664),
        solid(171, 414, 343, 444),
        s.post(87, 42, 289, 60, True),
        solid(105, 259, 329, 288),
        solid(106, 105, 306, 135),
    ]
    yield s.finish(
        "𠂼",
        "中の二縦の左右に二段ずつの折れ",
        left,
        s.upright(537, -75, 839),
        *bars,
        s.bend(576, 770, 362, 679, 56),
        solid(559, 406, 797, 435),
        s.bend(566, 831, 41, 285, 57),
        solid(551, 85, 871, 114),
    )
    a = s.glyph("派", 23307)[3]
    b = s.glyph("脈", 32655)[3]
    a = (
        [start(816, 490), curve((764, 407), (700, 341), (604, 283))]
        + a[23:24]
        + a[3:23]
        + [
            line(604, 270),
            curve((706, 198), (775, 119), (819, 24)),
            curve((888, -16), (908, 113), (630, 273)),
            curve((725, 319), (799, 372), (863, 429)),
            curve((882, 422), (894, 425), (898, 433)),
            END,
        ]
    )
    yield s.finish(
        "𠃄",
        "左の点と右の払いを縦画から分ける",
        fit([a], 32, -79, 473, 833),
        fit([b], 479, -75, 964, 828),
    )


def corners(s):
    a = s.glyph("乞", 9639)[0]
    p = s.glyph("乙", 9633)[0]
    yield s.finish(
        "𠃉",
        "乞の上画と乙を接続",
        a[:4]
        + [line(678, 648), curve((278, 318), (98, 216), (116, 97))]
        + p[4:14]
        + [curve((155, 187), (351, 317), (760, 627))]
        + shift(p[15:18], 0, -64)
        + [line(308, 677)]
        + a[9:],
    )
    p = s.glyph("丩", 9568)[0]

    left = p[:4] + [line(601, 263)] + p[11:]
    yield s.finish(
        "𠃏",
        "丩の右を乚に",
        fit([left], 72, 101, 521, 782),
        s.part("乚", 9634, 472, -44, 948, 837),
    )
    yield s.finish(
        "𠃒",
        "乚の末端を丸め、二つの縦に一を通す",
        s.stroke("㇄", 213, -58, 913, 834),
        s.upright(651, 119, 831),
        s.cross(55, 963, 524),
    )
    yield s.finish(
        "𠃕",
        "川の中に斜めの丩",
        s.part("川", 16653, 43, -78, 232, 839, keep=(0,)),
        s.stroke("㇓", 312, -75, 680, 846),
        s.stroke("㇀", 220, 219, 585, 391),
        remap(
            s.stroke("㇑"),
            lambda x, y: (x - 195 + round(y * 0.119), round(y * 0.55) + 306),
        ),
        remap(
            s.glyph("乚", 9634)[0],
            lambda x, y: (
                x + 509
                if x <= 350
                else x + 108
                if x > 720
                else round(824 + 0.118 * (x - 378)),
                y - 27 if y < 333 else y + 40,
            ),
        ),
    )
    ring = s.glyph("・", 1651)
    yield s.finish(
        "𠃠",
        "右端を折り二点を置く",
        s.bend(158, 720, -70, 751),
        s.cross(45, 944, 375),
        solid(162, 1, 758, 30),
        *[fit(ring, x, y, x + 107, y + 107) for x, y in [(392, 522), (392, 139)]],
    )
    yield s.finish(
        "𠃥",
        "丮の中に未",
        s.part("丮", 9574, 126, -77, 972, 835, keep=(0,)),
        s.cross(99, 635, 449, 0.73),
        s.cross(41, 688, 284, 0.77),
        s.upright(326, -74, 670),
        s.part("小", 15709, 51, 18, 667, 249, keep=(0, 1)),
    )
    p, *r = s.glyph("車", 39684)
    frame = p[:6] + [line(463, 128), line(530, 128)] + p[19:]
    yield s.finish(
        "𠃫",
        "車の下を横折れに",
        fit([frame, *r], 56, 175, 953, 844),
        s.part("𠃌", 59422, 81, -80, 913, 219),
    )


def hanging(s):
    a, b, p, c, d = s.glyph("用", 26943)
    p = [
        *p[:1],
        line(168, -77),
        line(182, -77),
        curve((208, -77), (234, -59), (234, -52)),
        line(234, 263),
    ] + p[5:]
    t = s.glyph("个", 9570)[0]
    t = t[:5] + [line(483, 820)] + t[7:]
    yield s.finish(
        "𠃰",
        "个の上を二つの払いに、用の左を縦に",
        s.stroke("㇀", 46, 539, 374, 645),
        s.part("乊", 9612, 102, 580, 311, 834, keep=(0,)),
        fit([t], 43, 400, 958, 814),
        fit([p, window(234, 293, 472, 503), b, c, d], 177, -79, 831, 438),
    )
    yield s.finish(
        "𠃼",
        "上の口に交差する二画、中央の二縦を横で貫く",
        s.part("口", 11898, 157, 423, 845, 721),
        flick(s, 384, 669),
        fit([small_cross(s)], 261, 501, 728, 639),
        s.upright(300, 158, 402),
        s.upright(677, 154, 401),
        solid(348, 185, 697, 214),
        s.cross(43, 951, 299),
        remap(
            s.glyph("乚", 9634)[0],
            lambda x, y: (
                x - 59 if x < 350 else x + 59,
                y - 662 if y > 700 else y // 2 + 9 if y >= 185 else y - 26,
            ),
        ),
    )
    yield s.finish(
        "𠃾",
        "冂の中に交差を四組、中央は下で右へ",
        s.part("冂", 10946, 74, 52, 890, 746),
        s.part("乚", 9634, 439, -57, 956, 841),
        *[
            fit([small_cross(s)], x, y, x + 247, y + 188)
            for x in (161, 542)
            for y in (424, 197)
        ],
    )
    for v, ch in enumerate("𠄇𠄉"):
        a, b, c, d, e, p = s.glyph("乳", 9665)
        inner = (
            s.part("重", 41264, 503, 74, 863, 809)
            if v
            else s.part("各", 11939, 510, 83, 934, 803)
        )
        body = fit([a, b, d, e, p], 34, -77, 382, 831)
        yield s.finish(
            ch,
            "乳の右に" + ("重" if v else "各"),
            body,
            remap(
                c,
                lambda x, y: (
                    x - 212 if x < 730 else x + 4 if x > 871 else x - 50,
                    y - 6 if y < 300 else y + 7,
                ),
            ),
            inner,
        )
    for v, c in enumerate("𠄊𠄋"):
        lid = [
            s.cross(29, 507, 730, 0.59),
            solid(261, 428, 315, 750) if v else s.upright(261, 445, 837, 54),
        ]
        if v:
            lid.append(s.cross(35, 504, 405, 0.57))
        yield s.finish(
            c,
            "丂の上に三つの日と" + ("工" if v else "十") + "、右に乞",
            s.part("乞", 9639, 525, -76, 975, 831),
            *lid,
            *[s.part("日", 20195, x, 453, x + 188, 702) for x in (43, 337)],
            s.part("日", 20195, 99, 162, 464, 388),
            fit([s.glyph("丂", 9513)[0]], 37, -76, 516, 154, keep=False),
        )
    p = s.glyph("丩", 9568)[0]
    h = s.glyph("亅", 9693)[0]
    yield s.finish("𠄍", "丩の末端を鉤に", p[:4] + shift(h[1:8], 127, 0) + p[7:])
    p = s.glyph("了", 9694)[0]
    yield s.finish("𠄏", "了の鉤を上へ", remap(p, lambda x, y: (1000 - x, 730 - y)))
    p = s.glyph("丩", 9568)[0]
    yield s.finish(
        "𠄑",
        "丩の右を下で曲げ中に縦画",
        fit([p[:4] + [line(601, 263)] + p[11:]], 38, 135, 442, 767),
        s.part("乚", 9634, 399, -56, 959, 834),
        s.upright(686, 188, 755),
        s.part("丶", 9586, 489, 103, 823, 321),
    )
    yield s.finish(
        "𠄒",
        "才に短い左払いを頂く",
        s.part("乊", 9612, 97, 646, 872, 830, keep=(2,)),
        s.upright(455, -76, 719),
        s.cross(47, 941, 435),
        s.stroke("㇒", 63, 36, 526, 458),
    )
