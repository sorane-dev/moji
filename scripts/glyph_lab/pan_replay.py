"""Recover the Mincho/Gothic conversion training masks without a reference font.

An older batch renderer also wrote a third view for metrics. This independent
replay only consumes expanded KAGE. Check the actual training bytes, salience,
CFF round trip and checkpoint lineage rather than relying on path names.
"""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

import numpy as np
from emphasis import fragile
from outline import compile_otf
from pan_plan import digest, read, store
from prepare import ROOT

MASK = ROOT / "target/release/examples/glyph_style_masks"
COMPILER = ROOT / "target/release/examples/glyph_lab_otf"
DATA = "860a6579f63b6f390732e24045c26c49d1235051568e0b8c9d162a3ac3d7a534"


def masks(definitions):
    side = 128 * 128
    out = subprocess.check_output([MASK], input=json.dumps(definitions).encode())
    data = np.frombuffer(out, dtype=np.uint8).reshape(len(definitions), 2, side * 5)
    for index, tag in enumerate(["src", "dst"]):
        yield tag + "128.raw", data[:, index, :side].reshape(-1, 128, 128)
        yield tag + "256.raw", data[:, index, side:].reshape(-1, 256, 256)
    yield "fragile128.raw", fragile(data[:, 1, :side].reshape(-1, 128, 128), 5)
    pixels, _, _ = compile_otf(
        dict(glyphs=definitions, dependencies={}, gothic=True, weight=400), [128, 256]
    )
    for sz, x in pixels.items():
        yield f"gothic{sz}.raw", x


def lineage(model, allowed):
    result = []
    previous = set()
    while model:
        model = Path(model)
        if model in previous:
            raise ValueError("recursive initializer")
        previous.add(model)
        end = int(model.stem.split("-")[1])
        log = read(model.parent / "training.json")
        active = log[:end]
        if not active or len(active) != end:
            raise ValueError("missing training records")
        row = active[0]
        keys = ["input", "target", "initial", "emphasis"]
        if any(
            t["epoch"] != i or any(t.get(k) != row.get(k) for k in keys) for i, t in enumerate(active, 1)
        ):
            raise ValueError("training changed mid-run")
        used = {}
        for key in ("input", "target", "emphasis"):
            if not row.get(key):
                continue
            src = Path(row[key]).resolve()
            if src not in allowed:
                raise ValueError("unverified style data " + str(src))
            used[key] = allowed[src]
        result.append(dict(checkpoint=digest(model), images=used, epochs=end))
        model = row.get("initial")
    return result


def replay(root):
    lab = root.parent / "lab2"
    src = lab / "train.json"
    if digest(src) != DATA:
        raise ValueError("unrecognized KAGE input")
    definitions = [r["kage"] for r in read(src)]
    sha = {}
    for start in range(0, len(definitions), 128):
        for name, batch in masks(definitions[start : start + 128]):
            sha.setdefault(name, sha256()).update(batch.tobytes())
            if not start:
                with (lab / "train" / name).open("rb") as stream:
                    if batch.tobytes() != stream.read(batch.nbytes):
                        raise ValueError(f"first block differs for {name}")
        if start % 4096 == 0:
            print(start, flush=True)
    counts = {name: h.hexdigest() for name, h in sha.items()}
    allowed = {}
    for name, token in counts.items():
        path = lab / "train" / name
        if digest(path) != token:
            raise ValueError("replay differs " + name)
        allowed[path.resolve()] = token
    meta = read(lab / "noto/train/manifest.json")
    for name, token in meta["masks"].items():
        path = lab / "noto/train" / name
        if digest(path) != token:
            raise ValueError("different Noto masks")
        allowed[path.resolve()] = token
    style = read(root / "pan/Gothic/GJ/transfer/meta.json")["models"]
    models = {}
    for label, method in style.items():
        for _, member in method.get("members", [(1, method)]):
            steps = lineage(member["checkpoint"], allowed)
            if steps[0]["checkpoint"] != member["sha256"]:
                raise ValueError("unknown checkpoint " + label)
            models[member["name"]] = steps
    report = dict(
        kage=DATA,
        renderer=digest(MASK),
        compiler=digest(COMPILER),
        n=len(definitions),
        masks=counts,
        noto=sorted(meta["sources"].values()),
        models=models,
    )
    store(root / "pan/evidence/replay.json", report)
    print("reproduced", report["n"], list(counts), list(models), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    replay(**vars(p.parse_args()))
