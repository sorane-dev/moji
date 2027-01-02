"""Intersections and dots, three sloping strokes and early walking forms."""

from .alternates import remap
from .arches import left, pair
from .brine import cross_panel
from .combs import bars
from .compact import cell
from .filaments import thread
from .fragments import fit, solid
from .linens import cloth_part
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .summer import foot


def draw(original):
    s = Drawing(original)
    yield from cluster(s)
    yield from twins(s)
    yield from slants(s)
    yield from tails(s)
    yield from triplets(s)
    yield from walkers(s)
    yield from paths(s)


def turns(s, x, b, r, t):
    return [
        s.bend(x, r - 86, b, (t - 38), 55),
        solid(x, b + 24, r - 43, b + 50),
        solid(x + 19, (t + b) // 2 - 3, r - 38, (t + b) // 2 + 22),
    ]


def veil(s, x, b, r, t):
    return s.part("帚", 16739, x, b, r, t, keep=(2,))


def folds(s):
    return [
        *[
            ink(s.stroke("㇒", x, b, r, 308), 7, 4)
            for x, b, r in ((62, 119, 332), (107, -3, 478))
        ],
        cloth_part(s, 251, 434, 896),
    ]


def broken(s, x, b, r, t):
    p, h = s.glyph("彑", 17323)
    return fit([p[:6] + p[12:], h], x, b, r, t)


def cluster(s):
    yield s.finish(
        "𢑭",
        "彑の下を冖にし、田と二払いに巾",
        broken(s, 290, 569, 752, 842),
        veil(s, 51, 504, 959, 656),
        s.part("田", 26957, 223, 278, 756, 554),
        *folds(s),
    )
    yield s.finish(
        "𢑯",
        "横三本の下に囲み、内に交差と四点、下に木",
        *turns(s, 205, 589, 871, 836),
        *cross_panel(s, 142, 200, 890, 575),
        ink(s.part("木", 20718, 48, -74, 959, 216), 1, 4),
    )
    yield s.finish(
        "𢑰",
        "右の彐と左の工を上下に二組",
        *[
            v
            for x in (63, 528)
            for b in (-67, 402)
            for v in (
                *(
                    turns(s, x, b, x + 405, b + 408)[:2]
                    if x == 63
                    else turns(s, x, b, x + 405, b + 408)
                ),
                *(
                    [
                        s.cross(x + 41, x + 270, b + 261, 0.38),
                        s.cross(x + 35, x + 303, b + 131, 0.37),
                        solid(x + 157, b + 143, x + 215, b + 268),
                    ]
                    if x == 63
                    else []
                ),
            )
        ],
    )
    yield s.finish(
        "𢑶",
        "横三本を二段、右は广に内と戊",
        *turns(s, 42, 400, 315, 795),
        *turns(s, 42, 2, 315, 379),
        s.part("座", 16969, 262, -77, 968, 843, keep=(3,)),
        s.part("内", 10949, 466, 328, 911, 652),
        s.part("戊", 18528, 437, -74, 957, 302),
    )
    yield s.finish(
        "𢑷",
        "彑と冖の下に交差と四点、二払いに巾",
        ink(s.part("彑", 17323, 247, 624, 786, 845), 2, 4),
        veil(s, 42, 453, 960, 620),
        *cross_panel(s, 210, 217, 806, 529),
        *[
            ink(s.stroke("㇒", x, b, r, 246), 7, 4)
            for x, b, r in ((66, 120, 355), (89, -18, 490))
        ],
        ink(cloth_part(s, 212, 348, 912), 1, 3),
    )


def twins(s):
    yield s.finish(
        "𢑸",
        "亠と二つの日に冖、横三本と夕、巾",
        s.part("京", 9752, 52, 764, 945, 842, keep=(4,)),
        cell(s, 232, 585, 759, 710, (635,)),
        veil(s, 36, 438, 962, 575),
        cell(s, 248, 350, 753, 468, (398,)),
        ink(bars(s, 54, 194, 949, 313), 1, 6),
        ink(s.part("夕", 14028, 59, -66, 462, 166), 8, 7),
        cloth_part(s, 171, 516, 943),
    )

    yield s.finish(
        "𢑽",
        "縦三横を上下に重ね不四つを添える",
        *[
            v
            for b in (-58, 397)
            for v in (
                *turns(s, 49, b, 301, b + 423),
                *[s.part("不", 9526, x, b, x + 292, b + 401) for x in (320, 643)],
            )
        ],
    )
    yield s.finish(
        "𢑿",
        "彐に冖、吅の下に里と殳、末に木",
        *turns(s, 234, 666, 831, 849),
        veil(s, 46, 544, 958, 692),
        *pair(s, 191, 446, 834, 563, 23),
        s.part("里", 41263, 82, 132, 471, 435),
        s.part("殳", 22694, 489, 143, 955, 428),
        s.part("木", 20718, 41, -75, 958, 128),
    )


def beard(s, x=606, t=830):
    return s.part("形", 17357, x, -76, 970, t, keep=(0, 1, 2))


def slants(s):
    p = s.glyph("乃", 9602)[0]
    yield s.finish(
        "𢒀",
        "乃の左縦を離して中に彡",
        p[:2] + p[6:],
        s.part("川", 16653, 52, -69, 260, 667, keep=(0,)),
        ink(s.part("彡", 17356, 301, 94, 578, 680), 5, 5),
    )
    yield s.finish(
        "𢒃",
        "人の中に縦と彡",
        shelter(s, 413, 844),
        s.upright(248, -64, 569),
        s.part("彡", 17356, 374, -34, 900, 532),
    )
    yield s.finish(
        "𢒄",
        "工の中央の縦の右に彡",
        s.cross(92, 914, 740, 0.75),
        s.cross(72, 955, 17, 0.72),
        solid(423, 35, 493, 760),
        s.part("彡", 17356, 547, 94, 885, 683),
    )
    yield s.finish(
        "𢒕",
        "止の下に斜めの払いと縦提、右に彡",
        s.part("止", 22572, 59, 492, 568, 840),
        ink(s.stroke("㇒", 38, 168, 348, 506), 8, 3),
        s.post(197, 12, 346, 59),
        s.stroke("㇀", 65, -67, 428, 102),
        drop(s, 330, 7, 535, 297),
        ink(s.stroke("㇒", 410, 234, 561, 455), 6, 4),
        beard(s, 587),
    )
    yield s.finish(
        "𢒠",
        "日と𠂊の下は巾、右に彡",
        s.part("日", 20195, 109, 521, 493, 836),
        ink(s.part("𠂊", 59414, 65, 288, 521, 502), 5, 5),
        cloth_part(s, 263, 153, 543),
        beard(s, 562),
    )
    yield s.finish(
        "𢒡",
        "縦の左右に口、下に土と提、右に彡",
        *[mouth(s, x, 377, x + 158, 745) for x in (62, 399)],
        s.upright(275, 74, 844, 63),
        s.cross(53, 560, 244, 0.59),
        s.stroke("㇀", 34, -55, 572, 136),
        beard(s, 576),
    )


def shadow(s, t=317):
    p = s.glyph("大", 14054)[0]
    return [
        ink(fit([p], 55, 119, 956, t), 3, 3),
        ink(s.part("彡", 17356, 176, -78, 769, 155), 12, 6),
    ]


def tails(s):
    yield s.finish(
        "𢒣", "百の下に大と彡", s.part("百", 27573, 76, 426, 913, 825), *shadow(s, 457)
    )
    yield s.finish(
        "𢒮",
        "少、白と大、下に彡",
        ink(s.part("少", 15713, 67, 557, 922, 833), 3, 7),
        ink(s.part("白", 27572, 227, 322, 779, 577), 2, 4),
        *shadow(s, 367),
    )
    yield s.finish(
        "𢒯",
        "口と彡で虍と巾を挟む",
        left(s, 235),
        *tiger(s, 248, 709, 830, 446),
        cloth_part(s, 426, 368, 690),
        beard(s, 708),
    )
    yield s.finish(
        "𢒴",
        "一の下に払いと縦、中央の白に𠂊と巾、右に彡",
        s.cross(39, 354, 726, 0.52),
        s.post(207, -73, 745, 60),
        s.part("川", 16653, 27, 71, 155, 627, keep=(0,)),
        s.part("白", 27572, 368, 493, 695, 839),
        ink(s.part("𠂊", 59414, 331, 243, 685, 478), 4, 4),
        cloth_part(s, 255, 380, 686),
        beard(s, 716),
    )


def triplets(s):
    yield s.finish(
        "𢒵",
        "臼の中は幺、下に火、右に彡",
        s.part("𦥑", 60853, 67, 367, 243, 838, keep=(0,)),
        s.part("𦥑", 60853, 432, 367, 609, 821, keep=(1,)),
        thread(s, 219, 451, 434, 833),
        s.cross(42, 642, 342, 0.49),
        ink(s.part("火", 24711, 56, -72, 614, 319), 5, 5),
        beard(s, 640),
    )
    yield s.finish(
        "𢒸",
        "左が匕と矢、中央が百と止、右に彡",
        s.part("匕", 11567, 52, 502, 324, 798),
        s.part("矢", 28139, 45, -62, 321, 476),
        s.part("百", 27573, 343, 341, 706, 804),
        s.part("武", 22578, 330, -73, 690, 312, keep=(3,)),
        beard(s, 707),
    )
    yield s.finish(
        "𢒹",
        "广の内部に木を四つ、右に彡",
        s.part("座", 16969, 36, -78, 663, 840, keep=(3,)),
        *[
            ink(s.part("木", 20718, x, b, x + 214, b + 338), 2, 3)
            for x in (178, 417)
            for b in (-64, 297)
        ],
        beard(s, 665),
    )


def walk(s, r=332):
    return s.part("後", 17425, 34, -78, r, 835, keep=(0, 1))


def walkers(s):
    yield s.finish(
        "𢓩",
        "彳の右の止に横画と上の払い",
        walk(s),
        cap(s, 376, 903, 835),
        s.part("止", 22572, 319, -32, 959, 757),
        s.cross(332, 952, 533, 0.63),
    )
    yield s.finish(
        "𢓷",
        "彳、午と卪",
        walk(s, 294),
        s.part("午", 11668, 279, -72, 642, 835),
        s.part("卪", 11712, 661, -78, 948, 746),
    )
    yield s.finish(
        "𢔍",
        "彳の右に八と人、下に月",
        walk(s, 312),
        s.part("貝", 38774, 336, 570, 936, 835, keep=(0, 1)),
        shelter(s, 381, 702, 315, 958),
        s.part("肯", 32472, 455, -79, 827, 446, keep=(0, 1, 2)),
    )
    t, p = s.glyph("戈", 18525)
    p = remap(p, lambda x, y: (x + (100 if 340 < x < 610 else 0), y))
    yield s.finish(
        "𢔹",
        "彳の右、戈の中に口と山を縦に置く",
        walk(s, 285),
        ink(fit([t], 707, 663, 867, 829), 8, 5),
        fit([p], 293, -77, 964, 838),
        mouth(s, 327, 305, 596, 491),
        ink(s.part("山", 15875, 323, 104, 561, 279), 4, 3),
    )
    a, b, c, p = s.glyph("耳", 32218)
    yield s.finish(
        "𢕃",
        "彳に𠃊と口、下に耳",
        walk(s),
        mouth(s, 548, 586, 892, 819),
        s.stroke("㇄", 358, 486, 945, 835),
        fit([a, b, c, p[:12] + p[14:]], 342, -76, 955, 458),
    )
    yield s.finish(
        "𢕎",
        "彳と二横、丷の下に中と上下の横画",
        walk(s, 308),
        s.cross(417, 880, 765, 0.58),
        s.cross(324, 946, 657, 0.61),
        drop(s, 398, 509, 537, 630),
        ink(s.stroke("㇒", 705, 526, 869, 634), 5, 4),
        s.part("中", 9573, 393, -76, 885, 508),
        s.cross(316, 954, 481, 0.54),
        s.cross(321, 950, 68, 0.56),
    )


def paths(s):
    yield s.finish(
        "𢕛",
        "彳に勹、内に旨の上を横画にして下に夊",
        walk(s, 298),
        s.part("勹", 11526, 336, 302, 945, 845),
        s.cross(395, 749, 568, 0.46),
        s.upright(534, 580, 667, 51),
        s.part("日", 20195, 421, 304, 622, 544),
        foot(s, 294, 317, -75, 972),
    )
    yield s.finish(
        "𢕜",
        "彳に午と止、右に卪",
        walk(s, 268),
        s.part("午", 11668, 278, 330, 640, 841),
        s.part("止", 22572, 299, 25, 628, 304),
        s.part("卪", 11712, 678, -79, 969, 782),
    )
    yield s.finish(
        "𢕧",
        "彳の右に縦と三横、下に一と几、末は攵",
        walk(s, 264),
        s.upright(318, 421, 835),
        *[s.cross(343, 628, b, 0.46) for b in (479, 607, 745)],
        s.cross(274, 645, 356, 0.49),
        s.part("几", 11093, 264, -72, 642, 313),
        s.part("攵", 19897, 627, -77, 968, 839),
    )
    yield s.finish(
        "𢕱",
        "彳に止、日と少を重ねる",
        walk(s),
        s.part("止", 22572, 368, 532, 950, 842),
        s.part("日", 20195, 407, 231, 885, 514),
        s.part("少", 15713, 313, -75, 964, 208),
    )
    yield s.finish(
        "𢕲",
        "彳と攵の間に录",
        walk(s, 274),
        s.part("录", 17332, 288, -79, 612, 826),
        s.part("攵", 19897, 627, -77, 969, 842),
    )
    yield s.finish(
        "𢕶",
        "彳の右に百と冖、下に夊",
        walk(s, 310),
        s.part("百", 27573, 352, 446, 947, 812),
        veil(s, 321, 252, 957, 479),
        s.cross(417, 850, 285, 0.5),
        foot(s, 239, 311, -76, 963),
    )
