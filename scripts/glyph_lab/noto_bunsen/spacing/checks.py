"""Keep the earlier 61 figures in the test set, including three unchanged drawings."""

from __future__ import annotations

import cv2
import freetype as ft

from noto_parts import check

from .. import contacts
from ..contacts import checks
from .screen import screen

# The first four vertical probes sample a single bar between upper and
# lower marks. The four short horizontal transects around a crossing check
# that a vertical stroke still projects above the crossbar.
DETAILS = {
    **checks.DETAILS,
    "GJ000792": [
        ("x", 139, 335, 459, 1, 32),
        ("x", 353, 335, 459, 1, 32),
        ("x", 554, 335, 459, 1, 36),
        ("x", 755, 335, 459, 1, 36),
    ],
    "GJ002678": [("y", 702, 630, 767, 1, 32)],
    "GJ004978": [("y", 564, 422, 566, 1, 32)],
    "GJ007375": [("y", 534, 420, 566, 1, 32)],
    "GJ002873": [("y", 255, 420, 558, 1, 32)],
    "GJ007041": [("x", x, 348, 445, 1, 32) for x in (439, 547)],
    "GJ008195": [("x", 322, 398, 503, 1, 32)],
    "GJ001018": [
        ("y", 572, 134, 237, 2, 96),
        ("y", 804, 134, 237, 2, 96),
        ("y", 572, 339, 475, 2, 96),
        ("y", 800, 339, 475, 2, 96),
    ],
}

# Preserve the previous warnings and check four more small gaps. Only two
# of the latter are flagged at the 256 px origin used on the public page.
COUNTERS = {
    **checks.COUNTERS,
    "GJ000539": 16,
    "GJ007395": 16,
    "GJ005801": 8,
    "GJ000792": 8,
}
EDIT_WARNINGS = {
    key: value
    for key, value in COUNTERS.items()
    if key not in {"GJ003082", "GJ005801", "GJ000792"}
}


def verify_masks(before, after, admin, edits):
    cv2.setNumThreads(1)
    raw = ft.Face(str(admin))
    old, new = (ft.Face(str(p), index=1) for p in (before, after))
    previous = contacts.recipes()
    for label, entry in previous.items():
        if label not in edits:
            entry["priority"] = False
            entry["gid"] = new.get_char_index(entry["cp"])
            check(entry["gid"] > 0, f"Missing {label}")
    all_rows = previous | edits
    return {
        "contacts": checks.compare(raw, old, new, all_rows, expected=COUNTERS),
        "strokes": checks.strokes(raw, old, new, all_rows, details=DETAILS),
        "screen": screen(old, new, all_rows, previous.keys()),
    }
