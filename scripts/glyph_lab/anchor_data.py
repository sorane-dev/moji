"""Predict new FT samples from coverage residuals at the 13 supplied scales.

Training glyphs are disjoint from the large, single-crop estimator. A second
holdout inside the size schedule lets the model select capacity on previously
unseen scales without querying the glyph-level evaluation sizes.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from continuum_data import EXTERNAL, PROBE
from critical import RING, sensitive, windows
from fusion_net import cohort
from grid_data import SAMPLES
from large_input import exact
from large_input_net import Reader
from large_input_study import frozen
from metrics import save_json
from prepare import digest
from scale_collect import PANELS
from scale_data import teach

BATCH = 32
CAL = (19, 34, 46, 60, 92, 152, 216)
TRAIN = tuple(s for s in SAMPLES if s not in {*PANELS, *CAL})
SOURCES = tuple(sorted(set(PANELS) - {512}))
WIDTH = 7.5
LIMIT = 56
SEED = 441230
OFFSET = 384
STEPS = (1, 2, 4, 8, 16, 32)


def signature(root):
    if (
        len(set(SOURCES)) != 12
        or set(TRAIN) & set(CAL)
        or set(CAL) - set(SAMPLES)
        or ({*SOURCES, *CAL, *TRAIN} & {*PROBE, *EXTERNAL})
    ):
        raise ValueError("target sizes must stay out of all inputs and training")
    return {
        "format": 1,
        "prior": frozen(root),
        "sources": list(SOURCES),
        "fit": list(TRAIN),
        "validation": list(CAL),
        "start": OFFSET,
        "width": WIDTH,
        "limit": LIMIT,
        "seed": SEED,
        "sources_hash": [
            digest(root / f"qa/{part}/manifest.json")
            for part in ("cal_train", "cal_validation")
        ],
    }


def capture(tiles):
    fine = tiles[512]
    n = len(fine)
    if (
        set(tiles) != set(PANELS)
        or not n
        or any(v.dtype != np.uint8 or v.shape != (n, s, s) for s, v in tiles.items())
    ):
        raise ValueError("wrong set of measured grids")
    out = {}
    for s in SOURCES:
        raw = tiles[s]
        # Model the subcell phase of each observation rather than voting with
        # a nearby black/white pixel. At a straight edge, one grayscale unit
        # of bias can already be decisive.
        mean = exact(fine, s)
        out[s] = (raw, raw.astype(np.float32) - mean)
    return out


def candidate_sites(z, s, *, rng=None):
    if z.ndim != 3 or z.shape[1:] != (s, s) or not np.isfinite(z).all():
        raise ValueError("invalid logits")
    idx = np.nonzero(np.abs(z) < WIDTH)
    around = windows(z, idx)
    sensitive_to_sign = sensitive(np.where(around >= 0, 255, 0))
    if rng is not None:
        weights = 1 + 5 * sensitive_to_sign + 1.2 * (np.abs(z[idx]) < 1.0)
        rank = np.lexsort((rng.exponential(size=len(weights)) / weights, idx[0]))
        group = idx[0][rank]
        edges = np.cumsum(np.bincount(group, minlength=len(z)))
        start = np.r_[0, edges[:-1]]
        selected = rank[np.arange(len(group)) - start[group] < LIMIT]
        idx = tuple(p[selected] for p in idx)
        around = around[selected]
        sensitive_to_sign = sensitive_to_sign[selected]
    return idx, around, sensitive_to_sign


def fractional(k):
    return k - np.rint(k)


def signals(z, tiles, s, idx, around):
    if s in PANELS or set(tiles) != set(SOURCES) or not 16 <= s <= 256:
        raise ValueError("need a genuinely unobserved target size")
    i, y, x = idx
    k = np.column_stack((y, x)).astype(np.float32) + 0.5
    ratio = k / s
    prior = np.column_stack(
        [
            z[idx],
            np.arcsinh(around[:, RING]),
            np.arcsinh((s - 64) / 64) * np.ones(len(i)),
            k / s - 0.5,
            np.broadcast_to([fractional(s / v) for v in STEPS], (len(i), len(STEPS))),
            fractional(k * (512 / s)),
            fractional(k * (256 / s)),
        ]
    )
    fields = []
    for a in SOURCES:
        ref, res = tiles[a]
        p = ratio * a
        center = np.floor(p).astype(int)
        u = i, center[:, 0], center[:, 1]
        ink = windows(ref, u).astype(np.float32)
        delta = windows(res, u)
        radius = 0.5 * a / s
        shift = p - center - 0.5
        scale = np.log2(a / s) * np.ones(len(k))
        fields.append(
            np.column_stack(
                [
                    np.arcsinh(delta),
                    ink / 127.5 - 1,
                    shift,
                    fractional(p - radius),
                    fractional(p + radius),
                    scale,
                    np.arcsinh(delta[:, 4] * s / a),
                    np.abs(delta[:, 4]) < 0.6,
                ]
            )
        )
    out = np.column_stack([prior, *fields]).astype("<f2")
    if not np.isfinite(out).all():
        raise ValueError("invalid anchor features")
    return out


def path(root, part):
    return root / f"anchors/{part}"


def build(root, part):
    start = monotonic()
    dest = path(root, part)
    dest.mkdir(parents=True, exist_ok=False)
    train = part == "cal_train"
    original = cohort(root, part)
    count = len(original.ids)
    total = 0
    net = Reader(root)
    levels = TRAIN if train else CAL
    rng = np.random.default_rng(SEED)
    spec = signature(root)
    file = dest / "training.f16"
    with file.open("wb") as f:
        for j in range(0 if train else OFFSET, count, BATCH):
            group = type(
                "Group",
                (),
                {"face": original.face, "gids": original.gids[j : j + BATCH]},
            )()
            obs = {a: teach(group, a) for a in PANELS}
            grid = capture(obs)
            for s in levels:
                z = net.outputs(obs[512], s)[0].astype("<f2").astype(np.float32)
                idx, local, fragile = candidate_sites(z, s, rng=rng if train else None)
                matrix = signals(z, grid, s, idx, local)
                y = teach(group, s)[idx]
                table = np.column_stack(
                    [matrix, y, fragile, np.full(len(y), s, np.float16)]
                )
                table = table.astype("<f2")
                table.tofile(f)
                total += len(table)
            print(
                part,
                j + len(group.gids),
                total,
                round(monotonic() - start, 1),
                flush=True,
            )
    save_json(
        dest / "data.json",
        {
            "config": spec,
            "part": part,
            "data": digest(file),
            "rows": total,
            "width": table.shape[1],
            "glyphs": count if train else count - OFFSET,
        },
    )


def read_sites(root, part):
    d = path(root, part)
    spec = read(d / "data.json")
    f = d / "training.f16"
    if (
        spec["config"] != signature(root)
        or spec["part"] != part
        or spec["data"] != digest(f)
    ):
        raise ValueError("different residual inputs")
    return np.memmap(f, "<f2", "c", shape=(spec["rows"], spec["width"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("part", choices=("cal_train", "cal_validation"))
    a = parser.parse_args()
    torch.set_num_threads(1)
    build(a.root, a.part)
