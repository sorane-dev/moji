"""Broken roofs of 㒸, 隊, 送 and 遂. The final sweep is a separate choice."""

from .alternates import line, remap, start
from .fragments import fit
from .inner_walk import lhs
from .rank_strokes import dotted, shoulders
from .registered_forms import finish
from .sickness import sick
from .singles import Drawing, ink


def boar(s, x, b, r, t, dx=5, dy=0):
    return shoulders(s.glyph("隊", 62891, 1), x, b, r, t, dx, dy, False)


def rank(s, x, b, r, t, dx=4, dy=1):
    return shoulders(s.glyph("隊", 62891, 1), x, b, r, t, dx, dy, True)


def single(s, x, b, r, t, dx, dy):
    shift = round((r - x) * (0.337 if t - b > 817 else 0.27))
    return [
        *ink(s.part("遂", 62795, x, b, r, t - 16, variant=1, keep=(0, 1)), dx, dy),
        *dotted(s, x + shift, b + round((t - b) * 0.141), r, t, dx, dy),
    ]


def draw(original):
    s = Drawing(original)
    for ch, left, cid, index, r, x in (
        ("㥞", "㥞", 3933, (1, 2, 3), 383, 410),
        ("㴚", "流", 23312, (0, 1, 2), 301, 338),
        ("䠔", "䠔", 7985, (2, 3), 398, 426),
        ("䯟", "髓", 45174, (8, 9, 10, 11, 12), 441, 467),
        ("煫", "煫", 25214, (1, 3), 389, 411),
    ):
        yield finish(
            s,
            ch,
            "右は豕の上に八。右下は払い",
            s.part(left, cid, 34, -76, r, 829, keep=index),
            boar(s, x, -72, 970, 839, 7),
        )
    yield finish(
        s,
        "𩔀",
        "左は豕に八の形の屋根。最後は点。右は頁",
        dotted(s, 22, -62, 484, 830, 9, 0),
        ink(s.part("䫂", 8708, 493, -79, 975, 835, keep=(0, 1, 2, 3, 4, 5)), 4, 0),
    )
    yield finish(
        s,
        "䉌",
        "竹冠の下は、豕の上に八を置いた隊",
        s.part("笆", 29600, 38, 606, 960, 839, keep=(3, 4)),
        rank(s, 103, -76, 955, 576, 1, 3),
    )
    yield finish(
        s,
        "䔹",
        "草冠は二つの十。下は、豕の上に八を置いた隊",
        s.part("𦾾", 60969, 42, 664, 475, 838, keep=(3,)),
        s.part("𦾾", 60969, 520, 664, 955, 838, keep=(3,)),
        rank(s, 103, -76, 961, 636, 1, 3),
    )
    yield finish(
        s,
        "䥙",
        "金の右に隊。豕の上は八",
        lhs(s, "金", 335, 4),
        rank(s, 354, -77, 977, 831, 7, 0),
    )
    yield finish(
        s,
        "鐆",
        "上は豕の上に八を置いた隊。下に金",
        rank(s, 91, 293, 950, 838, 1, 4),
        ink(s.part("鐆", 42203, 56, -73, 952, 274, keep=(0, 4, 5)), 1, 2),
    )
    yield finish(
        s,
        "𩐌",
        "隊は豕の上に八。下の中央は縦二本",
        rank(s, 78, 297, 949, 839, 1, 4),
        ink(s.part("韲", 43823, 47, -71, 950, 271, keep=(1,)), 0, 1),
    )
    a, heart, c = s.part("送", 62775, keep=(2, 3, 5), variant=1)
    heart = (
        [start(470, 570), line(478, 541)]
        + heart[2:19]
        + remap(heart[19:23], lambda x, y: (x - 23, y))
        + heart[23:]
    )
    yield finish(
        s,
        "㮸",
        "木偏に一点のしんにょう。天の上は八",
        lhs(s, "木", 355, 5),
        ink(s.part("送", 40248, 351, -70, 963, 776, keep=(1, 3)), 7, 0),
        ink(fit([a, heart, c], 547, 51, 967, 836), 6, 0),
        variation=0,
    )
    yield finish(
        s,
        "㮸",
        "木偏に二点のしんにょう。天の上は八",
        lhs(s, "木", 357, 6),
        ink(s.part("送", 62775, 352, -70, 968, 836, variant=1), 6, 0),
        variation=1,
    )
    for ch, l, x, v in (
        ("䡵", "車", 361, 1),
        ("禭", "礻", 326, 0),
        ("穟", "禾", 362, 2),
    ):
        if l == "礻":
            left = ink(s.part("礼", 28690, 25, -76, 326, 836, keep=(1,)), 6, 0)
        else:
            left = lhs(s, l, x - 6, 6)
        yield finish(
            s,
            ch,
            l + "の右は遂。しんにょうは一点。豕の上は八",
            left,
            single(s, x - 10, -71, 964, 840, 6, 0),
            variation=v,
        )
    yield finish(
        s,
        "㸂",
        "上は遂。しんにょうは一点。豕の上は八、右下は点。下は火",
        single(s, 45, 279, 963, 838, 0, 4),
        s.part("㸂", 5215, 51, -79, 957, 252, keep=(0, 2)),
        variation=1,
    )
    yield finish(
        s,
        "𦼯",
        "草冠はつなぐ。しんにょうは一点。豕の上は八",
        s.part("䕾", 7294, 45, 673, 953, 838, keep=(0,)),
        single(s, 37, -70, 966, 643, 0, 3),
        variation=1,
    )
    yield finish(
        s,
        "𤻄",
        "やまいだれの内は二点のしんにょう。豕の上は八、右下は払い",
        sick(s),
        ink(s.part("遂", 62796, 288, -76, 966, 607, variant=2, keep=(0, 1, 4)), 3, 2),
        boar(s, 487, 43, 962, 630, 6, 3),
    )
    yield finish(
        s,
        "𨷃",
        "門に二点のしんにょうの遂。豕の上は八、右下は点",
        s.part("閳", 42772, 81, -77, 919, 816, keep=(5, 6, 7, 8, 9, 10)),
        ink(s.part("遂", 62796, 180, 11, 789, 448, variant=2, keep=(0, 1, 4)), 4, 2),
        dotted(s, 355, 104, 798, 464, 4, 2),
    )
    yield finish(
        s,
        "邃",
        "穴冠の頭は縦画、下は儿。しんにょうは一点で、豕の上は丷、最後は払い",
        s.part("遂", 62795, 40, -74, 966, 817, variant=1, keep=(0, 1)),
        ink(s.part("窺", 29438, 310, 545, 956, 840, keep=(5,)), 3, 2),
        ink(s.part("㒸", 2641, 316, 34, 954, 517), 1, 5),
        variation=8,
    )
    yield finish(
        s,
        "𡩙",
        "宀の頭は縦画。豕の上は丷、最後は払い",
        s.part("宇", 15434, 49, 570, 956, 843, keep=(1,)),
        ink(s.part("㒸", 2641, 58, -77, 937, 553), 2, 5),
    )
    yield finish(
        s,
        "繸",
        "糸偏は下の中央を縦画にする。しんにょうは一点、豕の上は八",
        lhs(s, "糸", 347, 4),
        single(s, 358, -75, 967, 839, 6, 0),
        variation=2,
    )
    yield finish(
        s,
        "𥳤",
        "竹冠の下は二点のしんにょう。豕の左下の払いに点を交差させ、右下は点",
        s.part("笆", 29600, 37, 599, 955, 842, keep=(3, 4)),
        ink(s.part("逐", 62781, 48, -70, 956, 568, variant=1), 1, 4),
        s.part("丶", 9586, 390, 108, 573, 321),
    )
