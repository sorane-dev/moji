"""Compare local adversarial fine-tuning with a matched supervised control."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from pathlib import Path

if __package__:
    from .gothic_data import digest, save
    from .gothic_train import read_split
else:
    from gothic_data import digest, save
    from gothic_train import read_split


def starting_point(data, initial):
    """Infer the width from a recorded quad run. A patch judge is never a generator."""
    match = re.fullmatch(r"epoch-([0-9]{3})\.bpk", initial.name)
    if not match:
        raise ValueError("Expected a numbered generator checkpoint")
    root = initial.parent
    index = int(match[1])
    keys = json.loads((root / "checkpoints.json").read_text())
    run = json.loads((root / "inputs.json").read_text())
    log = json.loads((root / "training.json").read_text())
    if (
        index < 1
        or index > len(log)
        or keys.get(str(index)) != digest(initial)
        or run["data"] != digest(data / "manifest.json")
    ):
        raise ValueError("Unrelated checkpoint or training data")
    epoch = log[index - 1]
    if (
        epoch["epoch"] != index
        or not epoch.get("detail")
        or not epoch.get("quad")
        or epoch.get("size") != 256
        or epoch.get("guide") is not None
        or not isinstance(epoch.get("wide"), bool)
    ):
        raise ValueError("Expected a 256px single-input quad generator")
    return epoch["wide"]


def train(args):
    wide = starting_point(args.data, args.initial)
    name = "noto-train" if args.noto else "train"
    rows = read_split(args.data, name)
    folder = args.data / name
    cmd = [
        str(args.binary),
        "--input",
        str(folder / "input.raw"),
        "--target",
        str(folder / "target.raw"),
        "--initial",
        str(args.initial),
        "--out",
        str(args.out),
        "--device",
        args.device,
        "--epochs",
        str(args.epochs),
        "--weight",
        str(args.weight),
        "--seed",
        str(args.seed),
        "--lr",
        str(args.lr),
        "--judge-lr",
        str(args.judge_lr),
    ]
    if wide:
        cmd.append("--wide")

    def versions():
        return {
            "patch": digest(args.binary),
            "data": digest(args.data / "manifest.json"),
            "initial": digest(args.initial),
            "count": len(rows),
            "arguments": cmd,
        }

    version = versions()
    args.out.mkdir(parents=True)
    save(args.out / "inputs.json", version)
    subprocess.run(cmd, check=True)
    logs = json.loads((args.out / "training.json").read_text())
    if (
        len(logs) != args.epochs
        or version != versions()
        or starting_point(args.data, args.initial) != wide
        or read_split(args.data, name) != rows
    ):
        raise ValueError("Incomplete run or changed training inputs")
    for i, r in enumerate(logs, 1):
        if (
            r["pairs"] != len(rows)
            or r["epoch"] != i
            or r["wide"] != wide
            or not math.isclose(r["weight"], args.weight, rel_tol=1e-6)
            or any(
                not math.isfinite(r[k]) or r[k] < 0.0
                for k in ("content", "style", "critic")
            )
            or (not args.weight and (r["critic"] or r["style"]))
        ):
            raise ValueError("Invalid adversarial training log")

    def hashes(prefix):
        return {
            str(i): digest(args.out / f"{prefix}-{i:03}.bpk")
            for i in range(1, args.epochs + 1)
        }

    if args.weight:
        save(args.out / "judges.json", hashes("judge"))
    save(args.out / "checkpoints.json", hashes("epoch"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--binary", type=Path, default=Path("target/release/examples/glyph_patch")
    )
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--initial", type=Path, required=True)
    p.add_argument("--device", choices=["wgpu", "flex"], default="flex")
    p.add_argument("--noto", action="store_true")
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument("--weight", type=float, default=0.025)
    p.add_argument("--lr", type=float, default=0.00015)
    p.add_argument("--judge-lr", type=float, default=0.0004)
    args = p.parse_args()
    if not (
        1 <= args.epochs <= 999
        and 0 <= args.seed < 2**64
        and 0 <= args.weight <= 1
        and 0 < args.lr <= 1
        and 0 < args.judge_lr <= 1
    ):
        p.error("Invalid epochs, seed, adversarial weight or learning rate")
    train(args)


if __name__ == "__main__":
    main()
