"""Pair precomputed proposal features with training or evaluation scores."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from pieces_data import Pieces, STYLES
from proof_errors import scores, grid, ISSUES, validate
from proof_features import expected, measure
from sources import ROOT, hash_of
from type_proposals import folder, stored


def target(truth, rows):
    items = []
    by = []
    for im, row in zip(truth, rows, strict=True):
        tag = []
        for candidate in row["candidates"]:
            s = scores(candidate["ink"], im)
            points = s["sites"]
            item = dict(
                error=bool(points),
                iou=s["iou"],
                count=len(points),
                ink_pp=s["black_pp"],
                tags=[any(label == k for label, x, y in points) for k in ISSUES],
                bad_cells=grid(points),
            )
            items.append(item)
            tag.append(points)
        by.append(tag)
    return {k: np.asarray([entry[k] for entry in items]) for k in items[0]}, by


def features(records, style, unit):
    blocks = [measure(row, style, unit) for row in records]
    return {k: np.concatenate([b[k] for b in blocks]) for k in ("x", "tiles", "observed")} | dict(
        expected=np.stack([b["expected"] for b in blocks]),
        names=blocks[0]["names"],
        bands=blocks[0]["bands"],
    )


def design(root, split, k, only=False):
    t = monotonic()
    queries = expected(root)
    source = Pieces(root)
    path = folder(root, split, STYLES[k])
    data = []
    sites = []
    for selections, records in stored(path):
        # Do not look up even the characters until all candidate
        # measurements have been made, including the per-cell maps.
        f = features(records, k, queries)
        observed = np.stack([source.get(k, c)[..., 0] for c, q in selections])
        labels, points = target(observed, records)
        if len(sites) < 12:
            for truth, row in zip(observed, records, strict=True):
                cells = [v["ink"] for v in row["candidates"]]
                validate(cells, [truth] * len(cells))
        t0 = dict(
            char=np.array([c for c, q in selections]),
            ids=np.array([q for c, q in selections]),
            mode=np.array([c["mode"] for row in records for c in row["candidates"]]),
            picks=np.array([c["picks"] for row in records for c in row["candidates"]]),
            counts=np.array([len(row["candidates"]) for row in records]),
        )
        data.append(t0 | labels | f)
        sites.extend(points)
        if len(sites) % 96 == 0:
            print(split, STYLES[k], len(sites), round(monotonic() - t, 2), flush=True)
        if only:
            break
    out = {k: np.concatenate([b[k] for b in data]) for k in data[0] if k not in ("names", "bands")}
    out.update(
        names=f["names"],
        bands=f["bands"],
        signature=json.dumps(queries.signature),
        origin=hash_of(path / "index.json"),
    )
    name = "pilot" if only else "study"
    np.savez_compressed(path / (name + ".npz"), **out)
    (path / (name + "-sites.json")).write_text(json.dumps(sites, separators=(",", ":")) + "\n")
    print(
        path, len(sites), out["x"].shape, out["error"].mean(), round(monotonic() - t, 2), flush=True
    )


def load(root, split):
    rows = []
    for name in STYLES:
        path = folder(root, split, name)
        with np.load(path / "study.npz") as z:
            assert z["origin"].item() == hash_of(path / "index.json")
            rows.append(dict(z))
    a, b = rows
    for key in ("names", "bands", "char", "ids", "signature"):
        if not np.array_equal(a[key], b[key]):
            raise ValueError("校正データの版が一致しません")
    single = ("names", "bands", "signature")
    full = {
        key: np.concatenate([a[key], b[key]]) if key not in single else a[key]
        for key in a
        if key != "origin"
    }
    full["style"] = np.repeat(np.arange(2), len(a["char"]))
    full["begin"] = np.cumsum(full["counts"]) - full["counts"]
    full["base"] = np.repeat(np.arange(len(full["char"])), full["counts"])
    return full


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--styles", choices=STYLES, default=STYLES, nargs="+")
    p.add_argument("--split", nargs="+", default=["val"], choices=["val", "test", "gallery"])
    p.add_argument("--pilot", action="store_true")
    a = p.parse_args()
    for split in a.split:
        for s in a.styles:
            design(a.root, split, STYLES.index(s), a.pilot)
