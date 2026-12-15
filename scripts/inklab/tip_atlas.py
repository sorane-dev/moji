"""Seal role-level KAGE geometry for the endpoint experiment.

A visible tip owns one contour. Store its complementary arc first. The
original arc remains separately switchable. Multiple strokes may overlap
and may have more than one contour each. The point programs below are not
used for training or validation.
"""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import pathops

from cap_graft import preserved
from sources import ROOT, hash_of
from tip_engine import candidates, load
from tip_harvest import observe
from tip_set import context
from tip_labels import LABELS

UNIT = 16.0


def compact(cubic, last):
    # Commands end where the next segment begins. Preserve straight lines
    # exactly, and use relative coordinates for compact transport.
    points = np.concatenate([cubic[:, 0], np.asarray(last)[None]])
    same = (
        np.max(
            abs(
                cubic[:, 1:]
                - (
                    points[:-1, None, :] * np.array([2, 1])[None, :, None]
                    + points[1:, None, :] * np.array([1, 2])[None, :, None]
                )
                / 3
            ),
            axis=(1, 2),
        )
        < 0.001
    )
    program = []
    for j, (_, c, d) in enumerate(cubic):
        if same[j]:
            program.extend([1, *points[j + 1]])
        else:
            program.extend([3, *c, *d, *points[j + 1]])
    return [*points[0], *program]


def packed(ring, t=None):
    control = ring.controls[:, :3]
    n = len(control)
    if t is None:
        return [compact(control[:, :3], control[0, 0])]
    lo, hi = t.before, t.after
    main = preserved(control, hi, lo + (n if lo <= hi else 0))
    arc = preserved(control, lo, hi + (n if hi <= lo else 0))
    assert np.linalg.norm(main[0, 0] - t.world(t.path[-1])) < 0.15
    assert np.linalg.norm(arc[0, 0] - t.world(t.path[0])) < 0.15
    return [compact(main, arc[0, 0]), compact(arc, main[0, 0])]


def numbers(path):
    p = [int(round(v * UNIT)) for v in path[:2]]
    output = [*p]
    j = 2
    while j < len(path):
        m = path[j]
        output.append(m)
        for _ in range(m):
            a, b = round(path[j + 1] * UNIT), round(path[j + 2] * UNIT)
            output.extend((a - p[0], b - p[1]))
            p = [a, b]
            j += 2
        j += 1
    assert j == len(path)
    return output


def one(row, sans):
    rings, tips, owners = candidates(row, sans)
    by_ring = {t.layer: t for t in tips}
    if len(by_ring) != len(tips):
        raise ValueError("two terminals on one contour")
    data = []
    for j, ring in enumerate(rings):
        t = by_ring.get(j)
        if t is None:
            paths = packed(ring)
        else:
            paths = packed(ring, t)
        data.append([owners[j], *[numbers(p) for p in paths]])
    marks = []
    queries = []
    for t in tips:
        views, f = observe(rings, t, owners)
        queries.append(([t.layer, owners[t.layer], t.kind], f, views, t.path))
        # The unmodified stencil is shipped for concordance with the
        # Python experiment. Motion can remeasure the layout at runtime.
        image = context(views[None])[0]
        marks.append(
            [
                int(t.layer),
                int(t.kind),
                np.round(f.astype(float), 5).tolist(),
                image.tobytes().hex(),
            ]
        )
    return [data, marks], queries


def capture(pair):
    cv2.setNumThreads(1)
    c, row = pair
    cases = []
    for sans in [False, True]:
        try:
            cases.append(one(row, sans))
        except pathops.PathOpsError as e:
            return [c, None, type(e).__name__, str(e)[:75]]
    return [c, [case[0] for case in cases], [case[1] for case in cases]]


def build(root, jobs, labels=LABELS):
    t = monotonic()
    data = load(root)
    folder = root / "nibs"
    target = folder / "atlas.jsonl"
    skips = []
    array = []
    counts = [Counter(), Counter()]
    with target.open("w") as stream, ProcessPoolExecutor(max_workers=jobs) as pool:
        for j, entry in enumerate(pool.map(capture, data.items(), chunksize=24)):
            if entry[1] is None:
                skips.append(entry)
                continue
            c, cases, hints = entry
            for i, items in enumerate(hints):
                for values, f, ink, before in items:
                    array.append(([ord(c), labels[c], i, *values], f, ink, before))
            for i, (parts, marks) in enumerate(cases):
                counts[i]["all"] += int(bool(marks))
                counts[i].update(m[1] for m in marks)
            stream.write(json.dumps([c, cases], ensure_ascii=False, separators=(",", ":")) + "\n")
            if j % 1200 == 1199:
                print(j, len(skips), round(monotonic() - t, 1), flush=True)
    print(counts, "skipped", len(skips), skips[:6], round(monotonic() - t, 1))
    tags, feat, pixels, paths = map(np.stack, zip(*array))
    edges = folder / "cast.npz"
    np.savez(
        edges, tags=tags.astype(np.int32), feat=feat, ink=pixels, original=paths.astype(np.float32)
    )
    doc = {
        "candidate_sha": hash_of(edges),
        "counts": counts,
        "skipped": skips,
        "sha": hash_of(target),
        "raw": hash_of(folder / "kage.jsonl"),
        "slots": len(labels),
    }
    (folder / "atlas.json").write_text(json.dumps(doc, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    build(a.root, a.jobs)
