"""Compare the same compounds using local pressure learned from split-safe data."""

import argparse
import json
from pathlib import Path
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import torch
from PIL import Image

from assembly import read_inputs, load_assembly
from cubic import Contours, build_otf, svg
from fontout import credits
from metrics import compare, summarize, optical, interval
from pieces_data import Pieces, STYLES
from pieces_layout import Cases
from pieces_render import Proposals
from print_data import Face
from polish import mapping
from rhythm import fit, load_rhythm
from score_cubic import component_vectors, motion_fields
from side_candidates import design, METHODS
from sources import ROOT, FACES, fonts, hash_of
from substance import load_amount, dosage


def evaluate(args):
    root, style, split, methods = args
    torch.set_num_threads(1)
    t0 = time.monotonic()
    out = root / ("side-" + split)
    name = STYLES[style]
    d = out / "fonts" / name
    d.mkdir(exist_ok=True, parents=True)
    data = Pieces(root)
    props = Proposals(Cases(data, style))
    rows = data.rows[split]
    plane, flags = read_inputs(data, style, split, labels=False)
    boxes = np.load(data.folder / (name + "-" + split) / "meta.npz")["box"]
    f = fonts(root)[FACES["content"][style]]
    book = Contours(f)
    src, edges = motion_fields(load_assembly(root / "assembly"), plane, flags)
    model = load_rhythm(root)
    substance = load_amount(root)
    store = {k: {} for k in methods}
    info = []
    for i, (c, q, _) in enumerate(rows):
        pair, origins = component_vectors(book, props, q, boxes[i])
        assert c not in q[1:] and not any(z["from_char"] == c for z in origins)
        pos = (q[0] == "⿱", fit(model, plane[i], flags[i], boxes[i]))
        targets, scale = dosage(substance, props.bank, q, boxes[i])
        designs = design(
            root,
            pair,
            src[i],
            mapping(edges[i]),
            (origins, targets, scale, style),
            pos,
            props,
            q,
            boxes[i],
        )
        record = dict(c=c, q=q, origins=origins, parts={})
        for key in methods:
            form = designs[key]
            store[key][ord(c)] = sum(form, [])
            record["parts"][key] = [svg(s) for s in form]
        info.append(record)
        if i % 90 == 0:
            print(name, i, round(time.monotonic() - t0, 2), flush=True)
    book.close()
    notice = credits([f], d)
    files = {}
    for k, v in store.items():
        files[k] = d / ("InkLabSide-" + k + ".otf")
        files[k].write_bytes(
            build_otf(v, "Ink Lab " + name.title() + " Side " + k.replace("_", " ").title(), notice)
        )
    (out / (name + ".json")).write_text(json.dumps(info, separators=(",", ":"), ensure_ascii=False))
    # Read targets after compilation and freeze all masks before computing scores.
    real = np.stack([data.get(style, c)[..., 0] for c, q, _ in rows])
    full = np.array([all(p["from_char"] is not None for p in row["origins"]) for row in info])
    audit = {"real": real, "chars": [c for c, q, j in rows], "full_donors": full}
    by = {}
    for m, path in files.items():
        printer = Face(path)
        ink = np.stack([printer.draw(c) for c, q, _ in rows])
        result = compare(ink, real) | optical(ink, real)
        audit[m] = ink
        audit.update({m + "_" + k: v for k, v in result.items()})
        by[m] = dict(
            full=summarize(result),
            fallback=summarize(result, ~full),
            donor=summarize(result, full),
            sha=hash_of(path),
        )
        print(
            name,
            m,
            *(
                f"{k}={round(value, 5)}"
                for k, value in by[m]["full"].items()
                if k in ("iou", "combined", "area_pp", "white_pp")
            ),
            flush=True,
        )
    Image.fromarray(
        255
        - np.vstack(
            [
                np.hstack([audit[x][i] for x in [*methods, "real"]])
                for i in np.arange(0, len(rows), max(1, len(rows) // 12))
            ]
        )
    ).save(out / (name + ".png"))
    np.savez(out / (name + ".npz"), **audit)
    return by


def run(root, split, methods):
    out = root / ("side-" + split)
    with ProcessPoolExecutor(max_workers=2) as ex:
        record = dict(zip(STYLES, ex.map(evaluate, [(root, i, split, methods) for i in range(2)])))
    files = [np.load(out / (name + ".npz")) for name in STYLES]
    stats = {}
    for method in methods:
        rows = {}
        for k in ("iou", "combined", "area_pp", "white_pp", "center"):
            v, w = [
                np.mean([z[m + "_" + k].astype(float) for z in files], axis=0)
                for m in [method, "nudge"]
            ]
            rows[k] = dict(mean=v.mean(), delta=(v - w).mean(), ci=interval(v - w))
        stats[method] = rows
        print("both", method, *[round(r["mean"], 5) for r in rows.values()], flush=True)
    record["deltas_nudge"] = stats
    (out / "summary.json").write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--split", choices=["val", "test", "gallery"], default="val")
    ap.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    args = ap.parse_args()
    assert "nudge" in args.methods
    run(**vars(args))
