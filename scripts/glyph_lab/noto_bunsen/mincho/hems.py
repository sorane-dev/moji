"""Robe folds, framed clothes and 衤."""

from .alternates import END, remap, start
from .bends import flick
from .blood import cloth
from .crossed_hands import again
from .fragments import solid
from .jade import bar
from .linens import linked
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .pits import knife, pit
from .singles import Drawing, ink
from .soils import cap
from .strides import veil
from .sunshine import sun


def hem(s, t=274):
    return s.part("𧘇", 61028, 41, -74, 957, t)


def skirted(s, t=352):
    return ink(s.part("衣", 36646, 44, -65, 953, t), 3, 4)


def cover(s):
    return bar(s, 51, 710, 954, 835)


def frame(s):
    return [s.part("冂", 10946, 114, 286, 882, 749), flick(s, 464, 711)]


def cut(s, top):
    a, b, c, p = s.glyph("裁", 36827)
    return [a, b, c, [start(42, 540)] + p[7:35] + [END], top]


def long(s, x=413):
    return [
        solid(x + 47, -8, x + 109, 276),
        s.stroke("㇀", x - 28, -52, x + 276, 54),
        ink(s.stroke("㇏", x + 182, -62, x + 511, 382), 8, 6),
        ink(s.stroke("㇒", x + 282, 125, x + 487, 371), 12, 6),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧘦",
        "亠の下に王と衣の脚",
        cover(s),
        s.part("王", 26218, 60, 265, 951, 648),
        hem(s, 294),
    )
    yield s.finish(
        "𧘧",
        "衣偏に撇と三横の折れ",
        cloth(s, 387),
        cap(s, 366, 884, 820),
        remap(
            s.stroke("㇉", 442, -63, 901, 747),
            lambda x, y: (x + round((y - 367) * 0.23) if x < 625 else x, y),
        ),
        s.cross(405, 958, 605),
        s.cross(375, 962, 478),
    )
    yield s.finish(
        "𧘫",
        "亠と屮に横を足して衣の脚を置く",
        cover(s),
        s.part("屮", 15869, 148, 289, 826, 676),
        s.cross(51, 950, 239),
        hem(s, 260),
    )
    yield s.finish(
        "𧘮",
        "亠と凶の下に衣の脚",
        cover(s),
        s.part("凶", 11119, 166, 338, 845, 665),
        hem(s, 319),
    )
    yield s.finish(
        "𧘵",
        "衣偏に縦の払いと斜鉤を通す横",
        cloth(s, 350),
        ink(s.stroke("㇓", 319, -69, 593, 836), 7, 3),
        ink(s.stroke("㇂", 648, -73, 949, 837), 6, 2),
        s.cross(375, 959, 427),
        drop(s, 755, 547, 917, 721),
    )
    yield s.finish(
        "𧘷",
        "衣偏に爪の末筆を曲げる形",
        cloth(s, 351),
        s.part("𠂆", 59411, 339, -64, 903, 830),
        s.upright(606, -73, 718),
        s.stroke("㇟", 763, -46, 959, 716),
    )
    yield s.finish(
        "𧘾",
        "衣偏の横の下に交差した払いと衣の脚",
        cloth(s, 377),
        s.cross(393, 952, 769),
        ink(s.stroke("㇒", 468, 533, 687, 775), 12, 6),
        ink(drop(s, 389, 408, 576, 582), 7, 5),
        ink(s.stroke("㇒", 332, 177, 852, 630), 3, 4),
        *long(s, 427),
    )
    yield s.finish(
        "𧙮",
        "衣偏に丷を載せた几と立刀",
        cloth(s, 357),
        ink(s.part("䒑", 7005, 351, 576, 686, 829), 6, 4),
        s.stroke("㇓", 320, -68, 522, 535),
        s.stroke("㇙", 554, -56, 764, 547),
        knife(s, 718, -70, 936, 833),
    )
    yield s.finish(
        "𧚛",
        "中央の丿と縦の左右に点を置き下に衣",
        s.cross(40, 949, 615),
        ink(s.stroke("㇓", 62, 326, 368, 831), 12, 2),
        s.upright(628, 345, 835),
        ink(drop(s, 74, 664, 204, 790), 14, 9),
        *[
            ink(drop(s, x, y, x + 129, y + 106), 15, 11)
            for x, y in ((343, 393), (467, 478), (755, 392))
        ],
        ink(skirted(s, 362), 1, 3),
    )
    yield s.finish(
        "𧚝",
        "裁の上の十を二横と縦に替える",
        *cut(
            s,
            [
                s.cross(51, 532, 624, 0.74),
                s.cross(62, 511, 724, 0.68),
                s.upright(259, 512, 836),
            ],
        ),
    )
    yield s.finish(
        "𧚡",
        "冂に王を入れ下に衣",
        *frame(s),
        s.part("王", 26218, 231, 365, 758, 643),
        skirted(s, 340),
    )
    yield s.finish(
        "𧚰",
        "亠と叕の下に衣の脚",
        cover(s),
        *[
            ink(s.part("又", 11858, x, y, x + 384, y + 199), 9, 7)
            for x in (80, 530)
            for y in (241, 468)
        ],
        hem(s, 228),
    )
    yield s.finish(
        "𧚱",
        "亠の下に巛と口と衣の脚",
        cover(s),
        ink(s.part("巛", 16651, 188, 474, 807, 679), 7, 6),
        mouth(s, 203, 222, 824, 460),
        hem(s, 251),
    )
    yield s.finish(
        "𧚲",
        "巛と月と立刀の下に衣",
        ink(s.part("巛", 16651, 128, 626, 549, 835), 9, 5),
        s.part("肙", 32426, 138, 354, 569, 618, keep=(0, 1, 2)),
        s.part("刂", 11140, 654, 308, 925, 834),
        skirted(s, 326),
    )
    yield s.finish(
        "𧚵",
        "火と日の下に衣",
        ink(s.part("火", 24711, 55, 556, 938, 835), 4, 5),
        sun(s, 324, 563, 228, 804),
        skirted(s, 311),
    )
    yield s.finish(
        "𧛓",
        "衣偏に虍の中に夊",
        cloth(s, 345),
        *tiger(s, 320, 951, 836, 347),
        ink(s.part("夂", 13988, 435, -66, 957, 333), 6, 4),
    )
    yield s.finish(
        "𧛙",
        "亠と爪の下に子を重ねた木と衣の脚",
        cover(s),
        s.part("乊", 9612, 161, 614, 833, 689, keep=(2,)),
        ink(s.stroke("㇒", 103, 435, 237, 616), 9, 5),
        drop(s, 374, 518, 485, 601),
        drop(s, 741, 510, 901, 609),
        s.part("子", 15340, 61, 201, 944, 510),
        ink(s.stroke("㇒", 56, 109, 470, 316), 5, 6),
        ink(s.stroke("㇏", 530, 122, 941, 311), 5, 5),
        hem(s, 155),
    )
    yield s.finish(
        "𧛠",
        "衣偏に戈の内に工と八",
        cloth(s, 351),
        s.part("戎", 18534, 362, -71, 964, 836, keep=(0, 1)),
        s.part("工", 16667, 373, 227, 638, 484),
        ink(s.stroke("㇒", 331, -50, 474, 186), 9, 3),
        drop(s, 507, 41, 590, 174),
    )
    yield s.finish(
        "𧛦", "裁の上の十を市に替える", *cut(s, s.part("市", 16705, 57, 578, 517, 831))
    )
    yield s.finish(
        "𧛧",
        "口偏に袲",
        mouth(s, 67, 87, 317, 733),
        s.part("袲", 36796, 297, -73, 958, 833),
    )
    yield s.finish(
        "𧛲",
        "冂に圭を入れ下に衣",
        *frame(s),
        s.part("圭", 13250, 239, 361, 763, 648),
        skirted(s, 326),
    )
    yield s.finish(
        "𧛳",
        "衣偏に横と払いの下に凵と氺",
        cloth(s, 346),
        ink(s.stroke("㇒", 333, 502, 569, 830), 7, 5),
        s.cross(444, 947, 677),
        pit(s, 379, 930, 521, -60),
        s.part("黍", 46935, 459, 96, 843, 605, keep=(0, 1, 2, 3, 4)),
    )
    yield s.finish(
        "𧜍",
        "亠と次の下に毌と衣の脚",
        cover(s),
        s.part("次", 22447, 58, 421, 944, 676),
        mouth(s, 207, 126, 808, 401),
        s.cross(48, 943, 254, 0.73),
        solid(466, 142, 531, 367),
        hem(s, 151),
    )
    yield s.finish(
        "𧜯",
        "文と呆の下に衣の脚",
        s.part("文", 20020, 52, 501, 950, 836),
        mouth(s, 203, 282, 796, 514),
        s.cross(54, 951, 208),
        solid(465, 118, 531, 315),
        ink(s.stroke("㇒", 51, 85, 481, 228), 6, 6),
        ink(s.stroke("㇏", 508, 141, 939, 220), 7, 6),
        hem(s, 147),
    )
    yield s.finish(
        "𧜷",
        "尸に火を入れ又と並べ下に衣",
        s.part("尸", 15778, 38, 239, 537, 842),
        s.cross(182, 483, 523, 0.57),
        ink(s.stroke("㇓", 118, 307, 357, 491), 14, 7),
        drop(s, 299, 321, 485, 411),
        s.stroke("㇒", 310, 390, 510, 486),
        drop(s, 170, 409, 233, 480),
        again(s, 570, 276, 953, 808),
        skirted(s, 284),
    )
    yield s.finish(
        "𧜸",
        "亠の下の二つの縦から払いを分け衣の脚を置く",
        cover(s),
        s.cross(164, 835, 598),
        *[solid(x, 187, x + 60, 618) for x in (246, 685)],
        *[
            ink(s.stroke("㇒", x, y, x + 185, y + 177), 7, 6)
            for x in (79, 527)
            for y in (196, 402)
        ],
        *[
            ink(s.stroke("㇏", x, y, x + 183, y + 184), 8, 5)
            for x in (285, 731)
            for y in (215, 407)
        ],
        hem(s, 193),
    )
    yield s.finish(
        "𧝑",
        "亠の下の工四つと衣の脚",
        cover(s),
        *[
            ink(s.part("工", 16667, x, y, x + 374, y + 166), 4, 5)
            for x in (86, 539)
            for y in (295, 488)
        ],
        hem(s, 274),
    )
    yield s.finish(
        "𧝚",
        "癸と丸の下に衣",
        s.part("癸", 27565, 55, 333, 484, 566, keep=(1,)),
        s.part("癸", 27565, 51, 582, 525, 834, keep=(2, 3)),
        drop(s, 61, 667, 146, 750),
        s.part("丸", 9588, 517, 322, 954, 825),
        skirted(s, 298),
    )
    yield s.finish(
        "𧝪",
        "衣偏の横に覀と土と寸",
        cloth(s, 336),
        s.part("覀", 37276, 358, 325, 676, 800),
        s.upright(480, -11, 290),
        s.cross(369, 691, 188),
        s.stroke("㇀", 327, -68, 711, 70),
        s.part("寸", 15671, 688, -70, 956, 832, keep=(1,)),
        drop(s, 710, 202, 805, 456),
    )
    yield s.finish(
        "𧝫",
        "衣偏に二つの廿と冖と巾",
        cloth(s, 348),
        s.part("卌", 11673, 335, 469, 957, 834),
        solid(416, 501, 556, 533),
        solid(672, 501, 834, 533),
        veil(s, 333, 227, 965, 455),
        linked(s, 273, 424, 875, 399),
    )
    yield s.finish(
        "𧝻",
        "亠と舟と火と廾の下に衣の脚。舟の横画は右上がり",
        cover(s),
        ink(s.part("搫", 19384, 85, 194, 459, 678, keep=(0, 1, 2, 3)), 7, 0),
        ink(s.part("焚", 25042, 496, 419, 942, 683, keep=(0, 1)), 6, 3),
        s.part("廾", 17158, 507, 201, 936, 402),
        hem(s, 162),
    )
    yield s.finish(
        "𧝾",
        "亠と臼の左、爪と囲いの下に衣の脚",
        cover(s),
        s.part("叟", 11889, 68, 148, 313, 677, keep=(3,)),
        ink(s.part("爫", 25632, 354, 491, 937, 699), 6, 4),
        s.cross(354, 945, 429, 0.68),
        solid(613, 190, 674, 453),
        mouth(s, 421, 209, 888, 392),
        hem(s, 185),
    )
