"""Restore a deliberately omitted stroke with an external, imperfect guide.

Each fold has its own GPU checkpoints, calibration glyphs, detector and test
identities. No target, stroke position or candidate identifier enters the
inference call. The intact control means 'as received', not 'known correct'.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from detail_eval import model, phase_average
from fault_audit import read_omissions
from fault_net import AREA, labels, peak, threshold
from infill_data import GUIDES, folder, verify
from metrics import save_json
from omission_audit import infer as detector
from omission_audit import subset
from omission_data import FOLDS, indices, open_data
from omission_net import BUDGETS, RATE, evidence
from prepare import digest
from scipy import ndimage as ndi

EPOCHS = (2, 4, 6, 8)
# A conservative additive update cannot erase ink on the original.
LEVELS = (16, 48, 80, 112, 144)
GAINS = (0.8, 1.0, 1.25)
ARMS = ("current", "omitted", "repeat")
MODES = (*GUIDES, "average")
BASELINE = "locator"
PRIMARY = "combined"
CHUNK = 48


def context(root):
    rows, data, masks, doc = open_data(root)
    current, alternate = evidence(data, masks, np.arange(len(rows)))
    challenge, info = read_omissions(root, data)
    valid = np.asarray(doc["valid"])
    if set(info["clipped"]) != set(np.flatnonzero(~valid)):
        raise ValueError("originals and test deletions were clipped differently")
    visible = labels(current[0], challenge[0]).sum((1, 2, 3)) >= AREA
    distinct = np.asarray(info["stroke"]) != np.asarray(doc["indices"][0])
    keep = {
        "current": valid,
        "omitted": valid & visible,
        "repeat": valid & distinct & np.asarray(doc["eligible"][0]),
    }
    inputs = {"current": current, "omitted": challenge, "repeat": alternate}
    return rows, inputs, keep, doc


def net(root, fold, key, epoch, n):
    if key not in GUIDES or epoch not in EPOCHS:
        raise ValueError("invalid inpainting checkpoint")
    dest = folder(root, fold)
    path = dest / f"net-{key}"
    history = read(path / "training.json")
    m = history[epoch - 1]
    checkpoints = root / f"damage/net-{key}/epoch-012.bpk"
    files = {
        "input": dest / "edited.raw",
        "guide": dest / f"{key}.raw",
        "target": dest / "target.raw",
        "emphasis": dest / "emphasis.raw",
        "initial": checkpoints,
    }
    if (
        m["pairs"] != n
        or m["epoch"] != epoch
        or m["seed"] != 2357 + fold
        or not m["detail"]
        or m["size"] != 128
        or any(Path(m[k]).resolve() != p.resolve() for k, p in files.items())
    ):
        raise ValueError("wrong fold or training data")
    return model(path, epoch)


def propose(before, pred, level, gain):
    """A high confidence core admits surrounding residuals at their own opacity."""
    if (
        before.shape != pred.shape
        or before.ndim != 3
        or before.dtype != np.uint8
        or pred.dtype != np.uint8
        or not 0 <= level < 255
        or not np.isfinite(gain)
        or gain <= 0
    ):
        raise ValueError("invalid proposal inputs")
    delta = np.maximum(0, pred.astype(np.int16) - before)
    core = delta > level
    nearby = ndi.maximum_filter(core, size=(1, 3, 3))
    allowed = core | (nearby & (delta > level * 0.25))
    value = before + np.where(allowed, np.rint(gain * delta), 0)
    return np.minimum(255, value).astype(np.uint8)


def absolute(y, x):
    if x.shape != y.shape or x.ndim != 3 or y.dtype != np.uint8 or x.dtype != np.uint8:
        raise ValueError("expected parallel uint8 tiles")
    return np.abs(x.astype(np.int16) - y).sum((1, 2))


def improvement(clean, x, y, baseline):
    """Compare total absolute ink error including edits to held-back controls."""
    if x.shape != clean.shape or y.shape != x.shape or baseline.shape != x.shape:
        raise ValueError("misaligned controls")
    before = int(absolute(clean, x).sum())
    if before == 0:
        raise ValueError("empty challenge")
    after = int(absolute(clean, y).sum())
    intact = int(absolute(clean, baseline).sum())
    return {
        "gain": 1 - (after + intact) / before,
        "recovery": 1 - after / before,
        "intact": intact / before,
    }


def tune(source, pred, eligible):
    # Order is paired originals then validation omissions. Perturbed cases
    # without a visible edit are excluded, as are their partners.
    a, b = np.split(source, 2)
    c, d = np.split(pred, 2)
    a, b, c, d = (x[eligible] for x in (a, b, c, d))
    original = np.concatenate([a, b])
    estimate = np.concatenate([c, d])
    trials = []
    for level in LEVELS:
        base = propose(original, estimate, level, 1.0)
        delta = base.astype(np.int16) - original
        for gain in GAINS:
            output = np.minimum(255, original + np.rint(delta * gain)).astype(np.uint8)
            ctrl, test = np.split(output, 2)
            stats = improvement(a, b, test, ctrl)
            trials.append({"level": level, "scale": gain, **stats})
    return max(trials, key=lambda r: r["gain"])


def predict(spec, key, batches):
    if key not in GUIDES:
        raise ValueError("unknown reference grid")
    return phase_average(spec, batches[0], batches[1 if key == "ref" else 2])


def evaluate(root, doc, inputs, fold, key):
    """Choose a checkpoint on calibration alone. Infer all controls in one call."""
    start = monotonic()
    dest = folder(root, fold)
    n = verify(root, fold, doc)
    _, val, test = indices(doc, fold)
    study = tuple(
        np.concatenate([inputs[arm][k][val] for arm in ("current", "repeat")])
        for k in range(3)
    )
    valid = np.asarray(doc["eligible"][0])[val]
    table = []
    for epoch in EPOCHS:
        spec = net(root, fold, key, epoch, n)
        trial = predict(spec, key, study)
        perf = tune(study[0], trial, valid)
        table.append({"epoch": epoch, "model": spec["sha256"], **perf})
        if max(table, key=lambda x: x["gain"])["epoch"] == epoch:
            chosen = spec
            train = trial
        print(fold, key, epoch, perf, round(monotonic() - start, 2), flush=True)
    winner = max(table, key=lambda x: x["gain"])
    if winner["model"] != chosen["sha256"]:
        raise ValueError("unexpected selection")
    batch = tuple(
        np.concatenate([inputs[arm][i][test] for arm in ARMS]) for i in range(3)
    )
    pred = predict(chosen, key, batch)
    path = dest / f"pred-{key}.npz"
    np.savez_compressed(path, calibration=train, heldout=pred)
    record = {
        "data": digest(dest / "data.json"),
        "challenge": digest(root / "fault/omissions/dataset.json"),
        "validation": val.tolist(),
        "test": test.tolist(),
        "arms": list(ARMS),
        "model": winner,
        "trials": table,
        "predictions": digest(path),
    }
    save_json(path.with_suffix(".json"), record)


def cached(root, fold, key, val, test):
    dest = folder(root, fold)
    path = dest / f"pred-{key}.npz"
    info = read(path.with_suffix(".json"))
    winner = info["model"]
    spec = model(dest / f"net-{key}", winner["epoch"])
    if (
        info["data"] != digest(dest / "data.json")
        or info["predictions"] != digest(path)
        or info["challenge"] != digest(root / "fault/omissions/dataset.json")
        or info["validation"] != val.tolist()
        or info["test"] != test.tolist()
        or info["arms"] != list(ARMS)
        or winner["model"] != spec["sha256"]
        or winner != max(info["trials"], key=lambda x: x["gain"])
    ):
        raise ValueError("inconsistent predictions")
    with np.load(path, allow_pickle=False) as arrays:
        return arrays["calibration"], arrays["heldout"], info


def average(pred):
    a, b = (pred[k] for k in GUIDES)
    return ((a.astype(np.uint16) + b + 1) // 2).astype(np.uint8)


def density(x, y):
    if x.shape != y.shape or x.ndim != 3 or x.dtype != np.uint8 or y.dtype != np.uint8:
        raise ValueError("expected 128px tiles")
    result = []
    for i in range(0, len(x), CHUNK):
        k = slice(i, i + CHUNK)
        delta = np.maximum(0, y[k].astype(np.float32) - x[k])
        smooth = ndi.uniform_filter(delta, size=(1, 5, 5))
        result.append(smooth.max(axis=(1, 2)))
    return np.concatenate(result)


def standardized(train, test, n):
    """Only the first n calibration samples are unperturbed controls."""
    q = np.quantile(train[:n], [0.25, 0.50, 0.75])
    unit = max(q[2] - q[0], 1e-4)
    return (train - q[1]) / unit, (test - q[1]) / unit


def scoring(loc, energy, n):
    a, b = standardized(*loc, n)
    c, d = standardized(*energy, n)
    return {
        BASELINE: (a, b),
        "mass": (c, d),
        PRIMARY: (a + np.log1p(np.maximum(c, 0)), b + np.log1p(np.maximum(d, 0))),
    }


def crossfit(root, doc, inputs):
    n = len(inputs["current"][0])
    summaries = []
    methods = {
        k: {arm: np.empty_like(inputs[arm][0]) for arm in ARMS}
        for k in (*MODES, "selected")
    }
    margins = {}
    seen = np.zeros(n, bool)
    for fold in range(FOLDS):
        _, val, test = indices(doc, fold)
        if np.any(seen[test]):
            raise ValueError("repeated test identity")
        seen[test] = True
        valid = np.asarray(doc["eligible"][0])[val]
        base = np.concatenate([inputs[arm][0][val] for arm in ("current", "repeat")])
        test_x = np.concatenate([inputs[arm][0][test] for arm in ARMS])
        cal, hold, tuned, source = {}, {}, {}, {}
        for k in GUIDES:
            cal[k], hold[k], info = cached(root, fold, k, val, test)
            tuned[k] = info["model"]
            source[k] = digest(folder(root, fold) / f"pred-{k}.json")
        cal["average"] = average(cal)
        hold["average"] = average(hold)
        tuned["average"] = tune(base, cal["average"], valid)
        key = max(MODES, key=lambda k: tuned[k]["gain"])
        for mode in methods:
            choice = key if mode == "selected" else mode
            params = tuned[choice]
            trial = propose(test_x, hold[choice], params["level"], params["scale"])
            for arm, x in zip(ARMS, np.split(trial, len(ARMS)), strict=True):
                methods[mode][arm][test] = x
        net_fn = detector(root, "paired", fold)
        a = np.concatenate(
            [peak(net_fn(subset(inputs[arm], val))) for arm in ("current", "repeat")]
        )
        b = np.concatenate([peak(net_fn(subset(inputs[arm], test))) for arm in ARMS])
        signals = scoring(
            (a, b), (density(base, cal[key]), density(test_x, hold[key])), len(val)
        )
        cuts = {}
        for gate, (neg, pos) in signals.items():
            cuts[gate] = {}
            for rate in BUDGETS:
                cut = threshold(neg[: len(val)], rate)
                cuts[gate][str(rate)] = cut
                label = f"{gate}-{rate}"
                record = margins.setdefault(
                    label, {arm: np.empty(n, np.float64) for arm in ARMS}
                )
                for arm, q in zip(ARMS, np.split(pos, len(ARMS)), strict=True):
                    record[arm][test] = q - cut
        summaries.append(
            {
                "fold": fold,
                "selection": key,
                "checkpoints": source,
                "params": tuned,
                "locator": digest(root / f"omission/paired-{fold}.json"),
                "cuts": cuts,
            }
        )
        print(fold, key, tuned[key], "at", cuts[PRIMARY], flush=True)
    if not np.all(seen):
        raise ValueError("not all held out")
    return methods, margins, summaries


def summarize(clean, initial, prediction, group, margin=None):
    """Positive/negative ink, error recovery and unchanged outputs are distinct."""
    if not group.any() or group.shape != (len(initial),) or group.dtype != bool:
        raise ValueError("no controls selected")
    use = np.ones(len(initial), bool) if margin is None else margin > 0
    valid = group & use
    before = absolute(clean, initial)
    after = before.copy()
    after[use] = absolute(clean[use], prediction[use])
    applied = valid & (absolute(prediction, initial) > 0)
    outside = 0
    mass = 0
    for k in np.array_split(np.flatnonzero(applied), 1 + int(applied.sum()) // CHUNK):
        d = prediction[k].astype(np.int16) - initial[k]
        area = clean[k] != initial[k]
        mass += int(np.abs(d).sum())
        outside += int(np.abs(d[~area]).sum())
    total = int(before[group].sum())
    final = int(after[group].sum())
    return {
        "n": int(group.sum()),
        "flagged": int(valid.sum()),
        "changed": int(applied.sum()),
        "improved": int((group & (after < before)).sum()),
        "worse": int((group & (after > before)).sum()),
        "half": int((group & (before > 0) & (2 * after <= before)).sum()),
        "gain": 1 - final / total if total else None,
        "initial": total,
        "error": final,
        "edit_mass": mass,
        "outside": outside,
    }


def audit(root, rows, inputs, keep, doc):
    methods, margins, plans = crossfit(root, doc, inputs)
    finalize(root, rows, inputs, keep, methods, margins, plans, "infill")


def finalize(root, rows, inputs, keep, methods, margins, plans, name, metadata=None):
    if "selected" not in methods or f"{PRIMARY}-{RATE}" not in margins:
        raise ValueError("missing primary policy")
    clean = inputs["current"][0]
    groups = {
        "known": keep["omitted"],
        "repeat": keep["repeat"],
        "current": keep["current"],
    }
    cursive = np.asarray([r["cursive"] for r in rows], bool)
    results = {}
    for mode in [*methods, *margins]:
        out = methods[mode] if mode in methods else methods["selected"]

        cuts = margins.get(mode)

        def stats(arm, group, output=out, margin=cuts):
            return summarize(
                clean,
                inputs[arm][0],
                output[arm],
                group,
                None if margin is None else margin[arm],
            )

        summary = {
            k: stats("omitted" if k == "known" else k, v) for k, v in groups.items()
        }
        for key, which in (("regular", ~cursive), ("cursive", cursive)):
            summary[key] = stats("omitted", groups["known"] & which)
        results[mode] = summary
        x = summary["known"]
        print(
            mode,
            x["changed"],
            x["improved"],
            x["worse"],
            round(x["gain"], 5),
            "controls",
            summary["current"]["changed"],
            flush=True,
        )
    folder = root / name
    scores = folder / "scores.npz"
    np.savez_compressed(
        scores, **{k: np.stack([v[a] for a in ARMS]) for k, v in margins.items()}
    )
    hashes = {}
    for arm, ink in methods["selected"].items():
        p = folder / f"proposal-{arm}.raw"
        ink.tofile(p)
        hashes[arm] = digest(p)
    report = {
        "plan": plans,
        "predictions": hashes,
        "order": [r["id"] for r in rows],
        "scores": digest(scores),
        "data": digest(root / "omission/data.json"),
        "challenge": digest(root / "fault/omissions/dataset.json"),
        "results": results,
        "primary": f"{PRIMARY}-{RATE}",
        "arms": list(ARMS),
    }
    if metadata is not None:
        report["evidence"] = metadata
    save_json(folder / "report.json", report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--stage", choices=("infer", "audit", "both"), default="both")
    p.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    p.add_argument("--guides", nargs="+", choices=GUIDES, default=GUIDES)
    a = p.parse_args()
    torch.set_num_threads(1)
    rows, inputs, keep, doc = context(a.root)
    if a.stage != "audit":
        for key in a.guides:
            for fold in a.folds:
                evaluate(a.root, doc, inputs, fold, key)
    if a.stage != "infer":
        audit(a.root, rows, inputs, keep, doc)
