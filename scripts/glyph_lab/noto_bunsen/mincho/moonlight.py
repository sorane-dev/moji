"""Days, extending arms beneath a cart, moons, and first tree forms."""

from .alternates import END, curve, line, shift, start
from .bends import flick
from .clapping import twin
from .effort import horn
from .fragments import fit, solid
from .initial_lines import small_cross
from .lips import drop
from .mouths import mouth
from .palms import loop
from .partners import net, people
from .pits import pit
from .prods import cloth, tap
from .singles import Drawing, ink
from .soils import cap
from .sunshine import legs, sun, tick


def draw(original):
    s = Drawing(original)
    yield from suns(s)
    yield from canopies(s)
    yield from small(s)
    yield from jars(s)
    yield from sweeping(s)
    yield from moons(s)
    yield from horns(s)
    yield from timber(s)
    yield from trees(s)


def hills(s, x, b, r, t):
    return [
        cap(s, x, r, t),
        solid((x + r) // 2 - 30, b, (x + r) // 2 + 22, t - 79),
        *[
            people(s, l, b + j, l + (r - x) // 2 - 64, b + j + (t - b - 110) // 2)
            for l in (x, (x + r) // 2 + 44)
            for j in (0, (t - b - 109) // 2)
        ],
    ]


def suns(s):
    yield s.finish(
        "𣊥",
        "日に厂、廿と交差、火を置く",
        tick(s, 290),
        s.part("厂", 11750, 244, -65, 971, 825),
        *twin(s, 423, 463, 966, 705),
        solid(478, 492, 874, 521),
        fit([small_cross(s)[:-2] + [END]], 408, 307, 938, 448),
        s.part("火", 24711, 337, -79, 962, 291),
    )
    yield s.finish(
        "𣊨",
        "三つの凵と縦、一と八の下に日",
        *[
            pit(s, x, r, t, b)
            for x, r, t, b in [
                (241, 831, 821, 623),
                (112, 467, 578, 411),
                (557, 909, 578, 411),
            ]
        ],
        s.upright(462, 578, 835),
        *[s.upright(x, 404, 589, 49) for x in (253, 673)],
        s.cross(56, 964, 346, 0.49),
        *fit(legs(s), 40, 153, 961, 362),
        sun(s, -79, 235, 243, 795),
    )
    yield s.finish(
        "𣊴",
        "日、共と縦に横画を重ねる",
        sun(s, 529),
        *twin(s, 144, 416, 912, 560),
        s.cross(54, 959, 391, 0.62),
        *legs(s),
        s.upright(460, -79, 329),
        *[
            s.cross(x, r, b, 0.38)
            for x, r in ((201, 408), (582, 818))
            for b in (211, 128)
        ],
        s.cross(67, 956, 22, 0.47),
    )
    yield s.finish(
        "𣋌",
        "日と四人の下に一と丂",
        tick(s, 291),
        *hills(s, 331, 419, 973, 837),
        s.cross(371, 909, 354, 0.47),
        s.part("丂", 9513, 308, -75, 976, 312),
    )
    yield s.finish(
        "𣋓",
        "日、四人と一、下を丂に",
        sun(s, 590),
        *hills(s, 99, 235, 910, 583),
        s.cross(130, 859, 187, 0.52),
        s.part("丂", 9513, 54, -77, 951, 159),
    )


def canopies(s):
    p = s.glyph("麃", 46727)
    body = fit(p[4:], 59, 360, 969, 844)
    long = s.part("麃", 46727, 59, -65, 969, 844, keep=(4,))[0]
    body[0][1:4] = long[1:4]
    body[0][4] = curve((202, 106), (218, 375), (218, 625))
    body[6][2] = line(242, 490)
    yield s.finish(
        "𣋴",
        "鹿を高く置き、火と日を加える",
        body,
        ink(s.part("火", 24711, 242, 165, 962, 346), 3, 7),
        sun(s, -78, 143, 260, 879),
    )
    yield s.finish(
        "𣋿",
        "亠、多と隹、下に日",
        s.part("京", 9752, 84, 715, 947, 837, keep=(4,)),
        s.part("多", 14035, 91, 244, 481, 705),
        s.part("隹", 43176, 474, 257, 942, 703),
        sun(s, -74, 229),
    )
    yield s.finish(
        "𣌇",
        "二つの凶、王と王、下に日",
        *[s.part("凶", 11119, x, 509, x + 393, 831) for x in (78, 555)],
        s.part("珏", 26307, 71, 260, 941, 509),
        sun(s, -78, 239, 199, 821),
    )
    yield s.finish(
        "𣌘",
        "日と高の上部、二横に短い縦、攴",
        tick(s, 284),
        s.part("京", 9752, 302, 727, 686, 834, keep=(4,)),
        mouth(s, 362, 550, 633, 710),
        sun(s, 312, 551, 327, 661),
        *[s.post(x, 207, 264, 44, True) for x in (386, 582)],
        s.cross(302, 680, 162, 0.41),
        s.cross(294, 692, 54, 0.43),
        s.upright(463, -74, 178, 53),
        tap(s, 650),
    )


def curved(s, x, b, r, t):
    return [s.stroke("㇄", x, b, r, t - 41), people(s, x + 122, b + 107, r - 44, t)]


def small(s):
    yield s.finish(
        "𣌣",
        "白の下に亾の曲がり",
        s.part("白", 27572, 204, 371, 823, 842),
        *curved(s, 185, -43, 872, 361),
    )
    yield s.finish(
        "𣌩",
        "口と曰の下に亾",
        s.post(227, 615, 792, 59, True),
        s.bend(249, 748, 621, 791),
        sun(s, 330, 681, 133, 902),
        s.post(147, -76, 268, 61, True),
        s.cross(163, 935, -36, 0.54),
        people(s, 262, 38, 821, 298),
    )
    yield s.finish(
        "𣌬",
        "日、冂の内側に儿、下を横画に",
        sun(s, 540),
        s.post(177, -23, 471, 66, True),
        s.bend(201, 797, -22, 469),
        s.cross(44, 971, -37, 0.65),
        s.part("充", 10847, 273, 74, 735, 455, keep=(0, 1)),
    )


def wheel(s):
    p, *h = s.glyph("車", 39684)
    p = p[:6] + [line(529, 239)] + p[20:]
    return fit([p, *h], 135, 422, 892, 842)


def jars(s):
    yield s.finish(
        "𣌼",
        "車の上と八の下に日",
        wheel(s),
        *fit(legs(s), 50, 184, 967, 480),
        sun(s, -76, 238, 246, 810),
    )
    yield s.finish(
        "𣍄",
        "丷と二横の上を折り、日と夫を置く",
        s.part("平", 16878, 250, 707, 718, 838, keep=(0, 1)),
        s.bend(152, 771, 590, 730),
        solid(182, 614, 814, 641),
        solid(455, 497, 522, 724),
        sun(s, 354, 560),
        s.part("夫", 14061, 83, -75, 946, 359),
    )
    yield s.finish(
        "𣍑",
        "日、糸の左上と帛、右に弋",
        sun(s, 545),
        s.part("乡", 9643, 43, -66, 315, 495),
        s.part("帛", 16741, 335, -78, 693, 506),
        s.part("弋", 17182, 697, -77, 968, 504),
    )
    yield s.finish(
        "𣍔",
        "段の左から口と曲、日を並べる",
        s.part("段", 22698, 39, -78, 412, 834, keep=(0,)),
        mouth(s, 459, 604, 868, 811),
        s.part("曲", 20615, 412, 230, 940, 602),
        sun(s, -79, 217, 460, 883),
    )


def wide(s):
    p, *h = s.part("更", 20617, 47, -77, 477, 818)
    p[18:22] = [
        curve((371, -14), (562, -63), (915, -64)),
        curve((925, -42), (941, -25), (968, -19)),
        line(969, -5),
        curve((560, -2), (385, 20), p[21][1][-1]),
    ]
    return [p, *h]


def cart(s):
    return fit(s.glyph("轝", 39927), 458, 66, 966, 831, keep=False)


def sweeping(s):
    yield s.finish(
        "𣍇", "更の長い払いの上に取", wide(s), s.part("取", 11876, 481, 78, 967, 806)
    )
    yield s.finish(
        "𣍙", "更の長い払いの上に廉", wide(s), s.part("廉", 17037, 456, 58, 952, 837)
    )
    yield s.finish("𣍛", "更の長い払いの上に轝", wide(s), cart(s))


def moon(s, x=40, r=373):
    return s.part("腰", 32871, x, -77, r, 824, keep=(7, 8, 9))


def canopy(s):
    p = s.part("冈", 10953, 133, 403, 883, 817, keep=(1,))[0]
    p[3:10] = [
        line(778, 500),
        curve((778, 488), (772, 484), (757, 484)),
        line(683, 488),
        line(681, 475),
        curve((729, 465), (749, 444), (754, 419)),
        curve((815, 426), (841, 449), (841, 498)),
    ]
    return [p]


def moons(s):
    yield s.finish(
        "𣍝",
        "月の上に短い払い",
        s.part("月", 20657, 94, -78, 878, 718),
        flick(s, 421, 630),
    )
    yield s.finish(
        "𣍡",
        "一の左右から払い、下に月",
        s.cross(63, 962, 735, 0.66),
        *fit(legs(s), 41, 364, 961, 759),
        s.part("月", 20657, 85, -76, 815, 543),
    )
    yield s.finish(
        "𣍢",
        "亾と月",
        s.post(73, 3, 801, 57, True),
        s.cross(92, 471, 46, 0.53),
        people(s, 159, 119, 473, 791),
        s.part("月", 20657, 418, -77, 950, 788),
    )
    yield s.finish(
        "𣍴",
        "月の右に歹と巴の曲げ",
        moon(s, 38, 335),
        s.part("死", 22612, 366, -74, 958, 828, keep=(0,)),
        loop(s, 713, -55, 959, 614),
    )
    yield s.finish(
        "𣍸",
        "冂と米を高く置き下に月",
        canopy(s),
        s.part("米", 30372, 214, 458, 651, 716),
        s.part("肙", 32426, 231, -77, 803, 385, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𣎒",
        "月の二点、右上は二横と大、下は田",
        swept(s),
        ink(drop(s, 151, 496, 252, 665), 8, 3),
        ink(drop(s, 142, 240, 251, 409), 8, 3),
        large(s),
        s.cross(363, 950, 469, 0.54),
        ink(drop(s, 747, 664, 945, 803), 8, 3),
        ink(s.stroke("㇒", 374, 584, 566, 805), 9, 5),
        s.part("田", 26957, 477, -77, 893, 329),
    )


def swept(s):
    p = s.part("月", 20657, 28, -76, 355, 809)[1]
    p[5:6] = [curve((152, 392), (151, 525), (151, 737)), line(286, 737)]
    return p


def large(s):
    p = s.part("大", 14054, 379, 305, 972, 823)[0]
    p[3] = line(473, 661)
    p[4] = line(477, 634)
    p[13:17] = shift(p[13:17], -139, 0)
    return p


def horns(s):
    yield s.finish(
        "𣎕",
        "角の中を月にして罒と水",
        horn(s, 30, 530, 421, 837),
        s.part("月", 20657, 45, -76, 442, 614),
        *net(s, 471, 502, 942, 803),
        s.part("水", 22927, 448, -79, 967, 478),
    )
    yield s.finish(
        "𣎭",
        "月、爻、月の下に曲",
        *[s.part("月", 20657, x, 401, x + 289, 811) for x in (37, 662)],
        ink(s.part("爻", 25658, 347, 409, 629, 822), 8, 6),
        s.part("曲", 20615, 120, -71, 907, 386),
    )
    yield s.finish(
        "𣎱",
        "月と二つの日、左下に折れ、右に矢",
        moon(s, 39, 339),
        *[sun(s, 495, 808, x, x + 249) for x in (388, 669)],
        s.post(414, 236, 382, 52, True),
        s.post(534, 212, 403, 48, True),
        solid(435, 242, 577, 270),
        s.part("川", 16653, 343, -75, 515, 244, keep=(0,)),
        s.part("矢", 28139, 592, -77, 973, 394),
        s.cross(572, 955, 430, 0.44),
    )


def wood(s, r=415):
    return s.part("朴", 20734, 34, -75, r, 833, keep=(1,))


def timber(s):
    yield s.finish(
        "𣎳",
        "十と二つの脚",
        s.cross(48, 962, 576, 0.68),
        s.upright(467, -77, 842),
        s.part("川", 16653, 52, -28, 346, 490, keep=(0,)),
        s.part("充", 10847, 655, 33, 957, 495, keep=(0,)),
    )
    yield s.finish(
        "𣎹",
        "木、提と縦、右に乚",
        wood(s, 425),
        s.upright(457, 144, 704),
        s.stroke("㇀", 366, 109, 947, 349),
        s.stroke("㇟", 669, -54, 948, 827),
    )


def trunk(s):
    p = s.glyph("木", 20718)[0]
    return [
        start(465, 839),
        line(465, 364),
        curve((377, 226), (201, 89), (39, -19)),
        line(55, -35),
        curve((224, 47), (359, 144), (465, 268)),
        *p[13:16],
        line(531, 314),
        curve((613, 167), (756, 54), (894, -27)),
        curve((909, 4), (940, 23), (962, 25)),
        line(965, 35),
        curve((806, 90), (639, 201), (535, 357)),
        line(531, 357),
        *p[3:5],
        END,
    ]


def slant(s):
    p = s.stroke("㇓", 151, 320, 295, 512)
    return [
        p[0],
        line(207, 525),
        line(139, 322),
        line(197, 304),
        line(259, 483),
        p[-2],
        END,
    ]


def hook(s):
    p = s.stroke("㇆", 176, 136, 923, 466)
    p[4:11] = [
        curve((763, 381), (755, 328), (732, 300)),
        curve((721, 287), (715, 286), (697, 287)),
        line(618, 294),
        line(616, 280),
        curve((665, 266), (682, 253), (685, 223)),
        curve((765, 227), (799, 264), (836, 414)),
    ]
    return p


def trees(s):
    yield s.finish(
        "𣎺",
        "木の上部を横折れと折れ鉤にする",
        trunk(s),
        s.cross(56, 948, 688, 0.61),
        s.bend(148, 753, 495, 581),
        hook(s),
        slant(s),
    )
    yield s.finish(
        "𣏃",
        "木の上部を二横と折れにする",
        trunk(s),
        s.cross(43, 955, 679, 0.61),
        s.bend(136, 751, 313, 572),
        s.cross(83, 948, 415, 0.55),
        solid(149, 302, 778, 332),
    )
    yield s.finish(
        "𣏛",
        "木と横、折れ、縦に鉤と捺し",
        wood(s, 418),
        s.cross(401, 965, 742, 0.55),
        s.part("亅", 9693, 597, -79, 849, 763),
        s.post(473, 395, 702, 59, True),
        solid(500, 463, 781, 492),
        ink(s.stroke("㇏", 429, 16, 977, 377), 5, 5),
    )
    yield s.finish(
        "𣐈",
        "木と巾の左に払い",
        wood(s, 388),
        s.part("亅", 9693, 474, -76, 717, 838),
        s.cross(408, 969, 693, 0.55),
        fit([cloth(s)], 436, 274, 942, 641),
        s.stroke("㇒", 323, -30, 667, 491),
    )
