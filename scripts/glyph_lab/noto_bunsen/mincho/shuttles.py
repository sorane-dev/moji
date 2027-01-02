"""Sight, words, boars and moving compounds."""

from .alternates import END, curve, line, start
from .blood import cloth
from .boars import curved_hook
from .bowstrings import grip
from .crooks import dyad, page
from .crosses import upper
from .filaments import thread
from .fragments import fit, solid
from .horns import said, word
from .lips import drop
from .mouths import mouth
from .partners import net, people
from .pits import pit
from .runners import feet
from .shells import shell
from .singles import Drawing, collect, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .tiers import stepped
from .tigers import bug
from .towns import slope
from .tracks import month
from .trails import move, single
from .walking import tight


def pillars(s, b, extra):
    yield s.upright(195, b, 776)
    yield s.upright(333, b, 835)
    yield s.upright(634, b, 835)
    yield s.cross(449, 917, 699, 0.47)
    if extra:
        yield from dyad(s, 478, b + 56, 884, 669)
    else:
        yield s.cross(472, 919, 586, 0.5)


def under(s, b):
    return [
        veil(s, 44, b - 90, 962, b + 56),
        s.part("覚", 37319, 54, -76, 941, b - 49, keep=(2, 3, 4, 5)),
    ]


def views(s):
    yield s.finish(
        "𮕋",
        "虫と罒、左に二と提と払い、右に曲げと口",
        bug(s, 362),
        *net(s, 381, 557, 928, 816),
        s.cross(351, 548, 422, 0.38),
        s.cross(366, 544, 300, 0.37),
        slope(s, 364, 131, 544, 231),
        ink(s.stroke("㇓", 300, -74, 562, 532), 9, 4),
        s.stroke("㇟", 600, -51, 963, 531),
        s.stroke("㇙", 694, 39, 841, 514),
        s.bend(714, 877, 310, 491, 48),
        solid(728, 338, 903, 362),
        ink(s.stroke("㇏", 786, 198, 962, 350), 7, 4),
    )
    yield s.finish(
        "𮖾",
        "衣偏と圖、中の口と囬を区別",
        cloth(s, 379),
        s.part("囗", 13116, 396, -77, 951, 817),
        s.part("口", 11898, 525, 495, 826, 701),
        s.cross(478, 856, 405, 0.43),
        solid(629, 423, 687, 529),
        s.part("囬", 13149, 509, 74, 819, 373),
    )
    yield s.finish(
        "𮗂",
        "覀の下に甲、その周りに縦と横",
        s.part("覀", 37276, 55, 466, 950, 829),
        s.part("甲", 26959, 221, -78, 814, 445),
        s.upright(105, -6, 391),
        s.cross(144, 956, 34, 0.64),
    )
    for ch, extra in (("𮗓", False), ("𮗖", True)):
        yield s.finish(
            ch,
            "二縦と" + ("十と丷" if extra else "二を通す縦") + "、冖と見",
            *pillars(s, 476, extra),
            *under(s, 486),
        )
    yield s.finish(
        "𮗘",
        "上は段状の折れと𠂉と二、下に見",
        fit(collect(stepped(s)), 109, 425, 517, 814),
        s.part("𠂉", 59413, 516, 619, 932, 837),
        s.cross(611, 871, 563, 0.51),
        s.cross(575, 926, 463, 0.57),
        s.part("覚", 37319, 56, -78, 960, 425, keep=(2, 3, 4, 5)),
    )
    yield s.finish(
        "𮗜",
        "𦥑と与、冖と見",
        *grip(s, 122, 893, 487, 823),
        ink(s.part("与", 9527, 340, 519, 681, 831), 7, 4),
        veil(s, 50, 399, 947, 529),
        s.part("覚", 37319, 44, -75, 958, 407, keep=(2, 3, 4, 5)),
    )
    p = s.glyph("角", 37403)[3]
    yield s.finish(
        "𮗠",
        "角の縦を下へ出し、上の払いに点を添える",
        *s.part("角", 37403, keep=(0, 2, 4, 5)),
        p[:20]
        + [
            line(251, 569),
            line(237, 590),
            curve((266, 617), (314, 673), (342, 702)),
            line(570, 702),
            curve((547, 657), (518, 624), (478, 598)),
            line(506, 584),
        ]
        + p[21:],
        drop(s, 335, 548, 554, 667),
        s.post(484, -74, 195, 63),
    )


