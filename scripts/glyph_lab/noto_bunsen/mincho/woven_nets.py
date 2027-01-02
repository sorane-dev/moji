"""罒, 糸 and 隹 as a single component, including the vertical below 幺."""

from .alternates import shift
from .fins import fish
from .registered_forms import finish
from .sickness import sick
from .singles import Drawing, ink


def silk_net(s, x, b=-77, r=971, t=813):
    paths = s.part("羅", 31856, x, b, r, t)
    paths[0] = ink([shift(paths[0], 5, -1)], 3, 2)[0]
    paths[1] = ink([shift(paths[1], -13, -1)], 3, 2)[0]
    paths[3] = shift(paths[3], 0, -9)
    return paths


def draw(original):
    s = Drawing(original)
    common = "羅の糸は下に縦画を下ろし、隹は左払い"
    yield finish(s, "㿚", "やまいだれに" + common, sick(s), silk_net(s, 297, t=662))
    for glyph, radical, c, cid, keep, box, left in (
        ("𡤢", "女", "好", 14207, (1, 2), (34, -73, 344, 830), 347),
        ("𡿇", "山", "嶇", 16464, (0,), (39, 21, 302, 816), 342),
        ("𢅾", "巾", "㡕", 3661, (4,), (41, -76, 315, 838), 341),
        ("𥗴", "石", "䃲", 6014, (2, 3), (29, -22, 328, 804), 338),
        (
            "𦣇",
            "月の内側を二横にし、",
            "服",
            20663,
            (2, 3, 4),
            (43, -74, 325, 827),
            355,
        ),
        ("𬠻", "虫", "蟈", 36362, (2, 3, 4), (36, 6, 326, 828), 365),
    ):
        yield finish(
            s,
            glyph,
            radical + ("の右は" if len(radical) == 1 else "") + common,
            s.part(c, cid, *box, keep=keep),
            silk_net(s, left),
        )
    yield finish(
        s,
        "𧟌",
        "衤は縦画から。" + common,
        s.part("襖", 37170, 34, -77, 342, 833, keep=(5,)),
        silk_net(s, 363),
    )
    yield finish(s, "𩽰", "魚の右は" + common, fish(s, 343), silk_net(s, 369))
