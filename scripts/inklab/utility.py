"""Independent utility check. Do generated examples help read real books?

The feature network was trained on 412 other characters. A 196-way head
or class prototypes are fit with just twelve instances per new label and
up to eight additional images per label. Neither the specialized reader nor
the generator is used to classify the actual book pages in this experiment.
"""

import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.linalg import solve

from archive import ROOT, dataset
from fewshot import support_pool
from metrics import interval
from recognize import make_reader, recognize


def augment(ink, seed):
    rng = np.random.default_rng(seed)
    out = []
    for v in ink:
        t = cv2.getRotationMatrix2D((31.5, 31.5), rng.uniform(-8, 8), rng.uniform(0.91, 1.07))
        t[0, 1] += rng.uniform(-0.08, 0.08)
        t[:, 2] += rng.uniform(-2, 2, 2)
        pix = cv2.warpAffine(v, t, (64, 64))
        out.append(np.rint(pix * rng.uniform(0.83, 1.12)).clip(0, 255).astype(np.uint8))
    return np.stack(out)


def unit(h):
    return h / np.maximum(1.0e-6, np.linalg.norm(h, axis=-1, keepdims=True))


def rank(train, query, labels, method):
    n, t, d = train.shape
    if method == "average":
        score = query @ unit(train.mean(1)).T
    elif method == "ridge":
        x = train.reshape(-1, d)
        cov = x.T @ x
        # Same regularization per image; one feature vector has unit length.
        cov.flat[:: d + 1] += 0.8 * t / 12.0
        filt = solve(cov, train.sum(1).T, assume_a="pos")
        score = query @ filt
    elif method == "nearest":
        x = train.reshape(-1, d)
        score = np.vstack(
            [(query[j : j + 192] @ x.T).reshape(-1, n, t).max(2) for j in range(0, len(query), 192)]
        )
    else:
        raise ValueError(method)
    return score.argmax(1) == labels


def summarize(correct, y, mask, count):
    n = np.bincount(y[mask], minlength=count)
    good = np.bincount(y[mask & correct], minlength=count)
    return good[n > 0] / n[n > 0]


def run(a):
    root = a.root
    folder = root / "holdout-test"
    with np.load(folder / "audit.npz") as data:
        used = data["real_idx"].ravel()
        codes = data["codes"]
    ids, x, _, train, base_ids = support_pool(root, True)
    assert np.array_equal(ids, codes)
    query = dataset(root, classes=codes.tolist(), split="test")
    n = len(codes)
    y = query["y"][:, 0] - 1
    assert np.array_equal(y[used], np.repeat(np.arange(n), 8))
    assert not set(train["b"]) & set(query["b"])
    outside = ~np.isin(np.arange(len(y)), used)
    masks = {"all": np.ones(len(y), bool), "additional": outside}
    reader, meta = make_reader(root / "kuzu-reader", a.device)
    assert not set(codes) & set(meta["classes"])
    print(
        n,
        "characters",
        len(y),
        "real queries",
        outside.sum(),
        "outside the generation benchmark",
        flush=True,
    )
    rng = np.random.default_rng(77181)
    pool = np.full((n, 8), -1)
    for i, row in enumerate(base_ids):
        rest = np.setdiff1d(np.flatnonzero(train["y"][:, 0] == i + 1), row)
        pool[i] = rng.choice(rest, 8, replace=False)
    assert not np.isin(pool, base_ids).any()
    images = dict(
        base=x.reshape(-1, 64, 64),
        repeat=x[:, :8].reshape(-1, 64, 64),
        real=train["x"][pool.ravel()],
    )
    images["jitter"] = augment(images["repeat"], 881177)
    for k in ("single", "adherence", "near_dc", "projected", "central"):
        with np.load(folder / (k + ".npz")) as data:
            images[k] = data["ink"]
    cv2.setNumThreads(1)
    from skimage.feature import hog

    summary = dict(
        classes=n,
        source=query["key"],
        test_books=[query["books"][k - 1] for k in np.unique(query["b"])],
        support=12,
        extra=8,
        read_optimization="fixed",
        prior="412 labels or HOG",
    )
    all_pred = {
        "labels": y,
        "outside": outside,
        "codes": codes,
        "book": query["b"],
        "real_extra": pool,
    }
    for feature in ("reader", "hog"):
        if feature == "reader":

            def vectors(im):
                return recognize(reader, im)[1]
        else:

            def vectors(im):
                return np.stack(
                    [
                        hog(
                            v.astype("float32"),
                            orientations=9,
                            pixels_per_cell=(8, 8),
                            cells_per_block=(2, 2),
                        )
                        for v in im
                    ]
                )

        raw = vectors(images["base"])
        center = raw.mean(0)

        def prep(v):
            return unit(v - center)

        base = prep(raw).reshape(n, 12, -1)
        test = prep(vectors(query["x"]))
        report = {}
        for k, ink in images.items():
            if k == "base":
                v = base
            else:
                v = prep(vectors(ink)).reshape(n, 8, -1)
            rate = {}
            methods = (
                ("average", "ridge", "nearest") if feature == "reader" else ("average", "ridge")
            )
            for method in methods:
                group = base if k == "base" else np.concatenate([base, v], 1)
                correct = rank(group, test, y, method)
                stat = {}
                for label, mask in masks.items():
                    per = summarize(correct, y, mask, n)
                    ref = (
                        per
                        if k == "base"
                        else summarize(all_pred[feature + "_" + method + "_base"], y, mask, n)
                    )
                    stat[label] = dict(
                        n=int(mask.sum()),
                        classes=len(per),
                        macro=float(per.mean()),
                        micro=float(correct[mask].mean()),
                        gain=float((per - ref).mean()),
                        ci95=interval(per - ref),
                    )
                all_pred[feature + "_" + method + "_" + k] = correct
                rate[method] = stat
            report[k] = rate
            print(feature, k, [round(rate[t]["all"]["macro"], 5) for t in methods], flush=True)
        summary[feature] = report
    (folder / "utility.json").write_text(json.dumps(summary, indent=1) + "\n")
    np.savez_compressed(folder / "utility.npz", **all_pred)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--device", default="cpu")
    run(parser.parse_args())
