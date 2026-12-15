"""Post hoc silhouette diagnostics for the three shipped drawing methods.

The same window in em coordinates is used on every arm, including a blank
region or a return we could not extract from the reference. The optional
isolated-return comparison is conditional on automatic contour detection.
"""

import json
from argparse import ArgumentParser
from collections import Counter

import cv2
import numpy as np
from shapely import Polygon, box, unary_union

from print_data import Face
from sources import ROOT, fonts, hash_of
from tip_audit import atlas
from tip_press_audit import frame_rows, paths, place, proof, rows
from tip_wide import FONTS

from .held import sets

AXES = ((1, 0), (-0.8, 0.6), (0.8, 0.6), (0, 1))
KINDS = ("H", "L", "R", "hook", "up")
ARMS = ("KAGE", "edge", "craft")
CUTS = 24
T = np.arange(1, CUTS + 1) / CUTS
BASIS = np.stack([(1 - T) ** 3, 3 * T * (1 - T) ** 2, 3 * T * T * (1 - T), T**3], 1)


def polygon(p):
    pts = [p[:2]]
    it = iter(p[2:])
    for k in it:
        controls = [[next(it), next(it)] for _ in range(k)]
        if k == 1:
            pts.extend(controls)
        else:
            pts.extend(BASIS @ np.array([pts[-1], *controls]))
    shape = Polygon(pts)
    return shape if shape.is_valid else shape.buffer(0)


def isolated(target, group):
    bound = box(target["pivot"], -512, 1500, 1500)
    truth = polygon(target["path"]).intersection(bound)
    assert truth.area > 0
    found = []
    for strokes in group:
        forms = [polygon(p) for i, p in strokes if target["id"] == i]
        assert forms
        ink = unary_union(forms).intersection(bound)
        found.append(truth.intersection(ink).area / truth.union(ink).area)
    return found


def windows(raw, record):
    # Center windows on the original KAGE layers, not on a prediction.
    # A vertical hook extends to the left, a rising stroke upwards.
    for layer, k, (a, b, d, *_), _ in raw[1]:
        x, y = AXES[k]
        yield k, a + x * d - (68 if k == 3 else 0), b + y * d - (58 if k == 3 else 0)
    for _, x, y in record.get("regions", []):
        yield 4, x - 46, y - 69


def run(root, index):
    cv2.setNumThreads(1)
    folder = root / "nibs/craft"
    db = root / "nibs/press"
    name, sans = FONTS[index]
    pitch = 128
    face = Face(fonts(root)[name], pitch)
    guide = json.loads((folder / (name + ".rises.json")).read_text())
    assert guide["sha"] == hash_of(fonts(root)[name])
    cues = {r["c"]: r for r in guide["rows"]}
    splits = {c: k for k, label in sets(root).items() for c in label}
    assert all(r["split"] == splits[c] for c, r in cues.items())
    positions = [frame_rows(db / a, name)[0] for a in ["turn", "craft"]]
    old = rows(db / "turn", name)
    fresh = rows(db / "craft", name)
    shape, whole, partial = [], [], []
    stats = Counter()
    for line, before, after in zip(atlas(root, True), old, fresh, strict=True):
        c, forms = json.loads(line)
        assert c == before[0] == after[0]
        if c not in splits:
            continue
        raw = forms[int(sans)]
        real = face.draw(c)
        if real is None:
            stats["missing"] += 1
            continue
        unplaced = [paths(raw), paths(*before[1:3]), paths(*after[1:3])]
        group = [
            unplaced[0],
            *(
                place(ink, frame[c][1])
                for ink, frame in zip(unplaced[1:], positions, strict=True)
            ),
        ]
        images = np.stack([proof(strokes, pitch) for strokes in group])
        diff = np.abs(images.astype(float) - real) / 255.0
        iou = np.minimum(images, real).sum((1, 2)) / np.maximum(images, real).sum(
            (1, 2)
        )
        small = np.array(
            [
                cv2.resize(z, (24, 24), interpolation=cv2.INTER_AREA)
                for z in [*images, real]
            ]
        )
        tiny = np.abs(small[:-1].astype(float) - small[-1]).mean((1, 2)) / 255.0
        whole.append([ord(c), index, *diff.mean((1, 2)), *iou, *tiny])
        record = cues.get(c, {})
        for k, x, y in windows(raw, record):
            u, v = round(x * 0.128), round(y * 0.128)
            area = diff[
                :, max(0, v - 20) : min(128, v + 20), max(0, u - 20) : min(128, u + 20)
            ]
            assert area.size
            partial.append([ord(c), index, k, *area.mean((1, 2))])
        used = {i for i, *_ in after[3]["risers"]}
        if record:
            assert record["present"]
            queries = {n for n, *_ in record["regions"]}
            assert used <= queries
            stats[(splits[c], "candidates")] += len(queries)
            stats[(splits[c], "drawn")] += len(used)
        for t in record.get("usable", []):
            shape.append(
                [
                    ord(c),
                    index,
                    t["id"],
                    int(t["same"]),
                    int(t["id"] in used),
                    *isolated(t, unplaced),
                    *isolated(t, group),
                ]
            )
        if len(whole) % 600 == 0:
            print(name, len(whole), len(partial), len(shape), flush=True)
    assert len(whole) == len(splits)
    out = folder / (name + "-windows.npz")
    np.savez(out, whole=whole, windows=partial, up=shape)
    checks = {k: {a: stats[k, a] for a in ("candidates", "drawn")} for k in sets(root)}
    checks["sha"] = hash_of(out)
    checks["stages"] = {
        s: hash_of(db / s / (name + ".frame.json")) for s in ("turn", "craft")
    }
    (folder / (name + "-windows.json")).write_text(json.dumps(checks) + "\n")
    print(name, len(partial), len(shape), checks)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("face", type=int, choices=range(4))
    run(ROOT, p.parse_args().face)
