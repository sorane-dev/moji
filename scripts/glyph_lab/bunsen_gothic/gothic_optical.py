"""Try local optical adjustments on a checked Gothic collection and audit each accepted edit."""

from __future__ import annotations

import argparse
import io
import json
import math
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

if __package__:
    from .gothic_data import ROOT, digest, save
    from .gothic_geometry import Outline
    from .gothic_quality import components, fit_error, ink, render, soft_iou
    from .gothic_regular import validate
    from .gothic_repair import (
        Entry,
        errors,
        expanded,
        inspect_subset,
        replace_delta,
        save_subset,
    )
    from .gothic_screen import (
        SIZES,
        WEIGHTS,
        Enclosures,
        changes,
        columns,
        observed,
        problem_areas,
        read_screen,
        screen_ids,
    )
    from .gothic_sources import Sources
    from .gothic_spikes import marks
    from .gothic_sweep import faces
else:
    from gothic_data import ROOT, digest, save
    from gothic_geometry import Outline
    from gothic_quality import components, fit_error, ink, render, soft_iou
    from gothic_regular import validate
    from gothic_repair import (
        Entry,
        errors,
        expanded,
        inspect_subset,
        replace_delta,
        save_subset,
    )
    from gothic_screen import (
        SIZES,
        WEIGHTS,
        Enclosures,
        changes,
        columns,
        observed,
        problem_areas,
        read_screen,
        screen_ids,
    )
    from gothic_sources import Sources
    from gothic_spikes import marks
    from gothic_sweep import faces

# A candidate has to improve at a requested size without making the secondary
# checks worse. Measurements on other sizes/offsets can be run independently.
STRESS = tuple((s, 0) for s in (24, 20, 28, 36, 40, 48, 56, 72)) + tuple(
    (s, x) for s in (16, 24, 32, 40, 48, 64) for x in (-21, 21)
)


def scan(fs, gid, ref, divide):
    scores = []
    bad = {}
    for w in WEIGHTS:
        for size in SIZES:
            ids = observed(ref, fs[w], gid, size)
            scores.extend(changes(ids))
            bad[w, size] = problem_areas(ids, divide)
    return np.array(scores), bad


def clearance(width, height, ratio):
    """Increase the aperture toward the measured IPAex inner-area ratio.
    Solve (w + 2d) (h + 2d) = gain w h, limiting both the area and the offset.
    """
    if min(width, height) < 0.5 or not 0 < ratio < 0.82:
        return 0.0
    gain = min(2.5, 0.82 / ratio)
    d = (
        math.sqrt((width - height) ** 2 + 4 * gain * width * height) - width - height
    ) / 4.0
    return min(d, 2.1) if d >= 0.125 else 0.0


def matched_rings(g, reg, ref, affected):
    """Pair white rings with the original IPAmj component and its relative size."""
    labels, areas = components(reg, True)
    paired = ref.match(labels, 290, 256)
    lookup = {int(hole): j for j, hole in enumerate(paired) if hole and affected[j]}
    pts = np.array(g.coordinates, dtype=np.float64)
    projected = pts * np.array([0.125, -0.125]) + np.array([64, 290])
    start = 0
    for end in g.endPtsOfContours:
        sl = slice(start, end + 1)
        start = end + 1
        ring = pts[sl]
        u, v = ring.T
        if (u @ np.roll(v, -1) - v @ np.roll(u, -1)) <= 0:
            continue
        pixels = np.rint(projected[sl]).astype(np.int32)
        x, y, w, h = cv2.boundingRect(pixels)
        if x < 0 or y < 0 or x + w > 384 or y + h > 384:
            continue
        inside = cv2.fillPoly(np.zeros((h, w), np.uint8), [pixels - (x, y)], 1)
        found = np.bincount(
            (labels[y : y + h, x : x + w] * inside).ravel(), minlength=2
        )
        key = int(found[1:].argmax() + 1)
        if not found[key] or key not in lookup:
            continue
        idx = lookup[key]
        yield sl, ring, idx, areas[key - 1] / ref.areas[idx]


