"""Frozen image-only features shared by the GPU pilot and packed CPU jobs."""

import argparse
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from metrics import save_json
from micro_data import SMALL, folder, load
from prepare import ROOT, digest

EXE = ROOT / "target/release/examples/glyph_micro"
DIM = 192
COUNT = {24: 36, 48: 9}


def stamp(root, part, s):
    return {
        "data": digest(folder(root, part, s) / "index.json"),
        "extractor": digest(EXE),
        "format": "float16",
        "size": s,
        "features": DIM,
    }


def extract(patches, queries, s, dest):
    subprocess.run(
        [
            EXE,
            "--size",
            str(s),
            "--input",
            patches,
            "--queries",
            queries,
            "--fragments",
            "--out",
            dest,
        ],
        check=True,
    )


def cache(root, part, s):
    started = monotonic()
    p = folder(root, part, s)
    load(root, part, s)
    if (p / "packed.json").exists():
        arrays(root, part, s)
        return
    extract(p / "patches", p / "queries", s, p)
    counts = np.fromfile(p / "counts", "u1")
    print(
        s,
        part,
        len(counts),
        counts.sum(),
        round(counts.mean(), 3),
        round(monotonic() - started, 2),
        flush=True,
    )
    save_json(
        p / "packed.json",
        {
            "config": stamp(root, part, s),
            "n": len(counts),
            "blocks": int(counts.sum()),
            "fragments": digest(p / "fragments"),
            "counts": digest(p / "counts"),
        },
    )


def unpack(p, s, n):
    counts = np.fromfile(p / "counts", "u1")
    if (
        counts.shape != (n,)
        or counts.max() > COUNT[s]
        or (p / "fragments").stat().st_size != int(counts.sum()) * DIM * 2
    ):
        raise ValueError("wrong group sizes")
    x = np.memmap(p / "fragments", "<f2", "r", shape=(int(counts.sum()), DIM))
    return x, counts


def arrays(root, part, s):
    p = folder(root, part, s)
    doc = read(p / "packed.json")
    _, queries, labels = load(root, part, s)
    if (
        doc["config"] != stamp(root, part, s)
        or doc["counts"] != digest(p / "counts")
        or doc["fragments"] != digest(p / "fragments")
        or doc["n"] != len(queries)
    ):
        raise ValueError("inconsistent image cache")
    x, k = unpack(p, s, doc["n"])
    targets = np.column_stack([queries[:, 2] - 128, labels])
    return x, k, targets.astype(np.float32)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", choices=SMALL, type=int)
    p.add_argument("parts", nargs="+", choices=("train", "cal_train", "cal_validation"))
    a = p.parse_args()
    for part in a.parts:
        cache(a.root, part, a.size)
