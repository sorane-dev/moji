"""Compatible coordinate systems for repeated component outlines.

Every template fixes one multiset of cyclic drawing programs for a
specific role. Never insert or discard a node to align two programs.
"""

import argparse
from collections import defaultdict
from pathlib import Path
import json
from time import monotonic

import numpy as np
from scipy.optimize import linear_sum_assignment

from loop_parts import Parts
from loop_data import Corpus, reconstruct
from pieces_data import STYLES
from sources import ROOT, hash_of


def feature_table(parts):
    points = parts.data.coords.astype(np.float32)
    anchors = parts.data.anchor
    nxt = np.roll(points, -1, axis=0)
    nxt[parts.data.loop[1:] - 1] = points[parts.data.loop[:-1]]
    dx, dy = (nxt - points).T
    # A marker at every control, zero at handles. A curve can never
    # start with a horizontal line marker even if its handle is level.
    on = np.roll(anchors, -1)
    on[parts.data.loop[1:] - 1] = 1
    kind = np.select(
        [anchors == 0, on == 0, dy == 0, dx == 0],
        [0, 7, np.where(dx >= 0, 1, 2), np.where(dy >= 0, 3, 4)],
        default=5,
    ).astype("uint8")
    return kind


def indices(data, j, t=0):
    a, b = data.loop[j : j + 2]
    return np.roll(np.arange(a, b, dtype=np.int32), -int(t))


def rotations(kind):
    raw = kind.tobytes()
    both = raw * 2
    pos = both.find(raw, 1)
    if pos == len(raw):
        return None
    return np.arange(0, len(raw), pos, dtype=np.int32)


def correspondence(parts, ids, slot, types):
    occ = [parts.loops_of(i, slot) for i in ids]
    n = len(ids)
    # Pick a reference with a central bounding box and substantial support.
    box = parts.bounds[ids, slot]
    ref = int(
        np.argmin(np.abs(box - np.median(box, 0)).sum(1) - 22.0 * parts.confidence[ids, slot])
    )
    loops = np.array(occ, dtype=np.int32)
    order = np.argsort(parts.kind[loops], axis=1, kind="stable")
    loops = np.take_along_axis(loops, order, axis=1)
    assert np.all(parts.kind[loops] == parts.kind[loops[ref]])
    # Repeated dots and counters in the same piece can have the same
    # grammar. Match them by *relative* location within the candidate.
    if n > 1 and len(loops[0]) > 1:
        groups = defaultdict(list)
        for j, k in enumerate(parts.kind[loops[ref]]):
            groups[k].append(j)
        for group in groups.values():
            if len(group) == 1:
                continue
            take = loops[:, group]
            local = parts.bbox[take] - np.tile(box[:, :2], 2)[:, None]
            size = np.tile((box[:, 2:] - box[:, :2]).clip(75), 2)
            x = local / size[:, None]
            distances = np.sum((x[:, :, None, :] - x[ref][None, None, :, :]) ** 2, axis=3)
            for j, m in enumerate(distances):
                if j != ref:
                    a, b = linear_sum_assignment(m)
                    loops[j, np.asarray(group)[b]] = take[j, a]
    count = np.diff(parts.data.loop)
    starts = parts.data.loop
    sections = []
    for k in range(loops.shape[1]):
        q = loops[:, k]
        length = count[q[0]]
        assert np.all(count[q] == length)
        phase = parts.shift[q]
        at = starts[q, None] + (np.arange(length, dtype=np.int32)[None] + phase[:, None]) % length
        grammar = types[at[ref]]
        assert grammar[0] > 0 and np.all(types[at] == grammar)
        if n > 1:
            equiv = rotations(grammar)
            if equiv is not None:
                pts = parts.data.coords[at].astype(np.float32)
                pts -= pts.mean(1, keepdims=True)
                dist = np.stack(
                    [np.sum((np.roll(pts, -int(d), 1) - pts[ref]) ** 2, (1, 2)) for d in equiv]
                )
                delta = equiv[dist.argmin(0)]
                at = starts[q, None] + (at - starts[q, None] + delta[:, None]) % length
        sections.append(at)
    table = np.hstack(sections)
    return table, loops


