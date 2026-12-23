"""Audit predictions and the recompiled font as separate outputs.

The selection cohort admits only measured inputs and the intermediate
validation sizes. Report separate unseen comparisons, including sizes
not even queried of the learned model.
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from comparison import read
from continuum_data import EXTERNAL, PARTS, PROBE, SAMPLE, cohort, parent, predictions
from continuum_fit import BLOCK, BUDGET, TRIALS, TURNS, refine
from cross_size import more_sizes
from display_fit import compiled, scan
from highres import ACGJM, IPAMJ
from metrics import save_json
from native_study import analyze
from native_study import frozen as anchor
from prepare import digest
from scale_collect import PANELS

METHOD = "series13"


def prepare(root, part):
    rows, teacher, order = cohort(root, part)
    base, label, token = parent(root, part)
    path = base / f"{label}.json.gz"
    doc = read(base / f"{label}.json")
    if (
        doc["selection"] != token
        or doc["paths"] != digest(path)
        or doc["ordering"] != order
        or [r["id"] for r in doc["rows"]] != teacher.ids
    ):
        raise ValueError("different initial reconstruction")
    with gzip.open(path, "rt") as f:
        batch = json.load(f)
    requested = {s: np.arange(len(rows)) for s in PANELS}
    observed = acquire(teacher, requested)
    logits = predictions(root, part, len(rows), order)
    return rows, teacher, order, batch, observed, logits, doc, base, label


def grade(out):
    all_groups = out["all"]
    n = all_groups["n"]
    shape = out["geometry"]
    return (
        10 * (n - all_groups["all"])
        + 5 * (n - all_groups["primary"])
        + (n - out["untrained"])
        + n
        * (
            2 * shape["mean"]["mean"]
            + 12 * (1 - shape["vector_iou"]["mean"])
            + 0.02 * shape["peak"]["mean"]
        )
    )


def parameters(root):
    return {
        "anchor": anchor(root)[1],
        "probe": list(PROBE),
        "external": list(EXTERNAL),
        "trials": list(TRIALS),
        "budget": {str(s): v for s, v in BUDGET.items()},
        "turns": TURNS,
        "block": BLOCK,
    }


def frozen(root):
    p = root / "continuum/selection.json"
    spec = read(p)
    best = min(spec["table"], key=spec["table"].get)
    cut = None if best == "base" else float(best)
    if (
        spec["config"] != parameters(root)
        or spec["cut"] != cut
        or (cut is not None and cut not in TRIALS)
    ):
        raise ValueError("changed projection parameters")
    return cut, digest(p)


def protect(base, updated, moves):
    ids = np.flatnonzero(moves["moves"])
    if not len(ids):
        return updated, {}
    group = {"side": base["side"], "paths": [updated["paths"][i] for i in ids]}
    failures = scan(compiled(group), len(ids))
    changes = {}
    for j, sizes in failures.items():
        i = int(ids[j])
        updated["paths"][i] = base["paths"][i]
        changes[i] = sizes
        moves["moves"][i] = 0
        moves["after"][i] = moves["before"][i]
    return updated, changes


def project(incoming, observed, logits, cut, *, screen=True):
    n = len(incoming["paths"])
    if cut is None:
        return incoming, {"moves": [0] * n}, {}
    trial, log = refine(incoming, observed, logits, cut)
    trial, failures = protect(incoming, trial, log) if screen else (trial, {})
    return trial, log, failures


def refine_images(root, batch, observed, codes):
    """Predict the extra fields using only the supplied native PNGs."""
    from large_input_net import Reader

    cut, _ = frozen(root)
    if cut is None:
        return batch, codes
    reader = Reader(root)
    levels = {}
    for s in PROBE:
        z, _ = reader.outputs(observed[512], s)
        levels[s] = np.clip(z, -15, 15).astype("<f2")
    result, log, _ = project(batch, observed, levels, cut)
    return result, [
        int(9000 + y if y else x) for x, y in zip(codes, log["moves"], strict=True)
    ]


def assess(root, part, values, cut, selection, mode, *, group="continuum", sensor=None):
    rows, teacher, order, batch, observed, logits, doc, prev, prior = values
    sample = part == SAMPLE
    source = ACGJM if part.endswith("gj") else IPAMJ
    folder = root / group / part
    proposal, log, bad = project(batch, observed, logits, cut, screen=not sample)
    codes = [
        int(9000 + y if y else x)
        for x, y in zip(doc["correction"], log["moves"], strict=True)
    ]
    record = {
        "projection": log,
        "failed_display": bad,
        "correction": codes,
        "prior": doc["paths"],
        "forecast": digest(root / "continuum" / part / "predictions/data.json"),
        **({"sensor": sensor} if sensor else {}),
    }
    trial = analyze(
        folder,
        mode,
        source,
        rows,
        teacher,
        order,
        observed,
        proposal,
        record,
        selection,
        sample=sample,
    )
    control = read(prev / f"{prior}-summary.json")
    if not set(trial["acquisition_misses"]) <= set(control["acquisition_misses"]):
        raise ValueError("lost an acquired grid")
    if not sample:
        if trial["display_failures"]:
            raise ValueError("invalid display output")
        stats = {}
        for key, directory, name in (("before", prev, prior), ("after", folder, mode)):
            stats[key] = more_sizes(
                teacher, directory / f"{name}.otf", teacher.ids, EXTERNAL
            )
        for key, suffix in (("transfer", "transfer"), ("reserved", "heldout")):
            stats[key] = {
                g: read(d / f"{m}-{suffix}.json")
                for g, d, m in (("before", prev, prior), ("after", folder, mode))
            }
        for key, a, b in (
            ("external", stats["before"], stats["after"]),
            *(
                (k, stats[k]["before"], stats[k]["after"])
                for k in ("transfer", "reserved")
            ),
        ):
            previous = set().union(*map(set, a["changed"].values()))
            final = set().union(*map(set, b["changed"].values()))
            paired = {
                "initial": a["passed"],
                "final": b["passed"],
                "improved": sorted(previous - final),
                "regressed": sorted(final - previous),
            }
            stats[f"{key}_paired"] = paired
            print(
                part,
                key,
                paired["initial"],
                paired["final"],
                len(paired["improved"]),
                len(paired["regressed"]),
                flush=True,
            )
        save_json(folder / "paired.json", stats)
    return trial


def calibrate(root):
    values = prepare(root, SAMPLE)
    folder, method = values[-2:]
    table = {"base": grade(read(folder / f"{method}-summary.json"))}
    for cut in TRIALS:
        trial = assess(root, SAMPLE, values, cut, None, f"cut-{cut}")
        table[str(cut)] = grade(trial)
        print("grades", table, flush=True)
    best = min(table, key=table.get)
    x = {
        "config": parameters(root),
        "table": table,
        "cut": None if best == "base" else float(best),
        "winner": METHOD,
        "inputs": list(PANELS),
    }
    save_json(root / "continuum/selection.json", x)
    print("chosen", frozen(root), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=PARTS)
    a = p.parse_args()
    if a.part == SAMPLE:
        calibrate(a.root)
    else:
        cutoff, token = frozen(a.root)
        assess(a.root, a.part, prepare(a.root, a.part), cutoff, token, METHOD)
