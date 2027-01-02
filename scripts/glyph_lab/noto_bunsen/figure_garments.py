"""Secondary details in right-hand components beside 衤 at 160 ppem.

Apply only where the checklist specifies this layout. Detect a junction,
a counter or a stroke direction locally. No donor-specific paths or GIDs.
"""

import cv2
import numpy as np


def slots(mask, threshold):
    """Rows containing a continuous horizontal of at least threshold pixels."""
    yy, xx = np.diff(np.pad(mask.astype(np.uint8), ((0, 0), (1, 1))), axis=1).nonzero()
    return [
        (r, x, y)
        for r, (x, y) in zip(yy[::2], xx.reshape(-1, 2), strict=True)
        if y - x >= threshold
    ]


def components(ink):
    return cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)[2][
        1:
    ].tolist()


def bowl(ink):
    boxes = [
        (x, y, w, h, n)
        for x, y, w, h, n in components(~ink)
        if 66 <= x < 132 and 29 <= y < 42 and 10 <= w <= 60 and 7 <= h <= 26
    ]
    if len(boxes) == 1 and boxes[0][4] >= 190:
        return "closed"
    if not boxes and slots(ink[30:67, 69:151], 41):
        return "open"
    return None


def net(ink):
    windows = [
        w
        for x, y, w, h, n in components(~ink)
        if 60 <= x < 139 and 51 <= y <= 68 and w >= 8 and 8 <= h <= 30 and n > 65
    ]
    if len(windows) == 1 and windows[0] >= 43:
        return "one"
    if len(windows) == 3 and max(windows) <= 31:
        return "three"
    return None


def outward(ink):
    """The two marks on the sides of the central upright in 肖."""
    motion = []
    for crop in (ink[27:48, 66:100], ink[27:48, 121:157]):
        points = np.argwhere(crop)
        if len(points) < 50:
            return None
        first = points[points[:, 0] <= 6, 1]
        last = points[points[:, 0] >= 14, 1]
        if not len(first) or not len(last):
            return None
        motion.append(last.mean() - first.mean())
    a, b = motion
    if a < -2 and b > 2:
        return "out"
    if a > 2 and b < -2:
        return "in"
    return None


def strokes(ink):
    lines = [
        (x, y)
        for x, y, w, h, n in components(ink)
        if 70 <= x <= 140
        and 50 <= y <= 84
        and w >= 15
        and 4 <= h <= 15
        and w / h >= 1.5
        and n >= 60
    ]
    if len(lines) == 4 and sum(x < 110 for x, y in lines) == 2:
        return "four"
    if len(lines) < 2:
        return "few"
    return None


def full_bar(ink):
    lines = slots(ink[14:38, 68:157], 22)
    if len(lines) >= 2:
        return "bar"
    return "dots" if not lines and ink[16:37, 68:150].sum() > 95 else None


def folded(ink):
    sides = [len(slots(ink[29:45, l:r], 22)) for l, r in ((62, 105), (108, 149))]
    if min(sides) >= 2:
        return "both"
    if not max(sides):
        return "apart"
    return None


def lower_corner(ink):
    """Protrusion to the left of the rising stem in 延."""
    area = ink[99:140, 96:162]
    levels = slots(area, 39)
    if not levels:
        return None
    top = levels[0][0]
    if top < 11:
        return None
    stem = area[top - 11 : top - 5]
    if not stem.any(1).all():
        return None
    wall = np.median(stem.argmax(1))
    shift = wall - min(l for _, l, _ in levels)
    if shift >= 3:
        return "point"
    if shift <= 1:
        return "curve"
    return None


def foot(ink):
    area = ink[124:162, 78:116]
    levels = slots(area, 30)
    if not levels:
        return None
    y, x, _ = levels[0]
    if y < 9:
        return None
    edge = np.median(area[y - 9 : y - 4].argmax(1))
    bottom = area[levels[-1][0] + 1 :, :22]
    if edge - min(l for _, l, _ in levels) >= 3 and bottom.any(1).sum() <= 6:
        return "point"
    if abs(x - edge) < 2 and bottom.any(1).sum() >= 7:
        return "stem"
    return None


def bottom_bar(ink):
    """Check the bottom horizontal relative to its left post in 韋."""
    area = ink[100:134, 68:135]
    levels = slots(area, 35)
    if not levels:
        return None
    y = levels[-1][0]
    if y < 13:
        return None
    stem = area[y - 10 : y - 6, 8:]
    if not stem.any(1).all():
        return None
    left = 8 + np.median(stem.argmax(1))
    extension = left - np.median([l for r, l, _ in levels if r >= y - 4])
    # A flared corner drops below the rule and can look like a short bar.
    flared = area[y + 1 : y + 4, int(left) : int(left) + 6].sum() >= 6
    if extension >= 6 and not flared:
        return "through"
    if extension <= 4 or (flared and extension < 6):
        return "end"
    return None


def short_sweep(ink):
    """The first small fold of 幺 can have a flat shelf or a sloping dot."""
    middle = ink[46:71, 64:127]
    lines = slots(middle, 36)
    if len(lines) >= 2:
        return "level"
    if not lines and middle.sum() > 125:
        return "dot"
    return None


PROBES = {
    "right-xiao": (outward, "out", "肖の上部"),
    "right-yan": (lower_corner, "curve", "延の内側の左下"),
    "right-lu": (bowl, "closed", "彔の上部"),
    "right-chu": (foot, "stem", "出の左下"),
    "right-xu": (short_sweep, "dot", "畜の幺"),
    "right-xi": (strokes, "four", "犀の横画"),
    "right-wei": (bottom_bar, "through", "韋の下の横画"),
    "right-zeng": (full_bar, "bar", "曾の頭"),
    "right-mai": (net, "one", "賣の上の囲み"),
    "right-zhi": (folded, "both", "黹の上部"),
}
EXPECTED = {name: v[1] for name, v in PROBES.items()}
NAMES = {name: v[2] for name, v in PROBES.items()}


def observe(image, name):
    test = PROBES[name][0]
    value = test(image >= 100)
    if value and value == test(image >= 150):
        return value
    return None
