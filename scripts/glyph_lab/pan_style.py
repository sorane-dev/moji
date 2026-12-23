"""Evaluate Mincho to Gothic transfer against paired held-out MJ identities.

Scores here are proxies. There is no paired true GJ Gothic. Never feed the
MJ test inputs or labels back into the GJ study or train on these cases.
"""

import argparse
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np
from detail_eval import as128, calibrate, from_masks
from natural import raster
from pan_bench import held
from pan_plan import read, sources, store
from pan_targets import noto
from PIL import Image, ImageDraw
from quality import aggregate, metrics


def specs(root):
    d = root.parent / "lab2"
    result = {}
    for name, key in (
        ("kage", "style"),
        ("noto", "noto/style"),
        ("biz", "biz/style"),
        ("ipa", "ipa/style"),
    ):
        meta = read(d / key / "selection.json")
        result[name] = meta["methods"][meta["winner"]]["spec"]
        if name == "noto":
            result["quad"] = meta["methods"]["noto-quad-008-precise"]["spec"]
    return result


def infer(spec, ink):
    side = spec["side"]
    native = ink if side == 256 else as128(ink)
    raw = from_masks(spec, native)
    return calibrate(raw, spec["tuning"])


def views(root, part):
    codes = {row["codepoint"] for row in held(root, part)}
    mj = read(root / "pan/plan-MJ.json")["rows"]
    selected = read(root / "pan/gothic-targets.json")["MJ"]
    pairs = []
    for row in selected:
        source = mj[row["gid"]]
        candidates = [q[0] for q in source["codes"] if len(q) == 1 and q[0] in codes]
        if source["audit"] and len(candidates) == 1:
            pairs.append(
                dict(cp=candidates[0], original=source["ref"], release=row["gid"], target=row["ref"])
            )
    if len({q["cp"] for q in pairs}) != len(pairs) or not pairs:
        raise ValueError("ambiguous or empty pairs")
    fonts = dict(original=sources(root)["mj"], release=sources(root)["Gothic"], target=noto(root))
    output = {}
    for label, path in fonts.items():
        face = ft.Face(str(path), index=0)
        output[label] = np.stack([raster(face, e[label], 256) for e in pairs])
    return pairs, output


def estimate(pred, truth, source):
    src = as128(source)
    actual = as128(pred)
    target = as128(truth)
    results = [metrics(a, b) for a, b in zip(target, actual, strict=True)]
    origin = [metrics(a, b) for a, b in zip(src, actual, strict=True)]
    data = aggregate(results)
    data.update(
        lost_original=sum(x["lost"] for x in origin),
        original_iou=np.mean([x["iou"] for x in origin]).item(),
        ink=float(actual.sum() / target.sum()),
    )
    return data


def sheet(file, columns, count):
    side = 124
    page = Image.new("L", (side * len(columns), side * count + 24), 255)
    draw = ImageDraw.Draw(page)
    for i, (name, stack) in enumerate(columns.items()):
        draw.text((i * side + 8, 5), name, fill=20)
        for n, row in enumerate(stack[:count]):
            cell = Image.fromarray(255 - row).resize((side - 4, side - 4), Image.Resampling.LANCZOS)
            page.paste(cell, (i * side + 2, 24 + n * side + 2))
    page.save(file)


def run(root, part, models):
    cv2.setNumThreads(1)
    start = monotonic()
    folder = root / f"pan/style/{part}"
    folder.mkdir(exist_ok=True, parents=True)
    cases, data = views(root, part)
    library = specs(root)
    source = data["original"]
    report = {}
    print("cases", part, len(cases), flush=True)
    for key in ("release", "original", *models):
        if key not in data:
            spec = library[key]
            result = []
            for i in range(0, len(source), 128):
                result.append(infer(spec, source[i : i + 128]))
            data[key] = np.vstack(result)
        m = estimate(data[key], data["target"], source)
        report[key] = m
        print(
            key,
            {
                k: round(x, 5)
                for k, x in m.items()
                if k in ("iou", "lost", "ink", "changed", "lost_original", "original_iou")
            },
            round(monotonic() - start, 1),
            flush=True,
        )
        store(
            folder / "summary.json",
            dict(part=part, results=report, cases=cases, models={k: library[k] for k in models}),
        )
    np.savez(folder / "tiles.npz", **data)
    sheet(folder / "preview.png", data, 8)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "test", "reserve"])
    p.add_argument("--models", nargs="+", default=["noto", "quad", "kage", "biz", "ipa"])
    run(**vars(p.parse_args()))
