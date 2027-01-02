"""The last horses, bones, towers and hair."""

from .brine import salt_boxes
from .chambers import paired
from .forests import work
from .fragments import fit, solid
from .horses import horse
from .jade import bar
from .leather import rack
from .lips import drop
from .partners import people
from .pits import pit
from .relics import weapon
from .shells import parted
from .singles import Drawing, ink
from .skeins import paired_people
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .towns import slope
from .walking import tight


def skeleton(s, r=477):
    return s.part("骼", 45109, 29, -75, r, 833, keep=(3, 4, 5, 6, 7))


def lower(s, t=456, x=64, r=938):
    return s.part("蓇", 34754, x, -75, r, t, keep=(1, 2, 3, 4, 5, 6))


def hair(s, b=472):
    return s.part("髽", 45266, 40, b, 954, 835, keep=(0, 1, 2, 3))


def bones(s):
    yield s.finish(
        "𩧣",
        "馬と吂の下、月と丮の間に卝と干",
        horse(s, 378),
        bar(s, 399, 722, 959, 839),
        s.stroke("㇄", 418, 610, 905, 759),
        *tight(s, 469, 404, 906, 586),
        s.part("羸", 31949, 363, -74, 557, 394, keep=(4, 5, 6)),
        s.part("羸", 31949, 758, -74, 968, 401, keep=(2, 3)),
        s.part("卝", 11696, 563, 263, 753, 410),
        s.cross(582, 746, 213, 0.37),
        s.cross(556, 778, 104, 0.42),
        s.upright(641, -54, 233, 50),
    )
    yield s.finish(
        "𩧤",
        "馬偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        horse(s, 383),
        *salt_boxes(s, 418, 947, 420, 837),
    )
    yield s.finish(
        "𩨧",
        "骨と人、下は刀の左を縦に延ばす",
        skeleton(s, 470),
        shelter(s, 422, 839, 427, 973),
        s.stroke("㇓", 384, -78, 682, 535),
        s.stroke("㇆", 579, -64, 900, 375),
    )
    yield s.finish(
        "𩨶",
        "骨、二つの払いに縦と提、右に払い二本",
        skeleton(s, 434),
        ink(s.stroke("㇒", 431, 627, 901, 836), 7, 4),
        ink(s.stroke("㇒", 397, 416, 885, 656), 7, 4),
        s.upright(535, 21, 513),
        slope(s, 430, -66, 742, 107),
        ink(s.stroke("㇒", 678, 290, 949, 482), 8, 5),
        ink(s.stroke("㇏", 655, -65, 965, 513), 8, 5),
    )
    yield s.finish(
        "𩨷",
        "骨偏に山と匕",
        skeleton(s),
        s.part("山", 15875, 479, 441, 964, 840),
        s.part("匕", 11567, 503, -46, 956, 408),
    )
    yield s.finish(
        "𩨺",
        "骨と𠂉、下を横でつなぐ几",
        skeleton(s, 449),
        s.part("𠂉", 59413, 456, 450, 953, 837),
        s.part("几", 11093, 384, -77, 968, 555),
        s.cross(422, 963, 258, 0.58),
    )
    yield s.finish(
        "𩩆",
        "骨と山、下は縦と三横",
        skeleton(s, 452),
        s.part("山", 15875, 456, 449, 950, 836),
        s.post(510, -71, 407),
        *[s.cross(537, r, y, 0.64) for r, y in ((927, 364), (881, 190), (954, 0))],
    )
    yield s.finish(
        "𩩶", "骨と縦画の食", skeleton(s, 402), s.part("食", 44203, 399, -76, 970, 838)
    )
    yield s.finish(
        "𩩾",
        "骨偏、戸の初画を払いとし二と巳を入れる",
        skeleton(s, 412),
        s.part("𠂆", 59411, 381, 178, 900, 839),
        s.bend(482, 819, 517, 659),
        solid(470, 539, 862, 566),
        s.cross(601, 862, 458, 0.5),
        s.cross(536, 953, 333, 0.54),
        s.part("巳", 16686, 517, -49, 968, 296),
    )
    yield s.finish(
        "𩪒",
        "骨と草冠、老の下に土",
        skeleton(s, 417),
        *paired(s, 427, 971, 616, 842),
        s.upright(639, 401, 628),
        s.cross(478, 811, 528, 0.47),
        s.cross(447, 968, 385, 0.54),
        ink(s.stroke("㇒", 390, 138, 936, 598), 7, 4),
        s.part("土", 13234, 456, -38, 960, 281),
    )
    yield s.finish(
        "𩪔",
        "尸、元と几に殳、下部に骨",
        s.part("尸", 15778, 52, 366, 524, 830),
        ink(s.part("兀", 10840, 172, 526, 515, 632), 3, 3),
        s.part("几", 11093, 179, 403, 493, 512),
        fit(weapon(s), 510, 390, 959, 840),
        lower(s, 372),
    )
    yield s.finish(
        "𩪠",
        "广に亻と隹、下に骨",
        s.part("广", 16900, 29, -73, 950, 836),
        s.part("亻", 9780, 224, 393, 365, 633),
        s.part("隹", 43176, 376, 388, 947, 635),
        lower(s, 377, 195, 957),
    )
    yield s.finish(
        "𩪩",
        "骨と帝の冠、下は中と口",
        skeleton(s, 394),
        bar(s, 418, 715, 946, 840),
        drop(s, 495, 561, 623, 694),
        ink(s.stroke("㇒", 714, 557, 835, 701), 7, 4),
        veil(s, 402, 410, 976, 589),
        s.part("中", 9573, 462, 216, 930, 534),
        *tight(s, 466, -68, 930, 184),
    )
    yield s.finish(
        "𩪳",
        "骨の右に人を二段に四つ。中央の縦画を左の横画につなぐ",
        ink(skeleton(s, 364), 2, 0),
        *paired_people(s, 413, 431, 919, 836),
        solid(638, 381, 694, 446),
        s.cross(382, 958, 369, 0.49),
        ink(s.stroke("㇒", 325, -61, 610, 391), 12, 5),
        *work(s, 531, -27, 932, 274),
    )


