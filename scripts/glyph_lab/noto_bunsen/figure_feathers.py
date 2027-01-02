"""Distinguish sweeps, dots, joined bars and detached bars inside 羽.

The checklist contains a coarse location, not a glyph template. In the
160 ppem impression locate both posts and both roofs first. Read the
direction of each upper stroke inside its own measured compartment.
Use a separate stroke count for the groups of three hooks in 𧢯 and 𩙣.
"""

from collections import Counter

import cv2
import numpy as np


def posts(mask):
    vertical = cv2.morphologyEx(
        mask.astype("uint8"),
        cv2.MORPH_OPEN,
        np.ones((15, 4), "uint8"),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    for x, y, w, h, n in cv2.connectedComponentsWithStats(vertical)[2].tolist()[1:]:
        if w > 25 or h < 18 or n < h * 4:
            continue
        a = mask[y : y + min(h, 33), max(x - 2, 0) : x + w].sum(axis=0)
        pool = np.flatnonzero(a >= max(a) * 0.945)
        edge = max(x - 2, 0) + int(pool[0])  # inner side of stem
        yield edge, y, h


def top_ends(mask, x, y, d):
    offset = max(1, y - 5)
    r = mask[offset : y + 23, max(1, x - round(0.47 * d)) : x - max(2, round(0.17 * d))]
    if not r.size:
        return []
    ok = r.mean(axis=1) > 0.855
    bounds = np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2)
    return [int(b) + offset for a, b in bounds if 2 <= b - a <= 12]


def blocks(mask):
    stems = sorted(posts(mask))
    for j, (x, y, h) in enumerate(stems):
        for u, v, k in stems[j + 1 :]:
            d = u - x
            if abs(y - v) > 27 or not 20 <= d <= 82 or x < 0.69 * d:
                continue
            pool = []
            for a in top_ends(mask, x, max(y, v), d):
                for b in top_ends(mask, u, max(y, v), d):
                    if abs(a - b) > 7:
                        continue
                    he = min(y + h - a, v + k - b)
                    if he < 14:
                        continue
                    cost = abs(a - b) + 0.41 * abs((a + b) * 0.5 - max(y, v) - 9)
                    pool.append((cost, (x, a, u, b, he)))
            if pool:
                yield min(pool)[1]


def pick(m, r):
    left, y, d, h = r

    def score(a):
        x, t, u, v, k = a
        return (
            abs(x - left)
            + 0.7 * abs((u - x) - d)
            + 0.4 * abs(k - h)
            + abs(t - y)
            + 0.4 * abs(t - v)
        )

    opts = sorted(
        (score(a), a)
        for a in blocks(m)
        if abs(a[0] - left) <= 25
        and abs(a[1] - y) <= 23
        and abs(a[-1] - h) <= 31
        and abs(a[2] - a[0] - d) <= 24
    )
    if not opts:
        return None
    return opts[0][1]


def slopes(mask, x, t, d, h):
    clip = mask[
        t : t + round(h * 0.87), max(0, x - round(d * 0.59)) : x - round(d * 0.175)
    ][:, ::-1]
    cols, rows = np.nonzero(
        np.diff(np.pad(clip, ((1, 1), (0, 0))), axis=0).T
    )  # columns, runs
    p = cols[::2]
    a, b = rows[::2], rows[1::2]
    z = (a + b - 1) * 0.5 / h

    def measure(lower, upper):
        m = (lower < z) & (z < upper)
        if not np.any(m):
            return None
        v, u = p[m], z[m]
        if np.ptp(v) < max(3, 0.110 * d):
            return None
        # The median pairwise slope tolerates the serif or an unrelated
        # stroke entering the window on one side. Skip very short baselines.
        di = v[:, None] - v
        good = di >= max(2, round(d * 0.092))
        if not good.any():
            return None
        return round(float(np.median(((u[:, None] - u)[good] / di[good]) * d)), 3)

    return measure(0.046, 0.418), measure(0.43, 0.856)


def side(mask, x, t, d, h):
    slots = mask[t + 1 : t + round(h * 0.91), x - round(0.59 * d) : x - round(0.20 * d)]
    turns = np.count_nonzero(np.diff(np.pad(slots, ((1, 1), (0, 0))), axis=0), axis=0)
    if (turns >= 4).sum() < 4:
        return None
    band = mask[t : t + round(h * 0.91), x - round(d * 0.56) : x - round(d * 0.2)].all(
        axis=1
    )
    runs = np.flatnonzero(np.diff(np.r_[False, band, False])).reshape(-1, 2)
    if sum(b - a >= 2 for a, b in runs) == 2:
        gap = mask[t + 4 : t + round(h * 0.82), x - min(11, round(d * 0.24)) : x]
        if (~gap.any(axis=0)).sum() >= 2:
            return "open"
    first, second = slopes(mask, x, t, d, h)
    if first is None:
        return None
    if first < -0.095:
        return "dots"
    if first > 0.115:
        return "sweeps"
    if abs(first) < 0.085 and second is not None and abs(second) < 0.18:
        return "bars"
    return None


