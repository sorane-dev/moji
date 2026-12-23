"""Fit an image trace on an explicit CFF design grid.

All fine-grid suggestions are measured by a second compiler. The 4096-unit
linearization only suggests a displacement. The acceptance criterion always
uses the recompiled candidate at the requested grid and orientation.
"""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import freetype as ft
import numpy as np
import torch
from cff_cells import FAMILIES, STYLES, rows_for
from cross_size import GRID
from fusion_study import seed
from large_input import SIDE
from metrics import save_json
from outline import compile_otf
from polish import error, likeness, update
from prepare import ROOT, digest
from qa_data import load
from quality import SIZES, compare
from scale_data import teach

BINARY = ROOT / "target/release/examples/glyph_probe"
OPTIONS = (4096, 8192, 16384, 4000, 8000, 16000)
PILOT = 96
STEPS = 5
BLOCK = 36


def emit(batch, sizes, grid, reverse, out=None):
    if grid not in OPTIONS:
        raise ValueError("unsupported probe grid")
    args = ["--upem", str(grid), "--no-simplify"]
    if reverse:
        args.append("--reverse")
    return compile_otf(batch, sizes, binary=BINARY, font_args=args, font_output=out)


def refine(base, masks, grid, reverse, steps=STEPS):
    if SIDE not in masks or not 1 <= len(masks) <= 8:
        raise ValueError("missing native data")
    n = len(base["paths"])
    if not n or any(
        x.dtype != np.uint8 or x.shape != (n, s, s) for s, x in masks.items()
    ):
        raise ValueError("unaligned measured data")
    best = np.full(n, -np.inf)
    chosen = list(base["paths"])
    trial = base
    logs = []
    for i in range(steps + 1):
        out, _, over = emit(trial, tuple(masks), grid, reverse)
        native = likeness(masks[SIDE], out[SIDE])
        grade = sum((s / SIDE) ** 1.45 * likeness(masks[s], out[s]) for s in masks)
        for bad in over.values():
            for j in bad:
                grade[j - 1] = -np.inf
        for j in np.flatnonzero(grade > best):
            chosen[j] = trial["paths"][j]
        best = np.maximum(best, grade)
        logs.append(
            [
                float(native.mean()),
                float(best.mean()) if np.isfinite(best).all() else None,
            ]
        )
        if i < steps:
            fields = {s: ((s / SIDE) ** 0.25, error(masks[s], out[s])) for s in masks}
            trial = update(
                trial,
                GRID,
                fields,
                limit=0.12,
                smoothing=0.115,
                damping=0.06,
                iterations=15,
                step=0.82,
            )
    return {"side": base["side"], "paths": chosen}, logs


def calibration(root, style):
    if style == "mj":
        rows, teacher, _ = load(root, "cal_validation")
        teacher.gids = teacher.gids[:PILOT]
        teacher.ids = teacher.ids[:PILOT]
        return teacher
    rows = rows_for(root, "validation")[0][:PILOT]
    p = FAMILIES["noto"][STYLES.index(style)]
    face = ft.Face(str(p))
    return SimpleNamespace(
        face=face,
        gids=[face.get_char_index(r["codepoint"]) for r in rows],
        ids=[r["id"] for r in rows],
    )


def pilot(root, style):
    started = monotonic()
    dest = root / "dense" / style
    dest.mkdir(parents=True, exist_ok=False)
    teacher = calibration(root, style)
    high = teach(teacher, SIDE)
    base = seed(root, high, 1)
    with gzip.open(dest / "seed.json.gz", "wt") as f:
        json.dump(base, f)
    rows = {}
    target = {s: teach(teacher, s) for s in SIZES}
    sizes = (*SIZES, SIDE)
    target[SIDE] = high
    rev = style != "mj"
    for grid, reverse in ([(4096, False)] if rev else []) + [(g, rev) for g in OPTIONS]:
        name = f"{grid}-{'rev' if reverse else 'orig'}"
        batch, log = refine(base, {SIDE: high}, grid, reverse)
        otf = dest / f"{name}.otf"
        views, amount, over = emit(batch, sizes, grid, reverse, otf)
        if ft.Face(str(otf)).units_per_EM != grid:
            raise ValueError("wrong font units")
        data = compare(target, views, over, teacher.ids)
        rec = {"log": log, "bytes": amount, "font": digest(otf), "report": data}
        save_json(dest / f"{name}.json", rec)
        rows[name] = [
            data["passed"],
            *[round(data["sizes"][str(s)]["iou"], 6) for s in sizes],
            sum(data["sizes"][str(s)]["lost"] for s in sizes),
        ]
        print(style, name, rows[name], round(monotonic() - started, 2), flush=True)
    save_json(
        dest / "summary.json",
        {"scores": rows, "compiler": digest(BINARY), "count": len(high)},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("styles", nargs="+", choices=("mj", *STYLES))
    a = p.parse_args()
    torch.set_num_threads(1)
    for k in a.styles:
        pilot(a.root, k)
