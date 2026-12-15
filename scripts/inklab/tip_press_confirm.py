"""Adjudicate every contact flag with an independent polygon evaluator.

Keep the original Skia output. Approximate each cubic with increasing
numbers of straight pieces. Break crossing contours into faces and keep
those with nonzero winding. Count a contact only for area > 0.25, using
the maximum area between contours rather than the sum, as in the audit.
These checks do not test false negatives among unflagged pairs.
"""

from argparse import ArgumentParser
import json
from math import floor
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

from sources import ROOT, hash_of
from tip_press_audit import atlas, paths, place, frame_rows, rows
from tip_wide import FONTS


def chain(path, grid, n):
    if grid:
        path = [floor(v + 0.5) for v in path]
    active = path[:2]
    steps = [np.array([active])]
    w = np.linspace(0, 1, n + 1)[1:, None]
    i = 2
    while i < len(path):
        k = path[i]
        i += 1
        end = path[i + 2 * k - 2 : i + 2 * k]
        if k == 1:
            steps.append(np.array([end]))
        else:
            assert k == 3
            a, b, c, d = map(np.array, [active, path[i : i + 2], path[i + 2 : i + 4], end])
            steps.append(
                (1 - w) ** 3 * a + 3 * (1 - w) ** 2 * w * b + 3 * (1 - w) * w**2 * c + w**3 * d
            )
        active = end
        i += 2 * k
    assert active == path[:2]
    return np.concatenate(steps)


def filled(path, grid, n):
    xy = chain(path, grid, n)
    a, b = xy[:-1].T
    x, y = xy[1:].T
    keep = []
    for poly in polygonize(unary_union(LineString(xy))):
        u, v = poly.representative_point().coords[0]
        w = (x - a) * (v - b) - (u - a) * (y - b)
        if np.sum((b <= v) & (v < y) & (w > 0)) != np.sum((y <= v) & (v < b) & (w < 0)):
            keep.append(poly)
    return unary_union(keep)


def test(pair, grid, rounds, program):
    left, right = pair
    pieces = {s: [] for s in pair}
    for s, path in program:
        if s in pieces:
            pieces[s].append(filled(path, grid, rounds))
    return max(a.intersection(b).area for a in pieces[left] for b in pieces[right])


def confirm(root, dest, name, sans, trace):
    folder = root / "nibs/press" / dest
    flags = {}
    for k in ("screen", "integer"):
        assert trace["audit"][k]["skipped"] == 0
        for c, pairs in trace["audit"][k]["flags"].items():
            flags.setdefault(c, []).extend((k, tu) for tu in pairs)
    if not flags:
        return []
    placements, _ = frame_rows(folder, name)
    out = []
    for line, job in zip(atlas(root, True), rows(folder, name), strict=True):
        c, raw, decisions, _ = job
        if c not in flags:
            continue
        t, stock = json.loads(line)
        assert t == c
        source = paths(stock[int(sans)])
        target = place(paths(raw, decisions), placements[c][1])
        for k, (a, b, x, y) in flags.pop(c):
            all_steps = {}
            for grid in ("screen", "integer"):
                trial = []
                for steps in (256, 1024, 4096):
                    trial.append(
                        [
                            round(test((a, b), grid == "integer", steps, p), 9)
                            for p in [source, target]
                        ]
                    )
                all_steps[grid] = trial
            cases = np.array(list(all_steps.values()))
            stable = np.ptp(cases, axis=1).max() < 0.005
            same = np.all((cases[:, :, 0] > 0.25) == (cases[:, :, 1] > 0.25))
            row = dict(
                letter=c,
                pair=[a, b],
                grid=k,
                original=[x, y],
                independent=all_steps,
                stable=bool(stable),
                same=bool(same),
            )
            print(name, row, flush=True)
            out.append(row)
        if not flags:
            break
    assert not flags
    return out


def run(o):
    report = o.root / "nibs/press" / o.dest / "report.json"
    inputs = json.loads(report.read_text())
    solution = {
        name: confirm(o.root, o.dest, name, sans, inputs["faces"][name]) for name, sans in FONTS[:4]
    }
    record = dict(
        report=hash_of(report),
        engine=shapely.__version__,
        samples=[256, 1024, 4096],
        faces=solution,
    )
    o.out.write_text(json.dumps(record, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    if any(not (f["stable"] and f["same"]) for flags in solution.values() for f in flags):
        raise ValueError("Unresolved contact changes")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dest", default="turn")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
