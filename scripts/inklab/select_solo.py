"""Freeze the model and policy on validation letters before testing."""

from argparse import ArgumentParser
from pathlib import Path
import json

from pieces_data import STYLES
from solo_draw import make
from solo_route import select, draw, read
from sources import ROOT, hash_of


def trial(root, name):
    folder = root / "solo-compare" / name
    for cut in STYLES:
        make(root, root / name, "val", cut, folder / "val")
    select(root, folder, folder / "val")


def lock(root, options):
    base = root / "solo-compare"
    scores = {}
    for name in options:
        folder = base / name
        doc = read(folder / "route.json")
        stamp = hash_of(root / name / "model.safetensors")
        if doc["model"] != stamp:
            raise ValueError("validation weights have changed")
        scores[name] = dict(
            route=hash_of(folder / "route.json"),
            model=stamp,
            setting=doc["best"],
            **doc["trials"][doc["best"]],
        )
    winner = max(options, key=lambda k: scores[k]["score"])
    out = root / "solo-mix"
    out.mkdir(exist_ok=True)
    (out / "route.json").write_bytes((base / winner / "route.json").read_bytes())
    note = dict(chosen=winner, validation=scores)
    (out / "selection.json").write_text(json.dumps(note, indent=1) + "\n")
    print("selected", winner, scores, flush=True)


def test(root):
    out = root / "solo-mix"
    record = read(out / "selection.json")
    name = record["chosen"]
    assert record["validation"][name]["route"] == hash_of(out / "route.json")
    assert record["validation"][name]["model"] == hash_of(root / name / "model.safetensors")
    for style in STYLES:
        make(root, root / name, "test", style)
    draw(root, out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", choices=["solo", "solo-guard"], nargs="+")
    p.add_argument("--select", action="store_true")
    p.add_argument("--test", action="store_true")
    a = p.parse_args()
    if not (a.model or a.select or a.test):
        p.error("use --model, --select or --test")
    for name in a.model or ():
        trial(a.root, name)
    if a.select:
        lock(a.root, ["solo", "solo-guard"])
    if a.test:
        test(a.root)
