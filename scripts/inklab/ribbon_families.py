"""Discover repeated marks across fonts, with one vote per weight family.

Propose centres on training glyphs, alternate a one-to-one assignment and
a weighted median, and freeze those centres before matching held-out fonts.
No pen order, hand annotation, test glyph or identity of a design family
is needed to match a drawing at inference time.
"""

from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from kana_data import PANEL, SEQUENCE, names, positions
from kana_rules import weights
from panel_context import write, read_json
from ribbon_archive import load
from ribbon_eye import FOLDER
from sources import ROOT, hash_of

SCALE = np.array([13.0, 8.0, 19.0, 0.34, 0.235])
GATE = 2.62
MIN_COUNT = 17


def place(x):
    return np.column_stack([x[:, 1] + 0.5 * x[:, 2], x[:, 11], x[:, 2], x[:, 8], x[:, 9]])


def cost(a, b):
    return cdist(a / SCALE, b / SCALE, metric="sqeuclidean")


def match(templates, observed):
    n, m = len(templates), len(observed)
    ids = np.full(n, -1, int)
    if not m or not n:
        return ids
    values = cost(templates, observed)
    row, col = linear_sum_assignment(np.column_stack([values, np.full((n, n), GATE**2)]))
    keep = col < m
    ids[row[keep]] = col[keep]
    return ids


def median(features, w):
    # Use only training family weights, renormalised over observed marks.
    j = features.argsort(axis=0)
    k = (w[j].cumsum(0) >= w.sum() / 2).argmax(0)
    return np.take_along_axis(features, j[k, np.arange(j.shape[1])][None, :], axis=0)[0]


def group(templates, face, sites, ids):
    a = np.full((len(ids), len(templates)), -1, int)
    for j, i in enumerate(ids):
        c = np.flatnonzero(face == i)
        r = match(templates, sites[c])
        a[j, r >= 0] = c[r[r >= 0]]
    return a


def propose(x, face, train, w):
    pos = place(x)
    if len(x) < MIN_COUNT:
        return np.empty((0, 5))
    strength = (
        (0.6 + 0.4 * x[:, 7]) * (0.8 + 0.2 * x[:, 4]) * (0.6 + 0.4 * np.minimum(x[:, 2] / 48, 1))
    )
    candidates = []
    d = np.exp(-0.5 * cost(pos, pos)) * strength
    free = np.ones(len(x), bool)
    # A dense font with two nearby proposals may contribute only the better
    # proposal to a given mode. Remove one hit per face when accepting a mode.
    subsets = [np.flatnonzero(face == f) for f in train]
    for _ in range(10):
        mass = np.zeros(len(x))
        for ids, u in zip(subsets, w, strict=True):
            mask = ids[free[ids]]
            if len(mask):
                mass += u * d[:, mask].max(1)
        best = np.argmax(mass * free)
        if not free[best] or mass[best] < 0.129:
            break
        center = pos[best]
        local = np.flatnonzero(free)
        for j in range(3):
            dist = cost(center[None], pos)[0]
            hit = np.full(len(w), -1)
            for i, ids in enumerate(subsets):
                take = ids[free[ids]]
                if len(take):
                    r = take[dist[take].argmin()]
                    if dist[r] < GATE**2:
                        hit[i] = r
            good = hit >= 0
            if good.sum() < MIN_COUNT:
                break
            center = median(pos[hit[good]], w[good])
        if good.sum() < MIN_COUNT:
            free[local[dist[local] < 1]] = False
            free[best] = False
        else:
            free[hit[good]] = False
            if center[2] >= 25:
                candidates.append(center)
    if not candidates:
        return np.empty((0, 5))
    centers = np.stack(candidates)
    for _ in range(6):
        a = group(centers, face, pos, train)
        fresh = []
        for col in a.T:
            ok = col >= 0
            if ok.sum() >= MIN_COUNT:
                site = median(pos[col[ok]], w[ok])
                if site[2] >= 25 and (
                    not fresh or cost(site[None], np.stack(fresh)).min() > 0.85**2
                ):
                    fresh.append(site)
        if not fresh:
            return np.empty((0, 5))
        v = np.stack(fresh)
        if np.array_equal(centers, v):
            break
        centers = v
    return centers[np.lexsort((centers[:, 0], centers[:, 1]))]


@dataclass
class Family:
    c: str
    axis: int
    location: np.ndarray

    @property
    def name(self):
        a, b, w, _, _ = self.location
        return self.c + ("縦" if self.axis else "横") + f"{b:.0f}・{w:.0f}"


def discover(keys, rows, train, w):
    table = []
    valid = np.isin(keys[:, 0], train)
    for j, c in enumerate(SEQUENCE):
        for axis in (0, 1):
            take = valid & (keys[:, 1] == j) & (rows[:, 0] == axis)
            for h in propose(rows[take], keys[take, 0], train, w):
                table.append(Family(c, axis, h))
    return table


def align(table, keys, rows, fonts):
    a = np.full((len(fonts), len(table)), -1, int)
    for j, c in enumerate(SEQUENCE):
        for axis in (0, 1):
            idx = [i for i, t in enumerate(table) if t.c == c and t.axis == axis]
            if not idx:
                continue
            centers = np.stack([table[i].location for i in idx])
            loc = np.flatnonzero((keys[:, 1] == j) & (rows[:, 0] == axis))
            hits = group(centers, keys[loc, 0], place(rows[loc]), fonts)
            if not len(loc):
                continue
            a[:, idx] = np.where(hits >= 0, loc[hits], -1)
    return a


def build(root, model):
    key, x = load(root, model)
    train = positions("train")
    table = discover(key, x, train, weights(PANEL["train"]))
    a = align(table, key, x, np.arange(len(names())))
    path = root / FOLDER / (model + "-marks.json")
    data = [(t.c, t.axis, t.location.tolist()) for t in table]
    write(
        path,
        dict(
            model=model,
            train=PANEL["train"],
            faces=names(),
            assignment=a.tolist(),
            marks=data,
            sha=hash_of(root / FOLDER / (model + "-read.npz")),
        ),
    )
    print(
        "families",
        len(table),
        "matches",
        int((a >= 0).sum()),
        "train",
        int((a[train] >= 0).sum()),
        flush=True,
    )


def registry(root, model="compact"):
    d = read_json(root / FOLDER / (model + "-marks.json"))
    if d["sha"] != hash_of(root / FOLDER / (model + "-read.npz")) or d["faces"] != names():
        raise ValueError("inconsistent archive")
    table = [Family(c, j, np.array(x)) for c, j, x in d["marks"]]
    assignment = np.array(d["assignment"])
    key, values = load(root, model)
    known = assignment >= 0
    return table, known, np.where(known[:, :, None], values[assignment], 0.0)


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--model", default="compact")
    build(**vars(ap.parse_args()))
