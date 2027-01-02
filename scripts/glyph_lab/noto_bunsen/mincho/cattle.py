"""Split boards, horned cattle, and hounds."""

from .alternates import END, line, shift, start
from .bonfires import sun_fire
from .crossed_hands import again
from .crosses import crossed, plus
from .effort import curly
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .partners import people
from .pits import pit
from .prods import knock
from .rails import hood
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .squares import box
from .sunshine import sun


def draw(original):
    s = Drawing(original)
    yield from walls(s)
    yield from halves(s)
    yield from cattle(s)
    yield from head(s)
    yield from bends(s)
    yield from hidden(s)
    yield from horns(s)
    yield from dogs(s)
    yield from folds(s)
    yield from white(s)
    yield from claws(s)


def wall(s):
    return s.part("將", 15693, 32, -79, 353, 835, keep=(3,))


def walls(s):
    yield s.finish(
        "𤖕",
        "爿と將の夕形、下に酉",
        wall(s),
        s.part("將", 15693, 395, 399, 970, 833, keep=(2,)),
        s.part("酉", 40961, 392, -75, 955, 409),
    )
    yield s.finish(
        "𤖚",
        "爿、夂を二段、左右に三",
        wall(s),
        *[crossed(s, 392, y, 958, y + 237) for y in (338, 586)],
        *[s.cross(x, x + 262, y, 0.46) for x in (396, 699) for y in (-25, 104, 232)],
    )


def plank(s):
    return s.part("片", 25679, 30, -78, 390, 833)


def halves(s):
    yield s.finish(
        "𤗕",
        "片と丅、内に七と儿",
        plank(s),
        s.cross(374, 959, 747, 0.59),
        s.stroke("㇓", 338, -72, 505, 678),
        solid(439, 628, 846, 657),
        *sign(s, 491, 350, 928, 771),
        *legs_pair(s),
    )
    yield s.finish(
        "𤗠",
        "片、右に千と人を左右に置き下は凵",
        plank(s),
        cap(s, 408, 907),
        *plus(s, 399, 595, 966, 772, -11),
        *[people(s, x, 286, x + 204, 556) for x in (401, 726)],
        pit(s, 427, 895, 259, -73),
    )
    yield s.finish(
        "𤗣",
        "片、右に世形の折れと木",
        plank(s),
        s.cross(362, 951, 704, 0.53),
        s.cross(438, 969, 592, 0.51),
        pit(s, 519, 894, 656, 445),
        s.upright(663, 455, 839),
        s.stroke("㇄", 434, 333, 933, 711),
        s.part("木", 20718, 368, -76, 967, 313),
    )
    yield s.finish(
        "𤘉",
        "牙の下に四、中に一を足す",
        s.part("牙", 25722, 62, 384, 945, 837),
        extended(s),
        s.cross(256, 707, 46, 0.4),
    )


def extended(s):
    p, h = s.glyph("四", 13121)
    return fit(
        [p[:5] + shift(p[5:7], 0, 105) + p[7:9] + shift(p[9:21], 0, 73) + p[21:], h],
        122,
        -76,
        906,
        369,
    )


def legs_pair(s):
    return [
        ink(s.stroke("㇓", 399, -68, 621, 297), 5, 3),
        fit([wrap(s, 563, 305)], 716, -41, 953, 301),
    ]


