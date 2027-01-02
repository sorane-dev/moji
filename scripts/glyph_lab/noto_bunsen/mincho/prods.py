"""Hands under dense crowns, supports, and taps."""

from .alternates import END, curve, line, shift, start
from .brine import salt_boxes
from .clapping import twin
from .fragments import fit, solid
from .initial_lines import small_cross
from .lips import drop
from .mansions import house, tiger
from .mouths import mouth
from .palms import hand, robe, shutter
from .partners import people
from .pits import pit
from .pulses import heart
from .rails import folded
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .squares import box
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from shelters(s)
    yield from braced(s)
    yield from stems(s)
    yield from sticks(s)
    yield from sweeps(s)
    yield from hooks(s)
    yield from lower(s)
    yield from trees(s)
    yield from squares(s)


def knock(s, x=469):
    return s.part("救", 19937, x, -77, 972, 839, keep=(4, 5))


def tap(s, x=493):
    return s.part("敲", 19982, x, -76, 973, 837, keep=(1, 7))


def support(s, x=434):
    return s.part("枝", 20882, x, -78, 968, 839, keep=(1, 2))


def child(s, x, y, r, t):
    return s.part("屮", 15869, x, y, r, t)


def arrive(s):
    p = s.part("達", 40476, 622, 32, 975, 433, keep=(2,))[0]
    p[58] = curve((706, 284), (712, 272), (717, 254))
    p[59] = curve((738, 241), (773, 277), p[59][1][-1])
    return p


def shelters(s):
    yield s.finish(
        "𢺂",
        "扌に虍と二点しんにょうの達",
        ink(hand(s, 274), 4, 0),
        *tiger(s, 252, 968, 837, 452),
        ink(s.part("辶", 40053, 434, -74, 968, 429), 7, 3),
        ink(arrive(s), 3, 1),
    )
    yield s.finish(
        "𢺌",
        "扌に大、二つの甘、林",
        hand(s, 286),
        s.part("大", 14054, 276, 563, 973, 843),
        *[
            z
            for x in (308, 639)
            for z in (*twin(s, x, 332, x + 309, 548), solid(x + 79, 349, x + 222, 376))
        ],
        s.part("林", 20875, 285, -77, 971, 315),
    )
    yield s.finish(
        "𢺦",
        "扌と宀、屮の間に夕と人",
        hand(s, 251),
        s.part("宀", 15418, 286, 597, 972, 839),
        *[child(s, x, b, x + 190, b + 256) for x in (287, 743) for b in (334, -47)],
        ink(s.part("夕", 14028, 439, 219, 725, 478), 4, 4),
        *[people(s, 489, b, 718, b + 135) for b in (68, -79)],
    )


def braced(s):
    yield s.finish(
        "𢺫",
        "扌に日と月を重ね、永を並べ下は定",
        hand(s, 279),
        s.part("日", 20195, 363, 625, 612, 827),
        s.part("肙", 32426, 334, 370, 616, 607, keep=(0, 1, 2)),
        s.part("永", 22931, 630, 374, 983, 841),
        s.part("定", 15474, 288, -78, 971, 371),
    )
    yield s.finish(
        "𢺬",
        "手偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        hand(s, 310),
        *salt_boxes(s, 370, 951, 424, 837),
    )
    yield s.finish(
        "𢺱",
        "扌に二つの目、冖と林、火の点",
        hand(s, 278),
        *[s.part("目", 27746, x, 546, x + 269, 815) for x in (372, 686)],
        veil(s, 303, 387, 978, 536),
        s.part("林", 20875, 273, 103, 977, 439),
        s.part("灬", 24714, 315, -74, 957, 98),
    )


def stems(s):
    yield s.finish(
        "𢻄",
        "戶の下に儿の払いと提、右は支",
        shutter(s, 41, -76, 508, 832),
        s.part("川", 16653, 146, -67, 331, 372, keep=(0,)),
        s.post(367, 43, 344, 55, True),
        s.stroke("㇀", 311, -19, 574, 127),
        support(s, 478),
    )
    yield s.finish(
        "𢻘",
        "广と圭、右に支",
        fit(house(s), 46, -77, 573, 837),
        s.part("圭", 13250, 159, -23, 526, 635),
        support(s, 521),
    )
    yield s.finish(
        "𢻛",
        "卜の下に心を囲み支を据える",
        s.upright(429, 606, 836),
        s.cross(457, 877, 719, 0.56),
        mouth(s, 169, 378, 859, 689),
        heart(s, 554, 238, 773, 458),
        ink(s.stroke("㇒", 254, 463, 697, 610), 5, 5),
        s.part("支", 19889, 53, -75, 961, 386),
    )
    yield s.finish(
        "𢻞",
        "白と兀の下に土、右に支",
        s.part("白", 27572, 101, 481, 487, 834),
        s.part("兀", 10840, 60, 197, 492, 465),
        s.part("坡", 13322, 54, -69, 493, 178, keep=(3,)),
        support(s, 482),
    )


