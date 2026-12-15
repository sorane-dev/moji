"""How much variation does the pen add where real type repeats itself?

Unlike the exchange challenge, include every pair of different characters
with matched openings. Multiple comparisons share terminals, so counts
and quantiles describe this collection, not independent trial outcomes.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
from scipy.spatial import cKDTree

from tip_matrix import Matrix, BAND
from tip_parallel import data, reference_shapes
from tip_exchange import groups, TIGHT, FACES
from sources import ROOT


def strict(t, f, source):
    keys = np.c_[t[:, 0], t[:, 4], f[:, 2]]
    coords = f[:, 3:].astype(np.float64) / TIGHT
    if source is not None:
        keys = np.c_[keys, source[:, 2]]
        coords = np.c_[coords, source[:, 3:].astype(np.float64) / TIGHT]
    for g in groups(keys):
        if len(g) < 2:
            continue
        z = cKDTree(coords[g]).query_pairs(1.00001, p=np.inf, output_type="ndarray")
        if len(z) == 0:
            continue
        i, j = g[z].T
        use = (t[i, 2] != t[j, 2]) & (np.abs(f[i, 3:] - f[j, 3:]) <= TIGHT).all(1)
        if source is not None:
            use &= (np.abs(source[i, 3:] - source[j, 3:]) <= TIGHT).all(1)
        if use.any():
            yield np.c_[i[use], j[use]]


def quantities(z):
    if not len(z):
        return dict(n=0)
    return dict(
        n=len(z),
        median=round(float(np.median(z)), 5),
        p90=round(float(np.quantile(z, 0.90)), 5),
        mean=round(float(z.mean()), 5),
        moreThanTwo=int(np.count_nonzero(z >= 2.0)),
    )


def variation(gold, predicted, idx):
    # Both inputs are distances (RMS in 1,000 units), not coordinates.
    y = gold[idx]
    z = predicted[idx]
    return dict(truth=quantities(y), model=quantities(z), error=quantities(np.abs(y - z)))


def summary(group, exact, separated, truth, guess):
    out = dict(n=int(group.sum()))
    for name, mask in [
        ("repeated", exact),
        ("similar", ~(exact | separated)),
        ("different", separated),
    ]:
        out[name] = variation(truth, guess, group & mask)
    return out


def results(root, run, m, scope, mode, names):
    h = data(root, scope)
    with np.load(root / "nibs" / run / (scope + "-" + mode + ".npz")) as z:
        a, b = z["pairs"].T
        t = z["tags"]
        assert np.array_equal(t, h["tags"][b])
        codes = {name: z[name + "-code"] for name in names}
    if mode == "kage":
        source = np.load(root / "nibs" / "cast.npz")["feat"][a]
    elif mode == "same":
        source = None
        assert (a == b).all()
    else:
        raise ValueError(mode)
    f = h["features"][b]
    goal = reference_shapes(root, h)[b]
    pairs = np.vstack(list(strict(t, f, source)))
    i, j = pairs.T
    ids = t[i, 0]
    kind = t[i, 4]
    d = np.empty((len(i), 2), np.float32)
    for pos in range(0, len(i), 4096):
        s = slice(pos, pos + 4096)
        q = goal[i[s]] - goal[j[s]]
        d[s, 0] = np.sqrt(np.sum(q * q, -1).mean(1))
        d[s, 1] = np.linalg.norm(q, axis=2).mean(1)
    same = d[:, 0] < 0.05
    distinct = d[:, 1] >= 2.0
    all_ = np.full(len(i), True)
    print(scope, mode, len(i), len(np.unique(pairs)), int(same.sum()), int(distinct.sum()))
    rows = {}
    goal_code = h["y"][b] * (m.scale**0.76 * BAND / np.sqrt(97))
    for name, values in codes.items():
        u = values * (m.scale**0.76 * BAND / np.sqrt(97))
        pred = np.empty(len(i), np.float32)
        score = np.empty(len(i), np.float32)
        for pos in range(0, len(i), 60000):
            s = slice(pos, pos + 60000)
            diff = u[i[s]] - u[j[s]]
            pred[s] = np.linalg.norm(diff, axis=1)
            score[s] = np.sum(diff * (goal_code[i[s]] - goal_code[j[s]]), axis=1)
        score[pred < 0.05] = 0.0

        def totals(mask):
            box = summary(mask, same, distinct, d[:, 0], pred)
            v = score[mask & distinct]
            box["assignment"] = dict(n=len(v), wins=int(np.sum(v > 0)), ties=int(np.sum(v == 0)))
            return box

        cols = totals(all_)
        print(name, cols["repeated"]["model"], "distinct", cols["different"]["model"].get("median"))
        rows[name] = dict(
            all=cols,
            byWeight={FACES[w]: totals(ids == w) for w in np.unique(ids)},
            byRole=[totals(kind == k) for k in range(4)],
            subjects={
                FACES[w]: [totals((ids == w) & (kind == k)) for k in range(4)]
                for w in np.unique(ids)
            },
        )
    return dict(terminals=len(np.unique(pairs)), pairs=len(pairs), results=rows)


def run(o):
    m = Matrix(o.root)
    report = {}
    for scope in o.scopes:
        report[scope] = {
            name: results(o.root, o.run, m, scope, name, o.methods) for name in ("same", "kage")
        }
    (o.root / "nibs" / o.run / "repeats.json").write_text(
        json.dumps(report, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--run", default="transfer-dev")
    p.add_argument("--methods", nargs="+", default=["echo-long", "parallel"])
    p.add_argument("--scopes", nargs="+", default=["dev", "valid"])
    run(p.parse_args())
