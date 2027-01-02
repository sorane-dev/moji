"""Verify an isolated mark above a stroke, independent of the part name.

The window specifies an approximate centre in the 160 ppem + 4 px proof.
A blank plate or an ambiguous contact is never evidence for a plain form.
"""

import cv2
import numpy as np

DESCRIPTION = {"dot": "横画の上に独立した点がある", "plain": "横画の上を空ける"}
EXPECTED = {
    f"mark-{x}-{y}-{kind}": kind
    for x, y in ((112, 96), (128, 96), (144, 24))
    for kind in DESCRIPTION
}
NAMES = {k: "横画の上の点" for k in EXPECTED}


def classify(mask, x, y):
    stats = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)[2]
    dots = []
    for a, b, w, h, area in stats[1:].tolist():
        if abs(2 * a + w - 2 * x) > 18 or abs(2 * b + h - 2 * y) > 18:
            continue
        if (
            10 <= w <= 36
            and 10 <= h <= 32
            and 56 <= area <= 405
            and 17 * w * h <= 100 * area <= 78 * w * h
        ):
            dots.append((a, b, w, h))
    if len(dots) == 1:
        return "dot"
    # The lower bar must actually be present. Leave a possibly connected
    # stroke in the dot window undecided.
    field = mask[y - 6 : y + 3, x - 6 : x + 6]
    bar = mask[y + 3 : y + 26, x - 25 : x + 10]
    if not dots and not field.any() and np.count_nonzero(bar.sum(1) >= 29) >= 2:
        return "plain"
    return None


def observe(image, name):
    _, x, y, _ = name.split("-")
    low = classify(image >= 100, int(x), int(y))
    if low and low == classify(image >= 150, int(x), int(y)):
        return low
    return None
