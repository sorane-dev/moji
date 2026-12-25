"""Evaluate a learned distribution of added coverage on held-out identities."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_net import peak, threshold
from infill_study import ARMS, PRIMARY, context, finalize, improvement
from ink_audit import cache_path, cache_read, forecasts, local
from ink_locator import load
from metrics import save_json
from omission_data import FOLDS, open_data
from omission_net import BUDGETS
from prepare import digest
from refine_data import INNER, KEY, aux, observations, restore, split
from refine_net import (
    BINS,
    EPOCHS,
    MINIMUM,
    MODES,
    SEED,
    estimate,
    fit,
    masks,
    save,
    sparse,
)

CONTROL_MASS = 2.5
RATES = (0.005, 0.01, 0.05, 0.1)
BLENDS = (0.0, 0.15, 0.35, 0.55, 1.0)


def config(root, fold):
    return {
        "cache": digest(cache_path(root, fold).with_suffix(".json")),
        "aux": digest(aux(root, fold).with_suffix(".json")),
        "key": KEY,
        "bins": BINS,
        "selection": MINIMUM,
        "seed": SEED,
        "epoch": EPOCHS,
        "cost": CONTROL_MASS,
        "inputs": "standardized-v2",
        "modes": list(MODES),
        "blends": list(BLENDS),
        "rates": list(RATES),
    }


def align(raw, cal, expected):
    """Use the same control-derived affine transform as ink_audit.strategies."""
    lo, centre, hi = np.quantile(peak(cal), [0.25, 0.5, 0.75])

    def apply(h):
        return (h - np.float32(centre)) / np.float32(max(hi - lo, 1e-4))

    if cal.shape != expected.shape or not np.allclose(
        apply(cal), expected, atol=2e-5, rtol=2e-5
    ):
        raise ValueError("auxiliary scores and calibration are on different scales")
    return apply(raw)


def prepare(root, fold, inputs, doc):
    """Generate features and identify owners of each training pixel."""
    val, groups, pairs, test = split(doc, fold)
    _, data, changed, _ = open_data(root)
    lookup, heat, pred, _ = cache_read(root, doc, fold)
    if not np.array_equal(lookup, test):
        raise ValueError("wrong order for evaluation")
    arms = [("current", val), ("repeat", val), *((a, test) for a in ARMS)]
    target = tuple(
        np.concatenate([inputs[a][j][idx] for a, idx in arms]) for j in range(3)
    )
    pred["heat"] = heat["shifted"]
    fx, ix = sparse(target, pred)
    more = observations(data, changed, pairs, val)
    aux_pred = restore(root, fold, pairs)
    check, _ = forecasts(load(root, fold)[0], tuple(t[: len(val)] for t in target))
    aux_pred["heat"] = align(
        aux_pred["heat"], check["shifted"], pred["heat"][: len(val)]
    )
    fa, ia = sparse(more, aux_pred)
    n = len(val)
    control = ix < n * 128 * 128
    # All auxiliary training labels come from the validation split. In the
    # n paired original controls the target is exactly zero everywhere.
    clean = data["edited"][val[pairs[:, 1]]]
    truth = clean.ravel()[ia].astype(np.int16) - more[0].ravel()[ia]
    label = np.r_[np.zeros(int(control.sum()), np.int16), np.maximum(truth, 0)]
    weight = np.r_[np.full(int(control.sum()), CONTROL_MASS), np.ones(len(ia))]
    owners = np.r_[ix[control] // (128 * 128), pairs[ia // (128 * 128), 1]]
    train = (
        torch.cat([fx[torch.from_numpy(control)], fa]),
        label,
        weight,
        groups[owners],
    )
    return val, groups, test, target[0], train, (fx, ix), heat[PRIMARY]


def choose(source, output, valid):
    a, b = np.split(source, 2)
    if valid.shape != (len(a),) or valid.dtype != bool:
        raise ValueError("inconsistent controls")
    trial = {}
    for name, y in output.items():
        neg, pos = np.split(y, 2)
        trial[name] = improvement(a[valid], b[valid], pos[valid], neg[valid])
    return max(trial, key=lambda k: trial[k]["gain"]), trial


def robust(x, n):
    a, b, c = np.quantile(x[:n], [0.25, 0.50, 0.75])
    return (x - b) / max(c - a, 0.1)


def scores(h, x, y, n, valid):
    """Compare robustly scaled model and repaired ink confidence on controls."""
    a = robust(peak(h), n)
    # A control tile often has zero median, so use the continuous mean mask.
    b = robust(peak(local(x, y)), n)
    result = {f"blend-{w}": (1 - w) * a + w * b for w in BLENDS}
    ranks = {}
    for k, z in result.items():
        neg = z[:n]
        pos = z[n : 2 * n][valid]
        ranks[k] = sum(int((pos > threshold(neg, r)).sum()) for r in RATES)
    selected = max(ranks, key=ranks.get)
    result[PRIMARY] = result[selected]
    detail = {}
    cuts = {}
    for k, z in result.items():
        detail[k] = {}
        for r in RATES:
            cut = threshold(z[:n], r)
            detail[k][str(r)] = cut
            if k == PRIMARY or r in BUDGETS[:1]:
                cuts[f"{k}-{r}"] = z[2 * n :] - cut
    return cuts, {"rules": ranks, "selection": selected, "cuts": detail}


def path(root, fold):
    return root / KEY / f"fold-{fold}.npz"


def train_fold(root, fold):
    start = monotonic()
    _, inputs, _, doc = context(root)
    val, groups, test, src, learn, predict, h = prepare(root, fold, inputs, doc)
    X, Y, W, group = learn
    F, I = predict
    n = len(val)
    pixels = I // (128 * 128)
    first = int((pixels < 2 * n).sum())
    group_val = groups[pixels[:first] % n]
    all_test = np.arange(first, len(I))
    out = np.zeros((len(I), BINS), np.float32)
    seen = np.zeros(first, bool)
    fits = []
    print(fold, X.shape, F.shape, first, round(monotonic() - start, 1), flush=True)
    for turn in range(INNER):
        rows = np.flatnonzero(group != turn)
        idx = np.flatnonzero(group_val == turn)
        if seen[idx].any():
            raise ValueError("reused calibration sites")
        seen[idx] = True
        net, history = fit(X, Y, rows, W, fold * INNER + turn)
        weights = root / KEY / f"model-{fold}-{turn}.npz"
        save(net, weights)
        out[idx] = estimate(net, F, idx)
        out[first:] += estimate(net, F, all_test) / INNER
        fits.append(
            {
                "inner": turn,
                "weight": digest(weights),
                "history": history,
                "pixels": len(rows),
            }
        )
        print(
            fold,
            turn,
            len(rows),
            history[-1],
            round(monotonic() - start, 1),
            flush=True,
        )
    if not np.all(seen):
        raise ValueError("missed calibration sites")
    valid = np.asarray(doc["eligible"][0], bool)[val]
    y = masks(src, I, out)
    selected, table = choose(src[: 2 * n], {k: q[: 2 * n] for k, q in y.items()}, valid)
    margins, gates = scores(h, src, y["mean"], n, valid)
    dest = path(root, fold)
    np.savez_compressed(dest, **y, **margins)
    report = {
        "config": config(root, fold),
        "val": val.tolist(),
        "eval": test.tolist(),
        "models": fits,
        "selection": selected,
        "trials": table,
        "confidence": gates,
        "arrays": digest(dest),
    }
    save_json(dest.with_suffix(".json"), report)
    print(
        fold,
        selected,
        table[selected],
        gates["selection"],
        round(monotonic() - start, 1),
        flush=True,
    )


def cached(root, doc, fold):
    val, _, _, test = split(doc, fold)
    p = path(root, fold)
    report = read(p.with_suffix(".json"))
    if (
        report["config"] != config(root, fold)
        or report["arrays"] != digest(p)
        or val.tolist() != report["val"]
        or test.tolist() != report["eval"]
        or any(
            m["weight"] != digest(p.parent / f"model-{fold}-{m['inner']}.npz")
            for m in report["models"]
        )
    ):
        raise ValueError("invalid calibrated ink cache")
    with np.load(p, allow_pickle=False) as data:
        result = {k: data[k] for k in MODES}
        margins = {k: data[k] for k in data.files if k not in MODES}
    if any(
        y.shape != (2 * len(val) + len(test) * len(ARMS), 128, 128)
        or y.dtype != np.uint8
        for y in result.values()
    ) or any(
        v.shape != (len(test) * len(ARMS),) or not np.isfinite(v).all()
        for v in margins.values()
    ):
        raise ValueError("invalid forecast arrays")
    return test, result, margins, report


def audit(root):
    rows, inputs, keep, doc = context(root)
    plans = []
    seen = np.zeros(len(rows), bool)
    margins = {}
    methods = {
        k: {a: np.empty_like(inputs[a][0]) for a in ARMS} for k in (*MODES, "selected")
    }
    for fold in range(FOLDS):
        test, pred, cuts, plan = cached(root, doc, fold)
        if seen[test].any():
            raise ValueError("duplicated test identities")
        seen[test] = True
        plans.append(plan)
        for k, item in methods.items():
            value = pred[plan["selection"] if k == "selected" else k]
            for a, v in zip(
                ARMS, np.split(value[2 * len(plan["val"]) :], len(ARMS)), strict=True
            ):
                if np.any(v < inputs[a][0][test]):
                    raise ValueError("subtractive prediction")
                item[a][test] = v
        for k, x in cuts.items():
            item = margins.setdefault(k, {a: np.full(len(rows), np.nan) for a in ARMS})
            for a, z in zip(ARMS, np.split(x, len(ARMS)), strict=True):
                item[a][test] = z
    if not seen.all() or any(
        not np.isfinite(x).all() for item in margins.values() for x in item.values()
    ):
        raise ValueError("incomplete coverage")
    finalize(root, rows, inputs, keep, methods, margins, plans, KEY)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--fit", nargs="+", type=int, choices=range(FOLDS))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.fit is not None:
        for k in a.fit:
            train_fold(a.root, k)
    else:
        audit(a.root)
