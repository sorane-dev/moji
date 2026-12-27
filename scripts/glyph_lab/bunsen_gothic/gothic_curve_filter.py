"""Drop individual smoothing edits that disturb a stem at either inspection size."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import digest
    from .gothic_optical import publish_edits
    from .gothic_profiles import SIZES, WEIGHTS, compare, face
    from .gothic_quality import render
    from .gothic_splice import entry
else:
    from gothic_data import digest
    from gothic_optical import publish_edits
    from gothic_profiles import SIZES, WEIGHTS, compare, face
    from gothic_quality import render
    from gothic_splice import entry


def warning(row):
    """Use the same paired sample and numerical tie tolerance as the profile report."""
    if len(row) != 7 or not np.isfinite(row).all() or min(row) < 0:
        raise ValueError("Invalid stroke measurement")
    before, after, matched, width, turn, new_width, new_turn = row
    if matched > min(before, after):
        raise ValueError("Inconsistent sample count")
    if not matched or matched < 0.95 * max(before, after):
        return "support"
    if (new_width - width) / matched > 1.0e-9:
        return "width"
    if (new_turn - turn) / matched > 1.0e-9:
        return "turn"
    return None


def inspect(job):
    source, subset, gid, j = job
    for w in reversed(WEIGHTS):
        for n in reversed(SIZES):
            a = render(face(source, w), gid, n)
            b = render(face(subset, w), j, n)
            issue = warning(compare(a, b))
            if issue:
                return gid, f"{w}_{n}_{issue}"
    return gid, None


def candidates(edits, review, count):
    gids = edits["gids"]
    if (
        edits["index"] != 0
        or edits.get("placement") != "fixed-origin"
        or not gids
        or len(set(gids)) != len(gids)
        or not all(type(g) is int and 0 < g < count for g in gids)
        or not set(gids).isdisjoint(map(int, review["failed"]))
        or any(
            set(review["records"].get(str(i), {}).get("tangents", {}))
            != {str(w) for w in WEIGHTS}
            for i in gids
        )
    ):
        raise ValueError("Expected an audited MJ smoothing subset")
    return gids


def run(args):
    files = {
        "input": args.font,
        "subset": args.edits / "corrected.ttf",
        "review": args.edits / "review.json",
        "edits": args.edits / "edits.json",
    }

    def fingerprints():
        return {k: digest(p) for k, p in files.items()}

    hashes = fingerprints()
    meta, review = (json.loads(files[k].read_text()) for k in ("edits", "review"))
    if any(meta[k] != hashes[k] for k in ("input", "subset")):
        raise ValueError("Smoothing edits or input have changed")
    with (
        TTFont(args.font, fontNumber=0, lazy=True) as original,
        TTFont(files["subset"], lazy=True) as sub,
    ):
        gids = candidates(meta, review, original["maxp"].numGlyphs)
        if sub["maxp"].numGlyphs != len(gids) + 1 or any(
            original.reader[tag] != sub.reader[tag] for tag in ("fvar", "avar")
        ):
            raise ValueError("Wrong variation axes or subset size")

    jobs = ((args.font, files["subset"], gid, j) for j, gid in enumerate(gids, 1))
    index = {}
    rejected = {}
    with ProcessPoolExecutor(
        max_workers=args.workers, initializer=cv2.setNumThreads, initargs=(1,)
    ) as pool:
        for j, (gid, reason) in enumerate(pool.map(inspect, jobs, chunksize=32), 1):
            if gid != gids[j - 1]:
                raise ValueError("Incorrect GID order")
            if reason:
                rejected[gid] = reason
            else:
                index[gid] = j
            if j % 2048 == 0 or j == len(gids):
                print(j, "of", len(gids), "retained", len(index), flush=True)
    if not index or len(index) + len(rejected) != len(gids) or hashes != fingerprints():
        raise ValueError("Missing edits or inconsistent inputs")

    report = {
        "selected": len(gids),
        "records": {i: review["records"][str(i)] for i in index},
        "fields": review["fields"],
        "inputs": hashes,
        "profile_rejections": rejected,
    }
    print("first failed condition", dict(Counter(rejected.values())), flush=True)
    with TTFont(files["subset"], lazy=True) as sub:
        entries = {i: entry(sub, j) for i, j in index.items()}
        args.out.mkdir(parents=True, exist_ok=False)
        publish_edits(args, hashes["input"], entries, report, placement="fixed-origin")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--edits", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--binary", type=Path)
    args = p.parse_args()
    if args.workers < 1 or args.out.exists():
        p.error("Use positive workers and a new output directory")
    run(args)


if __name__ == "__main__":
    main()
