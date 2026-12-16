#!/usr/bin/env python3
"""Replay the selected MJ volume in FreeType on a different grid.

Join via the base character and the variation selector. The reference GID
in quality_glyphs.jsonl is never reused to draw a proof. Compare the two
actual mappings before rendering and bind each input by SHA-256.
"""

import argparse
import json
import logging
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from check_definition_prints import changed, locate, placed
from finish_plan import glyphs, read, require
from fontTools.ttLib import TTFont
from hold_family import checksum, sequences

CUTS = {
    "current": ("", ""),
    "light": ("-light", "-Light"),
    "medium": ("-medium", "-Medium"),
}
PHASE = {128: 0.0, 256: 0.0, 384: 0.25, 512: 0.50}


def crosswalk(reference, actual, required):
    # In the reference, names and ids can be shared by several bases.
    # All their mapped variations must identify the same proof GID.
    result = {}
    back = {}
    for key, gid in actual.items():
        ref = reference.get(key)
        require(ref is not None and gid != 0, "extra or invalid sequence")
        require(
            result.setdefault(ref, gid) == gid and back.setdefault(gid, ref) == ref,
            "ambiguous cmap",
        )
    require(required <= result.keys(), "missing MJ source")
    for key, ref in reference.items():
        if ref in required:
            require(
                key in actual and result[ref] == actual[key],
                "missing or reassigned IVS",
            )
    return result


def assignment(path):
    with TTFont(path, lazy=True) as font:
        return sequences(font)


def controls(root, refpath, archive_hash, path, cut, chosen):
    suffix, style = CUTS[cut]
    key = "book-combined" + suffix
    before = root / "audit/next" / cut
    info = read(before / "quality_drawing.json")
    require(info["references"]["mj"] == archive_hash, "unexpected IPA archive")
    policy = root / "plans" / path / (key + ".json")
    plan = read(policy)
    plan_id = checksum(policy)
    require(
        plan_id == read(policy.parent / "sources.json")["reports"][key]["sha256"],
        "plan not recorded",
    )
    slots = {}
    for t in glyphs(before):
        if t["source"] != "Ipamj" or not t["valid"]:
            continue
        require(t["gid"] not in slots, "duplicate reference glyph")
        slots[t["gid"]] = t["name"]
    reference = assignment(refpath)
    volumes = []
    ids = []
    hashes = []
    for target, tag, part in [("next", cut, ""), (path, key, "-BookCombined")]:
        for fmt in ("ttf", "otf"):
            audit = root / "audit" / (target + "-" + fmt) / tag
            checked = read(audit / "quality_drawing.json")
            require(
                info["references"] == checked["references"],
                "different reference versions",
            )
            volume = root / "fonts" / target / f"BunsenMincho{style}{part}-MJ.{fmt}"
            identity = checksum(volume)
            require(identity == checked["compiled"]["mj"], "different printed file")
            if part:
                manifest = read(volume.parent / (key + "-" + fmt + ".json"))
                applied = manifest["finish_plan"]
                require(
                    applied["sha256"] == plan_id
                    and not applied["stale"]
                    and manifest["optical"] == plan["optical"],
                    "stale reading",
                )
            ids.append(crosswalk(reference, assignment(volume), set(slots)))
            hashes.append(identity)
            volumes.append(volume)
    labels = [
        (i, k)
        for i, k in slots.items()
        if k in plan["allow"] and (not chosen or k in chosen)
    ]
    require(
        labels and (not chosen or {k for _, k in labels} == chosen),
        "missing sample glyph",
    )
    return labels, volumes, ids, hashes, plan_id


def replay(rows, files, gids, ref, side):
    phase = PHASE[side]
    faces = [placed(p, side, phase) for p in files]
    origin = placed(ref, side, phase)
    bad = {}
    gain = {}
    n = Counter(glyphs=len(rows))
    for k, (i, key) in enumerate(rows):
        if k % 2000 == 0:
            print(side, k, n["ttfAdded"], n["otfAdded"], len(gain), flush=True)
        masks = [f.draw_gid(table[i]) for f, table in zip(faces, gids, strict=True)]
        require(all(m is not None for m in masks), "missing proof ink")
        cache = {}
        source = None
        for index, fmt in enumerate(("ttf", "otf")):
            a, b = masks[index], masks[index + 2]
            if np.array_equal(a, b):
                n[fmt + "Same"] += 1
                continue
            if source is None:
                source = origin.draw_gid(i)
                require(source is not None, "missing reference ink")
            left, right = locate(source, a, cache), locate(source, b, cache)
            n[fmt + "Compared"] += 1
            n[fmt + "Before"] += bool(left)
            n[fmt + "After"] += bool(right)
            added, fixed = changed(left, right)
            if added:
                n[fmt + "Added"] += 1
                bad.setdefault(key, {})[fmt] = [left, right]
            if fixed:
                n[fmt + "Reduced"] += 1
                gain.setdefault(key, {})[fmt] = [left, right]
    for label in ["ttf", "otf"]:
        require(
            n[label + "Compared"] + n[label + "Same"] == len(rows),
            "incomplete volume comparison",
        )
    print("done", side, n, flush=True)
    return {"grid": [side, phase], "counts": dict(n), "added": bad, "reduced": gain}


def run(options):
    cv2.setNumThreads(1)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    require(not options.out.exists(), "choose a fresh output")
    sample = set(options.glyph)
    digest = checksum(options.ipamj)
    with TemporaryDirectory() as tmp:
        with ZipFile(options.ipamj) as z:
            (member,) = [i for i in z.namelist() if i.split("/")[-1] == "ipamjm.ttf"]
            source = Path(tmp) / "reference.ttf"
            source.write_bytes(z.read(member))
        records, faces, tables, hashes, plan = controls(
            options.root, source, digest, options.policy, options.cut, sample
        )
        audit = replay(records, faces, tables, source, options.size)
    output = {
        "policy": options.policy,
        "cut": options.cut,
        "plan": plan,
        "source": digest,
        "files": hashes,
        "sample": sorted(sample),
        "freetype": ft.version(),
        "names": sorted(audit["added"]),
        "check": audit,
    }
    options.out.parent.mkdir(exist_ok=True, parents=True)
    with options.out.open("x") as f:
        json.dump(output, f, sort_keys=True, indent=1, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("ipamj", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--policy", choices=["subset", "common", "press"], default="subset")
    p.add_argument("--cut", choices=list(CUTS), default="current")
    p.add_argument("--size", type=int, choices=list(PHASE), default=256)
    p.add_argument(
        "--glyph",
        action="append",
        default=[],
        help="only inspect this permitted root, e.g. jmj-026595",
    )
    run(p.parse_args())
