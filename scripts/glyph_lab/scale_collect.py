"""Recover one CFF outline with a bounded set of additional observations.

The caller supplies only requested images. No score here can depend on an
unrequested target. Where no observed component or counter changes, reuse the
incoming outline exactly. A correction must preserve all four main grids.
"""

import itertools

import numpy as np
from cross_size import EXTRA, GRID
from polish import evaluate, likeness, pinned_planes, update
from quality import SIZES, metrics
from scale_sensors import SMALL

AUX = (*SMALL, *EXTRA)
PANELS = (*SIZES, *AUX)
BLOCK = 56
LIMIT = 0.0015
ATTEMPTS = 14
# Maximum length of an edge before a retry, threshold margin,
# native attraction, and weight of a local sign constraint.
PASSES = ((None, 0.25, 0.15, 160.0), (6, 0.5, 0.25, 300.0), (3, 0.05, 0.35, 620.0))


def get_observations(primary, requested, fetched):
    n = len(primary[256])
    if (
        set(primary) != set(SIZES)
        or not n
        or set(requested) != set(AUX)
        or set(fetched) != set(AUX)
    ):
        raise ValueError("missing observations or unexpected sizes")
    table = {}
    for s in PANELS:
        full = s in SIZES
        ids = np.arange(n) if full else requested[s]
        raw = primary[s] if full else fetched[s]
        if (
            ids.ndim != 1
            or not np.issubdtype(ids.dtype, np.integer)
            or np.any(ids < 0)
            or np.any(ids >= n)
            or len(ids) != len(np.unique(ids))
        ):
            raise ValueError("duplicate or invalid observations")
        if raw.dtype != np.uint8 or raw.shape != (len(ids), s, s):
            raise ValueError("not the requested observations")
        table[s] = dict(zip(ids, raw, strict=True))
    return table


def score(observed, ids, tiles, over):
    cost = np.zeros(len(ids), np.int64)
    locked = np.zeros(len(ids), np.int64)
    flags = {}
    for s, values in tiles.items():
        active = np.zeros(len(ids), bool)
        weight = 2 if s in EXTRA else 1
        for local, i in enumerate(ids):
            if i not in observed[s]:
                continue
            m = metrics(observed[s][i], values[local])
            if m["changed"]:
                active[local] = True
                if s in SIZES:
                    locked[local] += 1
                cost[local] += weight + 10 * m["lost"]
        for gid in over[s]:
            if ids[gid - 1] in observed[s]:
                locked[gid - 1] += 64
        flags[s] = active
    native = likeness(np.stack([observed[256][i] for i in ids]), tiles[256])
    return cost, locked, flags, native


def subdivide(path, side, span):
    """Localize displacements by splitting long curves without changing shape."""
    from math import ceil, dist

    from fontTools.misc.bezierTools import splitCubicAtT
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    if side <= 0 or span <= 0:
        raise ValueError("positive grid and split interval required")
    unit = 10 * side / 256
    src = RecordingPen()
    parse_path(path, src)
    output = SVGPathPen(None)
    for op, args in src.value:
        if op == "moveTo":
            prev = args[0]
            output.moveTo(prev)
        elif op == "lineTo":
            goal = args[0]
            n = max(1, ceil(dist(prev, goal) / (unit * span)))
            for i in range(1, n):
                output.lineTo(
                    tuple(a + (b - a) * i / n for a, b in zip(prev, goal, strict=True))
                )
            output.lineTo(goal)
            prev = goal
        elif op == "curveTo":
            v = (prev, *args)
            n = max(
                1,
                ceil(sum(dist(a, b) for a, b in itertools.pairwise(v)) / (unit * span)),
            )
            for part in (
                splitCubicAtT(*v, *[i / n for i in range(1, n)]) if n > 1 else (v,)
            ):
                output.curveTo(*part[1:])
            prev = args[-1]
        elif op == "closePath":
            output.closePath()
        else:
            raise ValueError("expected closed cubic paths")
    return output.getCommands()


def choose_levels(pins, flags, turn):
    # The compiled solver accepts eight grids per iteration. Only positions
    # pinned earlier or disputed now require a row in its linear system.
    levels = [s for s in PANELS if s != 256 and (flags[s].any() or pins[s].any())]
    levels.sort(
        key=lambda s: (not flags[s].any(), s not in SIZES, -np.count_nonzero(flags[s]))
    )
    if len(levels) > 7:
        # Vary the least urgent level on subsequent iterations.
        levels = levels[:6] + [levels[6 + (turn % (len(levels) - 6))]]
    return (256, *levels)


def necessary_pixels(target, mask):
    """Remove unnecessary sign constraints, starting with expensive flips."""
    y, x = np.where((target >= 128) != (mask >= 128))
    if len(y) > 24:
        from repair import edits

        return [(a, b) for _, a, b, _ in edits(target, mask)]
    costs = np.abs(mask[y, x].astype(float) - 127.5)
    trial = target.copy()
    required = []
    for k in np.argsort(-costs, kind="stable"):
        pt = (y[k], x[k])
        trial[pt] = mask[pt]
        if metrics(target, trial)["changed"]:
            trial[pt] = target[pt]
            required.append(pt)
    return required


def groups(pins, flags, turn):
    """Group independent projections, never drop levels to serve a neighbour.

    The Rust least-squares solve accepts at most eight levels. Each glyph
    first picks its own active set. We can combine any rows whose union fits
    as absent residuals are NaN. Keep the summation order canonical too.
    """
    active = {s: (flags[s] | pins[s].any(axis=(1, 2))) for s in PANELS if s != 256}
    blocks = []
    for j in range(len(flags[256])):
        want = {s for s in active if active[s][j]}
        if len(want) > 7:

            def local(d, j=j):
                return {s: v[j : j + 1] for s, v in d.items()}

            want = set(choose_levels(local(pins), local(flags), turn)) - {256}
        for levels, rows in blocks:
            if len(want | levels) <= 7:
                levels.update(want)
                rows.append(j)
                break
        else:
            blocks.append((want, [j]))
    for levels, rows in blocks:
        yield (256, *(s for s in PANELS if s in levels)), np.asarray(rows, int)


