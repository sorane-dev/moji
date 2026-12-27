"""Train a two-channel corrector on truncated signed distances or on coverage."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

if __package__:
    from .gothic_data import digest, save
    from .gothic_diffusion import check_guide, identity, pool
    from .gothic_train import TRANSFER, masks, read_split
else:
    from gothic_data import digest, save
    from gothic_diffusion import check_guide, identity, pool
    from gothic_train import TRANSFER, masks, read_split

RADIUS = 6.0
FORMATS = ("distance", "coverage")


def field(coverage):
    """Approximate signed distance in a six-pixel band, with ink positive.

    Start at the nearest opposite pixel. If its coverage is partial, move
    the boundary by the covered fraction. Subpixel edge samples retain
    their own coverage at the zero crossing.
    """
    if coverage.dtype != np.uint8 or coverage.ndim != 2:
        raise ValueError("Expected an 8-bit grayscale image")
    inside = coverage >= 128
    if not inside.any() or inside.all():
        return np.full_like(coverage, 255 if inside.all() else 0)
    area = coverage.astype(np.float32) / 255

    def span(active, values):
        d, label = cv2.distanceTransformWithLabels(
            active.astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
        )
        # Look up coverage by label rather than assuming a raster scan order.
        offset = np.zeros(label.max() + 1, np.float32)
        offset[label[~active]] = values[~active]
        return np.where(active, d - 0.5 + offset[label], 0)

    signed = span(inside, area) - span(~inside, 1 - area)
    partial = (coverage != 0) & (coverage != 255)
    signed[partial] = area[partial] - 0.5
    # A code of 128 is the smallest positive distance, including the
    # exact half-coverage pair 127/128 after UINT8 quantization.
    return np.rint(np.clip(signed * (127.5 / RADIUS) + 127.5, 0, 255)).astype(np.uint8)


def coverage(raw, width):
    """Decode zero level sets into a coverage mask with a controlled transition."""
    if raw.dtype != np.uint8 or not 0 < width <= 2 * RADIUS:
        raise ValueError("Invalid distance field or transition width")
    x = (raw.astype(np.float32) - 127.5) * (2 * RADIUS / width) + 127.5
    return np.rint(np.clip(x, 0, 255)).astype(np.uint8)


def batch(items):
    cv2.setNumThreads(1)
    return np.stack([field(x) for x in items])


def encode(args):
    name = pool(args.noto)
    n = len(read_split(args.data, name))
    spec = identity(args.data, name, n, args.model, args.transfer, args.device)
    info = check_guide(args.guide, spec)
    args.out.mkdir(parents=True)
    result = {}
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for key, file in paths(args, name).items():
            stack = masks(file)
            dest = args.out / f"{key}.raw"
            with dest.open("xb") as stream:
                # Bound pending work even for Python versions with eager map.
                for j in range(0, n, 256):
                    sub = stack[j : j + 256]
                    jobs = (sub[i : i + 32] for i in range(0, len(sub), 32))
                    for piece in executor.map(batch, jobs):
                        piece.tofile(stream)
            if dest.stat().st_size != n * 65536:
                raise ValueError("Truncated data")
            result[key] = digest(dest)
            print(name, key, result[key], flush=True)
    if check_guide(args.guide, spec) != info or len(read_split(args.data, name)) != n:
        raise ValueError("Changed field inputs")
    save(
        args.out / "fields.json",
        {**info, "radius": RADIUS, "cv2": cv2.__version__, "files": result},
    )


def paths(args, name):
    return {
        "source": args.data / name / "input.raw",
        "teacher": args.data / name / "target.raw",
        "guide": args.guide / "coarse.raw",
    }


def training(args):
    name = pool(args.noto)
    n = len(read_split(args.data, name))
    spec = identity(args.data, name, n, args.model, args.transfer, args.device)
    info = check_guide(args.guide, spec)
    files = paths(args, name)
    if args.representation == "distance":
        if not args.fields:
            raise ValueError("Run encode on this split first")
        files = {k: args.fields / f"{k}.raw" for k in files}
        meta = json.loads((args.fields / "fields.json").read_text())
        if meta != {
            **info,
            "radius": RADIUS,
            "cv2": cv2.__version__,
            "files": {k: digest(p) for k, p in files.items()},
        } or any(p.stat().st_size != n * 65536 for p in files.values()):
            raise ValueError("Unpaired distance files")
    elif args.fields:
        raise ValueError("Coverage training uses the original images")
    if not (1 <= args.epochs <= 999 and 0 < args.lr <= 1):
        raise ValueError("Bad optimizer options")
    cmd = [
        str(args.transfer),
        "--device",
        args.device,
        "--input",
        str(files["guide"]),
        "--guide",
        str(files["source"]),
        "--target",
        str(files["teacher"]),
        "--detail",
        "--quad",
        "--size",
        "256",
        "--batch",
        "16",
        "--lr",
        str(args.lr),
        "--epochs",
        str(args.epochs),
        "--coverage",
        "0.05",
        "--edge",
        "0.08",
        "--reduction",
        "0.25",
        "--extrema",
        "0.05",
        "--seed",
        str(args.seed),
        "--out",
        str(args.out),
    ]
    if args.initial:
        old = metadata(args.initial, args.model, args.data)
        if old["representation"] != args.representation or old["wide"] != args.wide:
            raise ValueError("Use matching representations and models")
        cmd += ["--initial", str(args.initial)]
    if args.wide:
        cmd.append("--wide")
    args.out.mkdir(parents=True)
    save(
        args.out / "inputs.json",
        {
            **info,
            "representation": args.representation,
            "radius": RADIUS,
            "wide": args.wide,
            "arguments": cmd,
            "initial": digest(args.initial) if args.initial else None,
        },
    )
    subprocess.run(cmd, check=True)
    logs = json.loads((args.out / "training.json").read_text())
    if len(logs) != args.epochs or any(
        r["epoch"] != i
        or r["pairs"] != n
        or not math.isfinite(r["loss"])
        or not r["quad"]
        or r["wide"] != args.wide
        or not r["guide"]
        for i, r in enumerate(logs, 1)
    ):
        raise ValueError("Invalid training report")
    save(
        args.out / "checkpoints.json",
        {
            str(i): digest(args.out / f"epoch-{i:03d}.bpk")
            for i in range(1, args.epochs + 1)
        },
    )


def metadata(checkpoint, model, data):
    folder = checkpoint.parent
    info = json.loads((folder / "inputs.json").read_text())
    keys = json.loads((folder / "checkpoints.json").read_text())
    index = int(checkpoint.stem.removeprefix("epoch-"))
    if (
        not 1 <= index <= 999
        or keys.get(str(index)) != digest(checkpoint)
        or info["representation"] not in FORMATS
        or info["model"] != digest(model)
        or info["radius"] != RADIUS
        or info["split"] not in ("train", "noto-train")
        or info["data"] != digest(data / "manifest.json")
    ):
        raise ValueError("Incompatible distance checkpoint, data or guide")
    return info


@dataclass(frozen=True)
class Corrector:
    model: Path
    representation: str
    wide: bool
    binary: Path = TRANSFER
    width: float = 3.0
    strength: float = 1.0

    def __post_init__(self):
        if (
            self.representation not in FORMATS
            or not 0 < self.strength <= 1
            or not 0 < self.width <= 2 * RADIUS
        ):
            raise ValueError("Invalid field correction options")

    def describe(self):
        return {
            "model": digest(self.model),
            "method": self.representation,
            "binary": digest(self.binary),
            "wide": self.wide,
            "width": self.width,
            "strength": self.strength,
            "radius": RADIUS,
            "implementation": digest(Path(__file__)),
        }

    def __call__(self, source, guide, device):
        if (
            source.shape != guide.shape
            or source.ndim != 3
            or source.shape[1:] != (256, 256)
            or not len(source)
            or source.dtype != np.uint8
            or guide.dtype != np.uint8
        ):
            raise ValueError("Expected paired 256px guide and source")
        use = self.representation == "distance"
        with tempfile.TemporaryDirectory() as tmp:
            x, y, z = [Path(tmp) / s for s in ("guide.raw", "source.raw", "result.raw")]
            (batch(guide) if use else guide).tofile(x)
            (batch(source) if use else source).tofile(y)
            cmd = [
                str(self.binary),
                "--initial",
                str(self.model),
                "--device",
                device,
                "--input",
                str(x),
                "--guide",
                str(y),
                "--out",
                str(z),
                "--detail",
                "--quad",
                "--size",
                "256",
                "--batch",
                "16",
            ]
            if self.wide:
                cmd.append("--wide")
            subprocess.run(cmd, check=True)
            raw = np.fromfile(z, np.uint8).reshape(guide.shape)
        result = coverage(raw, self.width) if use else raw
        return np.rint(
            result.astype(np.float32) * self.strength
            + guide.astype(np.float32) * (1 - self.strength)
        ).astype(np.uint8)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("encode", "train"))
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--guide", type=Path, required=True)
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--noto", action="store_true")
    p.add_argument("--representation", choices=FORMATS, default="distance")
    p.add_argument("--fields", type=Path)
    p.add_argument("--device", choices=("flex", "wgpu"), default="wgpu")
    p.add_argument("--lr", type=float, default=0.0012)
    p.add_argument("--epochs", type=int, default=6)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument("--wide", action="store_true")
    p.add_argument("--initial", type=Path)
    args = p.parse_args()
    if args.workers < 1:
        p.error("Use positive workers")
    if args.stage == "encode":
        if args.representation != "distance" or args.fields or args.initial:
            p.error("encode prepares training fields from raw inputs")
        encode(args)
    else:
        training(args)


if __name__ == "__main__":
    main()
