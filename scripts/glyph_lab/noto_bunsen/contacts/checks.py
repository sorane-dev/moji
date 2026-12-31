"""Check the saved GJ face both against the original and at reading sizes."""

from __future__ import annotations

from collections import Counter
from itertools import product

import cv2
import freetype as ft

from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import aligned, confirmed_joins, losses
from noto_parts import check

from ..harai.build import components
from ..joins.checks import DISPLAY_SIZES, PHASES, PROOF_SIZES, count

CONTACT_SIZES = (256, 384, 512)
CONTACT_PHASES = tuple(product((0, 32), repeat=2))
GRID = tuple(product(range(0, 64, 8), repeat=2))
SIZES = range(27, 65)
SMALL = (16, 20, 22, 24, 25, 26)

# Partial transects in em/1000. Each entry gives the direction, coordinate,
# start, end, run count and minimum ppem. A short arm can disappear without
# changing the number of regions. Check its tip just above the crossing.
DETAILS = {
    "GJ000355": [("x", 494, 615, 687, 1, 36)],
    "GJ000495": [("x", 533, 612, 684, 1, 36)],
    "GJ006455": [("y", 266, 201, 362, 1, 64), ("y", 425, 200, 351, 1, 64)],
    # The two spaces inside the grass radical and all seven bars below it.
    "GJ007422": [
        ("x", 445, 20, 161, 0, 36),
        ("x", 560, 20, 161, 0, 36),
        ("x", 413, 170, 678, 7, 36),
    ],
    # The two small 人 in each row. The lower pair must have four feet.
    "GJ008604": [
        ("y", 234, 139, 419, 2, 64),
        ("y", 424, 139, 419, 2, 64),
        ("y", 451, 139, 419, 4, 96),
    ],
}

# The small gaps in four Mincho figures close at some resolutions. In
# GJ007422 a serif touches the next stroke even on the full-size outline.
# Keep these counter warnings visible. No ink loss or join is exempt.
COUNTERS = {
    "GJ003082": 8,
    "GJ003803": 8,
    "GJ006455": 16,
    "GJ007422": 8,
    "GJ008604": 16,
}


def offset(faces, phase):
    for face in faces:
        face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(*phase))


def runs(mask, probes):
    return [
        count(mask if axis == "x" else mask.T, pos, 0, 1000) for axis, pos, _ in probes
    ]


def check_details(label, mask, case, details=DETAILS):
    for axis, pos, start, stop, expected, minimum in details.get(label, ()):
        if len(mask) >= minimum:
            actual = count(mask if axis == "x" else mask.T, pos, start, stop)
            check(
                actual == expected,
                f"Run count at {axis}={pos} in {case}, expected {expected}, got {actual}",
            )


def compare(raw, old, new, edits, expected=COUNTERS):
    """One pair can be seen in multiple rasters. Report the 256px origin once."""
    pairs, warnings = {}, {}
    for phase in CONTACT_PHASES:
        offset((raw, old, new), phase)
        for label, entry in edits.items():
            cp, gid = entry["cp"], entry["gid"]
            for size in CONTACT_SIZES:
                src = render(raw, raw.get_char_index(cp), size, pad=size // 4)
                dst = render(new, gid, size, pad=size // 4)
                case = f"{label} {size}px {phase}"
                check(not confirmed_joins(src, dst), f"Joined components in {case}")
                if size == 256 and phase == (0, 0):
                    before = render(old, gid, size, pad=size // 4)
                    pairs[label] = confirmed_joins(src, before)
                for variant in (dst, aligned(src, dst)):
                    lost, opened, merged = losses(src, variant)
                    flag = (8 if opened else 0) | (16 if merged else 0)
                    check(not lost, f"Lost ink in {case}")
                    if flag:
                        check(
                            flag == expected.get(label),
                            f"Unexpected counter change in {case}",
                        )
                        warnings[label] = flag
    check(warnings == expected, "Recheck counter warnings")
    return {
        "sizes": CONTACT_SIZES,
        "positions": len(CONTACT_PHASES),
        "pairs_before_256": pairs,
        "priority_before_256": sum(pairs[k] for k, v in edits.items() if v["priority"]),
        "all_before_256": sum(pairs.values()),
        "pairs_after": 0,
        "counter_warnings": warnings,
    }


def strokes(raw, old, new, edits, details=DETAILS):
    """Count black runs on the same vertical and horizontal lines in each face."""
    missed = Counter()
    for phase in PHASES:
        offset((raw, old, new), phase)
        for label, entry in edits.items():
            probes = entry["probes"]
            expected = [n for _, _, n in probes]
            for size in PROOF_SIZES + DISPLAY_SIZES:
                opts = {"size": size, "baseline": round(0.88 * size)}
                case = f"{label} {size}px {phase}"
                if size in PROOF_SIZES:
                    src = render(raw, raw.get_char_index(entry["cp"]), **opts)
                    check(runs(src, probes) == expected, f"Changed reference in {case}")
                    check_details(label, src, "reference " + case, details)
                    before = render(old, entry["gid"], **opts)
                    for i, n in enumerate(runs(before, probes)):
                        if n < expected[i]:
                            missed[label, i] += 1
                dst = render(new, entry["gid"], **opts)
                check(runs(dst, probes) == expected, f"Wrong stroke count in {case}")
                check_details(label, dst, case, details)
    persistent = [
        (k, i) for (k, i), n in missed.items() if n == len(PHASES) * len(PROOF_SIZES)
    ]
    return {
        "probes": sum(len(v["probes"]) for v in edits.values()),
        "detail_probes": details,
        "reference_sizes": PROOF_SIZES,
        "display_sizes": DISPLAY_SIZES,
        "positions": len(PHASES),
        "fewer_runs_before": len(persistent),
        "affected_before": len({k for k, _ in persistent}),
    }


def screen(old, new, edits):
    """Include even one-pixel islands. Report the smaller sizes separately."""
    matches = Counter()
    unmatched = {s: Counter() for s in SMALL}
    previous = Counter()
    for phase in GRID:
        offset((old, new), phase)
        for label, entry in edits.items():
            for size in (*SMALL, *SIZES):
                opts = {"size": size, "pad": 6, "baseline": round(0.88 * size)}
                if size in SMALL:
                    before = components(render(old, entry["gid"], **opts))
                    previous[size] += int(before == entry["regions"])
                actual = components(render(new, entry["gid"], **opts))
                if actual == entry["regions"]:
                    matches[size] += 1
                elif size in SIZES:
                    raise ValueError(
                        f"Region change in {label} {size}px {phase}: {actual}"
                    )
                else:
                    unmatched[size][label] += 1
    return {
        "positions": len(GRID),
        "required_sizes": list(SIZES),
        "samples_per_size": len(edits) * len(GRID),
        "matches": {s: matches[s] for s in (*SMALL, *SIZES)},
        "matches_before": previous,
        "mismatches": unmatched,
    }


def verify_masks(before, after, admin, edits):
    cv2.setNumThreads(1)
    raw = ft.Face(str(admin))
    old, new = (ft.Face(str(p), index=1) for p in (before, after))
    return {
        "contacts": compare(raw, old, new, edits),
        "strokes": strokes(raw, old, new, edits),
        "screen": screen(old, new, edits),
    }
