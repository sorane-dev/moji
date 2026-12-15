"""The web/tip_mass.js 16-letter calibration in the offline reader.

Split each scanline at integer pixel boundaries and at the intersections
with ink edges. Integrate intervals where the winding number is nonzero.
"""

import numpy as np

LETTERS = "一三川井口日中土大山青春海朝語機"


def proof(rings):
    points = [r.points * np.array([0.064, 0.512]) for r in rings]
    x, y = np.concatenate(points).T
    u, v = np.concatenate([np.roll(p, -1, axis=0) for p in points]).T
    sign = np.sign(v - y)
    lo, hi = np.minimum(y, v), np.maximum(y, v)
    pic = np.zeros((64, 64))
    grid = np.arange(65)
    for i in range(512):
        q = i + 0.5
        active = (lo <= q) & (q < hi)
        if not active.any():
            continue
        edges = x[active] + (u[active] - x[active]) * (q - y[active]) / (v[active] - y[active])
        breaks = np.r_[edges, grid]
        order = np.argsort(breaks)
        breaks = breaks[order]
        signs = np.r_[sign[active], np.zeros_like(grid)]
        draw = np.cumsum(signs[order])[:-1] != 0
        draw &= (breaks[:-1] >= 0) & (breaks[:-1] < 64)
        np.add.at(pic[i // 8], breaks[:-1][draw].astype(int), np.diff(breaks)[draw] / 8)
    return pic


def measure(cards):
    if not all(c in cards for c in LETTERS):
        return None
    a = np.stack([cards[c] for c in LETTERS])

    def width(index, lo, hi, axis):
        return np.median(a[index].sum(axis)[lo:hi])

    v = width(2, 14, 44, 1) / 3 * 0.65 + width(4, 17, 44, 1) / 2 * 0.35
    h = width(0, 14, 45, 0) * 0.25 + width(1, 16, 45, 0) / 3 * 0.75
    result = np.array([v, h, a[:3].mean(), a[3:10].mean(), a[10:].mean()]).round(7)
    if np.all((result > 0) & (result <= [30, 30, 1, 1, 1])):
        return result.tolist()
    return None
