"""Measure discrete Chrome corrections on a frozen 16-image starting point."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import SIZES, grade, images, measure
from canvas_knots import MAGNITUDE, SEED, STEPS, WIDTH
from canvas_study import UNSEEN
from comparison import read
from continuum_data import EXTERNAL, SAMPLE, cohort
from cross_size import more_sizes
from dense_study import DENSE
from highres import ACGJM, IPAMJ
from hybrid_fit import GROUP as PRIOR
from hybrid_fit import LABEL as BASE
from hybrid_study import plan as parent
from knot_fit import (
    ALLOWANCE,
    BUDGET,
    DIRECTIONS,
    GROUP,
    LABEL,
    MAX_BATCH,
    ROUNDS,
    choose,
    seek,
)
from metrics import save_json
from native_study import analyze
from prepare import digest
from quality import compare
from scale_collect import PANELS
from screen_study import read_path


def config(root):
    return {
        "parent": parent(root)[1],
        "base": BASE,
        "width": WIDTH,
        "steps": STEPS,
        "seed": SEED,
        "magnitudes": list(MAGNITUDE),
        "batch": MAX_BATCH,
        "native": BUDGET,
        "web": ALLOWANCE,
        "directions": DIRECTIONS,
        "rounds": ROUNDS,
        "inputs": list(PANELS),
        "browser": list(SIZES),
    }


def plan(root):
    path = root / GROUP / "selection.json"
    v = read(path)
    if (
        v["config"] != config(root)
        or v["winner"] != LABEL
        or v["after"] <= v["before"]
        or not v["verified"]
    ):
        raise ValueError("pilot did not support browser corrections")
    return digest(path)


def run(root, part):
    sample = part == SAMPLE
    info = config(root)
    target = root / GROUP / part
    target.mkdir(exist_ok=True, parents=True)
    rows, teacher, order = cohort(root, part)
    n = len(rows)
    base = root / PRIOR / part
    batch = read_path(base, BASE, order, info["parent"])
    obs = acquire(teacher, {s: np.arange(n) for s in PANELS})
    web, over = images(teacher, part)
    if any(over.values()):
        raise ValueError("cropped web sources")
    token = None if sample else plan(root)
    src = target / "knots.json.gz"
    key = {
        "config": info,
        "input": digest(base / f"{BASE}.json.gz"),
        "order": order,
        "part": part,
    }
    if src.is_file():
        if read(src.with_suffix("")) != {"source": key, "candidates": digest(src)}:
            raise ValueError("inconsistent trial set")
        with gzip.open(src, "rt") as f:
            cases = json.load(f)
    else:
        cases = seek(batch, obs, web)
        with gzip.open(src, "xt", compresslevel=1) as f:
            json.dump(cases, f, allow_nan=False)
        save_json(src.with_suffix(""), {"source": key, "candidates": digest(src)})
    result, flags, steps = choose(batch, cases)
    ink, clip = measure(result)
    if not np.array_equal(flags, grade(web, ink, clip)[0]):
        raise ValueError("inconsistent compiled browser coverage")
    audit = compare(web, ink, clip, teacher.ids)
    save_json(target / "browser.json", audit)
    before = read(base / "browser.json")
    if any(
        a["pass"] and not b["pass"]
        for a, b in zip(before["rows"], audit["rows"], strict=True)
    ):
        raise ValueError("regressed a canvas sample")
    initial = read(base / f"{BASE}-summary.json")
    print(
        "web",
        before["passed"],
        audit["passed"],
        "total edits",
        int((steps > 0).sum()),
        flush=True,
    )
    record = {
        "correction": [int(25000 + s if s else 0) for s in steps],
        "choices": digest(src),
    }
    check = analyze(
        target,
        LABEL,
        ACGJM if part.endswith("gj") else IPAMJ,
        rows,
        teacher,
        order,
        obs,
        result,
        record,
        token,
        grid=DENSE,
        sample=sample,
    )
    if not set(check["acquisition_misses"]) <= set(
        initial["acquisition_misses"]
    ) or check.get("display_failures"):
        raise ValueError("lost native measurements")
    if sample:
        save_json(
            root / GROUP / "selection.json",
            {
                "winner": LABEL,
                "config": info,
                "before": before["passed"],
                "after": audit["passed"],
                "verified": True,
                "canvas_inputs": list(SIZES),
            },
        )
    scores = more_sizes(teacher, target / f"{LABEL}.otf", teacher.ids, EXTERNAL)
    save_json(target / f"{LABEL}-external.json", scores)
    unseen = compare(
        images(teacher, part, UNSEEN)[0], *measure(result, UNSEEN), teacher.ids
    )
    save_json(target / "browser-other.json", {"report": unseen, "sizes": list(UNSEEN)})
    print("external", scores["passed"], "web unseen", unseen["passed"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "cal_test", "view_gj", "gj"))
    a = p.parse_args()
    run(a.root, a.part)
