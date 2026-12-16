"""Learn to recover each part from several readings of one print.

Neither the part identifier nor the identity of the root is a feature.
In the supervised loss only, all splits placing the right letter on the
right side are equally valid. A latent split for one side need not be
a good split for the other. Compare with a shared split at evaluation.
"""

import argparse
import json
from collections import Counter, defaultdict
from math import exp, log, log1p
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from sources import hash_of

from .triage import GROUPS, check, expected, symbol


def features(row, item, j, r, gold=None):
    axis = item["axis"]
    p = item["parts"]
    q = p[j][r]
    other = p[1 - j][0]
    x, y, a, b = q["placement"]["rect"]
    n = log1p(q["total"] - int(gold is not None and symbol(gold) == chr(q["scalar"])))
    d = max(0.0, (0.5 - abs(item["mass"] - 0.5)))
    _, _, w, h = item["regions"][j]
    primary = r == 0
    method = item["method"]
    axis_score = row["horizontal"] if not axis else 1.0 - row["horizontal"]

    def lead(k):
        return max(
            -0.3,
            min(
                0.3,
                q[k] - max((v[k] for i, v in enumerate(p[j]) if i != r), default=0.0),
            ),
        )

    return [
        axis_score,
        min(0.5, axis_score),
        axis,
        j,
        method == "model",
        method == "seam",
        primary,
        r,
        q["neural"],
        q["shape"],
        q["score"],
        lead("neural"),
        lead("shape"),
        lead("score"),
        other["neural"],
        other["shape"],
        other["score"],
        d,
        min(item["cut"], 0.08),
        item["cut"] == 0,
        (w if not axis else h) / 128.0,
        (h if not axis else w) / 128.0,
        (abs(x) + abs(a - 200)) / 200.0,
        (abs(y) + abs(b - 200)) / 200.0,
        n,
        n > 0,
        primary and method == "model",
        q["neural"] * q["shape"],
        min(q["neural"], other["neural"]),
        n * q["neural"],
    ]


def source(folder, g):
    with (folder / g / "divisions.jsonl").open() as file:
        yield from map(json.loads, file)


def matrix(folder, g, limit=None):
    offset, values, positive = [0], [], []
    labels = expected(g)
    lexicon = set((folder / "part-list.txt").read_text().splitlines())
    n = 0
    for (u, axis, parts), row in zip(labels, source(folder, g), strict=limit is None):
        check(row["omit"] == u, "out of order")
        for j in range(2):
            begin = len(values)
            for k, item in enumerate(row.get("entries", [])):
                right = item["axis"] == axis
                for r, q in enumerate(item["parts"][j]):
                    values.append(
                        features(
                            row,
                            item,
                            j,
                            r,
                            parts[j]
                            if right and g == "learn" and parts[j] in lexicon
                            else None,
                        )
                    )
                    positive.append(right and chr(q["scalar"]) == symbol(parts[j]))
            if not any(positive[begin:]):
                del values[begin:]
                del positive[begin:]
            else:
                offset.append(len(values))
        n += 1
        if limit and n >= limit:
            break
    return np.asarray(values, float), np.array(positive), np.array(offset), n


def learn(folder, l2, limit=None):
    x, yes, off, n = matrix(folder, "learn", limit)
    avg = x.mean(0)
    dev = x.std(0).clip(min=0.002)
    z = (x - avg) / dev
    if not limit:
        check(n == 3395, "incomplete training set")
    i = np.flatnonzero(yes)
    starts = off[:-1]
    targets = np.searchsorted(i, starts)

    def lse(s, begin):
        lengths = np.diff(begin, append=len(s))
        peak = np.maximum.reduceat(s, begin)
        val = np.exp(s - np.repeat(peak, lengths))
        den = np.add.reduceat(val, begin)
        return (peak + np.log(den)).sum(), val / np.repeat(den, lengths)

    def loss(w):
        v = z @ w
        a, d = lse(v, starts)
        b, r = lse(v[i], targets)
        d[i] -= r
        return a - b + 0.5 * l2 * (w @ w), d @ z + l2 * w

    result = minimize(
        loss,
        np.zeros(z.shape[1]),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 240, "ftol": 1e-10},
    )
    check(result.success, result.message)
    weights = result.x / dev
    print(n, len(starts), len(x), l2, result.nit, round(result.fun, 3), flush=True)
    return {
        "version": 1,
        "coefficients": weights.tolist(),
        "intercept": float(-avg @ weights),
        "fit": hash_of(folder / "learn" / "divisions.jsonl") if not limit else "pilot",
    }


def score(row, model):
    entries = row.get("entries", [])
    peaks = []
    for k, item in enumerate(entries):
        pair = []
        for j in (0, 1):
            a = []
            for r, q in enumerate(item["parts"][j]):
                v = features(row, item, j, r)
                s = model["intercept"] + sum(
                    x * y for x, y in zip(model["coefficients"], v, strict=True)
                )
                a.append((s, q))
            pair.append(a)
        peaks.append(pair)
    return peaks


