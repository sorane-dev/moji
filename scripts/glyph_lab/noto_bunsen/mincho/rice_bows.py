"""米 + 蔑 in a group with 鬲 and optional 弓 radicals."""

from .alternates import END, line, shift, start
from .cauldron_forms import pot, side
from .cauldrons import twin_bows
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def scorn(s, l, b, r, t):
    p = s.glyph("懱", 18479)
    c = p[9]
    f = p[4]
    left = [start(549, 723), *c[8:18], END]
    right = c[:7] + c[20:]
    parts = fit(
        [
            left,
            right,
            *p[5:9],
            *ink([p[3]], 1, 0),
            f[:5] + [line(434, 191)] + f[8:],
            ink([s.stroke("㇔", 465, 25, 580, 199)], 9, 5)[0],
        ],
        l,
        b,
        r,
        t,
    )
    parts[-3] = shift(parts[-3], 2, -4)
    parts[-2][31:35] = shift(parts[-2][31:35], -4, -3)
    parts[-1] = shift(ink([parts[-1]], 6, 5)[0], 11 if r - l < 400 else 3, -4)
    return parts


def rice(s, l, r):
    p = s.part("糀", 30529, l, 459, r, 838, keep=(1, 2, 5))
    if r - l < 300:
        p[1] = shift(p[1], 9, 15)
        p[2][3:5] = shift(p[2][3:5], -4, 0)
        p[2][11] = line(400, 565)
    else:
        p[1] = shift(p[1], 3, 6)
    return [*ink(p[:2], 6, 4), *ink(p[2:], 3, 3)]


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𩱵",
        "米の右に蔑。草冠は左右の縦画で止める。下の鬲は儿と丁",
        rice(s, 39, 414),
        scorn(s, 382, 454, 953, 842),
        pot(s, 440),
    )
    yield finish(
        s,
        "𩱷",
        "二つの弓の間に米と蔑。草冠は左右の縦画で止める。下の鬲は儿と丁",
        *twin_bows(s, 210, 803),
        rice(s, 225, 441),
        scorn(s, 438, 442, 788, 839),
        pot(s, 433),
    )
    yield finish(
        s,
        "𩱸",
        "米の右に蔑。草冠は左右の縦画で止める。下は二つの弓の間に鬲、鬲の中は儿と丁",
        rice(s, 39, 414),
        scorn(s, 382, 454, 953, 842),
        side(s, 309, -70, 692, 423),
        *[s.part("弦", 17234, x, -75, x + 252, 428, keep=(2,)) for x in (39, 712)],
    )
