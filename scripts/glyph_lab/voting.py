"""One-image contour selection from predicted small-size connection probabilities."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from contours import load_edge
from critical import sensitive, windows
from cross_size import GRID, SEGMENTS, reconcile
from metrics import save_json
from outline import compile_otf
from phase_study import plan_for, projectors
from pixel_stack import OPTIONS, stacked
from polish import BINARY, fit
from prepare import digest
from projection import penalties
from qa_data import candidates
from quality import SIZES
from repair import refine, render_candidates

LEVELS = (24, 48, 128)
COHORTS = ("validation", "supplement")
RULES = ("baseline", "independent", "guarded", "selective", "fitted")


def grid_for(rule):
    return GRID if rule == "fitted" else 2048


def state(root):
    plan_for(root)
    files = ["phase/selection.json", "edge8-wide.npz"]
    for s in LEVELS:
        files.extend(
            f"voting/{k}{s}.{ext}"
            for k in ("pixel", "combine")
            for ext in ("json", "npz")
        )
    return {k: digest(root / k) for k in files} | {"solver": digest(BINARY)}


def measure_site(logits, ref):
    # Evaluate the same sites for every method, including high-confidence mistakes.
    n = len(ref)
    bad = 0.0
    critical = 0.0
    incorrect = 0
    for j in range(0, n, 64):
        block = ref[j : j + 64]
        l = logits[j : j + 64]
        y = block >= 128
        uncertain = ((block > 0) & (block < 255)) | ((l >= 0) != y)
        idx = np.nonzero(uncertain)
        flip = sensitive(windows(block, idx))
        cost = np.logaddexp(0, np.where(y[idx], -l[idx], l[idx]))
        bad += cost.sum(dtype=np.float64)
        critical += cost[flip].sum(dtype=np.float64)
        incorrect += int(np.count_nonzero((l[idx][flip] >= 0) != y[idx][flip]))
    m = penalties(ref, [binarize(logits)])[0]
    return {
        "loss": float(bad / n),
        "critical_loss": float(critical / n),
        "critical_flips": incorrect,
        "changed": int((m > 0).sum()),
    }


def binarize(logits):
    return np.where(logits >= 0, np.uint8(255), np.uint8(0))


def calibrate(root):
    results = {p: {} for p in COHORTS}
    totals = {str(s): {m: 0.0 for m in OPTIONS} for s in LEVELS}
    for part in COHORTS:
        _, teacher, tiles = candidates(root, part)
        raw = teacher.images(256)
        for s in LEVELS:
            predictions = stacked(root, raw, tiles[s], s, OPTIONS)
            target = teacher.images(s)
            records = {}
            for m, values in predictions.items():
                info = measure_site(values, target)
                totals[str(s)][m] += info["critical_loss"] + 0.1 * info["loss"]
                records[m] = info
                print(part, s, m, info, flush=True)
            results[part][str(s)] = records
    sensors = {s: min(scores, key=scores.get) for s, scores in totals.items()}
    report = {"sensors": sensors, "sources": state(root), "validation": results}
    dest = root / "voting/sensors.json"
    if dest.exists() and read(dest) != report:
        raise ValueError("changed probability calibration")
    save_json(dest, report)
    print("chosen", sensors, flush=True)


def observe(root, raw, tiles):
    plan = read(root / "voting/sensors.json")
    if plan["sources"] != state(root):
        raise ValueError("unexpected pixel model")
    maps = {}
    for s in LEVELS:
        method = plan["sensors"][str(s)]
        maps[s] = stacked(root, raw, tiles[s], s, [method])[method]
    return maps


def risk_one(level, hard, tiles):
    """Approximate the negative log probability of retaining all critical signs."""
    n = len(level)
    out = np.zeros((len(tiles), n), np.float32)
    for j in range(0, n, 64):
        span = slice(j, j + 64)
        x = level[span]
        truth = hard[span]
        moving = np.abs(x) < 8
        for candidate in tiles:
            moving |= (candidate[span] >= 128) != (truth >= 128)
        idx = np.nonzero(moving)
        vulnerable = sensitive(windows(truth, idx))
        for k, values in enumerate(tiles):
            tile = values[span]
            relevant = vulnerable | sensitive(windows(tile, idx))
            sign = np.where(tile[idx] >= 128, 1.0, -1.0)
            costs = np.logaddexp(0.0, -x[idx] * sign) * np.where(relevant, 1.0, 0.001)
            out[k, span] = np.bincount(idx[0], weights=costs, minlength=len(x))
    return out


def score(raw, tiles, logits, hard, outside):
    """Use 256px as observed, with no extrapolated ink off the em."""
    high = penalties(raw, tiles[256]).astype(np.float32)
    if outside is not None:
        high += 32 * outside
    low = np.zeros_like(high)
    risk = np.zeros_like(high)
    for s in LEVELS:
        cost = penalties(hard[s], tiles[s])
        if s == 128:
            high += cost
        else:
            low += cost
        risk += risk_one(logits[s], hard[s], tiles[s])
    return high, low, risk


def compile_choice(batch, grid=2048):
    rendered, _, over = compile_otf(
        batch, SIZES, font_args=["--upem", str(grid), "--no-simplify"]
    )
    outside = np.zeros(len(batch["paths"]), bool)
    for members in over.values():
        if members:
            outside[np.asarray(members) - 1] = True
    return rendered, outside


def prefer(stats, rule):
    """Choose a replacement only on evidence beyond the incumbent's score."""
    high, low, risk = stats
    if rule == "independent":
        return np.ones(high.shape[1], bool)
    if rule == "baseline":
        return np.zeros(high.shape[1], bool)
    if rule not in ("guarded", "selective"):
        raise ValueError("unrecognized voting rule")
    # The selective variant requires 3:1 odds for a low-resolution change.
    margin = 0 if rule == "guarded" else np.log(3.0)
    return (high[1] < high[0]) | (
        (high[1] == high[0]) & (low[1] < low[0]) & (risk[0] - risk[1] > margin)
    )


