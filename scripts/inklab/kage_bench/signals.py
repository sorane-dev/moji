"""Locate the three-threshold warnings for a reviewer, without copying ink.

The independent labelling below is checked against quality.rs for every
flagged mask before a rectangle is used. Source masks never leave work/.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from argparse import ArgumentParser

import cv2
import numpy as np

from .readback import LAB, SCRIPTS, SUFFIXES

ROOT = LAB / "gj"
LEVELS = (102, 77, 128)
TAGS = ("missing_marks", "opened_counters", "new_counters")
MODES = ("review", "outline", *SUFFIXES)
PROFILES = list(SCRIPTS)


def single(path):
    return json.loads(path.read_text())


def lines(path):
    return [json.loads(x) for x in path.open()]


def summary(v):
    return [v["topology"][name] for name in TAGS]


def flags(record):
    return sum(summary(record))


def maps(path):
    return np.memmap(path, dtype=np.uint8, mode="r").reshape(-1, 128, 128)


class Cases:
    def __init__(self, root=ROOT):
        self.current = lines(root / "audit.jsonl")
        self.masks = maps(root / "pairs.u8")
        self.offsets = np.cumsum([0] + [17 if q["was"] else 9 for q in self.current])
        assert self.offsets[-1] == len(self.masks)
        self.lookup = {row["gj"]: i for i, row in enumerate(self.current)}
        self.printed = {}
        self.ink = {}
        for label, short in SCRIPTS.items():
            for mode in SUFFIXES:
                path = root / (mode + "-" + short)
                docs = lines(path.with_suffix(".jsonl"))
                assert [q["name"] for q in docs] == [q["name"] for q in self.current]
                self.printed[label, mode] = docs
                array = maps(path.with_suffix(".u8"))
                assert len(array) == len(docs)
                self.ink[label, mode] = array

    def reference(self, i):
        return self.masks[self.offsets[i]]

    def get(self, i, label, mode, old=False):
        j = PROFILES.index(label)
        if mode in SUFFIXES:
            if old:
                raise ValueError("no compiled outputs of earlier definitions")
            return self.printed[label, mode][i], self.ink[label, mode][i]
        stage = self.current[i]["was" if old else "current"]
        doc = stage["profiles"][j][mode]
        return doc, self.masks[self.offsets[i] + (9 if old else 1) + j * 2 + MODES.index(mode)]


@dataclass
class Regions:
    ids: np.ndarray
    size: np.ndarray
    first: np.ndarray
    area_scale: int


def regions(bitmap, ink):
    image = np.ascontiguousarray(bitmap, np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
        image, 8 if ink else 4, cv2.CV_32S, cv2.CCL_WU
    )
    size = stats[:, cv2.CC_STAT_AREA].copy()
    size[0] = 0
    if not ink:
        border = np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]
        size[border] = 0
    scale = bitmap.size // (128 * 128)
    assert scale * 128 * 128 == bitmap.size
    size[size < (12 if ink else 4) * scale] = 0
    ids = labels.ravel()
    first = np.full(n, ids.size, np.int32)
    np.minimum.at(first, ids, np.arange(ids.size, dtype=np.int32))
    # SAUF assigns labels in the same row-major order used by the Rust BFS.
    keep = np.flatnonzero(size)
    assert np.all(np.diff(first[keep]) > 0)
    return Regions(np.where(size[ids] > 0, ids, 0), size, first, scale)


def absent(boxes, other):
    count = len(boxes.size)
    keys = boxes.ids + count * other.ids
    overlap = np.bincount(keys, minlength=count * len(other.size)).reshape(-1, count)
    overlap[:, 0] = 0
    matched = overlap[1:].argmax(1)
    result = boxes.size >= 32 * boxes.area_scale
    result[matched] = False
    return np.flatnonzero(result)


def at(ref, img, t):
    ref_ink = regions(ref >= t, True)
    where = np.bincount(ref_ink.ids[img.ravel() >= t], minlength=len(ref_ink.size))
    lost = np.flatnonzero((ref_ink.size > 0) & (where == 0))
    a = regions(ref < t, False)
    b = regions(img < t, False)
    return [(ref_ink, lost), (a, absent(a, b)), (b, absent(b, a))]


def locate(ref, img, metric=None):
    assert ref.shape == img.shape and ref.shape[0] == ref.shape[1]
    side = ref.shape[0]
    original = at(ref, img, LEVELS[0])
    for t in LEVELS[1:]:
        if not any(len(ids) for _, ids in original):
            break
        for i, ((reg, labs), (peer, found)) in enumerate(
            zip(original, at(ref, img, t), strict=True)
        ):
            # Same bidirectional seed containment as retain_matching_regions.
            keep = np.isin(peer.ids[reg.first[labs]], found) | np.isin(
                labs, reg.ids[peer.first[found]]
            )
            original[i] = (reg, labs[keep])
    found = [len(ids) for _, ids in original]
    if metric is not None:
        assert summary(metric) == found, (summary(metric), found)
    out = []
    for kind, (reg, ids) in enumerate(original):
        for key in ids:
            y, x = divmod(np.flatnonzero(reg.ids == key), side)
            rect = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
            out.append({"kind": TAGS[kind], "rect": rect, "area": len(x)})
    return out


def scan(cases, history):
    for i, row in enumerate(cases.current):
        one = {"gj": row["gj"], "current": {}}
        for old in [False, True] if history and row["was"] else [False]:
            diag = one.setdefault("was" if old else "current", {})
            for label in PROFILES:
                for mode in MODES[:2] if old else MODES:
                    score, ink = cases.get(i, label, mode, old)
                    if flags(score):
                        try:
                            regions = locate(cases.reference(i), ink, score)
                        except Exception as exc:
                            raise ValueError((row["gj"], old, label, mode)) from exc
                        diag.setdefault(label, {})[mode] = regions
        yield one


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "regions.jsonl")
    o = p.parse_args()
    cv2.setNumThreads(1)
    cases = Cases()
    with o.out.open("w") as f:
        for i, r in enumerate(scan(cases, True), 1):
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
            if i % 500 == 0:
                print(i, flush=True)
        print(i, "all indicated regions reproduced")
