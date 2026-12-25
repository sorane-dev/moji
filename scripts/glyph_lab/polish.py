"""Propose vector edits from renderer residuals, then recompile them independently."""

import json
import subprocess

import numpy as np
from outline import compile_otf
from prepare import ROOT
from quality import SIZES

BINARY = ROOT / "target/release/examples/glyph_polish"


def update(
    batch,
    grid,
    residuals=None,
    *,
    simplify=0.0,
    angle=0.45,
    straighten=0.0,
    smoothing=0.18,
    damping=0.08,
    step=0.8,
    limit=0.23,
    iterations=12,
    binary=BINARY,
    canvas=None,
):
    n = len(batch["paths"])
    levels = []
    arrays = []
    for s, (weight, values) in [*(residuals or {}).items(), *(canvas or {}).items()]:
        if values.shape != (n, s, s) or np.isinf(values).any():
            raise ValueError("incorrect residual dimensions or values")
        levels.append([s, weight])
        arrays.append(values.reshape(n, -1))
    header = dict(
        **batch,
        grid=grid,
        levels=levels,
        canvas_levels=len(canvas or {}),
        simplify=simplify,
        angle=angle,
        straighten=straighten,
        smoothing=smoothing,
        damping=damping,
        step=step,
        limit=limit,
        iterations=iterations,
    )
    data = (json.dumps(header, allow_nan=False) + "\n").encode()
    if arrays:
        values = np.concatenate(arrays, axis=1)
        data += np.asarray(values, dtype="<f4").tobytes(order="C")
    paths = json.loads(subprocess.check_output([binary], input=data))
    if len(paths) != n or not all(isinstance(svg, str) and svg for svg in paths):
        raise ValueError("incomplete set of fitted outlines")
    return {"side": batch["side"], "paths": paths}


def evaluate(batch, grid, sizes=SIZES):
    return compile_otf(batch, sizes, font_args=["--upem", str(grid), "--no-simplify"])


def error(raw, current):
    if raw.shape != current.shape or raw.dtype != np.uint8 or current.dtype != np.uint8:
        raise ValueError("inconsistent coverage targets")
    return (raw.astype(np.float32) - current) / 255.0


def grades(target, tiles, outside):
    """Rank renderings only by the available observations and predictions."""
    from quality import metrics

    n = len(tiles[256])
    costs = np.zeros(n, np.int32)
    events = {}
    for s in SIZES:
        flags = np.zeros(n, np.int32)
        for i in range(n):
            rec = metrics(target[s][i], tiles[s][i])
            flags[i] = rec["changed"] + 4 * rec["lost"]
        for gid in outside[s]:
            flags[gid - 1] += 32
        events[s] = flags > 0
        costs += flags * {24: 1, 48: 2, 128: 4, 256: 8}[s]
    return costs, events


def likeness(truth, guess):
    return np.minimum(truth, guess).sum(axis=(1, 2)) / np.maximum(
        1, np.maximum(truth, guess).sum(axis=(1, 2))
    )


def proposal(target, current, events, force, margin, pull=1.0):
    """Linearize only the disputed pixels that can alter a region or a hole."""
    from repair import edits

    # Zero residuals penalize moving a boundary without pulling an already
    # fixed threshold crossing back towards the original trace.
    planes = {256: (1.0, pull * error(target[256], current[256]))}
    for s in SIZES:
        if not np.any(events[s]):
            continue
        sparse = np.full(current[s].shape, np.nan, np.float32)
        for i in np.flatnonzero(events[s]):
            for _, y, x, sign in edits(target[s][i], current[s][i]):
                goal = 127.5 + sign * margin
                sparse[i, y, x] = (goal - float(current[s][i, y, x])) / 255.0
        if s == 256:
            dense = planes[s][1]
            np.copyto(dense, sparse * 2, where=np.isfinite(sparse))
        else:
            planes[s] = (force * (256.0 / s) ** 2, sparse)
    return planes


def restore_topology(
    batch, grid, target, masks, over, *, force=6.0, rounds=6, pull=1.0
):
    """Recompile each proposal and keep per-glyph improvements at the observed scales."""
    costs, events = grades(target, masks, over)
    initial = likeness(target[256], masks[256])
    quality = initial.copy()
    paths = list(batch["paths"])
    accepted = np.zeros(len(paths), int)
    progress = [int(np.count_nonzero(costs))]
    indices = np.flatnonzero(costs)
    idx = indices.copy()
    trial = batch
    for turn in range(rounds):
        if not len(indices):
            break
        trial = {"side": batch["side"], "paths": [trial["paths"][j] for j in idx]}
        subset = {s: target[s][indices] for s in SIZES}
        adjustment = proposal(
            subset,
            {s: masks[s][idx] for s in SIZES},
            {s: events[s][idx] for s in SIZES},
            force,
            min(15.0, 1.5 * 1.7**turn),
            pull,
        )
        trial = update(trial, grid, adjustment, limit=0.25, step=0.95, iterations=18)
        masks, _, over = evaluate(trial, grid)
        now, events = grades(subset, masks, over)
        accuracy = likeness(subset[256], masks[256])
        for local, i in enumerate(indices):
            if accuracy[local] >= initial[i] - 0.0015 and (
                now[local],
                -accuracy[local],
            ) < (costs[i], -quality[i]):
                paths[i] = trial["paths"][local]
                costs[i] = now[local]
                quality[i] = accuracy[local]
                accepted[i] = turn + 1
        idx = np.flatnonzero((costs[indices] > 0) & (now > 0))
        indices = indices[idx]
        progress.append(int(np.count_nonzero(costs)))
    return {"side": batch["side"], "paths": paths}, accepted, progress


