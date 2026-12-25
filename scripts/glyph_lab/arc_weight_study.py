"""Test explicit weight changes against fixed Regular at four pixel origins.

Count precision as well as recall. Moving to a heavier weight changes
the intended style, so a gain in this metric alone is not a reason to
change a user's chosen weight. Results are for this rendering stack.
"""

import argparse
import csv
import os
from itertools import product
from pathlib import Path

import freetype as ft
from arc_build import GROUPS, SOURCE
from arc_duo_study import DUO
from arc_recipe import compile_tools, run
from arc_review import VISIBLE
from fit_roster import require
from pan_plan import digest, store

WEIGHTS = (300, 350, 400, 425, 450, 475, 500, 550, 600, 700)
MODES = ("normal", "light", "native")
SETTINGS = tuple((w, "none") for w in WEIGHTS) + tuple((400, m) for m in MODES)
SIZES = (12, 16, 24, 32, 48)
OFFSETS = (0, 32)
LEVELS = (96, 128, 160)
FIELDS = ("glyphs", "ref", "seen", "match", "ink", "changed")
SAMPLES = tuple(product(OFFSETS, OFFSETS, LEVELS))


def load(path, n):
    with path.open(encoding="ascii") as stream:
        records = {}
        fixed = {}
        for row in csv.DictReader(stream, delimiter="\t"):
            a, b, size = int(row["weight"]), row["mode"], int(row["px"])
            x, y, level = (int(row[k]) for k in ("x64", "y64", "cutoff"))
            key = (a, b, size, x, y, level)
            entry = tuple(int(row[k]) for k in FIELDS)
            total, ref, seen, match, ink, changed = entry
            require(
                key not in records
                and n == total
                and 0 <= match <= min(ref, seen)
                and ref > 0
                and ink > 0
                and 0 <= changed <= total,
                "invalid threshold rows",
            )
            require(fixed.setdefault(level, ref) == ref, "different counter reference")
            require(fixed.setdefault(key[:-1], ink) == ink, "different gray levels at the same position")
            records[key] = entry
    expected = {(w, m, px, x, y, t) for w, m in SETTINGS for px in SIZES for x, y, t in SAMPLES}
    require(set(records) == expected, "missing weights, sizes, origins or thresholds")
    return records


def tally(records, subset, w, m, px):
    def combine(weight, mode):
        return tuple(
            map(
                sum,
                zip(
                    *(t[weight, mode, px, x, y, level] for x, y, level in subset for t in records),
                    strict=True,
                ),
            )
        )

    count, ref, seen, match, ink, changed = combine(w, m)
    return dict(
        samples=count,
        reference=ref,
        observed=seen,
        matched=match,
        missing=ref - match,
        extra=seen - match,
        any_mismatch=changed,
        ink_relative_to_regular=ink / combine(400, "none")[4],
        precision=match / seen if seen else None,
        recall=match / ref,
        f1=2 * match / (ref + seen),
    )


def report(records):
    data = {}
    for w, m in SETTINGS:
        key = str(w) if m == "none" else m
        data[key] = {}
        for px in SIZES:
            all_rows = tally(records, SAMPLES, w, m, px)
            by_cutoff = {
                level: tally(records, [k for k in SAMPLES if k[2] == level], w, m, px) for level in LEVELS
            }
            by_origin = {
                f"{x}-{y}": tally(records, [(x, y, t) for t in LEVELS], w, m, px)
                for x, y in product(OFFSETS, repeat=2)
            }
            control = tally(records, [(0, 0, 128)], w, m, px)
            data[key][px] = dict(pooled=all_rows, cutoff=by_cutoff, origin=by_origin, integer_128=control)
    return data


def study(style, font, out, tools):
    out.mkdir(parents=True, exist_ok=True)
    sha = digest(font)
    if style == "Duo":
        require(DUO["Screen"] == sha, "use the v0.11.0 Duo Screen file")
        visible = (61349, 9420)
    else:
        visible = VISIBLE
    inputs = {}
    hashes = {}
    for i, n in enumerate(visible):
        g = GROUPS[i]
        path = out / f"{style}-{g}.tsv"
        run(tools / "arc_ppem", font, i, path)
        inputs[g] = load(path, n)
        hashes[g] = digest(path)
    store(
        out / f"{style}-weight.json",
        dict(
            sha256=sha,
            style=style,
            freetype=".".join(map(str, ft.version())),
            renderer=digest(tools / "arc_ppem"),
            raw=hashes,
            reference_px=192,
            reference_wght=400,
            min_iou=0.25,
            thresholds=LEVELS,
            offsets_64=OFFSETS,
            sizes=SIZES,
            weights=WEIGHTS,
            groups={g: report([d]) for g, d in inputs.items()},
            overall=report(list(inputs.values())),
        ),
    )


def verify(directory, style, font_sha256):
    """Recompute each published aggregate from its small, typed TSV files."""
    import json

    path = directory / f"{style}-weight.json"
    data = json.loads(path.read_text())
    require(
        data["style"] == style
        and data["sha256"] == font_sha256
        and data["reference_wght"] == 400
        and data["reference_px"] == 192
        and data["min_iou"] == 0.25
        and data["thresholds"] == list(LEVELS)
        and data["offsets_64"] == list(OFFSETS)
        and data["sizes"] == list(SIZES)
        and data["weights"] == list(WEIGHTS),
        "different weight study",
    )
    tables = {}
    streams = []
    visible = (61349, 9420) if style == "Duo" else VISIBLE
    for idx, n in enumerate(visible):
        group = GROUPS[idx]
        table = directory / f"{style}-{group}.tsv"
        require(data["raw"][group] == digest(table), "stale phase table")
        tables[group] = table
        rows = load(table, n)
        require(data["groups"][group] == json.loads(json.dumps(report([rows]))), "different group summary")
        streams.append(rows)
    require(data["overall"] == json.loads(json.dumps(report(streams))), "different overall summary")
    return path, tables


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("style", choices=(*SOURCE, "Duo"))
    p.add_argument("font", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--tools", type=Path)
    args = p.parse_args()
    require(args.jobs >= 1, "invalid job count")
    os.environ["OMP_NUM_THREADS"] = str(args.jobs)
    tools = args.tools or args.out / "bin"
    if not args.tools:
        compile_tools(tools, ["arc_ppem"])
    study(args.style, args.font, args.out, tools)
