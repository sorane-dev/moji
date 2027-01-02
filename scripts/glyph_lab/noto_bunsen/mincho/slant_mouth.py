"""Selection of the upper, middle and lower strokes in forms of 呈."""

from .alternates import remap
from .court_cross import connected
from .leaves import leaf
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    right = s.part("珵", 26358, 360, -48, 971, 802, keep=(0, 1, 2))
    # The middle bar meets the right post of 示. The lower one also
    # needs to reach underneath that post after both parts are joined.
    right[0] = remap(
        right[0],
        lambda x, y: (
            x - 105
            if x < 450 and 125 < y < 195
            else x - 80
            if x < 450 and y < 0
            else x,
            y,
        ),
    )
    yield finish(
        s,
        "䄇",
        "左は示。呈の下は壬で、中の横画を示の右端の縦画につけ、下の横画を長くする",
        s.part("禑", 28851, 37, -77, 389, 822, keep=(0, 1, 2, 3)),
        right,
        variation=2,
    )
    yield finish(
        s,
        "䄇",
        "示偏の頭は縦画。右の呈の下は王",
        s.upright(184, 610, 839),
        s.part("䄇", 6039, keep=(1, 2, 3, 4)),
        variation=1,
    )
    yield finish(
        s,
        "䇸",
        "竹の下に呈。壬の頭は左払い、下の横画を長くする",
        s.part("䇸", 6292, keep=(1, 2, 3, 4)),
        s.part("朢", 20704, 53, -59, 952, 274, keep=(4,)),
    )
    yield finish(
        s,
        "荏",
        "草冠は中央を分けて十を二つ。壬の頭は左払い",
        *leaf(s, 636),
        s.part("荏", 33930, keep=(1, 2)),
        variation=2,
    )
    yield finish(
        s,
        "𦀚",
        "糸偏の下中央は縦画で、呈の下は壬",
        s.part("縞", 31265, 35, -78, 403, 839, keep=(0, 1, 8, 9)),
        ink(s.part("珵", 26358, 415, -42, 971, 805, keep=(0, 1, 2)), 3, 0),
    )
    yield finish(
        s,
        "𡪓",
        "宀の下に壬と貝。壬の頭は左払い",
        s.part("梥", 21288, keep=(4,)),
        ink(s.part("朢", 20704, 98, 394, 914, 632, keep=(4,)), 4, 3),
        ink(s.part("賀", 38825, 69, -83, 933, 366, keep=(0, 1, 5, 6, 7, 8)), 0, 4),
    )
    yield finish(
        s,
        "𢔉",
        "彳に一と巛。その下の壬の頭は左払い",
        s.part("徨", 17468, 32, -76, 349, 837, keep=(0, 1)),
        s.cross(328, 957, 729),
        ink(s.part("災", 24746, 364, 368, 897, 691, keep=(0, 1, 2)), 4, 4),
        ink(s.part("朢", 20704, 293, -55, 966, 362, keep=(4,)), 5, 1),
    )
    yield finish(
        s,
        "𥲠",
        "竹の下に望。亡の頭は縦画で、壬の頭は左払い",
        s.part("笋", 29612, 41, 607, 961, 838, keep=(3, 4)),
        ink(s.part("望", 20689, 44, 221, 935, 595, keep=(1, 2, 3, 4)), 1, 1),
        ink(s.part("朢", 20704, 57, -68, 941, 183, keep=(4,)), 1, 4),
    )
    base = s.part("郢", 40768, 223, 33, 548, 596, keep=(2,))
    low = [
        remap(p, lambda x, y: (x, y + (213 if y > 418 else 95 if y > 230 else 0)))
        for p in base
    ]
    yield finish(
        s,
        "𪀼",
        "亻の右は壬の上を左払い、下を右上がりにし、右には鳥を置く",
        ink(s.part("任", 9868, 34, -77, 230, 832, keep=(1,)), 5, 0),
        ink(low, 8, 0),
        ink(s.part("鳿", 46112, 538, -77, 967, 834, keep=(0, 1, 2, 3, 5, 6, 7)), 3, 0),
    )
    antlers = s.part("𪊶", 61508)
    antlers[4] = antlers[4][:19] + antlers[4][24:]
    connected(antlers, 7, 14, 10, 650, 480)
    yield finish(
        s,
        "𪊶",
        "鹿の頭は縦画。右は廷。壬の頭は左払い、中の横画は廴の折れとつなぐ",
        antlers,
        s.upright(238, 701, 837, 61),
    )
