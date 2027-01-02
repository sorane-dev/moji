"""Water, fire, jade and tile forms."""

from .alternates import END, curve, line, remap, shift, start
from .beams import double_deer
from .cattle import hound
from .crooks import dyad
from .crossed_hands import again
from .effort import strong
from .fragments import fit, solid
from .jade import stone
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .pulses import heart
from .shells import parted
from .singles import Drawing, ink
from .squares import box
from .staffs import ridge
from .streams import river
from .strides import veil
from .torches import embers_hook
from .towns import slope


def setting(s):
    p = list(s.glyph("叀", 11843))
    z = p[2]
    p[2] = (
        [start(467, 176), line(531, 176), line(531, 271)]
        + z[5:34]
        + [line(467, 271), END]
    )
    p.append(s.cross(62, 916, 158, 0.54))
    p.append(
        shift(
            z[:4]
            + [
                curve((372, 94), (408, 155), (430, 205)),
                line(471, 225),
                line(355, 265),
                curve((340, 164), (313, 104), (276, 46)),
            ]
            + z[36:],
            0,
            -93,
        )
    )
    yield s.finish(
        "𭮻",
        "叀の下を一とムに分けて右に口と又",
        fit(p, 36, -62, 474, 829),
        mouth(s, 554, 452, 923, 792),
        again(s, 472, -78, 966, 433),
    )
    p = s.glyph("氣", 22901)[3]
    arc = (
        [
            start(84, 526),
            line(92, 497),
            line(425, 497),
            curve((448, 38), (674, -62), (909, -72)),
        ]
        + p[4:10]
        + [
            curve((641, 5), (497, 123), (487, 484)),
            line(525, 508),
            line(447, 561),
            line(414, 526),
            END,
        ]
    )
    yield s.finish(
        "𭯴",
        "左に氣、払いの上に有",
        s.part("氣", 22901, 44, 554, 493, 837, keep=(0, 4)),
        arc,
        s.part("米", 30372, 44, -78, 435, 468),
        s.part("有", 20658, 531, 143, 965, 831),
    )


def tips(s, x=334, r=942):
    return [
        drop(s, x, 644, 492, 812),
        ink(s.stroke("㇒", 777, 645, r, 815), 11, 3),
        s.upright(531, 562, 836),
        s.upright(679, 562, 837),
    ]


