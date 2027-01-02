"""Neighbouring components of 韭, including two distinct forms of 次."""

from .alternates import END, curve, line, shift, start
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink


def next_part(s, *box):
    a, b, c = s.part("恣", 17763, *box, keep=(0, 1, 6))
    return [*ink(a, 6, 5), b, *ink(c, 8, 5)]


def lower(s, *box):
    return s.part("䪞", 8668, *box, keep=(0,))


def sloped(s, *box):
    v, p = s.glyph("䪞", 8668)
    (top,) = s.glyph("夭", 14064)
    crown = (
        shift(top[:4], 0, 44)
        + p[11:26]
        + [line(818, 616), line(459, 616), p[3]]
        + shift(top[22:24], 0, 41)
        + [END]
    )
    return fit([shift(v, 0, -24), crown], *box)


def draw(original):
    s = Drawing(original)
    _, left, counter, _, _ = s.glyph("䪡", 8671)
    left = (
        left[:20]
        + [line(328, 459), line(328, 443), line(344, 440)]
        + left[23:25]
        + [line(439, 556)]
        + left[38:]
    )
    yield finish(
        s,
        "䪡",
        "左上に𠂔。次の左は横画と右上がり",
        ink(fit([left, counter], 38, 371, 473, 838), 6, 3),
        next_part(s, 460, 376, 966, 834),
        lower(s, 46, -40, 954, 357),
    )
    _, p, _, _ = s.glyph("䪣", 8673)
    a = [start(364, 590)] + p[3:33] + [line(270, 285)] + p[39:44] + [END]
    opening = [start(270, 300), line(270, 524)] + p[34:37] + [END]
    yield finish(
        s,
        "䪣",
        "左の縦画を貫く。次の左は横画と右上がり",
        ink(fit([a, opening], 28, -74, 399, 838), 3, 0),
        next_part(s, 416, 371, 972, 840),
        lower(s, 353, -44, 959, 347),
    )
    yield s.finish(
        "𩐊",
        "左の下を横画で貫く。次の左は横画と右上がり",
        s.upright(195, -76, 838, 63),
        s.cross(44, 411, 622, 0.68),
        s.upright(70, 72, 538, 56),
        s.upright(309, 78, 538, 56),
        solid(103, 303, 349, 332),
        next_part(s, 414, 369, 971, 836),
        lower(s, 366, -48, 966, 343),
    )
    yield s.finish(
        "𧞁",
        "衣偏の頭は縦画。右は天と韭",
        s.part("裕", 36870, 34, -79, 385, 836, keep=(5,)),
        lower(s, 370, -42, 961, 477),
        s.part("䪞", 8668, 368, 384, 969, 830, keep=(1,)),
    )
    yield s.finish(
        "𠎷",
        "人偏。右の一番上を左払いにする",
        s.part("佁", 9961, 39, -79, 324, 836, keep=(3,)),
        sloped(s, 285, -43, 967, 833),
    )
    yield s.finish(
        "𨆂",
        "足偏。右の一番上を左払いにする",
        s.part("踉", 39319, 34, -51, 377, 809, keep=(3, 4)),
        sloped(s, 379, -43, 971, 834),
    )
    yield s.finish(
        "𤑪",
        "祭の上部に二点。韭の下はれっか",
        festival(s),
        base(s),
        s.part("黒", 46945, 53, -79, 949, 114, keep=(0, 1, 2, 3)),
    )
    yield s.finish(
        "𤾿",
        "夕の下に韭。右は白に兆",
        evening(s),
        s.part("韱", 43822, 44, -58, 413, 440, keep=(3,)),
        s.part("㿡", 5730, 449, -79, 968, 428, keep=(0, 4, 5)),
        s.part("㿡", 5730, 499, 416, 926, 838, keep=(1, 2, 3)),
    )
    yield s.finish(
        "𪖎",
        "鼠の中の点を縦画から離す。右は韱",
        s.part("鼩", 47131, 40, -74, 452, 833, keep=(0, 8, 9, 10)),
        ink(s.part("鼩", 47131, 261, 96, 321, 379, keep=(1, 2)), 6, 2),
        ink(s.part("鼩", 47131, 128, 94, 191, 377, keep=(3, 4)), 5, 2),
        blade(s),
    )


def base(s):
    (p,) = s.part("韰", 43821, 41, 133, 958, 524, keep=(0,))
    p[16:20] = shift(p[16:20], -59, 0)
    p[30:32] = shift(p[30:32], -19, 0)
    return p


def evening(s):
    p = s.glyph("椉", 21473)[3]
    return fit([p[:4] + shift(p[4:5], -15, 18) + p[5:]], 38, 436, 465, 835)


def blade(s):
    dot, a, b, c, p, *_ = s.glyph("䘋", 7445)
    return fit(
        [shift(dot, 9, 0), shift(a, 0, 9), shift(b, -14, 12), c, p], 452, -77, 974, 829
    )


def festival(s):
    right, left = s.part("祭", 28783, 40, 434, 961, 839, keep=(3, 5))
    main = right[:10] + [line(560, 771), END]
    hole = [start(807, 745), right[13], curve((657, 653), (620, 702), (590, 745)), END]
    return [main, hole, left]
