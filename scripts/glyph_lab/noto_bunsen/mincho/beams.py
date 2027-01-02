"""Roof strokes, trees and cursive forms."""

from .alternates import END, curve, line, shift, start
from .compact import cell
from .crooks import dyad
from .crossed_hands import again
from .filaments import thread
from .forests import foot
from .fragments import fit, solid
from .granaries import cross_piece
from .knots import book
from .lips import drop
from .moonlight import wood
from .outstretched import branches
from .partners import people
from .prods import knock
from .pulses import heart
from .relics import bone, weapon
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .squares import box
from .strides import veil
from .towns import slope


def double_deer(s, x=34, r=570):
    p = s.glyph("麗", 46789)[4]
    reduced = (
        [start(133, 516)]
        + p[21:38]
        + [line(637, 485), line(637, 558), line(567, 576), line(567, 485)]
        + p[4:6]
        + [END]
    )
    w = (r - x) // 2
    a = s.glyph("内", 10949)[0]
    a = a[:9] + [curve((439, 462), (364, 317), (245, 213)), line(260, 192)] + a[11:]
    return [
        fit(
            [reduced] + list(s.part("麗", 46789, keep=(6, 7, 8, 9, 10, 11, 12))),
            x,
            -79,
            r,
            550,
        ),
        *[ink(fit([a], z + 15, 577, z + w - 22, 781), 4, 2) for z in (x, x + w)],
        *[s.cross(z, z + w - 7, 766, 0.41) for z in (x, x + w)],
    ]


