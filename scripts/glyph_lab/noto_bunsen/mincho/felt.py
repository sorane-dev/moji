"""Matrices, paired mother forms, and variants surrounded by wool."""

from .alternates import curve, line, remap, shift
from .effort import horn
from .forests import work
from .fragments import fit, solid
from .lips import drop
from .lower_feathers import pair
from .mouths import mouth
from .partners import net, skirt
from .relics import open_mortar, weapon
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter


def draw(original):
    s = Drawing(original)
    yield from strikes(s)
    yield from mothers(s)
    yield from young(s)
    yield from turns(s)
    yield from sides(s)
    yield from long(s)
    yield from far(s)
    yield from wings(s)
    yield from last(s)


def feathers(s, x, b, r, t):
    return s.part("翟", 32035, x, b, r, t, keep=(0, 1))


def cap_left(s):
    g = s.part("䤗", 8260, 44, 357, 967, 838, keep=tuple(range(7)))
    g[3][13] = line(398, 635)
    g[3][32] = curve((501, 445), (478, 461), (478, 461))
    g[3][33] = line(459, 441)
    return g


def strikes(s):
    hook = s.stroke("㇆", 121, -75, 559, 314)
    hook[5:9] = [
        curve((466, -20), (464, -26), (453, -26)),
        line(425, -24),
        line(425, -34),
        curve((449, -39), (451, -44), (457, -55)),
    ]
    hook[9] = curve((462, -60), (466, -68), (467, -76))
    row = pair(s, 43, -74, 382, 228)
    row[1] = remap(row[1], lambda x, y: (x + 10, y))
    yield s.finish(
        "𣫟",
        "左は工を二つ。下の羽は二本ずつの左払い。縦画の下端を左右ともはねる。右は殳",
        s.bend(48, 462, 469, 803, 54),
        *work(s, 104, 551, 389, 720),
        s.post(82, 241, 508, 55, True),
        solid(116, 480, 509, 507),
        *work(s, 177, 336, 397, 430),
        hook,
        row,
        weapon(s, 550),
    )

    yield s.finish(
        "𣫡", "䤗の上部に殳を置く", cap_left(s), s.part("殳", 22694, 67, -69, 950, 318)
    )
    yield s.finish(
        "𣫨",
        "殸の下に人、罒と皿",
        s.part("殸", 22704, 61, 445, 936, 842),
        shelter(s, 277, 439),
        *net(s, 228, 130, 793, 282),
        s.part("皿", 27671, 67, -47, 938, 110),
    )
    yield s.finish(
        "𣫩",
        "业、羊、臼、下に木と右の殳",
        s.part("业", 9550, 42, 667, 586, 844),
        s.part("平", 16878, 155, 579, 476, 661, keep=(0, 1)),
        *[
            s.cross(x, r, y, 0.44)
            for x, r, y in ((61, 574, 546), (91, 533, 463), (62, 554, 383))
        ],
        s.upright(274, 293, 573, 53),
        fit([open_mortar(s)], 111, 190, 540, 352),
        s.part("朴", 20734, 53, -78, 551, 191, keep=(1,)),
        weapon(s, 536),
    )


def mothers(s):
    yield s.finish(
        "𣫬",
        "冊に下の横を加える",
        s.part("冊", 10955, 87, -76, 929, 807),
        s.cross(209, 946, 93, 0.51),
    )
    yield s.finish(
        "𣫯",
        "毋と毋を重ね、上から鉤を除く",
        head(s),
        s.part("毋", 22745, 68, -79, 934, 362),
    )
    yield s.finish(
        "𣫳",
        "毌の下に冊",
        mouth(s, 205, 431, 838, 817),
        solid(454, 483, 517, 798),
        s.cross(66, 948, 604, 0.52),
        s.cross(223, 953, 482, 0.49),
        s.part("冊", 10955, 66, -77, 948, 381),
    )


def head(s):
    a, p, *h = s.part("毋", 22745, 67, 393, 938, 817)
    p[7:15] = [
        line(690, 419),
        line(704, 417),
        curve((741, 422), (755, 432), (761, 464)),
    ]
    return [p, a, *h]


def young(s):
    yield s.finish(
        "𣫻",
        "毌の下に木と口を重ね、さらに女",
        s.part("毋", 22745, 107, 595, 901, 837),
        mouth(s, 222, 376, 812, 542),
        s.part("森", 21412, 71, 158, 958, 364, keep=(2,)),
        solid(468, 288, 531, 569),
        skirt(s, 160),
    )
    yield s.finish(
        "𣬋",
        "⺈、罒と比",
        horn(s, 97, 397, 761, 836),
        *net(s, 210, 324, 878, 580),
        s.part("比", 22767, 135, -73, 930, 304),
    )
    yield s.finish(
        "𣬙",
        "競の左下を比にする",
        s.part("競", 29572, 52, -77, 959, 840, keep=(0, 1, 2, 3, 4, 5)),
        mouth(s, 91, 258, 462, 485),
        s.part("比", 22767, 36, -68, 402, 225),
    )


def rug(s, w=0):
    p = s.glyph("毯", 22811)[2]
    p[:13] = shift(p[:13], w, 0)
    p[13:15] = shift(p[13:15], w, 0)
    p[23:] = shift(p[23:], w, 0)
    p[18:20] = shift(p[18:20], 24, -65)
    p[16] = curve((845, -49), (980, -26), (972, 4))
    p[17] = curve((969, 13), (958, 17), (946, 23))
    p[20] = curve((922, 59), (905, 18), (862, 15))
    p[26:30] = shift(p[26:30], -51, 0)
    p[32:36] = [
        line(380 + w, 514),
        curve((390 + w, 518), (399 + w, 528), (399 + w, 542)),
        line(338 + w, 585),
        line(310 + w, 538),
    ]
    p[26:30] = [
        line(398 + w, 316),
        curve((412 + w, 319), (417 + w, 333), (417 + w, 340)),
        line(344 + w, 387),
        line(320 + w, 326),
    ]
    p[:2] = shift(p[:2], -29, 0)
    p[39:41] = shift(p[39:41], -29, 0)
    return p


