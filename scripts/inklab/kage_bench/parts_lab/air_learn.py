"""Train a small contact model on isolated renders of the original training roots.

Prediction sees two things: the supplied print split by the existing network
and the re-rendered proposed placement. It sees neither character codes nor
the original reference names. Output estimates the frequency of contact over
three KAGE proofs. Disagreement with the drawings is not a typography label.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler
from sources import hash_of

from .air_report import load
from .transfer import check


def sample(path, source=True):
    lines = [json.loads(s) for s in (path / "ink.paper").read_text().splitlines()]
    layout = [
        json.loads(s) for s in (path / "proposals.jsonl").read_text().splitlines()
    ]
    codes = [row["code"] for row in lines]
    check(codes == [row["code"] for row in layout], "misaligned data")
    x = np.array(
        [
            row.get("paper", [np.nan] * 107) + item.get("proposal", [np.nan] * 230)
            for row, item in zip(lines, layout, strict=True)
        ]
    )
    ok = np.isfinite(x).all(1)
    if not source:
        return x, ok, codes
    valid, review = load(path / "source.inspection", codes)
    check(valid.all(), "incomplete original inspection")
    return x, ok, codes, review[:, :, 0]


def scores(y, prediction):
    avg = y.mean(1)
    return {
        "n": len(y),
        "observed": float(avg.mean()),
        "predicted": float(prediction.mean()),
        "auc": [float(roc_auc_score(v, prediction)) for v in y.T],
        "brier": float(np.mean((y - prediction[:, None]) ** 2)),
    }


def train(x, y, trees):
    # One parent carries a total weight of one, including when its three
    # proofs disagree. Positive and negative counts share the same input.
    mean = y.mean(1)
    xx = np.tile(x, (2, 1))
    yy = np.repeat([0, 1], len(y))
    weight = np.r_[1 - mean, mean]
    if trees:
        model = HistGradientBoostingClassifier(
            learning_rate=0.072,
            max_iter=70,
            max_leaf_nodes=8,
            l2_regularization=2.0,
            min_samples_leaf=48,
            random_state=92,
            early_stopping=False,
        )
        model.fit(xx, yy, sample_weight=weight)
        output = []
        for [tree] in model._predictors:
            rows = []
            for node in tree.nodes:
                if node["is_leaf"]:
                    rows.append([0, float(node["value"]), 0, 0])
                else:
                    rows.append(
                        [
                            int(node["feature_idx"]),
                            float(node["num_threshold"]),
                            int(node["left"]),
                            int(node["right"]),
                        ]
                    )
            output.append(rows)
        spec = {"bias": float(model._baseline_prediction[0, 0]), "trees": output}
        return spec, lambda v: model.predict_proba(v)[:, 1]
    scaler = StandardScaler().fit(x)
    params = (
        {"alpha": 28.0}
        if "alpha" in LogisticRegression().get_params()
        else {"C": 1 / 28}
    )
    model = LogisticRegression(max_iter=500, **params)
    model.fit(scaler.transform(xx), yy, sample_weight=weight)
    w = model.coef_[0] / scaler.scale_
    spec = {"bias": float(model.intercept_[0] - scaler.mean_ @ w), "linear": w.tolist()}
    return spec, lambda v: model.predict_proba(scaler.transform(v))[:, 1]


def predict(spec, x):
    y = np.full(len(x), spec["bias"])
    if "linear" in spec:
        y += x @ spec["linear"]
    for tree in spec.get("trees", []):
        for i, row in enumerate(x):
            idx = 0
            while True:
                j, t, l, r = tree[idx]
                if not l:
                    y[i] += t
                    break
                idx = l if row[j] <= t else r
    return expit(y)


def fit(directory):
    x, ok, codes, y = sample(directory / "learn")
    a, valid, letters, b = sample(directory / "val")
    check(set(letters).isdisjoint(codes), "shared validation glyph")
    metrics = {"fit": int(ok.sum()), "validation": int(valid.sum()), "models": {}}
    for mode, sl in [
        ("source", slice(0, 107)),
        ("pair", slice(107, None)),
        ("both", slice(None)),
    ]:
        for trees in (False, True):
            key = mode + ("-trees" if trees else "-linear")
            spec, fn = train(x[ok, sl], y[ok], trees)
            result = fn(a[valid, sl])
            np.testing.assert_allclose(
                result, predict(spec, a[valid, sl]), rtol=2e-8, atol=1e-9
            )
            metrics["models"][key] = scores(b[valid], result)
            print(
                key,
                {k: np.round(v, 4).tolist() for k, v in metrics["models"][key].items()},
                flush=True,
            )
            (directory / (key + ".json")).write_text(
                json.dumps(spec, separators=(",", ":"), allow_nan=False) + "\n"
            )
    metrics["hashes"] = {
        k + "/" + s: hash_of(directory / k / s)
        for k in ("learn", "val")
        for s in ("ink.paper", "source.inspection", "proposals.jsonl")
    }
    (directory / "training.json").write_text(json.dumps(metrics, indent=1) + "\n")


def verify(directory, compiled):
    """Check the entire common holdout, including threshold decisions in Rust."""
    name = "both-linear.json"
    check(
        (directory / name).read_bytes() == compiled.read_bytes(),
        "different deployed model",
    )
    model = json.loads(compiled.read_bytes())
    report = {
        "model": hash_of(compiled),
        "target": "Frequency of 192px contact in three isolated proofs (Mincho, finished, Gothic). A single shared probability per parent. Original KAGE may contain unintended contacts.",
        "features": ["split print (107)", "proposed parts (230)"],
        "sets": {},
    }
    seen = set()
    for group in ("learn", "val", "test", "extra"):
        folder = directory / group
        x, ok, codes, y = sample(folder)
        check(
            len(set(codes)) == len(codes) and seen.isdisjoint(codes),
            "shared root in " + group,
        )
        seen.update(codes)
        item = {"roots": len(codes), "features": int(ok.sum())}
        report["sets"][group] = item
        if group in {"learn", "val"}:
            continue
        p = folder / "adaptive.jsonl"
        outcomes = [json.loads(s) for s in p.read_text().splitlines()]
        check([row["omit"] for row in outcomes] == codes, "misaligned Rust programs")
        values = np.array(
            [
                row.get("contact") if row.get("contact") is not None else np.nan
                for row in outcomes
            ]
        )
        check(np.array_equal(ok, np.isfinite(values)), "asymmetric omissions")
        pred = predict(model, x[ok])
        np.testing.assert_allclose(values[ok], pred, rtol=1e-10, atol=1e-11)
        check(np.array_equal(values[ok] >= 0.5, pred >= 0.5), "threshold disagreement")
        item.update(scores(y[ok], pred))
        item.update(
            {
                "looser": int((pred >= 0.5).sum()),
                "maxRustError": float(np.abs(values[ok] - pred).max()),
                "hashes": {
                    s: hash_of(folder / s)
                    for s in (
                        "ink.paper",
                        "proposals.jsonl",
                        "source.inspection",
                        "adaptive.jsonl",
                    )
                },
            }
        )
        print(
            group,
            item["n"],
            np.round(item["auc"], 3),
            item["brier"],
            item["maxRustError"],
        )
    (directory / "contact-check.json").write_text(
        json.dumps(report, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify", type=Path, metavar="MODEL")
    args = parser.parse_args()
    if args.verify:
        verify(args.directory, args.verify)
    else:
        fit(args.directory)
