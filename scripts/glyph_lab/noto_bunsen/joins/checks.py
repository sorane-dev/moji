"""Local stroke counts complement the whole-glyph component checks."""

from __future__ import annotations

from itertools import product

import cv2
import freetype as ft
import numpy as np
from bunsen_gothic.gothic_quality import render
from noto_parts import check

from ..harai.build import components

# Vertical transects in a 1000-unit em (x, from top, to bottom, ink runs).
# Each count must hold independently in the source and the final saved proof.
PROBES = {
    # Include the whole upper bend at x=784. At y=402 its displaced
    # lower edge in 0.005 could masquerade as the missing horizontal.
    "GJ000255": [(321, 97, 495, 5), (784, 320, 585, 3)],
    "GJ000407": [(404, 430, 916, 7), (644, 430, 916, 7)],
    "GJ002668": [(479, 411, 673, 3)],
    "GJ007161": [(172, 530, 675, 1), (282, 536, 741, 1)],
    "GJ003460": [(432, 148, 410, 2), (548, 125, 505, 3)],
    "GJ006525": [(205, 154, 458, 3), (742, 174, 461, 3)],
    "GJ002350": [(385, 460, 728, 2), (742, 92, 370, 2)],
    "GJ001452": [(411, 214, 509, 3), (200, 686, 975, 3)],
    "GJ002698": [(303, 482, 759, 2), (680, 420, 770, 3)],
}
PHASES = tuple(product((0, 16, 32, 48), repeat=2))
PROOF_SIZES = (128, 256, 512)
# At smaller sizes a Mincho hairline can fall below half a pixel of coverage.
# Check the saved Gothic against the known stroke counts independently.
DISPLAY_SIZES = (32, 36, 40, 48, 64, 96)
TEXT_SIZES = (16, 20, 24, 28, 32, 40, 48, 64, 96, 128)


def column(mask, x, start, stop):
    def scale(u):
        return round(u * len(mask) / 1000)

    return mask[scale(start) : scale(stop), scale(x)] >= 128


def count(mask, x, start, stop):
    line = column(mask, x, start, stop)
    return int(line[0]) + int(np.count_nonzero(line[1:] & ~line[:-1]))


def flush(mask):
    """Compare both shoulders and the stem on the first bar of 車."""
    levels = []
    for x in (380, 524, 702):
        ink = np.flatnonzero(column(mask, x, 432, 510))
        if not ink.size:
            return False
        levels.append(ink[0])
    return len(set(levels)) == 1


def check_original_defect(label, mask):
    """The same probes must also expose the defects in the pinned 0.005."""
    if label == "GJ000255":
        for x, start, end, expected in PROBES[label]:
            check(
                count(mask, x, start, end) == expected - 1,
                f"Probe failed to detect missing 0.005 bar at x={x}",
            )
    elif label == "GJ000407":
        check(not flush(mask), "Probe missed the protruding stem in 0.005")


def verify_masks(before, after, admin, edits):
    cv2.setNumThreads(1)
    old, new = (ft.Face(str(p), index=1) for p in (before, after))
    raw = ft.Face(str(admin))
    matrix = ft.Matrix(65536, 0, 0, 65536)

    def paint(face, cp, size, pad=0):
        return render(
            face, face.get_char_index(cp), size, baseline=round(0.88 * size), pad=pad
        )

    check(
        PROBES.keys() == {k for k, edit in edits.items() if edit["drawing"]},
        "Every redraw needs stroke probes",
    )
    for offset in PHASES:
        for face in (raw, old, new):
            face.set_transform(matrix, ft.Vector(*offset))
        for label, edit in edits.items():
            cp = edit["cp"]
            if edit["drawing"]:
                for size in DISPLAY_SIZES + PROOF_SIZES:
                    if size in PROOF_SIZES and label in ("GJ000255", "GJ000407"):
                        check_original_defect(label, paint(old, cp, size))
                    for face in (raw, new) if size in PROOF_SIZES else (new,):
                        mask = paint(face, cp, size)
                        for x, start, end, expected in PROBES[label]:
                            check(
                                count(mask, x, start, end) == expected,
                                f"Wrong stroke count {label} at x={x}, {size}px {offset}",
                            )
                        if label == "GJ000407":
                            check(flush(mask), "Stem extends above first bar of 車")
            else:
                for size in TEXT_SIZES:
                    pad = max(4, size // 32)
                    check(
                        components(paint(old, cp, size, pad))
                        == components(paint(new, cp, size, pad)),
                        f"Region change {label}, {size}px {offset}",
                    )
    return {
        "positions": len(PHASES),
        "stroke_probes": PROBES,
        "proof_sizes": PROOF_SIZES,
        "display_sizes": DISPLAY_SIZES,
        "text_sizes": TEXT_SIZES,
        "redrawn": len(PROBES),
        "trimmed": len(edits) - len(PROBES),
        "steps": sum(len(r["ends"]) for r in edits.values()),
    }
