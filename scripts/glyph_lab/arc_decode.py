"""Check the points in a decoded OTC against the editable source, in design units.

Check the exact normalized knots and 407 public wght coordinates. The
control-point order, point classes and ends are checked in the C++ reader.
This is separate from comparison against the prior release's images.
"""

import argparse
import os
from pathlib import Path

import freetype as ft
import numpy as np
from arc_build import COUNTS, GROUPS, PEAK
from arc_holdout import WEIGHTS
from arc_recipe import compile_tools, fingerprints, run
from arc_review import MARGIN
from fit_roster import require
from pan_plan import digest, read, store

AXIS = 65536
SAMPLES = tuple(range(300, 701)) + WEIGHTS


def stats(data, peak, points, mid, n):
    require(data.shape == (4 + len(SAMPLES), 8) and np.isfinite(data).all(), "incomplete point scan")
    direct, u, v, k, fixed, different, error, gid = data.T
    require(np.all(direct[:4] == 1) and np.all(direct[4:] == 0), "wrong scan mode")
    require(np.array_equal(u[:4], [-AXIS, 0, peak, AXIS]) and np.array_equal(u[:4], v[:4]), "wrong knots")
    w = np.array(SAMPLES)
    require(np.array_equal(u[4:], w * AXIS), "missing public samples")
    ideal = np.interp(w, [300, 400, 500, 700], [-AXIS, 0, peak, AXIS])
    delta = np.abs(ideal - v[4:])
    # F2DOT14 in avar, 16.16 for user and normalized coordinates.
    require(delta.max() <= 4 and np.all(np.diff(v[4:405]) > 0), "incorrect or stalled axis")
    require(np.all((0 <= gid) & (gid < n)) and np.all(k == points) and points > 0, "unexpected population")
    knots = np.isin(v, [-AXIS, 0, AXIS])
    require(
        np.array_equal(fixed, np.where(knots, points, np.where(v == peak, mid, 0))), "wrong knot totals"
    )
    require((different == 0).all() and (error[knots] == 0).all(), "non-identical stored position")
    require((error >= 0).all() and error.max() <= 64 * MARGIN, "interpolated position exceeds guard margin")
    j = int(error.argmax())
    return dict(
        points=int(points),
        points_with_midpoint=int(mid),
        samples=int(k.sum()),
        direct_knot_points=int(fixed[:4].sum()),
        different_at_knots=int(different.sum()),
        max_axis_rounding=float(delta.max() / AXIS),
        max_point_error_funits=float(error[j] / 64),
        worst_gid=int(gid[j]),
        worst_normalized=float(v[j] / AXIS),
        worst_wght=None if direct[j] else float(u[j] / AXIS),
    )


def check(style, folder, tools, generate=True):
    font = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    masters = folder / "masters"
    qa = folder / "qa"
    qa.mkdir(exist_ok=True)
    build = read(masters / "build.json")
    require(build["sha256"] == digest(font) and style == build["style"], "OTC changed")
    result = dict(
        sha256=build["sha256"],
        style=style,
        freetype=".".join(map(str, ft.version())),
        integer_weights=[300, 700],
        fractional_weights=WEIGHTS,
        normalized_knots=[-1, 0, PEAK[style] / 16384, 1],
        margin_funits=MARGIN,
        faces={},
    )
    for i, g in enumerate(GROUPS):
        base = masters / g
        require(fingerprints(base) == build["files"][g], "master changed")
        keep = np.fromfile(base / "mid.keep", dtype="u1")
        rows = np.loadtxt(base / "boxes.tsv", skiprows=1, dtype=np.int64, usecols=[5], ndmin=1)
        require(len(rows) == len(keep) == COUNTS[i] and keep.max() <= 1, "wrong master dimensions")
        report = qa / (g + "-decode.tsv")
        if generate:
            run(tools / "arc_decode", font, i, base / "source.bgv", base / "mid.keep", PEAK[style], report)
        info = stats(np.loadtxt(report, skiprows=1), PEAK[style] * 4, rows.sum(), rows @ keep, COUNTS[i])
        result["faces"][g] = dict(info, table=digest(report))
        print(g, info)
    store(qa / "decoded.json", result)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("style", choices=PEAK)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--tools", type=Path)
    a = ap.parse_args()
    require(a.jobs > 0, "invalid jobs")
    os.environ["OMP_NUM_THREADS"] = str(a.jobs)
    tools = a.tools or a.folder / "bin"
    if not a.tools:
        compile_tools(tools, ("arc_decode",))
    check(a.style, a.folder, tools)
