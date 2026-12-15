"""Test assignment of two professional endings, including across stems.

The contrastive model compares two actual supplied alternatives. A
generator never sees either of those alternatives. Its score uses the
generated prediction to solve the same two-way assignment afterwards.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from sources import ROOT, hash_of
from tip_binding import MODES, restore, summary, agreement
from tip_exchange import load, FACES, TIGHT, NEAR
from tip_net import restore as pen_model
from tip_matrix import Matrix, encode, BAND
from tip_compare import Cast, match
from tip_fit import paths


def paired(data):
    return data["pairs"][:, :2].T


def tagged(data):
    i, j = paired(data)
    return data["tags"][i, 0], data["tags"][i, 4], data["pairs"][:, 2].astype(bool)


def transfer(root, rows):
    # Match with the same fixed distance and the same class policy as
    # the original KAGE experiment, before any predictions are compared.
    cast = Cast(root)
    tags = rows["tags"]
    f = rows["features"]
    loc = np.full(len(f), -1, int)
    for family in np.unique(tags[:, 0]):
        g = cast.select(2, family >= 14)
        h = np.flatnonzero((tags[:, 0] == family) & (tags[:, 3] == 2))
        order = tags[h, 2:5]
        a, b, _ = match(cast.tags[g], cast.feat[g], order, f[h])
        loc[h[b]] = g[a]
    a, b = paired(rows)
    common = (loc[a] >= 0) & (loc[b] >= 0)
    sub = dict(rows, pairs=rows["pairs"][common])
    use = np.unique(sub["pairs"][:, :2])
    pick = loc[use]
    z = rows["x"].copy()
    z[use, :16] = cast.queries[pick]
    z[use, 16:] = cast.photo[pick]
    sub["x"] = z
    assert np.array_equal(cast.tags[pick, 0], tags[use, 2])
    assert np.array_equal(cast.kind[pick], tags[use, 4])
    folder = root / "nibs"
    lookup = json.loads((folder / "held" / "choices2.json").read_text())
    assert lookup["variants"] == hash_of(folder / "range" / "info.json")
    ids, _, _, arcs, _ = paths(folder / "range", folder, 2)
    loc2 = np.full(len(cast.tags), -1, int)
    loc2[ids] = np.arange(len(ids))
    assert (loc2[pick] >= 0).all()
    variant = np.array([lookup["lookup"][FACES[t[0]]]["parameters"][t[4]][0] for t in tags[use]])
    chosen = arcs[loc2[pick], variant]
    m = Matrix(root)

    def table(y):
        r = encode(y, cast.feat[pick])
        out = np.zeros_like(rows["y"])
        out[use] = (r - m.mean) @ m.basis.T / (m.scale**0.76)
        return out

    return sub, dict(kage=table(cast.original[pick]), tuned=table(chosen)), loc


@torch.inference_mode()
def ink_prediction(root, rows, method, variant="intact"):
    net, cfg = pen_model(root / "nibs" / method)
    tag = rows["tags"]
    results = np.zeros_like(rows["y"])
    pose = rows["x"].copy()
    a, b = paired(rows)
    if variant == "average":
        pose[a, 16:] = pose[b, 16:] = (pose[a, 16:] + pose[b, 16:]) * 0.5
    if variant == "exchange":
        pose[a, 16:], pose[b, 16:] = pose[b, 16:].copy(), pose[a, 16:].copy()
    for family in np.unique(tag[:, 0]):
        refs = np.flatnonzero((tag[:, 0] == family) & (tag[:, 3] == 4))
        ids = np.flatnonzero((tag[:, 0] == family) & (tag[:, 3] != 4))
        r = (
            torch.from_numpy(rows["x"][None, refs, :16]),
            torch.from_numpy(rows["y"][None, refs]),
            torch.ones((1, len(refs)), dtype=torch.bool),
        )
        for k in range(0, len(ids), 1024):
            ii = ids[k : k + 1024]
            inputs = (
                torch.from_numpy(pose[ii, :16]),
                torch.from_numpy(pose[ii, 16:]),
                torch.zeros(len(ii), dtype=torch.long),
            )
            results[ii] = net.encode(inputs, r)[1].numpy()
    return results


def decision(rows, values, scale):
    # Compare the two assignments by squared distance in the same
    # residual curve frame. Numerical differences below one twentieth
    # of an em-unit RMS are counted as indistinguishable predictions.
    a, b = paired(rows)
    y = rows["y"]
    delta = (values[a] - values[b]).astype(float) * scale
    ref = (y[a] - y[b]).astype(float) * scale
    score = (delta * ref).sum(1) / 97
    score[np.linalg.norm(delta, axis=1) < 0.05 * np.sqrt(97)] = 0.0
    return score


@torch.inference_mode()
def assignment(rows, judge, average=False):
    a, b = paired(rows)
    tables = rows["x"].copy()
    if average:
        tables[a, 16:] = tables[b, 16:] = (tables[a, 16:] + tables[b, 16:]) * 0.5
    x = torch.from_numpy(tables)
    y = torch.from_numpy(rows["y"])
    us = []
    vs = []
    for q in range(0, len(x), 2048):
        u, v = judge(x[q : q + 2048], y[q : q + 2048])
        us.append(u)
        vs.append(v)
    u = torch.cat(us)
    v = torch.cat(vs)
    out = ((u[a] - u[b]) * (v[a] - v[b])).sum(1)
    return out.numpy()


def check(data):
    a, b = paired(data)
    ta, tb = data["tags"][a], data["tags"][b]
    fa, fb = data["features"][a], data["features"][b]
    assert (ta[:, 0] == tb[:, 0]).all() and (ta[:, 2] != tb[:, 2]).all()
    assert (ta[:, 3:5] == tb[:, 3:5]).all() and not (ta[:, 3] == 4).any()
    assert len(np.unique(np.r_[a, b])) == len(a) * 2
    assert (fa[:, 2] == fb[:, 2]).all()
    assert (np.abs(fa[:, 3:] - fb[:, 3:]) <= NEAR).all()
    strict = (np.abs(fa[:, 3:] - fb[:, 3:]) <= TIGHT).all(1)
    assert np.array_equal(strict, data["pairs"][:, 2].astype(bool))


def methods(root, data, nets, native):
    scale = Matrix(root).scale ** 0.76 * BAND
    result = {k: decision(data, w, scale) for k, w in native.items()}
    for source in ("blind", "echo-long"):
        result[source] = decision(data, ink_prediction(root, data, source), scale)
    for mode in ("average", "exchange"):
        result["echo-" + mode] = decision(
            data, ink_prediction(root, data, "echo-long", mode), scale
        )
    for mode, net in nets.items():
        result[mode] = assignment(data, net)
        if mode == "full":
            result["full-average"] = assignment(data, net, True)
    return result


def totals(data, values, detail):
    faces, k, exact = tagged(data)
    table = {}
    for name, v in values.items():
        info = summary(data, v)
        if detail:
            info["faces"] = {
                FACES[f]: dict(
                    all=agreement(v[faces == f]), exact=agreement(v[(faces == f) & exact])
                )
                for f in np.unique(faces)
            }
        table[name] = info
        print(
            f"{name:14s}  {info['all']['n']:4d} {info['exact']['n']:4d} {info['all']['rate']:.4f} / {info['exact']['rate']:.4f} / {info['macro']:.4f}",
            " ".join(f"{r['rate']:.3f}" for r in info["roles"]),
            flush=True,
        )
    return table


def paired_scores(data, methods, name, out):
    a, b = paired(data)
    ids = data["tags"]
    with (out / (name + ".npz")).open("wb") as stream:
        np.savez(stream, labels=ids[data["pairs"][:, :2]], exact=data["pairs"][:, 2], **methods)


def run(o):
    torch.set_num_threads(2)
    out = o.root / "nibs" / "exchange"
    source = load(o.root, o.split)
    check(source)
    nets = {}
    saved = {}
    for m in o.modes:
        net, cfg = restore(o.root, m)
        for s, h in cfg["inputs"].items():
            assert hash_of(out / (s + ".npz")) == h
        nets[m] = net
        saved[m] = dict(sha=cfg["model"], step=cfg["epoch"])
    results = dict(
        scope=o.split,
        source=hash_of(out / (o.split + ".npz")),
        models=saved,
        draw={
            k: hash_of(o.root / "nibs" / k / "model.safetensors") for k in ["blind", "echo-long"]
        },
        reference="professional endpoint assignment",
        tieCredit=0.5,
    )

    def assess(label, rows, native):
        print(label, flush=True)
        scores = methods(o.root, rows, nets, native)
        results[label] = totals(rows, scores, o.split == "held")
        paired_scores(rows, scores, o.split + "-" + label, out)

    assess("print", source, {})
    if o.split == "held":
        limited, raw, loc = transfer(o.root, source)
        assess("transfer", limited, raw)
        a, b = paired(limited)
        results["matched"] = int(np.sum(loc >= 0))
        assert np.all(loc[np.r_[a, b]] >= 0)
        with np.load(o.root / "nibs" / "cast.npz") as raw:
            target = raw["feat"]
        delta = np.abs(target[loc[a], 2:] - target[loc[b], 2:])
        identical = (delta <= np.r_[0.0, TIGHT]).all(1)
        both = identical & limited["pairs"][:, 2].astype(bool)
        results["strictBoth"] = {}
        with np.load(out / "held-transfer.npz") as stored:
            for method in results["transfer"]:
                res = stored[method]
                results["strictBoth"][method] = dict(
                    both=agreement(res[both]),
                    sameKAGE=agreement(res[identical]),
                    roles=[agreement(res[both & (limited["tags"][a, 4] == k)]) for k in range(4)],
                )
        print("same KAGE", int(identical.sum()), "both", int(both.sum()))
        np.save(out / "held-kage.npy", loc)
    path = o.out or out / (o.split + "-results.json")
    path.write_text(json.dumps(results, indent=1, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["held", "valid", "dev"], default="dev")
    p.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    p.add_argument("--out", type=Path)
    run(p.parse_args())