def sticks(s):
    yield s.finish(
        "𢻣",
        "日、工、口、十の右に支",
        s.part("日", 20195, 112, 608, 503, 825),
        s.part("工", 16667, 66, 386, 527, 589),
        mouth(s, 106, 130, 519, 354),
        s.cross(52, 553, 52, 0.44),
        solid(252, -79, 315, 176),
        support(s, 495),
    )
    yield s.finish(
        "𢻦",
        "林と冂に夕、右は支",
        s.part("林", 20875, 36, 469, 544, 841),
        box(s, 119, -74, 518, 445),
        ink(s.part("夕", 14028, 196, 70, 401, 359), 6, 6),
        support(s, 497),
    )
    yield s.finish(
        "𢻲",
        "亾の縦曲げ、右は攴",
        s.stroke("㇄", 87, -25, 490, 813),
        s.part("川", 16653, 181, 76, 360, 790, keep=(0,)),
        drop(s, 331, 151, 487, 533),
        tap(s, 458),
    )
    yield s.finish(
        "𢻽",
        "一と幺の右に攴",
        s.cross(44, 485, 741, 0.58),
        ink(s.stroke("㇒", 184, 439, 343, 766), 7, 5),
        drop(s, 48, 352, 269, 527),
        ink(s.stroke("㇒", 107, 46, 470, 539), 7, 6),
        ink(s.stroke("㇀", 37, -4, 437, 123), 5, 5),
        drop(s, 349, -10, 499, 247),
        tap(s, 485),
    )


def bent(s):
    p = s.part("乙", 9633, 68, -65, 944, 396)[0]
    p[2] = line(360, 346)
    p[3] = curve((188, 196), (68, 85), (86, 14))
    p[14] = curve((150, 78), (274, 214), (440, 341))
    p[15:18] = shift(p[15:18], -316, 0)
    return p


def cloth(s):
    p = s.part("巾", 16701, 95, 220, 531, 662)[0]
    return p[:23] + p[26:]


def sweeps(s):
    yield s.finish(
        "𢼁",
        "上と乙、右の空きに攵",
        s.part("上", 9523, 81, 450, 487, 837),
        bent(s),
        fit(knock(s), 439, 92, 962, 845),
    )
    yield s.finish(
        "𢼋",
        "巾の左を払い、右に攵",
        cap(s, 42, 534, 790),
        cloth(s),
        s.upright(270, -77, 834),
        ink(s.stroke("㇒", 47, -20, 309, 349), 6, 5),
        knock(s, 447),
    )
    yield s.finish(
        "𢼘",
        "井の上を閉じ、中央に長い縦画を立てる",
        *twin(s, 64, 412, 529, 827),
        s.cross(51, 544, 399, 0.55),
        solid(259, -75, 322, 412),
        knock(s, 487),
    )
    yield s.finish(
        "𢼙",
        "兄の脚の間に攵",
        mouth(s, 104, 378, 501, 813),
        s.part("川", 16653, 35, -64, 259, 462, keep=(0,)),
        wrap(s, 280, 466),
        fit(knock(s), 469, 74, 956, 840),
    )


def hooks(s):
    yield s.finish(
        "𢼠",
        "八と儿、提を入れ攵を囲う",
        s.part("㒵", 2638, 78, 531, 503, 814, keep=(0, 1)),
        s.part("川", 16653, 67, -68, 373, 611, keep=(0,)),
        s.stroke("㇀", 73, 193, 417, 347),
        s.upright(158, 231, 565, 54),
        wrap(s, 377, 342),
        fit(knock(s), 468, 104, 959, 833),
    )
    yield s.finish(
        "𢼱",
        "冂に二人と攴",
        box(s, 93, -73, 494, 815),
        *[people(s, 167, y, 382, y + 258) for y in (363, 106)],
        tap(s, 474),
    )
    yield s.finish(
        "𢽆",
        "凵に縦と二点、下に戸の脚と提を置き攵を添える",
        pit(s, 88, 510, 764, 478),
        solid(253, 513, 309, 838),
        drop(s, 161, 549, 226, 708),
        ink(s.stroke("㇒", 334, 563, 396, 715), 8, 6),
        perched(s),
        s.stroke("㇀", 296, -7, 596, 147),
        knock(s, 477),
    )
    yield s.finish(
        "𢽇",
        "匚に二点と大、右は攵",
        s.part("匚", 11577, 78, -74, 487, 810),
        drop(s, 200, 478, 289, 637),
        ink(s.stroke("㇒", 389, 538, 489, 672), 6, 5),
        ink(s.part("大", 14054, 158, 89, 483, 660), 6, 5),
        knock(s, 490),
    )
    yield s.finish(
        "𢽠",
        "山と二横に上を払った王、右に攵",
        s.part("山", 15875, 87, 522, 522, 829),
        s.cross(57, 547, 455, 0.45),
        cap(s, 79, 526, 405),
        s.upright(270, -25, 339),
        s.cross(101, 497, 149, 0.48),
        s.cross(51, 522, -38, 0.51),
        knock(s, 529),
    )


