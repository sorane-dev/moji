"""Correct the inherited MJ059401 alias in the approved Gothic masters.

Use the original KAGE definition with the same rendering profile as the
release. Limit the change to one registered glyph. All other programs and
layout tables must match the reviewed binary. Audit the new full VF again.
"""

import argparse
import gzip
import json
import shutil
import struct
import subprocess
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image

from motion_data import curves
from pan_axis import calibrated, solve
from pan_codec import UPEM
from pan_delta import dictionary
from pan_direct import GID, HISTORY_SHA, KEY, NAME, PATCHES, PROFILE, sample
from pan_family import SANS_MODEL
from pan_fix import validate
from pan_guard import defects
from pan_identical import ink_pair
from pan_open_check import soft
from pan_package import guard
from pan_plan import digest, reach, read, store
from pan_predict import infer
from pan_publish import certify, inputs
from pan_registry import DUMP_SHA, IVD_SHA
from pan_shapes import WIDTH, drawing
from pan_sources import approvals
from pan_trace import compile_faces, mask, trace_bitmap
from rebuild import VARIANTS, build

PRESET = Path("presets/gothic-v7-bunsen.json")
RAW = "0c6f095991b9c511cdb08f5a67af3cf28542af27f17a439e630bfdeb85287e90"


def restore(root, directory, engine):
    evidence = root / "pan/evidence"
    source = root / "originals/glyphwiki/dump_newest_only.txt"
    ivd = evidence / "IVD_Sequences.txt"
    model = root / "recipes/models/switch-book/pan/model-gothic/epoch-026.bpk"
    checks = {
        source: DUMP_SHA,
        source.parent / "dump_all_versions.txt": HISTORY_SHA,
        ivd: IVD_SHA,
        model: SANS_MODEL,
        PRESET: "73507afd0fafcc75e7b71f02172d7fccc62f3ee7c7448603e54091a6a3cc7e3d",
        PROFILE: "12588022401e4090d436d7c26df5f3b3edec45ca1609ba7347676783b2c80021",
        PATCHES: "9e56fbd6ec55d8a496b31cba704e2883fa10c2b1467af92fa845627f27bd8df8",
    }
    for path, token in checks.items():
        guard(digest(path) == token, f"changed KAGE source {path.name}")
    guard("2B9E4 E0102; Moji_Joho; MJ059401" in ivd.read_text().splitlines(), "wrong registration")
    (patch,) = [p for p in read(PATCHES)["patches"] if p["kage_name"] == NAME]
    guard(
        patch["before_kage"].endswith(":u2b9e4-ue0102") and patch["after_kage"].endswith(":u2b9e4-ue0103"),
        "wrong prior alias",
    )
    directory.mkdir(exist_ok=True, parents=True)
    png = directory / "059401.png"
    log = directory / "059401.json"
    if not png.exists():
        subprocess.run(
            [
                engine,
                "render",
                "--dump",
                source,
                "--glyph",
                NAME,
                "--style",
                "gothic",
                "--params",
                PRESET,
                "--parts-config",
                PROFILE,
                "--parts-profile",
                "bunsen-aesthetic",
                "--size",
                "2000",
                "--out",
                png,
                "--report-json",
                log,
            ],
            check=True,
        )
    report = read(log)
    guard(
        digest(png) == RAW
        and report["glyph"] == NAME
        and report["style"] == "gothic"
        and not report["missing_refs"]
        and not report["cycle_refs"],
        "unverified glyph",
    )
    with Image.open(png) as image:
        ink = 255 - np.asarray(image.convert("L"))
    path = trace_bitmap(ink, 0, 0, 2000, alpha=0.6, tolerance=0.15, cut=128)
    f, ids = compile_faces([path], len(ink))
    loops = drawing(curves(f, ids[0]))
    guard(loops, "invalid contours")
    glyph = {"gid": GID, "kind": "kage", "loops": loops}
    motion = infer([glyph], model)[GID]
    delta, _ = solve(glyph, calibrated(motion, "Gothic"))
    guard(delta is not None, "no solution")
    (test,) = validate(root, [(glyph, delta)])
    guard(not list(defects(test)), "unhealthy candidate")
    fit = soft(sample(ink, 128), mask(f, ids[0], 128))
    guard(fit > 0.99, "insufficient fidelity")
    record = {"gid": GID, "loops": loops, "moves": delta.tolist()}
    witness = {
        "gid": GID,
        "registration": "U+2B9E4 U+E0102",
        "source": NAME,
        "sample": RAW,
        "inputs": {k.name: v for k, v in checks.items()},
        "iou128": fit,
        "positions": 401,
    }
    return record, witness


def change_table(folder, variant, recipe, font, tag, coordinate):
    fields = recipe["tables"][variant]
    file = folder / variant / (tag.encode().hex() + ".bin")
    guard(digest(file) == fields[tag], "changed input metrics")
    buf = bytearray(file.read_bytes())
    n = font["hhea"].numberOfHMetrics if tag == "hmtx" else font["vhea"].numberOfVMetrics
    position = GID * 4 + 2 if GID < n else n * 4 + (GID - n) * 2
    struct.pack_into(">h", buf, position, coordinate)
    file.write_bytes(buf)
    fields[tag] = digest(file)


