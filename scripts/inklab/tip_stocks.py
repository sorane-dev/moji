"""Directional stock before a new end is cut. Proof-stage baselines.

Measure weight from the probes only. Make a family of thicker KAGE
drafts. Grow every layer together, or stop a stroke before the space
between it and a neighbour collapses. Do not use the test letter's
reference as input to either process.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import shapely

from elastic_curves import Contours
from sources import CHARS, HERE, ROOT, fonts
from tip_atlas import one
from tip_body import CHECK, Substrate, kage_material, parts
from tip_engine import unpack
from tip_kage import build_runner


SOURCE = Path("work/inklab-v6")
DUMP = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")


def baseline(sans, source=SOURCE):
    return json.loads(
        (source / "presets" / ("gothic-v4.json" if sans else "mincho-v6.json")).read_text()
    )["params"]


def stage(p, sans, dv, dh):
    # Changes to half-width in 200 unit space.
    w = dict(p)
    v = max(0.48, 1.0 + dv / p["vert_half_w"])
    h = max(0.48, 1.0 + dh / p["horiz_half_w"])
    w["horiz_half_w"] *= h
    w["vert_half_w"] *= v
    w["curve_half_w"] *= v
    if not sans:
        for key in ("dot_start_w", "dot_end_w", "right_sweep_start_w", "right_sweep_max_w"):
            w[key] *= v
    return dict(sans=sans, params=w)


def render(root, recipes, text, source=SOURCE, dump=DUMP, build=False, changes=None):
    dest = root / "nibs/stocks"
    dest.mkdir(exist_ok=True)
    exe = dest / "bin/release/kage_ends"
    if build or not exe.exists():
        exe = build_runner(dest, source, HERE / "tip_stocks.rs")
    with TemporaryDirectory(dir=dest) as tmp:
        config = Path(tmp) / "bank.json"
        config.write_text(json.dumps(dict(styles=recipes, text=text, changes=changes)))
        with subprocess.Popen([str(exe), str(dump), str(config)], stdout=subprocess.PIPE) as proc:
            for line in proc.stdout:
                yield json.loads(line)
            if proc.wait():
                raise ValueError("per-layer rendering failed")


def shape(svg):
    if not svg:
        return shapely.Polygon()
    items = [shapely.Polygon(r.points).buffer(0) for r in unpack(svg)]
    return shapely.union_all(items)


def per_layer(paths):
    # Provisional conservative greedy constraint. Preserve pairwise
    # contacts and retain at least 1/3 of every narrow slit.
    strokes = [shape(svg) for svg in paths[0]]
    original = list(strokes)
    pos = np.zeros(len(strokes), np.int32)
    for j, row in enumerate(paths[1:], 1):
        for i, svg in enumerate(row):
            if pos[i] + 1 != j or not svg:
                continue
            new = shape(svg)
            if new.is_empty:
                continue
            if all(
                (
                    new.intersects(s)
                    if strokes[i].intersects(s)
                    else new.distance(s) >= min(14, original[i].distance(original[k]) / 3)
                )
                for k, s in enumerate(strokes)
                if i != k and not s.is_empty
            ):
                pos[i] += 1
                strokes[i] = new
    return pos


def choice(meta, paths, sans, steps):
    slot = 4 + int(sans)
    layer = []
    for i, (j, row) in enumerate(zip(steps, meta, strict=True)):
        cut = list(row)
        assert row[slot] == paths[0][i]
        cut[slot] = paths[j][i]
        layer.append(cut)
    return one(layer, sans)[0]


def evaluate(o):
    sans = "Gothic" in o.target
    text = "".join(dict.fromkeys(o.text))
    sample = kage_material(o.root, set(text + "".join(CHARS["probes"])))
    study = Substrate(o.root, "kage", o.target, sans, sample)
    step = study.rule.condition[:2].astype(float) * (200 / 128)
    study.close()
    print(o.target, step, flush=True)
    p = baseline(sans, o.source)
    recipes = [stage(p, sans, *(step * j / 6)) for j in range(7)]
    target = Contours(fonts(o.root)[o.target])
    result = {}
    for c, forms in render(o.root, recipes, text, o.source, o.dump, o.build):
        if ord(c) not in target.map:
            continue
        pos = per_layer(forms)
        modes = {str(k): [k] * len(pos) for k in [0, 2, 4, 6]}
        modes["local"] = pos
        modes["partial"] = np.minimum(4, pos)
        row = {"reference": parts(target.get(c))}
        print(c, "".join(map(str, pos)), np.round(pos.mean(), 2), flush=True)
        for label, a in modes.items():
            row["stock-" + label] = choice(sample[c], forms, sans, a)
        result[c] = row
    target.close()
    file = o.root / "nibs/stocks" / (o.target + ".json")
    file.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--source", type=Path, default=SOURCE)
    p.add_argument("--build", action="store_true")
    p.add_argument("--target", default="BIZUDMincho-Bold")
    p.add_argument("--text", default=CHECK)
    evaluate(p.parse_args())
