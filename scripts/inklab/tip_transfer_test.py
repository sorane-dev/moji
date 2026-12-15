"""Compare transfer, copying, and erasing on identical test cuts.

A parallel pair uses one font for the stump and a different one for
the reference set and the answer. For live (KAGE) input, use exactly
the previous blind matching. Do not choose among samples using the answer.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from sources import ROOT, hash_of
from tip_compare import Cast, match
from tip_exam import measure, MEASURES
from tip_net import restore
from tip_matrix import BAND, Matrix, scaffold
from tip_parallel import data, trial, Bank, reference_shapes
from tip_exchange import FACES, HOLD
from tip_prior import Context


def requested(h, cast):
    t = h["tags"]
    pairs = []
    for face in np.unique(t[:, 0]):
        sans = (14 <= face <= 20) or face in (21, 22, 26, 27)
        keep = np.flatnonzero((t[:, 0] == face) & (t[:, 3] != 4))
        idx = cast.select(int(t[keep[0], 3]), sans)
        i, j, _ = match(cast.tags[idx], cast.feat[idx], t[keep, 2:5], h["features"][keep])
        pairs.append(np.c_[idx[i], keep[j]])
    return np.vstack(pairs).astype(np.int32)


def height(points, f, kind):
    # Top of a serif and leftmost point of a hook, from the relevant
    # edge of the opening. In the two falling strokes, track the normal
    # offset of the tip relative to the centre of the cut.
    x = points[:, :, 0]
    y = points[:, :, 1]
    v = y[np.arange(len(x)), np.argmax(x, axis=1)].copy()
    v[kind == 0] = (-y.min(1) - f[:, 3] * 0.5)[kind == 0]
    v[kind == 3] = (y.max(1) - f[:, 3] * 0.5)[kind == 3]
    return v


def features(a, b, f, g, k):
    m = measure(a, b)
    x, y = height(a, f, k), height(b, g, k)
    return np.column_stack([m, np.abs(x - y), x, y])


def record(e, k):
    if len(k) == 0:
        return dict(n=0)
    groups = [e[k == j].mean(0) if (k == j).any() else np.zeros(e.shape[1]) for j in range(4)]
    return dict(
        n=np.bincount(k, minlength=4).tolist(),
        mean=np.mean(groups, axis=0).round(5).tolist(),
        roles=np.array(groups).round(5).tolist(),
    )


def report(x, k, face):
    out = record(x, k)
    out["cuts"] = {FACES[i]: record(x[face == i], k[face == i]) for i in np.unique(face)}
    return out


def infer(model, query, refs):
    return model.encode(query, refs)[1]


@torch.inference_mode()
def measure_case(root, m, bank, h, name, cast, models, pts, cache):
    pair = requested(h, cast) if name == "kage" else trial(h, name)
    a, b = pair.T
    t = h["tags"][b]
    k = t[:, 4]
    source = cast.feat if name == "kage" else h["features"]
    q = torch.tensor(np.column_stack([cast.queries, cast.photo])) if name == "kage" else bank.x
    f, g = source[a], h["features"][b]
    if name == "kage" and t[0, 3] == 2:
        old = np.load(root / "nibs" / "held" / "engine2.npz")["labels"]
        # The previous archive also contains the known fonts and the duplicate.
        old = old[np.isin(old[:, 0], [FACES.index(f) for f in HOLD])]
        assert len(old) == 10692
        assert np.array_equal(old, np.c_[t[:, [0, 2, 3, 4]], a, t[:, 1]])
    methods = ["source", *models] if name != "same" else list(models)
    scores = {key: [] for key in methods}
    codes = {key: [] for key in models}
    den = m.scale**0.76
    for start in range(0, len(k), 768):
        s = slice(start, start + 768)
        fg = f[s]
        base = scaffold(fg[:, 3], fg[:, 2])
        x = q[a[s]]
        z = x[:, :16], x[:, 16:], bank.ids[b[s]]
        for method in methods:
            if method == "source":
                drawn = (cast.original if name == "kage" else pts)[a[s]]
            else:
                draws = infer(models[method], z, bank.refs)
                u = draws.numpy()
                drawn = base + ((u * den) @ m.basis + m.mean).reshape(-1, 97, 2) * BAND
                codes[method].append(u)
            scores[method].append(features(drawn, pts[b[s]], fg, g[s], k[s]))
    results = {}
    values = {n: np.vstack(v) for n, v in scores.items()}
    print(name, len(t))
    for n, v in values.items():
        r = report(v, k, t[:, 0])
        print(
            n,
            f"{r['mean'][0]:.3f}",
            np.round(np.array(r["roles"])[:, 0], 2),
            "turn",
            round(r["mean"][2], 2),
            "feature",
            np.round(np.array(r["roles"])[:, 7], 2),
            flush=True,
        )
        if "echo-long" in values:
            d = values["echo-long"][:, 0] - v[:, 0]
            r["closerThanEcho"] = int(np.sum(d > 0))
            r["worseThanEcho"] = int(np.sum(d < 0))
        results[n] = r
    if cache:
        cache.parent.mkdir(exist_ok=True, parents=True)
        np.savez(
            cache,
            pairs=pair,
            tags=t,
            **values,
            **{n + "-code": np.vstack(v) for n, v in codes.items()},
        )
    return results


def run(o):
    m = Matrix(o.root)
    torch.set_num_threads(o.threads)
    models = {}
    seals = {}
    for name in o.methods:
        source, _, scale = name.partition("@")
        path = o.root / "nibs" / source
        model, cfg = restore(path)
        assert cfg["basis"] == m.stamp
        models[name] = Context(model, o.root, float(scale)) if scale else model
        seals[name] = hash_of(path / "model.safetensors")
    output = dict(
        basis=m.stamp, weights=seals, measures=[*MEASURES, "featureError", "prediction", "goal"]
    )
    cast = Cast(o.root) if "kage" in o.modes else None
    for scope in o.scopes:
        print(scope)
        h = data(o.root, scope)
        bank = Bank(h, "cpu")
        pts = reference_shapes(o.root, h)
        out = {}
        for mode in o.modes:
            path = o.root / "nibs" / o.run / (scope + "-" + mode + ".npz")
            out[mode] = measure_case(o.root, m, bank, h, mode, cast, models, pts, path)
        output[scope] = out
    path = o.root / "nibs" / o.run / "measurements.json"
    path.write_text(json.dumps(output, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["echo-long", "parallel"])
    p.add_argument("--run", default="transfer-dev")
    p.add_argument(
        "--scopes", choices=["dev", "valid", "held"], nargs="+", default=["dev", "valid"]
    )
    p.add_argument(
        "--modes",
        nargs="+",
        choices=["parallel", "same", "kage"],
        default=["kage", "same", "parallel"],
    )
    p.add_argument("--threads", type=int, default=3)
    run(p.parse_args())
