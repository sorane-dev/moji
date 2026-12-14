"""Find split T junctions in the fixed 256px comparison, without using Noto."""

import csv
import json
import sys
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np


def junction(img, step, bar, x, drift):
    """Require a solid crossbar with a 3px wide, 16px long stem."""
    for b in range(bar - drift, bar + drift + 1):
        if (
            img[b, x - 14 : x + 15].all()
            and img[b : b - step * 16 : -step, x - 1 : x + 2].all()
        ):
            return True
    return False


def gaps(labels, ends, blank, ink, ref, standard, horizontal):
    widths = blank
    seen = set()
    for distance in range(2, 9):
        matches = (
            ends[:-distance]
            & ends[distance:]
            & widths[1 : 1 + len(ink) - distance]
            & (labels[:-distance] != labels[distance:])
        )
        if matches.any():
            span = cv2.erode(
                matches.view("uint8"), np.ones((1, 5), "uint8"), borderValue=0
            )
            # Start at the middle of each run, so that the sample is inside the stem.
            for y in np.flatnonzero(span.any(axis=1)).tolist():
                xs = np.flatnonzero(span[y])
                for run in np.split(xs, np.flatnonzero(np.diff(xs) > 1) + 1):
                    for x in sorted(run.tolist(), key=lambda k: abs(k - run.mean())):
                        if x < 15 or x > 240 or y < 20 or y + distance > 235:
                            continue
                        for step, bar in [(1, y + distance), (-1, y)]:
                            stem = bar - step * distance
                            if (
                                not ink[bar, x - 14 : x + 15].all()
                                or not ink[
                                    stem : stem - step * 12 : -step, x - 1 : x + 2
                                ].all()
                            ):
                                continue
                            if not junction(ref, step, bar, x, 4) or not junction(
                                standard, step, bar, x, 9
                            ):
                                continue
                            key = (labels[stem, x], labels[bar, x], stem, bar)
                            if key not in seen:
                                seen.add(key)
                                yield {
                                    "horizontal": horizontal,
                                    "cross": x,
                                    "stem": stem,
                                    "bar": bar,
                                }
                            break
                        else:
                            continue
                        break
        widths = widths[:-1] & blank[distance - 1 :]
        if not widths.any():
            break


def detect(primary, standard, selected):
    ref, base, ink = [a >= 128 for a in (primary, standard, selected)]
    if not (ref.any() and base.any()) or np.array_equal(ink, base):
        return []
    num, labels, stats, _ = cv2.connectedComponentsWithStats(
        ink.view("uint8"), connectivity=8
    )
    if num <= 2:
        return []
    valid = ref & ink & (stats[labels, 4] >= 48)
    blank = ref & ~ink
    if not blank.any():
        return []
    return [
        *gaps(labels, valid, blank, ink, ref, base, False),
        *gaps(labels.T, valid.T, blank.T, ink.T, ref.T, base.T, True),
    ]


def tile(site, n):
    a = cv2.imread(str(site / f"tiles/{n}.png"), 0)
    return (255 - a).reshape(8, 256, 7, 256).transpose(0, 2, 1, 3)


def scan(args):
    site, n = args
    rows = tile(site, n)
    return [
        (8 * n + i, hits)
        for i, r in enumerate(rows)
        if (hits := detect(r[0], r[4], r[6]))
    ]


def prepare(root, out):
    site = root / "site"
    with (site / "comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    with get_context("spawn").Pool(
        5, initializer=cv2.setNumThreads, initargs=(1,)
    ) as pool:
        batches = pool.imap(
            scan, ((site, n) for n in range((len(rows) + 7) // 8)), chunksize=16
        )
        found = [hit for batch in batches for hit in batch]
    cases = []
    chunk = -1
    for index, hits in found:
        if chunk != index // 256:
            chunk = index // 256
            data = json.loads((root / "inputs" / f"{chunk:03}.json").read_bytes())
        entry = data[index % 256]
        row = rows[index]
        if not (
            int(row["index"]) == index
            and row["kage"] == entry["kage"]
            and row["cp"] == entry["cp"]
            and str(entry["gid"]) == row["gid"]
        ):
            raise ValueError(index)
        if row["route"] not in ("jis", "han", "ivs", "gj") or entry.get("approved"):
            raise ValueError(row["ref"])
        cases.append(dict(index=index, slot=row["slot"], hits=hits, **entry))
    out.mkdir(exist_ok=True, parents=True)
    (out / "cases.json").write_text(json.dumps(cases, separators=(",", ":")))
    print(len(rows), len(cases), sum(len(c["hits"]) for c in cases))


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
