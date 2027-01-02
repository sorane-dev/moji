"""Side forms of 舟, including the second, horizontal form in 𧴏."""

from .alternates import END, line, shift, start
from .boats import boat
from .chambers import paired
from .fragments import fit
from .sailing import post
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    note = "舟偏は右上がりの横画の下に縦画"
    yield s.finish(
        "𦨲",
        note + "。右に氾",
        boat(s, 374),
        s.part("䑭", 6965, 382, -61, 605, 812, keep=(2, 3, 4)),
        s.part("䄐", 6048, 615, -38, 970, 801, keep=(4, 5)),
    )
    yield s.finish(
        "𦨶",
        note + "。右上は八",
        boat(s, 364),
        s.part("朕", 62304, 373, -79, 969, 841, keep=(0, 1, 5), variant=2),
    )
    top = s.part("㢱", 3757, 385, 357, 963, 841, keep=(0, 1, 2, 4))
    top[3] = [
        start(674, 818),
        line(568, 841),
        line(530, 675),
        line(407, 675),
        line(424, 600),
        line(454, 624),
        line(830, 663),
        *top[3][7:10],
        line(821, 689),
        line(563, 675),
        line(641, 803),
        END,
    ]
    top[1] = ink(fit(top[1:2], 521, 350, 706, 608), 3, 4)[0]
    yield s.finish(
        "𦩇",
        note + "。上は左払いと点が付く横画、中に小、下に又",
        boat(s, 371),
        top,
        s.part("䑹", 6978, 367, -79, 957, 322, keep=(5, 6)),
    )
    shell = ink(s.part("尸", 15778, 356, -79, 944, 841), 4, 0)
    shell[0][1:3] = shift(shell[0][1:3], 0, 54)
    shell[1][4:9] = shift(shell[1][4:9], 0, 54)
    yield s.finish(
        "𦩯",
        note + "。尸の中は曲",
        boat(s, 389),
        shell,
        ink(s.part("麯", 46858, 535, -75, 958, 488, keep=range(4, 11)), 3, 5),
    )
    f = s.part("騼", 44891, keep=range(8, 16))
    f[2][2:6] = post(s, 636, 724)
    f[-1] = s.part("鹿", 46714, 729, -50, 965, 355, keep=(5,))[0]
    yield s.finish(
        "𦪇", note + "。右の鹿の頭は縦画。比の右側の上は左払い", boat(s, 369), f
    )
    p = s.part("𧬋", 61080, 373, -79, 970, 832, keep=(4, 7, 8, 9))
    p[2][10] = line(856, 275)
    p[3][11:17] = [line(912, 347), line(908, 406), line(897, 406), line(885, 342)]
    p[3][18:20] = [line(868, 474), line(800, 522)]
    p[0][11:16] = [line(426, 395), line(399, 184), line(449, 193), line(453, 212)]
    yield s.finish("𦪑", note + "。發の右上の二本は払い", boat(s, 365), p)
    honor = s.part("尊", 62152, keep=(0, 1, 2, 4, 5, 6, 8), variant=2)
    honor.append(fit([s.glyph("尊", 15699)[4]], 248, 391, 756, 554)[0])
    honor[5][25] = line(211, 607)
    honor[5][19:21] = shift(honor[5][19:21], 24, 0)
    honor[3][0:1] = shift(honor[3][0:1], 0, -18)
    honor[3][-2] = line(718, 238)
    honor[7][12:18] = shift(honor[7][12:18], -22, 0)
    honor[7][11] = line(623, 442)
    honor[7][18] = line(639, 488)
    honor[7][5:7] = shift(honor[7][5:7], 28, 0)
    honor[5][17] = line(621, 716)
    honor[6][0:2] = shift(honor[6][0:2], 11, 1)
    yield s.finish(
        "𦪚",
        note + "。尊の上は八。酉の中の右の縦画をはねる",
        boat(s, 353),
        ink(fit(honor[:7], 369, -79, 978, 839), 5, 0),
        fit(honor[7:], 522, 391, 827, 552),
    )
    yield s.finish(
        "𫇜",
        note + "。若の上は二つの十",
        boat(s, 361),
        *paired(s, 378, 965, 581, 836),
        s.part("諾", 38050, 366, -78, 969, 589, keep=(4, 7)),
    )
    yield s.finish(
        "𦑳",
        note + "。左の上に止。羽は左右に左払いを二本ずつ",
        ink(s.part("止", 22572, 48, 551, 493, 837), 9, 8),
        ink(s.part("舸", 33313, 34, -78, 494, 523, keep=(0, 1, 5, 6)), 1, 4),
        s.part("翈", 31987, 490, -78, 745, 800, keep=(5,)),
        s.part("翈", 31987, 748, -78, 962, 800, keep=(6,)),
    )
    yield s.finish(
        "𧴏",
        "豸の右に舟を二つ。中央の横画は右上がり、右は水平",
        s.part("貈", 38736, 33, -76, 359, 837, keep=(2, 7)),
        ink(s.part("貈", 38736, 151, 596, 265, 673, keep=(3,)), 3, 4),
        ink(s.part("貈", 38736, 70, 518, 180, 625, keep=(4,)), 3, 5),
        ink(s.part("舸", 33313, 355, -77, 654, 837, keep=(0, 1, 5, 6)), 4, 0),
        ink(s.part("貈", 38736, 656, -77, 971, 837, keep=(5, 6)), 7, 0),
        s.part("舸", 33313, 790, 76, 845, 333, keep=(0,)),
        s.part("舸", 33313, 786, 421, 864, 634, keep=(1,)),
    )
    yield s.finish(
        "𩶣",
        "魚偏。右の舟は中が二点で横画は右上がり",
        s.part("鰤", 45797, 35, -80, 408, 840, keep=range(10)),
        s.part("舸", 33313, 423, -78, 968, 838, keep=(1, 5, 6)),
        s.part("烐", 24906, 639, 72, 805, 325, keep=(0,)),
    )
    yield s.finish(
        "𩕎",
        "左は舟の下に𧾷。舟の横画は右上がり",
        s.part("搫", 19384, 40, 374, 476, 837, keep=(0, 1, 2, 3)),
        ink(s.part("跚", 39251, 53, -72, 450, 356, keep=(4, 5)), 3, 9),
        s.part("顫", 44025, 462, -78, 967, 823, keep=(1, 2, 11, 12, 13, 14)),
    )
