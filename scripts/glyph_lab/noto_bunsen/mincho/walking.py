"""Intricate walking compounds and the first town enclosure."""

from .alternates import END, line, remap, start
from .boars import parade
from .chambers import paired
from .compact import cell
from .crossed_hands import again
from .felt import feathers
from .filaments import thread
from .fragments import fit, solid
from .jade import bar
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .pits import pit
from .platters import surround
from .pulses import heart
from .shells import crown, parted, shell, store
from .singles import Drawing, collect, ink
from .skeins import out
from .soils import cap
from .strides import veil
from .summer import foot as late
from .sunshine import sun
from .tracks import folding, wings
from .trails import move, passer
from .wagons import cart, road, split


def square(s, x, b, r, t):
    return [
        *surround(s, b, t, x, r),
        solid(x + 27, b + 44, r - 62, b + 73),
        *[
            s.upright(a, b + 42, t - 43, 46)
            for a in (x + (r - x) // 3 - 14, r - (r - x) // 3 - 7)
        ],
    ]


def sloped(s, x, b, r, t):
    return [
        cap(s, x + 2, r, t),
        ink(s.stroke("㇓", x - 17, b, x + 76, t - 57), 9, 3),
        *[drop(s, a, b + 13, a + 85, t - 86) for a in (x + 120, x + 231)],
    ]


def tight(s, x, b, r, t):
    return [*surround(s, b, t, x, r), solid(x + 11, b + 35, r - 37, b + 61)]


def high(s, x, b, r, t):
    return [
        *tight(s, x, b, r, t),
        solid(x + 21, (b + t) // 2, r - 38, (b + t) // 2 + 22),
    ]


def outer(s, x, b, r, t):
    return [
        s.upright((x + r) // 2 - 30, t - 214, t),
        s.cross((x + r) // 2 - 20, r, t - 130, 0.4),
        *tight(s, x, b, r - 4, t - 199),
        *tight(s, x + 85, b + 127, r - 85, t - 321),
    ]


def tucked(s):
    return [
        ink(s.part("豕", 38651, 324, 454, 944, 829), 8, 6),
        s.part("月", 20657, 302, 77, 534, 461),
        again(s, 718, 64, 967, 381),
    ]


def head(s, x, b, r, t):
    return [
        s.part("予", 9697, x, b + 300, r, t),
        s.part("酉", 40961, x + 38, b, r - 35, b + 306),
    ]


def bottom_hollow(s, b, t):
    return [*split(s, 387, b, 906, t), s.upright(618, b - 86, t + 5)]


def printed(s):
    p, *holes = s.glyph("車", 39684)
    return fit(
        [p[:7] + [line(463, 28), line(530, 28)] + p[19:], *holes], 328, 441, 958, 831
    )


def hooked(s):
    # Turn the hook toward the left at the bottom of the right upright.
    from fontTools.pens.reverseContourPen import reversedContour

    p = s.stroke("㇟")
    hook = [start(240, 471), *p[2:14], line(306, 471), END]
    mirror = remap(
        list(reversedContour(hook)),
        lambda x, y: (1074 - x if x < 385 else 880 - x, round((y - 43) * 0.82) - 55),
    )
    bend = s.bend(151, 768, 155, 460, 66)
    return bend[:3] + mirror[2:-1] + bend[6:]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨗔",
        "二点の辶に臼の両側と縦、下に八と二縦",
        move(s),
        *bottom_hollow(s, 490, 796),
        s.cross(318, 963, 405, 0.59),
        *out(s, 326, 246, 965, 431),
        s.part("儿", 10839, 394, 80, 531, 298, keep=(1,)),
        s.upright(738, 67, 324),
    )
    yield s.finish(
        "𨗝", "三つの撇と走の下に予と酉", *road(s), *head(s, 413, 68, 962, 831)
    )
    yield s.finish(
        "𨗫",
        "二点の辶に罒と一と又と心",
        move(s),
        *square(s, 401, 611, 925, 810),
        s.cross(311, 967, 560, 0.56),
        again(s, 364, 281, 952, 543),
        heart(s, 293, 342, 949, 78),
    )
    yield s.finish(
        "𨗬",
        "三つの撇と走の下に夂、火と米",
        *road(s),
        late(s, 831, 421, 538, 955),
        ink(s.part("火", 24711, 421, 383, 949, 573), 6, 3),
        s.part("米", 30372, 386, 70, 960, 406),
    )
    yield s.finish(
        "𨗽",
        "二点の辶の右に撇と二点、干と山、月",
        move(s),
        *sloped(s, 327, 570, 671, 836),
        s.part("干", 16877, 308, 134, 639, 546),
        pit(s, 340, 627, 365, 113),
        s.part("月", 20657, 620, 62, 960, 795),
    )
    yield s.finish(
        "𨘁",
        "二点の辶に幺二つ、方と小",
        move(s),
        *[thread(s, x, 453, x + 274, 820) for x in (341, 650)],
        ink(s.part("方", 20103, 308, 71, 638, 483), 4, 3),
        ink(s.part("小", 15709, 561, 76, 959, 463), 6, 4),
    )
    yield s.finish(
        "𨘄",
        "二点の辶の中に宀と三縦の枠、火",
        move(s),
        s.part("它", 15425, 321, 670, 957, 839, keep=(1,)),
        *[s.upright(x, 320, 682, 54) for x in (490, 653)],
        s.bend(346, 834, 293, 577, 58),
        s.cross(308, 960, 448, 0.55),
        solid(341, 325, 850, 352),
        ink(s.part("火", 24711, 348, 81, 953, 322), 7, 5),
    )
    yield s.finish(
        "𨘙",
        "二点の辶に亠と幺の上部、冖の下に車",
        move(s),
        bar(s, 309, 725, 943, 830),
        drop(s, 405, 601, 552, 713),
        ink(s.stroke("㇒", 448, 590, 703, 740), 7, 5),
        s.stroke("㇀", 373, 547, 830, 639),
        drop(s, 767, 539, 932, 669),
        veil(s, 324, 401, 960, 574),
        cart(s, 334, 61, 939, 501),
    )
    yield s.finish(
        "𨘚",
        "二点の辶に艹、目と冖と寸",
        move(s),
        s.upright(502, 698, 826),
        s.upright(729, 698, 829),
        s.cross(342, 534, 726, 0.4),
        s.cross(756, 940, 726, 0.53),
        s.part("目", 27746, 421, 423, 882, 686),
        veil(s, 352, 253, 954, 436),
        ink(s.part("寸", 15671, 369, 78, 940, 354), 6, 6),
    )
    yield s.finish(
        "𨘛",
        "二点の辶に亠と二縦ずつを二組、冖と巾",
        move(s),
        bar(s, 302, 714, 957, 831),
        *[s.upright(x, 463, 682, 48) for x in (429, 554, 673, 798)],
        s.cross(341, 954, 549, 0.5),
        veil(s, 319, 300, 967, 449),
        s.part("巾", 16701, 393, 81, 885, 364),
    )
    yield s.finish(
        "𨘜",
        "二点の辶に東の縦、四点と日",
        move(s),
        printed(s),
        s.part("鳥", 46081, 345, 309, 920, 427, keep=(0, 1, 2, 3)),
        sun(s, 83, 287, 414, 888),
    )
    yield s.finish(
        "𨘞",
        "二点の辶に士と儿、罒と干",
        move(s),
        crown(s, 329, 648, 959, 837),
        *parted(s, 351, 537, 951, 698),
        *square(s, 392, 333, 929, 544),
        ink(s.part("干", 16877, 336, 58, 966, 330), 5, 4),
    )
    yield s.finish(
        "𨘠",
        "二点のしんにょう。二つの囲みに縦を通し、八と女を下に置く",
        move(s),
        s.upright(574, 416, 849, 58),
        s.post(363, 589, 769, 56, True),
        s.bend(392, 775, 586, 769, 58),
        s.cross(285, 965, 680, 0.40),
        solid(399, 610, 801, 637),
        s.post(349, 399, 539, 54, True),
        s.bend(381, 816, 411, 539, 56),
        s.cross(295, 957, 421, 0.4),
        ink(s.stroke("㇒", 311, 279, 531, 379), 8, 10),
        ink(s.part("丶", 9586, 661, 274, 860, 375), 12, 10),
        ink(s.part("女", 14180, 330, 38, 939, 307), 7, 8),
    )
    yield s.finish(
        "𨘡",
        "二点の辶に夂。串の上下とも横画を入れ、下に短い払いと一",
        move(s),
        ink(s.part("夂", 13988, 322, 563, 963, 833), 3, 8),
        cell(s, 398, 411, 892, 591, (489,)),
        cell(s, 398, 183, 892, 342, (249,)),
        s.cross(326, 933, 88, 0.51),
        solid(614, 42, 670, 580),
        ink(s.stroke("㇒", 427, 107, 554, 186), 8, 3),
    )

    yield s.finish(
        "𨘮",
        "二点の辶の中に虍、巾と多",
        move(s),
        fit(collect(tiger(s, 291, 698, 839, 384)), 291, 68, 668, 839),
        fit(s.part("巾", 16701, keep=(0,)), 404, 97, 636, 395),
        ink(s.part("多", 14035, 636, 104, 967, 832), 5, 3),
    )
    yield s.finish(
        "𨘳",
        "二点の辶に亻と山と日、夂に刀",
        move(s),
        passer(s, 290),
        pit(s, 542, 896, 812, 675),
        s.upright(683, 689, 835),
        sun(s, 429, 661, 521, 918),
        s.cross(475, 951, 374, 0.47),
        *out(s, 448, 224, 967, 424),
        ink(s.part("刀", 11138, 532, 81, 856, 290), 7, 5),
    )
    yield s.finish(
        "𨘵",
        "二点の辶に占の口の内に口を重ねて右は見",
        move(s),
        *outer(s, 324, 122, 651, 824),
        s.part("見", 37298, 585, 66, 967, 815),
    )
    yield s.finish(
        "𨘹",
        "二点の辶に豕、月と又、縦と払い",
        move(s),
        *tucked(s),
        s.post(556, 174, 405, 49),
        s.stroke("㇀", 531, 169, 706, 258),
        ink(s.stroke("㇓", 520, 79, 715, 419), 8, 5),
    )
    yield s.finish(
        "𨙁",
        "三つの撇と走の下に豸と頁",
        *road(s),
        s.part("貊", 38739, 382, 73, 695, 821, keep=(0, 1, 2, 6)),
        s.part("頁", 43856, 637, 68, 962, 821),
    )
    yield s.finish(
        "𨙃",
        "二点の辶に口を重ねた占と夕、缶",
        move(s),
        *outer(s, 319, 136, 636, 841),
        s.part("夕", 14028, 615, 418, 953, 838),
        s.part("缶", 31707, 610, 64, 948, 459),
    )
    yield s.finish(
        "𨙅",
        "二点の辶に夂と田、彖",
        move(s),
        late(s, 830, 321, 599, 951),
        s.part("田", 26957, 399, 416, 899, 651),
        ink(s.part("彖", 17333, 327, 63, 937, 426), 6, 3),
    )
    yield s.finish(
        "𨙆",
        "二点の辶に豕、月と両側に口を添えた縦、又",
        move(s),
        *tucked(s),
        s.upright(606, 127, 474, 47),
        ink(s.stroke("㇟", 605, 65, 758, 288), 4, 5),
        s.cross(530, 740, 388, 0.43),
        *[s.post(x, 173, 352, 42) for x in (542, 689)],
        solid(563, 209, 705, 233),
    )
    yield s.finish(
        "𨙐",
        "二点の辶に足の上と牙、艮の下部を持つ日に撇",
        move(s),
        *tight(s, 311, 433, 502, 825),
        s.post(319, 139, 479, 43),
        s.stroke("㇀", 284, 114, 469, 235),
        drop(s, 382, 123, 478, 351),
        ink(s.part("牙", 25722, 486, 73, 719, 810), 5, 4),
        s.part("艮", 33452, 732, 67, 967, 814),
    )
    yield s.finish(
        "𨙑",
        "二点の辶に撇と左右の三横、貝",
        move(s),
        cap(s, 357, 806, 836),
        *split(s, 387, 483, 932, 734),
        s.cross(396, 596, 562, 0.44),
        s.cross(396, 596, 636, 0.44),
        solid(698, 561, 861, 586),
        s.upright(645, 468, 777),
        s.cross(344, 947, 463, 0.55),
        shell(s, 448, 331, 67, 964),
    )
    yield s.finish(
        "𨙒",
        "二点の辶に羽と異",
        move(s),
        feathers(s, 354, 577, 940, 830),
        s.part("異", 27054, 338, 68, 940, 573),
    )
    yield s.finish(
        "𨙗",
        "二点のしんにょう。萬の草冠は左右に分け、その下に田",
        move(s),
        *paired(s, 317, 958, 732, 842),
        s.part("萬", 34381, 346, 288, 947, 706, keep=(1, 2, 3, 4, 5)),
        ink(s.part("田", 26957, 401, 53, 916, 267), 1, 6),
    )
    yield s.finish(
        "𨙘",
        "二点の辶に日を三つ並べ、令",
        move(s),
        *[
            s.part(c, k, x, 519, x + 167, 832)
            for c, k, x in (("日", 20195, 348), ("日", 20195, 552), ("日", 20195, 756))
        ],
        s.cross(360, 941, 486, 0.46),
        ink(s.part("令", 9833, 336, 73, 959, 547), 7, 5),
    )
    yield s.finish(
        "𨙜",
        "二点の辶に士と儿、冂に儿口、貝",
        move(s),
        crown(s, 323, 692, 954, 837),
        *parted(s, 346, 605, 947, 718),
        *store(s, 396, 405, 910, 607),
        solid(415, 403, 868, 430),
        shell(s, 372, 365, 67, 934),
    )
    yield s.finish(
        "𨙞",
        "三つの撇と走の下に興の中の囟、巻の脚",
        *road(s),
        *wings(s, 466, True),
        fit(collect(folding(s, 330)), 383, 88, 960, 526),
        solid(537, 170, 786, 200),
        solid(734, 181, 776, 256),
    )
    yield s.finish(
        "𨙠",
        "二点の辶に二つの東、その下に日",
        move(s),
        *[s.part("東", 20812, x, 318, x + 317, 834) for x in (291, 636)],
        sun(s, 68, 298, 392, 886),
    )
    yield s.finish(
        "𨙡",
        "二点の辶に垂と鳥",
        move(s),
        *low_hanging(s, 303, 83, 591, 830),
        s.part("鳥", 46081, 592, 73, 958, 832),
    )
    yield s.finish(
        "𨙣",
        "二点の辶に撇と二点、立、日と糸の上",
        move(s),
        *sloped(s, 325, 600, 670, 831),
        ink(s.part("立", 29488, 313, 383, 656, 595), 4, 4),
        sun(s, 68, 360, 349, 595),
        thread(s, 626, 362, 961, 787),
        ink(s.part("小", 15709, 599, 78, 954, 381), 4, 3),
    )
    yield s.finish(
        "𨙤",
        "二点の辶に雨、八、冖と愛の下部",
        move(s),
        s.part("雨", 43272, 317, 515, 960, 838),
        s.part("愛", 18069, 323, 81, 954, 507),
    )
    yield s.finish(
        "𨙦",
        "二点の辶に四つの人と王、馬",
        move(s),
        cap(s, 348, 638, 822),
        solid(478, 233, 527, 749),
        *parade(s, 298, 291, 679, 713, 27),
        s.part("王", 26218, 331, 92, 673, 319),
        s.part("馬", 44660, 635, 69, 958, 808),
    )
    yield s.finish(
        "𨙧",
        "三つの撇と走の下に予、酉と鳥",
        *road(s),
        *head(s, 397, 87, 659, 827),
        s.part("鳥", 46081, 646, 63, 972, 835),
    )
    yield s.finish(
        "𨙨",
        "口の下に右から左へはねる巴",
        mouth(s, 195, 544, 842, 819),
        s.post(132, 143, 467),
        solid(480, 201, 542, 449),
        solid(165, 191, 792, 221),
        hooked(s),
    )


def low_hanging(s, x, b, r, t):
    a, d, p, e, f = s.glyph("垂", 13371)
    cut = p[:16] + [line(466, 20), line(532, 20)] + p[24:]
    return [
        fit([a, d, cut, e, f], x, b + 88, r, t),
        pit(s, x + 33, r - 34, b + (t - b) // 4, b),
        solid((x + r) // 2 - 21, b + 31, (x + r) // 2 + 21, b + 132),
    ]
