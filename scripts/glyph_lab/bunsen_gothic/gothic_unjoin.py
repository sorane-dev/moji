"""Separate a probable false connection only where two other predictions agree."""

from __future__ import annotations

import argparse
import itertools
import json
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTCollection, TTFont
from threadpoolctl import threadpool_limits

if __package__:
    from . import gothic_corridors as corridors
    from . import gothic_seam as seam
    from . import gothic_trials as trials
    from .gothic_collection import assemble
    from .gothic_composite import confirm, unchanged
    from .gothic_contacts import assign, pairs
    from .gothic_crisp import Letter, screen
    from .gothic_data import ROOT, digest, save
    from .gothic_optical import candidate_faces, fonts, publish_edits, targets
    from .gothic_priors import FIELDS, style
    from .gothic_quality import (
        compare_components,
        components,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from .gothic_regular import validate
    from .gothic_screen import WEIGHTS
    from .gothic_sources import Sources
    from .gothic_splice import entry
else:
    import gothic_corridors as corridors
    import gothic_seam as seam
    import gothic_trials as trials
    from gothic_collection import assemble
    from gothic_composite import confirm, unchanged
    from gothic_contacts import assign, pairs
    from gothic_crisp import Letter, screen
    from gothic_data import ROOT, digest, save
    from gothic_optical import candidate_faces, fonts, publish_edits, targets
    from gothic_priors import FIELDS, style
    from gothic_quality import (
        compare_components,
        components,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from gothic_regular import validate
    from gothic_screen import WEIGHTS
    from gothic_sources import Sources
    from gothic_splice import entry


PLACEMENT = "verified-separation"


def distinct(labels, a, b):
    return bool(labels[a] and labels[b] and labels[a] != labels[b])


def supported(before, after, estimates):
    """No switches of partners. Check all induced pairs, not just the chosen two."""
    if not len(before) or not after.all() or not before.all():
        return False
    if any(len(y) != len(before) for y in [after, *estimates]):
        raise ValueError("Incompatible component references")
    for i in range(len(before)):
        for j in range(i):
            if before[i] == before[j]:
                if after[i] != after[j] and not all(
                    distinct(y, i, j) for y in estimates
                ):
                    return False
            elif after[i] == after[j]:
                return False
    return True


def inspect(source, ref, base, trial, target, estimates, a, b):
    """Changing the black connectivity never justifies losing a white space."""
    image = trial[400]
    error = (
        validate(source, image)
        or fit_error(target, image)
        or fit_error(base[400], image)
    )
    if error:
        return error
    for w in WEIGHTS:
        old, new = base[w], trial[w]
        before, after = assign(ref, old), assign(ref, new)
        if not supported(before, after, estimates):
            return "contacts"
        if w == 400 and (
            not distinct(after, a, b) or not corridors.separates(before, after)
        ):
            return "unchanged"
        if not (0.94 <= ink(new) / ink(old) <= 1.02 and soft_iou(old, new) > 0.94):
            return "weight"
        x, y = components(old, True), components(new, True)
        if len(x[1]) != len(y[1]):
            return "holes"
        for left, right in ((x, y), (y, x)):
            change = compare_components(left, right, True)
            if change.lost or change.merged:
                return "counter"
    return None


def score(before, after, overlap):
    """Do not accept an imperceptible guide gain or a new kink in the stroke."""
    diff = after - before
    if overlap < 0.001 or diff[3] > 0.01:
        return None
    value = (
        diff[0] / 0.03 + diff[1] * 0.65 + diff[2] * 0.4 - diff[3] / 0.04 + 150 * overlap
    )
    return float(value) if value > 0.1 else None


def evaluate(letter, font, guide, estimates, ref, choices):
    src = letter.original[64:-64, 64:-64]
    base = {w: r[64:-64, 64:-64] for w, r in letter.base.items()}
    old = base[400]
    before = style(old)
    mask = components(guide, False)[0]
    original_iou = soft_iou(old, guide)
    options = []
    seen = set()
    for probability, a, b in sorted(choices, reverse=True):
        key = tuple(sorted((estimates[0][a], estimates[0][b])))
        if key in seen:
            continue
        seen.add(key)
        proposals = seam.propose(letter.e, old, guide, mask, *key)
        for proposed, k, margin, squared in proposals:
            options.append(((probability, a, b, k, margin, squared), proposed))
    if not options:
        return None
    faces = candidate_faces(font, options)
    best = None
    for j, ((probability, a, b, k, margin, squared), proposal) in enumerate(options, 1):
        regular = render(faces[400], j)
        gain = soft_iou(regular, guide) - original_iou
        if gain < 0.001:
            continue
        after = style(regular)
        s = score(before, after, gain)
        if s is None or (best and s <= best[1]["score"]):
            continue
        trial = {w: regular if w == 400 else render(faces[w], j) for w in WEIGHTS}
        if inspect(src, ref, base, trial, letter.target, estimates, a, b):
            continue
        total, bad = screen(letter.ref, letter.fs, letter.gid, faces, j, letter.cache)
        if bad.any() or (total > 0).any():
            continue
        best = (
            proposal,
            {
                "pair": [a, b],
                "probability": float(probability),
                "ring": k,
                "squared": squared,
                "margin": margin,
                "score": s,
                "guide_iou": [original_iou, original_iou + gain],
                "before": before.tolist(),
                "after": after.tolist(),
                "screen_delta": total.tolist(),
                "separated": pairs(assign(ref, old)) - pairs(assign(ref, regular)),
            },
        )
    return best


def same_grouping(a, b):
    """Ignore labels assigned in a different scan order."""
    return bool(
        len(a)
        and len(a) == len(b)
        and a.all()
        and b.all()
        and np.array_equal(a[:, None] == a, b[:, None] == b)
    )


def trim(letter, font, guide, estimates, ref, choice):
    """Refine a selected seam only. A trim cannot make an unqualified seam eligible."""
    proposal, report = choice
    new = seam.trim_tabs(proposal, report["ring"])
    if not new:
        return choice
    faces = candidate_faces(font, [(0, proposal), (1, new)])
    old = {w: render(faces[w], 1) for w in WEIGHTS}
    trial = {w: render(faces[w], 2) for w in WEIGHTS}
    if any(
        not same_grouping(assign(ref, old[w]), assign(ref, trial[w]))
        or soft_iou(old[w], trial[w]) < 0.995
        for w in WEIGHTS
    ):
        return choice
    before = np.asarray(report["after"])
    after = style(trial[400])
    # A cut often follows a remnant in the predicted bitmap. Permit a tiny
    # difference from that bitmap only with a straighter, more even wall.
    overlap = soft_iou(trial[400], guide)
    if (
        after[0] <= before[0]
        or after[3] >= before[3]
        or overlap < report["guide_iou"][1] - 0.003
    ):
        return choice
    src = letter.original[64:-64, 64:-64]
    base = {w: r[64:-64, 64:-64] for w, r in letter.base.items()}
    if inspect(src, ref, base, trial, letter.target, estimates, *report["pair"]):
        return choice
    total, bad = screen(letter.ref, letter.fs, letter.gid, faces, 2, letter.cache)
    if bad.any() or (total > 0).any():
        return choice
    return new, {
        **report,
        "trim": {
            "guide_iou": overlap,
            "after": after.tolist(),
            "screen_delta": total.tolist(),
            "removed": len(proposal.glyph.flags) - len(new.glyph.flags),
        },
    }


def process(job):
    proto, path, features, rows, trim_tabs = job
    mj, font, fs = fonts(proto, path)
    potential = []
    inputs = []
    for gid, source, guide, second, target in rows:
        data = corridors.regions(source)
        if data is None:
            continue
        ref, items = data
        original = assign(ref, render(fs[400], gid))
        if not pairs(original):
            continue
        estimates = assign(ref, guide), assign(ref, second)
        for f, a, b, _ in items:
            if (
                original[a]
                and original[a] == original[b]
                and all(distinct(v, a, b) for v in estimates)
            ):
                potential.append((gid, source, guide, target, ref, estimates, a, b))
                inputs.append(f)
    if not potential:
        return [], Counter()
    model = corridors.classifier(features)
    with threadpool_limits(limits=1):
        probabilities = model.predict_proba(np.asarray(inputs, dtype=np.float32))[:, 1]
    accepted = {}
    count = Counter(proposals=len(potential))
    for p, (gid, source, guide, target, ref, estimates, a, b) in zip(
        probabilities, potential, strict=True
    ):
        if p < corridors.CUTOFF:
            continue
        count["confident"] += 1
        if gid not in accepted:
            letter = Letter(mj, font, fs, gid, target)
            if not np.array_equal(source, letter.original[64:-64, 64:-64]):
                raise ValueError("Mincho registration mismatch")
            accepted[gid] = (letter, guide, ref, estimates, [])
        accepted[gid][-1].append((p, a, b))
    rows = []
    for gid, (letter, guide, ref, estimates, options) in accepted.items():
        count["considered"] += 1
        choice = evaluate(letter, font, guide, estimates, ref, options)
        if choice:
            if trim_tabs:
                choice = trim(letter, font, guide, estimates, ref, choice)
                if "trim" in choice[1]:
                    count["trimmed"] += 1
            rows.append((gid, choice))
    return rows, count


def version(args):
    paths = [p / "predictions.json" for p in (args.guide, args.confirm)]

    # Different batch metadata, temperature or random seed does not supply
    # independent evidence of a missing connection. Compare the model weights.
    def models(path):
        key = json.loads(json.loads(path.read_text())["key"])
        extra = (key.get("denoise") or {}).get("model")
        mixed = key.get("mix")
        return frozenset(
            v for v in (key["model"], extra, mixed[0] if mixed else None) if v
        )

    if models(paths[0]) == models(paths[1]):
        raise ValueError("Two distinct prediction methods are required")
    return {
        "input": digest(args.font),
        "guide": digest(paths[0]),
        "confirmation": digest(paths[1]),
        "classifier": corridors.validate_features(
            args.corridors, args.data / "manifest.json"
        ),
        "implementation": digest(Path(__file__)),
        "seam": digest(Path(seam.__file__)),
        "trim_tabs": args.trim_tabs,
        "decisions": {
            name: digest(Path(__file__).with_name(f"gothic_{name}.py"))
            for name in (
                "splice",
                "projection",
                "refine",
                "crisp",
                "strokes",
                "quality",
                "contacts",
                "priors",
                "style",
                "screen",
                "trials",
            )
        },
    }


def batches(args, src, ids):
    wanted = set(ids)
    left = trials.read(args.guide, src)
    right = trials.read(args.confirm, src)
    for (c, a), (d, b) in zip(left, right, strict=True):
        if c.gids != d.gids or not np.array_equal(a["src"], b["src"]):
            raise ValueError("Prediction inputs or GID order differ")
        use = [(i, j) for j, i in enumerate(c.gids) if i in wanted]
        if not use:
            continue
        wanted.difference_update(i for i, _ in use)
        yield [(i, a["src"][j], a["pred"][j], b["pred"][j]) for i, j in use]
    if wanted:
        raise ValueError("Missing corroborating predictions")


def audit(args, path, edits):
    """Compare the freshly calculated edits to both the subset and the saved OTC."""
    with (
        TTCollection(args.font, lazy=True) as source,
        TTCollection(path, lazy=True) as dest,
        TTFont(args.out / "corrected.ttf", lazy=True) as sub,
    ):
        if (
            len(source.fonts) != 2
            or len(dest.fonts) != 2
            or len(sub.getGlyphOrder()) != len(edits) + 1
        ):
            raise ValueError("Unexpected face or subset size")
        unchanged(source[0], dest[0], set(edits))
        unchanged(source[1], dest[1], set())
        for j, (i, e) in enumerate(edits.items(), 1):
            confirm(e, entry(sub, j), i)
            confirm(e, entry(dest[0], i), i)
            if (
                e.glyph.numberOfContours
                != entry(source[0], i).glyph.numberOfContours + 1
            ):
                raise ValueError(f"Expected one split for GID {i}")


def verify_edits(args, initial):
    record = json.loads((args.out / "edits.json").read_text())
    review = json.loads((args.out / "review.json").read_text())
    ids = record["gids"]
    if (
        record["input"] != initial["input"]
        or record["placement"] != PLACEMENT
        or record["index"] != 0
        or record["subset"] != digest(args.out / "corrected.ttf")
        or review["version"] != initial
        or not ids
        or ids != sorted(set(ids))
        or ids != [int(i) for i in review["records"] if i not in review["failed"]]
    ):
        raise ValueError("Mismatched separation records")
    return ids


def run(args):
    started = time.monotonic()
    src = Sources(args.proto)
    initial = version(args)
    if args.verify:
        ids = trials.selected(src.plan(), verify_edits(args, initial))
    else:
        ids = trials.selected(src.plan(), args.gids)
        if args.proof.exists() or (args.out.exists() and any(args.out.iterdir())):
            raise ValueError("Use a new proof and edit directory")
        args.out.mkdir(exist_ok=True, parents=True)
        args.proof.parent.mkdir(exist_ok=True, parents=True)
    expected = targets(args.regular, ids)
    edits = {}
    records = {}
    count = Counter()
    n = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for batch in batches(args, src, ids):
            jobs = (
                (args.proto, args.font, args.corridors, group, args.trim_tabs)
                for group in itertools.batched(
                    ((*row, expected.pop(row[0])) for row in batch), 24
                )
            )
            for results, stats in pool.map(process, jobs):
                count.update(stats)
                for i, (e, report) in results:
                    edits[i], records[i] = e, report
            n += len(batch)
            print(
                n,
                len(edits),
                dict(count),
                round(time.monotonic() - started, 1),
                flush=True,
            )
    if expected or n != len(ids) or initial != version(args):
        raise ValueError("Inconsistent separation inputs")
    summary = args.out / "verified.json"
    if args.verify:
        if list(edits) != ids:
            raise ValueError("Unable to reproduce every separation")
        audit(args, args.proof, edits)
        if json.loads(summary.read_text()) != {
            "version": initial,
            "output": digest(args.proof),
            "checked": len(ids),
        }:
            raise ValueError("Changed separation proof or certificate")
        print("verified", len(ids), flush=True)
        return
    publish_edits(
        args,
        initial["input"],
        edits,
        {
            "version": initial,
            "selected": n,
            "fields": FIELDS,
            "records": records,
            "candidates": dict(count),
        },
        placement=PLACEMENT,
    )

    validated = verify_edits(args, initial)
    if list(edits) != validated:
        raise ValueError("Mismatched accepted GIDs")
    with tempfile.TemporaryDirectory(dir=args.proof.parent) as folder:
        path = Path(folder) / "separated.otc"
        assemble(
            argparse.Namespace(
                font=args.font, out=path, mj=args.out, gj=None, gj_source=None
            ),
            separated=validated,
        )
        audit(args, path, edits)
        if initial != version(args):
            raise ValueError("Changed separation inputs")
        path.replace(args.proof)
    save(
        summary,
        {"version": initial, "output": digest(args.proof), "checked": len(edits)},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("--proto", type=Path, default=ROOT)
    for option in ("guide", "confirm", "regular", "data", "corridors", "out"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--proof", type=Path, required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--verify",
        action="store_true",
        help="Repeat the selection on accepted GIDs and verify the stored proof",
    )
    group.add_argument("--gids", type=int, nargs="+")
    parser.add_argument(
        "--trim-tabs",
        action="store_true",
        help="Straighten a short projection on a supported wall after selecting a gap",
    )
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers <= 0:
        parser.error("Use positive workers")
    cv2.setNumThreads(1)
    run(args)


if __name__ == "__main__":
    main()
