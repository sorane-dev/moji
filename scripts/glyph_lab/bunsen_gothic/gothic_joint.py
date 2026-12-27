"""Compare retaining Noto pairs and varying the sampling phase under equal update budgets."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

if __package__:
    from .gothic_data import digest, save
    from .gothic_patch import starting_point
    from .gothic_train import TRANSFER, masks, read_split
    from .gothic_views import interior
else:
    from gothic_data import digest, save
    from gothic_patch import starting_point
    from gothic_train import TRANSFER, masks, read_split
    from gothic_views import interior

PAD = 4
SPLITS = ("train", "noto-train")


def selection(data, seed):
    """Use identical subsets with/without cropping. No valid or test view is read."""
    clean = {}
    observed = set()
    for key in SPLITS:
        rows = read_split(data, key)
        ids = [r["id"] for r in rows]
        if len(set(ids)) != len(ids) or observed.intersection(ids):
            raise ValueError("Training faces must use distinct MJ glyphs")
        observed.update(ids)
        safe = np.ones(len(rows), bool)
        for name in ("input.raw", "target.raw"):
            safe &= interior(masks(data / key / name), PAD)
        clean[key] = np.flatnonzero(safe)
    count = min(map(len, clean.values()))
    if not count:
        raise ValueError("No safe pairs")
    rng = np.random.default_rng(seed)
    return {
        key: np.sort(rng.choice(rows, count, replace=False)).tolist()
        for key, rows in clean.items()
    }


def prepare(data, folder, selected, repeat, jitter):
    """Use the same indices for both halves of every pair, including all controls."""
    paths = []
    keys = ["train", "train" if repeat else "noto-train"]
    for name in ("input.raw", "target.raw"):
        path = folder / name
        with path.open("xb") as stream:
            for key in keys:
                datafile = masks(data / key / name)
                ids = selected[key]
                for start in range(0, len(ids), 256):
                    block = datafile[ids[start : start + 256]]
                    if not interior(block, PAD).all():
                        raise ValueError("Possible crop through ink")
                    if jitter:
                        block = np.pad(block, ((0, 0), (PAD, PAD), (PAD, PAD)))
                    block.tofile(stream)
        paths.append(path)
    return paths


def validate(logs, count, epochs, jitter, wide):
    if len(logs) != epochs:
        raise ValueError("Incomplete paired training")
    for i, row in enumerate(logs, 1):
        if (
            row["pairs"] != count
            or row["epoch"] != i
            or row["wide"] != wide
            or row["size"] != (256 + 2 * PAD if jitter else 256)
            or row["crop"] != (256 if jitter else None)
            or row["balanced"]
            or row["batch"] != 16
            or not row["quad"]
            or not row["detail"]
            or row["guide"] is not None
            or not math.isfinite(row["loss"])
            or row["loss"] < 0
        ):
            raise ValueError("Wrong run or invalid paired training log")


def train(args):
    wide = starting_point(args.data, args.initial)
    selected = selection(args.data, args.seed)
    count = len(selected["train"]) * 2
    args.out.mkdir(parents=True)
    save(args.out / "selection.json", selected)
    with tempfile.TemporaryDirectory(dir=args.out) as workspace:
        src, dst = prepare(
            args.data, Path(workspace), selected, args.repeat, args.jitter
        )
        cmd = [
            str(args.binary),
            "--device",
            args.device,
            "--input",
            str(src),
            "--target",
            str(dst),
            "--initial",
            str(args.initial),
            "--out",
            str(args.out),
            "--detail",
            "--quad",
            "--size",
            str(256 + 2 * PAD if args.jitter else 256),
            "--batch",
            "16",
            "--epochs",
            str(args.epochs),
            "--lr",
            str(args.lr),
            "--seed",
            str(args.seed),
            "--coverage",
            "0.02",
            "--edge",
            "0.04",
            "--extrema",
            "0.04",
            "--reduction",
            "0.30",
        ]
        if args.jitter:
            cmd.extend(["--crop", "256"])
        if wide:
            cmd.append("--wide")

        def version():
            return {
                "data": digest(args.data / "manifest.json"),
                "initial": digest(args.initial),
                "transfer": digest(args.binary),
                "selection": digest(args.out / "selection.json"),
                "implementation": digest(Path(__file__)),
                "input": digest(src),
                "target": digest(dst),
                "repeat": args.repeat,
                "jitter": args.jitter,
                "count": count,
                "arguments": cmd,
            }

        before = version()
        save(args.out / "inputs.json", before)
        print(
            "training",
            count,
            "pairs, repeat",
            args.repeat,
            "jitter",
            args.jitter,
            flush=True,
        )
        subprocess.run(cmd, check=True)
        logs = json.loads((args.out / "training.json").read_text())
        validate(logs, count, args.epochs, args.jitter, wide)
        if (
            version() != before
            or selection(args.data, args.seed) != selected
            or starting_point(args.data, args.initial) != wide
        ):
            raise ValueError("Training inputs changed")
        save(
            args.out / "checkpoints.json",
            {
                str(i): digest(args.out / f"epoch-{i:03d}.bpk")
                for i in range(1, args.epochs + 1)
            },
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("data", "initial", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--binary", type=Path, default=TRANSFER)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument("--lr", type=float, default=0.00024)
    p.add_argument(
        "--repeat",
        action="store_true",
        help="Use the IPAex part twice in place of the two families",
    )
    p.add_argument(
        "--jitter",
        action="store_true",
        help="Vary the crop origin identically for each pair in each epoch",
    )
    args = p.parse_args()
    if not (
        1 <= args.epochs <= 999
        and 0 <= args.seed < 2**64 - args.epochs
        and 0 < args.lr <= 1
    ):
        p.error("Invalid epoch count, seed or learning rate")
    train(args)


if __name__ == "__main__":
    main()
