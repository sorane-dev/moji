"""Score the choice of script before looking at an image of the requested block."""

import argparse
import json
from pathlib import Path
import numpy as np

from metrics import interval
from sorts import Fount, bodycode
from sorts_data import ROOT, data


def aggregate(keys, x):
    _, idx = np.unique(keys, return_inverse=True)
    by = np.bincount(idx.ravel(), weights=x) / np.bincount(idx.ravel())
    return dict(
        n=len(x), blocks=float(np.mean(x)), types=len(by), mean=float(by.mean()), ci95=interval(by)
    )


def trial(root, split, book):
    rows = []
    for n in (2, 3):
        _, y, ix, h = data(root, n, split, True)
        for label, i, k in zip(y, ix, bodycode(h, n)):
            text, jibo = book.decode(label)
            rows.append((text, label, int(k + n - 2)))
    methods = {}
    votes = {}
    for mode in ("plain", "role", "length", "context"):
        events = []
        words = []
        for text, y, extent in rows:
            probs = book.choices(text, mode)
            hits = []
            for v, p in zip(y, probs):
                ok = v == max(p, key=p.get)
                if len(p) > 1:
                    events.append(
                        (
                            text,
                            float(ok),
                            -np.log2(p[v]),
                            sum((q - float(k == v)) ** 2 for k, q in p.items()),
                        )
                    )
                hits.append(ok)
            words.append((text, float(all(hits))))
        s, v, c, g = zip(*events)
        m, t = zip(*words)
        methods[mode] = dict(
            ambiguity_accuracy=aggregate(s, v),
            log_loss_bits=aggregate(s, c),
            brier=aggregate(s, g),
            exact=aggregate(m, t),
        )
        if mode != "plain":
            methods[mode]["paired_vs_plain"] = aggregate(s, np.asarray(v) - votes["plain"])
        votes[mode] = np.array(v)
    height = {}
    for mode in ("square", "prior", "oracle_jibo", "auto"):
        results = []
        for word, y, body in rows:
            n = len(y)
            if mode == "square":
                p = {n: 1.0}
            elif mode == "prior":
                counts = book.height
                values = np.array([counts[n, 0, 0, k] for k in (1, 2, 3)])
                p = {n - 1 + k: float(v) / values.sum() for k, v in enumerate(values)}
            elif mode == "oracle_jibo":
                p = book.lengths(y)
            else:
                p = book.variants(word)[0]["body"]
            results.append(
                (
                    word,
                    float(body == max(p, key=p.get)),
                    sum((p.get(k, 0.0) - float(body == k)) ** 2 for k in range(n - 1, n + 2)),
                )
            )
        tx, ok, bs = zip(*results)
        height[mode] = dict(extent_accuracy=aggregate(tx, ok), brier=aggregate(tx, bs))
    return dict(jibo=methods, extent=height)


def run(root):
    folder = root / "sorts"
    folder.mkdir(exist_ok=True)
    if not (folder / "bank.npz").exists():
        from sorts import prepare

        prepare(root, folder)
    b = Fount(folder)
    result = {}
    for split in ["val", "test"]:
        result[split] = trial(root, split, b)
        for k, r in result[split]["jibo"].items():
            print(
                split,
                k,
                *(round(r[m]["mean"], 4) for m in ["ambiguity_accuracy", "log_loss_bits", "exact"]),
            )
        for k, r in result[split]["extent"].items():
            print(split, k, *(round(r[m]["mean"], 4) for m in ["extent_accuracy", "brier"]))
    (folder / "choices.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
