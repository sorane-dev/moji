"""Recover small gaps from the supplied 512px sample or split local curves.

Only revisit an outline with a measured conflict. A retry must satisfy every
observed size, respect the original native IoU budget and fit within the em.
Neither an identifier nor the reference font is available to this module.
"""

from itertools import pairwise
from math import ceil, dist

import numpy as np
from contours import load_edge
from cross_size import EXTRA, GRID
from fontTools.misc.bezierTools import splitCubicAtT
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from outline import trace
from polish import error, evaluate, likeness, pinned_planes, update
from quality import SIZES, metrics
from scale_collect import LIMIT, PANELS, choose_levels, necessary_pixels
from subpixel import predict

SIZE = 2048
PROFILES = {"precise10": (*SIZES, *EXTRA), "precise13": PANELS}
MARGINS = (0.12, 0.4, 0.9)
ANGLES = ((0.3, 0.50), (0.1, 0.46), (0.5, 0.54))
ROUNDS = 19


def pieces(path, side, span, where):
    """Subdivide only curves overlapping a disputed observation."""
    if span <= 0 or side <= 0:
        raise ValueError("expected positive step")
    pen = RecordingPen()
    parse_path(path, pen)
    result = SVGPathPen(None)
    unit = 10 * side / 256
    # Input tuples are upright rows and columns. The SVG uses y pointing up.
    boxes = []
    for s, y, x in where:
        extent = side * 10 / s
        boxes.append(
            (
                x * extent - unit,
                (s - y - 1) * extent - unit,
                (x + 1) * extent + unit,
                (s - y) * extent + unit,
            )
        )
    for op, points in pen.value:
        if op == "moveTo":
            prev = points[0]
            result.moveTo(prev)
        elif op in ("lineTo", "curveTo"):
            array = (prev, *points)
            xs, ys = zip(*array, strict=True)
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            active = any(
                x0 <= d and a <= x1 and y0 <= e and b <= y1 for a, b, d, e in boxes
            )
            length = sum(dist(a, b) for a, b in pairwise(array))
            n = ceil(length / (span * unit)) if active else 1
            if n <= 1:
                getattr(result, op)(*points)
            elif op == "curveTo":
                for part in splitCubicAtT(*array, *[k / n for k in range(1, n)]):
                    result.curveTo(*part[1:])
            else:
                for k in range(1, n):
                    result.lineTo(
                        tuple(a + (b - a) * k / n for a, b in zip(*array, strict=True))
                    )
                result.lineTo(points[0])
            prev = points[-1]
        elif op == "closePath":
            result.closePath()
        else:
            raise ValueError("expected a cubic outline")
    return result.getCommands()


def measure(path, targets):
    this = {"paths": [path], "side": SIZE}
    masks, _, over = evaluate(this, GRID, tuple(targets))
    bad = set()
    for s in targets:
        if over[s] or metrics(targets[s][0], masks[s][0])["changed"]:
            bad.add(s)
    native = float(likeness(targets[256], masks[256])[0])
    return masks, bad, native


def sites(targets, masks, bad):
    return [
        (s, y, x)
        for s in sorted(bad)
        for y, x in necessary_pixels(targets[s][0], masks[s][0])
    ]


def trace_fine(ink, angle, threshold):
    return trace(ink, 1, ("-k", str(threshold), "-a", str(angle), "-O", "0.13"))


def sharpen(path, targets, steps=3):
    """Fit grayscale at both native sizes before any structure correction."""
    best = (-np.inf, path)
    batch = {"side": SIZE, "paths": [path]}
    for i in range(steps + 1):
        masks, _, over = evaluate(batch, GRID, (256, 512))
        score = sum(float(likeness(targets[s], masks[s])[0]) for s in masks)
        if score > best[0] and not any(over.values()):
            best = score, batch["paths"][0]
        if i < steps:
            fields = {
                s: (1.0 if s == 256 else 0.6, error(targets[s], masks[s]))
                for s in masks
            }
            batch = update(batch, GRID, fields, limit=0.16, smoothing=0.1, damping=0.04)
    return best[1]


def solve(path, targets, minimum, margin, rounds=ROUNDS):
    trial = {"side": SIZE, "paths": [path]}
    pins = {s: np.zeros((1, s, s), bool) for s in PANELS}
    for turn in range(rounds + 1):
        current = trial["paths"][0]
        masks, bad, native = measure(current, targets)
        if not bad and native >= minimum:
            return current, turn
        if turn == rounds:
            break
        active = {s: np.array([s in bad]) for s in PANELS}
        for s, y, x in sites(targets, masks, bad):
            pins[s][0, y, x] = True
        keys = choose_levels(pins, active, turn)
        # Persist successful sign constraints and keep the other eight grids
        # out of this step's numerical system when they have no active pins.
        fields = pinned_planes(
            targets,
            {s: masks[s] for s in keys},
            {s: np.zeros(1, bool) for s in keys},
            pins,
            margin=min(3.0, margin * 1.12**turn),
            pull=0.18 if bad else 0.75,
            band=0,
            force=350.0,
        )
        trial = update(
            trial,
            GRID,
            fields,
            limit=0.28,
            step=1.0,
            iterations=20,
            damping=0.045,
            smoothing=0.08,
        )
    return None, rounds


def recover(path, targets, incoming, params):
    """Only accept a full success. Keep unresolved contours byte-for-byte."""
    if (
        set(targets) != set(PANELS) and set(targets) != set(PROFILES["precise10"])
    ) or any(x.shape != (1, s, s) or x.dtype != np.uint8 for s, x in targets.items()):
        raise ValueError("expected observed images at every declared size")
    masks, bad, native = measure(path, targets)
    if not bad:
        return path, "original"
    viewed = evaluate({"side": SIZE, "paths": [incoming]}, GRID, (256,))[0][256]
    minimum = max(float(likeness(targets[256], viewed)[0]) - LIMIT, native - LIMIT)
    dispute = sites(targets, masks, bad)
    high = predict(targets[512][0], params)

    def localized():
        for margin, span in zip(MARGINS, (2.0, 0.85, 4.0), strict=True):
            yield "local", pieces(path, SIZE, span, dispute), margin

    def refined():
        for margin, (a, k) in zip(MARGINS, ANGLES, strict=True):
            start = sharpen(trace_fine(high, a, k), targets)
            yield "fine", start, margin

    first, second = (refined, localized) if 512 in bad else (localized, refined)
    for stage in (first, second):
        for j, (source, seed, margin) in enumerate(stage()):
            proposal, steps = solve(seed, targets, minimum, margin)
            if proposal is not None:
                return proposal, f"{source}-{j}-{steps}"
    return path, "unresolved"


def model(root):
    meta, weights = load_edge(root / "edge512.npz")
    if meta["side"] != 512 or meta["factor"] * 512 != SIZE or meta["editor"]:
        raise ValueError("expected a native 512px edge network")
    return weights


def retry(root, batch, incoming, ids, fetch):
    if any(ob["side"] != SIZE for ob in (batch, incoming)) or len(
        batch["paths"]
    ) != len(incoming["paths"]):
        raise ValueError("changed order or units")
    params = model(root)
    paths = list(batch["paths"])
    log = {}
    for i in ids:
        if not 0 <= i < len(paths) or int(i) in log:
            raise ValueError("invalid retry list")
        paths[i], mode = recover(paths[i], fetch(i), incoming["paths"][i], params)
        log[int(i)] = mode
    return {"side": SIZE, "paths": paths}, log
