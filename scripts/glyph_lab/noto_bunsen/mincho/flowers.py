"""Separated petals, stems and compound grass forms."""

from .alternates import remap
from .canes import angle
from .crossed_hands import again, mu
from .folded import folded
from .fragments import fit, solid
from .leaves import inner, leaf
from .lips import drop
from .mesh import mortar
from .mouths import mouth
from .partners import people
from .platters import eye, intersect, surround
from .prods import tap
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .summer import foot as end
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from cliffs(s)
    yield from divided(s)
    yield from claws(s)
    yield from frames(s)
    yield from flanks(s)
    yield from sides(s)
    yield from crosses_pair(s)
    yield from rows(s)
    yield from slanting(s)
    yield from joined(s)


def cliffs(s):
    yield s.finish(
        "𦱼",
        "草冠と厂、丿と折れに乙",
        *leaf(s),
        s.part("厂", 11750, 47, -78, 959, 632),
        s.part("丿", 9597, 231, -74, 453, 578),
        *folds(s, 506, True),
    )
    yield s.finish(
        "𦲃",
        "外に向く横の下に土と久、内に厶",
        *inner(s, b=582),
        s.part("土", 13234, 61, 396, 918, 665),
        ink(s.part("久", 9605, 34, -78, 923, 380), 4, 4),
        mu(s, 663, 132, 946, 358),
    )


def folds(s, x, attached=False):
    return [
        *(
            [s.post(x + 13, 412, 569)]
            if attached
            else [s.post(x + 12, 422, 509, 57, True)]
        ),
        s.bend(x + 26, 801, 257, 467),
        solid(x + 16, 282, 840, 312),
        s.post(x + 14, 155, 320, 57, True),
        ink(s.part("乙", 9633, x + 17, -46, 950, 209), 3, 6),
    ]


def separate(s, t=256):
    return [
        ink(s.part("𠂇", 59412, 47, -76, 473, t), 6, 6),
        s.cross(517, 953, t - 128, 0.51),
        s.upright(700, -72, t),
    ]


def divided(s):
    yield s.finish(
        "𦲇",
        "草冠に勿、下に離れた廾",
        *leaf(s, 653),
        s.part("勿", 11533, 55, 272, 913, 683),
        *separate(s),
    )
    yield s.finish(
        "𦲈",
        "草冠に介と二つに分かれた廾",
        *leaf(s, 651),
        shelter(s, 408, 672),
        s.part("介", 9800, 150, 284, 719, 507, keep=(1, 2)),
        *separate(s),
    )
    yield s.finish(
        "𦳡",
        "草冠と上の撇、口を囲む乚と又",
        *leaf(s, 646),
        cap(s, 178, 834, 630),
        ink(s.stroke("㇒", 66, 333, 292, 581), 6, 4),
        drop(s, 428, 427, 560, 507),
        drop(s, 644, 436, 886, 523),
        s.bend(231, 656, 303, 409),
        solid(217, 319, 699, 339),
        s.part("乚", 9634, 205, 238, 928, 450),
        again(s, 37, -77, 927, 207),
    )
    yield s.finish(
        "𦳳",
        "草冠は分け、聿は横画五本。縦画の左下に三本の払い",
        *leaf(s, 646),
        ink(
            [
                remap(
                    p,
                    lambda x, y: (x, round(242 + (y - 106) * 0.56) if y >= 106 else y),
                )
                for p in s.glyph("聿", 32380)
            ],
            2,
            4,
        ),
        *[ink(s.stroke("㇒", 73, y, 419, y + 89), 9, 10) for y in (-57, 31, 119)],
    )


def claws(s):
    p = s.glyph("尥", 15742)
    yield s.finish(
        "𦳹",
        "草冠の下に女と尥、勹の中を横一に",
        *leaf(s),
        ink(s.part("女", 14180, 34, -77, 365, 596), 7, 3),
        fit(p[1:], 389, -73, 956, 603),
        s.cross(652, 840, 264, 0.35),
    )
    yield s.finish(
        "𦴁",
        "草冠に目、囲みの下に交差",
        *leaf(s),
        eye(s, 324, 241, 821, 592),
        *angle(s, 154, 181, 934, 534),
        intersect(s, 44, -76, 957, 191),
    )
    yield s.finish(
        "𦴓",
        "草冠と厂、人の脚に尼",
        *leaf(s),
        s.part("厂", 11750, 59, -78, 948, 606),
        s.part("儿", 10839, 268, 351, 920, 568),
        s.part("尼", 15783, 193, -61, 958, 344),
    )
    yield s.finish(
        "𦴔",
        "草冠と火、下に目",
        *leaf(s, 651),
        ink(s.part("火", 24711, 44, 317, 951, 643), 4, 6),
        eye(s, 214, -77, 824, 301),
    )


