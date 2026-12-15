"""Independently read proof CFFs and check simple rings and their relations.

The measurements include clipping and rounding effects on near contacts.
The audit compares each outlined ring, not a visual or a semantic label.
"""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import itertools
import json
from math import floor
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
import numpy as np
import shapely as sh
from sources import ROOT
from tip_harvest import FAMILIES, STYLE


@lru_cache(maxsize=24)
def read_cff(path):
    with TTFont(path, checkChecksums=2) as f:
        cmap = f.getBestCmap()
        shapes = f.getGlyphSet()
        out = {}
        for cp, name in cmap.items():
            if cp == 32:
                continue
            pen = RecordingPen()
            shapes[name].draw(pen)
            rings = []
            for op, points in pen.value:
                if op == "moveTo":
                    rings.append([])
                if op == "closePath":
                    r = rings[-1]
                    if r[:2] != r[-2:]:
                        r.extend([1, *r[:2]])
                    continue
                if op == "curveTo":
                    rings[-1].append(3)
                if op == "lineTo":
                    rings[-1].append(1)
                assert op in ("moveTo", "lineTo", "curveTo")
                for x, y in points:
                    rings[-1].extend([x, 880 - y])
            out[chr(cp)] = rings
        return out


@lru_cache(maxsize=16)
def cubic(n):
    t = np.arange(1, n + 1) / n
    u = 1 - t
    return np.stack((u**3, 3 * t * u * u, 3 * u * t * t, t**3), axis=1)


def polygon(path, n):
    q = [path[:2]]
    i = 2
    while i < len(path):
        if path[i] == 1:
            q.append(path[i + 1 : i + 3])
            i += 3
        else:
            assert path[i] == 3
            q.extend(
                cubic(n)
                @ np.array([q[-1], path[i + 1 : i + 3], path[i + 3 : i + 5], path[i + 5 : i + 7]])
            )
            i += 7
    assert path[:2] == path[-2:] and len(q) >= 3
    line = sh.LineString(q)
    return line


def signature(rings, n):
    # A contained counter can disappear even when no two outlines cross.
    # Winding is compared separately from line intersections.
    shapes = np.array([polygon(p, n) for p in rings], dtype=object)
    simple = sh.is_simple(shapes)
    signs = sh.is_ccw(shapes)
    bad = frozenset(np.flatnonzero(~simple).tolist())
    pairs = np.array(list(itertools.combinations(range(len(rings)), 2)), dtype=int)
    masks = set()
    if len(pairs):
        lo, top, hi, bottom = sh.bounds(shapes).T
        i, j = pairs.T
        overlap = (
            (lo[i] <= hi[j]) & (lo[j] <= hi[i]) & (top[i] <= bottom[j]) & (top[j] <= bottom[i])
        )
        i = i[overlap]
        j = j[overlap]
        hit = sh.intersects(shapes[i], shapes[j])
        for a, b in zip(i[hit], j[hit]):
            masks.add((int(a), int(b), "contact"))
        for a, b in zip(i[~hit], j[~hit]):
            if not simple[a] or not simple[b]:
                continue
            for k, other in [(a, b), (b, a)]:
                if sh.contains(sh.Polygon(shapes[k]), sh.get_point(shapes[other], 0)):
                    masks.add((int(k), int(other), "contains"))
    return bad, set(np.flatnonzero(signs).tolist()), masks


def delta(before, after):
    changes = {}
    for label, values in [
        ("newCross", after[0] - before[0]),
        ("resolvedCross", before[0] - after[0]),
        ("winding", before[1] ^ after[1]),
        ("newPair", after[2] - before[2]),
        ("lostPair", before[2] - after[2]),
    ]:
        if values:
            changes[label] = sorted(values)
    return changes


def check_font(inputs):
    root, name = inputs
    header = json.loads((root / (name + ".json")).read_text())
    modes = ["original", "auto", "locked"]
    failures = []
    counts = Counter()
    controls = Counter()
    total = 0
    glyphs = 0
    roles = [[0] * 6 for _ in range(4)]
    for line in (root / (name + ".jsonl")).open():
        doc = json.loads(line)
        c = doc["c"]
        glyphs += 1
        total += len(doc["original"])
        for kind in doc["truth"]:
            roles[kind][0] += 1
        for layer, kind, good, pre, ok, why in doc["edits"]:
            v = roles[kind]
            v[1] += 1
            v[2] += good
            v[3] += pre
            v[4] += ok
            v[5] += good * ok
            controls[why if ok else "kept"] += 1
        counts["withSelection"] += bool(doc["edits"])
        counts["withChange"] += any(row[4] for row in doc["edits"])
        counts["sameOuter"] += any(
            n > 1 for n in Counter(row[0] for row in doc["edits"] if row[4]).values()
        )
        observed = {"float": [], "otf": []}
        for key in modes:
            actual = read_cff(root / f"{name}-{doc['batch']}-{key}.otf")[c]
            for a, b in zip(actual, doc[key], strict=True):
                integers = [floor(x + 0.5) for x in b]
                # CFF closes the final line implicitly, including a
                # zero-length close if both endpoints round to the start.
                if (
                    len(a) + 3 == len(integers)
                    and integers[-3:] == [1, *integers[:2]]
                    and a[-2:] == a[:2]
                ):
                    integers = integers[:-3]
                    counts["implicitZeroClose"] += 1
                assert a == integers, (name, c, key, len(a), len(b), a[-10:], integers[-10:])
            observed["float"].append(doc[key])
            observed["otf"].append(actual)
        for medium, pack in observed.items():
            sig = [signature(p, 32) for p in pack]
            if any(t != sig[0] for t in sig[1:]):
                sig = [signature(p, 256) for p in pack]
            counts[medium + "_sourceCross"] += bool(sig[0][0])
            for key, s in zip(modes[1:], sig[1:]):
                change = delta(sig[0], s)
                if change:
                    counts[medium + "_" + key + "_any"] += 1
                risk = set(change) - {"resolvedCross"}
                counts[medium + "_" + key + "_risk"] += bool(risk)
                for flag in change:
                    counts[medium + "_" + key + "_" + flag] += 1
                if risk and key == "locked":
                    failures.append([c, medium, change])
    assert glyphs == header["stats"][0]
    print(name, glyphs, dict(counts), len(failures), flush=True)
    return {
        **header,
        "roles": roles,
        "contours": total,
        "controls": dict(controls),
        "counts": dict(counts),
        "review": failures,
    }


def go(o):
    items = [(o.folder, n) for n, use in zip(FAMILIES, STYLE) if use]
    with ProcessPoolExecutor(o.jobs) as pool:
        result = list(pool.map(check_font, items))
    assert len(set(d["header"] for d in result)) == 1
    values = np.array([d["roles"] for d in result]).sum(0)
    counts = sum((Counter(d["counts"]) for d in result), Counter())
    changes = sum((Counter(d["controls"]) for d in result), Counter())
    doc = dict(
        records=result,
        fields=["aligned", "selected", "selectedAligned", "unguarded", "final", "finalAligned"],
        roles=values.tolist(),
        counts=dict(counts),
        coverage=np.array([d["stats"] for d in result]).sum(0).tolist(),
        changes=dict(changes),
    )
    print("total", doc["coverage"], changes, counts, values.tolist())
    o.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "nibs" / "print-check")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "print-check" / "check.json")
    go(p.parse_args())
