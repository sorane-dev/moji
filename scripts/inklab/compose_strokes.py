"""Cross-family ablation. Fit the released within-family weight models once,
then apply them to newly composed, editable contours for unseen characters.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np

from compose_proof import inputs, deliver, BIZ
from cut_export import Design
from cut_geometry import prepare
from cut_port import KIT, Stylist
from elastic_curves import Contours
from fontout import credits
from print_data import REF, Face
from section_edit import Session
from section_profiles import load
from sources import ROOT, FACES, fonts, hash_of
from terminals import choose


def examples(face):
    f = Face(face)
    return np.stack([f.draw(c) for c in REF])


def plate(src):
    face = Contours(src)
    try:
        return [face.get(c) for c in REF]
    finally:
        face.close()


def select(images, ref):
    supports = np.stack(images, axis=1)[..., None]
    score = choose(supports, ref[..., None])
    if score is not None:
        return int(score >= 0.5)
    iou = np.minimum(ref, images).sum((1, 2, 3)) / np.maximum(ref, images).sum((1, 2, 3))
    return int(iou.argmax())


def produce(root, out, split, faces, recipe="both"):
    model = Stylist()
    heads, checksum = load(KIT)
    t = monotonic()
    meta, samples = inputs(root, split, recipe)
    chars = meta["chars"]
    meta.update(refs=REF, kit=hash_of(KIT / "catalog.json"), models=checksum["models"], fonts={})
    out.mkdir(exist_ok=True, parents=True)
    links = fonts(root)
    sources = [links[q] for q in FACES["content"]]
    regular = [examples(q) for q in sources]
    probes = [plate(q) for q in sources]
    for face in faces:
        folder = out / face
        target = examples(links[face])
        k = select(regular, target)
        notice = credits([*sources, links[face]], folder)
        rule = model.learn(REF, probes[k], regular[k], target, False)
        profile = heads.calibrate(rule.condition, REF, probes[k], regular[k], target, None, None)
        raw = dict(body=[], adapt=[], airref=[], bridge=[])
        for j, (c, entry) in enumerate(zip(chars, samples[k], strict=True)):
            paths = entry["paths"][0]
            item = prepare(paths)
            moves = model.apply(item, rule, ["body", "adapt", "airref"])
            session = Session.setup(item, c, rule, heads, profile, model.gaps)
            moves["bridge"] = session.outcome()
            drawing = Design(paths, moves, item)
            for method in raw:
                raw[method].append(drawing.shapes(method))
            if j % 200 == 0:
                print(face, k, j, round(monotonic() - t, 2), flush=True)
        records = {key: deliver(folder, key, chars, value, notice) for key, value in raw.items()}
        meta["fonts"][face] = dict(cff=records, anchor=k, profile=profile, rule=rule.serialize())
    (out / "generated.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["test", "val"], default="test")
    p.add_argument("--faces", nargs="+")
    p.add_argument("--recipe", choices=["both", "soft"], default="both")
    a = p.parse_args()
    produce(
        a.root,
        a.out or a.root / ("composed-strokes-" + a.split),
        a.split,
        a.faces or (BIZ if a.split == "test" else FACES["val"]),
        a.recipe,
    )
