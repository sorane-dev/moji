"""Blind challenge for restoring a shortened or extended KAGE segment.

Fit on validation MJ and one half of the calibration GJ controls. Use the
other half to cap false changes per *glyph*, rather than per endpoint.
Search every visible candidate before consulting any trial answer.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from extent_data import EM, GROUP, MIN_LENGTH, challenge, experiment, replace
from extent_net import MODES
from extent_sites import TRIALS, path, read_sites
from fault_net import threshold
from join_study import BUDGETS
from metrics import save_json
from prepare import digest
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)
from terminal_data import source

RATE = 0.005
EXPLORE = 0.025
SEED = 158038
MIN_SHIFT = 3.0
TRAIN = (
    "validation",
    "validation-short",
    "validation-fine",
    "validation-long",
    "peer",
    "peer-mixed",
)
HELD = (
    "test-mixed",
    "confirm-short",
    "reserve512-long",
    "peer-short",
    "peer-fine",
    "peer-long",
)
VARIANTS = ("probability", "learned", "regress", "match")


def splits(rows, part):
    n = len(rows)
    if part == "peer":
        groups = np.asarray([int(r["id"][2:]) % 10 for r in rows])
        active = groups % 5 == 0
        if not np.array_equal(active, [r["partition"] == "cal" for r in rows]):
            raise ValueError("wrong peer partition")
        return groups == 0, groups == 5, ~active
    empty = np.zeros(n, bool)
    return (~empty, empty, empty) if part == "validation" else (empty, empty, ~empty)


def observed(root, key, part):
    return read_sites(root, key, part)


def trial(root, part, cache):
    """This is the only alignment of observed inputs with hidden answers."""
    master, label = experiment(part)
    rows, programs, _, _ = source(root, master)
    lines, keys = (
        challenge(programs, label) if label else (programs, [None] * len(rows))
    )
    info = cache["info"]
    gid, k = info[:, :2].astype(int).T
    targets = np.full((len(info), 2), np.nan)
    changed = np.zeros(len(rows), bool)
    for j, (i, m) in enumerate(zip(gid, k, strict=True)):
        key = keys[i]
        if key is not None and m == key[0]:
            _, endpoint, y, delta = key
            targets[j, endpoint] = y
            changed[i] = True
            if abs(info[j, 4 + endpoint] - y - delta) > 1.0e-5:
                raise ValueError("misaligned degraded endpoint")
    if changed.sum() != sum(r is not None for r in keys) or len(lines) != len(rows):
        raise ValueError("omitted a correctable pen")
    return rows, programs, lines, changed, targets


def possible(info, pos, valid):
    old = info[:, 4:]
    return (
        valid[:, None]
        & (pos >= 0)
        & (pos <= EM)
        & (np.abs(pos - old) >= MIN_SHIFT)
        & ((pos - old[:, ::-1]) * np.array([-1.0, 1.0]) >= MIN_LENGTH + 0.05)
    )


def learn(root, key):
    x = []
    delta = []
    stats = {}
    for part in TRAIN:
        data = observed(root, key, part)
        rows, _, _, _, target = trial(root, part, data)
        mask = splits(rows, experiment(part)[0])[0]
        info, valid, pos = data["info"], data["valid"], data["pos"]
        # Only visible deviations are actionable. Do not duplicate all intact
        # endpoints of a training glyph after each synthetic perturbation.
        take = possible(info, pos, valid) & mask[info[:, 0].astype(int), None]
        x.append(data["x"][take])
        delta.append((target - pos)[take])
        stats[part] = {
            "examples": int(take.sum()),
            "positives": int(np.isfinite(delta[-1]).sum()),
            "glyphs": int(mask.sum()),
        }
    X = np.concatenate(x)
    y = np.concatenate(delta)
    keep = np.abs(y) <= 5.0
    if len(X) < 100 or keep.sum() < 20:
        raise ValueError("empty detector calibration")
    classifier = HistGradientBoostingClassifier(
        max_iter=142,
        max_leaf_nodes=13,
        min_samples_leaf=13,
        learning_rate=0.06,
        early_stopping=False,
        l2_regularization=1.5,
        random_state=SEED,
    )
    classifier.fit(X, keep)
    adjust = HistGradientBoostingRegressor(
        loss="absolute_error",
        max_iter=75,
        max_leaf_nodes=7,
        min_samples_leaf=18,
        learning_rate=0.06,
        early_stopping=False,
        l2_regularization=1.0,
        random_state=SEED + 1,
    )
    adjust.fit(X[keep], y[keep])
    return (classifier, adjust), stats


def snap(pos, links, shift):
    """Reconnect to a nearby existing node if the localized endpoint agrees."""
    out = pos + shift
    taken = np.zeros(pos.shape, bool)
    for k, limit in enumerate((2.9, 2.0, 1.2)):
        coord = pos + links[:, :, k]
        close = (~taken) & (np.abs(out - coord) <= limit)
        out = np.where(close, coord, out)
        taken |= close
    return out


def alternatives(data, models):
    ok = possible(data["info"], data["pos"], data["valid"])
    prob = np.where(ok, data["score"], -np.inf)
    score = np.full(prob.shape, -np.inf)
    shift = np.zeros(prob.shape)
    if ok.any():
        x = data["x"][ok]
        score[ok] = models[0].decision_function(x)
        shift[ok] = np.clip(models[1].predict(x), -3, 3)
    pos = data["pos"]
    return {
        "probability": (prob, pos),
        "learned": (score, pos),
        "regress": (score, pos + shift),
        "match": (score, snap(pos, data["links"], shift)),
    }


def leaders(n, info, values):
    output = {}
    for name, (scores, points) in values.items():
        cells = np.round(points, 1)
        ok = possible(info, cells, np.ones(len(info), bool)) & np.isfinite(scores)
        best = np.full(n, -np.inf)
        winner = np.full(n, -1, int)
        available = np.flatnonzero(ok)
        gid = info[available // 2, 0].astype(int)
        clean = scores.ravel()[available]
        np.maximum.at(best, gid, clean)
        # Ties are deterministic in pen order.
        chosen = best[gid] == clean
        if chosen.any():
            u, first = np.unique(gid[chosen], return_index=True)
            winner[u] = available[chosen][first]
        output[name] = (best, winner, cells)
    return output


def restore(lines, info, top, cut):
    scores, which, coords = top
    out = lines.copy()
    for i in np.flatnonzero(scores > cut):
        j, k = divmod(which[i], 2)
        if j < 0 or info[j, 0] != i:
            raise ValueError("wrong proposal identity")
        out[i] = replace(out[i], int(info[j, 1]), k, coords[j, k])
    return out


def table(scores, mask):
    # Non-actionable glyphs count towards the denominator even though
    # they have no finite best model score.
    values = np.where(np.isfinite(scores[mask]), scores[mask], -1.0e6)
    if not len(values):
        raise ValueError("empty calibration cohort")
    return {str(rate): threshold(values, rate) for rate in BUDGETS}


def assess(active, changed, target, info, choice, controls, cut):
    best, idx, positions = choice
    which = np.maximum(idx, 0)
    truth = target.ravel()[which]
    errors = np.abs(positions.ravel()[which] - truth)
    previous = np.abs(info[:, 4:].ravel()[which] - truth)
    mask = active & changed
    attempted = (best > cut) & mask
    located = attempted & np.isfinite(truth)
    improved = located & (errors < previous - 1.0e-5)
    exact = located & (errors <= 1.0e-5)
    return {
        "threshold": cut,
        "glyphs": int(active.sum()),
        "damaged": int(mask.sum()),
        "false_letters": int(np.sum((controls[0] > cut) & active)),
        "chosen": int(attempted.sum()),
        "correct_end": int(located.sum()),
        "improved": int(improved.sum()),
        "exact": int(exact.sum()),
        "within2": int(np.sum(located & (errors <= 2.00001))),
        "within5": int(np.sum(located & (errors <= 5.00001))),
        "bad": int((attempted & ~improved).sum()),
        "abstained": int((mask & ~attempted).sum()),
        "residual": float(np.median(errors[located])) if located.any() else None,
    }


def prepared(root, key, part, models):
    sites = observed(root, key, part)
    n = read(path(root, part, key).with_suffix(".json"))["ids"]
    pool = alternatives(sites, models)
    top = leaders(n, sites["info"], pool)
    del sites["x"]
    return sites, top


def config(root, key):
    return {
        "mode": key,
        "seed": SEED,
        "min_shift": MIN_SHIFT,
        "budgets": list(BUDGETS),
        "rate": RATE,
        "data": {p: digest(path(root, p, key).with_suffix(".json")) for p in TRIALS},
    }


def report(root, key):
    p = root / GROUP / key / "blind.json"
    data = read(p)
    if data["source"] != config(root, key):
        raise ValueError("stale endpoint audit")
    return data


def run(root, key):
    start = monotonic()
    models, stats = learn(root, key)
    print(key, "data", stats, flush=True)
    controls = {}
    results = {}
    for part in ("peer", "test", "confirm", "reserve512", "gj"):
        cache, top = prepared(root, key, part, models)
        controls[part] = top
        if part == "peer":
            rows = source(root, part)[0]
            fit, cal, hold = splits(rows, part)
            cuts = {name: table(t[0], cal) for name, t in top.items()}
            totals = {
                "fit": int(fit.sum()),
                "cal": int(cal.sum()),
                "held": int(hold.sum()),
            }
        elif part == "gj":
            results["gj"] = {
                name: {str(r): int(np.sum(t[0] > cuts[name][str(r)])) for r in BUDGETS}
                for name, t in top.items()
            }
            print("catalogue flags", results["gj"], flush=True)
    for part in HELD:
        cache, chosen = prepared(root, key, part, models)
        master, _ = experiment(part)
        rows, _, _, changed, targets = trial(root, part, cache)
        active = splits(rows, master)[2]
        tests = {}
        for name, selection in chosen.items():
            tests[name] = {
                str(r): assess(
                    active,
                    changed,
                    targets,
                    cache["info"],
                    selection,
                    controls[master][name],
                    cuts[name][str(r)],
                )
                for r in BUDGETS
            }
        results[part] = tests
        print(
            key,
            part,
            tests["match"][str(RATE)],
            round(monotonic() - start, 1),
            flush=True,
        )
    save_json(
        root / GROUP / key / "blind.json",
        {
            "source": config(root, key),
            "fit": stats,
            "partition": totals,
            "thresholds": cuts,
            "tests": results,
        },
    )


def known(root, key, part, variant, rate):
    """Materialize the selected outputs for independent compiled-font checks."""
    record = report(root, key)
    models, _ = learn(root, key)
    cache, chosen = prepared(root, key, part, models)
    rows, clean, damaged, changed, _targets = trial(root, part, cache)
    original, _ = experiment(part)
    active = splits(rows, original)[2]
    test = record["tests"][part][variant][str(rate)]
    top = chosen[variant]
    out = restore(damaged, cache["info"], top, test["threshold"])
    ids = np.flatnonzero(changed & active)
    actual = sum(out[i] == clean[i] for i in ids)
    if (
        len(ids) != test["damaged"]
        or sum(out[i] != damaged[i] for i in ids) != test["chosen"]
    ):
        raise ValueError("changed predictions")
    return (
        [rows[i] for i in ids],
        [[p[i] for i in ids] for p in (clean, damaged, out)],
        actual,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("key", choices=MODES)
    a = p.parse_args()
    run(a.root, a.key)