def frames(s):
    yield s.finish(
        "𦴞",
        "草冠に臼の両側、斜鉤と撇が交差",
        *leaf(s),
        *mortar(s, 127, 895, 201, 574),
        s.stroke("㇂", 440, -70, 960, 624),
        ink(s.stroke("㇒", 54, -54, 804, 169), 7, 6),
    )
    yield s.finish(
        "𦴠",
        "草冠に囲いの中に八と月",
        *leaf(s),
        mouth(s, 118, -76, 907, 615),
        ink(s.stroke("㇒", 219, 289, 434, 465), 6, 4),
        s.stroke("㇏", 590, 297, 769, 488),
        s.cross(389, 658, 445, 0.39),
        s.part("月", 20657, 298, 93, 666, 366),
    )
    yield s.finish(
        "𦴱",
        "草冠と厂の内、人偏に折れと乙",
        *leaf(s),
        s.part("厂", 11750, 47, -75, 957, 616),
        s.part("亻", 9780, 218, -76, 509, 495),
        *folds(s, 508),
    )
    yield s.finish(
        "𦴲",
        "草冠と縦と目、下に夊",
        *leaf(s, 664),
        s.upright(153, 293, 642),
        eye(s, 312, 290, 866, 659),
        end(s, t=297),
    )


def flanks(s):
    yield s.finish(
        "𦴳",
        "草冠に句、離れた廾を下に",
        *leaf(s, 668),
        s.part("句", 11900, 45, 263, 921, 654),
        *separate(s),
    )
    yield s.finish(
        "𦵵",
        "草冠、卜に口と撇二つ、外に縦と下の横",
        *leaf(s),
        *angle(s, 106, -29, 947, 542),
        s.upright(490, 438, 643),
        s.cross(513, 914, 515, 0.51),
        mouth(s, 291, 72, 872, 475),
        people(s, 397, 286, 719, 380),
        people(s, 390, 180, 745, 275),
    )
    yield s.finish(
        "𦶘",
        "草冠に二点、二横と左払い、下に斤",
        *leaf(s),
        ink(s.stroke("㇒", 118, 380, 333, 548), 7, 3),
        drop(s, 671, 401, 873, 556),
        ink(s.stroke("㇒", 47, 162, 554, 625), 6, 6),
        ink(s.stroke("㇏", 563, 158, 949, 465), 6, 6),
        s.cross(304, 703, 445, 0.42),
        s.cross(69, 934, 332, 0.47),
        s.part("斤", 20069, 163, -78, 763, 256),
    )


def sides(s):
    yield s.finish(
        "𦷘",
        "草冠、左に撇と止と横、右は氏",
        *leaf(s),
        cap(s, 59, 467, 617),
        s.cross(53, 457, 362, 0.46),
        s.cross(252, 452, 206, 0.4),
        s.upright(207, 35, 561, 55),
        s.upright(77, 1, 311, 57),
        s.stroke("㇀", 30, -50, 474, 112),
        ink(s.part("氏", 22867, 490, -75, 953, 619), 4, 3),
    )
    yield s.finish(
        "𦷝",
        "草冠の横画を左右で分ける。勹と小を二段に重ねる",
        s.cross(36, 462, 727, 0.49),
        s.cross(528, 955, 723, 0.52),
        s.upright(244, 642, 836, 59),
        s.upright(642, 657, 838, 59),
        *[
            v
            for y in (-68, 291)
            for v in (
                ink(s.part("勹", 11526, 29, y, 945, y + 350), 4, 6),
                ink(s.part("小", 15709, 155, y + 20, 652, y + 221), 11, 8),
            )
        ],
    )
    yield s.finish(
        "𦷠",
        "草冠の横画は二つに割る。左に工を挟む折れ、右に爻",
        *leaf(s, 633),
        *folded(s, 53, -59, 488, 603),
        ink(s.part("爻", 25658, 519, 298, 954, 604, keep=(1,)), 5, 6),
        ink(intersect(s, 485, -63, 942, 274), 3, 3),
    )

    yield s.finish(
        "𦷡",
        "草冠に葵、天を矢にする",
        *leaf(s, 649),
        s.part("葵", 34562, 45, 325, 956, 645, keep=(1, 3)),
        ink(s.part("矢", 28139, 47, -72, 946, 407), 3, 5),
    )


