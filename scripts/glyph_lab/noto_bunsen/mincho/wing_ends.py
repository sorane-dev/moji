"""The verticals of 羽 can be straight or hooked independently of its dots."""

from .alternates import END, line, remap, start
from .fragments import fit
from .learning import learn, upper
from .lower_feathers import pair
from .registered_forms import finish
from .singles import Drawing, ink


def dots(s, x, b, r, t):
    p = s.part("㗩", 2968, x, b, r, t, keep=(0, 1, 2, 3))
    p[2] = remap(p[2], lambda u, v: (u + 13, v))
    p[0] = remap(p[0], lambda u, v: (u + 13, v))
    return p


def liao(s, x, b, r, t):
    parts = s.part("㬔", 4400, x, b, r, t, keep=range(7))
    parts[6][10:13] = remap(parts[6][10:13], lambda u, v: (u + 16, v))
    return parts


def draw(original):
    s = Drawing(original)
    stop = "羽は点と右上がり、左右の縦画は下ではねない"
    sweep = "羽の左右に左払いを二本ずつ置き、縦画は下ではねない"
    yield finish(
        s,
        "趯",
        stop + "。隹の短い画は左払い",
        s.part("趯", 39190, keep=(0, 1, 4, 5, 6)),
        dots(s, 411, 515, 955, 827),
        variation=2,
    )
    yield finish(
        s,
        "翆",
        stop + "。下は九と十",
        s.part("翆", 31983, keep=(2, 3)),
        dots(s, 65, 532, 912, 825),
        variation=3,
    )
    metal = s.part("鏐", 42100, 32, -58, 417, 839, keep=(3, 4, 7))
    metal[:2] = ink(metal[:2], 4, 2)
    metal[2][28:34] = remap(
        metal[2][28:34], lambda x, y: (x - 7 if 100 < x < 216 else x, y)
    )
    yield finish(
        s, "鏐", "金偏。" + stop, metal, liao(s, 385, -75, 969, 825), variation=2
    )
    wine = s.part("酊", 40964, 33, -73, 444, 825, keep=range(6))
    wine[3][2] = line(118, 253)
    yield finish(
        s, "醪", "酉偏。" + stop, wine, liao(s, 454, -80, 976, 822), variation=3
    )
    yield finish(
        s,
        "蓼",
        "草冠の横画をつなぐ。" + stop,
        s.part("䔣", 7181, keep=(1,)),
        ink(liao(s, 72, -76, 933, 625), 0, 1),
        variation=3,
    )
    yield finish(
        s,
        "熠",
        "火偏。" + sweep,
        ink(s.part("熠", 25324, 31, -79, 372, 835, keep=(0, 1)), 5, 2),
        learn(s, 356, -78, 966, 829),
    )
    school = upper(s, 231, 391, 633, 815, narrow=True) + ink(
        s.part("習", 62559, 281, -57, 591, 369, variant=1, keep=(2, 3, 4)), 6, 1
    )
    school[1][7:10] = remap(school[1][7:10], lambda x, y: (x + 27 if x < 263 else x, y))
    for j in (1, 3):
        school[j][9] = remap([school[j][9]], lambda x, y: (x - 15, y))[0]
        school[j - 1] = remap(school[j - 1], lambda x, y: (x + 2, y))
    for j in (4, 5, 6):
        school[j] = remap(school[j], lambda x, y: (x - 17 if x > 480 else x, y))
    yuan = s.part("翫", 32070, 545, -78, 968, 816, keep=(0, 1))
    yuan[0] = remap(yuan[0], lambda x, y: (x + 22 if x < 680 else x, y))
    yuan[1][:2] = remap(yuan[1][:2], lambda x, y: (x + 49, y))
    yuan[1][3:5] = remap(yuan[1][3:5], lambda x, y: (x + 43 if x < 635 else x, y))
    yield s.finish(
        "𠐢",
        "人偏の右は翫。" + sweep,
        s.part("僆", 10613, 34, -78, 263, 842, keep=(7,)),
        school,
        ink(yuan, 4, 1),
    )
    p = s.glyph("㶀", 5063)
    q = [start(*p[9][38][1][0]), *p[9][39:57], END]
    p[0][9:11] = remap(p[0][9:11], lambda a, b: (a - 33, b))
    feather = ink(s.part("䨒", 8521, 480, 479, 964, 817, keep=(0, 1, 6, 7)), 5, 2)
    for j in (0, 1):
        feather[j] = remap(feather[j], lambda a, b: (a, b - 11))
    feather[2][15:17] = remap(feather[2][15:17], lambda x, y: (x + 15, y))
    yield finish(
        s,
        "㶀",
        "月の中は二本の横画。羽は点と右上がり、二つの縦画の下端をはねる",
        p[:3],
        fit([q, p[8], p[10]], 208, -78, 452, 821),
        ink(p[5:8], 3, 1),
        s.part("会", 9909, 441, 257, 971, 464, keep=(1,)),
        feather,
        variation=1,
    )
    wind = s.part("飁", 44154, keep=(1, 2, 3, 4, 5, 6, 7))
    wind[3][22] = remap([wind[3][22]], lambda x, y: (x - 15, y))[0]
    wind[3][28:32] = remap(
        wind[3][28:32], lambda x, y: (x - 14 if x > 700 else x + 6, y)
    )
    yield finish(
        s,
        "飁",
        "右は風。羽は二本ずつの左払い。縦画の下端を左右ともはねる",
        wind,
        pair(s, 29, 422, 453, 817),
    )
    water = ink(s.part("桼", 21216, 446, -78, 965, 300, keep=range(5)), 5, 2)
    water[2] = remap(water[2], lambda x, y: (x - 15 if x > 590 else x, y))
    water[4] = remap(water[4], lambda x, y: (x + 18, y - 13))
    yield s.finish(
        "𪏧",
        "左に黃。" + sweep + "。下は人と水",
        s.part("黈", 46922, 33, -79, 446, 837, keep=(0, 1, 4, 5, 6, 7, 8, 9, 10)),
        upper(s, 466, 445, 966, 812),
        ink(s.part("氽", 22937, 425, 218, 976, 429, keep=(0,)), 8, 2),
        water,
    )
