"""Distinguish the lengths of the middle and final bars in 壬."""

from .alternates import shift
from .registered_forms import finish
from .singles import Drawing, ink
from .stems import attach


def longer(s, x, b, r, t):
    return ink(s.part("珵", 26358, x, b, r, t, keep=(0,)), 2, 1)


def standing(s, x, b, r, t, base):
    legs = s.part("脘", 32685, x, b, r, base + 58, keep=(2,))
    paths = [
        *ink(legs, 4, 1),
        *ink(s.part("忎", 17533, x + 69, base - 3, r - 47, t, keep=(4,)), 7, 0),
    ]
    attach(paths, 0, 0, 1, 14, 16)
    return paths[0]


def draw(original):
    s = Drawing(original)
    for v, count in ((3, "一"), (4, "二")):
        walk = (
            s.part("辺", 40064, keep=(0, 2))
            if v == 3
            else s.part("逞", 40327, keep=(0, 1, 5))
        )
        yield finish(
            s,
            "逞",
            count + "点のしんにょう。呈の下は壬で、下の横画を長くする",
            walk,
            s.part("逞", 40327, 392, 493, 902, 826, keep=(2, 3)),
            longer(s, 311, 106, 962, 459),
            variation=v,
        )
    # Retain the Japanese 酉 and 口. Only change the relative lengths below.
    post, *rest = s.glyph("酲", 41044)
    post = (
        shift(post[:1], 0, -10)
        + post[1:5]
        + shift(post[5:7], 37, 0)
        + post[7:9]
        + shift(post[9:11], -20, 0)
        + shift(post[11:15], 18, 0)
        + post[15:17]
        + shift(post[17:21], -32, 0)
        + post[21:]
    )
    yield finish(
        s,
        "酲",
        "呈の下は壬。中の横画は短く、下の横画は長くする",
        post,
        *rest,
        variation=2,
    )
    yield finish(
        s,
        "𣗐",
        "木に郢。口の下は壬で、下の横画は水平で短い",
        ink(s.part("检", 21333, 26, -77, 344, 837, keep=(5,)), 4, 0),
        s.part("郢", 40768, 366, 438, 662, 810, keep=(0, 1)),
        s.part("郢", 40768, 707, -76, 976, 821, keep=(3,)),
        ink(s.part("壬", 13959, 335, -38, 673, 412), 11, 5),
    )
    yield finish(
        s,
        "𨲚",
        "長の偏に禾と壬。下の横画を長くする",
        s.part("镾", 42693, keep=(0,)),
        ink(s.part("䄵", 6087, 408, 402, 971, 834, keep=(2,)), 9, 1),
        longer(s, 429, -44, 963, 372),
    )
    yield finish(
        s,
        "𣱎",
        "氏の下に一。右は壬の下の横画を長くし、その下に儿",
        s.part("鴟", 46162, 32, 67, 478, 827, keep=(5, 6)),
        s.cross(67, 426, -39, 0.61),
        standing(s, 437, -76, 966, 839, 355),
    )
    yield finish(
        s,
        "𧧲",
        "言偏の頭は横画。右は壬の下の横画を長くし、その下に儿",
        s.part("訝", 37561, 37, -78, 410, 822, keep=(0, 1, 2, 3, 5, 6)),
        standing(s, 395, -79, 964, 833, 350),
    )
    yield finish(
        s,
        "𨱷",
        "長の偏に壬と儿。壬の下の横画を長くする",
        s.part("镾", 42693, keep=(0,)),
        standing(s, 433, -80, 972, 834, 350),
    )
