"""Cross-fit joint error localization and additive reconstruction.

Calibration includes only controls and the first auxiliary deletion on a
different group of identities. The two evaluation edits are strictly paired
with untouched candidates. No candidate-specific tuning on those images.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_audit import coordinates
from fault_net import AREA, CELL, SIDE, labels, peak
from infill_study import ARMS, GAINS, LEVELS, PRIMARY, context, finalize, propose, tune
from ink_locator import infer, load, move, params
from metrics import save_json
from omission_audit import infer as detector
from omission_audit import metrics, save_ranking
from omission_data import FOLDS, indices
from omission_net import BUDGETS, RATE, operating_points
from prepare import digest
from scipy import ndimage as ndi

PHASES = ((0, 0), (-2, -2), (-2, 2), (2, -2), (2, 2))
OBSERVATIONS = ("prior", "canonical", "shifted", "local")
STRATEGIES = (*OBSERVATIONS, "mean", "joint", "pooled")
MODES = (*STRATEGIES, PRIMARY)
VARIANTS = ("canonical", "shifted")


def forecasts(net, tiles, phases=PHASES):
    """Undo translations of *added* ink, excluding regions lost at borders."""
    if not phases or phases[0] != (0, 0) or len(set(phases)) != len(phases):
        raise ValueError("missing or repeated phase")
    x = tiles[0]
    if (
        len(tiles) != 3
        or x.shape[1:] != (128, 128)
        or any(t.dtype != np.uint8 or t.shape != x.shape for t in tiles)
    ):
        raise ValueError("incompatible views")
    denom = np.ones((128, 128), np.uint16)
    original, first = infer(net, tiles)
    total = original.copy()
    ink = first.astype(np.uint16) - x
    for dy, dx in phases[1:]:
        shifted = tuple(move(a, dy, dx) for a in tiles)
        heat, pred = infer(net, shifted)
        total += ndi.shift(
            heat, (0, 0, -dy / CELL, -dx / CELL), order=1, mode="nearest"
        )
        ink += move(pred - shifted[0], -dy, -dx)
        denom += move(np.ones_like(denom), -dy, -dx)
    merged = x + np.rint(ink / denom).astype(np.uint8)
    if (merged < x).any():
        raise ValueError("subtractive correction")
    return {"canonical": original, "shifted": total / len(phases)}, {
        "canonical": first,
        "shifted": merged,
    }


def local(before, pred):
    """Local positive ink density on the same grid as the detector."""
    if before.shape != pred.shape or before.ndim != 3 or before.shape[1:] != (128, 128):
        raise ValueError("wrong ink shape")
    out = np.zeros((len(before), 2, SIDE, SIDE), np.float32)
    for i in range(0, len(before), 64):
        sl = slice(i, i + 64)
        diff = pred[sl].astype(np.float32) - before[sl]
        if (diff < 0).any():
            raise ValueError("negative repair")
        smooth = ndi.uniform_filter(diff, size=(1, 5, 5))
        mass = smooth.reshape(len(diff), SIDE, CELL, SIDE, CELL).max((2, 4))
        out[sl, 0] = np.log1p(np.maximum(mass, 0))
    return out


def strategies(evidence, count):
    # Only unperturbed validation predictions define the scale for each model.
    if not count or any(len(a) < count for a in evidence.values()):
        raise ValueError("empty calibration")
    maps = {}
    for name in OBSERVATIONS:
        raw = evidence[name]
        q1, q2, q3 = np.quantile(peak(raw[:count]), [0.25, 0.5, 0.75])
        maps[name] = (raw - np.float32(q2)) / np.float32(max(q3 - q1, 1e-4))
    a, b, c, d = (maps[k] for k in OBSERVATIONS)
    avg = (a + b + c) / 3
    maps["mean"] = avg
    maps["joint"] = 0.65 * avg + 0.35 * d
    # Give partially overlapping cells a chance to contribute near boundaries.
    spread = ndi.maximum_filter(c, size=(1, 1, 3, 3))
    maps["pooled"] = 0.52 * avg + 0.20 * spread + 0.28 * d
    if not all(np.isfinite(y).all() for y in maps.values()):
        raise ValueError("invalid maps")
    return maps


def select(maps, source, valid):
    n = len(valid)
    answers = labels(source[:n], source[n : 2 * n])[valid]
    table = {
        k: operating_points(h[:n], h[n : 2 * n][valid], answers)
        for k, h in maps.items()
    }

    def utility(k):
        d = table[k]
        return d["grade"] + 0.6 * d["rates"][str(RATE)]["correct"] / d["perturbed"]

    return max(STRATEGIES, key=utility), table


def cache_config(root, fold, val, test):
    paths = [
        params(root, fold),
        params(root, fold).with_suffix(".json"),
        root / f"omission/paired-{fold}.npz",
        root / f"omission/paired-{fold}.json",
        root / "omission/data.json",
        root / "fault/omissions/dataset.json",
    ]
    return {
        "version": 1,
        "fold": fold,
        "files": {str(p.relative_to(root)): digest(p) for p in paths},
        "validation": val.tolist(),
        "test": test.tolist(),
        "phases": [list(p) for p in PHASES],
        "arms": list(ARMS),
        "modes": list(MODES),
        "levels": list(LEVELS),
        "gains": list(GAINS),
        "points": list(BUDGETS),
        "rate": RATE,
    }


def cache_path(root, fold):
    return root / f"ink/fold-{fold}.npz"


def cache_read(root, doc, fold):
    _, val, test = indices(doc, fold)
    p = cache_path(root, fold)
    meta = read(p.with_suffix(".json"))
    if meta["config"] != cache_config(root, fold, val, test) or meta[
        "arrays"
    ] != digest(p):
        raise ValueError("stale ink predictions")
    plan = meta["plan"]
    n = 2 * len(val) + len(ARMS) * len(test)
    with np.load(p, allow_pickle=False) as data:
        heat = {k: data[k] for k in STRATEGIES}
        pred = {k: data[k + "-ink"] for k in VARIANTS}
    if any(
        a.shape != (n, 2, SIDE, SIDE)
        or a.dtype != np.float32
        or not np.isfinite(a).all()
        for a in heat.values()
    ):
        raise ValueError("corrupt locator predictions")
    if any(a.shape != (n, 128, 128) or a.dtype != np.uint8 for a in pred.values()):
        raise ValueError("corrupt repair predictions")
    heat[PRIMARY] = heat[plan["locator"]]
    if plan["fold"] != fold or plan["proposal"] not in pred:
        raise ValueError("inconsistent ink choices")
    return test, heat, pred, plan


def estimate(root, inputs, doc, fold):
    _, val, test = indices(doc, fold)
    net, meta = load(root, fold)
    if meta["test"] != len(test) or meta["validation"] != len(val):
        raise ValueError("inconsistent split")
    valid = np.asarray(doc["eligible"][0], bool)[val]
    pairs = [("current", val), ("repeat", val), *((a, test) for a in ARMS)]
    tiles = tuple(np.concatenate([inputs[a][i][p] for a, p in pairs]) for i in range(3))
    raw, pred = forecasts(net, tiles)
    raw["prior"] = detector(root, "paired", fold)(tiles)
    raw["local"] = local(tiles[0], pred["shifted"])
    heat = strategies(raw, len(val))
    key, table = select(heat, tiles[0], valid)
    heat[PRIMARY] = heat[key]
    table[PRIMARY] = table[key]
    end = 2 * len(val)
    tuned = {k: tune(tiles[0][:end], x[:end], valid) for k, x in pred.items()}
    variant = max(VARIANTS, key=lambda k: tuned[k]["gain"])
    plan = {
        "fold": fold,
        "source": digest(params(root, fold).with_suffix(".json")),
        "epoch": meta["chosen"],
        "locator": key,
        "iqr": float(
            np.diff(np.quantile(peak(heat[key][: len(val)]), [0.25, 0.75]))[0]
        ),
        "calibration": table,
        "proposal": variant,
        "adjustment": tuned,
    }
    path = cache_path(root, fold)
    np.savez_compressed(
        path,
        **{k: heat[k] for k in STRATEGIES},
        **{k + "-ink": v for k, v in pred.items()},
    )
    save_json(
        path.with_suffix(".json"),
        {
            "config": cache_config(root, fold, val, test),
            "arrays": digest(path),
            "plan": plan,
        },
    )


def analyze(root, inputs, doc, fold):
    if not cache_path(root, fold).with_suffix(".json").is_file():
        estimate(root, inputs, doc, fold)
    test, heat, pred, plan = cache_read(root, doc, fold)
    tiles = np.concatenate([inputs[a][0][test] for a in ARMS])
    start = len(heat[PRIMARY]) - len(tiles)
    styles = {}
    for k in VARIANTS:
        p = plan["adjustment"][k]
        styles[k] = propose(tiles, pred[k][start:], p["level"], p["scale"])
    styles["selected"] = styles[plan["proposal"]]
    return test, {k: x[start:] for k, x in heat.items()}, styles, plan


def crossfit(root, inputs, doc):
    n = len(doc["fold"])
    scores = {k: np.empty((len(ARMS), n, 2, SIDE, SIDE), np.float32) for k in MODES}
    cuts = {k: {str(p): np.empty(n, np.float32) for p in BUDGETS} for k in MODES}
    methods = {
        k: {a: np.empty_like(inputs[a][0]) for a in ARMS}
        for k in (*VARIANTS, "selected")
    }
    seen = np.zeros(n, bool)
    plans = []
    start = monotonic()
    for fold in range(FOLDS):
        test, heat, styles, plan = analyze(root, inputs, doc, fold)
        if seen[test].any():
            raise ValueError("overlapping tests")
        seen[test] = True
        for k, y in styles.items():
            for a, piece in zip(ARMS, np.split(y, len(ARMS)), strict=True):
                methods[k][a][test] = piece
        for k, heatmap in heat.items():
            scores[k][:, test] = np.stack(np.split(heatmap, len(ARMS)))
            for p, out in cuts[k].items():
                out[test] = plan["calibration"][k]["rates"][p]["threshold"]
        plans.append(plan)
        print(
            fold,
            plan["locator"],
            plan["proposal"],
            round(monotonic() - start, 2),
            flush=True,
        )
    if not seen.all():
        raise ValueError("unassigned tests")
    return scores, cuts, methods, plans


def audit(root):
    rows, inputs, keep, doc = context(root)
    n = len(rows)
    scores, cuts, methods, plans = crossfit(root, inputs, doc)
    cursive = np.asarray([x["cursive"] for x in rows], bool)
    valid = keep["current"]
    answers = {a: labels(inputs["current"][0], inputs[a][0]) for a in ARMS[1:]}
    groups = {"all": np.ones(n, bool), "regular": ~cursive, "cursive": cursive}
    outcome = {}
    margins = {}
    for k, (current, omitted, repeat) in scores.items():
        table = {}
        for p, cut in cuts[k].items():
            stats = {
                name: metrics(
                    current,
                    omitted,
                    answers["omitted"],
                    keep["omitted"],
                    valid,
                    use,
                    cut,
                )
                for name, use in groups.items()
            }
            stats["different_stroke"] = metrics(
                current,
                repeat,
                answers["repeat"],
                keep["repeat"],
                valid,
                groups["all"],
                cut,
            )
            table[p] = stats
            if k in (PRIMARY, "prior", "local"):
                margins[f"{k}-{p}"] = {
                    a: peak(x) - cut for a, x in zip(ARMS, scores[k], strict=True)
                }
        outcome[k] = table
        print(k, table[str(RATE)]["all"], flush=True)
    base = scores[PRIMARY]
    matches = answers["omitted"][(np.arange(n), *coordinates(base[1]))] > 0
    widths = np.asarray([plan["iqr"] for plan in plans], np.float32)[doc["fold"]]
    if not np.all(widths > 0):
        raise ValueError("empty calibration range")
    save_ranking(
        root,
        PRIMARY,
        rows,
        doc,
        base,
        cuts[PRIMARY][str(RATE)],
        widths,
        matches,
        answers["omitted"].sum((1, 2, 3)) >= AREA,
        destination="ink",
        primary=PRIMARY,
    )
    finalize(
        root,
        rows,
        inputs,
        keep,
        methods,
        margins,
        plans,
        "ink",
        {
            "ranking": digest(root / "ink/gj.json"),
            "phases": PHASES,
            "locations": outcome,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--cache", type=int, nargs="+", choices=range(FOLDS))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.cache:
        _, inputs, _, doc = context(a.root)
        for fold in a.cache:
            estimate(a.root, inputs, doc, fold)
            test, _, _, plan = cache_read(a.root, doc, fold)
            print(
                fold,
                len(test),
                plan["locator"],
                plan["proposal"],
                plan["adjustment"],
                flush=True,
            )
    else:
        audit(a.root)
