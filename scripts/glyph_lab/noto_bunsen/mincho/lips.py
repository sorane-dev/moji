"""Mouth forms in compounds, crooks, and repeated enclosures."""

from .alternates import curve, line, remap
from .bends import flick
from .crossed_hands import mu
from .effort import horn
from .first_strokes import twins_part
from .fragments import fit, solid
from .mouths import low, mouth
from .roots import tail
from .singles import Drawing, ink
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from lined(s)
    yield from walls(s)
    yield from twin(s)
    yield from last(s)


def lip(s, r=311):
    return mouth(s, 57, 68, r, 748)


def drop(s, x, y, r, t):
    return ink(s.part("丶", 9586, x, y, r, t), 7, 6)


def wide(s):
    p = s.glyph("𠄎", 59429)[0]
    return (
        p[:8]
        + [curve((531, 619), (353, 477), (187, 356)), line(249, 303), line(414, 445)]
        + p[11:]
    )


def first(s):
    yield s.finish(
        "𠱱",
        "左に口、右は匆の下に一",
        lip(s, 296),
        s.part("勿", 11533, 290, 45, 921, 843),
        s.stroke("㇏", 446, 127, 959, 652),
        s.cross(46, 946, -23),
    )
    yield s.finish(
        "𠲑",
        "半の左下を払い、右は口に二段の折れ",
        s.part("川", 16653, 39, -77, 326, 839, keep=(0,)),
        s.cross(88, 458, 401, 0.59),
        s.cross(47, 498, 216, 0.64),
        ink(s.stroke("㇒", 44, 493, 177, 762), 9, 4),
        drop(s, 345, 503, 467, 747),
        mouth(s, 516, 420, 926, 800),
        fit([wide(s)], 453, -76, 971, 395),
    )
    yield s.finish(
        "𠲙",
        "口の右に尸の下の九、左下に点",
        lip(s, 294),
        s.part("尸", 15778, 270, -76, 932, 825),
        s.part("九", 9638, 405, -72, 962, 491),
        drop(s, 461, 108, 545, 275),
    )
    yield s.finish(
        "𠲲",
        "文の右払いに三つの払いを交差",
        lip(s, 276),
        s.part("文", 20020, 301, -41, 943, 839),
        *[
            ink(s.stroke("㇒", x, y, x + 201, y + 276), 4, 3)
            for x, y in [(560, 27), (642, -21), (722, -66)]
        ],
    )
    yield s.finish(
        "𠳆",
        "栽の左を二横と一縦、下を口",
        s.part("栽", 21119, keep=(0,)),
        remap(
            s.glyph("栽", 21119)[2], lambda x, y: (x, y - 75 if 650 < y < 761 else y)
        ),
        s.part("乊", 9612, 72, 706, 523, 801, keep=(2,)),
        mouth(s, 96, 13, 492, 400),
    )
    yield s.finish(
        "𠳯",
        "二つの号を左右に並べ、縦線を上の口から斜めに下ろす",
        *[
            p
            for x in (43, 512)
            for p in (
                mouth(s, x + 45, 500, x + 449, 799),
                s.part("号", 11923, x, -73, x + 450, 464, keep=(2,)),
                remap(
                    solid(x + 101, 348, x + 161, 566),
                    lambda a, b: (a + round((b - 377) * 0.29), b),
                ),
            )
        ],
    )
    yield s.finish(
        "𠴃",
        "大の縦の左右に二つの厶",
        lip(s, 285),
        remap(
            s.part("大", 14054, 305, -77, 967, 488)[0],
            lambda x, y: (x, y + 345 if y > 382 else y),
        ),
        *[ink(mu(s, x, 358, x + 208, 771), 9, 5) for x in (336, 730)],
    )
    yield s.finish(
        "𠴯",
        "口の右に壬。内側に人を二つ、下の横画を長くする",
        lip(s, 294),
        s.part("乊", 9612, 325, 696, 931, 839, keep=(2,)),
        solid(590, 7, 653, 748),
        s.cross(347, 917, 574, 0.62),
        s.cross(302, 974, -1, 0.65),
        *[ink(fit(twins_part(s.glyph), x, 84, x + 219, 487), 6, 4) for x in (332, 717)],
    )


