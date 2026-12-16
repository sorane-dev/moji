#!/usr/bin/env python3
"""Compare the actual GJ volumes on three independent FreeType grids.

Pass control.ttf control.otf trial.ttf trial.otf after the acgjm archive
and the control --by-glyph directory. The JSON output is also a veto list
for finish_plan.py --hold. No images or source font data are written.
"""

import argparse
import json
import logging
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
from check_definition_prints import changed, locate, placed, tile_mask
from finish_plan import glyphs, read, require

GRIDS = ((256, 0.0), (384, 0.25), (512, 0.5))


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def examine(records, volumes):
    out = {}
    counts = Counter(glyphs=len(records))
    for index, (key, cp) in enumerate(records):
        cache = {}
        ground = tile_mask(volumes[0], cp)
        flags = [locate(ground, tile_mask(face, cp), cache) for face in volumes[1:]]
        for j, label in enumerate(["ttf", "otf"]):
            before, after = flags[j], flags[j + 2]
            added, fixed = changed(before, after)
            counts[label + "Before"] += bool(before)
            counts[label + "After"] += bool(after)
            counts[label + "Improved"] += bool(fixed)
            if added:
                counts[label + "Worse"] += 1
                out.setdefault(key, []).append(label)
        if index % 500 == 0:
            print(index, len(out), flush=True)
    return counts, out


def run(args):
    cv2.setNumThreads(1)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    setting = read(args.audit / "quality_drawing.json")
    require(
        digest(args.source) == setting["references"]["gj"], "different acgjm archive"
    )
    records = [
        (v["name"], int(v["cp"].removeprefix("U+"), 16))
        for v in glyphs(args.audit)
        if v["source"] == "Acgjm"
        and (args.all_gj or v["kind"].startswith("ai_"))
        and v["valid"]
    ]
    require(
        records and len(records) == len({r[0] for r in records}),
        "empty or duplicate GJ targets",
    )
    files = [args.control_ttf, args.control_otf, args.trial_ttf, args.trial_otf]
    checks = []
    names = set()
    with TemporaryDirectory() as tmp:
        with ZipFile(args.source) as z:
            members = [n for n in z.namelist() if n.split("/")[-1] == "acgjm.ttf"]
            require(len(members) == 1, "expected acgjm.ttf")
            font = Path(tmp) / "reference.ttf"
            font.write_bytes(z.read(members[0]))
        for side, phase in GRIDS:
            volumes = [placed(f, side, phase) for f in [font, *files]]
            counts, worse = examine(records, volumes)
            print(side, phase, counts, flush=True)
            checks.append({"grid": [side, phase], "counts": counts, "added": worse})
            names.update(worse)
    result = {
        "coverage": "all" if args.all_gj else "ai",
        "source": setting["references"]["gj"],
        "names": sorted(names),
        "files": [digest(f) for f in files],
        "checks": checks,
        "freetype": ft.version(),
    }
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x") as f:
        json.dump(result, f, indent=1, sort_keys=True)
        f.write("\n")
    print("veto", sorted(names), flush=True)
    if args.verify:
        require(not names, "new warning sites after filtering")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in (
        "source",
        "audit",
        "control_ttf",
        "control_otf",
        "trial_ttf",
        "trial_otf",
        "out",
    ):
        p.add_argument(field, type=Path)
    p.add_argument(
        "--all-gj",
        action="store_true",
        help="include the existing GJ characters as well as AI additions",
    )
    p.add_argument("--verify", action="store_true")
    run(p.parse_args())
