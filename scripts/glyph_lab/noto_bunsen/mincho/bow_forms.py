"""In 強 and 强 compare both the shape above 虫 and the stem below it."""

from .alternates import END, curve, line, shift, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def bow(s, *box):
    return ink(s.part("摾", 19534, *box, keep=(5,)), 4, 2)


def bent(s, *box):
    p, _, a, b, _ = s.glyph("𣚦", 60202)
    p[30:34] = [
        curve((674, 644), (716, 722), (746, 778)),
        curve((767, 779), (777, 790), (784, 804)),
        line(690, 835),
        curve((675, 765), (629, 649), (596, 596)),
    ]
    return ink(fit([p, a, b], *box), 4, 2)


def compact(s, top=True, linked=True):
    base = bow(s, 43, 327, 414, 823)
    if not top:
        return [*base, *s.part("犟", 25829, 395, 309, 949, 824, keep=(1, 2, 3, 4, 6))]
    _, tip, tail, right, left, _ = s.glyph("勥", 11492)
    tip[2:5] = shift(tip[2:5], 0, 9)
    tip[1] = curve((573, 806), (555, 758), (536, 722))
    if linked:
        tail[26:29] = [line(684, 701), line(623, 694)]
    else:
        tail[26:29] = shift(tail[26:29], 0, -13)
    return [*base, *fit([tip, tail, right, left], 396, 315, 965, 833)]


def draw(original):
    s = Drawing(original)
    dot, _, p, *_ = s.glyph("䥒", 8323)
    yield finish(
        s,
        "䥒",
        "金の上に強。虫の上を厶にする",
        fit(compact(s, linked=False), 54, 350, 956, 836),
        fit([dot], 261, -14, 406, 81),
        p[:37] + p[75:],
    )

    yield finish(
        s,
        "糨",
        "米偏に強。厶と虫は縦でつなぐ",
        ink(s.part("糨", 30620, 31, -78, 359, 836, keep=(0, 1, 6)), 3, 1),
        bow(s, 356, -71, 603, 811),
        bent(s, 586, -72, 971, 831),
    )

    yield finish(
        s,
        "膙",
        "月の中は二本の横画。右は厶と虫を縦でつなぐ",
        s.part("膙", 32963, 33, -81, 331, 810, keep=(5, 6, 7)),
        bow(s, 350, -73, 596, 801),
        bent(s, 575, -76, 969, 823),
    )

    yield finish(
        s,
        "𣚦",
        "木偏の右は强。虫の上に口を置く",
        s.part("𣚦", 60202, 29, -79, 343, 837, keep=(4,)),
        bow(s, 330, -70, 585, 813),
        ink(s.part("膙", 32963, 578, -76, 981, 813, keep=(1, 2, 3, 4)), 5, 2),
    )

    yield finish(
        s,
        "𠼢",
        "口偏に強。弓の左を下へ突き出す",
        s.part("㗣", 2962, 64, 101, 311, 763, keep=(4, 5)),
        bow(s, 321, -72, 582, 814),
        bent(s, 574, -78, 973, 821),
    )

    yield finish(
        s,
        "𡠥",
        "女の上に口を含む强。弓の左を下へ突き出す",
        fit(compact(s, False), 54, 332, 948, 822),
        s.part("耍", 32141, 48, -86, 968, 320, keep=(0, 1)),
    )
    for k in (False, True):
        foot, hook = s.glyph("斃", 20012)[4:]
        foot = foot[:5] + [curve((170, 127), (232, 155), (251, 186)), *foot[9:]]
        stroke = [
            start(156, 150),
            curve((207, 124), (242, 93), (256, 53)),
            curve((309, 22), (363, 124), (184, 166)),
            END,
        ]
        hook = [start(540, 309), *hook[1:18], line(604, 310), END]
        note = "厶" if k else "口"
        yield finish(
            s,
            "𣩴",
            "死の上、虫の上に" + note + "を置く。弓の左を下に出す",
            fit(compact(s, k), 51, 364, 948, 827),
            foot,
            hook,
            stroke,
            variation=0 if k else 1,
        )
    yield finish(
        s,
        "𮂏",
        "示偏の上は縦画。弓の右に厶と虫を離す",
        ink(s.part("礻", 28688, 29, -74, 351, 836), 10, 1),
        bow(s, 354, -71, 585, 811),
        s.part("摾", 19534, 576, -75, 969, 830, keep=(1, 2, 3, 4)),
    )

    dot, p, q = s.glyph("癶", 27563)
    q[0:2] = shift(q[0:2], -118, -42)
    q[-2] = curve((572, 571), (493, 607), (435, 656))
    yield finish(
        s,
        "𭽅",
        "癶の左右を上でつなぎ、その下に強を置く",
        ink(fit([dot, p, q], 40, 439, 968, 841), 1, 4),
        fit(compact(s), 99, -83, 894, 552),
    )

    parts = s.glyph("繈", 31362)
    p = parts[3]
    parts[3] = p[:40] + [
        line(792, 584),
        curve((819, 591), (853, 598), (880, 605)),
        *p[44:],
    ]
    yield finish(s, "繈", "糸偏の下は小。厶と虫を縦画の幅でつなぐ", parts)
