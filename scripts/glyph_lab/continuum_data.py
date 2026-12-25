"""Probe unobserved sizes using only an aligned 512px image.

No raster at a held-out size is consulted until all predictions have been
persisted. New unrequested sizes provide a separate neutral check for
changes caused by optimizing the model's virtual observations.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from grid_data import SAMPLES, UNTOUCHED
from large_input_net import Reader
from large_input_study import frozen as locked
from metrics import save_json
from native_study import CALIBRATION, COHORTS, LABEL, STRIDE, frozen
from prepare import digest
from qa_data import load
from quality import compare
from scale_collect import PANELS
from scale_data import INTERMEDIATE, teach
from voting import binarize

PROBE = (*INTERMEDIATE, *UNTOUCHED)
EXTERNAL = (35, 43, 51, 71, 83, 103, 139, 157, 203)
SAMPLE = "pilot"
PARTS = (SAMPLE, *COHORTS)


def cohort(root, part):
    rows, teacher, signature = load(root, CALIBRATION if part == SAMPLE else part)
    if part == SAMPLE:
        teacher.gids = teacher.gids[::STRIDE]
        teacher.ids = teacher.ids[::STRIDE]
        rows = rows[::STRIDE]
    if set(PROBE) & {*SAMPLES, *PANELS} or set(EXTERNAL) & {*PROBE, *PANELS, *SAMPLES}:
        raise ValueError("unseen levels leaked")
    return rows, teacher, signature


def config(root, part, signature):
    return {
        "phase": part,
        "order": signature,
        "profile": locked(root),
        "probe": list(PROBE),
        "neutral": list(EXTERNAL),
        "stride": STRIDE if part == SAMPLE else 1,
    }


def parent(root, part):
    recipe, token = frozen(root)
    if part == SAMPLE:
        return root / "native/validation", recipe, None
    return root / "native" / part, LABEL, token


def build(root, part):
    start = monotonic()
    rows, teacher, signature = cohort(root, part)
    raw = teach(teacher, 512)
    folder = root / f"continuum/{part}/predictions"
    folder.mkdir(parents=True, exist_ok=True)
    spec = config(root, part, signature)
    net = Reader(root)
    files = {}
    for s in PROBE:
        dst = folder / f"{s}.raw"
        level, _ = net.outputs(raw, s)
        if level.shape != (len(rows), s, s) or not np.isfinite(level).all():
            raise ValueError("invalid scale prediction")
        np.maximum(-15, np.minimum(15, level)).astype("<f2").tofile(dst)
        files[str(s)] = digest(dst)
        print(part, s, len(rows), round(monotonic() - start, 2), flush=True)
    save_json(
        folder / "data.json", {"config": spec, "files": files, "count": len(rows)}
    )
    if part == SAMPLE:
        ceiling(root, part)


def predictions(root, part, n, stamp):
    folder = root / f"continuum/{part}/predictions"
    spec = read(folder / "data.json")
    if spec["config"] != config(root, part, stamp) or spec["count"] != n:
        raise ValueError("inconsistent virtual samples")
    result = {}
    for s in PROBE:
        p = folder / f"{s}.raw"
        if digest(p) != spec["files"][str(s)]:
            raise ValueError("changed logits")
        result[s] = np.memmap(p, "<f2", "r", shape=(n, s, s))
    return result


def ceiling(root, part):
    rows, teacher, stamp = cohort(root, part)
    pred = predictions(root, part, len(rows), stamp)
    results = {}
    for key, sizes in (("intermediate", INTERMEDIATE), ("reserved", UNTOUCHED)):
        reference = {s: teach(teacher, s) for s in sizes}
        report = compare(
            reference,
            {s: binarize(pred[s]) for s in sizes},
            {s: [] for s in sizes},
            teacher.ids,
        )
        results[key] = report
        print(
            key,
            report["passed"],
            [v["changed"] for v in report["sizes"].values()],
            flush=True,
        )
    save_json(root / f"continuum/{part}/estimate.json", results)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=PARTS)
    p.add_argument("--inspect", action="store_true")
    a = p.parse_args()
    torch.set_num_threads(1)
    (ceiling if a.inspect else build)(a.root, a.part)
