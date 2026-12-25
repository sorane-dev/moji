"""Fit lines and curves to a learned Gothic probability image.

The network sets the stroke shape and extent. Simplification is local to
its continuous boundary. Reject an invalid contour or a change in structure
instead of repairing the character by replacing parts with generic strokes.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from outline import set_origin
from pan_codec import mini
from pan_plan import store
from pan_shapes import drawing
from pan_style import estimate, sheet
from prepare import render

METHODS = {
    # KAGE, Noto detail, Noto wide, Gaussian blur, fit tolerance, angle.
    "hard": (0.90, 0.10, 0.0, 0.85, 5.2, 0.035),
    "crisp": (0.75, 0.17, 0.08, 1.05, 6.8, 0.041),
    "cut": (0.62, 0.27, 0.11, 1.05, 8.5, 0.048),
    "joint": (0.52, 0.26, 0.22, 0.90, 5.6, 0.038),
    "blend": (0.4, 0.3, 0.3, 1.18, 6.5, 0.048),
    "sans": (0.20, 0.5, 0.30, 1.32, 6.5, 0.048),
    "wide": (0.0, 0.20, 0.80, 1.24, 5.8, 0.035),
    "tiny": (0.90, 0.10, 0.0, 0.9, 3.5, 0.022),
}


def field(source, key):
    cfg = METHODS[key]
    x = source["kage"].astype(np.float32) * cfg[0]
    x += source["quad"] * np.float32(cfg[1])
    if cfg[2]:
        x += cv2.resize(source["noto"], (256, 256), interpolation=cv2.INTER_CUBIC) * np.float32(cfg[2])
    return cv2.GaussianBlur(x, (0, 0), cfg[3], borderType=cv2.BORDER_CONSTANT)


def unit(x):
    return x / np.maximum(1.0e-6, np.linalg.norm(x, axis=1, keepdims=True))


def portion(k, raw):
    # RG contour indexes are exact even when RDP selected an early
    # vertex after the arbitrary cyclic origin.
    order = {int(p[0]) * 4096 + int(p[1]): i for i, p in enumerate(raw)}
    v = np.array([order[int(p[0]) * 4096 + int(p[1])] for p in k])
    length = (np.roll(v, -1) - v) % len(raw)
    if (length < 1).any() or length.sum() != len(raw):
        raise ValueError("retraced or degenerate ring")
    a = np.repeat(np.arange(len(k)), length)
    start = np.cumsum(length) - length
    t = (np.arange(len(a)) - start[a]) / length[a]
    return a, t, np.roll(raw, -v[0], axis=0)


def ring(raw, size, eps, axis):
    # RDP finds knots. Fit lines using only the interior of an interval
    # to avoid pulling the straight stem towards a rounded terminal.
    scale = 1000.0 / size
    pts = cv2.approxPolyDP(raw, eps / scale, True).reshape(-1, 2)
    if len(pts) < 3:
        raise ValueError("lost component")
    idx, t, all_xy = portion(pts, raw[:, 0])
    p = (pts + 0.5) * scale
    sample = (all_xy + 0.5) * scale
    mid = (t > 0.14) & (t < 0.86)
    chord = np.roll(p, -1, axis=0) - p
    n = len(p)
    length = np.linalg.norm(chord, axis=1)
    a = idx[mid]
    u = sample[mid]
    count = np.bincount(a, minlength=n)
    avg = np.stack([np.bincount(a, weights=col, minlength=n) for col in u.T], axis=1) / np.maximum(
        count[:, None], 1
    )
    avg[count < 2] = (p + 0.5 * chord)[count < 2]
    # Least-squares tangent, normalized in the direction of the chord.
    v = u - avg[a]
    along = (v * chord[a]).sum(1)
    tangent = np.stack([np.bincount(a, weights=col * along, minlength=n) for col in v.T], axis=1)
    tangent[count < 4] = chord[count < 4]
    direction = unit(tangent)
    wrong = (unit(chord) * direction).sum(1) < 0.94
    direction[wrong] = unit(chord)[wrong]
    follow = np.abs(direction) < axis + np.minimum(0.055, 2.4 / np.maximum(1, length[:, None]))
    align = follow.any(1) & (length > 10.0)
    direction[follow & align[:, None]] = 0
    direction = unit(direction)
    before = np.roll(direction, 1, axis=0)
    dot = (direction * before).sum(1)
    tangent = unit(direction + before)
    smooth = dot > 0.70
    prev = np.roll(avg, 1, axis=0)
    normal = np.column_stack((-direction[:, 1], direction[:, 0]))
    left = np.roll(normal, 1, axis=0)
    # Intersect supporting lines for corners. Limit movement at a junction
    # and reject shallow/ambiguous intersections.
    denom = (left * direction).sum(axis=1)
    shift = ((prev - avg) * left).sum(axis=1) / np.where(abs(denom) > 0.38, denom, 1.0)
    joint = avg + shift[:, None] * direction
    move = np.linalg.norm(joint - p, axis=1)
    ok = (~smooth) & (abs(denom) > 0.38) & (move < 2.35 * eps)
    p[ok] = joint[ok]
    # A smooth vertex on a straight edge shares its tangent exactly.
    straight = align & (length > 30.0)
    at = np.roll(straight, 1)
    tangent[at] = before[at]
    tangent[straight] = direction[straight]
    for j in (0, 1):
        keep = follow[:, j] & align
        p[keep, j] = avg[keep, j]
        p[(np.flatnonzero(keep) + 1) % n, j] = avg[keep, j]
    outgoing = np.where(smooth[:, None], tangent, direction)
    incoming = np.where(smooth[:, None], tangent, before)
    endpoint = np.roll(p, -1, axis=0)
    delta = endpoint - p
    span = np.linalg.norm(delta, axis=1)
    # A line is kept as a line. A curved run receives common tangents
    # with a bounded cubic handle on either side of each interior knot.
    curved = (smooth | np.roll(smooth, -1)) & ~straight & (span > eps)
    a = p + outgoing * span[:, None] * 0.335
    b = endpoint - np.roll(incoming, -1, axis=0) * span[:, None] * 0.335
    widths = 1 + 2 * curved.astype(np.int64)
    starts = np.cumsum(widths) - widths
    xy = np.empty((int(widths.sum()), 2))
    tags = np.full(len(xy), 2, dtype=np.uint8)
    tags[starts] = 1
    xy[starts] = p
    xy[starts[curved] + 1] = a[curved]
    xy[starts[curved] + 2] = b[curved]
    return tags, xy


def trace(inputs, name):
    signal = field(inputs, name)
    return fit(signal, *METHODS[name][-2:])


def fit(signal, eps, axis):
    size = 768
    smooth = cv2.resize(signal, (size, size), interpolation=cv2.INTER_CUBIC)
    regions, tree = cv2.findContours(
        (smooth >= 127.5).astype(np.uint8), cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
    )
    rings = []
    for poly in regions:
        if abs(cv2.contourArea(poly)) < 7:
            continue
        rings.append(ring(poly, size, eps, axis))
    if not rings:
        raise ValueError("no foreground")
    loops = drawing(rings)
    if not loops:
        raise ValueError("invalid structure")
    return loops


def input_at(data, i):
    return {n: data[n][i] for n in ("original", "release", "noto", "quad", "kage")}


def tiles(table, method):
    records = []
    chosen = []
    failed = Counter()
    for i in range(len(table["original"])):
        try:
            shape = trace(input_at(table, i), method)
            records.append(shape)
            chosen.append(i)
        except ValueError as e:
            failed[str(e)] += 1
    image = np.zeros_like(table["original"])
    if records:
        f, gids = mini(records)
        set_origin(f, 256)
        for i, gid in zip(chosen, gids, strict=True):
            image[i] = render(f, gid, 256, [])
    return image, chosen, dict(failed)


def run(root, part, methods):
    cv2.setNumThreads(1)
    start = monotonic()
    dest = root / "pan/style" / part
    dest.mkdir(exist_ok=True, parents=True)
    if part == "GJ":
        path = root / "pan/Gothic/GJ/transfer/00000.npz"
    else:
        path = dest / "tiles.npz"
    with np.load(path, allow_pickle=False) as z:
        table = dict(z)
    preview = {n: table[n] for n in ("original", "release", "target", "kage") if n in table}
    log = {}
    for name in methods:
        images, pick, bad = tiles(table, name)
        test = None
        if "target" in table and pick:
            test = estimate(images[pick], table["target"][pick], table["original"][pick])
        preview[name] = images
        log[name] = dict(selected=pick, failed=bad, metrics=test)
        print(
            name,
            len(pick),
            bad,
            {k: round(test[k], 5) for k in ("iou", "lost", "lost_original", "ink", "changed")}
            if test
            else "",
            round(monotonic() - start, 1),
            flush=True,
        )
    idx = [0, 6, 25, 11, 14, 19, 75, 131] if part == "GJ" else list(range(8))
    sheet(dest / "crisp.png", {k: v[idx] for k, v in preview.items()}, len(idx))
    store(dest / "crisp.json", log)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part")
    p.add_argument("--methods", nargs="+", default=["crisp", "cut", "blend", "sans", "wide"])
    run(**vars(p.parse_args()))