def sign(s, x, b, r, t):
    return [
        s.stroke("㇀", x, (b + t) // 2 - 39, r - 60, (b + t) // 2 + 68),
        fit([wrap(s, 574, 600)], x + 128, b, r, t),
    ]


def ox(s, r=379):
    return s.part("牲", 25759, 37, -80, r, 839, keep=(1,))


def cattle(s):
    yield s.finish(
        "𤘞",
        "牛と刀に点二つ",
        ox(s),
        s.part("刀", 11138, 358, -71, 940, 797),
        *[drop(s, 369, b, 760, b + 219) for b in (122, 399)],
    )
    yield s.finish(
        "𤙍",
        "牛と山の縦を伸ばし、下を几とする",
        ox(s),
        pit(s, 461, 878, 761, 409),
        s.upright(639, -81, 831),
        s.stroke("㇓", 364, -69, 578, 394),
        solid(519, 335, 835, 362),
        s.stroke("㇂", 781, -69, 965, 396),
    )
    yield s.finish(
        "𤚂",
        "牛と勹で二つの小を包む",
        ox(s, 358),
        fit([hood(s, 34)], 328, -75, 946, 837),
        *[
            s.part("小", 15709, x, y, x + 473, y + 287)
            for x, y in ((360, 338), (358, 12))
        ],
    )
    yield s.finish(
        "𤚈",
        "牛、山と小の下に又",
        ox(s, 348),
        s.part("山", 15875, 392, 586, 908, 836),
        s.part("小", 15709, 373, 291, 938, 572),
        again(s, 371, -79, 971, 277),
    )


def head(s):
    yield s.finish(
        "𤚌",
        "尸に二を左右に分け、右は曲げ、下を牛",
        s.part("㞑", 3450, 39, -76, 910, 813, keep=(2, 3)),
        *[s.cross(x, x + 213, y, 0.32) for x in (247, 682) for y in (398, 485)],
        fit([wrap(s, 575, 496)], 548, 302, 954, 574),
        s.part("牟", 25735, 217, -79, 957, 281, keep=(1,)),
    )
    yield s.finish(
        "𤚿",
        "牛、厂と一、横折れと短い縦、下に又",
        ox(s, 318),
        s.part("厂", 11750, 311, 263, 946, 829),
        s.cross(450, 904, 643, 0.52),
        s.part("⺄", 1360, 409, 293, 967, 608),
        s.upright(570, 349, 565, 54),
        s.cross(579, 787, 436, 0.32),
        s.stroke("㇀", 395, 278, 797, 407),
        s.upright(442, 303, 506, 53),
        again(s, 337, -79, 948, 262),
    )
    yield s.finish(
        "𤛒",
        "牛と折れの内に二横、下を匚と口と鉤にする",
        ox(s, 345),
        *returning(s, False),
    )
    yield s.finish(
        "𤛫",
        "牛、右は分けた草冠と王と牛",
        ox(s, 343),
        *sprout(s),
        s.part("王", 26218, 386, 309, 941, 645),
        s.part("牟", 25735, 365, -79, 971, 297, keep=(1,)),
    )


def sprout(s):
    return [
        s.upright(501, 672, 835, 55),
        s.upright(737, 672, 835, 56),
        solid(377, 733, 541, 759),
        s.cross(771, 957, 733, 0.45),
    ]


def returning(s, stem):
    return [
        s.bend(388, 859, 426, 765, 54),
        s.cross(470, 799, 666, 0.4),
        s.cross(486, 799, 564, 0.4),
        *([solid(603, 568, 660, 680)] if stem else []),
        solid(450, 456, 893, 484),
        s.post(415, 238, 516, 54, True),
        s.cross(437, 802, 353, 0.33),
        s.stroke("㇆", 430, -76, 946, 297),
        mouth(s, 468, 18, 783, 224),
    ]


def bends(s):
    yield s.finish(
        "𤛴", "牛と折れの内に工、下を匚と口と鉤にする", ox(s, 343), *returning(s, True)
    )
    yield s.finish(
        "𤜊",
        "牛に哥と言",
        ox(s, 327),
        s.part("哥", 12259, 327, -76, 658, 804),
        s.part("諸", 38037, 670, -76, 969, 824, keep=(0, 1, 2, 3, 8, 9)),
    )
    yield s.finish(
        "𤜋",
        "牛、右は鬼の下に言",
        ox(s, 321),
        s.part("鬼", 45410, 332, 414, 976, 839),
        s.part("言", 37503, 341, -76, 961, 417),
    )


def hidden(s):
    yield s.finish(
        "𤜏",
        "牛、厂の中に臼と离",
        ox(s, 302),
        s.part("厂", 11750, 279, -76, 968, 836),
        s.part("臼", 33186, 453, 520, 931, 740),
        s.part("离", 28938, 413, -77, 972, 502, keep=(1, 2)),
        solid(481, 489, 889, 516),
    )
    yield s.finish(
        "𤜓",
        "牛、右に巛と左右に横画を重ねた縦曲げ",
        ox(s, 355),
        fit(curly(s), 374, 621, 908, 833),
        *shell(s),
    )
    yield s.finish(
        "𤜔",
        "右上を匊、左に日と短い横画、下に牛",
        sun(s, 637, 816, 128, 470),
        *head_lines(s),
        s.part("匊", 11547, 491, 227, 955, 832),
        s.part("牟", 25735, 62, -79, 965, 198, keep=(1,)),
    )


def shell(s):
    return [
        mouth(s, 401, 436, 918, 607),
        *[s.cross(355 if y > 195 else 337, 551, y, 0.25) for y in (24, 109, 224, 310)],
        s.upright(472, 6, 407, 46),
        s.cross(372, 541, 395, 0.28),
        solid(551, 6, 601, 554),
        fit([wrap(s, 582, 647)], 641, -55, 957, 580),
        s.post(739, 64, 424, 44, True),
        s.bend(767, 872, 66, 392, 46),
        *[solid(759, y, 901, y + 23) for y in (112, 197, 282)],
    ]


def head_lines(s):
    return [
        *[s.cross(72, 488, y, 0.33) for y in (524, 443, 315, 235)],
        s.upright(241, 232, 635, 55),
        drop(s, 134, 347, 222, 428),
        ink(s.stroke("㇒", 317, 362, 423, 431), 5, 5),
    ]


def horns(s):
    yield s.finish(
        "𤜛",
        "犬偏と二つの横折れ鉤",
        hound(s),
        s.stroke("㇆", 353, 432, 920, 807),
        s.post(461, 254, 677, 62, True),
        *hook(s),
    )
    yield s.finish(
        "𤜿",
        "犬偏、横折れ曲げの中に屮",
        hound(s),
        s.part("⺄", 1360, 340, -71, 965, 819),
        s.part("屮", 15869, 353, -80, 737, 699),
    )
    yield s.finish(
        "𤞁",
        "犬偏、横折れ曲げの中に屮と二つの短い縦",
        hound(s),
        s.part("⺄", 1360, 343, -70, 962, 821),
        *second_hill(s),
    )


def second_hill(s):
    p = s.glyph("屮", 15869)[0]
    p[10:13] = shift(p[10:13], 0, -263)
    p[:1] = [start(806, 450)]
    p[25:27] = shift(p[25:27], 0, -263)
    return [
        fit([p], 360, -77, 733, 710),
        *[s.upright(x, 413, 679, 56) for x in (376, 667)],
        solid(401, 461, 711, 488),
    ]


def hook(s):
    p = s.glyph("万", 9520)[0]
    return fit([[start(207, 476), line(216, 447), *p[6:18], END]], 482, -78, 968, 355)


def hound(s, r=334):
    return s.part("狂", 25882, 38, -79, r, 833, keep=(1,))


def dogs(s):
    yield s.finish(
        "𤞯",
        "犬偏と二つの土、中央は縦曲げ",
        hound(s, 326),
        s.upright(425, 176, 797),
        s.cross(348, 604, 533, 0.45),
        s.stroke("㇀", 334, 112, 593, 232),
        fit([wrap(s, 569, 700)], 623, -54, 957, 834),
        s.upright(792, 181, 793),
        s.cross(724, 969, 532, 0.4),
        s.cross(723, 960, 160, 0.39),
    )
    yield s.finish(
        "𤞹",
        "犬偏、左払いに三縦と二横",
        hound(s, 326),
        s.stroke("㇓", 293, -68, 484, 801),
        *[
            s.upright(x, y, t, 56)
            for x, y, t in ((526, 74, 682), (699, -79, 834), (874, 26, 694))
        ],
        *[solid(390, y, 904, y + 28) for y in (241, 516)],
    )
    yield s.finish(
        "𤟀",
        "白と七の右に犬",
        s.part("白", 27572, 95, 358, 445, 839),
        *sign(s, 45, -54, 474, 328),
        s.part("犬", 25855, 453, -78, 952, 828),
    )


def folds(s):
    yield s.finish(
        "𤟕",
        "犬偏、右に二つの囲いを離し下は月",
        hound(s),
        s.post(405, 450, 803, 61, True),
        s.cross(419, 928, 471, 0.51),
        mouth(s, 556, 555, 924, 806),
        s.part("青", 43532, 431, -80, 890, 421, keep=(0, 1, 2)),
    )
    yield s.finish(
        "𤡡",
        "犬偏、臼の下に匃",
        hound(s),
        s.part("臼", 33186, 383, 415, 933, 836),
        inside(s),
    )
    yield s.finish(
        "𤢃",
        "犬偏、右の下に四と山を囲む",
        hound(s),
        s.part("右", 11918, 318, 427, 968, 830),
        box(s, 372, -75, 953, 415),
        ink(s.stroke("㇒", 466, 191, 604, 376), 8, 4),
        fit([wrap(s, 598, 485)], 657, 212, 820, 378),
        s.part("山", 15875, 465, 29, 809, 163),
    )


def inside(s):
    p, a, b = s.part("匃", 11538, 319, -74, 964, 522)
    return [shift(p[:1], 0, -40) + p[1:10] + shift(p[10:12], 0, -33) + p[12:], a, b]


def white(s):
    yield s.finish(
        "𤢋",
        "犬偏に歹形と攵、下に丗",
        hound(s, 297),
        ink(s.part("歹", 22610, 324, 319, 620, 814), 6, 3),
        fit(knock(s), 570, 292, 963, 837),
        s.part("丗", 9547, 349, -74, 941, 269),
    )
    yield s.finish("𤢙", "犬偏、昚の下に火", hound(s), *sun_fire(s, 341))


def claws(s):
    yield s.finish(
        "𤢝",
        "上は廿に短い横と鉤、右に攵、下を犬",
        *tall(s),
        fit(knock(s), 500, 282, 964, 837),
        s.part("犬", 25855, 49, -78, 957, 243),
    )


def tall(s):
    return [
        s.post(119, 570, 822, 54, True),
        s.post(414, 568, 819, 54, True),
        s.upright(265, 548, 839, 55),
        solid(142, 595, 444, 625),
        solid(140, 721, 443, 751),
        ink(s.part("方", 20103, 52, 198, 518, 555), 3, 4),
    ]
