"""Replay packaged MJ predictions without rewriting the archived reference values."""

import argparse
from pathlib import Path

import cv2
import numpy as np
from duo_master import TOTAL
from pan_direct import MODEL_SHA
from pan_package import guard
from pan_plan import digest, read
from pan_predict import BINARY, infer, load
from pan_shapes import WIDTH, chunk_read


def differences(ref, replay):
    guard(list(ref) == list(replay), "glyph IDs or ordering changed")
    errors = []
    for gid, original in ref.items():
        prediction = replay[gid]
        guard(
            original.shape == prediction.shape and original.shape[1:] == (3, 2),
            f"invalid displacement array at {gid}",
        )
        delta = np.abs(original.astype(np.float64) - prediction)
        guard(np.isfinite(delta).all(), f"non-finite result at {gid}")
        errors.append(delta)
    guard(errors, "no glyphs to compare")
    return np.vstack(errors)


def check(source, models, binary, device, starts, atol):
    folder = source / "Duo/MJ"
    doc = read(folder / "recipe.json")
    model = models / "lab2/motion/projected/epoch-026.bpk"
    guard(doc["model"] == MODEL_SHA == digest(model), "wrong model")
    guard(np.isfinite(atol) and atol >= 0, "invalid tolerance")
    guard(
        starts
        and len(set(starts)) == len(starts)
        and all(0 <= i < TOTAL and i % WIDTH == 0 for i in starts),
        "invalid or duplicate block",
    )
    cv2.setNumThreads(1)
    base = folder / "development/pan/Mincho/MJ"
    glyphs = points = 0
    worst = total = 0.0
    for start in starts:
        raw = base / f"regular/{start:05}.json.gz"
        saved = base / f"prediction/{start:05}.npz"
        axes = read(base / f"axis/{start:05}.json")
        guard(
            axes["input"]["prediction"] == digest(saved) and axes["input"]["regular"] == digest(raw),
            "changed input or predictions",
        )
        rows = chunk_read(raw)["rows"]
        guard([r["gid"] for r in rows] == list(range(start, min(TOTAL, start + WIDTH))), "reordered block")
        expected, token = load(saved, raw)
        guard(token == MODEL_SHA, "unexpected checkpoint")
        result = infer(rows, model, binary=binary, device=device)
        diff = differences(expected, result)
        glyphs += len(result)
        points += len(diff)
        worst = max(worst, float(diff.max()))
        total += float(diff.sum())
        print(
            device,
            "block",
            start,
            "glyphs",
            len(result),
            "points",
            len(diff),
            "max",
            float(diff.max()),
            "mean",
            float(diff.mean()),
            flush=True,
        )
    print("total", glyphs, "points", points, "max", worst, "mean", total / (6 * points), flush=True)
    guard(worst <= atol, f"maximum absolute error {worst} exceeds {atol}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path, help="extracted BunsenMincho-Duo-Sources directory")
    p.add_argument("models", type=Path, help="extracted Bunsen-Models directory")
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--device", choices=["wgpu", "flex"], default="wgpu")
    size = p.add_mutually_exclusive_group()
    size.add_argument("--starts", type=int, nargs="+", help=f"GIDs divisible by {WIDTH}")
    size.add_argument("--all", action="store_true")
    p.add_argument(
        "--atol", type=float, default=0.001, help="maximum absolute difference (1000 units per em)"
    )
    args = p.parse_args()
    starts = range(0, TOTAL, WIDTH) if args.all else args.starts or [0, 30720, 61248]
    check(args.source, args.models, args.binary, args.device, starts, args.atol)
