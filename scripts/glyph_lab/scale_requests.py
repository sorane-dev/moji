"""Learn a request order for additional views, calibrated only on MJ validation.

A requested size may already have a model prediction. Acquisition replaces
that uncertainty with the real target. Feature extraction sees only the
predictions and the rasterization of the candidate outline.
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive import ranking, tiny
from comparison import read
from critical import sensitive, windows
from cross_size import EXTRA, GRID
from metrics import save_json
from polish import evaluate
from qa_data import load
from quality import SIZES, metrics
from scale_collect import ATTEMPTS, AUX, BLOCK, LIMIT
from scale_data import teach
from scale_fit import variants
from scale_net import forecast
from scale_sensors import SMALL, Sensors
from scale_study import frozen as scale_plan
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from voting import binarize

BUDGETS = (0.5, 1.0, 2.0, 3.0)
POLICIES = ("entropy", "critical", "calibrated")


def features(logit, mask, s):
    if (
        logit.shape != mask.shape
        or logit.shape[1:] != (s, s)
        or not np.isfinite(logit).all()
    ):
        raise ValueError("unregistered posterior or render")
    n = len(mask)
    truth = binarize(logit)
    disagreement = (truth >= 128) != (mask >= 128)
    idx = np.nonzero((np.abs(logit) < 8) | disagreement)
    margin = np.abs(mask[idx].astype(float) - 127.5)
    signs = np.where(mask[idx] >= 128, 1.0, -1.0)
    values = logit[idx] * signs
    vulnerable = sensitive(windows(mask, idx)) | sensitive(windows(truth, idx))
    small = np.stack([tiny(m) for m in mask])[idx]
    loss = np.logaddexp(0, -values)
    uncertain = np.logaddexp(0, -np.abs(values))

    def group(v):
        return np.bincount(idx[0], weights=v, minlength=n)

    def largest(v):
        peaks = np.zeros(n, float)
        np.maximum.at(peaks, idx[0], v)
        return peaks

    border = vulnerable | small
    summaries = [
        group(loss * (border + 0.001)),
        group(loss * vulnerable),
        group(uncertain * border),
        group(loss * small),
        group(loss),
        group((margin <= 2) * border),
        group((margin < 5) * border),
        group(uncertain),
        largest(loss * border),
        largest(uncertain * border),
        group((values < 0) * border),
    ]
    logs = np.stack([np.log1p(v) for v in summaries], axis=1)
    size = np.tile(np.eye(len(AUX))[AUX.index(s)], (n, 1))
    return np.hstack([logs, size])


def encode(sensors, raw, batch):
    x = []
    for offset in range(0, len(raw), BLOCK):
        sl = slice(offset, offset + BLOCK)
        local = {"paths": batch["paths"][sl], "side": batch["side"]}
        masks, _, _ = evaluate(local, GRID, AUX)
        logits = sensors.infer(raw[sl], EXTRA)
        for s in SMALL:
            logits[s] = forecast(sensors.adaptive, raw[sl], s)
        x.append(np.stack([features(logits[s], masks[s], s) for s in AUX], axis=1))
    return np.concatenate(x)


def calibrated(d, x):
    return x @ np.asarray(d["coefficients"]) + d["intercept"]


def order(x, s):
    method = s["winner"]
    if method == "calibrated":
        scores = expit(calibrated(s, x))
    elif method in ("entropy", "critical"):
        scores = x[:, :, 2 if method == "entropy" else 0]
    else:
        raise ValueError("unknown request rule")
    return ranking(scores), scores


def config(root):
    return {
        "prior": scale_plan(root, "scale4"),
        "sizes": list(AUX),
        "attempts": ATTEMPTS,
        "level_selection": "per-glyph-v2",
        "limit": LIMIT,
    }


def frozen(root):
    selection = read(root / "collect/selection.json")
    if selection["config"] != config(root) or selection["winner"] not in POLICIES:
        raise ValueError("changed acquisition plan")
    return selection


def calibration_data(root, part, sensors):
    _, teacher, stamp = load(root, part)
    folder = root / "scale4" / part
    winner = scale_plan(root, "scale4")["winner"]
    control = read(folder / f"{winner}.json")
    if control["ordering"] != stamp:
        raise ValueError("different calibration ordering")
    primary = {s: teacher.images(s) for s in SIZES}
    with gzip.open(root / "pinned" / part / "selected.json.gz", "rt") as handle:
        prior = json.load(handle)
    lines = []
    for j in range(0, len(teacher.ids), BLOCK):
        sl = slice(j, j + BLOCK)
        base = {"paths": prior["paths"][sl], "side": prior["side"]}
        scores = sensors.infer(primary[256][sl], EXTRA)
        selected = next(
            b
            for key, b, *_ in variants(
                base, {s: x[sl] for s, x in primary.items()}, scores
            )
            if key == winner
        )
        lines.extend(selected["paths"])
    batch = {"paths": lines, "side": prior["side"]}
    x = encode(sensors, primary[256], batch)
    # Only after making the features, render the masks to calibrate the risk.
    labels = []
    for s in AUX:
        rendered, _, over = evaluate(batch, GRID, (s,))
        if over[s]:
            raise ValueError("out-of-bounds calibration example")
        observations = teach(teacher, s)
        errors = [
            metrics(a, b)["changed"]
            for a, b in zip(observations, rendered[s], strict=True)
        ]
        if (
            s in EXTRA
            and sum(errors)
            != read(folder / "independent.json")[winner]["sizes"][str(s)]["changed"]
        ):
            raise ValueError("unreproducible calibration render")
        labels.append(errors)
    return x, np.array(labels).T


def select(root):
    out = root / "collect"
    out.mkdir(exist_ok=True)
    sensors = Sensors(root)
    folds = {}
    for part in ("validation", "supplement"):
        x, y = calibration_data(root, part, sensors)
        folds[part] = (x, y)
        print(part, "candidate errors", y.sum(axis=0).tolist(), flush=True)
    x, y = folds["validation"]
    model = LogisticRegression(C=1.0, max_iter=500, random_state=774).fit(
        x.reshape(-1, x.shape[2]), y.flatten()
    )
    params = {
        "coefficients": model.coef_[0].tolist(),
        "intercept": float(model.intercept_[0]),
    }
    check, errors = folds["supplement"]
    costs = {}
    curves = {}
    for key in POLICIES:
        rank, _ = order(check, {"winner": key, **params})
        values = []
        for budget in BUDGETS:
            outstanding = (rank >= round(budget * len(rank))) & (errors == 1)
            values.append([int(outstanding.any(axis=1).sum()), int(outstanding.sum())])
        curves[key] = values
        costs[key] = sum(2 * a + b for a, b in values)
    winner = min(costs, key=costs.get)
    trial = {
        "config": config(root),
        "winner": winner,
        "scores": costs,
        "curves": curves,
        "budgets": list(BUDGETS),
        **params,
    }
    p = out / "selection.json"
    if p.exists() and read(p) != trial:
        raise ValueError("a different acquisition plan is already frozen")
    save_json(p, trial)
    print(winner, costs, curves, flush=True)


def request(root, raw, batch):
    policy = frozen(root)
    return order(encode(Sensors(root), raw, batch), policy)


def schedule(rank, count):
    if rank.ndim != 2 or rank.shape[1] != len(AUX) or not 0 <= count <= rank.size:
        raise ValueError("invalid budget for additional views")
    return {s: np.flatnonzero(rank[:, j] < count) for j, s in enumerate(AUX)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    select(p.parse_args().root)
