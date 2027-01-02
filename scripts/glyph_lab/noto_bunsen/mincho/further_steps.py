"""Corners of the right-hand parts in 郢 and 䭈."""

from .alternates import remap
from .cavities import crown
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink
from .step_fork import cut


def running(s, low, top, fork=False, short=False):
    body = s.glyph("莛", 34075)
    sweep = cut(body[2])
    if fork:
        # Keep the head of the short arm away from the fold above.
        sweep = remap(body[2][:4], lambda x, y: (x + 4, y - 20)) + body[2][4:]
    post = s.part("筳", 29817, 413, 107, 947, 622, keep=(2,)) if short else body[1:2]
    return ink(fit([sweep, *post], 43, low, 958, top), 0, 4 if top < 510 else 1)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "郢",
        "おおざとの左は呈。口の下は王にして下の横画を右上がりにする",
        s.part("郢", 40768, keep=(0, 1, 3)),
        s.part("戜", 18550, 47, -41, 562, 438, keep=(3,)),
        variation=2,
    )
    yield finish(
        s,
        "䭈",
        "食偏の頭の中は横画。下は縦画と横画二本。廴の交差の左上は払いなし",
        s.part("䭈", 8850, keep=(0, 1, 2)),
        ink(s.part("餌", 44317, 33, -76, 395, 834, keep=(4, 5, 6, 7)), 7, 0),
    )
    for v in (3, 2, 4):
        rule = "短い払いあり" if v == 3 else "短い払いなし"
        side = "中" if v == 2 else "下"
        yield finish(
            s,
            "霆",
            "雨冠の内側は横画が四本。廴は"
            + rule
            + "。壬は"
            + side
            + "の横画を長くする",
            s.part("霆", 43344, 42, 463, 955, 839, keep=(0, 1, 2, 3, 5)),
            running(s, -76, 437, v == 3, v == 2),
            variation=v,
        )
    yield finish(
        s,
        "𥥶",
        "穴冠の頭に縦画、下に儿。廴の交差の左上は払いなし。壬の下の横画を長くする",
        crown(s, 516),
        running(s, -75, 497),
    )
