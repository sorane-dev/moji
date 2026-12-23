"""Compare and freeze CNN raster adaptation before testing new inputs."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import FONT_ARGS, issue_counts
from coverage_net import enhance
from highres import IPAMJ, RENDER, images
from metrics import save_json
from outline import compile_otf
from phase_study import project
from prepare import digest
from qa_data import load
from quality import SIZES, aggregate, compare, metrics
from raster_study import expanded_recipe, reconstruct
from restore import FORMATS, inputs
from study import score


def editor_images(rows, side, font=IPAMJ):
    names = [r["id"] for r in rows]
    if len(set(names)) != len(names):
        raise ValueError("duplicate post names")
    args = {
        "glyphs": {name: [] for name in names},
        "sizes": [side],
        "styles": [],
        "dependencies": {},
    }
    data = subprocess.check_output([RENDER, font], input=json.dumps(args).encode())
    order = {k: i for i, k in enumerate(sorted(names))}
    values = np.frombuffer(data, np.uint8).reshape(len(names), side, side)
    return values[[order[k] for k in names]]


def dataset(root, part, mode):
    if part != "novel":
        return inputs(root, part, mode)
    rows, master, signature = load(root, part)
    if mode == "ft128":
        return rows, master.images(128), master, signature
    side = FORMATS[mode][0]
    check = root / "validation"
    expected = read(check / "manifest.json")
    supplied = images(check, "ref", side)[:24]
    if digest(RENDER) != expected["sources"][str(RENDER)] or not np.array_equal(
        editor_images(expected["rows"][:24], side), supplied
    ):
        raise ValueError("different editor rasterizer")
    return rows, editor_images(rows, side), master, signature


def recipe(root, mode):
    return {
        **expanded_recipe(root, mode),
        **{
            f: digest(root / f)
            for f in (
                "phase/selection.json",
                f"coverage-{mode}.npz",
                f"coverage-{mode}.json",
                f"restoration/{mode}/frozen.json",
            )
        },
    }


def convert(root, raw, mode, kind, flips):
    if kind == "refined":
        return reconstruct(root, raw, mode, kind)
    if kind != "cnn":
        raise ValueError("unknown restoration method")
    data = enhance(root, mode, raw, flips)
    paths = []
    for j in range(0, len(data), 256):
        batch, _, _ = project(root, data[j : j + 256])
        if batch["side"] != 2048:
            raise ValueError("unexpected vector grid")
        paths += batch["paths"]
    return {"paths": paths, "side": 2048}


def frozen(root, raw, mode):
    plan = read(root / f"enhanced/{mode}/selection.json")
    if recipe(root, mode) != plan["sources"]:
        raise ValueError("changed enhancement plan")
    return convert(root, raw, mode, plan["winner"], plan["flips"])


def select_rotation(root, mode, raw, master):
    target = master.images(256)
    scores = []
    for flips in (False, True):
        pred = enhance(root, mode, raw, flips)
        m = aggregate([metrics(y, x) for y, x in zip(target, pred, strict=True)])
        scores.append(m)
        print(mode, "input", flips, m, flush=True)
    return scores[1]["iou"] > scores[0]["iou"], scores


def evaluate(root, part, mode):
    folder = root / "enhanced" / mode
    path = folder / "selection.json"
    out = folder / part
    out.mkdir(parents=True, exist_ok=True)
    rows, raw, master, sig = dataset(root, part, mode)
    versions = recipe(root, mode)
    if read(root / f"restoration/{mode}/frozen.json")["winner"] != "refined":
        raise ValueError("expected the validated refinement control")
    if part == "validation":
        flips, rotation = select_rotation(root, mode, raw, master)
    else:
        confirmed = read(path)
        if confirmed["sources"] != versions:
            raise ValueError("changed model or sources")
        flips = confirmed["flips"]
    results = {}
    # Compare identical input rasters. Neither branch can access the master.
    for method in ("refined", "cnn"):
        if method == "refined" and part != "novel":
            source = root / "restoration" / mode / part
            previous = read(source / "refined.json")
            if previous["source"] != sig:
                raise ValueError("baseline order changed")
            results[method] = previous
            if part == "gj":
                for s in SIZES:
                    file = source / f"refined-{s}.raw"
                    dest = out / file.name
                    if not dest.exists():
                        dest.hardlink_to(file)
                    if digest(file) != digest(dest):
                        raise ValueError("changed reference tiles")
            save_json(out / "refined.json", previous)
            continue
        batch = convert(root, raw, mode, method, flips)
        masks, nbytes, over = compile_otf(batch, SIZES, font_args=FONT_ARGS)
        truth = {s: master.images(s) for s in SIZES}
        report = issue_counts(compare(truth, masks, over, master.ids))
        report.update(
            bytes=nbytes,
            source=sig,
            mode=mode,
            flips=flips if method == "cnn" else None,
        )
        results[method] = report
        save_json(out / f"{method}.json", report)
        if part != "validation":
            for s, array in masks.items():
                array.tofile(out / f"{method}-{s}.raw")
        print(
            mode,
            part,
            method,
            report["passed"],
            report["counts_ok"],
            report["sizes"]["128"],
            [m["lost"] for m in report["sizes"].values()],
            flush=True,
        )
    if part == "validation":
        scores = {k: score(v) for k, v in results.items()}
        confirmed = {
            "winner": max(scores, key=scores.get),
            "scores": scores,
            "flips": flips,
            "input_metrics": rotation,
            "sources": versions,
        }
        if path.exists() and confirmed != read(path):
            raise ValueError("validation choice has been fixed")
        save_json(path, confirmed)
    summary = assemble(rows, results, ["refined"], confirmed["winner"])
    save_json(out / "summary.json", summary)
    print(
        part,
        mode,
        confirmed["winner"],
        confirmed["scores"],
        summary["paired"]["refined"]["all"]["strict"],
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "novel", "gj"])
    p.add_argument("modes", nargs="+", choices=FORMATS)
    a = p.parse_args()
    for mode in a.modes:
        evaluate(a.root, a.part, mode)
