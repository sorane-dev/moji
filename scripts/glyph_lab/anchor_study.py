"""Assess learned residuals against both a fixed native fit and earlier projections."""

import argparse
from pathlib import Path

import numpy as np
import torch
from anchor_net import Sensor
from comparison import read
from continuum_data import PROBE, SAMPLE
from continuum_study import assess, grade, parameters, prepare, project
from continuum_study import frozen as previous
from grid_data import UNTOUCHED
from metrics import save_json
from prepare import digest
from quality import compare
from scale_collect import PANELS
from scale_data import INTERMEDIATE, teach
from voting import binarize

TRIALS = (0.0, 0.55, 1.1, 1.55, 2.5)
LABEL = "anchor13"
GROUP = "anchors"


def spec(root):
    return {
        "parent": previous(root)[1],
        "prior": parameters(root),
        "readout": digest(root / GROUP / "fit.json"),
        "cuts": list(TRIALS),
    }


def enrich(root, part):
    values = list(prepare(root, part))
    teacher = values[1]
    prior = values[5]
    values[5] = Sensor(root).update(values[4], prior)
    dest = root / GROUP / part
    dest.mkdir(exist_ok=True)
    table = {}
    for name, sizes in (("transfer", INTERMEDIATE), ("reserved", UNTOUCHED)):
        ref = {s: teach(teacher, s) for s in sizes}
        table[name] = {}
        for key, data in (("prior", prior), ("anchor", values[5])):
            out = compare(
                ref,
                {s: binarize(data[s]) for s in sizes},
                {s: [] for s in sizes},
                teacher.ids,
            )
            table[name][key] = {"passed": out["passed"], "sizes": out["sizes"]}
            print(
                part,
                name,
                key,
                out["passed"],
                sum(x["lost"] for x in out["sizes"].values()),
                flush=True,
            )
    save_json(
        dest / "forecast.json",
        {"prior": spec(root), "ordering": values[2], "results": table},
    )
    return values


def frozen(root):
    path = root / GROUP / "selection.json"
    v = read(path)
    if (
        v["config"] != spec(root)
        or v["cut"] != float(min(v["scores"], key=v["scores"].get))
        or v["cut"] not in TRIALS
    ):
        raise ValueError("changed anchor model")
    return v["cut"], digest(path)


def refine_images(root, batch, observed, codes):
    from large_input_net import Reader

    cut, _ = frozen(root)
    reader = Reader(root)
    prior = {
        s: np.clip(reader.outputs(observed[512], s)[0], -15, 15).astype("<f2")
        for s in PROBE
    }
    corrected = Sensor(root).update(observed, prior)
    result, log, _ = project(batch, observed, corrected, cut)
    return result, [
        int(10000 + y if y else x) for x, y in zip(codes, log["moves"], strict=True)
    ]


def study(root, part):
    values = enrich(root, part)
    config = spec(root)
    if part == SAMPLE:
        grades = {}
        old_cut, _ = previous(root)
        base = read(values[-2] / f"{values[-1]}-summary.json")
        old = (
            base
            if old_cut is None
            else read(root / f"continuum/{part}/cut-{old_cut}-summary.json")
        )
        for cut in TRIALS:
            result = assess(
                root,
                part,
                values,
                cut,
                None,
                f"cut-{cut}",
                group=GROUP,
                sensor=config["readout"],
            )
            grades[str(cut)] = grade(result)
            print("calibration", grade(base), grade(old), grades, flush=True)
        best = min(grades, key=grades.get)
        save_json(
            root / GROUP / "selection.json",
            {
                "config": config,
                "scores": grades,
                "base": grade(base),
                "previous": grade(old),
                "cut": float(best),
                "winner": LABEL,
                "improved": grades[best] < min(grade(base), grade(old)),
                "inputs": list(PANELS),
            },
        )
        print("frozen", frozen(root), flush=True)
    else:
        cut, tag = frozen(root)
        assess(
            root, part, values, cut, tag, LABEL, group=GROUP, sensor=config["readout"]
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=(SAMPLE, "gj", "view_gj", "cal_test", "ivs"))
    args = p.parse_args()
    torch.set_num_threads(1)
    study(args.root, args.part)
