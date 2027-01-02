"""Cavities, the three instances of 空 and the first forms of 立."""

from .altars import stalk
from .alternates import END, curve, line, shift, start
from .crossed_hands import again
from .crosses import plus
from .effort import bamboo, horn
from .farms import plot
from .forests import foot
from .fragments import fit, solid
from .harvest import hollow
from .lips import drop
from .mouths import low, mouth
from .partners import net, people
from .platters import eye, surround
from .prods import knock
from .pulses import compact_heart, heart
from .rails import hood
from .roots import wrap
from .singles import Drawing, collect, ink
from .sprouts import shelter
from .strides import veil, walk
from .sunshine import sun
from .torches import coal


def draw(original):
    s = Drawing(original)
    yield from small(s)
    yield from gates(s)
    yield from tablet(s)
    yield from spirals(s)
    yield from elders(s)
    yield from boards(s)
    yield from slip(s)
    yield from last(s)
    yield from stand(s)


def small(s):
    yield s.finish(
        "𥦥",
        "穴、牛の上と儿、右側に人",
        hollow(s, 505),
        ink(s.stroke("㇒", 75, 302, 218, 488), 7, 4),
        s.cross(142, 494, 391, 0.45),
        s.upright(268, 241, 511, 59),
        s.cross(51, 522, 240, 0.53),
        ink(s.stroke("㇓", 49, -74, 246, 265), 7, 3),
        wrap(s, 343, 259),
        people(s, 477, 60, 868, 497),
    )
    yield s.finish(
        "𥦦",
        "穴、日、左に二縦と跳ね、右に又",
        hollow(s, 576),
        sun(s, 289, 572, 198, 839),
        *collect_fit(s),
    )
    yield s.finish(
        "𥦺",
        "穴、横折れと冂の内に人、下は一と八",
        hollow(s, 590),
        horn(s, 64, 264, 657, 599),
        *surround(s, 88, 407, 188, 857),
        people(s, 245, 136, 771, 391),
        s.cross(38, 959, 94, 0.57),
        ink(s.stroke("㇒", 51, -73, 444, 61), 6, 7),
        drop(s, 589, -69, 920, 65),
    )
    yield s.finish(
        "𥦻",
        "穴、冂の内に人、下は凧",
        hollow(s, 581),
        ink(s.part("𠔿", 59492, 154, 372, 884, 570), 3, 4),
        s.part("凧", 11101, 38, -75, 961, 337),
    )
    yield s.finish("𥦾", "穴、母、心", hollow(s, 569), matrix(s), heart(s, 178))


def matrix(s):
    a, b, c, p, d = s.glyph("母", 22751)
    return fit(
        [
            a,
            b,
            c,
            p[:7]
            + [line(674, 29), curve((699, 24), (731, 27), (743, 39)), line(760, 111)]
            + p[20:],
            d,
        ],
        64,
        178,
        950,
        553,
    )


def collect_fit(s):
    return fit(collect(low(s)), 48, -74, 958, 271)


def gates(s):
    yield s.finish(
        "𥧀",
        "穴に冂、中央に縦、左右に二つの横画を通す縦",
        hollow(s, 530),
        s.part("冂", 10946, 103, -77, 926, 485),
        s.upright(474, -74, 573, 59),
        *[
            v
            for x in (196, 558)
            for v in (
                s.upright(x + 77, 16, 361, 54),
                s.cross(x, x + 246, 238, 0.35),
                s.cross(x, x + 240, 119, 0.35),
            )
        ],
    )
    yield s.finish(
        "𥧗",
        "穴の下は勹に幸",
        hollow(s, 588),
        fit([hood(s, 24, -41)], 43, -71, 937, 594),
        good(s, 119, -75, 748, 434),
    )
    yield s.finish(
        "𥧘",
        "穴と一、回の上下に縦と横",
        hollow(s, 591),
        s.cross(47, 965, 516, 0.55),
        solid(472, 400, 535, 534),
        mouth(s, 181, 79, 861, 435),
        mouth(s, 335, 161, 702, 358),
        solid(472, -35, 535, 147),
        s.cross(48, 965, -49, 0.6),
    )
    yield s.finish(
        "𥧞",
        "穴、左は木の上に短い止の形、右は又",
        hollow(s, 547),
        s.upright(140, 306, 499, 53),
        solid(249, 219, 303, 559),
        s.cross(260, 490, 430, 0.37),
        s.cross(62, 499, 282, 0.4),
        ink(s.part("木", 20718, 38, -64, 461, 251), 4, 3),
        again(s, 465, -72, 963, 524),
    )


