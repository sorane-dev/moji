"""Compare coverage at common and completely unqueried scales.

Only the calibration pilot selects a minimum log-odds confidence for
virtual constraints. It never evaluates the extra withheld sizes. Always
check the original 13 measurements after compiling the complete CFF font.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from adaptive_study import acquire
from balance_fit import GROUP as PREVIOUS
from balance_fit import LABEL as BASE
from balance_study import plan as baseline
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort
from cross_size import more_sizes
from dense_study import DENSE
from highres import ACGJM, IPAMJ
from joint_fit import refine
from metrics import save_json
from native_study import analyze, grade
from prepare import digest
from scale_collect import PANELS
from screen_study import read_path
from spectrum_data import (
    COMMON,
    GROUP,
    HIDDEN,
    LABEL,
    LEVELS,
    PARTS,
    config,
    get,
    predict,
)

TRIALS = {"keep": None, "certain": 1.1, "medium": 0.35, "full": 0.0}


def settings(root):
    return {
        "parent": baseline(root)[1],
        "config": config(root),
        "policy": TRIALS,
        "grids": list(PANELS),
        "method": "projected",
        "fit_version": 1,
    }


def plan(root):
    p = root / GROUP / "selection.json"
    state = read(p)
    if (
        state["config"] != settings(root)
        or set(state["scores"]) != set(TRIALS)
        or state["method"] != min(TRIALS, key=state["scores"].get)
    ):
        raise ValueError("stale wide-scale model")
    return state["method"], digest(p)


def solve(base, observed, forecasts, key, codes, sample):
    if key == "keep":
        return base, {"correction": codes}
    out, log = refine(
        base,
        observed,
        forecasts,
        TRIALS[key],
        "projected",
        levels=LEVELS,
        sample=sample,
    )
    edits = [
        int(27000 + j if j else k) for j, k in zip(log["steps"], codes, strict=True)
    ]
    return out, {"correction": edits, "updates": log}


def infer(root, batch, obs, codes):
    key, _ = plan(root)
    if key == "keep":
        return batch, codes
    out, record = solve(batch, obs, predict(root, obs), key, codes, False)
    return out, record["correction"]


def audit(teacher, font, sizes):
    doc = more_sizes(teacher, font, teacher.ids, sizes)
    if set(map(int, doc["sizes"])) != set(sizes):
        raise ValueError("missing comparison size")
    return doc


def loss(quality, common, transfer):
    n = quality["all"]["n"]
    result = 0.20 * grade(quality)
    for table in common, transfer:
        result += (
            n
            - table["passed"]
            + 0.15 * sum(v["changed"] + 5 * v["lost"] for v in table["sizes"].values())
        )
    return result


def study(root, part):
    sample = part == SAMPLE
    dest = root / GROUP / part
    prev = root / PREVIOUS / part
    rows, teacher, order = cohort(root, part)
    key, token = baseline(root)
    prior = key if sample else BASE
    base = read_path(prev, prior, order, None if sample else token)
    control = read(prev / f"{prior}-summary.json")
    log = read(prev / f"{prior}-moves.json")
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    z = get(root, part, len(rows), order)
    scores = {}
    for key in TRIALS if sample else [plan(root)[0]]:
        label = key if sample else LABEL
        if key == "keep" and sample:
            common = audit(teacher, prev / f"{prior}.otf", COMMON)
            transfer = read(prev / f"{prior}-transfer.json")
            scores[key] = loss(control, common, transfer)
            print(
                key,
                "baseline",
                common["passed"],
                transfer["passed"],
                scores[key],
                flush=True,
            )
            continue
        batch, record = solve(base, obs, z, key, log["correction"], sample)
        record.update(parent=log["paths"], forecast=digest(dest / "forecast/data.json"))
        src = ACGJM if part.endswith("gj") else IPAMJ
        q = analyze(
            dest,
            label,
            src,
            rows,
            teacher,
            order,
            obs,
            batch,
            record,
            None if sample else plan(root)[1],
            sample=sample,
            grid=DENSE,
        )
        if q.get("display_failures") or not set(q["acquisition_misses"]) <= set(
            control["acquisition_misses"]
        ):
            raise ValueError("observed grid failure")
        font = dest / f"{label}.otf"
        common = audit(teacher, font, COMMON)
        save_json(dest / f"{label}-common.json", common)
        transfer = read(dest / f"{label}-transfer.json")
        scores[key] = loss(q, common, transfer)
        print(
            key,
            "common",
            common["passed"],
            "transfer",
            transfer["passed"],
            scores[key],
            flush=True,
        )
        if not sample:
            for name, sizes in (("external", EXTERNAL), ("hidden", HIDDEN)):
                table = audit(teacher, font, sizes)
                save_json(dest / f"{label}-{name}.json", table)
                print(part, name, table["passed"], flush=True)
    if sample:
        winner = min(TRIALS, key=scores.get)
        save_json(
            root / GROUP / "selection.json",
            {
                "winner": LABEL,
                "config": settings(root),
                "method": winner,
                "scores": scores,
                "inputs": list(PANELS),
            },
        )
        print("selected", winner, flush=True)


def check_other(root, part, comparison):
    from editions import FOLDERS

    if part == SAMPLE or comparison == LABEL:
        raise ValueError("not a held-out comparison")
    rows, teacher, order = cohort(root, part)
    folder = root / FOLDERS[comparison] / part
    file = folder / f"{comparison}.otf"
    record = read(folder / f"{comparison}.json")
    if (
        record["ordering"] != order
        or digest(file) != record["font"]
        or len(record["rows"]) != len(rows)
    ):
        raise ValueError("stale comparison font")
    dest = root / GROUP / part / "other"
    dest.mkdir(parents=True, exist_ok=True)
    for name, sizes in (("common", COMMON), ("hidden", HIDDEN)):
        path = dest / f"{comparison}-{name}.json"
        doc = audit(teacher, file, sizes)
        doc.update(
            font=digest(file), ordering=order, queried=sorted(set(PROBE) & set(sizes))
        )
        save_json(path, doc)
        print(part, comparison, name, doc["passed"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", nargs="+", choices=PARTS)
    p.add_argument("--baseline", choices=("balanced13", "sensor13", "font13"))
    a = p.parse_args()
    torch.set_num_threads(1)
    for part in a.parts:
        if a.baseline:
            check_other(a.root, part, a.baseline)
        else:
            study(a.root, part)
