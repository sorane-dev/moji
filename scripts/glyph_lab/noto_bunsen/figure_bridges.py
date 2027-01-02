"""Read the lower strokes of 異 and 暴 around an approximate crossing.

Locate counters from the raster alone. Separate a mid-bar with a serif,
a plain horizontal, a break between closed posts and a break open above.
All coordinates are approximate window centres in the 160 ppem proof.
"""

import cv2
import numpy as np

DESCRIPTION = {
    "joined": "上につながる縦画二本、中央は平らな横画",
    "peak": "上につながる縦画二本、中央の横画にうろこ",
    "interrupted": "上につながる縦画二本、中央で横画を切る",
    "open": "縦画二本は上から離し、中央で横画を切る",
    "through": "田の中央の縦画を下の横画まで通し、左右に空きを一つずつ置く",
    "loose": "縦画二本が上から離れているか、片方しかつながっていない",
}
EXPECTED = {
    f"bridge-{x}-{y}-{kind}": kind
    for x in range(40, 137, 8)
    for y in range(48, 137, 8)
    for kind in ("joined", "peak", "interrupted", "open", "through")
}
NAMES = {k: "共の縦画と中央の横画" for k in EXPECTED}


def cells(mask):
    for x, y, w, h, area in cv2.connectedComponentsWithStats(
        (~mask).astype(np.uint8), connectivity=8
    )[2].tolist()[1:]:
        if x and y and w >= 10 and h >= 5:
            yield x, y, w, h, area * 100 // (w * h)


def through(mask, cx, cy):
    boxes = [
        (x, y, w, h)
        for x, y, w, h, ratio in cells(mask)
        if abs(y + h / 2 - cy) <= 12
        and abs(x + w / 2 - cx) <= 29
        and 15 <= h <= 31
        and ratio >= 96
    ]
    if len(boxes) != 2:
        return None
    (x, y, w, h), (u, v, s, d) = sorted(boxes)
    if abs(y - v) > 3 or abs(w - s) > 5 or abs(h - d) > 3 or not 5 <= u - x - w <= 14:
        return None
    # No accidental contact between the outer posts and the lower edge of 田.
    if any(
        abs(a + b / 2 - cx) < 27 and 0 <= y - t - l <= 10 and l >= 10
        for a, t, b, l, _ in cells(mask)
    ):
        return None
    if mask[y - 27 : y + h, x + w : u].all(0).sum() >= 3:
        return "through"
    return None


def split(mask, cx, cy):
    # A white passage from above through the break. Require ink on
    # either side of it, and the continuous lowest bar under the gap.
    section = mask[cy - 12 : cy + 36, cx - 20 : cx + 21]
    if not section[12:].all(axis=1).any():
        return False
    for row in section[:24]:
        if row.sum() < 25:
            continue
        gaps = np.flatnonzero(~row)
        if 1 <= len(gaps) <= 11 and 11 <= gaps[0] and gaps[-1] <= 33:
            return True
    return False


def classify(mask, cx, cy):
    boxes = [
        (x, y, w, h, r)
        for x, y, w, h, r in cells(mask)
        if abs(x + w / 2 - cx) <= 12 and w <= 52 and abs(y + h / 2 - cy) <= 28
    ]
    plain = []
    tall = False
    for x, y, w, h, r in boxes:
        if 22 <= h <= 42 and abs(y + h / 2 - cy) <= 10 and 65 <= r <= 94:
            tall = True
        if abs(y + h - cy) > 11:
            continue
        for a, b, s, t, q in boxes:
            gap = b - y - h
            if not (
                abs(x - a) <= 3
                and abs(s - w) <= 4
                and 2 <= gap <= 8
                and q >= 96
                and r >= 70
            ):
                continue
            cost = abs(x + w / 2 - cx) + 2 * abs(y + h + gap / 2 - cy)
            plain.append((cost, "joined" if r >= 97 else "peak"))
    if plain:
        return min(plain)[1]
    if tall:
        return "interrupted"
    if split(mask, cx, cy) and not any(
        y >= cy - 7 and r >= 90 for _, y, _, _, r in boxes
    ):
        return "open"
    if any(y >= cy - 7 and r >= 90 for _, y, _, _, r in boxes):
        return "loose"
    return None


def observe(image, name):
    _, x, y, kind = name.split("-")
    probe = through if kind == "through" else classify
    low = probe(image >= 100, int(x), int(y))
    if low and low == probe(image >= 150, int(x), int(y)):
        return low
    return None