def tablet(s):
    yield s.finish(
        "𥧠",
        "穴と夕、匕、下に由",
        hollow(s, 604),
        ink(s.part("夕", 14028, 58, 272, 495, 602), 5, 4),
        ink(s.part("匕", 11567, 546, 330, 955, 596), 3, 4),
        s.part("由", 26958, 178, -75, 861, 308),
    )
    yield s.finish(
        "𥧳",
        "穴、二つの横付きの縦画と二と四点",
        hollow(s, 590),
        *[
            v
            for x in (332, 653)
            for v in (
                s.upright(x, 357, 557, 57),
                s.cross(
                    x - 235 if x == 332 else x,
                    x + 26 if x == 332 else x + 280,
                    461,
                    0.42,
                ),
            )
        ],
        s.cross(114, 899, 360, 0.45),
        *plus(s, 44, 205, 955, 381, 148, 59),
        s.part("灬", 24714, 63, -75, 939, 137),
    )
    yield s.finish(
        "𥧻",
        "穴と一、厂の中に二と縦、下に二つの払いと折れ",
        hollow(s, 576),
        s.cross(225, 862, 523, 0.45),
        s.stroke("㇓", 54, -68, 225, 458),
        s.stroke("㇖", 177, 322, 949, 466),
        solid(479, 266, 538, 539),
        s.cross(265, 755, 334, 0.41),
        s.cross(238, 811, 242, 0.46),
        ink(s.part("勿", 11533, 218, -62, 910, 268), 4, 3),
        s.cross(366, 954, 34, 0.5),
    )
    yield s.finish(
        "𥧽",
        "穴の下に彳、支と木",
        hollow(s, 563),
        fit(walk(s), 51, -79, 330, 550),
        ink(s.part("支", 19889, 332, 221, 954, 569), 4, 5),
        s.part("木", 20718, 320, -73, 965, 207),
    )


def spirals(s):
    yield s.finish(
        "𥨑",
        "穴の下は彼と木",
        hollow(s, 589),
        s.part("彼", 17401, 54, 205, 952, 575),
        foot(s, 179),
    )
    yield s.finish(
        "𥨗",
        "穴と𦥑、下に一と井",
        hollow(s, 603),
        *[
            fit([p], x, 302, x + 321, 585)
            for x, p in zip((156, 544), s.glyph("𦥑", 60853), strict=True)
        ],
        s.cross(70, 959, 251, 0.49),
        s.part("井", 9713, 43, -79, 947, 241),
    )
    yield s.finish(
        "𥨡",
        "穴に彳、冖と二組の払い、彡",
        hollow(s, 581),
        fit(walk(s), 45, -77, 360, 577),
        s.upright(630, 457, 584, 58),
        veil(s, 361, 364, 957, 507),
        ink(s.stroke("㇒", 358, 241, 546, 415), 5, 3),
        drop(s, 762, 271, 912, 436),
        fit(shelter(s, 538, 838), 350, 181, 964, 359),
        ink(s.part("彡", 17356, 393, -75, 879, 246), 6, 5),
    )
    yield s.finish(
        "𥨪",
        "穴の下に身、口の下に巴",
        hollow(s, 582),
        s.part("窮", 29404, 46, -79, 508, 590, keep=(1, 2, 3, 4)),
        mouth(s, 549, 306, 887, 555),
        s.part("巴", 16687, 523, -67, 953, 296),
    )
    yield s.finish(
        "𥨬",
        "穴と目、左は耳、右は曲げの中に二",
        hollow(s, 573),
        eye(s, 197, 302, 839, 585),
        s.part("耳", 32218, 41, -76, 515, 293),
        ink(s.stroke("㇂", 791, -65, 955, 273), 8, 5),
        *[
            s.cross(539 if y < 180 else 457, r, y, 0.38)
            for y, r in ((258, 848), (128, 758), (17, 762))
        ],
    )
    yield s.finish(
        "𥨭",
        "穴に羊と二つの心",
        ink(hollow(s, 616), 1, 6),
        ink(s.part("羊", 31866, 55, 175, 936, 595), 2, 3),
        *[compact_heart(s, x, -71, x + 439, 150) for x in (40, 522)],
    )


def elders(s):
    yield s.finish(
        "𥨮",
        "穴、耂に上を付けた形を二組",
        hollow(s, 552),
        *[
            v
            for x in (56, 521)
            for v in (
                ink(s.part("耂", 32124, x, 69, x + 431, 554), 5, 4),
                s.part("上", 9523, x, -36, x + 431, 236),
            )
        ],
    )


def plank(s, t=575):
    return s.part("爿", 25663, 35, -78, 375, t)


def good(s, *bounds):
    p = s.part("幸", 16886, *bounds)[0]
    return p[:10] + shift(p[10:11], 0, 17) + p[11:]


def lucky(s, b=-79, t=568):
    return good(s, 45, b, 507, t)


