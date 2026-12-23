"""Virtual coverage on a denser set of desktop and print sizes.

Physical inputs remain the same thirteen images. The external and blind
audit sets must not be requested from the network at inference. Calibration
uses a fixed subset of common small sizes and four larger ones.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive_study import acquire
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort
from font_projection_net import Adapted
from grid_data import SAMPLES
from large_input_net import Reader
from metrics import save_json
from prepare import digest
from projection_study import domain_plan, readout
from rescan_data import WIDTH
from scale_collect import PANELS

GROUP = "spectrum"
LABEL = "spectrum13"
HIDDEN = (
    39,
    47,
    49,
    55,
    59,
    62,
    65,
    74,
    79,
    87,
    109,
    121,
    143,
    167,
    193,
    207,
    229,
    239,
    253,
)
COMMON = (18, 21, 22, 25, 29, 31, 36, 38, 42, 50, 54, 56, 60, 68, 80, 90, 100)
ADDED = tuple(
    sorted(
        (set(range(16, 65)) | set(COMMON) | {75, 84, 108, 120, 150, 160})
        - set(PANELS + PROBE + EXTERNAL + HIDDEN)
    )
)
LEVELS = tuple(sorted((*PROBE, *ADDED)))
PARTS = (SAMPLE, "cal_test", "view_gj", "gj", "ivs")


def config(root):
    if (
        not set(COMMON) <= set(ADDED)
        or set(HIDDEN) & set(LEVELS + PANELS + SAMPLES + EXTERNAL)
        or set(LEVELS) & set(PANELS + EXTERNAL)
        or len(set(LEVELS)) != len(LEVELS)
    ):
        raise ValueError("overlapping test sizes")
    return {
        "model": domain_plan(root)[1],
        "primary": list(PANELS),
        "query": list(LEVELS),
        "additional": list(ADDED),
        "calibration": list(COMMON),
        "holdout": list(HIDDEN),
        "batch": WIDTH,
    }


def predict(root, obs, levels=LEVELS, *, reader=None, adapted=None):
    net = reader or Reader(root)
    model = adapted or Adapted(root)
    prior = {s: net.outputs(obs[512], s)[0].astype("<f2") for s in levels}
    return model.update(obs, prior)


def generate(root, part):
    start = monotonic()
    rows, teacher, order = cohort(root, part)
    folder = root / GROUP / part / "forecast"
    folder.mkdir(parents=True, exist_ok=True)
    net = Reader(root)
    model = Adapted(root)
    # For the calibration pilot there is no prior adapted cache. Predict
    # the baseline probe sizes alongside the additional ones.
    levels = LEVELS if part == SAMPLE else ADDED
    spec = {"config": config(root), "part": part, "ordering": order, "count": len(rows)}
    stamps = []
    for j in range(0, len(rows), WIDTH):
        ids = np.arange(j, min(j + WIDTH, len(rows)))
        p = folder / f"{j:05d}.npz"
        meta = p.with_suffix(".json")
        if not meta.exists():
            inputs = acquire(teacher, {s: ids for s in PANELS})
            z = predict(root, inputs, levels, reader=net, adapted=model)
            np.savez_compressed(p, **{str(k): v for k, v in z.items()})
            save_json(meta, {"origin": spec, "start": j, "data": digest(p)})
        if read(meta) != {"origin": spec, "start": j, "data": digest(p)}:
            raise ValueError("changed spectrum forecast")
        stamps.append(digest(meta))
        if not j % (3 * WIDTH) or j + WIDTH >= len(rows):
            print(
                part,
                j + len(ids),
                len(rows),
                len(levels),
                round(monotonic() - start, 2),
                flush=True,
            )
    save_json(folder / "data.json", {"metadata": spec, "shards": stamps})


def get(root, part, n, order):
    folder = root / GROUP / part / "forecast"
    metadata = read(folder / "data.json")
    spec = {"config": config(root), "part": part, "ordering": order, "count": n}
    if metadata["metadata"] != spec:
        raise ValueError("wrong spectrum population")
    logits = {} if part == SAMPLE else readout(root, part, n, order, adapt=True)
    active = LEVELS if part == SAMPLE else ADDED
    for s in active:
        logits[s] = np.empty((n, s, s), np.float16)
    for j, token in zip(range(0, n, WIDTH), metadata["shards"], strict=True):
        p = folder / f"{j:05d}.npz"
        meta = p.with_suffix(".json")
        if digest(meta) != token or read(meta) != {
            "origin": spec,
            "start": j,
            "data": digest(p),
        }:
            raise ValueError("changed optional probe cache")
        with np.load(p, allow_pickle=False) as f:
            for s in active:
                v = f[str(s)]
                if v.shape != (min(WIDTH, n - j), s, s) or v.dtype != np.float16:
                    raise ValueError("wrong predicted tile")
                logits[s][j : j + WIDTH] = v
    return {s: logits[s] for s in LEVELS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("parts", nargs="+", choices=PARTS)
    a = parser.parse_args()
    torch.set_num_threads(1)
    for part in a.parts:
        generate(a.root, part)
