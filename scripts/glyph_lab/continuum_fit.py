"""Protect measured signs while fitting uncertain, unobserved sample grids.

Never send any image except the original thirteen observations to the solver.
The other fields contain predicted log odds only. The audit separately measures
the cost of these local edits on scales not requested from the predictor.
"""

from collections import defaultdict
from time import monotonic

import numpy as np
from continuum_data import PROBE
from cross_size import GRID
from native_fit import check
from polish import evaluate, likeness, update
from precision import SIZE
from quality import metrics
from scale_collect import PANELS, necessary_pixels
from voting import binarize

BLOCK = 18
TRIALS = (0.0, 0.55, 1.55)
TURNS = 8
BUDGET = {256: 0.00035, 512: 0.00020}


def conflict(wanted, tile, logit, cutoff):
    if np.array_equal(tile >= 128, wanted >= 128):
        return 0.0, {}
    m = metrics(wanted, tile)
    if not m["changed"]:
        return 0.0, {}
    sites = necessary_pixels(wanted, tile)
    if not sites:
        raise ValueError("unexplained structural error")
    hard = logit is None
    certainty = 1000 if hard else min(abs(float(logit[y, x])) for y, x in sites)
    if certainty < cutoff:
        return 0.0, {}
    weight = 1 if hard else 0.15 + 0.85 * np.tanh(certainty * 0.5)
    return (1 + 3 * m["lost"]) * weight, {
        (y, x): 1 if wanted[y, x] >= 128 else -1 for y, x in sites
    }


def status(tiles, above, observed, logits, cutoff):
    n = len(tiles[512])
    hard = np.zeros(n, int)
    penalty = np.zeros(n)
    scores = []
    active = [{} for _ in range(n)]
    for s, a in tiles.items():
        measured = s in observed
        z = None if measured else logits[s]
        goal = observed[s] if measured else binarize(z)
        for j in range(n):
            cost, edits = conflict(goal[j], a[j], None if measured else z[j], cutoff)
            if cost:
                if measured:
                    hard[j] += 1
                else:
                    penalty[j] += cost
                active[j][s] = edits
        for g in above[s]:
            hard[g - 1] += 1
        if s in BUDGET:
            scores.append(likeness(goal, a))
    return hard, penalty, active, np.stack(scores, 1)


def sets(current, pins, turn):
    ranks = sorted(pins, key=lambda s: (s not in PANELS, s not in current, -s))
    levels = [s for s in ranks if s != 512]
    if len(levels) > 7:
        levels = levels[:6] + [levels[6 + turn % (len(levels) - 6)]]
    return {512, *levels}


def adjust(base, masks, active, archive, turn):
    # Each glyph selects its own constraints, then compatible calls are batched.
    orders = []
    for j, errors in enumerate(active):
        pins = archive[j]
        for s, edits in errors.items():
            pins.setdefault(s, {}).update(edits)
        keys = sets(errors, pins, turn)
        for scales, ids in orders:
            if len(keys | scales) <= 8:
                scales.update(keys)
                ids.append(j)
                break
        else:
            orders.append((keys, [j]))
    paths = list(base["paths"])
    for keys, ids in orders:
        batch = {"side": SIZE, "paths": [paths[j] for j in ids]}
        fields = {}
        for s in sorted(keys, reverse=True):
            data = (
                np.zeros((len(ids), s, s), np.float32)
                if s == 512
                else np.full((len(ids), s, s), np.nan, np.float32)
            )
            observed = s in PANELS
            factor = 520 if observed else 120
            margin = min(2.9, 0.28 * 1.48**turn)
            for row, j in enumerate(ids):
                for (y, x), sign in archive[j].get(s, {}).items():
                    gap = (127.5 - float(masks[s][j, y, x])) * sign
                    data[row, y, x] = (
                        sign * max(0.0, gap + margin) / 255 * (3.5 if s == 512 else 1.0)
                    )
            fields[s] = (1.0 if s == 512 else factor * (256 / s) ** 2, data)
        result = update(
            batch,
            GRID,
            fields,
            step=0.95,
            damping=0.06,
            limit=0.16,
            smoothing=0.12,
            iterations=18,
        )
        for j, path in zip(ids, result["paths"], strict=True):
            paths[j] = path
    return {"side": SIZE, "paths": paths}


def block(paths, observed, logits, cutoff):
    n = len(paths)
    batch = {"paths": paths, "side": SIZE}
    levels = (*PANELS, *PROBE)
    tiles, _, outside = evaluate(batch, GRID, levels)
    hard, base, active, similarity = status(tiles, outside, observed, logits, cutoff)
    best = base.copy()
    result = list(paths)
    moves = np.zeros(n, int)
    history = [{} for _ in range(n)]
    guard = similarity - np.asarray([BUDGET[s] for s in PANELS if s in BUDGET])
    ids = np.flatnonzero((base > 0) & (hard == 0))
    if len(ids):
        current = {"side": SIZE, "paths": [paths[j] for j in ids]}
        masks = {s: a[ids] for s, a in tiles.items()}
        errors = [active[j] for j in ids]
        for turn in range(TURNS):
            current = adjust(current, masks, errors, [history[j] for j in ids], turn)
            masks, _, over = evaluate(current, GRID, levels)
            failed, risk, errors, quality = status(
                masks,
                over,
                {s: a[ids] for s, a in observed.items()},
                {s: a[ids] for s, a in logits.items()},
                cutoff,
            )
            eligible = (
                (failed == 0)
                & (quality >= guard[ids]).all(1)
                & (risk + 1e-6 < best[ids])
            )
            for idx in np.flatnonzero(eligible):
                j = ids[idx]
                result[j] = current["paths"][idx]
                moves[j] = turn + 1
                best[j] = risk[idx]
            keep = np.flatnonzero(best[ids] > 0)
            if not len(keep):
                break
            ids = ids[keep]
            current["paths"] = [current["paths"][j] for j in keep]
            masks = {s: a[keep] for s, a in masks.items()}
            errors = [errors[j] for j in keep]
    return result, moves, base, best


def refine(batch, observed, logits, cutoff):
    n = check(observed)
    if (
        batch["side"] != SIZE
        or len(batch["paths"]) != n
        or set(logits) != set(PROBE)
        or not np.isfinite(cutoff)
        or cutoff < 0
        or any(
            z.shape != (n, s, s) or not np.isfinite(z).all() for s, z in logits.items()
        )
    ):
        raise ValueError("invalid size series")
    start = monotonic()
    out = {"paths": [], "side": SIZE}
    stats = defaultdict(list)
    for i in range(0, n, BLOCK):
        sl = slice(i, i + BLOCK)
        paths, moves, before, after = block(
            batch["paths"][sl],
            {s: a[sl] for s, a in observed.items()},
            {s: z[sl] for s, z in logits.items()},
            cutoff,
        )
        out["paths"].extend(paths)
        for k, z in (("moves", moves), ("before", before), ("after", after)):
            stats[k].extend(z.tolist())
        if i % (BLOCK * 10) == 0 or i + BLOCK >= n:
            print(
                cutoff,
                len(stats["moves"]),
                int(np.count_nonzero(stats["moves"])),
                round(monotonic() - start, 1),
                flush=True,
            )
    return out, dict(stats)