def crosses_pair(s):
    yield s.finish(
        "𦷣",
        "草冠と日、下は冂の間に丁",
        *leaf(s, 652),
        sun(s, 355, 659),
        solid(472, 294, 533, 396),
        surround(s, 36, 341, 83, 921),
        s.cross(240, 727, 205, 0.51),
        s.part("亅", 9693, 310, -77, 576, 217),
        s.cross(106, 391, 96, 0.42),
        solid(633, 95, 840, 122),
    )
    yield s.finish(
        "𦷻",
        "左上は艸、忄を二つにし右は攴",
        s.part("艸", 33467, 50, 356, 586, 811),
        tap(s, 545),
        *[
            v
            for x in (62, 330)
            for v in (
                s.part("丿", 9597, x - 15, -42, x + 113, 321),
                s.upright(x + 143, -76, 356, 52),
            )
        ],
    )
    yield s.finish(
        "𦸟",
        "草冠に歺と㔾、下に开",
        *leaf(s, 642),
        s.part("歺", 22611, 75, 235, 506, 628),
        s.part("㔾", 2783, 531, 258, 925, 601),
        ink(s.part("开", 17160, 57, -77, 947, 223), 3, 4),
    )


def rows(s):
    yield s.finish(
        "𦸨",
        "草冠、一、八、口を貫く王",
        *leaf(s, 670),
        s.cross(72, 919, 593, 0.51),
        ink(s.stroke("㇒", 56, 402, 421, 604), 6, 5),
        ink(s.stroke("㇏", 592, 398, 962, 607), 7, 6),
        s.cross(263, 748, 409, 0.44),
        mouth(s, 217, 176, 821, 368),
        s.post(470, -34, 421),
        s.cross(106, 878, 124, 0.46),
        s.cross(156, 839, 44, 0.5),
        s.cross(60, 949, -41, 0.54),
    )
    yield s.finish(
        "𦸩",
        "草冠と日、二縦、中央と両端の横、下に十",
        *leaf(s, 664),
        sun(s, 391, 637),
        *[s.post(x, 114, 424) for x in (300, 632)],
        s.cross(77, 934, 325, 0.46),
        s.cross(60, 960, 226, 0.47),
        solid(327, 123, 671, 149),
        s.cross(79, 946, 41, 0.46),
        s.post(461, -77, 134),
    )
    yield s.finish(
        "𦸮",
        "草冠と冫、右は咸",
        *leaf(s),
        drop(s, 61, 289, 168, 467),
        s.stroke("㇀", 44, 82, 239, 243),
        s.part("咸", 12203, 146, -77, 958, 613),
    )


def slanting(s):
    yield s.finish(
        "𦸹",
        "草冠の下に左右の屮、中央は弓と二点",
        *leaf(s),
        s.part("艸", 33467, 60, -74, 356, 609, keep=(0,)),
        s.part("艸", 33467, 677, -72, 950, 614, keep=(1,)),
        s.part("弓", 17194, 354, -76, 673, 589),
        *[ink(s.stroke("㇒", 345, y, 549, y + 116), 9, 6) for y in (-25, 68)],
    )
    yield s.finish(
        "𦹆",
        "草冠に丅と口、中央で左右に分かれ土を置く",
        *leaf(s, 670),
        s.cross(88, 903, 570, 0.55),
        mouth(s, 208, 306, 831, 496),
        s.post(468, 325, 587),
        ink(s.stroke("㇒", 55, 111, 517, 358), 9, 5),
        ink(s.stroke("㇏", 473, 108, 948, 349), 7, 4),
        ink(drop(s, 161, 173, 280, 282), 8, 2),
        ink(s.stroke("㇒", 756, 201, 878, 306), 12, 4),
        s.upright(459, -35, 179),
        s.cross(255, 742, 49, 0.42),
        s.cross(62, 953, -39, 0.48),
    )
    yield s.finish(
        "𦹉",
        "草冠に戼、下に左右の離れた廾",
        *leaf(s),
        s.part("戼", 18603, 51, 240, 938, 599),
        *separate(s, 231),
    )


def joined(s):
    yield s.finish(
        "𦹢",
        "草冠の下に二点のしんにょうと皁",
        *leaf(s),
        s.part("迺", 40227, 42, -79, 960, 607, keep=(0, 1, 6)),
        s.part("皁", 27576, 347, 53, 919, 629),
    )
    yield s.finish(
        "𦹨",
        "草冠の下に折れと火、人の下に土",
        *leaf(s),
        s.upright(163, 323, 526),
        s.stroke("㇀", 87, 266, 386, 414),
        s.part("丿", 9597, 103, 170, 458, 609),
        ink(s.part("火", 24711, 433, 288, 939, 601), 6, 4),
        shelter(s, 79, 265),
        s.part("土", 13234, 154, -49, 838, 144),
    )
    yield s.finish(
        "𦹿",
        "草冠、人偏と厸の下に儿と夊",
        *leaf(s),
        s.part("亻", 9780, 45, -79, 358, 622),
        ink(s.part("厸", 11830, 310, 425, 932, 616), 4, 4),
        s.part("儿", 10839, 324, 206, 931, 411),
        end(s, 261, 295, -76, 958),
    )
