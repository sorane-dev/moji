"""Compare competing optical edits to a fixed proof at additional sizes and phases."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import ROOT, digest, save
    from .gothic_optical import SIZES, STRESS, WEIGHTS, rank
    from .gothic_quality import render
    from .gothic_repair import Entry, errors, inspect_subset, save_subset
    from .gothic_screen import Enclosures, changes, instance, observed
    from .gothic_sources import Sources
else:
    from gothic_data import ROOT, digest, save
    from gothic_optical import SIZES, STRESS, WEIGHTS, rank
    from gothic_quality import render
    from gothic_repair import Entry, errors, inspect_subset, save_subset
    from gothic_screen import Enclosures, changes, instance, observed
    from gothic_sources import Sources

PRIMARY = tuple((s, 0, 0) for s in SIZES)
PROBES = tuple((s, x, 0) for s, x in STRESS)
ADDITIONAL = tuple((s, 0, 0) for s in (18, 22, 26, 30, 34, 38, 44, 52, 60, 80)) + tuple(
    (s, x, y)
    for s in (16, 20, 24, 32, 40, 48, 64)
    for x, y in ((0, 16), (32, 0), (16, -16), (-16, 16))
)


def conflated(before, after):
    """A newly recovered counter may share a match. Detect formerly distinct pairs."""
    old = {}
    for a, b in zip(before, after, strict=True):
        if a and b and old.setdefault(b, a) != a:
            return True
    return False


def score(before, after):
    """Conserve both lost and merged counts per weight across additional probes."""
    priority = rank(before[:, : len(SIZES)].ravel(), after[:, : len(SIZES)].ravel())
    first = len(PRIMARY) + len(PROBES)
    if not priority or (after[:, :first] > before[:, :first]).any():
        return None
    diff = (before[:, first:] - after[:, first:]).sum(axis=1)
    if (diff < 0).any():
        return None
    return priority, int(diff.sum())


@lru_cache(maxsize=1)
def open_faces(source, files):
    cv2.setNumThreads(1)
    return ft.Face(str(source)), [
        {w: instance(path, w) for w in WEIGHTS} for path in files
    ]


def samples(ref, fs, gid):
    settings = PRIMARY + PROBES + ADDITIONAL
    matches = [
        observed(ref, fs[w], gid, s, x, y) for w in WEIGHTS for s, x, y in settings
    ]
    counts = np.array([changes(m) for m in matches]).reshape(
        len(WEIGHTS), len(settings), 2
    )
    return matches, counts


def decide(job):
    source, files, i, cases = job
    mj, faces = open_faces(source, files)
    ref = Enclosures(render(mj, i, pad=64), 290)
    if not ref.count:
        raise ValueError("Missing reference counter")
    old, baseline = samples(ref, faces[0], i)
    best = None
    for k, j in cases:
        new, trial = samples(ref, faces[k], j)
        value = score(baseline, trial)
        if value is None or any(conflated(a, b) for a, b in zip(old, new, strict=True)):
            continue
        if best is None or value > best[0]:
            best = (value, k, j, trial)
    if best is None:
        return i, None
    _, k, j, trial = best
    return i, (k, j, baseline, trial)


def options(base, stages):
    files = [base]
    cases = defaultdict(list)
    with TTFont(base, fontNumber=0, lazy=True) as first:
        order = first.getGlyphOrder()
    provenance = []
    for k, (path, directory) in enumerate(stages, 1):
        record = json.loads((directory / "edits.json").read_text())
        subset = directory / "corrected.ttf"
        ids = record["gids"]
        if (
            not ids
            or len(ids) != len(set(ids))
            or min(ids) < 1
            or max(ids) >= len(order)
        ):
            raise ValueError("Incorrect subset GIDs")
        if (
            record["index"] != 0
            or record["input"] != digest(path)
            or record["subset"] != digest(subset)
        ):
            raise ValueError("Incompatible edit hashes or index")
        with (
            TTFont(path, fontNumber=0, lazy=True) as donor,
            TTFont(subset, lazy=True) as patch,
        ):
            if (
                donor.getGlyphOrder() != order
                or len(patch.getGlyphOrder()) != len(ids) + 1
            ):
                raise ValueError("Incompatible subset or GID order")
        files.append(subset)
        provenance.append({s: record[s] for s in ("input", "subset")})
        for j, i in enumerate(ids, 1):
            cases[i].append((k, j))
    return tuple(files), cases, provenance


def run(args):
    font_hash = digest(args.base)
    files, cases, provenance = options(args.base, args.stage)
    source = Sources(args.proto)
    allowed = {
        i
        for i, (kind, name) in source.plan().items()
        if kind == "general" and name.startswith("mj")
    }
    if not set(cases) <= allowed:
        raise ValueError("Can only adjudicate generated MJ outlines")
    args.out.mkdir(parents=True, exist_ok=False)
    print("candidates", len(cases), flush=True)
    accepted = {}
    jobs = ((source.mj, files, i, cases[i]) for i in sorted(cases))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for count, (i, result) in enumerate(pool.map(decide, jobs, chunksize=8), 1):
            if result is not None:
                accepted[i] = result
            if count % 512 == 0:
                print(count, len(accepted), flush=True)
    if not accepted:
        raise ValueError("No edits survived the additional sizes")
    edits = {}
    with ExitStack() as stack:
        src = stack.enter_context(TTFont(args.base, fontNumber=0, lazy=True))
        sub = [stack.enter_context(TTFont(p, lazy=True)) for p in files[1:]]
        for i, (k, j, _, _) in accepted.items():
            f = sub[k - 1]
            name = f.getGlyphName(j)
            edits[i] = Entry(
                f["glyf"][name], f["gvar"].variations[name], f["hmtx"][name]
            )
        with tempfile.TemporaryDirectory(dir=args.out) as tmp:
            path = Path(tmp) / "checked.ttf"
            save_subset(edits, src, path)
            results = inspect_subset(path, args.out, args.workers, args.binary)
            for j, i in enumerate(edits, 1):
                geo, px, _ = results[j]
                if errors(geo, px):
                    raise ValueError(f"Reassembled test failed at {i}")
            if digest(args.base) != font_hash or any(
                digest(p) != r["subset"]
                for p, r in zip(files[1:], provenance, strict=True)
            ):
                raise ValueError("Inputs changed during optical comparison")
            path.replace(args.out / "corrected.ttf")
    stages = {i: r[0] for i, r in accepted.items()}
    distribution = Counter(stages.values())
    report = {
        "sources": provenance,
        "selected": len(cases),
        "accepted": len(edits),
        "stages": stages,
        "discarded": sorted(set(cases) - set(accepted)),
        "weights": WEIGHTS,
        "settings": PRIMARY + PROBES + ADDITIONAL,
        "before": sum(x[2] for x in accepted.values()).tolist(),
        "after": sum(x[3] for x in accepted.values()).tolist(),
    }
    save(args.out / "stability.json", report)
    save(
        args.out / "edits.json",
        {
            "input": font_hash,
            "index": 0,
            "gids": list(edits),
            "subset": digest(args.out / "corrected.ttf"),
        },
    )
    print("accepted", len(edits), dict(distribution), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument(
        "--stage",
        type=Path,
        nargs=2,
        action="append",
        metavar=("SOURCE", "EDITS"),
        required=True,
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1:
        p.error("Positive worker count required")
    run(args)


if __name__ == "__main__":
    main()
