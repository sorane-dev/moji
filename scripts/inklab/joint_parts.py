"""Infer both parts of finished glyphs with evidence across different roles.

A token such as 莫 can be the top of 募, the right of 摸, or the entire
output of a training composition. A bad partition can be very consistent
across positions of the FIRST kind. A shared symbol and additional views
let us test where the component ends. Training data are unchanged. The
standalone images in the parts inventory are never read.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic

import numpy as np

from fragments import Votes, recover, descriptor, audit
from pieces_data import Pieces, STYLES
from pieces_seam import bounds
from role_data import make_index
from sources import ROOT, hash_of


def flip():
    return np.r_[
        np.arange(225).reshape(15, 15).T.ravel(),
        np.arange(240, 255),
        np.arange(225, 240),
        np.arange(270, 285),
        np.arange(255, 270),
    ]


def unit(x):
    return x / np.maximum(1.0e-6, np.linalg.norm(x, axis=-1, keepdims=True))


def token(key):
    return key[1:].replace("*", "")


class Views(Votes):
    def __init__(self, data, root, k, labels, z, count, anchor, other, choices="role-parts"):
        super().__init__(root / choices, k, z, count)
        self.labels = labels
        self.anchor = anchor
        self.other = other
        symbols = [token(t) for t in labels]
        idx = {t: i for i, t in enumerate(sorted(set(symbols)))}
        self.codes = np.array([idx[s] for s in symbols])
        self.compound = np.zeros((len(idx), 285), np.float32)
        inputs = 0
        for c, q, _ in data.rows["train"]:
            if c in idx:
                img = data.get(k, c)[..., 0]
                self.compound[idx[c]] = descriptor(img, bounds(img))
                inputs += 1
        self.compound = unit(self.compound)
        self.whole = (np.linalg.norm(self.compound, axis=-1) > 0.9).astype(np.float32)
        roles = np.bincount(self.codes[count > 0], minlength=len(idx))
        print(
            self.base.name,
            "whole",
            inputs,
            "multiple positions",
            int((roles > 1).sum()),
            flush=True,
        )
        self.vertical = np.array([t[0] == "⿱" for t in labels])
        self.order = flip()
        assert np.array_equal(self.order[self.order], np.arange(285))
        self.vrow = self.vertical[z[:, 0]]
        self.trivial = self.codes[z[:, 0]] == self.codes[z[:, 1]]
        self.weight = count.astype(np.float32) / (2.0 + count)
        self.weight = np.where(np.array([len(t) == 3 for t in labels]), self.weight, 0.0)

    def turn(self, v):
        return np.where(self.vrow[:, None], v[:, self.order], v)

    def compare(self, other):
        # Leave out the entire same-position term. When the query uses
        # the same symbol twice, it must not vote for its own boundaries.
        score = self.support(other)
        values = np.zeros((len(self.labels), 285), np.float32)
        for j in (0, 1):
            sizes = np.add.reduceat(self.v[:, j] * self.prob[:, None], self.offset[:-1], axis=0)
            np.add.at(values, self.z[:, j], self.turn(sizes))
        coherence = np.minimum(
            1.0, np.linalg.norm(values, axis=1) / np.maximum(self.count, 1) / np.sqrt(1.16)
        )
        trust = (self.weight * coherence**3).astype(np.float32)
        total = np.zeros_like(self.compound)
        w = np.zeros(len(total), np.float32)
        np.add.at(total, self.codes, unit(values) * trust[:, None])
        np.add.at(w, self.codes, trust)
        for j in (0, 1):
            role = self.z[:, j]
            symbol = self.codes[role]
            rest = total[symbol] - unit(values[role]) * trust[role, None]
            mass = w[symbol] - trust[role]
            twin = self.z[:, 1 - j]
            rest[self.trivial] -= (unit(values[twin]) * trust[twin, None])[self.trivial]
            mass[self.trivial] -= trust[twin[self.trivial]]
            weight = np.clip(np.maximum(0.0, mass) / 0.8, 0, 1) ** 0.53
            weight[mass < 0.001] = 0.0
            # Do not overcount a well attested alternative position when
            # a whole training output is already a strong anchor.
            multiplier = self.other * weight * (1.0 - 0.45 * self.whole[symbol])
            reference = self.anchor * self.compound[symbol] + unit(rest) * multiplier[:, None]
            reference = self.turn(reference)
            for block_start in range(0, len(score), 12000):
                sl = slice(block_start, block_start + 12000)
                v = self.v[sl, j]
                gain = np.einsum("ij,ij->i", v, reference[self.from_row[sl]]) / np.sqrt(1.16)
                score[sl] += gain.astype("float32")
        return score


def learn(root, anchor, other, choices="role-parts", output="joint-parts"):
    t = monotonic()
    corpus = Pieces(root)
    rows = corpus.rows["train"]
    path = root / output
    labels, index, z, count = make_index(rows)
    sides = [
        Views(corpus, root, k, labels, z[:, 1:], count, anchor, other, choices) for k in (0, 1)
    ]
    for j, tau in enumerate([0.079, 0.066, 0.053, 0.046, 0.036, 0.030, 0.024, 0.021, 0.019, 0.017]):
        old = [s.pick for s in sides]
        values = [s.compare(sides[1 - k]) for k, s in enumerate(sides)]
        for s, v in zip(sides, values, strict=True):
            s.update(v, tau)
        print(
            j,
            "changed",
            [(s.pick != prev).sum() for s, prev in zip(sides, old)],
            round(monotonic() - t, 2),
            flush=True,
        )
    for k, s in enumerate(sides):
        s.support(sides[1 - k])
        s.save(rows, path / STYLES[k])
    cfg = dict(
        origin=hash_of(corpus.folder / "ids.json"),
        count=len(rows),
        terms=len(labels) - 2,
        styles={k: hash_of(path / k / "model.npz") for k in STYLES},
        no_standalone=True,
        anchor=anchor,
        other=other,
    )
    (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def write(root, workers):
    if workers == 1:
        for style in STYLES:
            recover(root, style, 0, "joint-parts")
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            work = [ex.submit(recover, root, style, 0, "joint-parts") for style in STYLES]
            for job in work:
                job.result()
    audit(root, "joint-parts")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--step", choices=["learn", "write", "audit", "all"], default="all")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--anchor", type=float, default=1.0)
    p.add_argument("--other", type=float, default=0.68)
    a = p.parse_args()
    if a.step in ("learn", "all"):
        learn(a.root, a.anchor, a.other)
    if a.step in ("all", "write"):
        write(a.root, a.workers)
    if a.step == "audit":
        audit(a.root, "joint-parts")
