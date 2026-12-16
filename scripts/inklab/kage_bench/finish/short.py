"""Faster GJ-only comparison for development of collision vetoes."""

import subprocess
from argparse import ArgumentParser

from ..signals import TAGS, lines
from .fonts import (
    ACGJM,
    BINARY,
    BINS,
    CATALOG,
    DEFAULT,
    DEST,
    DUMP,
    LAB,
    MINCHO,
    OVERLAY,
    RESPONSE,
    params,
)


def proof(name):
    p = params(name)
    path = DEST / ("short-" + name)
    path.mkdir(parents=True, exist_ok=True)
    cmd = [
        BINARY,
        "build-font",
        "--dump",
        DUMP,
        "--acgjm",
        ACGJM,
        "--ai-catalog",
        DEFAULT / CATALOG,
        "--overlay-kage",
        DEFAULT / OVERLAY,
        "--params",
        DEFAULT / MINCHO,
        "--style",
        "mincho",
        "--set",
        "gj",
        "--verify",
        "true",
        "--out",
        path / "GJ.ttf",
        "--weight",
        p["weight"],
        "--finish",
        p["finish"],
        "--otf",
    ]
    with (path / "build.log").open("w") as f:
        subprocess.run(cmd, check=True, stdout=f, stderr=subprocess.STDOUT)
    for mode, suffix in [("ttf", ".ttf"), ("cff", ".otf")]:
        subprocess.run(
            [
                BINS / "printed",
                LAB / "gj/audit.jsonl",
                ACGJM,
                path / ("GJ" + suffix),
                path / mode,
            ],
            check=True,
        )
        raw = (
            LAB / "gj" / (mode + "-reg")
            if p["weight"] == "regular"
            else RESPONSE / "fonts/balanced" / p["weight"] / mode
        )

        def get(file):
            rows = lines(file.with_suffix(".jsonl"))
            return {v["name"] for v in rows if any(v["topology"][k] for k in TAGS)}

        a, b = get(raw), get(path / mode)
        print(
            name, mode, len(a), len(b), "fixed", sorted(a - b), "added", sorted(b - a)
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("labels", nargs="+")
    for label in p.parse_args().labels:
        proof(label)
