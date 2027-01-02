"""Forms with 學, mountain crowns and courtyards."""

from .alternates import END, curve, line, remap, shift, start, window
from .arches import pair
from .canopies import roof
from .chambers import paired
from .crooks import dyad
from .crosses import upper
from .effort import horn
from .farms import plot
from .forests import crosses
from .fragments import fit, solid
from .linens import cloth_part
from .lips import drop
from .mansions import house
from .outstretched import branches
from .partners import net
from .pits import pit
from .shells import shell
from .singles import Drawing, ink
from .soils import cap
from .sprouts import mountain, rocks
from .strides import veil
from .towns import slope


def flying(s):
    p = s.glyph("飛", 44199)[0]
    return [
        u
        for b in (369, -76)
        for u in (
            fit([p], 422, b, 959, b + 389),
            ink(s.stroke("㇓", 408, b + 8, 630, b + 447), 6, 3),
        )
    ]


def crown(s, x=45, b=526, r=954, t=841):
    return s.part("𠂉", 59413, x, b, r, t)


def summers(s):
    yield s.finish(
        "𭐥",
        "𠂉の横を目の上辺とし、下の長い横画も共有。下に夂",
        crown(s, b=538),
        solid(253, 355, 317, 691),
        solid(684, 355, 748, 691),
        *[solid(285, y, 721, y + 28) for y in (461, 574)],
        s.cross(47, 965, 348, 0.67),
        ink(s.part("夂", 13988, 49, -74, 961, 359), 2, 5),
    )

    yield s.finish(
        "𭐦",
        "亦と横に夊",
        s.part("亦", 9742, 47, 401, 944, 841),
        s.cross(62, 946, 349, 0.67),
        s.part("夂", 13988, 47, -77, 956, 364),
    )
    yield s.finish(
        "𭐫",
        "愛の中を必にする",
        s.part("愛", 18069, 49, 496, 956, 842, keep=(3, 4)),
        s.part("必", 17521, 85, 274, 926, 536),
        s.part("夂", 13988, 44, -76, 952, 246),
    )
    yield s.finish(
        "𭐬",
        "上に角の頭と罒、下に旧と夊",
        horn(s, 45, 591, 710, 842),
        *net(s, 145, 492, 889, 673),
        s.part("旧", 20197, 133, 246, 891, 465),
        s.part("夂", 13988, 42, -74, 949, 270),
    )
    yield s.finish(
        "𭐮",
        "左は千と日、右は夏",
        s.part("千", 11663, 38, 369, 448, 830),
        s.part("日", 20195, 115, -71, 400, 389),
        s.cross(443, 950, 733, 0.6),
        s.part("目", 27746, 527, 274, 899, 690),
        s.part("夂", 13988, 401, -74, 949, 250),
    )
    yield s.finish(
        "𭐸", "夕の右に二つの飛の羽", s.part("夕", 14028, 47, -58, 404, 838), *flying(s)
    )


def frame(s, t, b):
    return [s.post(169, b, t - 45, 66, True), s.bend(180, 779, b, t - 41, 64)]


def middle(s, t, b, side):
    ys = (b + 41, b + 117, b + 194)
    return [
        *frame(s, t, b),
        *[s.cross(267, 734, y, 0.37) for y in ys],
        *(
            [
                *[solid(x, t - 134, x + 54, t + 110) for x in (387, 569)],
                s.cross(264, 830, t + 12, 0.39),
            ]
            if side
            else []
        ),
    ]


def large(s):
    yield s.finish(
        "𭑏",
        "角の頭の下に罒と大",
        horn(s, 50, 475, 671, 840),
        *net(s, 158, 311, 894, 619),
        branches(s, t=292),
    )
    yield s.finish(
        "𭑒",
        "𠂉の下に罒と大",
        crown(s, b=534),
        *net(s, 166, 302, 886, 639),
        branches(s, t=291),
    )
    yield s.finish(
        "𭑖",
        "拳の上部に市",
        s.part("拳", 18875, 41, 334, 959, 843, keep=(0, 1, 2)),
        s.cross(205, 781, 292, 0.51),
        s.upright(462, 224, 402),
        cloth_part(s, 258),
    )
    yield s.finish(
        "𭑘",
        "夫の間に又を四つ",
        s.cross(82, 952, 688, 0.65),
        s.upright(442, 196, 843),
        *[
            ink(s.part("叕", 11875, x, y, x + 317, y + 199, keep=(0,)), 4, 5)
            for x in (96, 548)
            for y in (238, 459)
        ],
        fit(
            [
                s.glyph("夫", 14061)[0][:16]
                + [line(507, 497), line(441, 497), line(439, 400), END]
            ],
            41,
            -75,
            960,
            255,
        ),
    )
    yield s.finish(
        "𭑜",
        "一と目、下に横を貫く縦と二本の払い",
        s.cross(59, 942, 760, 0.65),
        ink(s.stroke("㇒", 440, 687, 551, 781), 9, 6),
        s.part("目", 27746, 206, 393, 856, 711),
        s.cross(58, 955, 355, 0.6),
        ink(s.stroke("㇒", 56, 171, 451, 389), 8, 7),
        ink(s.stroke("㇏", 542, 171, 962, 372), 8, 7),
        s.cross(318, 700, 168, 0.4),
        s.cross(168, 852, 43, 0.57),
        s.upright(469, -78, 276),
    )
    yield s.finish(
        "𭑟",
        "𠂉の内に二つの縦と横、下部に大",
        crown(s, b=558),
        *middle(s, 599, 263, True),
        branches(s, t=259),
    )
    yield s.finish(
        "𭑿",
        "戊の内に二点と女",
        *spread(s),
        ink(s.stroke("㇒", 239, 343, 345, 539), 6, 5),
        drop(s, 451, 447, 548, 538),
        ink(s.part("女", 14180, 248, 108, 554, 550), 4, 3),
    )


