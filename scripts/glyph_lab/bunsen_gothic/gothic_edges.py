"""Adjust one edge of a hard-to-read counter, checking both previous proofs."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

if __package__:
    from . import gothic_optical as optical
    from . import gothic_stability as stability
    from .gothic_data import ROOT, digest
    from .gothic_geometry import Outline
    from .gothic_quality import fit_error, render
    from .gothic_repair import Entry, expanded, replace_delta
    from .gothic_screen import (
        SIZES,
        WEIGHTS,
        Enclosures,
        changes,
        columns,
        observed,
        read_screen,
        screen_ids,
    )
    from .gothic_sources import Sources
    from .gothic_spikes import marks
    from .gothic_sweep import faces
else:
    import gothic_optical as optical
    import gothic_stability as stability
    from gothic_data import ROOT, digest
    from gothic_geometry import Outline
    from gothic_quality import fit_error, render
    from gothic_repair import Entry, expanded, replace_delta
    from gothic_screen import (
        SIZES,
        WEIGHTS,
        Enclosures,
        changes,
        columns,
        observed,
        read_screen,
        screen_ids,
    )
    from gothic_sources import Sources
    from gothic_spikes import marks
    from gothic_sweep import faces


@lru_cache(maxsize=1)
def baseline(path):
    return faces(str(path), 0)


def side_shifts(g, reg, ref, affected):
    """Hold the opposite edge still, or shift both sides around the same centre.

    Apply an affine change to every point on this contour, including off-curve
    controls. Limit the change to 20% of its span along one dimension.
    """
    for sl, ring, k, ratio in optical.matched_rings(g, reg, ref, affected):
        lo, hi = ring.min(0), ring.max(0)
        span = hi - lo
        if min(span) < 8 or ratio < 0.20:
            continue
        unit = (ring - lo) / span
        for axis in (0, 1):
            f = unit[:, axis]
            for side, delta in enumerate((1 - f, -f, 1 - 2 * f)):
                for amt in (2, 5, 9, 14, 19):
                    if amt * (2 if side == 2 else 1) > 0.2 * span[axis]:
                        continue
                    shift = np.zeros((len(g.coordinates), 2), dtype=np.float64)
                    shift[sl, axis] = np.rint(delta * amt)
                    yield (k, axis, side, amt), shift


def proposals(e, ref, reg, bad, opening):
    g = e.glyph
    coords = np.asarray(g.coordinates, dtype=np.float64)
    vectors = [
        (tv, expanded(g, tv), 700 if tv.axes["wght"][1] > 0 else 300) for tv in e.moves
    ]
    selection = np.logical_or.reduce([bad[w, s] for w in WEIGHTS for s in (32, 64)])
    for config, d in side_shifts(g, reg, ref, selection):
        if opening:
            d = -d
        k = config[0]
        # A side can be repaired in one master, or consistently in all three.
        trial = deepcopy(g)
        trial.coordinates = GlyphCoordinates((coords + d).astype(int).tolist())
        trial.recalcBounds(None)
        if (
            (g.xMin, g.yMax) == (trial.xMin, trial.yMax)
            and not marks(trial)
            and not Outline(trial).hits()
        ):
            yield (
                (*config, 0),
                Entry(
                    trial,
                    [replace_delta(tv, delta) for tv, delta, _ in vectors],
                    e.metrics,
                ),
            )
        for weight in (300, 700):
            if not (bad[weight, 32][k] or bad[weight, 64][k]):
                continue
            moves = [
                replace_delta(tv, delta + d) if w == weight else tv
                for tv, delta, w in vectors
            ]
            yield (*config, weight), Entry(g, moves, e.metrics)


def improves(old, now):
    if stability.score(old[1], now[1]) is None:
        return False
    return not any(
        stability.conflated(a, b) for a, b in zip(old[0], now[0], strict=True)
    )


def retains(old, now):
    """Do not trade one formerly visible white area for another at a primary size."""
    n = old[1].shape[1]
    return all(
        not ((a != 0) & (b == 0)).any()
        for j, (a, b) in enumerate(zip(old[0], now[0], strict=True))
        if j % n < len(SIZES)
    )


def corrects(ref, actual, j, config, bad, before, opening):
    k, _, _, _, weight = config
    kind = 0 if opening else 1
    for wi, w in enumerate(WEIGHTS):
        if weight and w != weight:
            continue
        for si, size in enumerate(SIZES):
            if size != 16 and bad[w, size][k]:
                counts = changes(observed(ref, actual[w], j, size))
                if counts[kind] < before[wi, si, kind]:
                    return True
    return False


def choose(job):
    proto, path, initial, i, mask, opening = job
    mj, src, fs = optical.fonts(proto, path)
    first = baseline(initial)
    name = src.getGlyphName(i)
    e = Entry(src["glyf"][name], src["gvar"].variations[name], src["hmtx"][name])
    original = render(mj, i, pad=64)
    ref = Enclosures(original, 290)
    base = {w: render(fs[w], i, pad=64) for w in WEIGHTS}
    anchors = {w: render(first[w], i, pad=64) for w in WEIGHTS}
    if fit_error(mask, base[400][64:-64, 64:-64]):
        raise ValueError(f"Incompatible mask for GID {i}")
    before, bad = optical.scan(fs, i, ref, not opening)
    options = list(proposals(e, ref, base[400], bad, opening))
    if not options:
        return i, None
    actual = optical.candidate_faces(src, options)
    results = []
    by_size = before.reshape(len(WEIGHTS), len(SIZES), 2)
    for j, (config, _) in enumerate(options, 1):
        if not corrects(ref, actual, j, config, bad, by_size, opening):
            continue
        after, _ = optical.scan(actual, j, ref, False)
        rank = optical.rank(before, after)
        if rank:
            results.append((-rank, config[3], j, after))
    if not results:
        return i, None
    historical = stability.samples(ref, first, i)
    start = stability.samples(ref, fs, i)
    cache = {}
    for _, _, j, after in sorted(results):
        if not optical.stable(ref, fs, i, actual, j, cache):
            continue
        now = stability.samples(ref, actual, j)
        if (
            not improves(historical, now)
            or not improves(start, now)
            or not retains(start, now)
        ):
            continue
        trial = {w: render(actual[w], j, pad=64) for w in WEIGHTS}
        if any(
            optical.similar(b, trial, original, mask) is None for b in (base, anchors)
        ):
            continue
        config, entry = options[j - 1]
        return i, (
            entry,
            {"config": config, "before": before.tolist(), "after": after.tolist()},
        )
    return i, None


def run(args):
    original = digest(args.initial)
    candidate = digest(args.font)
    src = Sources(args.proto)
    with (
        TTFont(args.initial, fontNumber=0, lazy=True) as first,
        TTFont(args.font, fontNumber=0, lazy=True) as font,
        TTFont(src.mj, lazy=True) as mj,
    ):
        for f in (first, font):
            if f["head"].unitsPerEm != 2048 or f.getGlyphOrder() != mj.getGlyphOrder():
                raise ValueError("Expected matching 2048 UPM IPAmj order")
    base = json.loads((args.screen / "screen.json").read_text())["sources"]["base"]
    _, data = read_screen(
        args.screen,
        screen_ids(src.plan()),
        {"candidate": candidate, "base": base, "source": digest(src.mj)},
    )
    suffix = "_lost" if args.opening else "_merged"
    subset = [
        j
        for j, k in enumerate(columns())
        if k.startswith("candidate_") and "_16_" not in k and k.endswith(suffix)
    ]
    ids = data[data[:, subset].any(axis=1), 0].tolist()
    if not ids:
        raise ValueError("No issues to tune")
    args.out.mkdir(parents=True, exist_ok=False)
    print("selected", len(ids), flush=True)
    masks = optical.targets(args.regular, ids)
    edits = {}
    report = {}
    jobs = (
        (args.proto, args.font, args.initial, i, masks[i], args.opening) for i in ids
    )
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for count, (i, r) in enumerate(pool.map(choose, jobs), 1):
            if r is not None:
                edits[i], report[i] = r
            if count % 64 == 0:
                print(count, len(edits), flush=True)
    if original != digest(args.initial):
        raise ValueError("Initial font changed during edge inspection")
    optical.publish_edits(
        args,
        candidate,
        edits,
        {
            "selected": len(ids),
            "initial": original,
            "opening": args.opening,
            "records": report,
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument(
        "--initial",
        type=Path,
        required=True,
        help="Collection before any optical changes",
    )
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--regular", type=Path, required=True)
    p.add_argument("--screen", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--opening",
        action="store_true",
        help="Reopen narrow counters instead of protecting separating strokes",
    )
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1:
        p.error("Use a positive worker count")
    run(args)


if __name__ == "__main__":
    main()
