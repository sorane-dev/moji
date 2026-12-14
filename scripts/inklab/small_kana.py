"""Small kana are allographs for horizontal and vertical setting.

A low-dimensional plan predicts the covariance, placement and optical
weight of the small form. Position changes and normal offsets are applied
to an editable base. Data extraction requires no program for strokes.
"""

import argparse
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from bearings_data import layout, shapes
from kana_data import PANEL, properties, files, family
from letter import Letters, raster
from print_data import Face
from sources import ROOT, hash_of
from swelling import place

SMALL = "ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ"
BASE = "あいうえおつやゆよわかけアイウエオツヤユヨワカケ"
PAIRS = dict(zip(SMALL, BASE, strict=True))
CHECK = "っゃゅょッャュョ"
PILOT = "ぁぃェォ"
FIT = "".join(c for c in SMALL if c not in CHECK)
assert set(CHECK).isdisjoint(PILOT)


def observations(file, text, index=0):
    font = shapes(file, index)
    face = Face(file, index=index)
    upper = [face.draw(PAIRS[c]) for c in text]
    small = []
    for vertical in (False, True):
        ids, metric = layout(font, text, vertical)
        series = []
        for gid in ids:
            im = face.draw_gid(int(gid))
            series.append(im)
        small.append(series)
    known = np.array([all(im is not None for im in q) for q in zip(upper, *small, strict=True)])
    if not known.any():
        raise ValueError("小書きのかなが見当たりません")
    px = np.stack(
        [
            [a if a is not None else np.zeros((128, 128), np.uint8) for a in line]
            for line in [upper, *small]
        ]
    )
    return known, px


def attributes(text, images):
    base = properties(images)
    x = np.column_stack([np.asarray([ord(c) > 0x30A0 for c in text], float), base])
    return x


def transform(x, small):
    # Width in a font is not the same as the spread of ink. Learn ratios
    # of standard deviations, followed by the position of the scaled mass.
    base = x[:, 1:]
    scale = small[:, 3:5] - base[:, 3:5]
    shift = (small[:, 1:3] - 0.5) - (base[:, 1:3] - 0.5) * np.exp(scale)
    extra = small[:, 0] - base[:, 0] - scale.sum(1)
    return np.column_stack((shift, scale, extra))


def fit(root):
    folder = root / "small-kana"
    folder.mkdir(exist_ok=True, parents=True)
    glyphs = files(root)
    sources = {}
    rows = []
    groups = []
    for key in PANEL["train"]:
        valid, images = observations(glyphs[key], FIT)
        good = "".join(c for c, ok in zip(FIT, valid, strict=True) if ok)
        x = attributes(good, images[0, valid])
        y = np.hstack([transform(x, properties(px[valid])) for px in images[1:]])
        rows.append((x, y))
        groups.extend([family(key)] * len(x))
        sources[key] = dict(available=good, sha=hash_of(glyphs[key]))
    x, y = [np.vstack(a) for a in zip(*rows, strict=True)]
    groups = np.array(groups)
    weights = np.array([1.0 / (groups == g).sum() for g in groups])
    weights /= weights.mean()
    model = solve(x, y, weights, 132.0)
    np.savez(folder / "model.npz", **model)
    report = dict(
        queries=CHECK,
        pilot=PILOT,
        fit=FIT,
        sources=sources,
        n=len(x),
        prior=model["response"].tolist(),
        model=hash_of(folder / "model.npz"),
    )
    print(len(x), "pairs", len(sources), "typefaces", report["prior"], flush=True)
    (folder / "config.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")


def solve(x, y, w, penalty):
    center = np.average(x, axis=0, weights=w)
    sd = np.sqrt(np.average((x - center) ** 2, axis=0, weights=w)).clip(0.002)
    x = ((x - center) / sd).clip(-3.0, 3.0)
    response = np.average(y, axis=0, weights=w)
    a = x.T * w
    coeff = np.linalg.solve(a @ x + penalty * np.eye(len(center)), a @ (y - response))
    return dict(center=center, scale=sd, response=response, coeff=coeff)


@lru_cache(maxsize=2)
def read(root):
    p = root / "small-kana/model.npz"
    with np.load(p) as data:
        return dict(data)


def estimate(model, x):
    return (
        model["response"]
        + ((x - model["center"]) / model["scale"]).clip(-3.0, 3.0) @ model["coeff"]
    )


def views(model, file, index=0, refs=PILOT):
    if not refs:
        return None
    valid, images = observations(file, refs, index)
    if not valid.all():
        return None
    x = attributes(refs, images[0])
    t = np.hstack([transform(x, properties(p)) for p in images[1:]])
    return x, t - estimate(model, x)