def spread(s):
    p = s.glyph("戊", 18528)[1]
    q = (
        shift(p[:2], 58, -27)
        + shift(p[2:3], 72, 0)
        + p[3:7]
        + shift(p[7:12], 72, 0)
        + p[12:19]
        + shift(p[19:21], 72, 0)
        + [curve((594, 97), (485, 8), (351, -54)), line(359, -69)]
        + shift(p[23:24], 72, 0)
        + [curve((743, 75), (788, 11), (844, -35))]
        + p[25:31]
        + [
            curve((802, 63), (778, 123), (751, 198)),
            curve((821, 291), (845, 363), (894, 426)),
        ]
        + shift(p[33:34], 58, -27)
        + p[34:]
    )
    return [fit([q], 37, -75, 965, 840), drop(s, 762, 499, 920, 566)]


def learners(s):
    return [
        veil(s, 44, 232, 964, 501),
        s.part("學", 15403, 55, -79, 943, 377, keep=(3,)),
    ]


def inverted(s):
    return [
        s.bend(668, 783, 406, 751, 61),
        solid(663, 526, 801, 552),
        solid(663, 635, 801, 661),
    ]


def school(s):
    yield s.finish(
        "𭓇",
        "學の上は二本の縦と斜めの二横",
        s.upright(191, 417, 798),
        s.upright(334, 431, 838),
        s.upright(629, 430, 831),
        *[
            remap(s.cross(415, 846, y, 0.49), lambda x, v: (x, v + (x - 415) // 4))
            for y in (513, 657)
        ],
        *learners(s),
    )
    yield s.finish(
        "𭓕",
        "學の冠に縦二本と上への払い、右はヨ",
        s.upright(190, 418, 823),
        s.upright(309, 529, 769),
        s.upright(426, 546, 841),
        slope(s, 447, 624, 631, 782),
        s.bend(444, 571, 431, 586, 52),
        s.upright(426, 427, 518, 56),
        *inverted(s),
        *learners(s),
    )
    yield s.finish(
        "𭓗",
        "學の冠を二つの縦と歹とヨに",
        s.upright(141, 459, 733, 56),
        s.upright(237, 457, 821, 56),
        s.part("歹", 22610, 302, 460, 627, 785),
        *inverted(s),
        *learners(s),
    )
    yield s.finish(
        "𭓘",
        "學の冠を二つの縦と爻とヨに",
        s.upright(146, 421, 824, 55),
        s.upright(249, 427, 833, 55),
        *crosses(s, 346, 453, 616, 825),
        *inverted(s),
        *learners(s),
    )
    yield s.finish(
        "𭔀",
        "宀と山の間に丿と夂、右に二本の払い",
        roof(s, 597),
        ink(s.stroke("㇒", 43, 221, 676, 652), 3, 1),
        ink(s.stroke("㇒", 74, 389, 367, 650), 8, 4),
        drop(s, 173, 337, 294, 449),
        ink(s.stroke("㇏", 267, 235, 961, 558), 14, 7),
        ink(s.stroke("㇒", 538, 330, 766, 547), 5, 4),
        ink(s.stroke("㇒", 688, 290, 879, 494), 7, 5),
        s.part("山", 15875, 145, -77, 896, 226),
    )
    yield s.finish(
        "𭔌",
        "宀と一、左は二本の横と払い、右は乚の中に日",
        roof(s, 631),
        s.cross(145, 844, 559, 0.57),
        s.post(161, 2, 399, 62, True),
        cap(s, 168, 435, 519),
        s.cross(190, 426, 294, 0.4),
        s.cross(193, 441, 114, 0.44),
        s.stroke("㇟", 487, -58, 952, 565),
        s.part("日", 20195, 620, 89, 870, 449),
    )
    yield s.finish(
        "𭔟",
        "宀と二つの王、下に貝",
        roof(s, 660),
        s.part("王", 26218, 72, 437, 483, 694),
        s.part("王", 26218, 511, 433, 932, 689),
        shell(s, 404),
    )
    p = s.glyph("艮", 33452)[0]
    yield s.finish(
        "𭔱",
        "厂の内に艮の一段の形、下は寸",
        s.part("厂", 11750),
        fit([p, window(279, 398, 722, 740)], 234, 275, 945, 663),
        s.part("寸", 15671, 191, -77, 962, 300),
    )
    yield s.finish(
        "𭔷",
        "左は角の頭と田と儿、右に寸",
        horn(s, 35, 511, 434, 842),
        plot(s, 97, 258, 491, 631),
        s.part("儿", 10839, 54, -78, 313, 228, keep=(1,)),
        s.stroke("㇟", 359, -51, 957, 248),
        s.part("寸", 15671, 494, 155, 952, 786),
    )
    yield s.finish(
        "𭔿",
        "二本の縦の上に八、内側に三本の横、下は寸",
        ink(s.stroke("㇒", 36, 540, 353, 818), 6, 3),
        s.part("乁", 9599, 473, 587, 949, 832),
        *middle(s, 634, 294, False),
        s.cross(306, 701, 678, 0.43),
        *[solid(x, 518, x + 54, 702) for x in (374, 566)],
        s.cross(41, 956, 234, 0.52),
        s.part("寸", 15671, 39, -75, 963, 295),
    )


def short_ear(s):
    a, b, c, p = s.glyph("耳", 32218)
    q = [start(254, 751)] + p[3:8] + p[11:16] + [line(739, 751), END]
    return fit([q, a, b, c], 54, -50, 525, 435)


def peaks(s):
    yield s.finish(
        "𭕯",
        "尸に儿と二横ずつ、下は二横に縦と八",
        [
            remap(p, lambda x, y: (x, y + 57 if 360 < y < 641 else y))
            for p in s.part("尸", 15778, 37, -76, 937, 835)
        ],
        s.part("儿", 10839, 247, 301, 959, 578),
        *[solid(259, y, 499, y + 22) for y in (401, 475)],
        *[s.cross(681, 851, y, 0.41) for y in (399, 477)],
        s.cross(398, 733, 188, 0.43),
        s.cross(227, 956, 51, 0.55),
        s.upright(537, -77, 283),
        ink(s.stroke("㇒", 238, 87, 348, 263), 8, 3),
        drop(s, 751, 117, 924, 250),
    )
    yield s.finish(
        "𭕿",
        "山に上下を貫く縦、下を提にする",
        cap(s, 116, 864, 842),
        pit(s, 195, 918, 583, 169),
        s.post(457, -4, 765, 67),
        slope(s, 109, -67, 858, 66),
        drop(s, 719, -59, 931, 145),
    )
    yield s.finish(
        "𭗞",
        "山偏に广と胃",
        rocks(s, 328),
        s.part("广", 16900, 292, -74, 966, 847),
        s.part("胃", 32509, 432, -76, 940, 615),
    )
    yield s.finish(
        "𭗭",
        "山の下に吅と耳、右下に夂",
        mountain(s, 665),
        *pair(s, 183, 499, 860, 651, 58),
        s.cross(61, 951, 414, 0.55),
        *short_ear(s),
        s.part("夂", 13988, 502, -78, 954, 393),
    )
    yield s.finish(
        "𭗶",
        "山に離れた草冠、下は臧",
        mountain(s, 680),
        *paired(s, 78, 931, 523, 693),
        s.part("臧", 33145, 37, -78, 964, 533),
    )
    yield s.finish(
        "𭗿",
        "三つのくの字、下に卜と夕",
        *[
            u
            for x in (73, 369, 665)
            for u in (
                ink(s.stroke("㇒", x, 671, x + 227, 832), 8, 4),
                ink(drop(s, x, 517, x + 218, 667), 7, 3),
            )
        ],
        *upper(s, 476, 305, 908, 535),
        s.part("夕", 14028, 40, -78, 931, 405),
    )
    yield s.finish(
        "𭘊",
        "丷と厂、内に巳",
        *dyad(s, 255, 634, 716, 836),
        s.part("厂", 11750, 38, -78, 944, 714),
        s.part("巳", 16686, 268, -52, 894, 554),
    )
    yield s.finish(
        "𭘑",
        "左に払い、上部を撇にして巾を入れる",
        cap(s, 150, 884, 837),
        ink(s.stroke("㇓", 46, -68, 206, 743), 17, 4),
        s.cross(160, 942, 572, 0.67),
        s.part("巾", 16701, 265, -74, 876, 513),
    )
    yield s.finish(
        "𭘧",
        "二つの廿と冖、下に巾",
        *[
            u
            for x in (191, 538)
            for u in (
                s.upright(x, 501, 833),
                s.upright(x + 184, 503, 838),
                solid(x + 27, 543, x + 202, 573),
            )
        ],
        s.cross(63, 943, 677, 0.59),
        veil(s, 57, 271, 952, 488),
        cloth_part(s, 413),
    )
    yield s.finish("𭙗", "广の中に弖", house(s), *long_bow(s, 267, -25, 958, 617))


def long_bow(s, x, b, r, t):
    a, p = s.glyph("弖", 17200)
    q = p[:10] + [line(690, -33), line(755, -33), line(816, 338)] + p[18:]
    return [fit([q, a], x, b, r, t)]


def draw(original):
    s = Drawing(original)
    yield from summers(s)
    yield from large(s)
    yield from school(s)
    yield from peaks(s)
