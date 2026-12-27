"""Admit a replacement MJ outline only after comparing its saved variable font with the proof."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from . import gothic_edit_cache as cache
    from . import gothic_trial_fit as fitting
    from . import gothic_variable as variable
    from .gothic_bench import grouping
    from .gothic_contacts import assign
    from .gothic_crisp import (
        PROFILES,
        Letter,
        compatible,
        safe_outline,
        screen,
        similar,
        transform,
    )
    from .gothic_data import ROOT, digest, save
    from .gothic_motion import variations
    from .gothic_optical import candidate_faces, fonts, publish_edits, targets
    from .gothic_priors import FIELDS, style
    from .gothic_quality import components, fit_error, render
    from .gothic_repair import Entry, expanded
    from .gothic_screen import WEIGHTS, screen_ids
    from .gothic_sources import Sources
    from .gothic_strokes import Plan
else:
    import gothic_edit_cache as cache
    import gothic_trial_fit as fitting
    import gothic_variable as variable
    from gothic_bench import grouping
    from gothic_contacts import assign
    from gothic_crisp import (
        PROFILES,
        Letter,
        compatible,
        safe_outline,
        screen,
        similar,
        transform,
    )
    from gothic_data import ROOT, digest, save
    from gothic_motion import variations
    from gothic_optical import candidate_faces, fonts, publish_edits, targets
    from gothic_priors import FIELDS, style
    from gothic_quality import components, fit_error, render
    from gothic_repair import Entry, expanded
    from gothic_screen import WEIGHTS, screen_ids
    from gothic_sources import Sources
    from gothic_strokes import Plan


# Reduce absolute distance to a character-specific prior. One unit is roughly
# one validation error in each quantity. Avoid penalizing genuine stroke contrast.
SCALES = np.array([0.05, 1.2, 1.4, 0.05, 0.6, 0.012, 0.014])
IMPORTANCE = np.array([0.8, 0.60, 0.45, 1.10, 0.50, 0.25, 0.40])


def improvement(old, new, expect):
    metrics = np.array([old, new, expect], float)
    if metrics.shape != (3, len(FIELDS)) or not np.isfinite(metrics).all():
        raise ValueError("Expected seven finite measurements for each outline")
    # A few extra corners must not hide damage to long stems or stroke weight.
    gains = np.abs(old - expect) - np.abs(new - expect)
    if (
        new[3] > old[3] + 0.02
        or gains[0] < -0.024
        or gains[1] < -0.72
        or gains[2] < -0.95
        or gains[4] < -0.51
        or gains[5] < -0.007
        or gains[6] < -0.008
    ):
        return None
    return float((np.clip(gains / SCALES, -2, 2) * IMPORTANCE).sum())


def contacts_match(source, base, trial):
    regions = components(source, False)
    for w in WEIGHTS:
        before = assign(regions, base[w])
        after = assign(regions, trial[w])
        if grouping(before) != grouping(after):
            return False
    return True


def rebuild(letter, g, d):
    old = letter.e.glyph
    if old.numberOfContours != g.numberOfContours:
        return None, "contours"
    if not safe_outline(old, g):
        return None, "bounds"
    moves, stats = variations(g, d)
    if len(moves) != 2:
        return None, "motion"
    e = Entry(g, moves, (letter.e.metrics[0], g.xMin))
    shifts = np.stack([expanded(g, tv) for tv in moves])
    plan = Plan(g, shifts, PROFILES[0])
    use = compatible(plan, set(plan.changed))
    if use:
        e = transform(e, plan, use)
    if e is None or not safe_outline(old, e.glyph):
        return None, "drawing"
    return e, stats


def check(letter, actual, j, target, expect):
    trial = {w: render(actual[w], j, pad=64) for w in WEIGHTS}
    info = similar(letter.base, trial, letter.original, letter.target)
    regular = trial[400][64:-64, 64:-64]
    if info is None or fit_error(target, regular):
        return None, "fit"
    if not contacts_match(letter.original, letter.base, trial):
        return None, "contacts"
    before = style(letter.base[400][64:-64, 64:-64])
    after = style(regular)
    gain = improvement(before, after, expect)
    if gain is None or gain < 0:
        return None, "style"
    total, bad = screen(letter.ref, letter.fs, letter.gid, actual, j, letter.cache)
    if bad.any() or (total > 0).any():
        return None, "screen"
    if gain < 0.30 and not (total[0] < 0).any():
        return None, "marginal"
    info.update(
        score=round(gain, 6),
        before=before.round(6).tolist(),
        after=after.round(6).tolist(),
        expected=expect.tolist(),
        screen_delta=total.tolist(),
    )
    return info, None


def evaluate(proto, font, rows):
    mj, src, fs = fonts(proto, font)
    trials = []
    meta = []
    choices = {}
    skipped = {}
    for gid, mask, target, expect, g, d in rows:
        letter = Letter(mj, src, fs, gid, mask)
        entry, reason = rebuild(letter, g, d)
        if entry is None:
            skipped[gid] = reason
            continue
        trials.append((letter, entry))
        meta.append((target, expect, reason))
    if trials:
        actual = candidate_faces(src, trials)
        for j, ((letter, entry), (target, expect, stats)) in enumerate(
            zip(trials, meta, strict=True), 1
        ):
            record, problem = check(letter, actual, j, target, expect)
            if record is None:
                skipped[letter.gid] = problem
            else:
                record["motion"] = stats
                choices[letter.gid] = (entry, record)
    return [
        (
            gid,
            choices.get(gid),
            Counter([skipped[gid]]) if gid in skipped else Counter(),
        )
        for gid, *_ in rows
    ]


def worker(job):
    proto, font, rows, folder, key = job
    if folder is None:
        return evaluate(proto, font, rows)
    ids = [r[0] for r in rows]
    path = folder / f"{ids[0]:05d}-{key}.npz"
    if not path.exists():
        choices = evaluate(proto, font, rows)
        _, src, _ = fonts(proto, font)
        cache.store(path, key, choices, src)
    return cache.load(path, key, ids)


def motion_args(args):
    return argparse.Namespace(
        out=args.trials,
        device=args.device,
        motion=args.motion,
        binary=args.motion_binary,
    )


def signature(args):
    root = Path(__file__).parent
    parts = (
        "challenger",
        "trial_fit",
        "variable",
        "motion",
        "bench",
        "priors",
        "style",
    )
    return {
        "source": cache.signature(digest(args.font), Sources(args.proto).mj),
        "code": {part: digest(root / f"gothic_{part}.py") for part in parts},
        "fit": digest(args.trials / "regular.json"),
        "model": digest(args.motion),
        "binary": digest(args.motion_binary),
        "motion": {
            p.name: digest(p)
            for p in sorted((args.trials / "motion").glob("axis-*.npz"))
        },
    }


def jobs(args, info, masks, version):
    def rows():
        with TTFont(args.trials / "Regular.ttf", lazy=True) as font:
            mv = variable.jobs(motion_args(args), font)
            results = fitting.records(args.trials, info)
            for j, ((i, g, d), (gid, target, expect)) in enumerate(
                zip(mv, results, strict=True), 1
            ):
                if i != j:
                    raise ValueError("Incorrect motion index")
                if gid in masks:
                    yield gid, masks.pop(gid), target, expect, g, d.copy()

    for batch in itertools.batched(rows(), 24):
        key = None
        if args.cache:
            ids = [r[0] for r in batch]
            key = cache.key_for(version, ids, [r[1] for r in batch])
        yield args.proto, args.font, batch, args.cache, key
    if masks:
        raise ValueError("Missing trial glyphs")


def run(args):
    start = time.monotonic()
    info = fitting.verify(args.trials)
    ids = info["gids"]
    if not set(ids) <= set(screen_ids(Sources(args.proto).plan())):
        raise ValueError("Expected generated MJ ideographs")
    if args.gids:
        want = set(args.gids)
        if not want <= set(ids):
            raise ValueError("Missing trials for requested glyphs")
        ids = [i for i in ids if i in want]
    if args.limit:
        ids = ids[: args.limit]
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        raise ValueError("Use an empty output directory")
    if args.cache:
        if args.cache.resolve() == args.out.resolve():
            raise ValueError("Separate cache and output directories")
        args.cache.mkdir(parents=True, exist_ok=True)
    version = signature(args)
    masks = targets(args.regular, ids)
    edits = {}
    records = {}
    hist = Counter()
    print("trials", len(ids), flush=True)
    pending = jobs(
        args,
        info,
        masks,
        hashlib.sha256(json.dumps(version, sort_keys=True).encode()).hexdigest(),
    )
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        processed = 0
        for blocks in itertools.batched(pending, args.workers * 6):
            for batch in pool.map(worker, blocks):
                for i, choice, reasons in batch:
                    if ids[processed] != i:
                        raise ValueError("Unexpected trial order")
                    processed += 1
                    hist.update(reasons)
                    if choice:
                        edits[i], records[i] = choice
            print(
                processed,
                len(edits),
                dict(hist),
                round(time.monotonic() - start, 1),
                flush=True,
            )
    if (
        processed != len(ids)
        or signature(args) != version
        or fitting.verify(args.trials) != info
    ):
        raise ValueError("Inconsistent trial inputs")
    report = {
        "selected": len(ids),
        "records": records,
        "rejected": hist,
        "fields": FIELDS,
        "inputs": version,
    }
    if not edits:
        save(args.out / "review.json", {**report, "failed": {}})
        raise ValueError("No alternative outperformed the current proof")
    publish_edits(
        args, version["source"]["input"], edits, report, placement="fixed-origin"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--regular", type=Path, required=True)
    p.add_argument("--trials", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--motion", type=Path, default=variable.vf.CKPT)
    p.add_argument("--motion-binary", type=Path, default=variable.vf.GLYPH_MOTION)
    p.add_argument("--device", choices=("wgpu", "flex"), default="flex")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--binary", type=Path)
    p.add_argument("--cache", type=Path)
    select = p.add_mutually_exclusive_group()
    select.add_argument("--limit", type=int)
    select.add_argument("--gids", nargs="+", type=int)
    args = p.parse_args()
    if args.workers < 1 or (args.limit is not None and args.limit <= 0):
        p.error("Use positive workers and limit")
    cv2.setNumThreads(1)
    run(args)


if __name__ == "__main__":
    main()
