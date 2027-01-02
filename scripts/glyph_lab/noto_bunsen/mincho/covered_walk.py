"""Two upper dots of 辶 beneath a roof. Keep the single-dot siblings."""

from .alternates import curve, line
from .fragments import fit
from .paired_dots import walk
from .registered_forms import finish
from .sickness import sick
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, cid, indices, word in (
        ("㾼", 5686, (3, 4, 5), "退"),
        ("㾽", 5687, (4, 5, 6), "追"),
    ):
        yield finish(
            s,
            ch,
            f"やまいだれの頭は縦画。内側は二点のしんにょうの{word}",
            sick(s),
            ink(walk(s, 287, -75, 972, 617), 4, 2),
            s.part(ch, cid, 503, 37, 943, 631, keep=indices),
        )
    for ch in "䔎䕖":
        if ch == "䔎":
            under = ink(s.part("速", 62786, 43, -73, 955, 649, variant=1), 0, 3)
        else:
            under = [
                *ink(walk(s, 36, -73, 967, 649), 0, 3),
                *ink(s.part("䕖", 7245, 312, 34, 955, 652, keep=(1, 2, 4)), 1, 3),
            ]
        yield finish(
            s,
            ch,
            "草冠は二つの十。下のしんにょうは二点",
            s.part("𦾾", 60969, 42, 674, 475, 838, keep=(3,)),
            s.part("𦾾", 60969, 520, 674, 955, 838, keep=(3,)),
            under,
        )
    yield finish(
        s,
        "簻",
        "竹冠。下は二点のしんにょうの過。冎の内部の小さい空間は右側",
        s.part("笆", 29600, 43, 596, 957, 838, keep=(3, 4)),
        ink(s.part("過", 62801, 45, -72, 958, 577, variant=1), 2, 5),
        variation=1,
    )
    yield finish(
        s,
        "𮄜",
        "穴冠の頭は縦画、下は儿。遂のしんにょうは一点",
        ink(s.part("窺", 29438, 54, 508, 946, 834, keep=(5,)), 0, 2),
        ink(s.part("遂", 40424, 33, -74, 965, 493), 0, 4),
    )
    p = s.glyph("𦾾", 60969)[2]
    body = (
        p[:19]
        + [line(602, 693)]
        + p[35:61]
        + [
            line(408, 26),
            line(421, 26),
            curve((443, 26), (467, 38), (467, 45)),
            line(467, 71),
        ]
        + p[65:]
    )
    yield finish(
        s,
        "𦾾",
        "草冠は二つの十。夕の中は二点。しんにょうは二点",
        s.part("𦾾", 60969, 42, 688, 473, 838, keep=(3,)),
        s.part("𦾾", 60969, 523, 688, 952, 838, keep=(3,)),
        ink(walk(s, 49, -73, 959, 640), 0, 3),
        ink(fit([body], 335, 34, 945, 663), 1, 4),
    )
