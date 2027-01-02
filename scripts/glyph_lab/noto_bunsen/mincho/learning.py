"""Forms of 習, 翬 and 翼 with double sweeps; preserve adjoining components."""

from .alternates import END, remap, start
from .boats import boat
from .fragments import fit
from .lintels import thread
from .lower_feathers import pair
from .registered_forms import finish
from .singles import Drawing, ink


def upper(s, x, b, r, t, *, narrow=False):
    # The lowermost sweep of each wing sits just clear of the stem in 習.
    a, both, *_ = s.glyph("翟", 32035)
    out = []
    for p, l, h in ((a, x, (x + r) // 2 - 8), (both, (x + r) // 2 + 8, r)):
        (tip,) = fit(
            [[*p[:4], END]],
            l,
            b,
            h - (104 if h - l < 290 else 114),
            b + round((t - b) * 0.59),
        )
        (edge,) = fit([[start(*p[5][1][0]), *p[6:21], END]], l + 5, b + 11, h, t)
        edge[2:5] = remap(edge[2:5], lambda u, v: (u + 3, v))
        if narrow:
            # In 㦻 leave a channel of white between the two sweeps.
            (tip,) = fit([tip], l, b, h - 100, b + 158)
            edge[10:15] = remap(
                edge[10:15],
                lambda u, v, l=l: (
                    u - (9 if u > l + 69 else 0),
                    v + round((t - 74 - v) * 0.18),
                ),
            )
            edge[11:13] = remap(edge[11:13], lambda u, v: (u + 3, v - 9))
            tip[3:4] = remap(tip[3:4], lambda u, v: (u, v - 8))
        out.extend([ink([tip], 4, 2)[0], ink([edge], 1, 1)[0]])
    return out


def learn(s, x, y, r, t):
    seat = y + round((t - y) * 0.52)
    w = r - x
    return [
        *upper(s, x, seat, r, t),
        *ink(
            s.part(
                "習",
                62559,
                x + round(w * 0.15),
                y,
                r - round(w * 0.09),
                seat - 8,
                variant=1,
                keep=(2, 3, 4),
            ),
            5,
            0,
        ),
    ]


def draw(original):
    s = Drawing(original)
    for c, cid, keep, x in (
        ("㗩", 2968, (7, 8), 373),
        ("䐲", 6903, (4, 8, 9), 402),
        ("䒁", 6988, (2, 3, 9, 10), 425),
    ):
        yield finish(
            s,
            c,
            "右の習は羽の左右に二本ずつ左払い",
            boat(s, 413) if c == "䒁" else s.part(c, cid, keep=keep),
            learn(s, x, -79, 958, 820),
        )
    yield finish(
        s,
        "𤗨",
        "片の右は習。羽の左右とも二本の左払い",
        s.part("牔", 25708, 32, -78, 383, 834, keep=(2,)),
        learn(s, 406, -79, 956, 817),
    )
    yield finish(
        s,
        "䌌",
        "糸偏の下は小。習の羽は左右とも二本の左払い",
        thread(s, 383),
        learn(s, 389, -79, 964, 820),
    )
    yield finish(
        s,
        "㦻",
        "左に習。羽の左右とも二本の左払い",
        upper(s, 44, 385, 536, 796, narrow=True),
        ink(s.part("習", 62559, 102, -62, 470, 383, variant=1, keep=(2, 3, 4)), 4, 0),
        s.part("㦻", 4033, keep=(2, 6)),
    )
    yield finish(
        s,
        "㿇",
        "病垂の頭に縦画を立てる。習の羽は左右とも二本の左払い",
        s.part("㿇", 5698, keep=(3, 7)),
        s.upright(518, 710, 849),
        learn(s, 296, -74, 931, 656),
    )
    yield finish(
        s,
        "㩣",
        "手偏の右に翬。上の羽は左右とも二本の左払い",
        s.part("㩣", 4212, keep=(2,)),
        upper(s, 366, 527, 950, 820),
        s.part("翬", 32073, 322, -78, 966, 510, keep=(0, 1, 2, 3, 4)),
    )
    roof = s.glyph("㢞", 3736)[9]
    base = s.part(
        "翼", 62568, 187, -97, 974, 452, variant=2, keep=(0, 1, 4, 5, 6, 7, 8, 9, 10)
    )
    base[1] = remap(base[1], lambda u, v: (u, v - 12))
    yield finish(
        s,
        "㢞",
        "广の頭は縦画、下に翼。羽の左右とも二本の左払い",
        [*roof[:2], *roof[7:]],
        s.upright(497, 723, 848, 66),
        upper(s, 227, 460, 944, 679),
        ink(base, 2, 1),
    )
    yield s.finish(
        "𢢱",
        "左に二本の縦画。右に夂と左右二本ずつ払う羽。下に心",
        s.part("修", 10223, 37, 213, 314, 838, keep=(6,)),
        s.upright(297, 276, 698),
        s.part("修", 10223, 381, 550, 962, 841, keep=(4, 5)),
        pair(s, 390, 204, 948, 532),
        s.part("悠", 17860, 50, -71, 959, 181, keep=(1, 2, 3, 4)),
    )
