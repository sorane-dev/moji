"""At small sizes avoid a point contact between 廴 and 壬."""

from .alternates import line, remap
from .fragments import fit
from .further_steps import running
from .registered_forms import finish
from .singles import Drawing, ink


def connected(paths, ring, top, skip, x, y):
    body = paths[0]
    right = paths.pop(ring)
    paths[0] = (
        body[:13]
        + [line(body[12][1][-1][0] + 5, y - 30)]
        + right[skip + 2 : -1]
        + [line(*right[0][1][0])]
        + right[1:skip]
        + [line(x, y)]
        + body[top:]
    )


def draw(original):
    s = Drawing(original)
    for ch, cid, top, x, y in [("㹶", 5337, 15, 547, 478), ("脡", 32704, 14, 551, 479)]:
        paths = s.glyph(ch, cid)
        connected(paths, 1, top, 11, x, y)
        yield finish(
            s,
            ch,
            "廴の交差の左上に短い払いを付けない。壬の中の横画を左に延ばし、廴の折れとつなぐ",
            paths,
        )
    paths = s.glyph("榳", 21773)
    head = s.glyph("庭", 16981)[1]
    paths[1] = (
        paths[1][:27]
        + remap(head[10:15], lambda x, y: (x + 107, max(y, 713)))
        + paths[1][32:]
    )
    yield finish(s, "榳", "木偏に庭。广の頭を縦画にする", paths)
    parts = running(s, -76, 437)
    parts[1] = remap(
        parts[1], lambda x, y: (x + 35 if x < 493 and 140 < y < 257 else x, y)
    )
    yield finish(
        s,
        "𧓴",
        "虫偏に霆。雨冠の内側は横画四本。廴の交差の左上には短い払いを付けない。壬の下の横画を長くする",
        s.part("蠍", 36480, 32, -32, 387, 831, keep=(5, 6, 7)),
        ink(s.part("霆", 43344, 383, 467, 969, 836, keep=(0, 1, 2, 3, 5)), 11, 0),
        ink(fit(parts, 402, -76, 968, 437), 9, 0),
    )
