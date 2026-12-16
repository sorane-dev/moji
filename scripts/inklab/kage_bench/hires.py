"""Secondary FreeType check of each proposed KAGE change at unseen sizes.

Use the actual release-sized shadow files. Neither the rasterizer, the grid
nor the subpixel phases below participate in generating or picking an edit.
The predicate is stricter than comparing totals. A new unmatched location
anywhere, including Gothic, is a reason to hold an edit for investigation.
"""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import freetype as ft
import cv2
import numpy as np

from print_data import Face
from .signals import ROOT, lines, single, PROFILES, TAGS, locate
from .probe import ACGJM, LAB
from .shadow import files
from .readback import pair

FORMATS = ("ttf", "cff")
GRIDS = ((256, 0.0), (512, 0.0), (512, 0.5))


def read_ref(tmp):
    with ZipFile(ACGJM) as file:
        names = [n for n in file.namelist() if n.endswith("/acgjm.ttf")]
        assert len(names) == 1
        path = Path(tmp) / "reference.ttf"
        path.write_bytes(file.read(names[0]))
    return path


def placed(source, side, phase):
    face = Face(source, side)
    face.face.set_transform(
        ft.Matrix(65536, 0, 0, 65536),
        ft.Vector(round(phase * 64), round((face.baseline - face.ascent * side - phase) * 64)),
    )
    return face


def matches(x, y):
    if x["kind"] != y["kind"]:
        return False
    a, b, c, d = x["rect"]
    e, f, g, h = y["rect"]
    shared = max(0, min(c, g) - max(a, e)) * max(0, min(d, h) - max(b, f))
    return shared >= 0.5 * min((c - a) * (d - b), (g - e) * (h - f))


def unmatched(before, after):
    # Match as sets, not just counts. Use a one-to-one assignment.
    links = {i: [j for j, v in enumerate(after) if matches(u, v)] for i, u in enumerate(before)}
    taken = {}

    def visit(i, seen):
        for j in links[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in taken or visit(taken[j], seen):
                taken[j] = i
                return True
        return False

    for i in range(len(before)):
        visit(i, set())
    return (
        [x for i, x in enumerate(before) if i not in taken.values()],
        [x for i, x in enumerate(after) if i not in taken],
    )


def inspect(ground, raw, edit):
    assert ground is not None and raw is not None and edit is not None
    a = locate(ground, raw)
    b = locate(ground, edit)
    good, bad = unmatched(a, b)
    return dict(before=a, after=b, fixed=good, added=bad)


def grade(item, record):
    # Require the same kind of warning in the same part of the glyph to
    # resolve on the independent grids, not merely an improvement in total.
    a, b = [np.array(item[part]) for part in ["before", "after"]]
    risks = 0
    fixed = 0
    consistent = []
    for label in PROFILES:
        for run in record:
            for k in FORMATS:
                info = run["test"][label][k]
                risks += len(info["added"])
                fixed += len(info["fixed"])
        h = PROFILES.index(label)
        if label == "gothic":
            continue
        for j, tag in enumerate(TAGS):
            if not np.any(a[h, 2:, j] > b[h, 2:, j]):
                continue
            observed = []
            for grid in record:
                for k in FORMATS:
                    observed.append(
                        [
                            dict(kind=tag, rect=[v / grid["side"] for v in cell["rect"]])
                            for cell in grid["test"][label][k]["fixed"]
                            if cell["kind"] == tag
                        ]
                    )
            if any(
                all(any(matches(x, y) for y in cells) for cells in observed[1:])
                for x in observed[0]
            ):
                consistent.append([label, tag])
    status = (
        "regression" if risks else "robust" if consistent else "sensitive" if fixed else "grid-only"
    )
    return dict(warningsRemoved=fixed, warningsAdded=risks, stable=consistent, result=status)


def evaluate(folder, source, chosen, grids=GRIDS):
    cv2.setNumThreads(1)
    codes = {row["gj"]: chr(row["cp"]) for row in lines(ROOT / "audit.jsonl")}
    details = {a["gj"]: [] for a in chosen}
    for side, phase in grids:
        ref = placed(source, side, phase)
        font = {
            label: {
                m: (
                    placed(pair(label, "GJ", m), side, phase),
                    placed(files(folder, label, m), side, phase),
                )
                for m in FORMATS
            }
            for label in PROFILES
        }
        for i, entry in enumerate(chosen):
            key = entry["gj"]
            char = codes[key]
            target = ref.draw(char)
            stages = {}
            for label in PROFILES:
                stages[label] = {}
                for mode in FORMATS:
                    a, b = font[label][mode]
                    stages[label][mode] = inspect(target, a.draw(char), b.draw(char))
            details[key].append(dict(side=side, phase=phase, test=stages))
            if (i + 1) % 40 == 0:
                print(side, phase, i + 1, flush=True)
        print(side, phase, len(chosen), flush=True)
    return details


def run(name, grids=GRIDS, output="high.json"):
    folder = LAB / "proposals" / name
    chosen = [a for a in single(folder / "chosen.json") if a["selected"]]
    with TemporaryDirectory() as tmp:
        details = evaluate(folder, read_ref(tmp), chosen, grids)
    out = {"freetype": ft.version(), "grids": grids, "checks": {}}
    counter = Counter()
    for entry in chosen:
        k = entry["gj"]
        report = grade(entry, details[k])
        counter[report["result"]] += 1
        out["checks"][k] = dict(report=report, grids=details[k])
        print(k, report)
    print(counter)
    (folder / output).write_text(json.dumps(out, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("--challenge", action="store_true")
    o = p.parse_args()
    if o.challenge:
        run(o.run, ((384, 0.25), (768, 0.0), (1024, 0.75)), "challenge.json")
    else:
        run(o.run)
