"""Compare conditional predictions and the compiled font on new resolutions."""

import argparse
from pathlib import Path

import numpy as np
import torch
from adaptive_study import acquire
from balance_fit import GROUP as PRIOR
from balance_fit import LABEL as BASE
from balance_study import plan as previous
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort, predictions
from cross_size import more_sizes
from dense_study import DENSE
from grid_data import UNTOUCHED
from highres import ACGJM, IPAMJ
from joint_fit import refine
from large_input_net import Reader
from metrics import save_json
from native_study import analyze, grade
from prepare import digest
from projection_net import GROUP, Raster
from quality import compare
from scale_collect import PANELS
from scale_data import INTERMEDIATE, teach
from screen_study import read_path
from voting import binarize

LABEL = "sensor13"
ADAPTED = "font13"
FIT = "font-projection"
TESTS = ("cal_test", "view_gj", "ivs", "gj")
TRIALS = {
    "keep": None,
    "strict": (0.95, "projected"),
    "likely": (0.35, "projected"),
    "near": (0.0, "held"),
    "split": (0.0, "projected"),
}


def signature(root):
    return {
        "parent": previous(root)[1],
        "readout": digest(root / GROUP / "fit.json"),
        "protocol": {k: list(v) if v else None for k, v in TRIALS.items()},
        "observed": list(PANELS),
        "prediction": list(PROBE),
        "independent": list(EXTERNAL),
    }


def plan(root):
    path = root / GROUP / "selection.json"
    doc = read(path)
    if (
        doc["config"] != signature(root)
        or set(doc["scores"]) != set(TRIALS)
        or doc["method"] != min(TRIALS, key=doc["scores"].get)
    ):
        raise ValueError("changed sensor selection")
    return doc["method"], digest(path)


def domain_plan(root, *, create=False):
    method, origin = plan(root)
    out = root / FIT / "selection.json"
    doc = {
        "parent": origin,
        "winner": ADAPTED,
        "method": method,
        "inputs": list(PANELS),
        "readout": digest(root / FIT / "fit.json"),
        "config": signature(root),
    }
    if create:
        if out.exists():
            raise FileExistsError(out)
        save_json(out, doc)
    if read(out) != doc:
        raise ValueError("changed same-source calibration")
    return method, digest(out)


def observer(root, adapt):
    if adapt:
        from font_projection_net import Adapted

        return Adapted(root)
    return Raster(root)


def forecast(root, part, *, adapt=False):
    rows, teacher, order = cohort(root, part)
    dest = root / (FIT if adapt else GROUP) / part / "forecast"
    dest.mkdir(parents=True, exist_ok=True)
    n = len(rows)
    obs = acquire(teacher, {s: np.arange(n) for s in PANELS})
    prior = predictions(root, part, n, order)
    spec = {
        "config": domain_plan(root)[1] if adapt else signature(root),
        "part": part,
        "order": order,
        "n": n,
    }
    sensor = observer(root, adapt)
    logits = sensor.update(obs, prior)
    files = {}
    for s, z in logits.items():
        p = dest / f"{s}.raw"
        z.tofile(p)
        files[str(s)] = digest(p)
    save_json(dest / "data.json", {"metadata": spec, "files": files})
    # Only now measure query accuracy, including the original anchor reference.
    if adapt:
        old = read(root / GROUP / part / "forecast/performance.json")
        if old["source"] != digest(root / GROUP / part / "forecast/data.json"):
            raise ValueError("changed baseline readout")
    else:
        old = read(root / "anchors" / part / "forecast.json")
        if old["ordering"] != order:
            raise ValueError("changed baseline order")
    results = {}
    for key, sizes in (("transfer", INTERMEDIATE), ("reserved", UNTOUCHED)):
        ref = {s: teach(teacher, s) for s in sizes}
        result = compare(
            ref,
            {s: binarize(logits[s]) for s in sizes},
            {s: [] for s in sizes},
            teacher.ids,
        )
        control = old["results"][key]["sensor" if adapt else "anchor"]
        results[key] = {
            "previous": control,
            "sensor": {"passed": result["passed"], "sizes": result["sizes"]},
        }
        print(part, key, control["passed"], result["passed"], flush=True)
    save_json(
        dest / "performance.json",
        {"source": digest(dest / "data.json"), "results": results},
    )


