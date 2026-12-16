"""Screen one edit using continuous stroke geometry and independently opened spaces.

Do this *before* reading the FreeType checks. The target, unions, individual
stroke paths and provenance remain in the private lab folder.
"""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import subprocess

import numpy as np
import pyclipper as clip
import shapely as geom

from .probe import LAB, DEFAULT, CATALOG, GOTHIC, ACGJM
from .propose import replace
from .signals import single, TAGS, PROFILES
from .hires import unmatched, matches

UNIT = 100000
FACTOR = (200 / 128) ** 2
# In KAGE coordinates. This tests a *thin* buffer on either side of the two
# borders (0.24 apart for opposing edges), not a proposed design dimension.
BUFFER = 0.12


def tree(rings, delta=0):
    worker = clip.Pyclipper()
    if rings:
        worker.AddPaths(rings, clip.PT_SUBJECT, True)
    root = worker.Execute2(clip.CT_UNION, clip.PFT_NONZERO, clip.PFT_NONZERO)
    if not delta or not root.Childs:
        return root
    offset = clip.PyclipperOffset(arc_tolerance=UNIT * 0.001)
    offset.AddPaths(clip.PolyTreeToPaths(root), clip.JT_ROUND, clip.ET_CLOSEDPOLYGON)
    return offset.Execute2(round(UNIT * delta))


def parts(root, holes):
    """White regions use only bounded faces. An island is a hole of its parent."""
    for n in root.Childs:
        if n.IsHole == holes:
            shell = geom.Polygon(
                np.asarray(n.Contour) / UNIT, [np.asarray(p.Contour) / UNIT for p in n.Childs]
            )
            if not shell.is_valid:
                shell = shell.buffer(0)
            if not shell.is_empty:
                yield shell
        yield from parts(n, holes)


def describe(root):
    return [
        [p for p in parts(root, white) if p.area >= (4 if white else 12) * FACTOR]
        for white in [False, True]
    ]


def warning(kind, p):
    return dict(kind=kind, rect=[float(v) * 128 / 200 for v in p.bounds], area=p.area / FACTOR)


def missing(a, b, threshold=32):
    absent = {j for j, p in enumerate(a) if p.area >= threshold * FACTOR}
    for p in b:
        if not absent:
            break
        size = [p.intersection(q).area if p.intersects(q) else 0 for q in a]
        if size and max(size) > 0:
            absent.discard(int(np.argmax(size)))
    return sorted(absent)


def warnings(ground, model, threshold=32):
    a, holes = ground
    b, drawn = model
    missing_marks = [
        warning(TAGS[0], p)
        for p in a
        if not any(p.intersects(q) and p.intersection(q).area > 0 for q in b)
    ]
    return [
        *missing_marks,
        *(warning(TAGS[1], holes[j]) for j in missing(holes, drawn, threshold)),
        *(warning(TAGS[2], drawn[j]) for j in missing(drawn, holes, threshold)),
    ]


def changes(ground, pre, cur, threshold=32):
    a = warnings(ground, pre, threshold)
    b = warnings(ground, cur, threshold)
    fixed, new = unmatched(a, b)
    return dict(before=a, after=b, fixed=fixed, added=new)


def samples(rows, repo):
    catalog = {q["figure_name"]: q for q in single(repo / CATALOG)["items"]}
    for item in rows:
        raw = catalog[item["gj"]]["kage"]
        yield dict(gj=item["gj"], versions=[raw, replace(raw, item["edit"])])


def get_contours(rows, src, folder, epsilon, output="contours"):
    request = folder / (output + ".json")
    request.write_text(json.dumps(list(samples(rows, src))))
    path = folder / (output + ".jsonl")
    subprocess.run(
        [
            LAB / "target/release/examples/contours",
            LAB,
            src / CATALOG,
            src / GOTHIC,
            ACGJM,
            request,
            path,
            str(epsilon),
        ],
        check=True,
    )
    return path


