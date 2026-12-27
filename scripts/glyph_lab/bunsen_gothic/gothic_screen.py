"""Retain a fixed IPAmj reference while measuring enclosure loss at text sizes."""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import ROOT, digest, save
    from .gothic_quality import components, render
    from .gothic_sources import Sources
else:
    from gothic_data import ROOT, digest, save
    from gothic_quality import components, render
    from gothic_sources import Sources

SIZES = (16, 32, 64)
WEIGHTS = (300, 400, 700)
PAD = 64


class Enclosures:
    """Project reference pixel centres into a small glyph with its own pixel baseline."""

    def __init__(self, mask, baseline):
        labels, areas = components(mask, True)
        valid = areas >= 25
        self.areas = areas[valid]
        self.baseline = baseline
        self.count = len(self.areas)
        if not self.count:
            return
        mapping = np.r_[0, np.cumsum(valid) * valid]
        remapped = mapping[labels]
        self.y, self.x = np.nonzero(remapped)
        self.ids = remapped[self.y, self.x] - 1

    def measure(self, labels, baseline, ratio):
        if not self.count:
            return (0, 0)
        # The reference and target have the same origin in fractional em units.
        # In particular a 32px baseline at y=29 differs from 226/8 by 0.75px.
        y = (self.y - self.baseline) // ratio + baseline
        in_bounds = (y >= 0) & (y < labels.shape[0])
        targets = labels[y[in_bounds], self.x[in_bounds] // ratio]
        n = int(targets.max(initial=0)) + 1
        if n == 1:
            return self.count, 0
        bins = np.bincount(self.ids[in_bounds] * n + targets, minlength=self.count * n)
        overlaps = bins.reshape(self.count, n)[:, 1:]
        matches = overlaps.argmax(axis=1)
        ok = overlaps[np.arange(self.count), matches] >= 0.18 * self.areas
        return int((~ok).sum()), int(ok.sum() - len(np.unique(matches[ok])))


def instance(path, weight):
    face = ft.Face(str(path))
    face.set_var_design_coords([weight])
    return face


@lru_cache(maxsize=1)
def fonts(paths):
    cv2.setNumThreads(1)
    return ft.Face(str(paths[0])), [
        (instance(path, w), w) for path in paths[1:] for w in WEIGHTS
    ]


def measure_block(job):
    paths, ids = job
    source, instances = fonts(paths)
    rows = []
    for gid in ids:
        mask = render(source, gid, pad=PAD)
        ref = Enclosures(mask, round(source.size.ascender / 64) + PAD)
        row = [gid, ref.count]
        for f, w in instances:
            for size in SIZES:
                if not ref.count:
                    row.extend((0, 0))
                    continue
                ratio = 256 // size
                trial = render(f, gid, size, pad=PAD // ratio)
                labels, _ = components(trial, True)
                row.extend(
                    ref.measure(
                        labels, round(f.size.ascender / 64) + PAD // ratio, ratio
                    )
                )
        rows.append(row)
    return rows


def run(args):
    sources = Sources(args.proto)
    paths = (sources.mj, args.base, args.font)
    hashes = list(map(digest, paths))
    with TTFont(paths[0], lazy=True) as original:
        for file in paths[1:]:
            with TTFont(file, fontNumber=0, lazy=True) as other:
                if (
                    original.getGlyphOrder() != other.getGlyphOrder()
                    or original["head"].unitsPerEm != other["head"].unitsPerEm
                ):
                    raise ValueError("Different reference order or em")
    ids = [
        i
        for i, (domain, name) in sources.plan().items()
        if domain == "general" and name.startswith("mj")
    ]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        raise ValueError("Empty sample")
    args.out.mkdir(parents=True, exist_ok=True)
    totals = Counter()
    affected = Counter()
    fields = ["gid", "reference"] + [
        f"{role}_{weight}_{size}_{stat}"
        for role in ("base", "candidate")
        for weight in WEIGHTS
        for size in SIZES
        for stat in ("lost", "merged")
    ]
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        target = Path(temp) / "screen.tsv"
        count = 0
        with (
            target.open("w", newline="") as stream,
            ProcessPoolExecutor(max_workers=args.workers) as pool,
        ):
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(fields)
            batch = ((paths, ids[k : k + 128]) for k in range(0, len(ids), 128))
            for block in pool.map(measure_block, batch):
                for row in block:
                    if ids[count] != row[0]:
                        raise ValueError("Unexpected screen GID")
                    writer.writerow(row)
                    totals.update(dict(zip(fields[1:], row[1:], strict=True)))
                    affected.update(
                        k for k, x in zip(fields[1:], row[1:], strict=True) if x
                    )
                    count += 1
                if count % 4096 == 0:
                    print(count, flush=True)
        if count != len(ids) or hashes != list(map(digest, paths)):
            raise ValueError("Incomplete or changed inputs")
        target.replace(args.out / "screen.tsv")
    result = {
        "sources": dict(zip(("source", "base", "candidate"), hashes, strict=True)),
        "freetype": ft.version(),
        "sample": count,
        "components": dict(totals),
        "glyphs": {k: affected[k] for k in fields[1:]},
        "tsv": digest(args.out / "screen.tsv"),
    }
    save(args.out / "screen.json", result)
    print(json.dumps(result), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int)
    args = p.parse_args()
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        p.error("Expected positive --workers and --limit")
    run(args)


if __name__ == "__main__":
    main()
