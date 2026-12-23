"""Prepare real GJ training pairs with known single-stroke omissions.

Every split follows the previously frozen groups. The guide is an external
ACGJM raster registered to the observed candidate (never to the answer).
Original catalogue entries are also present as identity controls.
"""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from prepare import digest
from scipy import ndimage as ndi

SEED = 3342026
GUIDES = ("ref", "warped")
FIELDS = ("edited", "target", "ref", "warped", "emphasis")
COPIES = 2
BLOCK = 128


def samples(doc, fold):
    train, val, test = indices(doc, fold)
    anchors = np.unique(train[:, 1])
    if set(anchors) & (set(val) | set(test)) or np.any(train[:, 0] <= 0):
        raise ValueError("leaked omission controls")
    # Keep validation-identity and test-identity variants entirely out of train.
    negative = np.column_stack((np.full(len(anchors), -1), anchors))
    cases = np.concatenate([train] + [negative] * COPIES)
    return np.random.default_rng(SEED + fold).permutation(cases)


def fetch(data, masks, ids):
    variation, idx = ids.T
    omit = variation > 0
    reference = data["edited"][idx]
    altered = reference.copy()
    registered = data["warped"][idx].copy()
    a = idx[omit]
    if len(a):
        altered[omit] = masks["changed"][variation[omit], a]
        registered[omit] = masks["aligned"][variation[omit], a]
    influence = ndi.maximum_filter(
        np.abs(altered.astype(np.int16) - reference).astype(np.uint8), size=(1, 3, 3)
    )
    return {
        "edited": altered,
        "target": reference,
        "ref": data["ref"][idx],
        "warped": registered,
        "emphasis": influence,
    }


def signature(root, doc, fold):
    cases = samples(doc, fold)
    return {
        "data": digest(root / "omission/data.json"),
        "seed": SEED + fold,
        "fold": fold,
        "rows": len(cases),
        "identities": int((cases[:, 0] < 0).sum()),
        "unique": len(np.unique(cases[:, 1])),
        "order": cases.tolist(),
    }


def folder(root, fold):
    return root / "infill" / f"fold-{fold}"


def setup(root, folds):
    _, data, masks, doc = open_data(root)
    for fold in folds:
        dest = folder(root, fold)
        dest.mkdir(exist_ok=False, parents=True)
        cases = samples(doc, fold)
        files = {k: dest / f"{k}.raw" for k in FIELDS}
        arrays = {
            k: np.memmap(path, np.uint8, "w+", shape=(len(cases), 128, 128))
            for k, path in files.items()
        }
        for j in range(0, len(cases), BLOCK):
            sl = slice(j, j + BLOCK)
            block = fetch(data, masks, cases[sl])
            for k, y in block.items():
                arrays[k][sl] = y
        for y in arrays.values():
            y.flush()
        meta = signature(root, doc, fold)
        save_json(
            dest / "data.json",
            {"config": meta, "files": {k: digest(path) for k, path in files.items()}},
        )
        print(fold, meta["unique"], meta["rows"], meta["identities"], flush=True)


def verify(root, fold, doc=None):
    if doc is None:
        doc = read(root / "omission/data.json")
    dest = folder(root, fold)
    state = read(dest / "data.json")
    if signature(root, doc, fold) != state["config"]:
        raise ValueError("changed sampling plan")
    if set(state["files"]) != set(FIELDS) or any(
        digest(dest / f"{k}.raw") != v for k, v in state["files"].items()
    ):
        raise ValueError("corrupt stroke inpainting input")
    return state["config"]["rows"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.verify:
        _, _, _, doc = open_data(a.root)
        for j in a.folds:
            print("verified", j, verify(a.root, j, doc), flush=True)
    else:
        setup(a.root, a.folds)
