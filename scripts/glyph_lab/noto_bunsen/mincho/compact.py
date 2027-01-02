"""Reduced corners from 口 for a stack of several short rectangles."""

from .alternates import curve, line, start
from .fragments import solid


def cell(s, left, bottom, right, top, bars=(), *, base=True, stem=56):
    """Place the top and bottom edges, excluding the protruding terminals.

    Use 1000-unit CFF coordinates. A neighbouring radical can supply the
    bottom bar. Keeping the stem and counters explicit avoids two very close
    crossbars after fitting two pieces sharing the same boundary.
    """
    a = s.post(left, bottom - 16, top, stem, True)
    a[0] = start(left, top + 22)
    b = s.bend(left + stem // 2, right - stem, bottom - 16, top, stem)
    b[1:3] = [line(left + stem // 2 + 8, top - 26), line(right - stem, top - 26)]
    b[6:10] = [
        line(right, top - 24),
        curve((right + 16, top - 22), (right + 27, top - 16), (right + 34, top - 9)),
        line(right - 28, top + 36),
        line(right - stem - 8, top),
    ]
    return [
        a,
        b,
        *[
            solid(left + 19, y, right - 19, y + 25)
            for y in ((bottom,) if base else ()) + tuple(bars)
        ],
    ]


def lattice(s, left, bottom, right, top, stem=50):
    """A shallow 罒. Space the stems so its three openings have equal width."""
    gap = (right - left - 4 * stem) // 3
    return [
        *cell(s, left, bottom, right, top, stem=stem),
        *[
            solid(x, bottom + 10, x + stem, top - 10)
            for x in [left + stem + gap, right - 2 * stem - gap]
        ],
    ]
