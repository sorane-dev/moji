"""Distinguish 冃, with two free strokes, from 日 above the net of 曼."""

from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    for ch, cid, i, box in (
        ("㿸", 5754, 6, (485, 526, 902, 829)),
        ("䊡", 6472, 8, (467, 526, 899, 829)),
        ("䜱", 7752, 8, (485, 526, 902, 829)),
        ("䝢", 7803, 9, (472, 526, 896, 829)),
        ("䟂", 7901, 5, (480, 558, 917, 832)),
        ("䡬", 8078, 11, (485, 526, 902, 829)),
    ):
        a = list(s.glyph(ch, cid))
        a[i : i + 3] = s.part("㒽", 2647, *box, keep=(0, 1, 3))
        yield finish(s, ch, "曼の頭は冃。中の二本の横画を両端とも離す", a)

    yield finish(
        s,
        "𠼦",
        "曼の頭は日。横画の両端を縦画につなぐ",
        s.glyph("𠼦", 59653)[3:],
        s.part("㿸", 5754, 431, 533, 894, 829, keep=(6, 7, 8)),
    )
    yield finish(
        s,
        "𠕣",
        "冃の下に臽。右払いを鉤に",
        s.part("㒽", 2647, 145, 498, 893, 833, keep=(0, 1, 3)),
        s.part("臽", 33187, 47, -77, 885, 494),
    )
