"""Report spatial matches of white enclosures, including sensitivity to the gray threshold."""

import argparse
from pathlib import Path

import freetype as ft
import numpy as np
from arc_build import GROUPS, SOURCE
from arc_review import VISIBLE
from arc_screen_report import MODES, grid
from arc_screen_report import SIZES as SCREEN_SIZES
from fit_roster import require
from pan_plan import digest, store

SIZES = (12, 16, 24, 32, 48, 64, 96)
FIELDS = ("ref", "seen", "match", "large", "largeMatch")
THRESHOLDS = (96, 128, 160)


def read_counts(file, population):
    names = ["gid", *(f"{px}_{mode}_{k}" for px in SIZES for mode in MODES for k in FIELDS)]
    with file.open() as f:
        require(f.readline().split() == names, "unexpected counter comparison")
        data = np.loadtxt(f, dtype=np.int32, ndmin=2)
    n = len(data)
    require(n == population and data[0, 0] > 0 and np.all(np.diff(data[:, 0]) > 0), "wrong population")
    a = data[:, 1:].reshape(n, len(SIZES), len(MODES), len(FIELDS))
    ref, seen, match, large, good = np.moveaxis(a, -1, 0)
    require(
        np.all(ref == ref[:, 0, 0, None, None]) and np.all(large == large[:, :, 0, None]),
        "reference mismatch",
    )
    require(
        a.min() >= 0
        and np.all(
            (large <= ref)
            & (match <= np.minimum(ref, seen))
            & (good <= np.minimum(large, match))
            & (match - good <= ref - large)
        ),
        "impossible matches",
    )
    return data[:, 0].copy(), a


def summarize(a):
    result = {}
    for j, px in enumerate(SIZES):
        result[px] = {}
        for k, mode in enumerate(MODES):
            x = a[:, j, k]
            ref, seen, match, large, good = map(int, x.sum(axis=0))
            result[px][mode] = dict(
                reference=ref,
                observed=seen,
                matched=match,
                missing=ref - match,
                extra=seen - match,
                large_reference=large,
                large_matched=good,
                recall=match / ref if ref else None,
                large_recall=good / large if large else None,
                glyphs_missing_any=int((x[:, 0] > x[:, 2]).sum()),
                glyphs_with_extra=int((x[:, 1] > x[:, 2]).sum()),
                equal_counts_but_moved=int(((x[:, 0] == x[:, 1]) & (x[:, 0] > x[:, 2])).sum()),
            )
    return result


def metadata(font, weight):
    return dict(
        font=font.name,
        sha256=digest(font),
        freetype=".".join(map(str, ft.version())),
        wght=weight or "default",
        reference_px=192,
        min_iou=0.25,
        connectivity=4,
        sizes=SIZES,
        modes=MODES,
        large_min_area=1,
        faces={},
    )


def sensitivity(qa, style):
    font = qa.parent / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    result = metadata(font, 400)
    groups = []
    for i, g in enumerate(GROUPS):
        result["faces"][g] = {}
        base = None
        for cutoff in THRESHOLDS if g == "GJ" else [128]:
            path = qa / f"{g}-counters-{cutoff}.tsv"
            ids, a = read_counts(path, VISIBLE[i])
            if base is None:
                base = ids
            require(np.array_equal(base, ids), "threshold changed GIDs")
            result["faces"][g][cutoff] = dict(sizes=summarize(a), data=digest(path))
            if cutoff == 128:
                # The count-only scan uses a separate union-find implementation.
                # Verify every projected target at their shared sizes.
                screen = grid(qa / f"{g}-screen.bin", i)
                seen = screen[1, 1:]["spaces"].reshape(len(SCREEN_SIZES), len(MODES), len(ids))
                require(
                    SIZES[: len(SCREEN_SIZES)] == SCREEN_SIZES
                    and np.array_equal(a[:, : len(SCREEN_SIZES), :, 1].transpose(1, 2, 0), seen),
                    "different component counts or order",
                )
                groups.append(a)
    result["all"] = {128: dict(sizes=summarize(np.concatenate(groups)), visible=sum(VISIBLE))}
    store(qa / "counters.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("qa", type=Path)
    p.add_argument("style", choices=SOURCE)
    sensitivity(**vars(p.parse_args()))
