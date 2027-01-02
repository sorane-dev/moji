"""Distinguish the doubled uprights of 韭 and their foot.

Look for the central air gap on a coarse grid. A closed counter means
the uprights meet an upper horizontal. Trace the baseline through the
gap and on both outer sides to tell a rise from a horizontal serif.
The tests on 韱 and 𧅱 are independent of the size of the central gap.
"""

import itertools
from collections import Counter

import cv2
import numpy as np

from .figure_grass import intervals


def voids(mask):
    return [
        (x, y, w, h)
        for x, y, w, h, n in cv2.connectedComponentsWithStats(np.uint8(~mask))[
            2
        ].tolist()[1:]
        if 4 <= w <= 32 and h >= 24 and n >= 0.67 * w * h and h >= w * 1.44
    ]


def gaps(mask, side, cy):
    side = int(side)
    d = max(6, side // 4)
    edges = intervals((mask[cy - d : cy + d].mean(axis=0) > 0.93)[None, :])[0]
    for (u, l), (r, v) in itertools.pairwise(edges):
        if l - u < 4 or v - r < 4 or not 4 <= r - l <= 31:
            continue
        if np.max(mask[cy - d : cy + d, l:r].sum(axis=1)) > 0.25 * (r - l):
            continue
        inner = mask[:, l:r].astype(np.float32).mean(axis=1)
        left = mask[:, l - 4 : l].mean(axis=1)
        right = mask[:, r : r + 4].mean(axis=1)
        matches = (inner < 0.35) & (left >= 0.75) & (right >= 0.75)
        a = cy
        while a > 0 and matches[a - 1]:
            a -= 1
        b = cy
        while b < len(matches) and matches[b]:
            b += 1
        if b - a >= max(17, side * 0.6) and b - a < side * 1.8:
            yield (l, a, r - l, b - a)


def find(m, p):
    x, y, h = p
    opts = [
        (
            abs(x - a - w * 0.5) + abs(y - b - d * 0.5) * 0.7 + abs(h - d) * 0.36,
            a,
            b,
            w,
            d,
        )
        for a, b, w, d in gaps(m, h, y)
        if abs(x - a - w * 0.5) < 21
    ]
    return min(opts)[1:] if opts else None


def arrangement(m, q):
    x, y, w, h = q
    return any(
        a <= x + w / 2 < a + ww and b <= y + h / 2 < b + hh for a, b, ww, hh in voids(m)
    )


def foot(m, q):
    x, y, w, h = q
    b = y + h
    # Trace the top edge of the foot stroke beyond the uprights.
    pts = []
    side = round(max(w * 0.88, 8))
    for a in range(max(0, x - 2 * side), min(m.shape[1], x + w + 2 * side)):
        if x - side <= a < x or x + w <= a < x + w + side:
            continue
        yrange = range(max(1, b - 7), min(m.shape[0], b + 10))
        hits = [j for j in yrange if m[j, a] and not m[j - 1, a]]
        if hits:
            pts.append((a, min(hits, key=lambda z: abs(z - b))))
    if len(pts) < 4:
        return None
    u, v = np.array(pts).T
    flat = sum(v == np.median(v)) / len(v)
    z = u - u.mean()
    slope = -z @ (v - v.mean()) / (z @ z)
    return round(slope, 3), round(flat, 2)


def reading(m, p):
    q = find(m, p)
    if q is None:
        return None
    t = arrangement(m, q)
    f = foot(m, q)
    if f is None:
        return None
    slope, flat = f
    if flat >= 0.67:
        base = "flat"
    elif slope >= 0.04:
        base = "rise"
    else:
        return None
    return ("joined" if t else "open") + "-" + base


def read(image, p):
    answers = Counter(reading(image >= k, p) for k in (92, 128, 165))
    top, n = answers.most_common(1)[0]
    return top if n >= 2 else None


def framing(mask):
    # 𧅱 and 𠬘 include two additional stems. Test the connection at
    # each end of the bar. Length alone misses an isolated left leg.
    choices = set()
    for label, a, b, dy in (("above", 93, 115, 9), ("below", 143, 159, -10)):
        hits = 0
        for y, spans in enumerate(intervals(mask[a:b]), a):
            for l, r in spans:
                if r - l < 96:
                    continue
                u, v = sorted((y, y + dy))
                posts = mask[u : v + 1].all(axis=0)
                if posts[l : l + 13].sum() >= 2 and posts[r - 13 : r].sum() >= 2:
                    hits += 1
        if hits >= 2:
            choices.add(label)
    return choices.pop() if len(choices) == 1 else None


def horizontal(mask, kind):
    if kind == "chive-frame":
        return framing(mask)
    if kind == "chive-blade":
        spans = [b - a for runs in intervals(mask[48:80]) for a, b in runs if a < 30]
        if len(spans) < 2:
            return None
        size = sorted(spans)[-2]
        if size >= 114:
            return "across"
        if 68 <= size <= 102:
            return "short"
    if kind == "chive-initial":
        runs = intervals(mask[23:46])
        if (
            sum(1 for row in runs for a, b in row if 67 <= a < 90 and 20 <= b - a <= 35)
            >= 2
        ):
            return "level"
    if (
        kind == "chive-centre"
        and sum(
            1
            for row in intervals(mask[86:116])
            for a, b in row
            if a < 26 and 35 < b - a < 64
        )
        >= 2
    ):
        return "link"
    if kind == "chive-head":
        runs = intervals(mask[14:39])
        if sum(1 for row in runs for a, b in row if a >= 42 and b - a >= 64) >= 2:
            return "level"
        # A left sweep climbs as we move from left to right.
        block = mask[14:42, 76:137]
        if block.any(axis=0).sum() >= 56:
            edge = block.argmax(axis=0)
            if np.median(edge[:15]) - np.median(edge[-15:]) >= 5:
                return "sloped"
    return None


LOCATIONS = {
    f"chive-{x}-{y}-{h}-{a}-{b}": (x, y, h)
    for x in range(32, 129, 16)
    for y in range(80, 129, 16)
    for h in range(32, 129, 16)
    for a in ("joined", "open")
    for b in ("flat", "rise")
}
EXPECTED = {k: k.split("-", 4)[-1] for k in LOCATIONS}
NAMES = {k: "韭の二本の縦画と底の横画" for k in LOCATIONS}
for prefix, desc, values in (
    ("chive-blade", "韱の横画と戈", ("across", "short")),
    ("chive-frame", "韭の外側の二本の縦画", ("above", "below")),
    ("chive-initial", "次の左上", ("level",)),
    ("chive-centre", "十の下の横画", ("link",)),
    ("chive-head", "韭の上の第一画", ("level", "sloped")),
):
    for value in values:
        key = prefix + "-" + value
        EXPECTED[key] = value
        NAMES[key] = desc


def observe(image, name):
    if name in LOCATIONS:
        return read(image, LOCATIONS[name])
    answers = Counter(
        horizontal(image >= k, name.rsplit("-", 1)[0]) for k in (92, 128, 165)
    )
    top, n = answers.most_common(1)[0]
    return top if n >= 2 else None
