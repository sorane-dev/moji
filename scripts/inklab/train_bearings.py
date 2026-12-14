"""Fit optical spacing with all 38 query kana withheld.

Use groups of font families for tuning. Seven extra faces, including
paired BIZ UD/UDP font files, never enter hyperparameter selection.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from metrics import interval
from bearings import baseline, describe, learn, linear, raw, safe
from bearings_data import TRAIN, TEST, QUERY, PROBES, group, read, reserved
from print_data import KANA
from sources import ROOT, hash_of

SEEN = "".join(c for c in KANA if not reserved(c))
TRIALS = ["full", "bbox", "generic", "calibrated", "safe"]


def find(letters):
    return np.array([KANA.index(c) for c in letters], int)


def features(root, names):
    content = {}
    for name in names:
        with read(root, name) as d:
            ink = d["ink"]
            axis = []
            for j in (0, 1):
                valid = d["have"][j]
                if not np.all(valid[find(PROBES + QUERY)]):
                    axis.append(None)
                    continue
                x, u = describe(ink[j], KANA, j == 1)
                axis.append((x, u, d["adjust"][j], valid, d["exact"][j]))
        content[name] = axis
    return content


def subset(bank, order, j):
    members = []
    for name in order:
        value = bank[name][j]
        if not value:
            continue
        x, u, y, valid, _ = value
        sel = np.flatnonzero(np.isin(np.array(list(KANA)), list(SEEN)) & valid)
        members.append((group(name), x[sel], u[sel], y[sel]))
    return members


def costs(y, t):
    dif = y - t
    total = abs(dif.sum(-1)).mean()
    edge = abs(dif).mean()
    # The pair gap before any additional kern is the sum of two facing
    # sidebearings. Count each possible ordered pair once.
    pairs = dif[:, 1, None] + dif[None, :, 0]
    return dict(
        advance=float(total),
        edge=float(edge),
        pair=float(abs(pairs).mean()),
        bias=float(dif.sum(-1).mean()),
        tail=float(np.quantile(abs(pairs), 0.95)),
    )


def predict(model, line, ix, refs, params):
    x, u, y, _, _ = line
    support = x[refs], u[refs], y[refs]
    fitted = raw(model, x[ix], u[ix], support, params["kernel"], params["shrink"])
    return dict(
        full=np.zeros_like(y[ix]),
        bbox=baseline(x[ix], support),
        generic=linear(model, x[ix]),
        calibrated=fitted,
        safe=safe(x[ix], fitted),
    )


def select(bank, j):
    names = list(bank)
    families = sorted(set(map(group, names)))
    support = find(PROBES)
    rest = find("".join(c for c in SEEN if c not in PROBES))
    results = []
    for penalty in (2.0, 12.0, 60.0, 320.0, 1250.0):
        fits = []
        for fam in families:
            train = subset(bank, [n for n in names if group(n) != fam], j)
            model = learn(train, penalty)
            test = [bank[n][j] for n in names if group(n) == fam and bank[n][j]]
            fits.append((fam, model, test))
        for kernel in ["flat", "rim", "shared"]:
            for shrink in (0.28, 1.4, 5.0, 17.0):
                series = []
                for fam, model, test in fits:
                    evals = []
                    for line in test:
                        ix = rest[line[3][rest]]
                        x, u, y, _, _ = line
                        ref = x[support], u[support], y[support]
                        shape = safe(x[ix], raw(model, x[ix], u[ix], ref, kernel, shrink))
                        score = costs(shape, y[ix])
                        evals.append(score["pair"] + 0.25 * score["advance"])
                    series.append(float(np.mean(evals)))
                results.append(
                    dict(
                        penalty=penalty,
                        kernel=kernel,
                        shrink=shrink,
                        by_group=series,
                        objective=float(np.mean(series)),
                    )
                )
    results.sort(key=lambda item: item["objective"])
    return results


def fit(root):
    folder = root / "bearings"
    folder.mkdir(exist_ok=True)
    info = json.loads((root / "bearings-data/config.json").read_text())
    bank = features(root, TRAIN)
    params = []
    models = []
    for j in [0, 1]:
        candidates = select(bank, j)
        (folder / f"choices-{j}.json").write_text(json.dumps(candidates, indent=1) + "\n")
        params.append(candidates[0])
        models.append(learn(subset(bank, TRAIN, j), params[-1]["penalty"]))
        print("fit", j, params[-1], flush=True)
    path = folder / "weights.npz"
    np.savez(path, **{k: np.stack([m[k] for m in models]) for k in models[0]})
    active = [n for n in TRAIN if any(bank[n])]
    config = dict(
        parameters=params,
        sha=hash_of(path),
        training=active,
        letters=SEEN,
        probes=PROBES,
        sources={n: info["files"][n] for n in active},
    )
    (folder / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=1) + "\n")
    return models, params


def evaluate(root, models, params):
    folder = root / "bearings-test"
    folder.mkdir(exist_ok=True)
    refs = find(PROBES)
    ix = find(QUERY)
    assert not set(QUERY) & set(SEEN) and not set(TRAIN) & set(TEST)
    bank = features(root, TEST)
    results = {}
    for name, axes in bank.items():
        outputs = []
        scores = {}
        for j, key in enumerate(["h", "v"]):
            pred = predict(models[j], axes[j], ix, refs, params[j])
            y = axes[j][2][ix]
            exact = axes[j][-1][ix]
            records = {k: costs(v, y) for k, v in pred.items()}
            if exact.any():
                for k, v in pred.items():
                    records[k]["exact"] = costs(v[exact], y[exact])
            records["n"] = len(y)
            records["same"] = int(exact.sum())
            scores[key] = records
            outputs.append(dict(actual=y, exact=exact, **pred))
        np.savez(
            folder / (name + ".npz"), **{k: np.stack([q[k] for q in outputs]) for k in outputs[0]}
        )
        results[name] = scores
    groups = sorted(set(map(group, TEST)))
    blocks = {g: [n for n in TEST if group(n) == g] for g in groups}

    def means(keys, axis):
        return {
            mode: {
                k: float(np.mean([results[n][axis][mode][k] for n in keys]))
                for k in ("advance", "edge", "pair", "bias", "tail")
            }
            for mode in TRIALS
        }

    combined = {}
    for key in ("h", "v"):
        means_by = {fam: means(names, key) for fam, names in blocks.items()}
        out = {}
        for mode in TRIALS:
            out[mode] = {}
            for metric in ("advance", "edge", "pair", "bias", "tail"):
                value = np.array([m[mode][metric] for m in means_by.values()])
                out[mode][metric] = float(value.mean())
            print(
                key,
                mode,
                *(round(out[mode][k], 3) for k in ("advance", "edge", "pair", "bias", "tail")),
                flush=True,
            )
        deltas = {}
        for ctrl in ("full", "bbox", "generic", "calibrated"):
            diff = [m["safe"]["pair"] - m[ctrl]["pair"] for m in means_by.values()]
            deltas[ctrl] = [float(np.mean(diff)), *interval(diff)]
        combined[key] = dict(families=means_by, macro=out, contrast=deltas)
    config = dict(
        test=TEST, query=QUERY, probes=PROBES, groups=blocks, measures=results, summary=combined
    )
    (folder / "summary.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
    return config


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    model, settings = fit(args.root)
    evaluate(args.root, model, settings)
