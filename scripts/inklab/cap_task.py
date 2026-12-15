"""Unpaired references per episode. No query letter provides its own style."""

import numpy as np

from cap_data import FOLDER, KANA, PANEL, TRAIN, VALID, QUERY
from kana_data import KREF, family
from panel_context import read_json
from sources import hash_of


def whiten(u, center, sigma):
    return np.clip((u - center) / sigma, -8.0, 8.0).astype("float32")


def membership(data, chars):
    return np.isin(data, [KANA.index(c) for c in chars])


class Tasks:
    def __init__(self, root):
        folder = root / FOLDER
        meta = read_json(folder / "contacts.json")
        self.sha = hash_of(folder / "contacts.json")
        assert meta["splits"] == dict(train=TRAIN, validation=VALID, query=QUERY)
        assert meta["panel"] == PANEL["train"] and meta["table"] == hash_of(folder / "contacts.npz")
        with np.load(folder / "contacts.npz") as f:
            self.raw = f["x"]
            self.face, self.letter = f["labels"].T
            q, t = f["pairs"].T
        train = membership(self.letter, TRAIN)
        # A common scale on all the coordinates of terminal samples.
        # Keep the centroid separately at each curve sample.
        self.center = self.raw[train].mean(0)
        self.sigma = self.raw[train].std(0).clip(0.10)
        self.sigma[22:] = 0.1
        self.x = whiten(self.raw, self.center, self.sigma)
        group = np.array([family(c) for c in PANEL["train"]])
        other = group[self.face[q]] != group[self.face[t]]
        self.pairs = np.column_stack([q[other], t[other]])
        self.clips = [np.flatnonzero(train & (self.face == i)) for i in range(len(group))]
        self.samples = []
        for i in range(len(group)):
            same = self.face[self.pairs[:, 1]] == i
            self.samples.append(self.pairs[same & train[self.pairs[:, 0]]])
        w = np.array([1.0 / np.sum(group == name) for name in group])
        self.weights = w / w.sum()

    def episodes(self, rng, faces=8, queries=24):
        which = rng.choice(len(self.samples), size=faces, p=self.weights)
        # Vary the number of distinct references. Their complete sets of
        # tips are allowed, up to a uniform subsample inside a batch.
        m = int(rng.choice([8, 16, 32, 56, 80, 112]))
        q, t = np.stack(
            [a[rng.integers(len(a), size=queries)] for i in which for a in [self.samples[i]]]
        ).transpose(2, 0, 1)
        cols = np.stack([rng.choice(self.clips[i], m, replace=False) for i in which])
        mask = self.letter[q][:, :, None] != self.letter[cols][:, None]
        assert all(np.all(self.face[t[j]] == which[j]) for j in range(faces))
        return q, cols, mask, t

    def evaluate(self, letters, refs, limit=0, seed=874):
        q, t = self.pairs.T
        present = membership(self.letter, letters)
        use = membership(self.letter, refs)
        rng = np.random.default_rng(seed)
        for i in range(len(self.clips)):
            ids = np.flatnonzero(present[q] & (self.face[t] == i))
            if limit and len(ids) > limit:
                ids = rng.choice(ids, limit, replace=False)
            cols = np.flatnonzero(use & (self.face == i))
            for j in range(0, len(ids), 768):
                which = ids[j : j + 768]
                a = q[which]
                m = self.letter[a, None] != self.letter[cols][None]
                yield a[None], cols[None], m[None], t[which][None]


DEVREF = "".join(c for c in KREF if c in TRAIN)
