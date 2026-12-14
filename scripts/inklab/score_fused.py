"""Does the style model still help when no complete letter is available?

Only previously *generated* compounds are used as the two full outlines.
Source style probes are disjoint from all target letters. Predecessor and
intact-content baselines are read after completing and saving each proof.
"""

import argparse
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

from cubic import Contours, build_otf
from fontout import credits
from identity import Retrieval
from letter import raster
from metrics import compare, interval, optical, summarize
from print_data import REF, CHARS, indices, matrix, Face
from print_draft import PressProof, chart
from prior import correct
from legacy import FONTS
from sources import ROOT, FACES, fonts, hash_of


def read(path):
    return json.loads(path.read_text())


def composed(root, source="cubic-test"):
    folder = root / source
    samples = []
    texts = []
    recipes = []
    for style, cut in [("gothic", "Sans"), ("mincho", "Serif")]:
        specs = read(folder / (style + ".json"))
        text = "".join(a["char"] for a in specs)
        assert set(text) <= set(CHARS["test"]) and not set(text) & set(REF)
        assert all(
            a["char"] not in a["ids"][1:] and all(s["from_char"] != a["char"] for s in a["sources"])
            for a in specs
        )
        file = folder / "fonts" / ("InkLabCompose" + cut + ".otf")
        font = Contours(file)
        samples.append([dict(paths=[font.read(c)]) for c in text])
        font.close()
        texts.append(text)
        recipes.append([v["ids"] for v in specs])
    assert texts[0] == texts[1] and recipes[0] == recipes[1]
    return texts[0], samples, recipes[0]


def compare_face(root, name, split, reader, out, input_data):
    text, sample, ids = input_data
    support = chart(root, name)
    # Same frozen vector as in the complete-content comparison.
    control = read(root / ("press-" + split) / (name + ".json"))
    assert control["signature"]["model"] == hash_of(root / "press/model.safetensors")
    design = control["params"]["refined"]
    with PressProof(root, support, code=design) as net:
        pred, final, info = net.render(text, sample, "budget")
        anchor = net.profiles[0].anchor
        before = raster([entry["paths"][0] for entry in sample[anchor]])
        from print_data import field

        z = np.stack([field(t) for t in before])
        calibrated = correct(z, net.profiles[0].controls)
    artifact = {}
    if split == "test":
        folder = out / "fonts" / name
        folder.mkdir(exist_ok=True, parents=True)
        file = folder / "InkLabFused.otf"
        notice = credits([fonts(root)[n] for n in [*FACES["content"], name]], folder)
        title = "Ink Lab Fused " + str(FONTS.index(name) + 1)
        file.write_bytes(
            build_otf({ord(c): q for c, q in zip(text, final, strict=True)}, title, notice)
        )
        face = Face(file)
        fused = np.stack([face.draw(c) for c in text])
        artifact = dict(path=str(file.relative_to(root)), sha256=hash_of(file))
    else:
        fused = raster(final)

    # Only now use the goals and alternative pathways.
    idx = indices(text)
    frames = dict(parts=before, uniform=calibrated, ink=pred, fused=fused)
    if split == "test":
        with np.load(root / "legacy" / (name + ".npz")) as f:
            choose = [CHARS["test"].index(c) for c in text]
            assert np.array_equal(f["ids"][choose], idx)
            frames.update(legacy=f["flow"][choose])
    with np.load(root / ("press-proof-" + split) / (name + ".npz")) as f:
        choose = [control["chars"].index(c) for c in text]
        assert np.array_equal(f["idx"][choose], idx)
        frames["intact"] = f["budget"][choose]
    goal = matrix(root, name)[idx, ..., 0]
    frames["target"] = goal
    stats = {}
    stored = {}
    for kind, v in frames.items():
        values = compare(v, goal, stem=True) | optical(v, goal)
        if split == "test":
            values.update(reader.top(v, text))
        stats[kind] = summarize(values)
        for k, r in values.items():
            stored[kind + "_" + k] = r
    images = [np.hstack(q[np.linspace(0, len(text) - 1, 9, dtype=int)]) for q in frames.values()]
    Image.fromarray(255 - np.vstack(images)).save(out / (name + ".png"))
    np.savez_compressed(out / (name + ".npz"), **frames, **stored)
    return dict(metrics=stats, profile=info["profiles"][0], font=artifact)


def aggregate(folder, faces, items):
    scores = {}
    standard = items[faces[0]]["metrics"]
    for key in standard:
        scores[key] = {
            k: round(float(np.mean([items[f]["metrics"][key][k] for f in faces])), 6)
            for k in standard[key]
        }
    effect = {}
    for alt in ["legacy", "parts", "uniform", "intact"]:
        if alt not in scores:
            continue
        for k in ["iou", "area_pp", "combined", "retrieve"]:
            if k not in scores[alt]:
                continue
            vals = []
            for f in faces:
                with np.load(folder / (f + ".npz")) as z:
                    vals.append(z["fused_" + k].astype(float) - z[alt + "_" + k])
            changes = np.mean(vals, 0)
            effect["fused-" + alt + "_" + k] = dict(
                mean=float(changes.mean()), ci=interval(changes)
            )
    return dict(scores=scores, paired_character=effect)


def run(root, reuse, source, out):
    folder = out or root / "fused-test"
    folder.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    samples = composed(root, source)
    chars, _, recipes = samples
    reader = Retrieval(root)
    result = {}
    for split, names in [("test", FONTS), ("final", FACES["final"])]:
        for name in names:
            file = folder / (name + ".json")
            if file.exists() and reuse:
                row = read(file)
            else:
                row = compare_face(root, name, split, reader, folder, samples)
                file.write_text(json.dumps(row, indent=1) + "\n")
            result[name] = row
            print(
                name,
                {k: round(z["iou"], 4) for k, z in row["metrics"].items()},
                round(time.monotonic() - start, 2),
                flush=True,
            )
    summary = {
        k: aggregate(folder, cases, result)
        for k, cases in [("biz", FONTS), ("ipa", FACES["final"])]
    }
    (folder / "summary.json").write_text(
        json.dumps(
            dict(chars=chars, ids=recipes, faces=result, groups=summary),
            ensure_ascii=False,
            allow_nan=False,
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", default="cubic-test")
    p.add_argument("--out", type=Path)
    p.add_argument("--reuse", action="store_true")
    run(**vars(p.parse_args()))
