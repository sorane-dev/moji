"""Select additional browser acquisition on validation images only."""

import argparse
import gzip
import json
import subprocess
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from browser_audit import SIZES
from canvas_fit import DENSE, GROUP, LIMIT, SAMPLE, WIDTHS, chrome, images, outlines
from canvas_repair import (
    CAP,
    MODES,
    PROPOSALS,
    grade,
    measure,
    protected,
    search,
    select,
)
from comparison import read
from continuum_data import EXTERNAL, cohort
from cross_size import more_sizes
from dense_study import freeze
from highres import ACGJM, IPAMJ
from joint_fit import solver
from metrics import save_json
from native_study import analyze
from prepare import digest
from quality import compare
from scale_collect import PANELS

ALLOWANCES = (0.0, 0.0005, 0.0015)
LABEL = "canvas16"
UNSEEN = (27, 56, 96)


def contract(root):
    return {
        "prior": freeze(root)[1],
        "solver": digest(solver()),
        "browser": subprocess.check_output([chrome(), "--version"], text=True).strip(),
        "extra": list(SIZES),
        "grid": DENSE,
        "subdivisions": list(WIDTHS),
        "moves": [list(v) for v in PROPOSALS],
        "limit": LIMIT,
        "budgets": list(ALLOWANCES),
        "cap": CAP,
        "profiles": list(MODES),
    }


def policy(root):
    target = root / GROUP / "selection.json"
    plan = read(target)
    if (
        plan["contract"] != contract(root)
        or min(plan["results"], key=lambda p: p["cost"]) != plan["chosen"]
    ):
        raise ValueError("wrong browser policy")
    return plan["chosen"], digest(target)


def optimize(root, base, obs, target):
    rule, _ = policy(root)
    cases = search(base, obs, target, rule["mode"])
    return protected(base, cases, rule["mode"], rule["allowance"])


def trial(root, part):
    sample = part == SAMPLE
    folder = root / GROUP / part
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "cases.json.gz"
    doc = folder / "cases.json"
    rows, teacher, batch = outlines(root, part)
    order = cohort(root, part)[-1]
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    browser, clip = images(teacher, part)
    if any(clip.values()):
        raise ValueError("clipped browser source")
    mode = "both" if sample else policy(root)[0]["mode"]
    stamp = {"config": contract(root), "part": part, "order": order, "mode": mode}
    if path.exists():
        if read(doc) != {"sources": stamp, "cache": digest(path)}:
            raise ValueError("changed browser observations")
        with gzip.open(path, "rt") as f:
            cases = json.load(f)
    else:
        cases = search(batch, obs, browser, mode)
        with gzip.open(path, "xt", compresslevel=1) as f:
            json.dump(cases, f, allow_nan=False)
        save_json(doc, {"sources": stamp, "cache": digest(path)})
    if sample:
        reports = []
        for m in MODES:
            for value in ALLOWANCES:
                _, _, _, summary = select(batch, cases, m, value)
                cost = (
                    summary["errors"]
                    - 2 * summary["passed"]
                    + 5 * summary["losses"]
                    - summary["n"] * (300 * summary["gain"] + 1200 * summary["native"])
                )
                reports.append(
                    {"mode": m, "allowance": value, "summary": summary, "cost": cost}
                )
        winner = min(reports, key=lambda p: p["cost"])
        save_json(
            root / GROUP / "selection.json",
            {
                "contract": contract(root),
                "results": reports,
                "chosen": winner,
                "winner": LABEL,
                "inputs": list(PANELS),
                "canvas_inputs": list(SIZES),
            },
        )
    choice, token = policy(root)
    output, flags, codes, summary = (select if sample else protected)(
        batch, cases, choice["mode"], choice["allowance"]
    )
    print("decision", choice["mode"], choice["allowance"], summary, flush=True)
    canvas, over = measure(output)
    check, _ = grade(browser, canvas, over)
    if not np.array_equal(check, flags):
        raise ValueError("different browser response after regrouping")
    result = compare(browser, canvas, over, teacher.ids)
    if result["passed"] != summary["passed"]:
        raise ValueError("inconsistent browser report")
    save_json(folder / "browser.json", result)
    if sample:
        return
    label = LABEL
    changes = {
        "correction": [int(19000 + i if i else 0) for i in codes],
        "browser": summary,
    }
    measures = analyze(
        folder,
        label,
        ACGJM if part.endswith("gj") else IPAMJ,
        rows,
        teacher,
        order,
        obs,
        output,
        changes,
        token,
        grid=DENSE,
    )
    prior = read(root / "dense" / part / "dense13-summary.json")
    if measures["display_failures"] or not set(measures["acquisition_misses"]) <= set(
        prior["acquisition_misses"]
    ):
        raise ValueError("lost an original observation or a display size")
    external = more_sizes(teacher, folder / f"{label}.otf", teacher.ids, EXTERNAL)
    save_json(folder / f"{label}-external.json", external)
    held, bounds = images(teacher, part, UNSEEN)
    details = {}
    for k, proposal in (("before", batch), ("after", output)):
        ink, over = measure(proposal, UNSEEN)
        q = compare(held, ink, over, teacher.ids)
        details[k] = q
        print(part, "unseen Chrome", k, q["passed"], flush=True)
    save_json(
        folder / "browser-other.json",
        {
            "comparison": details,
            "sizes": list(UNSEEN),
            "clipped": {str(s): v for s, v in bounds.items()},
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "cal_test", "gj", "view_gj", "ivs"))
    a = p.parse_args()
    trial(a.root, a.part)
