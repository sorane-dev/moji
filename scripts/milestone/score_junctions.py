"""Independently verify vector repairs; never select on the held-out Noto mask."""

import csv
import json
import sys
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np
from junctions import detect, tile
from mixed import reduced, soft
from score import topology


def contact(hit):
    def point(y):
        return (hit["cross"], y) if hit["horizontal"] else (y, hit["cross"])

    return point(hit["stem"]), point(hit["bar"])


def connected(ink, h):
    view = ink.T if h["horizontal"] else ink
    a, b = sorted((h["bar"], h["stem"]))
    x = h["cross"]
    return bool((view[a : b + 1, x - 1 : x + 2] >= 128).all())


def check_merges(old, new, hits):
    # A count alone misses a simultaneous split and an unrelated merge.
    count, a = cv2.connectedComponents((old >= 128).astype(np.uint8), connectivity=8)
    size, b = cv2.connectedComponents((new >= 128).astype(np.uint8), connectivity=8)
    groups = np.arange(count)
    for hit in hits:
        p, q = contact(hit)
        i, j = a[p], a[q]
        if not i or not j or i == j or not b[p] or b[p] != b[q]:
            return False
        groups[groups == groups[i]] = groups[j]
    # Every previous island must still exist, and may only share its new
    # component with the exact islands linked by a recorded repair.
    overlap = (a > 0) & (b > 0)
    pairs = np.flatnonzero(
        np.bincount(a[overlap] * size + b[overlap], minlength=count * size)
    )
    left, right = pairs // size, pairs % size
    return (
        len(pairs) == count - 1
        and np.array_equal(left, np.arange(1, count))
        and len(set(right)) == size - 1
        and np.array_equal(
            np.equal.outer(groups[1:], groups[1:]), np.equal.outer(right, right)
        )
    )


def score_one(case, meta, primary, standard, noto, old, new):
    hits = case["hits"]
    edits = [hits[e["hit"]] for e in meta["edits"]]
    ink = primary >= 128
    delta = (old >= 128) ^ (new >= 128)
    changed = int(delta.sum())
    within = np.zeros_like(delta)
    for h in edits:
        (y, x), (v, u) = contact(h)
        within[
            max(0, min(y, v) - 15) : max(y, v) + 16,
            max(0, min(x, u) - 15) : max(x, u) + 16,
        ] = True
    # Ignore small changes of antialias coverage, but never a moved outline
    # elsewhere. The binary check alone misses greyscale movement.
    far = cv2.absdiff(old, new)
    far[within] = 0

    def counters(a):
        labels = cv2.connectedComponentsWithStats(
            (a < 128).astype(np.uint8), connectivity=4
        )[2][1:]
        x, y, w, h, area = labels.T
        return int(
            ((area >= 4) & (x > 0) & (y > 0) & (x + w < 256) & (y + h < 256)).sum()
        )

    def score(target):
        on = new >= 128
        return int((on & target).sum()) / max(1, int((on | target).sum()))

    cc, holes = topology(primary)
    count, white = topology(new)
    out = {
        "index": case["index"],
        "edits": len(edits),
        "changed_px": changed,
        "outside_peak": int(far.max()),
        "counters_delta": counters(new) - counters(old),
        "outside": int((delta & ~within).sum()),
        "merges": int(check_merges(old, new, edits)),
        "unjoined": sum(not connected(new, h) for h in hits),
        "remaining": len(detect(primary, standard, new)),
        "proposal_ipa": score(ink),
        "proposal_noto": score(noto >= 128) if noto.max() >= 128 else "",
        "islands": abs(count - cc),
        "holes": abs(white - holes),
    }
    for s in (16, 24, 48):
        a, b = reduced([new, primary], s)
        out[f"proposal_s{s}"] = soft(a[None], b[None])[0]
    return out


def measure(args):
    site, out, n, cases = args
    base = out / "render" / f"{n:03}"
    meta = json.loads(base.with_suffix(".json").read_text())
    masks = np.memmap(base.with_suffix(".bin"), dtype="u1", mode="r").reshape(
        -1, 2, 256, 256
    )
    if not len(cases) == len(meta) == len(masks):
        raise ValueError(base)
    scores = []
    sheet = -1
    for case, m, (before, after) in zip(cases, meta, masks):
        i = case["index"]
        if sheet != i // 8:
            sheet = i // 8
            images = tile(site, sheet)
        ref, noto, _, _, std, _, old = images[i % 8]
        if (
            m["index"] != i
            or case["kage"] != m["kage"]
            or not np.array_equal(old, before)
        ):
            raise ValueError(f"baseline mismatch {i}")
        scores.append(score_one(case, m, ref, std, noto, old, after))
    return scores


def run(root, out):
    cases = json.loads((out / "cases.json").read_text())
    jobs = [
        (root / "site", out, i // 128, cases[i : i + 128])
        for i in range(0, len(cases), 128)
    ]
    with get_context("spawn").Pool(
        5, initializer=cv2.setNumThreads, initargs=(1,)
    ) as pool:
        scores = [r for batch in pool.imap(measure, jobs) for r in batch]
    with (out / "proposals.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=scores[0].keys())
        writer.writeheader()
        writer.writerows(scores)
    print(len(scores), "replayed")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
