"""Frozen vectorization benchmark with two independent input protocols.

The primary panel uses the original four sizes. The second panel contains six
other sizes whose signs can be forecast by a learned model. The third panel
uses nine resolutions absent from training. The grid runs use only predictions
at those resolutions, and reserve a fourth panel absent from fitting as well.
"""

import argparse
import gzip
import json
import tempfile
import time
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import issue_counts
from cross_size import EXTRA, GRID, more_sizes
from gate import coverage, cutoffs
from metrics import save_json
from outline import compile_otf
from pin_study import correct, recipe
from prepare import digest
from qa_data import cache, candidates, load
from quality import SIZES, compare
from repair import render_candidates
from scale_data import INTERMEDIATE
from scale_fit import GROUPS, MAX_LOSS, RULES, STEPS, variants
from scale_sensors import FORMS, SMALL, Sensors, sources
from vote_study import arrays
from voting import COHORTS, LEVELS, binarize, fit_signs, risk_one

HOLDOUT = ("ivs", "scale_gj", "gj")
MODES = ("scale1", "scale4", "grid1", "grid4")
SINGLE = ("scale1", "grid1")
WIDE = ("grid1", "grid4")
WIDE_GROUPS = (*GROUPS, (*SMALL, INTERMEDIATE[0]), INTERMEDIATE[1:5], INTERMEDIATE[5:])
CHUNK = 80


def predictors(root, mode):
    if mode in WIDE:
        from grid_sensors import Grid

        return Grid(root)
    return Sensors(root)


def config(root, mode):
    if mode not in MODES:
        raise ValueError("unknown input protocol")
    cfg = {
        "align": recipe(root),
        "mode": mode,
        "inputs": [256] if mode in SINGLE else list(SIZES),
        "grid": GRID,
        "heldout": list(EXTRA),
        "untrained": list(INTERMEDIATE),
        "budget": MAX_LOSS,
        "steps": STEPS,
        "schedule": [list(a) for a in (WIDE_GROUPS if mode in WIDE else GROUPS)],
        "sensors": {
            k: {
                **sources(root, k),
                "selection": digest(root / f"scale/sensors-{k}.json"),
            }
            for k in FORMS
        },
    }
    if mode in WIDE:
        from grid_data import UNTOUCHED

        cfg.update(
            profile=digest(root / "grid/sensors.json"), untouched=list(UNTOUCHED)
        )
    return cfg


def frozen(root, mode):
    data = read(root / mode / "selection.json")
    if data["config"] != config(root, mode) or data["winner"] not in RULES:
        raise ValueError("unrecognized scale plan")
    return data


def seed(mode, sensors, observed, paths, side, tiles):
    if set(observed) != ({256} if mode in SINGLE else set(SIZES)):
        raise ValueError("unexpected observation")
    primary = dict(observed)
    scores = None
    if mode in SINGLE:
        scores = sensors.infer(observed[256], LEVELS, tiles)
        primary.update({s: binarize(v) for s, v in scores.items()})
    batch, moves = fit_signs(paths, side, primary)
    initial, codes = correct(batch, primary, moves)
    return initial, codes, primary, scores


def proposals(mode, sensors, observed, paths, side, tiles, methods):
    initial, codes, goals, scores = seed(mode, sensors, observed, paths, side, tiles)
    if set(methods) == {"initial"}:
        yield "initial", initial, codes, scores
        return
    trials = {rule: {"side": side, "paths": []} for rule in methods}
    changes = {rule: codes.copy() for rule in methods}
    groups = WIDE_GROUPS if mode in WIDE else GROUPS
    levels = tuple(s for group in groups for s in group)
    chunk = 48 if mode in WIDE else CHUNK
    for j in range(0, len(codes), chunk):
        sl = slice(j, j + chunk)
        batch = {"paths": initial["paths"][sl], "side": side}
        extra = sensors.infer(observed[256][sl], levels)
        for rule, new, moves, _ in variants(
            batch, {s: v[sl] for s, v in goals.items()}, extra, groups
        ):
            if rule in trials:
                trials[rule]["paths"].extend(new["paths"])
                changes[rule][sl] = np.where(moves > 0, 400 + moves, codes[sl])
    for rule in methods:
        yield rule, trials[rule], changes[rule], scores


def risks(probabilities, masks):
    return sum(
        risk_one(v, binarize(v), [masks[s]])[0] for s, v in probabilities.items()
    )


def project(root, mode, observed):
    """Inference on aligned images without access to any source font."""
    rule = frozen(root, mode)["winner"]
    sensors = predictors(root, mode)
    raw = observed[256]
    if not len(raw) or any(
        a.shape != (len(raw), s, s) or a.dtype != np.uint8 for s, a in observed.items()
    ):
        raise ValueError("invalid observation shape")
    if mode in SINGLE:
        paths, side, tiles, _ = render_candidates(root, raw)
    else:
        from contours import VARIANTS, extract, load_edge

        paths = extract(
            raw, load_edge(root / "edge8-wide.npz")[1], 1, variants=VARIANTS[:3]
        )
        side = 2048
        tiles = None
    _, batch, moves, scores = next(
        proposals(mode, sensors, observed, paths, side, tiles, [rule])
    )
    risk = None
    if scores is not None:
        from polish import evaluate

        risk = risks(scores, evaluate(batch, GRID, LEVELS)[0])
    return batch, risk, moves


