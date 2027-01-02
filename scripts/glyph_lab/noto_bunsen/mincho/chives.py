"""Join the two uprights of 韭 to the crossbar of 戈.

The Japanese base outlines have short serifs below that bar. The
alternate 韱 with a shorter, independent horizontal remains distinct.
"""

from .alternates import END, line, shift, start, window
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing


def joined(s):
    dot, first, second, v, p = s.glyph("韱", 43822)
    main = p[:14] + [line(226, 550)] + v[32:46] + v[1:24] + [line(430, 550)] + p[14:]
    space = [start(287, 52), line(287, 550), line(369, 550), line(369, 64), END]
    return [dot, first, second, main, space]


def draw(original):
    s = Drawing(original)
    note = "韭の二本の縦画を戈の横画につなぐ"
    yield finish(s, "韱", note, joined(s), variation=1)
    dot, v, p, a, b, c = s.glyph("籤", 30334)
    p = shift(p[:1], 0, -25) + p[1:27] + shift(p[27:29], 0, -25) + p[29:]
    main = (
        p[:4]
        + [line(222, 413)]
        + v[36:45]
        + [line(77, 139)]
        + v[1:28]
        + [line(421, 413)]
        + p[4:]
    )
    space = [start(282, 34), line(282, 413), line(362, 413), line(362, 41), END]
    yield finish(s, "籤", "竹冠の下の" + note, dot, main, space, a, b, c)


def crowned(s, x, b, r, t, frame=False):
    """Link both uprights to 一, leaving a rectangular counter."""
    v = s.glyph("韲", 43823)[1]
    legs = [line(372, 401)] + v[37:46] + [line(123, 90)] + v[1:29] + [line(617, 401)]
    if frame:
        main = (
            [start(-13, 401)]
            + legs
            + [line(1012, 401), line(1012, 431), line(-13, 431), END]
        )
    else:
        p = s.cross(43, 951, 401, 0.60)
        main = p[:4] + legs + p[4:]
    return fit([main, window(438, -26, 552, 401)], x, b, r, t)


def high(s, x, b, r, t):
    v = s.glyph("韱", 43822)[3]
    (soil,) = s.part("土", 13234, 45, 550, 634, 994)
    main = (
        soil[:6] + [line(226, 550)] + v[32:46] + v[1:24] + [line(430, 550)] + soil[6:]
    )
    space = [start(287, 52), line(287, 550), line(369, 550), line(369, 64), END]
    return fit([main, space], x, b, r, t)


def short(s):
    """MJ059021. The blade has no horizontal protrusion on either side."""
    dot, first, second, v, p = s.glyph("韱", 43822)
    bar = s.cross(44, 582, 500, 0.58)
    main = bar[:4] + [line(226, 500)] + v[32:46] + v[1:24] + [line(430, 500)] + bar[4:]
    space = [start(287, 52), line(287, 500), line(369, 500), line(369, 64), END]
    blade = p[:3] + p[8:12] + p[15:]
    main[main.index(v[3])] = shift(v[3:4], -16, 0)[0]
    main[main.index(v[4])] = line(595, 102)
    return [dot, first, second, main, space, blade]


def upper(s, *box):
    # Keep a gap below 亠 and leave room inside the right-hand bend.
    head, _, knife, space, leg = s.glyph("韲", 43823)
    head = (
        shift(head[:2], 0, -9)
        + head[2:12]
        + shift(head[12:13], 0, -12)
        + head[13:24]
        + shift(head[24:25], -6, -12)
        + head[25:27]
        + [shift(head[27:28], 0, -9)[0], END]
    )
    space = space[:2] + shift(space[2:3], -11, 6) + [line(684, 478), END]
    return fit([head, knife, space, leg], *box)
