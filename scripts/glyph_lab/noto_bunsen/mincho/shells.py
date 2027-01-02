"""Shells, trade, and red."""

from .alternates import END, start
from .crossed_hands import again
from .crosses import upper
from .fragments import fit, solid
from .horns import word
from .jade import bar
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import pit
from .platters import surround
from .singles import Drawing, ink
from .skeins import out
from .soils import cap
from .strides import veil


def shell(s, t=482, x=54, b=-78, r=942):
    return s.part("賣", 38881, x, b, r, t, keep=(0, 1, 7, 8, 9, 10))


def price(s, r=394):
    return s.part("贖", 38967, 37, -74, r, 814, keep=(1, 2, 11, 12, 13, 14))


def scarlet(s, r=488):
    return s.part("赧", 39057, 39, -75, r, 834, keep=(0, 1, 5))


def parted(s, x, b, r, t):
    d = (r - x) // 2
    return [
        ink(s.stroke("㇒", x, b, x + d - 42, t), 9, 5),
        ink(s.stroke("㇟", x + d + 37, b + 7, r, t), 11, 6),
    ]


def crown(s, x, b, r, t):
    return s.part("賣", 38881, x, b, r, t, keep=(6,))


def store(s, x, b, r, t):
    d = (r - x) // 9
    h = (t - b) // 2
    return [
        *surround(s, b, t, x, r),
        *parted(s, x + 69, b + h + 13, r - 87, t - 37),
        mouth(s, x + 2 * d, b - 2, r - 2 * d, b + h + 10),
    ]


