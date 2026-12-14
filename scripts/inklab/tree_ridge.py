"""One regularized decomposition per IDS operator, including unary and ternary.

Only training whole glyphs enter any fit. Inside a fit the features are
one intercept and up to three categorical terms (a subtree in its role).
For every training impression retain the influence on *all* selected
terms including alternatives in other roles. Otherwise even a reference
not containing this glyph could leak its response through the intercept.
"""

import argparse
from collections import defaultdict, Counter
import json
from pathlib import Path
from time import monotonic

import numpy as np
from scipy import sparse
from scipy.linalg import cho_factor, cho_solve

from ids_tree import ARITY, OPS, SLOTS, write, parse
from sources import ROOT, hash_of
from tree_data import Corpus

SIDE = 64
MAX = 3
PADDING = -1
# Index convention for token arrays. Role is an ordinal into SLOTS,
# separate from the operator number in OPS. 0 means no such observation.
SUBJECT = 0
COUNT = 1
ROLE = 2
META = 3


def shrink(x):
    # Input shape [n,style,h,w,feature]. Keep both manual and printed
    # controls in the same convention as the earlier two-way lexicon.
    n = len(x)
    a = x.reshape(n, 2, SIDE, 2, SIDE, 2, 2).mean((3, 5), dtype="float32")
    a[..., 0] /= 255.0
    a[..., 1] = (a[..., 1] - 128) / 96.0
    return a


class Vocabulary:
    def __init__(self, records):
        self.records = records
        self.groups = defaultdict(list)
        self.peers = defaultdict(list)
        self.whole = {}
        self.nested = defaultdict(list)
        self.layouts = defaultdict(list)
        self.forms = []
        for i, (c, q, _) in enumerate(records):
            t = parse(q)
            self.whole[c] = i
            self.nested[q].append(i)
            self.forms.append(t)
            if isinstance(t, str):
                continue
            op, children = t
            self.layouts[op].append(i)
            for slot, x in enumerate(children):
                self.groups[op, slot, write(x)].append(i)
        self.entries = [None]
        self.index = {}
        for op in OPS:
            if not self.layouts[op]:
                continue
            self.add((op,))
            for key in sorted(k for k in self.groups if k[0] == op):
                self.add(key)
                self.peers[key[-1]].append(key)
        self.count = np.array(
            [
                0 if t is None else len(self.layouts[t[0]]) if len(t) == 1 else len(self.groups[t])
                for t in self.entries
            ],
            np.int32,
        )
        self.arity = np.array([ARITY[t[0]] if t else 1 for t in self.entries], np.int32)

    def add(self, key):
        self.index[key] = len(self.entries)
        self.entries.append(key)

    def known(self, x, remove=-1):
        if isinstance(x, str):
            i = self.whole.get(x, -1)
        else:
            ids = self.nested.get(write(x), ())
            i = ids[0] if len(ids) == 1 else -1
        return i if i != remove else -1

    def design(self, op, links):
        ids = np.asarray(self.layouts[op], np.int32)
        columns = np.array(
            [self.index[op,]] + sorted(self.index[k] for k in self.groups if k[0] == op), np.int32
        )
        lookup = np.full(len(self.entries), -1, np.int32)
        lookup[columns] = np.arange(len(columns))
        z0 = links[ids, : ARITY[op] + 1]
        z = lookup[z0]
        assert np.all(z >= 0)
        x = sparse.csr_matrix(
            (np.ones(z.size), z.ravel(), np.arange(0, z.size + 1, z.shape[1])),
            shape=(len(ids), len(columns)),
        )
        return ids, columns, z, x, lookup

    def evidence(self, node, remove=-1):
        op, children = node
        tags = np.zeros((MAX, 2, META), np.int32)
        singles = np.full(MAX, -1, np.int32)
        own = self.forms[remove] if remove >= 0 else None
        for j, x in enumerate(children):
            singles[j] = self.known(x, remove)
            key = op, j, write(x)
            used = []
            for r in self.peers.get(key[-1], ()):
                m = self.index[r]
                q = self.count[m]
                if (
                    own is not None
                    and not isinstance(own, str)
                    and r[0] == own[0]
                    and write(own[1][r[1]]) == r[2]
                ):
                    q -= 1
                if q > 0:
                    used.append((int(q), r))
            used.sort(key=lambda item: -item[0])
            for size, r in used:
                slot = int(r != key)
                if tags[j, slot, 0]:
                    continue
                tags[j, slot] = (self.index[r], size, 1 + SLOTS.index(r[:2]))
        return tags, singles

    def invert(self, key, remove=-1):
        # A separate question: can a known component be drawn on its
        # own, without ever seeing its isolated glyph? Keep up to three
        # positions, with the most frequently attested ones first.
        available = []
        for r in self.peers.get(key, ()):
            m = self.index[r]
            seen = self.count[m] - int(remove in self.groups[r])
            if seen:
                available.append((m, seen, 1 + SLOTS.index(r[:2])))
        tags = np.zeros((MAX, 2, META), np.int32)
        for j, x in enumerate(sorted(available, key=lambda x: -x[1])[:MAX]):
            tags[j, 1] = x
        return tags

    def all(self):
        n = len(self.forms)
        head = np.zeros(n, np.int32)
        links = np.zeros((n, MAX + 1), np.int32)
        tokens = np.zeros((n, MAX, 2, META), np.int32)
        whole = np.full((n, MAX), -1, np.int32)
        for i, t in enumerate(self.forms):
            if isinstance(t, str):
                continue
            op, items = t
            head[i] = 1 + OPS.index(op)
            links[i, 0] = self.index[op,]
            for j, item in enumerate(items):
                links[i, j + 1] = self.index[op, j, write(item)]
            tokens[i], whole[i] = self.evidence(t, i)
        assert not np.any(whole == np.arange(n)[:, None])
        ok = ((tokens[:, :, :, COUNT].sum(2) > 0) | (whole >= 0) | (links[:, 1:] == 0)).all(1) & (
            head > 0
        )
        lift = np.stack([self.invert(c, i) for i, (c, _, _) in enumerate(self.records)])
        return dict(head=head, tokens=tokens, whole=whole, links=links, ok=ok, lift=lift)


