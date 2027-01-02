"""The two short strokes in the inner part of 前, 剪 and 煎."""

from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    note = "前の月の中に二点を置く"
    for c, cid, keep, box in (
        ("㡐", 3656, (0, 1, 2, 6, 7), (415, -73, 699, 584)),
        ("㷙", 5165, (0, 1, 2, 3, 7, 8), (394, -74, 689, 583)),
    ):
        yield finish(
            s,
            c,
            note,
            s.part(c, cid, keep=keep),
            s.part("揃", 19198, *box, keep=(0, 1, 6)),
        )
    yield finish(
        s,
        "㨵",
        "右は剪。" + note,
        s.part("㨵", 4161, keep=(0, 1, 2, 6, 7, 8)),
        s.part("彅", 17298, 383, 253, 683, 658, keep=(0, 1, 4)),
    )
    yield finish(
        s,
        "𢶕",
        "右は煎。" + note,
        s.part("𢶕", 60070, keep=(0, 1, 2, 3, 4, 5, 6, 10, 11)),
        s.part("煎", 25147, 373, 145, 667, 616, keep=(2, 3, 9)),
    )
