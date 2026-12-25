"""Guard a proposed Gothic transfer against the source's character structure.

The original GJ master, the prior Bunsen face and independent transfer
predictions are the only inputs to selection. Paired MJ material is a
separate proxy evaluation with no writes to GJ data.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from metrics import iou
from pan_crisp import METHODS, input_at, tiles
from pan_plan import digest, read, store
from pan_shapes import chunk_write
from pan_style import estimate, sheet


def components(mask, holes):
    ink = mask >= 128
    side = (np.pad(~ink, 1, constant_values=True) if holes else ink).astype(np.uint8)
    _, groups, stats, _ = cv2.connectedComponentsWithStats(side, connectivity=4 if holes else 8)
    if holes:
        # Label 1 is the common exterior after padding.
        groups = np.maximum(groups[1:-1, 1:-1] - 1, 0)
        stats = stats[2:]
    else:
        stats = stats[1:]
    return groups, stats[:, 4]


def structure(a, b):
    for holes in (False, True):
        p, v = components(a, holes)
        q, w = components(b, holes)
        n = len(w) + 1
        if not len(v) and not len(w):
            continue
        if len(v) * len(w) > 16384:
            return "fragmentation"
        common = np.bincount((p * n + q).ravel(), minlength=(len(v) + 1) * n).reshape(len(v) + 1, n)[1:, 1:]
        # Large-enough islands and counters must have a unique mutual
        # partner. A mere equality of cardinalities is insufficient.
        for x, y, xy in ((v, w, common), (w, v, common.T)):
            keep = np.flatnonzero(x >= (19 if holes else 10))
            if not len(keep):
                continue
            if not len(y):
                return "counter" if holes else "island"
            best = xy[keep].argmax(axis=1)
            shared = xy[keep, best]
            if (
                (shared < x[keep] * 0.19).any()
                or (shared < y[best] * 0.17).any()
                or not np.array_equal(xy[:, best].argmax(axis=0), keep)
            ):
                return "counter" if holes else "island"
    return None


def decision(src, prev, new, field):
    if np.any(new[[0, -1]] > 16) or np.any(new[:, [0, -1]] > 16):
        return "edge", None
    ratio = float(new.sum() / src.sum())
    if not 1.015 <= ratio <= 1.88:
        return "weight", None
    before = iou(prev, src)
    after = iou(new, src)
    if after < 0.535 or after < before + 0.026:
        return "placement", None
    support = iou(new, field)
    if support < 0.738 or support < iou(prev, field) + 0.06:
        return "confidence", None
    reject = structure(src, new)
    if reject:
        return reject, None
    return None, dict(before=before, after=after, ratio=ratio, support=support)


def choose(table, method):
    fitted, ok, fail = tiles(table, method)
    flags = Counter(fail)
    chosen = []
    metrics = {}
    proposed = table["release"].copy()
    for i in ok:
        if "margin" in table and int(table["margin"][i]) & 1:
            flags["clipped"] += 1
            continue
        issue, info = decision(table["original"][i], table["release"][i], fitted[i], table["quad"][i])
        if issue:
            flags[issue] += 1
        else:
            chosen.append(i)
            metrics[i] = info
            proposed[i] = fitted[i]
    if len(chosen) + sum(flags.values()) != len(proposed):
        raise ValueError("unaccounted candidate")
    return proposed, chosen, metrics, flags


def evaluate(root, part, names):
    folder = root / "pan/style" / part
    path = folder / "tiles.npz" if part != "GJ" else root / "pan/Gothic/GJ/transfer/00000.npz"
    with np.load(path, allow_pickle=False) as z:
        data = dict(z)
    show = {k: data[k] for k in ("original", "release", "target") if k in data}
    union = set()
    log = {}
    for name in names:
        proposed, idx, stats, flags = choose(data, name)
        show[name] = proposed
        union.update(idx)
        result = dict(selected=len(idx), all=len(proposed), rejected=dict(flags))
        if "target" in data:
            ref = data["target"]
            before = estimate(data["release"], ref, data["original"])
            after = estimate(proposed, ref, data["original"])
            result.update(before=before, after=after)
        print(
            part,
            name,
            len(idx),
            dict(flags),
            {k: round(result["after"][k], 5) for k in ("iou", "lost", "changed") if "after" in result},
            flush=True,
        )
        log[name] = result
    ids = sorted(union)[:11]
    if ids:
        sheet(folder / "safe.png", {k: v[ids] for k, v in show.items()}, len(ids))
    store(folder / "safe.json", log)


def gather(root, method):
    from pan_crisp import trace

    folder = root / "pan/Gothic/GJ"
    src = folder / "transfer"
    inputs = read(src / "index.json")
    if digest(src / "meta.json") != inputs["inputs"] or inputs["seen"] != 9420:
        raise ValueError("incomplete transfer")
    target = folder / "style-camera"
    target.mkdir(exist_ok=True, parents=True)
    meta = dict(
        source=digest(src / "index.json"),
        method=method,
        params=list(METHODS[method]),
        policy=digest(Path(__file__)),
        fitter=digest(Path(__file__).with_name("pan_crisp.py")),
    )
    chosen = []
    count = Counter()
    start = monotonic()
    for name, sha in inputs["files"].items():
        if digest(src / name) != sha:
            raise ValueError("input masks have changed")
        with np.load(src / name, allow_pickle=False) as z:
            data = dict(z)
        _, idx, metrics, flags = choose(data, method)
        rows = []
        for i in idx:
            gid = int(data["gids"][i])
            rows.append(dict(gid=gid, kind="transfer", loops=trace(input_at(data, i), method)))
            chosen.append(dict(gid=gid, **metrics[i]))
        count.update(flags)
        if rows:
            chunk_write(target / (name[:5] + ".json.gz"), meta, rows)
        print("GJ", name, len(chosen), round(monotonic() - start, 2), flush=True)
    if len(chosen) + sum(count.values()) != 9420 or not chosen:
        raise ValueError("lost choices")
    store(target / "selection.json", dict(config=meta, rejected=dict(count), selected=chosen))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("part", choices=["GJ", "validation", "test", "live"])
    parser.add_argument("methods", nargs="+", choices=METHODS)
    a = parser.parse_args()
    cv2.setNumThreads(1)
    if a.part == "live":
        (name,) = a.methods
        gather(a.root, name)
    else:
        evaluate(a.root, a.part, a.methods)
