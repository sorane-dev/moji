"""Warm-start only the reader backbone trained on real training books.
The new head predicts sound-specific variant labels from anonymous ink.
"""

import argparse
from pathlib import Path
import time

from blocks import seed_all
from jibo_records import open_set
from sources import ROOT
from recognize import fit


def train(a):
    start = time.time()
    seed_all(a.seed)
    train, meta = open_set(a.root, "train")
    val, _ = open_set(a.root, "val")
    target = a.out or a.root / "jibo-reader"
    target.mkdir(exist_ok=True, parents=True)
    a.novel = True
    fit(a, target, meta["classes"], train, val, start)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    p.add_argument("--steps", type=int, default=8400)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--lr", type=float, default=0.00043)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--seed", type=int, default=1417)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
