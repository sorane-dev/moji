"""Can a single set of KAGE parameters express a difference within a glyph?

Only the 129 variants in the existing comparison, aligned at the cut.
The gap oracle can see the master and is allowed a different choice for
every pair, even if its strokes recur in other pairs of the same glyph.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from sources import ROOT, hash_of
from tip_exchange import groups, FACES
from tip_serif_path import rows, wing
from tip_serif_test import differences, metrics, average
from tip_serif import rise, decode
from tip_matrix import Matrix
from tip_fit import paths


def partners(chars, hand):
    pairs = []
    for ids in groups(np.c_[chars, hand]):
        if len(ids) > 1:
            i, j = np.triu_indices(len(ids), k=1)
            pairs.append(np.c_[ids[i], ids[j]])
    return np.vstack(pairs).T


def oracles(height, goal, i, j):
    # Endpoints cannot move. For each pair, minimize *only* its gap error.
    # Also record the sum of the errors of its two individual heights.
    shared = []
    independent = []
    both = []
    separate = []
    for k in range(0, len(i), 128):
        a, b = i[k : k + 128], j[k : k + 128]
        p = height[a] - goal[a, None]
        q = height[b] - goal[b, None]
        shared.append(abs(p - q).min(1))
        independent.append(abs(p[:, :, None] - q[:, None, :]).min((1, 2)))
        both.append((abs(p) + abs(q)).min(1) * 0.5)
        separate.append((abs(p).min(1) + abs(q).min(1)) * 0.5)
    return {
        key: np.concatenate(v)
        for key, v in zip(
            ["gapShared", "gapIndependent", "heightShared", "heightIndependent"],
            [shared, independent, both, separate],
        )
    }


def closest(arcs, ids, heights, areas, drawing, feature):
    # Only predicted features and the 129 alternatives enter this decision.
    batches = []
    for s in range(0, len(ids), 128):
        q = slice(s, s + 128)
        delta = arcs[ids[q]] - drawing[q, None]
        batches.append(np.linalg.norm(delta, axis=3).mean(2))
    error = np.vstack(batches)
    up = abs(heights - feature[:, 0, None])
    mass = abs(areas - feature[:, 1, None]) / 100
    return dict(
        byHeight=up.argmin(1), byShape=error.argmin(1), byShapeAndRise=(error + up + mass).argmin(1)
    )


def run(root, dest, scope, model):
    base = root / "nibs"
    folder = base / dest
    h, meta = rows(base, scope, "kage")
    other = folder / f"{scope}-kage.npz"
    methods = ["kage", "echo-long", "transfer", model]
    with np.load(other) as q:
        assert np.array_equal(q["pair"], h["pair"])
        scores = {k: q[k] for k in methods}
        code = q[model + "-code"]
    split = 2 if scope == "held" else 1
    reg = base / ("held" if scope == "held" else "control") / f"choices{split}.json"
    choices = json.loads(reg.read_text())
    assert choices["variants"] == hash_of(base / "range" / "info.json")
    indices, tags, features, arcs, available = paths(base / "range", base, split)
    lookup = {k: j for j, k in enumerate(indices)}
    ids = np.asarray([lookup[x] for x in h["pair"][:, 0]])
    assert np.all(tags[ids, 5] == 0)
    f = features[ids]
    hands = h["hand"]
    table = choices["lookup"]
    params = np.array([table[FACES[j]]["parameters"][0][0] for j in hands])
    pick = h["goalIndex"]
    goal = h["goal"][pick]
    g = h["goalFeatures"][pick]
    scores["tuned"] = metrics(arcs[ids, params], goal, f, g)
    n = arcs.shape[1]
    assert n == 129
    feature = []
    for k in range(0, len(ids), 256):
        ix = ids[k : k + 256]
        arc = arcs[ix].reshape(-1, 97, 2)
        w = np.repeat(features[ix, 3], n)
        feature.append(np.c_[rise(arc, w), wing(arc, w)].reshape(len(ix), n, 2))
    feature = np.vstack(feature)
    height = feature[:, :, 0]
    assert abs(height[:, 0] - scores["kage"][:, 7]).max() < 0.01
    generated = decode(Matrix(root), code, f)
    wanted = np.column_stack([rise(generated, f[:, 3]), wing(generated, f[:, 3])])
    assert abs(wanted - scores[model][:, 7:9]).max() < 0.1
    picked = closest(arcs, ids, height, feature[:, :, 1], generated, wanted)
    # An intentionally unattainable comparison. Reveal the true answer,
    # then find the closest of the same alternatives by physical distance.
    best = []
    for s in range(0, len(ids), 128):
        q = slice(s, s + 128)
        delta = arcs[ids[q]] - goal[q, None]
        best.append(np.linalg.norm(delta, axis=3).mean(2).argmin(1))
    picked["oracleArc"] = np.concatenate(best)
    for name, param in picked.items():
        scores[name] = metrics(arcs[ids, param], goal, f, g)
    truth = h["truth"]
    i, j = partners(h["chars"], hands)
    sources = oracles(height, truth, i, j)
    diff = abs(truth[i] - truth[j])
    model_error = scores[model][:, 7] - truth
    model_gap = abs(model_error[i] - model_error[j])
    target = abs(feature[:, :, 1] - scores["kage"][:, 10, None])
    result = dict(
        rows=meta,
        data=hash_of(other),
        params=hash_of(reg),
        n=n,
        model=model,
        parameters={FACES[j]: int(params[hands == j][0]) for j in np.unique(hands)},
    )
    for label, view in [("all", hands >= 0), ("mincho", hands < 14), ("gothic", hands >= 14)]:

        def report(keep):
            if not keep.any():
                return dict(n=0)
            record = {k: differences(v, i[keep], j[keep]) for k, v in scores.items()}
            oracle = {k: float(v[keep].mean()) for k, v in sources.items()}
            wins = {
                k: int((model_gap[keep] + 0.05 < sources[k][keep]).sum())
                for k in ["gapShared", "gapIndependent"]
            }
            return dict(
                n=int(keep.sum()),
                characters=int(len(np.unique(h["chars"][i[keep]]))),
                scores=record,
                oracle=oracle,
                modelLower=wins,
            )

        def atom(x):
            return float(x[view].mean())

        gap = view[i]
        single = {k: average(v[view]) for k, v in scores.items()}
        pure = np.ptp(height[i] - height[j], axis=1)
        # Pre-extraction failures revert to the native setting, as before.
        fixed = gap & (pure < 0.05)
        result[label] = dict(
            single=single,
            pairs=report(gap),
            distinct=report(gap & (diff >= 5)),
            fixed=report(fixed),
            fixedDistinct=report(fixed & (diff >= 5)),
            oracleHeight=atom(abs(height - truth[:, None]).min(1)),
            oracleArea=atom(target.min(1)),
            sameAsNative=int((np.ptp(height[view], axis=1) < 0.05).sum()),
            complete=int(available[ids[view]].all(1).sum()),
            nearerThanOracle={
                k: int((scores[model][view, 0] + 0.05 < scores[k][view, 0]).sum())
                for k in ["oracleArc"]
            },
        )
        print(label, view.sum(), gap.sum(), (gap & (diff >= 5)).sum(), (fixed & (diff >= 5)).sum())
        print("gap", {k: v["mae"] for k, v in result[label]["pairs"]["scores"].items()})
        print("oracle", result[label]["pairs"]["oracle"], result[label]["pairs"]["modelLower"])
    np.savez(
        folder / f"{scope}-contrast.npz",
        i=i,
        j=j,
        tuned=scores["tuned"],
        tunedParameter=params,
        **{name: scores[name] for name in picked},
        **{name + "-setting": v for name, v in picked.items()},
        drive=height,
        ok=available[ids],
        **sources,
    )
    (folder / f"{scope}-contrast.json").write_text(
        json.dumps(result, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="serif-dev")
    p.add_argument("--scope", choices=["valid", "held"], default="valid")
    p.add_argument("--model", default="serif-turn:single")
    run(**vars(p.parse_args()))