def fit_signs(paths, side, hard):
    """Fit at 256px and constrain topology at sizes predicted from that image."""
    corrected = []
    codes = []
    for start in range(0, len(hard[256]), SEGMENTS):
        sl = slice(start, start + SEGMENTS)
        goals = {s: hard[s][sl] for s in SIZES}
        high = fit({"side": side, "paths": paths[0][sl]}, goals[256], GRID)
        aligned, edits, _, _ = reconcile(
            high,
            goals,
            lambda ids, k, offset=start: [paths[k][offset + j] for j in ids],
        )
        corrected.extend(aligned["paths"])
        codes.extend(edits)
    return {"paths": corrected, "side": side}, np.array(codes)


def refine_fit(raw, paths, side, logits):
    hard = {s: binarize(logits[s]) for s in LEVELS}
    hard[256] = raw
    batch, changes = fit_signs(paths, side, hard)
    masks, out = compile_choice(batch, GRID)
    high, low, risk = score(
        raw, {s: [masks[s]] for s in SIZES}, logits, hard, out[None]
    )
    return batch, (risk + 2 * high + 0.25 * low)[0], changes


def alternatives(root, raw, paths, side, tiles, outside=None):
    plan = plan_for(root)
    _, base, _, edits = next(
        projectors(root, raw, paths, side, tiles, [plan["winner"]], outside)
    )
    masks, out_base = compile_choice(base)
    if side != base["side"]:
        raise ValueError("different outline units")
    logits = observe(root, raw, tiles)
    hard = {s: binarize(logits[s]) for s in LEVELS}
    hard[256] = raw
    high, low, risk = score(raw, tiles, logits, hard, outside)
    idx = np.argmin(4 * high + low + 0.2 * risk, axis=0)
    _, params = load_edge(root / "edge8-wide.npz")
    trial, changes = refine(
        raw, paths, side, tiles, idx, hard, params, "all", widen=True
    )
    extra, out_trial = compile_choice({"side": side, "paths": trial})
    pair = {s: [masks[s], extra[s]] for s in SIZES}
    stats = score(raw, pair, logits, hard, np.stack([out_base, out_trial]))
    high, low, risk = stats
    risk = risk + 2 * high + 0.25 * low
    for rule in RULES:
        if rule == "fitted":
            batch, probability, shifts = refine_fit(raw, paths, side, logits)
            yield rule, batch, probability, shifts, np.ones(len(raw), bool)
            continue
        switched = prefer(stats, rule)
        batch = {
            "side": side,
            "paths": [
                (trial if change else base["paths"])[i]
                for i, change in enumerate(switched)
            ],
        }
        yield (
            rule,
            batch,
            np.where(switched, risk[1], risk[0]),
            np.where(switched, changes, edits),
            switched,
        )


def frozen(root):
    plan = read(root / "voting/selection.json")
    if (
        plan["sources"] != state(root)
        or plan["sensors"] != digest(root / "voting/sensors.json")
        or plan["winner"] not in RULES
    ):
        raise ValueError("changed voting model")
    return plan


def project(root, raw):
    plan = frozen(root)
    paths, side, tiles, outside = render_candidates(root, raw)
    if plan["winner"] == "fitted":
        return refine_fit(raw, paths, side, observe(root, raw, tiles))
    for rule, batch, risk, edits, _ in alternatives(
        root, raw, paths, side, tiles, outside
    ):
        if rule == plan["winner"]:
            return batch, risk, edits
    raise ValueError("missing selected rule")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    calibrate(p.parse_args().root)