def update(folder, recipe, original, change):
    key = f"{GID // WIDTH * WIDTH:05}.json.gz"
    path = folder / "outlines" / key
    index = read(path.parent / "index.json")
    guard(digest(path) == index["blocks"][key], "incorrect master block")
    batch = json.loads(gzip.decompress(path.read_bytes()))
    guard(batch[GID % WIDTH]["gid"] == GID, "wrong GID")
    batch[GID % WIDTH] = change
    data = json.dumps(batch, separators=(",", ":"), allow_nan=False).encode()
    path.write_bytes(gzip.compress(data, compresslevel=3, mtime=0))
    index["blocks"][key] = digest(path)
    store(path.parent / "index.json", index)
    recipe["geometry"] = digest(path.parent / "index.json")
    x, y = zip(*(p for _, points in change["loops"] for p in points), strict=True)
    x0, y0, x1, y1 = recipe["bbox"]
    guard(x0 < min(x) <= max(x) < x1 and y0 < min(y) <= max(y) < y1, "changed global limits")
    for variant, file in original.items():
        with TTFont(file, lazy=True) as font:
            guard(reach(font)[KEY] == GID and font["hmtx"][font.getGlyphName(GID)][0] == UPEM, "bad slot")
            origin = font["VORG"][font.getGlyphName(GID)]
            change_table(folder, variant, recipe, font, "hmtx", min(x))
            change_table(folder, variant, recipe, font, "vmtx", origin - max(y))
    recipe.pop("compiled")
    store(folder / "recipe.json", recipe)


def compare(old, new, tag):
    with TTFont(old, lazy=True) as a, TTFont(new, lazy=True) as b:
        order = a.getGlyphOrder()
        guard(order == b.getGlyphOrder(), "changed order")
        for key in set(a.reader.keys()) - {tag, "head", "hmtx", "vmtx"}:
            guard(a.reader[key] == b.reader[key], f"unexpected {key}")
        guard(
            a.reader["head"][:8] + a.reader["head"][12:] == b.reader["head"][:8] + b.reader["head"][12:],
            "changed global metadata",
        )
        for key in ("hmtx", "vmtx"):
            for i, name in enumerate(order):
                guard(
                    a[key][name] == b[key][name] or (i == GID and a[key][name][0] == b[key][name][0]),
                    "changed advance or adjacent bearing",
                )
        shared, src = dictionary(a, tag)
        after, dst = dictionary(b, tag)
        guard(shared == after, "changed shared code")
        changes = [i for i, name in enumerate(order) if src[name].bytecode != dst[name].bytecode]
        guard(changes == [GID], "unexpected change set")
    before, final = ft.Face(str(old)), ft.Face(str(new))
    guard(ink_pair(before, GID, GID + 1, 128)[0] == 1, "unexpected initial separation")
    for weight in (300, 400, 500, 600, 700) if tag == "CFF2" else (400,):
        if tag == "CFF2":
            final.set_var_design_coords([weight])
        for gid in (GID - 2, GID - 1, GID + 1):
            for size in (24, 128):
                guard(ink_pair(final, GID, gid, size)[0] < 0.99, "variant lost")
    print("one changed glyph", new.name, changes, flush=True)


def revise(root, masters, pub, candidate, engine):
    baseline = masters / "Gothic"
    folder = candidate / "masters/Gothic"
    files = inputs(root, "Gothic", "MJ")
    approval = approvals(masters, "Gothic")
    recipe = read(baseline / "MJ/recipe.json")
    refs = {}
    for variant, source in files.items():
        path = pub / "Gothic" / (recipe["stem"] + ("-VF" if variant == "variable" else "") + ".otf")
        guard(digest(path) == recipe["compiled"][variant], "wrong baseline")
        certify(source, path, recipe, variant)
        refs[variant] = path
    data, evidence = restore(root, candidate / "capture", engine)
    evidence["baseline"] = recipe["compiled"].copy()
    evidence["previous_geometry"] = recipe["geometry"]
    evidence["previous_mapping"] = approval["mapping"]
    shutil.copytree(baseline, folder, dirs_exist_ok=True)
    update(folder / "MJ", recipe, refs, data)
    table = folder / "sources.tsv"
    lines = table.read_text(encoding="utf-8").splitlines()
    row = lines[GID + 1].split("\t")
    guard(
        row[:3] == ["MJ", str(GID), evidence["registration"]]
        and row[5:] == ["BunsenGothic-0.9.0-MJ", str(GID)],
        "wrong glyph provenance",
    )
    lines[GID + 1] = "\t".join([*row[:5], "GlyphWiki", NAME])
    table.write_text("\n".join(lines) + "\n", encoding="utf-8")
    approval["mapping"] = digest(table)
    approval["faces"]["MJ"]["geometry"] = recipe["geometry"]
    approval["faces"]["MJ"]["release_change"] = evidence
    store(folder / "approval.json", approval)
    dest = candidate / "compiled/Gothic"
    recipe["compiled"] = build(folder / "MJ", dest)
    for variant, path in refs.items():
        compare(path, dest / path.name, VARIANTS[variant])
    store(folder / "MJ/recipe.json", recipe)
    approvals(candidate / "masters", "Gothic")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("root", "masters", "pub", "candidate", "engine"):
        parser.add_argument(key, type=Path)
    revise(**vars(parser.parse_args()))
