"""Check the same bars in the original, the saved proof and its shifted rasters."""

from __future__ import annotations

import cv2
import freetype as ft
import numpy as np

from noto_parts import check

from ..contacts import checks
from ..joins.checks import PROBES
from ..spacing.screen import REQUIRED, SMALL, grid, screen
from . import ANCHORS

# At 24 px the 486-unit segment in 車 cannot hold seven black runs and six
# gaps. Record results below 28 px separately for this one drawing.
CAR = "GJ000407"
CAR_SIZES = range(28, 65)
COUNTERS = {CAR: 8, "GJ004515": 8}
DETAILS = {label: [("x", *line, 32) for line in PROBES[label]] for label in ANCHORS}
DETAILS.update(
    {
        "GJ006342": [("x", 570, 305, 550, 2, 32), ("x", 592, 302, 432, 1, 36)],
        "GJ005501": [("x", 767, 757, 890, 1, 64)],
        "GJ006059": [("x", 669, 289, 535, 2, 32)],
        "GJ008189": [("x", 287, 320, 496, 1, 128)],
        "GJ002077": [("x", 525, 450, 750, 2, 40)],
        "GJ002618": [("y", 565, 525, 735, 1, 32)],
        "GJ000934": [("y", 210, 26, 614, 4, 40), ("y", 313, 26, 614, 4, 64)],
        "GJ004515": [("x", 305, 495, 936, 4, 32)],
        "GJ004967": [("y", 286, 706, 995, 2, 32), ("y", 406, 706, 995, 2, 32)],
    }
)


def check_anchor(label, mask, size, phase):
    """Move the inspection lines with the glyph, including its rounded baseline."""
    if label not in ANCHORS:
        return
    xs, ys = grid(size, phase, 1)

    def column(x, start, stop):
        col = np.argmin(np.abs(xs - x))
        return mask[(ys >= start) & (ys < stop), col] >= 128

    for x, start, stop, expected in PROBES[label]:
        ink = column(x, start, stop)
        runs = int(ink[0]) + np.count_nonzero(ink[1:] & ~ink[:-1])
        check(
            runs == expected,
            f"Wrong stroke count in {label} at x={x}, {size}px {phase}",
        )
    if label == CAR:
        positions = (380, 524, 702)
        levels = [np.flatnonzero(column(x, 432, 510)) for x in positions]
        check(
            all(a.size for a in levels) and len({a[0] for a in levels}) == 1,
            f"Uneven stem above 車 in {label} {size}px {phase}",
        )
        # Also catch a projection below the binary cutoff. The first bar
        # runs from y=442 to 482. Rows intersecting its lower edge contain
        # the stem by design. Compare only rows ending above that edge.
        bottom = ys + 500 / size
        cols = [np.argmin(np.abs(xs - x)) for x in positions]
        top = mask[(421 <= bottom) & (bottom < 478)][:, cols]
        check(
            top.size and np.ptp(top, axis=1).max() <= 2,
            f"Uneven coverage above 車 in {label} {size}px {phase}",
        )


def verify_masks(before, after, admin, edits):
    cv2.setNumThreads(1)
    raw = ft.Face(str(admin))
    old, new = (ft.Face(str(path), index=1) for path in (before, after))
    others = {label: entry for label, entry in edits.items() if label != CAR}
    return {
        "contacts": checks.compare(raw, old, new, edits, expected=COUNTERS),
        "strokes": checks.strokes(raw, old, new, edits, details=DETAILS),
        "screen": screen(old, new, others, {"GJ000255"}, probe=check_anchor),
        "screen_407": screen(
            old,
            new,
            {CAR: edits[CAR]},
            {CAR},
            required=CAR_SIZES,
            small=(*SMALL, *range(REQUIRED.start, CAR_SIZES.start)),
            probe=check_anchor,
        ),
    }
