"""Choose extra practice letters from the training split only.

Favor under-represented types, widely available cuts and different
positions, clearances, pen widths and directions. Demonstrations for
generation stay fixed. Practice is optional and only for calibration.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from sources import ROOT, hash_of
from tip_labels import CHARS
from tip_parallel import data
from tip_compare import Cast, match
from tip_exchange import FACES


def sans(j):
    return 14 <= j <= 20 or j in (21, 22, 26, 27)


def correspondence(t, f, c, j, split):
    rows = np.flatnonzero((t[:, 0] == j) & (t[:, 3] == split))
    keys = c.select(split, sans(j))
    a, b, d = match(c.tags[keys], c.feat[keys], t[rows, 2:5], f[rows])
    return keys[a], rows[b], d


def inventory(root):
    h = data(root, "train")
    t = h["tags"]
    f = h["features"]
    cut = Cast(root)
    faces = np.unique(t[:, 0])
    letters = np.unique(t[:, 2])
    support = np.zeros((len(letters), len(faces), 4), np.float64)
    weight = np.zeros(len(cut.tags))
    for n, j in enumerate(faces):
        for split in [0, 4]:
            i, k, d = correspondence(t, f, cut, j, split)
            near = np.maximum(0, 1 - (d / 96.0) ** 2)
            np.add.at(support, (np.searchsorted(letters, t[k, 2]), n, t[k, 4]), near)
            weight[i] += near
    # Use the KAGE source only for the likely position and width of
    # a readable example. The examples are never quality-ranked by
    # how well a trained pen generates them.
    ids = np.flatnonzero(weight > 0)
    q = cut.queries[ids]
    v = cut.photo[ids]
    points = np.c_[
        np.ones(len(q)), q[:, 4:8], q[:, 10:12], v[:, :256].mean(1) * 3, v[:, 256:320].mean(1) * 3
    ]
    points = points / np.maximum(points.std(0), 0.35)
    points[:, 0] = 1.0
    points = np.clip(points, -2.0, 2.0)
    features = np.zeros((len(letters), 4, points.shape[1], points.shape[1]))
    stats = points[:, :, None] * points[:, None, :] * (weight[ids] / len(faces))[:, None, None]
    np.add.at(features, (np.searchsorted(letters, cut.tags[ids, 0]), cut.kind[ids]), stats)
    return letters, support, features, faces


def primary(c):
    try:
        v = chr(c).encode("euc_jp")
    except UnicodeError:
        return False
    return len(v) == 2 and 0xB0 <= v[0] <= 0xCF


def choose(root, n=16):
    letters, support, features, faces = inventory(root)
    known = np.isin(letters, [ord(c) for c in CHARS["probes"]])
    allowed = np.array([primary(j) for j in letters]) & ~known
    a = support[known].sum(0)
    b = features[known].sum(0) + 2 * np.eye(features.shape[-1])
    print("initial", np.round(a.mean(0), 2))
    selected = []
    hints = json.loads((root / "nibs" / "hints.json").read_text())["hints"]
    strokes = np.array([hints[chr(cp)][0] for cp in letters])
    tiers = np.where(strokes <= 8, 0, np.where(strokes <= 13, 1, 2))
    importance = np.array([0.64, 0.84, 1.45, 1.25])
    for step in range(n):
        # Diminishing gain in each bin (font, role) plus the log
        # determinant of the contextual second moments in each role.
        gain = np.log1p(support / (a + 2)).mean(1)
        space = np.linalg.slogdet(features + b)[1] - np.linalg.slogdet(b)[1]
        score = (gain + 0.032 * space) @ importance
        # Balance sparse, intermediate and crowded characters. Taking
        # only the densest letters distorts the length distribution.
        band = allowed & (tiers == step % 3)
        if not band.any():
            raise ValueError("ran out of distinct training characters")
        i = int(np.argmax(np.where(band, score, -np.inf)))
        selected.append(chr(letters[i]))
        allowed[i] = False
        a += support[i]
        b += features[i]
    result = dict(
        generation=CHARS["probes"],
        practice="".join(selected),
        training=hash_of(root / "nibs" / "exchange" / "train.npz"),
        source=hash_of(root / "nibs" / "cast.npz"),
        coverage={FACES[j]: row.round(4).tolist() for j, row in zip(faces, a)},
    )
    print(n, result["practice"], np.round(a.mean(0), 2), np.round(a.min(0), 2))
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--count", type=int, default=16)
    o = p.parse_args()
    folder = o.root / "nibs" / "practice"
    folder.mkdir(exist_ok=True)
    (folder / "panel.json").write_text(
        json.dumps(choose(o.root, o.count), ensure_ascii=False, indent=1) + "\n"
    )
