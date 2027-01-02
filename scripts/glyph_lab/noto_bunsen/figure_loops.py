"""Distinguish the closed, short and raised turns and a hook without a crossbar."""

import cv2
import numpy as np

from .figure_grass import intervals

# The midpoint of the space in 巳. A short box within another component
# must be located independently of that component's own counters.
LOOPS = {
    "spine": (110, 51),
    "side": (118, 87),
    "above": (78, 40),
    "tall": (113, 54),
    "low": (95, 107),
    "mouth": (69, 114),
    "shell": (104, 83),
    "roof": (91, 100),
    "edge": (43, 36),
    "inset": (109, 75),
    "tree": (68, 95),
    "thin": (103, 119),
    "middle": (94, 88),
}
# Nominal y of the top and middle horizontals, then x of the left post.
BARS = {
    "spine": (26, 68, 80),
    "above": (25, 53, 35),
    "tall": (28, 79, 85),
    "low": (92, 116, 69),
    "shell": (65, 97, 84),
    "side": (65, 108, 94),
}
EXPECTED = {
    f"turn-{k}-{v}": v
    for k in LOOPS
    for v in (("closed", "low", "raised", "hook") if k in BARS else ("closed",))
}
EXPECTED.update({f"yoke-{k}-one": "one" for k in ("centre", "right", "lower")})
NAMES = {
    name: "橐の上部の口" if name.startswith("yoke-") else "巳・己・已の左上と中の横画"
    for name in EXPECTED
}


def turn(mask, region):
    x, y = LOOPS[region]
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]
    for a, b, w, h, n in stats:
        if min(w, h) < 4 or w < 10 or n < 0.86 * w * h:
            continue
        if abs(a + w / 2 - x) <= 15 and abs(b + h / 2 - y) <= 15:
            return "closed"
    if region not in BARS:
        return None

    top, mid, left = BARS[region]
    rows = intervals(mask)

    def bar(level):
        options = [
            j
            for j in range(level - 10, level + 11)
            if any(l <= left + 8 and r >= x + 6 for l, r in rows[j])
        ]
        if options:
            return min(options), max(options)

    upper = bar(top)
    lower = bar(mid)
    if not upper:
        return None
    a = upper[1]
    b = lower[0] if lower else mid
    if b - a < 12:
        return None
    # A full-height left post without an enclosed counter is a different
    # shape: here the short return from the right stops before reaching it.
    stem = mask[a : b + 1, left - 7 : left + 14]
    if (stem.all(axis=0)).sum() >= 3:
        if not lower and mask[a + 3 : b - 3, x + 3 : x + 29].any(axis=1).all():
            return "hook"
        return None
    if not lower:
        return None
    length = np.cumprod(stem[::-1], axis=0).sum(axis=0)
    if (length >= 11).sum() >= 3:
        return "raised"
    if 2 <= length.max() <= 9:
        return "low"


def yoke(mask, region):
    # The top of 橐 has a single pair of counters. Replacing the pierced
    # 口 with a 日/車 part leaves two *rows* on either side of that stem.
    x, y = {"centre": (84, 49), "right": (107, 49), "lower": (84, 71)}[region]
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]
    holes = [
        (a, b, w, h)
        for a, b, w, h, n in stats
        if min(w, h) >= 3
        and 8 <= w <= 49
        and h <= 20
        and abs(b + h / 2 - y) <= 17
        and n > 0.8 * w * h
    ]
    pairs = []
    for a, b, w, h in holes:
        for l, t, u, v in holes:
            d = l - a - w
            if not (
                3 <= d <= 17
                and abs(b - t) <= 3
                and abs(h - v) <= 3
                and abs(w - u) <= 10
            ):
                continue
            c = l - d / 2
            if abs(c - x) <= 12:
                pairs.append((c, b, h))
    if len(pairs) == 1:
        return "one"
    if len(pairs) == 2:
        (c, b, h), (d, t, _) = sorted(pairs, key=lambda p: p[1])
        if abs(c - d) <= 3 and 2 <= t - b - h <= 9:
            return "two"


def observe(image, name):
    if name.startswith("yoke-"):
        return yoke(image >= 130, name.split("-")[1])
    return turn(image >= 130, name.split("-")[1])
