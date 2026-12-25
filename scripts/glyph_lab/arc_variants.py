"""Compare distinct MJ glyph IDs reached via the same base character.

This is an engineering test of pixel differences, not a recognition test.
"""

import argparse
import os
import subprocess
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from arc_build import SOURCE
from arc_duo_study import DUO
from arc_recipe import compile_tools, run
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, reach, store

SIZES = (12, 14, 16, 18, 20, 24, 28, 32, 40, 48, 64, 96)
MODES = ("none", "normal", "light", "native")
WEIGHTS = (300, 400, 473, 500, 600, 700)
REF = 192
DTYPE = np.dtype([("sum", "<u4"), ("binary", "<u4"), ("peak", "<u4")])


def pairs_for(cmap):
    groups = defaultdict(dict)
    for seq, gid in sorted(cmap.items(), key=lambda e: (len(e[0]), e[0])):
        if gid:
            groups[seq[0]].setdefault(gid, seq)
    records = {}
    for _, group in sorted(groups.items()):
        for a, b in combinations(sorted(group), 2):
            records.setdefault((a, b), (group[a], group[b]))
    return dict(sorted(records.items()))


def roster(path):
    with TTFont(path, fontNumber=0, lazy=True) as f:
        return pairs_for(reach(f))


def conditions(duo, old):
    yield from ((w, REF, 0) for w in WEIGHTS)
    for px in SIZES:
        for m in range(1 if old else (4 if duo else 3)):
            yield (400, px, m)


def freetype_version(tools):
    # The renderer links to native FreeType. A Python wheel can bundle another build.
    return subprocess.check_output(
        [tools / "arc_variants", "--freetype-version"], text=True
    ).strip()


def render(tools, folder, name, font, items, checks):
    pos = folder / (name + "-conditions.tsv")
    np.savetxt(pos, np.array(checks), delimiter="\t", fmt="%d")
    path = folder / (name + ".bin")
    run(tools / "arc_variants", font, folder / "pairs.tsv", pos, path)
    rows = np.fromfile(path, DTYPE).reshape(len(checks), len(items))
    require(
        np.all((rows["sum"] == 0) == (rows["peak"] == 0)) and rows["peak"].max() <= 255,
        "invalid variant data",
    )
    return rows


def evaluate(tools, folder, name, font, items, duo=False, old=False):
    checks = list(conditions(duo, old))
    rows = render(tools, folder, name, font, items, checks)
    return dict(zip(checks, rows, strict=True))


def count(mask):
    return int(np.count_nonzero(mask))


def compare(reference, x):
    # Extra counts use a strict high-resolution separation threshold.
    # Also report exact collisions with no threshold for all visible pairs.
    visible = reference["peak"] > 0
    clear = reference["peak"] >= 128
    return dict(
        reference_different=count(visible),
        reference_strong=count(clear),
        exact_equal=count(x["sum"] == 0),
        equal_after_binary=count(x["binary"] == 0),
        became_equal=count(visible & (x["peak"] == 0)),
        strong_equal=count(clear & (x["peak"] == 0)),
        strong_binary_equal=count(clear & (x["binary"] == 0)),
        strong_below_32=count(clear & (x["peak"] < 32)),
        strong_at_least_128=count(clear & (x["peak"] >= 128)),
        became_different=count(~visible & (x["sum"] > 0)),
    )


def examples(items, reference, start, end, n=4):
    a = start["peak"].astype(int)
    b = end["peak"].astype(int)
    strong = reference["peak"] >= 128
    labels = list(items.values())
    # One set where peak contrast decreases, one where it increases.
    output = []
    for sign in (1, -1):
        condition = strong & ((b - a) * sign < 0)
        order = np.argsort((b - a) * sign, kind="stable")
        for i in order[condition[order]][:n]:
            left, right = labels[i]
            output.append([list(left), list(right), int(a[i]), int(b[i])])
    return output


def study(style, font, folder, tools, old=None):
    duo = style == "Duo"
    folder.mkdir(parents=True, exist_ok=True)
    if duo:
        require(old is None and digest(font) == DUO["Screen"], "expected v0.11.0 Duo Screen")
    else:
        require(old and digest(old) == SOURCE[style], "expected v0.10.0 comparison font")
    items = roster(font)
    require(len(items) == (8267 if duo else 16962), "unexpected variant repertoire")
    np.savetxt(folder / "pairs.tsv", np.asarray(list(items)), delimiter="\t", fmt="%d")
    current = evaluate(tools, folder, "current", font, items, duo)
    if old:
        require(items == roster(old), "different variant coverage")
        original = evaluate(tools, folder, "original", old, items, old=True)
    else:
        original = current
    result = dict(
        style=style,
        sha256=digest(font),
        freetype=freetype_version(tools),
        pairs=len(items),
        reference=REF,
        source=digest(old) if old else digest(font),
        weights={},
        sizes={},
        examples={},
        tool=digest(tools / "arc_variants"),
        recipe=digest(Path(__file__)),
    )
    for w in WEIGHTS:
        key = (w, REF, 0)
        result["weights"][w] = compare(original[key], current[key])
    ref = current[400, REF, 0]
    for px in SIZES:
        policy = result["sizes"][px] = {}
        nohint = current[400, px, 0]
        if old:
            policy["old"] = compare(original[400, REF, 0], original[400, px, 0])
        for m, mode in enumerate(MODES[: 4 if duo else 3]):
            test = current[400, px, m]
            policy[mode] = compare(ref, test)
            if m:
                result["examples"][f"{mode}-{px}"] = examples(items, ref, nohint, test)
    store(folder / "variants.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("style", choices=[*SOURCE, "Duo"])
    p.add_argument("font", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--old", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--tools", type=Path)
    args = p.parse_args()
    os.environ["OMP_NUM_THREADS"] = str(args.jobs)
    tools = args.tools or args.folder / "bin"
    if not args.tools:
        compile_tools(tools, ["arc_variants"])
    study(args.style, args.font, args.folder, tools, args.old)
