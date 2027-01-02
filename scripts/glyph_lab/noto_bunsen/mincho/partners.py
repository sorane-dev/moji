"""Wide canopies and compounds with U+5973."""

from .alternates import END, curve, line, remap, start
from .compact import cell
from .crossed_hands import mu
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .outstretched import branches, broad, vertical
from .singles import Drawing, ink
from .soils import cap, floor


def draw(original):
    s = Drawing(original)
    yield from thick(s)
    yield from last(s)
    yield from first(s)
    yield from framed(s)
    yield from more(s)
    yield from roofs(s)


def people(s, x, y, r, t):
    return ink(s.part("巫", 16676, x, y, r, t, keep=(1,)), 8, 5)


def thick(s):
    yield s.finish(
        "𡙺",
        "左は大に十、日と厶、右に丮",
        s.part("太", 14059, 45, 510, 472, 831, keep=(1,)),
        s.upright(249, 343, 548, 54),
        s.cross(96, 464, 433, 0.44),
        s.part("日", 20195, 111, 159, 465, 386),
        mu(s, 53, -64, 473, 157),
        s.part("丮", 9574, 480, -74, 958, 796),
    )
    yield s.finish(
        "𡙻",
        "大と世の下に林",
        broad(s, 598),
        *[s.upright(x, b, 618, 56) for x, b in ((207, 349), (438, 413), (658, 412))],
        s.cross(123, 891, 506, 0.53),
        solid(457, 437, 679, 464),
        s.cross(225, 874, 366, 0.48),
        s.part("林", 20875, 43, -74, 956, 349),
    )
    yield s.finish(
        "𡚅",
        "三対の人を置き、下二対の中央から大を下ろす",
        *[people(s, x, 652, x + 339, 837) for x in (84, 539)],
        *[people(s, x, y, x + 280, y + 154) for x in (98, 598) for y in (300, 462)],
        remap(vertical(s, 248)[0], lambda x, y: (x, y - 216 if y > 718 else y)),
        s.cross(56, 941, 193, 0.77),
    )
    yield s.finish(
        "𡚆",
        "左は二対の人と土、右は夬",
        cap(s, 55, 488),
        solid(257, 65, 318, 761),
        *[people(s, x, y, x + 145, y + 185) for x in (61, 339) for y in (301, 518)],
        s.cross(47, 493, 223, 0.55),
        s.stroke("㇀", 45, -19, 506, 139),
        s.part("夬", 14062, 486, -75, 968, 830),
    )
    yield s.finish(
        "𡚇",
        "左右で交互に折れる二つの罒と横画、下を大とする",
        *net(s, 134, 591, 761, 829),
        *net(s, 218, 294, 862, 491),
        s.upright(850, 478, 829, 56),
        solid(126, 507, 894, 534),
        s.post(107, 219, 561, 61, True),
        s.cross(123, 924, 226, 0.58),
        branches(s, t=198),
    )
    yield s.finish(
        "𡚏",
        "丷を二組ずつ挟む大を上下に置き、下に亡",
        *[
            u
            for b in (307, 583)
            for u in (
                broad(s, b, t=b + 257),
                drop(s, 61, b + 29, 143, b + 102),
                drop(s, 148, b + 67, 218, b + 120),
                ink(s.stroke("㇒", 757, b + 99, 835, b + 143), 6, 6),
                ink(s.stroke("㇒", 854, b + 65, 922, b + 119), 7, 4),
            )
        ],
        s.part("亡", 9732, 79, -46, 939, 322),
    )
    yield s.finish(
        "𡚐",
        "大の横画の下、左右に百を置く",
        vertical(s, 331),
        s.cross(41, 957, 681, 0.73),
        *[s.part("百", 27573, x, 210, x + 328, 626) for x in (55, 607)],
    )


def net(s, x, b, r, t):
    w = (r - x) // 3
    return [
        mouth(s, x, b, r, t),
        *[solid(v - 24, b + 24, v + 26, t - 23) for v in (x + w - 7, x + 2 * w - 12)],
    ]


def covered(s, x, b, r, t):
    r - x
    h = t - b
    return [
        s.part("罒", 31772, x + 55, b + round(0.53 * h), r - 44, t),
        branches(s, x, b, r, b + round(0.63 * h)),
    ]


