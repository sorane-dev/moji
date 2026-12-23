"""Counterfactual training controls in the GJ domain.

No claim that the originals are correct. The only supervised event is deleting
one stroke from the supplied candidate. All edits of a character stay with its
reference, and near neighbours are grouped before any validation takes place.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from damage_data import dataset, length, register, storage
from fault_audit import omit, reference
from fault_net import AREA, labels
from identity import pool, similarity
from metrics import iou, save_json
from outline import compile_otf
from prepare import CATALOG, digest
from scipy.cluster.hierarchy import DisjointSet
from scipy.spatial.distance import cdist

FOLDS = 5
SEED = 824397
COPIES = 8
NEAR = 0.90
BLOCK = 96


def edges(raw, near=NEAR):
    """Enumerate *all* pairs over the threshold, using an exact upper bound."""
    if not (raw.ndim == 3 and raw.dtype == np.uint8 and 0 < near <= 1):
        raise ValueError("invalid grouping inputs")
    v = pool(raw, 8).astype(float)
    n = len(v)
    mass = v.sum(1)
    for start in range(0, n, BLOCK):
        q = v[start : start + BLOCK]
        dist = cdist(q, v[start:], metric="cityblock")
        upper = similarity(mass[start : start + len(q), None] + mass[start:], dist)
        for i, j in zip(*np.nonzero(np.triu(upper >= near, 1)), strict=True):
            a, b = int(i + start), int(j + start)
            if iou(raw[a], raw[b]) >= near:
                yield a, b


def partition(planes, cursive):
    """Group aliases on both sides, then balance the two strata."""
    n = len(cursive)
    unions = DisjointSet(range(n))
    for raw in planes:
        if len(raw) != n:
            raise ValueError("nonparallel images")
        for a, b in edges(raw):
            unions.merge(a, b)
    groups = sorted((sorted(g) for g in unions.subsets()), key=min)
    rng = np.random.default_rng(SEED)
    rng.shuffle(groups)
    parts = np.full(n, -1, dtype=int)
    counts = np.zeros((2, FOLDS), int)
    for g in sorted(groups, key=len, reverse=True):
        z = np.bincount(np.asarray(cursive, dtype=int)[g], minlength=2)
        k = int(np.argmin(z @ counts))
        counts[:, k] += z
        parts[g] = k
    if np.any(parts < 0) or np.any(counts.sum(axis=0) == 0):
        raise ValueError("incomplete cross-validation")
    return parts, groups


def samples(program, rng):
    """A held-back control and varied shorter or uniformly chosen strokes."""
    strokes = program.split("$")
    _, first = omit(program, rng)
    if first is None:
        raise ValueError("no single-stroke perturbation")
    indices = [first]
    possible = [i for i, s in enumerate(strokes) if s.split(":")[0] not in ("0", "99")]
    available = []
    while len(indices) < COPIES:
        if not available:
            available = sorted(
                (i for i in possible if i != first), key=lambda i: length(strokes[i])
            )
            if not available:
                raise ValueError("insufficient editable strokes")
            available = [i for i in available if i not in indices] or available
        k = int((rng.random() ** (2.5 if len(indices) % 3 else 1.0)) * len(available))
        indices.append(available.pop(k))
    return indices


def remove(program, k):
    strokes = program.split("$")
    if not 0 <= k < len(strokes) or strokes[k].split(":")[0] in ("0", "99"):
        raise ValueError("invalid omission request")
    return "$".join(strokes[:k] + strokes[k + 1 :])


def stamp(root):
    return {
        "catalogue": digest(CATALOG),
        "base": digest(storage(root, "gj") / "dataset.json"),
        "seed": SEED,
        "copies": COPIES,
        "near": NEAR,
        "folds": FOLDS,
    }


def prepare(root, workers):
    import cv2 as cv

    cv.setNumThreads(1)
    start = monotonic()
    rows, data, original = dataset(root, "gj")
    if original["cv"] != cv.__version__:
        raise ValueError("registration changed")
    programs, dependencies = reference(root)
    source = [programs[row["id"]]["kage"] for row in rows]
    n = len(rows)
    path = root / "omission"
    path.mkdir(exist_ok=True)
    if (path / "data.json").exists():
        raise FileExistsError(path)
    folds, groups = partition(
        (data["ref"], data["edited"]), [r["cursive"] for r in rows]
    )
    masks = {
        k: np.memmap(path / f"{k}.raw", np.uint8, "w+", shape=(COPIES, n, 128, 128))
        for k in ("changed", "aligned")
    }
    random = np.random.default_rng(SEED + 1)
    choices = np.array([samples(a, random) for a in source]).T
    usable = np.zeros((COPIES, n), bool)
    valid = np.ones(n, bool)

    def block(first):
        step, index = first
        sl = slice(index, min(index + BLOCK, n))
        ref = data["ref"][sl]
        batch = {
            "glyphs": source[sl]
            if step < 0
            else [
                remove(p, k) for p, k in zip(source[sl], choices[step, sl], strict=True)
            ],
            "weight": 400,
            "dependencies": dependencies,
        }
        tiles, _, over = compile_otf(batch, (128,))
        clipped = np.zeros(len(ref), bool)
        for g in over[128]:
            clipped[g - 1] = True
        if step < 0:
            if not np.array_equal(data["edited"][sl], tiles[128]):
                raise ValueError("KAGE print differs from base")
            return step, sl, ~clipped
        masks["changed"][step, sl] = tiles[128]
        masks["aligned"][step, sl] = register(tiles[128], ref)
        visible = labels(data["edited"][sl], tiles[128]).sum((1, 2, 3)) >= AREA
        return step, sl, visible & ~clipped

    print(
        "groups",
        len(groups),
        "max",
        max(map(len, groups)),
        "folds",
        np.bincount(folds),
        flush=True,
    )
    requests = [(s, i) for s in range(-1, COPIES) for i in range(0, n, BLOCK)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for step, sl, v in pool.map(block, requests):
            if step < 0:
                valid[sl] = v
            else:
                usable[step, sl] = v & valid[sl]
            if sl.stop == n:
                print(
                    "pass",
                    step,
                    int(valid.sum() if step < 0 else usable[step].sum()),
                    round(monotonic() - start, 1),
                    flush=True,
                )
    for v in masks.values():
        v.flush()
    save_json(
        path / "data.json",
        {
            "source": stamp(root),
            "fold": folds.tolist(),
            "merged": [g for g in groups if len(g) > 1],
            "eligible": usable.tolist(),
            "valid": valid.tolist(),
            "indices": choices.tolist(),
            "files": {k: digest(Path(v.filename)) for k, v in masks.items()},
        },
    )


def open_data(root):
    path = root / "omission"
    doc = read(path / "data.json")
    if doc["source"] != stamp(root):
        raise ValueError("changed cross-fitting data")
    rows, data, _ = dataset(root, "gj")
    masks = {}
    for k, expected in doc["files"].items():
        f = path / f"{k}.raw"
        if digest(f) != expected:
            raise ValueError("damaged omission controls")
        masks[k] = np.memmap(f, np.uint8, "r", shape=(COPIES, len(rows), 128, 128))
    return rows, data, masks, doc


def indices(doc, fold):
    if not 0 <= fold < FOLDS:
        raise ValueError("invalid fold")
    assignment = np.asarray(doc["fold"])
    valid = np.asarray(doc["valid"])
    usable = np.asarray(doc["eligible"])
    if not np.isin(assignment, range(FOLDS)).all() or any(
        len(set(assignment[g])) != 1 for g in doc["merged"]
    ):
        raise ValueError("invalid group assignment")
    train = (assignment != fold) & (assignment != (fold + 1) % FOLDS) & valid
    study = (assignment == (fold + 1) % FOLDS) & valid
    eligible = usable & train[None, :]
    eligible[0] = False
    return (
        np.column_stack(np.nonzero(eligible)),
        np.flatnonzero(study),
        np.flatnonzero(assignment == fold),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    a = parser.parse_args()
    prepare(a.root, a.workers)
