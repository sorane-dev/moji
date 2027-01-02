"""The two enclosures of 𠶷. The lower one has a clear interior."""

from .alternates import END, start
from .fragments import fit, solid
from .singles import ink


def pair(s, crown, upper, lower, mid, *, bar=False):
    x, b, r, t = crown
    p, h = s.part("意", 18047, keep=(4, 5))
    if bar:
        p = [start(113, 745), *p[3:21], END]
        cap = ink(fit([p, h], x, b, r, t - 83), 1, 0)
        cap.append(s.cross(x + 85, r - 91, t - 53, 0.63))
    else:
        cap = fit([p, h], x, b, r, t)

    def box(bounds):
        height = bounds[3] - bounds[1]
        return ink(
            s.part("口", 11898, *bounds), 1, min(9, max(1, round(13 - height / 28)))
        )

    return [
        cap,
        box(upper),
        box(lower),
        solid(mid - 30, lower[3] - 17, mid + 30, b + 12),
    ]