def proposals(model, x, examples=None):
    initial = estimate(model, x)
    cfg = {}
    cfg["average"] = np.tile(model["response"], (len(x), 1))
    cfg["generic"] = initial
    calibrated = initial.copy()
    if examples:
        u, d = examples
        style = x[:, :1] == u[None, :, 0]
        w = np.where(style, 1.0, 0.4)
        calibrated += w @ d / (w.sum(1, keepdims=True) + 0.64)
    cfg["calibrated"] = calibrated
    cfg["pressure"] = calibrated
    cfg["fixed"] = np.tile(
        np.array(
            [
                0.0,
                0.128,
                np.log(0.70),
                np.log(0.70),
                0.0,
                0.128,
                0.0,
                np.log(0.70),
                np.log(0.70),
                0.0,
            ]
        ),
        (len(x), 1),
    )
    return {k: v.reshape(-1, 2, 5) for k, v in cfg.items()}


def apply(shape, vector, mass, pressure=False):
    factor = np.exp(vector[2:4]).clip(0.48, 0.94)
    offset = vector[:2].clip(-0.22, 0.22) * 128
    warped = [(ops, ((p - 64) * factor + 64 + offset).astype("float32")) for ops, p in shape]
    if pressure:
        expected = mass * np.prod(factor) * np.exp(np.clip(vector[4], -0.25, 0.46))
        warped = place(warped, expected, factor, 0, 0.96)
    return warped


def compose(root, letters, base, samples=None, method="pressure"):
    images = raster(base)
    x = attributes(letters, images)
    targets = proposals(read(root), x, samples)[method]
    out = []
    for p, t, y in zip(base, targets, images, strict=True):
        out.append([apply(p, result, y.sum() / 255.0, method == "pressure") for result in t])
    return out, targets


def audit(root, split):
    from metrics import compare
    from setting import print_line
    from cubic import build_otf
    from fontout import credits
    from PIL import Image

    folder = root / ("small-" + split)
    folder.mkdir(exist_ok=True)
    model = read(root)
    fileset = files(root)
    results = {}
    for number, name in enumerate(PANEL[split]):
        file = fileset[name]
        probes = views(model, file)
        with Letters(file) as src:
            body = [src.read(PAIRS[c]) for c in CHECK]
        estimates = {}
        original = raster(body)
        features = attributes(CHECK, original)
        samples = proposals(model, features, probes)
        author = credits([file], folder)
        for key, t in samples.items():
            forms = {}
            alternate = {}
            for i, (c, pairs) in enumerate(zip(CHECK, t, strict=True)):
                u = ord(c)
                alternate[u] = 0x110000 + i
                for j, label in enumerate((u, alternate[u])):
                    forms[label] = apply(
                        body[i], pairs[j], original[i].sum() / 255.0, key == "pressure"
                    )
            blob = build_otf(forms, "Ink Lab Small " + str(number + 1), author, vertical=alternate)
            font = folder / f"InkLabSmall-{number:02}-{key}.otf"
            font.write_bytes(blob)
            ink = []
            for turn in (False, True):
                proof, run = print_line(font, CHECK, 128, turn, False, pad=0.0)
                assert not run["overlaps"] and len(set(a["gid"] for a in run["glyphs"])) == len(
                    CHECK
                )
                row = np.split(proof, len(CHECK), axis=0 if turn else 1)
                ink.append(np.stack(row))
            estimates[key] = np.stack(ink)
        valid, truth = observations(file, CHECK)
        record = {}
        for k, ink in estimates.items():
            record[k] = {}
            for q, axis in enumerate(("h", "v")):
                x = ink[q, valid]
                y = truth[1 + q, valid]
                item = compare(x, y)
                gap = properties(x) - properties(y)
                record[k][axis] = dict(
                    iou=float(item["iou"].mean()),
                    black=float(item["area_pp"].mean()),
                    center=float(np.linalg.norm(gap[:, 1:3], axis=1).mean() * 1000.0),
                    n=len(x),
                )
        results[name] = record
        combined = dict(real=truth[1:], **estimates)
        np.savez_compressed(folder / (name + ".npz"), **combined)
        for q, axis in enumerate(("h", "v")):
            page = np.vstack([np.hstack(x[q]) for x in combined.values()])
            Image.fromarray(255 - page).save(folder / (name + "-" + axis + ".png"))
    groups = sorted(set(family(n) for n in results))
    report = {}
    for k in samples:
        report[k] = {}
        for axis in ("h", "v"):

            def average(f, m):
                return float(
                    np.mean([row[k][axis][m] for n, row in results.items() if family(n) == f])
                )

            report[k][axis] = {
                m: round(float(np.mean([average(f, m) for f in groups])), 6)
                for m in ["iou", "black", "center"]
            }
        print(k, report[k], flush=True)
    summary = dict(queries=CHECK, examples=PILOT, groups=groups, faces=results, macro=report)
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--fit", action="store_true")
    p.add_argument("--split", nargs="+", choices=["test", "extra", "val"], default=[])
    a = p.parse_args()
    if a.fit:
        fit(a.root)
    for name in a.split:
        audit(a.root, name)
