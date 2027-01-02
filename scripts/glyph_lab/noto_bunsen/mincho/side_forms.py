"""MJ-specific substitutions in the left or right side of a kanji."""

from .alternates import END, line, remap, start
from .fragments import fit, solid
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, box in (
        ("㸜", 5244, (3,), (396, -28, 974, 835)),
        ("䅝", 6128, (5,), (421, -26, 963, 829)),
    ):
        yield finish(
            s,
            ch,
            "右は空。穴冠の頭は縦画、下は儿",
            s.part(ch, cid, keep=keep)
            if ch == "㸜"
            else s.part(ch, cid, 35, -79, 397, 824, keep=keep),
            ink(s.part("空", 29278, *box), 5, 1),
        )
    for ch, cid, keep, left in (("㻍", 5427, (3,), 411), ("洖", 23249, (0, 1, 2), 281)):
        a, b, p = s.glyph("娛", 14598)[:3]
        bottom = [
            start(678, 377),
            ("curveTo", ((675, 324), (664, 268), (645, 213))),
            p[3],
            p[4],
            line(634, 184),
            ("curveTo", ((588, 77), (488, -5), (329, -64))),
            p[7],
            ("curveTo", ((545, -25), (652, 72), (697, 184))),
            line(705, 184),
            ("curveTo", ((736, 60), (820, -38), (925, -78))),
            *p[11:13],
            ("curveTo", ((864, 19), (779, 75), (728, 184))),
            *p[14:18],
            line(715, 213),
            line(746, 367),
            *remap(p[20:23], lambda x, y: (x - 80, y)),
            *p[23:31],
            END,
        ]
        yield finish(
            s,
            ch,
            "右は吳。口の左に縦画、折れの内に縦画を入れず、下の横画から左右に払う",
            s.part(ch, cid, keep=keep),
            fit([a, b, bottom], left, -78, 967, 819),
        )
    yield finish(
        s,
        "㫟",
        "日の右は上が八、下が口",
        s.part("㫟", 4342, keep=(1, 2, 3, 4, 5)),
        s.part("沿", 62368, 386, 357, 963, 819, keep=(0, 6), variant=2),
    )
    yield finish(
        s,
        "㺩",
        "王の右は左の縦がやや傾き、横画は右の縦を越える",
        s.part("㺩", 5389, 37, 11, 433, 795, keep=(1,)),
        remap(s.upright(524, 106, 731), lambda x, y: (x - round((734 - y) * 0.126), y)),
        s.upright(742, -78, 837),
        s.cross(479, 967, 222, 0.65),
    )
    yield finish(
        s,
        "㼢",
        "瓦の左は頤の偏。内側の短い縦画は上下から離す",
        s.part("頤", 43909, 55, -32, 464, 810, keep=(0, 3, 4)),
        tile_side(s, 450, -79, 965, 814),
    )
    yield finish(
        s,
        "㞬",
        "山の下に工を置き、工の上の横画は山よりも短く",
        s.part("㞬", 3477, keep=(0,)),
        s.cross(200, 798, 298, 0.73),
        s.post(450, -4, 305, 67),
        s.cross(64, 957, -22, 0.82),
    )
    yield finish(
        s,
        "䁊",
        "又の内と左に一点ずつ置く",
        s.part("䁊", 5838),
        ink(s.stroke("㇔", 401, 514, 523, 672), 14, 10),
    )
    yield finish(
        s,
        "润",
        "王の囲みは上を閉じ、上の横画の中央を縦画が貫く",
        s.part("润", 23453, keep=(2, 3, 4)),
        s.part("润", 23453, 443, 106, 806, 567, keep=(5,)),
        s.part("冂", 10946, 331, -79, 931, 701),
        s.upright(599, 552, 838),
    )
    yield finish(
        s,
        "𠙶",
        "了の横画を凵の左右の縦画の間に収める",
        s.upright(108, -70, 780),
        s.upright(834, -70, 780),
        solid(129, 16, 846, 45),
        s.part("𠙶", 59514, 236, 102, 773, 792, keep=(1,)),
    )
    yield finish(
        s,
        "𡄻",
        "右上に次、右下に口",
        s.part("𡄻", 59702, keep=(4, 5)),
        s.part("𡄻", 59702, 40, -72, 473, 837, keep=(2, 3, 8, 9, 10, 11, 12)),
        ink(s.part("次", 22447, 496, 331, 975, 836), 7, 3),
        variation=0,
    )
    yield finish(
        s,
        "𡄻",
        "次は短い横画で始め、口の左に点を入れない",
        s.part("𡄻", 59702, keep=(4, 5)),
        s.part("𡄻", 59702, 40, -72, 473, 837, keep=(2, 3, 8, 9, 10, 11, 12)),
        s.part("䠖", 7987, 481, 332, 964, 836, keep=(0, 1, 6)),
        variation=1,
    )
