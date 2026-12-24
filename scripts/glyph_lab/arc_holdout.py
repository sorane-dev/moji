"""Audit six wght coordinates not used for fitting, at four sizes.

The 256 px grid is also used to refine outlines at other coordinates."""

from pathlib import Path

import numpy as np
from arc_build import COUNTS, GROUPS, SOURCE
from arc_review import VISIBLE, raster_row
from compact_choose import measurements
from fit_roster import require
from pan_plan import digest, store

SIZES = (21, 35, 96, 256)
WEIGHTS = (325.5, 377.25, 449.75, 537.5, 585.25, 643.75)


def fractional(qa: Path, style):
    font = qa.parent / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    result = dict(
        sha256=digest(font), source=SOURCE[style], sizes=SIZES, weights=WEIGHTS, overall={}, faces={}
    )
    total = {px: [] for px in SIZES}
    for i, g in enumerate(GROUPS):
        table = {}
        first = None
        for px in SIZES:
            data = measurements(qa / f"{g}-fractional-{px}.bin", WEIGHTS)
            require(data.shape == (len(WEIGHTS), COUNTS[i]), "fractional audit shape")
            require(
                not ((data["blank"] & 3) == 1).any() and not ((data["blank"] & 3) == 2).any(), "new blank"
            )
            active = data[0]["ink"][:, 1] > 0
            active[0] = False
            if first is None:
                first = active
            require(
                active.sum() == VISIBLE[i] and np.array_equal(active, first),
                "unexpected fractional population",
            )
            ids = np.flatnonzero(active)
            subset = data[:, ids]
            table[px] = {w: raster_row(x, ids) for w, x in zip(WEIGHTS, subset, strict=True)}
            total[px].append(subset["iou"][:, :, 0])
        result["faces"][g] = table
    for px, values in total.items():
        z = np.concatenate(values, axis=1).astype(float) / 65534
        result["overall"][px] = dict(
            samples=z.size,
            by_weight=dict(zip(WEIGHTS, z.mean(1).tolist(), strict=True)),
            mean=float(z.mean()),
            minimum=float(z.min()),
            p01=float(np.percentile(z, 1)),
        )
        print(style, "fractional", px, "mean %.7f min %.7f" % (z.mean(), z.min()))
    result["samples"] = sum(VISIBLE) * len(WEIGHTS) * len(SIZES)
    store(qa / "fractional.json", result)
