"""Restore accurate geometry while preserving measured browser improvements.

Choose whole outlines or local substitutions. The ranking sees only the
specified 13 FreeType and three Chrome images, plus predictions conditional
on them. Check auxiliary scales without loading their reference images.
"""

from time import monotonic

import numpy as np
from canvas_fit import DENSE, SIZES, grade, measure, required
from canvas_repair import CHUNK
from continuum_fit import status
from dense_fit import emit
from dense_study import failures
from joint_fit import GRID, take
from local_curves import Pair
from native_fit import check
from precision import SIZE

GROUP = "hybrid"
LABEL = "hybrid16"
MODES = ("full", "region", "wide", "narrow", "contour", "reverse", "zoom")
LIMIT = 620
PLANS = {
    "native": (0.0009, 0.00003, 0.0, 3.0),
    "balanced": (0.0015, 0.00006, 0.0, 1.0),
    "coverage": (0.0015, 0.00010, 0.6, 0.45),
    "web": (0.0004, 0.00015, 0.25, 0.12),
}


def assess(batch, obs, target, estimates, cut):
    n = len(batch["paths"])
    canvas, clip = measure(batch)
    flags, quality = grade(target, canvas, clip)
    marked = []
    checks = []
    for j in range(0, n, CHUNK):
        sl = slice(j, j + CHUNK)
        piece = {"side": SIZE, "paths": batch["paths"][sl]}
        masks, _, overs = emit(piece, GRID, DENSE, False)
        hard, penalty, active, scores = status(
            masks, overs, take(obs, sl), take(estimates, sl), cut
        )
        checks.append(np.column_stack([hard, penalty, scores, quality[sl]]))
        marked.extend(
            [[(s, y, x) for s, m in row.items() for y, x in m] for row in active]
        )
    sites = [required(target, canvas, i) if flags[i].any() else [] for i in range(n)]
    return flags, np.concatenate(checks), sites, marked


def selections(a, b, sites, reverse):
    if a == b:
        return {}
    pair = Pair(a, b)
    out = {}
    if sites:
        # In the browser conflict regions preserve parts of the screen font.
        out["region"] = pair.splice(sites, 0.80)
        out["wide"] = pair.splice(sites, 4.0)
        out["narrow"] = pair.splice(sites, 0.0)
        out["contour"] = pair.splice(sites, 1.0, entire=True)
    if reverse:
        # The inverse direction is useful for a single predicted pinch point.
        out["reverse"] = pair.splice(reverse, 1.0, invert=True)
        out["zoom"] = pair.splice(reverse, 4.0, invert=True)
    return out


def search(screen, fine, obs, target, estimates, cut):
    begun = monotonic()
    n = check(obs)
    if (
        any(v["side"] != SIZE or len(v["paths"]) != n for v in (screen, fine))
        or set(target) != set(SIZES)
        or set(estimates) != set(GRID) - set(obs)
    ):
        raise ValueError("misaligned sources")
    flags, original, _, reverse = assess(screen, obs, target, estimates, cut)
    output = [[] for _ in range(n)]
    ready = original[:, 0] == 0
    ids = np.flatnonzero(
        ready
        & np.asarray(
            [a != b for a, b in zip(fine["paths"], screen["paths"], strict=True)]
        )
    )
    print(
        "hybrid baseline",
        n,
        len(ids),
        int((flags.sum(1) == 0).sum()),
        round(original[:, 1].sum(), 2),
        flush=True,
    )

    def keep(gid, paths, errors, measures, kind):
        mask = (errors <= flags[gid]).all(1) & (measures[:, 0] == 0)
        for j in np.flatnonzero(mask):
            k = int(gid[j])
            output[k].append(
                {
                    "path": paths[j],
                    "action": MODES.index(kind) + 1,
                    "flags": errors[j].tolist(),
                    "state": measures[j].tolist(),
                }
            )
        return int(mask.sum())

    for j in range(0, len(ids), LIMIT):
        rows = ids[j : j + LIMIT]
        batch = [fine["paths"][k] for k in rows]

        def read(paths, keys):
            return assess(
                {"paths": paths, "side": SIZE},
                take(obs, keys),
                take(target, keys),
                take(estimates, keys),
                cut,
            )

        current, state, affected, _ = read(batch, rows)
        counts = {"full": keep(rows, batch, current, state, "full")}
        plans = {m: [] for m in MODES[1:]}
        for i, k in enumerate(rows):
            pool = selections(batch[i], screen["paths"][k], affected[i], reverse[k])
            used = {batch[i], screen["paths"][k]}
            for name, p in pool.items():
                if p not in used:
                    plans[name].append((k, p))
                    used.add(p)
        for key, pairs in plans.items():
            if not pairs:
                continue
            index = np.asarray([t for t, p in pairs])
            paths = [p for t, p in pairs]
            e, v, _, _ = read(paths, index)
            counts[key] = keep(index, paths, e, v, key)
        print(
            "hybrid",
            j + len(rows),
            len(ids),
            counts,
            round(monotonic() - begun, 1),
            flush=True,
        )
    return {"flags": flags.tolist(), "initial": original.tolist(), "proposals": output}


def rank(state, flags, bias):
    _, penalty, low, high, quality = state
    return (sum(flags), penalty - bias * (730 * high + 180 * low) - 115 * quality)


def candidates(state, before, pool, key):
    web, native, risk, bias = PLANS[key]
    start = rank(state, before, bias)
    result = []
    for item in pool:
        v = item["state"]
        if (
            not len(item["path"])
            or v[0]
            or any(b > a for a, b in zip(before, item["flags"], strict=True))
        ):
            raise ValueError("regressed observation")
        if (
            v[1] > state[1] + risk + 1e-7
            or v[4] + web < state[4]
            or v[3] + native < state[3]
            or v[2] + native * 2 < state[2]
        ):
            continue
        score = rank(v, item["flags"], bias)
        if score < start:
            result.append((score, item))
    return [v for _, v in sorted(result, key=lambda x: x[0])]


def choose(base, cases, key, *, verify=True):
    paths = list(base["paths"])
    flags = np.array(cases["flags"])
    state = np.array(cases["initial"])
    actions = np.zeros(len(paths), int)
    if (
        len(paths) != len(flags)
        or len(paths) != len(cases["proposals"])
        or not np.isfinite(state).all()
    ):
        raise ValueError("inconsistent candidates")
    menus = [
        candidates(state[j], flags[j], items, key)
        for j, items in enumerate(cases["proposals"])
    ]
    rejected = []
    active = [i for i, m in enumerate(menus) if m]
    while active:
        trial = [menus[i][0]["path"] for i in active]
        bad = failures(trial, SIZE) if verify else {}
        retry = []
        for k, i in enumerate(active):
            selected = menus[i].pop(0)
            if k in bad:
                rejected.append([i, selected["action"], bad[k]])
                if menus[i]:
                    retry.append(i)
                continue
            paths[i] = selected["path"]
            flags[i] = selected["flags"]
            state[i] = selected["state"]
            actions[i] = selected["action"]
        active = retry
    detail = {
        "n": len(paths),
        "passed": int((flags.sum(1) == 0).sum()),
        "errors": int(flags.sum()),
        "virtual": float(state[:, 1].sum()),
        "native": float(state[:, 3].mean()),
        "web": float(state[:, 4].mean()),
        "changed": int(np.count_nonzero(actions)),
        "rejected": rejected,
    }
    return {"side": SIZE, "paths": paths}, flags, actions, detail
