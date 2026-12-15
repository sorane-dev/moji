"""Bind an optional second pen to a particular checkpoint and context."""

from argparse import ArgumentParser
import json
from pathlib import Path

from sources import ROOT, hash_of
from tip_web import package_transfer


def seal(root, model, floor):
    target = root / "nibs" / "transfer"
    target.mkdir(exist_ok=True)
    packed = package_transfer(root, model, floor)
    profile = dict(
        model=model,
        floor=floor,
        sha=packed["sha"],
        weights=hash_of(root / "nibs" / model / "model.safetensors"),
    )
    (target / "pen.json").write_text(json.dumps(profile, indent=1) + "\n")
    print(profile)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", required=True)
    p.add_argument("--floor", type=float, required=True)
    seal(**vars(p.parse_args()))
