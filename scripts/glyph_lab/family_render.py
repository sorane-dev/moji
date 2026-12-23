"""Reassemble the chosen CFF charstrings, then prove bit-exact raster reuse."""

import argparse
from pathlib import Path

import numpy as np
from comparison import assemble, read
from family_data import EVAL, label, open_family
from family_pair import NAME, cached, outputs
from family_route import assign, views
from family_study import METHOD, previous
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from infill_outline import paint
from master_fine import spurious
from master_study import GRID, loss_audit
from metrics import save_json
from prepare import digest
from proof import verify
from quality import SIZES, compare

KEY = "routed"


def compose(a, b, selection, dest):
    with (
        TTFont(a, recalcTimestamp=False) as left,
        TTFont(b, recalcTimestamp=False) as right,
    ):
        if left["head"].unitsPerEm != GRID:
            if left["head"].unitsPerEm * 2 != GRID:
                raise ValueError("only lossless UPEM doubling is supported")
            scale_upem(left, GRID)
        cm = left.getBestCmap()
        if (
            cm != right.getBestCmap()
            or len(cm) != len(selection)
            or right["head"].unitsPerEm != GRID
            or left["hhea"].ascent != right["hhea"].ascent
        ):
            raise ValueError("unaligned glyph order or baseline")
        choices = [x["CFF "].cff.topDictIndex[0] for x in (left, right)]
        for i in np.flatnonzero(selection):
            name = cm[0xF0000 + int(i)]
            current = choices[0].CharStrings[name]
            candidate = choices[1].CharStrings[name]
            candidate.decompile()
            if (
                "callsubr" in candidate.program
                or "callgsubr" in candidate.program
                or left["hmtx"][name][0] != right["hmtx"][name][0]
            ):
                raise ValueError("charstring is not portable")
            candidate.private = current.private
            candidate.globalSubrs = current.globalSubrs
            choices[0].CharStrings[name] = candidate
            left["hmtx"][name] = right["hmtx"][name]
            if "vmtx" in left:
                left["vmtx"][name] = right["vmtx"][name]
        left.save(dest)


def experiment(root, w, data):
    rows, _, _, targets, overflow, doc = data
    truth = targets[w]
    folder = root / NAME / label(w)
    inputs = root / "family" / label(w)
    idx = np.arange(len(rows))
    a, _, out = cached(root, w, None, idx)
    b, _, bounds = views(root, w, len(rows))
    before = digest(folder / "selection.json")
    choice = assign(root, doc, w)
    if digest(folder / "selection.json") != before:
        raise ValueError("non-reproducible choice")
    font = folder / "preview.otf"
    compose(
        outputs(root, w, None) / "preview.otf", inputs / "preview.otf", choice, font
    )
    values, clipped = paint(font.read_bytes(), idx)
    over = {s: (np.flatnonzero(clipped[s]) + 1).tolist() for s in SIZES}
    files = {}
    for s in SIZES:
        expected = np.where(choice[:, None, None], b[s], a[s])
        if not np.array_equal(values[s], expected):
            raise ValueError(f"unexpected raster change at {s}")
        clip = np.where(choice, np.isin(idx + 1, bounds[s]), np.isin(idx + 1, out[s]))
        if not np.array_equal(clipped[s], clip):
            raise ValueError("clipping changed during assembly")
        path = folder / f"{KEY}-{s}.raw"
        values[s].tofile(path)
        files[path.name] = digest(path)
    verify(font, len(idx), values, expected_overflow=over)
    result = compare(truth, values, over, [r["id"] for r in rows])
    result.update(
        grid=GRID,
        bytes=font.stat().st_size,
        font=digest(font),
        files=files,
        data=digest(root / "family/data.json"),
        policy=before,
        family=label(w),
        adapted=int(choice.sum()),
        lost=loss_audit(truth, values, result),
        spurious=spurious(truth, values),
        reference_overflow={str(s): [i + 1 for i in overflow[w][s]] for s in SIZES},
    )
    orig, name = previous(root, w)
    standard = read(orig / f"{name}.json")
    adapted = read(inputs / f"{METHOD}.json")
    sources = {name: standard, METHOD: adapted, KEY: result}
    selected = np.where(
        choice,
        np.array([q["pass"] for q in adapted["rows"]]),
        np.array([q["pass"] for q in standard["rows"]]),
    )
    if not np.array_equal(selected, np.array([q["pass"] for q in result["rows"]])):
        raise ValueError("paired gains are inconsistent")
    save_json(folder / f"{KEY}.json", result)
    report = assemble(rows, sources, [name, METHOD], KEY)
    report.update(baseline=name, reference_is_synthetic=True)
    save_json(folder / "summary.json", report)
    print(
        w,
        "routed",
        result["adapted"],
        report["paired"][name]["all"]["strict"],
        result["sizes"]["128"]["iou"],
        result["spurious"],
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("weights", nargs="+", type=int, choices=EVAL)
    args = p.parse_args()
    data = open_family(args.root)
    for w in args.weights:
        experiment(args.root, w, data)