def partial(s, x, b, r, t):
    d = (r - x) // 3
    return [
        cap(s, x + 65, r - 59, t),
        s.cross(x, r, t - 191, 0.66),
        s.upright((x + r) // 2 - 31, b, t - 42),
        pit(s, x + 14, r - 29, t - 254, b),
        *[people(s, u, b + 146, u + d - 21, t - 292) for u in (x + 87, r - d - 48)],
    ]


def stand(s, x, b, r, t):
    d = (r - x) // 2
    return [
        *[
            v
            for i in (x, x + d + 95)
            for v in (
                s.cross(i, i + d - 104, t - 75, 0.47),
                s.upright(i + d // 2 - 79, b, t, 53),
                s.cross(i, i + d - 98, b + 38, 0.52),
            )
        ],
        s.upright(x + d - 29, b - 16, t),
    ]


def race(s):
    return s.part("趣", 39160, keep=(4, 5))


def curve_bottom(s):
    p = s.glyph("之", 9613)[0]
    return fit([[start(96, 607)] + p[3:24] + [END]], 395, -63, 976, 438)


def mold(s, x, b, r, t):
    return [
        s.upright(x, b, t),
        solid(x + 26, b + 45, r, b + 71),
        s.upright(r - 53, b, t, 53),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧴷",
        "貝偏に丅と縦と二画の払い",
        price(s, 383),
        s.cross(441, 958, 746),
        s.post(493, 271, 648),
        solid(522, 326, 694, 356),
        solid(651, 94, 713, 762),
        s.stroke("㇓", 380, -76, 930, 615),
    )
    yield s.finish(
        "𧴺",
        "撇の下に点と二画の払い、貝",
        cap(s, 104, 882, 831),
        drop(s, 161, 573, 369, 673),
        ink(s.stroke("㇒", 271, 605, 514, 756), 6, 4),
        ink(s.stroke("㇜", 66, 456, 897, 709), 8, 8),
        drop(s, 744, 459, 964, 620),
        shell(s, 435),
    )
    yield s.finish(
        "𧵏",
        "夕と卜の点を横にして貝を置く",
        s.part("夕", 14028, 53, 457, 539, 837),
        *upper(s, 602, 493, 950, 837),
        shell(s, 479),
    )
    yield s.finish(
        "𧵐",
        "貝偏に口、之の脚",
        price(s, 392),
        mouth(s, 473, 478, 929, 810),
        ink(curve_bottom(s), 8, 6),
    )
    yield s.finish(
        "𧵪",
        "貝偏の右の戈の内に刂の曲がり",
        price(s, 352),
        s.part("賊", 38841, 379, -74, 967, 842, keep=(0, 3)),
        ink(s.part("刀", 11138, 360, 46, 643, 473), 8, 3),
    )
    yield s.finish(
        "𧵯",
        "縦と目の下の横二つ、貝",
        s.post(75, 394, 836),
        s.part("目", 27746, 247, 540, 875, 825),
        s.cross(122, 943, 478, 0.56),
        s.cross(108, 968, 405, 0.58),
        shell(s, 389),
    )
    yield s.finish(
        "𧶌",
        "壺の上部に二、左右の払いと貝",
        crown(s, 118, 654, 890, 840),
        veil(s, 46, 516, 952, 639),
        s.cross(184, 818, 504, 0.53),
        s.cross(338, 663, 419, 0.53),
        *out(s, 49, 332, 956, 482),
        shell(s, 355),
    )
    yield s.finish(
        "𧶎",
        "宀の下に二と折れ、下に貝",
        s.part("字", 15348, 58, 647, 949, 839, keep=(1,)),
        s.cross(253, 752, 638, 0.49),
        solid(466, 477, 530, 651),
        s.cross(294, 758, 554, 0.47),
        ink(s.stroke("㇓", 164, 462, 260, 590), 15, 3),
        ink(s.stroke("㇆", 201, 397, 935, 526), 4, 6),
        shell(s, 396),
    )
    yield s.finish(
        "𧶜",
        "亠に冖と儿を重ね貝を置く",
        bar(s, 73, 711, 919, 837),
        veil(s, 47, 486, 953, 619),
        *parted(s, 89, 441, 922, 684),
        shell(s, 472),
    )
    yield s.finish(
        "𧶝",
        "雨の上を二つの口に改め貝を置く",
        s.cross(47, 955, 748),
        s.post(120, 503, 667, 56, True),
        s.bend(605, 817, 505, 665, 59),
        *[solid(x, 470, x + 60, 766) for x in (354, 552)],
        solid(138, 636, 379, 664),
        *[solid(x, 549, x + 242, 577) for x in (150, 581)],
        shell(s, 433),
    )
    yield s.finish(
        "𧶢",
        "癶の下に弓と貝。弓の右下に鉤を付ける",
        ink(s.part("癶", 27563, 51, 497, 959, 838), 3, 3),
        solid(430, 780, 575, 810),
        ink(s.part("弓", 17194, 83, -70, 419, 486), 6, 3),
        ink(s.part("貝", 38774, 423, -73, 918, 489), 6, 4),
    )
    yield s.finish(
        "𧷇",
        "聿から縦を払いに返し貝を置く",
        s.bend(158, 794, 530, 797),
        s.cross(65, 966, 654, 0.62),
        s.cross(44, 946, 477, 0.56),
        solid(182, 561, 826, 590),
        ink(s.stroke("㇓", 83, 333, 538, 838), 3, 5),
        ink(s.stroke("㇏", 448, 326, 968, 503), 9, 6),
        ink(s.stroke("㇒", 643, 375, 874, 450), 5, 4),
        ink(s.stroke("㇒", 116, 395, 246, 458), 4, 5),
        shell(s, 332),
    )
    yield s.finish(
        "𧷊", "貝偏に撇と両の内の人二つ", price(s, 344), *partial(s, 379, -68, 951, 836)
    )
    yield s.finish(
        "𧷋",
        "襾の下に女と貝",
        s.cross(62, 949, 754),
        *surround(s, 586, 740),
        solid(360, 596, 418, 770),
        solid(566, 596, 625, 770),
        solid(396, 609, 584, 639),
        ink(s.part("女", 14180, 48, 349, 950, 572), 4, 6),
        shell(s, 357),
    )
    yield s.finish(
        "𧷗",
        "士に冂の内の儿と口、貝",
        crown(s, 63, 665, 959, 841),
        *store(s, 140, 376, 894, 647),
        shell(s, 368),
    )
    yield s.finish(
        "𧷞",
        "二と冖に儿と口、貝",
        s.cross(151, 848, 764, 0.71),
        s.cross(58, 937, 675, 0.67),
        veil(s, 71, 413, 943, 588),
        *parted(s, 109, 460, 902, 652),
        mouth(s, 239, 339, 806, 493),
        shell(s, 343),
    )
    yield s.finish(
        "𧷢",
        "貝偏に戊の内の臣",
        price(s, 313),
        s.part("賊", 38841, 358, -74, 971, 836, keep=(0, 3)),
        ink(s.stroke("㇓", 268, -73, 448, 634), 11, 4),
        s.part("臣", 33137, 468, 104, 632, 514),
    )
    yield s.finish(
        "𧷧",
        "雨の右上を横に伸ばし又と貝を添える",
        *surround(s, 401, 695, 56, 504),
        *upper(s, 245, 403, 509, 842),
        *[drop(s, x, y, x + 93, y + 69) for x in (130, 326) for y in (432, 534)],
        again(s, 525, 382, 951, 774),
        shell(s, 407),
    )
    yield s.finish(
        "𧷨",
        "士と儿と冖に分、貝",
        crown(s, 52, 684, 944, 841),
        *parted(s, 66, 599, 917, 726),
        veil(s, 48, 453, 964, 584),
        *out(s, 58, 361, 953, 495),
        ink(s.part("刀", 11138, 256, 325, 741, 449), 10, 9),
        shell(s, 306),
    )
    yield s.finish(
        "𧷩",
        "二つの干に縦と口と横、下に貝",
        *stand(s, 71, 638, 933, 826),
        mouth(s, 196, 450, 837, 619),
        s.cross(40, 963, 403, 0.6),
        solid(473, 420, 533, 675),
        shell(s, 377),
    )
    yield s.finish(
        "𧷲",
        "貝偏に戊の左を十と出にする",
        ink(price(s, 311), 4, 1),
        s.part("賊", 38841, 331, -73, 964, 834, keep=(3,)),
        s.part("賊", 38841, 764, 681, 912, 824, keep=(0,)),
        s.upright(454, 618, 834, 59),
        s.cross(348, 586, 718, 0.5),
        ink(s.part("出", 11127, 344, 126, 583, 565), 6, 2),
    )
    yield s.finish(
        "𧸇",
        "士の下の儿と冂の内の儿口、貝",
        crown(s, 52, 683, 951, 842),
        *parted(s, 68, 567, 961, 711),
        *store(s, 137, 349, 897, 539),
        shell(s, 330),
    )
    yield s.finish(
        "𧸕",
        "貝偏に米の下を両と二人に替える",
        price(s, 301),
        solid(545, 560, 606, 841),
        solid(670, 560, 731, 840),
        drop(s, 369, 638, 471, 814),
        ink(s.stroke("㇒", 755, 617, 892, 818), 8, 6),
        s.part("雨", 43272, 317, -74, 962, 629, keep=(4,)),
        *[ink(s.part("入", 10898, x, 94, x + 139, 333), 12, 6) for x in (442, 700)],
    )
    yield s.finish(
        "𧸸",
        "貝偏に⺈と厂、二つの匕、下に言",
        price(s, 314),
        s.part("厂", 11750, 289, -68, 944, 692),
        ink(s.stroke("㇒", 299, 553, 635, 839), 7, 6),
        ink(s.stroke("㇇", 541, 622, 776, 799), 4, 4),
        s.cross(499, 693, 527, 0.41),
        ink(s.stroke("㇒", 766, 495, 915, 582), 7, 4),
        s.stroke("㇀", 463, 412, 698, 477),
        s.upright(490, 437, 632),
        ink(s.stroke("㇟", 735, 421, 946, 641), 6, 5),
        word(s, 382, 427, -73, 933),
    )
    yield s.finish(
        "𧹉",
        "章の右に亼と二と貝",
        s.part("章", 29527, 42, -69, 459, 838),
        ink(s.part("亼", 9781, 445, 576, 951, 837), 7, 5),
        s.cross(489, 884, 483, 0.56),
        s.cross(458, 937, 404, 0.58),
        shell(s, 375, 468, -77, 955),
    )
    yield s.finish(
        "𧹎",
        "貝偏の右に士と儿と冂の内の儿口、貝",
        price(s, 302),
        crown(s, 336, 680, 964, 843),
        *parted(s, 343, 570, 949, 714),
        *store(s, 393, 321, 917, 565),
        shell(s, 308, 347, -77, 940),
    )
    yield s.finish(
        "𧹧",
        "赤偏に尸の内の四点と心の鉤",
        scarlet(s, 446),
        s.part("尸", 15778, 392, -73, 973, 820),
        ink(s.stroke("㇟", 674, -42, 966, 400), 9, 5),
        *[
            ink(s.stroke("㇔", x, y, x + 94, y + 124), 12, 6)
            for x in (527, 765)
            for y in (83, 254)
        ],
    )
    yield s.finish(
        "𧻘",
        "走に縦と三つの斜め、刀",
        *race(s),
        s.upright(509, 97, 831),
        *[ink(s.stroke("㇒", 397, y, 654, y + 153), 6, 6) for y in (204, 399, 594)],
        ink(s.part("刀", 11138, 673, 111, 967, 792), 8, 3),
    )
