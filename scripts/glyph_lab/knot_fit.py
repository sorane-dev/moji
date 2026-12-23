"""Measure discrete curve variants in the browser and protect native screens.

Use a secondary objective counting the remaining conflicting pixels so that a
glyph with several independent errors can be repaired in more than one step.
No high-resolution reference other than the measured 512 image is consulted.
"""

from time import monotonic

import numpy as np
from canvas_fit import SIZES, grade, measure
from canvas_knots import WIDTH, search
from canvas_repair import CHUNK
from dense_fit import emit
from dense_study import DENSE, failures
from joint_fit import take
from native_fit import check
from polish import likeness
from precision import SIZE
from preflight import pack
from scale_collect import PANELS, necessary_pixels

GROUP = "knots"
LABEL = "knots16"
ROUNDS = 9
MAX_BATCH = 38
BUDGET = 0.00036
ALLOWANCE = 0.001
DIRECTIONS = 7


def issues(ref, actual, flags, i, memo=None):
    sites = []
    for s, v in zip(SIZES, flags, strict=True):
        if v == 0:
            continue
        left = ref[s][i]
        right = actual[s][i]
        if memo is None:
            disputed=necessary_pixels(left,right)
        else:
            # The topology test depends only on the mismatch mask and
            # its stable traversal order. Keep the cost per candidate.
            flat=np.flatnonzero((left>=128)!=(right>=128))
            if len(flat)<=24:
                gaps=np.abs(right.ravel()[flat].astype(float)-127.5)
                flat=flat[np.argsort(-gaps,kind="stable")]
            key=(s,flat.tobytes())
            if key not in memo:
                memo[key]=necessary_pixels(left,right)
            disputed=memo[key]
        for y, x in disputed:
            distance = abs(float(right[y, x]) - 127.5)
            sites.append((s, int(y), int(x), 1 if left[y, x] >= 128 else -1, distance))
    return sites


def merit(sites):
    return sum(1.0 + min(e[4] / 32.0, 1.5) for e in sites)


def native(paths, source, ids):
    status = []
    fine = []
    for j in range(0, len(ids), CHUNK):
        step = slice(j, j + CHUNK)
        ink, _, bounds = emit(pack(paths[step]), PANELS, DENSE, False)
        target = take(source, ids[step])
        status.append(grade(target, ink, bounds)[0].max(axis=1))
        fine.append(likeness(target[512], ink[512]))
    return np.concatenate(status), np.concatenate(fine)


def baseline(batch, obs, web):
    paths = batch["paths"]
    n = check(obs)
    if (
        batch["side"] != SIZE
        or len(paths) != n
        or set(web) != set(SIZES)
        or any(x.shape != (n, s, s) for s, x in web.items())
    ):
        raise ValueError("incompatible canvas and FreeType panels")
    canvas, clip = measure(batch)
    flags, quality = grade(web, canvas, clip)
    hard, fidelity = native(paths, obs, np.arange(n))
    ok = (hard == 0) & (flags.max(axis=1) < 1024)
    current = [issues(web, canvas, f, j) if ok[j] else [] for j, f in enumerate(flags)]
    return flags, quality, fidelity, current


def rank(original, now, price, score, quality):
    # More correct views have absolute priority. A partial step is useful
    # only if it decreases the remaining cost, including position errors.
    gain = int(original.sum() - now.sum())
    return (gain, -price + 48.0 * score + 140.0 * quality)


