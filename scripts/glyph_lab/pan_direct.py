"""Restore MJ059401 from its registered GlyphWiki definition.

The 0.9.0 patch for jmj-059401 selects the sibling's KAGE definition.
Use the original with its historical references. Do not change the source
patch set, public binaries, or any other CID in the study. The camera and
this one adjustment are pinned independently of the comparison fonts.
"""

import argparse
import shutil
import subprocess
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from motion_data import curves
from pan_axis import solve
from pan_extra import write_edit
from pan_fix import validate
from pan_guard import defects
from pan_open import verified
from pan_plan import digest, read, store
from pan_predict import infer
from pan_registry import DUMP_SHA, IVD_SHA, registrations
from pan_shapes import WIDTH, chunk_read, drawing
from pan_trace import compile_faces, mask, trace_bitmap
from PIL import Image

GID = 59353
KEY = (0x2B9E4, 0xE0102)
NAME = "jmj-059401"
EDIT = "direct"
RAW = "059401.png"
RAW_SHA = "42283bc2e07e31235edb8d07a483e84d1a0f59d7bba3f2d78aaeba47a17fa418"
MODEL_SHA = "3790912529849142eb98c64e10377ceec1721cb4ee6ad2eabc9fffaaea4517d9"
HISTORY_SHA = "ecc2ddf8340515583c8c3c50e98930fb07e54aab37c5bc1d04d07882268ba16a"
PARAMS = Path("presets/mincho-v10-bunsen.json")
PROFILE = Path("data/part-substitution-profiles.json")
PATCHES = Path("data/public-kage-patches.json")
ENGINE = Path("target/release/moji-kage")


def capture(folder, dump):
    files = {
        dump: DUMP_SHA,
        dump.parent / "dump_all_versions.txt": HISTORY_SHA,
        PARAMS: "b793c48de2e88a4dabcfbee63af7d46ac3f645515363da6ac9d583bfe78b0d25",
        PROFILE: "12588022401e4090d436d7c26df5f3b3edec45ca1609ba7347676783b2c80021",
        PATCHES: "9e56fbd6ec55d8a496b31cba704e2883fa10c2b1467af92fa845627f27bd8df8",
    }
    for path, sha in files.items():
        if digest(path) != sha:
            raise ValueError("unknown KAGE input " + str(path))
    (patch,) = [p for p in read(PATCHES)["patches"] if p["kage_name"] == NAME]
    if (
        patch["before_kage"] != "99:0:0:0:0:200:200:u2b9e4-ue0102"
        or patch["after_kage"] != "99:0:0:0:0:200:200:u2b9e4-ue0103"
    ):
        raise ValueError("unexpected upstream patch")
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / RAW
    log = raw.with_suffix(".json")
    if not raw.exists():
        subprocess.run(
            [
                ENGINE,
                "render",
                "--finish",
                "book",
                "--finish-feet",
                "--finish-crossbar",
                "--dump",
                dump,
                "--glyph",
                NAME,
                "--params",
                PARAMS,
                "--parts-config",
                PROFILE,
                "--parts-profile",
                "bunsen-aesthetic",
                "--size",
                "2000",
                "--out",
                raw,
                "--report-json",
                log,
            ],
            check=True,
        )
    info = read(log)
    if (
        digest(raw) != RAW_SHA
        or info["missing_refs"]
        or info["cycle_refs"]
        or info.get("finish") != "book"
        or not info["finish_feet"]
        or not info["finish_crossbar"]
        or info["glyph"] != NAME
        or info["style"] != "mincho"
        or info["weight_class"] != 400
    ):
        raise ValueError("incorrect direct KAGE render")
    store(folder / "capture.json", {str(p.name): s for p, s in files.items()} | {RAW: RAW_SHA})


def pixels(path):
    if digest(path) != RAW_SHA:
        raise ValueError("wrong KAGE sample")
    with Image.open(path) as img:
        if img.size != (2000, 2000):
            raise ValueError("wrong scale")
        return 255 - np.asarray(img.convert("L"))


