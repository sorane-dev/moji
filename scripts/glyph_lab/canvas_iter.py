"""Iterate on measured Chrome and FreeType residuals jointly.

A proposal must strictly improve, or keep, *each* measured Chrome size and
stay valid at all thirteen independent FreeType inputs. Retain previous
active constraints after crossing the threshold. A later iteration may
temporarily violate those constraints, but such an iterate cannot win.
"""

from time import monotonic

import numpy as np
from canvas_fit import DENSE, LIMIT, grade, measure
from canvas_repair import CHUNK, compare, init, protected
from dense_fit import emit
from joint_fit import solver, take
from polish import likeness, update
from precision import SIZE, pieces
from scale_collect import PANELS, necessary_pixels

# Starting subdivisions, maximum step in 256px units, strength of native fit.
RECIPES = {
    "short": (2.75, 0.20, 0.06),
    "plain": (0.0, 0.23, 0.10),
    "tight": (1.25, 0.14, 0.15),
    "broad": (5.5, 0.30, 0.045),
}
MAX_BATCH = 680
TRIALS = 7
ALLOWANCES = (0.0, 0.0006, 0.0015)
NATIVE = 512
GROUP = "iterated"
LABEL = "screen16"


def update_sites(memory, observed, trial, errors):
    """Carry the polarity of a constraint forward, independently per engine."""
    if errors.shape != (len(memory), len(observed)) or set(observed) != set(trial):
        raise ValueError("missing panel for active set")
    for k, s in enumerate(observed):
        for j in np.flatnonzero(errors[:, k]):
            ref = observed[s][j]
            for y, x in necessary_pixels(ref, trial[s][j]):
                memory[j].setdefault(s, {})[(int(y), int(x))] = (
                    1 if ref[y, x] >= 128 else -1
                )


def divide(paths, memory, width):
    if not width:
        return paths
    return [
        pieces(
            path, SIZE, width, [(s, y, x) for s, region in m.items() for y, x in region]
        )
        if m
        else path
        for path, m in zip(paths, memory, strict=True)
    ]


def fields(trial, history, turn, web):
    out = {}
    scales = sorted({s for h in history for s in h})
    for s in scales:
        v = np.full((len(history), s, s), np.nan, np.float32)
        for j, rule in enumerate(history):
            for (y, x), sign in rule.get(s, {}).items():
                error = (127.5 - float(trial[s][j, y, x])) * sign
                margin = (
                    min(2.6, 0.6 + turn * 0.45)
                    if not web
                    else min(10.0, 2.0 + 1.3 * turn)
                )
                # Avoid moving an already satisfied constraint; a zero
                # residual still penalizes crossing it in the next solve.
                v[j, y, x] = sign * max(0, error + margin) / 255
        weight = (190.0 if web else 1050.0) * (256 / s) ** 2
        out[s] = (weight, v)
    return out


def adjust(paths, obs, ft, canvas, normal, screen, recipe, turn):
    _, step, pull = RECIPES[recipe]
    observed = fields(ft, normal, turn, False)
    primary = fields(canvas, screen, turn, True)
    dense = (obs[NATIVE].astype(np.float32) - ft[NATIVE]) * (pull / 255)
    if NATIVE in observed:
        pinned = observed[NATIVE][1]
        np.copyto(dense, pinned * 4, where=np.isfinite(pinned))
    observed[NATIVE] = (1.0, dense)
    return update(
        {"paths": paths, "side": SIZE},
        DENSE,
        observed,
        canvas=primary,
        damping=0.095,
        step=0.93,
        limit=step,
        smoothing=0.15,
        iterations=25,
        binary=solver(),
    )["paths"]


