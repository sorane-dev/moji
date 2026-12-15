"""Independent check of contact changes between pairs of KAGE contours.

Measure overlap geometrically using skia-pathops on the cubic paths.
Do not call the browser's contact heuristic. A difference indicates a
possible change in structure, not whether an overlap should be corrected.
"""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from math import floor
from pathlib import Path
from time import monotonic
import pathops

from sources import ROOT, hash_of
from tip_web import MIX
from tip_harvest import FAMILIES


def decode(p):
    x, y = p[:2]
    result = [x / 16, y / 16]
    i = 2
    while i < len(p):
        n = p[i]
        i += 1
        result.append(n)
        for _ in range(n):
            x += p[i]
            y += p[i + 1]
            result.extend((x / 16, y / 16))
            i += 2
    return result


def curve(p, integer):
    if integer:
        p = [floor(v + 0.5) for v in p]
    out = pathops.Path()
    out.moveTo(*p[:2])
    i = 2
    while i < len(p):
        n = p[i]
        assert n == 1 or n == 3
        if n == 1:
            out.lineTo(*p[i + 1 : i + 3])
        else:
            out.cubicTo(*p[i + 1 : i + 7])
        i += 1 + 2 * n
    assert i == len(p) and p[-2:] == p[:2]
    out.close()
    return out


def pair(a, b):
    x, y, u, v = a.controlPointBounds
    left, t, r, d = b.controlPointBounds
    if x >= r or left >= u or y >= d or t >= v:
        return 0.0
    return abs(pathops.op(a, b, pathops.PathOp.INTERSECTION, keep_starting_points=False).area)


def score(row, ends, integer):
    parts, marks = row
    base = []
    final = []
    delta = []
    coins = {}
    reasons = Counter()
    for (layer, k, p, reason), mark in zip(ends, marks, strict=True):
        assert mark[:2] == [layer, k]
        assert len(parts[layer]) == 3
        coins[layer] = k, p
        reasons[reason or ("draw" if p else "guard")] += 1
    for j, (s, main, *extra) in enumerate(parts):
        entry = decode(main)
        original = decode(extra[0]) if extra else []
        b = curve(entry + original[2:], integer)
        base.append(b)
        kind, end = coins.get(j, (-1, None))
        if end is not None:
            assert original[:2] == end[:2] and original[-2:] == end[-2:]
            delta.append(j)
            final.append(curve(entry + end[2:], integer))
        else:
            final.append(b)
    changes = []
    checks = 0
    failures = 0
    for j in delta:
        for i in range(len(parts)):
            if i == j or (j < i and i in delta):
                continue
            try:
                before = pair(base[j], base[i])
                after = pair(final[j], final[i])
            except pathops.PathOpsError:
                failures += 1
                continue
            checks += 1
            if (before <= 0.25) != (after <= 0.25):
                # report each pair once, name the edited end(s) and the unedited neighbour
                changes.append(
                    [
                        j,
                        i,
                        coins[j][0],
                        coins[i][0] if i in delta else -1,
                        round(before, 4),
                        round(after, 4),
                        parts[j][0],
                        parts[i][0],
                    ]
                )
    return changes, checks, failures, reasons


def atlas(root, wide):
    for folder in [root, root / "nibs" / "wide"] if wide else [root]:
        path = folder / "nibs" / "atlas.jsonl"
        if hash_of(path) != json.loads(path.with_suffix(".json").read_text())["sha"]:
            raise ValueError("KAGE path or order changed")
        with path.open() as stream:
            yield from stream


def run_face(args):
    root, src, name, integer, limit = args
    t = monotonic()
    doc = json.loads((src / (name + ".json")).read_text())
    program = src / (name + ".jsonl")
    if doc["sha"] != hash_of(program):
        raise ValueError("arc file mismatch")
    cases = dict(map(json.loads, program.open()))
    assert len(cases) == doc["n"]
    n = count = failures = 0
    result = {}
    totals = Counter()
    roles = [Counter() for i in range(4)]
    outcomes = Counter()
    for line in atlas(root, len(cases) > 6355):
        c, rows = json.loads(line)
        if c not in cases:
            continue
        changed, checks, bad, reasons = score(rows[int(doc["sans"])], cases[c], integer)
        n += 1
        outcomes.update(reasons)
        count += checks
        failures += bad
        if changed:
            result[c] = changed
        for j, i, r, s, u, v, a, b in changed:
            key = "joined" if v > u else "separated"
            totals[key] += 1
            roles[r][key] += 1
            if s >= 0:
                totals["both"] += 1
            if a == b:
                totals["sameStroke"] += 1
            for size in (4, 25, 100):
                if max(u, v) >= size:
                    totals[key + str(size)] += 1
        if limit and n >= limit:
            break
    assert n == (min(len(cases), limit) if limit else len(cases))
    stats = dict(
        source=doc["sha"],
        hand=name,
        policy=doc["policy"],
        integer=integer,
        n=n,
        checked=count,
        skipped=failures,
        affected=len(result),
        counts=totals,
        byFirstRole=roles,
        attempts=outcomes,
    )
    output = program.with_suffix(".font.json" if integer else ".audit.json")
    if limit:
        output = output.with_suffix(".trial.json")
    output.write_text(
        json.dumps(dict(**stats, changes=result), ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(
        name,
        n,
        integer,
        len(result),
        failures,
        *[
            totals[k]
            for k in ("joined", "separated", "joined25", "separated25", "both", "sameStroke")
        ],
        round(monotonic() - t, 1),
        flush=True,
    )
    return stats


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=ROOT / "nibs" / "plain-trials")
    p.add_argument("--indices", type=int, nargs="+", default=list(range(len(MIX))))
    p.add_argument("--integer", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    names = [MIX[i][0] for i in a.indices]
    options = [
        (a.root, a.source, FAMILIES[g] if isinstance(g, int) else g, a.integer, a.limit)
        for g in names
    ]
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        result = list(pool.map(run_face, options))
    if a.out:
        a.out.write_text(json.dumps(result, indent=1) + "\n")
