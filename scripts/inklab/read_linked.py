"""Check allograph labels on connected tiles with a separate classifier.

The reader sees real training crops only. Start with the classifier of
isolated forms; keep its output alphabet. Never use its weights to train,
condition, rank, reject, or resample the drawings in the comparison.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import time

import numpy as np

from blocks import seed_all
from column_bank import load
from columns import open_split
from jibo_data import read
from recognize import fit
from sources import ROOT, hash_of
from spelling_data import load as annotated


def train(a):
    seed_all(a.seed)
    start = time()
    info = read(a.root / "jibo/groups.json")
    records = info["classes"]
    sound = np.array([0] + [r["label"] for r in records])

    def samples(split):
        data = open_split(a.root, split)
        col = load(a.root, split)
        labels = annotated(a.root, split)["segment"]
        assert np.array_equal(data["id"], col["id"])
        used = np.flatnonzero(labels > 0)
        assert np.array_equal(sound[labels[used]], data["y"][used])
        return dict(
            x=data["x"][used],
            y=labels[used, None].astype(np.int64),
            key=hash_of(a.root / "spelling" / (split + ".npz")),
        )

    a.warm = "jibo-reader"
    a.novel = False
    dest = a.root / "linked-reader"
    dest.mkdir(parents=True, exist_ok=True)
    fit(a, dest, records, samples("train"), samples("val"), start)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--steps", type=int, default=6400)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--check", type=int, default=640)
    p.add_argument("--lr", type=float, default=0.00034)
    p.add_argument("--seed", type=int, default=216766)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
