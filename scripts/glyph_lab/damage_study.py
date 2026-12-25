"""Evaluate suggested edits of existing Bunsen outlines on known corruptions.

Hold out the original definition as the answer. A correction uses the
corrupted glyph and optionally an external Mincho image. Intact glyphs test
the cost of needless edits. Results for existing GJ are descriptive only.
"""

import argparse
import tempfile
from pathlib import Path

import numpy as np
from comparison import assemble, read
from damage_data import dataset, storage
from detail_eval import model, phase_average
from fidelity import Master
from fontTools.ttLib import TTFont
from highres import ACGJM
from metrics import save_json
from outline import compile_otf, roundtrip
from prepare import CATALOG, digest
from proof import verify
from quality import SIZES, compare
from scipy import ndimage as ndi
from study import score
from weight import reference

NETWORKS = ("blind", "ref", "warped", "aligned")
CUTOFFS = (32, 80, 128, 176)


def gate(edited, prediction, cut):
    """Weight a neighbourhood of the proposed edit by its strongest signal."""
    if (
        edited.shape != prediction.shape
        or edited.ndim != 3
        or edited.dtype != np.uint8
        or prediction.dtype != np.uint8
    ):
        raise ValueError("expected matching glyph rasters")
    delta = prediction.astype(np.float32) - edited
    local = ndi.maximum_filter(np.abs(delta), size=(1, 5, 5))
    return np.clip((local - cut) / 56.0, 0.0, 1.0)


def local_mix(base, prediction, weight):
    if len(prediction) != len(weight) or len(prediction) != len(base):
        raise ValueError("mismatched blending batch")
    step = base.shape[-1] // prediction.shape[-1]
    if step == 1:
        a, b = weight, prediction
    else:
        # Interpolate each glyph separately without sampling adjacent glyphs.
        a = np.stack(
            [ndi.zoom(x, step, order=1, grid_mode=True, mode="nearest") for x in weight]
        )
        b = np.stack(
            [
                ndi.zoom(x, step, order=3, grid_mode=True, mode="nearest")
                for x in prediction
            ]
        )
    result = base.astype(np.float32) * (1.0 - a) + b * a
    return np.clip(np.rint(result), 0, 255).astype(np.uint8)


def inputs(root, part):
    rows, data, meta = dataset(root, part)
    if part == "gj":
        catalog = read(CATALOG)
        definitions = {a["figure_name"].lower(): a["kage"] for a in catalog["items"]}
        deps = catalog["dependencies"]
    else:
        src = storage(root, part) / "perturbed.json"
        if meta["perturbed"] != digest(src):
            raise ValueError("corrupt challenge")
        definitions = read(src)
        deps = {}
    source = {
        "glyphs": [definitions[r["id"]] for r in rows],
        "dependencies": deps,
        "weight": 400,
    }
    return rows, data, meta, source


def network(root, name, epoch, guide):
    folder = root / "damage" / f"net-{name}"
    spec = model(folder, epoch)
    row = read(folder / "training.json")[epoch - 1]
    if (
        name not in NETWORKS
        or Path(row["input"]).name != "edited128.raw"
        or Path(row["target"]).name != "clean128.raw"
    ):
        raise ValueError("unexpected restoration run")
    if name == "blind":
        if guide or row["guide"]:
            raise ValueError("not a blind control")
    elif guide not in ("ref", "warped") or Path(row["guide"]).name != f"{name}128.raw":
        raise ValueError("invalid guide")
    return spec


def predict(root, data, trial):
    spec = network(root, trial["name"], trial["epoch"], trial["guide"])
    if spec["sha256"] != trial["model"]:
        raise ValueError("restoration checkpoint changed")
    return phase_average(spec, data["edited"], data.get(trial["guide"]))


def coarse(clean, edited, pred, categories, cutoff):
    alpha = gate(edited, pred, cutoff)
    new = local_mix(edited, pred, alpha)
    marked = alpha.max(axis=(1, 2)) > 0
    intact = np.asarray(categories) == "intact"
    values = np.minimum(clean, new).sum(axis=(1, 2)) / np.maximum(
        1, np.maximum(clean, new).sum(axis=(1, 2))
    )
    # Calibration includes an explicit cost for changing intact glyphs.
    return {
        "score": float(values.mean() - 0.012 * marked[intact].mean()),
        "marked": int(marked.sum()),
        "intact_marked": int(marked[intact].sum()),
        "iou": float(values.mean()),
    }


