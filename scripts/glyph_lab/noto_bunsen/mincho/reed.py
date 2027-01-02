"""U+454C E0102 has an upright where both siblings have a falling stroke."""

from .alternates import line, shift
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    _, crown, left, p, *counters = s.glyph("䕌", 7232)
    left[:2] = shift(left[:2], -16, 0)
    left[24:27] = shift(left[24:27], -16, 0)
    top = s.upright(683, 455, 603, 61)
    stem = [line(744, 488), *top[5:7], line(683, 603), line(683, 488)]
    yield finish(
        s,
        "䕌",
        "草冠の横画はつなぎ、隹の中央を縦に立てる",
        crown,
        left,
        p[:2] + stem + p[2:],
        counters,
        variation=2,
    )
