"""Measure rendered contour placement and long horizontal/vertical edges.

The straight-edge fraction is descriptive. The reference fraction varies by
family, and diagonal strokes and legitimate taper are not errors.
"""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from detail_eval import reference
from metrics import save_json
from scipy import ndimage as ndi


def straight(ink, minimum=10):
    """Fraction of pixel-edge length in uninterrupted runs of either polarity."""
    if minimum < 1 or ink.ndim != 2:
        raise ValueError("expected a 2D mask and a positive minimum run length")
    lengths = []
    for plane in (ink, ink.T):
        # A horizontal contour segment separates adjacent rows.
        d = np.diff(np.pad(plane.astype(np.int8), ((1, 1), (0, 0))), axis=0)
        for sign in (-1, 1):
            flags = np.pad(d == sign, ((0, 0), (1, 1))).ravel()
            ticks = np.flatnonzero(flags[1:] != flags[:-1])
            lengths.append(ticks[1::2] - ticks[::2])
    spans = np.concatenate(lengths)
    return float(spans[spans >= minimum].sum() / max(1, spans.sum()))


def surface(mask):
    return mask & ~ndi.binary_erosion(mask)


def stats(truth, candidate):
    a, b = truth >= 128, candidate >= 128
    if a.shape != b.shape or not a.any() or not b.any():
        raise ValueError("expected two nonempty masks at the same scale")
    x, y = surface(a), surface(b)
    distances = np.concatenate(
        [ndi.distance_transform_edt(~x)[y], ndi.distance_transform_edt(~y)[x]]
    )
    straight_ref, straight_out = straight(a), straight(b)
    return {
        "mean_px": float(distances.mean()),
        "p95_px": float(np.quantile(distances, 0.95)),
        "within_one": float(np.mean(distances <= 1.0)),
        "reference_straight": straight_ref,
        "output_straight": straight_out,
        "straight_abs": abs(straight_ref - straight_out),
        "ink_relative": float(candidate.sum() / truth.sum() - 1.0),
    }


def compare(root, part, label, methods):
    folder = root / label / part
    if not methods:
        summary = read(folder / "summary.json")
        methods = list(summary["methods"])
    ids, targets, _ = reference(root, part, [256])
    out = {}
    for name in dict.fromkeys(methods):
        item = read(folder / (name + ".json"))
        if [r["id"] for r in item["rows"]] != ids:
            raise ValueError("wrong evaluation order")
        output = np.memmap(
            folder / f"{name}-256.raw", np.uint8, "r", shape=(len(ids), 256, 256)
        )
        rows = [stats(y, x) for y, x in zip(targets[256], output, strict=True)]
        mean = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}
        out[name] = mean
        print(part, name, {k: round(v, 4) for k, v in mean.items()}, flush=True)
    save_json(
        folder / "geometry.json",
        {"size": 256, "minimum_length": 10, "n": len(ids), "means": out},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "test", "gj"])
    p.add_argument("methods", nargs="*")
    p.add_argument("--label", default="style", choices=["style", "external"])
    a = p.parse_args()
    compare(a.root, a.part, a.label, a.methods)
