"""Measure local, scale-dependent rendering residuals for a new query grid.

Only the 13 supplied images enter the features. The two unhinted probes are
compiled from the same 512px image, one as cubic CFF, one as quadratic TTF.
Compare each probe to the supplied images at nearby points and to area
integration on the requested grid. There are no font or glyph IDs in a row.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from anchor_data import CAL, SEED, SOURCES, TRAIN, candidate_sites, capture, signals
from anchor_data import signature as original
from anchor_net import BASE, W
from anchor_net import D as OLD
from comparison import read
from critical import windows
from large_input import exact
from large_input_net import Reader
from metrics import save_json
from prepare import digest
from projection_seed import GROUP, TRAINING, VALIDATION, shards
from rescan import EM, TOLERANCE, quadratics
from rescan_data import WIDTH, sources
from scale_collect import PANELS
from scale_data import teach
from single_precision import GRIDS, render

QUERY = 27
FIELD = 20
D = OLD + QUERY + FIELD * len(SOURCES)
PARTS = (TRAINING, VALIDATION)


def settings(root):
    return {
        "anchors": original(root),
        "trace": sources(root, TRAINING)[1],
        "quadratic": EM,
        "tolerance": TOLERANCE,
        "native": GRIDS["mj"],
        "layout": 1,
        "batch": WIDTH,
        "columns": [BASE, W, QUERY, FIELD],
    }


def probes(batch, sizes):
    wanted = (*SOURCES, *sizes)
    if set(sizes) & set(PANELS) or not sizes or len(wanted) != len(set(wanted)):
        raise ValueError("unexpected query")
    return render(batch, "mj", wanted)[0], quadratics(batch, wanted)


def features(fine, z, grid, generated, s, idx, around):
    base = signals(z, grid, s, idx, around)
    n, y, x = idx
    ratio = (np.column_stack((y, x)).astype(np.float32) + 0.5) / s
    cubic, quad = generated
    c = windows(cubic[s], idx).astype(np.float32)
    q = windows(quad[s], idx).astype(np.float32)
    area = windows(exact(fine, s), idx)
    values = [base, np.arcsinh(c - 127.5), np.arcsinh(q - c), np.arcsinh(c - area)]
    for a in SOURCES:
        k = np.floor(ratio * a).astype(np.int32)
        pos = n, k[:, 0], k[:, 1]
        truth = windows(grid[a][0], pos).astype(np.float32)
        ra = truth - windows(cubic[a], pos)
        rb = truth - windows(quad[a], pos)
        values.extend(
            (
                np.arcsinh(ra),
                np.arcsinh(rb),
                np.arcsinh(ra[:, 4] * (s / a)),
                np.arcsinh(rb[:, 4] * (s / a)),
            )
        )
    result = np.column_stack(values).astype("<f2")
    if result.shape != (len(n), D) or not np.isfinite(result).all():
        raise ValueError("unexpected feature geometry")
    return result


def folder(root, part):
    return root / GROUP / part / "sites"


def build(root, part):
    start = monotonic()
    train = part == TRAINING
    dest = folder(root, part)
    dest.mkdir(parents=True, exist_ok=True)
    levels = TRAIN if train else CAL
    meta = settings(root)
    net = Reader(root)
    file = dest / "training.f16"
    if file.exists():
        raise FileExistsError(file)
    total = 0
    count = 0
    rng = np.random.default_rng(SEED)
    tmp = file.with_suffix(".tmp")
    with tmp.open("wb") as f:
        for j, teacher, paths in shards(root, part):
            obs = {a: teach(teacher, a) for a in PANELS}
            grid = capture(obs)
            generated = probes(paths, levels)
            for s in levels:
                z = net.outputs(obs[512], s)[0].astype("<f2").astype(np.float32)
                idx, around, fragile = candidate_sites(z, s, rng=rng if train else None)
                block = features(obs[512], z, grid, generated, s, idx, around)
                # Querying the teacher at this resolution is only allowed
                # here, after all inputs for this batch are materialized.
                target = teach(teacher, s)[idx]
                table = np.column_stack(
                    [block, target, fragile, np.full(len(target), s, np.float16)]
                )
                table.astype("<f2").tofile(f)
                total += len(table)
            count += len(teacher.ids)
            print(part, j, count, total, round(monotonic() - start, 1), flush=True)
    tmp.replace(file)
    save_json(
        dest / "data.json",
        {
            "config": meta,
            "part": part,
            "data": digest(file),
            "glyphs": count,
            "width": D + 3,
            "rows": total,
        },
    )


def data(root, part):
    dest = folder(root, part)
    m = read(dest / "data.json")
    p = dest / "training.f16"
    if (
        m["config"] != settings(root)
        or m["width"] != D + 3
        or m["data"] != digest(p)
        or m["part"] != part
        or p.stat().st_size != 2 * m["rows"] * (D + 3)
    ):
        raise ValueError("unexpected projection rows")
    return np.memmap(p, dtype="<f2", mode="c", shape=(m["rows"], D + 3))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=PARTS)
    args = p.parse_args()
    torch.set_num_threads(1)
    build(args.root, args.part)
