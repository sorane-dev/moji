"""Measure a frozen vocabulary of contour responses on held validation faces."""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import numpy as np

from compose_proof import inputs, deliver, BIZ
from compose_strokes import select, examples, plate
from cut_geometry import prepare
from family_draw import References, METHODS, SUBSET
from fontout import credits
from metrics import compare, summarize
from print_data import REF, indices, coverage, matrix
from sources import ROOT, FACES, hash_of, fonts
from structure import spatial


def rank(table):
    rows = {}
    for name in next(iter(table.values())):
        v = {
            k: np.mean([f[name][k] for f in table.values()]).item()
            for k in ("iou", "area_pp", "gap_error", "center", "vertical", "horizontal")
        }
        v["score"] = v["iou"] - 0.007 * v["area_pp"] - 0.12 * v["gap_error"]
        rows[name] = v
    return dict(sorted(rows.items(), key=lambda p: -p[1]["score"]))


def render(root, model, path, split, methods, faces, recipe, limit=0, optical=None):
    t = monotonic()
    info, data = inputs(root, split, recipe)
    assert set(methods) <= set(METHODS)
    if split == "test" and limit:
        raise ValueError("test cannot be subsampled")
    info.update(
        refs=REF,
        subset=SUBSET,
        fonts={},
        model=hash_of(model / "model.safetensors"),
        optics=hash_of((optical or model) / "optics.npz"),
    )
    links = fonts(root)
    src = [links[k] for k in FACES["content"]]
    refs = [examples(q) for q in src]
    books = [References(model, k, REF, plate(q), refs[k]) for k, q in enumerate(src)]
    if hash_of(model / "model.safetensors") != info["model"]:
        raise ValueError("weights changed during setup")
    drawings = [dict(), dict()]
    partial = {}
    path.mkdir(exist_ok=True, parents=True)
    for name in faces:
        target = examples(links[name])
        k = select(refs, target)
        maker = books[k].read(target, optical)
        group = path / name
        credit = credits([*src, links[name]], group)
        chars = info["chars"]
        jobs = np.arange(len(chars))
        if limit:
            valid = np.flatnonzero(coverage(root, [name])[0, indices(chars)])
            jobs = valid[np.linspace(0, len(valid) - 1, min(len(valid), limit), dtype=int)]
        result = {m: [] for m in methods}
        for i in jobs:
            paths = data[k][i]["paths"][0]
            if i not in drawings[k]:
                it = prepare(paths)
                drawings[k][i] = it, maker.net.modes(it)
            record = maker.draw(paths, methods, *drawings[k][i])
            for m in methods:
                result[m].append(record.pixels(record.master(m)) if limit else record.shapes(m))
        info["fonts"][name] = dict(
            anchor=k, supports={a: v.coefficients.tolist() for a, v in maker.cuts.items()}
        )
        if not limit:
            info["fonts"][name]["cff"] = {
                m: deliver(group, m, chars, result[m], credit) for m in methods
            }
        else:
            partial[name] = (jobs, result)
        print(name, len(jobs), round(monotonic() - t, 2), flush=True)

    if limit:
        table = {}
        for name, (jobs, result) in partial.items():
            goal = matrix(root, name)[indices(chars)[jobs], ..., 0]
            table[name] = {}
            for key, images in result.items():
                visible = np.stack(images)
                v = compare(visible, goal, stem=True)
                v["gap_error"] = np.array(
                    [
                        spatial(a >= 128, b >= 128)["gap_error"]
                        for a, b in zip(visible, goal, strict=True)
                    ]
                )
                table[name][key] = summarize(v)
            info["fonts"][name]["positions"] = jobs.tolist()
        ranked = rank(table)
        info.update(table=table, rank=ranked)
        for m, v in ranked.items():
            print(
                m, *[round(v[k], 4) for k in ("score", "iou", "area_pp", "gap_error")], flush=True
            )
    (path / ("selection.json" if limit else "generated.json")).write_text(
        json.dumps(info, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--optical", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--recipe", choices=["soft", "both", "named"], default="soft")
    p.add_argument("--methods", nargs="+", choices=METHODS, default=METHODS)
    p.add_argument("--faces", nargs="+")
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()
    render(
        a.root,
        a.model or a.root / "family",
        a.out or a.root / ("family-" + a.split),
        a.split,
        a.methods,
        a.faces or (BIZ if a.split == "test" else FACES["val"]),
        a.recipe,
        a.limit,
        a.optical,
    )
