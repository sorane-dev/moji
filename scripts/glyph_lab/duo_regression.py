"""Verify the repaired CFF2 against the complete uncorrected prediction."""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont

from duo_compile import records
from duo_master import TOTAL, paths
from pan_codec import program
from pan_package import guard
from pan_plan import digest, read, store


def compare(root, masters, pub, first, output):
    _, plan, _ = paths(root)
    changes = root / "pan/Mincho/MJ/corrections.json"
    recipe = read(masters / "Duo/MJ/recipe.json")
    font = pub / "Duo" / (recipe["stem"] + "-VF.otf")
    first_check = read(first)
    guard(first_check["config"]["source"] == recipe["compiled"]["regular"], "Regular changed")
    guard(
        recipe["compiled"]["variable"] == digest(font) and recipe["corrections"] == digest(changes),
        "wrong inputs",
    )
    delta = {int(key): value for key, value in read(changes)["deltas"].items()}
    guard(set(delta) == set(map(int, first_check["errors"])), "unexpected correction list")
    diff = []
    with TTFont(font, lazy=True) as f:
        names = f.getGlyphOrder()
        guard(len(names) == TOTAL, "wrong glyph count")
        chars = f["CFF2"].cff.topDictIndex[0].CharStrings
        for i, (name, (row, step)) in enumerate(zip(names, records(root, plan, True), strict=True)):
            new = chars[name].bytecode
            if new != program(row["loops"], moves=step):
                guard(
                    i in delta and new == program(row["loops"], moves=delta[i]), f"unexplained change {i}"
                )
                diff.append(i)
    guard(diff == sorted(delta), "missing repairs")
    store(
        output,
        {
            "regular": recipe["compiled"]["regular"],
            "variable": digest(font),
            "count": TOTAL,
            "corrections": diff,
        },
    )
    print("verified", TOTAL, "programs,", len(diff), "repairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("root", "masters", "pub", "first", "output"):
        parser.add_argument(field, type=Path)
    compare(**vars(parser.parse_args()))
