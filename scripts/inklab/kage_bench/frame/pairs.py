"""Match the two stems of a frame as one object before fitting the model."""

import json
import re
from collections import Counter

import numpy as np
from sources import CHARS, hash_of

from .teacher import FRACTIONS, HOME, TEACHERS

SPLITS = ("train", "val", "test", "extra", "probes", "show")
SPLIT = {c: i for i, k in enumerate(SPLITS) for c in CHARS[k]}
POINTS = re.compile(r"[ML]([-0-9.]+),([-0-9.]+)")


def pair(f, candidates):
    # No y-profile length/shape or model score used to select a match.
    l, r = f["x"]
    y = f["y"]
    w = r - l
    span = min(12, 5 + 0.16 * w)
    costs = []
    for i, a in enumerate(candidates):
        if a[0] != -1 or abs(a[1] - l) > span or abs(a[2] - y) > 12:
            continue
        for j, b in enumerate(candidates):
            if b[0] != 1 or abs(b[1] - r) > span or abs(b[2] - y) > 12:
                continue
            if abs(a[2] - b[2]) > 1 or abs(b[1] - a[1] - w) > min(17, 0.26 * w + 2):
                continue
            d = abs(a[1] - l) + abs(b[1] - r) + 1.6 * abs(y - a[2])
            costs.append((d, i, j))
    costs.sort()
    if not costs or (len(costs) > 1 and costs[1][0] - costs[0][0] < 5):
        return None
    return tuple(costs[0][1:])


def original(glyph):
    left, right, bar = glyph
    edge = np.array(POINTS.findall(bar), float)
    if (
        len(edge) != 4
        or abs(edge[0, 1] - edge[1, 1]) > 0.08
        or abs(edge[2, 1] - edge[3, 1]) > 0.08
    ):
        return None
    y = edge[:, 1].max()
    lines = []
    for path in (left, right):
        a = np.array(POINTS.findall(path), float)
        if (
            len(a) < 6
            or a[2, 0] <= a[3, 0]
            or abs(a[2, 0] - a[0, 0]) > 3.0
            or abs(a[3, 0] - a[5, 0]) > 3.0
        ):
            return None
        lines.append(np.maximum(0, a[3, 1] * (1 - FRACTIONS) + a[2, 1] * FRACTIONS - y))
    return lines


def make():
    source = HOME / "boxes.jsonl"
    lines = [
        r for r in map(json.loads, source.read_text().splitlines()) if r[0] in SPLIT
    ]
    assert {r[0] for r in lines} == SPLIT.keys()
    dst = HOME / "pairs"
    dst.mkdir(exist_ok=True)
    for label, axis in TEACHERS.items():
        path = HOME / "teachers" / (label + ".json")
        data = json.loads(path.read_bytes())
        assert data["target"] == label and data["x"] == FRACTIONS.tolist()
        samples = []
        reasons = Counter()
        for c, name, (frames, hands) in lines:
            if not frames:
                continue
            observations = data["profiles"][c]
            hits = [pair(f, observations) for f in frames]
            use = Counter(k for p in hits if p for k in p)
            w = (axis - 400) // 100 if axis else 0
            drawings = dict(hands)[w]
            for f, orig, ids in zip(frames, drawings, hits, strict=True):
                base = original(orig)
                if base is None:
                    reasons["outline"] += 1
                    continue
                if ids is None:
                    reasons["missing"] += 1
                    continue
                if any(use[k] != 1 for k in ids):
                    reasons["ambiguous"] += 1
                    continue
                reasons["paired"] += 1
                profiles = np.array([observations[k] for k in ids])
                samples.append(
                    {
                        "c": c,
                        "index": f["bar"],
                        "k": SPLIT[c],
                        "x": f["features"],
                        "w": w,
                        "target": profiles[:, 6:],
                        "support": profiles[:, :6],
                        "base": base,
                    }
                )
        result = {k: np.array([row[k] for row in samples]) for k in samples[0]}
        for k in ["x", "target", "support", "base"]:
            assert np.isfinite(result[k]).all()
        result["axis"] = axis or 400
        result["sources"] = [hash_of(path), hash_of(source), data["hash"]]
        np.savez_compressed(dst / (label + ".npz"), **result)
        print(label, dict(reasons), str(np.bincount(result["k"]).tolist()), flush=True)


if __name__ == "__main__":
    make()
