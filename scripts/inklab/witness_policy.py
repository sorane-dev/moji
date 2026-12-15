"""Pick from two frozen fonts using pre-print signals, with a separate triage score.

The feature packs for real and artificial trials are disjoint. Decisions use
only validation character targets. The ground-truth test renderings and third
party recognition catalog are deliberately absent from this file.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import numpy as np
from scipy.linalg import solve

from pieces_data import STYLES
from role_notice import notices
from score_loops import save, freeze
from solo_route import Study, read, value, utility
from sources import ROOT, hash_of
from tree_data import Corpus

OPTIONS = ("single", "shape", "alerts", "joined")
RULES = ("separate", "partial", "joint")
STRENGTH = (0.20, 1.8, 8.0)


def readpack(src, split, deep=True):
    file = src / (split + ".npz")
    meta = read(file.with_suffix(".json"))
    assert hash_of(file) == meta["sha"] and meta["split"] == split
    with np.load(file) as t:
        x = {k: t[k].astype(float) for k in ("primary", "pairs")}
        inds = t["ids"]
    if deep:
        raw = src / (split + "-net.npz")
        note = read(raw.with_suffix(".json"))
        assert note["source"] == meta["sha"] and note["sha"] == hash_of(raw)
        with np.load(raw) as z:
            x["alerts"] = z["features"].astype(float)
        meta["detector"] = note
    return meta, inds, x


def observations(root, src, split, deep=True):
    meta, inds, z = readpack(src, split, deep)
    tr = read(root / "solo-mix/selection.json")
    family = tr["chosen"]
    alt = root / "solo-compare" / family / "val" if split == "val" else None
    studies = [Study(root, split, k, alt) for k in STYLES]
    for i, s in enumerate(studies):
        assert meta["letters"] == s.sub and np.array_equal(inds, s.index)
        assert meta["constructed"][i] == hash_of(s.src / "manifest.json")
        assert meta["generated"][i] == hash_of(s.dest / "manifest.json")
        assert np.allclose(s.features("vote"), z["primary"][i])
        assert meta["generator"] == tr["validation"][family]["model"]
    return meta, inds, z, studies


def targets(root, studies):
    if any(s.split != "val" for s in studies):
        raise ValueError("calibrate on validation only")
    goal = Corpus(root).ink("val")
    counts = []
    for s in studies:
        truth = goal[s.index, s.cut, ..., 0]
        counts.append([utility(s.drafts[name], truth) for name in ("front", "vote")])
    return np.stack(counts).transpose(0, 2, 1, 3)


def reduce(x):
    # For each proposal, maintain separate evidence from both learned guides
    # and both other-cut proposals. The comparison of the candidates in the
    # same cut is symmetric in some measurements, directed in others.
    other = x[:, :, :, 3:]
    average = other.mean(3)
    high = other.max(3)
    low = other.min(3)
    match = np.stack([other[:, :, 0, 0], other[:, :, 1, 1]], axis=2)
    summary = np.concatenate([match, average, high, low], -1)
    whole = np.concatenate([x[:, :, :, :3].reshape(*x.shape[:3], -1), summary], -1)
    return whole.reshape(*whole.shape[:2], -1), whole[:, :, 1] - whole[:, :, 0]


def bands(z, method):
    if method not in OPTIONS:
        raise ValueError(method)
    base = z["primary"]
    stack = [(1.0, base)]
    if method in ("shape", "joined"):
        full, diff = reduce(z["pairs"])
        stack.extend([(0.5, full), (0.5, diff)])
    if method in ("alerts", "joined"):
        full, diff = reduce(z["alerts"])
        stack.extend([(0.5, full), (0.5, diff)])
    return stack


def gram(inputs, mask, other):
    # Give each full block equal weight, independent of its dimensionality.
    # Apply the validation mean, deviation and 3-sigma clipping at inference.
    train = []
    query = []
    for (scale, x), (_, y) in zip(inputs, other, strict=True):
        t = np.vstack(x[:, mask])
        m = t.mean(0)
        s = t.std(0).clip(1.0e-6)
        equal = np.sqrt(scale / t.shape[1])
        train.append(((t - m) / s).clip(-3, 3) * equal)
        query.append(((np.vstack(y) - m) / s).clip(-3, 3) * equal)
    return np.column_stack(train), np.column_stack(query)


def solve_path(x, query, truth):
    prior = truth.mean(0)
    aligned = truth - prior
    n = len(x)
    ncol = x.shape[-1]
    for flavor in ["linear", "smooth"]:
        if flavor == "linear":
            if n < ncol:
                a = x @ x.T
                b = query @ x.T
                value = aligned
            else:
                a = x.T @ x
                b = query
                value = x.T @ aligned
        else:
            a = x @ x.T
            b = query @ x.T
            ref = np.diag(a).copy()
            norm = (query * query).sum(1)

            def kernel(t, s):
                sqd = (s[:, None] + ref[None, :] - 2 * t).clip(0)
                return 0.5 * t + 1.5 * np.exp(-0.35 * sqd)

            a = kernel(a, ref)
            b = kernel(b, norm)
            value = aligned
        for level, ridge in enumerate(STRENGTH):
            solution = solve(a + ridge * np.eye(len(a)), value, assume_a="pos", check_finite=False)
            yield flavor + str(level), b @ solution + prior


def predict(train, valid, pick, truth):
    x, q = gram(train, pick, valid)
    actual = np.vstack(truth[:, pick])
    for name, out in solve_path(x, q, actual):
        yield name, out.reshape(2, -1, 2)


def blend(r, amount):
    return r * (1 - amount) + r.mean(0, keepdims=True) * amount


def run(pred, rule):
    amount = RULES.index(rule) * 0.5
    p = blend(pred, amount)
    diff = p[:, :, 1] - p[:, :, 0]
    use = diff > 0
    # Triage uses the selected local quality, not its paired average.
    est = np.where(use, pred[:, :, 1], pred[:, :, 0])
    return use, diff, est


def choose(z, outcome, method):
    y = value(outcome)
    n = y.shape[1]
    guesses = {}
    for seed in (594, 12073, 22732):
        fold = np.random.default_rng(seed).permutation(n) % 6
        fields = bands(z, method)
        for i in range(6):
            held = fold == i
            sub = [(w, x[:, held]) for w, x in fields]
            for key, a in predict(fields, sub, ~held, y):
                guesses.setdefault(key, np.zeros_like(y))[:, held] += a / 3
    scores = {}
    for mode, v in guesses.items():
        for rule in RULES:
            use, diff, st = run(v, rule)
            reach = np.where(use[:, :, None], outcome[:, :, 1], outcome[:, :, 0])
            scores[mode + "-" + rule] = dict(
                utility=float(value(reach).mean()),
                means=reach.mean((0, 1)).tolist(),
                fraction=float(use.mean()),
                disagree=float((use[0] != use[1]).mean()),
                risk_mae=float(np.mean(abs(value(reach) - st))),
            )
    best = max(scores, key=lambda m: scores[m]["utility"])
    return dict(best=best, score=scores[best]["utility"], trials=scores)


def select(root, src, out, deep):
    meta, indices, z, studies = observations(root, src, "val", deep)
    outcome = targets(root, studies)
    assert outcome.shape == (2, len(indices), 2, 3)
    choices = {}
    for method in OPTIONS if deep else OPTIONS[:2]:
        record = choices[method] = choose(z, outcome, method)
        print("cross-fit", method, record["best"], record["trials"][record["best"]], flush=True)
    selected = max(choices, key=lambda k: choices[k]["score"])
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "validation.npy", outcome)
    inventory = dict(
        chosen=selected,
        rank=choices,
        source=meta["sha"],
        generator=meta["generator"],
        model=meta.get("detector", {}).get("net"),
        features=meta.get("detector", {}).get("sha"),
        trials=list(choices),
        letters=meta["letters"],
        objective=hash_of(out / "validation.npy"),
    )
    (out / "selection.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
    print("selected", selected, flush=True)


def test(root, src, out):
    choice = read(out / "selection.json")
    deep = choice["model"] is not None
    train, _, z = readpack(src, "val", deep)
    meta, ids, t, studies = observations(root, src, "test", deep)
    assert train["sha"] == choice["source"] and choice["objective"] == hash_of(
        out / "validation.npy"
    )
    assert meta["generator"] == choice["generator"]
    if deep:
        assert choice["features"] == train["detector"]["sha"]
        assert train["detector"]["net"] == choice["model"] == meta["detector"]["net"]
    assert not set(choice["letters"]) & set(studies[0].chars)
    outcome = np.load(out / "validation.npy")
    fitted = value(outcome)
    pred = dict(index=ids)
    for method in choice["trials"]:
        law, rule = choice["rank"][method]["best"].split("-")
        paths = predict(
            bands(z, method), bands(t, method), np.ones(len(choice["letters"]), bool), fitted
        )
        v = dict(paths)[law]
        use, adv, utility = run(v, rule)
        pred[method] = use
        pred[method + "_delta"] = adv
        pred[method + "_value"] = utility
        pred[method + "_each"] = v
        print(method, law, rule, use.sum(1), int((use[0] != use[1]).sum()), flush=True)
    file = out / "decision.npz"
    np.savez_compressed(file, **pred)
    name = choice["chosen"]
    inventory = dict(
        selection=hash_of(out / "selection.json"),
        test=meta["sha"],
        comparison=meta.get("detector", {}).get("sha"),
        chosen=name,
        output=hash_of(file),
        fonts={},
    )
    for cut, s in enumerate(studies):
        folder = out / s.style
        rec, layers = s.freeze(folder, "vote", pred[name][cut], pred[name + "_delta"][cut])
        rec.update(
            method="vote", triage=pred[name + "_value"][cut].tolist(), decision=inventory["output"]
        )
        rec["fonts"]["checked"] = freeze(
            folder, s.style, "checked", layers, rec, notices(root, folder), preserve=True
        )
        save(folder, rec)
        inventory["fonts"][s.style] = hash_of(folder / "manifest.json")
    (out / "decision.json").write_text(json.dumps(inventory, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--src", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--select", action="store_true")
    p.add_argument("--test", action="store_true")
    p.add_argument("--simple", action="store_true")
    a = p.parse_args()
    if not (a.select or a.test):
        p.error("supply --select or --test")
    if a.simple and not a.out:
        p.error("supply --out for baselines")
    src = a.src or a.root / "witness-input"
    out = a.out or a.root / "witness-mix"
    start = monotonic()
    if a.select:
        select(a.root, src, out, not a.simple)
    if a.test:
        test(a.root, src, out)
    print(round(monotonic() - start, 1), "seconds", flush=True)