def last(s):
    yield s.finish(
        "𡚔",
        "大の下に二つの目と四点",
        broad(s, 562),
        *[s.part("目", 27746, x, 89, x + 310, 549) for x in (104, 568)],
        *[ink(s.stroke("㇒", x, -62, x + 160, 70), 7, 7) for x in (67, 528)],
        *[drop(s, x, -62, x + 149, 62) for x in (311, 774)],
    )
    hook = [
        start(667, 512),
        line(667, 472),
        line(650, 464),
        line(589, 467),
        line(589, 451),
        curve((638, 445), (646, 434), (655, 410)),
        curve((702, 414), (723, 426), (723, 456)),
        line(723, 512),
        END,
    ]
    yield s.finish(
        "𡚙",
        "四本の縦画を横に通して下を二本ずつ結ぶ。冖に巾と日を重ね、下は大",
        s.cross(38, 962, 748, 0.63),
        *[s.upright(x, 660, 838, 57) for x in (186, 361, 568, 745)],
        *[solid(x, 679, x + 182, 705) for x in (215, 595)],
        s.part("冖", 10973, 46, 508, 955, 645),
        s.post(206, 409, 535, 54, True),
        s.bend(232, 667, 477, 520, 56),
        solid(477, 398, 534, 584),
        hook,
        cell(s, 194, 211, 799, 374, (280,), stem=59),
        branches(s, t=205),
    )

    yield s.finish(
        "𡚛",
        "大の下、臣の左右に又を二つずつ、下を土とする",
        broad(s, 585),
        s.part("臣", 33137, 375, 162, 651, 599),
        *[
            ink(s.part("又", 11858, x, y, x + 241, y + 189), 8, 6)
            for x in (101, 687)
            for y in (162, 377)
        ],
        floor(s, 157),
    )
    yield s.finish(
        "𡚤",
        "罒と大の組を上に一つ、下に二つ",
        *covered(s, 65, 436, 934, 833),
        *[u for x in (36, 517) for u in covered(s, x, -65, x + 439, 409)],
    )


def woman(s, r=426):
    return s.part("始", 14399, 34, -62, r, 832, keep=(3, 4))


def skirt(s, t=235, x=51, r=950):
    return s.part("婆", 14699, x, -81, r, t, keep=(6, 7))


def first(s):
    yield s.finish(
        "𡛐",
        "女の右、人の下に力",
        woman(s, 399),
        ink(s.part("𠆢", 59434, 401, 453, 968, 842), 2, 3),
        s.part("力", 11384, 394, -76, 920, 554),
    )
    yield s.finish(
        "𡛷",
        "女の右に巾と十、下に撇を通す",
        woman(s, 395),
        s.upright(638, -78, 835),
        s.cross(416, 935, 648, 0.7),
        s.post(467, 234, 568, 60, True),
        s.bend(490, 837, 232, 531),
        ink(s.stroke("㇒", 378, -30, 801, 414), 4, 3),
    )
    yield s.finish(
        "𡜃",
        "女の右の肉は上の人を枠内に収める",
        woman(s, 381),
        s.part("冂", 10946, 407, -75, 951, 822),
        *[people(s, 512, y, 800, y + 298) for y in (86, 452)],
    )
    yield s.finish(
        "𡜎",
        "兊を左に置き、右の女の下まで折り返す",
        s.part("兊", 10855, 39, 347, 484, 821, keep=(1, 3, 4)),
        s.part("川", 16653, 46, -74, 265, 336, keep=(0,)),
        s.stroke("㇟", 309, -43, 943, 271),
        s.part("女", 14180, 495, 89, 959, 828),
    )
    yield s.finish(
        "𡜛",
        "上に縦と左右の払い、口の下を女とする",
        s.upright(467, 615, 835),
        ink(s.stroke("㇒", 50, 573, 362, 801), 5, 4),
        drop(s, 672, 621, 940, 785),
        mouth(s, 187, 386, 844, 671),
        skirt(s, 406),
    )
    yield s.finish(
        "𡝜",
        "女の右の崖に古",
        woman(s, 381),
        s.part("𠂆", 59411, 355, -73, 919, 841),
        s.part("古", 11899, 482, -75, 966, 719),
    )


def framed(s):
    yield s.finish(
        "𡞐",
        "女の右に中、二横と口を重ねる",
        woman(s, 375),
        mouth(s, 442, 474, 910, 765),
        s.upright(609, 206, 841),
        s.cross(386, 967, 383, 0.66),
        mouth(s, 439, -75, 908, 290),
    )
    yield s.finish(
        "𡞔",
        "毌と中を縦に重ねて女を置く",
        s.part("毌", 22747, 62, 546, 936, 838),
        s.part("中", 9573, 126, 229, 909, 591),
        skirt(s, 279),
    )
    yield s.finish(
        "𡞤",
        "女と車の下に厶",
        woman(s, 335),
        s.part("車", 39684, 347, 213, 956, 832),
        mu(s, 399, -65, 928, 215),
    )
    yield s.finish(
        "𡞬",
        "女の右、戸の中に戈の形と点",
        woman(s, 373),
        s.part("扆", 18623, 318, -77, 927, 837, keep=(1, 2)),
        s.cross(495, 960, 273, 0.65),
        s.part("川", 16653, 480, -74, 723, 476, keep=(0,)),
        drop(s, 747, 349, 833, 414),
        ink(s.stroke("㇏", 655, -63, 953, 303), 4, 3),
        ink(s.stroke("㇒", 588, -72, 897, 255), 5, 4),
    )
    yield s.finish(
        "𡟘",
        "両側に女、中央は厶と夫",
        woman(s, 294),
        mu(s, 326, 526, 633, 831),
        s.part("夫", 14061, 301, -75, 657, 487),
        s.part("始", 14399, 685, -60, 968, 832, keep=(3, 4)),
    )
    yield s.finish(
        "𡟢",
        "女の右、撇と横と凵の中を縦に分け、人二つを添える",
        woman(s, 353),
        cap(s, 398, 935),
        s.cross(371, 967, 594, 0.66),
        s.post(394, -78, 525, 60, True),
        s.post(871, -78, 528, 60, True),
        solid(417, -15, 909, 14),
        solid(626, -7, 686, 752),
        *[people(s, x, 54, x + 124, 483) for x in (472, 718)],
    )


