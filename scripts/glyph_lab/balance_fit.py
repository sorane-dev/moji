"""Refine all remaining grayscale errors on the actual high-resolution grid.

The learned grids are used only as probabilistic constraints. Every iteration
uses the high-resolution compiler and is remeasured in the two native views.
Measured geometry can improve even for glyphs without topology failures.
"""

from time import monotonic

import numpy as np
from continuum_data import PROBE
from continuum_fit import status
from dense_fit import emit
from dense_study import DENSE, failures
from joint_fit import BATCH, GRID, correction, extend, solver, take
from native_fit import check
from polish import error, likeness, update
from precision import SIZE, pieces

GROUP = "balanced"
LABEL = "balanced13"
ROUNDS = 8
# Scale weights, largest edge length for subdivision in pixels at 256ppem,
# and residual threshold at the measured 512px view.
MODES = {
    "all": ({512: 1.0, 256: 0.5, 192: 0.25, 128: 0.20, 96: 0.10, 64: 0.08}, None, 0),
    "native": ({512: 1.0, 256: 0.12}, None, 0),
    "divide": ({512: 1.0, 256: 0.35, 192: 0.18, 128: 0.12}, 6.0, 42),
    "detail": ({512: 1.0, 256: 0.25}, 3.0, 21),
}
CUTOFF = 32


def subdivide(batch, obs, tiles, span, threshold):
    if span is None:
        return batch
    paths = []
    d = np.abs(obs[512].astype(np.int16) - tiles[512])
    for i, p in enumerate(batch["paths"]):
        q = d[i]
        top = np.flatnonzero(q.ravel() >= threshold)
        if not len(top):
            paths.append(p)
            continue
        ranking = top[np.argsort(-q.ravel()[top], kind="stable")[:CUTOFF]]
        where = [(512, int(v // 512), int(v % 512)) for v in ranking]
        paths.append(pieces(p, SIZE, span, where))
    return {"side": SIZE, "paths": paths}


def evolve(state, obs, tiles, weights, archive, turn):
    fields = correction(tiles, archive, turn)
    for s, value in weights.items():
        delta = error(obs[s], tiles[s])
        if s in fields:
            # A repeatedly broken critical sign should matter more than a
            # small ordinary residual, regardless of fitted scale.
            constraint = fields[s][1]
            np.copyto(
                delta,
                constraint * (5 if s >= 256 else 10),
                where=np.isfinite(constraint),
            )
        fields[s] = value, delta
    # A nearby glyph can activate a resolution that already has a dense
    # term. Dict replacement would preserve that earlier insertion point,
    # changing the floating-point reduction even on unrelated glyphs.
    fields = dict(sorted(fields.items()))
    return update(
        state,
        DENSE,
        fields,
        step=0.92,
        damping=0.055,
        limit=0.10,
        smoothing=0.14,
        iterations=22,
        binary=solver(),
    )


def fidelity(obs, tiles):
    return (
        likeness(obs[512], tiles[512])
        + 0.22 * likeness(obs[256], tiles[256])
        + 0.1 * likeness(obs[192], tiles[192])
        + 0.06 * likeness(obs[128], tiles[128])
    )


def solve(paths, obs, logits, cut, key):
    weights, span, threshold = MODES[key]
    state = {"paths": paths, "side": SIZE}
    tiles, _, over = emit(state, GRID, DENSE, False)
    original, risk, _, before = status(tiles, over, obs, logits, cut)
    result = paths.copy()
    chosen = np.zeros(len(paths), int)
    archive = [{} for p in paths]
    # Keep the incoming disagreements fixed. Do not lock in a spurious
    # estimated sign from a low-confidence prediction.
    best = fidelity(obs, tiles)
    if span is not None:
        state = subdivide(state, obs, tiles, span, threshold)
        tiles = emit(state, GRID, DENSE, False)[0]
    for turn in range(ROUNDS):
        state = evolve(state, obs, tiles, weights, archive, turn)
        tiles, _, over = emit(state, GRID, DENSE, False)
        hard, penalty, active, quality = status(tiles, over, obs, logits, cut)
        keep = (
            (hard == 0)
            & (original == 0)
            & (penalty <= risk + 1e-7)
            & (quality[:, 1] >= before[:, 1])
            & (quality[:, 0] >= before[:, 0] - 0.00010)
        )
        score = fidelity(obs, tiles)
        for j in np.flatnonzero(keep & (score > best + 1e-8)):
            result[j] = state["paths"][j]
            chosen[j] = turn + 1
            best[j] = score[j]
        extend(archive, active)
    return result, chosen


def refine(base, obs, logits, cut, key, *, sample=False):
    start = monotonic()
    n = check(obs)
    if (
        len(base["paths"]) != n
        or base["side"] != SIZE
        or set(logits) != set(PROBE)
        or any(
            v.shape != (n, s, s) or not np.isfinite(v).all() for s, v in logits.items()
        )
        or not np.isfinite(cut)
        or cut < 0
        or key not in MODES
    ):
        raise ValueError("invalid geometry constraints")
    paths = []
    decisions = []
    for j in range(0, n, BATCH):
        sl = slice(j, j + BATCH)
        part, idx = solve(base["paths"][sl], take(obs, sl), take(logits, sl), cut, key)
        paths.extend(part)
        decisions.extend(idx.tolist())
        if not j % (10 * BATCH) or len(paths) == n:
            print(
                key,
                len(paths),
                np.count_nonzero(decisions),
                round(monotonic() - start, 2),
                flush=True,
            )
    rejected = {}
    if not sample:
        ids = np.flatnonzero(decisions)
        if len(ids):
            failures_map = failures([paths[k] for k in ids], SIZE)
            for i, errors in failures_map.items():
                j = int(ids[i])
                rejected[str(j)] = errors
                paths[j] = base["paths"][j]
                decisions[j] = 0
    return {"side": SIZE, "paths": paths}, {
        "steps": decisions,
        "display_rollback": rejected,
    }
