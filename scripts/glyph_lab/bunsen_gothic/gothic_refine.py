"""Retry rejected stroke details while protecting local connections, gaps and counters."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

if __package__:
    from . import gothic_edit_cache as cache
    from . import gothic_priors as priors
    from . import gothic_projection as projection
    from . import gothic_rails as rails
    from . import gothic_trials as trials
    from .gothic_challenger import contacts_match, improvement
    from .gothic_contacts import ridge
    from .gothic_crisp import (
        Letter,
        compatible,
        safe_outline,
        screen,
        similar,
        transform,
    )
    from .gothic_data import ROOT, digest
    from .gothic_optical import (
        candidate_faces,
        distances,
        fonts,
        publish_edits,
        targets,
    )
    from .gothic_quality import render, soft_iou
    from .gothic_screen import WEIGHTS, screen_ids
    from .gothic_sources import Sources
    from .gothic_strokes import Plan, Profile
else:
    import gothic_edit_cache as cache
    import gothic_priors as priors
    import gothic_projection as projection
    import gothic_rails as rails
    import gothic_trials as trials
    from gothic_challenger import contacts_match, improvement
    from gothic_contacts import ridge
    from gothic_crisp import (
        Letter,
        compatible,
        safe_outline,
        screen,
        similar,
        transform,
    )
    from gothic_data import ROOT, digest
    from gothic_optical import candidate_faces, distances, fonts, publish_edits, targets
    from gothic_quality import render, soft_iou
    from gothic_screen import WEIGHTS, screen_ids
    from gothic_sources import Sources
    from gothic_strokes import Plan, Profile

CONTACT_RADII = (3.6, 7.5, 12.0, 20.0, 36.0, 48.0)
COUNTER_RADII = (8.0, 16.0, 25.0, 39.0, 59.0, 88.0)
PROFILES = (
    replace(
        Profile(),
        slope=0.128,
        span=5.6,
        longer=1.25,
        drift=1.65,
        along=13.0,
        bend=4.8,
        cap=25.0,
        inset=0.65,
        extension=13.0,
        join=2.9,
        radius=7.7,
        diagonal=0.88,
        ribbon=0.84,
        align=1.4,
    ),
    replace(
        Profile(),
        slope=0.14,
        span=6.2,
        longer=3.4,
        drift=1.8,
        along=13.0,
        bend=4.9,
        extension=13,
        join=2.8,
        align=1.8,
        radius=7.7,
        diagonal=0.835,
        ribbon=0.805,
    ),
    replace(
        Profile(),
        slope=0.10,
        span=5.3,
        longer=0.65,
        drift=1.2,
        along=8.2,
        bend=3.2,
        extension=10.0,
        join=1.9,
        align=1.2,
        radius=8.2,
        diagonal=0.92,
        ribbon=0,
    ),
)


def delta_area(a, b):
    """Look at the bisectors of BOTH masks. Added ink can join, removed ink can split."""
    loss = (a >= 128) & (b < 128)
    gain = (a < 128) & (b >= 128)
    return ((ridge(b) > 18) & loss) | ((ridge(a) > 18) & gain)


def freeze(x, bd, trial, n):
    """Protect neighbouring segments first. If that fails, restore the affected rings."""
    g = x.e.glyph
    if bd is None:
        fields = [delta_area(x.base[w], trial[w]) for w in WEIGHTS]
        region = np.any(fields, axis=0).astype(np.uint8)
        if not region.any():
            diff = cv2.absdiff(x.base[400], trial[400])
            mean = cv2.blur(diff, (9, 9))
            region = (mean > max(55, mean.max() * 0.86)).astype(np.uint8)
        d = distances(g, region)
        radius = CONTACT_RADII[n]
    else:
        region = x.ref.region(bd)
        d = distances(g, region)
        radius = COUNTER_RADII[n]
    sl = d <= radius
    if n >= 3 or not (sl & ~x.fixed).any():
        start = 0
        for i, end in enumerate(g.endPtsOfContours):
            ss = slice(start, end + 1)
            if sl[ss].any():
                sl[ss] = True
            start = end + 1
    if not (sl & ~x.fixed).any():
        return False
    x.fixed |= sl
    return True


def propose(x):
    g = x.e.glyph
    if x.projection:
        delta = x.projection.move(x.profile, x.fixed)
        return projection.translate(x.e, x.shifts, delta)
    x.plan = Plan(g, x.shifts, PROFILES[x.profile], x.fixed)
    x.use = compatible(x.plan, set(x.plan.changed))
    if not x.use:
        return
    e = transform(x.e, x.plan, x.use)
    if e and safe_outline(g, e.glyph):
        return e


def check(x, e, fs, j, n):
    trial = {w: render(fs[w], j, pad=64) for w in WEIGHTS}
    s = similar(x.base, trial, x.original, x.target)
    if s is None or not contacts_match(x.original, x.base, trial):
        x.reasons["fit"] += 1
        return freeze(x, None, trial, n)
    regular = trial[400][64:-64, 64:-64]
    if x.projection:
        guide = soft_iou(x.projection.guide, regular)
        if guide <= x.projection.before + 0.00001:
            x.reasons["guide"] += 1
            return False
        s.update(guide_iou=[x.projection.before, guide])
    b = priors.style(regular)
    gain = improvement(x.before, b, x.expected)
    if gain is None or gain < 0.15:
        x.reasons["style"] += 1
        return False
    if x.protected is not None and not rails.boxes.preserved(
        x.protected, x.base, trial
    ):
        x.reasons["counters"] += 1
        return False
    total, bad = screen(x.ref, x.fs, x.gid, fs, j, x.cache)
    if bad.any():
        x.reasons["screen"] += 1
        return freeze(x, bad, trial, n)
    if (total > 0).any():
        x.reasons["aggregate"] += 1
        return False
    score = gain - min(0, total[0].sum()) * 0.45
    if x.chosen is None or score > x.chosen[1]["score"]:
        s.update(
            profile=x.profile,
            fixed=int(x.fixed.sum()),
            score=float(score),
            before=x.before.tolist(),
            after=b.tolist(),
            expected=x.expected.tolist(),
            screen_delta=total.tolist(),
        )
        x.chosen = (e, s)
    return False


def process(proto, font, rows, protect=False):
    mj, src, fs = fonts(proto, font)
    samples = []
    for gid, mask, expected, guide in rows:
        x = Letter(mj, src, fs, gid, mask)
        x.before = priors.style(x.base[400][64:-64, 64:-64])
        x.expected = expected
        x.protected = (
            rails.boxes.profiles.rectangles(x.original[64:-64, 64:-64])
            if protect
            else None
        )
        x.projection = projection.Projection(x, guide) if guide is not None else None
        samples.append(x)
    profiles = projection.STRENGTHS if samples[0].projection else PROFILES
    for k in range(len(profiles)):
        current = [x for x in samples if not x.chosen or x.chosen[1]["score"] < 1.5]
        for x in current:
            x.profile = k
            x.fixed = np.zeros(len(x.e.glyph.coordinates), bool)
        for n in range(len(CONTACT_RADII)):
            trials = [(x, entry) for x in current if (entry := propose(x))]
            if not trials:
                break
            actual = candidate_faces(src, trials)
            current = [
                x for j, (x, e) in enumerate(trials, 1) if check(x, e, actual, j, n)
            ]
    return [(x.gid, x.chosen, x.reasons) for x in samples]


def worker(job):
    proto, font, ids, masks, expected, guides, folder, key, mode, protect = job

    def run_batch():
        if mode:
            return rails.process(
                proto,
                font,
                zip(ids, masks, expected, strict=True),
                mode=mode,
            )
        return process(
            proto, font, zip(ids, masks, expected, guides, strict=True), protect
        )

    if folder is None:
        return run_batch()
    path = folder / f"{ids[0]:05d}-{key}.npz"
    if not path.exists():
        results = run_batch()
        _, src, _ = fonts(proto, font)
        cache.store(path, key, results, src)
    return cache.load(path, key, ids)


def describe(job):
    cv2.setNumThreads(1)
    mj, ids = job
    face = ft.Face(str(mj))
    return np.stack([priors.features(render(face, i)) for i in ids])


def signature(args, mj):
    version = {
        "optical": cache.signature(digest(args.font), mj),
        "prior": priors.version(args.data),
        "training": digest(args.priors),
        "code": digest(Path(__file__)),
        "selection": digest(Path(__file__).with_name("gothic_challenger.py")),
        "grouping": digest(Path(__file__).with_name("gothic_bench.py")),
    }

    if args.protect_counters:
        version.update(
            protected=True,
            profiles=digest(Path(rails.boxes.profiles.__file__)),
            boxes=digest(Path(rails.boxes.__file__)),
        )
    if args.mode:
        version.update(
            projection=digest(Path(projection.__file__)),
            mode=args.mode,
            sides=digest(Path(rails.__file__)),
            boxes=digest(Path(rails.boxes.__file__)),
            profiles=digest(Path(rails.boxes.profiles.__file__)),
            turns=digest(Path(rails.turns.__file__)),
            fair=digest(Path(rails.fair.__file__)),
            splice=digest(Path(__file__).with_name("gothic_splice.py")),
            parts=digest(Path(__file__).with_name("gothic_parts.py")),
        )
    if args.guide:
        version.update(
            projection=digest(Path(projection.__file__)),
            guidance=digest(args.guide / "predictions.json"),
            trials=digest(Path(trials.__file__)),
        )
    return version


def guidance(path, src, ids):
    """Require a complete checked prediction for the requested set; never mix GIDs."""
    pending = set(ids)
    out = {}
    for chunk, batch in trials.read(path, src):
        for i, guide in zip(chunk.gids, batch["pred"], strict=True):
            if i in pending:
                if i in out:
                    raise ValueError("Duplicate projection guide")
                out[i] = guide.copy()
    if set(out) != pending:
        raise ValueError("Missing projection guide")
    return out


def run(args):
    start = time.monotonic()
    src = Sources(args.proto)
    ids = screen_ids(src.plan())
    if args.gids:
        want = set(args.gids)
        if not want <= set(ids) or len(want) != len(args.gids):
            raise ValueError("Expected distinct generated MJ glyphs")
        ids = [i for i in ids if i in want]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        raise ValueError("Empty selection")
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        raise ValueError("Use an empty output folder")
    if args.cache:
        if args.cache.resolve() == args.out.resolve():
            raise ValueError("Keep cache separate from output")
        args.cache.mkdir(parents=True, exist_ok=True)
    version = signature(args, src.mj)
    code = hashlib.sha256(json.dumps(version, sort_keys=True).encode()).hexdigest()
    model = priors.restore(args.data, args.priors)
    masks = targets(args.regular, ids)
    guides = guidance(args.guide, src, ids) if args.guide else None
    edits = {}
    records = {}
    retries = Counter()
    print("selected", len(ids), flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        parts = ((src.mj, b) for b in itertools.batched(ids, 96))
        expected = model.predict(np.vstack(list(pool.map(describe, parts))))
        if (
            expected.shape != (len(ids), len(priors.FIELDS))
            or not np.isfinite(expected).all()
        ):
            raise ValueError("Invalid style estimates")

        def jobs():
            for k in range(0, len(ids), 12):
                b = ids[k : k + 12]
                target = [masks.pop(i) for i in b]
                prior = expected[k : k + len(b)]
                extra = (
                    [guides.pop(i) for i in b]
                    if guides is not None
                    else [None] * len(b)
                )
                key = None
                if args.cache:
                    token = hashlib.sha256(prior.tobytes()).hexdigest()
                    key = cache.key_for([code, token], b, target)
                yield (
                    args.proto,
                    args.font,
                    b,
                    target,
                    prior,
                    extra,
                    args.cache,
                    key,
                    args.mode,
                    args.protect_counters,
                )

        count = 0
        for blocks in itertools.batched(jobs(), args.workers * 12):
            for batch in pool.map(worker, blocks):
                for i, choice, hist in batch:
                    if i != ids[count]:
                        raise ValueError("Bad refine order")
                    count += 1
                    if choice:
                        edits[i], records[i] = choice
                    retries.update(hist)
            print(count, len(edits), round(time.monotonic() - start, 1), flush=True)
    if count != len(ids) or version != signature(args, src.mj):
        raise ValueError("Inconsistent refinement inputs")
    publish_edits(
        args,
        version["optical"]["input"],
        edits,
        {
            "selected": count,
            "records": records,
            "retries": dict(retries),
            "fields": priors.FIELDS,
            "implementation": version,
        },
        placement="fixed-origin",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--priors", type=Path, required=True)
    p.add_argument("--regular", type=Path, required=True)
    method = p.add_mutually_exclusive_group()
    method.add_argument(
        "--parallel-sides",
        dest="mode",
        action="store_const",
        const="sides",
        help="Fit one side of a stem using the opposite edge as a reference",
    )
    method.add_argument(
        "--square-counters",
        dest="mode",
        action="store_const",
        const="boxes",
        help="Fit rectangular white interiors confirmed by IPAmj",
    )
    method.add_argument(
        "--tangents",
        dest="mode",
        action="store_const",
        const="turns",
        help="Intersect short bevels using the two neighbouring tangents",
    )
    method.add_argument(
        "--smooth-curves",
        dest="mode",
        action="store_const",
        const="curves",
        help="Reduce tangent jumps at shallow joins while preserving sharp corners",
    )
    method.add_argument(
        "--guide",
        type=Path,
        help="Constrain existing points using a gothic_trials prediction",
    )
    p.add_argument(
        "--protect-counters",
        action="store_true",
        help="Protect previously squared apertures during a guided pass",
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--cache", type=Path)
    p.add_argument("--binary", type=Path)
    select = p.add_mutually_exclusive_group()
    select.add_argument("--limit", type=int)
    select.add_argument("--gids", nargs="+", type=int)
    args = p.parse_args()
    if args.protect_counters and not args.guide:
        p.error("--protect-counters needs --guide")
    if args.workers < 1 or (args.limit is not None and args.limit <= 0):
        p.error("Use positive workers and limit")
    cv2.setNumThreads(1)
    run(args)


if __name__ == "__main__":
    main()
