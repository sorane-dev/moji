"""Read the horizontal through the two uprights of a grass radical.

The two halves may touch other strokes further down. In particular,
testing the connected components of the entire crown misreads 蕚 and
虋. Locate their verticals above the bar and inspect the bar itself.
These coarse positions refer to the standard 160 ppem proof.
"""

from __future__ import annotations

import numpy as np

# Approximate positions of the two verticals, *not* boundaries of the tip.
REGIONS = {
    "top": (58, 109),
    "left": (35, 69),
    "right": (89, 127),
    "inner": (74, 94),
    "inset": (90, 106),
    "edge": (104, 132),
    "canopy": (68, 119),
    "vault": (90, 115),
}
EXPECTED = {
    f"grass-{region}-{kind}": value
    for region in REGIONS
    for kind, value in [("cross", "separate"), ("open", "stopped"), ("bar", "joined")]
}
NAMES = {k: "草冠の横画" for k in EXPECTED}


def intervals(matrix):
    """Yield each row's ink segments with exclusive end positions."""
    y, x = np.nonzero(np.diff(np.pad(matrix, ((0, 0), (1, 1))).astype(np.int8), axis=1))
    rows = [[] for _ in matrix]
    for row, (l, r) in zip(y[::2].tolist(), x.reshape(-1, 2).tolist(), strict=True):
        rows[row].append((l, r))
    return rows


def candidates(ink):
    # A section present seven rows above the bar and continuing into it
    # is likely to be a stem. Check for ink on its outward side too.
    running = np.cumsum(ink[:60], axis=0, dtype=np.int16)
    first, last = 19, 50
    posts = intervals(
        (running[first - 1 : last - 1] - running[first - 9 : last - 9]) >= 7
    )
    bars = intervals(ink[first:last])
    for y, (above, lines) in enumerate(zip(posts, bars, strict=True), first):
        left = []
        right = []
        for a, b in above:
            if not 3 <= b - a <= 23:
                continue
            x = (a + b - 1) // 2
            for l, r in lines:
                if not l <= x < r:
                    continue
                if a - l >= 6:
                    left.append((x, b, l, r))
                if r - b >= 6:
                    right.append((x, a, l, r))
        for x, u, l, e in left:
            for z, v, s, r in right:
                if not (13 <= z - x <= 74 and 43 <= r - l <= 161 and v > u):
                    continue
                if e == r:
                    kind = "joined"
                elif s > e and e - u <= 40 and v - s <= 39:
                    if max(e - u, v - s) <= 3:
                        kind = "stopped"
                    elif s - e <= 16 and min(e - u, v - s) >= 0:
                        kind = "separate"
                    else:
                        continue
                else:
                    continue
                yield y, x, z, kind


def classify(image, region):
    a, b = REGIONS[region]
    if region in ("canopy", "vault"):
        image = image[28:]
    results = {}
    for y, x, z, kind in candidates(image >= 90):
        if abs(x - a) > 16 or abs(z - b) > 16:
            continue
        # A second horizontal can be part of the following component.
        # Weight early, central matches with more rows of support.
        cost = abs(x - a) + abs(z - b)
        results.setdefault(kind, []).append((y, cost))
    choices = []
    for name, items in results.items():
        for y, cost in items:
            support = len({j for j, _ in items if abs(j - y) <= 4})
            if support < 2:
                continue
            choices.append((y + cost - min(4, support), name))
    if not choices:
        return None
    best = min(choices)[0]
    decision = {kind for score, kind in choices if score <= best + 1}
    return decision.pop() if len(decision) == 1 else None
