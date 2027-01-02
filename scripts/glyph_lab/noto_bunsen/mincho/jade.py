"""Jade radical, paired kings, and enclosed valleys."""

from .alternates import END, curve, shift, start
from .arches import pair
from .bends import flick
from .cattle import hound, returning, sprout
from .crosses import crossed, plus, upper
from .effort import curly, horn
from .estuaries import top
from .fragments import fit, solid
from .groves import grass
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .partners import net, people
from .relics import weapon
from .roots import wrap
from .singles import Drawing, ink
from .soils import cap
from .squares import box
from .strides import veil
from .sunshine import sun
from .yawns import gasp


def draw(original):
    s = Drawing(original)
    yield from hounds(s)
    yield from dogs(s)
    yield from jade(s)
    yield from twin_jades(s)
    yield from rising(s)
    yield from double(s)
    yield from dark(s)
    yield from clothing(s)
    yield from court(s)
    yield from cave(s)
    yield from further(s)


def bar(s, x, b, r, t):
    return s.part("衰", 36671, x, b, r, t, keep=(0,))


def hounds(s):
    yield s.finish(
        "𤢢",
        "犬偏と亠、田の下を衣にする",
        hound(s, 312),
        bar(s, 310, 699, 963, 842),
        s.part("田", 26957, 382, 352, 888, 679),
        ink(s.part("衣", 36646, 308, -78, 964, 355), 4, 4),
    )
    yield s.finish(
        "𤢪",
        "犬偏と巛、人を内に置き下に四点と縦曲げ",
        hound(s, 309),
        fit(curly(s), 354, 603, 916, 835),
        s.post(386, 342, 574, 54, True),
        s.bend(411, 847, 341, 542, 53),
        people(s, 463, 362, 795, 491),
        s.part("獵", 26173, 319, -78, 969, 309, keep=(0, 1, 2, 3, 6, 9, 10)),
    )
    yield s.finish(
        "𤣙",
        "犬偏、丷と目、冖の下に政",
        hound(s, 308),
        drop(s, 430, 733, 583, 828),
        ink(s.stroke("㇒", 587, 609, 798, 827), 5, 4),
        s.cross(317, 957, 678, 0.61),
        s.part("目", 27746, 435, 399, 861, 607),
        veil(s, 316, 269, 973, 414),
        s.part("政", 19913, 340, -78, 955, 301),
    )


def dogs(s):
    yield s.finish(
        "𤣜",
        "犬偏、𦥑に囲んだ交差と辰",
        hound(s, 279),
        *head(s),
        s.part("農", 40044, 295, -79, 968, 411, keep=(0, 1)),
    )
    yield s.finish(
        "𤣧",
        "玄と山の下に乍",
        s.part("玄", 26205, 40, -34, 470, 836),
        s.part("山", 15875, 484, 525, 910, 842),
        s.part("乍", 9616, 433, -78, 970, 509),
    )


def head(s):
    a, p, d, f, m = top(s, 426)
    return [a, p, d, shift(f, 0, 13), m]


def stone(s, r=356):
    return s.part("珠", 26327, 36, 30, r, 796, keep=(1,))


def jade(s):
    yield s.finish(
        "𤣭",
        "王偏と横折れ曲げ、下を十",
        stone(s, 370),
        s.stroke("㇈", 409, 432, 957, 837),
        *plus(s, 391, 213, 960, 409),
    )
    yield s.finish(
        "𤦠",
        "二つの王の間を左右に払い、下に介の二つの縦",
        *kings(s),
        s.part("介", 9800, 146, -77, 771, 274, keep=(1, 2)),
    )
    yield s.finish(
        "𤦡",
        "二つの王を横画で挟み、下は両側の縦と八",
        *[s.part("王", 26218, x, 318, x + 314, 819) for x in (143, 509)],
        s.post(81, 103, 535, 58, True),
        s.bend(104, 871, 110, 479, 58),
        *[solid(x, 176, x + 283, 204) for x in (114, 601)],
        ink(s.stroke("㇒", 87, -67, 463, 218), 7, 5),
        drop(s, 554, -70, 906, 137),
    )


def kings(s):
    return [
        s.part("琵", 26466, 57, 471, 401, 802, keep=(2,)),
        s.part("王", 26218, 589, 478, 959, 803),
        s.upright(456, 519, 835),
        ink(s.part("人", 9779, 46, 272, 965, 558), 5, 6),
    ]


