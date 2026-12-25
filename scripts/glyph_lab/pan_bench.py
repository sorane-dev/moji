"""Measure a compiled axis from a single raster on held-out radicals.

Regular evaluates the tracer. Light, Medium, SemiBold and Bold evaluate
motion. No reference motion or validation images are passed into inference.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from motion_cases import load_face
from motion_font import build
from motion_geometry import ContourSet
from outline import set_origin
from pan_axis import solve
from pan_plan import digest, read, store
from pan_predict import infer
from pan_repair import adjust
from pan_shapes import chunk_read, chunk_write, make, unpack
from pan_teacher import faces, variable
from prepare import render
from quality import SIZES, compare
from study import score

WEIGHTS = (300, 400, 500, 600, 700)


def held(root, part):
    d = root.parent / "lab2/noto"
    train = read(d / "train/manifest.json")["rows"]
    other = read(d / ("interpolation/selection.json" if part == "reserve" else f"{part}/manifest.json"))[
        "rows"
    ]
    if part == "reserve":
        # Reserve shares test radicals, never training radicals or code points.
        used = read(d / "validation/manifest.json")["rows"] + read(d / "test/manifest.json")["rows"]
        if {q["codepoint"] for q in used} & {q["codepoint"] for q in other}:
            raise ValueError("non-independent reserve")
    for key in ("codepoint", "radical"):
        if {q[key] for q in train} & {q[key] for q in other}:
            raise ValueError("training overlap")
    return other


def data(root, style, part, folder, rows, source):
    full = variable(root, style)
    face = faces(full, style)[400]
    if source:
        face = ft.Face(str(source))
    ids = [r["codepoint"] for r in rows]
    record = dict(teacher=digest(source or full), part=part, order=ids, style=style)
    path = folder / "trace.json.gz"
    if path.exists():
        doc = chunk_read(path)
        if doc["config"] != record:
            raise ValueError("wrong input to benchmark")
        return doc["rows"]
    inputs = [dict(gid=i, source="regular", ref=face.get_char_index(cp)) for i, cp in enumerate(ids, 1)]
    if not all(q["ref"] for q in inputs):
        raise ValueError("missing case")
    glyphs = make(inputs, {"regular": face}, style, "MJ")
    if any(e["kind"] != "bitmap" for e in glyphs):
        raise ValueError("a glyph failed")
    chunk_write(path, record, glyphs)
    return glyphs


def learn_axis(glyphs, checkpoints, scale, run):
    def batches():
        for i in range(0, len(glyphs), 192):
            segment = glyphs[i : i + 192]
            scores = [infer(segment, file) for file in checkpoints]
            for g in segment:
                y = np.mean([s[g["gid"]] for s in scores], axis=0) * scale[None, :, None]
                yield g, y

    for g, y in batches():
        delta, meta = solve(g, y)
        if delta is None:
            delta, meta = adjust(g, y)
        if delta is None:
            raise ValueError(f"unresolved {g['gid']}")
        run.append(meta)
        yield ContourSet.read(unpack(g["loops"])), delta


def evaluate(file, fs, rows, folder):
    ids = [q["id"] for q in rows]
    count = len(ids)
    font, idx = load_face(file, range(count))
    results = {}
    for w in WEIGHTS:
        font.set_var_design_coords([w])
        ref = fs[w]
        over = {s: [] for s in SIZES}
        target = {}
        output = {}
        ink = {}
        for n in SIZES:
            set_origin(font, n)
            set_origin(ref, n)
            target[n] = np.stack([render(ref, ref.get_char_index(q["codepoint"]), n, []) for q in rows])
            output[n] = np.stack([render(font, j, n, over[n]) for j in idx])
            ink[n] = float(output[n].sum() / target[n].sum())
        data = compare(target, output, over, ids)
        store(folder / f"{w}.json", data)
        results[str(w)] = {**data["sizes"]["128"], "score": score(data), "ink": ink[128]}
        print(
            w,
            {
                k: round(x, 6)
                for k, x in results[str(w)].items()
                if k in ("iou", "lost", "changed", "score", "ink")
            },
            flush=True,
        )
    return results


def run(root, style, part, label, checkpoints, scale, source):
    start = monotonic()
    folder = root / "pan/bench" / style / part
    if source:
        folder = folder / source.stem
    out = folder / label
    out.mkdir(exist_ok=True, parents=True)
    file = out / "preview.otf"
    rows = held(root, part)
    glyphs = data(root, style, part, folder, rows, source)
    print("traced", style, len(rows), part, round(monotonic() - start, 1), flush=True)
    info = []
    build(file, learn_axis(glyphs, checkpoints, np.array(scale), info))
    print(
        "solved", label, dict(Counter(x["method"] for x in info)), round(monotonic() - start, 1), flush=True
    )
    result = evaluate(file, faces(variable(root, style), style), rows, out)
    mean = {
        key: float(np.mean([r[key] for w, r in result.items() if w != "400"])) for key in ("score", "iou")
    }
    store(
        out / "summary.json",
        dict(
            results=result,
            motion=mean,
            teacher=digest(variable(root, style)),
            settings=scale,
            model=[digest(w) for w in checkpoints],
            curve=digest(folder / "trace.json.gz"),
            output=digest(file),
            solved=info,
        ),
    )
    print("complete", style, part, label, mean, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=("Mincho", "Gothic"))
    p.add_argument("part", choices=("validation", "test", "reserve"))
    p.add_argument("label")
    p.add_argument("checkpoints", nargs="+", type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument("--scale", type=float, nargs=3, default=[1.0, 1.0, 1.0])
    run(**vars(p.parse_args()))