def fluid(s):
    yield s.finish(
        "𭰉",
        "氵に十と二つの縦払い、下の横で結ぶ",
        river(s, 310),
        s.upright(602, -78, 832),
        s.cross(355, 959, 648, 0.61),
        ink(s.stroke("㇓", 236, -11, 475, 576), 7, 4),
        fit(
            [
                [
                    start(712, 792),
                    line(651, 798),
                    curve((647, 428), (686, 140), (876, -21)),
                    line(955, 19),
                    curve((782, 169), (718, 452), (712, 792)),
                    END,
                ]
            ],
            759,
            3,
            960,
            578,
        ),
        solid(428, 352, 796, 379),
    )
    yield s.finish(
        "𭰣",
        "丷と奉の上、下に氺",
        *dyad(s, 175, 729, 832, 840),
        s.part("奉", 14101, 43, 185, 963, 817, keep=(0, 1)),
        s.part("氺", 22934, 181, -78, 819, 317),
    )
    yield s.finish(
        "𭱢",
        "氵、十と冖と方、右に力",
        river(s, 242),
        s.upright(391, 527, 838),
        s.cross(242, 628, 674, 0.45),
        veil(s, 236, 410, 637, 590),
        ink(s.part("方", 20103, 218, -76, 626, 506), 7, 4),
        strong(s, 591, -77, 964, 831),
    )
    for ch in "𭱎𭱩𭱪":
        parts = [river(s, 298), *tips(s)]
        if ch == "𭱩":
            parts.extend(
                [
                    s.cross(314, 962, 563, 0.53),
                    box(s, 331, -76, 965, 488),
                    solid(608, 118, 669, 581),
                ]
            )
        else:
            parts.append(box(s, 326, -76, 949, 610))
        if ch != "𭱪":
            b = 106 if ch == "𭱩" else 114
            parts.extend([s.upright(x, b - 39, b + 268, 55) for x in (453, 754)])
            parts.append(solid(482, b, 791, b + 29))
            if ch != "𭱩":
                parts.append(solid(608, b + 6, 669, 578))
        else:
            parts.append(s.part("水", 22927, 427, 51, 829, 515))
        yield s.finish(ch, "氵に丷と二本の縦。囲みの中を山か水に作る", *parts)
    yield s.finish(
        "𭲌",
        "氵に巻の上、矢を下に置く",
        river(s, 296),
        *dyad(s, 372, 721, 882, 832),
        s.part("夫", 14061, 302, 316, 958, 817),
        s.part("矢", 28139, 305, -76, 954, 358),
    )
    yield s.finish(
        "𭲑",
        "下の日を口にした黄、左は氵",
        river(s, 272),
        s.part("昔", 20267, 317, 524, 954, 840, keep=(0, 1)),
        s.part("口", 11898, 383, 252, 894, 473),
        s.cross(314, 955, 173, 0.51),
        solid(608, 184, 673, 548),
        s.part("黄", 46914, 323, -78, 945, 153, keep=(0, 1)),
    )
    yield s.finish(
        "𭲾",
        "氵と止、冖の下に四点と日",
        river(s, 286),
        ink(s.part("止", 22572, 309, 612, 954, 843), 5, 5),
        veil(s, 276, 404, 968, 600),
        drop(s, 398, 393, 605, 480),
        ink(s.stroke("㇒", 661, 390, 856, 482), 8, 6),
        slope(s, 387, 258, 610, 364),
        drop(s, 654, 264, 873, 357),
        s.part("日", 20195, 396, -78, 869, 227),
    )
    yield s.finish(
        "𭳁",
        "氵と虍、内部に夂と目",
        river(s, 263),
        *tiger(s, 265, 966, 838, 536),
        s.part("夂", 13988, 397, 240, 958, 509),
        s.part("目", 27746, 486, -76, 884, 220),
    )
    yield s.finish(
        "𭳍",
        "氵に四横と口、縦と右点を入れて吋を下に置く",
        river(s, 266),
        s.upright(578, 333, 846),
        s.cross(299, 943, 740, 0.47),
        s.cross(289, 835, 624, 0.46),
        s.part("口", 11898, 385, 374, 845, 580),
        s.cross(305, 958, 321, 0.55),
        drop(s, 856, 515, 969, 649),
        s.part("吋", 11946, 338, -73, 944, 342),
    )
    p = s.glyph("取", 11876)[0]
    e = [
        p[:8]
        + [line(900, 724), line(936, 739), line(840, 815), line(787, 754)]
        + p[12:]
    ] + s.glyph("取", 11876)[1:4]
    yield s.finish(
        "𭳖",
        "氵、业の下に丷と取",
        river(s, 283),
        ink(s.part("业", 9550, 293, 613, 955, 838), 4, 7),
        *dyad(s, 447, 431, 826, 568),
        fit(e, 295, -79, 968, 499),
        again(s, 645, -58, 955, 416),
    )
    yield s.finish(
        "𭳛",
        "氵と傾けた口、宀に一と臾",
        river(s, 265),
        *[
            remap(p, lambda x, y: (x + (y - 638) // 5, y))
            for p in s.part("口", 11898, 412, 651, 832, 844)
        ],
        veil(s, 284, 429, 961, 616),
        s.upright(596, 550, 634),
        s.cross(414, 887, 433, 0.46),
        s.part("臾", 33189, 292, -79, 957, 392),
    )
    yield s.finish(
        "𭳩",
        "氵の右は上の横画と左払いを離す。囲みの中に縦画二本を通し、下は田と心",
        river(s, 269),
        s.cross(266, 965, 706, 0.68),
        s.upright(597, 717, 842),
        ink(s.stroke("㇓", 244, -72, 391, 647), 18, 1),
        s.bend(357, 854, 420, 612, 56),
        solid(368, 443, 870, 472),
        *[solid(x, 451, x + 57, 717) for x in (517, 681)],
        ink(s.part("田", 26957, 443, 183, 900, 396), 5, 5),
        ink(heart(s, 159, 350, 946), 5, 7),
    )
    yield s.finish(
        "𭳺", "氵に麗、上を二つの内に替える", river(s, 266), *double_deer(s, 256, 962)
    )


def fire(s):
    yield s.finish(
        "𭴚",
        "斜めの折れと二、下に焉の鉤と点",
        s.stroke("㇇", 55, 288, 478, 841),
        s.cross(361, 833, 679, 0.57),
        s.cross(307, 925, 511, 0.58),
        s.upright(265, 182, 524),
        s.cross(301, 842, 366, 0.54),
        *embers_hook(s, False),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𭴺",
        "豕の二つの左払いを取り口を入れて下に四点",
        fit(
            [
                p[:2]
                + [curve((595, 523), (550, 614), (530, 710))]
                + p[3:13]
                + [curve((479, 438), (503, 351), (510, 286))]
                + p[21:28]
                + [
                    curve((626, 60), (620, 390), (381, 583)),
                    curve((421, 608), (462, 643), (501, 682)),
                    curve((568, 373), (702, 176), (890, 46)),
                ]
                + p[32:]
            ],
            44,
            201,
            947,
            825,
        ),
        s.part("口", 11898, 143, 292, 395, 532),
        s.part("灬", 24714, 49, -78, 965, 181),
    )
    yield s.finish(
        "𭵇",
        "勹の中に二つの屮、下に四点",
        s.part("勹", 11526, 54, 164, 911, 838),
        *[s.upright(x, y, y + 151, 60) for x in (223, 640) for y in (256, 466)],
        *[solid(262, y, 676, y + 30) for y in (288, 490)],
        s.upright(416, 192, 668),
        s.part("灬", 24714, 48, -77, 951, 147),
    )
    p = s.glyph("熙", 25306)
    border = p[5][:21] + [line(589, 740), line(589, 769)] + p[5][25:]
    left = fit([p[4], border, p[8]], 291, 171, 650, 826)
    counter, outer = again(s, 604, 166, 963, 826)
    # Join the upper bars at the foot of the two serifs.
    outside = (
        left[1][:21]
        + [line(680, 765)]
        + outer[3:15]
        + [
            line(622, 794),
            curve((606, 813), (582, 833), (568, 843)),
            line(528, 794),
            *left[1][23:],
        ]
    )
    yield s.finish(
        "𭶉",
        "氵と熙の左上と又の下に四点。中央の口は外の縦画から離す",
        s.part("漢", 24112, 39, 179, 270, 842, keep=(0, 1, 2)),
        left[0],
        outside,
        left[2],
        counter,
        s.part("灬", 24714, 46, -78, 959, 145),
    )
    yield s.finish(
        "𭶸",
        "厂の中に二つの禾、下に爪",
        s.part("厂", 11750, 48, -78, 957, 824),
        *[s.part("禾", 28945, x, 360, x + 343, 695) for x in (240, 625)],
        s.part("爪", 25630, 220, -78, 961, 331),
    )


def dog(s):
    yield s.finish(
        "𭷺",
        "犬偏と上、下に乚",
        hound(s, 351),
        s.part("上", 9523, 359, 389, 933, 832),
        s.part("乚", 9634, 533, -62, 915, 345),
    )
    yield s.finish(
        "𭸡",
        "犬偏と大、日と小を下に置く",
        hound(s, 321),
        s.part("大", 14054, 298, 436, 963, 842),
        s.part("日", 20195, 422, 199, 827, 502),
        s.part("小", 15709, 300, -78, 960, 225),
    )
    for ch in "𭸣𭸮":
        t = 383 if ch == "𭸣" else 207
        yield s.finish(
            ch,
            "左には口または用を収め、右に犬",
            *ridge(s, 38, 578),
            *([s.part("口", 11898, 199, 243, 506, 369)] if ch == "𭸮" else []),
            s.part("用", 26943, 151, -76, 542, t),
            s.part("犬", 25855, 540, -78, 977, 834),
        )
    p = s.glyph("夫", 14061)[0]
    yield s.finish(
        "𭸽",
        "一の下に夫と王",
        s.cross(117, 889, 757, 0.65),
        fit([p[:22] + [line(530, 793), line(450, 793)] + p[25:]], 41, 207, 952, 785),
        s.part("王", 26218, 166, -59, 816, 255),
    )
    a, _b, _c, d, _, _, p, g, h = s.glyph("嘨", 12798)
    yield s.finish(
        "𭹲",
        "王偏に粛。米の左右に長い縦を置く",
        stone(s, 305),
        fit([a, d, p, g, h], 418, -76, 853, 842),
        s.upright(889, -76, 839),
        ink(s.stroke("㇓", 271, -76, 411, 780), 11, 2),
    )
    yield s.finish(
        "𭹷",
        "王偏の右に歹と力、下に米",
        stone(s, 309),
        ink(s.part("歹", 22610, 342, 342, 637, 800), 7, 4),
        strong(s, 636, 414, 950, 834),
        s.part("米", 30372, 345, -76, 957, 393),
    )
    yield s.finish(
        "𭹽",
        "王偏に宀、儿、日、小",
        stone(s, 312),
        s.part("宀", 15418, 317, 595, 964, 842),
        *parted(s, 333, 419, 919, 675),
        s.part("日", 20195, 394, 174, 888, 420),
        s.part("小", 15709, 312, -77, 961, 210),
    )
    yield s.finish(
        "𭺆",
        "王偏に愛、下部を斜めに貫く",
        stone(s, 324),
        s.part("愛", 18069, 324, -79, 962, 838),
        ink(s.stroke("㇒", 348, 185, 737, 434), 7, 2),
    )


def tiles(s):
    for ch in "𭺛𭺜":
        yield s.finish(
            ch,
            "瓦の曲がりの左に二点または二横",
            s.cross(64, 919, 738, 0.69),
            ink(s.stroke("㇓", 68, -77, 373, 753), 6, 4),
            fit([s.stroke("㇈")], 141 if ch == "𭺜" else 312, -63, 950, 622),
            *(
                [drop(s, x, y, x + 138, y + 182) for x, y in ((391, 291), (373, 42))]
                if ch == "𭺛"
                else [s.cross(441, 878, y, 0.52) for y in (232, 383)]
            ),
        )
    p = s.glyph("瓦", 26794)[1]
    pair = fit([p, s.glyph("瓦", 26794)[2]], 43, -73, 497, 817)
    a = pair[0]
    a = (
        a[:5]
        + [curve((326, -44), (362, -69), (443, -69)), line(806, -69)]
        + shift(a[7:14], 458, 0)
        + [line(422, -7), curve((398, -7), (382, 5), (382, 23))]
        + a[16:]
    )
    yield s.finish(
        "𭺥",
        "瓦の曲がりを右へ延ばし豦を囲う",
        a,
        pair[1],
        drop(s, 207, 197, 310, 417),
        s.part("豦", 38684, 414, 79, 932, 844),
    )


def draw(original):
    s = Drawing(original)
    yield from setting(s)
    yield from fluid(s)
    yield from fire(s)
    yield from dog(s)
    yield from tiles(s)
