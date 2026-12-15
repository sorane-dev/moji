"""At the SAME KAGE opening, compare a fixed renderer with the neural hand.

Output is generated before matching with external printed faces. Both
alternatives meet the same stump, once in the renderer's geometry. An
explicit second score compensates for unequal cut depths and widths.
Matching is by class and coarse position only and is shared by all arms.
"""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
import json
from time import monotonic

import numpy as np
from scipy.optimize import linear_sum_assignment
import torch

from sources import ROOT, hash_of
from tip_arcs import STEPS
from tip_exam import measure, MEASURES, adaptive
from tip_harvest import FAMILIES, STYLE, open_data
from tip_matrix import format_query
from tip_set import context
from tip_live import Generator
from tip_dev import reference

THRESH = 96.0


class Cast:
    def __init__(self, root):
        self.root = root
        base = root / "nibs"
        self.info = json.loads((base / "atlas.json").read_text())
        if hash_of(base / "cast.npz") != self.info["candidate_sha"]:
            raise ValueError("engine observations changed")
        # [codepoint, split, sans, ring, stroke id, kind]
        with np.load(base / "cast.npz") as a:
            self.__dict__.update(dict(a))
        self.kind = self.tags[:, -1]
        self.queries = format_query(self.feat, self.kind)
        self.photo = context(self.ink).astype(np.float32) / 128.0 - 0.32

    def select(self, split, sans):
        return np.flatnonzero((self.tags[:, 1] == split) & (self.tags[:, 2] == int(sans)))


def groups(ch, k):
    g = defaultdict(list)
    for i, p in enumerate(zip(ch, k)):
        g[p].append(i)
    return g


def landmarks(f, k):
    # Approximate only a class and closing region, not curve shape,
    # thickness, ink, angular quality, or likeness of any tested method.
    return f[:, :2] + STEPS[k] * f[:, 2:3]


def match(label, feat, rows, master, cutoff=THRESH):
    k = label[:, -1]
    t = rows[:, 2]
    source = groups(label[:, 0], k)
    ref = groups(rows[:, 0], t)
    a, b = landmarks(feat, k), landmarks(master, t)
    selected = []
    for key, i in source.items():
        if key not in ref:
            continue
        j = ref[key]
        diff = np.linalg.norm(a[i, None] - b[None, j], axis=-1)
        price = np.where(diff <= cutoff, diff, 1.0e5)
        g, h = linear_sum_assignment(price)
        selected.extend((i[u], j[v], diff[u, v]) for u, v in zip(g, h) if diff[u, v] <= cutoff)
    i, j, r = map(np.asarray, zip(*selected))
    assert len(np.unique(i)) == len(i) and len(np.unique(j)) == len(j)
    assert np.all(t[j] == k[i])
    return i, j, r


@torch.inference_mode()
def generate(p, cast, ids, f, seed=None):
    z = (
        torch.as_tensor(cast.queries[ids]),
        torch.as_tensor(cast.photo[ids]),
        torch.full((len(ids),), f, dtype=torch.long),
    )
    if seed is None:
        code = p.model.encode(z, p.refs)[1]
    else:
        noise = (
            np.random.default_rng(seed).standard_normal((len(ids), len(p.den))).astype(np.float32)
        )
        code = p.model.draw(z, p.refs, torch.from_numpy(noise))[1]
    r = (code.numpy() * p.den) @ p.basis + p.mean
    from tip_matrix import scaffold, BAND

    return r.reshape(len(ids), -1, 2) * BAND + scaffold(cast.feat[ids, 3], cast.feat[ids, 2])


def compare(root, cast, nets, f, split, flow):
    sans = f >= 14
    ids = cast.select(split, sans)
    label = cast.tags[ids]
    feat = cast.feat[ids]
    kind = cast.kind[ids]
    trial = {"native": cast.original[ids]}
    for method, net in nets.items():
        trial[method] = generate(net, cast, ids, f)
        if flow == method:
            trial["flow"] = generate(net, cast, ids, f, seed=6049 + f)
    d, _ = open_data(root, f)
    r = np.flatnonzero(d["row"][:, 1] == 4)
    # Only the 16 support glyphs may supply candidate shapes.
    cases = np.r_[kind, d["row"][r, 2]]
    inputs = np.concatenate([feat, d["feat"][r]])
    y = np.concatenate([np.zeros_like(trial["native"]), d["target"][r]])
    trial["nearest"] = reference(
        cases,
        inputs,
        y,
        format_query(inputs, cases),
        np.arange(len(ids)),
        len(ids) + np.arange(len(r)),
    )
    valid = np.flatnonzero(d["row"][:, 1] == split)
    i, j, r = match(label, feat, d["row"][valid], d["feat"][valid])
    j = valid[j]
    goal = d["target"][j]
    results = {}
    for name, arc in trial.items():
        scale = adaptive(arc[i], feat[i], d["feat"][j], kind[i])
        results[name] = np.column_stack([measure(arc[i], goal), measure(scale, goal)])
    tags = np.column_stack([np.full(len(i), f), label[i, 0], label[i, 1], kind[i], ids[i], j])
    count = [np.bincount(x, minlength=4).tolist() for x in (kind, d["row"][valid, 2], kind[i])]
    return {"labels": tags, "separation": r, **results}, count


def run(a):
    torch.set_num_threads(2)
    t = monotonic()
    cast = Cast(a.root)
    path = a.root / "nibs"
    dst = path / a.out
    dst.mkdir(exist_ok=True)
    nets = {name: Generator(a.root, name) for name in a.methods}
    rows = []
    counts = {}
    for j, f in enumerate(FAMILIES):
        if a.split != 2 and STYLE[j] and not a.extra:
            continue
        u, counts[f] = compare(a.root, cast, nets, j, a.split, a.flow)
        rows.append(u)
        print(
            f,
            counts[f][2],
            *(key + " %.2f" % (v[:, 7].mean()) for key, v in list(u.items())[2:]),
            round(monotonic() - t, 1),
            flush=True,
        )
    values = {name: np.concatenate([r[name] for r in rows]) for name in rows[0]}
    name = dst / ("engine" + str(a.split))
    np.savez(name.with_suffix(".npz"), **values)
    meta = {
        "split": a.split,
        "counts": counts,
        "limit": THRESH,
        "input": cast.info,
        "properties": MEASURES + tuple("aligned_" + k for k in MEASURES),
        "methods": {k: hash_of(path / k / "model.safetensors") for k in nets},
        "flow": a.flow,
        "stats": hash_of(name.with_suffix(".npz")),
    }
    name.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n")
    for held in [False, True]:
        take = np.asarray(STYLE)[values["labels"][:, 0]] == held
        if not take.any():
            continue
        print("held", held, "n", take.sum())
        for key, v in list(values.items())[2:]:
            means = np.array(
                [v[take & (values["labels"][:, 3] == k)][:, [0, 7]].mean(0) for k in range(4)]
            )
            print(
                key,
                "raw",
                means[:, 0].round(2),
                round(means[:, 0].mean(), 2),
                "scaled",
                means[:, 1].round(2),
                round(means[:, 1].mean(), 2),
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["plain", "blind", "draw"])
    p.add_argument("--flow", default="")
    p.add_argument("--split", type=int, default=1)
    p.add_argument("--extra", action="store_true")
    p.add_argument("--out", default="control")
    run(p.parse_args())
