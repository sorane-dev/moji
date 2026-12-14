"""Post-hoc typographic calibration without a query-glyph loss at inference."""

import argparse
import json
from pathlib import Path
import time
import numpy as np
from PIL import Image

from cubic import Contours, build_otf
from fontout import credits
from legacy import FONTS
from lineal import diagnostics, move
from metrics import compare, optical, summarize, interval
from print_data import Face, CHARS
from print_draft import PressProof, chart
from sources import ROOT, FACES, fonts, hash_of
from style_rank import GALLERY, Reader, features, unit, prototypes
from blocks import load_weights
from score_style import select, outcomes


def trial(root, folder, name, net, proto):
    # Only supervised style probes enter this stage.
    refs = chart(root, name)
    code = json.loads((root / "press-test" / (name + ".json")).read_text())["params"]["refined"]
    with PressProof(root, refs, code=code) as proofer:
        stats = proofer.calibrate_stress()[0]
    item = json.loads((root / "fused-test/summary.json").read_text())
    info = item["faces"][name]
    chars = item["chars"]
    assert set(chars) <= set(CHARS["test"])
    path = root / info["font"]["path"]
    assert hash_of(path) == info["font"]["sha256"]
    original = Contours(path)
    curves = {ord(c): move(original.read(c), stats["offset"]) for c in chars}
    original.close()
    dest = folder / "fonts" / name
    notice = credits([fonts(root)[f] for f in [*FACES["content"], name]], dest)
    output = dest / "InkLabLineal.otf"
    title = "Ink Lab Lineal " + str(FONTS.index(name) + 1)
    output.write_bytes(build_otf(curves, title, notice))
    face = Face(output)
    alpha = np.stack([face.draw(c) for c in chars])
    # The independent style network, original print and predecessor are
    # opened only for measurement. Never feed those responses to 'move'.
    with np.load(root / "fused-test" / (name + ".npz")) as z:
        study = {
            k: z[k] for k in ("parts", "uniform", "ink", "legacy", "fused", "intact", "target")
        }
    study["stress"] = alpha
    result = {}
    points = {"stress": alpha}
    scope = GALLERY.index(name)
    for method, v in study.items():
        target = study["target"]
        row = compare(v, target, stem=True) | optical(v, target) | diagnostics(v, target)
        code = features(net, v)
        k = len(chars) // 8
        rank = outcomes(code @ proto.T, scope)
        rank8 = outcomes(unit(code[: k * 8].reshape(k, 8, -1).mean(1)) @ proto.T, scope)
        row.update(style=rank["first"], similarity=rank["similarity"], margin=rank["margin"])
        score = summarize(row)
        score.update(line=float(rank8["first"].mean()))
        result[method] = score
        for key, t in row.items():
            points[method + "_" + key] = t
    sub = np.linspace(0, len(chars) - 1, 9, dtype=int)
    look = np.vstack([np.hstack(study[t][sub]) for t in ["target", "uniform", "fused", "stress"]])
    Image.fromarray(255 - look).save(folder / (name + ".png"))
    np.savez_compressed(folder / (name + ".npz"), **points)
    return dict(
        results=result,
        calibration=stats,
        file=str(output.relative_to(root)),
        sha256=hash_of(output),
    )


def report(rows, folder):
    methods = rows[FONTS[0]]["results"]
    means = {
        k: {m: float(np.mean([r["results"][k][m] for r in rows.values()])) for m in score}
        for k, score in methods.items()
    }
    effect = {}
    for k in ["uniform", "legacy", "fused", "intact"]:
        gap = {}
        for metric in ["iou", "area_pp", "stress_pp", "lineal", "combined", "style", "margin"]:
            values = []
            for name in FONTS:
                with np.load(folder / (name + ".npz")) as z:
                    values.append(z["stress_" + metric].astype(float) - z[k + "_" + metric])
            v = np.mean(values, 0)
            gap[metric] = dict(delta=float(v.mean()), ci=interval(v))
        effect[k] = gap
    return dict(average=means, paired=effect, faces=rows)


def run(root, reuse):
    out = root / "lineal-test"
    out.mkdir(exist_ok=True)
    net = load_weights(Reader(), root / "style-rank/model.safetensors", "cpu")
    proto = prototypes(net, root, GALLERY, select(root))
    start = time.monotonic()
    rows = {}
    for name in FONTS:
        f = out / (name + ".json")
        if f.exists() and reuse:
            r = json.loads(f.read_text())
        else:
            r = trial(root, out, name, net, proto)
            f.write_text(json.dumps(r, indent=1) + "\n")
        rows[name] = r
        print(
            name,
            round(r["calibration"]["offset"], 3),
            {
                k: [
                    round(r["results"][k][m], 3)
                    for m in ("iou", "area_pp", "stress_pp", "style", "combined")
                ]
                for k in ["uniform", "fused", "stress"]
            },
            round(time.monotonic() - start, 2),
            flush=True,
        )
    (out / "summary.json").write_text(json.dumps(report(rows, out), indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reuse", action="store_true")
    run(**vars(p.parse_args()))
