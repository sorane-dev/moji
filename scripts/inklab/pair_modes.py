"""Independent banks of initial and final positions in a vertical pair.

The event used here is an observable strip crossing, not a transcription
of continuous writing. Each layout is made from one half (one position)
only. There is no lookup of whole aligned two-character images at inference.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from archive import ROOT, dataset
from modes import Bank, bisect, shrink
from score_kuzu import bridge_one


def build(root=ROOT, seed=21201):
    codes = json.loads((root / "scribe/config.json").read_text())["classes"]
    train = dataset(root, True, "train", codes)
    folder = root / "joining"
    folder.mkdir(parents=True, exist_ok=True)
    # The fixed center is also available when there is no ground-truth box.
    cross = np.array([bridge_one(x) for x in train["x"]])
    print("pairs", len(cross), "crossing", cross.mean(), flush=True)
    indices = np.full((len(cross), 2), -1, np.int64)
    books = []
    freq = []
    sign = []
    role = []
    cls = []
    sums = []
    # Small groups do not contribute any hint during training. Inference
    # can fall back to the single-character bank for an unseen role.
    for side in [0, 1]:
        for k in range(1, len(codes) + 1):
            where = np.flatnonzero(train["y"][:, side] == k)
            if len(where) < 8:
                continue
            sm = shrink(train["x"][where, 64 * side : 64 * (side + 1)])
            co = cross[where]
            pool = [np.where(co == j)[0] for j in [True, False]]
            if min(map(len, pool)) < 8:
                pool = [np.arange(len(where))]
            for group in pool:
                for branch in bisect(sm[group], seed + side * 20000 + k, 8):
                    sub = group[branch]
                    indices[where[sub], side] = len(cls)
                    cls.append(k)
                    sign.append(int(co[sub].sum()))
                    role.append(side)
                    freq.append(len(sub))
                    sums.append(sm[sub].sum(0))
                    books.append(
                        np.bincount(train["b"][where[sub]], minlength=len(train["books"]) + 1)
                    )
    assert min(freq) >= 8 and sum(freq) == (indices != -1).sum()
    sums = np.array(sums, dtype="float32")
    np.savez(folder / "train.npz", ix=indices, sums=sums, key=train["key"], cross=cross)
    np.savez_compressed(
        folder / "bank.npz",
        cls=cls,
        role=role,
        freq=freq,
        cross=sign,
        books=np.array(books, "int32"),
        avg=(sums / np.array(freq)[:, None, None]).astype("float16"),
    )
    print(
        "modes",
        len(cls),
        "min",
        min(freq),
        "max",
        max(freq),
        "no hints",
        int((indices == -1).sum()),
    )


def train_charts(folder, dev, data):
    bank = np.load(folder / "bank.npz")
    train = np.load(folder / "train.npz")
    assert train["key"].item() == data["key"]
    idx = train["ix"]
    mask = idx >= 0
    assert (bank["cls"][idx][mask] == data["y"][mask]).all()
    assert (bank["role"][idx][mask] == np.nonzero(mask)[1]).all()
    return (
        torch.as_tensor(idx, device=dev),
        torch.as_tensor(train["sums"], device=dev),
        torch.as_tensor(bank["freq"], dtype=torch.float32, device=dev),
        torch.as_tensor(train["cross"].astype("int64") + 1, device=dev),
    )


def leave_out(sketch, indices, x):
    ix, sums, freq, bridge = sketch
    i = ix[indices]
    selfmap = x.float().view(len(x), 2, 16, 4, 16, 4).mean((3, 5)) / 255
    plan = (sums[i] - selfmap) / (freq[i][..., None, None] - 1.0)
    return (plan * (i >= 0)[..., None, None]).reshape(-1, 32, 16), bridge[indices]


class JoinBank:
    def __init__(self, folder):
        self.single = Bank(folder.parent / "modes")
        bank = np.load(folder / "bank.npz")
        self.avg = bank["avg"].astype("float32")
        self.freq = bank["freq"]
        self.yes = bank["cross"]
        self.books = bank["books"]
        self.groups = {}
        self.rate = self.yes.sum() / self.freq.sum()
        for side in range(2):
            for c in np.unique(bank["cls"]):
                idx = np.flatnonzero((bank["cls"] == c) & (bank["role"] == side))
                self.groups[side, int(c)] = idx

    def _rate(self, idx):
        return (self.yes[idx].sum() + 30 * self.rate) / (self.freq[idx].sum() + 30)

    def probability(self, labels):
        # Combine upper and lower crossing odds with a shared base rate.
        def odds(p):
            return p / (1.0 - p)

        r = (
            odds(self._rate(self.groups.get((0, int(labels[0])), [])))
            * odds(self._rate(self.groups.get((1, int(labels[1])), [])))
            / odds(self.rate)
        )
        return float(r / (1 + r))

    def nearest(self, labels, x):
        # Used only to evaluate the validation denoising objective.
        coarse_pair = shrink(x.reshape(-1, 64, 64)).reshape(-1, 2, 16, 16)
        z = np.zeros_like(coarse_pair)
        for j, pair in enumerate(labels):
            for side, c in enumerate(pair):
                idx = self.groups.get((side, int(c)), [])
                if len(idx):
                    z[j, side] = self.avg[
                        idx[np.square(self.avg[idx] - coarse_pair[j, side]).sum((1, 2)).argmin()]
                    ]
        return z.reshape(-1, 32, 16), np.array([1 + int(bridge_one(t)) for t in x])

    def lookup(self, labels, seed, book=0, contact=None):
        rng = np.random.default_rng(3509 + int(seed))
        if contact is None:
            contact = rng.random() < self.probability(labels)
        out = []
        indices = []
        for side, c in enumerate(labels):
            idx = self.groups.get((side, int(c)), [])
            if not len(idx):
                out.append(self.single.lookup(c, seed + side, book)[0])
                indices.append(-1)
                continue
            freq = self.freq[idx]
            counts = self.yes[idx] if contact else freq - self.yes[idx]
            # Prefer examples of the desired condition, with a small backoff
            # for classes that are rare or have only one attested condition.
            mass = counts + 1.5 * freq / freq.sum()
            p = mass / mass.sum()
            if book:
                p = p * (1 + 15 * self.books[idx, book] / (freq + 2))
            if side and indices[0] >= 0:
                a = self.books[indices[0]].astype(float)
                b = self.books[idx].astype(float)
                shared = (b @ a) / (1.0 + np.linalg.norm(a) * np.linalg.norm(b, axis=1))
                p = p * (1.0 + 2.0 * shared)
                if contact:
                    tail = out[0][-2:].mean(0)
                    head = self.avg[idx, :2].mean(1)
                    compat = (head @ tail) / (
                        0.01 + np.linalg.norm(tail) * np.linalg.norm(head, axis=1)
                    )
                    p = p * (0.14 + compat**2)
            chosen = int(rng.choice(idx, p=p / p.sum()))
            out.append(self.avg[chosen])
            indices.append(chosen)
        return np.vstack(out), 1 + int(contact), indices


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    build(**vars(parser.parse_args()))
