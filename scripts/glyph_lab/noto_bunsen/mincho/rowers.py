"""The left sweep and right dot above 眷 and related components."""

from .alternates import shift
from .boats import boat
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def top(s, x, b):
    a = s.part("桊", 21144, x, b, 974, 838, keep=(0, 1, 3, 4))
    a = ink(a, 7, 0)
    a[0] = shift(a[0], 19, 18)
    a[1] = shift(a[1], -14, 27)
    return a


def draw(original):
    s = Drawing(original)
    t = "舟偏の横画の下は縦画。右上の二画は左が払い、右が点"
    for c, src, cid, keep, r, x, w in (
        ("䒅", "眷", 27851, None, 377, 382, 7),
        ("𠢧", "劵", 11415, None, 362, 389, 7),
        ("𣽨", "漛", 24102, (3, 4, 5, 6, 7), 358, 370, 3),
    ):
        rhs = ink(s.part(src, cid, x, -78, 973, 839, keep=keep), w, 0)
        if c == "䒅":
            raw = s.part(src, cid, x, -78, 973, 839)
            rhs[5][14:16] = [rhs[5][15]]
            rhs[0] = shift(rhs[0], -10, 17)
            rhs[2:5] = ink(raw[2:5], 4, 0)
        elif c == "𠢧":
            rhs[1] = shift(rhs[1], 0, 14)
            rhs[2][0:2] = shift(rhs[2][:2], 7, 0)
        elif c == "𣽨":
            rhs[2][21:23] = shift(rhs[2][21:23], -8, -5)
        yield finish(s, c, t, boat(s, r), rhs)
    wood = s.part("桊", 21144, 417, -78, 943, 372, keep=(2,))[0]
    del wood[12]
    yield finish(
        s, "𣚗", t + "。下に木", boat(s, 367), top(s, 389, 215), ink([wood], 8, 0)
    )

    fish = s.part(
        "䲍", 9195, 389, -77, 954, 435, keep=(3, 4, 5, 6, 10, 11, 12, 13, 14, 15)
    )
    yield finish(
        s,
        "䲍",
        t + "。下に魚",
        boat(s, 357),
        top(s, 385, 280),
        [shift(p, 0, -9) for p in fish[:4]],
        fish[4:],
    )
    yield finish(
        s,
        "𦩱",
        t + "。下に土",
        boat(s, 379),
        top(s, 394, 198),
        fit(s.part("堘", 13594, keep=(2,)), 393, -37, 964, 349),
    )