def advance(batch, ids, tiles, flags, pins, observed, turn, attempt):
    paths = list(batch["paths"])
    for keys, rows in groups(pins, flags, turn):
        if len(rows) == len(ids):
            return block_step(
                batch, ids, tiles, flags, pins, observed, turn, attempt, keys
            )
        one = {"side": batch["side"], "paths": [paths[j] for j in rows]}
        anchors = {s: pins[s][rows] for s in keys}
        value = block_step(
            one,
            ids[rows],
            {s: tiles[s][rows] for s in keys},
            {s: flags[s][rows] for s in keys},
            anchors,
            observed,
            turn,
            attempt,
            keys,
        )
        for s in keys:
            pins[s][rows] = anchors[s]
        for j, p in zip(rows, value["paths"], strict=True):
            paths[j] = p
    return {"side": batch["side"], "paths": paths}


def block_step(batch, ids, tiles, flags, pins, observed, turn, attempt, keys):
    targets = {
        s: np.stack(
            [
                observed[s][i] if i in observed[s] else tiles[s][j]
                for j, i in enumerate(ids)
            ]
        )
        for s in keys
    }
    active = dict(flags)
    for s in keys:
        if s not in SMALL:
            continue
        active[s] = np.zeros(len(ids), bool)
        for j in np.flatnonzero(flags[s]):
            for row, col in necessary_pixels(targets[s][j], tiles[s][j]):
                pins[s][j, row, col] = True
    # Only requested low-resolution signs have finite residuals.
    # The native field protects the original 256 px coverage.
    _, margin, pull, force = PASSES[attempt]
    planes = pinned_planes(
        targets,
        {s: tiles[s] for s in keys},
        active,
        pins,
        margin=min(4.0, margin * 1.15**turn),
        pull=pull,
        band=0,
        force=force,
    )
    return update(
        batch,
        GRID,
        planes,
        step=1.0,
        iterations=18,
        limit=0.24,
    )


def reconcile(paths, side, first, observed, *, limit=LIMIT, steps=ATTEMPTS):
    original = {"side": side, "paths": list(paths)}
    n = len(paths)
    panel = tuple(
        s
        for s in PANELS
        if s in SIZES or any(i in observed[s] for i in range(first, first + n))
    )
    masks, _, outside = evaluate(original, GRID, panel)
    initial, locked, events, native = score(
        observed, np.arange(first, first + n), masks, outside
    )
    best = initial.copy()
    best_locked = locked.copy()
    best_fit = native.copy()
    codes = np.zeros(n, int)
    for attempt, (span, *_) in enumerate(PASSES):
        ids = np.flatnonzero((best > 0) | (best_locked > 0))
        if not len(ids):
            break
        trial = {"side": side, "paths": [paths[i] for i in ids]}
        flags = {
            s: events[s][ids] if s in events else np.zeros(len(ids), bool)
            for s in PANELS
        }
        pins = {s: np.zeros((len(ids), s, s), bool) for s in PANELS}
        now = {s: x[ids] for s, x in masks.items()}
        if span is not None:
            trial["paths"] = [subdivide(p, side, span) for p in trial["paths"]]
            now, _, outside = evaluate(trial, GRID, panel)
            _, _, flags, _ = score(observed, ids + first, now, outside)
            flags.update(
                {s: np.zeros(len(ids), bool) for s in PANELS if s not in flags}
            )
        for turn in range(steps):
            trial = advance(
                trial, ids + first, now, flags, pins, observed, turn, attempt
            )
            now, _, outside = evaluate(trial, GRID, panel)
            cost, primary, flags, fit = score(observed, ids + first, now, outside)
            for s in PANELS:
                if s not in flags:
                    flags[s] = np.zeros(len(ids), bool)
            for k, i in enumerate(ids):
                if fit[k] >= native[i] - limit and (primary[k], cost[k], -fit[k]) < (
                    best_locked[i],
                    best[i],
                    -best_fit[i],
                ):
                    original["paths"][i] = trial["paths"][k]
                    best[i], best_locked[i], best_fit[i] = cost[k], primary[k], fit[k]
                    codes[i] = 100 * attempt + turn + 1
            left = np.flatnonzero((best[ids] > 0) | (best_locked[ids] > 0))
            if not len(left):
                break
            trial["paths"] = [trial["paths"][k] for k in left]
            ids = ids[left]
            now = {s: x[left] for s, x in now.items()}
            flags = {s: x[left] for s, x in flags.items()}
            pins = {s: x[left] for s, x in pins.items()}
    if np.any(best_locked > locked) or np.any(best_fit < native - limit):
        raise ValueError("invalid accepted correction")
    return original, codes, best + best_locked


def correct(batch, primary, requested, fetched, **kwargs):
    observed = get_observations(primary, requested, fetched)
    n = len(primary[256])
    if n != len(batch["paths"]):
        raise ValueError("source length changed")
    result = {"side": batch["side"], "paths": []}
    all_codes = []
    final = []
    for first in range(0, n, BLOCK):
        rows = batch["paths"][first : first + BLOCK]
        updated, code, cost = reconcile(rows, batch["side"], first, observed, **kwargs)
        result["paths"].extend(updated["paths"])
        all_codes.extend(code)
        final.extend(cost)
    return result, np.asarray(all_codes), np.asarray(final)
