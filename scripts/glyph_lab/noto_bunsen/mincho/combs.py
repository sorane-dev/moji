"""Paired bows, three-bar forms and lower water strokes."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, line, remap, shift, start
from .bowstrings import bar_hook, bow
from .effort import horn
from .filaments import thread
from .fragments import fit, solid
from .linens import cloth_part
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap
from .squares import box


def draw(original):
    s = Drawing(original)
    yield from simple(s)
    yield from mirrors(s)
    yield from covers(s)
    yield from paired(s)
    yield from sides(s)
    yield from combs(s)
    yield from tails(s)


def side(s, r=361):
    return s.part("彅", 17298, 41, -78, r, 820, keep=(5,))


def high(s):
    p = bow(s)
    return fit(
        [
            p[:12]
            + [
                curve((648, 2), (611, 8), (588, 11)),
                line(589, -8),
                curve((621, -16), (644, -36), (650, -50)),
                curve((655, -60), (661, -77), (661, -79)),
            ]
            + p[16:]
        ],
        101,
        227,
        927,
        814,
    )


def simple(s):
    q = s.glyph("大", 14054)[0]
    yield s.finish(
        "𢎴",
        "弓の鉤の下に大",
        high(s),
        ink(fit([q[:13] + shift(q[13:17], -248, 0) + q[17:]], 51, -76, 950, 329), 3, 5),
    )
    a, p, h, m, n = s.glyph("弗", 17202)
    yield s.finish(
        "𢎵",
        "弗の両縦の間に縦を足す",
        *[
            [
                remap(
                    q,
                    lambda x, y: (
                        x - 73
                        if 300 <= x <= 461
                        else x + 76
                        if 553 <= x < 828
                        else x + 42
                        if x >= 828
                        else x,
                        y,
                    ),
                )
                for q in (a, p, h, m, n)
            ]
        ],
        s.upright(466, -79, 837),
    )
    yield s.finish(
        "𢎺",
        "弓の右に幺の下を縦にした形",
        side(s, 396),
        thread(s, 428, 219, 951, 831),
        s.post(657, -79, 295, 62),
    )
    q = horn(s, 221, 605, 736, 846)[0]
    yield s.finish(
        "𢏃",
        "上に⺈と冖、下に弓",
        q[:6]
        + [
            curve((629, 702), (584, 636), (550, 603)),
            line(581, 603),
            curve((632, 640), (682, 706), (711, 749)),
        ]
        + q[9:],
        s.part("帚", 16739, 46, 459, 960, 651, keep=(2,)),
        s.part("弓", 17194, 141, -76, 875, 508),
    )
    yield s.finish(
        "𢏅", "弓の鉤の下に火", high(s), s.part("火", 24711, 41, -75, 955, 293)
    )
    yield s.finish(
        "𢏍",
        "弓に卜と巴の中央を開けた形",
        side(s, 365),
        s.upright(634, 501, 837),
        s.cross(650, 928, 666, 0.57),
        s.bend(436, 802, 184, 539),
        solid(454, 227, 825, 256),
        s.stroke("㇟", 423, -54, 952, 561),
    )
    p = bow(s)
    yield s.finish(
        "𢏒",
        "モの下を提にして弓と二つの払い",
        cap(s, 56, 459, 837),
        s.cross(56, 457, 462, 0.55),
        s.post(219, 62, 768),
        s.stroke("㇀", 48, -58, 394, 122),
        fit([p], 485, -71, 968, 817),
        *[
            ink(s.stroke("㇒", a, y, a + 238, 324), 8, 4)
            for a, y in ((374, 32), (470, -60))
        ],
    )
    p = bow(s)
    q = (
        remap(p[:3], lambda x, y: (x, y + 42))
        + p[3:6]
        + [
            line(209, 149),
            line(219, 149),
            curve((236, 149), (273, 158), (273, 173)),
            line(273, 219),
        ]
        + remap(p[9:21], lambda x, y: (x, y - 85 if y >= 260 else y))
        + [line(273, 249), line(273, 510)]
        + p[23:27]
        + shift(p[27:-1], 0, 42)
        + [END]
    )
    yield s.finish(
        "𢏚",
        "弓の左を直角にし二つの工を入れる",
        q,
        *[
            q
            for x, y, base in ((220, 592, 691), (295, 315, 414))
            for q in (
                s.cross(x, x + 450, y, 0.48),
                solid(x + 209, y + 11, x + 267, base + 15),
                s.cross(x + 21, x + 410, base, 0.40),
            )
        ],
    )


def mirrors(s):
    yield s.finish(
        "𢏩",
        "弓を角張らせ㐅を二つ囲んで下に𠃊",
        s.upright(85, -75, 738),
        s.cross(115, 951, -32, 0.6),
        s.bend(207, 745, 617, 798),
        solid(262, 652, 763, 681),
        s.post(217, 450, 662, 60, True),
        remap(
            s.stroke("㇆", 222, 37, 915, 553),
            lambda x, y: (x + 83 if x < 735 and y < 125 else x, y),
        ),
        mouth(s, 270, 94, 727, 435),
        *[ink(s.part("㐅", 2451, x, 186, x + 136, 366), 5, 6) for x in (348, 499)],
    )
    p = bow(s)
    other = list(reversedContour(remap(p, lambda x, y: (1000 - x, y))))
    yield s.finish(
        "𢏽",
        "弓を向かい合わせ、内側に点と払い二つずつ",
        fit([p], 518, -61, 938, 793),
        fit([other], 61, -61, 482, 793),
        *[
            q
            for y in (55, 157)
            for q in (
                drop(s, 192, y, 447, y + 126),
                ink(s.stroke("㇒", 555, y, 803, y + 128), 11, 4),
            )
        ],
    )
    p = bow(s)
    yield s.finish(
        "𢐅",
        "弓の中に彡を置き二組",
        *[
            q
            for x in (48, 530)
            for q in (
                fit([p], x, -71, x + 428, 809),
                ink(s.part("彡", 17356, x - 9, 28, x + 266, 279), 7, 4),
            )
        ],
    )
    yield s.finish(
        "𢐏",
        "弓の右に虒、下を人に替える",
        side(s, 324),
        s.part("虒", 35730, 266, -80, 964, 833, keep=(2, 3)),
        ink(s.part("人", 9779, 491, -68, 967, 234), 8, 6),
    )
    yield s.finish(
        "𢐡",
        "弓の右に㐁を並べる",
        side(s, 279),
        *[s.part("㐁", 2446, x, -75, x + 313, 816) for x in (302, 643)],
    )


def crown(s, x, r, b, t):
    mid = (x + r) // 2
    return [
        s.upright(mid - 122, b, t, 54),
        s.upright(mid + 63, b, t, 54),
        s.cross(x, mid - 87, (b + t) // 2 - 20, 0.42),
        s.cross(mid + 79, r, (b + t) // 2 - 20, 0.47),
    ]


def covers(s):
    yield s.finish(
        "𢐭",
        "冂の内に王二つと弓二つ、上に縦",
        box(s, 105, -80, 916, 811),
        s.upright(455, 756, 853),
        *[
            u
            for x in (207, 518)
            for u in (
                s.part("王", 26218, x, 407, x + 277, 694),
                s.part("弓", 17194, x, 30, x + 273, 391),
            )
        ],
    )
    yield s.finish(
        "𢐯",
        "卝の下に工、我と弓",
        *crown(s, 79, 945, 692, 844),
        s.cross(126, 898, 659, 0.43),
        solid(470, 598, 526, 677),
        s.cross(53, 955, 573, 0.42),
        s.part("我", 18538, 69, 135, 957, 560),
        s.cross(109, 519, 430, 0.38),
        s.part("弓", 17194, 142, -78, 846, 123),
    )
    yield s.finish(
        "𢐳",
        "弓に卝、中央の縦の両側に交差二つ",
        side(s, 305),
        *crown(s, 336, 963, 608, 841),
        *double_cross(s, 547, False),
    )
    p = bow(s)
    frame = p[:6] + [line(209, 396), line(261, 396), line(261, 510)] + p[23:]
    hook = bar_hook(s)
    hook = (
        hook[:5]
        + [line(623, 6), line(623, -8), curve((631, -14), (642, -23), (650, -34))]
        + [curve((657, -43), (662, -58), (664, -77))]
        + hook[9:]
    )
    yield s.finish(
        "𢐴",
        "角張った弓の下に人を三列二段、さらに縦画を三本",
        fit([frame], 76, 487, 814, 816),
        fit([hook], 126, -77, 962, 577),
        *[
            q
            for x in (45, 273, 497)
            for q in (
                ink(people(s, x, 273, x + 227, 433), 4, 4),
                ink(people(s, x, 91, x + 227, 251), 4, 4),
                s.upright(x + 72, -77, 83, 58),
            )
        ],
    )
    yield s.finish(
        "𢐶",
        "弓と龷、中央の縦と交差四つ",
        side(s, 298),
        s.part("龷", 47436, 334, 608, 966, 837),
        *double_cross(s, 568, True),
    )


def double_cross(s, t, linked):
    return [
        box(s, 369, -79, 937, t),
        s.post(607, -76, 630 if linked else t - 30, 58),
        *[
            ink(s.part("㐅", 2451, x, b, x + 140, b + 188), 10, 7)
            for x in (451, 689)
            for b in (63, 278)
        ],
    ]


def two(s):
    return s.part("弼", 17279, keep=(3, 4))


def paired(s):
    yield s.finish(
        "𢐺",
        "左右に弓、中央に垂と勾",
        *two(s),
        s.part("垂", 13371, 346, 297, 656, 836),
        ink(s.part("勾", 11531, 334, -77, 647, 269), 3, 3),
    )
    yield s.finish(
        "𢐾",
        "左右に弓、土の間に从と糸",
        *two(s),
        s.upright(473, 314, 846, 54),
        s.cross(345, 656, 712, 0.43),
        s.cross(341, 657, 315, 0.46),
        *[people(s, x, 369, x + 112, 673) for x in (343, 545)],
        ink(s.part("糸", 30661, 340, -78, 657, 291), 5, 4),
    )
    yield s.finish(
        "𢑍",
        "每と畐を上下にし弓四つで挟む",
        *[
            s.part("弓", 17194, x, b, x + 233, b + 411)
            for x in (47, 722)
            for b in (-65, 392)
        ],
        s.part("每", 22755, 299, 387, 709, 842),
        s.part("畐", 27002, 314, -80, 688, 362),
    )


def bars(s, x, b, r, t):
    return s.part("彐", 17321, x, b, r, t)


def sides(s):
    yield s.finish(
        "𢑐",
        "縦の両側に払いと点、下は右の縦に三横",
        s.upright(469, 443, 841),
        ink(s.stroke("㇒", 85, 505, 359, 777), 8, 5),
        drop(s, 678, 504, 910, 777),
        s.bend(139, 692, -70, 456),
        s.cross(46, 949, 226, 0.54),
        solid(147, 25, 714, 55),
    )
    yield s.finish(
        "𢑒",
        "縦三横と女",
        s.bend(55, 362, 51, 779),
        solid(52, 398, 389, 428),
        s.cross(41, 519, 71, 0.55),
        s.part("女", 14180, 437, -75, 964, 843),
    )
    yield s.finish(
        "𢑓",
        "上に彑、儿と乂を下に置く",
        s.part("彑", 17323, 38, 518, 960, 838),
        s.part("儿", 10839, 54, 253, 963, 541),
        ink(
            fit(
                [
                    [start(263, 791), line(249, 754)]
                    + s.glyph("乂", 9600)[0][8:21]
                    + [END]
                ],
                88,
                -78,
                899,
                236,
            ),
            5,
            3,
        ),
    )
    yield s.finish(
        "𢑔",
        "彐の下は勹に口",
        bars(s, 57, 526, 953, 832),
        mouth(s, 259, 43, 606, 268),
        s.part("勹", 11526, 120, -76, 916, 513),
        s.cross(330, 766, 444, 0.44),
    )
    yield s.finish(
        "𢑗",
        "彑の下は短い払いと氺",
        s.part("彑", 17323, 45, 531, 958, 836),
        ink(s.stroke("㇒", 56, 362, 433, 543), 8, 6),
        s.part("氺", 22934, 53, -73, 943, 439, keep=(1, 2)),
        drop(s, 148, 154, 311, 314),
    )


def combs(s):
    yield s.finish(
        "𢑘",
        "彐と氺の間の凵を縦で貫く",
        bars(s, 59, 531, 954, 833),
        pit(s, 207, 807, 487, 304),
        s.part("氺", 22934, 59, -78, 957, 360, keep=(1, 2)),
        drop(s, 119, 179, 281, 296),
        solid(466, 331, 532, 549),
    )
    yield s.finish(
        "𢑙",
        "彐の下に𠂊と水",
        bars(s, 75, 579, 949, 841),
        ink(s.part("𠂊", 59414, 154, 348, 721, 595), 2, 4),
        s.part("水", 22927, 51, -75, 964, 339),
    )
    yield s.finish(
        "𢑚",
        "縦に三横と右縦、厂の内に彐",
        s.post(216, 503, 802, 60, True),
        *[s.cross(240, 741, b, 0.52) for b in (528, 644, 767)],
        s.upright(804, 399, 832),
        s.part("厂", 11750, 67, -76, 845, 465),
        s.bend(290, 767, -62, 331),
        solid(307, 146, 788, 174),
        solid(280, -3, 787, 23),
    )
    yield s.finish(
        "𢑛",
        "彑の下に三つの払い、縦の右に二点",
        s.part("彑", 17323, 53, 516, 942, 842),
        *[ink(s.stroke("㇒", 61, b, 354, b + 131), 8, 5) for b in (379, 220, 53)],
        ink(s.stroke("㇒", 367, 320, 682, 533), 7, 5),
        s.upright(472, -74, 321),
        *[drop(s, 599, b, 923, b + 174) for b in (19, 214)],
    )
    p = s.glyph("夕", 14028)[0]
    yield s.finish(
        "𢑞",
        "彑の下に一と夕の外側、末に巾",
        s.part("彑", 17323, 51, 553, 944, 834),
        s.cross(301, 714, 457, 0.44),
        fit([p[:4] + p[6:]], 151, 189, 732, 480),
        ink(s.stroke("㇒", 45, 299, 349, 575), 7, 5),
        ink(s.stroke("㇏", 695, 315, 958, 574), 5, 4),
        cloth_part(s, 219),
    )


def tails(s):
    yield s.finish(
        "𢑢",
        "日と彐の横画を三本ずつ。下の二つ目の払いに巾の左上を付ける",
        s.bend(195, 771, 598, 812),
        s.post(150, 594, 812, 62, True),
        s.cross(186, 729, 701, 0.46),
        solid(186, 625, 803, 651),
        s.bend(165, 696, 397, 548),
        solid(206, 464, 731, 491),
        s.cross(58, 967, 392, 0.63),
        *[
            ink(s.stroke("㇒", x, y, r, 392), 13, 5)
            for x, y, r in ((51, 135, 309), (122, 21, 471))
        ],
        cloth_part(s, 315, 346, 926),
    )
    yield s.finish(
        "𢑨",
        "彐の下に水を置く形を二組",
        *[
            q
            for x in (53, 520)
            for q in (
                bars(s, x, 492, x + 425, 831),
                s.part("水", 22927, x, -78, x + 431, 479),
            )
        ],
    )
    yield s.finish(
        "𢑩",
        "左の彑の下に二払いと巾、右は帇",
        s.part("彑", 17323, 42, 528, 461, 828),
        *[
            ink(s.stroke("㇒", x, b, r, 550), 8, 4)
            for x, b, r in ((35, 274, 212), (72, 109, 308))
        ],
        cloth_part(s, 301, 228, 449),
        s.part("帇", 16712, 473, -75, 961, 839),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𢑪",
        "左に彐と豕の下部、右は句",
        bars(s, 37, 519, 476, 834),
        fit([p[:3] + [line(567, 735), line(439, 735)] + p[9:]], 34, -69, 477, 535),
        s.part("句", 11900, 471, -76, 964, 835),
    )
