"""Compare the best displaced axis with the best displaced oblique line.

Both hypotheses have the same search radius and degrees of freedom. The
likelihood floor makes crossing strokes less influential. Decide abstention
using the calibration partition of the peer group, before opening its other
four fifths or the actual catalogue.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fault_net import threshold
from metrics import save_json
from peer_data import load as peer_rows
from prepare import digest
from stem_data import FRACTIONS, PROBES, ROOT, STEP, dataset
from stem_net import DIST, RANGE, VIEWS, labels, load, location_stats, predict

MODES = (*VIEWS, "mean")
GRID = np.arange(-16.0, 16.01, 0.25)
MAX_ERROR = 2.0
FLOOR = 0.002
HELD = ("test", "confirm", "reserve512")
RATES = (0.0, 0.01, 0.025, 0.05)
RATE = 0.0


def fit(loglik, measurements):
    if (
        measurements.shape != (len(loglik), 7)
        or loglik.shape[1:] != (PROBES, len(DIST))
        or not np.isfinite(loglik).all()
    ):
        raise ValueError("unaligned centre likelihoods")
    span = measurements[:, 6] - measurements[:, 5]
    midpoint = measurements[:, 5] + span / 2
    envelope = np.logaddexp(loglik, np.log(FLOOR))
    spread = span[:, None] * (FRACTIONS - 0.5)
    options = []
    for slope in (np.zeros_like(spread), spread):
        # Both models can search for a global offset. The narrower one
        # cannot win solely by having more usable sample points.
        level = slope[:, :, None] + GRID
        place = np.clip(level / STEP + RANGE, 0, len(DIST) - 1)
        a = np.minimum(place.astype(int), len(DIST) - 2)
        frac = place - a
        value = (
            np.take_along_axis(envelope, a, axis=2) * (1 - frac)
            + np.take_along_axis(envelope, a + 1, axis=2) * frac
        )
        value = np.where(abs(level) <= DIST[-1], value, np.log(FLOOR))
        usable = np.abs(GRID) <= np.minimum(12.0, np.abs(span) / 2 + 3.0)[:, None]
        # Give more weight to the first and last thirds of a stroke when
        # separating displaced obliques from genuinely axial stems.
        likelihood = value.mean(1)
        stable = np.where(usable, likelihood, -np.inf)
        best = stable.argmax(1)
        options.append((midpoint + GRID[best], stable.max(1)))
    (position, straight), (_, tilted) = options
    return np.column_stack((position, straight - tilted, straight, tilted))


def decide(outputs, info):
    if info.shape[1] != 7:
        raise ValueError("labels are not permitted")
    pred = {
        **outputs,
        "mean": np.logaddexp(outputs["pair"], outputs["guide"]) - np.log(2.0),
    }
    return {
        k: np.concatenate(
            [fit(v[j : j + 192], info[j : j + 192]) for j in range(0, len(v), 192)]
        )
        for k, v in pred.items()
    }


def rate(info, table, keep, cut):
    expected = info[:, 9] > 0
    alarm = (table[:, 1] > cut) & keep
    positive = expected & keep
    hit = positive & alarm
    error = np.abs(table[:, 0] - info[:, 7])
    near = hit & (error <= MAX_ERROR)
    close = hit & (error <= 1)
    return {
        "positive": int(positive.sum()),
        "intact": int((~expected & keep).sum()),
        "switched": int(hit.sum()),
        "false": int((alarm & ~expected).sum()),
        "near": int(near.sum()),
        "close": int(close.sum()),
        "misplaced": int((hit & ~near).sum()),
        "cut": float(cut),
    }


def specification(root):
    return {
        "models": {key: digest(root / ROOT / key / "fit.json") for key in VIEWS},
        "cal": digest(root / ROOT / "peer/data.json"),
        "split": digest(root / "peer/manifest.json"),
        "margin": MAX_ERROR,
        "floor": FLOOR,
        "grid": GRID.tolist(),
        "rates": list(RATES),
        "primary": RATE,
    }


def choose(info, valid, results):
    calibration = {}
    for k, v in results.items():
        negative = v[valid & (info[:, 9] == 0), 1]
        calibration[k] = {}
        for p in RATES:
            cut = max(0.0, threshold(negative, p))
            calibration[k][str(p)] = rate(info, v, valid, cut)

    def benefit(key):
        r = calibration[key][str(RATE)]
        return r["near"] + 0.25 * r["close"] - r["misplaced"] * 2

    key = max(MODES, key=benefit)
    return calibration, key


def plan(root):
    record = read(root / ROOT / "decision.json")
    if record["config"] != specification(root) or record["method"] not in MODES:
        raise ValueError("changed slope decision")
    key = record["method"]
    return key, record["calibration"][key][str(RATE)]["cut"]


def evaluate(root):
    nets = {k: load(root, k) for k in VIEWS}
    folder = root / ROOT
    raw, info, valid, ids = dataset(root, "peer")
    rows = peer_rows(root)
    if ids != [r["id"] for r in rows]:
        raise ValueError("misaligned GJ labels")
    cal = np.array([r["partition"] == "cal" for r in rows])[info[:, 0].astype(int)]
    trials = info[cal]
    values = {k: predict(n, raw[cal], trials[:, :7]) for k, n in nets.items()}
    a, m = choose(trials, valid[cal], decide(values, trials[:, :7]))
    save_json(
        folder / "decision.json",
        {"config": specification(root), "calibration": a, "method": m},
    )
    key, cut = plan(root)
    print("decision", key, cut, [a[k][str(RATE)] for k in MODES], flush=True)
    del raw
    for part in ("peer", *HELD, "gj"):
        raw, info, keep, ids = dataset(root, part)
        if part == "peer":
            keep = keep & ~cal
        outputs = {k: predict(n, raw, info[:, :7]) for k, n in nets.items()}
        estimates = decide(outputs, info[:, :7])
        path = folder / part / "scores.npz"
        np.savez_compressed(path, **estimates)
        stats = None
        if part != "gj":
            stats = {
                k: location_stats(u[keep], labels(info[keep]))
                for k, u in outputs.items()
            }
            totals = {
                k: {p: rate(info, t, keep, v["cut"]) for p, v in a[k].items()}
                for k, t in estimates.items()
            }
            print(part, key, totals[key][str(RATE)], flush=True)
        else:
            totals = {
                k: int((keep & (t[:, 1] > a[k][str(RATE)]["cut"])).sum())
                for k, t in estimates.items()
            }
            print(part, key, totals, flush=True)
        save_json(
            path.with_suffix(".json"),
            {
                "plan": digest(folder / "decision.json"),
                "cache": digest(path),
                "set": digest(folder / part / "data.json"),
                "scores": totals,
                "location": stats,
            },
        )


def scores(root, part):
    key, cut = plan(root)
    folder = root / ROOT
    path = folder / part / "scores.npz"
    record = read(path.with_suffix(".json"))
    if (
        record["cache"] != digest(path)
        or record["plan"] != digest(folder / "decision.json")
        or record["set"] != digest(folder / part / "data.json")
    ):
        raise ValueError("stale slope proposal")
    with np.load(path, allow_pickle=False) as a:
        return key, cut, {k: a[k] for k in MODES}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    a = p.parse_args()
    torch.set_num_threads(1)
    evaluate(a.root)
