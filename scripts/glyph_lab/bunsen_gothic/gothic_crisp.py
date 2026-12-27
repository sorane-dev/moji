"""Straighten generated MJ glyphs, retaining only safe contours across the weight axis."""

from __future__ import annotations

import argparse
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

if __package__:
    from . import gothic_edit_cache as cache
    from .gothic_contacts import ridge
    from .gothic_data import ROOT, digest
    from .gothic_geometry import Outline
    from .gothic_optical import (
        candidate_faces,
        distances,
        fonts,
        matched_rings,
        publish_edits,
        targets,
    )
    from .gothic_quality import (
        compare_components,
        components,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from .gothic_regular import validate
    from .gothic_repair import Entry, expanded, replace_delta
    from .gothic_screen import (
        WEIGHTS,
        Enclosures,
        changes,
        observed,
        problem_areas,
        screen_ids,
    )
    from .gothic_sources import Sources
    from .gothic_spikes import marks
    from .gothic_stability import ADDITIONAL, PRIMARY, PROBES, conflated
    from .gothic_strokes import Plan, Profile
else:
    import gothic_edit_cache as cache
    from gothic_contacts import ridge
    from gothic_data import ROOT, digest
    from gothic_geometry import Outline
    from gothic_optical import (
        candidate_faces,
        distances,
        fonts,
        matched_rings,
        publish_edits,
        targets,
    )
    from gothic_quality import (
        compare_components,
        components,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from gothic_regular import validate
    from gothic_repair import Entry, expanded, replace_delta
    from gothic_screen import (
        WEIGHTS,
        Enclosures,
        changes,
        observed,
        problem_areas,
        screen_ids,
    )
    from gothic_sources import Sources
    from gothic_spikes import marks
    from gothic_stability import ADDITIONAL, PRIMARY, PROBES, conflated
    from gothic_strokes import Plan, Profile

PROFILES = (
    Profile(),
    replace(
        Profile(),
        drift=1.45,
        longer=2,
        slope=0.11,
        span=7.5,
        align=1.9,
        along=8,
        bend=3.6,
        diagonal=0.89,
        ribbon=0.845,
    ),
    replace(
        Profile(),
        span=7,
        drift=1.4,
        longer=1.1,
        along=7.0,
        slope=0.11,
        diagonal=2,
        ribbon=0,
        bend=3.0,
        align=1.5,
    ),
)
OPERATIONS = ("lines", "corners", "ends", "collinear", "caps", "ribbons")


def safe_outline(old, trial):
    if any(
        abs(getattr(old, k) - getattr(trial, k)) > 48
        for k in ("xMin", "yMin", "xMax", "yMax")
    ):
        return False
    return not marks(trial) and not Outline(trial).hits()


def compatible(plan, use):
    """If two edits collide, prefer the longer contour and retry the rest one at a time."""
    if not use or safe_outline(plan.glyph, plan.assemble(use)[0]):
        return use
    kept = set()
    for k in sorted(use, key=lambda k: (-len(plan.original[k].points), k)):
        if safe_outline(plan.glyph, plan.assemble(kept | {k})[0]):
            kept.add(k)
    return kept


def transform(e, plan, use):
    g, shifts = plan.assemble(use)
    outline = Outline(g)
    moves = []
    for tv, shift in zip(e.moves, shifts, strict=True):
        d = np.ascontiguousarray(np.rint(shift))
        if outline.protect(d, int(tv.axes["wght"][1] > 0), 20, edit=True) < 0:
            return None
        updated = replace_delta(tv, d)
        # Unchanged rings must retain their fractional IUP displacements too.
        # Rounding all their deltas can move a pixel through the 50% threshold.
        start = prev = 0
        for k, (a, b) in enumerate(
            zip(e.glyph.endPtsOfContours, g.endPtsOfContours, strict=True)
        ):
            if k not in use and np.array_equal(
                d[start : b + 1], np.rint(shift[start : b + 1])
            ):
                updated.coordinates[start : b + 1] = tv.coordinates[prev : a + 1]
            prev, start = a + 1, b + 1
        moves.append(updated)
    return Entry(g, moves, (e.metrics[0], g.xMin))


def similar(old, new, original, target):
    """A style change must remain close to the original fit at both masters."""
    a, b = old[400], new[400]
    actual = b[64:-64, 64:-64]
    if (
        validate(original[64:-64, 64:-64], actual)
        or fit_error(target, actual)
        or fit_error(a, b)
    ):
        return None
    for holes in (False, True):
        x, y = components(a, holes), components(b, holes)
        if (
            compare_components(x, y, holes).merged
            or compare_components(y, x, holes).merged
        ):
            return None
    mass = [ink(new[w]) / ink(old[w]) for w in WEIGHTS]
    iou = [soft_iou(old[w], new[w]) for w in WEIGHTS]
    if min(mass) < 0.95 or max(mass) > 1.045 or min(iou) < 0.90:
        return None
    if any(
        abs(ink(new[w]) - ink(b)) < 0.58 * abs(ink(old[w]) - ink(a)) for w in (300, 700)
    ):
        return None
    return {"mass": mass, "iou": iou}


def issues(left, right, primary):
    """Preserve each primary counter, including the identity of separated pairs."""
    change = np.array(changes(right)) - changes(left)
    newly_lost = (left != 0) & (right == 0)
    worse = bool((change > 0).any())
    joined = conflated(left, right)
    affected = newly_lost | (problem_areas(right, True) & ~problem_areas(left, True))
    if joined:
        affected |= problem_areas(right, True)
    return change, affected, joined or (primary and newly_lost.any()), worse


def screen(ref, old, gid, new, j, cache):
    """Same hard and aggregate checks as optical selection. Report rings to undo."""
    affected = np.zeros(ref.count, bool)
    total = np.zeros((3, len(WEIGHTS), 2), int)
    if not ref.count:
        return total, affected
    for group, settings in enumerate((PRIMARY, PROBES, ADDITIONAL)):
        for k, w in enumerate(WEIGHTS):
            bad = np.zeros(ref.count, bool)
            for s, x, y in settings:
                key = w, s, x, y
                if key not in cache:
                    cache[key] = observed(ref, old[w], gid, s, x, y)
                trial = observed(ref, new[w], j, s, x, y)
                delta, ids, hard, worse = issues(cache[key], trial, group == 0)
                total[group, k] += delta
                if hard or (group < 2 and worse):
                    affected |= ids
                if worse:
                    bad |= ids
            if group == 2 and (total[group, k] > 0).any():
                affected |= bad
        if affected.any():
            break
    return total, affected


class Letter:
    """Cache the original samples across retries. Never compare to a previous attempt."""

    def __init__(self, mj, src, fs, gid, mask):
        name = src.getGlyphName(gid)
        g = src["glyf"][name]
        self.e = Entry(g, src["gvar"].variations[name], src["hmtx"][name])
        if (
            not name.startswith("mj")
            or g.numberOfContours <= 0
            or g.xMin != self.e.metrics[1]
            or src["head"].unitsPerEm != 2048
            or len(self.e.moves) != 2
        ):
            raise ValueError(f"Unexpected generated glyph at {gid}")
        self.gid = gid
        self.fs = fs
        self.original = render(mj, gid, pad=64)
        self.ref = Enclosures(self.original, 290)
        self.base = {w: render(fs[w], gid, pad=64) for w in WEIGHTS}
        self.target = mask
        if fit_error(mask, self.base[400][64:-64, 64:-64]):
            raise ValueError(f"Incompatible prediction for GID {gid}")
        self.shifts = np.stack([expanded(g, tv) for tv in self.e.moves])
        self.cache = {}
        self.reasons = Counter()
        self.chosen = None
        self.rings = None

    def start(self, profile):
        self.profile = profile
        self.plan = Plan(self.e.glyph, self.shifts, PROFILES[profile])
        self.use = set(self.plan.changed)
        self.removed = set()
        self.fixed = np.zeros(len(self.e.glyph.coordinates), bool)
        self.retried = 0

    def preserve(self, region, radius):
        """Keep the local geometry of a failing aperture, including the surrounding strokes."""
        if not region.any() or self.retried >= 3:
            return False
        frozen = distances(self.e.glyph, region) <= radius
        if not (frozen & ~self.fixed).any():
            return False
        self.fixed |= frozen
        self.retried += 1
        self.plan = Plan(self.e.glyph, self.shifts, PROFILES[self.profile], self.fixed)
        self.use = set(self.plan.changed) - self.removed
        return bool(self.use)

    def make(self):
        if not self.use:
            return None
        safe = compatible(self.plan, self.use)
        if len(safe) < len(self.use):
            self.reasons["shape"] += 1
        self.use = safe
        if not safe:
            return None
        result = transform(self.e, self.plan, safe)
        if result is None:
            self.reasons["motion"] += 1
        return result

    def check(self, entry, actual, j):
        trial = {w: render(actual[w], j, pad=64) for w in WEIGHTS}
        record = similar(self.base, trial, self.original, self.target)
        if record is None:
            self.reasons["fit"] += 1
            # A new contact on a previously white bisector calls for a local rollback.
            seam = ridge(self.base[400])
            contact = (seam > 22) & (trial[400] >= 128) & (self.base[400] < 128)
            return self.preserve(contact, 5 + self.retried * 5)
        total, bad = screen(self.ref, self.fs, self.gid, actual, j, self.cache)
        if bad.any():
            self.reasons["screen"] += 1
            if self.rings is None:
                g = self.e.glyph
                self.rings = {
                    key: g.endPtsOfContours.index(sl.stop - 1)
                    for sl, _, key, _ in matched_rings(
                        g, self.base[400], self.ref, np.ones(self.ref.count, bool)
                    )
                }
            undo = {
                self.rings[i] for i in np.flatnonzero(bad) if i in self.rings
            } & self.use
            if not undo:
                return self.preserve(self.ref.region(bad), 16 + self.retried * 7)
            self.use -= undo
            self.removed.update(undo)
            return bool(self.use)
        stats = np.sum([self.plan.stats[k] for k in sorted(self.use)], axis=0)
        record.update(
            profile=self.profile,
            fixed=int(self.fixed.sum()),
            kept=sorted(self.use),
            restored=sorted(set(self.plan.changed) - self.use),
            operations=stats.tolist(),
            points=[len(self.e.glyph.coordinates), len(entry.glyph.coordinates)],
            screen_delta=total.tolist(),
        )
        self.chosen = (entry, record)
        return False


def block(job):
    proto, path, ids, masks = job
    mj, src, fs = fonts(proto, path)
    letters = [
        Letter(mj, src, fs, gid, mask) for gid, mask in zip(ids, masks, strict=True)
    ]
    for index in range(len(PROFILES)):
        pending = [x for x in letters if not x.chosen]
        for x in pending:
            x.start(index)
        for _ in range(8):
            trials = [(x, result) for x in pending if (result := x.make()) is not None]
            if not trials:
                break
            actual = candidate_faces(src, trials)
            pending = [x for j, (x, e) in enumerate(trials, 1) if x.check(e, actual, j)]
    return [(x.gid, x.chosen, x.reasons) for x in letters]


def checked_block(job):
    proto, font, ids, targets, folder, key = job
    if folder is None:
        return block((proto, font, ids, targets))
    path = folder / f"{ids[0]:05d}-{key}.npz"
    if not path.exists():
        rows = block((proto, font, ids, targets))
        _, source, _ = fonts(proto, font)
        cache.store(path, key, rows, source)
    return cache.load(path, key, ids)


def run(args):
    start = time.monotonic()
    fingerprint = digest(args.font)
    ids = screen_ids(Sources(args.proto).plan())
    if args.gids:
        selected = set(args.gids)
        if not selected <= set(ids):
            raise ValueError("Expected generated MJ glyphs")
        ids = [i for i in ids if i in selected]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        raise ValueError("No outlines selected")
    args.out.mkdir(parents=True, exist_ok=args.cache is not None)
    if any(args.out.iterdir()):
        raise ValueError("Use an empty output folder")
    if args.cache is not None:
        if args.cache.resolve() == args.out.resolve():
            raise ValueError("Cache and output must be separate")
        args.cache.mkdir(parents=True, exist_ok=True)
    version = cache.signature(fingerprint, Sources(args.proto).mj)
    print("selected", len(ids), flush=True)
    masks = targets(args.regular, ids)
    edits = {}
    records = {}
    reasons = Counter()
    batches = [ids[k : k + 24] for k in range(0, len(ids), 24)]

    def jobs():
        for b in batches:
            data = [masks[i] for i in b]
            yield (
                args.proto,
                args.font,
                b,
                data,
                args.cache,
                cache.key_for(version, b, data) if args.cache else None,
            )

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        count = 0
        for batch in pool.map(checked_block, jobs()):
            for gid, choice, hist in batch:
                if choice:
                    edits[gid], records[gid] = choice
                reasons.update(hist)
                count += 1
            if count % 768 == 0 or count == len(ids):
                print(count, len(edits), round(time.monotonic() - start, 1), flush=True)
    if version != cache.signature(fingerprint, Sources(args.proto).mj):
        raise ValueError("Optical inputs changed during the run")
    publish_edits(
        args,
        fingerprint,
        edits,
        {
            "selected": len(ids),
            "implementation": version,
            "records": records,
            "retries": dict(reasons),
            "operations": OPERATIONS,
        },
        placement="fixed-origin",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--regular", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--cache", type=Path, help="Resume verified batches in this directory"
    )
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    choices = p.add_mutually_exclusive_group()
    choices.add_argument("--limit", type=int)
    choices.add_argument("--gids", nargs="+", type=int)
    args = p.parse_args()
    if args.workers < 1 or args.limit is not None and args.limit < 1:
        p.error("Use positive workers and limit")
    run(args)


if __name__ == "__main__":
    main()
