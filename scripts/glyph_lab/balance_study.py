"""Apply a high-resolution native fit and evaluate its transfer separately."""

import argparse
from pathlib import Path

import numpy as np
import torch
from adaptive_study import acquire
from anchor_net import Sensor
from anchor_study import frozen as anchor
from balance_fit import CUTOFF, GROUP, LABEL, MODES, ROUNDS, refine
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort, predictions
from cross_size import more_sizes
from dense_study import DENSE
from highres import ACGJM, IPAMJ
from joint_fit import BATCH, solver
from joint_fit import GROUP as PRIOR
from joint_fit import LABEL as BASE
from joint_study import plan as joint
from metrics import save_json
from native_study import analyze, grade
from prepare import digest
from scale_collect import PANELS
from screen_study import read_path


def config(root):
    return {
        "base": joint(root)[1],
        "inputs": list(PANELS),
        "solver": digest(solver()),
        "probe": list(PROBE),
        "grid": DENSE,
        "rounds": ROUNDS,
        "batch": BATCH,
        "cutoff": CUTOFF,
        "ordering": "ascending-ppem",
        "variants": {
            k: [{str(s): v for s, v in weights.items()}, span, level]
            for k, (weights, span, level) in MODES.items()
        },
    }


def plan(root):
    p = root / GROUP / "selection.json"
    doc = read(p)
    if doc["config"] != config(root) or doc["method"] != min(
        doc["scores"], key=doc["scores"].get
    ):
        raise ValueError("invalid selection")
    return doc["method"], digest(p)


def run(root, part):
    sample = part == SAMPLE
    folder = root / GROUP / part
    folder.mkdir(parents=True, exist_ok=True)
    rows, teacher, order = cohort(root, part)
    base, token = joint(root)
    name = base if sample else BASE
    source = root / PRIOR / part
    outline = read_path(source, name, order, None if sample else token)
    control = read(source / f"{name}-summary.json")
    prev = read(source / f"{name}-moves.json")
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    logits = Sensor(root).update(obs, predictions(root, part, len(rows), order))
    scores = {}
    for key in MODES if sample else [plan(root)[0]]:
        method = key if sample else LABEL
        batch, data = refine(outline, obs, logits, anchor(root)[0], key, sample=sample)
        codes = [
            int(22000 + i if i else j)
            for i, j in zip(data["steps"], prev["correction"], strict=True)
        ]
        record = {"correction": codes, "details": data, "original": prev["paths"]}
        summary = analyze(
            folder,
            method,
            ACGJM if part.endswith("gj") else IPAMJ,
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
        if not set(summary["acquisition_misses"]) <= set(control["acquisition_misses"]):
            raise ValueError("an observed size regressed")
        if sample:
            scores[key] = grade(summary)
        else:
            if summary["display_failures"]:
                raise ValueError("new display errors")
            external = more_sizes(
                teacher, folder / f"{method}.otf", teacher.ids, EXTERNAL
            )
            save_json(folder / f"{method}-external.json", external)
            print(part, "external", external["passed"], flush=True)
    if sample:
        winner = min(scores, key=scores.get)
        print("selected", winner, scores, "starting point", grade(control), flush=True)
        save_json(
            root / GROUP / "selection.json",
            {
                "config": config(root),
                "winner": LABEL,
                "method": winner,
                "scores": scores,
                "base": grade(control),
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "gj", "cal_test", "view_gj", "ivs"))
    a = p.parse_args()
    torch.set_num_threads(1)
    run(a.root, a.part)
