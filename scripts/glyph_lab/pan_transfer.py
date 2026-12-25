"""Cache frozen, independent style estimates for GJ, with no paired target.

Never substitute the output on the basis of image IoU alone. Sources outside
the em, missing information, and uncertain structures are handled downstream.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np
from outline import set_origin
from pan_plan import digest, read, sources, store
from pan_shapes import WIDTH
from pan_style import infer, specs
from prepare import render


def capture(face, gid):
    set_origin(face, 256)
    overflow = []
    bitmap = render(face, gid, 256, overflow)
    if bitmap.max() < 128:
        raise ValueError(f"no glyph {gid}")
    return bitmap, bool(overflow)


def run(root, group, models, limit):
    cv2.setNumThreads(1)
    source = sources(root)["gj"] if group == "GJ" else sources(root)["Mincho"]
    index = 0 if group in ("GJ", "MJ") else 2
    baseline = sources(root)["Gothic"]
    plan = root / f"pan/plan-{group}.json"
    records = read(plan)["rows"]
    if group == "GJ":
        records = records[2:]
    else:
        records = [r for r in records if r["gid"] and r["source"] == "release"]
    teacher = ft.Face(str(source), index=index)
    old = ft.Face(str(baseline), index=1 if group == "GJ" else index)
    folder = root / "pan/Gothic" / group / "transfer"
    folder.mkdir(exist_ok=True, parents=True)
    library = specs(root)
    cfg = dict(
        source=digest(source),
        baseline=digest(baseline),
        plan=digest(plan),
        models={name: library[name] for name in models},
    )
    if (folder / "meta.json").exists() and read(folder / "meta.json") != cfg:
        raise ValueError("different frozen model")
    store(folder / "meta.json", cfg)
    registered = {}
    begin = monotonic()
    seen = 0
    blocked = Counter()
    for start in range(0, min(limit or len(records), len(records)), WIDTH):
        block = records[start : start + WIDTH]
        file = folder / f"{start:05}.npz"
        if not file.exists():
            x = []
            y = []
            flags = []
            for r in block:
                raw, cut = capture(teacher, r["ref"])
                prior, edge = capture(old, r["gid"])
                x.append(raw)
                y.append(prior)
                flags.append(int(cut) + 2 * int(edge))
            data = dict(
                gids=np.array([r["gid"] for r in block], np.uint32),
                original=np.stack(x),
                release=np.stack(y),
                margin=np.array(flags, np.uint8),
            )
            for name in models:
                output = []
                for j in range(0, len(x), 96):
                    output.append(infer(library[name], data["original"][j : j + 96]))
                data[name] = np.vstack(output)
            with file.with_suffix(".tmp").open("wb") as stream:
                np.savez(stream, **data)
            file.with_suffix(".tmp").replace(file)
        with np.load(file, allow_pickle=False) as z:
            if [r["gid"] for r in block] != z["gids"].tolist():
                raise ValueError("missing comparison")
            blocked.update(z["margin"].tolist())
        registered[file.name] = digest(file)
        seen += len(block)
        print("style", group, seen, dict(blocked), round(monotonic() - begin, 2), flush=True)
    if len(records) == seen:
        store(folder / "index.json", dict(files=registered, inputs=digest(folder / "meta.json"), seen=seen))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("group", choices=("GJ", "MJ", "EX"))
    p.add_argument(
        "--models", nargs="+", choices=("kage", "quad", "noto"), default=["kage", "quad", "noto"]
    )
    p.add_argument("--limit", type=int)
    run(**vars(p.parse_args()))
