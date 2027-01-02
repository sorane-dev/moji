"""Gold forms with inward folds, people and tripled components."""

from .alternates import END, curve, line, start
from .boars import parade
from .chambers import paired
from .crossed_hands import mu
from .crosses import plus
from .forests import crosses
from .fragments import fit, solid
from .jade import bar
from .jugs import metal
from .lips import drop
from .mouths import mouth
from .outstretched import broad
from .pits import knife, pit
from .post_forms import lance, narrow, opening, sloping_head
from .roots import wrap
from .shells import parted
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .strides import veil
from .summer import foot as late
from .towns import slope
from .walking import tight


def gold(s, t=381, x=42, b=-53, r=957):
    return ink(s.part("金", 41269, x, b, r, t), 2, 4)


def stone(s, x, b, r, t):
    return ink(s.part("王", 26218, x, b, r, t), 1, 2)


def wing(s, x, b, r, t):
    return s.part("攸", 19902, x, b, r, t, keep=(0, 3))


def bend(s, x, b, r, t):
    p = s.glyph("風", 44099)[3]
    return fit([[start(33, 767), line(42, 738)] + p[6:18] + [END]], x, b, r, t)


def four(s, y, b=-70):
    return [s.upright(650, b, y + 93), *parade(s, 407, b + 28, 965, y, 45)]


