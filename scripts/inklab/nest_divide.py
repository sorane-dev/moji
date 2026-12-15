"""Transfer segmentation supervision from whole glyphs to their subdivisions.

We never split a curve. For every probe, enumerate all partitions in order
of the centres of the *outer* outlines. A small neural scorer compares each
piece against an independent sample and surrounding gaps. No test pictures
are looked up. Labels are weak predictions, not ground truth.
"""

import functools
import json
import operator
from argparse import ArgumentParser
from collections import Counter
from itertools import combinations
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from loop_parts import Parts
from nest_bank import Bank, usable_parts
from nest_tree import axis, is_split, recipe
from pieces_data import STYLES
from sources import ROOT, hash_of
from torch import nn
from tree_data import Corpus


def proposals(a, ids, d, n):
    parents = [u for u in ids if a.outer[u] < 0]
    if len(parents) < n:
        return []
    parents.sort(key=lambda j: a.center[j, d])
    pos = {j: k for k, j in enumerate(parents)}
    flocks = [[] for _ in parents]
    for j in ids:
        flocks[pos[j if a.outer[j] < 0 else a.outer[j]]].append(int(j))
    paths = functools.reduce(operator.iadd, flocks, [])
    sep = np.cumsum([0] + [len(x) for x in flocks]).tolist()
    return [
        tuple(paths[sep[s] : sep[e]] for s, e in zip([0, *pts], [*pts, len(flocks)]))
        for pts in combinations(range(1, len(parents)), n - 1)
    ]


