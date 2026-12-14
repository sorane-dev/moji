"""Independent transcription metric adapted only to tiles of real training columns."""

import argparse
import json
from pathlib import Path
import time

from archive import ROOT
from blocks import seed_all
from columns import open_split
from recognize import fit


def run(a):
    seed_all(a.seed)
    a.warm = True
    a.novel = False
    cfg = json.loads((a.root / "columns/config.json").read_text())
    folder = a.root / "column-reader"
    folder.mkdir(exist_ok=True)

    def tiles(name):
        z = open_split(a.root, name)
        return dict(key=cfg["key"], x=z["x"], y=z["y"][:, None].astype("int64"))

    fit(a, folder, cfg["classes"], tiles("train"), tiles("val"), time.time())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cpu")
    p.add_argument("--seed", type=int, default=181866)
    p.add_argument("--steps", type=int, default=5200)
    p.add_argument("--check", type=int, default=520)
    p.add_argument("--batch", type=int, default=56)
    p.add_argument("--lr", type=float, default=0.00036)
    p.add_argument("--resume", action="store_true")
    run(p.parse_args())
