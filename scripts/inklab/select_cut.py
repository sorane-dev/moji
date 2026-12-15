"""Compare pressure baselines and axis constraints only on validation."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import numpy as np
import torch
from cut_design import SETS
from cut_infer import load_panel, options
from cut_model import read_model
from cut_space import angular
from cut_motion import LEVELS, BASIC, RETAIN, outline_info
from elastic_curves import render
from print_data import matrix, indices
from sources import ROOT, hash_of
from structure import spatial

METHODS = [
    *BASIC,
    "direct",
    *LEVELS,
    *RETAIN,
    "projection",
    "projected",
    "four",
    "cross",
    "refit",
    "tune",
    "adapt",
    "adapt4",
    "local",
    "manual",
    "split",
    "splitfit",
    "tangent",
    "elastic",
    "fitted",
    "broad",
    "narrow",
    "spaced",
    "air",
    "meet",
    "airref",
    "meetref",
    "meetbody",
    "meetblind",
]


def assess(pred, target, primary):
    a, b = pred >= 128, target >= 128
    cases = spatial(a, b)
    return [
        np.sum(a & b) / max(1, np.sum(a | b)),
        100 * abs(pred.mean() - target.mean()) / 255.0,
        cases["gap_error"],
        cases["merged"],
        cases["lost_counter"],
        cases["extra_counter"],
        primary,
    ]


def render_one(item, step, form, truth):
    x = item["x"].astype(float)
    moved = x + step
    ink = render(np.rint(moved / 0.128) * 0.128, *form)
    j = item["adj"][:, 1]
    u = x[j] - x
    v = moved[j] - moved
    reverse = ((u * v).sum(-1) < 0.0) & (np.linalg.norm(v, axis=-1) > 0.25)
    count, broken = angular(x, item["adj"], form[0] == 1, np.rint(moved / 0.128) * 0.128)
    return assess(ink, truth, reverse.any()) + [count, broken, broken > 0]


def trial(job):
    a, name = job
    torch.set_num_threads(1)
    group = load_panel(a.root, name, a.limit)
    net = read_model(a.model)
    result = {}
    forms = list(map(outline_info, group.items))
    for key in group.supports:
        steps = options(group, net, key, a.methods)
        rows = result[key] = {}
        y = matrix(a.root, key)[indices(group.chars), :, :, 0]
        for method, draft in steps:
            stats = np.array(
                [render_one(*row) for row in zip(group.items, draft, forms, y, strict=True)]
            )
            rows[method] = [stats[mask].mean(0).tolist() for mask in (~group.script, group.script)]
            print(
                key,
                method,
                *[round(v[0], 4) for v in rows[method]],
                round(rows[method][0][2], 4),
                flush=True,
            )
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--methods", nargs="+", default=METHODS)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.model is None:
        a.model = a.root / "cut-model"
    if a.limit and not a.out:
        p.error("pass --out for a partial comparison")
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        rows = {
            k: r
            for trial_set in pool.map(trial, [(a, name) for name in SETS["val"]])
            for k, r in trial_set.items()
        }
    averages = {}
    for method in a.methods:
        mean = np.mean([r[method] for r in rows.values()], axis=0)
        print(method, " | ".join(" ".join(f"{t:.4f}" for t in z) for z in mean))
        averages[method] = mean.tolist()
    path = a.out or a.model / "validation.json"
    path.write_text(
        json.dumps(
            dict(
                model=hash_of(a.model / "model.safetensors"),
                limit=a.limit,
                metrics=[
                    "iou",
                    "area_pp",
                    "gap",
                    "merged",
                    "lost_counter",
                    "extra_counter",
                    "reverse",
                    "joins",
                    "broken",
                    "any_broken",
                ],
                scripts=["kanji", "kana"],
                panels=rows,
                average=averages,
            ),
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
