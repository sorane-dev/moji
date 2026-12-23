"""Evaluate a single weight-conditioned reconstruction rule at seen and unseen weights.

Only Regular and predictions are visible in 'proposals'. Selection sees the
two endpoint weights on validation. Evaluate 550 after freezing the rule.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import master_low
import master_net
import numpy as np
import polish
import torch
from comparison import assemble, read
from disagreements import lost_components
from highres import images
from master_data import dataset, location
from metrics import save_json
from outline import trace
from prepare import ROOT, digest
from quality import SIZES, compare
from study import PRECISE, score
from weight import AUDIT
from weight_study import apply, environment

METHODS = ("previous", "conditional", "calibrated", "constrained")
ENDPOINTS = (300, 700)
GRID = 4096


def fingerprint(root):
    files = [
        "conditional/epoch-012.bpk",
        "weights/selection.json",
        "master/calibrate.npz",
        "master/low24.npz",
        "master/low48.npz",
        "master/train/dataset.json",
        "master/validation/dataset.json",
    ]
    return {
        "models": {f: digest(root / f) for f in files},
        "polisher": digest(polish.BINARY),
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "grid": GRID,
        "endpoints": list(ENDPOINTS),
    }


def models(root):
    return master_net.load(root), {s: master_low.load(root, s) for s in master_low.BAND}


def signals(nets, source, base, w):
    """Make all decisions from the input masks and the weight alone."""
    fine, smalls = nets
    raw, logits, half = master_net.predict(fine, source, base, w)
    low = {s: master_low.forecast(net, source, base, s, w) for s, net in smalls.items()}
    target = {
        s: np.where(v >= 0, np.uint8(255), np.uint8(0))
        for s, v in {**low, 128: half}.items()
    }
    target[256] = np.where(logits >= 0, np.maximum(raw, 128), np.minimum(raw, 127))
    return raw, target


def trace_all(raw, workers):
    size = raw.shape[1]
    if size not in (128, 256):
        raise ValueError("wrong input grid")
    project = partial(trace, factor=512 // size, options=PRECISE["trace_args"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return {"side": 512, "paths": list(pool.map(project, raw))}


def proposals(nets, source, base, w, methods, workers=3):
    if not set(methods) <= set(METHODS[1:]):
        raise ValueError("unknown weight proposal")
    if "conditional" in methods:
        yield "conditional", trace_all(base, workers), 2048
    if not set(methods) & {"calibrated", "constrained"}:
        return
    raw, target = signals(nets, source, base, w)
    initial = trace_all(raw, workers)
    estimate = polish.fit(initial, raw, GRID, steps=3)
    if "calibrated" in methods:
        yield "calibrated", estimate, GRID
    if "constrained" in methods:
        masks, _, over = polish.evaluate(estimate, GRID)
        fixed, _, _ = polish.restore_topology(
            estimate, GRID, target, masks, over, rounds=4
        )
        yield "constrained", fixed, GRID


def paths(root, part, nets, source, base, w, methods, workers=3):
    output = {key: [] for key in methods}
    if "previous" in methods:
        old = read(root / "weights/selection.json")
        if old["config"] != environment(root):
            raise ValueError("previous weight transfer changed")
        spec = old["weights"][str(w)]
        src = images(root / part, "src", spec["side"])
        if len(src) != len(source):
            raise ValueError("misaligned baseline")
        mask = apply(spec, src, w)
        output["previous"] = trace_all(mask, workers)["paths"]
    rest = [k for k in methods if k != "previous"]
    for j in range(0, len(source), 64):
        sl = slice(j, j + 64)
        for name, batch, grid in proposals(
            nets, source[sl], base[sl], w, rest, workers
        ):
            if grid != (2048 if name == "conditional" else GRID):
                raise ValueError("wrong OTF grid")
            output[name].extend(batch["paths"])
    return output


def project(root, plan, src, w):
    """Portable inference for the new endpoint-selected models."""
    from weight import infer

    chosen = plan["winner"]
    if chosen not in METHODS[1:] or w not in AUDIT:
        raise ValueError("weight or task was not calibrated")
    folder = root / "models" if (root / "bundle.json").exists() else root
    ckpt = folder / "conditional/epoch-012.bpk"
    assets = plan["config"]["models"]
    if (
        assets["conditional/epoch-012.bpk"] != digest(ckpt)
        or any(
            assets[f"master/{k}.npz"] != digest(root / f"master/{k}.npz")
            for k in ("calibrate", "low24", "low48")
        )
        or plan["config"]["polisher"] != digest(polish.BINARY)
        or plan["config"]["renderer"]
        != digest(ROOT / "target/release/examples/glyph_lab_otf")
    ):
        raise ValueError("changed master inference")
    base = infer(ckpt, src, w)
    nets = models(root)
    expected = []
    paths = []
    for j in range(0, len(src), 64):
        sl = slice(j, j + 64)
        _, batch, grid = next(proposals(nets, src[sl], base[sl], w, [chosen]))
        paths.extend(batch["paths"])
        raw = (
            base[sl]
            if chosen == "conditional"
            else master_net.predict(nets[0], src[sl], base[sl], w)[0]
        )
        expected.append(raw)
    return {"paths": paths, "side": 512}, grid, np.concatenate(expected)


def loss_audit(truth, masks, data):
    result = {}
    for s in SIZES:
        events = []
        for i, r in enumerate(data["rows"]):
            if r[str(s)]["lost"]:
                missed = lost_components(truth[s][i], masks[s][i])
                events.append(
                    {
                        "id": r["id"],
                        "max_area": max(c["area"] for c in missed),
                        "components": missed,
                    }
                )
        result[str(s)] = {
            "events": events,
            "over4": sum(e["max_area"] > 4 for e in events),
        }
    return result


def select(root):
    table = {}
    for w in ENDPOINTS:
        folder = location(root, "validation") / str(w)
        table[str(w)] = {}
        for name in METHODS:
            d = read(folder / f"{name}.json")
            if (
                d["config"] != fingerprint(root)
                or d["weight"] != w
                or d["part"] != "validation"
            ):
                raise ValueError("unvalidated weight plan")
            table[str(w)][name] = score(d)
    # Choose one method using just the two endpoint scores.
    scores = {m: sum(x[m] for x in table.values()) / 2 for m in METHODS}
    chosen = max(scores, key=scores.get)
    plan = {
        "scores": scores,
        "validation": table,
        "winner": chosen,
        "config": fingerprint(root),
    }
    dest = root / "master/selection.json"
    if dest.exists() and read(dest) != plan:
        raise ValueError("refuse to replace frozen weight selection")
    save_json(dest, plan)
    print("chosen", chosen, scores, flush=True)


def frozen(root):
    d = read(root / "master/selection.json")
    if d["config"] != fingerprint(root):
        raise ValueError("changed weight model")
    return d["winner"]


def audit(root, part):
    valid = part == "validation"
    chosen = None if valid else frozen(root)
    requested = list(METHODS) if valid else list(dict.fromkeys(["previous", chosen]))
    meta, src, coarse, refs = dataset(root, part)
    stamp = read(location(root, part) / "dataset.json")
    ids = [r["id"] for r in meta]
    config = fingerprint(root)
    nets = models(root)
    for w in ENDPOINTS if valid else AUDIT:
        i = AUDIT.index(w)
        folder = location(root, part) / str(w)
        folder.mkdir(parents=True, exist_ok=True)
        proposed = paths(root, part, nets, src, coarse[:, i], w, requested)
        truth = {s: t[:, i] for s, t in refs.items()}
        outside = {
            s: [int(g) + 1 for g in stamp["overflow"].get(f"{w}-{s}", [])]
            for s in SIZES
        }
        results = {}
        for name, lines in proposed.items():
            batch = {"side": 512, "paths": lines}
            grid = 2048 if name in ("previous", "conditional") else GRID
            masks, nbytes, over = polish.evaluate(batch, grid)
            entry = compare(truth, masks, over, ids)
            entry.update(
                weight=w,
                part=part,
                config=config,
                reference_overflow=outside,
                bytes=nbytes,
                manifest=stamp["source"],
                lost=loss_audit(truth, masks, entry),
            )
            save_json(folder / f"{name}.json", entry)
            for s, m in masks.items():
                m.tofile(folder / f"{name}-{s}.raw")
            print(
                part,
                w,
                name,
                entry["passed"],
                [round(entry["sizes"][str(s)]["iou"], 5) for s in SIZES],
                [entry["sizes"][str(s)]["lost"] for s in SIZES],
                [entry["lost"][str(s)]["over4"] for s in SIZES],
                flush=True,
            )
            results[name] = entry
        if chosen:
            save_json(
                folder / "summary.json", assemble(meta, results, ["previous"], chosen)
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part", choices=["validation", "select", "confirm", "gj", "reserve512"]
    )
    p.add_argument("--threads", type=int, default=2)
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    if a.part == "select":
        select(a.root)
    else:
        audit(a.root, a.part)
