"""Use the two pairs of left sweeps in 翏 only for the specified MJ forms."""

from .chambers import paired
from .registered_forms import finish
from .singles import Drawing, ink


def liao(s, x, b, r, t):
    body = s.part("翏", 32004, x, b, r, t)
    shade = 2 if t - b > 800 and r - x > 610 else 4
    p = body[3]
    if t - b < 784:
        p = ink([[*p[:28], *p[29:]]], 3, 2)[0]
    return [*ink(body[:3], shade, 2), p]


def draw(original):
    s = Drawing(original)
    label = "翏の上は羽、左右に二本の左払いを置く"
    yield finish(
        s,
        "㬔",
        "日偏。" + label,
        s.part("㬔", 4400, keep=(7, 8, 9)),
        liao(s, 341, -77, 972, 822),
    )
    yield finish(
        s,
        "㺒",
        "獣偏。" + label,
        s.part("㺒", 5365, 31, -78, 363, 836, keep=(7,)),
        liao(s, 357, -77, 973, 823),
    )
    yield finish(
        s,
        "䀊",
        "皿の上に氵と翏。" + label,
        ink(s.part("䀊", 5773, 37, 259, 307, 837, keep=(0, 1, 2)), 4, 2),
        s.part("䀊", 5773, keep=(10, 11, 12, 13)),
        liao(s, 294, 227, 969, 836),
    )
    yield finish(
        s,
        "㵳",
        "寥の宀の頭は縦画。" + label,
        ink(s.part("㵳", 5049, 34, -79, 299, 818, keep=(1, 2, 3)), 4, 2),
        ink(s.part("宀", 15418, 262, 668, 975, 842), 4, 2),
        liao(s, 278, -78, 953, 651),
    )
    yield finish(
        s,
        "䚧",
        "角偏。" + label,
        s.part("䚧", 7607, 26, -79, 419, 839, keep=range(8, 14)),
        liao(s, 423, -78, 973, 822),
    )
    yield finish(
        s,
        "䰘",
        "鬥の中の" + label,
        s.part("䰘", 9070, keep=(5, 6)),
        s.part("䰘", 9070, 177, 581, 817, 811, keep=(10, 11)),
        liao(s, 184, -44, 811, 555),
    )
    yield finish(
        s,
        "䵏",
        "左に黃。" + label,
        s.part("黃", 46912, 28, -82, 475, 833),
        liao(s, 453, -77, 974, 825),
    )
    yield finish(
        s,
        "𦾷",
        "草冠を二つの十に分ける。" + label,
        *paired(s, 41, 967, 651, 841),
        s.part("濿", 24497, 36, -77, 319, 613, keep=(0, 1, 2)),
        liao(s, 277, -78, 975, 631),
    )