def perched(s):
    p = s.glyph("尸", 15778)[1]
    return fit(
        [
            p[:5]
            + [line(231, 726), line(807, 726), line(807, 57), line(873, 57)]
            + p[9:]
        ],
        57,
        -76,
        454,
        447,
    )


def lower(s):
    yield s.finish(
        "𢽥",
        "払いの下に縦と二人、下を丂にして攴を並べる",
        cap(s, 77, 534),
        s.post(285, 410, 777, 53),
        *[people(s, x, 424, x + 170, 683) for x in (102, 354)],
        s.part("丂", 9513, 64, -74, 546, 428),
        tap(s, 495),
    )
    yield s.finish(
        "𢾈",
        "出と勿に攴",
        s.part("出", 11127, 86, 407, 508, 837),
        s.part("勿", 11533, 53, -71, 505, 402),
        tap(s, 484),
    )
    yield s.finish(
        "𢾬",
        "立と厂、火、右は攴",
        s.part("京", 9752, 77, 694, 529, 836, keep=(4,)),
        drop(s, 144, 498, 271, 663),
        s.stroke("㇒", 329, 463, 475, 662),
        s.part("厂", 11750, 45, -69, 510, 479),
        ink(s.part("火", 24711, 164, -51, 473, 385), 6, 5),
        tap(s, 497),
    )
    yield s.finish(
        "𢾵",
        "一と交差を二つ、下を口にして攴を並べる",
        *[s.cross(67, 543, y, 0.49) for y in (748, 497, 241)],
        *[fit([small_cross(s)[:-2] + [END]], 80, y, 508, y + 169) for y in (552, 301)],
        mouth(s, 135, -78, 485, 197),
        tap(s, 512),
    )


def summer(s):
    p = s.glyph("夏", 14014)[0]
    # The hook above the low right sweep is taken down to its foot.
    p = [
        start(337, 314),
        *p[13:27],
        line(678, 233),
        line(404, 233),
        line(453, 300),
        END,
    ]
    h = [
        start(659, 203),
        curve((619, 155), (568, 117), (509, 84)),
        curve((442, 116), (392, 148), (351, 190)),
        line(370, 203),
        END,
    ]
    return fit([p, h], 46, -73, 955, 325)


def trees(s):
    yield s.finish(
        "𢾶",
        "十と四人の下に大きな又",
        s.cross(57, 953, 724, 0.64),
        s.upright(451, 348, 844),
        *[people(s, x, b, x + 282, b + 175) for x in (119, 555) for b in (502, 322)],
        summer(s),
    )
    yield s.finish(
        "𢾸",
        "耳と衣の脚に攴",
        s.part("耳", 32218, 54, 346, 506, 831),
        ink(fit(robe(s), 51, -62, 511, 339), 8, 6),
        tap(s, 522),
    )


def squares(s):
    yield s.finish(
        "𢾺",
        "非を曲げた枠に入れて攵を並べる",
        fit([folded(s)], 76, -47, 487, 790),
        s.cross(92, 552, 753, 0.55),
        s.part("非", 43557, 159, 60, 522, 710),
        knock(s, 494),
    )
    yield s.finish(
        "𢿔",
        "払いと三つの凵、中央に縦を入れ小を敷く",
        cap(s, 61, 564),
        *[pit(s, 124, 552, t, t - 180) for t in (715, 552, 390)],
        solid(298, 218, 355, 761),
        s.part("小", 15709, 50, -78, 560, 197),
        knock(s, 491),
    )
    yield s.finish(
        "𢿚",
        "二つの又の隣に斤、下を山にして攴",
        *[
            ink(s.part("㕛", 2813, 47, b, 284, b + 216, keep=(0,)), 5, 4)
            for b in (552, 302)
        ],
        s.part("斤", 20069, 301, 283, 592, 841),
        s.part("山", 15875, 62, -63, 534, 261),
        tap(s, 525),
    )