def screen(root, net):
    _, data, meta = dataset(root, "validation")
    guides = {
        "blind": [None],
        "ref": ["ref"],
        "warped": ["warped"],
        "aligned": ["ref", "warped"],
    }[net]
    experiments = []
    for epoch in (6, 12):
        for guide in guides:
            spec = network(root, net, epoch, guide)
            trial = {
                "name": net,
                "epoch": epoch,
                "guide": guide,
                "model": spec["sha256"],
            }
            y = predict(root, data, trial)
            for cutoff in CUTOFFS:
                perf = coarse(
                    data["clean"], data["edited"], y, meta["categories"], cutoff
                )
                experiments.append({**trial, "cutoff": cutoff, **perf})
    selected = max(experiments, key=lambda x: x["score"])
    print("validation", selected, flush=True)
    save_json(
        root / f"damage/screen-{net}.json",
        {
            "trials": experiments,
            "selected": selected,
            "data": digest(storage(root, "validation") / "dataset.json"),
        },
    )


def replace_cff(base, patch, destination, indices):
    """Preserve untouched charstrings by substituting same-grid CFF glyphs."""
    if len(set(indices)) != len(indices):
        raise ValueError("duplicate glyph")
    with TTFont(base, recalcTimestamp=False) as original, TTFont(patch) as updates:
        a = original["CFF "].cff.topDictIndex[0]
        b = updates["CFF "].cff.topDictIndex[0]
        if (
            len(a.FDArray) != 1
            or len(b.FDArray) != 1
            or original["head"].unitsPerEm != updates["head"].unitsPerEm
            or any(
                getattr(a.FDArray[0].Private, k) != getattr(b.FDArray[0].Private, k)
                for k in ("defaultWidthX", "nominalWidthX")
            )
            or any(
                len(ft["CFF "].cff.GlobalSubrs)
                or hasattr(ft["CFF "].cff.topDictIndex[0].FDArray[0].Private, "Subrs")
                for ft in (original, updates)
            )
        ):
            raise ValueError(
                "CFF source should be unsubroutinized and in matching units"
            )
        x = original.getBestCmap()
        y = updates.getBestCmap()
        if len(y) != len(indices):
            raise ValueError("unexpected edit count")
        for j, i in enumerate(indices):
            name = x[0xF0000 + int(i)]
            donor = y[0xF0000 + j]
            if original["hmtx"][name][0] != updates["hmtx"][donor][0]:
                raise ValueError("changed advance width")
            src = b.CharStrings[donor]
            src.private = a.FDArray[0].Private
            a.CharStrings[name] = src
            original["hmtx"][name] = updates["hmtx"][donor]
        original.save(destination)


def build(base, font, masks, over, alpha, y):
    in_use = alpha.max(axis=(1, 2)) > 0
    ids = np.flatnonzero(in_use)
    if not len(ids):
        return {k: masks[k] for k in SIZES}, over, ids
    subset = []
    for i in range(0, len(ids), 48):
        take = ids[i : i + 48]
        subset.append(local_mix(masks[512][take], y[take], alpha[take]))
    with tempfile.TemporaryDirectory(dir=base.parent) as directory:
        patch = Path(directory) / "edits.otf"
        new, _, overflow = roundtrip(
            np.concatenate(subset),
            SIZES,
            factor=1,
            workers=4,
            fractional=True,
            trace_args=["-a", "0.6", "-O", "0.15"],
            font_args=["--no-simplify"],
            font_output=patch,
        )
        replace_cff(base, patch, font, ids)
    output = {s: masks[s].copy() for s in SIZES}
    outside = {}
    for s in SIZES:
        output[s][ids] = new[s]
        outside[s] = sorted(
            [i for i in over[s] if not in_use[i - 1]]
            + [int(ids[i - 1]) + 1 for i in overflow[s]]
        )
    verify(font, len(in_use), output, expected_overflow=outside)
    return output, outside, ids


