"""舟 below or beside a second component. Keep 歬 distinct from 前."""

from .alternates import line, shift, start
from .boats import boat
from .fragments import fit
from .pits import knife
from .singles import Drawing, ink
from .yawns import halt


def left(s, x, b, r, t):
    return ink(s.part("搫", 19384, x, b, r, t, keep=(0, 1, 2, 3)), 3, 0)


def plain(s, x, b, r, t):
    return ink(s.part("貈", 38736, x, b, r, t, keep=(0, 1, 5, 6)), 3, 0)


def lower(s, x, b, r, t):
    return s.part("歬", 22587, x, b, r, t, keep=(0, 1, 2, 3))


def draw(original):
    s = Drawing(original)
    tag = "。舟の中は上が点で下が縦画"
    yield s.finish(
        "𠝣",
        "左は止と舟。舟の横画は右上がり。右に刂" + tag,
        ink(s.part("止", 22572, 46, 552, 604, 837), 9, 7),
        ink(s.part("舸", 33313, 37, -76, 604, 524, keep=(0, 1, 5, 6)), 0, 4),
        knife(s, 669, -77, 919, 833),
    )
    yield s.finish(
        "𡲟",
        "尸の下に彳と舟" + tag,
        s.part("㞏", 3448, 32, -78, 925, 828, keep=(3, 4)),
        s.part("㣪", 3814, 239, -75, 457, 553, keep=(3, 6)),
        plain(s, 453, -77, 969, 571),
    )
    inner, tail = ink(s.part("夊", 14000, 305, -77, 968, 295), 3, 4)
    tail[:8] = [start(427, 223), line(410, 211)]
    yield s.finish(
        "𢔃",
        "彳の右は舟の下に夂" + tag,
        s.part("㣪", 3814, 35, -78, 314, 838, keep=(3, 6)),
        ink(lower(s, 342, 282, 969, 842), 6, 0),
        inner,
        tail,
    )
    yield s.finish(
        "𢛢",
        "心偏の右は上下の横画の間に舟" + tag,
        ink(s.part("怵", 17692, 36, -79, 193, 841, keep=(0, 1)), 8, 2),
        s.part("怵", 17692, 214, 503, 317, 686, keep=(2,)),
        s.cross(312, 925, 736, 0.81),
        s.cross(269, 970, -8, 0.91),
        plain(s, 352, 61, 902, 688),
    )
    yield s.finish(
        "𣆔",
        "日偏の右に舟" + tag,
        s.part("㫑", 4328, 62, 39, 369, 778, keep=(0, 1, 2)),
        plain(s, 389, -79, 972, 839),
    )
    salt = s.part("滷", 24029, keep=range(3, 10))
    salt[:4] = ink(salt[:4], 9, 0)
    salt[1] = shift(salt[1], 6, 0)
    salt[2] = shift(salt[2], 8, 0)
    salt[3] = shift(salt[3], 15, -5)
    yield s.finish(
        "𤃯",
        "左は滷。右の舟の横画は水平" + tag,
        ink(s.part("滷", 24029, 33, -76, 187, 808, keep=(0, 1, 2)), 6, 0),
        fit(salt, 201, -76, 609, 838),
        ink(s.part("貈", 38736, 628, -77, 969, 839, keep=(0, 1, 5, 6)), 5, 0),
    )
    yield s.finish(
        "𥥳",
        "穴冠の上は縦画。下に舟" + tag,
        s.part("窗", 29356, 57, 467, 950, 841, keep=(3,)),
        lower(s, 41, -78, 963, 482),
    )
    yield s.finish(
        "𦪈",
        "敖の下に舟" + tag,
        s.part("贅", 38933, 37, 425, 970, 839, keep=(2, 3)),
        lower(s, 52, -76, 963, 412),
    )
    yield s.finish(
        "𦪿",
        "龍の頭は縦画。その下に舟" + tag,
        s.part("寵", 15665, 39, 373, 967, 840, keep=range(5)),
        lower(s, 54, -76, 956, 353),
    )
    yield s.finish(
        "𧡬",
        "左の舟は右上がり。中央に三本の左払い、右に見" + tag,
        boat(s, 382),
        s.part("㣍", 3785, 352, -18, 608, 807, keep=(0, 1, 2)),
        s.part("䚉", 7576, 512, -74, 968, 814, keep=(0, 1, 2, 3)),
    )
    yield s.finish(
        "𧧔",
        "言偏の最上部は横画" + tag,
        s.part("訑", 37535, keep=range(6)),
        plain(s, 405, -78, 970, 837),
    )
    compressed = ink(s.part("歬", 22587, 42, -76, 958, 503), 0, 4)
    compressed[0] = fit(compressed[0:1], 393, 162, 565, 229)[0]
    compressed[4] = shift(compressed[4], 0, 21)
    yield s.finish(
        "𩮣",
        "髟の下に歬" + tag,
        s.part("髾", 45268, 43, 539, 950, 839, keep=(0, 1, 2, 4, 5)),
        compressed,
    )
    yield s.finish(
        "𣦃",
        "止の下に舟と刀。舟の横画は右上がり" + tag,
        *halt(s, 55, 630, 950, 838),
        ink(s.part("舸", 33313, 47, -78, 486, 607, keep=(0, 1, 5, 6)), 1, 2),
        s.part("舠", 33256, 452, -77, 963, 563, keep=(2,)),
    )
    yield s.finish(
        "𤎴",
        "止の下に舟と刀、その下にれんが。舟の横画は右上がり" + tag,
        *halt(s, 55, 661, 947, 838),
        left(s, 47, 149, 483, 630),
        ink(s.part("舠", 33256, 496, 153, 952, 605, keep=(2,)), 2, 4),
        s.part("焦", 25069, 36, -79, 952, 122, keep=(0, 1, 2, 3)),
    )
    yield s.finish(
        "𥳭",
        "竹冠の下に止、その下に舟と刀。舟の横画は右上がり" + tag,
        s.part("䈿", 6367, 36, 616, 961, 838, keep=(8, 9)),
        ink(s.part("歲", 22598, 52, 449, 932, 599, keep=(3,)), 0, 6),
        left(s, 42, -75, 495, 417),
        ink(s.part("舠", 33256, 477, -77, 940, 381, keep=(2,)), 2, 4),
    )
    yield s.finish(
        "𥴣",
        "竹冠の下に艂。舟の横画は右上がり" + tag,
        s.part("䈿", 6367, 35, 584, 963, 838, keep=(8, 9)),
        ink(s.part("舸", 33313, 37, -79, 424, 574, keep=(0, 1, 5, 6)), 1, 3),
        ink(s.part("艂", 33337, 427, -78, 958, 561, keep=(2, 3, 4)), 3, 4),
    )
