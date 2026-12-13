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


def components(ink, size):
    if size != 256:
        ink = cv2.resize(ink, (size, size), interpolation=cv2.INTER_AREA)
    return cv2.connectedComponentsWithStats(
        (ink >= 128).astype(np.uint8), connectivity=8
    )


def supported_split(reference, joined, proposed, size, position):
    # Each new component has exactly one parent. Both children of a split
    # must have independent, substantial support in the reference.
    n, a, _, _ = joined
    m, b, areas, _ = components(proposed, size)
    if m < n or m > n + 1 or (size == 128 and m == n):
        return False
    overlap = (a != 0) & (b != 0)
    pairs = np.flatnonzero(np.bincount(a[overlap] * m + b[overlap]))
    parents, children = pairs // m, pairs % m
    if len(pairs) != m - 1 or len(set(children)) != m - 1 or len(set(parents)) != n - 1:
        return False
    if m == n:
        return True
    r = reference[1]
    # Reject a break inferred from a different part of a long stroke.
    x, y = (int(v * size / 256) for v in position)
    radius = size // 16
    patch = np.s_[
        max(0, y - radius) : y + radius + 1, max(0, x - radius) : x + radius + 1
    ]
    witnesses = set()
    for child in children[parents == np.bincount(parents).argmax()]:
        shared = np.bincount(r[b == child], minlength=reference[0])
        shared[0] = 0
        label = shared.argmax()
        if (
            label in witnesses
            or shared[label] < 4
            or shared[label] * 4 < shared.sum() * 3
            or shared[label] * 3 < areas[child, 4]
        ):
            return False
        local = r[patch][b[patch] == child]
        own = np.count_nonzero(local == label)
        if own < 3 or own * 4 < np.count_nonzero(local) * 3:
            return False
        witnesses.add(label)
    return len(witnesses) == 2


def spacing_controls(ref, joined):
    return {n: (components(ref, n), components(joined, n)) for n in [128, 256]}


def separation_problem(ref, joined, candidate, proposal, controls):
    x, y = int(proposal["x"]), int(proposal["y"])
    patch = np.s_[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9]
    freed = (joined[patch] >= 128) & (candidate[patch] < 128)
    if not freed.any() or np.count_nonzero(ref[patch][freed] < 128) * 2 < freed.sum():
        return "unsupported"
    if not all(supported_split(*controls[n], candidate, n, (x, y)) for n in controls):
        return "partition"

    def iou(mask):
        return np.count_nonzero((mask >= 128) & (ref >= 128)) / max(
            1, np.count_nonzero((mask >= 128) | (ref >= 128))
        )

    if iou(candidate) < iou(joined):
        return "score"
    return None


def score_one(case, meta, primary, standard, noto, old, new, *, joined=None):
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
    if joined is not None:
        move = meta["spacing"]
        x, y = round(move["x"]), round(move["y"])
        within[max(0, y - 15) : y + 16, max(0, x - 15) : x + 16] = True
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
        "merges": int(check_merges(old, new if joined is None else joined, edits)),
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
        joined = None
        if "spacing" in m:
            joined = np.fromfile(out / "joined" / f"{i}.bin", dtype="u1").reshape(
                256, 256
            )
            if m["spacing"] != case["spacing"] or separation_problem(
                ref, joined, after, m["spacing"], spacing_controls(ref, joined)
            ):
                raise ValueError(f"spacing mismatch {i}")
        scores.append(score_one(case, m, ref, std, noto, old, after, joined=joined))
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
