"""Local test for the two short strokes and crossbar of 舟.

Locate the enclosed upper counter, then measure the independent lower
stroke. A short vertical has a full-height shaft even in the narrowest
side forms. The two marks in 侜 and the bar through the middle of 瘢
are different figures.
"""

from collections import Counter

import cv2
import numpy as np


def labels(ink):
    _, parts, stats, _ = cv2.connectedComponentsWithStats(
        ink.astype("uint8"), connectivity=8
    )
    return parts, stats.tolist()


def compartments(m):
    lab, stats = labels(~m)
    for j, (x, y, w, h, n) in enumerate(stats[1:], 1):
        if not (
            11 <= h <= 55
            and 14 <= w <= 89
            and 0.27 * w * h < n
            and 12 <= x <= 130
            and y >= 17
            and y + h <= 139
        ):
            continue
        yield (x, y, w, h), lab[y : y + h, x : x + w] == j


def cutoff(where):
    c = np.max(np.where(where, np.arange(1, len(where) + 1)[:, None], 0), axis=0)
    k = len(c)
    d = k // 6
    a, b = np.median(c[1 : d + 2]), np.median(c[-2 - d : -1])
    return round(float((a - b) / (k - d - 2)), 3)


def pick(m, place):
    x0, y0, w0, h0 = place
    candidates = []
    for (x, y, w, h), a in compartments(m):
        if abs(x0 - x) > 21 or abs(y0 - y) > 27 or abs(w0 - w) > 23 or abs(h0 - h) > 20:
            continue
        score = abs(x0 - x) + abs(y0 - y) + 0.7 * abs(w0 - w) + 0.8 * abs(h0 - h)
        candidates.append((score, x, y, w, h, a))
    if not candidates:
        return None
    return min(candidates, key=lambda z: z[0])[1:]


def measure(mark):
    _, stats = labels(mark)
    q = [
        (n, x, y, w, h)
        for x, y, w, h, n in stats[1:]
        if n > 20
        and w > 4
        and h > 5
        and n > h * 3.0
        and x < 0.64 * mark.shape[1]
        and x + w > 0.4 * mark.shape[1]
    ]
    if not q:
        return None
    n, x, y, w, h = max(q)
    clip = mark[y : y + h, x : x + w]
    runs = np.sum(clip, axis=0)
    full = np.count_nonzero(runs >= h * 0.95)
    return y, w, h, n, full, round(float(runs.max() / h), 3)


def assess(mask, p):
    x, y, w, h, frame = p
    side = max(2, round(w * 0.13))
    roof = mask[y : y + h, x + side : x + w - side]
    a = measure(roof)
    z = y + h
    b = measure(
        mask[z + 3 : min(z + round(h * 1.38) + 1, len(mask)), x + side : x + w - side]
    )
    return a, b, cutoff(frame)


def strokes(m, place):
    frame = pick(m, place)
    if frame is None:
        return None
    x, y, w, h, _ = frame
    a, b, d = assess(m, frame)
    if d < 0:
        return None
    slope = "flat" if d == 0 else "rise"
    if a is None:
        return "empty-" + slope if b is None else None
    if a[-2] >= 2:
        # Do not infer continuity from two vertical-looking marks.
        span = m[y + h - 6 : y + h + 9, x + 3 : x + w - 3]
        if span.size and np.count_nonzero(span.all(axis=0)) >= 2:
            return "through-" + slope
        return "split-" + slope if b is not None else None
    if b is None:
        return None
    second = "post" if b[-1] >= 0.94 else "dot"
    return second + "-" + slope


def read(image, place):
    observations = Counter(strokes(image >= k, place) for k in (90, 124, 165))
    value, hits = observations.most_common(1)[0]
    return value if hits >= 2 else None


# Top left corner and dimensions of the white space above the crossbar,
# each rounded to 16 px. Some characters contain two boats.
LOCATIONS = {
    f"boat-{x}-{y}-{w}-{h}-{mark}-{bar}": (x, y, w, h)
    for x in range(32, 129, 16)
    for y in range(32, 113, 16)
    for w in (16, 32, 48, 64)
    for h in (16, 32, 48)
    for mark in ("post", "dot", "through", "empty")
    for bar in ("flat", "rise")
}
EXPECTED = {k: k.split("-", 5)[-1] for k in LOCATIONS}
NAMES = {k: "舟の中の二画と横画の向き" for k in LOCATIONS}


def observe(image, name):
    return read(image, LOCATIONS[name])
