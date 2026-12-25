"""Compare the same input format before and after learned coverage restoration."""

import argparse
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import FONT_ARGS, extract, issue_counts, load_edge
from metrics import save_json
from outline import compile_otf, roundtrip
from prepare import digest
from quality import SIZES, compare
from repair import project
from restore import FORMATS, inputs, restore
from study import score


def recipe(root, mode):
    paths = [
        root / f"restore-{mode}.npz",
        root / f"restore-{mode}.json",
        root / "edge8-wide.npz",
        root / "edge16-wide.npz",
        root / "repair/selection.json",
        root / "train/manifest.json",
        root / "validation/manifest.json",
    ]
    return {str(p.relative_to(root)): digest(p) for p in paths}


def expanded_recipe(root, mode):
    files = recipe(root, mode)
    if mode.startswith("editor"):
        base = root / f"edge-{mode}.npz"
        files.update({p.name: digest(p) for p in (base, base.with_suffix(".json"))})
    return files


def select(root, mode):
    """Include direct editor supervision before freezing the final test."""
    out = root / "restoration" / mode
    plan = read(out / "selection.json")
    if plan["source"] != recipe(root, mode):
        raise ValueError("changed validation experiment")
    model = "edge16-wide" if mode == "ft128" else f"edge-{mode}"
    side = FORMATS[mode][0]
    for alpha in (0.1, 0.3, 0.6):
        result = read(root / "fidelity/validation" / f"{side}-{model}-r1-a{alpha}.json")
        if result["model"] != digest(root / f"{model}.npz") or result["side"] != side:
            raise ValueError("wrong restoration checkpoint")
        if [r["id"] for r in result["rows"]] != [
            r["id"] for r in read(root / "validation/manifest.json")["rows"]
        ]:
            raise ValueError("different validation order")
        plan["scores"][f"direct-{alpha}"] = score(result)
    plan["winner"] = max(plan["scores"], key=plan["scores"].get)
    plan["source"] = expanded_recipe(root, mode)
    target = out / "frozen.json"
    if target.exists() and read(target) != plan:
        raise ValueError("final settings changed")
    save_json(target, plan)
    print(mode, plan["winner"], plan["scores"], flush=True)


def reconstruct(root, raw, mode, method, restored=None):
    """One of the fixed recipes. No target raster or font is accepted here."""
    if raw.dtype != np.uint8 or raw.shape[1:] != (FORMATS[mode][0],) * 2:
        raise ValueError("wrong input dimensions")
    if method in ("restored", "refined"):
        raw = restore(raw, mode, root) if restored is None else restored
    if method in ("refined", "unadapted"):
        if raw.shape[1] != 256:
            raise ValueError("need 256px masks before correction")
        paths = []
        for start in range(0, len(raw), 256):
            batch, _, _ = project(root, raw[start : start + 256])
            if batch["side"] != 2048:
                raise ValueError("unexpected output side")
            paths.extend(batch["paths"])
    elif method in ("native", "restored") or method.startswith("direct-"):
        editor = method.startswith("direct-") and mode.startswith("editor")
        weight = f"edge-{mode}" if editor else f"edge{2048 // raw.shape[1]}-wide"
        alpha = float(method[7:]) if method.startswith("direct-") else 0.3
        meta, params = load_edge(root / f"{weight}.npz")
        if meta["side"] != raw.shape[1]:
            raise ValueError("edge model does not match input")
        paths = extract(raw, params, 1, [(alpha, 0.5)])[0]
    else:
        raise ValueError("unsupported reconstruction")
    return {"paths": paths, "side": 2048}


def evaluate(root, part, mode):
    folder = root / "restoration" / mode
    output = folder / part
    output.mkdir(parents=True, exist_ok=True)
    plan = folder / "selection.json"
    key = recipe(root, mode)
    rows, raw, master, sig = inputs(root, part, mode)
    if part == "validation":
        methods = ["previous", "native", "restored", "refined"]
        if raw.shape[1] == 256:
            methods.append("unadapted")
    else:
        selected = read(folder / "frozen.json")
        if expanded_recipe(root, mode) != selected["source"]:
            raise ValueError("changed restoration experiment")
        methods = ["previous", "native", selected["winner"]]
        if raw.shape[1] == 256:
            methods.append("unadapted")
        methods = list(dict.fromkeys(methods))
    reports = {}
    restored = restore(raw, mode, root)
    print(part, mode, "prediction", restored.shape, flush=True)
    for method in methods:
        if method == "previous":
            tiles, nbytes, over = roundtrip(raw, SIZES, fractional=True)
        else:
            batch = reconstruct(root, raw, mode, method, restored)
            tiles, nbytes, over = compile_otf(batch, SIZES, font_args=FONT_ARGS)
        targets = {s: master.images(s) for s in SIZES}
        result = issue_counts(compare(targets, tiles, over, master.ids))
        result.update(bytes=nbytes, source=sig, mode=mode)
        save_json(output / (method + ".json"), result)
        reports[method] = result
        if part != "validation" and method in (selected["winner"], "native"):
            for s, tile in tiles.items():
                tile.tofile(output / f"{method}-{s}.raw")
        m = result["sizes"]
        print(
            part,
            mode,
            method,
            result["passed"],
            result["counts_ok"],
            [round(v["iou"], 5) for v in m.values()],
            [v["lost"] for v in m.values()],
            round(score(result), 5),
            flush=True,
        )
    if part == "validation":
        scores = {k: score(result) for k, result in reports.items()}
        selected = {
            "winner": max(scores, key=scores.get),
            "scores": scores,
            "source": key,
        }
        if plan.exists() and selected != read(plan):
            raise ValueError("changed restoration winner")
        save_json(plan, selected)
    prior = ["previous", "native"]
    if raw.shape[1] == 256:
        prior.append("unadapted")
    summary = assemble(rows, reports, prior, selected["winner"])
    save_json(output / "summary.json", summary)
    print(part, mode, "winner", selected["winner"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "select", "raster", "gj"])
    p.add_argument("modes", nargs="+", choices=FORMATS)
    a = p.parse_args()
    for mode in a.modes:
        if a.part == "select":
            select(a.root, mode)
        else:
            evaluate(a.root, a.part, mode)
