"""Keep the opening and number of verticals under 口 distinct by MJ ID."""

from .alternates import END, curve, line, start
from .fragments import fit
from .registered_forms import finish
from .shimesu import radical
from .singles import Drawing


def component(s, x, double, top=821):
    """鋘. One vertical under 口, or join the middle one for a window."""
    a, b, p = s.glyph("鋘", 41658)[2:5]
    if double:
        edge = [start(613, 398), *p[1:30], END]
        counter = [
            start(675, 398),
            *p[30:33],
            curve((670, 284), (674, 352), (675, 398)),
            END,
        ]
        return fit([a, b, edge, counter], x, -78, 969, top)
    edge = [
        start(617, 398),
        line(606, 235),
        *p[2:17],
        line(679, 235),
        line(688, 390),
        curve((705, 392), (718, 399), (723, 409)),
        line(657, 466),
        line(625, 428),
        *p[22:30],
        END,
    ]
    return fit([a, b, edge], x, -78, 969, top)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "祦",
        "示偏の右は口の左に縦を置き、折れを中央まで引く",
        radical(s, 385),
        component(s, 386, False),
    )
    yield finish(
        s,
        "鋘",
        "金偏に口。口の下は縦画を中央と右の二本通す",
        s.part("鋘", 41658, keep=(0, 1, 5, 6)),
        component(s, 326, True, 822),
        variation=1,
    )
