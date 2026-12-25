"""Create full-size training targets with the same font compiler as the evaluator."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from highres import images
from metrics import save_json
from outline import compile_otf
from prepare import ROOT, digest
from weight import ANCHORS


def level(weight):
    if not 300 <= weight <= 700:
        raise ValueError("out of range")
    return round((weight - 300) * 255 / 400)


def recipe(path, name):
    return {
        "name": name,
        "source": digest(path / "manifest.json"),
        "compiler": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "anchors": list(ANCHORS) if name == "weights" else [400],
    }


def build(root, name, limit):
    path = root / "train"
    args = recipe(path, name)
    source = root / "train.json"
    meta = json.loads((path / "manifest.json").read_text())
    if digest(source) != meta["sources"][str(source)]:
        raise ValueError("changed definitions")
    src = images(path, "src", 256)
    rows = json.loads(source.read_text())
    count = len(rows) if name == "gothic" else limit
    if not 1 <= count <= len(rows):
        raise ValueError("insufficient weight samples")
    # Hold the same character and subpixel phase across training weights.
    params = [(i, w) for i in range(count) for w in args["anchors"]]
    files = [name + "256.raw"]
    if name == "weights":
        files += ["input256.raw", "condition256.raw"]
    else:
        files += ["gothic128.raw"]
    outs = {
        key: np.memmap(
            path / (key + ".partial"),
            mode="w+",
            dtype=np.uint8,
            shape=(len(params),) + (int(key[-7:-4]),) * 2,
        )
        for key in files
    }

    def one(job):
        start, w = job
        stop = min(count, start + 128)
        batch = {
            "glyphs": [r["kage"] for r in rows[start:stop]],
            "dependencies": {},
            "gothic": name == "gothic",
            "weight": w,
        }
        truth, _, over = compile_otf(batch, [256] if name == "weights" else [128, 256])
        i = args["anchors"].index(w)
        cut = slice(
            start * len(args["anchors"]) + i,
            stop * len(args["anchors"]),
            len(args["anchors"]),
        )
        outs[files[0]][cut] = truth[256]
        if name == "weights":
            outs["input256.raw"][cut] = src[start:stop]
            outs["condition256.raw"][cut] = level(w)
        else:
            outs["gothic128.raw"][cut] = truth[128]
        return {s: [start + j - 1 for j in a] for s, a in over.items()}

    outside = {}
    jobs = [(i, w) for i in range(0, count, 128) for w in args["anchors"]]
    with ThreadPoolExecutor(max_workers=4) as workers:
        for no, ((start, w), over) in enumerate(
            zip(jobs, workers.map(one, jobs), strict=True)
        ):
            for s, values in over.items():
                outside.setdefault(f"{w}-{s}", []).extend(values)
            if no % 32 == 0:
                print(name, start, count, flush=True)
    for key, arr in outs.items():
        arr.flush()
        Path(arr.filename).replace(path / key)
    hashes = {f: digest(path / f) for f in files}
    args.update(rows=count, pairs=len(params), masks=hashes, clipped=outside)
    save_json(path / (name + ".json"), args)
    print(name, count, {k: len(a) for k, a in outside.items()}, flush=True)


def verify(root, name):
    path = root / "train"
    meta = json.loads((path / (name + ".json")).read_text())
    if any(meta[k] != v for k, v in recipe(path, name).items()):
        raise ValueError("changed teacher inputs")
    for f, checksum in meta["masks"].items():
        if digest(path / f) != checksum:
            raise ValueError(f"changed teacher file {f}")
    print(meta["pairs"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("name", choices=["gothic", "weights"])
    p.add_argument("--count", type=int, default=6144)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.verify:
        verify(a.root, a.name)
    else:
        build(a.root, a.name, a.count)
