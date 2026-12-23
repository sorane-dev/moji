"""Image-space objectives common to both the training and font audits."""

import json
from pathlib import Path

import numpy as np
from prepare import SIZE, digest
from scipy import ndimage as ndi

NEIGHBORS = np.ones((3, 3), bool)


def load(path, view):
    meta = json.loads((path / "manifest.json").read_text())
    file = path / f"{view}.raw"
    if meta["size"] != SIZE or digest(file) != meta["masks"][view]:
        raise ValueError(f"incorrect input: {file}")
    return np.fromfile(file, np.uint8).reshape(len(meta["rows"]), SIZE, SIZE)


def iou(a, b):
    return float(np.minimum(a, b).sum() / max(1, np.maximum(a, b).sum()))


def components(image):
    mask = image >= 128
    labels, count = ndi.label(mask, NEIGHBORS)
    holes = ndi.label(~np.pad(mask, 1))[1] - 1
    return labels, count, holes


def measure(ref, actual):
    """Compare exact counts and test for disappearance of individual ink islands."""
    if ref.shape != actual.shape or ref.ndim != 2:
        raise ValueError("mismatched raster dimensions")
    labels, n, h = components(ref)
    _, m, k = components(actual)
    missed = set(range(1, n + 1)).difference(np.unique(labels[actual >= 128]))
    return {
        "iou": iou(ref, actual),
        "topology": int((n, h) != (m, k)),
        "lost": int(bool(missed)),
        "components_delta": m - n,
        "holes_delta": k - h,
    }


def summary(rows):
    return {
        "n": len(rows),
        "iou": float(np.mean([r["iou"] for r in rows])),
        "p05": float(np.quantile([r["iou"] for r in rows], 0.05)),
        "topology": sum(r["topology"] for r in rows),
        "lost": sum(r["lost"] for r in rows),
    }


def evaluate(truth, pred):
    return [measure(a, b) for a, b in zip(truth, pred, strict=True)]


def save_json(path, result):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(result, indent=2, allow_nan=False))
    tmp.replace(path)
