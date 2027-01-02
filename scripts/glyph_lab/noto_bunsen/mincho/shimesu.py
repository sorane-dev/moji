"""Keep the two horizontals and two outer strokes in the 示 forms.

These are individual MJ shapes in the extension blocks. Never replace all
instances of 礻 by 示 or modify the other variants of the same character.
"""

from .alternates import END, line, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def radical(s, width, top=818):
    return s.part("禮", 28913, 32, -78, width, top, keep=(2, 3, 4, 15))


def cap(s, x, bottom, top):
    p = s.upright(x, bottom, top)
    return p[:3] + [line(x + 68, bottom)] + p[5:]


def draw(original):
    s = Drawing(original)
    for ch, cid, dot, body, width, left in (
        ("䃿", 6028, 0, 2, 357, 350),
        ("䄁", 6030, 0, 3, 374, 380),
        ("䄆", 6038, 0, 3, 382, 395),
        ("䄈", 6040, 2, 6, 386, 380),
        ("䄋", 6043, 0, 7, 344, 354),
        ("䄎", 6046, 0, 5, 356, 373),
        ("䄑", 6049, 0, 6, 372, 399),
        ("䄓", 6052, 0, 5, 368, 357),
        ("䄔", 6053, 0, 4, 362, 393),
        ("䄕", 6054, 0, 8, 350, 363),
        ("䄘", 6057, 4, 7, 357, 379),
        ("䄙", 6058, 4, 8, 334, 343),
        ("䄚", 6059, 0, 12, 342, 357),
        ("䄜", 6061, 2, 5, 360, 386),
        ("䄝", 6062, 0, 1, 317, 330),
        ("䄡", 6066, 4, 10, 316, 335),
        ("䄢", 6067, 3, 9, 330, 342),
        ("𥚃", 60662, 0, 1, 365, 374),
    ):
        paths = s.glyph(ch, cid)
        discard = {dot, body}
        note = "示偏、旁は元字のまま"
        if ch == "䄘":
            paths[:2] = [cap(s, 635, 316, 450), cap(s, 637, 682, 841)]
            note = "示偏、旁の中軸を縦二つに"
        elif ch == "䄙":
            paths[0] = cap(s, 617, 193, 319)
            note = "示偏、冥の下は立つ画に"
        elif ch == "䄜":
            paths[0] = cap(s, 630, 711, 844)
            note = "示偏、离の頭を縦に"
        elif ch == "䄢":
            paths[0] = cap(s, 617, 704, 842)
            note = "示偏、齊の頭を縦に"
        elif ch == "䄡":
            discard.update((0, 1, 5))
            paths.extend(ink(s.part("児", 10865, 513, 437, 696, 611, keep=(2,)), 10, 5))
            paths.extend(ink(s.part("児", 10865, 742, 451, 945, 606, keep=(0,)), 10, 3))
            note = "示偏、詹の厂に儿"
        rest = [r for j, r in enumerate(paths) if j not in discard]
        points = [pt for r in rest for _, vs in r for pt in vs]
        yield finish(
            s,
            ch,
            note,
            radical(s, width),
            fit(
                rest,
                left,
                min(y for x, y in points),
                max(x for x, y in points),
                max(y for x, y in points),
            ),
        )
    # Some source glyphs join the falling stroke of the radical to a
    # horizontal on the right. Close only the extracted right-hand shape.
    dot, _, p = s.glyph("䄉", 6041)
    yield finish(
        s, "䄉", "示偏と我", radical(s, 330), dot, [start(365, 265), *p[4:60], END]
    )
    _, p, a, b = s.glyph("䄌", 6044)
    yield finish(
        s,
        "䄌",
        "示偏と四つの又",
        radical(s, 313),
        a,
        b,
        [start(347, 364), *p[4:35], END],
    )
    _, p, *rest = s.glyph("䄛", 6060)
    yield finish(
        s, "䄛", "示偏と婁", radical(s, 329), rest, [start(376, 597), *p[7:74], END]
    )
    paths = s.glyph("䄥", 6070)
    p = paths[6]
    yield finish(
        s,
        "䄥",
        "示偏と靈",
        radical(s, 319),
        paths[:4],
        paths[5],
        paths[7:],
        [start(356, 590), *p[6:36], END],
    )
    paths = s.glyph("䄤", 6069)
    p = paths[3]
    yield finish(
        s,
        "䄤",
        "示偏と束、貝の上には刀",
        radical(s, 282),
        paths[:2],
        paths[5:11],
        [start(652, 581), *p[5:17], line(715, 555), END],
        ink(s.part("刀", 11138, 648, 596, 943, 838), 6, 6),
    )
    for ch, base, gid, top in (
        ("䔃", "祖", 58872, 559),
        ("䔗", "祥", 58819, 570),
    ):
        yield finish(
            s,
            ch,
            "草冠を左右に分け、下は示偏に",
            s.part("艹", 58886, 45, 609, 960, 836),
            s.part(base, gid, 35, -79, 969, top),
        )
