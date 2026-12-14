"""Project role-wise optical movement onto original cubic contours.

Evaluate *after* CFF compilation. Compound source shapes come exclusively
from training compounds and the two independent constituents.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from PIL import Image

from assembly import read_inputs, load_assembly
from cool import pace
from cubic import Contours, build_otf, svg, displace, turn_box
from fontout import credits
from metrics import compare, summarize, optical
from pieces_data import Pieces, STYLES
from pieces_layout import Cases
from pieces_render import Proposals
from pieces_seam import roles
from print_data import Face
from polish import mapping, refine
from substance import load_amount, dosage
from swelling import correct
from rhythm import adjust_position, fit, load_rhythm
from sources import ROOT, FACES, fonts

# Predefined widths in units of 4 pixels; finer updates can damage stems.
VARIANTS = dict(
    layout=(0.0, 0.0),
    light=(1.3, 0.6),
    fit=(0.0, 0.0),
    soft=(0.0, 0.0),
    hard=(0.0, 0.0),
    hybrid=(1.3, 0.6),
)
REFINE = dict(soft=0.45, fit=1.3, hard=4.0, hybrid=1.3)
# All the variants use the same predicted edge field except substance and dose.
MASS = dict(
    mass=(1.0, 0.0),
    partial=(0.60, 0.0),
    balance=(1.0, 0.48),
    full=(1.0, 1.0),
    substance=(1.0, 0.0),
    dose=(1.0, 0.48),
)
REPOSITION = dict(nudge=0.45, rhythm=1.0, wide=1.5)
VARIANTS.update({k: (0.0, 0.0) for k in MASS | REPOSITION})


@torch.inference_mode()
def motion_fields(model, inputs, flags, batch=24):
    dev = next(model.parameters()).device
    values = []
    edges = []
    for j in range(0, len(inputs), batch):
        pred, _, flow = model(
            torch.tensor(inputs[j : j + batch], device=dev),
            torch.tensor(flags[j : j + batch], device=dev),
        )
        edges.append(pred.cpu().numpy())
        fields = 5 * flow[..., :4].tanh()
        values.append(fields.reshape(len(flow), 32, 32, 2, 2).cpu().numpy())
        pace(dev)
    return np.concatenate(values), np.concatenate(edges)


def component_vectors(book, props, q, box, isolated=False, exclude=None):
    paths, origin = [], []
    for side, key in enumerate(roles(q)):
        top = [] if isolated else props.candidates(key, side, box[side], exclude=exclude)
        paths0, donor, cost = book.role(props.bank, q, side, top, box[side])
        paths.append(paths0)
        origin.append(dict(component=q[side + 1], from_char=donor, cost=cost))
    return paths, origin


def adjust(parts, flow, setting, surface=None, optical=None, cache=None, position=None):
    if cache is not None and setting in cache:
        return cache[setting]
    if setting in REPOSITION:
        before = adjust(parts, flow, "full", surface, optical, cache)
        turn, params = position
        return adjust_position(before, turn, params, REPOSITION[setting])
    if setting in MASS:
        if setting not in ("substance", "dose"):
            parts = adjust(parts, flow, "soft", surface, cache=cache)
        parts = correct(parts, *optical, *MASS[setting])
        if cache is not None:
            cache[setting] = parts
        return parts
    radius, ratio = VARIANTS[setting]
    if ratio:
        parts = [displace(loops, flow[:, :, j], radius, ratio) for j, loops in enumerate(parts)]
    if setting in REFINE:
        parts = [refine(side, surface, REFINE[setting]) for side in parts]
        if cache is not None:
            cache[setting] = parts
    return parts


def evaluate(root, data, style, split, out, model, chosen, all_variants=True, reposition=False):
    label = STYLES[style]
    frames, flags = read_inputs(data, style, split, labels=False)
    boxes = np.load(data.folder / (label + "-" + split) / "meta.npz")["box"]
    rows = data.rows[split]
    file = fonts(root)[FACES["content"][style]]
    font = Contours(file)
    props = Proposals(Cases(data, style))
    src, edges = motion_fields(model, frames, flags)
    variants = ["layout", "soft", "full", chosen]
    if all_variants:
        variants += list(REPOSITION if reposition else MASS)
    rhythm = load_rhythm(root) if set(variants).intersection(REPOSITION) else None
    substance = load_amount(root)
    sets = {k: {} for k in variants}
    info = []
    for i, (c, q, _) in enumerate(rows):
        pair, origins = component_vectors(font, props, q, boxes[i])
        assert c not in q[1:] and all(r["from_char"] != c for r in origins)
        record = dict(
            char=c,
            ids=q,
            box=[turn_box(b, q[0] == "⿱").round(2).tolist() for b in boxes[i]],
            sources=origins,
            original=[svg(z) for z in pair],
        )
        surface = mapping(edges[i])
        goals, scale = dosage(substance, props.bank, q, boxes[i])
        optical_data = (origins, goals, scale, style)
        record["ink_target"] = goals.round(2).tolist()
        cache = {}
        pos = (q[0] == "⿱", fit(rhythm, frames[i], flags[i], boxes[i])) if rhythm else None
        for kind in sets:
            shapes = adjust(pair, src[i], kind, surface, optical_data, cache, pos)
            if kind == chosen:
                record["paths"] = [svg(x) for x in shapes]
            sets[kind][ord(c)] = shapes[0] + shapes[1]
        info.append(record)
    font.close()
    output = out / "fonts"
    output.mkdir(parents=True, exist_ok=True)
    notice = credits([file], output)
    (out / (label + ".json")).write_text(
        json.dumps(info, ensure_ascii=False, separators=(",", ":"))
    )
    # Inspect the real compound for the first time at scoring.
    targets = np.stack([data.get(style, c)[..., 0] for c, _, _ in rows])
    slices = {"all": np.ones(len(rows), bool), "LR": np.array([q[0] == "⿰" for c, q, j in rows])}
    slices["TB"] = ~slices["LR"]
    both = np.array([all(e["from_char"] is not None for e in r["sources"]) for r in info])
    donor = np.load(data.folder / (label + "-" + split) / "meta.npz")["donor"]
    slices.update(
        clean=both, any_fallback=~both, absent=(donor < 0).any(1), known=(donor >= 0).all(1)
    )
    summary = {}
    images = {}
    raw = {}
    with TemporaryDirectory() as tmp:
        for method, shapes in sets.items():
            name = "Ink Lab Compose " + ("Sans" if style == 0 else "Serif")
            path = (output if method == chosen else Path(tmp)) / (name.replace(" ", "") + ".otf")
            path.write_bytes(build_otf(shapes, name, notice))
            test = Face(path)
            pred = np.stack([test.draw(c) for c, _, _ in rows])
            result = compare(pred, targets) | optical(pred, targets)
            images[method] = pred
            if method == chosen:
                from identity import Retrieval

                reader = Retrieval(root)
                result.update(reader.top(pred, "".join(c for c, _, _ in rows)))
            raw.update({method + "_" + k: v for k, v in result.items()})
            summary[method] = {k: summarize(result, v) for k, v in slices.items() if v.any()}
            print(
                label,
                method,
                len(rows),
                round(float(both.mean()), 3),
                *[summary[method]["all"][k] for k in ["iou", "combined", "area_pp"]],
                flush=True,
            )
    np.savez(out / (label + ".npz"), **images, **raw)
    group = np.linspace(0, len(rows) - 1, 9, dtype=int)
    view = np.vstack([np.hstack(v[group]) for v in [*images.values(), targets]])
    Image.fromarray(255 - view).save(out / (label + ".png"))
    return summary


def run(a):
    out = a.out or a.root / ("cubic-" + a.split)
    out.mkdir(exist_ok=True, parents=True)
    bank = Pieces(a.root)
    model = load_assembly(a.root / "assembly", a.device)
    summary = {}
    for j in range(2):
        summary[STYLES[j]] = evaluate(
            a.root, bank, j, a.split, out, model, a.variant, a.split == "val", a.reposition
        )
    (out / "summary.json").write_text(
        json.dumps(dict(split=a.split, variant=a.variant, stats=summary), indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test", "gallery"], default="val")
    p.add_argument("--variant", choices=VARIANTS, default="nudge")
    p.add_argument("--reposition", action="store_true")
    p.add_argument("--device", default="cpu")
    run(p.parse_args())