def group(mask):
    """Read the three hooks, using the two overlapping pairs to place them."""
    p = pick(mask, (32, 112, 24, 48))
    q = pick(mask, (56, 112, 24, 48))
    if not (p and q and p[2] == q[0]):
        return None
    values = []
    for x, t, d, h in (
        (p[0], p[1], p[2] - p[0], p[4]),
        (q[0], q[1], q[2] - q[0], q[4]),
        (q[2], q[3], q[2] - q[0], q[4]),
    ):
        if side(mask, x, t, d, h) != "sweeps":
            return None
        window = mask[
            t : t + round(0.80 * h), x - round(0.59 * d) : x - round(0.22 * d)
        ]
        n = (
            np.count_nonzero(np.diff(np.pad(window, ((1, 1), (0, 0))), axis=0), axis=0)
            // 2
        )
        if n.size == 0:
            return None
        values.append(str(int(np.median(n))))
    return values[0] if len(set(values)) == 1 else "mixed"


def wing_hook(m, x, y, h, d):
    """Look for a sustained left extension that starts near the foot of the stem."""
    pad = min(18, max(7, round(0.24 * d)))
    z = y + h
    y0 = z - max(8, min(26, round(h * 0.38)))
    patch = m[y0:z, x - pad : x + 5]
    widths = np.minimum.accumulate(patch[:, ::-1], axis=1).sum(axis=1)
    v = np.maximum(0, widths - 5)
    step = v >= max(6, round(pad * 0.69))
    valid = step[1:] & step[:-1]
    starts = np.flatnonzero(np.diff(np.r_[False, valid, False])).reshape(-1, 2)
    for a, b in starts:
        cy = (a + y0 - y) / h
        if a and 0.700 <= cy <= 0.94:
            return True
    return False


def read(mask, place, endings=False):
    if place == "group":
        return group(mask)
    if place == "single":
        for x, y, h in posts(mask):
            if 117 <= x <= 151 and y < 40 and h > 100:
                for t in top_ends(mask, x, y, 69):
                    return side(mask, x, t, 69, y + h - t)
        return None
    p = pick(mask, place)
    if not p:
        return None
    x, t, u, b, h = p
    if endings:
        one = wing_hook(mask, x, t, h, u - x)
        two = wing_hook(mask, u, b, h, u - x)
        if one != two:
            return "mixed"
        return "hooked" if one else "straight"
    left = side(mask, x, t, u - x, h)
    right = side(mask, u, b, u - x, h)
    if left is None or right is None:
        return None
    return left if left == right else "mixed"


# Horizontal and vertical position of the left hook, pitch and height,
# snapped to a 16 px grid (24 px for height).
SHAPES = ("sweeps", "dots", "bars", "open", "straight", "hooked")
LOCATIONS = {
    f"wing-{x}-{y}-{d}-{h}-{k}": (x, y, d, h)
    for x in range(32, 113, 16)
    for y in range(32, 129, 16)
    for d in (32, 48, 64)
    for h in (24, 48, 72, 96, 120)
    for k in SHAPES
}
LOCATIONS.update(
    {"wing-group-3": "group", "wing-group-2": "group", "wing-single-sweeps": "single"}
)
EXPECTED = {k: k.rsplit("-", 1)[-1] for k in LOCATIONS}
NAMES = {
    k: (
        "三つの鉤それぞれの左払いの数"
        if p == "group"
        else "習の片側にある二本の左払い"
        if p == "single"
        else "羽の左右の内側の画"
    )
    for k, p in LOCATIONS.items()
}


NAMES.update(
    {
        k: "羽の左右の縦画の下端"
        for k in LOCATIONS
        if k.endswith(("-straight", "-hooked"))
    }
)


def observe(image, name):
    choices = Counter(
        read(image >= level, LOCATIONS[name], name.endswith(("-straight", "-hooked")))
        for level in (90, 124, 165)
    )
    value, n = choices.most_common(1)[0]
    return value if n >= 2 else None
