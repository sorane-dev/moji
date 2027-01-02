"""Check direction above and below the first horizontal of 并 and 幷."""

import numpy as np

from .figure_grass import intervals

REGIONS = {
    "side": (88, 124, 53, 96),
    "left": (31, 65, 52, 96),
    "broad": (54, 111, 54, 98),
    "top": (61, 104, 40, 69),
    "middle": (71, 116, 78, 112),
    "inside": (98, 132, 83, 113),
    "dense": (70, 117, 104, 125),
    "low": (56, 112, 97, 124),
    "herb": (55, 112, 75, 107),
    "centre": (73, 95, 54, 90),
    "path": (86, 126, 51, 86),
    "high": (91, 129, 77, 100),
    "slim": (73, 95, 50, 85),
    "inner": (65, 113, 86, 115),
    "eight": (61, 111, 86, 114),
    "roof": (62, 114, 73, 110),
    "hat": (95, 125, 76, 109),
    "arch": (61, 107, 91, 116),
    "far": (104, 132, 53, 96),
    "bamboo": (52, 110, 84, 118),
    "rear": (47, 114, 103, 128),
    "tight": (96, 129, 101, 123),
    "verylow": (72, 118, 113, 132),
    "rightlow": (77, 121, 95, 125),
    "topright": (76, 120, 58, 82),
    "innerright": (101, 114, 84, 112),
    "innerleft": (58, 71, 84, 112),
    "steep": (110, 132, 74, 98),
    "crown": (87, 119, 88, 110),
}


def frame(mask, zone):
    x1, x2, y1, y2 = REGIONS[zone]
    pad = 8 if y2 - y1 > 25 else 7
    band = mask[y1 + pad : y2 - pad]
    cols = intervals((band.sum(axis=0) >= 0.77 * len(band))[None, :])[0]
    pos = [(l + r) // 2 for l, r in cols if 4 <= r - l <= 16]
    candidates = [
        (abs(l - x1) + abs(r - x2), l, r)
        for j, l in enumerate(pos)
        for r in pos[j + 1 :]
        if abs(l - x1) <= 21
        and abs(r - x2) <= 19
        and r - l >= (12 if zone in ("innerleft", "innerright") else 16)
    ]
    if not candidates:
        return None
    _, l, r = min(candidates)
    wing = min(15, (r - l) // 2)
    seg = mask[y1 - 9 : y1 + 10, l - wing : r + wing].sum(axis=1)
    hits = np.flatnonzero(seg >= 0.8 * seg.max())
    y = y1 - 9 + int(hits[0])
    seg = mask[y2 - 10 : y2 + 11, r - wing : r + wing].sum(axis=1)
    hits = np.flatnonzero(seg >= 0.92 * seg.max())
    b = y2 - 10 + int(hits[0])
    return l, r, y, b


def slope(mask, box):
    l, r, y, b = box
    h = min(21, max(11, int((b - y) * 0.60)))
    track = []
    limit = min((r - l) * 0.48, 15)
    for a, row in enumerate(intervals(mask[y - h : y - 2]), start=-h):
        pts = [
            (u + v) / 2
            for u, v in row
            if 3 <= v - u <= 19 and abs((u + v) / 2 - l) <= limit
        ]
        if len(pts) == 1:
            track.append((a, pts[0]))
    if len(track) < 5:
        return None
    dy, x = np.array(track).T
    return float(
        (dy - dy.mean()) @ (x - x.mean()) / ((dy - dy.mean()) @ (dy - dy.mean()))
    )


def bottom(mask, box):
    l, r, y, b = box
    cols = mask[y : b + 13, l + 4 : r - 4]
    row = cols[b - y - 8 :].sum(axis=1)
    if not row.size:
        return None
    if row.max() >= max(3, len(cols.T) - 1):
        return "flat"
    offset = min(11, (r - l) // 2 - 1)

    def positions(x):
        return np.flatnonzero(
            mask[max(y + 6, b - 16) : b + 16, x - 1 : x + 1].all(axis=1)
        ) + max(y + 6 - b, -16)

    a, c = positions(l - offset), positions(l + offset)
    if not (len(a) and len(c)):
        return None
    if a[0] - c[0] >= 2:
        return "rising"
    if abs(a[0] - c[0]) <= 1:
        return "flat"
    return None


def centre(mask, box, upper):
    l, r, y, b = box
    j = y if upper else b
    return (
        "separate" if (~mask[j : j + 6, l + 3 : r - 3]).sum(axis=1).min() else "joined"
    )


def peak(mask, box, upper):
    l, r, y, b = box
    j = y if upper else b
    c = (l + r) // 2
    n = mask[j - 6 : j - 1, c - 6 : c + 6].sum()
    if n >= 6:
        return "present"
    if n <= 1:
        return "absent"
    return None


def attachment(mask, box, cut):
    l, _, y, _ = box
    start = min(
        (u for row in intervals(mask[y : y + 5]) for u, v in row if u < l < v),
        default=None,
    )
    if start is None:
        return None
    return "joined" if start < cut else "separate"


CHECKS = {
    "first": (("left", "dot"), "横画の上の左側の画"),
    "second": (("flat", "rising"), "中央左の横画"),
    "top": (("separate", "joined"), "上段中央の切れ目"),
    "base": (("separate", "joined"), "下段中央の切れ目"),
    "above": (("present", "absent"), "上段中央の山"),
    "below": (("present", "absent"), "下段中央の山"),
    "lean": (("separate", "joined"), "左の縦画との接続"),
}
EXPECTED = {
    f"twin-{zone}-{kind}-{v}": v
    for zone in REGIONS
    for kind, (values, _) in CHECKS.items()
    for v in values
}
NAMES = {k: "并・幷の" + CHECKS[k.split("-")[2]][1] for k in EXPECTED}
EXPECTED["twin-eight-extra"] = "absent"
NAMES["twin-eight-extra"] = "荓の八の右払いの余分な横画"


def observe(image, name):
    mask = image >= 128
    if name == "twin-eight-extra":
        if mask[50:85, 88:151].sum() < 150:
            return None
        return (
            "present"
            if any(
                l <= 96 and r >= 108 and r - l >= 21
                for row in intervals(mask[46:65])
                for l, r in row
            )
            else "absent"
        )
    _, zone, kind, _ = name.split("-")
    box = frame(mask, zone)
    if box is None or box[3] - box[2] < 12:
        return None
    if kind == "first":
        val = slope(mask, box)
        if val is not None:
            if val <= -0.12:
                return "left"
            if val >= 0.06:
                return "dot"
        return None
    if kind == "second":
        return bottom(mask, box)
    if kind in ("top", "base"):
        return centre(mask, box, kind == "top")
    if kind in ("above", "below"):
        return peak(mask, box, kind == "above")
    return attachment(mask, box, 43 if zone == "side" else 78)