def speech(s):
    yield s.finish(
        "𮘎",
        "亠の下に二と口、左右に幺",
        s.upright(457, 684, 839),
        s.cross(52, 942, 669, 0.63),
        *[thread(s, x, -48, x + 290, 636) for x in (39, 678)],
        s.cross(363, 632, 510, 0.4),
        s.cross(352, 644, 371, 0.4),
        mouth(s, 350, -67, 650, 283),
    )
    yield s.finish(
        "𮘐",
        "八の下に广、儿の下は言",
        ink(s.stroke("㇒", 50, 597, 414, 830), 11, 7),
        drop(s, 595, 659, 952, 831),
        s.upright(460, 615, 840),
        fit(
            [s.glyph("虎", 35723)[2][:5] + [line(211, 586), line(147, 578), END]],
            44,
            -76,
            220,
            720,
        ),
        s.cross(185, 932, 599, 0.55),
        ink(s.stroke("㇓", 269, 425, 477, 617), 12, 6),
        s.stroke("㇟", 615, 455, 900, 620),
        word(s, 433, 239, -77, 941),
    )
    yield s.finish(
        "𮘤",
        "二本の縦と十と丷。横画と八の下に言を広く置く",
        *list(pillars(s, 461, True))[:4],
        drop(s, 462, 493, 600, 668),
        ink(s.stroke("㇒", 735, 474, 882, 667), 20, 7),
        s.cross(46, 955, 446, 0.61),
        ink(s.stroke("㇒", 55, 242, 372, 468), 9, 6),
        ink(s.stroke("㇏", 691, 234, 961, 465), 11, 4),
        s.cross(322, 649, 350, 0.39),
        s.cross(153, 862, 264, 0.47),
        s.cross(265, 769, 198, 0.46),
        s.cross(255, 761, 127, 0.45),
        *tight(s, 236, -78, 773, 83),
    )
    yield s.finish(
        "𮘹",
        "言偏、䒑とヨを二本の縦が貫き下に从",
        said(s, 335),
        *dyad(s, 411, 654, 851, 834),
        s.cross(373, 955, 591, 0.55),
        s.bend(413, 833, 243, 509),
        solid(399, 266, 844, 293),
        s.cross(363, 963, 378, 0.52),
        *[s.post(x, 282, 609, 53) for x in (498, 685)],
        *[people(s, x, -65, x + 286, 223) for x in (338, 663)],
    )
    yield s.finish(
        "𮙆",
        "言偏と亠、共の下に言",
        said(s, 346),
        s.upright(601, 738, 838),
        s.cross(359, 947, 715, 0.56),
        s.cross(393, 935, 569, 0.52),
        s.cross(369, 956, 471, 0.52),
        *[s.post(x, 464, 688, 55) for x in (477, 759)],
        ink(s.stroke("㇒", 313, 291, 538, 479), 9, 6),
        ink(s.stroke("㇏", 762, 323, 963, 478), 9, 4),
        word(s, 420, 445, -76, 837),
    )


def principal(s, x):
    return [pit(s, x, x + 418, 822, 362), s.part("主", 9592, x + 79, 460, x + 323, 803)]