def lined(s):
    yield s.finish(
        "𠴿",
        "口と囲を払いでつなぐ",
        mouth(s, 170, 442, 830, 815),
        s.part("囗", 13116, 97, -76, 925, 371),
        *[s.upright(x, 54, 262, 55) for x in (363, 594)],
        *[s.cross(230, 795, y, 0.48) for y in (100, 190)],
        fit([flick(s, 411, 325)], 354, 308, 530, 506),
    )
    yield s.finish(
        "𠵓",
        "中央の縦に上下二つの口、それぞれ中に点",
        mouth(s, 153, 383, 852, 708),
        mouth(s, 102, 51, 903, 361),
        s.upright(467, 636, 837),
        solid(467, 318, 529, 445),
        solid(467, -76, 529, 112),
        *[s.part("●", 1268, 454, y, 540, y + 86) for y in (158, 481)],
    )
    yield s.finish(
        "𠵢",
        "口の右、赤の上の縦を二本に",
        lip(s, 281),
        s.upright(472, 459, 824, 58),
        s.upright(674, 459, 835, 58),
        s.cross(346, 913, 611, 0.63),
        s.cross(302, 963, 436, 0.67),
        ink(s.stroke("㇒", 286, 39, 443, 367), 7, 5),
        drop(s, 820, 49, 931, 351),
        s.part("川", 16653, 344, -71, 580, 404, keep=(0,)),
        s.part("亅", 9693, 552, -76, 761, 403),
    )
    yield s.finish(
        "𠶩",
        "口の右を尸で覆い、中は氏に点",
        lip(s, 289),
        s.part("尸", 15778, 266, -76, 928, 833),
        s.part("氏", 22867, 399, -77, 960, 420),
        drop(s, 786, 249, 894, 331),
    )
    yield s.finish(
        "𠶬",
        "口を二つ、その下を横三本と縦二本",
        s.part("吅", 11940, 104, 469, 911, 786),
        *[
            s.cross(x, r, y, 0.69)
            for x, r, y in [(62, 930, 391), (125, 894, 202), (47, 969, 7)]
        ],
        *[solid(x, 18, x + 60, 413) for x in (363, 581)],
    )
    yield s.finish(
        "𠶭",
        "口の右、日を横と縦で貫き、下は女",
        lip(s, 292),
        mouth(s, 401, 346, 867, 782),
        solid(592, 319, 654, 841),
        s.cross(309, 961, 553, 0.62),
        s.part("女", 14180, 323, -76, 965, 299),
    )
    yield s.finish(
        "𠶰",
        "周の上を斜めの折れと点。中は縦画が下の横画を貫く",
        s.part("周", 61737, 42, -76, 932, 609, variant=0),
        s.part("⺈", 1362, 37, 543, 716, 839),
        drop(s, 346, 555, 530, 668),
    )
    yield s.finish(
        "𠶵",
        "口と勿を二縦の中に置き、下に一と八",
        mouth(s, 298, 591, 727, 831),
        fit(
            [s.glyph("勿", 11533)[0][:4] + s.glyph("勿", 11533)[0][8:]],
            269,
            182,
            724,
            580,
        ),
        *[s.upright(x, 148, 751, 61) for x in (153, 791)],
        *tail(s, 133),
    )


def walls(s):
    yield s.finish(
        "𠷄",
        "縦と厂を組んで缶を収める",
        lip(s, 288),
        s.part("厂", 11750, 278, -78, 966, 741),
        s.upright(599, 650, 842),
        s.part("缶", 31707, 436, -64, 960, 599),
    )
    yield s.finish(
        "𠷍",
        "傾けた日と水、左下を囲う",
        lip(s, 288),
        [
            remap(p, lambda x, y: (x + round((y - 687) * 0.18), y))
            for p in s.part("日", 20195, 496, 464, 884, 847)
        ],
        s.stroke("㇄", 351, -58, 933, 483),
        s.part("水", 22927, 489, 25, 964, 476, keep=(0,)),
        drop(s, 462, 284, 568, 397),
        s.stroke("㇀", 443, 108, 656, 262),
        s.cross(373, 961, 446, 0.65),
    )
    yield s.finish(
        "𠷎",
        "互い違いの枠の下に口を収める",
        s.bend(71, 807, 464, 773),
        s.cross(155, 743, 653, 0.45),
        solid(472, 571, 534, 674),
        s.cross(147, 733, 556, 0.48),
        s.post(123, 263, 499, 61, True),
        solid(151, 468, 841, 495),
        solid(470, 326, 531, 486),
        *[s.cross(240, 785, y, 0.4) for y in (326, 391)],
        s.part("𠃌", 59422, 161, -74, 963, 286),
        mouth(s, 147, -51, 622, 195),
    )
    yield s.finish(
        "𠷏",
        "丸の右下を長くし、右上に咼",
        s.part("川", 16653, 40, -76, 253, 831, keep=(0,)),
        fit(
            [remap(s.stroke("㇈"), lambda x, y: (x if x <= 680 else x + 566, y))],
            61,
            -56,
            964,
            671,
        ),
        s.part("咼", 12209, 476, 54, 895, 822),
        drop(s, 178, 261, 285, 401),
    )
    yield s.finish(
        "𠷗",
        "上を交差させた彦の内に口",
        s.part("產", 26934, keep=(0, 2)),
        *[
            ink(s.part("乊", 9612, 248, y, r, y + 84, keep=(2,)), 2, 1)
            for y, r in [(347, 770), (258, 836), (157, 931)]
        ],
        mouth(s, 251, -71, 874, 142),
    )
    yield s.finish(
        "𠷛",
        "口と横の下に凶、下に二本の縦と又",
        mouth(s, 252, 627, 755, 804),
        s.cross(74, 959, 574, 0.56),
        s.part("凶", 11119, 176, 334, 820, 605),
        *low(s),
    )
    p = s.glyph("朿", 20750)[0]
    yield s.finish(
        "𠷽",
        "朿の縦を伸ばし、左右に口",
        remap(
            p,
            lambda x, y: (
                x,
                y if y > 779 else y - 191 if y > 505 else round((y + 78) * 0.694) - 78,
            ),
        ),
        *[mouth(s, x, 570, x + 286, 797) for x in (94, 621)],
    )
    yield s.finish(
        "𠸱",
        "示の上に二つの口と中央の縦",
        *[mouth(s, x, 440, x + 280, 792) for x in (97, 600)],
        s.upright(465, 352, 839),
        s.part("示", 28686, 47, -81, 951, 383),
    )


