"""Keep a separate Medium master where calibrated interpolation is less faithful."""

import argparse
from pathlib import Path

import numpy as np

from pan_plan import store

FRAME = np.dtype(
    [("iou", "<u2", 3), ("same", "<u2"), ("ink", "<u4", 3), ("holes", "u1", 3), ("blank", "u1")]
)
WEIGHTS = (300, 400, 473, 500, 600, 700)


def measurements(path, weights=WEIGHTS):
    return np.fromfile(path, FRAME).reshape(len(weights), -1)


def choose(full, linear, out):
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    for group in ("MJ", "GJ"):
        name = f"Compact-{group}-128-0.bin"
        a, b = [measurements(root / "quality" / name) for root in (full, linear)]
        delta = b[2:5]["iou"][:, :, 0].astype(int) - a[2:5]["iou"][:, :, 0]
        # 473, 500 and 600. Limit both single and combined regressions
        # relative to the v0.10 motion target, using unrounded integer IoU.
        keep = (delta.min(axis=0) < -65) | (delta.sum(axis=0) < -32)
        keep.astype("u1").tofile(out / (group + ".keep"))
        report[group] = dict(total=len(keep), mid=int(keep.sum()), linear=int((~keep).sum()))
    store(out / "choice.json", report)
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("full", "linear", "out"):
        p.add_argument(name, type=Path)
    choose(**vars(p.parse_args()))
