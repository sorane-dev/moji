"""Distinct radical interiors and separated strokes for the selected MJ forms."""

from .alternates import END, line, start, window
from .fragments import fit, solid
from .herb_heads import separate, two_crosses
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㴨",
        "さんずいの右に二点の月と八を持つ朕",
        s.part("㴨", 4962, keep=(0, 1, 2)),
        s.part("朕", 62304, 285, -77, 976, 830, variant=2),
    )
    yield finish(
        s,
        "㮳",
        "木偏の右に二点の月と八を持つ朕",
        s.part("棦", 21397, 28, -78, 311, 840, keep=(4,)),
        s.part("朕", 62304, 270, -77, 976, 830, variant=2),
    )
    yield finish(
        s,
        "㬹",
        "左は横画が二本の月、右に爭",
        s.part("㬹", 4442, keep=(4, 5, 6)),
        s.part("爭", 25636, 359, -78, 971, 840),
    )
    yield finish(
        s,
        "脔",
        "上は縦で始まる亦、下に肉",
        s.part("恋", 17723, 43, 420, 965, 838, keep=(0, 1, 6)),
        ink(s.part("肉", 32396, 121, -78, 898, 410), 5, 5),
    )
    src = s.glyph("㳛", 4883)
    p = src[3]
    right = [
        start(343, 722),
        *p[4:24],
        line(650, 705),
        *p[34:37],
        line(586, 705),
        line(415, 705),
        END,
    ]
    yield finish(
        s,
        "㳛",
        "右上を閉じ、中央に一本の縦、左右に四つの窓",
        src[:3],
        right,
        window(405, 337, 580, 493),
        window(405, 523, 586, 676),
        window(650, 523, 825, 676),
        window(645, 337, 825, 493),
    )
    p = s.glyph("𦉪", 60787)[0]
    inner = [[start(356, 533), *p[8:11], END], [start(542, 533), *p[12:25], END]]
    yield finish(
        s,
        "𦉪",
        "左右の縦を下まで伸ばし、右をはね、内に儿",
        s.part("冂", 10946, 60, -65, 933, 816),
        fit(inner, 179, 198, 784, 747),
    )
    yield finish(
        s,
        "𦒍",
        "童の頭を縦画、下を水平に、羽の中を左払いに",
        s.part("童", 29539, 32, -55, 500, 477, keep=(0, 1, 2, 3, 4)),
        ink(s.part("立", 29488, 105, 543, 246, 688, keep=(0,)), 9, 1),
        ink(s.part("米", 30372, 282, 536, 411, 694, keep=(1,)), 6, 0),
        s.part("立", 29488, 68, 709, 490, 845, keep=(1,)),
        s.cross(30, 498, 514, 0.74),
        ink(s.part("羽", 58823, 503, -78, 959, 807, variant=0), 5, 0),
    )
    yield finish(
        s,
        "𨞵",
        "貝の上の二つの枠を外向きに開く",
        s.bend(40, 212, 463, 780, 59),
        solid(95, 632, 238, 660),
        solid(95, 502, 232, 530),
        s.post(74, 460, 660, 58, True),
        s.upright(361, 462, 824, 60),
        s.cross(398, 644, 760, 0.65),
        s.cross(405, 598, 633, 0.57),
        solid(392, 500, 544, 528),
        s.post(534, 461, 661, 57),
        ink(s.part("貝", 38774, 39, -81, 636, 438), 2, 3),
        s.part("鄫", 40893, 669, -79, 967, 810, keep=(1,)),
    )
    a = s.glyph("薒", 35259)
    p = a[2]
    a[2] = p[:12] + p[46:]
    a.append([start(265, 283), *p[14:45], line(375, 163), p[13], END])
    yield finish(
        s, "薒", "草冠を二つの十にし、粲と離す", *two_crosses(a[0], 10, 24), a[1:]
    )
    a = s.glyph("羐", 31877)
    yield finish(s, "羐", "冠を左右の縦画の内側で止める", *separate(a[0], 8, 22), a[1])
    yield finish(
        s,
        "荿",
        "草冠の左右と、成の点をそれぞれ離す",
        s.upright(270, 589, 835),
        s.upright(640, 635, 838),
        s.cross(46, 499, 711, 0.71),
        s.cross(522, 965, 711, 0.82),
        s.part("荿", 34007, 44, -80, 964, 611, keep=(2,)),
        s.part("荿", 34007, 707, 518, 856, 610, keep=(0,)),
        variation=3,
    )
