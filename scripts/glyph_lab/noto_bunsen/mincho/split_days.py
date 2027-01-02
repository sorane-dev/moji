"""Match 日, the two short bars in 冃, and 羽 independently in 𦐇 and 最."""

from .alternates import curve, line, remap
from .boats import boat
from .brine import panel
from .registered_forms import finish
from .shimesu import radical
from .singles import Drawing, ink


def cover(s, *box):
    return s.part("溻", 23915, *box, keep=(3, 4, 8))


def salt_radical(s):
    salt = panel(s, 41, -75, 414, 836)
    salt[:4] = ink(salt[:4], 4, 5)
    salt[1] = remap(salt[1], lambda x, y: (x + 10, y))
    salt[5] = ink([salt[5]], 5, 3)[0]
    return salt


def draw(original):
    s = Drawing(original)
    for c, cid, keep, x in (
        ("䑽", 6984, (2, 3, 9, 10), 411),
        ("䪚", 8664, (2, 8, 9, 10, 11), 425),
        ("禢", 0, (), 368),
    ):
        normal = c == "䪚"
        top = (
            s.part(c, cid, keep=(5, 6, 7))
            if normal
            else cover(s, x + 47, 494, 916, 822)
        )
        left = (
            boat(s, 403)
            if c == "䑽"
            else s.part(c, cid, keep=keep)
            if cid
            else radical(s, 360)
        )
        yield finish(
            s,
            c,
            ("日" if normal else "冃の内側に短い横画を二本")
            + "、下の羽は左右とも二つの払い",
            left,
            top,
            s.part("羽", 58823, x, -78, 962, 453, variant=0),
        )
    right = s.glyph("㵊", 5000)[7]
    right = [
        right[0],
        curve((690, 48), (659, 8), (615, -36)),
        line(625, -48),
        *right[3:12],
        line(578, 370),
        line(578, 341),
        *right[14:],
    ]
    yield finish(
        s,
        "㵊",
        "最の上は冃。内側の横画を両端から離す",
        s.part("㵊", 5000, keep=(0, 1, 2, 3, 8, 9, 10, 11)),
        right,
        cover(s, 391, 524, 885, 835),
    )
    yield finish(
        s,
        "䴝",
        "最の上は冃。内側の横画を両端から離す",
        salt_radical(s),
        s.part("䴝", 9343, keep=(8, 9, 10, 11, 12)),
        cover(s, 505, 526, 911, 833),
    )
