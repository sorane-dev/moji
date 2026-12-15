"""Extract proposed stroke ends and pair instances for local supervision."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from cap_survey import boundaries, find, unit
from kana_data import PANEL, HIRA, index, positions, read
from kana_fit import KANA
from panel_context import write
from sources import ROOT, hash_of
from term_data import TRAIN, VALID, QUERY

FOLDER = "tips"
SAMPLES = 41


def canonical(s):
    v = (s.local - s.base) / s.size
    y = v @ s.axis
    return np.column_stack([v @ s.normal, y / y.max()])


def descriptor(s, t, ch):
    aspect = np.max((s.local - s.base) @ s.axis) / s.size
    scale = s.size / t.pitch
    # Context behind the two splice points, including curvature of the
    # sides and their deviations from the terminal chord's normal.
    steps = np.maximum(1, np.rint(scale * np.array([0.43, 0.86, 1.41]))).astype(int)
    starts = s.start - steps
    ends = s.start + s.span + steps
    left = unit(t.frame[starts % len(t.frame)] - s.local[0])
    right = unit(t.frame[ends % len(t.frame)] - s.local[-1])
    delta = np.vstack([left, right])
    extensions = np.stack([delta @ s.normal, delta @ s.axis], 1)
    return np.concatenate(
        [
            s.base / 64.0 - 1.0,
            s.axis,
            [np.log(s.size / 8), aspect - 1.0, s.quality - 1.0, float(ch in HIRA)],
            s.tip / 64.0 - 1.0,
            extensions.flatten(),
            canonical(s).flatten(),
        ]
    )


def extract(im, c):
    tracks, caps = find(boundaries(im))
    if not caps:
        return np.empty((0, 22 + 2 * SAMPLES))
    return np.stack([descriptor(s, tracks[s.ring], c) for s in caps])


def face(batch):
    return [extract(x, c) for x, c in zip(batch, KANA, strict=True)]


def match(x, y, limit=1.08):
    # Position and outward direction establish approximate homology.
    # No information about how round the terminal is enters the match.
    cost = (cdist(x[:, 8:10], y[:, 8:10]) / 0.45) ** 2 + (cdist(x[:, :2], y[:, :2]) / 0.43) ** 2
    cost += (cdist(x[:, 2:4], y[:, 2:4]) / 0.78) ** 2
    cost += 0.06 * cdist(x[:, 4:5], y[:, 4:5]) ** 2
    n = len(x)
    cost = np.column_stack([cost, np.full((n, n), limit * limit)])
    i, j = linear_sum_assignment(cost)
    keep = j < len(y)
    return i[keep], j[keep]


def build(root, workers):
    start = monotonic()
    data = read(root)[positions("train")][:, index(KANA)]
    dest = root / FOLDER
    dest.mkdir(exist_ok=True)
    labels = []
    bank = []
    groups = []
    offsets = []
    pos = 0
    with ProcessPoolExecutor(workers) as exe:
        for i, rows in enumerate(exe.map(face, data)):
            shelf = []
            offsets.append(pos)
            for j, u in enumerate(rows):
                n = len(u)
                labels.extend([[i, j]] * n)
                bank.extend(u)
                shelf.append(np.arange(pos, pos + n))
                pos += n
            print(i, PANEL["train"][i], pos, round(monotonic() - start, 1), flush=True)
            groups.append(shelf)
    labels = np.asarray(labels, dtype="<i4")
    x = np.stack(bank).astype("<f4")
    pairs = []
    for i, y in enumerate(groups):
        for p in groups[:i]:
            for a, b in zip(y, p, strict=True):
                if not len(a) * len(b):
                    continue
                ay, bx = match(x[a], x[b])
                pairs.extend(zip(a[ay], b[bx], strict=True))
    rows = np.array(pairs, dtype="<i4")
    rows = np.concatenate([rows, rows[:, ::-1]])
    assert (labels[rows[:, 0], 1] == labels[rows[:, 1], 1]).all()
    assert (labels[rows[:, 0], 0] != labels[rows[:, 1], 0]).all()
    f = dest / "contacts.npz"
    np.savez_compressed(
        f, x=x, labels=labels, pairs=rows, offsets=np.array([*offsets, pos], dtype="<i4")
    )
    split = dict(train=TRAIN, validation=VALID, query=QUERY)
    records = {}
    for k, chars in split.items():
        sel = np.isin(labels[:, 1], [KANA.index(c) for c in chars])
        records[k] = dict(shapes=int(sel.sum()), pairs=int(sel[rows[:, 0]].sum()))
    print(records, flush=True)
    write(
        dest / "contacts.json",
        dict(
            source=hash_of(root / "kana/ink.npy"),
            panel=PANEL["train"],
            characters=KANA,
            splits=split,
            records=records,
            samples=SAMPLES,
            table=hash_of(f),
            extract=hash_of(Path(__file__).with_name("cap_survey.py")),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=5)
    a = p.parse_args()
    build(a.root, a.workers)
