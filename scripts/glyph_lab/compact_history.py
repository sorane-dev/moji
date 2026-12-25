"""Recover the editable intermediate point streams without storing five copies."""

import argparse
from pathlib import Path

import numpy as np

from fit_roster import require
from pan_plan import digest, read, store

STAGES = ("fit", "motion", "adjust-1", "adjust-6")


def xor(a, b, out):
    first = np.fromfile(a, np.uint8)
    second = np.fromfile(b, np.uint8)
    require(first.shape == second.shape, "different point topology")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.bitwise_xor(first, second, out=first).tofile(out)


def save(work, out):
    tokens = {}
    for g in ("MJ", "GJ"):
        name = g + ".bgv"
        for step in STAGES:
            p = work / step / name
            tokens[step + "/" + name] = digest(p)
            xor(p, work / "masters" / name, out / step / (name + ".xor"))
    store(out / "history.json", tokens)


def restore(root, dest):
    tokens = read(root / "history/history.json")
    for g in ("MJ", "GJ"):
        name = g + ".bgv"
        for step in STAGES:
            target = dest / step / name
            require(not target.exists(), f"output exists {target}")
            xor(root / "history" / step / (name + ".xor"), root / "masters" / name, target)
            require(digest(target) == tokens[step + "/" + name], f"damaged history {target}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("dest", type=Path)
    restore(**vars(p.parse_args()))
