"""Fixed-probe, cross-family generation with no source for a complete query.

Read only held-out *predictions* from previously exported CFFs. The target
character is an array key here. The upstream tree may explicitly use the
label for inverse lookup, recorded separately below. Score in a second pass.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cubic import Contours, build_otf
from fontout import credits
from print_data import REF
from sources import ROOT, FACES, CHARS, fonts, hash_of

BIZ = [name for name in FACES["test"] if name.startswith("BIZUD")]
CUTS = ["gothic", "mincho"]


def read(file):
    return json.loads(file.read_text())


def layer(root, study, split, cut, mode):
    name = (
        {"interactions": "motion-val", "rays": "rays-sweep"}[study]
        if split == "val"
        else f"{study}-{split}"
    )
    folder = root / ("solo-mix" if study == "solo" else name) / cut
    book = read(folder / "manifest.json")
    assert book["style"] == cut and book["chars"] == CHARS[split]
    record = book["fonts"][mode]
    path = folder / record["path"]
    if hash_of(path) != record["sha"]:
        raise ValueError("The predicted outline source has changed")
    font = Contours(path)
    try:
        glyphs = {i: font.read(book["chars"][i]) for i in record["indices"]}
    finally:
        font.close()
    return glyphs, book, record["sha"]


def inputs(root, split="test", recipe="both"):
    chars = CHARS[split]
    assert not set(chars).intersection(REF + CHARS["train"])
    with np.load(root / f"tree-{split}" / "queries.npz") as z:
        assert "".join(z["chars"]) == chars
        data = dict(
            chars=chars,
            ids=z["ids"].tolist(),
            direct=z["tree"].tolist(),
            policy=z["policy"].tolist(),
            styles={},
            recipe=recipe,
        )
    samples = []
    for cut in CUTS:
        if recipe == "named":
            if split != "test":
                raise ValueError("the named experiment is sealed after validation")
            glyphs, main, digest = layer(root, "solo", split, cut, "named")
        else:
            glyphs, main, digest = layer(root, "interactions", split, cut, "soft")
        assert len(glyphs) == len(chars) and main["ids"] == data["ids"]
        traced = []
        for i, item in enumerate(main["notes"]):
            if item["traced"]:
                traced.append(i)
            for port in item.get("ports", []):
                assert not set(port.get("examples", "")).intersection(chars)
        info = dict(soft=digest, traced=traced, strong_indices=[])
        if recipe == "both":
            alt, book, sha = layer(root, "rays", split, cut, "strong")
            assert book["ids"] == data["ids"]
            glyphs.update(alt)
            info.update(strong=sha, strong_indices=sorted(alt))
        elif recipe == "named":
            info = dict(
                named=digest,
                traced=traced,
                strong_indices=[],
                chosen=main["chosen"],
                inverse=main["inverse"],
                route=main["route"],
            )
        elif recipe != "soft":
            raise ValueError(recipe)
        data["styles"][cut] = info
        samples.append([dict(paths=[glyphs[i]]) for i in range(len(chars))])
    return data, samples


def deliver(folder, name, chars, glyphs, notice):
    file = folder / (name + ".otf")
    mapping = {ord(c): g for c, g in zip(chars, glyphs, strict=True)}
    assert len(mapping) == len(chars) and all(mapping.values())
    file.write_bytes(build_otf(mapping, "Ink Lab Plate " + name.title(), notice, preserve=True))
    return dict(file=file.name, sha=hash_of(file))


def produce(root, out, split, recipe, faces, steps=32):
    from print_draft import PressProof, chart
    from press_proof import native

    t = monotonic()
    meta, samples = inputs(root, split, recipe)
    chars = meta["chars"]
    model = root / "press"
    config = read(model / "config.json")
    assert config["k"] == len(REF) == 16
    assert not set(config["train"]).intersection(faces)
    meta.update(refs=REF, model=hash_of(model / "model.safetensors"), steps=steps, fonts={})
    out.mkdir(exist_ok=True, parents=True)
    links = fonts(root)
    for face in faces:
        folder = out / face
        refs = chart(root, face)
        credit = credits([links[q] for q in [*FACES["content"], face]], folder)
        with PressProof(root, refs, steps=steps) as proof:
            original = proof.profiles[0]
            base = [item["paths"][0] for item in samples[original.anchor]]
            uniform = [native(paths, original.controls) for paths in base]
            raw, moved, info = proof.render(chars, samples)
        records = {}
        for tag, glyphs in [("base", base), ("uniform", uniform), ("press", moved)]:
            records[tag] = deliver(folder, tag, chars, glyphs, credit)
        np.savez_compressed(folder / "network.npz", raw=raw, refs=refs)
        meta["fonts"][face] = dict(
            cff=records,
            sha=hash_of(folder / "network.npz"),
            profile=info["profiles"][0],
            style=info["embedding"],
        )
        print(face, original.anchor, round(monotonic() - t, 2), flush=True)
    (out / "generated.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--recipe", choices=["soft", "both", "named"], default="both")
    p.add_argument("--faces", nargs="+")
    a = p.parse_args()
    produce(
        a.root,
        a.out or a.root / f"composed-{a.split}-{a.recipe}",
        a.split,
        a.recipe,
        a.faces or (BIZ if a.split == "test" else FACES["val"]),
    )
