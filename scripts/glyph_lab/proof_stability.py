"""Check that the delivered CFF rasterizes at every integer size 16–2048.

This independent screen only detects raster failures. There is no reference
outline and no claim about visual fidelity above the observed scales.
"""

import argparse
from pathlib import Path

import freetype as ft
from comparison import read
from metrics import save_json
from prepare import digest
from press_study import SIZES, sweep
from proof import EXPERIMENTS, experiment_path


def run(root, label):
    directory = root / f"proof-{label}"
    doc = read(directory / "manifest.json")
    otf = directory / "gj-local-preview.otf"
    if (
        doc["selection"] != digest(experiment_path(root, label))
        or doc["font"] != digest(otf)
        or doc["glyphs"] != 2709
        or doc["method"] != label
    ):
        raise ValueError("unexpected proof or mapping")
    dest = root / "stability" / label
    failures = sweep(str(otf), doc["glyphs"], dest, doc["font"])
    result = {
        "glyphs": doc["glyphs"],
        "first": min(SIZES),
        "last": max(SIZES),
        "step": 1,
        "library": list(ft.version()),
        "font": doc["font"],
        "count": len(SIZES) * doc["glyphs"],
        "failures": failures,
    }
    save_json(directory / "display.json", result)
    print(label, "final", result["count"], "failures", len(failures), flush=True)
    if failures:
        raise ValueError("display defects in static proof")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("labels", nargs="+", choices=EXPERIMENTS)
    a = p.parse_args()
    for label in a.labels:
        run(a.root, label)
