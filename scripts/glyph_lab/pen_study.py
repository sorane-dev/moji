"""Evaluate a learned one-stroke decoder through actual compiled CFF fonts.

The decision to append a stroke is calibrated on an independent group. No
original control points, stroke count targets, image differences to the answer
or catalogue metadata are included in search or acceptance at test time.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_net import peak
from infill_outline import compare, paint
from infill_study import ARMS, PRIMARY, absolute, context, propose, summarize
from ink_audit import cache_path, cache_read
from metrics import save_json
from omission_data import FOLDS, indices
from omission_net import RATE
from pen_data import folder, signature, view
from pen_net import forward, load
from pen_oracle import programs, render
from pen_search import COUNT, MIN_MASS, STEPS, search
from prepare import digest
from quality import SIZES

THRESHOLDS = (-0.5, -0.15, 0.0, 0.12, 0.25, 0.4, 0.55, 0.7, 0.85, 1.0)


def config(root, fold):
    source = folder(root, fold)
    return {
        "inputs": signature(root, fold),
        "beam": COUNT,
        "steps": list(STEPS),
        "minimum": MIN_MASS,
        "thresholds": list(THRESHOLDS),
        "estimator": digest(source / "model.json"),
        "locator": digest(cache_path(root, fold).with_suffix(".json")),
    }


def render_changed(lines, deps, observed, actions):
    idx = [i for i, a in enumerate(actions) if a is not None]
    out = observed.copy()
    allowed = np.zeros(len(observed), bool)
    if not idx:
        return out, allowed
    changed = [lines[i] + "$" + actions[i] for i in idx]
    new, seen = render(changed, deps)
    okay = ~np.stack(list(seen.values())).any(0)
    okay &= absolute(new[128], observed[idx]) > 0
    take = np.asarray(idx)[okay]
    out[take] = new[128][okay]
    allowed[take] = True
    return out, allowed


def calibrate(before, truth, hold, options):
    # The first half of calibration comprises intact controls, the second
    # comprises paired deletions. The two contributions have equal weight.
    original = absolute(before, truth)
    normalizer = int(original[hold].sum())
    if normalizer <= 0:
        raise ValueError("no visible deletion in calibration")
    rows = []
    for i, (pred, score, ok) in enumerate(options):
        error = absolute(pred, truth)
        for threshold in THRESHOLDS:
            use = (score > threshold) & hold & ok
            cost = np.where(use, error, original)
            rows.append(
                {
                    "turn": i,
                    "cut": threshold,
                    "count": int(use.sum()),
                    "gain": float(1 - cost[hold].sum() / normalizer),
                    "better": int(((cost < original) & hold).sum()),
                    "worse": int(((cost > original) & hold).sum()),
                }
            )
    return max(rows, key=lambda v: (v["gain"], -v["worse"])), rows


def experiment(root, fold):
    start = monotonic()
    rows, inputs, keep, doc = context(root)
    program, deps = programs(root, rows, doc)
    groups, val, test = indices(doc, fold)
    eval_ids, heat, pred, policy = cache_read(root, doc, fold)
    if not np.array_equal(test, eval_ids) or np.intersect1d(groups[:, 1], test).size:
        raise ValueError("changed evaluation fold")
    valid = np.asarray(doc["eligible"][0], bool)[val]
    pairs = [("current", val), ("repeat", val), *((a, test) for a in ARMS)]
    labels, model = load(root, fold)
    p = policy["proposal"]
    params = policy["adjustment"][p]
    threshold = np.float32(
        policy["calibration"][PRIMARY]["rates"][str(RATE)]["threshold"]
    )
    margins = peak(heat[PRIMARY]) - threshold
    end = 2 * len(val)
    history = {}
    choice = None
    for stage in ("calibration", "test"):
        if stage == "calibration":
            chosen = pairs[:2]
            sl = slice(None, end)
        else:
            chosen = pairs[2:]
            sl = slice(end, None)
        refs = [program[a][i] for a, idx in chosen for i in idx]
        tiles = tuple(
            np.concatenate([inputs[a][j][k] for a, k in chosen]) for j in range(3)
        )
        before = tiles[0]
        raw = pred[p][sl]
        desired = propose(before, raw, params["level"], params["scale"])
        margin = margins[sl]
        # Selection for test inference cannot depend on edit visibility in the
        # teacher. The paired visibility filter applies to reporting only.
        eligible = np.concatenate([keep["current"][idx] for a, idx in chosen])
        take = np.flatnonzero((margin > 0) & eligible)
        if not len(take):
            raise ValueError("no model predictions to compare")
        x, boxes = view(tuple(t[take] for t in tiles), raw[take])
        probs, coords = forward(model, x, boxes)
        paths = [refs[i] for i in take]
        trials, cost = search(
            paths,
            deps,
            before[take],
            desired[take],
            labels,
            probs,
            coords,
            steps=STEPS if stage == "calibration" else STEPS[: choice["turn"]],
        )
        if stage == "calibration":
            measurements = []
            for actions, confidence in trials:
                out, allowed = render_changed(paths, deps, before[take], actions)
                y = before.copy()
                y[take] = out
                scores = np.full(len(y), -20.0)
                scores[take] = confidence
                possible = np.zeros(len(y), bool)
                possible[take] = allowed
                measurements.append((y, scores, possible))
            choice, table = calibrate(
                before,
                np.tile(before[: len(val)], (2, 1, 1)),
                np.tile(valid, 2),
                measurements,
            )
            history[stage] = {
                "choice": choice,
                "trials": table,
                "renders": int(cost.sum()),
            }
            print(
                fold,
                stage,
                len(take),
                choice,
                round(monotonic() - start, 1),
                flush=True,
            )
        else:
            proposed, confidence = trials[-1]
            out, allowed = render_changed(paths, deps, before[take], proposed)
            accepted = allowed & (confidence > choice["cut"])
            y = before.copy()
            y[take[accepted]] = out[accepted]
            cases = []
            for j, i in enumerate(take):
                arm, rel = divmod(int(i), len(test))
                cases.append(
                    {
                        "id": rows[test[rel]]["id"],
                        "position": int(test[rel]),
                        "arm": ARMS[arm],
                        "entry": proposed[j],
                        "safe": bool(allowed[j]),
                        "apply": bool(accepted[j]),
                        "fit": float(confidence[j]),
                        "top": float(probs[j, :-1].max()),
                        "margin": float(margin[i]),
                        "renders": int(cost[j]),
                    }
                )
            reports = {}
            for a, mask in zip(ARMS, np.split(y, len(ARMS)), strict=True):
                d = summarize(
                    inputs["current"][0][test], inputs[a][0][test], mask, keep[a][test]
                )
                reports[a] = d
                print(
                    fold,
                    a,
                    d["changed"],
                    d["improved"],
                    d["worse"],
                    d["gain"],
                    round(monotonic() - start, 1),
                    flush=True,
                )
            history[stage] = {
                "ids": test.tolist(),
                "cases": cases,
                "stats": reports,
                "renders": int(cost.sum()),
            }
    save_json(
        folder(root, fold) / "experiment.json",
        {"config": config(root, fold), **history},
    )


def read_records(root, rows):
    doc = read(root / "omission/data.json")
    seen = set()
    entries = {a: [None] * len(rows) for a in ARMS}
    margins = {a: np.zeros(len(rows)) for a in ARMS}
    sources = []
    for fold in range(FOLDS):
        p = folder(root, fold) / "experiment.json"
        report = read(p)
        _, _, idx = indices(doc, fold)
        calibration = report["calibration"]
        choice = calibration["choice"]
        if (
            report["config"] != config(root, fold)
            or report["test"]["ids"] != idx.tolist()
            or seen.intersection(idx)
            or choice
            != max(calibration["trials"], key=lambda v: (v["gain"], -v["worse"]))
        ):
            raise ValueError("inconsistent decoder decisions")
        seen.update(idx)
        for c in report["test"]["cases"]:
            i, a = c["position"], c["arm"]
            if (
                i not in idx
                or c["id"] != rows[i]["id"]
                or margins[a][i] != 0
                or c["margin"] <= 0
                or c["apply"] != (c["safe"] and c["fit"] > choice["cut"])
            ):
                raise ValueError("inconsistent candidate")
            margins[a][i] = c["margin"]
            entries[a][i] = c["entry"] if c["apply"] else None
        sources.append(digest(p))
    if len(seen) != len(rows):
        raise ValueError("lost decoder cases")
    return margins, entries, sources


def evidence(root, rows):
    margins, entries, sources = read_records(root, rows)
    info = read(root / "pen/report.json")
    if info["sources"] != sources:
        raise ValueError("changed programs")
    return margins, entries


def audit(root):
    rows, inputs, keep, doc = context(root)
    margins, selected, sources = read_records(root, rows)
    current, deps = programs(root, rows, doc)
    dest = root / "pen/outline"
    dest.mkdir(exist_ok=True)
    result = {}
    proposals = []
    for arm in ARMS:
        base = dest / f"{arm}-base.otf"
        revised = dest / f"{arm}-alerts.otf"
        before, out = render(current[arm], deps, save=base)
        if not np.array_equal(before[128], inputs[arm][0]):
            raise ValueError("changed observations")
        allowed = keep["current"] & ~np.stack(list(out.values())).any(0)
        if arm == "current":
            truth = before
            usable = allowed.copy()
        allowed &= usable
        apply = (
            (margins[arm] > 0)
            & allowed
            & np.asarray([x is not None for x in selected[arm]])
        )
        lines = [
            p + "$" + s if enabled else p
            for p, s, enabled in zip(current[arm], selected[arm], apply, strict=True)
        ]
        updated, over = render(lines, deps, save=revised)
        rerender, extra = paint(revised.read_bytes(), range(len(rows)))
        for s in SIZES:
            if (
                not np.array_equal(rerender[s], updated[s])
                or (extra[s] & allowed).any()
                or not np.array_equal(updated[s][~apply], before[s][~apply])
            ):
                raise ValueError("unexpected side effect")
        stats = compare(
            truth,
            before,
            updated,
            keep[arm] & allowed,
            (margins[arm] > 0) & allowed,
            over,
        )
        stats.update(
            edited=int(apply.sum()),
            choices=np.where(apply, 0, -1).tolist(),
            font=digest(revised),
            withheld=np.flatnonzero(~allowed).tolist(),
        )
        result[arm] = {"base": digest(base), "alerts": stats}
        print(
            arm,
            stats["edited"],
            stats["before"],
            stats["after"],
            stats["sizes"]["128"],
            flush=True,
        )
        if arm == "current":
            proposals = [
                {
                    "id": rows[i]["id"],
                    "append": selected[arm][i],
                    "margin": float(margins[arm][i]),
                    "original": current[arm][i],
                    "proposed": lines[i],
                    "verified": False,
                }
                for i in np.flatnonzero(apply)
            ]
    save_json(root / "pen/report.json", {"sources": sources, "proposals": proposals})
    save_json(
        dest / "report.json",
        {"source": digest(root / "pen/report.json"), "arms": result},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=["search", "audit"])
    p.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.stage == "search":
        for fold in a.folds:
            experiment(a.root, fold)
    else:
        audit(a.root)
