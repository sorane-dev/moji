"""Cache predictions from a validated alternative on the generated MJ ideographs."""

from __future__ import annotations

import argparse
import itertools
import json
import tempfile
import time
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

if __package__:
    from . import gothic_diffusion as diffusion
    from .gothic_bench import predict
    from .gothic_cache import Chunk, fingerprint
    from .gothic_data import ROOT, digest, save
    from .gothic_quality import render
    from .gothic_screen import screen_ids
    from .gothic_sources import Sources
    from .gothic_train import TRANSFER
else:
    import gothic_diffusion as diffusion
    from gothic_bench import predict
    from gothic_cache import Chunk, fingerprint
    from gothic_data import ROOT, digest, save
    from gothic_quality import render
    from gothic_screen import screen_ids
    from gothic_sources import Sources
    from gothic_train import TRANSFER


def selected(plan, requested):
    ids = [i for i in screen_ids(plan) if not plan[i][1].endswith(("_3099", "_309a"))]
    if requested:
        want = set(requested)
        if not want <= set(ids) or len(want) != len(requested):
            raise ValueError("Choose distinct generated MJ ideographs")
        ids = [i for i in ids if i in want]
    if not ids:
        raise ValueError("No eligible ideographs")
    return ids


def signature(args, source, denoise):
    root = Path(__file__).parent
    paths = [
        root / f"gothic_{p}.py"
        for p in ("quality", "bench", "views", "diffusion", "trials", "sources")
    ]
    paths.append(root / "build_full_gothic.py")
    return fingerprint(
        args.model[0],
        source,
        args.transfer,
        kind="gothic-alternative-v1",
        implementation={p.name: digest(p) for p in paths},
        device=args.device,
        shifted=args.shifted,
        wide=args.wide,
        mix=[digest(args.blend_wide), args.wide_weight] if args.blend_wide else None,
        denoise=denoise.describe() if denoise else None,
    )


def batches(folder, key, ids):
    for j, group in enumerate(itertools.batched(ids, 1024)):
        yield Chunk(folder / f"masks-{j:03d}.npz", key, group)


def generate(args):
    src = Sources(args.proto)
    ids = selected(src.plan(), args.gids)
    denoise = diffusion.sampler(args)
    key = signature(args, src.mj, denoise)
    args.out.mkdir(exist_ok=True, parents=True)
    face = ft.Face(str(src.mj))
    report = {"key": key, "gids": ids, "batches": {}}
    manifest = args.out / "predictions.json"
    if manifest.exists():
        old = json.loads(manifest.read_text())
        if old["key"] != key or old["gids"] != ids:
            raise ValueError("Use separate directories for different trials")
    start = time.monotonic()
    for chunk in batches(args.out, key, ids):
        if chunk.path.exists():
            chunk.read()
        else:
            images = np.stack([render(face, i) for i in chunk.gids])
            y = predict(
                args.model,
                images,
                device=args.device,
                transfer=args.transfer,
                wide=args.wide,
                shifted=args.shifted,
                blend=(args.blend_wide, args.wide_weight) if args.blend_wide else None,
                denoise=denoise,
            )
            chunk.write(src=images, pred=y)
        report["batches"][chunk.path.name] = digest(chunk.path)
        print(
            chunk.path.name,
            len(chunk.gids),
            round(time.monotonic() - start, 1),
            flush=True,
        )
    if key != signature(args, src.mj, denoise):
        raise ValueError("Model or source changed during prediction")
    if manifest.exists() and report != json.loads(manifest.read_text()):
        raise ValueError("Changed trial data")
    with tempfile.TemporaryDirectory(dir=args.out) as td:
        tmp = Path(td) / manifest.name
        save(tmp, report)
        tmp.replace(manifest)


def read(folder, src):
    report = json.loads((folder / "predictions.json").read_text())
    key = report["key"]
    info = json.loads(key)
    if info["kind"] != "gothic-alternative-v1" or info["font"] != digest(src.mj):
        raise ValueError("Different Mincho trial source")
    ids = selected(src.plan(), report["gids"])
    if ids != report["gids"]:
        raise ValueError("Different GID order")
    for chunk in batches(folder, key, ids):
        if report["batches"][chunk.path.name] != digest(chunk.path):
            raise ValueError("Corrupt prediction batch")
        yield chunk, chunk.read()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--model", type=Path, nargs=1, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--gids", nargs="+", type=int)
    p.add_argument("--shifted", action="store_true")
    mix = p.add_mutually_exclusive_group()
    mix.add_argument("--wide", action="store_true")
    mix.add_argument("--blend-wide", type=Path)
    p.add_argument("--wide-weight", type=float)
    diffusion.sampling_options(p)
    args = p.parse_args()
    if args.wide_weight is not None and (
        not args.blend_wide or not 0 < args.wide_weight < 1
    ):
        p.error("Use --blend-wide with a weight in (0,1)")
    args.wide_weight = 0.5 if args.wide_weight is None else args.wide_weight
    cv2.setNumThreads(1)
    generate(args)


if __name__ == "__main__":
    main()
