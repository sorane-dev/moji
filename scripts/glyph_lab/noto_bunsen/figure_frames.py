"""Locate the open-bottomed frame below 田 in 萬 and 禺."""

from __future__ import annotations

from .figure_grass import intervals

REGIONS = {
    "left": (17, 96, 70),
    "right": (72, 100, 79),
    "lowleft": (33, 114, 69),
    "lower": (55, 112, 96),
    "wide": (30, 111, 118),
    "bottom": (28, 125, 122),
    "raised": (30, 92, 125),
    "midwide": (47, 90, 106),
    "middle": (55, 74, 90),
    "upper": (75, 82, 74),
    "inside": (86, 107, 64),
}
EXPECTED = {f"frame-{r}-{v}": v for r in REGIONS for v in ("out", "flush")}
NAMES = {k: "冂の左端" for k in EXPECTED}


def candidates(ink):
    rows = intervals(ink)
    for y in range(50, 136):
        for l, r in rows[y]:
            if not 38 <= r - l <= 151 or not 3 <= l < 116:
                continue
            # The baseline of the crossbar lies immediately above an
            # opening between a long vertical and the central downstroke.
            for a, b in rows[y + 2]:
                if a < l - 1 or a > l + 17 or not 5 <= b - a <= 16 or a + 28 >= r:
                    continue
                if not (
                    ink[y : y + 15, a + 1 : b - 1].mean() > 0.92
                    and not ink[y + 1, a - 2]
                    and ink[y + 2 : y + 10, a - 2 : a].mean() <= 0.08
                    and ink[y + 1 : y + 5, b + 1 : b + 6].mean() < 0.2
                ):
                    continue
                if (
                    ink[y - 1, a + 2 : r - 5].mean() < 0.94
                    or ink[y + 1, b : r - 5].mean() > 0.86
                ):
                    continue
                others = [
                    (j, k)
                    for j, k in rows[y + 2]
                    if j > b + 3
                    and j <= r + 1
                    and 4 <= k - j <= 21
                    and ink[y + 2 : y + 10, j + 2 : k - 1].mean() > 0.70
                ]
                if not others:
                    continue
                if not any(0 <= r - k <= 14 for j, k in others):
                    continue
                if not ink[y - 6 : y - 1, a + 1 : b - 2].mean() > 0.36:
                    continue
                end = next(
                    ((u, v) for u, v in rows[y - 1] if u <= a and v >= r - 5), None
                )
                if not end:
                    continue
                v = max(end[1], r)
                yield (a, y, v - a, a - min(l, end[0]))


def select(image, region):
    x, y, w = REGIONS[region]
    choices = []
    for a, yy, ww, d in candidates(image >= 128):
        v = abs(x - a) + abs(y - yy) * 2 + abs(w - ww) * 0.5
        if abs(y - yy) <= 16 and abs(x - a) <= 26 and v < 53:
            choices.append((v, a, yy, ww, d))
    return min(choices) if choices else None


def classify(image, region):
    target = select(image, region)
    if target:
        d = target[-1]
        return "out" if d >= 3 else "flush" if d <= 1 else None
    return None


def central(image):
    """The upright above and below the lower frame in the four 萬 forms."""
    bar = select(image, "wide")
    if not bar:
        return None
    ink = image >= 128
    y = bar[2]
    centres = []
    for row in (y - 9, y + 10):
        spans = [
            (a, b)
            for a, b in intervals(ink[row : row + 1])[0]
            if 58 < a < 90 and 4 <= b - a <= 19
        ]
        if len(spans) != 1:
            return None
        l, r = spans[0]
        centres.append((r + l) / 2)
    delta = centres[1] - centres[0]
    return "vertical" if abs(delta) < 3 else "diagonal" if delta <= -5 else None
