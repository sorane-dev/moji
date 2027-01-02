"""Doubled 隹 and narrow singletons, with the short stroke falling left."""

from .alternates import END, curve, line, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def narrow(s, x, b, r, t):
    return s.part("難", 43266, x, b, r, t, keep=(4, 5, 6, 7))


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㘜",
        "左右の隹の頭は左払い、中央の言の頭は横画",
        s.part("㘜", 3026, keep=(3, 4)),
        s.part("雙", 43242, 32, 297, 379, 839, keep=(0, 1, 2, 3)),
        s.part("雙", 43242, 624, 297, 968, 839, keep=(4, 5, 6, 7)),
        s.part("䜌", 7711, 389, 317, 617, 832, keep=(4, 5, 6, 7, 12, 13)),
    )
    yield finish(
        s,
        "㰙",
        "難の短い画は左払い",
        s.part("㰙", 4684, keep=(0, 1, 2, 3, 4)),
        narrow(s, 643, -78, 970, 829),
    )
    note = "雙の左右の隹の短い画をともに左払いに"
    for ch, c, num, p, x, y, r, t, a in (
        ("䝄", "豉", 38632, (0, 1, 2, 3, 4), 30, -51, 344, 806, 346),
        ("𡾼", "巉", 16609, (1,), 60, 11, 295, 811, 286),
        ("𢥠", "怑", 17638, (2, 3, 4), 32, -78, 321, 838, 304),
        ("𧕟", "蟯", 36429, (4, 5, 6), 30, -26, 368, 837, 343),
        ("𨇯", "躜", 39589, (2, 3), 34, -61, 328, 811, 306),
        ("𩽧", "䲉", 9191, (0, 1, 2, 3, 6, 7, 8, 9, 10, 11), 20, -80, 364, 836, 361),
        ("𪫄", "彇", 17303, (0,), 44, -78, 302, 820, 288),
    ):
        yield finish(
            s,
            ch,
            note,
            s.part(c, num, x, y, r, t, keep=p),
            s.part("雙", 43242, a, -78, 974, 839),
        )
    right = s.part("䙕", 7520, 416, -71, 969, 833, keep=(1, 3, 4, 5, 6))
    right[4] = fit([right[4]], 555, -71, 945, 446)[0]
    right[0] = fit([right[0]], 440, 547, 618, 828)[0]
    yield finish(
        s,
        "𩀨",
        "左の隹の短い画は左払い。右は從の旁",
        narrow(s, 23, -78, 469, 839),
        right,
    )
    a, b = s.part("此", 22574, 30, -51, 536, 831)
    side = [
        *b[:3],
        curve((151, 20), (256, 87), (340, 130)),
        *a[5:-1],
        line(496, 632),
        *a[1:5],
        line(340, 506),
        line(329, 506),
        *b[9:],
    ]
    space = [start(238, 478), line(340, 478), line(340, 155), line(238, 104), END]
    yield finish(
        s,
        "雌",
        "此の右の下は曲げてはねる。隹の短い画は左払い",
        side,
        space,
        narrow(s, 521, -78, 972, 839),
        variation=1,
    )
    yield finish(
        s,
        "㮅",
        "木の下の隹の短い画は左払い",
        ink(s.part("木", 20718, 38, 455, 965, 838), 2, 4),
        s.part("隻", 43180, 55, -81, 943, 452, keep=(2, 3, 4, 5)),
    )
