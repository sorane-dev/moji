"""Use the finer CFF grid when fitting the residual model's virtual observations.

Measured topology always has priority. All queried sizes can coexist in one
least-squares solve. An independent CFF compilation is still required at
every step. When a step stalls, subdivide only the affected fragments.
"""

import os
from pathlib import Path
from time import monotonic

import numpy as np
from anchor_net import Sensor
from continuum_data import PROBE
from continuum_fit import status
from dense_fit import emit
from dense_study import DENSE, failures
from large_input_net import Reader
from native_fit import check
from polish import BINARY, update
from precision import SIZE, pieces
from scale_collect import PANELS

GRID = (*PANELS, *PROBE)
TURNS = 8
BATCH = 24
SPLIT = 4
# maximum loss at 512px, weight on reference coverage, permission to split
RECIPES = {
    "focus": (0.00018, 0.0, False),
    "held": (0.00004, 0.0, False),
    "split": (0.00018, 0.0, True),
    "projected": (0.00018, 0.17, True),
}
LABEL = "joint13"
GROUP = "joint"


def solver():
    return Path(os.environ.get("GLYPH_SOLVER", BINARY))


def predict(root, observed):
    reader = Reader(root)
    prior = {
        s: np.clip(reader.outputs(observed[512], s)[0], -15, 15).astype("<f2")
        for s in PROBE
    }
    return Sensor(root).update(observed, prior)


def correction(tiles, archive, turn):
    fields = {}
    n = len(archive)
    keys = {512}
    for pins in archive:
        keys.update(pins)
    for s in sorted(keys):
        a = np.full((n, s, s), np.nan, dtype=np.float32)
        weight = (600.0 if s in PANELS else 150.0) * (256 / s) ** 2
        for j, pins in enumerate(archive):
            for (row, col), sign in pins.get(s, {}).items():
                distance = (127.5 - float(tiles[s][j, row, col])) * sign
                target = min(2.5, 0.30 * 1.45**turn)
                a[j, row, col] = sign * max(0.0, distance + target) / 255.0
        fields[s] = (weight, a)
    return fields


def edit(batch, tiles, observed, archive, turn, pull):
    # Keep the complete set of scales on each glyph when possible. A wide
    # sweep can exceed the per-call solver limit through the union of many
    # disjoint edits. Separate the glyphs before dropping any constraints.
    if len({512}.union(*archive)) > 48:
        if len(archive) > 1:
            paths = []
            for j, pins in enumerate(archive):
                one = {"side": SIZE, "paths": [batch["paths"][j]]}
                active = edit(
                    one, take(tiles, [j]), take(observed, [j]), [pins], turn, pull
                )
                paths.append(active["paths"][0])
            return {"side": SIZE, "paths": paths}
        pins = archive[0]
        order = sorted(
            (s for s in pins if s != 512),
            key=lambda s: (s not in PANELS, -len(pins[s]), s),
        )
        archive = [{s: pins[s] for s in [512, *order[:47]] if s in pins}]
    fields = correction(tiles, archive, turn)
    ink = tiles[512]
    dense = (observed[512].astype(np.float32) - ink) * (pull / 255.0)
    pinned = fields[512][1]
    np.copyto(dense, 4 * pinned, where=np.isfinite(pinned))
    fields[512] = (1.0, dense)
    return update(
        batch,
        DENSE,
        fields,
        step=0.96,
        damping=0.045,
        limit=0.115,
        smoothing=0.10,
        iterations=22,
        binary=solver(),
    )


def extend(archive, active):
    if len(archive) != len(active):
        raise ValueError("wrong number of active constraints")
    for saved, changes in zip(archive, active, strict=True):
        for s, sites in changes.items():
            saved.setdefault(s, {}).update(sites)