def twin_jades(s):
    yield s.finish(
        "𤦥",
        "王偏、臼に縦曲げと左払いを重ねる",
        stone(s, 319),
        opened(s),
        s.stroke("㇂", 584, -76, 968, 838),
        ink(s.stroke("㇒", 297, -75, 891, 257), 5, 7),
    )
    p, h, a = s.glyph("聿", 32380)
    yield s.finish(
        "𤦯",
        "王偏と聿の下に彡、縦は長く下ろす",
        stone(s, 321),
        fit([p[:17] + p[21:24] + p[30:], h, a], 337, -76, 969, 834),
        *[ink(s.stroke("㇒", 285, y, 562, y + 95), 8, 6) for y in (-75, 36, 140)],
    )
    yield s.finish(
        "𤦱",
        "王偏、龴の下に公を囲む",
        stone(s, 361),
        hook(s),
        mouth(s, 410, -78, 926, 553),
        ink(s.part("公", 10913, 485, 28, 815, 483), 7, 5),
    )


def opened(s):
    p = s.glyph("臼", 33186)[0]
    return fit(
        [
            [start(324, 819), curve((296, 781), (249, 730), (194, 681))]
            + p[2:15]
            + shift(p[15:17], 51, 0)
            + p[17:24]
            + p[24:25]
            + shift(p[25:29], -52, 0)
            + p[29:31]
            + [
                curve((271, 670), (319, 714), (369, 738)),
                curve((392, 733), (404, 737), (413, 747)),
            ]
            + [END]
        ],
        367,
        297,
        919,
        808,
    )


def hook(s):
    return s.part("龴", 47433, 422, 552, 911, 831)


def companions(s):
    return [people(s, x, 513, x + 267, 835) for x in (371, 684)]


def rising(s):
    yield s.finish(
        "𤦴",
        "王偏、二つの人と日、左の縦を下に曲げる",
        stone(s),
        *companions(s),
        sun(s, 119, 499, 514, 908),
        s.stroke("㇄", 379, -50, 952, 481),
    )
    yield s.finish(
        "𤧢",
        "王偏、夕の上に上、右をおおざとにする",
        stone(s, 344),
        *upper(s, 443, 525, 673, 835),
        s.cross(317, 687, 502, 0.48),
        s.part("夕", 14028, 324, -77, 659, 491),
        s.part("邛", 40665, 701, -80, 956, 805, keep=(0,)),
    )
    yield s.finish(
        "𤧧",
        "短い払いの下に止、右に殳、下は玉",
        cap(s, 78, 538),
        s.upright(281, 364, 778),
        s.upright(145, 348, 547),
        s.cross(62, 519, 616, 0.48),
        s.cross(323, 505, 463, 0.47),
        s.cross(46, 501, 342, 0.46),
        fit(weapon(s), 512, 317, 971, 827),
        gem(s),
    )


def gem(s):
    return s.part("玉", 26216, 68, -49, 946, 278)


def double(s):
    yield s.finish(
        "𤧯",
        "王偏、上は人を囲い、下に儿と夊",
        stone(s, 337),
        s.post(370, 441, 734, 55, True),
        s.bend(397, 869, 426, 697, 56),
        flick(s, 628, 684),
        people(s, 451, 472, 811, 651),
        ink(s.stroke("㇒", 330, 257, 604, 493), 4, 3),
        fit([wrap(s, 563, 423)], 655, 275, 971, 454),
        crossed(s, 275, -76, 969, 311),
    )
    yield s.finish(
        "𤧱",
        "王偏、龴の下は各を囲む",
        stone(s, 330),
        hook(s),
        box(s, 393, -78, 956, 563),
        s.part("各", 11939, 455, 32, 859, 472),
    )
    yield s.finish(
        "𤧲",
        "二つの王の間を左右に払い、下に巴",
        *kings(s),
        s.part("巴", 16687, 194, -61, 950, 289),
    )


def dark(s):
    yield s.finish(
        "𤨔",
        "王偏、罒の下に横画と衣の払い、左に点",
        stone(s, 315),
        *net(s, 403, 610, 907, 828),
        s.cross(334, 963, 536, 0.56),
        *folds(s),
    )
    yield s.finish(
        "𤨛",
        "王偏、分けた草冠、耂に上",
        stone(s, 309),
        *sprout(s),
        s.cross(396, 894, 506, 0.43),
        s.upright(570, 395, 682),
        s.cross(342, 972, 393, 0.5),
        ink(s.stroke("㇒", 277, 145, 878, 625), 8, 6),
        *upper(s, 615, -12, 906, 275),
        s.cross(373, 974, -24, 0.54),
    )
    yield s.finish(
        "𤨜",
        "王偏、二つの人と日、八の下に折れ",
        stone(s, 357),
        *companions(s),
        sun(s, 226, 506, 518, 913),
        ink(s.part("共", 10923, 488, 29, 926, 192, keep=(0, 1)), 4, 4),
        s.stroke("㇄", 366, -61, 954, 492),
    )