def by_fault(result, kinds):
    groups = {}
    for key in sorted(set(kinds)):
        items = [row for row, k in zip(result["rows"], kinds, strict=True) if k == key]
        groups[key] = {
            "n": len(items),
            "strict": sum(int(row["pass"]) for row in items),
            "iou128": float(np.mean([r["128"]["iou"] for r in items])),
            "lost128": sum(r["128"]["lost"] for r in items),
        }
    return groups


def challenge(root, part, trials):
    rows, data, meta, source = inputs(root, part)
    ids = [r["id"] for r in rows]
    dest = storage(root, part) / "audit"
    dest.mkdir(exist_ok=True)
    proposals = {k: predict(root, data, spec) for k, spec in trials.items()}
    if part == "gj":
        teacher = Master(ACGJM, rows)
        truth = {s: teacher.images(s) for s in SIZES}
        scope = "catalogue vs external source, no clean Bunsen label"
    else:
        truth, _ = reference(root, part, 400)
        scope = "known undamaged Bunsen"
    results = {}
    with tempfile.TemporaryDirectory(dir=dest) as directory:
        base = Path(directory) / "before.otf"
        original, _, over = compile_otf(source, (*SIZES, 512), font_output=base)
        if not np.array_equal(original[128], data["edited"]):
            raise ValueError("wrong damaged source")
        for name in ["before", *trials]:
            if name == "before":
                images = original
                outside = over
                selected = []
                font = base
            else:
                font = Path(directory) / f"{name}.otf"
                y = proposals[name]
                alpha = gate(data["edited"], y, trials[name]["cutoff"])
                images, outside, selected = build(base, font, original, over, alpha, y)
                if not len(selected):
                    font = base
            result = compare(truth, images, outside, ids)
            result.update(
                scope=scope,
                bytes=font.stat().st_size,
                edits=list(map(int, selected)),
                ordering=meta["signature"],
                faults=by_fault(result, meta["categories"]),
            )
            for s in SIZES:
                images[s].tofile(dest / f"{name}-{s}.raw")
            if name != "before" and part == "gj":
                (dest / f"{name}-local-preview.otf").write_bytes(font.read_bytes())
            print(
                part,
                name,
                "edits",
                len(selected),
                "strict",
                result["passed"],
                "iou",
                result["sizes"]["128"]["iou"],
                "score",
                score(result),
                "lost",
                result["sizes"]["128"]["lost"],
                flush=True,
            )
            save_json(dest / f"{name}.json", result)
            results[name] = result
    return rows, results


def signature(root):
    return {
        k: digest(storage(root, k) / "dataset.json") for k in ("train", "validation")
    }


def select(root):
    trials = {}
    for net in NETWORKS:
        info = read(root / f"damage/screen-{net}.json")
        if info["data"] != signature(root)["validation"]:
            raise ValueError("validation changed")
        trials[net] = info["selected"]
    _, results = challenge(root, "validation", trials)
    scores = {
        k: score(v)
        - 0.025 * (1 - v["faults"]["intact"]["strict"] / v["faults"]["intact"]["n"])
        for k, v in results.items()
    }
    plan = {
        "scores": scores,
        "winner": max(scores, key=scores.get),
        "challenger": max(NETWORKS[1:], key=scores.get),
        "methods": trials,
        "data": signature(root),
    }
    path = root / "damage/selection.json"
    if path.exists() and read(path) != plan:
        raise ValueError("challenge already frozen")
    save_json(path, plan)
    print("winner", plan["winner"], scores, flush=True)


def audit(root, part):
    plan = read(root / "damage/selection.json")
    if plan["data"] != signature(root):
        raise ValueError("training or validation changed")
    trials = {k: plan["methods"][k] for k in ("blind", plan["challenger"])}
    rows, results = challenge(root, part, trials)
    summary = assemble(rows, results, ["before", "blind"], plan["challenger"])
    summary["selection"] = plan["winner"]
    summary["scope"] = results["before"]["scope"]
    save_json(storage(root, part) / "audit/summary.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=[*NETWORKS, "select", "test", "gj"])
    a = p.parse_args()
    if a.stage in NETWORKS:
        screen(a.root, a.stage)
    elif a.stage == "select":
        select(a.root)
    else:
        audit(a.root, a.stage)
