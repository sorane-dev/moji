"""Train a quad adapter from a verified split. No evaluation rows reach the optimizer."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np

if __package__:
    from .gothic_contacts import emphasis
    from .gothic_data import ROOT, digest, kana_family, save, split
    from .gothic_quality import components
else:
    from gothic_contacts import emphasis
    from gothic_data import ROOT, digest, kana_family, save, split
    from gothic_quality import components

BASE = ROOT / "sources/models/Bunsen-Models-v0.10.0/lab2/quad/epoch-012.bpk"
TRANSFER = Path("target/release/examples/glyph_transfer")


def read_split(data, name):
    manifest = json.loads((data / "manifest.json").read_text())
    spec = manifest["sets"][name]
    path = data / name
    n = spec["count"]
    if manifest["size"] != 256 or n < 1:
        raise ValueError("Expected non-empty 256px data")
    for filename in ("input.raw", "target.raw", "mj.raw", "rows.json"):
        src = path / filename
        if filename.endswith(".raw") and src.stat().st_size != n * 256 * 256:
            raise ValueError(f"Unexpected size for {src}")
        if digest(src) != spec["files"][filename]:
            raise ValueError(f"Digest mismatch for {src}")
    rows = json.loads((path / "rows.json").read_text())
    if len(rows) != n:
        raise ValueError(f"Wrong number of records in {path}")
    if manifest.get("kind") == "kana":
        parts = manifest["families"]
        if (
            set(parts) != {"train", "test", "valid"}
            or len(set().union(*parts.values())) != sum(map(len, parts.values()))
            or any(kana_family(r["cp"]) not in parts[name] for r in rows)
        ):
            raise ValueError(f"Invalid kana partition in {path}")
    elif any(split(r["radical"]) != name.removeprefix("noto-") for r in rows):
        raise ValueError(f"Invalid radical partition in {path}")
    return rows


def masks(path):
    return np.memmap(path, mode="r", dtype=np.uint8).reshape(-1, 256, 256)


def gaps(target):
    """Upweight narrow ink, dots and gaps in the teacher, not every ordinary edge."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    dots = cv2.morphologyEx(target, cv2.MORPH_TOPHAT, kernel)
    white = cv2.morphologyEx(target, cv2.MORPH_BLACKHAT, kernel)
    return cv2.GaussianBlur(cv2.max(dots, white), (5, 5), 1.0)


