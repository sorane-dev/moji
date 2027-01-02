"""Nested roads with a low cross, trees or rain."""

from .alternates import line, remap, shift
from .clouds import rain
from .leaves import leaf
from .registered_forms import finish
from .singles import Drawing, ink
from .streams import river
from .tides import two_dots


def draw(original):
    s = Drawing(original)
    for c, cid, which in [("𣜅", 40429, "遄"), ("𣜦", 62804, "道")]:
        road = s.part(
            which, cid, 36, 273, 968, 839, variant=(1 if which == "道" else None)
        )
        yield finish(
            s,
            c,
            "二点の" + which + "の下に木。しんにょうの底と木の横画を離す",
            ink(road, 0, 5),
            s.part("𦳑", 60912, 44, -79, 958, 244, keep=(0,)),
        )
    (brow,) = ink(s.part("羍", 31872, 471, 447, 974, 837, keep=(0,)), 10, 2)
    yield finish(
        s,
        "𣿔",
        "氵の右に二点のしんにょうと羍。羊の二画は横につける",
        ink(river(s, 245), 4, 0),
        ink(two_dots(s), 4, 0),
        brow[:8] + shift(brow[8:9], 0, -51) + brow[9:],
        ink(s.stroke("㇒", 741, 447, 803, 551), 16, 9),
        s.cross(513, 903, 426, 0.52),
        s.cross(528, 889, 307, 0.53),
        s.cross(487, 954, 186, 0.61),
        s.post(677, 43, 447, 63),
    )
    foot = s.part("弇", 17173, 45, -76, 971, 159, keep=(2,))[0]
    leg = foot[:3] + [line(321, 89)] + foot[5:9] + foot[23:]
    road = ink(s.part("逢", 40342, 46, 196, 959, 656), 1, 4)
    road[4] = remap(
        road[4], lambda x, y: (x, y - 16 if x > 720 and 400 <= y <= 480 else y)
    )
    yield finish(
        s,
        "𦿪",
        "分けた草冠と二点の逢。下の廾は横画を中央で分け、右の縦画を下まで通す",
        *leaf(s, 676),
        road,
        ink(leg, 3, 5),
        s.cross(52, 486, 59, 0.57),
        s.cross(513, 952, 59, 0.59),
        s.upright(641, -74, 161),
    )
    road = ink(s.part("造", 62787, 40, 227, 962, 838, variant=1), 0, 4)
    road[2] = remap(road[2], lambda x, y: (x, y + 13 if y < 570 else y))
    road[3] = remap(road[3], lambda x, y: (x, y - 11 if y > 475 else y))
    yield finish(
        s,
        "𨖰",
        "二点の造。牛の下端を口から離し、六の頭を縦に立てる",
        road,
        s.upright(468, 97, 193),
        s.cross(55, 950, 97),
        ink(s.part("六", 10916, 60, -72, 939, 62, keep=(0, 1)), 1, 12),
    )
    yield finish(
        s,
        "𨗒",
        "雨冠に二点のしんにょう。壬の上の一画は左へ払い、下の横画を長くする",
        rain(s, 469),
        ink(s.part("逢", 40342, 47, -73, 969, 451, keep=(0, 1, 5)), 1, 6),
        ink(s.part("朢", 20704, 304, 49, 952, 438, keep=(4,)), 8, 0),
    )
    yield finish(
        s,
        "𨗕",
        "二点のしんにょうに酋。酉の内側は左を払い、右を上に向けてはねる。下は廾",
        s.part("逢", 40342, 39, -77, 971, 815, keep=(0, 1, 5)),
        ink(s.part("酋", 40966, 280, 291, 977, 839), 5, 3),
        remap(
            ink(s.part("䢠", 8132, 262, 21, 947, 279, keep=(2,)), 2, 7)[0],
            lambda x, y: (x, y + 32 if x > 600 and y < 70 else y),
        ),
    )
