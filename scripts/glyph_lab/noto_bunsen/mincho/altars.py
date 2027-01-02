"""Ancient forms of 示, footprints, and grain."""

from .alternates import curve, line, remap, shift
from .bends import flick
from .bowstrings import grip
from .brine import panel, salt_boxes
from .crossed_hands import again, mu
from .crosses import plus, upper
from .estuaries import mark, top
from .extension_a import crossed_mark, double_slant
from .farms import plot
from .filaments import thread
from .forests import work
from .fragments import fit, solid
from .lips import drop
from .mansions import house
from .mouths import mouth
from .pits import pit
from .roots import wrap
from .singles import Drawing, collect, ink
from .sprouts import mountain, shelter
from .squares import box
from .strides import veil
from .summer import foot as below
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from folds(s)
    yield from hands(s)
    yield from repeated(s)
    yield from cages(s)
    yield from grain(s)
    yield from more(s)
    yield from truth(s)
    yield from tracks(s)
    yield from frames(s)
    yield from rice(s)


def altar(s, r=405, bar=True):
    return s.part(
        "禌",
        28841,
        34,
        -77,
        r,
        815 if bar else 805,
        keep=(0, 1, 2, 4) if bar else (0, 1, 4),
    )


def first(s):
    yield s.finish(
        "𥙏",
        "示の下四画、右に山と个",
        altar(s, 424, False),
        fit(mountain(s), 452, 485, 933, 833),
        s.part("个", 9570, 403, -77, 965, 527),
    )
    yield s.finish(
        "𥙤",
        "示偏、上に一、下を巳の中に七とする",
        altar(s),
        s.cross(430, 958, 747, 0.49),
        s.bend(489, 818, 421, 619, 59),
        solid(474, 450, 841, 477),
        fit([wrap(s, 457, 651)], 471, -48, 953, 638),
        ink(s.part("七", 9515, 576, 104, 910, 401), 4, 7),
    )
    yield s.finish(
        "𥙯",
        "示偏、乃の内に古",
        altar(s, 361),
        surrounding(s),
        s.part("古", 11899, 532, 55, 814, 557),
    )
    yield s.finish(
        "𥙰",
        "示偏、气の中に土",
        altar(s, 358),
        short_breath(s),
        ink(s.part("土", 13234, 405, -27, 743, 358), 7, 6),
    )


def short_breath(s):
    p, q, r = s.part("气", 22880, 376, -71, 959, 832)

    def sweep(x, y):
        h = max(0, 660 - y)
        return x - h // 15, y + (h // 4)

    return ink([p, remap(q, sweep), r], 5, 4)


def surrounding(s):
    p = s.part("乃", 9602, 357, -76, 972, 796)[0]
    return (
        p[:2]
        + shift(p[2:3], -93, 0)
        + [
            curve((454, 484), (453, 147), (316, -55)),
            line(330, -69),
            curve((513, 100), (520, 450), (513, 726)),
        ]
        + p[6:7]
        + [
            curve((753, 652), (749, 596), (737, 551)),
            curve((751, 543), (770, 544), (790, 550)),
            line(797, 602),
            line(899, 602),
            curve((891, 328), (875, 59), (852, 29)),
        ]
        + p[12:18]
        + [curve((918, 20), (937, 206), (944, 593))]
        + shift(p[19:22], 0, 150)
        + [line(800, 632), curve((807, 662), (812, 685), (813, 711))]
        + p[24:]
    )


def outer(s, b=389):
    return [s.bend(382, 866, b, 767, 57), solid(450, b + 36, 900, b + 63)]


def nested(s):
    return [
        *outer(s),
        s.bend(453, 737, 516, 674, 55),
        solid(456, 534, 773, 560),
        s.post(423, -77, 459, 55, True),
        s.cross(452, 966, -14, 0.52),
        s.post(561, 109, 336, 53, True),
        *[s.cross(590, r, y, 0.44) for y, r in ((296, 857), (152, 878))],
    ]