def correction(g, reg, ref, affected, divide):
    """Return per-point displacements of the selected white rings only."""
    delta = np.zeros((len(g.coordinates), 2), dtype=np.float64)
    for sl, ring, _, ratio in matched_rings(g, reg, ref, affected):
        lo, hi = ring.min(0), ring.max(0)
        width, height = (hi - lo) / 8.0
        if divide:
            # A separating stroke may vanish at 16px. Only take space from
            # well-preserved counters and check the rendered result at each size.
            d = -min(1.55, 0.1 * min(width, height), max(0, ratio - 0.42) * 6.0)
        else:
            d = clearance(width, height, ratio)
        if not d:
            continue
        unit = (ring - (lo + hi) * 0.5) / np.maximum((hi - lo) * 0.5, 1.0)
        delta[sl] = unit * (8 * d)
    return delta if delta.any() else None


def distances(g, region):
    """Include long segments crossing a region, even when both endpoints are outside it."""
    pts = np.array(g.coordinates, dtype=np.float64) * np.array(
        [0.125, -0.125]
    ) + np.array([64, 290])
    adj = np.arange(len(pts)) + 1
    adj[g.endPtsOfContours] = np.r_[0, np.asarray(g.endPtsOfContours[:-1]) + 1]
    t = np.linspace(0.0, 1.0, 41)[None, :, None]
    sample = pts[:, None, :] * (1.0 - t) + pts[adj, None, :] * t
    dist = cv2.distanceTransform((region == 0).astype(np.uint8), cv2.DIST_L2, 5)
    ij = np.rint(sample - 0.5).astype(np.int32).clip(0, 383)
    nearest = dist[ij[:, :, 1], ij[:, :, 0]].min(axis=1)
    return np.minimum(nearest, nearest[np.argsort(adj)])


def taper(distance, strength, radius):
    if distance is None or not strength:
        return 1.0
    t = np.clip((distance - radius * 0.3) / (0.7 * radius), 0, 1)
    return (1.0 - strength * (1.0 - t * t * (3.0 - 2.0 * t)))[:, None]


def tuning_sizes(divide, individual):
    if divide:
        return SIZES if individual else (16,)
    return (32, 64)


def variants(e, ref, reg, bad, divide, individual):
    g = e.glyph
    sizes = tuning_sizes(divide, individual)
    targets = {
        w: np.logical_or.reduce([bad[w, size] for size in sizes]) for w in WEIGHTS
    }
    selected = np.any(np.stack(list(targets.values())), axis=0)
    if not selected.any():
        return
    delta = correction(g, reg, ref, selected, divide)
    near = {
        w: distances(g, ref.region(targets[w])) for w in (300, 700) if targets[w].any()
    }
    moves = [
        (tv, expanded(g, tv), 700 if tv.axes["wght"][1] > 0 else 300) for tv in e.moves
    ]
    gains = (
        (0.0, 0.3, 0.6, 1.0, 1.35) if divide and individual else (0.0, 0.6, 1.0, 1.35)
    )
    for gain in gains:
        if not gain:
            trial = g
        elif delta is not None:
            trial = deepcopy(g)
            coords = np.rint(np.asarray(g.coordinates, dtype=np.float64) + delta * gain)
            trial.coordinates = GlyphCoordinates(coords.astype(int).tolist())
            trial.recalcBounds(None)
            if (
                (g.xMin, g.yMax) != (trial.xMin, trial.yMax)
                or marks(trial)
                or Outline(trial).hits()
            ):
                continue
        else:
            continue
        for strength, radius in ((0.0, 0), (0.72, 8), (1.0, 12)):
            if not gain and not strength:
                continue
            if strength and not near:
                continue
            vs = [
                replace_delta(tv, d * taper(near.get(w), strength, radius))
                if gain or w in near
                else tv
                for tv, d, w in moves
            ]
            yield (gain, strength, radius), Entry(trial, vs, e.metrics)


def candidate_faces(templ, options):
    stream = io.BytesIO()
    save_subset({j: e for j, (_, e) in enumerate(options)}, templ, stream)
    blob = stream.getvalue()
    subset = {}
    for w in WEIGHTS:
        face = ft.Face.from_bytes(blob)
        face.set_var_design_coords([w])
        subset[w] = face
    return subset


def rank(before, after):
    """Never offset a lost or merged area with a gain at another size or weight."""
    diff = before - after
    if (diff < 0).any() or not diff.any():
        return 0
    return int(diff.reshape(3, 3, 2).sum(axis=(0, 2)) @ np.array([1, 4, 5]))


