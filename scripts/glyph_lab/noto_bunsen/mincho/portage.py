"""The slanted transverse and upright of 般, including compact 盤."""

from .alternates import line, shift
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def compact(s, b, t):
    p = s.part("搫", 19384, keep=range(7))
    p[4] = fit(p[4:5], 510, 609, 948, 827)[0]
    p[5][10] = line(836, 580)
    p[5][11] = line(814, 563)
    p[5][12] = line(512, 563)
    p[5][13] = line(521, 536)
    p[0] = fit(p[:1], 259, 418, 342, 529)[0]
    p[1] = fit(p[1:2], 242, 591, 377, 694)[0]
    return ink(fit(p, 41, b, 966, t), 2, 3 if t - b < 485 else 1)


def platter(s, x):
    p = ink(s.part("盤", 27727, x, -55, 971, 839), 5, 0)
    p[6] = fit(p[6:7], x + 358, 538, 955, 818)[0]
    p[10][4:6] = shift(p[10][4:6], 7, 1)
    p[10][13] = line(870, 534)
    p[8][22:24] = shift(p[8][22:24], -14, -3)
    return p


def narrow(s, x):
    p = ink(s.part("搬", 19387, x, -78, 972, 838, keep=(0, 1, 3, 4, 5, 6, 7)), 2, 0)
    p[4] = shift(p[4], 9, 3)
    return p


def horizontal(s, t):
    p = ink(s.part("般", 33284, 45, -78, 965, t), 1, 4)
    p[4] = shift(p[4], 14, 18)
    p[6][21:23] = shift(p[6][21:23], -14, 1)
    p[2][0:2] = shift(p[2][:2], 34, 0)
    p[2][4:6] = shift(p[2][4:6], 13, 0)
    return p


def draw(original):
    s = Drawing(original)
    t = "般の舟は右上がりの横画の下に縦画"
    for c, src, cid, keep, box, x in (
        ("䃑", "䃑", 5981, (2, 3), (31, -37, 346, 797), 310),
        ("𤠍", "獙", 26127, (5,), (30, -75, 304, 832), 306),
        ("𨃟", "蹦", 39484, (7, 8), (37, -28, 354, 804), 350),
    ):
        yield finish(s, c, t, s.part(src, cid, *box, keep=keep), narrow(s, x))
    for c, src, cid, keep, box, x in (
        ("䃲", "䃲", 6014, (2, 3), (26, -37, 326, 799), 309),
        ("𡂑", "啢", 12459, (0, 1), (60, 89, 292, 737), 295),
    ):
        yield finish(
            s, c, t + "。下は皿", s.part(src, cid, *box, keep=keep), platter(s, x)
        )
    yield finish(
        s,
        "䈲",
        "竹冠。" + t,
        s.part("笈", 29604, 27, 571, 968, 839, keep=(3, 4)),
        horizontal(s, 551),
    )
    yield finish(
        s,
        "蒰",
        "草冠は二つの十。" + t,
        *paired(s, 42, 956, 625, 839),
        horizontal(s, 586),
    )
    yield finish(
        s,
        "䰉",
        "髟の下に般。" + t,
        s.part("䰀", 9045, 43, 500, 954, 849, keep=(0, 1, 2, 5)),
        compact(s, -79, 483),
    )
    yield finish(
        s,
        "䰔",
        "髟の下に盤。" + t,
        s.part("䰀", 9045, 44, 533, 951, 846, keep=(0, 1, 2, 5)),
        compact(s, 146, 510),
        ink(s.part("籃", 30259, 38, -53, 959, 128, keep=(5, 6, 7, 8)), 1, 3),
    )
    yield finish(
        s,
        "鎜",
        t + "。下に金",
        compact(s, 394, 838),
        ink(s.part("鎏", 41973, 34, -59, 966, 375, keep=(0, 7, 8)), 2, 1),
    )
    yield finish(
        s,
        "𪄀",
        t + "。下に鳥",
        compact(s, 409, 840),
        s.part("鳸", 46102, 69, -82, 949, 388, keep=range(6)),
    )
    # Join both parts of the shaft to the middle bar inside the existing outline.
    p = s.part("瘢", 27384, keep=range(2, 9))
    stem = s.glyph("瘢", 27384)[1]
    p[1][21:23] = shift(p[1][21:23], -10, 2)
    p[1][12:12] = [line(406, 301), *stem[1:4], line(452, 312)]
    p[2][4:4] = [
        line(452, 351),
        line(452, 458),
        *shift(stem[5:6], 0, 218),
        line(406, 488),
        line(406, 345),
    ]
    yield finish(s, "瘢", "舟の中央の縦画は右上がりの横画を貫く", p, variation=2)
