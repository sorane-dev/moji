"""Join nested structural plans to donor paths. Only weak training targets."""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

import numpy as np
from ids_tree import write
from loop_parts import Parts
from nest_bank import Bank, bounds, usable_parts
from nest_flux import pack
from nest_tree import LIMIT, geometry, is_split, plan, recipe
from pieces_data import STYLES
from sources import ROOT, hash_of
from tree_data import Corpus

PARTITIONS = ["train", "val", "test", "gallery"]


def row_plans(c):
    for split, name in enumerate(PARTITIONS):
        for i, (ch, expr, _) in enumerate(c.rows[name]):
            t = recipe(c.rules, ch)
            if t is None:
                continue
            yield split, i, True, t
            r = recipe(c.rules, ch, False)
            if r != t:
                yield split, i, False, r


def identify(a, segments, i, t):
    """Collect supervision for each individual leaf where possible."""
    strong = usable_parts(a, i, len(t[1]))
    for k, sub in enumerate(t[1]):
        loops = a.loops_of(i, k)
        base = float(a.confidence[i, k]) if strong else 0.0
        if is_split(sub):
            inner = segments.get((i, k))
            if inner:
                prob, children = inner
                assert len(children) == len(sub[1])
                assert sorted(x for p in children for x in p) == sorted(loops)
                for group in children:
                    yield group, base * max(0.0, (prob - 0.45) / 0.55)
            else:
                for _ in sub[1]:
                    yield [], 0.0
        else:
            yield loops, base


def build(root, style):
    start = monotonic()
    path = root / "nest" / style
    c = Corpus(root)
    a = Parts(root, style, c)
    b = Bank(c, a)
    raw = json.loads((path / "division.json").read_text())
    segments = {(i, k): (prob, items) for i, k, prob, items in raw["subsets"]}
    assert a.stamp == raw["assembly"]
    output = []
    stats = defaultdict(Counter)
    flags = []
    for split, i, deep, t in row_plans(c):
        parts = plan(t)
        ids = b.choose(t)
        ch = c.rows[PARTITIONS[split]][i][0]
        n = len(parts)
        if deep:
            stats[str(split)]["scope" + str(n)] += 1
        assert 2 <= n <= LIMIT and len(ids) == n
        if min(ids) < 0:
            continue
        for w, _, _, _, _ in parts:
            assert w != ch
        assert all(b.key[z // 4] not in b.blocked(t) for z in ids)
        if split == 0:
            assert all(j // 4 != i for j in ids)
        target = np.zeros((LIMIT, 6), np.float32)
        if split == 0:
            for j, (loops, w) in enumerate(identify(a, segments, i, t)):
                if w > 0 and loops:
                    box = bounds(a.bbox[loops])
                    area = -float(a.area[loops].sum())
                    if area > 500:
                        target[j] = np.r_[geometry(box) / 1000, area / 1e6, w]
        if deep:
            stats[str(split)]["support" + str(n)] += 1
            if split == 0:
                stats["weak"][f"{n}-" + str(int((target[:n, 5] > 0.75).sum()))] += 1
        output.append([split, i, int(deep), n, *ids, *([-1] * (LIMIT - n))])
        flags.append(target)
    records = np.array(output, np.int32)
    all_ids = sorted(set(records[:, 4:].ravel()) - {-1})
    print(
        style,
        len(records),
        "unique",
        len(all_ids),
        round(monotonic() - start, 2),
        dict(stats),
    )
    inventory = []
    shapes = []
    for j in all_ids:
        xy, op = pack(a.data, b.loops(j))
        inventory.append(
            [j, b.roles[j], b.support[j], b.quality[j], *b.boxes[j], b.ink[j], len(xy)]
        )
        shapes.append(np.c_[np.rint(1000 * xy), op])
    file = path / "data.npz"
    np.savez(
        file,
        records=records,
        target=np.stack(flags),
        inventory=np.asarray(inventory, np.float32),
        points=np.concatenate(shapes).astype(np.int16),
    )
    meta = {
        "corpus": c.version,
        "division": hash_of(path / "division.json"),
        "data": hash_of(file),
        "stats": dict(stats),
    }
    (path / "data.json").write_text(json.dumps(meta, sort_keys=True, indent=1) + "\n")
    print(style, hash_of(file), round(monotonic() - start, 2))


class Data:
    def __init__(self, root, style, c=None):
        self.c = c or Corpus(root)
        self.style = style
        self.index = STYLES.index(style)
        self.path = root / "nest" / style
        self.config = json.loads((self.path / "data.json").read_text())
        self.stamp = hash_of(self.path / "data.json")
        assert self.c.version == self.config["corpus"]
        assert self.config["data"] == hash_of(self.path / "data.npz")
        with np.load(self.path / "data.npz") as d:
            self.__dict__.update(dict(d))
        self.place = {int(row[0]): i for i, row in enumerate(self.inventory)}
        self.offset = np.r_[0, np.cumsum(self.inventory[:, 9].astype(int))]
        self.inputs = {}

    def get(self, key):
        k = self.place[key]
        v = self.points[self.offset[k] : self.offset[k + 1]]
        return v[:, :2].astype("float32") * 0.001, v[:, 2].astype("uint8")

    def tree(self, r):
        split, i, deep, _n, *_ = self.records[r]
        c = self.c.rows[PARTITIONS[split]][i][0]
        t = recipe(self.c.rules, c, bool(deep))
        if t is None:
            raise ValueError(c)
        return t

    def desc(self, r):
        split, i, deep, n, *_ = self.records[r]
        c = self.c.rows[PARTITIONS[split]][i][0]
        return (c, write(self.tree(r)), PARTITIONS[split], bool(deep), int(n))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--style", choices=STYLES, required=True)
    args = parser.parse_args()
    build(args.root, args.style)