def brow(s, x, b, r, t, two=False):
    return [
        *tight(s, x, b, r, t),
        *[
            solid(u - 30, b + 44, u + 31, t - 36)
            for u in ([(x * 2 + r) // 3, (x + 2 * r) // 3] if two else [(x + r) // 2])
        ],
    ]


def lower(s, t, x=45, r=954):
    p = s.glyph("豕", 38651)[0]
    h = t + 77
    m = (r + x) // 2
    return [
        fit([[start(443, 710)] + p[10:30] + [END]], x, -77, m + 105, t),
        ink(
            s.stroke("㇒", m + 7, t - h * 49 // 100, r - 104, t - h * 14 // 100), 12, 8
        ),
        ink(
            s.stroke("㇏", m + 22, t - h * 83 // 100, r - 5, t - h * 44 // 100), 11, 14
        ),
    ]


def herds(s):
    yield s.finish(
        "𮙘",
        "二つの主を凵に収め、その下に豆",
        *principal(s, 77),
        *principal(s, 521),
        s.part("豆", 38628, 52, -56, 955, 346),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𮙚",
        "一の下に凵、豕の右を点とする",
        pit(s, 115, 892, 645, -72),
        s.cross(63, 945, 749, 0.64),
        fit([[start(443, 710)] + p[10:30] + [END]], 218, 109, 603, 771),
        ink(s.stroke("㇒", 539, 396, 761, 663), 10, 5),
        drop(s, 545, 195, 773, 413),
    )
    yield s.finish(
        "𮙛",
        "一と丷の下は豕、上の二つの横を縦でつなぐ",
        s.cross(62, 939, 724, 0.71),
        solid(465, 478, 533, 744),
        *dyad(s, 207, 513, 797, 693),
        s.cross(66, 961, 461, 0.58),
        *lower(s, 481),
    )
    for ch, two in (("𮙝", False), ("𮙠", True)):
        yield s.finish(
            ch,
            ("三室" if two else "二室") + "の枠を𠂉と豕の間に置く",
            s.part("𠂉", 59413, 47, 472, 938, 837),
            *brow(s, 172, 375, 884, 613, two),
            *lower(s, 419),
        )
    yield s.finish(
        "𮙞",
        "丷の下に二室、豕の下部を置く",
        *dyad(s, 227, 609, 792, 837),
        *brow(s, 154, 361, 890, 640),
        *lower(s, 405),
    )
    yield s.finish(
        "𮙟",
        "一と田の下に豕を収める",
        *page(s),
        s.cross(236, 931, 331, 0.45),
        *lower(s, 346, 212, 951),
    )


def repeated(s, x, b, r, t):
    h = (t - b) * 34 // 100
    return [
        ink(s.part("刀", 11138, x + 12, b + (t - b) - h + 12, r - 29, t), 9, 9),
        shell(s, t - h - 2, x, b, r),
    ]


def costs(s):
    yield s.finish(
        "𮚑",
        "上に龸、尸の中に貝",
        s.part("堂", 13560, 42, 526, 961, 834, keep=(0, 1)),
        s.part("屓", 15820, 49, -83, 963, 595),
    )
    yield s.finish(
        "𮚰",
        "刀の下に貝を置き、三つ重ねる",
        *repeated(s, 173, 353, 846, 827),
        *repeated(s, 41, -76, 496, 361),
        *repeated(s, 513, -76, 967, 361),
    )
    yield s.finish(
        "𮜬",
        "足と幺、言、幺の下に夂",
        feet(s, 361),
        *[ink(s.part("幺", 16889, x, 356, x + 153, 825), 8, 6) for x in (358, 801)],
        word(s, 813, 526, 334, 792),
        ink(s.part("夂", 13988, 349, -73, 955, 309), 6, 3),
    )
    yield s.finish(
        "𮝾",
        "辰の二本の横の間に縦を足す",
        s.part("辰", 40038),
        solid(519, 399, 582, 570),
    )


def travelling(s):
    yield s.finish(
        "𮞂",
        "一点の辶と卜、乙",
        single(s),
        *upper(s, 579, 508, 895, 832),
        s.part("乙", 9633, 350, 80, 942, 563),
    )
    yield s.finish(
        "𮞅",
        "一点の辶に撇、縦と提、交差する払い",
        single(s),
        cap(s, 358, 885, 837),
        s.upright(362, 119, 799),
        slope(s, 312, 73, 676, 224),
        ink(s.stroke("㇏", 418, 131, 963, 742), 7, 4),
        ink(s.stroke("㇒", 619, 380, 894, 671), 10, 6),
    )
    yield s.finish(
        "𮞘",
        "二点の辶、丅と八と月",
        move(s),
        s.cross(320, 951, 737, 0.62),
        ink(s.stroke("㇒", 298, 564, 514, 713), 9, 4),
        drop(s, 700, 575, 930, 704),
        *month(s, 378, 59, 879, 567),
        s.post(594, 50, 761, 60),
    )
    yield s.finish(
        "𮞙",
        "二点の辶、丅と八と冉",
        move(s),
        s.cross(320, 951, 737, 0.62),
        ink(s.stroke("㇒", 294, 560, 504, 701), 9, 4),
        drop(s, 696, 561, 936, 701),
        s.part("冉", 10954, 306, 61, 944, 761),
    )
    yield s.finish(
        "𮞚", "二点の辶に尭", move(s), s.part("尭", 15755, 307, 63, 958, 825)
    )
    p = s.glyph("鳥", 46081)[4]
    yield s.finish(
        "𮞽",
        "一点の辶、鳥の中に方",
        single(s),
        fit([p, *s.glyph("鳥", 46081)[5:]], 366, 76, 957, 832),
        ink(s.part("方", 20103, 334, 67, 721, 289), 6, 5),
    )
    yield s.finish(
        "𨗇",
        "一点の辶と覀、𠆢に点と龴",
        single(s),
        s.part("覀", 37276, 319, 460, 950, 826),
        shelter(s, 269, 503, 300, 959),
        drop(s, 534, 249, 690, 351),
        ink(s.part("龴", 47433, 398, 63, 893, 238), 8, 6),
    )
    yield s.finish(
        "𮟃",
        "一点の辶と罒、横の下に二本ずつの撇と点、中央に縦",
        single(s),
        *net(s, 390, 587, 885, 816),
        s.cross(329, 933, 514, 0.56),
        ink(s.stroke("㇒", 432, 337, 599, 482), 10, 5),
        drop(s, 338, 261, 509, 425),
        ink(s.stroke("㇒", 309, 142, 780, 489), 10, 6),
        s.post(584, 56, 333),
        ink(s.stroke("㇒", 753, 222, 931, 359), 11, 6),
        drop(s, 621, 103, 938, 270),
    )
    yield s.finish(
        "𮟞",
        "一点の辶、人と丷、両の四室に人を置く",
        single(s),
        shelter(s, 574, 836, 293, 964),
        *dyad(s, 432, 556, 830, 661),
        s.post(373, 78, 523, 56),
        curved_hook(s, 409, 73, 906, 540),
        s.post(604, 52, 718, 59),
        *[people(s, x, y, x + 122, y + 123) for y in (184, 320) for x in (450, 680)],
    )


def draw(original):
    s = Drawing(original)
    yield from views(s)
    yield from speech(s)
    yield from herds(s)
    yield from costs(s)
    yield from travelling(s)