def fit_operator(registry, t, op, y, beta, gains, restore, ridge):
    ids, columns, z, x, lookup = registry.design(op, t["links"])
    n, p = x.shape
    a = (x.T @ x).toarray()
    a.flat[:: p + 1] += np.r_[1.0e-3, np.full(p - 1, ridge)]
    chol = cho_factor(a, lower=True, overwrite_a=True, check_finite=False)
    inv = cho_solve(chol, np.eye(p), overwrite_b=True, check_finite=False)

    # Fetch just the selected elements of A^{-1} x_i, including intercept.
    def effect(k):
        return sum(inv[k, z[:, j, None]] for j in range(z.shape[1]))

    active = effect(z)
    denom = 1.0 - active.sum(1)
    assert denom.min() > 1.0e-7
    refs = np.stack([t[key][ids, :, :, SUBJECT] for key in ("tokens", "lift")], 1).reshape(n, -1)
    alt = lookup[refs]
    amount = (effect(alt) + active[:, :1] / ARITY[op]) / denom[:, None]
    fixed = np.where(alt >= 0, amount, 0.0).reshape(n, 2, MAX, 2)
    gains[ids] = fixed[:, 0]
    restore[ids] = fixed[:, 1]
    err = []
    for start in range(0, y.shape[1], 768):
        part = y[ids, start : start + 768]
        result = cho_solve(chol, x.T @ part, overwrite_b=True, check_finite=False)
        beta[columns, start : start + 768] = result
        if start == 0 and n >= 3:
            # Check the exact exclusion formula by solving a fresh system.
            i = n // 2
            keep = np.arange(n) != i
            xs = x[keep]
            gram = (xs.T @ xs).toarray()
            gram.flat[:: p + 1] += np.r_[1.0e-3, np.full(p - 1, ridge)]
            query = part[:, ::61]
            answer = cho_solve(cho_factor(gram, lower=True, overwrite_a=True), xs.T @ query[keep])
            ref = alt[i]
            use = ref >= 0
            b = result[:, ::61]
            shift = query[i] - b[z[i]].sum(0)
            pred = b[ref] + b[0] / ARITY[op] - amount[i, :, None] * shift
            if use.any():
                err.append(float(abs(pred - answer[ref] - answer[0] / ARITY[op])[use].max()))
    return n, p, max(err, default=0.0)


def fit(root, ridge):
    start = monotonic()
    book = Corpus(root, True)
    reg = Vocabulary(book.rows["train"])
    table = reg.all()
    print(len(reg.forms), len(reg.entries), Counter(table["ok"]), flush=True)
    path = root / "tree-effects"
    path.mkdir(exist_ok=True, parents=True)
    alpha = book.ink("train")
    y = np.empty((len(alpha), 2, SIDE, SIDE, 2), np.float32)
    for j in range(0, len(y), 128):
        y[j : j + 128] = shrink(alpha[j : j + 128])
    beta = np.zeros((len(reg.entries), *y.shape[1:]), np.float32)
    gain = np.zeros(table["tokens"].shape[:3], np.float32)
    restore = np.zeros_like(gain)
    results = {}
    for op in OPS:
        if not len(reg.layouts[op]):
            continue
        res = fit_operator(
            reg, table, op, y.reshape(len(y), -1), beta.reshape(len(beta), -1), gain, restore, ridge
        )
        results[op] = res
        print(op, res, round(monotonic() - start, 2), flush=True)
        if res[2] > 1.0e-4:
            raise ValueError("row deletion failed")
    # Compute the full residuals before reducing precision.
    residual = np.empty_like(y, dtype=np.float16)
    for j in range(0, len(alpha), 64):
        s = slice(j, j + 64)
        residual[s] = y[s] - beta[table["links"][s]].sum(1)
    for k, v in [
        ("excluded", residual),
        ("effects", beta.astype(np.float16)),
        ("reduced", y.astype(np.float16)),
    ]:
        np.save(path / (k + ".npy"), v)
    offset = np.array([reg.index[t[0],] if t else 0 for t in reg.entries], np.int32)
    np.savez(
        path / "table.npz",
        **table,
        gain=gain,
        restore=restore,
        offset=offset,
        arity=reg.arity,
        counts=reg.count,
    )
    data = {f.name: hash_of(f) for f in path.glob("*.np*")}
    cfg = dict(
        sources=book.version, results=results, ridge=ridge, files=data, n=int(table["ok"].sum())
    )
    (path / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print("saved", cfg["n"], round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--ridge", type=float, default=0.37)
    fit(**vars(ap.parse_args()))
