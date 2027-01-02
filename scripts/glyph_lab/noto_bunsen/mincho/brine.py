"""The 鹵 radical and stacked enclosures in 𪉷 and its compounds."""

from .fragments import fit, solid
from .singles import ink


def panel(s, x, b, r, t):
    # The enclosure of 鹵 contains four dots around one crossing.
    a, side, c, d, frame, cross, hole = s.glyph("鹵", 46699)
    # Leave space at all four dots even in the shallow compound.
    if t - b < 335:
        compact = ink(
            fit(
                [
                    *fit([a], 380, 388, 537, 478),
                    *fit([side], 222, 176, 346, 276),
                    *fit([c], 467, 83, 617, 149),
                    *fit([d], 667, 249, 796, 358),
                    frame,
                    *fit([cross], 258, 83, 726, 473),
                    hole,
                ],
                x,
                b,
                r,
                t,
            ),
            0,
            3,
        )
        compact[:4] = ink(compact[:4], 4, 1)
        compact[5] = ink(compact[5], 0, 2)
        return compact
    return ink(
        fit(
            [
                *fit([a], 370, 387, 537, 491),
                *fit([side], 245, 196, 370, 307),
                *fit([c], 481, 61, 626, 153),
                *fit([d], 657, 225, 792, 343),
                frame,
                *fit([cross], 265, 69, 722, 491),
                hole,
            ],
            x,
            b,
            r,
            t,
        ),
        4 if r - x < 700 else 0,
        4,
    )


def salt_boxes(s, x, r, b, t, *, short_bar=False):
    # In 𪉷 the short horizontal ends before the right hand upright.
    w = r - x
    pad = 105 if w < 565 else 120 if w < 700 else 126
    inset = 114 if w < 565 else 132
    dx = 2 if w < 700 else 0
    mid = (x + r) // 2
    if short_bar:
        upper = [
            *ink(s.part("口", 11898, x + pad, b - 209, r - pad + 10, b - 22), 0, 6),
            s.cross(x + pad + 13, r - pad - 108, b - 117, 0.36),
        ]
    else:
        upper = ink(s.part("日", 20195, x + pad, b - 209, r - pad + 10, b - 22), dx, 5)
    return [
        *panel(s, x, b, r, t),
        upper,
        ink(s.part("口", 11898, x + inset, 66, r - inset + 11, b - 238), 0, 7),
        s.part("凵", 11117, x - 7, -34, r + 9, b - 120),
        solid(mid - 43, -78, mid + 17, 25),
    ]


def crossing(s, x, b, r, t):
    top, side, low, right, _, cross, _ = s.glyph("鹵", 46699)
    w = r - x
    h = t - b
    pieces = [
        *fit([top], 303, 751, 595, 960),
        *fit([side], 65 if w < 300 else 42, 360, 246, 635),
        *fit([low], 460, 4, 711, 199),
        *fit([right], 819, 363, 1055, 641),
        *fit([cross], 84 if w < 300 else 55, 33, 900, 970),
    ]
    ps = fit(pieces, x, b, r, t)
    dx = max(0, round((420 - w) / 25))
    dy = max(1, round((375 - h) / 36))
    return [*ink(ps[:4], dx + 3, dy + 1), *ink(ps[4:], dx + 2, dy)]


def cross_panel(s, x, b, r, t, *, twice=False):
    # Size the five strokes from the actual counter after fitting the stems.
    hole = s.part("囗", 13116, x, b, r, t)
    if t - b < 330:
        hole = ink(hole, 0, 5)
    xs, ys = zip(*(v for _, ps in hole[1] for v in ps))
    a, d = min(xs) + (31 if r - x < 465 else 22), max(xs) - 20
    low, high = min(ys) + 22, max(ys) - 21
    if twice:
        mid = (low + high) // 2
        return [
            hole,
            *crossing(s, a, mid + 13, d, high),
            *crossing(s, a, low, d, mid - 13),
        ]
    return [hole, *crossing(s, a, low, d, high)]


def column(s, x, b, r, t, low):
    return [
        *cross_panel(s, x, b, r, t),
        ink(s.part("肙", 32426, x + 43, low, r - 36, b - 15, keep=(0, 1, 2)), 1, 3),
    ]
