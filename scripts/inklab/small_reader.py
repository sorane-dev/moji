"""Additional blind jibo metric exposed to reduced scans, not generated forms."""

import argparse
from pathlib import Path
import time
import cv2
import numpy as np
from blocks import seed_all
from recognize import fit
from sorts_data import ROOT, lookup, data

cv2.setNumThreads(1)


def reduce(im, n, body, size):
    z = cv2.resize(im, (size, body * size), interpolation=cv2.INTER_AREA)
    return cv2.resize(z, (64, 64 * n), interpolation=cv2.INTER_LINEAR)


def samples(root, split, key):
    x = []
    labels = []
    for n in [1, 2, 3] if split == "train" else [2, 3]:
        cuts, y, ids, h = data(root, n, split, True)
        body = np.rint(h / 100.0).astype(int)
        sizes = [16, 20, 24, 32] if split == "train" else [16, 24]
        for size in sizes:
            values = np.stack([reduce(z, n, int(r), size) for z, r in zip(cuts, body)])
            x.append(values.reshape(-1, 64, 64))
            labels.append(y.reshape(-1, 1))
    return dict(x=np.concatenate(x), y=np.concatenate(labels), key=key)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cpu")
    p.add_argument("--batch", type=int, default=40)
    p.add_argument("--steps", type=int, default=2880)
    p.add_argument("--check", type=int, default=240)
    p.add_argument("--lr", type=float, default=0.00039)
    p.add_argument("--seed", type=int, default=188440)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    a.novel = False
    a.warm = "flex-reader"
    seed_all(a.seed)
    folder = a.root / "small-reader"
    folder.mkdir(parents=True, exist_ok=True)
    info = lookup(a.root, True)
    fit(
        a,
        folder,
        info["classes"],
        *[samples(a.root, s, info["index_sha256"]) for s in ("train", "val")],
        time.time(),
    )
