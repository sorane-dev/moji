"""Learn a Chrome repair schedule, then test without accessing new targets."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import DENSE, SIZES, grade, images, measure, outlines
from canvas_iter import (
    ALLOWANCES,
    GROUP,
    LABEL,
    MAX_BATCH,
    RECIPES,
    TRIALS,
    choose,
    search,
)
from canvas_repair import protected, select
from canvas_study import GROUP as WEB
from canvas_study import LABEL as DIRECT
from canvas_study import UNSEEN, policy
from comparison import read
from continuum_data import EXTERNAL, SAMPLE, cohort
from cross_size import more_sizes
from highres import ACGJM, IPAMJ
from joint_study import GROUP as LEARNED
from joint_study import LABEL as MODEL
from joint_study import plan as prior
from metrics import save_json
from native_study import analyze
from prepare import digest
from quality import compare
from scale_collect import PANELS


def read_path(folder, label, order, token=None):
    path = folder / f"{label}.json.gz"
    meta = read(folder / f"{label}-moves.json")
    if (
        meta["ordering"] != order
        or meta["selection"] != token
        or meta["paths"] != digest(path)
    ):
        raise ValueError("stale outline")
    with gzip.open(path, "rt") as f:
        return json.load(f)


def sources(root, part):
    web, webhash = policy(root)
    joint, jhash = prior(root)
    rows, teacher, order = cohort(root, part)
    a = root / WEB / part
    b = root / LEARNED / part
    if part == SAMPLE:
        raw = outlines(root, part)[-1]
        cache = a / "cases.json.gz"
        if digest(cache) != read(a / "cases.json")["cache"]:
            raise ValueError("changed baseline")
        with gzip.open(cache, "rt") as f:
            original = protected(raw, json.load(f), web["mode"], web["allowance"])[0]
        other = read_path(b, joint, order)
    else:
        original = read_path(a, DIRECT, order, webhash)
        other = read_path(b, MODEL, order, jhash)
    return rows, teacher, order, original, other


def config(root):
    return {
        "base": policy(root)[1],
        "prior": prior(root)[1],
        "schedules": {k: list(v) for k, v in RECIPES.items()},
        "max_batch": MAX_BATCH,
        "steps": TRIALS,
        "budgets": list(ALLOWANCES),
        "identity": LABEL,
        "observed": list(PANELS),
        "web": list(SIZES),
    }


def plan(root):
    path = root / GROUP / "selection.json"
    data = read(path)
    if data["config"] != config(root) or data["winner"] != min(
        data["scores"], key=lambda r: r["cost"]
    ):
        raise ValueError("wrong browser schedule")
    return data["winner"], digest(path)


def calibrate(root, base, cases):
    table = []
    # Consider every subset of schedules. Each additional trajectory costs
    # a fraction of a validation miss. Resolve ties in favour of fewer paths.
    for mask in range(1, 2 ** len(RECIPES)):
        codes = [j for j in range(len(RECIPES)) if mask & (1 << j)]
        accepted = [
            [y for y in x if (y["action"] // 100 - 1) in codes]
            for x in cases["candidates"]
        ]
        reduced = {**cases, "candidates": accepted}
        for level in ALLOWANCES:
            summary = select(base, reduced, "both", level)[3]
            loss = summary["errors"] - 2 * summary["passed"] + 4 * summary["losses"]
            cost = (
                loss
                + 0.8 * len(codes)
                - summary["n"] * (120 * summary["gain"] + 1200 * summary["native"])
            )
            table.append(
                {"codes": codes, "allowance": level, "summary": summary, "cost": cost}
            )
    record = min(table, key=lambda r: r["cost"])
    save_json(
        root / GROUP / "selection.json",
        {"winner": record, "scores": table, "config": config(root)},
    )
    print(record, flush=True)


def run(root, part):
    rows, teacher, order, base, other = sources(root, part)
    observed = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    target, bounds = images(teacher, part)
    if any(bounds.values()):
        raise ValueError("clipped browser inputs")
    pilot = part == SAMPLE
    keys = (
        list(RECIPES) if pilot else [list(RECIPES)[i] for i in plan(root)[0]["codes"]]
    )
    folder = root / GROUP / part
    folder.mkdir(exist_ok=True, parents=True)
    raw = folder / "states.json.gz"
    stamp = folder / "states.json"
    signature = {"config": config(root), "part": part, "order": order, "methods": keys}
    if raw.exists():
        if read(stamp) != {"inputs": signature, "data": digest(raw)}:
            raise ValueError("invalid comparison")
        with gzip.open(raw, "rt") as f:
            cases = json.load(f)
    else:
        cases = search(base, other, observed, target, keys)
        with gzip.open(raw, "xt", compresslevel=1) as f:
            json.dump(cases, f, allow_nan=False)
        save_json(stamp, {"inputs": signature, "data": digest(raw)})
    if pilot:
        calibrate(root, base, cases)
    rule, token = plan(root)
    output, flags, codes, summary = choose(base, cases, rule)
    actual, over = measure(output)
    errors, _ = grade(target, actual, over)
    if not np.array_equal(errors, flags):
        raise ValueError("browser results changed after compilation")
    result = compare(target, actual, over, teacher.ids)
    if summary["passed"] != result["passed"]:
        raise ValueError("different browser pass statistics")
    save_json(folder / "browser.json", result)
    print(part, "screen", summary, flush=True)
    if pilot:
        return
    changes = {
        "correction": [int(21000 + k if k else 0) for k in codes],
        "screen": summary,
    }
    stats = analyze(
        folder,
        LABEL,
        ACGJM if part.endswith("gj") else IPAMJ,
        rows,
        teacher,
        order,
        observed,
        output,
        changes,
        token,
        grid=DENSE,
    )
    standard = read(root / WEB / part / f"{DIRECT}-summary.json")
    if stats["display_failures"] or not set(stats["acquisition_misses"]) <= set(
        standard["acquisition_misses"]
    ):
        raise ValueError("new display or primary error")
    check = more_sizes(teacher, folder / f"{LABEL}.otf", teacher.ids, EXTERNAL)
    save_json(folder / f"{LABEL}-external.json", check)
    held, bounds = images(teacher, part, UNSEEN)
    ink, over = measure(output, UNSEEN)
    other = compare(held, ink, over, teacher.ids)
    save_json(
        folder / "browser-other.json",
        {
            "report": other,
            "sizes": list(UNSEEN),
            "clipped": {str(s): v for s, v in bounds.items()},
        },
    )
    print(
        part, "external", check["passed"], "other browser", other["passed"], flush=True
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "gj", "cal_test", "view_gj"))
    args = p.parse_args()
    run(args.root, args.part)
