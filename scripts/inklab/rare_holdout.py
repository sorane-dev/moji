"""A second book-disjoint and class-disjoint check after exploring the 341 labels."""

from pathlib import Path
import argparse

import numpy as np
from archive import ROOT, records, dataset, U
from modes import shrink


def prepare(root):
    _, _, rows, _, ids = records(root)
    counts = {
        name: np.bincount(rows[ids[name], U], minlength=0x110000) for name in ("train", "test")
    }
    chars = np.flatnonzero((counts["train"] >= 30) & (counts["train"] < 50) & (counts["test"] >= 8))
    assert set(chars).isdisjoint(np.load(root / "modes/support.npz")["codes"])
    pool = dataset(root, classes=chars.tolist())
    rand = np.random.default_rng(201013)
    take = np.stack(
        [
            rand.choice(np.flatnonzero(pool["y"][:, 0] == k), 12, replace=False)
            for k in range(1, len(chars) + 1)
        ]
    )
    out = root / "modes/holdout.npz"
    np.savez(
        out,
        idx=take,
        key=pool["key"],
        codes=chars,
        charts=shrink(pool["x"][take.ravel()]).reshape(-1, 12, 16, 16),
    )
    print(len(chars), "labels", take.size, "support", len(pool["y"]) - take.size, "reader train")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(p.parse_args().root)