def enclosures(target):
    """Give small enclosed counters and the strokes around them extra weight."""
    labels, area = components(target, True)
    if not len(area):
        return np.zeros_like(target)
    scale = np.clip((1000.0 - area) / 700.0, 0, 1) * (area >= 25)
    value = np.r_[0, 255 * scale].astype(np.uint8)[labels]
    if not value.any():
        return value
    rim = cv2.dilate(value, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    weight = cv2.addWeighted(value, 0.54, rim, 0.46, 0)
    return cv2.GaussianBlur(weight, (9, 9), 1.6)


def right_angles(target):
    """Identify inner and outer right angles in the Gothic teacher at 256px.

    Compare four disjoint 6px squares at each possible vertex. A single dark
    (or light) quadrant should stand out from *all* three others. Uniform
    edges and symmetrical junctions have no response.
    """
    k = 6
    cells = cv2.boxFilter(
        cv2.copyMakeBorder(target, k, k, k, k, cv2.BORDER_REPLICATE),
        -1,
        (k, k),
        anchor=(0, 0),
    )
    n, m = target.shape
    a, b, c, d = (cells[y : y + n, x : x + m] for y in (0, k) for x in (0, k))
    high, low = cv2.max(a, b), cv2.min(a, b)
    other, rest = cv2.max(c, d), cv2.min(c, d)
    peak = cv2.max(high, other)
    runner_up = cv2.max(cv2.min(high, other), cv2.max(low, rest))
    valley = cv2.min(low, rest)
    second = cv2.min(cv2.max(low, rest), cv2.min(high, other))
    response = cv2.max(peak - runner_up, second - valley)
    response = cv2.convertScaleAbs(cv2.subtract(response, 105), alpha=255 / 150)
    patch = cv2.dilate(response, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    return cv2.GaussianBlur(patch, (9, 9), 1.6)


def train(
    data,
    initial,
    out,
    *,
    transfer=TRANSFER,
    device="flex",
    noto=False,
    epochs=4,
    lr=0.0005,
    boost=0.0,
    seed=133,
    enclosed=False,
    separators=False,
    corners=False,
    wide=False,
):
    policies = [
        (name, func)
        for enabled, name, func in (
            (enclosed, "enclosed", enclosures),
            (separators, "separators", emphasis),
            (corners, "corners", right_angles),
        )
        if enabled
    ]
    if len(policies) > 1:
        raise ValueError("Choose a single emphasis policy")
    if policies and not boost:
        raise ValueError("Targeted emphasis needs a positive boost")
    if not (1 <= epochs <= 999 and 0 < lr <= 1 and math.isfinite(boost) and boost >= 0):
        raise ValueError(
            "Expected 1..999 epochs, a positive learning rate and nonnegative boost"
        )
    name = "noto-train" if noto else "train"
    rows = read_split(data, name)
    path = data / name
    out.mkdir(parents=True)
    args = [
        str(transfer),
        "--device",
        device,
        "--input",
        str(path / "input.raw"),
        "--target",
        str(path / "target.raw"),
        "--out",
        str(out),
        "--detail",
        "--quad",
        "--size",
        "256",
        "--batch",
        "16",
        "--epochs",
        str(epochs),
        "--lr",
        str(lr),
        "--coverage",
        "0.02",
        "--edge",
        "0.04",
        "--reduction",
        "0.30",
        "--extrema",
        "0.04",
        "--seed",
        str(seed),
    ]
    if initial is not None:
        args.extend(["--initial", str(initial)])
    if wide:
        args.append("--wide")
    run = {
        "data": digest(data / "manifest.json"),
        "transfer": digest(transfer),
        "initial": digest(initial) if initial is not None else None,
        "count": len(rows),
    }
    if boost:
        run["policy"], emphasize = policies[0] if policies else ("narrow", gaps)
        dest = out / "emphasis.raw"
        with dest.open("xb") as stream:
            for image in masks(path / "target.raw"):
                emphasize(image).tofile(stream)
        run["emphasis"] = digest(dest)
        args.extend(["--emphasis", str(dest), "--boost", str(boost)])
    run["arguments"] = args
    save(out / "inputs.json", run)
    subprocess.run(args, check=True)
    logs = json.loads((out / "training.json").read_text())
    if len(logs) != epochs or any(
        r["pairs"] != len(rows) or not math.isfinite(r["loss"]) for r in logs
    ):
        raise ValueError("Invalid training result")
    save(
        out / "checkpoints.json",
        {str(i): digest(out / f"epoch-{i:03}.bpk") for i in range(1, epochs + 1)},
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    initial = p.add_mutually_exclusive_group()
    initial.add_argument("--initial", type=Path, default=BASE)
    initial.add_argument(
        "--fresh",
        action="store_true",
        help="Train from the specified random seed without a checkpoint",
    )
    p.add_argument(
        "--wide", action="store_true", help="Use the higher capacity quad model"
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--device", choices=("wgpu", "flex"), default="flex")
    p.add_argument("--noto", action="store_true", help="Train on the Noto pairs only")
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--lr", type=float, default=0.0005)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument(
        "--boost",
        type=float,
        default=0.0,
        help="Extra weight for narrow strokes and gaps",
    )
    policy = p.add_mutually_exclusive_group()
    policy.add_argument(
        "--corners",
        action="store_true",
        help="With --boost, weight inner and outer right angles in the Gothic teacher",
    )
    policy.add_argument(
        "--separators",
        action="store_true",
        help="With --boost, target short gaps between distinct Gothic strokes",
    )
    policy.add_argument(
        "--enclosed",
        action="store_true",
        help="With --boost, weight small enclosed counters and their surrounding strokes",
    )
    cv2.setNumThreads(1)
    args = vars(p.parse_args())
    if args.pop("fresh"):
        args["initial"] = None
    elif args["wide"] and args["initial"] == BASE:
        p.error("--wide requires a wide quad --initial or --fresh")
    train(**args)


if __name__ == "__main__":
    main()
