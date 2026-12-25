"""Judge fine-grid variants on 192 MJ validation glyphs before the audits."""

import argparse
from pathlib import Path

import numpy as np
import torch
from adaptive_study import acquire
from anchor_net import Sensor
from anchor_study import frozen as anchor
from canvas_fit import outlines
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort, predictions
from continuum_study import grade
from cross_size import more_sizes
from dense_study import DENSE, freeze
from highres import ACGJM, IPAMJ
from joint_fit import BATCH, GROUP, LABEL, RECIPES, SPLIT, TURNS, refine, solver
from metrics import save_json
from native_study import analyze
from prepare import digest
from scale_collect import PANELS


def settings(root):
    return {
        "dense": freeze(root)[1],
        "anchor": anchor(root)[1],
        "solver": digest(solver()),
        "recipes": {k: list(v) for k, v in RECIPES.items()},
        "sizes": list(PANELS),
        "probes": list(PROBE),
        "steps": TURNS,
        "batch": BATCH,
        "split": SPLIT,
        "grid": DENSE,
    }


def plan(root):
    path = root / GROUP / "selection.json"
    base = read(path)
    if base["config"] != settings(root) or base["method"] != min(
        base["scores"], key=base["scores"].get
    ):
        raise ValueError("inconsistent fine-grid calibration")
    return base["method"], digest(path)


def study(root, part):
    sample = part == SAMPLE
    config = settings(root)
    rows, teacher, batch = outlines(root, part)
    _, _, order = cohort(root, part)
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    prior = predictions(root, part, len(rows), order)
    logits = Sensor(root).update(obs, prior)
    cut = anchor(root)[0]
    folder = root / GROUP / part
    source = root / "dense" / part
    parent = freeze(root)[0] if sample else "dense13"
    control = read(source / f"{parent}-summary.json")
    previous = read(source / f"{parent}-moves.json")
    grades = {}
    for key in RECIPES if sample else [plan(root)[0]]:
        name = key if sample else LABEL
        projected, log = refine(batch, obs, logits, cut, key, sample=sample)
        codes = [
            int(17000 + t if t else b)
            for t, b in zip(log["steps"], previous["correction"], strict=True)
        ]
        changes = {"projection": log, "correction": codes, "prior": previous["paths"]}
        trial = analyze(
            folder,
            name,
            ACGJM if part.endswith("gj") else IPAMJ,
            rows,
            teacher,
            order,
            obs,
            projected,
            changes,
            None if sample else plan(root)[1],
            sample=sample,
            grid=DENSE,
        )
        if not set(trial["acquisition_misses"]) <= set(control["acquisition_misses"]):
            raise ValueError("lost an acquired observation")
        if sample:
            grades[key] = grade(trial)
        else:
            if trial["display_failures"]:
                raise ValueError("new display failures")
            external = more_sizes(
                teacher, folder / f"{name}.otf", teacher.ids, EXTERNAL
            )
            save_json(folder / f"{name}-external.json", external)
            print(part, "external", external["passed"], flush=True)
    if sample:
        selected = min(grades, key=grades.get)
        save_json(
            root / GROUP / "selection.json",
            {
                "config": config,
                "baseline": grade(control),
                "scores": grades,
                "method": selected,
                "winner": LABEL,
                "inputs": list(PANELS),
            },
        )
        print(plan(root), grade(control), grades, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "view_gj", "cal_test", "ivs", "gj"))
    a = p.parse_args()
    torch.set_num_threads(1)
    study(a.root, a.part)
