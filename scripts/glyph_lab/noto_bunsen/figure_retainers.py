"""Distinguish an isolated stroke, a separate 口 and three counters in 𦣝 and 臣."""

import cv2
import numpy as np

# Centre of the upright or of the middle counter, then maximum displacement.
REGIONS = {
    "top": (53, 63, 17, 13),
    "mid": (77, 66, 14, 12),
    "right": (105, 87, 18, 13),
    "end": (130, 85, 12, 10),
    "head": (83, 69, 13, 11),
    "corner": (104, 56, 14, 12),
    "lower": (65, 105, 17, 11),
    "front": (45, 84, 16, 14),
    "narrow": (78, 85, 12, 13),
    "alone": (59, 85, 16, 14),
}
EXPECTED = {
    f"inner-{zone}-{item}": item
    for zone in REGIONS
    for item in ("tiers", "box", "stroke")
}
NAMES = {k: "𦣝と臣の中の縦画" for k in EXPECTED}


def stats(mask):
    return cv2.connectedComponentsWithStats(np.uint8(mask))[2].tolist()[1:]


def inside(mask, region):
    x, y, dx, dy = REGIONS[region]
    for a, b, w, h, n in stats(mask):
        if abs(a + w / 2 - x) > dx or abs(b + h / 2 - y) > dy:
            continue
        if 2 <= w <= 21 and 22 <= h <= 94 and h > 2 * w and n >= 0.4 * w * h:
            return "stroke"
    holes = [
        (a, b, w, h)
        for a, b, w, h, n in stats(~mask)
        if a > 0 and w >= 4 and h >= 6 and n >= 0.87 * w * h
    ]
    answers = set()
    for a, b, w, h in holes:
        if abs(a + w / 2 - x) > dx + 11 or abs(b + h / 2 - y) > dy or w < 9:
            continue
        above = below = False
        for l, t, u, v in holes:
            if abs(a - l) > 3 or u > w * 0.8:
                continue
            if 1 <= b - t - v <= 9:
                above = True
            if 1 <= t - b - h <= 9:
                below = True
        if above == below:
            answers.add("tiers" if above else "box")
    if len(answers) == 1:
        return answers.pop()


def observe(image, name):
    return inside(image >= 128, name.split("-")[1])
