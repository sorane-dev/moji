"""Export the practice reader only. Never include the study answers."""

import json
import zlib
from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path

from safetensors.numpy import load_file
from sources import ROOT, hash_of
from tip_edge_read import SLOPES
from tip_web import brief


def pack(folder):
    model = folder / "model.safetensors"
    data = load_file(model)
    meta = json.loads((folder / "run.json").read_text())
    if meta["evaluation"][-1]["step"] != meta["steps"]:
        raise RuntimeError("Unfinished training")
    net = {
        k: [list(v.shape), b64encode(v.astype("<f4").tobytes()).decode("ascii")]
        for k, v in data.items()
    }
    return {
        "weights": net,
        "model": meta["model"],
        "sha": hash_of(model),
        "step": meta["selected"],
        "slopes": SLOPES,
    }


def export(root, name, dest=None):
    base = root / "nibs"
    folder = base / "edge" / name
    packet = {
        "revision": 1,
        "press": hash_of(base / "press/input.json"),
        "basis": hash_of(base / "matrix.json"),
        **pack(folder),
    }
    file = dest or folder / "pen.json"
    file.write_text(brief(packet))
    print(file.stat().st_size, len(zlib.compress(file.read_bytes())), hash_of(file))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--name", default="glance")
    p.add_argument("--dest", type=Path)
    export(**vars(p.parse_args()))
