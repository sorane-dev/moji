"""Predict multi-preset acceptance from paired reference/CFF observations.

The positive class means an improvement in both Mincho scores at the legacy
4-bit resolution, with no new topology, connectivity or naturalness defects
in any of the three presets. This surrogate measures screening efficiency,
not whether a designer approves the new stroke. Every shortlisted proposal
still undergoes the full set of hard tests.
"""

import argparse
from pathlib import Path

import numpy as np
from catalogue_quality import FACES
from comparison import read
from metrics import save_json
from prepare import digest
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, precision_recall_curve
from weight_features import GROUP, load
from weight_peers import PHASES, blocks, settings
from weight_trials import records

SEED = 130839
PARAMS = {
    "max_iter": 140,
    "max_leaf_nodes": 12,
    "min_samples_leaf": 54,
    "l2_regularization": 3.0,
    "learning_rate": 0.065,
    "early_stopping": False,
    "random_state": SEED,
}
VIEWS = ("raw128", "raw256", "paired", "learned")


def benefit(r):
    d = r["change"]
    return (
        all(d[k]["safe"] for k in FACES)
        and min(d[k]["iou"] for k in ("legacy", "mincho")) > 0
    )


def answers(x, items):
    observations = list(items)
    if [(a["id"], a["pen"]) for a in observations] != list(
        zip(x["ids"], x["index"], strict=True)
    ):
        raise ValueError("unpaired width outcomes")
    return np.asarray([benefit(r) for r in observations], bool) & x["ok"]


def ranking(model, data):
    x = data["x"]
    a, b = x[:, 0], x[:, x.shape[1] // 2]
    return {
        "raw128": a,
        "raw256": b,
        "paired": 0.5 * (a + b),
        "learned": model.predict_proba(x)[:, 1],
    }


def calibrate(y, z):
    if len(y) != len(z) or not np.any(y) or np.all(y) or not np.isfinite(z).all():
        raise ValueError("incomplete calibration data")
    p, r, t = precision_recall_curve(y, z)
    # F0.5 trades recall for a higher precision shortlist.
    rate = 1.25 * p * r / np.maximum(0.25 * p + r, 1.0e-12)
    return float(t[np.argmax(rate[:-1])])


def result(y, z, groups, threshold):
    mask = z >= threshold
    n = len(y)
    ok = int((mask & y).sum())
    _, idx = np.unique(groups[np.argsort(-z, kind="stable")], return_index=True)
    best = np.argsort(-z, kind="stable")[idx]
    active = np.unique(groups[y])
    return {
        "n": n,
        "positive": int(y.sum()),
        "offered": int(mask.sum()),
        "useful": ok,
        "precision": ok / max(1, int(mask.sum())),
        "recall": ok / max(1, int(y.sum())),
        "ap": float(average_precision_score(y, z)),
        "eligible_glyphs": len(active),
        "top1_accepted": int(y[best].sum()),
        "top1_rate": float(y[best].sum() / max(1, len(active))),
    }


def spec(root):
    return {
        "peers": settings(root),
        "parameters": PARAMS,
        "views": list(VIEWS),
        "inputs": [
            digest(root / GROUP / f"features/{part}/data.json")
            for part in ("peer", "gj")
        ],
    }


def train(root):
    peer = load(root, "peer")
    y = answers(peer, (r for batch in blocks(root) for r in batch))
    masks = {k: peer["subset"] == k for k in PHASES}
    if not np.all(sum(masks.values()) == 1) or len(set(peer["ids"])) != sum(
        len(set(peer["ids"][m])) for m in masks.values()
    ):
        raise ValueError("programs crossed the calibration boundary")
    train = masks["fit"] & peer["ok"]
    model = HistGradientBoostingClassifier(**PARAMS).fit(peer["x"][train], y[train])
    scores = ranking(model, peer)
    by = {}
    cut = {}
    for name, v in scores.items():
        c = masks["cal"]
        cut[name] = calibrate(y[c], v[c])
        by[name] = {}
        for part, mask in masks.items():
            by[name][part] = result(y[mask], v[mask], peer["ids"][mask], cut[name])
    policy = max(VIEWS, key=lambda name: by[name]["cal"]["ap"])
    for name in VIEWS:
        print(name, cut[name], by[name]["test"], flush=True)
    # Commit to the score and threshold before looking up GJ catalogue results.
    current = load(root, "gj")
    pred = ranking(model, current)
    out = root / GROUP
    np.savez(
        out / "inference.npz",
        ids=current["ids"],
        index=current["index"],
        **{k: pred[k] for k in VIEWS},
    )
    plan = {
        "config": spec(root),
        "winner": policy,
        "cuts": cut,
        "scores": by,
        "counts": {k: len(set(peer["ids"][m])) for k, m in masks.items()},
        "inference": digest(out / "inference.npz"),
    }
    save_json(out / "rank.json", plan)
    indexed = {(r["id"], r["pen"]): r for r in records(root)}
    actual = answers(
        current,
        (indexed[k] for k in zip(current["ids"], current["index"], strict=True)),
    )
    tests = {
        name: result(actual, v, current["ids"], cut[name]) for name, v in pred.items()
    }
    save_json(
        out / "rank-gj.json", {"plan": digest(out / "rank.json"), "scores": tests}
    )
    print("selected", policy, tests[policy], flush=True)


def decisions(root):
    folder = root / GROUP
    doc = read(folder / "rank.json")
    key = doc["winner"]
    file = folder / "inference.npz"
    if (
        doc["config"] != spec(root)
        or doc["inference"] != digest(file)
        or key != max(VIEWS, key=lambda name: doc["scores"][name]["cal"]["ap"])
    ):
        raise ValueError("changed width model")
    with np.load(file, allow_pickle=False) as z:
        scores = {
            (str(i), int(k)): float(v)
            for i, k, v in zip(z["ids"], z["index"], z[key], strict=True)
        }
    return scores, doc["cuts"][key]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    train(p.parse_args().root)
