"""Diagnostic upper reference for KAGE repair by append, never used to infer.

An appended stroke can reflow the entire glyph. Estimate how much of the
controlled error can be recovered by appending even without knowing the
original stroke order, or by adding a perfect positive-only overlay.
"""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from fault_audit import reference
from infill_outline import compare
from infill_study import ARMS, context
from metrics import save_json
from omission_data import remove
from outline import compile_otf
from prepare import digest
from quality import SIZES


def programs(root, rows, doc):
    cat, deps = reference(root)
    original = [cat[row["id"]]["kage"] for row in rows]
    arms = {"current": original}
    for a, which in (
        ("omitted", read(root / "fault/omissions/dataset.json")["stroke"]),
        ("repeat", doc["indices"][0]),
    ):
        arms[a] = [
            remove(p, i) if i is not None else p
            for p, i in zip(original, which, strict=True)
        ]
    return arms, deps


def render(lines, deps, *, save=None, sizes=SIZES):
    tiles, _, over = compile_otf(
        {"glyphs": lines, "weight": 400, "dependencies": deps}, sizes, font_output=save
    )
    outside = {}
    for s in sizes:
        outside[s] = np.zeros(len(lines), bool)
        outside[s][np.asarray(over[s], int) - 1] = True
    return tiles, outside


def test(root):
    rows, inputs, keep, doc = context(root)
    arms, deps = programs(root, rows, doc)
    orig = arms["current"]
    reference, overflow = render(orig, deps)
    if not np.array_equal(reference[128], inputs["current"][0]):
        raise ValueError("changed control masters")
    active = keep["current"] & ~np.stack(list(overflow.values())).any(0)
    stats = {}
    for a in ARMS[1:]:
        source = arms[a]
        k = (
            read(root / "fault/omissions/dataset.json")["stroke"]
            if a == "omitted"
            else doc["indices"][0]
        )
        appended = [
            q if i is None else q + "$" + p.split("$")[i]
            for p, q, i in zip(orig, source, k, strict=True)
        ]
        input_tiles, out = render(source, deps)
        if not np.array_equal(input_tiles[128], inputs[a][0]):
            raise ValueError("changed perturbation")
        group = active & keep[a] & ~np.stack(list(out.values())).any(0)
        result, over = render(appended, deps)
        summary = compare(reference, input_tiles, result, group, group, over)
        stats[a] = summary
        print(
            a, summary["before"], summary["after"], summary["sizes"]["128"], flush=True
        )
    folder = root / "pen"
    folder.mkdir(exist_ok=True)
    save_json(
        folder / "oracle.json",
        {
            "data": digest(root / "omission/data.json"),
            "challenge": digest(root / "fault/omissions/dataset.json"),
            "results": stats,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    test(p.parse_args().root)
