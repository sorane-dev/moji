"""Measure whether earlier latent layouts capture the annotated variants.
Then build new layouts *inside* each label using training books only.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from archive import records, U
from jibo_records import open_set
from jibo_data import read
from modes import Bank, bisect, shrink
from sources import ROOT, hash_of


def project(root, chunk=16384, fit=True, seed=56887):
    start = monotonic()
    cfg = read(root / "modes/config.json")
    data, meta = open_set(root, "train")
    folder = root / "jibo"
    assert meta["train_hash"] == cfg["split"]
    db, _, raw, _, splits = records(root)
    idx = splits["train"]
    idx = idx[np.isin(raw[idx, U], cfg["classes"])]
    assert np.array_equal(idx, np.sort(idx))
    import hashlib

    assert hashlib.sha256(idx.astype("<i8").tobytes()).hexdigest() == cfg["split"]
    j = np.searchsorted(idx, data["ids"])
    assert np.array_equal(idx[j], data["ids"])
    bank = Bank(root / "modes")
    with np.load(root / "modes/train.npz") as z:
        assert z["key"].item() == cfg["split"]
        old = z["ix"][j]
    assert np.array_equal(data["sound"], bank.cls[old])
    # n_ij number of old-cluster members which actually have variant j.
    size = len(meta["classes"])
    counts = np.zeros((len(bank.cls), size), np.int32)
    np.add.at(counts, (old, data["y"][:, 0] - 1), 1)
    assert counts.sum() == len(j)
    # The old bank was trained with all single characters, not just the
    # eligible records in this finer-grained vocabulary.
    sums = []
    freq = []
    means = []
    examples = []
    variants = []
    labels = []
    books = []
    members = np.zeros(len(old), np.int64)
    purity = []
    for v, entry in enumerate(meta["classes"], 1):
        ids = np.flatnonzero(data["y"][:, 0] == v)
        sound = entry["label"]
        tiles = shrink(data["x"][ids])
        means.append(tiles.mean(0))
        for group in bisect(tiles, seed + v):
            members[ids[group]] = len(sums)
            n = len(group)
            values = tiles[group]
            center = values.sum(0)
            sums.append(center)
            nearest = ((values - center / n) ** 2).sum((1, 2)).argmin()
            examples.append(int(data["ids"][ids[group[nearest]]]))
            freq.append(n)
            variants.append(v)
            labels.append(sound)
            books.append(np.bincount(data["b"][ids[group]], minlength=len(db["books"]) + 1))
        pool = old[ids]
        # Leave the current record out of the label count for its layout.
        confidence = (counts[pool, v - 1] - 1) / np.maximum(1, counts[pool].sum(1) - 1)
        purity.append(float(confidence.mean()))
        if v % 25 == 0:
            print(v, len(sums), round(monotonic() - start, 2), flush=True)
    assert min(freq) >= 12 and sum(freq) == len(j)
    sums = np.asarray(sums, dtype="float32")
    np.savez_compressed(
        folder / "train-bank.npz",
        ix=members,
        old=old,
        sums=sums,
        key=data["key"],
        examples=examples,
    )
    file = folder / "bank.npz"
    np.savez_compressed(
        file,
        avg=(sums / np.array(freq)[:, None, None]).astype("float16"),
        freq=np.asarray(freq),
        cls=labels,
        variants=variants,
        books=np.asarray(books, "int32"),
        counts=counts,
        means=np.asarray(means).astype("float16"),
    )
    stats = dict(
        key=data["key"],
        seed=seed,
        source=meta["source"],
        bank=hash_of(file),
        original=hash_of(root / "modes/bank.npz"),
        modes=len(freq),
        coarse=int((counts.sum(1) > 0).sum()),
        mixed=int(((counts > 0).sum(1) > 1).sum()),
        variant_survival=purity,
    )
    print(
        "coarse",
        stats["coarse"],
        "mixed",
        stats["mixed"],
        "fine",
        len(freq),
        round(monotonic() - start, 1),
        flush=True,
    )
    (folder / "bank-info.json").write_text(json.dumps(stats, indent=1) + "\n")


class Forms:
    def __init__(self, root):
        self.prior = Bank(root / "modes")
        self.catalog = read(root / "jibo/groups.json")
        meta = read(root / "jibo/bank-info.json")
        assert meta["source"] == self.catalog["source"]
        assert meta["original"] == hash_of(root / "modes/bank.npz") and meta["bank"] == hash_of(
            root / "jibo/bank.npz"
        )
        self.entries = self.catalog["classes"]
        self.sound = np.array([0] + [v["label"] for v in self.entries])
        self.chars = [""] + [v["char"] for v in self.entries]
        self.keys = {c: i for i, c in enumerate(self.chars) if c}
        assert len(self.keys) == len(self.entries)
        with np.load(root / "jibo/bank.npz") as z:
            self.fine = z["variants"]
            self.summary = z["means"].astype("float32")
            self.freq = z["freq"]
            self.avg = z["avg"].astype("float32")
            self.counter = z["counts"]
            self.books = z["books"]
        self.leaves = {v: np.flatnonzero(self.fine == v) for v in range(1, len(self.chars))}
        self.loose = {c: np.flatnonzero(self.prior.cls == c) for c in np.unique(self.sound[1:])}

    def item(self, variant):
        return self.entries[int(variant) - 1]

    def candidates(self, kind, v, book=0):
        if kind == "mean":
            return np.array([v - 1]), np.ones(1)
        if kind == "pure":
            ix = self.leaves[v]
            w = self.freq[ix].astype(float)
            if book:
                w = 5.0 * w / w.sum() + self.books[ix, book]
            return ix, w / w.sum()
        where = self.loose[self.sound[v]]
        freq = self.prior.freq[where]
        labels = self.counter[where, v - 1]
        if kind == "prior":
            w = freq
        elif kind == "lookup":
            w = labels
        elif kind == "prefer":
            score = (labels + 0.35) / (1.0 + self.counter[where].sum(1))
            w = labels * score**2.0
        else:
            raise ValueError("unknown layout policy")
        return where, w / w.sum()

    def plates(self, kind):
        return self.avg if kind == "pure" else self.summary if kind == "mean" else self.prior.avg

    def choose(self, kind, v, seeds, book=0, choices=None):
        rows = []
        near = []
        for j, (item, seed) in enumerate(zip(v, seeds, strict=True)):
            loc, prob = self.candidates(kind, item, book)
            if choices is not None and choices[j] is not None:
                k = int(choices[j])
                if k < 0 or k >= len(loc) or not prob[k]:
                    raise ValueError("この字形番号は使えません")
            else:
                g = np.random.default_rng(12769 + int(seed)).gumbel(size=len(loc))
                k = np.argmax(g + np.log(np.maximum(prob, 1.0e-100)))
            near.append(k)
            rows.append(loc[k])
        return np.asarray(rows), np.asarray(near)


def homogeneity(root, forms, data, split):
    def avg(x):
        return round(float(np.mean(x)), 6)

    y = data["y"][:, 0]
    known = forms.catalog["evaluation"][split]["common"]
    allow = np.isin(y, known)
    old = forms.prior
    freq = np.bincount(forms.fine, weights=forms.freq, minlength=len(forms.chars))
    correct = {}
    checks = {}
    old_labels = np.zeros(len(y), np.int32)
    for truth in np.unique(data["sound"]):
        ix = np.flatnonzero(data["sound"] == truth)
        coarse = forms.loose[truth]
        fine = np.flatnonzero(forms.sound[forms.fine] == truth)
        option = np.flatnonzero(forms.sound == truth)
        majority = option[freq[option].argmax()]
        x = shrink(data["x"][ix])

        def search(z, a):
            def basis(v):
                v = v.reshape(len(v), -1)
                return v / (0.09 + np.mean(v**2, 1, keepdims=True) ** 0.5)

            v = basis(z)
            s = basis(a)
            return (2 * (v @ s.T) - (s * s).sum(1)).argmax(1)

        hit = coarse[search(x, old.avg[coarse])]
        old_labels[ix] = hit
        fine_hit = fine[search(x, forms.avg[fine])]
        result = forms.counter[hit].argmax(1) + 1
        result[forms.counter[hit].sum(1) == 0] = majority
        for key, est in [("majority", majority), ("old", result), ("pure", forms.fine[fine_hit])]:
            correct.setdefault(key, np.zeros(len(y), bool))[ix] = y[ix] == est
    for key, ok in correct.items():
        ratios = [avg(ok[y == v]) if np.any(y == v) else None for v in range(1, len(forms.chars))]
        checks[key] = dict(
            overall=avg(ok),
            multiple=avg(ok[allow]),
            balanced=avg([ratios[i - 1] for i in known]),
            per_variant=ratios,
        )
    np.savez_compressed(root / "jibo" / (split + "-match.npz"), coarse=old_labels, **correct)
    print(split, {k: (v["multiple"], v["balanced"]) for k, v in checks.items()})
    return checks


def audit(root):
    forms = Forms(root)
    results = {}
    for split in ("val", "test"):
        d, m = open_set(root, split)
        results[split] = homogeneity(root, forms, d, split)
    (root / "jibo/clusters.json").write_text(json.dumps(results, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--skip-fit", action="store_true")
    p.add_argument("--skip-audit", action="store_true")
    a = p.parse_args()
    if not a.skip_fit:
        project(a.root)
    if not a.skip_audit:
        audit(a.root)