def more(s):
    yield s.finish(
        "𡟤",
        "女の右を口と下の曲がり、下を目とする",
        woman(s, 386),
        s.stroke("㇄", 449, 423, 959, 834),
        mouth(s, 568, 535, 881, 820),
        s.part("目", 27746, 480, -74, 922, 393),
    )
    yield s.finish(
        "𡟳",
        "女に二つの口を縦に通し、下の横へ折り返す",
        woman(s, 362),
        *[mouth(s, x, 499, x + 247, 823) for x in (398, 683)],
        *[solid(x, 318, x + 52, 563) for x in (548, 701)],
        s.post(393, 90, 442, 54, True),
        solid(414, 382, 570, 408),
        s.bend(727, 856, 97, 410, 54),
        solid(421, 154, 594, 181),
        solid(722, 154, 897, 181),
        *[s.post(x, -33, 190, 54, True) for x in (547, 701)],
        s.cross(363, 966, -50, 0.65),
    )
    yield s.finish(
        "𡠑",
        "女の右、車と折れに木を重ねる",
        woman(s, 339),
        s.cross(342, 957, 726, 0.59),
        mouth(s, 413, 497, 903, 689),
        s.bend(417, 829, 140, 446),
        s.cross(356, 960, 324, 0.56),
        s.upright(605, 117, 837),
        s.part("木", 20718, 338, -77, 961, 277),
    )
    yield s.finish(
        "𡠒",
        "女と二つの幺、下は縦二本から両側に横を出す",
        woman(s, 338),
        *[ink(s.part("幺", 16889, x, 350, x + 299, 834), 7, 5) for x in (349, 661)],
        s.upright(506, -74, 321),
        s.upright(699, -74, 321),
        solid(351, 174, 542, 201),
        s.cross(738, 960, 174, 0.6),
    )
    p = s.glyph("肋", 32399)[2]
    yield s.finish(
        "𡠡",
        "女に止を添え、下に月の折れと刂",
        woman(s, 330),
        s.part("止", 22572, 329, 565, 961, 842),
        s.post(379, -76, 529, 53, True),
        fit(
            [[start(144, 783), line(151, 753), line(316, 753)] + p[6:17] + [END]],
            401,
            -72,
            665,
            536,
        ),
        *[s.cross(405, 557, h, 0.32) for h in (118, 230, 344)],
        s.part("列", 11170, 696, -73, 949, 534, keep=(0, 1)),
    )
    yield s.finish(
        "𡡉",
        "广の中に二つの十と丿、縦と曲がり、下に女",
        s.part("广", 16900, 46, -74, 954, 836),
        *[s.cross(x, x + 326, 585, 0.49) for x in (238, 614)],
        *[s.upright(x, 308, 685, 50) for x in (384, 747)],
        *[s.part("川", 16653, x, 307, x + 88, 539, keep=(0,)) for x in (230, 593)],
        solid(478, 312, 529, 527),
        s.stroke("㇟", 838, 302, 967, 539),
        skirt(s, 296, 166, 950),
    )


def roofs(s):
    yield s.finish(
        "𡡋",
        "左右に分けた臼の間の縦を中に通し、下に女を配する",
        s.part("叟", 11889, 124, 539, 430, 827, keep=(3,)),
        s.part("叟", 11889, 596, 539, 863, 824, keep=(0,)),
        s.cross(44, 961, 483, 0.72),
        solid(462, 204, 528, 822),
        mouth(s, 204, 212, 841, 451),
        skirt(s, 232),
    )
    yield s.finish(
        "𡡼",
        "臼の下に八と中を置き、下を女とする",
        s.part("臼", 33186, 165, 597, 872, 839),
        ink(s.part("八", 10910, 42, 391, 968, 610), 3, 9),
        mouth(s, 181, 187, 853, 353),
        s.upright(472, 175, 490),
        skirt(s, 211),
    )
    yield s.finish(
        "𡢔",
        "亾に口、下は月、女、凡",
        s.post(106, 534, 833, 59, True),
        s.cross(127, 951, 574, 0.63),
        ink(s.part("𠆢", 59434, 228, 634, 827, 843), 2, 5),
        mouth(s, 194, 345, 845, 533),
        s.part("嬴", 15278, 42, -80, 958, 353, keep=(0, 2, 3, 4, 5, 6)),
    )
    yield s.finish(
        "𡢛",
        "撇の下に幺を三つ、山と女を添える",
        cap(s, 134, 842),
        *[ink(s.part("幺", 16889, x, 399, x + 280, 699), 4, 4) for x in (68, 358, 650)],
        s.part("山", 15875, 119, 222, 912, 397),
        skirt(s, 239),
    )