def axe(s, x, b, r, t):
    bar = round(0.65 * t + 0.35 * b)
    return [
        cap(s, x + 79, r - 60, t),
        ink(s.stroke("㇓", x, b, x + 146, t - 79), 14, 2),
        s.cross(x + 113, r, bar, 0.55),
        s.cross(x + 107, r, bar - (t - b) // 6, 0.57),
        s.post(x + (r - x) * 6 // 10, b, bar - (t - b) // 6 + 17),
    ]


def cursive(s):
    p = s.glyph("ち", 1499)[0]
    left = (
        p[:2]
        + [
            curve((296, 402), (180, 319), (147, 266)),
            curve((117, 245), (91, 213), (94, 197)),
            curve((99, 169), (132, 157), (154, 157)),
            curve((175, 157), (183, 164), (221, 183)),
            curve((306, 227), (423, 275), (507, 279)),
            curve((540, 276), (532, 264), (506, 248)),
            curve((441, 197), (271, 103), (271, 9)),
            curve((271, -32), (303, -68), (436, -68)),
            curve((599, -68), (687, -49), (687, -23)),
            curve((687, 9), (647, 18), (625, 15)),
            curve((495, -13), (334, -17), (334, 25)),
            curve((334, 108), (545, 201), (620, 225)),
            curve((701, 250), (630, 332), (552, 332)),
            curve((446, 332), (347, 297), (277, 266)),
            curve((252, 254), (238, 261), (261, 289)),
            curve((318, 364), (359, 436), (388, 533)),
        ]
        + p[16:]
    )
    right = [
        start(267, 524),
        line(337, 531),
        curve((357, 342), (299, 181), (103, 53)),
        line(113, 34),
        curve((282, 112), (394, 250), (405, 408)),
        curve((548, 386), (616, 366), (590, 173)),
        curve((569, 4), (539, -12), (505, 1)),
        line(404, 31),
        line(395, 8),
        curve((482, -21), (494, -79), (545, -79)),
        curve((634, -79), (670, 98), (670, 258)),
        curve((670, 414), (514, 435), (408, 440)),
        line(395, 535),
    ] + p[16:]
    return [fit([left], 44, -56, 448, 822), ink(fit([right], 484, -77, 957, 831), 2, 2)]


def sides(s):
    yield s.finish("𭤓", "麗の鹿の上に二つの内。右に攵", *double_deer(s), knock(s, 550))
    yield s.finish(
        "𭤛",
        "二つの幺に言、下に文",
        thread(s, 33, 308, 275, 821),
        thread(s, 710, 308, 961, 823),
        s.part("言", 37503, 286, 315, 689, 835),
        s.part("文", 20020, 41, -75, 959, 363),
    )
    yield s.finish("𭤟", "斤の横を二つにする", *axe(s, 89, -75, 924, 808))
    yield s.finish(
        "𭤥",
        "旧の下に匂、右に斤と一",
        s.part("旧", 20197, 76, 469, 460, 813),
        s.part("匂", 11537, 42, -70, 466, 447, keep=(1,)),
        ink(s.part("匂", 11537, 147, 45, 350, 267, keep=(0,)), 7, 4),
        *axe(s, 461, -75, 951, 832),
    )
    yield s.finish(
        "𭤪", "左は斜めに折って左に払い、右は方のくずし字に類する形", *cursive(s)
    )
    yield s.finish(
        "𭥘",
        "勹に交差、下に日",
        s.part("勹", 11526, 41, 318, 913, 836),
        *cross_piece(s, 163, 362, 667, 629),
        s.part("日", 20195, 207, -74, 873, 288),
    )
    p, h = s.glyph("尺", 15780)
    yield s.finish(
        "𭥜",
        "尺の中に日",
        fit(
            [
                p[:6]
                + [curve((560, 263), (727, 198), (882, 125))]
                + shift(p[7:9], 0, 198)
                + [curve((729, 240), (586, 336), (501, 438))]
                + p[10:],
                h,
            ],
            42,
            102,
            963,
            815,
        ),
        s.part("日", 20195, 284, -78, 675, 319),
    )
    f = s.stroke("㇇")
    l = (
        f[:1]
        + [
            curve((578, 490), (422, 402), (465, 314)),
            curve((582, 123), (570, 29), (321, -150)),
            line(335, -164),
            curve((612, -32), (656, 100), (509, 332)),
            curve((488, 373), (645, 512), (719, 597)),
        ]
        + f[4:]
    )
    r = (
        f[:1]
        + [
            line(477, 352),
            line(585, 138),
            curve((409, 24), (466, -104), (695, -228)),
            line(706, -211),
            curve((493, -26), (587, 51), (703, 96)),
            line(598, 338),
            line(719, 597),
        ]
        + f[4:]
    )
    yield s.finish(
        "𭥟",
        "厶と日の左右に折れた払い",
        fit([l], 50, -54, 293, 783),
        fit([r], 730, -41, 954, 781),
        ink(s.stroke("㇒", 325, 425, 506, 841), 12, 2),
        slope(s, 301, 427, 674, 534),
        drop(s, 551, 420, 733, 681),
        s.part("日", 20195, 340, -73, 716, 365),
    )
    yield s.finish(
        "𭥭",
        "日と勹、勹の中を上とする",
        s.part("日", 20195, 152, 425, 812, 816),
        s.part("勹", 11526, 50, -75, 932, 479),
        s.part("上", 9523, 130, 3, 747, 316),
    )
    yield s.finish(
        "𭦃",
        "左右に二つの横、人の下に日",
        shelter(s, 316, 839),
        *[s.cross(x, x + 195, y, 0.42) for x in (72, 741) for y in (572, 682)],
        s.part("日", 20195, 239, -79, 754, 380),
    )
    yield s.finish(
        "𭦚",
        "百の下に八と日",
        s.part("百", 27573, 57, 463, 939, 837),
        ink(s.stroke("㇒", 63, 147, 438, 508), 12, 4),
        ink(s.stroke("㇏", 575, 155, 931, 510), 8, 5),
        s.part("日", 20195, 231, -78, 772, 299),
    )
    yield s.finish(
        "𭨗",
        "景の右は圖。上の口と横画を縦に結び、下の囬の中央を三分する",
        s.part("景", 20396, 35, -78, 445, 821),
        s.part("囗", 13116, 463, -78, 967, 818),
        cell(s, 581, 499, 786, 669, stem=47),
        s.cross(554, 854, 405, 0.37),
        solid(666, 419, 714, 515),
        cell(s, 553, 105, 827, 350, stem=41),
        solid(631, 118, 673, 337),
        solid(712, 118, 754, 337),
        solid(652, 179, 730, 202),
        solid(652, 251, 730, 274),
    )

    yield s.finish(
        "𭨘",
        "日を貫く曲がった鉤、右上に点",
        s.part("日", 20195, 115, 84, 834, 744),
        s.stroke("㇂", 434, -72, 942, 837),
        drop(s, 589, 723, 735, 829),
    )


def lower(s, t, b):
    p = s.glyph("弓", 17194)[0]
    q = (
        p[:10]
        + [
            curve((787, 145), (770, 12), (731, 16)),
            line(594, 36),
            line(592, 9),
            curve((687, -11), (692, -71), (724, -72)),
            curve((824, -67), (855, 141), (871, 296)),
        ]
        + p[18:]
    )
    return [fit([q], 79, b, 943, t), ink(s.stroke("㇒", 27, b, 491, b + 233), 7, 6)]


def trees(s):
    yield s.finish(
        "𭩠",
        "廿の中に一本の縦、下に木",
        s.upright(226, 430, 812),
        s.upright(715, 430, 814),
        s.cross(63, 943, 667, 0.55),
        s.cross(247, 901, 470, 0.56),
        s.upright(469, 483, 842),
        foot(s, 421),
    )
    yield s.finish(
        "𭩡",
        "木偏、幺の下に縦",
        wood(s, 405),
        s.part("幺", 16889, 420, 286, 956, 824),
        s.post(658, -76, 389, 68),
    )
    yield s.finish(
        "𭩩",
        "木偏に左の縦と提、右に牙と払い",
        wood(s, 335),
        cap(s, 396, 920, 825),
        s.post(403, 180, 736, 59, True),
        slope(s, 331, 51, 610, 262),
        s.stroke("㇖", 432, 289, 958, 574),
        s.upright(710, -76, 681),
        ink(s.stroke("㇒", 395, -69, 746, 526), 10, 6),
    )
    yield s.finish(
        "𭩱",
        "横二本の上に二つの縦、下に木",
        s.upright(220, 375, 833),
        s.upright(723, 380, 829),
        solid(258, 470, 759, 500),
        solid(254, 635, 759, 665),
        foot(s, 449),
    )
    yield s.finish(
        "𭩲",
        "弓の中に払いと鉤、下は木",
        *lower(s, 815, 342),
        s.part("亅", 9693, 299, 325, 565, 619),
        foot(s, 310),
    )
    yield s.finish(
        "𭪖",
        "上に夕と二横と縦と点、下に木",
        s.part("夕", 14028, 39, 304, 472, 839),
        s.upright(651, 279, 823),
        s.cross(483, 935, 645, 0.46),
        s.cross(483, 965, 485, 0.56),
        drop(s, 704, 310, 914, 433),
        foot(s, 321),
    )
    yield s.finish(
        "𭪗",
        "丷の下に弓と払いと縦、下に木",
        *dyad(s, 278, 675, 716, 841),
        *lower(s, 769, 297),
        solid(468, 309, 532, 490),
        foot(s, 276),
    )
    yield s.finish(
        "𭪚",
        "木偏に一と口、二本の縦と払い",
        wood(s, 319),
        s.cross(302, 960, 765, 0.52),
        s.part("口", 11898, 423, 221, 927, 611),
        s.post(543, -79, 779),
        s.post(706, -79, 778),
        ink(s.stroke("㇒", 351, 4, 585, 291), 10, 3),
        ink(s.stroke("㇏", 741, 8, 964, 288), 10, 4),
    )
    for ch in "𭫈𭫘":
        bars = (475, 731) if ch == "𭫈" else (285, 516, 755)
        pos = (535, 228) if ch == "𭫈" else (561, 332)
        yield s.finish(
            ch,
            "中央の縦の左右に人を並べる",
            s.upright(463, -77, 842),
            *[s.cross(60, 949, y, 0.61) for y in bars],
            *[people(s, x, y, x + 259, y + 146) for x in (106, 617) for y in pos],
            ink(s.stroke("㇒", 51, -55, 488, 286), 8, 5),
            ink(s.stroke("㇏", 520, -47, 954, 289), 10, 6),
        )
    yield s.finish(
        "𭫓",
        "木偏に百、下に小の点画と一",
        wood(s, 337),
        s.part("百", 27573, 356, 266, 930, 812),
        s.post(640, -7, 332),
        *dyad(s, 417, 3, 910, 226),
        s.cross(383, 964, -16, 0.54),
    )
    p = s.glyph("午", 11668)[0]
    yield s.finish(
        "𭬁",
        "木偏に二つの午、下に心",
        wood(s, 338),
        fit(
            [
                p[:6]
                + [
                    line(50, 293),
                    line(60, 220),
                    line(466, 326),
                    *p[9:13],
                    line(938, 422),
                    line(938, 454),
                ]
                + p[17:]
            ],
            327,
            273,
            624,
            839,
        ),
        s.part("午", 11668, 651, 273, 964, 839),
        heart(s, 232, 302, 971),
    )
    yield s.finish(
        "𭬑",
        "木の間に夕、下に大と二横と縦",
        *[s.part("木", 20718, x, 402, x + 271, 842) for x in (52, 676)],
        s.part("夕", 14028, 310, 408, 684, 842),
        branches(s, 42, 108, 963, 478),
        s.cross(324, 697, 125, 0.4),
        s.cross(248, 821, 6, 0.51),
        s.upright(453, -73, 273),
    )
    yield s.finish(
        "𭬤",
        "木偏、竹の下に夫と氺",
        wood(s, 332),
        s.part("笑", 29624, 326, 656, 964, 844, keep=(1, 2)),
        s.part("夫", 14061, 282, 196, 970, 635),
        s.part("氺", 22934, 357, -78, 932, 224),
    )
    yield s.finish(
        "𭬺",
        "一の下に巢と冈、右下に冖と夫",
        s.cross(51, 957, 738, 0.63),
        s.part("巢", 16663, 36, -77, 492, 715),
        box(s, 545, 393, 961, 695),
        ink(s.part("㐅", 2451, 653, 451, 859, 608), 11, 6),
        veil(s, 484, 184, 962, 367),
        s.part("夫", 14061, 513, -69, 961, 322),
    )


def more(s):
    p = s.stroke("㇉")
    yield s.finish(
        "𭭘",
        "正の左の縦から下に弓を引く",
        fit(
            [
                shift(s.glyph("正", 22573)[0][:2], 132, 0)
                + s.glyph("正", 22573)[0][2:24]
                + shift(s.glyph("正", 22573)[0][24:], 132, 0)
            ],
            55,
            255,
            950,
            793,
        ),
        fit(
            [
                [start(403, 489), line(351, 231), line(413, 228), line(428, 285)]
                + shift(p[6:18], 0, -128)
                + [line(437, 315), line(478, 490), END]
            ],
            262,
            -68,
            871,
            288,
        ),
    )
    a, p = s.glyph("飛", 44199)
    yield s.finish(
        "𭮖",
        "歹に二つの飛の羽と縦の払い",
        bone(s, 424),
        fit([a], 412, 377, 966, 811),
        fit([p[:7] + p[34:]], 591, -73, 954, 425),
        solid(432, 365, 669, 393),
        ink(s.stroke("㇓", 418, -76, 615, 679), 13, 4),
    )
    yield s.finish(
        "𭮭",
        "尸の中に二、右に口と又",
        s.part("尸", 15778, 37, -73, 464, 814),
        s.cross(144, 425, 311, 0.45),
        s.cross(136, 404, 115, 0.46),
        s.part("口", 11898, 514, 402, 939, 811),
        again(s, 435, -77, 965, 364),
    )
    yield s.finish(
        "𭮴",
        "段の左に三つの横と万、右は殳",
        cap(s, 121, 498, 828),
        ink(s.stroke("㇓", 32, -78, 176, 743), 16, 2),
        *book(s, 146, 363, 502, 649, 1),
        ink(s.part("万", 9520, 133, -73, 528, 299), 8, 5),
        weapon(s, 475),
    )


def draw(original):
    s = Drawing(original)
    yield from sides(s)
    yield from trees(s)
    yield from more(s)