def folds(s):
    yield s.finish(
        "𥙸", "示偏、右は二重の折れを上と下に置く", altar(s, 350), *nested(s)
    )
    yield s.finish(
        "𥚍",
        "示偏、尸の中に句",
        altar(s, 331),
        s.part("尸", 15778, 328, -75, 938, 811),
        s.part("句", 11900, 481, -75, 968, 544),
    )
    yield s.finish(
        "𥚞",
        "示偏、𦥑の間に縦",
        altar(s),
        *[
            fit([p], x, 111, x + 178, 737)
            for x, p in zip((421, 735), s.glyph("𦥑", 60853), strict=True)
        ],
        s.upright(636, -77, 841),
    )


def triplet(s, wide):
    x, r = (124, 885) if wide else (42, 446)
    b = 616 if wide else 603
    return [
        mu(s, x, b, r, 840),
        *[
            ink(mu(s, a, 386, a + (336 if wide else 184), 588), 4, 3)
            for a in ((91, 587) if wide else (43, 263))
        ],
    ]


def posts(s, x, b, r, t):
    return [
        s.part("川", 16653, x, b, x + 115, t, keep=(0,)),
        s.upright(r - 66, b, t, 53),
        ink(s.part("示", 28686, x + 112, b + 10, r - 96, t - 5), 5, 2),
    ]


def hands(s):
    yield s.finish(
        "𥚪",
        "左右と上の厶に縦、下は払いと示と縦",
        *triplet(s, True),
        s.upright(470, 391, 615),
        *posts(s, 64, -73, 939, 368),
    )
    yield s.finish(
        "𥛀",
        "示偏、彐の下に冖と儿と又",
        altar(s, 349),
        s.bend(411, 810, 548, 795),
        solid(408, 584, 827, 612),
        s.cross(349, 959, 681, 0.47),
        veil(s, 372, 387, 972, 551),
        ink(s.stroke("㇓", 393, 271, 614, 497), 5, 6),
        fit([wrap(s, 525, 499)], 695, 310, 951, 505),
        again(s, 354, -78, 953, 258),
    )
    yield s.finish(
        "𥛃",
        "示偏、上を三横画に縦、下は厂の中にヨ",
        altar(s, 343),
        s.post(429, 553, 788, 53, True),
        *[s.cross(453, 771, y, 0.44) for y in (560, 656, 751)],
        s.upright(849, 437, 835),
        s.part("川", 16653, 340, -78, 520, 509, keep=(0,)),
        solid(457, 465, 869, 492),
        s.bend(561, 846, -78, 355),
        solid(565, 161, 874, 188),
        solid(565, -28, 887, -2),
    )


def works(s, hook):
    return [
        *outer(s, 404),
        *work(s, 457, 519, 811, 709),
        s.post(419, 54 if hook else -67, 486, 56, True),
        *work(s, 516, 175 if hook else 133, 849, 360),
        ink(s.stroke("㇆", 456, -73, 947, 121), 3, 5)
        if hook
        else s.cross(451, 964, -18, 0.53),
    ]


def ten(s):
    *a, p = s.part("旬", 20203, 382, 395, 977, 836)
    return [fit(a, 525, 459, 792, 690), p]


def repeated(s):
    yield s.finish("𥛇", "示偏、二つの工と下の折れ鉤", altar(s, 336), *works(s, True))
    yield s.finish(
        "𥛈", "示偏と二重の工を包む二つの折れ", altar(s, 345), *works(s, False)
    )
    yield s.finish(
        "𥛠",
        "示の下四画、右は旬と旦",
        altar(s, 389, False),
        *ten(s),
        sun(s, 54, 356, 483, 908),
        s.cross(395, 964, -38, 0.55),
    )


