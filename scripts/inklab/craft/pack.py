"""Pack shared neural weights and support statistics. No test images or targets."""

import json
import zlib
from hashlib import sha256

from safetensors.numpy import load_file

from sources import ROOT, hash_of
from tip_web import brief

from .labels import read_card
from .program import worker

MODULES = {
    "layers": "entry/narrow",
    "air": "aisles/space",
    "step": "doors/balance",
    "tears": "dots/drip",
    "scale": "serifs/cut",
    "rise": "risers/cut",
    "taper": "quills/grip",
}
GAIN = [1, 0.56, 1, 1, 0.92, 0.32, 0.91, 0.59, 0.59]


def parameters(folder):
    path = folder / "model.safetensors"
    source = folder / (
        "report.json" if (folder / "report.json").exists() else "log.json"
    )
    log = json.loads(source.read_text())
    if log["sha"] != hash_of(path):
        raise ValueError(f"weights and training run do not match: {folder}")
    arrays = load_file(path)
    networks = {}
    for head in sorted({key.split(".")[0] for key in arrays}):
        ids = sorted(
            {int(key.split(".")[1]) for key in arrays if key.startswith(head + ".")}
        )
        networks[head] = [
            [arrays[f"{head}.{i}.{key}"].tolist() for key in ["weight", "bias"]]
            for i in ids
        ]
    card = {
        "parameters": sum(x.size for x in arrays.values()),
        "sha": hash_of(path),
        "selected": log.get("selected", log.get("step")),
    }
    return next(iter(networks.values())) if len(networks) == 1 else networks, card


def build(root=ROOT):
    nibs = root / "nibs"
    folder = nibs / "craft"
    script = worker()
    parser = sha256(script).hexdigest()
    sheets = json.loads((folder / "supports.json").read_text())
    plan = folder / "plan.json"
    if sheets["plan"] != hash_of(plan) or sheets["program"] != parser:
        raise ValueError("reread the 64-letter card with the current program")
    if sheets["frame"]["letters"] != read_card(root):
        raise ValueError("changed card")
    press = nibs / "press/input.json"
    if set(sheets["banks"]) != set(json.loads(press.read_text())["card"]):
        raise ValueError("different weight and support families")
    brush = {"gain": GAIN}
    runs = {}
    for block, path in MODULES.items():
        brush[block], runs[block] = parameters(folder / path)
    packed = {
        "version": 1,
        "pressure": hash_of(press),
        "edge": hash_of(nibs / "edge/ribbon/pen.json"),
        "parser": parser,
        "source": json.loads(plan.read_text())["source"],
        "reader": hash_of(nibs / "type/tip_face.wasm"),
        "runs": runs,
        "model": brush,
        "banks": sheets["banks"],
        "frame": sheets["frame"],
    }
    buf = brief(packed).encode()
    target = folder / "pen.json"
    target.write_bytes(buf)
    print(
        sum(v["parameters"] for v in runs.values()),
        len(buf),
        len(zlib.compress(buf, 7)),
        hash_of(target),
    )
    return target


if __name__ == "__main__":
    build()
