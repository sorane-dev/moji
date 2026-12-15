"""Measure only the missing arc. Centre, flow and part transfer are distinct."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np
import torch

from tip_arcs import SAMPLES
from tip_harvest import FAMILIES, open_data
from tip_matrix import scaffold
from tip_set import Examples
from tip_net import restore
from sources import ROOT, hash_of

MEASURES = ("error", "p90", "turn", "amount", "reach", "shortfall", "step")


def cuts(root, b):
    return np.concatenate([open_data(root, i)[0]["target"] for i in range(len(FAMILIES))])


def area(path):
    a = path[:, :, 0]
    b = path[:, :, 1]
    return ((np.roll(a, -1, axis=1) - np.roll(a, 1, axis=1)) * b).sum(1) * 0.5


def profile(path):
    # Physical dimensions, not a perceptual score.
    x, y = path[..., 0], path[..., 1]
    return np.c_[-y.min(1), y.max(1), x.max(1), y[np.arange(len(y)), x.argmax(1)]]


def measure(trial, goal):
    def heading(p):
        h = p[:, 3:] - p[:, :-3]
        return h / np.maximum(0.0001, np.linalg.norm(h, axis=-1, keepdims=True))

    a, b = heading(trial), heading(goal)
    change = np.degrees(np.arccos(np.sum(a * b, -1).clip(-1, 1))).mean(1)
    diff = np.linalg.norm(trial - goal, axis=2)
    base = area(goal)
    ink = np.abs(area(trial) - base) / np.maximum(1.0, abs(base))
    # Excess or loss of reach of the cap in its own transverse axis.
    extent = abs(profile(trial)[:, :2] - profile(goal)[:, :2]).max(1)
    shrink = profile(goal)[:, 2] - profile(trial)[:, 2]
    step = np.diff(trial, axis=1)
    kink = np.linalg.norm(step[:, 1:] - step[:, :-1], axis=2).max(1)
    return np.column_stack(
        [diff.mean(1), np.quantile(diff, 0.90, axis=1), change, ink, extent, shrink, kink]
    )


def adaptive(master, features, out, kind):
    # Match register (depth), stem width at the cut, and incoming slope.
    # Taper the width correction smoothly into the interior.
    start = features[:, 3]
    d = out[:, 2] / features[:, 2]
    path = master * d[:, None, None]
    x = path[:, :, 0]
    f = (x / out[:, 2, None]).clip(0, 1)
    w = out[:, 3] / start / d
    end = np.minimum(1.28, np.maximum(0.78, w**0.52))
    m = (features[:, 5] + features[:, 7]) * 0.5
    yaw = (out[:, 5] + out[:, 7]) * 0.5
    path[:, :, 1] = path[:, :, 1] * (end[:, None] * f + w[:, None] * (1 - f)) + (yaw - m)[
        :, None
    ] * x * (1 - f * 0.39)
    return path


def transfer(b, ids, gold):
    v = np.zeros((len(ids), SAMPLES, 2), np.float32)
    w = np.zeros_like(v)
    mean = np.zeros_like(v)
    distances = np.full(len(ids), np.inf)
    member = np.zeros(len(ids), np.int32)
    for font in np.unique(b.tag[ids, 0]):
        for kind in range(4):
            where = np.flatnonzero((b.tag[ids, 0] == font) & (b.tag[ids, 3] == kind))
            if not len(where):
                continue
            q = ids[where]
            u = b.panels[font]
            u = u[(u >= 0) & (b.tag[u, 3] == kind)]
            if not len(u):
                raise ValueError([font, kind])
            assert np.all(b.tag[u, 2] == 4)
            z = b.design[q, None, 4:] - b.design[None, u, 4:]
            metric = (
                z * np.array([0.22, 0.22, 0.40, 0.74, 0.35, 0.35, 2.1, 2.1, 0.45, 0.64, 0.1, 0.1])
            ) ** 2
            c = metric.sum(-1).argmin(-1)
            j = u[c]
            member[where] = j
            v[where] = adaptive(gold[j], b.feat[j], b.feat[q], kind)
            w[where] = (gold[j] - scaffold(b.feat[j, 3], b.feat[j, 2])) + scaffold(
                b.feat[q, 3], b.feat[q, 2]
            )
            zero = np.zeros_like(v[where])
            for ref in u:
                ref_ix = np.full(len(q), ref)
                zz = adaptive(gold[ref_ix], b.feat[ref_ix], b.feat[q], kind)
                zero += zz / len(u)
                dist = np.linalg.norm(zz - gold[q], axis=-1).mean(1)
                distances[where] = np.minimum(distances[where], dist)
            mean[where] = zero
    return {"nearest": v, "fixed": w, "average": mean}, distances, member


@torch.no_grad()
def predict(b, ids, model, flow=False, steps=8, seed=200):
    rng = np.random.default_rng(seed)
    z = []
    samples = []
    for i in range(0, len(ids), 512):
        u = ids[i : i + 512]
        args, _ = b.batch(u)
        if flow:
            initial = rng.standard_normal((len(u), len(b.norm))).astype(np.float32)
            y, w = model.draw(args, b.refset, torch.from_numpy(initial).to(b.device), steps)
            samples.append((w * b.norm).cpu().numpy())
        else:
            q, y = model.encode(args, b.refset)
        z.append((y * b.norm).cpu().numpy())
    out = b.m.restore(np.concatenate(z), b.feat[ids])
    result = {"center": out}
    if flow:
        result["sample"] = b.m.restore(np.concatenate(samples), b.feat[ids])
    return result


def aggregate(labels, stats):
    ans = {}
    for name, mat in stats.items():
        mean = []
        for k in range(4):
            f = mat[labels[:, 3] == k]
            mean.append(f.mean(0))
        means = np.stack(mean)
        ans[name] = {"classes": means.tolist(), "macro": means.mean(0).tolist()}
        print(
            name,
            *[round(v, 3) for v in means[:, 0]],
            "mean",
            round(float(means[:, 0].mean()), 3),
            "angle",
            round(float(means[:, 2].mean()), 2),
            "area",
            round(float(means[:, 3].mean()), 4),
        )
    return ans


def run(opts):
    t = monotonic()
    torch.set_num_threads(2)
    b = Examples(opts.root)
    folder = b.m.folder
    goal = cuts(opts.root, b)
    print("data", round(monotonic() - t, 1))
    for s in opts.split:
        for held in [False, True] if s == 2 or opts.extra else [False]:
            ids = b.restrict(s, held)
            labels = b.tag[ids]
            name = "-held" if held else "-seen"
            print("split", s, name, len(ids), np.bincount(labels[:, 3]))
            results, known, peer = transfer(b, ids, goal)
            stamps = {}
            for method in opts.methods:
                model, config = restore(folder / method)
                assert config["basis"] == b.m.stamp
                stamps[method] = hash_of(folder / method / "model.safetensors")
                out = predict(b, ids, model, method == opts.main)
                results[method] = out["center"]
                if "sample" in out:
                    results["flow"] = out["sample"]
            stats = {k: measure(v, goal[ids]) for k, v in results.items()}
            metrics = aggregate(labels, stats)
            dest = folder / opts.out
            dest.mkdir(exist_ok=True)
            path = dest / ("split" + str(s) + name)
            np.savez(
                path.with_suffix(".npz"), ids=ids, labels=labels, peer=peer, known=known, **stats
            )
            doc = {
                "properties": MEASURES,
                "split": s,
                "reserved": held,
                "count": len(ids),
                "metrics": metrics,
                "model": stamps,
                "input": b.m.stamp,
                "stats": hash_of(path.with_suffix(".npz")),
            }
            path.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")
            print("elapsed", round(monotonic() - t, 1))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["plain", "blind", "draw"])
    p.add_argument("--main", default="draw")
    p.add_argument("--split", nargs="+", type=int, default=[1])
    p.add_argument("--out", default="control")
    p.add_argument("--extra", action="store_true")
    run(p.parse_args())