def cages(s):
    yield s.finish(
        "𥛡",
        "示偏、囲みの内側に二本の左払いを交差させ、下に土",
        altar(s),
        *upper(s, 612, 663, 958, 841),
        mouth(s, 467, 312, 931, 720),
        ink(fit([crossed_mark()], 543, 408, 828, 627), 1, 1),
        s.upright(642, -10, 291, 61),
        s.cross(432, 910, 134, 0.54),
        s.cross(371, 969, -35, 0.62),
    )
    yield s.finish(
        "𥛿",
        "示偏、㢴の囲みの内側を二本の左払いにし、下に土",
        altar(s, 370),
        fit(double_slant(s.glyph, small=True), 417, 181, 958, 825),
        s.upright(633, -21, 196, 55),
        s.cross(435, 893, 73, 0.50),
        s.cross(374, 969, -44, 0.62),
    )
    yield s.finish(
        "𥜑",
        "示偏、中央の土の左右に口と又、下に田",
        altar(s, 329),
        *plus(s, 367, 699, 934, 839, 352, 55),
        s.cross(343, 980, 341, 0.54),
        mouth(s, 380, 412, 579, 630),
        ink(s.part("又", 11858, 716, 427, 948, 632), 11, 8),
        plot(s, 415, -77, 928, 308),
    )


def grain(s):
    yield s.finish(
        "𥜢",
        "示偏、广の中に幺を二つ、下に君",
        altar(s, 320),
        fit(house(s), 301, -75, 969, 835),
        *[ink(thread(s, x, 423, x + 218, 648), 5, 5) for x in (465, 725)],
        s.part("君", 11967, 433, -77, 955, 394),
    )
    yield s.finish(
        "𥜣",
        "示偏、耂に折れ三段、下に口と横鉤",
        altar(s, 331),
        *plus(s, 407, 742, 830, 839, 657, 56),
        s.cross(352, 955, 641, 0.53),
        ink(s.stroke("㇒", 342, 472, 895, 831), 3, 5),
        s.bend(575, 841, 400, 576, 48),
        solid(571, 440, 875, 468),
        s.cross(602, 802, 501, 0.35),
        solid(630, 382, 681, 463),
        s.cross(562, 807, 365, 0.4),
        s.post(455, 51, 450, 54, True),
        s.cross(463, 831, 295, 0.44),
        s.stroke("㇆", 476, -77, 955, 260),
        mouth(s, 492, 41, 790, 197),
    )
    yield s.finish(
        "𥜨",
        "示偏、凵に左右の丰、下は豆",
        altar(s, 374),
        pit(s, 432, 948, 817, 468),
        *[s.part("丰", 9576, x, 511, x + 178, 836) for x in (501, 713)],
        s.part("豆", 38628, 392, -34, 977, 462),
    )


def more(s):
    yield s.finish(
        "𥜩",
        "示偏、昌の下を厂と直にする",
        altar(s, 343),
        s.part("昌", 20253, 441, 389, 938, 817),
        s.part("厂", 11750, 321, -79, 968, 373),
        s.part("目", 27746, 518, -25, 925, 170),
        s.cross(462, 969, -41, 0.49),
        s.upright(664, 154, 288, 53),
        s.cross(485, 923, 210, 0.37),
    )
    yield s.finish(
        "𥜯",
        "示偏、鹵の下に日と子",
        altar(s, 390),
        panel(s, 417, 411, 956, 840),
        ink(s.part("日", 20195, 470, 180, 883, 390), 1, 5),
        ink(s.part("㫗", 4334, 412, -78, 951, 163, keep=(3,)), 1, 3),
    )
    yield s.finish(
        "𥜸",
        "示偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        altar(s, 353),
        *salt_boxes(s, 389, 953, 422, 837),
    )


