"""Fit recurrence potentials based on training books only.

Use the same reserved pages for the book-conditioned unigram as in the
spelling study. Choose the family on validation books using the full joint
log score. The previous four networks are frozen. For these training books
the networks are in sample, just as the unigrams are out of page.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
from scipy.optimize import minimize

from alternation import DESIGNS, grouped, features, input_prob, propagate
from spelling_data import load
from spelling_count import within_book, prob
from spelling_engine import engine
from score_spelling import combine
from sources import ROOT, hash_of


def forecasts(root, split, profile, store):
    c = engine(root)
    x = load(root, split)
    choices = c.a
    if split == "train":
        total, hist = within_book(choices, c.bank, x)
        p = total if profile == "unseen" else prob(hist, total, c.options["base"]["scale"])
        delta = c.net.adjust(x["text"])["ensemble"]
        scale = c.options["calibration"][profile]["ensemble"]["scale"]
        q = combine(p, delta, scale)
        if store:
            np.savez_compressed(root / "spelling" / f"marginals-{profile}.npz", q=q)
    else:
        with np.load(root / "spelling" / f"ensemble-{split}.npz") as z:
            q = z[profile + "_ensemble"]
    return x, choices.local[x["v"]], input_prob(choices, x, q), grouped(x)


def data(obs, kind):
    x, y, p, chains = obs
    for length, idx in chains.items():
        dist = np.diff(x["offset"][idx], axis=1)
        times = y[idx]
        q = p[idx]
        design = features(dist, q[:, :-1], q[:, 1:], kind)
        agree = times[:, 1:] == times[:, :-1]
        yield q, design, agree, x["b"][idx[:, 0]]


def fit(obs, kind, ridge=3.0):
    if kind in ("independent", "discourage"):
        w = 0.0 if kind == "independent" else -5.0
        return dict(kind=kind, coef=[w, w])
    trials = list(data(obs, kind))

    def objective(w):
        value = 0.5 * ridge * (w @ w)
        grad = ridge * w
        for q, design, truth, _ in trials:
            raw = design @ w
            beta = raw.clip(-12, 12)
            z, same = propagate(q, beta)
            value += z.sum() - (beta * truth).sum()
            err = (same - truth) * (abs(raw) < 12)
            grad += np.einsum("blf,bl->f", design, err)
        return float(value), grad

    opt = minimize(
        objective,
        np.zeros(trials[0][1].shape[-1]),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-6.0, 6.0)] * trials[0][1].shape[-1],
        options={"ftol": 1e-12, "gtol": 1e-5},
    )
    if not opt.success:
        raise ArithmeticError(opt.message)
    return dict(kind=kind, coef=opt.x.tolist(), ridge=ridge, train_gain=float(-opt.fun))


def score(obs, cfg):
    book = np.zeros(128)
    n = np.zeros(128)
    for q, design, truth, b in data(obs, cfg["kind"]):
        beta = (design @ np.asarray(cfg["coef"])).clip(-12, 12)
        z, _ = propagate(q, beta)
        increase = ((beta * truth).sum(1) - z) / np.log(2)
        np.add.at(book, b, increase)
        np.add.at(n, b, truth.shape[1])
    return dict(
        micro=float(book.sum() / n.sum()),
        macro=float(np.mean(book[n > 0] / n[n > 0])),
        bits={int(k): float(v / n[k]) for k, v in enumerate(book) if n[k] > 0},
    )


def run(root, ridge):
    prefix = root / "spelling"
    result = dict(
        sources={
            k: hash_of(prefix / k)
            for k in ["profiles.json", "train.npz", "val.npz", "ensemble-val.npz"]
        },
        cases={},
    )
    for profile in ("supported", "unseen"):
        train = forecasts(root, "train", profile, True)
        val = forecasts(root, "val", profile, False)
        cases = result["cases"][profile] = dict(fit={}, heldout={})
        for name in DESIGNS:
            cfg = fit(train, name, ridge)
            cases["fit"][name] = cfg
            s = cases["heldout"][name] = score(val, cfg)
            print(
                profile,
                name,
                np.round(cfg["coef"], 3),
                round(s["micro"], 6),
                round(s["macro"], 6),
                flush=True,
            )
        # Exclude the fixed strong-effect comparison from candidate methods.
        options = [k for k in DESIGNS if k != "discourage"]
        cases["selected"] = max(options, key=lambda k: cases["heldout"][k]["macro"])
        print("validation, mean over books", profile, cases["selected"], flush=True)
    target = prefix / "chain.json"
    target.write_text(json.dumps(result, indent=1, allow_nan=False) + "\n")
    print(hash_of(target), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--ridge", type=float, default=3.0)
    run(**vars(p.parse_args()))