def seek(batch, obs, web, *, rounds=ROUNDS, width=WIDTH, propose=search,
         budget=BUDGET,allowance=ALLOWANCE,keep_all=False,directions=DIRECTIONS):
    if (rounds < 1 or rounds > ROUNDS or width > WIDTH or width<1 or directions<1
        or not np.isfinite([budget,allowance]).all() or min(budget,allowance)<0):
        raise ValueError("invalid search budget")
    start = monotonic()
    flags, quality, high, active = baseline(batch, obs, web)
    live = batch["paths"].copy()
    before = flags.copy()
    results = [[] for _ in live]
    best = [
        rank(f, f, merit(sites), 0.0, 0.0)
        for f, sites in zip(flags, active, strict=True)
    ]
    print(
        "initial",
        len(live),
        sum(map(bool, active)),
        int(flags.sum()),
        int((flags.sum(axis=1) == 0).sum()),
        round(monotonic() - start, 2),
        flush=True,
    )
    for turn in range(rounds):
        ids = [i for i, s in enumerate(active) if s]
        total = verified = steps = 0
        if not ids:
            break
        for lo in range(0, len(ids), MAX_BATCH):
            keys = []
            paths = []
            for i in ids[lo : lo + MAX_BATCH]:
                variants = propose(live[i], active[i], turn, width=width)
                keys.extend([i] * len(variants))
                paths.extend(variants)
            if not paths:
                continue
            keys = np.asarray(keys)
            total += len(keys)
            target = take(web, keys)
            actual, over = measure(pack(paths))
            change, grade_web = grade(target, actual, over)
            delta = grade_web - quality[keys]
            shortlist = []
            updates = {}
            feasible = (change <= flags[keys]).all(1) & (delta >= -allowance)
            for k in np.unique(keys):
                options = np.flatnonzero(feasible & (keys == k))
                choices = []
                memo={}
                for j in options:
                    sites = issues(target, actual, change[j], j, memo)
                    cost = merit(sites)
                    score = rank(before[k], change[j], cost, delta[j], 0.0)
                    if score > best[k]:
                        choices.append((score, int(j)))
                        updates[j] = (sites, cost)
                for _, j in sorted(choices, reverse=True)[:directions]:
                    shortlist.append(j)
            if not shortlist:
                continue
            pair = keys[shortlist]
            rejects, amount = native([paths[j] for j in shortlist], obs, pair)
            verified += len(pair)
            for i, j in enumerate(shortlist):
                k = keys[j]
                shift = float(amount[i] - high[k])
                if rejects[i] or shift < -budget:
                    continue
                sites, cost = updates[j]
                score = rank(before[k], change[j], cost, delta[j], shift)
                take_step = score > best[k] and not np.any(change[j] > flags[k])
                if take_step:
                    live[k] = paths[j]
                    active[k] = sites
                    best[k] = score
                    flags[k] = change[j]
                    steps += 1
                # Later clean-up may reject a high-ranked contour. Keep viable
                # alternatives without changing the greedy search trajectory.
                if score[0] > 0 and (take_step or keep_all):
                    results[k].append(
                        {
                            "turn": turn + 1,
                            "path": paths[j],
                            "flags": change[j].tolist(),
                            "cost": cost,
                            "web": float(delta[j]),
                            "fine": shift,
                        }
                    )
        print(
            "knots",
            turn + 1,
            len(ids),
            total,
            verified,
            steps,
            int(flags.sum()),
            int((flags.sum(axis=1) == 0).sum()),
            round(monotonic() - start, 2),
            flush=True,
        )
    return {"initial": before.tolist(), "choices": results}


def choose(batch, cases, *, budget=BUDGET, allowance=ALLOWANCE, valid=None):
    flags = np.asarray(cases["initial"], int)
    chosen = batch["paths"].copy()
    steps = np.zeros(len(chosen), int)
    if len(chosen) != len(cases["choices"]) or flags.shape != (len(chosen), len(SIZES)):
        raise ValueError("invalid knot candidates")
    for j, rows in enumerate(cases["choices"]):
        if not rows:
            continue
        candidates = sorted(
            rows,
            key=lambda r: rank(
                flags[j], np.asarray(r["flags"]), r["cost"], r["web"], r["fine"]
            ),
            reverse=True,
        )
        for row in candidates:
            item = np.asarray(row["flags"])
            if (
                np.any(item > flags[j])
                or item.sum() >= flags[j].sum()
                or row["web"] < -allowance
                or row["fine"] < -budget
            ):
                raise ValueError("unverified canvas shift")
            if failures([row["path"]], SIZE) or (valid is not None and not valid(row["path"])):
                continue
            flags[j] = item
            steps[j] = row["turn"]
            chosen[j] = row["path"]
            break
    return pack(chosen), flags, steps
