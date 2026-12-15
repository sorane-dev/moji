"""Turn stroke-wise decisions into real layered curves before inferring ends."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re
import numpy as np
import torch

from sources import ROOT, fonts
from elastic_curves import Contours
from tip_body import CHECK, parts, kage_material
from tip_press_cache import V, H
from tip_press_data import probe, describe
from tip_press_model import restore
from tip_stocks import SOURCE, DUMP, baseline, render, one

XY = re.compile(r"(-?[.0-9]+),(-?[.0-9]+)")


def warp(path, dx, dy, sx, sy, center):
    if dx == dy == sx == sy == 0:
        return path
    u = (dx - sx * center[0]) * 200
    v = (dy - sy * center[1]) * 200

    def move(pair):
        x = float(pair.group(1)) * (1 + sx) + u
        y = float(pair.group(2)) * (1 + sy) + v
        return f"{x:.5f},{y:.5f}"

    return XY.sub(move, path)


def move_layer(meta, stock, sans, a, center):
    material = []
    for row, svg, d, c in zip(meta, stock, a, center, strict=True):
        cut = list(row)
        cut[4 + int(sans)] = warp(svg, *d[2:], c)
        material.append(cut)
    return material


def as_widths(a, p):
    scale = [V / p["vert_half_w"], H / p["horiz_half_w"]]
    return (a[..., :2] * scale + 1).clip(0.48).tolist()


def predict(model, rows, condition):
    x, e, centers = describe(rows)
    args = [torch.as_tensor(item[None], dtype=torch.float32) for item in (x, e, condition)]
    with torch.no_grad():
        result = model(*args, torch.ones((1, len(rows)), dtype=torch.bool))[0].numpy()
    return centers, result.astype(float)


def modes(card, out):
    raw = np.zeros_like(out)
    fixed = raw.copy()
    fixed[:, :2] = card[:2]
    local = raw.copy()
    local[:, :2] = out[:, :2]
    return dict(
        base=raw,
        fixed=fixed,
        weight=local,
        shift=out,
        soft=out * 0.76,
        half=out * 0.5,
    )


def balanced(meta, svg, options, center, sans):
    from tip_press_air import draw

    slot = 4 + int(sans)
    experiments = {}
    for (tag, shift), paths in zip(options.items(), svg, strict=True):
        material = move_layer(meta, paths, sans, shift, center)
        experiments[tag] = [r[slot] for r in material]
    stages = [v for k, v in experiments.items() if k != "fixed"]
    outputs = {"base": stages[0], "fixed": experiments["fixed"], "shift": stages[-1]}
    reports = {}
    for name, move, guard in [("preserve", 0, True), ("project", 24, False), ("guard", 24, True)]:
        outputs[name], reports[name] = draw(stages, move=move, guard=guard)
    data = {}
    for label, paths in outputs.items():
        rows = [list(r) for r in meta]
        for r, s in zip(rows, paths, strict=True):
            r[slot] = s
        data["stock-" + label] = one(rows, sans)[0]
    return data, reports


def check(o):
    torch.set_num_threads(1)
    p = o.root / "nibs/press"
    model = restore(p / o.model)
    sans = "Gothic" in o.target or "Sans" in o.target
    params = baseline(sans, o.source)
    card = probe(o.root, o.target, sans)
    print(card.round(3))
    text = "".join(dict.fromkeys(o.text))
    sample = kage_material(o.root, set(text))
    centers, options, widths, logs = {}, {}, {}, {}
    for c in text:
        centers[c], a = predict(model, sample[c], card)
        options[c] = modes(card, a)
        if o.levels:
            options[c] = {
                "fixed": options[c]["fixed"],
                **{str(j): a * (j / o.levels) for j in range(o.levels + 1)},
            }
        widths[c] = [as_widths(d, params) for d in options[c].values()]
    recipes = [dict(sans=sans, params=params)] * len(widths[text[0]])
    result = {}
    for c, forms in render(o.root, recipes, text, o.source, o.dump, o.build, widths):
        assert forms[int(bool(o.levels))] == [r[4 + int(sans)] for r in sample[c]]
        if o.levels:
            result[c], logs[c] = balanced(sample[c], forms, options[c], centers[c], sans)
            print(
                c,
                *(
                    (k, r["transitions"], round(np.mean(r["retention"]), 2))
                    for k, r in logs[c].items()
                ),
                flush=True,
            )
            continue
        row = {}
        for (tag, d), svg in zip(options[c].items(), forms, strict=True):
            layer = move_layer(sample[c], svg, sans, d, centers[c])
            row["stock-" + tag] = one(layer, sans)[0]
        result[c] = row
        a = options[c]["shift"]
        print(c, np.round(a.mean(0), 3), np.round(a.std(0), 3), flush=True)
    # Add the specimen only after every proposal has been drawn.
    target = Contours(fonts(o.root)[o.target])
    for c in text:
        if ord(c) in target.map:
            result[c]["reference"] = parts(target.get(c))
    target.close()
    folder = p / o.dest
    folder.mkdir(exist_ok=True)
    if logs:
        (folder / (o.target + "-stats.json")).write_text(json.dumps(logs, ensure_ascii=False))
    (folder / (o.target + ".json")).write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--source", type=Path, default=SOURCE)
    p.add_argument("--model", default="attention")
    p.add_argument("--dest", default="practice")
    p.add_argument("--build", action="store_true")
    p.add_argument("--levels", type=int, default=0)
    p.add_argument("--target", default="BIZUDMincho-Bold")
    p.add_argument("--text", default=CHECK)
    check(p.parse_args())
