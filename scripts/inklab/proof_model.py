"""Learn what to inspect, where, and which variant to use.

Fit on the development split only. A design (character, style) has total
weight one regardless of how many proposals were available. The ranking
fit uses only *within-design* variation. The detector can separately score
a candidate chosen in any other way.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import rankdata

from proof_features import expected
from sources import ROOT, hash_of

DEFAULT = 3
GROUPS = ["context", "source", "field", "lines", "loops", "events"]
VERSION = 1


def logistic(x, y, w, ridge=0.025):
    z = np.ascontiguousarray(x.reshape(len(y), -1), dtype=np.float64)
    w = w.astype(float)
    w = w / w.sum()
    y = y.astype(float)
    mean = w @ z
    scale = np.sqrt(w @ ((z - mean) ** 2)).clip(0.0005)
    a = np.column_stack([np.ones(len(y)), np.clip((z - mean) / scale, -4, 4)])

    def objective(theta):
        q = a @ theta
        v = w @ (np.logaddexp(0.0, q) - q * y) + 0.5 * ridge * (theta[1:] @ theta[1:])
        grad = (w * (expit(q) - y)) @ a
        grad[1:] += ridge * theta[1:]
        return v, grad

    theta = np.zeros(a.shape[1])
    theta[0] = np.log(w @ y + 0.0005) - np.log(w @ (1 - y) + 0.0005)
    result = minimize(
        objective, theta, jac=True, method="L-BFGS-B", options=dict(ftol=1e-12, maxiter=250)
    )
    if not result.success:
        raise ValueError(result.message)
    return dict(mean=mean, scale=scale, theta=result.x)


def logit(x, coef):
    z = (x - coef["mean"]) / coef["scale"]
    return np.clip(z, -4.0, 4.0) @ coef["theta"][1:] + coef["theta"][0]


def within(y, begins, counts):
    return y - np.repeat(
        np.add.reduceat(y, begins, axis=0) / counts.reshape(-1, *([1] * (y.ndim - 1))),
        counts,
        axis=0,
    )


def differences(x, y, begin, counts, ridge):
    z = x.astype(float)
    w = 1.0 / np.repeat(counts, counts) / len(counts)
    u = within(z, begin, counts)
    scale = np.sqrt(w @ (u**2)).clip(0.001)
    u = np.clip(u / scale, -4.0, 4.0)
    f = u.T * w
    h = f @ u
    h.flat[:: len(h) + 1] += ridge
    v = within(y, begin, counts)
    theta = np.linalg.solve(h, f @ v)
    return dict(scale=scale, coef=theta)


def ranking(x, begin, counts, coef):
    u = within(x.astype(float), begin, counts)
    return np.clip(u / coef["scale"], -4.0, 4.0) @ coef["coef"]


def choose(price, begin):
    group = np.cumsum(np.isin(np.arange(len(price)), begin)) - 1
    best = np.minimum.reduceat(price, begin)
    return np.minimum.reduceat(
        np.where(price <= best[group] + 1.0e-12, np.arange(len(price)), len(price)), begin
    )


def score(y, p):
    y = y.astype(bool)
    if not y.any() or y.all():
        return float("nan")
    r = rankdata(p)
    return float((r[y].mean() - (y.sum() + 1) * 0.5) / (~y).sum())


def local(data):
    x = data.astype(np.float32)
    return np.concatenate([np.sqrt(x.clip(0)), x], axis=-1)


def fit(d, mask, groups=GROUPS, ridge=0.025, do_local=False):
    folds = mask[d["base"]]
    counts = d["counts"][mask]
    begin = np.cumsum(counts) - counts
    weight = 0.64 / np.repeat(counts, counts)
    weight[begin + DEFAULT] += 0.36
    cols = np.asarray([t.split("_")[0] in groups for t in d["names"]])
    x = d["x"][folds][:, cols]
    risk = logistic(x, d["error"][folds], weight, ridge)
    y = np.stack([d["error"], d["count"].clip(max=4), 1.0 - d["iou"], d["ink_pp"]], axis=1)[folds]
    quality = differences(x, y, begin, counts, 0.15)
    out = dict(risk=risk, quality=quality, cols=cols)
    if do_local:
        # Limit repeated impressions. Use only default prints, the raw
        # assembly, and one reproducible alternative per design.
        first = d["begin"][mask]
        ids = np.concatenate([first + DEFAULT, first, first + counts - 1])
        x = d["tiles"][ids]
        t = local(x).reshape(-1, x.shape[-1] * 2)
        y = d["bad_cells"][ids].reshape(-1)
        out["point"] = logistic(t, y, np.ones(len(y)), 0.0012)
    return out


def apply(x, counts, cfg, tiles=None):
    begin = np.cumsum(counts) - counts
    x = x[:, cfg["cols"]]
    raw_logits = logit(x, cfg["risk"])
    a = ranking(x, begin, counts, cfg["quality"])
    p = expit(raw_logits)
    out = dict(logits=raw_logits, prob=p, rank=a)
    if tiles is not None and "point" in cfg:
        out["heat"] = expit(logit(local(tiles), cfg["point"]))
    return out


def propose(out, counts):
    a = out["rank"]
    prior = out["prob"]
    begins = np.cumsum(counts) - counts
    default = begins + DEFAULT
    # Compare a conservative correction, a risk-only one, a predicted
    # overlap maximum and a combined improvement, including changes in ink.
    change = np.ones(len(a))
    change[default] = 0.0
    alternatives = dict(
        narrow=default,
        pressure=begins + 2,
        matched=begins,
        risk=choose(prior + 0.004 * change, begins),
        gap=choose(0.72 * a[:, 0] + 0.10 * a[:, 1] + 0.18 * prior + 0.007 * change, begins),
        fit=choose(a[:, 2] + 0.001 * change, begins),
    )
    price = 0.065 * (0.72 * a[:, 0] + 0.10 * a[:, 1] + 0.18 * prior) + a[:, 2] + 0.004 * a[:, 3]
    alternatives["balanced"] = choose(price + 0.0014 * change, begins)
    alternatives["cautious"] = choose(price + 0.006 * change, begins)
    return alternatives, price


def point_map(m, n=3):
    g, h = m.shape
    y, x = np.mgrid[:g, :h]
    score = m.copy()
    coords = []
    for i in range(n):
        a, b = np.unravel_index(score.argmax(), score.shape)
        coords.append(
            [int((b + 0.5) * 128 / h), int((a + 0.5) * 128 / g), round(float(m[a, b]), 6)]
        )
        score[(y - a) ** 2 + (x - b) ** 2 <= 2] = -1.0
    return coords


def dumps(cfg):
    return {
        k: {name: values.tolist() for name, values in val.items()}
        if isinstance(val, dict)
        else val.tolist()
        for k, val in cfg.items()
    }


def loads(d):
    return {
        k: {name: np.asarray(values) for name, values in val.items()}
        if isinstance(val, dict)
        else np.asarray(val)
        for k, val in d.items()
    }


def metrics(d, w, ids):
    r = d["error"][ids]
    p = w["prob"][ids]
    priority = np.argsort(-p, kind="stable")
    below = priority[len(p) // 2 :]
    return dict(
        gap=float(r.mean()),
        count=float(d["count"][ids].mean()),
        iou=float(d["iou"][ids].mean()),
        black=float(d["ink_pp"][ids].mean()),
        change=float((ids != d["begin"] + DEFAULT).mean()),
        auc=score(r, p),
        brier=float(((r - p) ** 2).mean()),
        later=float(r[below].mean()),
        risk=float(p.mean()),
    )


def validate(d, groups, ridge, fold):
    m = len(d["x"])
    o = dict(logits=np.zeros(m), prob=np.zeros(m), rank=np.zeros((m, 4)))
    for j in np.unique(fold):
        train = fold != j
        cfg = fit(d, train, groups, ridge)
        v = ~train[d["base"]]
        pred = apply(d["x"][v], d["counts"][~train], cfg)
        for k in o:
            o[k][v] = pred[k]
    plans, _ = propose(o, d["counts"])
    return {name: metrics(d, o, z) for name, z in plans.items()}, o


def train(root, seed, scan):
    from proof_data import load

    d = load(root, "val")
    out = root / "role-proof"
    out.mkdir(exist_ok=True)
    unit = expected(root)
    assert json.loads(d["signature"].item()) == unit.signature
    folds = 5
    # Share folds across both styles of a character.
    labels = np.unique(d["char"])
    split = np.random.default_rng(seed).permutation(len(labels)) % folds
    fold = split[np.searchsorted(labels, d["char"])]
    audit = {}
    options = [("all", GROUPS, 0.025)]
    if scan:
        options += [
            ("support", GROUPS[:2], 0.025),
            ("pixels", GROUPS[:3], 0.025),
            ("runs", GROUPS[:4], 0.025),
            ("counts", GROUPS[:5], 0.025),
            ("loops", ["loops"], 0.025),
            ("events", ["events"], 0.025),
            ("all-weak", GROUPS, 0.006),
            ("all-strong", GROUPS, 0.10),
        ]
    for tag, groups, ridge in options:
        table, o = validate(d, groups, ridge, fold)
        audit[tag] = table
        for key in table if tag == "all" else ["narrow", "balanced"]:
            print(tag, key, *(f"{k} {v:.5f}" for k, v in table[key].items()), flush=True)
        if tag == "all":
            np.savez_compressed(out / "val.npz", **o, fold=fold)
    cfg = fit(d, np.ones(len(fold), bool), GROUPS, 0.025, True)
    record = dict(
        names=d["names"].tolist(),
        bands=d["bands"].tolist(),
        seed=seed,
        version=VERSION,
        data=unit.signature,
        n=len(d["char"]),
        calibration="val",
        fit=dumps(cfg),
        files=[hash_of(root / "check-val" / name / "study.npz") for name in ["gothic", "mincho"]],
    )
    (out / "development.json").write_text(json.dumps(audit, indent=1) + "\n")
    (out / "model.json").write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=64123)
    p.add_argument("--scan", action="store_true")
    train(**vars(p.parse_args()))