def gather(root, style):
    t = monotonic()
    parts = Parts(root, style, Corpus(root))
    types = feature_table(parts)
    by_family = defaultdict(list)
    loc = defaultdict(set)
    for i, s in np.argwhere(parts.group >= 0):
        g = parts.group[i, s]
        by_family[g].append(i)
        loc[g].add(s)
    vectors = []
    donors = []
    ends = []
    links = []
    info = []
    pt = 0
    letter = 0
    loop = 0
    good = 0
    assert len(by_family) == max(by_family) + 1
    for g in range(len(by_family)):
        ids = np.array(by_family[g], np.int32)
        assert len(loc[g]) == 1
        k = next(iter(loc[g]))
        ind, order = correspondence(parts, ids, k, types)
        n, m = ind.shape
        assert np.all(parts.points[ids, k] == m)
        topology = np.cumsum(np.diff(parts.data.loop)[order[0]])
        info.append([pt, letter, loop, n, m, len(topology), parts.links[ids[0], k], k])
        ends.append(topology)
        links.append(order.ravel())
        donors.append(ids)
        vectors.append(ind.ravel())
        pt += ind.size
        letter += n
        loop += len(topology)
        if n >= 2:
            good += n
        if (g + 1) % 5000 == 0:
            print(g, letter, pt, round(monotonic() - t, 1), flush=True)
    assert pt <= len(parts.data.coords)
    # The sole omissions are singletons or compound operators not present
    # in this layout table. No point may occupy two assigned loops.
    mapping = np.concatenate(vectors)
    assert len(np.unique(mapping)) == pt
    file = root / "loop-data" / style / "maps.npz"
    np.savez(
        file,
        table=np.array(info, np.int32),
        point=mapping,
        donor=np.concatenate(donors),
        end=np.concatenate(ends).astype("int32"),
        loops=np.concatenate(links),
    )
    summary = dict(
        stamp=parts.stamp, sha=hash_of(file), groups=len(info), points=pt, shared=good, total=letter
    )
    file.with_suffix(".json").write_text(json.dumps(summary, indent=1) + "\n")
    print("templates", style, summary, round(monotonic() - t, 1), flush=True)


class Pattern:
    def __init__(self, bank, group, exclude=-1):
        self.bank = bank
        self.group = group
        z = bank.templates
        p, i, o, n, m, j, k, s = z["table"][group]
        self.slot = int(s)
        self.token = int(k)
        index = z["point"][p : p + n * m].reshape(n, m)
        ids = z["donor"][i : i + n]
        keep = ids != exclude
        if not keep.any():
            raise ValueError("no training occurrence")
        self.ids = ids[keep]
        self.values = bank.parts.data.coords[index[keep]].astype(np.float32) * 0.128
        self.ends = z["end"][o : o + j]
        self.anchor = bank.parts.data.anchor[index[0]]
        self.count = len(self.ids)

    def paths(self, x):
        first = 0
        rings = []
        for last in self.ends:
            rings.append(reconstruct(x[first:last] / 0.128, self.anchor[first:last]))
            first = last
        return rings


class Bank:
    def __init__(self, root, style, corpus=None):
        self.style = style
        self.parts = Parts(root, style, corpus)
        file = root / "loop-data" / style / "maps.npz"
        meta = json.loads(file.with_suffix(".json").read_text())
        assert hash_of(file) == meta["sha"] and meta["stamp"] == self.parts.stamp
        with np.load(file) as z:
            self.templates = dict(z)
        self.keys = defaultdict(list)
        for g, entry in enumerate(self.templates["table"]):
            self.keys[int(entry[6])].append(g)
        for groups in self.keys.values():
            groups.sort(key=lambda g: -self.templates["table"][g, 3])
        self.record = meta

    def pattern(self, g, exclude=-1):
        return Pattern(self, g, exclude)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    a = p.parse_args()
    gather(a.root, a.style)
