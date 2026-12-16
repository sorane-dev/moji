"""Vector test of the 71 Regular MJ component decisions.

Can a small circular probe travel from the indicated patch of white
to the outside without crossing ink? Grow the *printed* contour by
the radius and test whether the point still lies in unbounded white.
The figure is local to one probe and does not score readability.
"""

import argparse
import json
import logging
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import pairwise
from math import hypot
from pathlib import Path

import cv2
import numpy as np
import pyclipper as clip
from check_definition_prints import LEVELS, ascent, placed, regions
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from sources import hash_of

from .plates import HOME, PANEL, ROOT, check, read

SCALE = 4096
N = 512
SEEK = 128
TOLERANCES = (0.025, 0.00625)


def flat(a, b, c, err):
    u, v = b[0] - a[0], b[1] - a[1]
    dx, dy = c[0] - a[0], c[1] - a[1]
    length = dx * dx + dy * dy
    at = min(1.0, max(0.0, (u * dx + v * dy) / length)) if length else 0.0
    return hypot(u - at * dx, v - at * dy) <= err


def split(poly):
    left, right = [], []
    while poly:
        left.append(poly[0])
        right.append(poly[-1])
        poly = [((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5) for a, b in pairwise(poly)]
    return left, right[::-1]


class Paths(BasePen):
    """TrueType quadratics and CFF cubics in a common 1000 units/em."""

    def __init__(self, font, error):
        self.gs = font.getGlyphSet()
        super().__init__(self.gs)
        self.scale = 1000.0 / font["head"].unitsPerEm
        self.asc = ascent(font) * 1000
        self.rings = []
        self.current = []
        self.error = error

    def point(self, p):
        return p[0] * self.scale, self.asc - p[1] * self.scale

    def _moveTo(self, p):
        check(not self.current, "unclosed contour")
        self.current = [self.point(p)]

    def _lineTo(self, p):
        self.current.append(self.point(p))

    def subdivide(self, poly, depth=0):
        if all(flat(poly[0], q, poly[-1], self.error) for q in poly[1:-1]):
            self.current.append(poly[-1])
        else:
            check(depth < 24, "subdivision did not converge")
            for arc in split(poly):
                self.subdivide(arc, depth + 1)

    def _curveToOne(self, a, b, c):
        self.subdivide([self.current[-1], self.point(a), self.point(b), self.point(c)])

    def _qCurveToOne(self, a, b):
        self.subdivide([self.current[-1], self.point(a), self.point(b)])

    def _closePath(self):
        points = [(round(x * SCALE), round(y * SCALE)) for x, y in self.current]
        if len(set(points)) >= 3:
            self.rings.append(points)
        self.current = []

    def _endPath(self):
        self._closePath()

    def paths(self, glyph):
        self.rings = []
        self.gs[glyph].draw(self)
        check(self.rings and not self.current, "open or empty glyph")
        return merge(self.rings)


def merge(rings):
    union = clip.Pyclipper()
    union.AddPaths(rings, clip.PT_SUBJECT, True)
    result = union.Execute(clip.CT_UNION, clip.PFT_NONZERO, clip.PFT_NONZERO)
    check(result, "empty ink")
    return result


def grow(paths, radius, err):
    if radius == 0:
        return paths
    pen = clip.PyclipperOffset(2.0, err * SCALE)
    pen.AddPaths(paths, clip.JT_ROUND, clip.ET_CLOSEDPOLYGON)
    return pen.Execute(radius * SCALE)


def state(paths, point):
    # The union has oppositely oriented holes. A point enclosed by any
    # outer ring cannot reach the outside even if a hole contains it.
    winding = 0
    enclosed = False
    for p in paths:
        hit = clip.PointInPolygon(point, p)
        if hit == -1:
            return "ink"
        if hit == 1:
            enclosed = True
            winding += 1 if clip.Orientation(p) else -1
    if winding:
        return "ink"
    return "enclosed" if enclosed else "outside"


def clearance(paths, seed, err):
    point = tuple(round(t * SCALE) for t in seed)
    initial = state(paths, point)
    check(initial != "ink", "selected site is inside ink")
    if initial == "enclosed":
        return {"status": "enclosed", "width": 0.0}
    high = 1.0

    def probe(radius):
        return state(grow(paths, radius, err), point)

    while probe(high) == "outside":
        high *= 2.0
        check(high <= 1024, "point too distant")
    low = 0.0
    while high - low > 0.003:
        mid = 0.5 * (low + high)
        if probe(mid) == "outside":
            low = mid
        else:
            high = mid
    # Once the ink reaches the seed, we can make no stronger claim
    # about the neck itself. Report the seed-limited value explicitly.
    return {
        "status": "seed" if probe(high) == "ink" else "neck",
        "width": round(low + high, 4),
    }


def points(raw, field):
    check(field["kind"] == "new_counters", "wrong warning")
    seg = regions(raw < LEVELS[0], False)
    hits = []
    for j in np.flatnonzero(seg.size):
        y, x = divmod(np.flatnonzero(seg.ids == j), SEEK)
        box = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
        if (
            abs(len(x) / field["area"] - 1) < 0.25
            and max(abs(b - c) for b, c in zip(box, field["rect"], strict=True)) <= 2
        ):
            hits.append((seg.ids == j).reshape(SEEK, SEEK))
    check(len(hits) == 1, "ambiguous white patch")
    return hits[0]


def anchor(patch, mask):
    # A whole starting disk is constrained to the white region measured
    # at 128 px and to ink-free pixels in both unhinted 512 px proofs.
    scale = N // SEEK
    white = mask & patch.repeat(scale, 0).repeat(scale, 1)
    dt = cv2.distanceTransform(
        white.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
    )
    y, x = divmod(int(dt.argmax()), N)
    check(dt[y, x] > 1.5, "no common interior")
    return [(p + 0.5) * 1000 / N for p in (x, y)]


@dataclass
class Volume:
    font: TTFont
    large: object
    small: object
    pens: list

    def ink(self, which, char):
        name = self.font.getBestCmap()[ord(char)]
        return self.pens[which].paths(name)

    def draw(self, char):
        arr = self.large.draw(char)
        check(arr is not None, "missing ink")
        return arr


def compare(seed, sets):
    values = [clearance(p, seed, tol) for p, tol in zip(sets, TOLERANCES, strict=True)]
    final = values[-1]
    return {
        **final,
        "coarse": values[0]["width"],
        "stable": bool(
            values[0]["status"] == final["status"]
            and abs(values[0]["width"] - final["width"]) < 0.1
        ),
    }


def measure(regular, alternate, case, fmt):
    c = case["character"]
    fields = case[fmt][0]
    check(fields and not case[fmt][-1], "unchanged warning")
    a = regular.small.draw(c)
    common = (regular.draw(c) < 128) & (alternate.draw(c) < 128)
    outlines = [
        [v.ink(k, c) for k in range(len(TOLERANCES))] for v in [regular, alternate]
    ]
    result = []
    used = np.zeros_like(a, dtype=bool)
    for field in fields:
        patch = points(a, field)
        check(not np.any(used & patch), "reused patch")
        used |= patch
        seed = anchor(patch, common)
        x, y = [compare(seed, series) for series in outlines]
        delta = y["width"] - x["width"]
        result.append(
            {
                "seed": seed,
                "box": field["rect"],
                "before": x,
                "after": y,
                "delta": round(delta, 4),
            }
        )
    return result


def render(root, report, policy, examples):
    declared = read(root / "plans" / policy / (PANEL + "-check.json"))
    check(declared["verified"], "unverified report")
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    records = {}
    groups = report["cases"]
    cv2.setNumThreads(1)
    manifest = {}
    for fmt in ("ttf", "otf"):
        with ExitStack() as ctx:
            sources = []
            for index, (folder, tag) in enumerate(
                [("next", ""), (policy, "-BookCombined")]
            ):
                path = root / "fonts" / folder / f"BunsenMincho{tag}-MJ.{fmt}"
                key = hash_of(path)
                check(
                    key == declared["measurements"][fmt][index]["compiled"]["mj"],
                    "different file",
                )
                manifest[folder + "-" + fmt] = key
                font = ctx.enter_context(TTFont(path))
                pens = [Paths(font, e) for e in TOLERANCES]
                sources.append(
                    Volume(font, placed(path, N, 0), placed(path, SEEK, 0), pens)
                )
            for name, row in groups.items():
                char = row["character"]
                if examples and char not in examples:
                    continue
                rec = records.setdefault(name, {"character": char, "pen": row["pen"]})
                rec[fmt] = measure(*sources, row, fmt)
                if examples:
                    print(name, char, fmt, rec[fmt], flush=True)
    check(
        not examples or {t["character"] for t in records.values()} == set(examples),
        "missing example",
    )
    summary = {}
    for fmt in ("ttf", "otf"):
        counts = Counter()
        for r in records.values():
            for v in r[fmt]:
                counts[v["before"]["status"] + "-" + v["after"]["status"]] += 1
                counts["unstable"] += int(
                    not v["before"]["stable"] or not v["after"]["stable"]
                )
        summary[fmt] = counts
    return {
        "scope": "All marked new counters in the selected Regular MJ examples. Diameter of the largest circular probe that can still reach the unbounded exterior, 1000/em. The seed is fixed in both volumes. 'seed' means ink reaches the seed itself. 'enclosed' means no route exists at radius zero. Estimated numerically, no hints. Not legibility or preference.",
        "policy": policy,
        "subset": bool(examples),
        "chordAndOffsetTolerance": TOLERANCES,
        "sources": manifest,
        "summary": summary,
        "records": records,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--examples", default="")
    p.add_argument("--policy", choices=("subset", "press"), default="subset")
    opt = p.parse_args()
    report = read(HOME / "selection.json")
    measurements = render(ROOT, report, opt.policy, opt.examples)
    print(measurements["summary"])
    opt.out.write_text(
        json.dumps(measurements, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