def witness(root, edits):
    if EDIT not in edits:
        return {}
    base = root / "pan/Mincho/MJ" / EDIT
    index = read(base / "index.json")
    config = index["config"]
    if (
        config["plan"] != digest(root / "pan/plan-MJ.json")
        or config["gid"] != GID
        or config.get("finish") != "book+feet+crossbar"
        or config["kage"] != NAME
        or config["raster"] != RAW_SHA
        or config["model"] != MODEL_SHA
        or config["key"] != list(KEY)
        or config["dump"] != DUMP_SHA
        or config["ivd"] != IVD_SHA
    ):
        raise ValueError("unverified direct source")
    if isinstance(edits, dict) and digest(base / "index.json") != edits[EDIT]:
        raise ValueError("different replacement")
    filename = f"{GID // WIDTH * WIDTH:05}.json.gz"
    if index["files"] != {filename: digest(base / filename)}:
        raise ValueError("unexpected KAGE overrides")
    block = chunk_read(base / filename)
    (row,) = block["rows"]
    if block["config"] != config or row["gid"] != GID or row["kind"] != "kage":
        raise ValueError("wrong replacement")
    return {GID: pixels(base / RAW)}


def sample(ink, size):
    return cv2.resize(ink, (size, size), interpolation=cv2.INTER_AREA), 0, 0


def restore(root, folder, ivd, model):
    from pan_open_check import soft

    plan = root / "pan/plan-MJ.json"
    data = read(plan)
    files = verified(root, data["edition"])
    if digest(ivd) != IVD_SHA or digest(model) != MODEL_SHA:
        raise ValueError("unknown IVD data or model")
    names = registrations(ivd.read_text().splitlines(), {KEY: GID})[1]
    row = data["rows"][GID]
    if (
        names != {GID: "MJ059401"}
        or row["codes"] != [list(KEY)]
        or row["source"] != "release"
        or row["ref"] != GID
    ):
        raise ValueError("target identity mismatch")
    cfg = read(folder / "capture.json")
    if cfg.get("dump_newest_only.txt") != DUMP_SHA or cfg.get("dump_all_versions.txt") != HISTORY_SHA:
        raise ValueError("unexpected dump")
    ink = pixels(folder / RAW)
    old = ft.Face(str(files["release"]), index=0)
    if soft(mask(old, GID, 128), mask(old, GID + 1, 128)) != 1:
        raise ValueError("correction unnecessary")
    for alpha, opt, cut in [(0.6, 0.15, 128), (0.7, 0.18, 128), (0.5, 0.12, 135), (0.36, 0.09, 120)]:
        path = trace_bitmap(ink, 0, 0, len(ink), alpha=alpha, tolerance=opt, cut=cut)
        f, ids = compile_faces([path], len(ink))
        loops = drawing(curves(f, ids[0]))
        if loops is None:
            continue
        glyph = dict(gid=GID, kind="kage", loops=loops)
        prediction = infer([glyph], model)[GID]
        delta, meta = solve(glyph, prediction)
        if delta is None:
            continue
        (test,) = validate(root, [(glyph, delta)])
        if list(defects(test)):
            continue
        score = soft(sample(ink, 128), mask(f, ids[0], 128))
        overlaps = [soft(mask(old, g, 128), mask(f, ids[0], 128)) for g in range(GID - 2, GID + 2)]
        if score < 0.985 or max(overlaps) > 0.99:
            raise ValueError("unfaithful or indistinguishable KAGE definition")
        directory = root / "pan/Mincho/MJ" / EDIT
        directory.mkdir(parents=True, exist_ok=True)
        config = dict(
            style="Mincho",
            group="MJ",
            plan=digest(plan),
            gid=GID,
            key=KEY,
            kage=NAME,
            dump=DUMP_SHA,
            history=HISTORY_SHA,
            finish="book+feet+crossbar",
            raster=RAW_SHA,
            model=MODEL_SHA,
            ivd=IVD_SHA,
            trial=[len(ink), alpha, opt, cut],
        )
        stamps = write_edit(directory, [dict(glyph, moves=delta.tolist())], config)
        shutil.copyfile(folder / RAW, directory / RAW)
        store(
            directory / "index.json",
            dict(
                config=config,
                files=stamps,
                method=meta,
                review=test,
                fidelity128=score,
                against_release=overlaps,
            ),
        )
        witness(root, [EDIT])
        print(NAME, "source", score, "vs release", overlaps, meta["method"], flush=True)
        return
    raise ValueError("no validated direct candidate")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("capture")
    c.add_argument("folder", type=Path)
    c.add_argument("dump", type=Path)
    r = sub.add_parser("restore")
    for key in ("root", "folder", "ivd", "model"):
        r.add_argument(key, type=Path)
    opts = vars(p.parse_args())
    {"capture": capture, "restore": restore}[opts.pop("mode")](**opts)
