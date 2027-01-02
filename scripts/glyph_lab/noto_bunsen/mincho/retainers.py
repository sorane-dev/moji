"""Separate the short vertical in 𦣝 without changing the figures with 臣."""

from .alternates import END, curve, line, remap, start
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)

    def narrow(x, y, r, t):
        bar, inner, frame = s.part("巸", 16691, x, y, r, t, keep=(0, 1, 2))
        return [remap(bar, lambda a, b: (a - 7, b)), inner, frame]

    p = s.glyph("㜯", 3343)
    yield finish(
        s,
        "㜯",
        "女偏と煕。巳の左の縦画を二横から離す",
        p[:4],
        fit([p[5], p[10]], 24, -71, 344, 844),
        p[8:10],
        narrow(366, 188, 673, 804),
    )

    p = s.glyph("㺇", 5354)
    dog = [*p[1][:21], curve((342, 766), (346, 773), (352, 781)), *p[1][57:]]
    right = [
        start(641, 511),
        line(718, 511),
        curve((713, 258), (697, 85), (565, -70)),
        line(582, -85),
        *p[1][29:45],
        END,
    ]
    yield finish(
        s,
        "㺇",
        "犭と犬の間に𦣝。短い縦画を離す",
        fit([dog], 21, -76, 320, 827),
        p[0],
        right,
        narrow(341, -34, 622, 794),
    )

    for ch, cid, others, box in (
        ("㺿", 5412, (1,), (406, -71, 970, 818)),
        ("䱌", 9125, (*range(4), *range(6, 12)), (469, -65, 975, 813)),
        ("洍", 23240, (0, 1, 2), (350, -74, 967, 813)),
    ):
        yield finish(
            s,
            ch,
            "右は𦣝。中央の縦画を上下の横から離す",
            s.part(ch, cid, keep=others),
            s.part("弬", 17247, *box, keep=(0, 1, 2)),
        )

    yield finish(
        s,
        "䇫",
        "竹冠の下に𦣝。中央の短い縦画を離す",
        s.part("䇫", 6277, keep=(3, 4)),
        s.part("𦣝", 60845, 130, -73, 941, 542),
    )
    roof = s.glyph("宧", 15498)[3]
    yield finish(
        s,
        "宧",
        "宀の頭を縦画にし、下は𦣝。中央の短い縦画を離す",
        roof[:13] + roof[17:],
        s.upright(474, 698, 840),
        s.part("𦣝", 60845, 145, -74, 919, 545),
    )
    yield finish(
        s,
        "茝",
        "草冠の左右を分け、下は𦣝。中央の短い縦画を離す",
        *paired(s, 54, 955, 614, 835),
        s.part("𦣝", 60845, 115, -72, 943, 595),
        variation=2,
    )

    yield finish(
        s,
        "𩠯",
        "首の右に姫。臣の左の縦画まで内側の二横を通す",
        s.part("䭭", 8887, 33, -70, 363, 827, keep=(2, 7, 8, 9, 10)),
        s.part("姫", 14479, 380, -77, 965, 818),
    )
