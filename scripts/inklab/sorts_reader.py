"""Blind 64x64 tile classifier for (transcription, jibo) pairs. No generated image is used."""

import argparse
from pathlib import Path
import time
from blocks import seed_all
from recognize import fit
from sorts_data import ROOT, lookup, tiles

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cpu")
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--steps", type=int, default=5600)
    p.add_argument("--check", type=int, default=400)
    p.add_argument("--lr", type=float, default=0.00083)
    p.add_argument("--seed", type=int, default=31838)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--variable", action="store_true")
    a = p.parse_args()
    a.novel = False
    seed_all(a.seed)
    folder = a.root / ("flex-reader" if a.variable else "sorts-reader")
    folder.mkdir(parents=True, exist_ok=True)
    info = lookup(a.root, a.variable)

    def arrays(s):
        x, y = tiles(a.root, s, a.variable)
        return dict(x=x, y=y[:, None], key=info["index_sha256"])

    fit(a, folder, info["classes"], arrays("train"), arrays("val"), time.time())
