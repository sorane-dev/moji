"""Prepare uncertain sites from the disjoint MJ calibration split."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from critical import sensitive, windows
from fidelity import Master
from grid_data import SAMPLES, UNTOUCHED
from grid_net import load as head
from highres import IPAMJ
from large_input import QUERY, coarse, features
from metrics import save_json
from prepare import digest, split
from scale_data import INTERMEDIATE, teach
from scale_net import load as encoder

SEED = 2335601
CHUNK = 32
COUNTS = {"cal_train": 6144, "cal_validation": 384}
CORE = (16, 20, 28, 32, 40, 64, 96, 192, *QUERY)
EXTRA = tuple(s for s in SAMPLES if s not in CORE)
RANDOM_COUNT = 6
LIMIT = 60


def policy(root):
    if {*SAMPLES, 256} & {*INTERMEDIATE, *UNTOUCHED}:
        raise ValueError("a withheld size entered calibration")
    return {
        "seed": SEED,
        "chunk": CHUNK,
        "input": 512,
        "core": list(CORE),
        "random": list(EXTRA),
        "counts": COUNTS,
        "samples": RANDOM_COUNT,
        "points": LIMIT,
        "source": {
            k: digest(root / k)
            for k in (
                "grid/readout.npz",
                "scale/continuous.npz",
                "edge512.npz",
                "qa/cal_train/manifest.json",
                "qa/cal_validation/manifest.json",
            )
        },
    }


def inputs(root, group):
    doc = read(root / "qa" / group / "manifest.json")
    rows = doc["rows"][: COUNTS[group]]
    if (
        len(rows) != COUNTS[group]
        or doc["sources"].get(str(IPAMJ)) != digest(IPAMJ)
        or any(split(r["radical"]) != group.removeprefix("cal_") for r in rows)
    ):
        raise ValueError("changed large-input cohort")
    return rows


def build(root, group):
    torch.set_num_threads(1)
    start = monotonic()
    cfg = policy(root)
    rows = inputs(root, group)
    dst = root / "large-input" / group
    dst.mkdir(exist_ok=False, parents=True)
    e = encoder(root)
    g = head(root)
    total = {}
    source = dst / "patches"
    rng = np.random.default_rng(SEED + int(group == "cal_validation"))
    with source.open("xb") as stream:
        for j in range(0, len(rows), CHUNK):
            t = Master(IPAMJ, rows[j : j + CHUNK])
            raw = teach(t, 512)
            low = coarse(raw)
            levels = (*CORE, *rng.choice(EXTRA, RANDOM_COUNT, replace=False).tolist())
            for s in levels:
                x, idx, _ = features(raw, low, s, e, g, limit=LIMIT, rng=rng)
                answer = teach(t, s)
                y = answer[idx]
                important = sensitive(windows(answer, idx))
                block = np.column_stack([x, y, important, np.full(len(y), s)]).astype(
                    np.float16
                )
                if not np.isfinite(block).all():
                    raise ValueError("non-finite model input")
                block.tofile(stream)
                total[str(s)] = total.get(str(s), 0) + len(y)
            if j % 256 == 0 or j + CHUNK >= len(rows):
                print(
                    group,
                    j + len(t.ids),
                    sum(total.values()),
                    round(monotonic() - start, 2),
                    flush=True,
                )
    save_json(
        dst / "manifest.json",
        {
            "columns": block.shape[1],
            "policy": cfg,
            "sites": total,
            "hash": digest(source),
            "group": group,
        },
    )


def data(root, group):
    folder = root / "large-input" / group
    config = read(folder / "manifest.json")
    path = folder / "patches"
    if (
        config["policy"] != policy(root)
        or config["group"] != group
        or digest(path) != config["hash"]
    ):
        raise ValueError("changed sites or labels")
    n = sum(config["sites"].values())
    return np.memmap(path, np.float16, "c", shape=(n, config["columns"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=COUNTS)
    a = p.parse_args()
    build(a.root, a.part)
