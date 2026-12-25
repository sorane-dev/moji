"""Learn an editable repair from a local *image* suggestion.

The decoder never sees the original stroke or its location at inference.
Training examples come from the same three folds used for the ink detector.
The fourth fold is used for validation only. The fifth is left out entirely.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_audit import reference
from infill_study import ARMS
from ink_audit import PRIMARY, cache_path, cache_read
from ink_locator import infer, load, params
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from prepare import digest
from torch.nn import functional as F

SIDE = 48
GRID = 128
KINDS = (1, 2, 3, 6, 7)
POINTS = (2, 3, 3, 4, 4)
WINDOW = 128
FORMAT = 1


def parse(pen):
    parts = pen.split(":")
    if len(parts) < 7 or int(parts[0]) % 100 not in KINDS:
        return None
    kind = int(parts[0]) % 100
    count = POINTS[KINDS.index(kind)]
    if len(parts) != 3 + 2 * count:
        return None
    coords = np.asarray(parts[3:], np.float32).reshape(-1, 2)
    if not np.isfinite(coords).all() or (coords < -5).any() or (coords > 205).any():
        return None
    # The first and last slots are endpoints regardless of stroke class.
    a, b = coords[0], coords[-1]
    middle1 = coords[1] if count > 2 else (2 * a + b) / 3
    middle2 = coords[-2] if count > 2 else (a + 2 * b) / 3
    points = np.stack((a, middle1, middle2, b))
    orient = 1 if kind == 1 and a[1] == b[1] else 2 if kind == 1 and a[0] == b[0] else 0
    return (tuple(map(int, parts[:3])) + (orient,)), points


def localize(delta):
    """Estimate scale and origin in pixel-edge coordinates from added ink alone."""
    if delta.ndim != 3 or delta.dtype != np.uint8 or delta.shape[1:] != (GRID, GRID):
        raise ValueError("bad residual grid")
    a = delta.astype(np.float32) / 255
    # Trim isolated weak activations. Keep a continuous, confidence-weighted crop.
    peak = a.max((1, 2), keepdims=True)
    mass = np.square(np.maximum(0, a - peak * 0.16))
    area = mass.sum((1, 2))
    bounds = []
    for k in (1, 2):
        cdf = mass.sum(k).cumsum(1)
        low = (cdf <= area[:, None] * 0.0125).sum(1).astype(np.float32)
        high = (cdf <= area[:, None] * 0.9875).sum(1).astype(np.float32) + 1
        bounds.append((low, high))
    low, high = (np.stack(p, 1) for p in zip(*bounds, strict=True))
    center = (low + high) * 0.5
    width = (1.25 * (high - low).max(1) + 16).clip(28, 176)
    center[area == 0] = GRID / 2
    width[area == 0] = GRID
    return np.column_stack((center, width, peak[:, 0, 0], area))


def crop(planes, boxes):
    if planes.shape != (len(boxes), 4, GRID, GRID) or planes.dtype != np.uint8:
        raise ValueError("unaligned crop inputs")
    pos = torch.from_numpy(boxes[:, :2].copy())
    extent = torch.from_numpy(boxes[:, 2])
    t = (torch.arange(SIDE) + 0.5) / SIDE - 0.5
    grid = torch.stack(torch.meshgrid(t, t, indexing="xy"), -1)
    centers = pos[:, None, None, :] + extent[:, None, None, None] * grid
    sample = F.grid_sample(
        torch.from_numpy(planes).float(),
        centers * (2 / GRID) - 1,
        mode="bilinear",
        padding_mode="zeros",
        align_corners=False,
    )
    return sample.round().clamp(0, 255).byte().numpy()


def view(images, estimate):
    if (
        any(t.shape != estimate.shape or t.dtype != np.uint8 for t in images)
        or (estimate < images[0]).any()
    ):
        raise ValueError("non-additive predictor")
    delta = estimate - images[0]
    boxes = localize(delta)
    tiles = crop(np.stack([*images, delta], 1), boxes)
    return tiles, boxes


def folder(root, fold):
    return root / f"pen/{fold}"


def signature(root, fold):
    return {
        "base": digest(root / "omission/data.json"),
        "challenge": digest(root / "fault/omissions/dataset.json"),
        "model": digest(params(root, fold)),
        "inference": digest(cache_path(root, fold).with_suffix(".json")),
        "version": FORMAT,
        "side": SIDE,
        "fold": fold,
        "arms": list(ARMS),
    }


def training(root, fold, info):
    rows, data, masks, doc = info
    net, _ = load(root, fold)
    cat, _ = reference(root)
    programs = [cat[r["id"]]["kage"].split("$") for r in rows]
    ids = np.asarray(doc["indices"])
    train, val, _ = indices(doc, fold)
    examples = []
    for ids_set in (train, np.column_stack((np.zeros(len(val), int), val))):
        keep = []
        for v, i in ids_set:
            p = parse(programs[i][ids[v, i]])
            if p is not None:
                keep.append((int(v), int(i), p[0], p[1]))
        examples.append(keep)
    known = sorted({tag for v, i, tag, y in examples[0]})
    if not known:
        raise ValueError("no trainable strokes")
    result = {}
    for part, records in zip(("fit", "validation"), examples, strict=True):
        samples = np.asarray([(v, i) for v, i, _, _ in records])
        y = np.stack([y for v, i, tag, y in records])
        z = np.asarray(
            [known.index(tag) if tag in known else -1 for v, i, tag, y in records],
            np.int32,
        )
        result[f"{part}_ids"] = samples
        result[f"{part}_label"] = z
        result[f"{part}_points"] = y
        images = []
        windows = []
        # Both a faithful and a noisy cue are available during training.
        # Only the predicted cue is admitted in validation and on new glyphs.
        oracle = []
        regions = []
        for lo in range(0, len(records), WINDOW):
            v, i = samples[lo : lo + WINDOW].T
            seen = masks["changed"][v, i]
            args = (seen, data["ref"][i], masks["aligned"][v, i])
            estimate = infer(net, args)[1]
            a, b = view(args, estimate)
            images.append(a)
            windows.append(b)
            if part == "fit":
                c, d = view(args, np.maximum(data["edited"][i], seen))
                oracle.append(c)
                regions.append(d)
        result[part + "_images"] = np.concatenate(images)
        result[part + "_boxes"] = np.concatenate(windows)
        if part == "fit":
            result["teacher_images"] = np.concatenate(oracle)
            result["teacher_boxes"] = np.concatenate(regions)
        print(fold, part, len(samples), len(known), np.sum(z < 0), flush=True)
    return known, result


def prepare(root, fold):
    start = monotonic()
    sig = signature(root, fold)
    dest = folder(root, fold)
    dest.mkdir(exist_ok=True, parents=True)
    if (dest / "data.json").exists():
        raise FileExistsError(dest)
    info = open_data(root)
    labels, arrays = training(root, fold, info)
    path = dest / "fit.npz"
    np.savez_compressed(path, **arrays)
    save_json(
        dest / "data.json", {"config": sig, "labels": labels, "arrays": digest(path)}
    )
    print(fold, "ready", round(monotonic() - start, 1), flush=True)


def read_fit(root, fold):
    dest = folder(root, fold)
    meta = read(dest / "data.json")
    path = dest / "fit.npz"
    if meta["arrays"] != digest(path) or meta["config"] != signature(root, fold):
        raise ValueError("stale pen training data")
    with np.load(path, allow_pickle=False) as x:
        return np.asarray(meta["labels"]), {k: x[k] for k in x.files}


def held_out(root, fold, inputs, doc):
    test, scores, inks, plan = cache_read(root, doc, fold)
    k = len(ARMS) * len(test)
    tiles = []
    boxes = []
    for j, a in enumerate(ARMS):
        estimate = inks[plan["proposal"]][-k:][j * len(test) : (j + 1) * len(test)]
        for lo in range(0, len(test), WINDOW):
            sl = slice(lo, lo + WINDOW)
            xs = tuple(x[test[sl]] for x in inputs[a])
            block, windows = view(xs, estimate[sl])
            tiles.append(block)
            boxes.append(windows)
    return test, np.concatenate(tiles), np.concatenate(boxes), scores[PRIMARY][-k:]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    args = p.parse_args()
    torch.set_num_threads(1)
    for fold in args.folds:
        prepare(args.root, fold)
