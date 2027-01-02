"""Left side of 廴 next to smaller components."""

from .alternates import line, remap
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink
from .step_fork import cut
from .stretched_steps import PLAIN


def draw(original):
    s = Drawing(original)
    for ch, cid, ring, j in [
        ("埏", 13473, 1, 0),
        ("挻", 18984, 1, 0),
        ("旔", 20158, 1, 27),
        ("梴", 21316, 1, 0),
        ("涎", 23415, 4, 8),
    ]:
        paths = s.glyph(ch, cid)
        paths[ring] = cut(paths[ring], j)
        yield finish(s, ch, PLAIN, paths, variation=1 if ch == "涎" else None)
    paths = s.glyph("鞬", 43684)
    # The branch joins 革 on the left. Removing it opens a counter.
    counter = paths.pop(4)
    paths[0] = paths[0][:61] + counter[5:13] + [line(430, 343)] + paths[0][65:]
    yield finish(s, "鞬", PLAIN, paths)
    v = s.glyph("楗", 21599)
    yield finish(
        s,
        "𠸻",
        "口偏に建。" + PLAIN,
        s.part("囆", 13085, 48, 41, 299, 747, keep=(9, 10)),
        fit([cut(v[0], 27), v[1], v[2]], 287, -78, 970, 830),
    )
    yield finish(
        s,
        "𨁆",
        "足偏に延。" + PLAIN,
        s.part("躜", 39589, 20, -52, 358, 808, keep=(2, 3)),
        fit([cut(s.glyph("綖", 30973)[2], 45)], 335, -74, 969, 829),
    )
    yield finish(
        s,
        "𧍚",
        "虫偏に廻。" + PLAIN,
        s.part("蟈", 36362, 45, -42, 421, 835, keep=(2, 3, 4)),
        ink(s.part("廻", 17152, 363, -71, 962, 812), 8, 0),
    )
    yield finish(
        s,
        "唌",
        "口偏に延。延の中の縦画を下端で右に曲げる。" + PLAIN,
        ink(s.part("口", 11898, 57, 171, 259, 732), 16, 4),
        fit([cut(s.glyph("綖", 30973)[2], 45)], 276, -76, 972, 822),
        variation=1,
    )
    yield finish(
        s,
        "𥴤",
        "竹冠に腱。" + PLAIN,
        s.part("篥", 30053, 35, 606, 957, 837, keep=(6, 7)),
        ink(s.part("腱", 32874, 36, -76, 967, 588), 0, 4),
    )
    paths = s.glyph("廼", 17154)
    paths[5] = cut(paths[5], 8)
    shade = s.part("魉", 45443, keep=(0, 4, 5, 6, 7, 8))
    shade[0] = remap(shade[0], lambda x, y: (x, 94 if y == 140 else y))
    yield finish(
        s,
        "𩳹",
        "鬼の中は廼。" + PLAIN,
        shade,
        ink(fit(paths[:5], 623, 208, 954, 823), 2, 1),
        ink(fit(paths[5:], 439, 78, 916, 789), 6, 2),
    )
