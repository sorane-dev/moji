"""The forms enclosed by 囗, 宀 and other frames change with the MJ figure."""

from .alternates import END, curve, line, start
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𣔸",
        "木の右は横画と短い左払い。囲みの中に人を上下に二つ並べる",
        s.part("椕", 21497, 28, -76, 372, 834, keep=(4,)),
        s.cross(350, 966, 738, 0.74),
        [start(604, 755), line(580, 556), line(608, 556), line(682, 755), END],
        s.part("囗", 13116, 390, -76, 943, 608),
        ink(s.part("夾", 14086, 478, 261, 857, 498, keep=(1,)), 4, 7),
        ink(s.part("夾", 14086, 475, 56, 859, 273, keep=(1,)), 4, 7),
    )
    yield finish(
        s,
        "𣶄",
        "さんずいに巛と月、右に刂。月の内側に横画が二本",
        s.part("灉", 24646, 22, -71, 231, 820, keep=(0, 1, 2)),
        *[
            s.part("灉", 24646, x, 462, x + 158, 830, keep=(3,))
            for x in (229, 379, 521)
        ],
        s.part("肯", 32472, 261, -77, 653, 447, keep=(0, 1, 2)),
        s.part("削", 11241, 701, -76, 948, 834, keep=(2, 3)),
    )
    yield finish(
        s,
        "䂅",
        "目の右上は言の左右に末尾が小の糸。言の初画は短い横画。下は虫",
        s.part("䂅", 5902, 47, 6, 293, 804, keep=(11, 12, 13, 14)),
        ink(s.part("䜌", 7711, 312, 286, 978, 840), 3, 2),
        ink(s.part("蟲", 36432, 273, -78, 960, 270, keep=(0, 1, 2)), 4, 3),
    )
    p = s.glyph("䔪", 7190)[1]
    yield finish(
        s,
        "䔪",
        "草冠は分ける。四つの人の右下の画は左払いの途中から出す",
        *paired(s, 42, 956, 637, 839),
        p[:22] + p[33:],
        *[
            ink(s.part("夾", 14086, x, y, x + 301, y + 172, keep=(1,)), 5, 10)
            for x, y in ((111, 316), (586, 316), (78, 93), (650, 117))
        ],
    )
    a, b, p, q, _r, u, v = s.glyph("𢅛", 59951)
    bend = [
        start(688, 559),
        line(688, 46),
        *p[18:30],
        line(749, 505),
        curve((777, 510), (783, 518), (784, 531)),
        END,
    ]
    yield finish(
        s,
        "𢅛",
        "帝の初画は縦画。右側の彡の下の二本は左の縦画を越えない",
        ink(fit([b], 134, 529, 242, 667), 9, 2),
        fit([u], 32, 385, 505, 672),
        v,
        s.upright(244, 702, 840),
        s.cross(61, 480, 690, 0.56),
        ink(fit([a], 695, 680, 797, 816), 8, 2),
        [
            start(715, 688),
            line(668, 625),
            *q[2:13],
            line(764, 595),
            line(778, 614),
            END,
        ],
        fit([bend], 651, -57, 963, 558),
        ink(s.part("彡", 17356, 791, 527, 972, 810, keep=(0,)), 13, 1),
        ink(s.part("彡", 17356, 754, 314, 959, 567, keep=(1,)), 14, 4),
        ink(s.part("彡", 17356, 754, 141, 971, 363, keep=(2,)), 15, 6),
    )
    m = s.glyph("䮟", 8942)
    horse = m[6][:27] + [curve((409, 643), (372, 676), (370, 676))] + m[6][55:]
    yield finish(
        s,
        "䮟",
        "馬の右は縦画で始まる穴、人、又の順。人の下に横画を引く",
        fit([*m[2:6], horse, *m[9:]], 25, -76, 403, 814),
        ink(s.part("容", 15537, 418, 413, 957, 837, keep=(0, 1, 5)), 4, 2),
        ink(s.part("倉", 10266, 424, 268, 974, 563, keep=(1,)), 7, 4),
        ink(s.part("又", 11858, 364, -80, 922, 243), 7, 5),
    )