def fit(initial, raw, grid=4096, *, tolerance=0.0, straight=0.0, steps=3):
    """Fit a boundary at the original scale without referring to other sizes."""
    current = (
        update(initial, grid, simplify=tolerance, straighten=straight)
        if tolerance or straight
        else initial
    )
    best = np.zeros(len(raw))
    paths = list(initial["paths"])
    for i in range(steps + 1):
        masks, _, over = evaluate(current, grid, (256,))
        quality = likeness(raw, masks[256])
        for gid in over[256]:
            quality[gid - 1] = 0
        for j in np.flatnonzero(quality > best):
            paths[j] = current["paths"][j]
        best = np.maximum(best, quality)
        if i < steps:
            current = update(current, grid, {256: (1.0, error(raw, masks[256]))})
    return {"paths": paths, "side": initial["side"]}


def pinned_planes(
    target, masks, events, pins, *, margin, pull=0.15, band=4, force=160.0
):
    """Keep earlier threshold corrections active, even after a neighbour flips.

    A pinned pixel constrains the sign of coverage minus half, not its exact
    value. A zero residual at a nearby critical pixel resists collateral moves.
    """
    from critical import sensitive, windows
    from repair import edits

    planes = {}
    for s, mask in masks.items():
        truth = target[s]
        for j in np.flatnonzero(events[s]):
            for _, row, col, _ in edits(truth[j], mask[j]):
                pins[s][j, row, col] = True
        plane = np.full(mask.shape, np.nan, np.float32)
        if band:
            near = np.where(
                (np.abs(mask - 127.5) < band) & ((mask >= 128) == (truth >= 128))
            )
            if len(near[0]):
                guard = sensitive(windows(mask, near))
                plane[tuple(x[guard] for x in near)] = 0.0
        where = pins[s]
        sign = np.where(truth[where] >= 128, 1.0, -1.0)
        hinge = np.maximum(0.0, (127.5 - mask[where]) * sign + margin)
        plane[where] = sign * hinge / 255.0
        if s == 256:
            dense = pull * error(truth, mask)
            np.copyto(dense, 3.0 * plane, where=np.isfinite(plane))
            planes[s] = (1.0, dense)
        else:
            planes[s] = (force * (256.0 / s) ** 2, plane)
    return planes


def pin_unresolved(batch, grid, target, *, rounds=12, max_loss=0.0015):
    """Retry oscillating cases only. Preserve the original fidelity budget."""
    masks, _, outside = evaluate(batch, grid)
    best, _ = grades(target, masks, outside)
    initial = likeness(target[256], masks[256])
    quality = initial.copy()
    indices = np.flatnonzero(best)
    result = {"side": batch["side"], "paths": list(batch["paths"])}
    changes = np.zeros(len(best), int)
    for attempt, (margin, step, band) in enumerate(((1.0, 1.25, 4), (3.0, 0.95, 0))):
        indices = indices[best[indices] > 0]
        if not len(indices):
            break
        subset = {s: target[s][indices] for s in SIZES}
        trial = {"side": batch["side"], "paths": [batch["paths"][j] for j in indices]}
        pins = {s: np.zeros_like(v, bool) for s, v in subset.items()}
        for turn in range(rounds + 1):
            tiles, _, outside = evaluate(trial, grid)
            cost, events = grades(subset, tiles, outside)
            native = likeness(subset[256], tiles[256])
            for j, i in enumerate(indices):
                if native[j] >= initial[i] - max_loss and (cost[j], -native[j]) < (
                    best[i],
                    -quality[i],
                ):
                    result["paths"][i] = trial["paths"][j]
                    changes[i] = attempt * rounds + turn
                    best[i] = cost[j]
                    quality[i] = native[j]
            if turn < rounds:
                planes = pinned_planes(
                    subset,
                    tiles,
                    events,
                    pins,
                    margin=margin,
                    pull=0.15 * 0.95 / step,
                    band=band,
                )
                trial = update(
                    trial, grid, planes, step=step, limit=0.25, iterations=24
                )
    return result, changes
