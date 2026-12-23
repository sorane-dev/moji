"""Blind readback of the full learned edition, apart from all training and export.

A single paired reading on the fixed test split is also published in the
local viewer. Scores measure resemblance to Noto Serif, not correctness.
"""

import argparse
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from pan_flow_font import compare, ink
from pan_font import prefix
from pan_open import CANDIDATE, verified
from pan_plan import digest, read, store
from pan_refine import data
from pan_refine_eval import overlaps
from pan_teacher import faces
from pan_transform import structure


def files(root):
    rel = Path("pan/Mincho/fonts") / (prefix("Mincho", "MJ") + ".otf")
    base = root / "kage" / rel
    trial = root / "flow" / rel
    edits = root / "flow/pan/Mincho/MJ/flow/index.json"
    choice = root / "pan/refinement/font-selection.json"
    parent, child = map(digest, [base, trial])
    info = read(trial.with_suffix(".json"))
    index = read(edits)
    if (
        info["sha"] != child
        or info["sample"]
        or info["variable"]
        or info["count"] != 65471
        or info["edits"]["flow"] != digest(edits)
        or list(info["edits"]) != ["direct", "flow"]
        or index["config"]["source"] != parent
        or index["config"]["selection"] != digest(choice)
    ):
        raise ValueError("wrong full edition")
    return (
        base,
        trial,
        index,
        dict(parent=parent, font=child, edits=info["edits"]["flow"], selection=digest(choice)),
    )


def unchanged(base, trial, changed):
    # CFF1 programs include the hmtx width. Verify even unencoded alternates,
    # protected groups and blank cells which a sample of text would not visit.
    with TTFont(base, lazy=True) as a, TTFont(trial, lazy=True) as b:
        names = a.getGlyphOrder()
        if names != b.getGlyphOrder() or len(names) != 65471:
            raise ValueError("inconsistent glyph order")
        old = a["CFF "].cff.topDictIndex[0].CharStrings
        new = b["CFF "].cff.topDictIndex[0].CharStrings
        actual = {i for i, name in enumerate(names) if old[name].bytecode != new[name].bytecode}
        if actual != changed:
            raise ValueError(f"unrecorded change or unchanged entry {sorted(actual ^ changed)[:12]}")
    return len(names) - len(changed)


def check_shapes(before, after, changed):
    result = {}
    ids = sorted(changed)
    for size in (24, 128):
        defects = Counter()
        values = []
        examples = []
        for start in range(0, len(ids), 256):
            batch = ids[start : start + 256]
            old, new = [ink(font, batch, size) for font in (before, after)]
            for i, s, t in zip(batch, old, new, strict=True):
                problem = structure(s, t)
                if problem:
                    defects[problem] += 1
                    if len(examples) < 12:
                        examples.append(i)
            values.extend(overlaps(old, new))
        if defects:
            raise ValueError((size, defects, examples))
        result[size] = dict(n=len(ids), defects=defects, versus_base=float(np.mean(values)))
        print("compiled", size, result[size], flush=True)
    return result


def audit(root):
    cv2.setNumThreads(1)
    base, trial, index, config = files(root)
    changed = {int(k) for k in index["changed"]}
    preserved = unchanged(base, trial, changed)
    before, after = ft.Face(str(base)), ft.Face(str(trial))
    reading = check_shapes(before, after, changed)
    directory = root / "pan/refinement/test"
    records, _, ref = data(directory)
    meta = read(directory / "pairs.json")
    gids = [r["gid"] for r in records]
    target = verified(root / "libre", CANDIDATE)["serif"]
    if (
        digest(target) != meta["target"]
        or len(set(gids)) != len(gids)
        or any(r["gid"] != font.get_char_index(r["cp"]) for r in records for font in (before, after))
    ):
        raise ValueError("incompatible test mapping")
    teacher = faces(target, "Mincho")[400]
    config.update(teacher=meta["target"], test=digest(directory / "pairs.json"))
    pairs = {}
    results = []
    for size in (24, 128):
        a, b = [ink(font, gids, size) for font in (before, after)]
        t = ink(teacher, [r["noto"] for r in records], size)
        if size == 128 and not np.array_equal(t, ref):
            raise ValueError("unexpected teacher")
        measure, _ = compare(a, t, b, size)
        if measure["structure"] != {"same": len(records)}:
            raise ValueError("test structure drift")
        results.append(measure)
        for i, x, y in zip(gids, overlaps(a, t), overlaps(b, t), strict=True):
            pairs.setdefault(i, []).extend([float(x), float(y)])
        print("test", measure, flush=True)
    store(
        trial.with_suffix(".holdout.json"),
        dict(
            config=config,
            preserved=preserved,
            changed=len(changed),
            reading=reading,
            test=results,
            overlap=pairs,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    audit(**vars(p.parse_args()))
