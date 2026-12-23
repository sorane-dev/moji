"""Estimate a request's value from calibrated local uncertainty, without truth.

An extra observation can resolve a tiny counter or an isolated mark even
when all proposed renderings have nearly identical continuous ink overlap.
Fit a separate risk estimate on glyphs outside all pointwise training.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import BUDGETS, ranking, tiny
from comparison import read
from confidence_net import BATCH, POINTS, SEEDS, contract, load, patches, predict
from critical import RING, sensitive, windows
from grid_sensors import Grid
from metrics import save_json
from prepare import digest, split
from qa_data import candidates
from quality import metrics
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from voting import LEVELS, binarize

COVERAGE = ("prior", "calibrated", "average", "regression", "classifier")
POLICIES = ("tail", "expected", "likelihood", "combined", "budget")
IMPORTANCE = 8.0


def stamp(root):
    return {
        **contract(root),
        "models": [digest(root / f"confidence/prob-{s}.npz") for s in SEEDS],
        "importance": IMPORTANCE,
        "policies": list(POLICIES),
        "budgets": list(BUDGETS),
    }


def evaluate(logits, target):
    items = [metrics(a, b) for a, b in zip(target, binarize(logits), strict=True)]
    return np.array([[r["changed"], r["lost"]] for r in items], dtype=int)


class Advisor:
    def __init__(self, root):
        self.grid = Grid(root)
        self.nets = [load(root, s) for s in SEEDS]
        self.root = root

    def options(self, raw, tiles, s, choices=COVERAGE):
        out = {k: [] for k in (*choices, "spread")}
        for j in range(0, len(raw), BATCH):
            sl = slice(j, j + BATCH)
            p, idx, x = patches(
                self.root, self.grid, raw[sl], [t[sl] for t in tiles[s]], s
            )
            features = torch.from_numpy(x)
            votes = np.stack([predict(net, features) for net in self.nets], axis=2)
            prior = p[idx]
            mean = votes.mean((1, 2))
            values = {
                "prior": prior,
                "calibrated": mean,
                "average": 0.5 * (prior + mean),
                "classifier": votes[:, 0].mean(1),
                "regression": votes[:, 1].mean(1),
            }
            for k in choices:
                rawlog = p.copy()
                rawlog[idx] = values[k]
                out[k].append(rawlog)
            spread = np.zeros_like(p)
            spread[idx] = votes.std((1, 2)) + 0.2 * np.abs(prior - mean)
            out["spread"].append(spread)
        return {k: np.concatenate(v) for k, v in out.items()}

    def maps(self, raw, tiles, methods):
        result = {}
        for s in LEVELS:
            k = methods[str(s)]
            estimates = self.options(raw, tiles, s, (k,))
            result[s] = (estimates[k], estimates["spread"])
        return result


def risk_features(level, spread, s, levels=LEVELS):
    """Pool probability, model disagreement and risks to small components."""
    n = len(level)
    if (
        not n
        or level.shape != (n, s, s)
        or spread.shape != level.shape
        or s not in levels
        or not np.isfinite(level).all()
        or not np.isfinite(spread).all()
        or (spread < 0).any()
    ):
        raise ValueError("invalid posterior")
    if n > BATCH:
        return np.vstack(
            [
                risk_features(level[j : j + BATCH], spread[j : j + BATCH], s, levels)
                for j in range(0, n, BATCH)
            ]
        )
    image = binarize(level)
    idx = np.nonzero((np.abs(level) < 13) | (spread > 1.0))
    value = np.abs(level[idx].astype(float))
    gap = spread[idx].astype(float)
    region = windows(image, idx)
    alone = (region[:, RING] < 128).all(1)
    possible = sensitive(region)
    small = np.stack([tiny(m) for m in image])[idx]
    key = possible | small
    risk = expit(-value)
    tail = expit(-0.65 * value)
    disagreement = expit(-value / (1.0 + gap * 0.5))
    # Also consider a connected pair of uncertain pixels whose joint change
    # would affect connectivity without either one being critical by itself.
    surrounding = windows(np.abs(level), idx)[:, RING]
    joint = risk * expit(-np.min(surrounding, axis=1))

    def total(z):
        return np.bincount(idx[0], weights=z, minlength=n)

    def maximum(z):
        m = np.zeros(n, float)
        np.maximum.at(m, idx[0], z)
        return m

    fields = [
        total(key * tail),
        total(key * risk),
        total(alone * tail),
        total(small * risk),
        total(possible * risk),
        total(possible * tail),
        total(key * disagreement),
        total(tail),
        total(risk),
        total(joint),
        total(gap * risk),
        maximum(key * tail),
        maximum(key * disagreement),
        maximum(key * risk),
        maximum(alone * tail),
        maximum(joint),
        maximum(gap * risk),
    ]
    return np.column_stack(
        [
            *fields,
            np.broadcast_to(np.eye(len(levels))[levels.index(s)], (n, len(levels))),
        ]
    )


def matrix(pairs):
    if set(pairs) != set(LEVELS):
        raise ValueError("incomplete probabilities")
    return np.stack([risk_features(*pairs[s], s) for s in LEVELS], axis=1)


def scaled(x):
    # Log transforms resolve the tail when very few sites are uncertain.
    v = np.log1p(x[:, :, : -len(LEVELS)] * 40.0)
    scale = x[:, :, -len(LEVELS) :]
    return np.concatenate(
        [
            v,
            scale,
            (scale[:, :, :, None] * v[:, :, None, :4]).reshape(*x.shape[:2], -1),
        ],
        axis=2,
    )


def fit(x, y):
    a = scaled(x).reshape(x.shape[0] * x.shape[1], -1)
    b = y[:, :, 0].reshape(-1) > 0
    clf = LogisticRegression(C=0.2, max_iter=300)
    clf.fit(a, b)
    return {"weights": clf.coef_[0].tolist(), "bias": float(clf.intercept_[0])}


def policies(x, model):
    calibrated = expit(scaled(x) @ np.array(model["weights"]) + model["bias"])
    rare = IMPORTANCE * x[:, :, 2]
    # Retain the explicit independent mark penalty with every policy. A
    # sparse validation split can contain no such losses at all.
    blend = 0.45 * x[:, :, 0] + 0.55 * calibrated
    return {
        "tail": x[:, :, 0] + rare,
        "expected": x[:, :, 1] + rare,
        "likelihood": calibrated + rare,
        "combined": blend + rare,
        "budget": blend + 0.6 * x[:, :, 9] + rare,
    }


def measure(root):
    start = monotonic()
    advisor = Advisor(root)
    rows, m, tiles = candidates(root, "cal_validation")
    if any(split(r["radical"]) != "validation" for r in rows):
        raise ValueError("wrong partition")
    raw = m.images(256)
    methods = {}
    summaries = {}
    outputs = {}
    errors = []
    for s in LEVELS:
        estimates = advisor.options(raw, tiles, s)
        truth = m.images(s)
        reports = {}
        parts = {}
        for method in COVERAGE:
            level = estimates[method]
            y = evaluate(level, truth)
            parts[method] = y
            count, lost = y.sum(0)
            important = truth >= 128
            loss = np.logaddexp(0.0, np.where(important, -level, level))
            reports[method] = {
                "changed": int(count),
                "lost": int(lost),
                "loss": float(loss.sum() / len(y)),
            }
        best = min(
            COVERAGE,
            key=lambda k: (
                reports[k]["changed"] + IMPORTANCE * reports[k]["lost"],
                reports[k]["loss"],
            ),
        )
        methods[str(s)] = best
        reports["winner"] = best
        summaries[str(s)] = reports
        outputs[s] = (estimates[best], estimates["spread"])
        errors.append(parts[best])
        print(
            s,
            best,
            [reports[v]["changed"] for v in COVERAGE],
            round(monotonic() - start, 1),
            flush=True,
        )
    val = matrix(outputs)
    total = np.stack(errors, axis=1)
    rows, t, tiles = candidates(root, "cal_train")
    if any(split(r["radical"]) != "train" for r in rows):
        raise ValueError("unrecognized training split")
    src = t.images(256)[POINTS:]
    if not len(src):
        raise ValueError("no risk calibration subset")
    subset = {s: [v[POINTS:] for v in tiles[s]] for s in LEVELS}
    obs = advisor.maps(src, subset, methods)
    targets = np.stack(
        [evaluate(obs[s][0], t.images(s)[POINTS:]) for s in LEVELS], axis=1
    )
    trained = fit(matrix(obs), targets)
    scores = {}
    curves = {}
    for policy, value in policies(val, trained).items():
        scores[policy] = 0.0
        ranks = ranking(value)
        curve = []
        for budget in BUDGETS:
            active = ranks >= round(len(val) * budget)
            failure = int(np.any(active & (total[:, :, 0] > 0), axis=1).sum())
            lost = int(np.any(active & (total[:, :, 1] > 0), axis=1).sum())
            scores[policy] += (failure + IMPORTANCE * lost) * (1 + 4 * budget**2)
            curve.append([failure, lost])
        curves[policy] = curve
        print(policy, curve, scores[policy], flush=True)
    result = {
        "spec": stamp(root),
        "readout": methods,
        "validation": summaries,
        "predictor": trained,
        "risk_training": len(src),
        "scores": scores,
        "curves": curves,
        "winner": min(scores, key=scores.get),
    }
    path = root / "confidence/selection.json"
    if path.exists() and read(path) != result:
        raise ValueError("confidence rule already frozen")
    save_json(path, result)
    print(
        "selected", result["winner"], methods, round(monotonic() - start, 1), flush=True
    )


def frozen(root):
    doc = read(root / "confidence/selection.json")
    if (
        doc["spec"] != stamp(root)
        or set(doc["readout"]) != {str(s) for s in LEVELS}
        or not set(doc["readout"].values()) <= set(COVERAGE)
        or doc["winner"] not in POLICIES
    ):
        raise ValueError("incompatible calibrated acquisition protocol")
    return doc


def infer(root, raw, tiles):
    spec = frozen(root)
    obs = Advisor(root).maps(raw, tiles, spec["readout"])
    method = spec["winner"]
    score = policies(matrix(obs), spec["predictor"])[method]
    return {s: v[0] for s, v in obs.items()}, score, method


def request(root, raw):
    from repair import render_candidates

    paths, side, tiles, _ = render_candidates(root, raw)
    logits, values, _ = infer(root, raw, tiles)
    return ranking(values), values, (raw, logits, paths, side)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    args = p.parse_args()
    measure(args.root)