def trajectory(source, ids, obs, target, before, quality, native, key, results, start):
    """Evaluate one fixed schedule, including the unchanged starting subdivision."""
    codes = list(RECIPES).index(key) + 1
    normal = [{} for _ in ids]
    screen = [{} for _ in ids]
    paths = [source["paths"][j] for j in ids]
    for turn in range(TRIALS + 1):
        if not len(ids):
            return
        masks, over = measure({"paths": paths, "side": SIZE})
        truth = take(target, ids)
        flags, accuracy = grade(truth, masks, over)
        update_sites(screen, truth, masks, flags)
        better = compare(before[ids], flags)
        accepted = np.zeros(len(ids), bool)
        next_paths = []
        remaining = []
        for i in range(0, len(ids), CHUNK):
            sl = slice(i, i + CHUNK)
            idx = ids[sl]
            submitted = paths[sl]
            subset = {"paths": submitted, "side": SIZE}
            a = take(obs, idx)
            b, _, bounds = emit(subset, PANELS, DENSE, False)
            errors, _ = grade(a, b, bounds)
            fine = likeness(a[NATIVE], b[NATIVE])
            possible = (errors == 0).all(1) & (fine + LIMIT >= native[idx])
            accepted[sl] = possible & better[sl]
            for j in np.flatnonzero(accepted[sl]):
                row = idx[j]
                k = i + j
                results[row].append(
                    {
                        "id": int(row),
                        "path": paths[k],
                        "action": 100 * codes + turn,
                        "flags": flags[k].tolist(),
                        "score": float(accuracy[k]),
                        "delta": float(accuracy[k] - quality[row]),
                        "change": float(fine[j] - native[row]),
                    }
                )
            if turn >= TRIALS:
                continue
            update_sites(normal[sl], a, b, errors)
            # Continue until strict success at all scales, including the
            # quality floor. A starting candidate may have no active sites.
            active = np.flatnonzero(
                (
                    (flags[sl].sum(1) > 0)
                    | (~possible)
                    | (accuracy[sl] + max(ALLOWANCES) < quality[idx])
                )
                & (errors.max(1) < 1024)
                & (flags[sl].max(1) < 1024)
            )
            if not len(active):
                continue
            indexes = active + i
            previous = [paths[j] for j in indexes]
            chosen = [screen[j] for j in indexes]
            if turn == 0:
                previous = divide(previous, chosen, RECIPES[key][0])
            next_paths.extend(
                adjust(
                    previous,
                    take(a, active),
                    take(b, active),
                    take(masks, indexes),
                    [normal[j] for j in indexes],
                    chosen,
                    key,
                    turn,
                )
            )
            remaining.extend(indexes.tolist())
        print(
            key,
            turn,
            len(ids),
            int(better.sum()),
            int(accepted.sum()),
            int((accepted & (flags.sum(1) == 0)).sum()),
            len(remaining),
            round(monotonic() - start, 2),
            flush=True,
        )
        normal = [normal[j] for j in remaining]
        screen = [screen[j] for j in remaining]
        paths = next_paths
        ids = ids[remaining]


def search(base, second, obs, target, recipes):
    if (
        len(base["paths"]) != len(second["paths"])
        or base["side"] != second["side"]
        or not recipes
        or len(set(recipes)) != len(recipes)
        or not set(recipes) <= set(RECIPES)
    ):
        raise ValueError("incompatible alternatives")
    start = monotonic()
    _, before, quality, native, eligible = init(base, obs, target)
    ids = np.flatnonzero(eligible)
    result = [[] for _ in before]
    print(
        "ready",
        len(ids),
        "of",
        len(before),
        int((before.sum(1) == 0).sum()),
        round(monotonic() - start, 1),
        flush=True,
    )
    for key in recipes:
        for j in range(0, len(ids), MAX_BATCH):
            source = second if key in ("short", "broad") else base
            trajectory(
                source,
                ids[j : j + MAX_BATCH],
                obs,
                target,
                before,
                quality,
                native,
                key,
                result,
                start,
            )
    return {
        "flags": before.tolist(),
        "quality": quality.tolist(),
        "eligible": ids.tolist(),
        "candidates": result,
    }


def choose(base, cases, rule):
    retained = [
        [c for c in row if (c["action"] // 100 - 1) in rule["codes"]]
        for row in cases["candidates"]
    ]
    reduced = {**cases, "candidates": retained}
    return protected(base, reduced, "both", rule["allowance"])
