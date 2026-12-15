"""Build a small source inventory for layout. Raw boxes never come from queries.

Only independent train glyphs and their first division are eligible.
For training one should leave the example out explicitly. At all times
also withhold sources equivalent to any internal expression in the tree.
"""

from collections import defaultdict
from functools import lru_cache

import numpy as np
from ids_tree import parse, write
from nest_tree import (
    FLAGS,
    LEAF,
    internal,
    is_split,
    parts_of,
    plan,
    recipe,
    slot,
)


def bounds(b):
    return np.r_[b[:, :2].min(0), b[:, 2:].max(0)]


def occurrence(i, role):
    return 4 * int(i) + role + 1


def origin(item):
    return item // 4, item % 4 - 1


def usable_parts(a, i, n):
    return np.all((a.confidence[i, :n] > 0.90) & (a.ink[i, :n] > 2000))


class Bank:
    """Inventory shared by expert segmentation, learning and inference."""

    def __init__(self, c, a):
        self.a = a
        self.c = c
        self.key = [c.rules.canonical(x[0]) for x in a.row]
        self.box = a.bounds
        self.n = len(a.row)
        count = self.n * 4
        self.boxes = np.zeros((count, 4), np.float32)
        self.ink = np.zeros(count, np.float32)
        self.boxes.reshape(-1, 4, 4)[:, 1:] = a.bounds
        self.ink.reshape(-1, 4)[:, 1:] = a.ink
        self.ink[::4] = np.add.reduceat(-a.area, a.data.glyph[:-1])
        self.boxes[::4, :2] = np.minimum.reduceat(a.bbox[:, :2], a.data.glyph[:-1])
        self.boxes[::4, 2:] = np.maximum.reduceat(a.bbox[:, 2:], a.data.glyph[:-1])
        self.roles = np.full(count, LEAF, np.int16)
        self.quality = np.zeros(count, np.float32)
        self.support = np.ones(count, np.int32)
        self.forms = []
        wanted = set()
        for rows in c.rows.values():
            for ch, _, _ in rows:
                x = recipe(c.rules, ch)
                if x:
                    wanted.update(e[0] for e in plan(x))
        by_name = defaultdict(list)
        by_role = defaultdict(list)
        for i, (ch, expr, _) in enumerate(a.row):
            t = parse(expr)
            self.forms.append(t)
            if ch in wanted:
                by_name[ch].append(occurrence(i, -1))
            if is_split(t):
                children = parts_of(t)
                if usable_parts(a, i, len(children)):
                    for k, word in enumerate(children):
                        j = occurrence(i, k)
                        self.roles[j] = slot(t[0], k)
                        by_role[word, self.roles[j]].append(j)

        for (word, _), items in by_role.items():
            u = np.asarray(items)
            ii, kk = origin(u)
            boxes = self.boxes[u]
            mid = np.median(boxes, 0)
            delta = np.minimum(abs(boxes - mid) / (np.median(abs(boxes - mid), 0) + 22.0), 4).mean(
                1
            )
            p = a.examples[ii, kk]
            self.support[u] = p
            peak = np.log1p(p)
            # Gate odd, often fused outliers. Prefer a frequent compatible
            # signature close to the median. Quality drives selection only.
            self.quality[u] = (
                0.27 * (peak - peak.max())
                + a.confidence[ii, kk]
                - 1
                - 0.24 * delta
                + 0.24 * (a.consensus[ii, kk] - 0.4)
                - 0.30 * a.massloss[ii, kk]
            )
            by_name[word].extend(sorted(items, key=lambda j: -self.quality[j])[:8])
        self.by_name = dict(by_name)
        self.order = lru_cache(None)(self._order)
        self.canon = lru_cache(80000)(self._canon)

    def _canon(self, tree):
        return self.c.rules.canonical(parse(write(tree)))

    def blocked(self, tree):
        return frozenset(self.canon(m) for m in internal(tree))

    def loops(self, j):
        i, k = origin(int(j))
        return list(self.a.data.ids(i)) if k == -1 else self.a.loops_of(i, k)

    def _order(self, word, role, mask):
        def utility(k):
            r = self.roles[k]
            a, b = FLAGS[role], FLAGS[r]
            match = sum(x * y for x, y in zip(a, b))
            disagree = sum(x * (1 - (mask >> j & 1)) for j, x in enumerate(b))
            return (
                (r == role) * 0.73
                + match * 0.75
                - disagree * 0.92
                + (r != LEAF) * 0.53
                + self.quality[k]
                + 0.12 * np.log(min(16, self.support[k]))
            )

        return tuple(sorted(self.by_name.get(word, ()), key=utility, reverse=True))

    def get(self, name, role, mask, blocked):
        return next(
            (j for j in self.order(name, role, mask) if self.key[j // 4] not in blocked),
            -1,
        )

    def choose(self, tree):
        block = self.blocked(tree)
        return [self.get(w, r, m, block) for w, r, m, *_ in plan(tree)]