def readout(root, part, n, order, *, adapt=False):
    folder = root / (FIT if adapt else GROUP) / part / "forecast"
    meta = read(folder / "data.json")
    if meta["metadata"] != {
        "config": domain_plan(root)[1] if adapt else signature(root),
        "part": part,
        "order": order,
        "n": n,
    }:
        raise ValueError("forecast is stale")
    out = {}
    for s in PROBE:
        p = folder / f"{s}.raw"
        if digest(p) != meta["files"][str(s)]:
            raise ValueError("changed forecast")
        out[s] = np.memmap(p, "<f2", "r", shape=(n, s, s))
    return out


def merit(summary, transfer):
    sizes = transfer["sizes"]
    if set(map(int, sizes)) != set(INTERMEDIATE):
        raise ValueError("only the calibration dimensions may influence selection")
    return (
        0.25 * grade(summary)
        + summary["all"]["n"]
        - transfer["passed"]
        + 0.18 * sum(r["changed"] + 4 * r["lost"] for r in sizes.values())
    )


def apply(base, obs, z, mode, prior, sample):
    if mode == "keep":
        return base, {"correction": prior}
    cut, recipe = TRIALS[mode]
    result, log = refine(base, obs, z, cut, recipe, sample=sample)
    codes = [
        int(26000 + i if i else c) for i, c in zip(log["steps"], prior, strict=True)
    ]
    return result, {"correction": codes, "updates": log}


def infer(root, base, obs, codes, *, adapt=False):
    mode, _ = domain_plan(root) if adapt else plan(root)
    if mode == "keep":
        return base, codes
    net = Reader(root)
    prior = {
        s: np.clip(net.outputs(obs[512], s)[0], -15, 15).astype("<f2") for s in PROBE
    }
    z = observer(root, adapt).update(obs, prior)
    trial, info = apply(base, obs, z, mode, codes, False)
    return trial, info["correction"]


def run(root, part, *, adapt=False):
    sample = part == SAMPLE
    if adapt and sample:
        raise ValueError("adaptation reuses the original solver choice")
    edition = domain_plan if adapt else plan
    parent, key = previous(root)
    method = parent if sample else BASE
    dest = root / (FIT if adapt else GROUP) / part
    start = root / PRIOR / part
    rows, teacher, order = cohort(root, part)
    base = read_path(start, method, order, None if sample else key)
    control = read(start / f"{method}-summary.json")
    log = read(start / f"{method}-moves.json")
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    z = readout(root, part, len(rows), order, adapt=adapt)
    proposals = {}
    for name in TRIALS if sample else [edition(root)[0]]:
        if sample and name == "keep":
            proposals[name] = merit(control, read(start / f"{method}-transfer.json"))
            continue
        label = name if sample else ADAPTED if adapt else LABEL
        paths, record = apply(base, obs, z, name, log["correction"], sample)
        record.update(
            original=log["paths"], forecasts=digest(dest / "forecast/data.json")
        )
        stats = analyze(
            dest,
            label,
            ACGJM if part.endswith("gj") else IPAMJ,
            rows,
            teacher,
            order,
            obs,
            paths,
            record,
            None if sample else edition(root)[1],
            grid=DENSE,
            sample=sample,
        )
        if stats.get("display_failures") or not set(stats["acquisition_misses"]) <= set(
            control["acquisition_misses"]
        ):
            raise ValueError("lost measured data")
        if sample:
            proposals[name] = merit(stats, read(dest / f"{label}-transfer.json"))
        else:
            result = more_sizes(teacher, dest / f"{label}.otf", teacher.ids, EXTERNAL)
            save_json(dest / f"{label}-external.json", result)
            print(part, "external", result["passed"], flush=True)
    if sample:
        choice = min(TRIALS, key=proposals.get)
        save_json(
            root / GROUP / "selection.json",
            {
                "config": signature(root),
                "winner": LABEL,
                "scores": proposals,
                "method": choice,
                "inputs": list(PANELS),
            },
        )
        print(choice, proposals, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("forecast", "fit"))
    p.add_argument("parts", nargs="+", choices=(SAMPLE, *TESTS))
    p.add_argument("--adapt", action="store_true")
    args = p.parse_args()
    torch.set_num_threads(1)
    for part in args.parts:
        (forecast if args.stage == "forecast" else run)(
            args.root, part, adapt=args.adapt
        )