class Candidates:
    def __init__(self, bank):
        self.bank = bank
        self.judgment = []
        self.targets = []
        self.offsets = [0]
        self.ids, self.start, self.counter = [], [], 0
        self.links = []
        self.segments = []
        self.stats = Counter()
        self.pool = {}
        self.sources = []

    def save(self, q):
        j = self.counter
        self.start.append(len(self.ids))
        self.ids.extend(q)
        self.counter += 1
        return j

    def source(self, k):
        if k not in self.pool:
            self.pool[k] = self.save(self.bank.loops(k))
        return self.pool[k]

    def add(self, i, k, t, ids, refs):
        n = len(t[1])
        d = axis(t[0])
        a = self.bank.a
        cases = proposals(a, ids, d, n)
        if not cases:
            self.stats["fused" if k >= 0 else "unsplittable"] += 1
            return
        gold = -1
        if k < 0:
            gold = next(
                (
                    h
                    for h, s in enumerate(cases)
                    if all(all(a.assignment[z] == m for z in chunk) for m, chunk in enumerate(s))
                ),
                -1,
            )
            if gold < 0:
                self.stats["interlaced"] += 1
                return
        g = self.save(ids)
        donor = [self.source(r) for r in refs]
        self.judgment.append((i, k))
        self.targets.append(gold)
        base = self.offsets[-1]
        for h, s in enumerate(cases):
            parts = [self.save(seg) for seg in s]
            for j, item in enumerate(s):
                self.links.append(
                    (
                        base + h,
                        d,
                        j,
                        n,
                        g,
                        parts[j],
                        donor[j],
                        parts[max(0, j - 1)],
                        parts[min(j + 1, n - 1)],
                    )
                )
                self.segments.append(item)
                self.sources.append(refs[j])
        self.offsets.append(base + len(cases))
        self.stats["inner" if k >= 0 else "outer"] += 1

    def gather(self):
        b = self.bank
        for i, (c, *_) in enumerate(b.a.row):
            base = b.forms[i]
            if not is_split(base) or not usable_parts(b.a, i, len(base[1])):
                continue
            for deep in [False, True] if len(base[1]) == 2 else [False]:
                t = recipe(b.c.rules, c, deep)
                if deep and not any(is_split(v) for v in t[1]):
                    continue
                refs = b.choose(t)
                if min(refs) < 0:
                    continue
                assert all(idx // 4 != i for idx in refs)
                if not deep:
                    self.add(i, -1, t, list(b.a.data.ids(i)), refs)
                else:
                    for k, sub in enumerate(t[1]):
                        if is_split(sub):
                            n = len(sub[1])
                            self.add(
                                i,
                                k,
                                sub,
                                b.a.loops_of(i, k),
                                refs[:n] if k == 0 else refs[-n:],
                            )
        print("segments", self.stats, len(self.links), flush=True)

    def features(self):
        a = self.bank.a
        ids = np.array(self.ids)
        begin = np.array(self.start)
        group, d, j, n, whole, part, ref, prev, nxt = np.array(self.links).T
        sources = np.array(self.sources)
        sizes = np.diff(a.data.loop).astype("float32")
        m = np.c_[
            a.area < 0,
            a.area >= 0,
            a.anchors,
            sizes,
            np.expm1(a.counts[:, 1:]),
            -a.area / 1000,
        ]
        counts = np.add.reduceat(m[ids], begin, axis=0)
        counts[:, -1] = np.maximum(counts[:, -1], 0)
        v = a.bbox[ids]
        lo = np.minimum.reduceat(v[:, :2], begin, axis=0)
        hi = np.maximum.reduceat(v[:, 2:], begin, axis=0)
        ext = np.maximum(hi - lo, 1)

        def rel(row):
            return ext[part, row] / ext[whole, row]

        area = counts[:, -1]
        delta = np.log1p(counts[part]) - np.log1p(counts[ref])
        logext = np.log(ext[part] / ext[ref])
        p = hi[prev, d] - lo[part, d]
        q = hi[part, d] - lo[nxt, d]
        u = np.maximum(
            0,
            np.minimum(hi[part, 1 - d], hi[prev, 1 - d])
            - np.maximum(lo[part, 1 - d], lo[prev, 1 - d]),
        )
        v = np.maximum(
            0,
            np.minimum(hi[part, 1 - d], hi[nxt, 1 - d])
            - np.maximum(lo[part, 1 - d], lo[nxt, 1 - d]),
        )
        r = np.minimum(2.0, area[part] * 1000 / np.prod(ext[part], 1))
        # The shared piece scorer adds up over slots. Signs as well as
        # magnitudes of count and shape differences are useful.
        feat = np.c_[
            d,
            (j > 0),
            j < n - 1,
            n,
            j,
            (lo[part, d] - lo[whole, d]) / ext[whole, d],
            (hi[part, d] - lo[whole, d]) / ext[whole, d],
            (lo[part, 1 - d] - lo[whole, 1 - d]) / ext[whole, 1 - d],
            (hi[part, 1 - d] - lo[whole, 1 - d]) / ext[whole, 1 - d],
            rel(d),
            rel(1 - d),
            ext[part] / 1000,
            r,
            (j > 0) * p / ext[whole, d],
            (j < n - 1) * q / ext[whole, d],
            u / ext[whole, 1 - d],
            v / ext[whole, 1 - d],
            np.log1p(counts[part]),
            np.log1p(counts[ref]),
            delta,
            abs(delta),
            np.minimum(abs(counts[part, :4] - counts[ref, :4]), 1),
            logext,
            abs(logext),
            np.log1p(self.bank.support[sources]),
            self.bank.quality[sources],
            self.bank.roles[sources] == 10,
        ].astype("float32")
        assert np.isfinite(feat).all()
        return feat, group, counts[ref], counts[part]


def split_train(data, epochs):
    torch.set_num_threads(1)
    torch.manual_seed(20261215)
    f, g, ref, obs = data.features()
    sizes = np.diff(data.offsets)
    idx = np.arange(len(sizes))
    start = np.array(data.offsets)[:-1]
    label = np.array(data.targets)
    test = (np.array(data.judgment)[:, 0] * 193 % 1009) < 180
    train = idx[(label >= 0) & (sizes > 1) & ~test]
    probe = idx[(label >= 0) & test]
    where = np.repeat(idx, sizes)[g]
    mask = (~test[where]) & (label[where] >= 0)
    x = torch.from_numpy((f - f[mask].mean(0)) / np.maximum(0.05, f[mask].std(0))).clamp_(-6, 6)
    y = torch.from_numpy(label)
    first = np.r_[0, np.flatnonzero(np.diff(g)) + 1]
    sg = np.arange(len(g)) - first[g]
    rows = np.full((g.max() + 1, 3), len(g), np.int64)
    rows[g, sg] = np.arange(len(g))
    model = nn.Sequential(
        nn.Linear(f.shape[1], 48),
        nn.SiLU(),
        nn.Linear(48, 24),
        nn.SiLU(),
        nn.Linear(24, 1),
    )
    x = torch.cat([x, torch.zeros_like(x[:1])])
    opt = torch.optim.AdamW(model.parameters(), lr=0.004, weight_decay=0.05)
    for epoch in range(epochs):
        seq = train[torch.randperm(len(train)).numpy()]
        # Sort each mini-pool to avoid padding common short glyphs to 60 splits.
        for work in np.array_split(seq, 6):
            order = work[sizes[work].argsort()]
            for b in np.array_split(order, max(1, len(order) // 288)):
                ok = np.arange(sizes[b].max())[None, :] < sizes[b, None]
                indexes = (np.arange(ok.shape[1])[None, :] + start[b, None])[ok]
                key = rows[indexes]
                values = model(x[key]).squeeze(-1)
                pred = torch.full(ok.shape, -1e5)
                pred[ok] = (values * torch.from_numpy(key < len(g))).sum(1)
                loss = nn.functional.cross_entropy(pred, y[b])
                opt.zero_grad()
                loss.backward()
                opt.step()
        if epoch in [epochs // 2, epochs - 3]:
            for group in opt.param_groups:
                group["lr"] *= 0.38
    with torch.no_grad():
        score = model(x[:-1]).numpy().ravel()
    score = np.add.reduceat(score, first)
    count_loss = np.add.reduceat(abs(np.log1p(ref) - np.log1p(obs)).sum(1), first)
    peak = np.maximum.reduceat(score, start)
    exp = np.exp(score - np.repeat(peak, sizes))
    prob = exp / np.repeat(np.add.reduceat(exp, start), sizes)
    winner = np.flatnonzero(
        np.r_[True, np.diff(np.repeat(idx, sizes)[score == np.repeat(peak, sizes)]) > 0]
    )
    best = np.flatnonzero(score == np.repeat(peak, sizes))[winner]
    assert len(best) == len(sizes)
    baseline = [np.argmin(count_loss[start[i] : start[i] + sizes[i]]) for i in probe]
    good = best[probe] - start[probe] == label[probe]
    report = {}
    for name, mask in (
        ("all", sizes[probe] > 0),
        ("choices", sizes[probe] > 1),
        ("high", (sizes[probe] > 1) & (prob[best[probe]] >= 0.92)),
    ):
        report[name] = {
            "n": int(mask.sum()),
            "correct": int(good[mask].sum()),
            "counts_correct": int((np.array(baseline)[mask] == label[probe][mask]).sum()),
        }
    print(report)
    result = []
    for z, (i, k) in enumerate(data.judgment):
        if k < 0:
            continue
        h = best[z]
        ids = data.segments[first[h] : first[h] + sum(rows[h] < len(g))]
        result.append([i, k, round(float(prob[h]), 6), ids])
    print("nested", len(result), np.percentile([r[2] for r in result], [2, 10, 25, 50]))
    return {"report": report, "subsets": result, "counts": dict(data.stats)}


def run(root, style, epochs):
    t0 = monotonic()
    c = Corpus(root)
    a = Parts(root, style, c, True)
    b = Bank(c, a)
    data = Candidates(b)
    data.gather()
    result = split_train(data, epochs)
    path = root / "nest" / style
    path.mkdir(exist_ok=True, parents=True)
    result["assembly"] = a.stamp
    result["epochs"] = epochs
    out = path / "division.json"
    out.write_text(json.dumps(result, separators=(",", ":")) + "\n")
    print(style, hash_of(out), round(monotonic() - t0, 2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--style", choices=STYLES, required=True)
    parser.add_argument("--epochs", type=int, default=13)
    args = parser.parse_args()
    run(args.root, args.style, args.epochs)