def subdivide(current, archive, span):
    paths = []
    for path, terms in zip(current["paths"], archive, strict=True):
        where = [(s, y, x) for s, region in terms.items() for y, x in region]
        paths.append(pieces(path, SIZE, span, where) if where else path)
    return {"side": SIZE, "paths": paths}


def take(collection, ids):
    return {s: v[ids] for s, v in collection.items()}


def block(paths, observed, logits, cut, key, *, grid=GRID):
    n = len(paths)
    allowance, pull, split = RECIPES[key]
    full = {"paths": paths, "side": SIZE}
    inks, _, clip = emit(full, grid, DENSE, False)
    hard, base, active, before = status(inks, clip, observed, logits, cut)
    best = base.copy()
    final = list(paths)
    changed = np.zeros(n, int)
    archive = [{} for _ in paths]
    guard = before - np.array(
        [allowance * (1 if s == 512 else 1.7) for s in PANELS if s in (256, 512)]
    )
    ids = np.flatnonzero((hard == 0) & (base > 0))
    state = {"side": SIZE, "paths": [paths[j] for j in ids]}
    tiles = take(inks, ids)
    errors = [active[j] for j in ids]
    for turn in range(TURNS):
        if not len(ids):
            break
        inputs = take(observed, ids)
        generated = take(logits, ids)
        history = [archive[j] for j in ids]
        extend(history, errors)
        if split and turn == SPLIT:
            reset = {"side": SIZE, "paths": [final[j] for j in ids]}
            state = subdivide(reset, history, 4.0)
            tiles = emit(state, grid, DENSE, False)[0]
        state = edit(state, tiles, inputs, history, turn, pull)
        tiles, _, over = emit(state, grid, DENSE, False)
        bad, risk, new, quality = status(tiles, over, inputs, generated, cut)
        accept = (bad == 0) & (quality >= guard[ids]).all(1) & (risk + 1e-6 < best[ids])
        for j in np.flatnonzero(accept):
            gid = ids[j]
            final[gid] = state["paths"][j]
            best[gid] = risk[j]
            changed[gid] = turn + 1
        keep = np.flatnonzero(best[ids] > 0)
        ids = ids[keep]
        if len(ids):
            tiles = take(tiles, keep)
            errors = [new[j] for j in keep]
            state["paths"] = [state["paths"][j] for j in keep]
    return final, changed, base, best


def refine(base, observed, logits, cut, key, *, sample=False, levels=PROBE):
    started = monotonic()
    n = check(observed)
    if (
        base["side"] != SIZE
        or len(base["paths"]) != n
        or set(logits) != set(levels)
        or len(set(levels)) != len(levels)
        or set(levels) & set(PANELS)
        or not levels
        or any(
            x.shape != (n, s, s) or not np.isfinite(x).all() for s, x in logits.items()
        )
        or not np.isfinite(cut)
        or cut < 0
        or key not in RECIPES
    ):
        raise ValueError("invalid multiscale constraints")
    result = []
    log = {"steps": [], "before": [], "after": [], "display": {}}
    for j in range(0, n, BATCH):
        sl = slice(j, j + BATCH)
        paths, moves, before, after = block(
            base["paths"][sl],
            take(observed, sl),
            take(logits, sl),
            cut,
            key,
            grid=(*PANELS, *levels),
        )
        result.extend(paths)
        log["steps"].extend(moves.tolist())
        log["before"].extend(before.tolist())
        log["after"].extend(after.tolist())
        if not j % (10 * BATCH) or j + len(paths) == n:
            print(
                key,
                len(result),
                int(np.count_nonzero(log["steps"])),
                round(monotonic() - started, 1),
                flush=True,
            )
    if not sample:
        for i, sizes in failures(result, SIZE).items():
            if not log["steps"][i]:
                raise ValueError("incoming trace already failed at display sizes")
            log["display"][str(i)] = sizes
            log["steps"][i] = 0
            log["after"][i] = log["before"][i]
            result[i] = base["paths"][i]
    return {"side": SIZE, "paths": result}, log
