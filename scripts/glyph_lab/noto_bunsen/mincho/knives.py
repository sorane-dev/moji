"""Repeated slants, enclosures and knife forms."""

from .alternates import END, curve, line, remap, shift, start
from .boars import curved_hook
from .fragments import fit, solid
from .knots import book, head
from .lips import drop
from .partners import net, people
from .pits import knife, pit
from .sayings import people_pair
from .singles import Drawing, ink
from .squares import box


def bend_pair(s, x, b, r, t):
    return [
        ink(s.stroke("㇒", x + 25, (t + b) // 2 + 8, x + (r - x) * 4 // 5, t), 11, 3),
        drop(s, x, b, r, (t + b) // 2 + 31),
    ]


def tilted(s, y):
    p = s.stroke("㇒")
    q = (
        shift(p[:2], 65, y - 755)
        + [
            curve((502, 331), (314, 88), (44, -60)),
            line(54, -77),
            curve((358, 60), (566, 307), (658, y - 43)),
        ]
        + shift(p[5:], 65, y - 755)
    )
    return [s.stroke("㇟", 538, -48, 946, 424), q]


def sloping(s):
    yield s.finish(
        "𭀗",
        "二本の点と払いに乚",
        *tilted(s, 690),
        *bend_pair(s, 221, 246, 514, 835),
        drop(s, 132, 126, 417, 409),
    )
    yield s.finish(
        "𭀘",
        "二つのくの字と斜めの払いに乚",
        *tilted(s, 692),
        *bend_pair(s, 201, 529, 395, 842),
        *bend_pair(s, 244, 214, 469, 812),
    )
    yield s.finish(
        "𭀙",
        "𠂉の下に折れと乚",
        s.part("𠂉", 59413, 41, 453, 938, 841),
        *tilted(s, 604),
        *bend_pair(s, 239, 222, 479, 600),
    )
    yield s.finish(
        "𭀚",
        "亠の下に折れと乚",
        *head(s, 646),
        *tilted(s, 610),
        *bend_pair(s, 212, 187, 487, 606),
    )
    yield s.finish(
        "𭀜",
        "二つのくの字の左下に点を足す",
        *tilted(s, 682),
        *bend_pair(s, 135, 551, 347, 841),
        *bend_pair(s, 220, 222, 496, 805),
        drop(s, 122, 92, 364, 357),
    )
    yield s.finish(
        "𭀝",
        "兀の中に二つの点",
        s.part("兀", 10840),
        drop(s, 395, 372, 556, 561),
        drop(s, 395, 154, 556, 337),
    )
    yield s.finish(
        "𭀟",
        "兀の上に下を開いた囲いと人",
        s.part("兀", 10840, 40, -79, 966, 427),
        s.post(187, 348, 764, 66, True),
        s.cross(221, 896, 732, 0.73),
        people(s, 310, 421, 794, 677),
    )
    yield s.finish(
        "𭀡",
        "儿の左右に三本ずつ横を置く",
        s.part("儿", 10839),
        *[solid(51 + i * 13, y, 321, y + 28) for i, y in enumerate((290, 476, 660))],
        *[s.cross(619, 949 - i * 10, y, 0.56) for i, y in enumerate((286, 474, 657))],
    )
    yield s.finish(
        "𭀤",
        "儿に二組の点と払いと横",
        s.part("儿", 10839, 41, -77, 947, 637),
        s.cross(61, 943, 612, 0.76),
        s.cross(36, 962, 295, 0.73),
        ink(drop(s, 172, 656, 307, 833), 7, 7),
        ink(s.stroke("㇒", 572, 608, 744, 835), 16, 8),
        ink(drop(s, 114, 346, 244, 567), 11, 4),
        ink(s.stroke("㇒", 707, 353, 878, 570), 16, 8),
    )


def rabbit(s, x, b, r, t):
    _, p, _a, c, d = s.glyph("兔", 10870)
    shape = (
        [start(172, 602)]
        + p[5:36]
        + [line(536, 722), line(470, 722), line(470, 576), line(242, 576), END]
    )
    return [
        *s.part("𠂉", 59413, x, b + (t - b) * 58 // 100, r - 28, t),
        fit([shape, c, d], x + 6, b, r, b + (t - b) * 80 // 100),
    ]


def tails(s):
    yield s.finish(
        "𭀥",
        "兔の上をノと一にして、右下に厶",
        *rabbit(s, 37, -79, 966, 837),
        ink(s.part("厶", 11826, 620, 41, 879, 241), 7, 5),
    )
    yield s.finish(
        "𭀱",
        "変形した兔を上下に重ねる",
        *rabbit(s, 43, 388, 961, 843),
        *rabbit(s, 43, -79, 961, 364),
    )
    yield s.finish(
        "𭁄",
        "丷と横、左に傾けた縦と中央の十",
        drop(s, 242, 665, 412, 834),
        ink(s.stroke("㇒", 558, 644, 756, 840), 9, 5),
        s.cross(79, 920, 635, 0.74),
        s.post(453, -77, 660, 65),
        s.cross(161, 955, 255, 0.69),
        remap(s.upright(143, 180, 557), lambda x, y: (x + (y - 338) // 4, y)),
    )
    _a, p, q = s.glyph("は", 1513)
    loop = fit(
        [[start(680, 220)] + p[3:8] + [line(741, 220), END], q], 356, 235, 696, 469
    )
    yield s.finish(
        "𭁇",
        "縦二本の右に、はの結びを変形",
        *feet(s),
        s.post(126, 311, 800, 61, True),
        s.post(283, 220, 811, 62, True),
        loop,
        s.upright(638, 377, 841),
        s.cross(417, 953, 667, 0.6),
        s.cross(591, 960, 441, 0.57),
    )
    p = s.glyph("与", 9527)[0]
    yield s.finish(
        "𭁉",
        "縦二本の右に、与の縦をまっすぐにした形",
        *feet(s),
        s.upright(127, 221, 836),
        s.upright(282, 287, 751),
        fit(
            [
                [start(229, 839), line(229, 377), line(292, 383), line(292, 435)]
                + p[4:27]
                + [line(292, 631)]
                + p[28:32]
                + [
                    line(292, 660),
                    line(292, 800),
                    curve((316, 805), (327, 814), (328, 827)),
                    END,
                ]
            ],
            368,
            207,
            965,
            835,
        ),
    )
    yield s.finish(
        "𭁐",
        "𠂉に一とヨ、二縦と左右の払い",
        s.part("𠂉", 59413, 34, 548, 959, 838),
        s.cross(174, 893, 573, 0.62),
        *book(s, 155, 232, 904, 494, 0, [351, 545]),
        *[solid(x, 446, x + 59, 592) for x in (351, 545)],
        ink(s.stroke("㇒", 45, -60, 374, 242), 11, 6),
        ink(s.stroke("㇏", 568, -58, 956, 238), 8, 3),
    )
    yield s.finish(
        "𭁕",
        "人偏の右に縦と折れ、逆向きのヨ",
        *feet(s),
        s.part("亻", 9780, 33, 163, 252, 838),
        s.upright(277, 272, 667),
        s.cross(292, 492, 361, 0.43),
        s.upright(398, 468, 846),
        s.cross(425, 676, 682, 0.46),
        curved_hook(s, 415, 202, 651, 593),
        s.bend(744, 853, 153, 738),
        solid(749, 372, 885, 397),
        solid(752, 548, 885, 574),
    )
    yield s.finish(
        "𭁗",
        "八の下に罒と天、末画に払いを交える",
        ink(s.stroke("㇒", 36, 582, 376, 822), 8, 4),
        s.part("乁", 9599, 446, 560, 962, 837),
        s.cross(343, 660, 649, 0.49),
        *net(s, 174, 356, 873, 567),
        s.part("天", 14057, 37, -74, 961, 349),
        ink(s.stroke("㇒", 518, -71, 809, 99), 8, 4),
    )


def feet(s):
    return [
        s.cross(47, 951, 159, 0.59),
        ink(s.stroke("㇒", 52, -76, 435, 106), 11, 7),
        drop(s, 552, -47, 937, 112),
    ]


def bands(s, b=-75, t=806, bar=False):
    return [
        s.part("冄", 10948, 40, b, 961, t),
        s.post(461, b + 43, 754 if bar else t - 36, 59),
    ]


def frames(s):
    yield s.finish("𭁠", "冄の中に縦を通す", *bands(s))
    yield s.finish(
        "𭁢",
        "十と冂、左右に短い横",
        s.cross(47, 960, 709),
        box(s, 114, -76, 921, 602),
        s.upright(464, -42, 844),
        s.cross(217, 435, 264, 0.47),
        s.cross(557, 781, 264, 0.47),
    )
    yield s.finish(
        "𭁣",
        "一と丷の下に冄、上下に縦を通す",
        *bands(s, -78, 593, True),
        s.cross(51, 951, 735, 0.71),
        drop(s, 207, 536, 358, 707),
        ink(s.stroke("㇒", 629, 548, 792, 713), 8, 5),
    )
    yield s.finish(
        "𭁪",
        "云の下に冄と縦",
        s.part("云", 9707, 43, 427, 953, 837),
        *bands(s, -76, 401),
    )
    yield s.finish(
        "𭁭",
        "小冠と冂、内側に亅と四つの点画",
        s.upright(462, 556, 842),
        drop(s, 119, 627, 288, 814),
        ink(s.stroke("㇒", 638, 612, 820, 829), 9, 5),
        box(s, 98, -78, 923, 613),
        s.part("亅", 9693, 273, 24, 578, 526),
        drop(s, 229, 296, 403, 475),
        ink(s.stroke("㇒", 607, 295, 785, 483), 10, 6),
        ink(s.stroke("㇀", 202, 86, 411, 271), 2, 2),
        drop(s, 601, 103, 779, 269),
    )
    yield s.finish(
        "𭁲",
        "㚘の下に冂と縦、左右に人を四つ",
        s.part("㚘", 3156, 37, 446, 959, 839),
        box(s, 117, -78, 931, 436),
        s.post(465, -55, 400, 61),
        *people_pair(s, 211, 21, 802, 404, 2),
    )


def shapes(s):
    yield s.finish("𭂫", "凢の中に点", s.part("凢", 11096), drop(s, 386, 207, 575, 490))
    yield s.finish(
        "𭂬",
        "几の中に点を二つ",
        s.part("几", 11093),
        *[drop(s, 378, y, 578, y + 204) for y in (131, 410)],
    )
    yield s.finish(
        "𭂯",
        "𠂉と几、内側に縦と長い横",
        s.part("𠂉", 59413, 30, 533, 954, 842),
        s.part("几", 11093, 49, -77, 952, 629),
        s.post(462, -29, 591),
        s.cross(38, 949, 251, 0.63),
    )
    yield s.finish(
        "𭂳",
        "下と夙、横の右に点",
        s.cross(61, 952, 738, 0.67),
        s.post(450, 528, 756),
        drop(s, 486, 566, 815, 702),
        s.part("夙", 14034, 41, -78, 968, 586),
    )
    yield s.finish(
        "𭂾",
        "一日と左右の点、下に凵と女",
        s.cross(44, 954, 765, 0.66),
        s.part("日", 20195, 207, 447, 838, 742),
        ink(s.stroke("㇒", 128, 342, 426, 444), 8, 7),
        drop(s, 566, 331, 916, 436),
        pit(s, 105, 939, 304, -71),
        ink(s.part("女", 14180, 204, 29, 787, 335), 4, 1),
    )
    yield s.finish(
        "𭃅",
        "刀を横切る長い払い、右に刂",
        s.part("刀", 11138, 31, -77, 549, 787),
        remap(s.glyph("丶", 9586)[0], lambda x, y: (x + (611 - y) // 2 - 265, y - 1)),
        knife(s, 637),
    )
    p = s.glyph("叉", 11859)[2]
    yield s.finish(
        "𭃆",
        "叉の右上に刂",
        knife(s, 618, 72, 926, 829),
        drop(s, 173, 439, 322, 671),
        ink(s.stroke("㇇", 41, -76, 530, 791), 1, 1),
        [
            start(121, 538),
            line(95, 535),
            curve((195, 57), (405, -48), (781, -48)),
            line(931, -48),
        ]
        + shift(p[8:10], 0, 18)
        + [curve((525, -2), (283, 42), (121, 538)), END],
    )
    for ch in "𭃥𭃭":
        inner = (
            [s.upright(276, 96, 844), ink(drop(s, 380, 54, 476, 257), 5, 3)]
            if ch == "𭃭"
            else [
                ink(s.stroke("㇓", 151, 36, 345, 849), 14, 4),
                drop(s, 260, 67, 437, 258),
            ]
        )
        if ch == "𭃭":
            inner.append(ink(s.stroke("㇀", 154, 43, 458, 134), 3, 3))
        yield s.finish(
            ch,
            "刂の左に二本の横と囲い、縦画を通す",
            s.cross(137, 582, 624, 0.49),
            s.cross(47, 611, 441, 0.55),
            ink(s.stroke("㇒", 49, 507, 244, 816), 9, 3),
            box(s, 78, -77, 574, 379),
            *inner,
            knife(s, 628),
        )
    p = s.glyph("刀", 11138)[0]
    yield s.finish(
        "𭃱",
        "羊の縦に払いを交え、下は刀に右払い",
        drop(s, 194, 682, 368, 841),
        ink(s.stroke("㇒", 564, 676, 709, 834), 8, 5),
        s.cross(100, 736, 667, 0.54),
        solid(466, 404, 528, 683),
        s.cross(183, 738, 536, 0.53),
        s.cross(49, 962, 403, 0.65),
        ink(s.stroke("㇒", 56, 138, 954, 744), -5, -1),
        fit([p], 126, -78, 848, 327),
        ink(s.stroke("㇏", 281, 24, 931, 168), 10, 13),
    )


def draw(original):
    s = Drawing(original)
    yield from sloping(s)
    yield from tails(s)
    yield from frames(s)
    yield from shapes(s)