def fur(s, x=520):
    return s.part("氈", 22853, x, -60, 970, 836, keep=(1,))


def turns(s):
    p = s.glyph("毛", 22784)[0]
    p[4:11] = [
        line(490, 801),
        curve((509, 803), (523, 811), (527, 818)),
        line(422, 836),
    ]
    yield s.finish(
        "𣬛",
        "毛の上の払いを縦画の起筆に変える",
        p,
        s.part("乊", 9612, 109, 593, 835, 766, keep=(2,)),
    )
    yield s.finish("𣬣", "毛の右上に口", rug(s), mouth(s, 477, 126, 892, 790))
    yield s.finish(
        "𣬽", "毛の右上に戊", rug(s, -12), s.part("戊", 18528, 459, 106, 941, 826)
    )
    yield s.finish(
        "𣭣",
        "二横を通した冂の上に払い、右に毛",
        s.part("舟", 33254, 35, -75, 532, 832, keep=(3, 2)),
        solid(256, 79, 310, 693),
        s.cross(82, 536, 210, 0.45),
        fur(s, 544),
    )


def sides(s):
    yield s.finish(
        "𣭺",
        "戸の上を払い、中に縦と交差、右に毛",
        s.part("尸", 15778, 61, -75, 489, 735),
        cap(s, 198, 507),
        s.upright(243, 62, 372),
        s.stroke("㇀", 165, 5, 479, 156),
        s.stroke("㇒", 337, 127, 531, 374),
        drop(s, 326, -34, 531, 246),
        fur(s, 520),
    )
    yield s.finish(
        "𣮌",
        "疌の右払いを延ばして毛を置く",
        low(s),
        s.part("氈", 22853, 565, 101, 956, 836, keep=(1,)),
    )
    yield s.finish("𣮍", "毛の右に妾", rug(s, -17), bride(s))


def bride(s):
    p, q, h = s.part("妾", 14366, 421, 76, 948, 844)
    p[6] = curve((565, 677), (563, 631), (568, 592))
    p[7] = curve((602, 550), (632, 650), (555, 721))
    return [p, q, h]


def low(s):
    p, *h = s.glyph("疌", 27092)
    p = remap(p, lambda x, y: (round(x * 0.52) if y > 40 or x < 630 else x, y))
    p[4] = curve((215, -21), (343, -59), (692, -59))
    p[9] = curve((473, 6), (364, 20), (278, 54))
    p[57] = line(243, 73)
    p[58] = curve((212, 93), (180, 121), (150, 171))
    return [p, *[remap(q, lambda x, y: (round(x * 0.52), y)) for q in h]]


def long(s):
    yield s.finish("𣮎", "毛と昆", rug(s, -7), s.part("昆", 20241, 443, 87, 937, 802))
    yield s.finish("𣮏", "毛と戔", rug(s, -18), s.part("戔", 18541, 424, 109, 937, 837))
    yield s.finish("𣮣", "毛と庚", rug(s, -16), s.part("庚", 16947, 403, 93, 948, 837))
    yield s.finish("𣮩", "毛と酋", rug(s, -22), s.part("酋", 40966, 421, 92, 930, 824))


def far(s):
    yield s.finish(
        "𣯕",
        "求から点を除き支と並べ、下に毛",
        s.part("求", 22942, 60, 315, 469, 832, keep=(1, 2)),
        s.part("支", 19889, 503, 332, 956, 830),
        s.part("毫", 22805, 61, -64, 950, 334, keep=(4,)),
    )
    yield s.finish(
        "𣯥",
        "毛、羽の下を白にする",
        rug(s, -13),
        feathers(s, 427, 463, 949, 805),
        s.part("白", 27572, 488, 71, 887, 447),
    )
    yield s.finish("𣯧", "毛と崔", rug(s, -27), s.part("崔", 16210, 390, 97, 942, 833))
    yield s.finish("𣯪", "毛と徙", rug(s, -28), s.part("徙", 17446, 405, 87, 944, 837))
    yield s.finish("𣯭", "毛と埶", rug(s, -30), s.part("埶", 13539, 409, 95, 949, 833))


def wings(s):
    yield s.finish(
        "𣯰",
        "羽と一に丷と縦を加え下を提、右に毛",
        feathers(s, 62, 421, 558, 803),
        s.cross(66, 555, 318, 0.44),
        s.part("平", 16878, 78, 66, 533, 293, keep=(0, 1)),
        s.upright(283, 6, 334, 57),
        s.stroke("㇀", 41, -67, 546, 74),
        fur(s, 554),
    )
    yield s.finish(
        "𣯲",
        "毛の中に匊、女",
        rug(s, -23),
        s.part("匊", 11547, 393, 354, 930, 826),
        ink(s.part("女", 14180, 411, 86, 945, 352), 5, 5),
    )
    yield s.finish(
        "𣰜", "毛の中に凴", rug(s, -18), s.part("凴", 11116, 422, 93, 934, 837)
    )


def last(s):
    yield s.finish("𣰞", "毛と翟", rug(s, -30), s.part("翟", 32035, 415, 82, 947, 821))
    yield s.finish(
        "𣰠",
        "縦画の両側を目にし、下に横画、右に毛",
        s.part("㪺", 4303, 38, -76, 571, 841, keep=tuple(range(2, 11))),
        s.cross(39, 575, 140, 0.43),
        fur(s, 568),
    )