def select(root, mode):
    cfg = config(root, mode)
    tallies = {}
    gates = {}
    for rule in RULES:
        score = 0
        changes = 0
        overlap = 0.0
        samples = []
        for part in COHORTS:
            folder = root / mode / part
            main = read(folder / f"{rule}.json")
            if (
                main["ordering"] != digest(root / "qa" / part / "manifest.json")
                or main["config"] != cfg
            ):
                raise ValueError("changed validation cohort")
            extra = read(folder / "independent.json")[rule]
            events = [*main["sizes"].values(), *extra["sizes"].values()]
            score += (
                main["passed"]
                + extra["passed"]
                - 3 * sum(e["lost"] + e["overflow"] for e in events)
            )
            changes += sum(e["changed"] for e in events)
            overlap += main["sizes"]["256"]["iou"]
            if mode in WIDE:
                small = read(folder / "small.json")[rule]
                score += small["passed"] - 3 * sum(
                    e["lost"] + e["overflow"] for e in small["sizes"].values()
                )
            if mode in SINGLE:
                samples.append(arrays(main))
        tallies[rule] = [score, -changes, overlap]
        if samples:
            thresholds = cutoffs(*samples[0])
            gates[rule] = {
                "thresholds": thresholds,
                "supplement": coverage(*samples[1], thresholds),
            }
    winner = max(tallies, key=tallies.get)
    plan = {
        "config": cfg,
        "winner": winner,
        "scores": tallies,
        "inputs": cfg["inputs"],
        "grid": GRID,
        "heldout": list(EXTRA),
        **gates.get(winner, {}),
    }
    path = root / mode / "selection.json"
    if path.exists() and read(path) != plan:
        raise ValueError("scale result already selected")
    save_json(path, plan)
    print(mode, "winner", winner, tallies, flush=True)


def audit(root, mode, part):
    start = time.monotonic()
    cfg = config(root, mode)
    validation = part in COHORTS
    plan = None if validation else frozen(root, mode)
    methods = RULES if validation else list(dict.fromkeys(["initial", plan["winner"]]))
    folder = root / mode / part
    folder.mkdir(exist_ok=True, parents=True)
    rows, teacher, ordering = load(root, part)
    tiles = candidates(root, part)[2] if mode in SINGLE else None
    paths, side, order = cache(root, part)
    if order != ordering:
        raise ValueError("changed cached outlines")
    sensors = predictors(root, mode)
    obs = {s: teacher.images(s) for s in cfg["inputs"]}
    generated = list(proposals(mode, sensors, obs, paths, side, tiles, methods))
    # Only now open unobserved reference renders.
    truth = {s: obs[s] if s in obs else teacher.images(s) for s in SIZES}
    results = {}
    other = {}
    unseen = {}
    stress = {}
    untouched = {}
    print(mode, part, "proposals", round(time.monotonic() - start, 1), flush=True)
    for rule, batch, changes, scores in generated:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            path = Path(tmp) / "candidate.otf"
            masks, size, over = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(GRID), "--no-simplify"],
                font_output=path,
            )
            result = issue_counts(compare(truth, masks, over, teacher.ids))
            result.update(
                bytes=size,
                grid=GRID,
                ordering=ordering,
                correction=changes.tolist(),
                config=cfg,
            )
            if scores is not None:
                result["risk"] = risks(scores, masks).tolist()
                if plan:
                    result["coverage"] = coverage(*arrays(result), plan["thresholds"])
            if rule == "initial" and mode == "scale4" and part in (*COHORTS, "gj"):
                previous = read(root / "pinned" / part / "pinned.json")
                if result["rows"] != previous["rows"]:
                    raise ValueError("changed four-view baseline")
            results[rule] = result
            save_json(folder / f"{rule}.json", result)
            if not validation:
                for s, v in masks.items():
                    v.tofile(folder / f"{rule}-{s}.raw")
                if rule == plan["winner"]:
                    with gzip.open(
                        folder / "selected.json.gz", "wt", compresslevel=1
                    ) as handle:
                        json.dump(batch, handle)
            del masks
            other[rule] = more_sizes(teacher, path, teacher.ids)
            save_json(folder / "independent.json", other)
            if not validation or mode in WIDE:
                stress[rule] = more_sizes(teacher, path, teacher.ids, SMALL)
                save_json(folder / "small.json", stress)
            if not validation:
                unseen[rule] = more_sizes(teacher, path, teacher.ids, INTERMEDIATE)
                save_json(folder / "untrained.json", unseen)
                if mode in WIDE:
                    untouched[rule] = more_sizes(
                        teacher, path, teacher.ids, tuple(cfg["untouched"])
                    )
                    save_json(folder / "untouched.json", untouched)
            print(
                mode,
                part,
                rule,
                "primary",
                result["passed"],
                "additional",
                other[rule]["passed"],
                "untrained",
                unseen.get(rule, {}).get("passed"),
                "small",
                stress.get(rule, {}).get("passed"),
                "untouched",
                untouched.get(rule, {}).get("passed"),
                "moved",
                int((changes >= 400).sum()),
                "seconds",
                round(time.monotonic() - start, 1),
                flush=True,
            )
    if validation:
        return
    chosen = plan["winner"]
    summary = assemble(
        rows, results, ["initial"] if chosen != "initial" else [], chosen
    )
    for name, group in (("heldout", other), ("untrained", unseen), ("small", stress)):
        summary[name] = {
            k: {"passed": x["passed"], "sizes": x["sizes"]} for k, x in group.items()
        }
    if "coverage" in results[chosen]:
        summary["coverage"] = results[chosen]["coverage"]
    if untouched:
        summary["untouched"] = {
            k: {"passed": x["passed"], "sizes": x["sizes"]}
            for k, x in untouched.items()
        }
    save_json(folder / "summary.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("mode", choices=MODES)
    p.add_argument(
        "part", choices=[*COHORTS, "select", *HOLDOUT, "fresh_gj", "fresh_ivs"]
    )
    a = p.parse_args()
    if a.part == "select":
        select(a.root, a.mode)
    else:
        audit(a.root, a.mode, a.part)
