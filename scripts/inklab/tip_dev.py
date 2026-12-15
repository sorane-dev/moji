"""Style development faces, independent of the final six held cuts.

Only the 16 demonstration characters and the validation characters are
extracted. No weight updates or dictionary entries come from here.
"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import torch

from sources import ROOT
from tip_harvest import atomic
from tip_matrix import encode, format_query, Matrix
from tip_set import context
from tip_net import restore
from tip_exam import measure, adaptive

DEV = [
    "IBMPlexSansJP-Regular",
    "ZenMaruGothic-Regular",
    "YujiSyuku-Regular",
    "NewTegomin-Regular",
    "KleeOne-Regular",
    "ShipporiAntique-Regular",
    "KiwiMaru-Regular",
]


def examples(root, face):
    with np.load(root / "nibs" / "dev" / (face + ".npz")) as d:
        a = d["row"]
        ind = np.flatnonzero(a[:, 1] == 1)
        refs = np.flatnonzero(a[:, 1] == 4)
        k = a[:, 2]
        feat = d["feat"]
        y = d["target"]
        image = context(d["ink"]).astype(np.float32) / 128.0 - 0.32
    return ind, refs, k, feat, y, image


def reference(k, feat, y, key, ind, refs):
    arc = np.zeros_like(y[ind])
    for j in range(4):
        z = np.flatnonzero(k[ind] == j)
        i = ind[z]
        r = refs[k[refs] == j]
        if len(r) == 0:
            arc[z] = np.nan
            continue
        err = (key[i, None, 4:] - key[None, r, 4:]) * np.array(
            [0.22, 0.22, 0.40, 0.74, 0.35, 0.35, 2.1, 2.1, 0.45, 0.64, 0.1, 0.1]
        )
        match = r[(err**2).sum(-1).argmin(-1)]
        arc[z] = adaptive(y[match], feat[match], feat[i], j)
    return arc


@torch.inference_mode()
def study(root, methods):
    torch.set_num_threads(2)
    m = Matrix(root)
    nets = {name: restore(root / "nibs" / name)[0] for name in methods}
    norm = m.scale**0.76
    table = []

    def tensor(a):
        return torch.as_tensor(a)

    for i, face in enumerate(DEV):
        if not (root / "nibs" / "dev" / (face + ".npz")).exists():
            atomic(root, i, 0, face)
        ids, r, k, x, y, photo = examples(root, face)
        tags = format_query(x, k)
        z = tensor(tags[ids]), tensor(photo[ids]), torch.zeros(len(ids), dtype=torch.long)
        raw = (encode(y[r], x[r]) - m.mean) @ m.basis.T / norm
        hints = tensor(tags[r][None]), tensor(raw[None]), torch.ones((1, len(r)), dtype=torch.bool)
        print(face, len(ids), np.bincount(k[r], minlength=4))
        out = {"nearest": reference(k, x, y, tags, ids, r)}
        for name, net in nets.items():
            v = net.encode(z, hints)[1]
            out[name] = m.restore(v.numpy() * norm, x[ids])
        per = []
        for name, v in out.items():
            score = measure(v, y[ids])[:, 0]
            stats = np.array([score[k[ids] == t].mean() for t in range(4)])
            print(" ", name, stats.round(2), round(np.nanmean(stats), 2))
            per.append(stats)
        table.append(per)
    print(
        "across",
        *[
            (name, row.round(2), round(row.mean(), 2))
            for name, row in zip(out, np.nanmean(np.array(table), axis=0))
        ],
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["plain", "blind", "draw"])
    a = p.parse_args()
    study(a.root, a.methods)
