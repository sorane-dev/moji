"""Validate persistent constraints on the same four input images as cross_size."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import issue_counts
from cross_size import GRID, PARTS, frozen, more_sizes
from cross_size import project as align
from metrics import save_json
from outline import compile_otf
from polish import pin_unresolved
from prepare import digest
from qa_data import load
from quality import SIZES, compare

ROUNDS = 12
BUDGET = 0.0015


def recipe(root):
    base = frozen(root)
    return {
        **base,
        "winner": "pinned",
        "parent": digest(root / "cross/selection.json"),
        "retry_rounds": ROUNDS,
        "retry_max_loss": BUDGET,
        "retry_policy": "active-set-v1",
    }


def correct(batch, observed, codes):
    out, moves = pin_unresolved(batch, GRID, observed, rounds=ROUNDS, max_loss=BUDGET)
    return out, np.where(moves > 0, moves + 300, codes)


def project(root, observed):
    if read(root / "pinned/selection.json") != recipe(root):
        raise ValueError("changed persistent constraints")
    batch, codes = align(root, observed)
    return correct(batch, observed, codes)


def audit(root, part):
    source = root / "cross" / part
    folder = root / "pinned" / part
    folder.mkdir(parents=True, exist_ok=True)
    plan = folder.parent / "selection.json"
    if not plan.exists():
        save_json(plan, recipe(root))
    if read(plan) != recipe(root):
        raise ValueError("changed joint fit plan")
    rows, teacher, signature = load(root, part)
    old = read(source / "aligned.json")
    if (
        old["ordering"] != signature
        or old["grid"] != GRID
        or teacher.ids != [r["id"] for r in old["rows"]]
    ):
        raise ValueError("invalid four-view control")
    with gzip.open(source / "selected.json.gz", "rt") as f:
        seed = json.load(f)
    truth = {s: teacher.images(s) for s in SIZES}
    batch, codes = correct(seed, truth, old["correction"])
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        font = Path(scratch) / "fit.otf"
        masks, size, over = compile_otf(
            batch,
            SIZES,
            font_args=["--upem", str(GRID), "--no-simplify"],
            font_output=font,
        )
        checked = issue_counts(compare(truth, masks, over, teacher.ids))
        checked.update(
            grid=GRID,
            bytes=size,
            ordering=signature,
            correction=codes.tolist(),
            observations=list(SIZES),
        )
        for i, (before, after) in enumerate(
            zip(old["rows"], checked["rows"], strict=True)
        ):
            if before["pass"] and (
                before != after or batch["paths"][i] != seed["paths"][i]
            ):
                raise ValueError("regressed an already correct glyph")
            if after["256"]["iou"] < before["256"]["iou"] - BUDGET:
                raise ValueError("excessive change in native coverage")
        for s, tiles in masks.items():
            tiles.tofile(folder / f"pinned-{s}.raw")
        save_json(folder / "pinned.json", checked)
        with gzip.open(folder / "selected.json.gz", "wt", compresslevel=1) as handle:
            json.dump(batch, handle)
        print(
            part,
            old["passed"],
            "->",
            checked["passed"],
            checked["sizes"]["256"]["iou"],
            "changes",
            int((codes >= 300).sum()),
            flush=True,
        )
        independent = more_sizes(teacher, font, teacher.ids)
        save_json(folder / "independent.json", {"pinned": independent})
    summary = assemble(rows, {"aligned": old, "pinned": checked}, ["aligned"], "pinned")
    previous = read(source / "independent.json")["aligned"]
    summary["heldout"] = {
        k: {"passed": v["passed"], "sizes": v["sizes"]}
        for k, v in (("aligned", previous), ("pinned", independent))
    }
    save_json(folder / "summary.json", summary)
    print(part, "held out", previous["passed"], "->", independent["passed"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("parts", nargs="+", choices=PARTS)
    args = parser.parse_args()
    for name in args.parts:
        audit(args.root, name)
