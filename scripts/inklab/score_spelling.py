"""Paired comparison of generators of spelling choices, with and without labels
from disjoint reference pages. None of the classifiers can see the target ink.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.special import softmax

from jibo_data import read
from spelling_count import (
    Inventory,
    systems,
    within_book,
    pooled,
    prob,
    safe,
    book_average,
    entropy,
    balanced_context,
    assess,
    contrasts,
    counts,
    query,
    summary,
)
from spelling_data import load, RADIUS
from spelling_net import predict, restore
from sources import ROOT, hash_of

NETWORKS = {
    "volume": "spelling-model",
    "mixed": "spelling-mixed",
    "uniform": "spelling-global",
    "repeat": "spelling-second",
}


class Ensemble:
    def __init__(self, root, models):
        self.a = Inventory(root)
        self.models = {}
        self.info = {}
        for key, folder in models.items():
            net, f, _, c = restore(root, root / folder)
            self.models[key] = (net, f)
            self.info[key] = dict(
                folder=folder,
                sha=hash_of(root / folder / "model.safetensors"),
                tokens=len(c["tokens"]),
                trained=c["prior"],
                choice=c["selected"],
                seed=c["seed"],
            )

    def adjust(self, text, control=False):
        a = self.a
        label = a.lookup[text[:, RADIUS]]
        if not (label > 0).all():
            raise ValueError("unexpected kana")
        raw = {}
        for key, (net, f) in self.models.items():
            view = f.arrays(text)
            if control:
                view[:, :, 0] = 0
            raw[key] = predict(net, view, label)
        raw["ensemble"] = np.mean(list(raw.values()), 0)
        return raw


def combine(prior, logits, scale=1.0):
    return softmax(safe(prior) + scale * logits, axis=1)


def temperature(prior, changes, y, books):
    # Validation books contribute equally to controlling likelihood strength.
    def criterion(scale):
        loss = entropy(combine(prior, changes, scale), y)
        return book_average(loss, books)

    temperatures = [0.15, 0.25, 0.4, 0.55, 0.7, 0.85, 1.0, 1.15, 1.3, 1.5, 1.8]
    scale = min(temperatures, key=criterion)
    return dict(scale=scale, loss=criterion(scale))


def limited(a, bank, data, weight, n):
    # Nested support subsets within each book. No validation/test record
    # outside the reserved reference pages enters any spelling counts.
    label = a.label[data["v"]]
    mask = data["reference"]
    b = data["b"]
    used = []
    sizes = {}
    for k in np.unique(b):
        indices = np.flatnonzero(mask & (b == k))
        seq = np.random.default_rng(6_772_440 + int(k)).permutation(indices)[:n]
        used.extend(seq)
        sizes[int(k)] = len(seq)
    if n == 0:
        return pooled(a, bank, label), sizes
    used = np.asarray(used)
    z = b * a.size + label
    key, table = counts(a.local[data["v"][used]], z[used], a.width)
    return prob(query(key, table, z), pooled(a, bank, label), weight), sizes


def panel_curve(a, bank, cfg, d, z, temp):
    allow = d["multi"] & ~d["reference"]
    label = a.label[d["v"]]
    y = a.local[d["v"]]
    out = {}
    for n in [0, 16, 64, 256, 1024, None]:
        p, sizes = limited(a, bank, d, cfg["scale"], n)
        tag = "full" if n is None else str(n)
        q = combine(p, z, temp)
        out[tag] = dict(
            sizes=sizes, unigram=summary(p, y, label, allow), context=summary(q, y, label, allow)
        )
        if n is None:
            x, h = within_book(a, bank, d)
            assert np.allclose(p, prob(h, x, cfg["scale"]))
    return out


def run(root, solo):
    t0 = monotonic()
    folder = root / "spelling"
    cfg = read(folder / "weights.json")
    if hash_of(folder / "counts.npz") != cfg["bank"]:
        raise ValueError("spelling counts have changed")
    with np.load(folder / "counts.npz") as z:
        bank = dict(z)
    network = Ensemble(root, {"volume": NETWORKS["volume"]} if solo else NETWORKS)
    a = network.a
    info = read(folder / "config.json")
    bks = info["books"]
    version = "pilot" if solo else "ensemble"
    for split in ("val", "test"):
        d = load(root, split)
        y = a.local[d["v"]]
        generic, book = systems(a, bank, d, cfg)
        delta = network.adjust(d["text"])
        coarse = network.adjust(d["text"], True)["ensemble"]
        if split == "val":
            calibration = {}
            for condition, p in [("unseen", generic["spelling"]), ("supported", book["book"])]:
                keep = d["multi"] if condition == "unseen" else d["multi"] & ~d["reference"]
                settings = {}
                for k, z in delta.items():
                    settings[k] = temperature(p[keep], z[keep], y[keep], d["b"][keep])
                calibration[condition] = settings
            recipe = dict(
                models=network.info,
                base=cfg,
                calibration=calibration,
                validation=info["splits"]["val"]["hash"],
                training=info["splits"]["train"]["hash"],
            )
            (folder / (version + ".json")).write_text(json.dumps(recipe, indent=1) + "\n")
            print("fixed temperatures", calibration, flush=True)
        record = {
            "config": recipe,
            "curve": panel_curve(
                a, bank, cfg, d, delta["ensemble"], calibration["supported"]["ensemble"]["scale"]
            ),
        }
        bundle = {}
        for condition, start, mode in [
            ("unseen", generic, "spelling"),
            ("supported", book, "book"),
        ]:
            support = condition == "supported"
            p = start[mode]
            cue = "book_neighbor" if support else "neighbor"
            arms = {"constant": p, "counts": start[cue]}
            for key, u in delta.items():
                temp = calibration[condition][key]["scale"]
                arms[key] = combine(p, u, temp)
            # Hold input and weights stationary, blank neighboring character
            # identities, or give the same predictions to other occurrences.
            arms["scripts"] = combine(p, coarse, calibration[condition]["ensemble"]["scale"])
            arms["swap"] = balanced_context(a, arms["ensemble"], d)
            report = assess(a, bks, d, arms, support)
            compare = [
                ("ensemble", k)
                for k in ["constant", "counts", "scripts", "swap", "volume", "uniform"]
                if k in arms
            ]
            report["paired"] = contrasts(a, d, arms, compare, support)
            record[condition] = report
            for k, values in report["scores"].items():
                print(
                    split,
                    condition,
                    k,
                    values["n"],
                    values["bits"],
                    values["top1"],
                    values["macro"],
                    values["book_mean"]["bits"],
                    flush=True,
                )
            for k, mat in arms.items():
                bundle[condition + "_" + k] = mat.astype("float32")
        stem = folder / (version + "-" + split)
        stem.with_suffix(".json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
        )
        np.savez_compressed(stem.with_suffix(".npz"), **bundle)
        print(split, "elapsed", round(monotonic() - t0, 2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--solo", action="store_true")
    run(**vars(p.parse_args()))
