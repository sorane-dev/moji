"""Compare the critical-pixel fine-tune against the locked weight estimator.

The old and new models share the same regular image and conditional renderer.
The first comparison is made on endpoint weights only. A separate population
of 512 glyphs is reserved for the selected estimator and its 550 interpolation.
"""

import argparse
from pathlib import Path

import master_low
import master_net
import numpy as np
import polish
import torch
from comparison import assemble, read
from master_data import dataset, location
from master_study import ENDPOINTS, GRID, frozen, loss_audit, models, trace_all
from metrics import components, save_json
from prepare import ROOT, digest
from quality import SIZES, compare, contact
from scipy.ndimage import maximum_filter
from study import score
from weight import AUDIT, infer

ALTS = ("constrained", "refined", "average", "preserve")
CHUNK = 48
CHECKS = ("confirm", "reserve512", "gj")


def stamp(root):
    if frozen(root) != "constrained":
        raise ValueError("expected the constrained baseline")
    files = [root / "conditional/epoch-012.bpk", root / "master/selection.json"]
    for kind in ("calibrate", "low24", "low48"):
        initial = root / f"master/{kind}.npz"
        new = root / f"master/refined/{kind}.npz"
        info = read(new.with_suffix(".json"))
        if (
            info["parent"] != digest(initial)
            or info["model"] != digest(new)
            or info["training"] != digest(location(root, "extra") / "dataset.json")
            or 550 in info["weights"]
        ):
            raise ValueError("different refinement training")
        files.extend([initial, new, new.with_suffix(".json")])
    return {
        "models": {str(p.relative_to(root)): digest(p) for p in files},
        "polisher": digest(polish.BINARY),
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "endpoint": list(ENDPOINTS),
        "grid": GRID,
    }


def load_models(root, methods):
    pair = {}
    if set(methods) - {"refined"}:
        pair["first"] = models(root)
    if set(methods) - {"constrained"}:
        pair["second"] = (
            master_net.load(root, True),
            {s: master_low.load(root, s, True) for s in master_low.BAND},
        )
    return pair


def evidence(pair, src, base, w):
    fine, small = pair
    image, high, low = master_net.predict(fine, src, base, w)
    return image, {
        256: high,
        128: low,
        **{s: master_low.forecast(net, src, base, s, w) for s, net in small.items()},
    }


