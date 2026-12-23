"""Recover the complete independent MJ face for Bunsen Mincho Duo.

Inputs are an unmodified upstream archive, a displacement model and the
raster/outline tools. No Bunsen, GJ or Noto outlines enter the MJ face.
Numbering follows the original 61,360 slots, including unencoded alternates.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import freetype as ft
from fontTools.ttLib import TTFont

from pan_direct import MODEL_SHA
from pan_package import guard
from pan_plan import FILES, digest, read, store
from pan_shapes import TRIALS, WIDTH, chunk_read, chunk_write, trace_group
from pan_trace import TRACER

ARCHIVE = "35494e0f2896f38b3f7369a8421a895cea6440a42c0a66ac95eab47d6ed25b68"
TERMS = "IPA_Font_License_Agreement_v1.0.txt"
LICENSE = "4c84dd528ec3044638ec346fc1ee27cd1eb95dfc04cbc6a881b3ca7a7f517e54"
TOTAL = 61360
SPACES = {1, 2, 3, 217, 407, 1590, 1591, 1592, 1593, 1594}
EXTRA = ((900, 0.6, 0.15, 128), (888, 0.6, 0.15, 128), (625, 0.65, 0.15, 128), (512, 0.6, 0.15, 128))


def setup(root, archive):
    guard(digest(archive) == ARCHIVE, "expected unmodified 006.01 archive")
    where = root / "original"
    where.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as z:
        for name, expected in (("ipamjm.ttf", FILES["mj"][1]), (TERMS, LICENSE)):
            f = where / name
            if not f.exists():
                f.write_bytes(z.read(name))
            guard(digest(f) == expected, "modified upstream file")
    source = where / "ipamjm.ttf"
    with TTFont(source, lazy=True) as face:
        names = face.getGlyphOrder()
        guard(len(names) == TOTAL, "unexpected glyph count")
        refs = ft.Face(str(source))
        empty = set()
        for gid in range(TOTAL):
            refs.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
            if not refs.glyph.outline.n_points:
                empty.add(gid)
    guard(empty == SPACES, "unexpected blank set")
    plan = {
        "edition": "duo-mj-00601",
        "archive": ARCHIVE,
        "source": FILES["mj"][1],
        "rows": [
            {"gid": i, "id": name, "ref": i, "source": "mj", "audit": i not in empty}
            for i, name in enumerate(names)
        ],
    }
    dest = root / "pan/plan-MJ.json"
    if dest.exists():
        guard(plan == read(dest), "different plan")
    store(dest, plan)
    print("slots", len(names), "blank", sorted(empty), flush=True)


def paths(root):
    original = root / "original/ipamjm.ttf"
    path = root / "pan/plan-MJ.json"
    plan = read(path)
    guard(
        plan["edition"] == "duo-mj-00601"
        and plan["archive"] == ARCHIVE
        and plan["source"] == digest(original) == FILES["mj"][1]
        and len(plan["rows"]) == TOTAL
        and all(
            r["source"] == "mj" and i == r["gid"] == r["ref"] and r["audit"] == (i not in SPACES)
            for i, r in enumerate(plan["rows"])
        ),
        "non-MJ data in source plan",
    )
    return original, path, plan["rows"]


def capture(batch, face):
    made = {r["gid"]: {"gid": r["gid"], "kind": "space", "loops": []} for r in batch if not r["audit"]}
    for trial in (*TRIALS, *EXTRA):
        todo = [r for r in batch if r["gid"] not in made]
        if not todo:
            break
        for gid, shape in trace_group(todo, {"mj": face}, trial):
            made[gid] = {
                "gid": gid,
                "kind": "bitmap" if gid else "notdef",
                "trace": list(trial),
                "loops": shape,
            }
    missing = [r["gid"] for r in batch if r["gid"] not in made]
    guard(not missing, f"unresolved original glyphs {missing}")
    return [made[r["gid"]] for r in batch]


def trace(root, lane, lanes, start, stop):
    guard(0 <= lane < lanes and start >= 0 and start % WIDTH == 0, "invalid lane")
    original, plan, rows = paths(root)
    face = ft.Face(str(original))
    dest = root / "pan/Mincho/MJ/regular"
    dest.mkdir(exist_ok=True, parents=True)
    cfg = {
        "plan": digest(plan),
        "compiler": digest(TRACER),
        "width": WIDTH,
        "recipe": 1,
        "options": list(map(list, (*TRIALS, *EXTRA))),
    }
    started = monotonic()
    counts = Counter()
    for j in range(start + lane * WIDTH, min(stop, TOTAL), WIDTH * lanes):
        block = dest / f"{j:05}.json.gz"
        batch = rows[j : j + WIDTH]
        if not block.exists():
            chunk_write(block, cfg, capture(batch, face))
        data = chunk_read(block)
        guard(
            data["config"] == cfg and [r["gid"] for r in data["rows"]] == [r["gid"] for r in batch],
            "unverified master block",
        )
        counts.update(r["kind"] for r in data["rows"])
        print(lane, j, dict(counts), round(monotonic() - started, 1), flush=True)


def weights(root, model):
    from pan_predict import run

    guard(digest(model) == MODEL_SHA, "unreviewed model")
    paths(root)
    run(root, "Mincho", "MJ", model, 0, TOTAL, False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("setup")
    p.add_argument("archive", type=Path)
    p = sub.add_parser("trace")
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=TOTAL)
    p = sub.add_parser("weights")
    p.add_argument("model", type=Path)
    args = vars(ap.parse_args())
    {"setup": setup, "trace": trace, "weights": weights}[args.pop("action")](**args)
