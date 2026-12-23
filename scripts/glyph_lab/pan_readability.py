"""Compare complete Mincho GJ faces against the administrative font.

Evaluate the compiled static or variable font at its real pixel sizes.
Counter counts use a fixed threshold and are diagnostics, never a reading score.
No raster data or per-character annotations are written.
"""

import argparse
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from pan_open_check import soft
from pan_package import guard
from pan_plan import FILES, digest, reach, store
from pan_trace import mask


def holes(sample):
    white = np.pad(sample < 128, 1, constant_values=True).astype("uint8")
    return cv2.connectedComponents(white, connectivity=4)[0] - 2


def measure(reference, previous, proposed, out, index=1, weights=()):
    guard(digest(reference) == FILES["gj"][1], "wrong GJ reference")
    with TTFont(reference, lazy=True) as font:
        mapping = reach(font)
    ids = sorted(set(mapping.values()) - {1})
    guard(ids == list(range(2, 9422)), "incorrect GJ coverage")
    for file, part in [(previous, 1), (proposed, index)]:
        with TTFont(file, fontNumber=part, lazy=True) as font:
            guard(font["maxp"].numGlyphs == 9422 and reach(font) == mapping, "GJ cmap changed")
    faces = [ft.Face(str(reference)), ft.Face(str(previous), index=1), ft.Face(str(proposed), index=index)]
    for w in weights:
        face = ft.Face(str(proposed), index=index)
        face.set_var_design_coords([w])
        faces.append(face)
    labels = ["reference", "previous", "proposed"] + [str(w) for w in weights]
    table = {}
    for size in (16, 24, 32, 48, 128):
        counts = []
        scores = []
        for i in ids:
            samples = [mask(f, i, size) for f in faces]
            counts.append([holes(p[0]) for p in samples])
            scores.append([soft(p, samples[0]) for p in samples])
        x = np.asarray(counts)
        y = np.asarray(scores)
        table[size] = {}
        for j, name in enumerate(labels):
            table[size][name] = {
                "counters": int(x[:, j].sum()),
                "zero": int((x[:, j] == 0).sum()),
                "mismatch": int((x[:, j] != x[:, 0]).sum()),
                "iou": float(y[:, j].mean()),
                "closer": int((y[:, j] > y[:, 1] + 1e-6).sum()),
                "farther": int((y[:, j] < y[:, 1] - 1e-6).sum()),
            }
        print(
            size,
            {k: (v["counters"], v["mismatch"], round(v["iou"], 4)) for k, v in table[size].items()},
            flush=True,
        )
    store(
        out,
        {
            "count": len(ids),
            "hashes": {
                k: digest(f) for k, f in zip(labels[:3], [reference, previous, proposed], strict=True)
            },
            "method": "FreeType unhinted, grayscale IoU, 4-connected white at alpha <128",
            "sizes": table,
        },
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for name in ("reference", "previous", "proposed", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--weights", type=int, nargs="*", default=[])
    measure(**vars(ap.parse_args()))