def combine(a, b):
    raw = ((a[0].astype(np.uint16) + b[0] + 1) // 2).astype(np.uint8)
    return raw, {s: 0.5 * (a[1][s] + b[1][s]) for s in SIZES}


def goals(raw, logits, protect=False):
    masks = {}
    for s in SIZES:
        level = logits[s]
        signs = level >= 0
        if protect:
            # Price missing ink more highly only where it might be isolated.
            # Never add pixels outside the two models' uncertain band.
            neighbours = maximum_filter(signs, size=(1, 3, 3), mode="constant")
            signs |= (~neighbours) & (level >= -0.9)
        masks[s] = (
            np.where(signs, np.maximum(raw, 128), np.minimum(raw, 127))
            if s == 256
            else signs.astype(np.uint8) * 255
        )
    return masks


def alternatives(nets, src, base, w, methods):
    if not set(methods) <= set(ALTS):
        raise ValueError("unknown master predictor")
    scores = {kind: evidence(net, src, base, w) for kind, net in nets.items()}
    for keys in (("constrained",), ("refined",), ("average", "preserve")):
        requested = [k for k in keys if k in methods]
        if not requested:
            continue
        if keys[0] == "constrained":
            raw, logits = scores["first"]
        elif keys[0] == "refined":
            raw, logits = scores["second"]
        else:
            raw, logits = combine(scores["first"], scores["second"])
        traced = trace_all(raw, 2)
        fitted = polish.fit(traced, raw, GRID, steps=3)
        ink, _, outside = polish.evaluate(fitted, GRID)
        for method in requested:
            target = goals(raw, logits, method == "preserve")
            adjusted, _, _ = polish.restore_topology(
                fitted, GRID, target, ink, outside, rounds=4
            )
            yield method, adjusted, raw


def predict(nets, src, base, w, methods):
    paths = {key: [] for key in methods}
    masks = {key: [] for key in methods}
    for j in range(0, len(src), CHUNK):
        sl = slice(j, j + CHUNK)
        for key, batch, raw in alternatives(nets, src[sl], base[sl], w, methods):
            paths[key].extend(batch["paths"])
            masks[key].append(raw)
    return {
        k: ({"side": 512, "paths": paths[k]}, np.concatenate(masks[k])) for k in methods
    }


def spurious(truth, masks):
    return {
        str(s): sum(
            int(contact(components(b)[0], components(a)[0]) > 0)
            for a, b in zip(truth[s], masks[s], strict=True)
        )
        for s in SIZES
    }


def merit(entry):
    n = entry["sizes"]["256"]["n"]
    # Charge for new ink islands as well as the lost ones in the common score.
    return (
        score(entry)
        + (0.08 * entry["passed"] - 0.15 * sum(entry["spurious"].values())) / n
    )


def select(root):
    cfg = stamp(root)
    out = root / "master/refined"
    table = {}
    for w in ENDPOINTS:
        subs = {}
        for method in ALTS:
            record = read(out / "validation" / str(w) / f"{method}.json")
            if record["config"] != cfg or record["weight"] != w:
                raise ValueError("wrong validation conditions")
            subs[method] = merit(record)
        table[str(w)] = subs
    common = {m: sum(t[m] for t in table.values()) / len(ENDPOINTS) for m in ALTS}
    selected = max(common, key=common.get)
    policy = {"winner": selected, "config": cfg, "endpoints": table, "scores": common}
    plan = out / "selection.json"
    if plan.exists() and read(plan) != policy:
        raise ValueError("different fine-tuning decision")
    save_json(plan, policy)
    print(selected, common, flush=True)


def project(root, plan, src, w):
    cfg = plan["config"]
    if (
        cfg["polisher"] != digest(polish.BINARY)
        or cfg["renderer"] != digest(ROOT / "target/release/examples/glyph_lab_otf")
        or w not in AUDIT
    ):
        raise ValueError("unrecognized renderer or weight")
    for name, sha in cfg["models"].items():
        if name == "conditional/epoch-012.bpk":
            ckpt = (
                root / "models" / name
                if (root / "bundle.json").exists()
                else root / name
            )
            file = ckpt
        else:
            file = root / name
        if digest(file) != sha:
            raise ValueError(f"changed inference weight {name}")
    method = plan["winner"]
    nets = load_models(root, [method])
    batch, raw = predict(nets, src, infer(ckpt, src, w), w, [method])[method]
    return batch, GRID, raw


def audit(root, part):
    cfg = stamp(root)
    dest = root / "master/refined"
    if part == "validation":
        methods = ALTS
    else:
        plan = read(dest / "selection.json")
        if plan["config"] != cfg:
            raise ValueError("changed master models")
        selected = plan["winner"]
        methods = tuple(dict.fromkeys(("constrained", selected)))
    meta, src, coarse, teacher = dataset(root, part)
    signature = read(location(root, part) / "dataset.json")
    ids = [r["id"] for r in meta]
    nets = load_models(root, methods)
    for w in ENDPOINTS if part == "validation" else AUDIT:
        i = AUDIT.index(w)
        folder = dest / part / str(w)
        folder.mkdir(parents=True, exist_ok=True)
        outputs = predict(nets, src, coarse[:, i], w, methods)
        truth = {s: tiles[:, i] for s, tiles in teacher.items()}
        results = {}
        for name, (batch, _) in outputs.items():
            masks, nbytes, overflow = polish.evaluate(batch, GRID)
            entry = compare(truth, masks, overflow, ids)
            if name == "constrained":
                old = read(location(root, part) / str(w) / "constrained.json")
                if entry["rows"] != old["rows"]:
                    raise ValueError("baseline drifted")
            entry.update(
                config=cfg,
                bytes=nbytes,
                part=part,
                weight=w,
                manifest=signature["source"],
                lost=loss_audit(truth, masks, entry),
                spurious=spurious(truth, masks),
                reference_overflow={
                    s: [int(g) + 1 for g in signature["overflow"].get(f"{w}-{s}", [])]
                    for s in SIZES
                },
            )
            save_json(folder / f"{name}.json", entry)
            for s, mask in masks.items():
                mask.tofile(folder / f"{name}-{s}.raw")
            print(
                part,
                w,
                name,
                entry["passed"],
                round(entry["sizes"]["128"]["iou"], 6),
                [item["lost"] for item in entry["sizes"].values()],
                list(entry["spurious"].values()),
                round(merit(entry), 5),
                flush=True,
            )
            results[name] = entry
        if part != "validation":
            save_json(
                folder / "summary.json",
                assemble(
                    meta,
                    results,
                    ["constrained"] if selected != "constrained" else [],
                    selected,
                ),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=("validation", "select", *CHECKS))
    a = p.parse_args()
    torch.set_num_threads(2)
    if a.part == "select":
        select(a.root)
    else:
        audit(a.root, a.part)
