"""How far can tuning the existing engine reach on these same openings?

For each target style *and* terminal class select a renderer variation
on only the 16 support characters. Also show an unattainable diagnostic
that selects the least-error setting separately for every revealed answer.
The latter is neither a predictor nor a proof of a mathematical limit.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import numpy as np

from sources import ROOT, hash_of
from tip_compare import match
from tip_exam import adaptive
from tip_harvest import FAMILIES, STYLE, open_data


def paths(folder, store, split):
    meta = json.loads((folder / "info.json").read_text())
    if hash_of(folder / "config.json") != meta["config"]:
        raise ValueError("changed probe table")
    with np.load(store / "cast.npz") as z:
        tags = z["tags"]
        feat = z["feat"]
    selected = np.flatnonzero(np.isin(tags[:, 1], [4, split]))
    loc = np.full(len(tags), -1, int)
    loc[selected] = np.arange(len(selected))
    n = 1 + 2 ** meta["power"]
    data = np.zeros((len(selected), n, 97, 2), np.float32)
    ok = np.zeros((len(selected), n), bool)
    present = np.zeros(len(selected), int)
    for item, stamp in meta["files"].items():
        if hash_of(folder / item) != stamp:
            raise ValueError("changed " + item)
        with np.load(folder / item) as z:
            q = loc[z["ids"]]
            i = q >= 0
            if not i.any():
                continue
            data[q[i]] = z["arc"][i]
            ok[q[i]] = z["valid"][i]
            present[q[i]] += 1
    if np.any(present != 1):
        raise ValueError("uncovered probe rows")
    return selected, tags[selected], feat[selected], data, ok


def score(data, index, stump, out, printed):
    n = data.shape[1]
    values = []
    for q in range(0, len(index), 96):
        sl = slice(q, q + 96)
        curves = data[index[sl]]
        goal = printed[sl, None]
        adj = adaptive(
            curves.reshape(-1, 97, 2),
            np.repeat(stump[sl], n, axis=0),
            np.repeat(out[sl], n, axis=0),
            None,
        ).reshape(curves.shape)

        def dist(v):
            delta = v - goal
            return np.sqrt(delta[..., 0] ** 2 + delta[..., 1] ** 2).mean(-1)

        values.append(np.stack((dist(curves), dist(adj)), -1))
    return np.concatenate(values)


def one(f, split, pool, d):
    selected, tags, feat, arcs, ok = pool

    def classify(phase):
        ids = np.flatnonzero((tags[:, 2] == int(f >= 14)) & (tags[:, 1] == phase))
        reference = np.flatnonzero(d["row"][:, 1] == phase)
        a, b, dist = match(tags[ids], feat[ids], d["row"][reference], d["feat"][reference])
        i, j = ids[a], reference[b]
        err = score(arcs, i, feat[i], d["feat"][j], d["target"][j])
        return i, j, err

    support, _, options = classify(4)
    choice = []
    counts = []
    for k in range(4):
        mask = tags[support, -1] == k
        counts.append(int(mask.sum()))
        if not mask.any():
            choice.append(np.zeros(2, int))
        else:
            choice.append(options[mask].mean(0).argmin(0))
    choice = np.stack(choice)
    i, j, all_values = classify(split)
    kinds = tags[i, -1]
    param = choice[kinds]

    def take(x, inverse=False):
        return np.take_along_axis(x, param[:, None, :], axis=1)[:, 0]

    fit = take(all_values)
    coverage = take(np.repeat(ok[i, :, None], 2, axis=2))
    nvars = arcs.shape[1]
    curve = np.minimum.accumulate(all_values, axis=1)[:, [0, nvars // 4, nvars // 2, nvars - 1]]
    labels = np.column_stack([np.full(len(i), f), tags[i, 0], tags[i, 1], kinds, selected[i], j])
    return dict(
        labels=labels,
        native=all_values[:, 0],
        tuned=fit,
        oracle=all_values.min(1),
        curve=curve,
        available=coverage,
        nvalid=ok[i].sum(1),
    ), dict(pairs=counts, parameters=choice.tolist())


def run(a):
    t = monotonic()
    folder = a.root / "nibs"
    pool = paths(folder / a.variants, folder, a.split)
    aux = {}
    rows = []
    for j, face in enumerate(FAMILIES):
        if STYLE[j] and a.split != 2 and not a.extra:
            continue
        d, _ = open_data(a.root, j)
        result, aux[face] = one(j, a.split, pool, d)
        rows.append(result)
        print(
            face,
            aux[face]["pairs"],
            *(round(result[k][:, 0].mean(), 3) for k in ("native", "tuned", "oracle")),
            round(monotonic() - t, 1),
            flush=True,
        )
    data = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    dest = folder / a.out
    dest.mkdir(exist_ok=True)
    prefix = dest / ("choices" + str(a.split))
    np.savez(prefix.with_suffix(".npz"), **data)
    doc = {
        "lookup": aux,
        "variants": hash_of(folder / a.variants / "info.json"),
        "stats": hash_of(prefix.with_suffix(".npz")),
    }
    prefix.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")
    print("valid", data["available"].mean(0).round(3), data["nvalid"].mean().round(2))
    for held in [False, True]:
        use = np.asarray(STYLE)[data["labels"][:, 0]] == held
        if not use.any():
            continue
        print("held", held, use.sum())
        for key in ("native", "tuned", "oracle"):
            values = np.stack(
                [data[key][use & (data["labels"][:, 3] == k)].mean(0) for k in range(4)]
            )
            print(
                key,
                values[:, 0].round(2),
                round(values[:, 0].mean(), 2),
                values[:, 1].round(2),
                round(values[:, 1].mean(), 2),
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--variants", default="range")
    p.add_argument("--split", type=int, default=1)
    p.add_argument("--extra", action="store_true")
    p.add_argument("--out", default="control")
    run(p.parse_args())
