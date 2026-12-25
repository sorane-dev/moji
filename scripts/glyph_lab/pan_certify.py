"""Audit the final public identities, independently of the study outputs."""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont

from pan_guard import scan_files
from pan_package import guard
from pan_plan import GROUPS, SIZES, digest, read
from pan_publish import identity


def inspect(masters, pub, report, verifier, style, group, workers):
    recipe = read(masters / style / group / "recipe.json")
    for name, required in identity(style, group).items():
        guard(recipe[name] == required, "unrecognized public identity")
    regular = pub / style / (recipe["stem"] + ".otf")
    variable = pub / style / (recipe["stem"] + "-VF.otf")
    if style == "Duo":
        from duo_master import SPACES, TOTAL

        count, blanks = TOTAL, SPACES
    else:
        count = SIZES[GROUPS.index(group)]
        blanks = set()
        with (masters / style / "sources.tsv").open(encoding="utf-8") as f:
            for line in f:
                parts = line.split("\t")
                if parts[0] == group and parts[5] == "space":
                    blanks.add(int(parts[1]))
        guard(len(blanks) == {"MJ": 3, "GJ": 1, "EX": 0}[group], "unverified blank set")
    for mode, p in (("regular", regular), ("variable", variable)):
        guard(digest(p) == recipe["compiled"][mode], "changed binary")
        with TTFont(p, lazy=True) as font:
            guard(font["name"].getDebugName(1) == recipe["family"], "substituted font")
    data = scan_files(
        regular, variable, verifier, report / style / group, style, group, count, blanks, workers
    )
    guard(data["positions"] == 401 * (count - 1 - len(blanks)), "incomplete axis check")
    guard(not data["errors"], "weight validation failed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("masters", "pub", "report", "verifier"):
        p.add_argument(field, type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic", "Duo"])
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--workers", type=int, default=2)
    inspect(**vars(p.parse_args()))
