"""Connect native KAGE strokes to observations in fonts for *training* only.

All marks in the primary set come from KanjiVG. An auxiliary evaluation set
uses KAGE-based stroke hints and is counted separately. The pairing algorithm
sees the role and position but no detailed points, contour match or model output.
"""

import json
from argparse import ArgumentParser
from collections import defaultdict

import numpy as np
from scipy.optimize import linear_sum_assignment
from sources import hash_of
from tip_arcs import FRAME, STEPS
from tip_labels import LABELS

from .reference import DATA, HOME, MODELS

WEIGHTS = {"noto300": -1, "noto400": 0, "noto500": 1, "biz": 0}
STYLES = {"book": ("noto300", "noto400", "noto500"), "wide": ("biz",)}
RADII = np.array([100, 117, 117, 116])


def load_source():
    source = defaultdict(dict)
    with (HOME / "source.jsonl").open() as f:
        for c, by_weight in map(json.loads, f):
            for w, rows in by_weight:
                for idx, role, feat, _ in rows:
                    bucket = source[w].setdefault((ord(c), role), [])
                    bucket.append((idx, feat))
    return source


def match(target, source):
    tag, feat = target["tag"], target["feat"]
    by_role = defaultdict(list)
    for i, (cp, group, k, _, _) in enumerate(tag):
        assert LABELS.get(chr(cp), 5) == group
        by_role[int(cp), int(k)].append(i)
    # Compare the centres projected to the tip, correcting first order
    # displacement for different seam depths on tilted strokes.
    pairs = []
    for key, items in by_role.items():
        if key not in source:
            continue
        k = key[1]
        candidates = source[key]
        x = np.asarray([v for i, v in candidates])
        y = feat[items]
        here = x[:, 1:3]
        there = y[:, :2] + y[:, 2, None] * STEPS[k]
        distance = (here[:, None] - there) @ FRAME[k]
        slope = (y[:, [5, 7]] / y[:, [4, 6]].clip(0.38)).mean(1)
        distance[:, :, 1] += (x[:, 3, None] - y[:, 2]) * slope
        dist = np.linalg.norm(distance, axis=-1)
        a, b = linear_sum_assignment(np.where(dist <= RADII[k], dist, 1e4))
        for i, j in zip(a, b, strict=True):
            if dist[i, j] <= RADII[k]:
                pairs.append((items[j], *candidates[i], dist[i, j]))
    ref, pen, x, error = map(np.asarray, zip(*pairs, strict=True))
    assert len(ref) == len(set(ref))
    return dict(
        **{k: v[ref] for k, v in target.items()},
        ref=ref,
        pen=pen,
        x=x.astype("f"),
        error=error.astype("f"),
    )


def gather(source, name, wide):
    base = name + ("-extra" if wide else "")
    path = DATA / (base + ".npz")
    target = dict(np.load(path))
    out = match(target, source[WEIGHTS[name]])
    report = {
        "reference": hash_of(path),
        "pairs": len(out["x"]),
        "count": len(target["tag"]),
    }
    file = HOME / (base + ".npz")
    np.savez(file, **out)
    file.with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n")
    print(base, report)
    for k in range(4):
        t = out["tag"]
        b = target["tag"]
        print(
            k,
            [
                (
                    int(((t[:, 2] == k) & (t[:, 1] == j)).sum()),
                    int(((b[:, 2] == k) & (b[:, 1] == j)).sum()),
                )
                for j in ([5] if wide else [0, 1, 2])
            ],
        )


def group(style, wide=False, regular=False):
    files = [key for key in STYLES[style] if not regular or WEIGHTS[key] == 0]
    sets = [
        dict(np.load(HOME / (key + ("-extra" if wide else "") + ".npz")))
        for key in files
    ]
    return {k: np.concatenate([item[k] for item in sets]) for k in sets[0]}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--extra", action="store_true")
    p.add_argument("fonts", nargs="+", choices=MODELS)
    args = p.parse_args()
    data = load_source()
    for label in args.fonts:
        gather(data, label, args.extra)
