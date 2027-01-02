"""角 compounds, stacked pairs and the first 言 variants."""

from .alternates import END, line, remap, start
from .crossed_hands import again
from .forests import crosses
from .fragments import fit, solid
from .frog_forms import body as frog_body
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .outstretched import broad
from .pits import pit
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .squares import box
from .sunshine import sun
from .views import right


def three_sweeps(s, x):
    p = s.glyph("蘙", 35596)[5]
    edge = [start(398, 235), *p[5:16], line(266, 264), line(272, 235), END]
    edge = remap(
        edge,
        lambda u, v: (
            x + 124 + round((u - 398) * 0.84)
            if u <= 459
            else x + 175 + round((u - 459) * 0.64),
            v if v < 0 else round(v * 0.83),
        ),
    )
    edge[2:7] = remap(
        edge[2:7], lambda u, v: (max(u, x + 64), v - 18 if v >= -36 else v)
    )
    blade = [*p[:4], END]
    strokes = [
        ink(fit([blade], x + 4, y, x + 103, y + 74), 6, 3)[0] for y in (103, 38, -25)
    ]
    for path in strokes:
        path[3:4] = remap(path[3:4], lambda u, v: (u + 24, v + 9))
    return [edge, *strokes]


def horn_left(s, r=442):
    return s.part("觔", 37407, 39, -77, r, 835, keep=(1, 2, 3, 4, 5, 6))


def said(s, r=418):
    return s.part("訁", 37505, 39, -74, r, 819)


def word(s, t=483, x=60, b=-71, r=932):
    return s.part("言", 37503, x, b, r, t)


def tips(s, x=65, b=-77, r=937, t=399):
    return s.part("觠", 37435, x, b, r, t, keep=(2, 3, 4, 5, 6, 7))


def old(s, x, b, r, t):
    return s.part("咸", 12203, x, b, r, t)


