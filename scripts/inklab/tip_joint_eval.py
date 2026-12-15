"""Measure the end decoder before layout, protection and integer output."""

import json
from pathlib import Path
from argparse import ArgumentParser
import numpy as np
import torch
from sources import ROOT
from tip_edge_score import score
from tip_edge_read import read
from tip_joint_model import restore, render
from tip_joint_fit import sample
from tip_joint_score import inventory
from tip_matrix import Matrix
from tip_serif import decode
from tip_wide import FONTS


def gather(ctrl, rail):
    mask = rail[:, :, 12]
    samples = np.sum(mask, 1).astype(int)
    n = len(samples)
    valid = np.empty(n, bool)
    out = np.empty((n, 97, 2), float)
    for j in np.unique(samples):
        a = samples == j
        out[a], valid[a] = sample(ctrl[a, :j])
    return out, valid


def angles(ctrl, rail):
    from tip_arcs import bez

    p = bez(np.arange(25) / 24) @ ctrl
    s = np.linalg.norm(np.diff(p, axis=2), axis=3).sum(2) * rail[:, :, 12]
    loc = np.cumsum(s, axis=1) * 96 / s.sum(1, keepdims=True)
    a = ctrl[:, :-1, 3] - ctrl[:, :-1, 2]
    b = ctrl[:, 1:, 1] - ctrl[:, 1:, 0]
    theta = np.arctan2(a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0], (a * b).sum(2))
    keep = (abs(theta) >= 0.4) & (rail[:, 1:, 12] > 0)
    return [
        [(float(t), float(u)) for t, u in zip(x[k], y[k])]
        for x, y, k in zip(loc[:, :-1], theta, keep)
    ]


@torch.inference_mode()
def test(folder, name, net, base):
    d = read(folder, name)
    it = read(folder / "rails" / base, name)
    idx = it["ids"]
    f = torch.from_numpy(d["f"][idx])
    rail = torch.from_numpy(it["rail"])
    field = torch.from_numpy(it["field"])
    a = torch.cat([net(field[i : i + 768], rail[i : i + 768]) for i in range(0, len(f), 768)])
    c = render(rail, f, a)[0].numpy()
    return c, it["rail"], idx, d, it["field"]


def report(o):
    root = o.root
    base = root / "nibs/edge"
    reader = json.loads((base / o.model / "run.json").read_text())["source"]
    m = Matrix(root)
    net = restore(base / o.model)
    out = {}
    for name, _ in FONTS[:4]:
        ctrl, rail, idx, d, field = test(base, name, net, reader)
        src = d["f"][idx]
        p = decode(m, field[:, 464:504], src)
        v, oks = gather(ctrl, rail)
        sequence = angles(ctrl, rail)
        expected = json.loads((base / "angles" / (name + ".turns.json")).read_text())
        selection = d["tags"][idx, 5]
        print(name, flush=True)
        metrics = {}
        for k in range(4):
            ids = np.flatnonzero(d["kind"][idx] == k)
            s = idx[ids]
            arg = src[ids], d["goal"][s], d["g"][s], d["kind"][s]
            before = score(p[ids], *arg)
            after = score(v[ids], *arg)
            check = inventory([expected[j] for j in selection[ids]], [sequence[j] for j in ids])
            cols = [0, 1, 3, 4, 8]
            avg = after.mean(0)
            a = before.mean(0)
            print(
                k,
                (~oks[ids]).sum(),
                avg[cols].round(2),
                "delta",
                (avg - a)[cols].round(2),
                check["sequenceRate"],
                check["F1"],
                flush=True,
            )
            metrics[k] = dict(
                first=a.tolist(), after=avg.tolist(), turns=check, invalid=int((~oks[ids]).sum())
            )
        out[name] = metrics
    if o.out:
        o.out.write_text(json.dumps(out, allow_nan=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="program")
    p.add_argument("--out", type=Path)
    report(p.parse_args())
