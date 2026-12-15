"""Auditable post-hoc contact check, including the case flagged in the integer font.

Keep the exact result from skia-pathops even when a second implementation
disagrees. An independently re-read CFF program must match the tested points.
"""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from math import floor
from pathlib import Path
from shutil import which
from zipfile import ZipFile

import numpy as np
import pathops
import shapely
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from playwright.sync_api import sync_playwright

from sources import ROOT, hash_of
from tip_audit import decode
from tip_verify import download, inspect_font
from tip_web import OUT


def read(path):
    return json.loads(path.read_text())


def get(path, letter):
    with path.open() as f:
        return next(data for c, data in map(json.loads, f) if c == letter)


def export(o, letter, style, practice=False):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = browser.new_page()
            page.goto(o.page.resolve().as_uri())
            page.wait_for_selector("#workspace", state="visible")
            page.evaluate(
                """async ([letter,style,practice])=>{
              if(!state.protect||!state.soft)throw Error("expected the standard editor");
              await book.need(letter);state.key=style;state.line=letter;
              if(practice){await ensurePractice();state.transfer=true;state.practice=true}
              await chooseGlyph(letter)
            }""",
                [letter, style, practice],
            )
            page.locator("#save").click()
            with ZipFile(BytesIO(download(page, "#zip"))) as archive:
                data = archive.read(next(x for x in archive.namelist() if x.endswith(".otf")))
        finally:
            browser.close()
    inspect_font(data, letter)
    with TTFont(BytesIO(data)) as font:
        p = RecordingPen()
        font.getGlyphSet()[font.getBestCmap()[ord(letter)]].draw(p)
    loops = []
    for op, points in p.value:
        if op == "moveTo":
            loops.append([])
        if op not in ["moveTo", "lineTo", "curveTo", "closePath"]:
            raise ValueError(op)
        loops[-1].append(tuple((x, 880 - y) for x, y in points))
    return loops, sha256(data).hexdigest()


def verify_cff(base, trial, face, letter, loops):
    parts = get(base / "atlas.jsonl", letter)[0][0]
    ends = {i: v for i, k, v, status in get(trial / (face + ".jsonl"), letter) if v}
    for i, ((_, main, *other), prog) in enumerate(zip(parts, loops, strict=True)):
        path = decode(main) + (ends.get(i) or (decode(other[0]) if other else []))[2:]
        path = [floor(x + 0.5) for x in path]
        actual = list(prog[0][0])
        for pts in prog[1:]:
            if pts:
                actual.extend((len(pts), *(v for p in pts for v in p)))
        if actual[-2:] != actual[:2]:
            actual.extend([1, *actual[:2]])
        if path != actual:
            raise ValueError(f"exported CFF ring {i} differs from audit")


def polyline(program, n):
    out = []
    t = (np.arange(n) + 1) / n
    u = 1 - t
    w = np.column_stack((u**3, 3 * u * u * t, 3 * u * t * t, t**3))
    for c in program:
        if len(c) == 1:
            out.append(c[0])
        elif c:
            assert len(c) == 3
            out.extend(w @ np.array([out[-1], *c]))
    p = shapely.Polygon(out)
    if not p.is_valid:
        raise ValueError("invalid polygon")
    return p


def check_nei(o, base):
    face = "KaiseiOpti-Regular"
    letter = "禰"
    trial = base / "locked"
    report = read(trial / (face + ".font.json"))["changes"].get(letter, [])
    loops, stamp = export(o, letter, face)
    verify_cff(base, trial, face, letter, loops)
    # This pair was reported once. Always measure it even on a platform
    # where the path operation may produce a different result.
    levels = [16, 64, 256, 1024, 4096]
    areas = []
    for n in levels:
        u, v = (polyline(loops[i], n) for i in (10, 19))
        areas.append(round(u.intersection(v).area, 7))
    return dict(
        hand=face,
        letter=letter,
        rings=[10, 19],
        export=stamp,
        ringsMatched=len(loops),
        flagged=report,
        segmentsPerCubic=levels,
        polygonIntersection=areas,
        shapely=shapely.__version__,
    )


def summarize(root, policy, label, release, replay, replay_dir=None, glyphs=6355):
    folder = root / label
    meta = {}
    for suffix in ["vector", "font"]:
        details = read(folder / (suffix + ".json"))
        assert len({d["hand"] for d in details}) == 11
        for d in details:
            stem = d["hand"]
            manifest = read(folder / (stem + ".json"))
            assert d["n"] == manifest["n"] == glyphs
            assert d["policy"] == manifest["policy"] == policy
            assert d["integer"] == (suffix == "font")
            assert d["source"] == manifest["sha"] == hash_of(folder / (stem + ".jsonl"))
            if replay:
                # Can certify a newer HTML build by reproducing every arc
                # byte-for-byte without modifying an earlier audit log.
                test = replay_dir if replay_dir is not None else root / ("replay-" + policy)
                check = read(test / (stem + ".json"))
                assert check["page"] == release
                assert check["sha"] == hash_of(test / (stem + ".jsonl")) == d["source"]
            elif manifest["page"] != release:
                raise ValueError("re-run trials on the current page or verify an exact replay")
        totals = {k: sum(d[k] for d in details) for k in ("n", "checked", "skipped", "affected")}
        for k in ("counts", "attempts"):
            totals[k] = sum((Counter(d[k]) for d in details), Counter())
        meta[suffix] = dict(**totals, faces=details)
    assert meta["font"]["attempts"] == meta["vector"]["attempts"]
    return meta


def run(o):
    root = o.root / "nibs"
    release = hash_of(o.page)
    result = dict(
        page=release,
        atlas=hash_of(root / "atlas.jsonl"),
        method="area > 0.25, distinct contour pairs, at least one edited",
        unit="1000 UPM",
        pathops=pathops.__version__,
        plain=summarize(root, "plain", "plain-trials", release, o.verify_replays),
        editor=summarize(root, "editor", "locked", release, o.verify_replays),
        control=check_nei(o, root),
    )
    for key in ("plain", "editor"):
        q = result[key]
        print(key, q["vector"]["affected"], q["font"]["affected"], q["font"]["attempts"])
    print(result["control"])
    o.out.write_text(json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-contacts.json"))
    p.add_argument("--verify-replays", action="store_true")
    run(p.parse_args())
