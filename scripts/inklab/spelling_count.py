"""Explicit contextual baselines for allograph choice in annotated lines.
The language input consists of transcripts. It never contains a variant
label on either side of the target, or ink, or the target book index.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.special import softmax

from jibo_data import read
from sources import ROOT, hash_of
from spelling_data import load, RADIUS

PAD = 0
N_CP = 0x110000


class Inventory:
    def __init__(self, root):
        self.forms = read(root / "jibo/groups.json")["classes"]
        self.codes = np.array([0] + [ord(a["char"]) for a in self.forms])
        self.sounds = np.array([0] + [ord(a["sound"]) for a in self.forms])
        unique, id = np.unique(self.sounds, return_inverse=True)
        self.lookup = np.zeros(N_CP, np.int64)
        self.lookup[unique] = np.arange(len(unique))
        self.label = id
        self.size = len(unique)
        self.tags = unique
        self.choices = np.zeros((self.size, max(np.bincount(id))), np.int64)
        for j in range(1, len(unique)):
            v = np.flatnonzero(id == j)
            self.choices[j, : len(v)] = v
        self.mask = self.choices > 0
        self.local = np.zeros(len(id), np.int64)
        self.local[self.choices[self.mask]] = np.where(self.mask)[1]
        self.width = self.choices.shape[1]
        self.modern = {chr(s): j for j, s in enumerate(unique) if s}

    def encode(self, data):
        v = data["v"]
        x = data["text"]
        label = self.lookup[x[:, RADIUS]]
        valid = self.mask[label]
        assert np.array_equal(label, self.label[v])
        assert np.array_equal(valid.sum(1) > 1, data["multi"])
        return dict(label=label, y=self.local[v], valid=valid, v=v)


def script(x):
    out = np.full(x.shape, 6, dtype=np.int64)
    out[(x >= 0x3400) & (x <= 0x9FFF)] = 3
    out[(x >= 0x20000) & (x <= 0x323AF)] = 3
    out[(x >= 0x3041) & (x <= 0x3096)] = 1
    out[(x >= 0x30A1) & (x <= 0x30FA)] = 2
    out[(x >= 0x3000) & (x <= 0x303F)] = 4
    out[x == 1] = 5
    out[x == 0] = 0
    return out


def predictors(x):
    a = x[:, RADIUS - 1].astype(np.int64)
    b = x[:, RADIUS + 1].astype(np.int64)
    c, d = script(a), script(b)
    return dict(
        edge=2 * (a == 0) + (b == 0),
        left_kind=c,
        right_kind=d,
        kind=10 * c + d,
        left=a,
        right=b,
        pair=a * N_CP + b,
        near_left=a * N_CP + x[:, RADIUS - 2],
        near_right=b * N_CP + x[:, RADIUS + 2],
    )


def counts(y, z, m):
    keys, idx = np.unique(z, return_inverse=True)
    table = np.zeros((len(keys), m), np.int32)
    np.add.at(table, (idx, y), 1)
    return keys, table


def query(keys, table, z):
    ix = np.minimum(np.searchsorted(keys, z), len(keys) - 1)
    return table[ix] * (keys[ix] == z)[:, None]


def create(root):
    data = load(root, "train")
    a = Inventory(root)
    pack = a.encode(data)
    label = pack["label"]
    y = pack["y"]
    hist = np.zeros((a.size, a.width), np.int32)
    np.add.at(hist, (label, y), 1)
    bank = {"hist": hist, "choices": a.choices}
    for key, k in predictors(data["text"]).items():
        h, v = counts(y, k * a.size + label, a.width)
        bank[key] = h
        bank[key + "_hist"] = v
    dest = root / "spelling/counts.npz"
    np.savez_compressed(dest, **bank)
    print(
        "context histograms",
        len(y),
        sum(len(t) for t in bank.values()) // 2,
        hash_of(dest),
        flush=True,
    )
    return bank


def prob(histogram, prior, weight):
    total = histogram + weight * prior
    return total / total.sum(-1, keepdims=True).clip(1.0e-30)


def safe(x):
    return np.log(np.maximum(x, 1.0e-12))


def entropy(p, y):
    return -safe(p[np.arange(len(y)), y]) / np.log(2.0)


def summary(predicted, truth, labels, mask=None):
    take = slice(None) if mask is None else mask
    p = predicted[take]
    y = truth[take]
    s = labels[take]
    ok = p.argmax(1) == y
    loss = entropy(p, y)
    brier = np.square(p).sum(1) + 1 - 2 * p[np.arange(len(y)), y]
    index = s * p.shape[1] + y
    freq = np.bincount(index)
    return dict(
        n=len(y),
        bits=round(float(loss.mean()), 7),
        top1=round(float(ok.mean()), 7),
        macro=round(float(np.mean(np.bincount(index, weights=ok)[freq > 0] / freq[freq > 0])), 7),
        brier=round(float(brier.mean()), 7),
    )


def pooled(a, bank, labels):
    # Add a half-observation only to attested spellings of each sound.
    return prob(bank["hist"][labels], a.mask[labels], 0.5)


def conditioned(a, bank, text, weights):
    label = a.lookup[text[:, RADIUS]]
    main = pooled(a, bank, label)
    scores = {"spelling": main}
    for k, key in predictors(text).items():
        hist = query(bank[k], bank[k + "_hist"], key * a.size + label)
        # Back off rare bi/trigrams to the unconditional distribution.
        scores[k] = prob(hist, main, weights[k])
    return scores


def choose_strengths(a, bank, val):
    encoded = a.encode(val)
    ix = val["multi"]
    y = encoded["y"][ix]
    label = encoded["label"][ix]
    main = pooled(a, bank, label)
    weights = {}
    for k, key in predictors(val["text"][ix]).items():
        hist = query(bank[k], bank[k + "_hist"], key * a.size + label)
        curve = {}
        for scale in [1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0, 3000.0, 1.0e8]:
            pred = prob(hist, main, scale)
            loss = entropy(pred, y)
            group = val["b"][ix]
            curve[scale] = np.mean([loss[group == b].mean() for b in np.unique(group)])
        weights[k] = min(curve, key=curve.get)
    return weights


def combination(cases):
    # Geometric pooling avoids letting a single overconfident rare
    # context completely override the unigram prior.
    def stack(keys):
        return softmax(np.mean([safe(cases[k]) for k in keys], 0), axis=1)

    out = cases.copy()
    out["neighbor"] = stack(("left", "right", "kind", "pair", "near_left", "near_right"))
    out["position"] = stack(("left_kind", "right_kind", "edge", "kind"))
    return out


def book_average(x, b):
    return float(np.mean([x[b == k].mean() for k in np.unique(b)]))


def within_book(a, bank, data):
    y = a.encode(data)
    label = y["label"]
    p = pooled(a, bank, label)
    v = data["reference"]
    key = data["b"] * a.size + label
    keys, table = counts(y["y"][v], key[v], a.width)
    hist = query(keys, table, key)
    return p, hist


def choose_book(a, bank, data, global_conditions):
    p, hist = within_book(a, bank, data)
    mask = data["multi"] & ~data["reference"]
    truth = a.local[data["v"]][mask]
    b = data["b"][mask]
    results = {}
    for weight in [0.75, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0, 128.0, 256.0, 1.0e7]:
        loc = prob(hist[mask], p[mask], weight)
        results[weight] = book_average(entropy(loc, truth), b)
    scale = min(results, key=results.get)
    local = prob(hist, p, scale)
    temp = {}
    for exponent in [0.0, 0.25, 0.5, 0.75, 1.0, 1.25]:
        g = global_conditions["neighbor"][mask]
        adjusted = shift(local[mask], p[mask], g, exponent)
        temp[exponent] = book_average(entropy(adjusted, truth), b)
    return scale, min(temp, key=temp.get)


def shift(local, global_p, context, degree=1.0):
    return softmax(safe(local) + degree * (safe(context) - safe(global_p)), axis=1)


def balanced_context(a, preds, data):
    # Matched negative control. Retain the exact book and reading
    # distribution, randomly permute prediction rows in that stratum.
    rng = np.random.default_rng(119735)
    groups = data["b"] * a.size + a.label[data["v"]]
    rx = np.arange(len(groups))
    mask = data["reference"]
    for k in np.unique(groups):
        for allow in [mask, ~mask]:
            i = np.flatnonzero((groups == k) & allow)
            rx[i] = rng.permutation(i)
    assert np.array_equal(groups, groups[rx]) and np.array_equal(mask, mask[rx])
    return preds[rx]


def compare(pred, other, y, b, pg):
    delta = entropy(pred, y) - entropy(other, y)
    success = (pred.argmax(1) == y).astype(float) - (other.argmax(1) == y)
    # Each bootstrap unit is a page. Stratify by book, preserving its
    # observed page count. These intervals do not extrapolate to new books.
    rng = np.random.default_rng(63729)
    rep = 5000
    values = []
    sizes = []
    changes = []
    for k in np.unique(b):
        i = b == k
        _, inv = np.unique(pg[i], return_inverse=True)
        total = np.bincount(inv)
        sample = rng.integers(len(total), size=(rep, len(total)))
        sizes.append(total[sample].sum(1))
        values.append(np.bincount(inv, weights=delta[i])[sample].sum(1))
        changes.append(np.bincount(inv, weights=success[i])[sample].sum(1))

    def interval(x, d):
        totals = np.sum(x, 0) / np.sum(sizes, 0)
        return dict(
            delta=round(float(np.mean(d)), 7),
            lo=round(float(np.quantile(totals, 0.025)), 7),
            hi=round(float(np.quantile(totals, 0.975)), 7),
        )

    return dict(
        bits=interval(values, delta),
        top1=interval(changes, success),
        pages=len(set(pg)),
        books=len(values),
    )


def assess(a, bk, ref, methods, supported=False):
    p = a.encode(ref)
    y, label = p["y"], p["label"]
    b = ref["b"]
    pg = ref["page"]
    allow = ref["multi"].copy()
    if supported:
        allow &= ~ref["reference"]
    bks = np.unique(b[allow])
    table = {}
    for k, probabilities in methods.items():
        assert np.isfinite(probabilities).all() and np.allclose(probabilities.sum(1), 1.0)
        assert np.max(probabilities[~p["valid"]]) < 0.00001
        scores = summary(probabilities, y, label, allow)
        scores["books"] = {
            bk[j - 1]: summary(probabilities, y, label, allow & (b == j)) for j in bks
        }
        scores["book_mean"] = {
            m: round(float(np.mean([t[m] for t in scores["books"].values()])), 7)
            for m in ["bits", "top1", "macro", "brier"]
        }
        scores["by_sound"] = {
            chr(a.tags[j]): summary(probabilities, y, label, allow & (label == j))
            for j in np.unique(label[allow])
        }
        table[k] = scores
    return dict(scores=table, n=int(allow.sum()), books=len(bks), pages=len(set(pg[allow])))


def contrasts(a, data, methods, comparisons, supported):
    allow = data["multi"].copy()
    if supported:
        allow &= ~data["reference"]
    idx = np.flatnonzero(allow)
    result = {}
    y = a.local[data["v"]]
    for k, b in comparisons:
        result[k + "-" + b] = compare(
            methods[k][idx], methods[b][idx], y[idx], data["b"][idx], data["page"][idx]
        )
    return result


def setup(root, reuse):
    a = Inventory(root)
    if reuse and (root / "spelling/counts.npz").exists():
        with np.load(root / "spelling/counts.npz") as z:
            bank = dict(z)
    else:
        bank = create(root)
    assert np.array_equal(a.choices, bank["choices"])
    val = load(root, "val")
    weights = choose_strengths(a, bank, val)
    z = combination(conditioned(a, bank, val["text"], weights))
    scale, degree = choose_book(a, bank, val, z)
    return (
        a,
        bank,
        dict(
            weights=weights, scale=scale, degree=degree, bank=hash_of(root / "spelling/counts.npz")
        ),
    )


def systems(a, bank, d, c):
    context = combination(conditioned(a, bank, d["text"], c["weights"]))
    p, hist = within_book(a, bank, d)
    h = prob(hist, p, c["scale"])
    # Shuffling is diagnostic and never enters deployed predictions.
    context["shuffle"] = balanced_context(a, context["neighbor"], d)
    out = {k: context[k] for k in ["spelling", "neighbor"]}
    out["book"] = h
    out["book_neighbor"] = shift(h, p, context["neighbor"], c["degree"])
    out["book_shuffle"] = balanced_context(a, out["book_neighbor"], d)
    return context, out


def fit(root, reuse):
    a, bank, cfg = setup(root, reuse)
    print("settings", cfg, flush=True)
    write = root / "spelling"
    (write / "weights.json").write_text(json.dumps(cfg, indent=1) + "\n")
    bk = read(write / "config.json")["books"]
    for name in ("val", "test"):
        data = load(root, name)
        block, assist = systems(a, bank, data, cfg)
        report = {}
        for pool, methods, tests in [
            (
                "no_support",
                block,
                [
                    ("neighbor", "spelling"),
                    ("neighbor", "shuffle"),
                    ("position", "spelling"),
                    ("edge", "spelling"),
                    ("left", "spelling"),
                    ("right", "spelling"),
                ],
            ),
            (
                "supported",
                assist,
                [
                    ("book", "spelling"),
                    ("book_neighbor", "book"),
                    ("book_neighbor", "book_shuffle"),
                ],
            ),
        ]:
            r = assess(a, bk, data, methods, pool == "supported")
            r["paired"] = contrasts(a, data, methods, tests, pool == "supported")
            report[pool] = r
            for method, t in r["scores"].items():
                print(
                    name,
                    pool,
                    method,
                    t["bits"],
                    t["top1"],
                    t["macro"],
                    t["book_mean"]["bits"],
                    flush=True,
                )
        (write / (name + "-counts.json")).write_text(
            json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
        )
        np.savez_compressed(write / (name + "-predictions.npz"), **(block | assist))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reuse", action="store_true")
    fit(**vars(p.parse_args()))
