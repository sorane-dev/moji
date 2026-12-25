"""Fit a single CFF outline to one, two or five aligned ink observations.

An ordinary one-image inference has no 256px measurement. Its smaller-size
targets, including the grayscale anchor, are estimated from 512px alone.
"""

import numpy as np
from contours import extract
from cross_size import GRID
from large_input import QUERY, SIDE
from large_input_net import Reader
from polish import error, evaluate, likeness, pinned_planes, update
from precision import SIZE, model
from quality import metrics
from scale_collect import LIMIT

ALL = (*QUERY, SIDE)
MODES = {"fine1": (SIDE,), "fine2": (24, SIDE), "fine5": ALL}
BLOCK = 40
TRACE = (0.3, 0.5)
SHARPEN = 4
STEPS = 11


def check(images, mode):
    if mode not in MODES or set(images) != set(MODES[mode]):
        raise ValueError("incorrect fine-scale inputs")
    n = len(images[SIDE])
    if not n or any(
        raw.shape != (n, s, s) or raw.dtype != np.uint8 for s, raw in images.items()
    ):
        raise ValueError("need aligned uint8 tiles")
    return n


def impose(values, logits):
    """Retain grayscale estimates on the classifier's side of the threshold."""
    if (
        values.shape != logits.shape
        or values.dtype != np.uint8
        or not np.isfinite(logits).all()
    ):
        raise ValueError("invalid predicted signs")
    return np.where(logits >= 0, np.maximum(values, 128), np.minimum(values, 127))


def initial(ink, params, workers):
    (paths,) = extract(ink, params, 1, [TRACE], workers=workers)
    batch = {"side": SIZE, "paths": list(paths)}
    best = np.full(len(ink), -1.0)
    paths = list(paths)
    for i in range(SHARPEN + 1):
        masks, _, outside = evaluate(batch, GRID, (SIDE,))
        q = likeness(ink, masks[SIDE])
        for gid in outside[SIDE]:
            q[gid - 1] = -1
        for j in np.flatnonzero(q > best):
            paths[j] = batch["paths"][j]
        best = np.maximum(best, q)
        if i < SHARPEN:
            batch = update(
                batch,
                GRID,
                {SIDE: (1.0, error(ink, masks[SIDE]))},
                limit=0.16,
                smoothing=0.1,
                damping=0.04,
            )
    return {"side": SIZE, "paths": paths}


def score(target, actual, masks, outside):
    count = len(masks[SIDE])
    risk = np.zeros(count, int)
    events = {}
    for s in ALL:
        bad = np.zeros(count, bool)
        for i, a in enumerate(masks[s]):
            entry = metrics(target[s][i], a)
            bad[i] = entry["changed"]
            weight = 100 if s in actual else 1
            risk[i] += weight * (int(bad[i]) + 5 * entry["lost"])
        for gid in outside[s]:
            risk[gid - 1] += 10000
        events[s] = bad
    return risk, events, likeness(target[SIDE], masks[SIDE])


def solve(batch, target, actual, *, renderer=None):
    def render(data):
        return evaluate(data, GRID, ALL) if renderer is None else renderer(data)

    if set(target) != set(ALL) or SIDE not in actual:
        raise ValueError("invalid sample levels")
    masks, _, over = render(batch)
    best, flags, native = score(target, actual, masks, over)
    threshold = native - LIMIT
    paths = list(batch["paths"])
    edits = np.zeros(len(paths), np.int32)
    for stage, margin in enumerate((0.45, 2.25)):
        ids = np.flatnonzero(best)
        if not len(ids):
            break
        trial = {"side": SIZE, "paths": [batch["paths"][i] for i in ids]}
        tiles = {s: a[ids] for s, a in masks.items()}
        active = {s: a[ids] for s, a in flags.items()}
        locked = {s: np.zeros_like(a, bool) for s, a in tiles.items()}
        for turn in range(STEPS):
            goal = {s: a[ids] for s, a in target.items()}
            fields = pinned_planes(
                goal,
                tiles,
                active,
                locked,
                margin=min(6.0, margin * 1.3**turn),
                pull=0.04,
                band=0,
                force=200.0,
            )
            trial = update(
                trial,
                GRID,
                fields,
                limit=0.22,
                iterations=18,
                step=0.98,
                damping=0.05,
                smoothing=0.12,
            )
            now, _, overflow = render(trial)
            cost, events, quality = score(goal, actual, now, overflow)
            keep = (quality >= threshold[ids]) & (
                (cost < best[ids]) | ((cost == best[ids]) & (quality > native[ids]))
            )
            for j in np.flatnonzero(keep):
                i = ids[j]
                paths[i] = trial["paths"][j]
                edits[i] = stage * 100 + turn + 1
                best[i], native[i] = cost[j], quality[j]
            remaining = np.flatnonzero(best[ids] > 0)
            if not len(remaining):
                break
            ids = ids[remaining]
            trial["paths"] = [trial["paths"][j] for j in remaining]
            tiles = {s: a[remaining] for s, a in now.items()}
            active = {s: a[remaining] for s, a in events.items()}
            locked = {s: a[remaining] for s, a in locked.items()}
    return {"paths": paths, "side": SIZE}, edits, best


def prepare(raw, readout):
    forecasts = {}
    for s in QUERY:
        odds, ink = readout.outputs(raw, s)
        forecasts[s] = impose(ink, odds)
    return forecasts


def project(root, mode, observed, *, workers=3):
    n = check(observed, mode)
    readout = Reader(root) if mode != "fine5" else None
    params = model(root)
    paths = []
    corrections = []
    costs = []
    for j in range(0, n, BLOCK):
        images = {s: a[j : j + BLOCK] for s, a in observed.items()}
        targets = images.copy()
        for s in QUERY:
            if s not in targets:
                odds, gray = readout.outputs(images[SIDE], s)
                targets[s] = impose(gray, odds)
        seed = initial(images[SIDE], params, workers)
        fitted, changes, cost = finish(seed, targets, MODES[mode])
        paths.extend(fitted["paths"])
        corrections.extend(changes)
        costs.extend(cost)
    return {"side": SIZE, "paths": paths}, np.asarray(corrections), np.asarray(costs)


def finish(seed, targets, actual):
    """Keep the global 512px overlap guard when retrying local conflicts."""
    from precision import measure, pieces, sites
    from precision import solve as local_solve

    fitted, changed, cost = solve(seed, targets, actual)
    for i in np.flatnonzero(cost):
        source = seed["paths"][i]
        t = {s: v[i : i + 1] for s, v in targets.items()}
        masks, bad, _ = measure(source, t)
        where = sites(t, masks, bad)
        if not where:
            continue
        threshold = float(likeness(t[SIDE], masks[SIDE])[0]) - LIMIT
        for span in (2.0, 0.85):
            start = pieces(source, SIZE, span, where)
            candidate, turn = local_solve(start, t, -1.0, 0.15, rounds=16)
            if not candidate:
                continue
            new, errors, _ = measure(candidate, t)
            if not errors and float(likeness(t[SIDE], new[SIDE])[0]) >= threshold:
                fitted["paths"][i] = candidate
                changed[i] = 200 + turn
                cost[i] = 0
                break
    return fitted, changed, cost
