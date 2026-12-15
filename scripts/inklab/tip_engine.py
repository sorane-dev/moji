"""Transfer drawing to intact KAGE strokes without using a font counterpart.

KAGE is read only for this independent application, after model fitting.
Each source stroke is drawn by the v6 Mincho or v4 Gothic renderer. We
union the overlapping polygons of *one* stroke before cutting a terminal.
"""

import json

import numpy as np
import pathops
from fontTools.svgLib.path import parse_path

from elastic_curves import Convert
from tip_arcs import curves, extract
from sources import hash_of
from traces import TracePen


def load(root):
    path = root / "nibs"
    config = json.loads((path / "kage.json").read_text())
    source = path / "kage.jsonl"
    if hash_of(source) != config[source.name]:
        raise ValueError("engine outputs changed")
    with source.open() as f:
        return dict(json.loads(line) for line in f)


def unpack(path):
    out = Convert(None, 0.64, 0.0)
    if path.count("M") > 1:
        src = pathops.Path()
        parse_path(path, src.getPen())
        pathops.simplify(src, clockwise=False).draw(out)
    else:
        parse_path(path, out)
    return curves([(op, v * [1, -1]) for op, v in out.loops])


def hint(row, index):
    tag, _, end, raw = row[:4]
    if not raw:
        return
    pen = TracePen()
    parse_path(raw, pen)
    if len(pen.points) < 2:
        return
    v = np.asarray(pen.points) * 5.0
    dx, dy = v[-1] - v[0]
    tail = abs(end) % 100
    d = np.linalg.norm(np.diff(v, axis=0), axis=1).sum()
    if tail == 4:
        k = 3
    elif tag == "Straight" and tail == 0 and dx > 120 and abs(dy) < 0.16 * dx:
        k = 0
    elif tail == 7 and dx < -55 and dy > 50:
        k = 1
    elif tail == 0 and dx > 70 and dy > 42 and tag != "Straight":
        k = 2
    else:
        return
    return [index, k, *v[-1], d]


def candidates(rows, gothic=False):
    all_rings = []
    found = []
    owners = []
    for i, row in enumerate(rows):
        path = row[4 + int(gothic)]
        if not path:
            continue
        rings = unpack(path)
        s = hint(row, i)
        if s is not None:
            for t in extract(rings, [s]):
                t.layer += len(all_rings)
                found.append(t)
        all_rings += rings
        owners.extend([i] * len(rings))
    return all_rings, found, owners
