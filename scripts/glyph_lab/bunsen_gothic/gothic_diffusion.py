"""Train and compare source-conditioned residual denoisers on strictly paired glyphs."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

if __package__:
    from .build_full_gothic import run_glyph_transfer
    from .gothic_data import digest, save
    from .gothic_train import TRANSFER, masks, read_split
else:
    from build_full_gothic import run_glyph_transfer
    from gothic_data import digest, save
    from gothic_train import TRANSFER, masks, read_split


BINARY = Path("target/release/examples/glyph_diffusion")


@dataclass(frozen=True)
class Sampler:
    model: Path
    method: str
    wide: bool
    binary: Path = BINARY
    steps: int = 4
    temperature: float = 1.0
    seed: int = 133
    strength: float = 1.0

    def __post_init__(self):
        if (
            self.method not in {"diffusion", "direct"}
            or self.steps not in (1, 2, 4, 8)
            or not 0 <= self.temperature <= 1
            or not 0 < self.strength <= 1
            or not 0 <= self.seed < 2**64
            or (self.method == "direct" and (self.steps != 1 or self.temperature != 0))
        ):
            raise ValueError("Invalid denoising sampler")

    def describe(self):
        return {
            **asdict(self),
            "model": digest(self.model),
            "binary": digest(self.binary),
        }

    def __call__(self, source, guide, device):
        if (
            source.ndim != 3
            or source.shape[1:] != (256, 256)
            or not len(source)
            or guide.shape != source.shape
            or source.dtype != np.uint8
            or guide.dtype != np.uint8
        ):
            raise ValueError("Unpaired denoising inputs")
        with tempfile.TemporaryDirectory() as temp:
            a, b, out = (
                Path(temp) / p for p in ("mincho.raw", "guide.raw", "refined.raw")
            )
            source.tofile(a)
            guide.tofile(b)
            cmd = [
                str(self.binary),
                "--input",
                str(a),
                "--guide",
                str(b),
                "--initial",
                str(self.model),
                "--method",
                self.method,
                "--steps",
                str(self.steps),
                "--temperature",
                str(self.temperature),
                "--seed",
                str(self.seed),
                "--device",
                device,
                "--out",
                str(out),
            ]
            if self.wide:
                cmd.append("--wide")
            subprocess.run(cmd, check=True)
            result = np.fromfile(out, np.uint8).reshape(guide.shape)
        if self.strength == 1:
            return result
        return np.rint(
            self.strength * result.astype(np.float32)
            + (1 - self.strength) * guide.astype(np.float32)
        ).astype(np.uint8)


def sampler(args):
    """Bind the held-out experiment to the frozen guide and trained architecture."""
    width = getattr(args, "field_width", None)
    if not args.denoise:
        if any(
            x is not None
            for x in (
                args.steps,
                args.temperature,
                args.strength,
                args.sample_seed,
                width,
            )
        ):
            raise ValueError("Sampling parameters require --denoise")
        return None
    if args.wide or len(args.model) != 1 or args.blend_wide:
        raise ValueError("Use the single standard guide used for training")
    path = args.denoise
    folder = path.parent
    info = json.loads((folder / "inputs.json").read_text())
    if "representation" in info:
        if __package__:
            from .gothic_distance import Corrector, metadata
        else:
            from gothic_distance import Corrector, metadata
        settings = metadata(path, args.model[0], args.data)
        if any(x is not None for x in (args.steps, args.temperature, args.sample_seed)):
            raise ValueError("Field corrections have no sampling schedule")
        if width is not None and settings["representation"] != "distance":
            raise ValueError("Only distance fields support transition widths")
        return Corrector(
            path,
            settings["representation"],
            settings["wide"],
            args.transfer,
            width=3.0 if width is None else width,
            strength=1.0 if args.strength is None else args.strength,
        )
    if width is not None:
        raise ValueError("A transition width requires a distance checkpoint")
    keys = json.loads((folder / "checkpoints.json").read_text())
    logs = json.loads((folder / "training.json").read_text())
    index = int(path.stem.removeprefix("epoch-"))
    if (
        not 1 <= index <= len(logs)
        or logs[index - 1]["epoch"] != index
        or keys[str(index)] != digest(path)
        or info["model"] != digest(args.model[0])
        or info["split"] not in ("train", "noto-train")
        or info["data"] != digest(args.data / "manifest.json")
    ):
        raise ValueError("Incompatible checkpoint, guide or evaluation data")
    run = logs[index - 1]
    direct = run["method"] == "direct"
    return Sampler(
        path,
        run["method"],
        run["wide"],
        args.denoise_binary,
        steps=(1 if direct else 4) if args.steps is None else args.steps,
        temperature=(0.0 if direct else 1.0)
        if args.temperature is None
        else args.temperature,
        strength=1.0 if args.strength is None else args.strength,
        seed=133 if args.sample_seed is None else args.sample_seed,
    )


def sampling_options(p):
    p.add_argument(
        "--denoise",
        type=Path,
        help="Refine the standard mask with a trained residual checkpoint",
    )
    p.add_argument("--denoise-binary", type=Path, default=BINARY)
    p.add_argument("--steps", type=int, choices=(1, 2, 4, 8))
    p.add_argument("--temperature", type=float)
    p.add_argument("--strength", type=float)
    p.add_argument(
        "--field-width",
        type=float,
        help="Coverage transition width of a distance field in 256px em pixels",
    )
    p.add_argument("--sample-seed", type=int)


def pool(noto):
    return "noto-train" if noto else "train"


def identity(data, name, count, model, binary, device):
    return {
        "data": digest(data / "manifest.json"),
        "split": name,
        "count": count,
        "model": digest(model),
        "transfer": digest(binary),
        "device": device,
    }


def check_guide(folder, expected):
    path = folder / "coarse.raw"
    info = json.loads((folder / "coarse.json").read_text())
    if (
        info != {**expected, "guide": digest(path)}
        or path.stat().st_size != expected["count"] * 65536
    ):
        raise ValueError("Incompatible or incomplete training guide")
    return info


def prepare(args):
    name = pool(args.noto)
    n = len(read_split(args.data, name))
    meta = identity(args.data, name, n, args.model, args.transfer, args.device)
    source = masks(args.data / name / "input.raw")
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        path = Path(tmp) / "coarse.raw"
        with path.open("xb") as f:
            for start in range(0, n, 1024):
                block = source[start : start + 1024]
                guess = run_glyph_transfer(
                    args.model, block, binary=args.transfer, device=args.device
                )
                if guess.shape != block.shape or guess.dtype != np.uint8:
                    raise ValueError("Incorrect coarse prediction")
                guess.tofile(f)
                print(name, start + len(block), flush=True)
        if meta != identity(args.data, name, n, args.model, args.transfer, args.device):
            raise ValueError("Changed training inputs")
        path.replace(args.out / "coarse.raw")
    save(args.out / "coarse.json", {**meta, "guide": digest(args.out / "coarse.raw")})


def train(args):
    name = pool(args.noto)
    n = len(read_split(args.data, name))
    meta = identity(args.data, name, n, args.model, args.transfer, args.device)
    info = check_guide(args.guide, meta)
    folder = args.data / name
    if not (1 <= args.epochs <= 999 and 0 < args.lr <= 1):
        raise ValueError("Invalid epochs or learning rate")
    cmd = [
        str(args.binary),
        "--device",
        args.device,
        "--input",
        str(folder / "input.raw"),
        "--target",
        str(folder / "target.raw"),
        "--guide",
        str(args.guide / "coarse.raw"),
        "--out",
        str(args.out),
        "--epochs",
        str(args.epochs),
        "--lr",
        str(args.lr),
        "--seed",
        str(args.seed),
        "--method",
        args.method,
    ]
    if args.initial is not None:
        cmd += ["--initial", str(args.initial)]
    if args.wide:
        cmd.append("--wide")
    args.out.mkdir(parents=True)
    save(
        args.out / "inputs.json",
        {
            **info,
            "binary": digest(args.binary),
            "arguments": cmd,
            "initial": digest(args.initial) if args.initial else None,
        },
    )
    subprocess.run(cmd, check=True)
    logs = json.loads((args.out / "training.json").read_text())
    if len(logs) != args.epochs or any(
        r["epoch"] != i
        or r["pairs"] != n
        or r["method"] != args.method
        or not math.isfinite(r["loss"])
        for i, r in enumerate(logs, 1)
    ):
        raise ValueError("Invalid denoising training run")
    save(
        args.out / "checkpoints.json",
        {
            str(i): digest(args.out / f"epoch-{i:03}.bpk")
            for i in range(1, args.epochs + 1)
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("prepare", "train"))
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--guide", type=Path)
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--device", choices=("wgpu", "flex"), default="flex")
    p.add_argument("--method", choices=("diffusion", "direct"), default="diffusion")
    p.add_argument("--noto", action="store_true")
    p.add_argument("--wide", action="store_true")
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--lr", type=float, default=0.001)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument("--initial", type=Path)
    args = p.parse_args()
    if args.stage == "prepare":
        prepare(args)
    elif args.guide is not None:
        train(args)
    else:
        p.error("--guide is required for training")


if __name__ == "__main__":
    main()
