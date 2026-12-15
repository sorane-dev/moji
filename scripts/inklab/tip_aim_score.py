"""Assess controllable response at a *known* reach, not unguided drawing.

The pair supplies the true displacement of a soft landmark, but neither a
glyph ID nor the target arc. Linear models see the same displacements.
This additional experiment reuses the held characters of the parent study.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from blocks import load_weights
from sources import ROOT, hash_of
from tip_aim import Jobs, Aim, leading, pairs

METHODS = ("fixed", "sine", "linear", "bilinear", "aim")


def elements(query):
    f, code, start, move = query
    plain = move / 50.0
    full = torch.cat([torch.ones_like(move[:, :1]), f, code, start / 110.0, plain], dim=1)
    return [plain, (plain[:, :, None] * full[:, None, :]).flatten(1)]


def estimate(bank, rng):
    n = 65536
    sample = pairs(rng, bank.groups(0), bank.neighbours(0, 64), n)
    target = []
    linear = []
    full = []
    for j in range(0, n, 512):
        q, x, y, _ = bank.batch(sample[j : j + 512])
        a, b = elements(q)
        linear.append(a.numpy())
        full.append(b.numpy())
        target.append((y - x).flatten(1).numpy())
    result = []
    y = np.concatenate(target).astype(float)
    for z in (linear, full):
        x = np.concatenate(z).astype(float)
        slopes = []
        for k in range(4):
            i = bank.tags[sample[:, 0], 3] == k
            u = x[i]
            slopes.append(np.linalg.solve(u.T @ u + np.eye(u.shape[1]) * 2.0, u.T @ y[i]))
        result.append(torch.tensor(np.stack(slopes), dtype=torch.float32))
    return result


def test_pairs(bank, rng):
    # Each eligible position exactly once as source, with a distinct
    # character in the same cut, split and category as the target.
    n = 20
    neighbours = bank.neighbours(2, n)
    first = np.concatenate(bank.groups(2))
    m = neighbours[first]
    eq = bank.tags[first, 1, None] == bank.tags[m, 1]
    available = np.flatnonzero(~eq.all(1))
    weights = (~eq[available]).astype(float) * (1.0 / np.sqrt(1.0 + np.arange(n)))
    run = weights.cumsum(1)
    pos = np.sum(run < rng.random((len(run), 1)) * run[:, -1, None], 1)
    return np.stack((first[available], m[available, pos]), axis=1), len(first)


def mean_metrics(arr, role, subset):
    out = {}
    for j, method in enumerate(METHODS):
        ms = arr[:, j]
        tab = np.asarray([ms[subset & (role == k)].mean(0) for k in range(4)])
        out[method] = {
            "classes": np.round(tab, 5).tolist(),
            "mean": np.round(tab.mean(0), 5).tolist(),
        }
    return out


@torch.inference_mode()
def run(a):
    rng = np.random.default_rng(71143)
    base = a.root / "nibs" / "aim"
    cfg = json.loads((base / "config.json").read_text())
    path = base / "model.safetensors"
    model = load_weights(Aim(cfg["width"]), path, "cpu").eval()
    train = Jobs(a.root, "cpu")
    if train.stamp != cfg["basis"]:
        raise ValueError("matrix mismatch")
    slopes = estimate(train, rng)
    del train
    bank = Jobs(a.root, "cpu", held=True)
    sample, total = test_pairs(bank, rng)
    face, role = bank.tags[sample[:, 0], :][:, [0, 3]].T
    t = torch.linspace(0, 1, 97)
    record = []
    for j in range(0, len(sample), 256):
        ids = sample[j : j + 256]
        q, x, y, axis = bank.batch(ids)
        role_j = role[j : j + len(ids)]
        start, move = q[2:]
        proposals = [x, x + torch.sin(torch.pi * t)[None, :, None] * move[:, None]]
        for feat, layer in zip(elements(q), slopes, strict=True):
            delta = (feat[:, None] @ layer[role_j]).reshape(-1, 97, 2)
            proposals.append(x + delta)
        change = (model(*q) @ bank.basis).reshape(-1, 97, 2)
        proposals.append(x + change)
        # Origin and width are unchanged. Forbid hidden scale or shift
        # alignment before computing errors.
        metrics = []
        for v in proposals:
            d = (v - y).norm(dim=-1).mean(1)
            mark = (leading(v, axis) - start - move).norm(dim=1)
            err = (torch.diff(v, dim=1) - torch.diff(y, dim=1)).norm(dim=2).mean(1)
            metrics.append(torch.stack([d, mark, err], 1))
        record.append(torch.stack(metrics, 1).numpy())
    results = np.concatenate(record).astype(float)
    if not np.isfinite(results).all():
        raise ValueError("nonfinite score")
    table = dict(
        model=hash_of(path),
        basis=bank.stamp,
        trainingPairs=65536,
        seed=71143,
        columns=["distance", "landmark", "edge"],
        eligible=total,
        n=len(results),
        classes=np.bincount(role).tolist(),
    )
    table["styles"] = {int(i): mean_metrics(results, role, face == i) for i in np.unique(face)}
    table["all"] = mean_metrics(results, role, np.ones(len(results), bool))
    table["improvedOverBilinear"] = int(np.sum(results[:, -1, 0] < results[:, -2, 0]))
    print(len(results), *[f"{k}={s['mean']}" for k, s in table["all"].items()])
    a.out.write_text(json.dumps(table, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "aim-score.json")
    run(p.parse_args())
