"""Validate the drawing kit and publish only explicitly selected artifacts.

Fonts, source bitmaps, annotations and paths to the local data are excluded.
"""

import json
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZipFile

from sources import hash_of

from ..release import copy
from .check import MODES, VOLUMES
from .fonts import DEST, VARIANTS, controls, font
from .grids import DESIGNS
from .page import PAGE
from .port import BASE_PATCH, BINARY, HOME, PIN, PORT, ROOT, ZIP
from .recheck import RESULT as ROUTING
from .report import OUT as STATS
from .wasm import FILE, WEB


def read(path):
    return json.loads(path.read_bytes())


def proof():
    with ZipFile(BASE_PATCH) as base, ZipFile(ZIP) as z:
        for name in ["cargo-1.98.patch", "build-font.patch"]:
            assert base.read(name) == z.read(name)
        assert z.testzip() is None
        diff = z.read("finish.patch")
        for pen in ("book", "wide"):
            assert (HOME / (pen + ".json")).read_bytes() in diff
    sha = hash_of(ZIP)
    for p in (STATS, ROUTING):
        assert read(p)["archive"] == sha
    stats = read(STATS)
    for style, info in stats["training"].items():
        assert info["sha"] == hash_of(HOME / (style + ".json"))
    files = {}
    for name in VARIANTS:
        meta = read(DEST / (name + "-files.json"))
        assert meta["archive"] == sha and meta["binary"] == hash_of(BINARY)
        checks = read(DEST / (name + "-check.json"))
        for v in VOLUMES:
            for m in ("ttf",) if name == "default" else MODES:
                source = font(name, v, m)
                assert hash_of(source) == meta["files"][source.name]["sha"]
                if name == "default":
                    assert hash_of(source) == hash_of(controls(name, v, m))
                if name == "gothic":
                    assert hash_of(source) == hash_of(controls(name, v, m))
        files[name] = {"checks": checks, "exports": meta["files"]}
    order = {}
    for v in VOLUMES:
        for m in MODES:
            row = read(DEST / ("order-" + v + "-" + m + ".json"))
            assert (
                row["inOrder"] == row["checked"] - row["empty"] and not row["samples"]
            )
            assert row["sha"] == [
                hash_of(font(n, v, m)) for n in ("book-light", "book", "book-medium")
            ]
            order[v + "/" + m] = row
    trials = read(DEST / "grids.json")
    assert trials["archive"] == sha
    for name in DESIGNS:
        for mode in MODES:
            assert (
                hash_of(font(name, "GJ", mode)) == trials["hashes"][name + "/" + mode]
            )
    manifest = read(WEB / "provenance.json")
    assert manifest["wasm"] == hash_of(FILE) and manifest["archive"] == sha
    bank = hash_of(HOME / "bank.json")
    suite = read(WEB / "reader.json")
    assert suite["hash"] == manifest["wasm"] and suite["bank"] == bank
    for report in suite["reports"].values():
        report.pop("characters", None)
        assert report["errors"] == []
    for label, n in [("dev", 742), ("held", 4327)]:
        r = read(WEB / (label + "-compare.json"))
        assert r["hash"] == manifest["wasm"] and r["bank"] == bank and r["total"] == n
        for row in r["rows"].values():
            assert row["structure"] == row["decision"] == row["retries"] == 0
            assert row["max"] < 0.010001
        suite[label] = r
    return {
        "schema": "inklab-finish-checks-1",
        "engine": PIN,
        "archive": sha,
        "page": hash_of(PAGE),
        "learning": hash_of(STATS),
        "routing": hash_of(ROUTING),
        "fonts": files,
        "order": order,
        "grids": trials,
        "web": suite,
        "wasm": manifest,
    }


def run(out):
    doc = proof()
    results = DEST / "finish-checks.json"
    results.write_text(
        json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
    for source, name in [
        (PAGE, "finish.html"),
        (ZIP, "kage-finish.zip"),
        (STATS, "finish-learning.json"),
        (ROUTING, "finish-routing.json"),
        (results, results.name),
    ]:
        copy(source, out / name)
    for name in ("finish", "finish-hook", "finish-draft"):
        copy(PORT / "screens" / (name + ".png"), out / (name + ".png"))
    for name in ("book", "wide", "book-log", "wide-log"):
        copy(HOME / (name + ".json"), out / "finish-weights" / (name + ".json"))
    print("studio", doc["page"], "archive", doc["archive"], "checks", hash_of(results))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    run(p.parse_args().out)
