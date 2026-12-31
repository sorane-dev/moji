"""Detect gaps closing and dots detaching even if the region counts cancel out."""

from __future__ import annotations

from collections import Counter
from functools import cache

import cv2
import numpy as np

from bunsen_gothic.gothic_quality import render
from noto_parts import check

from ..contacts.checks import GRID, offset
from ..harai.build import components

REFERENCE = 1000
PAD = 4
SMALL = (16, 20, 22)
REQUIRED = range(24, 65)


def regions(mask):
    """Count the outside with the whites. Only the background has label zero."""
    for black in (True, False):
        n, labels = cv2.connectedComponents(
            (mask >= 128 if black else mask < 128).astype(np.uint8),
            connectivity=8 if black else 4,
            ltype=cv2.CV_16U,
        )
        yield n - 1, labels


@cache
def axis(size, shift, steps, vertical):
    """Cache the two axes separately, even for all 64 × 64 placements."""
    p = np.arange(size + 2 * PAD) - PAD
    points = (p[:, None] + (np.arange(steps) + 0.5) / steps).ravel()
    if vertical:
        points = points + shift / 64 + 0.88 * size - round(0.88 * size)
    else:
        points -= shift / 64
    return np.floor(points * REFERENCE / size).astype(int).clip(0, REFERENCE - 1)


def grid(size, phase, steps):
    """Map pixel centers to the unshifted large raster in top-down coordinates."""
    x, y = phase
    return axis(size, x, steps, False), axis(size, y, steps, True)


def one_to_one(hit):
    """Unique maximum overlaps must agree in both directions, without ties."""
    if not hit.size or hit.shape[0] != hit.shape[1]:
        return False
    row = hit.max(axis=1, keepdims=True)
    best = hit == row
    return (
        (row > 0).all()
        and (best.sum(axis=1) == 1).all()
        and (best.sum(axis=0) == 1).all()
        and np.array_equal(best, hit == hit.max(axis=0, keepdims=True))
    )


def corresponds(reference, mask, size, phase):
    """Resolve ambiguous pixel centers by sampling 5 × 5 points per pixel."""
    for (expected, high), (actual, low) in zip(reference, regions(mask), strict=True):
        if actual != expected:
            return False
        for steps in (1, 5):
            xs, ys = grid(size, phase, steps)
            projected = high[ys[:, None], xs]
            if steps > 1:
                low = low.repeat(steps, axis=0).repeat(steps, axis=1)
            side = actual + 1
            indices = projected * side + low
            hit = np.bincount(indices.ravel(), minlength=side * side)
            if one_to_one(hit.reshape(side, side)[1:, 1:]):
                break
        else:
            return False
    return True


def check_bar(mask, size, phase):
    """The long bar below 目 in GJ003537 can fade without splitting a region."""
    xs, ys = grid(size, phase, 1)
    band = mask[(535 <= ys) & (ys < 624)][:, (475 <= xs) & (xs < 900)]
    check(
        band.max(axis=0).min() >= 128,
        f"Faint horizontal below 目 in GJ003537 {size}px {phase}",
    )


def reference_for(face, gid, label, entry):
    offset((face,), (0, 0))
    large = render(face, gid, REFERENCE, baseline=880)
    reference = tuple(regions(large))
    expected = (reference[0][0], reference[1][0] - 1)
    check(expected == entry["regions"], f"Wrong reference regions for {label}")
    return reference


def screen(old, new, entries, previous, *, required=REQUIRED, small=SMALL, probe=None):
    matches = Counter()
    smaller = {size: Counter() for size in small}
    before = {size: Counter() for size in range(24, 27)}
    for label, entry in entries.items():
        gid = entry["gid"]
        reference = reference_for(new, gid, label, entry)
        expected = entry["regions"]
        for phase in GRID:
            offset((old, new), phase)
            for size in (*small, *required):
                opts = {"pad": PAD, "baseline": round(0.88 * size)}
                if (
                    size in before
                    and label in previous
                    and components(render(old, gid, size, **opts)) != expected
                ):
                    before[size][label] += 1
                mask = render(new, gid, size, **opts)
                if size in small:
                    if components(mask) != expected:
                        smaller[size][label] += 1
                        continue
                elif not corresponds(reference, mask, size, phase):
                    raise ValueError(
                        f"Displaced or lost region in {label} {size}px {phase}"
                    )
                if size in required:
                    if label == "GJ003537":
                        check_bar(mask, size, phase)
                    if probe is not None:
                        probe(label, mask, size, phase)
                matches[size] += 1
    return {
        "positions": len(GRID),
        "required_sizes": list(required),
        "samples_per_size": len(entries) * len(GRID),
        "matches": matches,
        "smaller_count_mismatches": smaller,
        "previous_samples_per_size": len(previous) * len(GRID),
        "previous_count_mismatches": before,
    }
