"""Distinguish the two forms of 空 and the two endings of 吳."""

from .alternates import line, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㲁",
        "左の空は上に縦画、下に儿。右は殳",
        s.part("鵼", 46304, 34, -48, 471, 829, keep=(4, 5)),
        s.part("㲁", 4791, keep=(4, 5)),
        s.part("㲁", 4791, 494, 430, 968, 808, keep=(3,)),
    )
    yield finish(
        s,
        "㾤",
        "疒の頭は縦画。囲みの内は下が儿の空",
        s.part("疫", 27142, keep=(0, 4)),
        ink(s.part("空", 29278, 288, -37, 958, 670), 4, 3),
    )
    yield finish(
        s,
        "𡲀",
        "尸の囲みの内は縦画で始まり下が儿の空",
        s.part("屏", 15813, keep=(0, 1)),
        ink(s.part("空", 29278, 237, -32, 962, 561), 4, 5),
    )
    yield finish(
        s,
        "悾",
        "空は上に縦画、下に八",
        ink(s.part("㣿", 3836, 34, -78, 329, 838, keep=(1, 2, 3)), 9, 3),
        ink(s.part("空", 62490, 368, 254, 964, 837, variant=1, keep=(0, 2, 3)), 9, 3),
        ink(s.part("空", 62490, 346, -29, 976, 254, variant=1, keep=(1,)), 10, 3),
        variation=2,
    )
    yield finish(
        s,
        "涳",
        "空は上に縦画、下に八",
        s.part("涳", 23470, keep=(2, 3, 4)),
        ink(s.part("空", 62490, 356, -30, 968, 844, variant=1), 5, 0),
    )
    yield finish(
        s,
        "鵼",
        "鳥の左の空は上に縦画、下に八",
        s.part("鵼", 46304, keep=(0, 1, 2, 3, 5, 6, 7, 8)),
        ink(s.part("空", 62490, 34, 334, 475, 831, variant=1, keep=(0, 2, 3)), 8, 1),
        variation=2,
    )
    yield finish(
        s,
        "𢽦",
        "左の空は上に縦画、下に八。右は支の上が卜の形",
        s.part("㲁", 4791, keep=(6,)),
        ink(s.part("空", 62490, 36, 354, 501, 832, variant=1, keep=(0, 2, 3)), 8, 0),
        s.part("㪃", 4248, 442, -78, 968, 839, keep=(0, 1)),
    )
    yield finish(
        s,
        "𦁈",
        "糸偏の下は小。右の空は上に縦画、下に儿",
        s.part("紡", 30748, 39, -77, 369, 838, keep=(0, 1, 3, 4)),
        ink(s.part("空", 29278, 391, -35, 966, 838), 5, 0),
    )
    yield finish(
        s,
        "𧚬",
        "衣偏の頭は縦画。空は上に縦画、下に八",
        s.part("衫", 36660, 35, -78, 378, 837, keep=(3,)),
        ink(s.part("空", 62490, 388, -24, 962, 842, variant=1), 6, 0),
    )
    for ch, cid, keep, left in (("俁", 10153, (0,), 274), ("娛", 14598, (3, 4), 333)):
        a, b, p = s.glyph("誤", 62704, 1)[6:9]
        unit = [start(613, 401), *p[1:30], line(613, 401), p[-1]]
        counter = [
            start(677, 401),
            *p[30:33],
            ("curveTo", ((676, 280), (676, 347), (677, 401))),
            p[-1],
        ]
        yield finish(
            s,
            ch,
            "右は吳。口の左に縦画があり、折れの内に縦画を足す",
            s.part(ch, cid, keep=keep),
            fit([a, b, unit, counter], left, -77, 970, 819),
        )
