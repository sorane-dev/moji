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
MIN_OVERLAP = 0.18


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

    def projected(self, labels, x, y):
        use = (x >= 0) & (y >= 0) & (x < labels.shape[1]) & (y < labels.shape[0])
        targets = labels[y[use], x[use]]
        n = int(targets.max(initial=0)) + 1
        if n == 1:
            return np.zeros(self.count, dtype=np.int32)
        bins = np.bincount(self.ids[use] * n + targets, minlength=self.count * n)
        overlaps = bins.reshape(self.count, n)[:, 1:]
        matches = overlaps.argmax(axis=1)
        ok = overlaps[np.arange(self.count), matches] >= MIN_OVERLAP * self.areas
        return np.where(ok, matches + 1, 0)

    def measure(self, labels, baseline, ratio):
        if not self.count:
            return (0, 0)
        # A 32px baseline at y=29 differs from 226/8 by 0.75px.
        y = (self.y - self.baseline) // ratio + baseline
        return changes(self.projected(labels, self.x // ratio, y))

    def positions(self, baseline, size, dx=0, dy=0):
        """Map a nonempty 256px reference with 64px padding to a text size.
        dx and dy are the FreeType 26.6 offsets at the small size, y pointing up.
        """
        x = ((self.x * 2 + 1 - 2 * PAD) * size + dx * 8) // 512 + size // 4
        y = ((self.y * 2 + 1 - 2 * self.baseline) * size - dy * 8) // 512 + baseline
        return x, y

    def match(self, labels, baseline, size, dx=0, dy=0):
        if not self.count:
            return np.empty(0, dtype=np.int32)
        return self.projected(labels, *self.positions(baseline, size, dx, dy))

    def region(self, affected):
        field = np.zeros((256 + PAD * 2,) * 2, np.uint8)
        if self.count:
            field[self.y, self.x] = affected[self.ids] * 255
        return field


def changes(matches):
    good = matches[matches > 0]
    return len(matches) - len(good), len(good) - len(np.unique(good))


def problem_areas(matches, merges_only=False):
    merged = (np.bincount(matches)[matches] > 1) & (matches != 0)
    return merged if merges_only else (matches == 0) | merged


def observed(reference, face, gid, size, dx=0, dy=0):
    if dx or dy:
        face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(dx, dy))
    try:
        mask = render(face, gid, size, pad=size // 4)
        labels, _ = components(mask, True)
        return reference.match(
            labels, round(face.size.ascender / 64) + size // 4, size, dx, dy
        )
    finally:
        if dx or dy:
            face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, 0))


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


def columns():
    return ["gid", "reference"] + [
        f"{role}_{weight}_{size}_{stat}"
        for role in ("base", "candidate")
        for weight in WEIGHTS
        for size in SIZES
        for stat in ("lost", "merged")
    ]


def screen_ids(plan):
    return [
        i
        for i, (domain, name) in plan.items()
        if domain == "general" and name.startswith("mj")
    ]


def read_screen(folder, expected, hashes):
    """Check every GID, count and input hash before using screen statistics."""
    summary = json.loads((folder / "screen.json").read_text())
    table = folder / "screen.tsv"
    if (
        summary["sources"] != hashes
        or summary["sample"] != len(expected)
        or summary["freetype"] != list(ft.version())
        or not expected
        or summary["tsv"] != digest(table)
    ):
        raise ValueError("Screen inputs, sample or digest differ")
    keys = columns()
    with table.open(newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        if next(reader, []) != keys:
            raise ValueError("Unexpected screen columns")
        values = np.array(list(reader), dtype=np.int64)
    if (
        values.shape != (len(expected), len(keys))
        or not np.array_equal(values[:, 0], expected)
        or (values < 0).any()
        or (values[:, 1:] > (256 + PAD * 2) ** 2).any()
        or (values[:, 2::2] + values[:, 3::2] > values[:, 1:2]).any()
    ):
        raise ValueError("Invalid screen GIDs or counts")
    for key, totals in (
        ("components", values[:, 1:].sum(axis=0)),
        ("glyphs", np.count_nonzero(values[:, 1:], axis=0)),
    ):
        if dict(zip(keys[1:], totals.tolist(), strict=True)) != summary[key]:
            raise ValueError("Inconsistent screen totals")
    if summary["tsv"] != digest(table):
        raise ValueError("Screen changed during inspection")
    return summary, values


def regressions(summary):
    totals = summary["components"]
    return [
        key.removeprefix("candidate_")
        for key in columns()
        if key.startswith("candidate_")
        and totals[key] > totals[key.replace("candidate_", "base_")]
    ]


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
    ids = screen_ids(sources.plan())
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        raise ValueError("Empty sample")
    args.out.mkdir(parents=True, exist_ok=True)
    totals = Counter()
    affected = Counter()
    fields = columns()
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
