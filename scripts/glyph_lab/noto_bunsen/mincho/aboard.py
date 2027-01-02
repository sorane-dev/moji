"""Supplementary characters sharing the Japanese 舸 radical."""

from .alternates import END, line, remap, shift, start
from .boats import boat
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    text = "舟偏の上は点、下は縦画"
    # Keep the side-bearing and the threshold for the long medial stroke
    # independent, especially before 人, 及 and 刀.
    for c, source, cid, keep, r in (
        ("𥎻", "䠶", 8021, (0,), 399),
        ("𦨈", "䖋", 7309, (1,), 430),
        ("𦨋", "礽", 28692, (3,), 412),
        ("𦨔", "㠴", 3627, (0, 1), 380),
        ("𦨘", "䟚", 7925, (0, 3), 373),
        ("𦨙", "蚎", 35840, (3, 4, 5), 452),
        ("𦨣", "牊", 25687, (0, 1, 2), 420),
        ("𦨧", "㺺", 5407, (0, 1, 2, 3), 423),
        ("𦨬", "𨥭", 61208, (0, 3, 4), 382),
        ("𦩌", "䝊", 7778, (0, 1, 2), 364),
        ("𦩍", "禂", 28822, (4, 5, 6, 7), 356),
        ("𦩖", "牌", 25690, range(1, 7), 384),
        ("𦩝", "𨩋", 61248, range(2, 10), 416),
        ("𦩢", "鹹", 46705, (0, 3, 4, 5), 381),
        ("𦩴", "𩥉", 61431, (0, 1, 6, 7, 8, 9), 403),
        ("𦪕", "镽", 42692, (0, 2, 3, 4, 5), 370),
        ("𦪽", "豅", 38625, (0, 3, 4, 5, 6, 7, 8), 349),
        ("𮎋", "蛨", 35966, (3, 4, 5), 399),
    ):
        rhs = s.part(source, cid, keep=keep)
        if c == "𦨬":
            rhs[1] = shift(rhs[1], -12, 4)
        elif c == "𦩝":
            rhs[5][1:4] = [line(448, 447), line(458, 447), line(508, 461)]
        elif c == "𦩢":
            rhs[0] = fit(rhs[:1], 544, 492, 716, 572)[0]
            rhs[1][5:10] = [line(903, 694)]
            rhs += ink(s.part("戚", 18548, 847, 718, 966, 833, keep=(3,)), 7, 3)
        elif c == "𦩴":
            p = rhs[2]
            rhs[2] = [*p[:12], line(476, 531), line(534, 541), line(534, 566), *p[16:]]
            rhs[1] = shift(rhs[1], 0, -10)
            rhs[4:] = fit(rhs[4:], 488, 175, 907, 401)
            rhs[0] = ink(fit(rhs[:1], 514, 16, 663, 156), 13, 4)[0]
            rhs[3][3:6] = shift(rhs[3][3:6], 0, -15)
        elif c == "𦪕":
            # The dot on the left of the roof is clear of the diagonal.
            p = rhs[1]
            rhs[1] = [start(505, 520), *p[4:-2], END]
            rhs.append(ink(s.part("諭", 61772, 376, 490, 516, 632, keep=(5,)), 6, 4)[0])
        elif c == "𦪽":
            rhs[2] = shift(rhs[2], 0, -9)
        yield s.finish(c, text, boat(s, r), rhs)
    for c, source, cid, keep, r, x, weight in (
        ("𦨥", "出", 11127, None, 413, 428, 4),
        ("𦩞", "諭", 61772, (4, 5, 6, 7, 8, 11, 12), 368, 374, 3),
        ("𦩣", "偰", 10449, (1, 2, 3), 355, 371, 4),
        ("𦩪", "架", 20915, None, 376, 381, 3),
        ("𦩬", "威", 14539, None, 363, 377, 2),
        ("𦩵", "鰜", 45784, (10, 11, 12, 13, 14, 15), 365, 380, 0),
        ("𦪅", "庭", 16981, None, 359, 368, 5),
        ("𦪆", "基", 13547, None, 366, 371, 6),
        ("𦪊", "戚", 18548, None, 355, 366, 5),
        ("𦪋", "羞", 31900, None, 363, 368, 4),
        ("𦪒", "䠿", 8031, (0, 1, 2, 3, 4, 5, 6, 7, 8), 355, 367, 4),
        ("𦪔", "敦", 19966, None, 355, 371, 5),
        ("𦪗", "黃", 46912, None, 363, 373, 5),
        ("𦪘", "厥", 11794, None, 355, 369, 6),
        ("𦪙", "翕", 32017, None, 356, 369, 4),
        ("𦪭", "㣵", 3825, (0, 2, 3), 349, 359, 6),
        ("𦪶", "䗍", 7380, None, 347, 365, 6),
        ("𦪾", "歷", 22606, None, 356, 370, 5),
        ("𦫃", "霝", 43400, None, 348, 372, 4),
        ("𦫆", "蟸", 36440, None, 348, 363, 4),
        ("𦫈", "蠡", 36525, None, 347, 365, 3),
        ("𦫊", "靈", 43510, None, 346, 370, 2),
        ("𫇠", "壽", 13981, None, 357, 377, 6),
        ("𮎍", "俦", 10214, (0, 2), 361, 388, 5),
    ):
        raw = s.part(source, cid, x, -77, 971, 835, keep=keep)
        rhs = ink(raw, weight, 0) if weight else raw
        if c == "𦩞":
            for k, t in ((1, 352), (2, 215)):
                rhs[k] = fit(s.part("諭", 61772, keep=(5,)), 479, t - 108, 582, t)[0]
            rhs[6] = fit(raw[6:], 374, 503, 969, 839)[0]
        elif c == "𦩣":
            rhs[0] = shift(rhs[0], -8, 6)
            rhs[1] = shift(rhs[1], 0, 7)
        elif c == "𦩪":
            rhs[3] = raw[3]
            rhs[3][23:] = [line(687, 383), END]
        elif c == "𦩬":
            rhs[1] = fit(raw[1:2], 805, 717, 884, 821)[0]
            rhs[4][6:8] = shift(rhs[4][6:8], -8, 0)
        elif c == "𦩵":
            rhs[0] = remap(rhs[0], lambda u, v: (u - 2 if u < 600 else u, v))
        elif c == "𦪅":
            rhs[0][9:11] = shift(rhs[0][9:11], 9, 0)
        elif c == "𦪊":
            rhs[:3] = fit(raw[:3], 448, -46, 733, 293)
            rhs[1] = shift(rhs[1], -9, 0)
            rhs[3] = fit(raw[3:4], 804, 673, 893, 803)[0]
            rhs[5] = fit(raw[5:], 495, 318, 715, 589)[0]
        elif c == "𦪋":
            rhs[0] = shift(rhs[0], -8, 14)
        elif c == "𦪘":
            rhs[2] = shift(raw[2], 10, -2)
            rhs[1][2:4] = shift(rhs[1][2:4], 13, 0)
        elif c == "𦪙":
            rhs[1] = fit(rhs[1:2], 378, 592, 968, 835)[0]
            rhs[0] = fit(rhs[:1], 556, 585, 751, 649)[0]
            rhs[2:4] = fit(rhs[2:4], 471, 376, 866, 568)
            rhs[5] = shift(rhs[5], 7, 0)
        elif c == "𦪶":
            p = rhs[0]
            p[11:16] = [line(488, 660), line(526, 654), line(540, 671)]
        elif c == "𦪭":
            rhs[0] = fit(rhs[:1], 400, 536, 532, 772)[0]
        elif c == "𦪾":
            rhs[2] = raw[2]
            rhs[2] = remap(rhs[2], lambda u, v: (u + 9 if u < 495 else u, v))
        elif c == "𦫊":
            rhs[5] = ink(fit(rhs[5:6], 400, -26, 593, 168), 6, 2)[0]
            rhs[11] = ink(fit(rhs[11:12], 747, -26, 926, 168), 6, 2)[0]
        elif c == "𦫃":
            rhs[2] = shift(raw[2], -17, 0)
            rhs[6:8] = fit(rhs[6:8], 594, -75, 748, 392)
        elif c == "𦫆":
            rhs[6] = fit(rhs[6:7], 383, 381, 946, 837)[0]
        elif c == "𫇠":
            rhs[1] = fit(raw[1:2], 678, 27, 732, 127)[0]
            rhs[4] = fit(raw[4:5], 373, 449, 974, 620)[0]
            rhs[2][4] = line(855, 424)
            rhs[6:] = fit(raw[6:], 412, -63, 615, 220)
        yield finish(s, c, text, boat(s, r), rhs, variation=1 if c == "𦪭" else None)
