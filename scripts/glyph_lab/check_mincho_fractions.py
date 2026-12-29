"""Recheck the 3,046 Mincho candidates at every normalized 16.16 position."""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from bunsen_gothic.gothic_sweep import compile_checker
from duo_otc import require
from fontTools.ttLib import TTFont

LAB = Path(__file__).resolve().parent
DATA = LAB.parents[1] / "docs/bunsen-1.0"
SAMPLES = {"MJ": 2717, "GJ": 329}
ROUNDING_CASE = ("MJ", 46768)
LOW = (-65536, -65536, 0)
SUPPORTS = (
    [LOW, (0, 65536, 65536)],
    [LOW, (0, 18940, 65536), (18940, 65536, 65536)],
)


def sample():
    result = {face: [] for face in SAMPLES}
    for line in (DATA / "mincho-rc-sample.txt").read_text().splitlines():
        face, *ids = line.split()
        result[face].extend(map(int, ids))
    for face, ids in result.items():
        require(ids == sorted(set(ids)) and len(ids) == SAMPLES[face], face)
    return result


def check_junction(glyph, light):
    """MJ046263. Rule out a second intersection of the two adjacent curves."""
    p = range(45, 50)
    require(
        [glyph.flags[i] & 1 for i in p] == [1, 0, 1, 0, 1]
        and not set(range(45, 49)).intersection(glyph.endPtsOfContours),
        "Unexpected contour at 47",
    )
    blend = Fraction(21846, 65536)
    points = [
        tuple(
            a + blend * b for a, b in zip(glyph.coordinates[i], light[i], strict=True)
        )
        for i in p
    ]
    x, y = zip(*points, strict=True)
    # Tracing backward and forward from point 47 gives x offsets 4s², 29t².
    require([a - x[2] for a in x] == [4, 0, 0, 0, 29], "Unexpected offsets")
    # Hence t = 2s/sqrt(29). The linear and quadratic coefficients of
    # y_left(s) - y_right(t) are both positive, using 2/sqrt(29) > 1/3.
    u, w = (2 * (y[j] - y[2]) for j in (1, 3))
    v, z = y[0] - y[2] - u, y[4] - y[2] - w
    require(w < 0 and 3 * u > w and 29 * v > 4 * z, "Cannot exclude intersection")


def outline(font, face, gid):
    name = font.getGlyphName(gid)
    glyph = font["glyf"][name]
    require(not glyph.isComposite() and glyph.numberOfContours > 0, name)
    variants = font["gvar"].variations[name]
    supports = [tuple(round(x * 65536) for x in v.axes["wght"]) for v in variants]
    require(supports in SUPPORTS, f"Unexpected gvar support for {gid}")
    ends = set(glyph.endPtsOfContours)
    for v in variants:
        if None in v.coordinates:
            v.calcInferredDeltas(
                list(glyph.coordinates) + [(0, 0)] * 4, glyph.endPtsOfContours
            )
    if (face, gid) == ROUNDING_CASE:
        check_junction(glyph, variants[0].coordinates)
    yield f"{gid} {len(glyph.coordinates)} {len(variants)}\n"
    for j, (x, y) in enumerate(glyph.coordinates):
        delta = " ".join(
            f"{dx} {dy}" for dx, dy in (v.coordinates[j] for v in variants)
        )
        yield f"{x} {y} {glyph.flags[j] & 1} {int(j in ends)} {delta}\n"


def read_result(command, ids, stdin=None):
    data = subprocess.check_output(command, text=True, input=stdin)
    result = list(csv.DictReader(data.splitlines(), delimiter="\t"))
    require([int(row["gid"]) for row in result] == ids, "Incomplete audit")
    require(not any(int(row["winding"]) for row in result), "Winding reversal")
    return result


def check(path, audit, linear, focus=False):
    ids = sample()
    with (DATA / "mincho-fractions.tsv").open(encoding="utf-8") as stream:
        prior = {
            (r["face"], int(r["gid"])): r
            for r in csv.DictReader(stream, delimiter="\t")
        }
    require(len(prior) == 110, "Expected 110 historical warnings")
    require(
        prior.keys() | {ROUNDING_CASE}
        <= {(face, gid) for face, group in ids.items() for gid in group},
        "Incomplete reference set",
    )
    for index, (face, group) in enumerate(ids.items()):
        if focus:
            group = [
                k for k in group if (face, k) in prior or (face, k) == ROUNDING_CASE
            ]
        flagged = positions = 0
        with TTFont(path, fontNumber=index, lazy=True) as font:
            require(font["head"].unitsPerEm == 2048, "Wrong units per em")
            require([a.axisTag for a in font["fvar"].axes] == ["wght"], "Wrong axis")
            for start in range(0, len(group), 96):
                batch = group[start : start + 96]
                data = "".join(s for gid in batch for s in outline(font, face, gid))
                ft = read_result(
                    [audit, path, str(index), "--blend", *map(str, batch)], batch
                )
                direct = read_result([linear], batch, data)
                for gid, a, b in zip(batch, ft, direct, strict=True):
                    key = (face, gid)
                    old = prior.get(key)
                    expected = (0, 0)
                    if old and not int(old["linear_positions"]):
                        expected = int(old["first_blend"]), int(old["ft_positions"])
                    require(int(a["samples"]) == 131073, f"Incomplete sweep {key}")
                    require(
                        (int(a["first"]), int(a["new_hits"])) == expected,
                        f"FreeType {key} {a}",
                    )
                    analytic = (
                        (-21846, 1, "46,48") if key == ROUNDING_CASE else (0, 0, "0,0")
                    )
                    require(
                        (int(b["first"]), int(b["new_hits"]), b["pair"]) == analytic,
                        f"Linear {key} {b}",
                    )
                    flagged += int(a["new_hits"]) > 0
                    positions += int(a["new_hits"])
                print(face, start + len(batch), "/", len(group), flush=True)
        print(face, "FreeType", flagged, "glyphs", positions, "positions", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--focus", action="store_true", help="Only the 110 + 1 known cases")
    args = p.parse_args()
    with TemporaryDirectory() as tmp:
        audit, linear = Path(tmp) / "audit", Path(tmp) / "linear"
        compile_checker(audit)
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-O3",
                "-std=c++20",
                "-fopenmp",
                LAB / "mincho_linear.cc",
                "-o",
                linear,
            ],
            check=True,
        )
        check(args.font, audit, linear, args.focus)


if __name__ == "__main__":
    main()
