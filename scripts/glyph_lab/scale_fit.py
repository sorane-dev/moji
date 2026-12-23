"""Use inferred threshold signs to improve the same outlines at additional sizes.

Only masks in 'primary' can be supplied by a user. During a one-image run,
all entries other than the 256px input are hard predictions. Nothing here
takes a font, a character identifier, or a reference outside that interface.
"""

import numpy as np
from critical import sensitive, windows
from cross_size import EXTRA, GRID
from polish import evaluate, grades, likeness, pinned_planes, update
from quality import SIZES
from voting import binarize

GROUPS = ((32, 40, 64, 96), (192, 512))
ALL = (*SIZES, *EXTRA)
MAX_LOSS = 0.0005
STEPS = 6
RULES = ("initial", "expanded", "confident")


def disputes(logit, target, mask):
    """Weighted cost of flips changing the 8/4-connected neighbourhood."""
    idx = np.nonzero((target >= 128) != (mask >= 128))
    keep = sensitive(windows(target, idx)) | sensitive(windows(mask, idx))
    chosen = tuple(k[keep] for k in idx)
    odds = np.abs(logit[chosen]).clip(0.01, 6.0)
    return np.bincount(chosen[0], weights=odds, minlength=len(mask))


def score(target, masks, over, logits):
    base, flags = grades(target, masks, over)
    risk = np.zeros(len(base))
    for s in logits:
        r = disputes(logits[s], target[s], masks[s])
        for gid in over[s]:
            r[gid - 1] += 32.0
        flags[s] = r > 0
        risk += r
    return base, risk, flags, likeness(target[256], masks[256])


def subset(d, keys, idx):
    return {s: d[s][idx] for s in keys}


def improve(initial, primary, logits, *, steps=STEPS, max_loss=MAX_LOSS, groups=GROUPS):
    """Refit local failures. A trial must work at the original sizes too.

    The sparse solver works on at most eight levels. Split the six additional
    levels into two passes and rescore all ten levels after each candidate.
    """
    levels = tuple(s for group in groups for s in group)
    if (
        set(primary) != set(SIZES)
        or not levels
        or len(set(levels)) != len(levels)
        or any(not 1 <= len(group) <= 4 for group in groups)
        or set(logits) != set(levels)
        or set(levels) & set(SIZES)
    ):
        raise ValueError("incomplete size constraints")
    sizes = (*SIZES, *levels)
    n = len(initial["paths"])
    target = {**primary, **{s: binarize(logits[s]) for s in levels}}
    masks, _, outside = evaluate(initial, GRID, sizes)
    costs, risk, _, native = score(target, masks, outside, logits)
    initial_risk = risk.copy()
    minimum = native - max_loss
    paths = list(initial["paths"])
    codes = np.zeros(n, int)
    for stage, group in enumerate(groups):
        keys = (*SIZES, *group)
        possible = np.zeros(n, bool)
        for s in group:
            possible |= disputes(logits[s], target[s], masks[s]) > 0
        ids = np.flatnonzero(possible)
        if not len(ids):
            continue
        pins = {s: np.zeros((len(ids), s, s), bool) for s in keys}
        now = subset(masks, sizes, ids)
        flags = {s: np.zeros(len(ids), bool) for s in SIZES}
        for s in group:
            flags[s] = disputes(logits[s][ids], target[s][ids], now[s]) > 0
        trial = {"paths": [paths[i] for i in ids], "side": initial["side"]}
        for step in range(steps):
            goal = subset(target, sizes, ids)
            planes = pinned_planes(
                goal,
                {s: now[s] for s in keys},
                flags,
                pins,
                margin=min(9.0, 1.25 * 1.65**step),
                pull=0.0,
                band=0,
                force=100.0,
            )
            trial = update(trial, GRID, planes, limit=0.18, step=0.96, iterations=15)
            tiles, _, outside = evaluate(trial, GRID, sizes)
            current, uncertainty, events, native_i = score(
                goal, tiles, outside, subset(logits, levels, ids)
            )
            keep = (
                (native_i >= minimum[ids])
                & (current <= costs[ids])
                & (uncertainty + 1e-6 < risk[ids])
            )
            for j in np.flatnonzero(keep):
                i = ids[j]
                paths[i] = trial["paths"][j]
                codes[i] = stage * 100 + step + 1
                for s in sizes:
                    masks[s][i] = tiles[s][j]
            accepted = ids[keep]
            costs[accepted] = current[keep]
            risk[accepted] = uncertainty[keep]
            if step + 1 == steps:
                break
            remaining = np.flatnonzero(
                (risk[ids] > 0) & np.logical_or.reduce([events[s] for s in keys])
            )
            if not len(remaining):
                break
            trial = {
                "side": initial["side"],
                "paths": [trial["paths"][i] for i in remaining],
            }
            now = subset(tiles, keys, remaining)
            flags = subset(events, keys, remaining)
            pins = subset(pins, keys, remaining)
            ids = ids[remaining]
    return {"paths": paths, "side": initial["side"]}, codes, initial_risk, risk


def variants(initial, primary, logits, groups=GROUPS):
    adjusted, codes, before, after = improve(initial, primary, logits, groups=groups)
    for rule, cutoff in zip(RULES, (np.inf, 0.0, np.log(3)), strict=True):
        use = (before - after) > cutoff
        chosen = {
            "side": initial["side"],
            "paths": [
                (adjusted if move else initial)["paths"][j]
                for j, move in enumerate(use)
            ],
        }
        yield rule, chosen, np.where(use, codes, 0), np.where(use, after, before)