def similar(base, trial, original, target):
    if fit_error(target, trial[400][64:-64, 64:-64]) or validate(
        original[64:-64, 64:-64], trial[400][64:-64, 64:-64]
    ):
        return None
    if fit_error(base[400], trial[400]) or fit_error(trial[400], base[400]):
        return None
    a, b = ({w: ink(m) for w, m in samples.items()} for samples in (base, trial))
    if any(abs(b[w] - b[400]) < 0.58 * abs(a[w] - a[400]) for w in (300, 700)):
        return None
    mass = [b[w] / a[w] for w in WEIGHTS]
    similarity = [soft_iou(base[w], trial[w]) for w in WEIGHTS]
    if min(similarity) < 0.95 or min(mass) < 0.96 or max(mass) > 1.03:
        return None
    return mass, similarity


def stable(ref, old, gid, new, j, cache):
    for size, dx in STRESS:
        for w in WEIGHTS:
            key = w, size, dx
            if key not in cache:
                cache[key] = changes(observed(ref, old[w], gid, size, dx))
            value = changes(observed(ref, new[w], j, size, dx))
            if any(a > b for a, b in zip(value, cache[key], strict=True)):
                return False
    return True


@lru_cache(maxsize=1)
def fonts(proto, path):
    cv2.setNumThreads(1)
    return (
        ft.Face(str(Sources(proto).mj)),
        TTFont(path, fontNumber=0, lazy=True),
        faces(str(path), 0),
    )


def choose(job):
    proto, path, i, mask, divide, individual = job
    mj, src, fs = fonts(proto, path)
    name = src.getGlyphName(i)
    e = Entry(src["glyf"][name], src["gvar"].variations[name], src["hmtx"][name])
    if (
        e.glyph.xMin != e.metrics[1]
        or e.glyph.numberOfContours <= 0
        or src["head"].unitsPerEm != 2048
    ):
        raise ValueError(f"Expected a generated 2048 UPM outline at GID {i}")
    original = render(mj, i, pad=64)
    ref = Enclosures(original, 290)
    base = {w: render(fs[w], i, pad=64) for w in WEIGHTS}
    if fit_error(mask, base[400][64:-64, 64:-64]):
        raise ValueError(f"Incompatible fitted mask at GID {i}")
    before, bad = scan(fs, i, ref, divide)
    # A change to one small counter should not prevent another counter in the
    # same glyph from being repaired. Process the most widely lost ones first.
    sizes = tuning_sizes(divide, individual)
    priority = np.sum([bad[w, s] for w in WEIGHTS for s in sizes], axis=0)
    order = (
        sorted(
            np.flatnonzero(priority), key=lambda k: (-int(priority[k]), ref.areas[k])
        )
        if individual
        else [None]
    )
    current = before
    reg = base[400]
    history = []
    cache = {}
    for k in order:
        local = (
            bad
            if k is None
            else {t: ids & (np.arange(ref.count) == k) for t, ids in bad.items()}
        )
        options = list(variants(e, ref, reg, local, divide, individual))
        if not options:
            continue
        actual = candidate_faces(src, options)
        scored = []
        for j, (settings, _) in enumerate(options, 1):
            after, problems = scan(actual, j, ref, divide)
            score = rank(current, after)
            if not score or (
                individual
                and any((problems[key] & ~bad[key]).any() for key in problems)
            ):
                continue
            trial = {w: render(actual[w], j, pad=64) for w in WEIGHTS}
            check = similar(base, trial, original, mask)
            if check is None:
                continue
            mass, overlap = check
            scored.append(
                (-score, -sum(overlap), j, settings, mass, overlap, after, problems)
            )
        for _, _, j, settings, mass, overlap, counts, problems in sorted(scored):
            if stable(ref, fs, i, actual, j, cache):
                e = options[j - 1][1]
                history.append([int(k), *settings] if individual else settings)
                current, bad = counts, problems
                reg = render(actual[400], j, pad=64)
                stats = {"mass": mass, "iou": overlap}
                break
    if not history:
        return i, None
    stats.update(
        config=history if individual else history[0],
        before=before.tolist(),
        after=current.tolist(),
    )
    return i, (e, stats)