def folds(s):
    return [
        ink(s.stroke("㇒", 277, 122, 780, 501), 6, 4),
        ink(s.stroke("㇒", 430, 315, 606, 479), 6, 5),
        drop(s, 329, 218, 470, 377),
        ink(s.stroke("㇏", 643, -62, 954, 347), 8, 3),
        ink(s.stroke("㇒", 746, 193, 964, 368)),
        s.upright(543, 2, 216),
        s.stroke("㇀", 403, -79, 796, 70),
    ]


def clothing(s):
    yield s.finish(
        "𤨸",
        "王偏と廿、中央から縦画を貫き両側に短い横画を二本",
        stone(s, 295),
        *grass(s, 334, 525, 956, 838),
        box(s, 344, -78, 948, 491),
        s.upright(596, -80, 582),
        *[s.cross(x, x + 163, y, 0.45) for x in (383, 669) for y in (131, 280)],
    )
    yield s.finish(
        "𤨻",
        "士と冖、二つの口の下を王とする",
        s.part("士", 13958, 62, 566, 928, 840),
        veil(s, 64, 393, 966, 546),
        *pair(s, 177, 238, 836, 420, 49),
        s.part("王", 26218, 69, -37, 941, 221),
    )
    yield s.finish(
        "𤩆",
        "王偏と免の上半分、下に犮",
        stone(s, 317),
        horn(s, 307, 498, 792, 839),
        mouth(s, 393, 393, 911, 596),
        solid(587, 432, 644, 561),
        ink(s.part("犮", 25857, 322, -79, 966, 391), 4, 4),
    )


def court(s):
    yield s.finish(
        "𤩇",
        "王偏と折れ、二段の工の下は口",
        stone(s, 345),
        *returning(s, True)[:-2],
        s.cross(435, 935, 249, 0.49),
        solid(631, 265, 687, 372),
        mouth(s, 473, -77, 911, 201),
    )
    yield s.finish(
        "𤩈",
        "王偏と折れ、下は工と口と鉤",
        stone(s, 345),
        *returning(s, True),
        solid(631, 265, 687, 372),
    )
    yield s.finish(
        "𤩉",
        "王偏、臣を折れ鉤で囲い、下は句",
        stone(s, 317),
        s.stroke("㇆", 376, 383, 928, 817),
        s.part("臣", 33137, 391, 391, 745, 724),
        s.part("句", 11900, 315, -81, 956, 388),
    )


def cave(s):
    yield s.finish(
        "𤩋",
        "王偏と上、囲いに谷",
        stone(s, 342),
        *upper(s, 606, 624, 906, 837),
        s.cross(366, 963, 615, 0.55),
        *valley(s, False),
    )
    yield s.finish(
        "𤩡",
        "王偏と卜、囲いに一と谷",
        stone(s, 334),
        *upper(s, 576, 629, 914, 834),
        s.cross(366, 937, 610, 0.55),
        *valley(s, True),
    )
    yield s.finish(
        "𤩤",
        "欠の左は囲いと卜と日、下に玉",
        s.post(80, 280, 759, 55, True),
        s.cross(115, 555, 320, 0.46),
        *upper(s, 270, 619, 494, 834),
        sun(s, 374, 676, 183, 496),
        gasp(s, 525, 279, 834),
        gem(s),
    )


def valley(s, stroke):
    return [
        box(s, 381, -76, 950, 566),
        *([s.cross(489, 816, 413, 0.37)] if stroke else []),
        s.part("谷", 38595, 444, 25, 842, 391 if stroke else 482),
    ]


def further(s):
    yield s.finish(
        "𤩩",
        "王偏と号、右は虍と一",
        stone(s, 294),
        s.part("号", 11923, 301, -62, 598, 814),
        *tiger(s, 567, 973, 833, 176),
        s.cross(696, 947, -28, 0.42),
    )
    yield s.finish(
        "𤩮",
        "王偏、車と厶、右に殳",
        stone(s, 242),
        s.part("車", 39684, 254, 216, 622, 838),
        ink(s.part("厶", 11826, 231, -66, 612, 279), 9, 5),
        weapon(s, 620),
    )
