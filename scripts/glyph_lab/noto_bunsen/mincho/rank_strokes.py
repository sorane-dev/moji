"""Keep air on both sides of the top bar beneath the two strokes of 八."""

from .alternates import line, remap
from .fragments import fit
from .singles import ink


def shoulders(paths, x, b, r, t, dx, dy, with_hill=False):
    # In the narrow part of a compound the serifs approach the upper strokes.
    a, trunk, hill, c = paths
    bar = remap(trunk[3:7], lambda x, y: (x - 34, y))
    trunk = (
        trunk[:3] + bar + [line(713, 580), line(486, 580), line(493, 551)] + trunk[9:]
    )
    parts = [a, trunk, c]
    if with_hill:
        parts.insert(2, remap(hill, lambda x, y: (x - 33, y)))
    return ink(fit(parts, x, b, r, t), dx, dy)


def dotted(s, x, b, r, t, dx, dy):
    a, p, c = s.part("遂", 62796, variant=2, keep=(2, 3, 5))
    # Only shorten the bar, and leave the diagonal on the right as a dot.
    p = (
        p[:4]
        + remap(p[4:8], lambda x, y: (x - 17, y))
        + [line(429, 592), line(437, 564)]
        + p[10:]
    )
    return ink(fit([a, p, c], x, b, r, t), dx, dy)