def truth(s):
    yield s.finish(
        "𥜷",
        "三つの厶に挟まれた示、右に眞と夊",
        *triplet(s, False),
        *posts(s, 34, -70, 461, 384),
        s.part("眞", 27817, 470, 262, 969, 835),
        below(s, 275, 446, -77, 965),
    )
    yield s.finish(
        "𥜹",
        "二つの工と示、右は眞と夊",
        fit(collect(works(s, False)), 37, 260, 466, 820),
        s.part("示", 28686, 31, -74, 461, 234),
        s.part("眞", 27817, 480, 270, 978, 837),
        below(s, 274, 469, -77, 971),
    )


def track(s, t=357):
    p = s.glyph("禸", 28931)[0]
    return fit(
        [p[:2] + [line(48, 645), line(56, 611), line(121, 611)] + p[4:]],
        61,
        -78,
        920,
        t,
    )


def middle(s):
    return [mouth(s, 208, 279, 827, 563), mark(s, 309, 367, 702, 501), track(s, 339)]


def tracks(s):
    yield s.finish(
        "𥜼",
        "人と二点の下に禸",
        shelter(s, 441, 839),
        drop(s, 284, 404, 420, 572),
        ink(s.stroke("㇒", 622, 399, 764, 566), 11, 5),
        track(s, 482),
    )
    yield s.finish(
        "𥝁",
        "巛、囲いの交差、禸",
        ink(s.part("巛", 16651, 208, 578, 838, 836), 4, 4),
        *middle(s),
    )
    yield s.finish(
        "𥝄",
        "左右の折れ、囲いの交差、禸",
        *[pit(s, x, x + 256, 806, 581) for x in (202, 572)],
        *middle(s),
    )
    yield s.finish(
        "𥝅", "臼、囲いの交差、禸", s.part("臼", 33186, 156, 571, 869, 838), *middle(s)
    )


def frames(s):
    yield s.finish(
        "𥝈",
        "𦥑の内を囟に、下に禸",
        fit(collect(top(s, 344)), 104, 317, 903, 842),
        track(s, 367),
    )
    yield s.finish(
        "𥝋",
        "𦥑を上下二段、内に囟、下に禸",
        *[v for b in (302, 572) for v in grip(s, 100, 904, b, b + 256)],
        mouth(s, 341, 294, 698, 780),
        mark(s, 420, 423, 586, 689),
        fit([flick(s, 508, 739)], 464, 754, 586, 844),
        track(s, 342),
    )


def stalk(s, r=420):
    return s.part("穂", 29171, 31, -76, r, 833, keep=(9,))


def rice(s):
    yield s.finish(
        "𥞗",
        "禾偏、大の内に冂を重ねる",
        stalk(s, 378),
        s.cross(413, 958, 706, 0.56),
        box(s, 451, 208, 937, 609),
        *apron(s),
    )
    yield s.finish(
        "𥞯",
        "禾偏、中央から縦と二つの横、左右に払いと点",
        stalk(s, 370),
        s.upright(629, -78, 840),
        s.cross(396, 965, 642, 0.6),
        s.cross(395, 968, 219, 0.56),
        ink(s.stroke("㇒", 403, 294, 556, 595), 9, 5),
        drop(s, 740, 312, 913, 578),
    )
    yield s.finish(
        "𥞻",
        "禾偏、右は丿と縦と点、冂に払いと点",
        stalk(s, 380),
        ink(s.part("㡀", 3639, 370, -73, 960, 817), 4, 3),
    )
    yield s.finish(
        "𥟃",
        "上に卜を置き厂の内に口と禾",
        *upper(s, 484, 680, 908, 838),
        s.part("厂", 11750, 54, -78, 963, 743),
        mouth(s, 275, 454, 918, 649),
        s.part("禾", 28945, 215, -75, 955, 434),
    )


def apron(s):
    return [
        remap(
            s.part("川", 16653, 356, -73, 750, 829, keep=(0,))[0],
            lambda x, y: (x + 24 if 580 < x < 650 else x, y),
        ),
        ink(s.stroke("㇏", 666, -69, 958, 478), 7, 4),
    ]
