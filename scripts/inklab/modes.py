"""Discover recurring ink layouts within a transcription label, not letter identities.

Membership only uses training books. No learned reader, Unicode decomposition,
handwritten outline, or evaluation image is part of the clustering features.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from archive import ROOT, dataset, records, U
from blocks import Local


def shrink(x):
    return x.reshape(len(x), 16, 4, 16, 4).mean((2, 4), dtype="float32") / 255


def bisect(x, seed, min_group=12):
    # A deterministic constrained binary split of the leaf with largest SSE.
    # Use the coarse map itself as the only feature, normalized for stroke weight.
    rng = np.random.default_rng(seed)
    x = x.reshape(len(x), -1)
    z = x / (0.09 + (x * x).mean(1, keepdims=True) ** 0.5)
    limit = min(48, max(2, round(0.7 * len(x) ** 0.5)))

    def leaf(indices):
        v = z[indices]
        energy = float(v.var(0).sum() * len(v)) if len(v) >= min_group * 2 else -1.0
        return energy, indices

    leaves = [leaf(np.arange(len(z)))]
    for _ in range(limit - 1):
        take = int(np.argmax([q[0] for q in leaves]))
        if leaves[take][0] <= 0:
            break
        _, ind = leaves.pop(take)
        v = z[ind]
        a, b = v[rng.choice(len(ind), 2, replace=False)]
        for j in range(8):
            diff = a - b
            proj = np.einsum("ij,j->i", v, diff)
            n0 = int((proj < (0.5 * ((a + b) @ diff))).sum())
            k = max(min_group, min(len(v) - min_group, n0))
            order = np.argpartition(proj, k)
            left, right = order[:k], order[k:]
            a, b = v[right].mean(0), v[left].mean(0)
        leaves.extend((leaf(ind[left]), leaf(ind[right])))
    return sorted((ind for _, ind in leaves), key=lambda t: -len(t))


def build(root=ROOT, seed=4001):
    codes = json.loads((root / "scribe/config.json").read_text())["classes"]
    train = dataset(root, classes=codes)
    folder = root / "modes"
    folder.mkdir(parents=True, exist_ok=True)
    indices = np.empty(len(train["x"]), np.int64)
    books = []
    freq = []
    cls = []
    sums = []
    for k, _ in enumerate(codes, 1):
        where = np.flatnonzero(train["y"][:, 0] == k)
        sm = shrink(train["x"][where])
        for sub in bisect(sm, seed + k):
            indices[where[sub]] = len(cls)
            cls.append(k)
            freq.append(len(sub))
            sums.append(sm[sub].sum(0))
            books.append(np.bincount(train["b"][where[sub]], minlength=len(train["books"]) + 1))
        if k % 50 == 0:
            print(k, len(cls))
    assert min(freq) >= 12 and sum(freq) == len(indices)
    sums = np.array(sums, dtype="float32")
    np.savez(folder / "train.npz", ix=indices, sums=sums, key=train["key"])
    np.savez_compressed(
        folder / "bank.npz",
        cls=cls,
        freq=freq,
        books=np.array(books, "int32"),
        avg=(sums / np.array(freq)[:, None, None]).astype("float16"),
    )
    print("modes", len(cls), "min", min(freq), "max", max(freq))
    # Fix additional evaluation labels by count only, then reserve support
    # examples. The independent reader is not allowed to see any support crop.
    _, _, rows, _, ids = records(root)
    count = np.bincount(rows[ids["train"], U], minlength=0x110000)
    test = np.bincount(rows[ids["test"], U], minlength=0x110000)
    novel = np.flatnonzero((count >= 50) & (count < 140) & (test >= 12)).tolist()
    assert set(novel).isdisjoint(codes)
    low = dataset(root, classes=novel)
    rng = np.random.default_rng(88177)
    support = np.stack(
        [
            rng.choice(np.where(low["y"][:, 0] == j + 1)[0], 12, replace=False)
            for j in range(len(novel))
        ]
    )
    np.savez(
        folder / "support.npz",
        key=low["key"],
        idx=support,
        codes=novel,
        charts=shrink(low["x"][support.ravel()]).reshape(-1, 12, 16, 16),
    )
    print("novel", len(novel), "reader pool", len(low["x"]) - support.size)


class Plan(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.net = nn.Sequential(Local(1, d), nn.SiLU(), Local(d, d))
        nn.init.zeros_(self.net[-1].weight)
        nn.init.zeros_(self.net[-1].bias)

    def forward(self, x):
        return self.net(x.unsqueeze(-1) * 3)


class Bank:
    def __init__(self, folder):
        a = np.load(folder / "bank.npz")
        self.cls = a["cls"]
        self.avg = a["avg"].astype("float32")
        self.freq = a["freq"]
        self.books = a["books"]

    def lookup(self, cls, seed, book=0, mode=None):
        idx = np.flatnonzero(self.cls == cls)
        if not len(idx):
            raise ValueError("この文字の墨の分布がありません")
        if mode is not None:
            if not 0 <= mode < len(idx):
                raise ValueError("指定の候補はありません")
            dest = idx[mode]
        else:
            freq = self.freq[idx]
            w = freq / freq.sum()
            if book:
                # A book can shift probabilities, but cannot define a new class.
                w = 5 * w + self.books[idx, book]
            dest = np.random.default_rng(4001 + int(seed)).choice(idx, p=w / w.sum())
        return self.avg[dest], int(dest)


def train_charts(folder, dev, data):
    bank = Bank(folder)
    train = np.load(folder / "train.npz")
    assert train["key"].item() == data["key"]
    idx = train["ix"]
    assert np.array_equal(bank.cls[idx], data["y"][:, 0])
    return (
        torch.as_tensor(idx, device=dev),
        torch.as_tensor(train["sums"], device=dev),
        torch.as_tensor(bank.freq, dtype=torch.float32, device=dev),
    )


def leave_out(sketch, indices, x):
    ix, sums, freq = sketch
    i = ix[indices]
    selfmap = x.float().view(len(x), 16, 4, 16, 4).mean((2, 4)) / 255
    # No pixel from the query is averaged into its conditioning chart.
    return (sums[i] - selfmap) / (freq[i, None, None] - 1.0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(**vars(p.parse_args()))
