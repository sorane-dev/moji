"""Locate prolonged left tapers, excluding oblique cuts and stroke junctions."""

from __future__ import annotations

import ctypes as c
import math
import os
import subprocess
import tempfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import cv2
import numpy as np

from bunsen_gothic.gothic_quality import render
from noto_parts import check

from ..static import SCALE

# Distances measured from the furthest point of the end, in pen widths.
DEPTHS = np.array(
    [0.08, 0.20, 0.33, 0.46, 0.60, 0.75, 0.90, 1.05, 1.20, 1.4, 1.6, 1.8, 2.0, 2.3, 2.6]
)


@dataclass(frozen=True)
class End:
    ring: int
    unit: float
    tip: complex
    inward: complex
    widths: tuple[float, ...]
    centers: tuple[float, ...]

    def tapered(self):
        # A Noto Sans 人 also looks narrow at its extreme tip. Test how
        # much width has returned at 0.75 versus 1.4 pen widths inward.
        w = self.widths
        angle = math.degrees(math.atan2(-self.inward.imag, -self.inward.real))
        return (
            98 < angle < 179.1
            and 0 < w[0] < 0.22
            and w[2] < 0.55
            and w[3] < 0.68
            and w[4] < 0.71
            and w[5] < 0.85
            and w[6] < 1
            and 0.44 < w[9] < 1.48
            and w[5] < 0.85 * w[9]
            and w[7] < 0.94 * w[9]
        )

    def depth(self):
        # A widening throat, a sudden step or a turning flank indicates
        # a join. The connected part of the stroke must stay intact.
        w, c = self.widths, self.centers
        for j in range(6, len(w)):
            dx = DEPTHS[j] - DEPTHS[j - 1]
            slope = (w[j] - w[j - 1]) / dx
            if (
                w[j] > 1.30
                or slope < -0.24
                or abs(c[j] - c[j - 1]) > 0.36 * dx
                or (slope > 0.52 and j > 9)
                or (slope > 0.77 and j > 6)
            ):
                return j - 1
        return len(w) - 1


@cache
def native():
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "profile.so"
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++20",
                "-O3",
                "-ffp-contract=off",
                "-fPIC",
                "-shared",
                "-I",
                str(root.parent.parent),
                str(root / "profile.cc"),
                "-o",
                str(out),
            ],
            check=True,
        )
        fn = c.CDLL(str(out)).profiles
    fn.argtypes = [c.c_void_p] * 3 + [
        c.c_int,
        c.c_double,
        c.c_void_p,
        c.c_int,
        c.c_void_p,
        c.c_int,
    ]
    fn.restype = c.c_int
    return fn


def pen_width(face, gid):
    # Median of the foreground distance ridges. This adapts to the
    # tighter spacing in dense ideographs, without measuring the thin tip.
    a = render(face, gid, 224, pad=8, baseline=197)
    dist = cv2.distanceTransform((a >= 127).astype(np.uint8), cv2.DIST_L2, 5)
    ridge = (dist == cv2.dilate(dist, np.ones((3, 3), np.uint8))) & (dist > 2)
    if not ridge.any():
        return 68.0
    width = 2 * float(np.median(dist[ridge])) * 1000 / 224
    return min(91.0, max(40.0, round(width, 2)))


def profiles(g, unit):
    if g.numberOfContours <= 0:
        return []
    xy = np.asarray(g.coordinates, dtype=np.float64) / SCALE
    xy[:, 1] = 880 - xy[:, 1]
    flags = np.ascontiguousarray(g.flags, dtype=np.uint8)
    ends = np.ascontiguousarray(g.endPtsOfContours, dtype=np.int32)
    check(
        xy.shape == (len(flags), 2)
        and xy.flags.c_contiguous
        and len(ends) == g.numberOfContours
        and ends[0] >= 0
        and ends[-1] == len(flags) - 1
        and np.all(ends[1:] > ends[:-1])
        and 40 <= unit <= 91,
        "Invalid sweep input",
    )
    k = len(DEPTHS)
    rows = np.empty((512, 7 + 2 * k))
    n = native()(
        xy.ctypes.data,
        flags.ctypes.data,
        ends.ctypes.data,
        len(ends),
        unit,
        DEPTHS.ctypes.data,
        k,
        rows.ctypes.data,
        len(rows),
    )
    check(n >= 0, "Too many terminals")
    # Several consecutive samples may identify the same tip. Prefer
    # the one whose flanks are most nearly in the same cross section.
    result = []
    for row in sorted(rows[:n], key=lambda a: a[5]):
        ring, x, y, dx, dy, _, m = row[:7]
        tip = complex(x, y)
        if any(e.ring == ring and abs(tip - e.tip) < unit * 0.63 for e in result):
            continue
        widths = tuple(map(float, row[7 : 7 + int(m)]))
        centers = tuple(map(float, row[7 + k : 7 + k + int(m)]))
        result.append(End(int(ring), unit, tip, complex(dx, dy), widths, centers))
    return result