def towers(s):
    yield s.finish(
        "𩫀",
        "高の冂を冖に変え夨を置く",
        bar(s, 68, 735, 940, 838),
        *tight(s, 264, 547, 765, 721),
        veil(s, 37, 369, 971, 575),
        *tight(s, 253, 301, 769, 473),
        s.part("夨", 14055, 53, -65, 963, 292),
    )
    yield s.finish(
        "𩫎",
        "高の下に一と二本の左払い、巾の上を右に延ばす",
        s.part("高", 45192, 61, 410, 953, 841),
        s.cross(57, 951, 337, 0.60),
        ink(s.stroke("㇒", 64, 191, 454, 388), 5, 4),
        ink(s.stroke("㇒", 39, 92, 567, 304), 6, 4),
        s.stroke("㇆", 233, -59, 897, 155),
        s.post(218, -66, 174),
        s.upright(462, -79, 213),
    )
    yield s.finish(
        "𩫔",
        "高の右、上に一と払い、下に止",
        s.part("高", 45192, 38, -72, 500, 838),
        cap(s, 502, 924, 829),
        s.upright(696, -17, 770),
        s.cross(492, 957, 541, 0.61),
        s.cross(732, 932, 291, 0.62),
        s.upright(546, -14, 434),
        s.cross(470, 968, -38, 0.68),
    )
    yield s.finish(
        "𩫖",
        "亠と口の下、回に口を凵で囲み下に縦を通す",
        bar(s, 66, 722, 954, 842),
        *tight(s, 235, 533, 787, 703),
        s.part("回", 13126, 119, 240, 920, 518),
        pit(s, 126, 907, 239, -8),
        *tight(s, 311, 52, 722, 251),
        s.upright(479, -82, 60),
    )
    yield s.finish(
        "𩫚",
        "高と㣇",
        s.part("高", 45192, 51, 357, 954, 842),
        s.part("㣇", 3779, 53, -75, 938, 356),
    )
    yield s.finish(
        "𩫮",
        "亠と二つの回の下を縦で支え、卑の払いを左へ抜く",
        *rack(s, 40, -76, 504, 835),
        s.part("卑", 58847, 515, -72, 964, 844, variant=0),
    )


def heads(s):
    yield s.finish(
        "𩭎",
        "髟の下に山と方",
        hair(s, 479),
        s.part("山", 15875, 155, 297, 861, 467),
        s.part("方", 20103, 43, -77, 955, 259),
    )
    yield s.finish(
        "𩮃",
        "髟の下に冖、左右に点を置き中は人で下に交差",
        hair(s, 462),
        veil(s, 84, 281, 949, 459),
        ink(s.stroke("㇒", 156, 217, 416, 405), 5, 3),
        drop(s, 605, 241, 842, 400),
        shelter(s, 61, 326, 32, 974),
        ink(s.part("父", 25650, 121, -76, 914, 131, keep=(2,)), 6, 5),
        solid(267, 110, 739, 139),
    )
    yield s.finish(
        "𩮟",
        "髟と干の縦を囲いの中に延ばし、両脇に人",
        hair(s, 472),
        s.cross(162, 851, 415, 0.6),
        s.cross(41, 963, 334, 0.66),
        *tight(s, 137, -74, 895, 298),
        s.upright(475, -9, 438),
        *[people(s, x, 31, x + 223, 224) for x in (226, 570)],
    )
    yield s.finish(
        "𩮲",
        "髟の下に亠と交差する二画、厂と生",
        hair(s, 492),
        s.part("產", 26934, 90, 322, 934, 484, keep=(0,)),
        s.part("厂", 11750, 53, -70, 951, 317),
        s.part("生", 26931, 216, -41, 960, 263),
    )
    yield s.finish(
        "𩯆", "髟の下に堯", hair(s, 489), s.part("堯", 13636, 44, -80, 960, 475)
    )
    yield s.finish(
        "𩯠",
        "髟と白、冖の中の儿の下に口",
        hair(s, 504),
        s.part("白", 27572, 178, 262, 821, 539),
        veil(s, 38, 95, 961, 264),
        *parted(s, 152, 112, 846, 235),
        *tight(s, 229, -78, 790, 105),
    )


def draw(original):
    s = Drawing(original)
    yield from bones(s)
    yield from towers(s)
    yield from heads(s)