def pool(pairs, row, mode="mixed", together=1.0):
    # Sum the positive weights *within* classes. No class receives a vote
    # for a second variant from the same split.
    if mode == "agreement":
        # A shared split gets a fixed multiplicative prior. Enumerate all
        # pairs so a good component from an unusual split is never pruned.
        roots = defaultdict(list)
        for k, a in enumerate(pairs):
            axis = row["entries"][k]["axis"]
            for t, b in enumerate(pairs):
                if row["entries"][t]["axis"] != axis:
                    continue
                bonus = log(together) if k == t else 0.0
                for x, l in a[0]:
                    for y, r in b[1]:
                        roots[axis, l["scalar"], r["scalar"]].append(
                            (x + y + bonus, k, t, l, r)
                        )
        leaders = []
        for key, values in roots.items():
            s, k, t, l, r = max(values, key=lambda it: it[0])
            total = s + log(sum(exp(a[0] - s) for a in values))
            leaders.append((key, total, k, t, l, r))
        return sorted(leaders, key=lambda e: (-e[1], e[0]))[:5]
    bins = defaultdict(list)
    roots = defaultdict(list)
    for k, (a, item) in enumerate(zip(pairs, row.get("entries", []), strict=True)):
        axis = item["axis"]
        if mode == "model" and item["method"] != "model":
            continue
        if mode == "rule" and item["method"] == "seam":
            continue
        if mode == "seam" and item["method"] == "rule":
            continue
        if mode == "same":
            for x, l in a[0]:
                for y, r in a[1]:
                    roots[axis, l["scalar"], r["scalar"]].append((x + y, k, k, l, r))
        else:
            for j, band in enumerate(a):
                for x, c in band:
                    bins[axis, j, c["scalar"]].append((x, k, c))

    def combined(v):
        best = max(v, key=lambda a: a[0])
        s = best[0]
        if mode != "peak":
            s += log(sum(exp(u[0] - s) for u in v))
        return (s, *best[1:])

    items = defaultdict(list)
    for (axis, j, c), v in sorted(bins.items()):
        items[axis, j].append((c, combined(v)))
    if mode != "same":
        for axis in (0, 1):
            # The first 5 pairs cannot require a 6th component on any side.
            def first(j, axis=axis):
                return sorted(items[axis, j], key=lambda arg: -arg[1][0])[:5]

            for l, (x, k, a) in first(0):
                for r, (y, t, b) in first(1):
                    roots[axis, l, r] = [(x + y, k, t, a, b)]
    all_pairs = [(key, *combined(val)) for key, val in roots.items()]
    return sorted(all_pairs, key=lambda e: (-e[1], e[0]))[:5]


def evaluate(
    folder,
    g,
    model,
    modes=("agreement", "mixed", "same", "model", "peak", "seam", "rule"),
    emit=None,
):
    out = defaultdict(Counter)
    baseline = Counter()
    with (folder / g / "stable.jsonl").open() as orig:
        for (u, axis, parts), row, old in zip(
            expected(g), source(folder, g), map(json.loads, orig), strict=True
        ):
            check(row["omit"] == u == old["omit"], "wrong order")
            key = (axis, *map(ord, map(symbol, parts)))
            oldkey = oldnames = None
            if old.get("trials"):
                oldnames = [v["name"] for v in old["trials"][0]["draft"]["parts"]]
                oldkey = (old["axis"], *map(ord, map(symbol, oldnames)))
            before = key == oldkey
            exact = before and oldnames == list(parts)
            baseline.update({"total": 1, "correct": int(before), "exact": int(exact)})
            trials = score(row, model)
            for mode in modes:
                rank = pool(
                    trials,
                    row,
                    "agreement" if isinstance(mode, int) else mode,
                    mode if isinstance(mode, int) else model.get("together", 1.0),
                )
                c = out[mode]
                ok = bool(rank) and rank[0][0] == key
                hit = [v[0] for v in rank]
                names = [v["placement"]["name"] for v in rank[0][4:]] if rank else None
                c.update(
                    {
                        "correct": int(ok),
                        "wins": int(ok and not before),
                        "losses": int(before and not ok),
                        "exact": int(ok and names == list(parts)),
                        "keepForm": int(
                            ok and (exact if key == oldkey else names == list(parts))
                        ),
                        "top3": int(key in hit[:3]),
                        "menu": int(
                            not before and key in [k for k in hit if k != oldkey][:2]
                        ),
                        "best5": int(key in hit),
                        "axis": int(bool(rank) and rank[0][0][0] == axis),
                    }
                )
                if mode == "agreement" and emit:
                    emit.write(
                        json.dumps(
                            {
                                "omit": u,
                                "rank": [
                                    [k, s, a, b, x["placement"], y["placement"]]
                                    for k, s, a, b, x, y in rank
                                ],
                            },
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        + "\n"
                    )
    return dict(baseline), {m: dict(c) for m, c in out.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--fit", type=float, nargs="+")
    p.add_argument("--model", type=Path)
    p.add_argument("--together", type=float)
    p.add_argument("--evaluate", nargs="+", choices=GROUPS)
    a = p.parse_args()
    if a.fit:
        for reg in a.fit:
            model = learn(a.folder, reg, a.limit)
            if a.together is not None:
                check(a.together >= 1.0, "invalid prior")
                model["together"] = a.together
            stats = evaluate(
                a.folder,
                "val",
                model,
                ("mixed", "same", "agreement")
                if a.together
                else ("mixed", "same", 4, 16, 64),
            )
            print(stats, flush=True)
            if a.model:
                check(len(a.fit) == 1 and not a.limit and a.together, "no pilot export")
                a.model.write_text(json.dumps(model, allow_nan=False) + "\n")
    if a.evaluate:
        model = json.loads(a.model.read_bytes())
        check(
            model["fit"] == hash_of(a.folder / "learn" / "divisions.jsonl"),
            "wrong source",
        )
        for g in a.evaluate:
            with (a.folder / g / "pool.jsonl").open("w") as f:
                first, report = evaluate(a.folder, g, model, emit=f)
            stats = {"model": hash_of(a.model), "baseline": first, "readings": report}
            print(g, stats, flush=True)
            (a.folder / g / "pool.json").write_text(json.dumps(stats, indent=1) + "\n")
