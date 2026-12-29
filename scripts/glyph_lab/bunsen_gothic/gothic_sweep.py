"""Audit saved variable fonts on the integer axis, plus independent raster checks."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import subprocess
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import digest, save
    from .gothic_quality import compare_components, components, ink, render
else:
    from gothic_data import digest, save
    from gothic_quality import compare_components, components, ink, render

LAB = Path(__file__).resolve().parent.parent
SIZES = (300, 400, 500, 600, 700)
GEOMETRY = ("original_hits", "new_hits", "winding", "reverse")
PROBLEMS = ("empty", "lost", "merged", "unmoved", "weight")


def compile_checker(path, source="compact_audit.cc"):
    flags = shlex.split(
        subprocess.check_output(
            ["pkg-config", "--cflags", "--libs", "freetype2"], text=True
        )
    )
    subprocess.run(
        [
            os.environ.get("CXX", "c++"),
            "-std=c++20",
            "-O3",
            "-fopenmp",
            str(LAB / source),
            "-o",
            str(path),
            *flags,
        ],
        check=True,
    )


def native(binary, path, index, output, workers, mask=None):
    args = [str(Path(binary).resolve()), str(path), str(index), "1", "1", str(output)]
    if mask is not None:
        args.append(str(mask))
    subprocess.run(
        args, check=True, env={**os.environ, "OMP_NUM_THREADS": str(workers)}
    )


def read_native(path):
    with path.open(newline="") as stream:
        rows = {}
        for row in csv.DictReader(stream, delimiter="\t"):
            gid = int(row["gid"])
            if gid in rows:
                raise ValueError("Duplicate audit row")
            if gid < 0:
                raise ValueError("Negative audit GID")
            rows[gid] = {
                k: int(row[k]) for k in (*GEOMETRY, "metrics", "points", "first")
            }
            if min(rows[gid].values()) < 0:
                raise ValueError("Negative audit value")
    return rows


def contact_pairs(path):
    pairs = defaultdict(set)
    with Path(str(path) + ".pairs").open() as stream:
        for line in stream:
            i, w, pair = map(int, line.split())
            if w == 400 or not 300 <= w <= 700:
                raise ValueError("Invalid weight in contact report")
            pairs[i].add((int(w > 400), pair >> 16, pair & 65535))
    return pairs


@lru_cache(maxsize=1)
def faces(path, index):
    cv2.setNumThreads(1)
    result = {}
    with TTFont(path, fontNumber=index, lazy=True) as font:
        axes = font["fvar"].axes
        if [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in axes] != [
            ("wght", 300, 400, 700)
        ]:
            raise ValueError(f"Unexpected axes in {path} face {index}")
    for w in SIZES:
        f = ft.Face(str(path), index=index)
        f.set_var_design_coords([w])
        result[w] = f
    return result


def change(black, white, m):
    b = compare_components(black, components(m, False), False)
    w = compare_components(white, components(m, True), True)
    return b.lost, w.lost, w.merged


def check_glyph(fs, gid):
    # A cropped em can lose accents, or turn a counter into the outside. All weights
    # are compared on the same padded grid with a fixed 256 px em and ascender.
    masks = {w: render(f, gid, pad=64) for w, f in fs.items()}
    actual = masks[400]
    if not ink(actual):
        return {"empty": [w for w, mask in masks.items() if ink(mask)]}
    black, white = (components(actual, k) for k in (False, True))
    result = {key: [] for key in PROBLEMS}
    mass = ink(actual)
    previous = 0
    for w, m in masks.items():
        value = ink(m)
        if w != 400:
            if not value:
                result["empty"].append(w)
            b, h, merged = change(black, white, m)
            if b or h:
                result["lost"].append([w, b, h])
            if merged:
                result["merged"].append([w, merged])
            if np.array_equal(m, actual):
                result["unmoved"].append(w)
        if value < previous * 0.999:
            result["weight"].append(w)
        previous = value
    result["light"] = round(ink(masks[300]) / mass, 6)
    result["bold"] = round(ink(masks[700]) / mass, 6)
    return result


def batch(work):
    path, index, ids = work
    fs = faces(path, index)
    return [(i, check_glyph(fs, i)) for i in ids]


def raster(path, index, output, workers, ids=None):
    start_hash = digest(path)
    total = ft.Face(str(path), index=index).num_glyphs
    subset = list(range(total)) if ids is None else sorted(ids)
    if not subset or subset[0] < 0 or subset[-1] >= total:
        raise ValueError("Bad raster audit selection")
    records = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        jobs = (
            (str(path), index, subset[k : k + 128]) for k in range(0, len(subset), 128)
        )
        for group in ex.map(batch, jobs):
            records.update(group)
    if (
        digest(path) != start_hash
        or set(records) != set(subset)
        or len(records) != len(subset)
    ):
        raise ValueError("Incomplete raster audit")
    summary = {k: sum(bool(r.get(k)) for r in records.values()) for k in PROBLEMS}
    summary["count"] = len(records)
    summary["ink"] = sum("light" in r for r in records.values())
    summary["blank"] = [i for i, r in records.items() if "light" not in r]
    for k in ("light", "bold"):
        vals = [r[k] for r in records.values() if k in r]
        if vals:
            summary[k] = np.quantile(vals, [0.05, 0.5, 0.95]).round(6).tolist()
    summary["by_weight"] = dict(
        Counter(str(item[0]) for r in records.values() for item in r.get("lost", []))
    )
    marked = {i: r for i, r in records.items() if any(r.get(k) for k in PROBLEMS)}
    save(
        output,
        {"font": start_hash, "face": index, "summary": summary, "marked": marked},
    )
    return summary


def summarize_native(rows):
    result = {k: sum(bool(r[k]) for r in rows.values()) for k in (*GEOMETRY, "metrics")}
    result["count"] = len(rows)
    return result


def verify_reports(folder, font_hash, index, n):
    """Reject stale, truncated or internally inconsistent partial audit files."""
    axis = json.loads((folder / f"axis-{index}.json").read_text())
    pixels = json.loads((folder / f"pixels-{index}.json").read_text())
    path = folder / f"axis-{index}.tsv"
    rows = read_native(path)
    summary = pixels["summary"]
    marked = pixels["marked"]
    if (
        axis["font"] != font_hash
        or pixels["font"] != font_hash
        or axis["face"] != index
        or pixels["face"] != index
        or axis["tsv"] != digest(path)
        or axis["pairs"] != digest(Path(str(path) + ".pairs"))
        or set(rows) != set(range(n))
        or axis["summary"] != summarize_native(rows)
        or summary["count"] != n
        or summary["ink"] + len(summary["blank"]) != n
        or summary["blank"] != [i for i in range(n) if not rows[i]["points"]]
        or any(str(int(g)) != g or int(g) not in rows for g in marked)
        or any(not any(r.get(k) for k in PROBLEMS) for r in marked.values())
        or any(
            summary[k] != sum(bool(r.get(k)) for r in marked.values()) for k in PROBLEMS
        )
        or summary["by_weight"]
        != dict(Counter(str(v[0]) for r in marked.values() for v in r.get("lost", ())))
    ):
        raise ValueError("Mismatched or incomplete sweep")
    return rows, pixels


def static_notdef(font, index):
    return index == 1 and not font["gvar"].variations[font.getGlyphName(0)]


def pixel_failures(pixels, font, index):
    # GJ permits its single, intentionally static .notdef. Keep it in the raw totals.
    return [
        k
        for k in PROBLEMS
        if any(
            r.get(k)
            and not (k == "unmoved" and gid == "0" and static_notdef(font, index))
            for gid, r in pixels["marked"].items()
        )
    ]


def inspect(path, index, dest, workers, binary):
    dest.mkdir(parents=True, exist_ok=True)
    if binary is None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "compact_audit"
            compile_checker(exe)
            return inspect(path, index, dest, workers, exe)
    tab = dest / f"axis-{index}.tsv"
    start_hash = digest(path)
    native(binary, path, index, tab, workers)
    rows = read_native(tab)
    if digest(path) != start_hash or set(rows) != set(
        range(ft.Face(str(path), index=index).num_glyphs)
    ):
        raise ValueError("Incomplete native audit")
    result = summarize_native(rows)
    save(
        dest / f"axis-{index}.json",
        {
            "font": start_hash,
            "face": index,
            "tsv": digest(tab),
            "pairs": digest(Path(str(tab) + ".pairs")),
            "summary": result,
        },
    )
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--index", type=int, choices=(0, 1))
    p.add_argument("--mode", choices=("axis", "raster", "both"), default="both")
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--report-only", action="store_true")
    args = p.parse_args()
    if args.workers < 1:
        p.error("Positive --workers required")
    args.out.mkdir(parents=True, exist_ok=True)
    failed = False
    for i in [args.index] if args.index is not None else (0, 1):
        if args.mode != "raster":
            summary = inspect(args.font, i, args.out, args.workers, args.binary)
            print(i, "axis", json.dumps(summary), flush=True)
            failed |= any(summary[k] for k in GEOMETRY)
        if args.mode != "axis":
            summary = raster(args.font, i, args.out / f"pixels-{i}.json", args.workers)
            print(i, "pixels", json.dumps(summary), flush=True)
            pixels = json.loads((args.out / f"pixels-{i}.json").read_text())
            with TTFont(args.font, fontNumber=i, lazy=True) as font:
                failed |= bool(pixel_failures(pixels, font, i))
    return int(failed and not args.report_only)


if __name__ == "__main__":
    raise SystemExit(main())