def twin(s):
    yield s.finish(
        "𠸴",
        "戎の中は工に二つの払い",
        lip(s, 293),
        s.part("戎", 18534, 304, -75, 964, 835, keep=(0, 1)),
        s.cross(383, 622, 439, 0.5),
        solid(482, 264, 536, 456),
        s.cross(358, 668, 240, 0.5),
        s.stroke("㇒", 263, -65, 479, 194),
        drop(s, 538, 38, 639, 203),
    )
    yield s.finish(
        "𠸶",
        "哭の下に亡を置く",
        s.part("哭", 12273, 42, 202, 962, 832),
        s.part("亡", 9732, 164, -53, 825, 275),
    )
    yield s.finish(
        "𠹓",
        "口の右に戸を置き、初画は払い。中は缶",
        lip(s, 280),
        s.part("尸", 15778, 274, -79, 940, 708),
        s.part("乊", 9612, 369, 659, 898, 840, keep=(2,)),
        s.part("缶", 31707, 425, -78, 952, 350),
    )
    yield s.finish(
        "𠹟",
        "寒の上部と口",
        s.part("寒", 15582, 43, 96, 963, 836, keep=(2, 3, 4, 5)),
        mouth(s, 293, -72, 718, 190),
    )
    yield s.finish(
        "𠹧",
        "立の下を冂で囲い、中央に大と口",
        s.part("立", 29488, 51, 556, 951, 840),
        box(s, 151, -75, 932, 483),
        remap(
            s.part("大", 14054, 245, 138, 765, 448)[0],
            lambda x, y: (min(x, 528) if y > 390 else x, y),
        ),
        solid(474, 283, 538, 570),
        mouth(s, 349, -11, 674, 135),
    )
    yield s.finish(
        "𠹨",
        "左を角の上半と口、右は乍",
        horn(s, 23, 551, 436, 835),
        s.part("尸", 15778, 51, -73, 473, 633),
        mouth(s, 175, -66, 474, 284),
        s.part("乍", 9616, 478, -78, 970, 837),
    )
    yield s.finish(
        "𠻌",
        "左右の吕の間に縦を置いて右下へ曲げる",
        *[mouth(s, x, y, x + 272, y + 305) for x in (67, 584) for y in (44, 477)],
        s.part("乚", 9634, 426, -57, 956, 839),
    )
    yield s.finish(
        "𠻏",
        "左に口、戴の左下に縦二本と払い",
        lip(s, 263),
        s.part("栽", 21119, 277, -77, 965, 832, keep=(0, 2)),
        s.part("亅", 9693, 378, -77, 555, 463),
        s.part("川", 16653, 258, -77, 425, 462, keep=(0,)),
        drop(s, 569, 102, 672, 422),
    )


def last(s):
    yield s.finish(
        "𠼜",
        "口の右、山の下を囲って从と一",
        lip(s),
        s.part("山", 15875, 368, 530, 957, 839),
        s.part("囗", 13116, 328, -71, 953, 498),
        *[
            ink(fit(twins_part(s.glyph), x, 130, x + 187, 389), 6, 2)
            for x in (433, 650)
        ],
        s.cross(441, 843, 70, 0.51),
    )
    yield s.finish(
        "𠼣",
        "口の右に双と酉",
        lip(s, 284),
        s.part("双", 11863, 298, 526, 971, 837),
        s.part("酉", 40961, 295, -78, 954, 513),
    )
    yield s.finish(
        "𠾂",
        "來の下に一と回",
        s.part("麥", 46829, 42, 335, 962, 841, keep=(1, 2)),
        s.cross(257, 751, 264, 0.52),
        s.part("回", 13126, 176, -77, 842, 201),
    )
