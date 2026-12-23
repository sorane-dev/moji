"""Fit and verify hybrid curves with two measured renderers."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import torch
from adaptive_study import acquire
from anchor_net import Sensor
from anchor_study import frozen
from balance_fit import GROUP as PRINT
from balance_fit import LABEL as PRINT_ID
from balance_study import plan as fine
from canvas_fit import DENSE, SIZES, grade, images, measure
from canvas_iter import GROUP as WEB
from canvas_iter import LABEL as WEB_ID
from canvas_iter import choose as screen
from canvas_study import UNSEEN
from comparison import read
from continuum_data import EXTERNAL, SAMPLE, cohort, predictions
from cross_size import more_sizes
from highres import ACGJM, IPAMJ
from hybrid_fit import GROUP, LABEL, LIMIT, MODES, PLANS, choose, search
from local_curves import NEAR
from metrics import save_json
from native_study import analyze
from prepare import digest
from quality import compare
from scale_collect import PANELS
from screen_study import plan as prior
from screen_study import read_path, sources


def config(root):
    return {
        "print": fine(root)[1],
        "display": prior(root)[1],
        "near": NEAR,
        "modes": list(MODES),
        "max_batch": LIMIT,
        "observed": list(PANELS),
        "web": list(SIZES),
        "plans": {k: list(t) for k, t in PLANS.items()},
    }


def parents(root, part):
    rows, teacher, order = cohort(root, part)
    level, token = fine(root)
    sample = part == SAMPLE
    a = read_path(
        root / PRINT / part,
        level if sample else PRINT_ID,
        order,
        None if sample else token,
    )
    rule, code = prior(root)
    if sample:
        head = sources(root, part)[3]
        f = root / WEB / part / "states.json.gz"
        if read(f.with_suffix(""))["data"] != digest(f):
            raise ValueError("wrong validation cases")
        with gzip.open(f, "rt") as handle:
            b = screen(head, json.load(handle), rule)[0]
    else:
        b = read_path(root / WEB / part, WEB_ID, order, code)
    return rows, teacher, order, b, a


def cost(m):
    return (
        m["errors"]
        - 2 * m["passed"]
        + m["virtual"]
        + m["n"] * (250 * (1 - m["web"]) + 1500 * (1 - m["native"]))
    )


def plan(root):
    path = root / GROUP / "selection.json"
    table = read(path)
    winner = min(PLANS, key=lambda k: cost(table["scores"][k]))
    if table["config"] != config(root) or table["choice"] != winner:
        raise ValueError("invalid curve plan")
    return winner, digest(path)


def run(root, part):
    sample = part == SAMPLE
    dest = root / GROUP / part
    dest.mkdir(parents=True, exist_ok=True)
    rows, teacher, order, base, second = parents(root, part)
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    target, clip = images(teacher, part)
    if any(clip.values()):
        raise ValueError("clipped evidence")
    raw = dest / "candidates.json.gz"
    stamp = raw.with_suffix("")
    inputs = {"config": config(root), "part": part, "order": order}
    if stamp.exists():
        if read(stamp) != {"inputs": inputs, "data": digest(raw)}:
            raise ValueError("stale splice set")
        with gzip.open(raw, "rt") as file:
            cases = json.load(file)
    else:
        virtual = Sensor(root).update(obs, predictions(root, part, len(rows), order))
        cases = search(base, second, obs, target, virtual, frozen(root)[0])
        with gzip.open(raw, "xt", compresslevel=1) as file:
            json.dump(cases, file, allow_nan=False)
        save_json(stamp, {"inputs": inputs, "data": digest(raw)})
    if sample:
        results = {key: choose(base, cases, key, verify=False)[3] for key in PLANS}
        winner = min(PLANS, key=lambda k: cost(results[k]))
        save_json(
            root / GROUP / "selection.json",
            {
                "config": config(root),
                "choice": winner,
                "scores": results,
                "winner": LABEL,
            },
        )
        print("validation", winner, results, flush=True)
    key, token = plan(root)
    batch, flags, steps, stats = choose(base, cases, key)
    actual, over = measure(batch)
    errors, _quality = grade(target, actual, over)
    if not np.array_equal(errors, flags) or np.any(errors > np.array(cases["flags"])):
        raise ValueError("browser regression after recompilation")
    result = compare(target, actual, over, teacher.ids)
    if stats["passed"] != result["passed"]:
        raise ValueError("inconsistent web raster")
    save_json(dest / "browser.json", result)
    print(part, "measured", stats, flush=True)
    record = {
        "correction": [int(23000 + t if t else 0) for t in steps],
        "retained": stats,
    }
    control = analyze(
        dest,
        LABEL,
        ACGJM if part.endswith("gj") else IPAMJ,
        rows,
        teacher,
        order,
        obs,
        batch,
        record,
        token,
        grid=DENSE,
        sample=sample,
    )
    if not sample:
        previous = read(root / WEB / part / f"{WEB_ID}-summary.json")
        if control["display_failures"] or not set(control["acquisition_misses"]) <= set(
            previous["acquisition_misses"]
        ):
            raise ValueError("browser edits did not preserve display safety")
    check = more_sizes(teacher, dest / f"{LABEL}.otf", teacher.ids, EXTERNAL)
    save_json(dest / f"{LABEL}-external.json", check)
    held, bounds = images(teacher, part, UNSEEN)
    observed, over = measure(batch, UNSEEN)
    other = compare(held, observed, over, teacher.ids)
    save_json(
        dest / "browser-other.json",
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
    p.add_argument("part", choices=(SAMPLE, "cal_test", "view_gj", "gj"))
    a = p.parse_args()
    torch.set_num_threads(1)
    run(a.root, a.part)
