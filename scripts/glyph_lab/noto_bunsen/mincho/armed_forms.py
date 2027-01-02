"""Components of 戜 split at the three strokes below 口."""

from .blades import weapon
from .fragments import fit
from .palms import hand
from .post_forms import narrow, opening
from .registered_forms import finish
from .singles import Drawing, ink


def hands(s, x, r):
    outer, box, window = s.part("鐵", 42286, x, -76, r, 837, keep=(3, 4, 5))
    return [
        outer[:40] + outer[44:],
        box,
        window,
        *ink(s.part("或", 18544, 850, 681, 983, 813, keep=(1,)), 8, 5),
    ]


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𢧜",
        "戈の左上に十。口の下は壬の頭を左払いにし、下の横画は水平",
        *weapon(s, 548),
        s.cross(79, 500, 691, 0.69),
        s.upright(239, 561, 837, 63),
        opening(s, 131, 293, 507, 504),
        narrow(s, 57, 6, 533, 260, level=True),
    )
    yield finish(
        s,
        "𡙮",
        "大の下は戜。口の下は壬の上を左払い、下を右上がりにする",
        ink(s.part("㚝", 3162, 39, 577, 958, 841, keep=(0,)), 2, 2),
        ink(fit(weapon(s), 54, -78, 955, 615), 1, 2),
        opening(s, 111, 261, 465, 405),
        narrow(s, 65, -34, 515, 232),
    )
    yield finish(
        s,
        "𢶋",
        "扌の右側は十と口。王の頭は水平、下端を右上がりにする",
        hand(s, 303),
        s.part("鐵", 42286, 348, -27, 672, 340, keep=(2,)),
        hands(s, 346, 974),
    )
    yield finish(
        s,
        "驖",
        "馬偏。右下の王の頭は水平、下の横画も水平にする",
        ink(s.part("驖", 44947, 32, -76, 358, 825, keep=(1, 2, 3, 8, 9, 10, 11)), 2, 0),
        hands(s, 367, 970),
        narrow(s, 393, 44, 701, 321, False, True),
        variation=2,
    )
    yield finish(
        s,
        "鐵",
        "金偏。口の下は壬の頭を左払い、下の横画を水平にする",
        ink(s.part("鐒", 42225, 29, -57, 366, 830, keep=(4, 5, 10)), 4, 0),
        hands(s, 372, 978),
        narrow(s, 368, 33, 706, 319, True, True),
        variation=2,
    )
