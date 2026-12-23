"""Trace MJ calibration examples once. Each seed is computed from one tile.

Only train and validation radicals may enter the rescan cache. Inference on
other characters receives an ordinary 512px tile and never reads this cache.
"""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import freetype as ft
import torch
from comparison import read
from fidelity import Master
from fusion_study import seed
from highres import IPAMJ
from large_input import SIDE
from metrics import save_json
from prepare import digest, split
from scale_data import teach
from single_precision import bases, configuration, frozen

ROWS = {"cal_train": 6144, "cal_validation": 768}
WIDTH = 32
GROUP = "rescan"


def sources(root, part):
    if part not in ROWS:
        raise ValueError("invalid training cohort")
    manifest = root / "qa" / part / "manifest.json"
    m = read(manifest)
    rows = m["rows"][: ROWS[part]]
    if (
        len(rows) != ROWS[part]
        or m["sources"].get(str(IPAMJ)) != digest(IPAMJ)
        or any(split(r["radical"]) != part[4:] for r in rows)
        or len({r["id"] for r in rows}) != len(rows)
    ):
        raise ValueError("misaligned rescan source")
    return rows, {
        "config": configuration(root, "mj"),
        "method": frozen(root, "mj"),
        "trace": digest(root / "edge512.npz"),
        "cohort": digest(manifest),
        "part": part,
        "n": len(rows),
        "batch": WIDTH,
        "ft": list(ft.version()),
    }


def proposal(root, raw, workers=1, initial=None, *, method=None):
    if method is None:
        method = frozen(root, "mj")
    initial = initial or seed(root, raw, workers)
    return bases(initial, raw, "mj", [method])[method]


def load(path, meta):
    m = read(path.with_suffix(".json"))
    if m != {**meta, "paths": digest(path)}:
        raise ValueError("stale training trace")
    with gzip.open(path, "rt") as f:
        return json.load(f)


def shard(root, part, block=0, count=1):
    if not 0 <= block < count:
        raise ValueError("invalid partition")
    start = monotonic()
    rows, parameters = sources(root, part)
    folder = root / GROUP / part / "seed"
    folder.mkdir(parents=True, exist_ok=True)
    for j in range(WIDTH * block, len(rows), WIDTH * count):
        path = folder / f"{j:05d}.gz"
        meta = {**parameters, "start": j}
        if path.exists() and path.with_suffix(".json").exists():
            load(path, meta)
            continue
        source = Master(IPAMJ, rows[j : j + WIDTH])
        raw = teach(source, SIDE)
        batch = proposal(root, raw, method=parameters["method"])
        if len(batch["paths"]) != len(raw):
            raise ValueError("lost input glyph")
        with gzip.open(path, "xt", compresslevel=2) as f:
            json.dump(batch, f)
        save_json(path.with_suffix(".json"), {**meta, "paths": digest(path)})
        print(part, j, len(rows), round(monotonic() - start, 1), flush=True)


def batches(root, part):
    rows, parameters = sources(root, part)
    for j in range(0, len(rows), WIDTH):
        p = root / GROUP / part / "seed" / f"{j:05d}.gz"
        yield j, Master(IPAMJ, rows[j : j + WIDTH]), load(p, {**parameters, "start": j})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=ROWS)
    p.add_argument("--block", type=int, default=0)
    p.add_argument("--count", type=int, default=1)
    a = p.parse_args()
    torch.set_num_threads(1)
    shard(a.root, a.part, a.block, a.count)