def boards(s):
    yield s.finish(
        "𥨲",
        "穴の下に爿、罒に勹と女",
        hollow(s, 589),
        plank(s, 565),
        *net(s, 415, 350, 937, 581),
        fit([hood(s)], 379, -75, 975, 327),
        ink(s.part("女", 14180, 393, -69, 763, 217), 5, 4),
    )
    yield s.finish(
        "𥨴",
        "穴と幸、大に火",
        hollow(s, 591),
        lucky(s),
        s.part("大", 14054, 488, 213, 963, 577),
        coal(s, 463, -75, 971, 234),
    )
    yield s.finish(
        "𥨷",
        "穴と爿、⺊と人を入れた冂、冋",
        hollow(s, 587),
        plank(s),
        s.upright(611, 369, 589, 56),
        s.cross(644, 904, 469, 0.4),
        *surround(s, 215, 414, 460, 884),
        people(s, 528, 249, 782, 383),
        s.part("冋", 10956, 387, -75, 959, 239),
    )
    yield s.finish(
        "𥨼",
        "穴と竹、幸の右に几",
        hollow(s, 616),
        fit(bamboo(s, 50, 975, 591), 46, 379, 971, 616),
        lucky(s, t=425),
        ink(s.part("几", 11093, 456, -72, 967, 409), 5, 4),
    )


def slip(s):
    yield s.finish(
        "𥨽",
        "穴と禾、右に貝と四点",
        hollow(s, 597),
        fit(stalk(s), 54, -78, 495, 577),
        s.part("貝", 38774, 448, 137, 962, 570),
        ink(s.part("灬", 24714, 419, -76, 965, 115), 6, 5),
    )
    yield s.finish(
        "𥩁",
        "穴と竹、幸の右に人",
        hollow(s, 616),
        fit(bamboo(s, 50, 975, 591), 46, 379, 971, 616),
        lucky(s, t=425),
        ink(s.part("人", 9779, 453, -74, 972, 394), 6, 5),
    )
    yield s.finish(
        "𥩂",
        "穴と一、その下に三列の区画と米と攵",
        hollow(s, 610),
        s.cross(42, 962, 537, 0.48),
        *net(s, 154, 265, 879, 497),
        solid(188, 366, 807, 391),
        ink(s.part("米", 30372, 40, -75, 533, 257), 4, 3),
        ink(fit(knock(s), 469, -74, 966, 268), 4, 5),
    )
    yield s.finish(
        "𥩌",
        "上と下の左右に空を三つ",
        s.part("空", 29278, 50, 381, 952, 839),
        *[s.part("空", 29278, x, -50, x + 437, 358) for x in (36, 533)],
    )


def last(s):
    yield s.finish(
        "𥩎",
        "穴、左に魚、右に单の左下を払う形",
        hollow(s, 590),
        s.part("魚", 45488, 43, -70, 483, 596),
        s.part("单", 11685, 502, -79, 957, 594),
        ink(s.stroke("㇒", 497, 22, 585, 123), 9, 2),
    )
    p = s.glyph("穵", 29265)[0]
    pieces = [[start(364, 686)] + p[6:9] + [END], [start(569, 686)] + p[10:23] + [END]]
    yield s.finish(
        "𥩐",
        "穴、二と縦、冂の上下に二組の儿、下に貝",
        hollow(s, 660),
        s.cross(78, 932, 596, 0.36),
        s.cross(115, 875, 517, 0.34),
        solid(472, 530, 531, 666),
        fit(pieces, 74, 404, 889, 539),
        *surround(s, 235, 385, 127, 915),
        fit(pieces, 210, 284, 799, 366),
        solid(170, 232, 856, 254),
        mouth(s, 305, 213, 701, 293),
        s.part("貝", 38774, 89, -75, 918, 198),
    )
    yield s.finish(
        "𥩒",
        "穴と爿、右側に亜の下の横を除いた形、冖、炎",
        hollow(s, 628),
        plank(s, 611),
        *terrace(s),
        veil(s, 346, 165, 966, 283),
        ink(s.part("炎", 24782, 379, -69, 957, 207), 6, 5),
    )


def terrace(s):
    return [
        s.cross(364, 943, 537, 0.42),
        mouth(s, 428, 313, 915, 488),
        solid(554, 295, 606, 557),
        solid(723, 295, 776, 557),
    ]


def upright(s, b=518):
    return s.part("立", 29488, 54, b, 955, 839)


def stand(s):
    p = s.glyph("亏", 9704)[1]
    yield s.finish(
        "𥩭",
        "立、折れと鉤の中に口",
        upright(s, 523),
        fit(
            [[start(311, 516)] + p[5:11] + shift(p[11:13], 70, 0) + p[13:22] + [END]],
            248,
            -77,
            913,
            547,
        ),
        s.cross(64, 947, 411, 0.6),
        mouth(s, 173, -54, 529, 221),
    )
    yield s.finish(
        "𥪎",
        "立偏に田と斜めの十字を並べる",
        s.part("竦", 29541, 42, 4, 412, 827, keep=(0, 4, 5)),
        plot(s, 453, 384, 961, 820),
        s.stroke("㇒", 354, -19, 650, 353),
        *plus(s, 475, 174, 962, 345, -79, 62),
    )
    yield s.finish(
        "𥪐",
        "立に二つの縦画、一方は払い、もう一方は曲げ、内側に人を二つ",
        upright(s, 535),
        drop(s, 109, 225, 281, 473),
        s.stroke("㇀", 47, 30, 398, 242),
        s.stroke("㇓", 75, -75, 444, 558),
        wrap(s, 525, 558),
        *[people(s, 628, y, 940, y + 208) for y in (50, 276)],
    )