def select(folder, proto, path, divide, individual):
    report = json.loads((folder / "screen.json").read_text())
    source = Sources(proto)
    hashes = {
        "candidate": digest(path),
        "source": digest(source.mj),
        "base": report["sources"]["base"],
    }
    _, values = read_screen(folder, screen_ids(source.plan()), hashes)
    fields = [
        f"candidate_{w}_{s}_{kind}"
        for w in WEIGHTS
        for s in tuning_sizes(divide, individual)
        for kind in (("merged",) if divide else ("lost", "merged"))
    ]
    wanted = [columns().index(name) for name in fields]
    return values[values[:, wanted].any(axis=1), 0].tolist()


def targets(root, ids):
    """Reuse the fixed prediction masks of the Regular fit. The original model's
    failed entries have no mask, so prefer the verified alternate in rescues.
    """
    want = set(ids)
    out = {}
    for folder in ("fits", "rescues"):
        for path in sorted((root / folder).glob("general-*.npz")):
            with np.load(path, allow_pickle=False) as archive:
                positions = [
                    (j, int(i)) for j, i in enumerate(archive["gids"]) if i in want
                ]
                if positions:
                    masks = archive["masks"]
                    if masks.shape[1:] != (256, 256) or masks.dtype != np.uint8:
                        raise ValueError("Invalid mask data")
                    for j, i in positions:
                        if masks[j].any():
                            if i in out:
                                raise ValueError("Conflicting masks")
                            out[i] = masks[j].copy()
    if set(out) != want:
        raise ValueError("Missing fitted mask")
    return out


def run(args):
    start = time.monotonic()
    font_hash = digest(args.font)
    ids = select(args.screen, args.proto, args.font, args.divide, args.individual)
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        raise ValueError("No issues to tune")
    args.out.mkdir(parents=True, exist_ok=False)
    print("selected", len(ids), flush=True)
    masks = targets(args.regular, ids)
    edits = {}
    records = {}
    jobs = (
        (args.proto, args.font, i, masks[i], args.divide, args.individual) for i in ids
    )
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for count, (i, out) in enumerate(pool.map(choose, jobs, chunksize=4), 1):
            if out:
                edits[i], records[i] = out
            if count % 256 == 0:
                print(count, len(edits), round(time.monotonic() - start, 1), flush=True)
    publish_edits(
        args,
        font_hash,
        edits,
        {
            "selected": len(ids),
            "divide": args.divide,
            "individual": args.individual,
            "records": records,
        },
    )


def publish_edits(args, font_hash, edits, report, *, placement="fixed-bounds"):
    """Keep only corrections that also pass the native and raster subset checks."""
    if not edits:
        raise ValueError("No improvement survived rendering checks")
    failed = {}
    with (
        TTFont(args.font, fontNumber=0, lazy=True) as templ,
        tempfile.TemporaryDirectory(dir=args.out) as td,
    ):
        path = Path(td) / "trial.ttf"
        save_subset(edits, templ, path)
        results = inspect_subset(path, args.out, args.workers, args.binary)
        for j, i in enumerate(list(edits), 1):
            geo, px, _ = results[j]
            if errors(geo, px):
                failed[i] = sorted(errors(geo, px))
                del edits[i]
        if not edits or digest(args.font) != font_hash:
            raise ValueError("No valid edits or changed input")
        save_subset(edits, templ, args.out / "corrected.ttf")
    save(
        args.out / "review.json",
        {**report, "failed": failed},
    )
    save(
        args.out / "edits.json",
        {
            "input": font_hash,
            "index": 0,
            "placement": placement,
            "gids": list(edits),
            "subset": digest(args.out / "corrected.ttf"),
        },
    )
    print(
        "accepted",
        len(edits),
        "discarded",
        dict(Counter(k for v in failed.values() for k in v)),
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--regular", type=Path, required=True)
    p.add_argument("--screen", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--individual",
        action="store_true",
        help="Try repairs one counter at a time",
    )
    p.add_argument(
        "--divide",
        action="store_true",
        help="Protect separating strokes at 16px (16/32/64px with --individual)",
    )
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int)
    args = p.parse_args()
    if args.workers < 1 or args.limit is not None and args.limit < 1:
        p.error("Use positive workers and limit")
    run(args)


if __name__ == "__main__":
    main()