def analysis(item, outline, detail=True):
    assert item["gj"] == outline["gj"] and outline["scale"] == UNIT
    ground = describe(tree(outline["truth"]))
    pieces = outline["pool"]
    index = outline["index"]
    a = item["edit"]["entry"]
    assert index.count(a) == 1
    target = index.index(a)
    rows = {}
    before, after = map(lambda k: np.asarray(item[k]), ["before", "after"])
    indicator = (after[:, 2:, :3] < before[:, 2:, :3]).any(axis=1)
    differences = []
    strong = []
    for h, style in enumerate(PROFILES):
        left, right = [p[h] for p in outline["profiles"]]
        changed = [
            j for j, (left_item, r) in enumerate(zip(left, right, strict=True)) if left_item != r
        ]
        rings = [[q for k in ids for q in pieces[k]] for ids in [left, right]]
        saved = []
        for delta in (0.0, BUFFER, -BUFFER):
            one, two = (describe(tree(shape, delta)) for shape in rings)
            saved.append(changes(ground, one, two))
            if not delta:
                loose = changes(ground, one, two, 4)
        if h < 3:
            for patch in saved[0]["fixed"]:
                tag = patch["kind"]
                if not indicator[h, TAGS.index(tag)]:
                    continue
                differences.append([style, tag])
                if all(any(matches(patch, k) for k in t["fixed"]) for t in [loose, *saved[1:]]):
                    strong.append([style, tag])
        cache = {}

        def part(number):
            if number not in cache:
                rings = pieces[number]
                cache[number] = (
                    geom.union_all(list(parts(tree(rings), False)))
                    if rings
                    else geom.GeometryCollection()
                )
            return cache[number]

        # Neighbours of a top-level endpoint are measured even if another
        # stroke's density, chain or corner was also recomputed by the engine.
        nearby = []
        for j in range(len(left) if detail else 0):
            if j == target:
                continue

            def measure(ids):
                p, q = part(ids[target]), part(ids[j])
                if p.is_empty or q.is_empty:
                    return None
                gap = p.distance(q)
                return dict(
                    gap=round(gap, 6), area=round(p.intersection(q).area, 6) if gap == 0 else 0.0
                )

            one, two = map(measure, (left, right))
            if one and two and min(one["gap"], two["gap"]) < 4 and one != two:
                nearby.append(dict(stroke=j, entry=index[j], before=one, after=two))
        rows[style] = dict(
            touched=changed,
            nearby=nearby,
            loose=loose,
            raw=saved[0],
            thicker=saved[1],
            thinner=saved[2],
        )
    risk = any(hand["raw"]["added"] for hand in rows.values())
    shifted = any(
        hand[k]["added"] for hand in rows.values() for k in ("loose", "thicker", "thinner")
    )
    return dict(
        gj=item["gj"],
        stroke=target,
        entry=a,
        profiles=rows,
        fixed=differences,
        wide=strong,
        vector=bool(differences) and not risk,
        buffered=bool(strong) and not (risk or shifted),
        risk=risk,
        sensitive=shifted,
    )


def run(o):
    folder = LAB / "proposals" / o.run
    rows = [r for r in single(folder / "chosen.json") if r["selected"]]
    file = get_contours(rows, o.repo, folder, o.epsilon, o.label)
    checked = {}
    for item, line in zip(rows, file.open(), strict=True):
        record = analysis(item, json.loads(line))
        checked[item["gj"]] = record
        print(
            item["gj"],
            record["fixed"],
            record["wide"],
            record["risk"],
            record["sensitive"],
            flush=True,
        )
    print(
        Counter(
            k for r in checked.values() for k in ("vector", "buffered", "risk", "sensitive") if r[k]
        )
    )
    (folder / (o.label + "-summary.json")).write_text(
        json.dumps(dict(tolerance=o.epsilon, buffer=BUFFER, checks=checked), separators=(",", ":"))
        + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--epsilon", type=float, default=0.003)
    p.add_argument("--label", default="contours")
    run(p.parse_args())