def counted(s, x, b, r, t):
    return [mouth(s, x, b + 48, r, t), s.stroke("㇀", x - 48, b - 4, r + 35, b + 44)]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧢏",
        "止と厓の横に見",
        s.part("止", 22572, 44, 576, 501, 831),
        s.part("厂", 11750, 48, -64, 492, 529),
        s.part("圭", 13250, 169, -48, 462, 408),
        right(s, 473),
    )
    yield s.finish(
        "𧢚",
        "難の左と土の横に見",
        s.part("廿", 17159, 49, 568, 561, 824),
        s.part("央", 14065, 48, 164, 555, 562),
        drop(s, 70, 198, 162, 288),
        ink(s.stroke("㇒", 438, 224, 535, 311), 7, 4),
        s.part("土", 13234, 61, -54, 521, 141),
        right(s, 503),
    )
    yield s.finish(
        "𧢣",
        "棥の下の又と㐄に見を添える",
        *[ink(s.part("木", 20718, x, 364, x + 158, 813), 7, 4) for x in (46, 406)],
        *crosses(s, 207, 389, 404, 807),
        again(s, 47, -53, 298, 301),
        s.part("㐄", 2450, 276, -78, 558, 317),
        right(s, 533),
    )
    yield s.finish(
        "𧢪",
        "丷と日と小に頁と見を並べる",
        drop(s, 60, 672, 164, 804),
        ink(s.stroke("㇒", 215, 662, 334, 825), 9, 4),
        sun(s, 280, 649, 78, 308),
        ink(s.part("小", 15709, 43, -72, 318, 268), 6, 3),
        s.part("頁", 43856, 345, -66, 658, 815),
        right(s, 647),
    )
    yield s.finish(
        "𧢮",
        "二つの丙と鹿に見を並べる",
        *[s.part("丙", 9549, x, 501, x + 254, 824) for x in (48, 322)],
        s.part("鹿", 46714, 40, -75, 531, 493),
        right(s, 552),
    )
    top = s.part("雚", 43244, 32, 269, 610, 684, keep=(1, 2, 3, 4, 5, 6, 7))
    top[1][6:9] = remap(top[1][6:9], lambda x, y: (x, y - 13))
    yield s.finish(
        "𧢯",
        "雚の下は三つの鉤。鉤ごとに左払いを三本。右に見",
        top,
        s.upright(178, 688, 832),
        s.upright(402, 690, 832),
        solid(50, 733, 198, 762),
        s.cross(439, 598, 733, 0.51),
        *[three_sweeps(s, x) for x in (31, 229, 427)],
        right(s, 601),
    )

    yield s.finish(
        "𧣘",
        "角の横に斜めの横画と巾と左払い",
        horn_left(s, 430),
        cap(s, 440, 912, 766),
        s.upright(651, -72, 834),
        box(s, 459, 141, 929, 568),
        s.stroke("㇒", 399, -64, 714, 400),
    )
    yield s.finish(
        "𧤄",
        "角に二つの小の上半と光の脚",
        horn_left(s, 391),
        s.part("兀", 10840, 405, -70, 963, 378),
        s.upright(644, 308, 831),
        *[
            ink(s.part("从", 9805, x, 403, x + 198, 722, keep=(1,)), 10, 4)
            for x in (415, 738)
        ],
    )
    yield s.finish(
        "𧤑",
        "臼と大の下に角",
        s.part("臼", 33186, 126, 578, 856, 823),
        ink(broad(s, 361, 47, 954, 566), 3, 5),
        tips(s, 63, -76, 918, 456),
    )
    yield s.finish(
        "𧤧",
        "角の横の虍に殳",
        horn_left(s, 375),
        *tiger(s, 367, 953, 833, 385),
        s.part("殳", 22694, 478, -68, 959, 343),
    )
    yield s.finish(
        "𧤫",
        "角の横の厂と虍の下に人",
        horn_left(s, 352),
        s.part("𠂆", 59411, 337, -76, 936, 821),
        *tiger(s, 464, 951, 698, 287),
        ink(s.part("人", 9779, 586, -65, 959, 275), 6, 5),
    )
    yield s.finish(
        "𧤳",
        "角と妻と才",
        horn_left(s, 328),
        s.part("妻", 14358, 323, -66, 635, 827),
        s.upright(783, -74, 833),
        s.cross(648, 951, 538, 0.67),
        ink(s.stroke("㇓", 606, 52, 806, 556), 9, 7),
    )
    yield s.finish(
        "𧥀",
        "或に口と一を足し下に角",
        s.part("或", 18544, 55, 339, 949, 834, keep=(1, 4)),
        *counted(s, 128, 478, 376, 651),
        *counted(s, 121, 267, 333, 442),
        tips(s, 83, -72, 916, 254),
    )
    yield s.finish(
        "𧥑",
        "二つの或を互い違いに重ねて下に角",
        ink(s.part("或", 18544, 47, 539, 947, 834), 2, 4),
        [
            remap(p, lambda x, y: (995 - x, 794 - y))
            for p in s.part("或", 18544, 45, 274, 948, 552)
        ],
        tips(s, 81, -72, 905, 239),
    )
    yield s.finish(
        "𧥕",
        "角偏に此と黽",
        horn_left(s, 389),
        s.part("此", 22574, 384, 570, 956, 833),
        frog_body(s, 418, -69, 932, 559),
    )
    yield s.finish(
        "𧥙",
        "咸二つの下に角、右に攴",
        *[old(s, 52, y, 575, y + 252) for y in (300, 573)],
        tips(s, 46, -72, 549, 284),
        s.part("攴", 19896, 552, -75, 953, 804),
    )
    yield s.finish(
        "𧥚",
        "二つの咸と攴の下に角",
        *[old(s, 43, y, 495, y + 409) for y in (-61, 411)],
        s.part("攴", 19896, 518, 358, 959, 837),
        tips(s, 515, -70, 951, 385),
    )
    yield s.finish("𧥞", "言に一本の縦画", said(s, 660), s.upright(824, -74, 833))
    yield s.finish(
        "𧥨",
        "言偏に二本の縦を通す横画と曲がり",
        said(s, 375),
        s.stroke("㇄", 471, -57, 950, 829),
        s.upright(733, 141, 823),
        s.cross(343, 960, 426),
    )
    yield s.finish(
        "𧥪",
        "言偏の横と縦に左の払いと横を交差",
        said(s, 385),
        s.cross(419, 952, 738),
        solid(697, -64, 759, 763),
        remap(s.upright(450, 152, 692), lambda x, y: (x + round((y - 152) * 0.08), y)),
        s.cross(466, 943, 305),
    )
    yield s.finish(
        "𧥻",
        "勹の内に二と五画の言",
        s.part("勹", 11526, 33, -63, 960, 834),
        s.cross(286, 751, 525, 0.63),
        s.cross(229, 745, 428, 0.63),
        word(s, 408, 87, 71, 738),
    )
    yield s.finish(
        "𧥽",
        "二と八の下に言",
        s.cross(163, 897, 786, 0.69),
        s.cross(68, 961, 658, 0.78),
        *out(s, 43, 470, 947, 674),
        word(s, 469, 67, -71, 949),
    )
    yield s.finish(
        "𧦇",
        "夕の中に二つの点を入れ言を添える",
        s.stroke("㇒", 51, 181, 317, 825),
        s.cross(254, 471, 657, 0.66),
        s.stroke("㇓", 62, -71, 495, 672),
        drop(s, 140, 138, 279, 317),
        drop(s, 226, 357, 346, 519),
        word(s, 821, 519, -65, 957),
    )
    yield s.finish(
        "𧦏",
        "言偏に斜めの横と冂を抜ける曲がり",
        said(s, 392),
        cap(s, 395, 903, 744),
        box(s, 437, 126, 902, 504),
        s.stroke("㇟", 611, -50, 949, 834),
    )
    yield s.finish(
        "𧦙",
        "又を入れた凵と言",
        pit(s, 144, 856, 823, 496),
        again(s, 240, 594, 725, 791),
        word(s, 500),
    )
    yield s.finish(
        "𧦮",
        "言偏に折れを二つ重ねて又を置く",
        said(s, 383),
        s.bend(441, 803, 428, 746),
        s.post(452, 291, 559),
        solid(499, 458, 835, 488),
        again(s, 426, -67, 952, 352),
    )
    yield s.finish(
        "𧦸",
        "干と冂の中の言",
        s.cross(141, 864, 767),
        s.cross(36, 959, 644),
        solid(452, 486, 517, 784),
        box(s, 129, -65, 881, 510),
        word(s, 429, 233, 6, 734),
    )
    yield s.finish(
        "𧨁",
        "羊の下の左払いと内の言",
        s.part("䒑", 7005, 129, 635, 884, 837),
        s.cross(151, 882, 548, 0.67),
        solid(463, 491, 527, 664),
        s.cross(38, 961, 459, 0.66),
        s.stroke("㇓", 58, -67, 292, 474),
        word(s, 405, 282, -71, 939),
    )
    yield s.finish(
        "𧨙",
        "言偏の右は左に十と提。曲がりの内側に縦を一本、横を二本",
        said(s, 359),
        s.upright(436, 175, 796, 55),
        s.cross(345, 601, 550, 0.5),
        ink(s.stroke("㇀", 328, 131, 598, 257), 4, 7),
        remap(
            s.stroke("㇟"),
            lambda x, y: (
                x + 371 if x < 310 else 683 + round((x - 306) * 0.531),
                y - 97
                if y < 130
                else round(33 + (y - 130) * 0.60)
                if y <= 311
                else y + 94,
            ),
        ),
        s.upright(777, 247, 776, 55),
        s.cross(683, 948, 542, 0.49),
        s.cross(694, 958, 225, 0.53),
    )