def pounds(s, x, r, b, t):
    return [
        s.cross(x, r, t - 116, 0.5),
        s.upright((x + r) // 2 - 31, b + 47, t),
        slope(s, x, b, r, b + 102),
    ]


def double(s, x, b, r, t):
    return [
        pit(s, x, r, t, b),
        ink(s.stroke("㇇", x + 101, b + 116, r - 111, t - 35), 8, 4),
        drop(s, x + 105, b + 110, r - 112, t - 98),
    ]


def top(s):
    return [cap(s, 441, 934, 839), *four(s, 668)]


def footed(s):
    p = s.glyph("先", 10853)[0]
    return [
        ink(
            fit(
                [p[:12] + [line(620, 380), line(620, 409)] + p[30:]], 323, -76, 678, 829
            ),
            3,
            2,
        ),
        wrap(s, 562, 402),
    ]


def antlers(s):
    p = s.glyph("鹿", 46714)[1]
    q, *holes = fit(s.part("鹿", 46714, keep=(1, 0, 2, 3)), 331, 264, 963, 836)
    outer = fit([p], 331, -79, 963, 836)[0]
    return [outer[:4] + [curve((421, 57), (441, 281), (447, 514))] + q[5:], *holes]


def upright_hook(s):
    p = s.glyph("巾", 16701)[0]
    return [
        *fit([p[:5] + p[9:22] + p[27:]], 448, 201, 925, 559),
        s.stroke("㇚", 450, -80, 736, 844),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨥳",
        "金偏、横と縦、冂と撇",
        metal(s, 398),
        s.cross(411, 951, 672, 0.63),
        *upright_hook(s),
        ink(s.stroke("㇒", 341, -76, 645, 445), 7, 4),
    )
    yield s.finish(
        "𨥵",
        "金偏の右は凡の上に短い縦と横",
        metal(s),
        s.part("凡", 11094, 349, -73, 963, 607),
        s.upright(636, 478, 837),
        s.cross(684, 943, 661, 0.54),
    )
    yield s.finish(
        "𨦷",
        "人偏と縦、支の下に金",
        wing(s, 47, 320, 390, 833),
        ink(s.part("支", 19889, 397, 383, 946, 838), 5, 2),
        gold(s, 378),
    )
    yield s.finish(
        "𨦿",
        "金偏に井、点と刂",
        metal(s, 389),
        s.part("井", 9713, 351, -77, 702, 842),
        drop(s, 511, 291, 601, 491),
        knife(s, 728, -79, 948, 817),
    )
    yield s.finish(
        "𨧎",
        "左上に工の下を提とした形。右の縦画はまっすぐ下ろし、右に曲げて上に鉤。下に金",
        s.cross(63, 411, 735, 0.61),
        s.upright(218, 473, 752, 66),
        slope(s, 50, 405, 399, 553),
        [
            start(427, 782),
            line(436, 753),
            line(753, 753),
            line(753, 483),
            curve((753, 432), (776, 418), (843, 418)),
            line(880, 418),
            curve((943, 418), (968, 433), (968, 458)),
            curve((968, 472), (960, 480), (938, 487)),
            line(933, 602),
            line(920, 602),
            curve((913, 549), (905, 502), (899, 493)),
            curve((896, 486), (892, 484), (877, 484)),
            line(845, 484),
            curve((821, 484), (815, 487), (815, 513)),
            line(815, 739),
            line(852, 756),
            line(773, 820),
            line(738, 782),
            END,
        ],
        s.cross(446, 712, 646, 0.52),
        s.cross(428, 715, 542, 0.52),
        ink(s.stroke("㇓", 331, 405, 619, 772), 9, 2),
        gold(s, 400),
    )
    yield s.finish(
        "𨧵",
        "金偏と又を囲む凵。下の壬は下の横画を長くする",
        metal(s, 415),
        *double(s, 453, 343, 949, 819),
        ink(s.part("朢", 20704, 421, -42, 967, 324, keep=(4,)), 10, 1),
    )
    yield s.finish(
        "𨨙",
        "金偏と匚の中に二つの幺",
        metal(s, 389),
        s.part("匚", 11577, 434, -58, 960, 825),
        *[ink(s.part("幺", 16889, x, 82, x + 208, 730), 6, 2) for x in (517, 743)],
    )
    yield s.finish(
        "𨨳",
        "金偏に夂、缶",
        metal(s, 426),
        late(s, 837, 424, 443, 973),
        s.part("缶", 31707, 418, -78, 961, 441),
    )
    yield s.finish(
        "𨨼",
        "丬と全の下に金",
        ink(s.part("丬", 9572, 80, 369, 343, 807), 5, 2),
        s.part("全", 10904, 364, 406, 962, 831),
        gold(s, 397),
    )
    yield s.finish(
        "𨨾",
        "上に上、下に土二つと金",
        s.part("上", 9523, 43, 598, 926, 840),
        *pounds(s, 43, 430, 327, 576),
        s.part("土", 13234, 508, 379, 958, 577),
        gold(s, 377),
    )
    yield s.finish(
        "𨩹",
        "凵に又、工の右に儿、下に金",
        *double(s, 172, 506, 845, 827),
        s.cross(54, 384, 409, 0.42),
        s.post(209, 277, 440),
        slope(s, 42, 210, 418, 371),
        ink(s.stroke("㇓", 376, 227, 638, 474), 8, 4),
        ink(s.stroke("㇈", 538, 276, 949, 507), 6, 4),
        gold(s, 311),
    )
    yield s.finish(
        "𨪐",
        "金偏と向かい合う二つの鉤、下を横で結ぶ",
        metal(s, 367),
        *facing(s),
        s.cross(377, 959, -36, 0.54),
    )
    yield s.finish(
        "𨪖",
        "冂に王二つを載せ中を金",
        box(s, 77, -79, 918, 641),
        *[stone(s, x, 452, x + 331, 826) for x in (174, 553)],
        gold(s, 430, 161, 26, 817),
    )
    yield s.finish(
        "𨪹",
        "金偏、先の脚の上に王",
        metal(s, 378),
        *footed(s),
        stone(s, 667, 64, 946, 749),
    )
    yield s.finish("𨪼", "金偏の右は短い撇に四つの人と縦", metal(s, 396), *top(s))
    yield s.finish(
        "𨫙",
        "金偏、上に短い払いと横、口二つ、下に夊",
        metal(s, 404),
        s.part("𠂉", 59413, 414, 549, 952, 838),
        mouth(s, 523, 436, 891, 652),
        mouth(s, 451, 234, 933, 418),
        late(s, 294, 394, -77, 964),
    )
    yield s.finish(
        "𨬁",
        "金偏の右に二点と巾、撇と縦と点",
        metal(s, 344),
        ink(s.part("丷", 9587, 397, 602, 697, 835), 5, 2),
        s.cross(352, 698, 529, 0.45),
        s.part("巾", 16701, 363, -74, 650, 554),
        s.part("川", 16653, 633, -66, 793, 749, keep=(0,)),
        cap(s, 697, 873, 837),
        s.cross(677, 966, 425, 0.48),
        drop(s, 762, 197, 939, 377),
        s.upright(832, -74, 821),
    )
    yield s.finish(
        "𨬛",
        "艹と水二つ、下に金",
        *paired(s, 76, 943, 638, 831),
        *[ink(s.part("水", 22927, x, 258, x + 438, 613), 7, 6) for x in (46, 509)],
        gold(s, 316),
    )
    yield s.finish(
        "𨬝",
        "士に儿と土、隣に折れと二横、下に金",
        ink(s.part("士", 13958, 37, 647, 464, 841), 2, 4),
        *parted(s, 48, 513, 453, 683),
        *pounds(s, 38, 429, 265, 483),
        bend(s, 498, 313, 964, 794),
        s.cross(486, 716, 642, 0.44),
        s.cross(477, 696, 499, 0.46),
        ink(s.stroke("㇓", 381, 313, 655, 763), 8, 4),
        gold(s, 344),
    )
    yield s.finish(
        "𨭁",
        "金偏、大に点と撇、下に人と水",
        metal(s, 393),
        broad(s, 494, 395, 958, 842),
        drop(s, 425, 536, 568, 676),
        ink(s.stroke("㇒", 790, 519, 941, 679), 8, 4),
        shelter(s, 241, 591, 360, 981),
        ink(s.part("氺", 22934, 386, -77, 945, 367), 3, 3),
    )
    yield s.finish(
        "𨭂",
        "金偏、冖の上に一、中は縦と四つの人",
        metal(s, 395),
        s.cross(459, 951, 754, 0.58),
        veil(s, 396, 451, 962, 650),
        s.upright(650, -76, 770),
        *parade(s, 407, -47, 962, 479, 49),
    )
    yield s.finish(
        "𨭄",
        "金偏、甲に十を二つ、下に八",
        metal(s, 375),
        s.part("田", 26957, 433, 403, 899, 819),
        solid(640, 123, 702, 446),
        *plus(s, 382, 264, 592, 416, 149, 51),
        *plus(s, 741, 264, 947, 416, 149, 51),
        s.cross(351, 961, 105, 0.6),
        s.part("共", 10923, 349, -75, 954, 77, keep=(0, 1)),
    )
    yield s.finish(
        "𨭅",
        "金偏、山と亠に厶、下に冉",
        metal(s, 396),
        s.part("山", 15875, 432, 649, 932, 834),
        bar(s, 409, 517, 963, 655),
        ink(mu(s, 434, 388, 944, 532), 7, 5),
        s.part("冉", 10954, 388, -78, 955, 378),
    )
    yield s.finish(
        "𨭇",
        "金偏、四つの人と中縦、下に二",
        metal(s, 386),
        cap(s, 415, 941, 834),
        s.upright(650, -47, 760),
        *parade(s, 395, 182, 960, 707, 51),
        s.cross(426, 898, 128, 0.55),
        s.cross(381, 959, -47, 0.62),
    )
    yield s.finish(
        "𨭓",
        "金偏、土と戈の中に吉",
        metal(s, 359),
        s.part("哉", 12225, 362, -79, 968, 841, keep=(0, 1)),
        s.part("吉", 11944, 372, -40, 719, 507),
    )
    yield s.finish(
        "𨭞",
        "亡と口、下は月、金と凡",
        ink(s.part("亡", 9732, 61, 589, 934, 831), 3, 4),
        mouth(s, 147, 368, 858, 573),
        s.part("月", 20657, 42, -78, 296, 363),
        gold(s, 328, 289, -40, 653),
        s.part("凡", 11094, 607, -52, 961, 358),
    )
    yield s.finish(
        "𨭾",
        "金偏、臼の下に風構えと水",
        metal(s, 391),
        s.part("臼", 33186, 436, 480, 904, 834),
        s.part("風", 44099, 371, -78, 967, 493, keep=(3,)),
        ink(s.part("氺", 22934, 484, -53, 814, 377), 5, 4),
    )
    yield s.finish(
        "𨮚",
        "金偏、耂にヨとコ、下に口を二つ",
        metal(s, 381),
        ink(s.part("耂", 32124, 399, 483, 940, 837), 5, 2),
        ink(s.part("彐", 17321, 515, 329, 860, 536), 5, 3),
        s.post(440, 78, 402),
        s.bend(482, 846, 285, 343, 52),
        solid(474, 110, 906, 138),
        s.cross(451, 938, 105, 0.46),
        s.post(550, 183, 294, 50),
        s.cross(551, 839, 185, 0.45),
        s.cross(560, 815, 247, 0.4),
        mouth(s, 447, -73, 899, 84),
    )
    yield s.finish(
        "𨮯",
        "金偏。戈に大と口。壬の頭は左払い、下は右上がり",
        metal(s, 361),
        sloping_head(s, 394, 649, 673, 838),
        opening(s, 403, 325, 686, 514),
        narrow(s, 384, 12, 685, 291),
        lance(s, 377, -75, 971, 838),
    )
    yield s.finish(
        "𨮷",
        "金偏、止に四つの人と下の横",
        metal(s, 395),
        s.part("止", 22572, 412, 562, 969, 831),
        s.upright(649, -34, 507),
        *parade(s, 401, 17, 954, 515, 51),
        s.cross(375, 957, -43, 0.58),
    )
    yield s.finish(
        "𨮾",
        "金偏、士、三横、田、口と寸",
        metal(s, 359),
        ink(s.part("士", 13958, 375, 610, 941, 835), 3, 3),
        s.cross(363, 959, 511, 0.54),
        s.part("田", 26957, 431, 275, 907, 491),
        s.cross(368, 961, 219, 0.55),
        mouth(s, 417, -50, 603, 194),
        ink(s.part("寸", 15671, 606, -79, 949, 219), 4, 4),
    )
    yield s.finish(
        "𨯡",
        "金偏、人の下を分け四つの交差を収める",
        metal(s, 357),
        shelter(s, 552, 843, 361, 963),
        s.cross(469, 858, 559, 0.42),
        s.cross(363, 966, 409, 0.54),
        s.upright(633, -74, 579),
        s.stroke("㇒", 356, 396, 593, 537),
        drop(s, 709, 416, 946, 542),
        box(s, 408, -69, 937, 422),
        *[p for x in (487, 709) for p in crosses(s, x, 22, x + 133, 365)],
    )
    yield s.finish(
        "𨰅",
        "金偏、鹿の下の比を二段に重ね、一番下に匕",
        metal(s, 354),
        *antlers(s),
        *[ink(s.part("比", 22767, 468, y, 948, y + 160), 5, 6) for y in (102, 291)],
        ink(s.part("匕", 11567, 474, -58, 947, 79), 7, 6),
    )


def facing(s):
    return [
        *tight(s, 391, 446, 620, 815),
        solid(549, 345, 610, 493),
        *tight(s, 698, 440, 942, 815),
        solid(698, 347, 751, 508),
        s.post(404, 179, 443, 54),
        s.post(851, 188, 441, 54),
        solid(421, 216, 592, 244),
        solid(703, 216, 882, 244),
        s.post(532, -16, 258, 60),
        s.post(703, -16, 258, 60),
    ]
