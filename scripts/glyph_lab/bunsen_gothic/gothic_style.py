"""Compare straight edges, corners and stroke rhythm in actual saved Gothic variable fonts."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import ROOT, digest, save
    from .gothic_quality import render
    from .gothic_screen import instance, screen_ids
    from .gothic_sources import Sources
    from .gothic_train import masks, read_split
else:
    from gothic_data import ROOT, digest, save
    from gothic_quality import render
    from gothic_screen import instance, screen_ids
    from gothic_sources import Sources
    from gothic_train import masks, read_split

FEATURES = (
    "straight",
    "axis_corners",
    "right_angles",
    "width_change",
    "median_width",
    "tight_gaps",
)
SHARPNESS = FEATURES[:4]


def perimeter(binary):
    """Use a single scale and simplification tolerance for every teacher and test face."""
    length = axis = 0.0
    corners = right = 0
    for pts in cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        xy = cv2.approxPolyDP(pts, 0.75, True).reshape(-1, 2)
        dif = np.diff(xy, axis=0, append=xy[:1])
        size = np.linalg.norm(dif, axis=1)
        drift = np.abs(dif).min(1)
        length += size.sum()
        axis += size[(drift <= 1) & (size >= 12)].sum()
        if len(size) < 3:
            continue
        previous = np.roll(dif, 1, axis=0)
        prev_size = np.roll(size, 1)
        perpendicular = np.abs((dif * previous).sum(1)) <= 0.235 * size * prev_size
        valid = (size >= 5) & (prev_size >= 5) & perpendicular
        aligned = drift <= 0.1 * size
        right += np.count_nonzero(valid)
        corners += np.count_nonzero(valid & aligned & np.roll(aligned, 1))
    if not length:
        raise ValueError("Blank sample in style comparison")
    return axis / length, 1000 * corners / length, 1000 * right / length


def parallel(binary):
    """Match runs of ink four scanlines apart. Also measure short internal spaces."""
    widths = []
    count = tight = gaps = amount = 0
    for a in (binary, binary.T):
        n = a.shape[0]
        scan, edge = np.nonzero(np.diff(np.pad(a, ((0, 0), (1, 1))), axis=1))
        l, r = edge[::2], edge[1::2]
        x = scan[::2]
        # Count only spaces with ink on both sides in the same scanline.
        spaces = (l[1:] - r[:-1])[x[1:] == x[:-1]]
        tight += np.count_nonzero(spaces <= 4)
        gaps += len(spaces)
        width = r - l
        ok = (width >= 6) & (width <= 25) & (l > 0) & (r < n) & (x < n - 4)
        length = np.zeros(a.shape, np.int32)
        length[x, l] = width
        near = (l[ok, None] + np.arange(-3, 4)).clip(0, n - 1)
        match = length[x[ok, None] + 4, near].max(1)
        step = np.abs(match - width[ok])
        valid = (match >= 6) & (match <= 25) & (step <= 4)
        amount += step[valid].sum()
        count += np.count_nonzero(valid)
        widths.append((match[valid] + width[ok][valid]) * 0.5)
    return (
        amount / max(1, count),
        np.median(np.concatenate(widths)) if count else 0.0,
        tight / max(1, gaps),
    )


def measure(mask):
    if mask.shape != (256, 256) or mask.dtype != np.uint8:
        raise ValueError("Expected grayscale 256px em")
    binary = (mask >= 128).astype(np.uint8)
    return np.array([*perimeter(binary), *parallel(binary)], float)


def complexity(source):
    """Rank dense characters using only the contour length of the common Mincho source."""
    binary = (source >= 128).astype(np.uint8)
    return sum(np.count_nonzero(np.diff(binary, axis=k)) for k in (0, 1))


@lru_cache(maxsize=1)
def load(files):
    cv2.setNumThreads(1)
    base, path, source, target = files
    return instance(base, 400), instance(path, 400), masks(source), masks(target)


def sample(job):
    files, gid, index = job
    old, new, src, teacher = load(files)
    values = [measure(render(f, gid)) for f in (old, new)]
    return complexity(src[index]), np.stack([*values, measure(teacher[index])])


def summarize(values, radicals):
    """Absolute error penalizes both too few and too many axis-aligned corners."""
    if (
        values.shape != (len(radicals), 3, len(FEATURES))
        or not np.isfinite(values).all()
        or not len(radicals)
    ):
        raise ValueError("Expected paired and finite style features")
    errors = np.abs(values[:, :2] - values[:, 2:3])
    means = values.mean(0)
    mae = errors.mean(0)
    labels, groups = np.unique(radicals, return_inverse=True)
    draws = np.random.default_rng(137).integers(
        0, len(labels), size=(10000, len(labels))
    )
    n = np.bincount(groups)[draws].sum(1)
    report = {}
    for j, name in enumerate(FEATURES):
        delta = errors[:, 0, j] - errors[:, 1, j]
        aggregate = np.bincount(groups, weights=delta)[draws].sum(1) / n
        report[name] = dict(
            zip(
                ("base", "candidate", "teacher"),
                means[:, j].round(7).tolist(),
                strict=True,
            ),
            base_error=round(float(mae[0, j]), 7),
            candidate_error=round(float(mae[1, j]), 7),
            gain95=np.quantile(aggregate, [0.025, 0.975]).round(7).tolist(),
            closer=int(np.count_nonzero(delta > 0)),
            farther=int(np.count_nonzero(delta < 0)),
        )
    return {"count": len(radicals), "radicals": len(labels), "metrics": report}


def evaluate(args):
    split = args.split
    manifest = args.data / "manifest.json"
    files = {"base": args.base, "candidate": args.font, "data": manifest}
    hashes = {k: digest(p) for k, p in files.items()}
    info = json.loads(manifest.read_text())
    rows = read_split(args.data, split)
    source = Sources(args.proto)
    if digest(source.mj) != info["sources"]["mj"]:
        raise ValueError("Different Mincho reference")
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)) or not set(ids) <= set(screen_ids(source.plan())):
        raise ValueError("Style samples must be distinct generated MJ glyphs")
    with TTFont(source.mj, lazy=True) as mj:
        for path in (args.font, args.base):
            with TTFont(path, fontNumber=0, lazy=True) as test:
                if (
                    mj.getGlyphOrder() != test.getGlyphOrder()
                    or test["head"].unitsPerEm != 2048
                ):
                    raise ValueError("Incorrect MJ glyph order or em")
    paths = (
        args.base,
        args.font,
        args.data / split / "mj.raw",
        args.data / split / "target.raw",
    )
    jobs = ((paths, i, k) for k, i in enumerate(ids))
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        measured = list(ex.map(sample, jobs, chunksize=8))
    if (
        hashes != {k: digest(p) for k, p in files.items()}
        or read_split(args.data, split) != rows
    ):
        raise ValueError("Input changed during style evaluation")
    complexity = np.array([c for c, _ in measured])
    dense = complexity >= np.quantile(complexity, 0.75)
    values = np.stack([v for _, v in measured])
    radicals = np.array([r["radical"] for r in rows])
    groups = {
        "all": summarize(values, radicals),
        "dense": summarize(values[dense], radicals[dense]),
    }
    review = [
        f"{key}-{metric}"
        for key, g in groups.items()
        for metric in SHARPNESS
        if g["metrics"][metric]["gain95"][0] <= 0
    ]
    return {
        "sources": hashes,
        "noto_sans": info["sources"]["sans"],
        "split": split,
        "freetype": list(ft.version()),
        "opencv": cv2.__version__,
        "weight": 400,
        "size": 256,
        "features": FEATURES,
        "groups": groups,
        "review": review,
        "rows": [
            {
                "gid": gid,
                "radical": int(radicals[k]),
                "complexity": int(complexity[k]),
                "dense": bool(dense[k]),
                "base": v[0].round(7).tolist(),
                "candidate": v[1].round(7).tolist(),
                "teacher": v[2].round(7).tolist(),
            }
            for k, (gid, v) in enumerate(zip(ids, values, strict=True))
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--split", choices=("noto-valid", "noto-test"), default="noto-valid")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--require-improvement", action="store_true")
    args = p.parse_args()
    if args.out.exists() or args.workers < 1:
        p.error("Use a new output and positive workers")
    result = evaluate(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, result)
    print(json.dumps(result["groups"]["all"]), flush=True)
    print("review", result["review"])
    return int(bool(result["review"]) and args.require_improvement)


if __name__ == "__main__":
    raise SystemExit(main())
