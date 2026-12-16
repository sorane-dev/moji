"""Rebuild the whole MJ and GJ volumes through the distributed CLI."""

import json
import os
import subprocess
from argparse import ArgumentParser
from pathlib import Path

from sources import hash_of

from ..probe import ACGJM, CATALOG, DEFAULT, DUMP, GOTHIC, IPAMJ, LAB, MINCHO, OVERLAY
from ..readback import BINS, SUFFIXES, pair
from ..weight.build import HOME as RESPONSE
from .port import BINARY, HOME, ZIP

DEST = Path(os.environ.get("INKLAB_FINISH_OUTPUT", HOME / "proof"))
VARIANTS = [
    "book",
    "book-light",
    "book-medium",
    "wide",
    "default",
    "light",
    "medium",
    "gothic",
]


def params(name):
    return {
        "finish": name.split("-")[0]
        if name.startswith(("book", "wide"))
        else "original",
        "weight": name.split("-")[-1]
        if name.endswith(("light", "medium"))
        else "regular",
        "gothic": name == "gothic",
    }


def base(name):
    choices = params(name)
    prefix = "BunsenGothic" if choices["gothic"] else "BunsenMincho"
    weight = "" if choices["weight"] == "regular" else "-" + choices["weight"].title()
    style = "" if choices["finish"] == "original" else "-" + choices["finish"].title()
    return prefix, weight + style


def font(name, group, mode):
    prefix, suffix = base(name)
    return DEST / (prefix + suffix + "-" + group + SUFFIXES[mode])


def controls(name, group, mode):
    info = params(name)
    label = "gothic" if info["gothic"] else info["weight"]
    p = pair(label, group, mode)
    if label not in ("regular", "gothic"):
        return RESPONSE / "fonts/balanced" / label / p.name
    return p


def build(name, repo, dump):
    DEST.mkdir(parents=True, exist_ok=True)
    data = params(name)
    gothic = data["gothic"]
    args = [
        BINARY,
        "build-font",
        "--dump",
        dump,
        "--ipamj",
        IPAMJ,
        "--acgjm",
        ACGJM,
        "--ai-catalog",
        repo / CATALOG,
        "--overlay-kage",
        repo / OVERLAY,
        "--params",
        repo / (GOTHIC if gothic else MINCHO),
        "--style",
        "gothic" if gothic else "mincho",
        "--set",
        "all",
        "--verify",
        "true",
        "--out",
        DEST,
    ]
    if data["weight"] != "regular":
        args.extend(["--weight", data["weight"]])
    if data["finish"] != "original":
        args.extend(["--finish", data["finish"]])
    if name != "default":
        args.append("--otf")
    with (DEST / (name + ".log")).open("w") as log:
        print("begin", name, flush=True)
        subprocess.run(args, check=True, stdout=log, stderr=subprocess.STDOUT)
    manifest = DEST / ("manifest" + base(name)[1] + ".json")
    raw = json.loads(manifest.read_text())
    assert raw["optical"] == {
        "finish": data["finish"].title(),
        "weight": data["weight"].title(),
        "response": "Balanced",
        "otf": name != "default",
    }
    path = DEST / (name + "-files.json")
    files = [
        font(name, volume, mode)
        for volume in ("MJ", "GJ")
        for mode in (["ttf"] if name == "default" else ["ttf", "cff"])
    ]
    info = {
        "name": name,
        "archive": hash_of(ZIP),
        "binary": hash_of(BINARY),
        "manifest": hash_of(manifest),
        "files": {f.name: {"sha": hash_of(f), "size": f.stat().st_size} for f in files},
    }
    path.write_text(json.dumps(info, indent=1) + "\n")
    print(name, [(p.name, p.stat().st_size) for p in files], flush=True)


def audit(name):
    folder = DEST / name
    folder.mkdir(exist_ok=True)
    for mode in ("ttf", "cff"):
        subprocess.run(
            [
                BINS / "uvs",
                LAB / "regular/ivs_audit.tsv",
                IPAMJ,
                font(name, "MJ", mode),
                folder / (mode + ".tsv"),
            ],
            check=True,
        )
        subprocess.run(
            [
                BINS / "printed",
                LAB / "gj/audit.jsonl",
                ACGJM,
                font(name, "GJ", mode),
                folder / mode,
            ],
            check=True,
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--audit", action="store_true")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("variants", nargs="+", choices=VARIANTS)
    o = p.parse_args()
    for name in o.variants:
        if not o.reuse:
            build(name, DEFAULT, DUMP)
        if o.audit and name != "default":
            audit(name)
