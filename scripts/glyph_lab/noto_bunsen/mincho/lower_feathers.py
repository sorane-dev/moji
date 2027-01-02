"""Choose 公 and 合 separately from the two pairs of sweeps in 羽."""

from .alternates import remap
from .registered_forms import finish
from .singles import Drawing, ink


def pair(s, x, y, r, t):
    if t - y > r - x:
        return s.part("翊", 31991, x, y, r, t, keep=(1, 2))
    if t - y <= 510:
        sweep = s.part("翕", 32017, x, y, r, t, keep=(4, 5))
        for p in sweep:
            p[11:14] = remap(p[11:14], lambda a, b: (a + 10, b))
        sweep[1] = remap(sweep[1], lambda a, b: (a + 16, b))
        return ink(sweep, 3, 2)
    return s.part("羽", 58823, x, y, r, t, variant=0)


def draw(original):
    s = Drawing(original)
    for c, cid, keep, x in (
        ("㒆", 2587, (2, 3, 5, 7, 8), 264),
        ("㩉", 4181, (2, 4, 6, 7), 290),
        ("㬛", 4409, (2, 3, 4, 5, 7, 9, 10), 336),
        ("㯓", 4608, (2, 4, 6, 7), 304),
        ("䁯", 5879, (2, 4, 6, 7, 8, 9), 357),
    ):
        body = s.part(c, cid, keep=keep)
        body[0] = remap(body[0], lambda u, v: (u + 13 if u < 550 else u, v))
        if c in "㬛㒆":
            j = 4 if c == "㬛" else 2
            body[j] = remap(body[j], lambda u, v: (u + 17 if u <= 340 else u, v))
        yield finish(
            s,
            c,
            "右は翕。合の下の羽は左右とも二本の左払い",
            body,
            pair(s, x, -77, 944, 347),
        )
    yield finish(
        s,
        "㪧",
        "左は翕。合の下の羽は左右とも二本の左払い",
        s.part("㪧", 4284, 218, 618, 460, 694, keep=(2,)),
        s.part("㪧", 4284, keep=(5, 6, 7, 8, 9)),
        pair(s, 34, -72, 510, 349),
    )
    for c, cid, keep, x in (
        ("㨣", 4143, (2, 3, 4, 7), 311),
        ("㮬", 4565, (2, 3, 4, 7), 350),
        ("㺋", 5358, (2, 3, 4, 7), 337),
        ("䐥", 6888, (2, 3, 4, 7, 8, 9), 369),
        ("䩺", 8631, (2, 3, 4, 7, 8, 9, 10), 435),
        ("䱵", 9168, (2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 16), 453),
    ):
        body = s.part(c, cid, keep=keep)
        if c in "㨣㮬":
            body[0] = remap(body[0], lambda u, v: (u + 19 if u <= 386 else u, v))
        yield finish(
            s,
            c,
            "右は翁。公の下の羽は左右とも二本の左払い",
            body,
            pair(s, x, -76, 944, 381),
        )
    yield finish(
        s,
        "𧛹",
        "衣偏の頭を縦画にする。翁の羽は左右とも二本の左払い",
        s.part("衽", 36697, 30, -77, 408, 836, keep=(1,)),
        s.part("㺋", 5358, 399, 389, 974, 831, keep=(2, 3, 4)),
        pair(s, 398, -78, 941, 380),
    )
