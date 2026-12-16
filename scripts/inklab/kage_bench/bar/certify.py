"""Confirm the selected three-weight family, including both hint policies.

Re-open each full font. Compare byte programs by glyph id after checking
glyph order, all sequence assignments, advances and font coordinates.
Only the three selected programs may differ. Use native FreeType and
real browsers to check actual impression changes at 9 through 18 px.
"""

import argparse
import os
from collections import Counter
from contextlib import ExitStack

import cv2
import freetype as ft
import numpy as np
from playwright.sync_api import sync_playwright
from trial_browser import ink
from trial_prints import NATIVE, SIZES, differences, padded

from . import BASE, FACES, HOME, pack, read, require
from .proof import TTFont, book, difference, glyph, hash_of, sequences
from .route import FORMS, SUB
from .survey import TTF, VOLUMES

DEST = HOME / "checks"
BROWSERS = ("chromium", "firefox", "webkit")
LABELS = ("ttf", "stem-grid", "otf", "auto")


def parts(face, fmt, hinted, volume, constant=False):
    plans = HOME / "constant" if constant else SUB
    suffix = "" if face == "Regular" else "-" + face
    path = BASE / "fonts"
    z = book(face, "original", volume, fmt)
    ref = book(face, "median" if constant else "joint", volume, fmt)
    if constant:
        new = path / ("bar-constant-hints" if hinted else "bar-constant")
    else:
        new = path / ("bar-hints" if hinted else "bar-selected")
    old = (path / "bar-control" / z.name) if hinted else z
    method = "book-bar-fixed" if constant else "book-bar"
    fname = f"{method}{suffix.lower()}-{fmt}.json"
    build = read(new / fname)
    guard = build["finish_plan"]
    selected = read(plans / "reasons.json")
    plan = read(plans / (face + ".json"))
    require(
        selected["plans"][face] == hash_of(plans / (face + ".json")) == guard["sha256"],
        "wrong selection",
    )
    wanted = set(plan["allow"])
    require(wanted == set(selected["chosen"]) and wanted, "different family selections")
    require(
        build["optical"] == plan["optical"] and plan["optical"]["weight"] == face,
        "wrong cut",
    )
    total = sum(v["character_glyph_count"] for v in build["volumes"])
    require(
        (guard["applied"], guard["held"], guard["stale"])
        == (len(wanted), total - len(wanted), 0),
        "plan mismatch",
    )

    def validate(report, actual):
        expected = ["none", "none"]
        if hinted:
            # TTF manifests still record the unused CFF default.
            expected = ["stem-grid" if fmt == "ttf" else "none", "auto"]
        require(
            [report["tt_hinting"], report["cff_hinting"]] == expected,
            "wrong hint flags",
        )
        (item,) = [r for r in report["volumes"] if r["volume_name"] == volume]
        v = item["verification"]
        require(
            v["outline_draw_errors"]
            == v["checked_cmap_failed"]
            == v["checked_ivs_failed"]
            == v["non_finite_coords"]
            == 0,
            "invalid font",
        )
        require(
            item["file_bytes"] == actual.stat().st_size == v["file_bytes"],
            "stale manifest",
        )

    validate(build, new / ref.name)
    if hinted:
        validate(read(old.parent / f"control{suffix.lower()}-{fmt}.json"), old)
    proof = read(HOME / f"proofs/{face}-{fmt}-{volume}.json")
    for p in (ref, z):
        require(hash_of(p) == proof["meta"]["files"][p.name], "stale unhinted proposal")
    target = {}
    for name, d in proof["details"].items():
        if name in wanted:
            u = d["key"][1].split("_")
            require(len(u) == 1, "requires an IVS-specific raster check")
            target[int(u[0].removeprefix("U+"), 16)] = name, d["gid"], d["key"][0]
    return old, new / ref.name, target, proof


def files(face, constant=False):
    for fmt in FORMS:
        for hint in (False, True):
            for volume in VOLUMES:
                label = ("auto" if fmt == "otf" else "stem-grid") if hint else fmt
                a, b, table, proof = parts(face, fmt, hint, volume, constant)
                yield label, volume, a, b, table, proof


def verify(a, b, table, proof, constant=False):
    with ExitStack() as stack:
        left, right = [stack.enter_context(TTFont(p, lazy=True)) for p in (a, b)]
        variants = sequences(left)
        edited = difference(left, right)
        expected = {gid for name, gid, rid in table.values()}
        require(edited == expected, "the set of rebuilt outlines differs")
        for f, mode in [(left, "original"), (right, "median" if constant else "joint")]:
            gs = f.getGlyphSet()
            for cp, (name, gid, rid) in table.items():
                require(variants[(cp, None)] == gid, "wrong printed glyph")
                require(
                    glyph(gs, f, gid) == proof["details"][name]["ink"][mode],
                    "different geometry in selection",
                )
        return {
            "glyphs": len(left.getGlyphOrder()),
            "mapped": len(variants),
            "changed": sorted(edited),
            "files": {p.name: hash_of(p) for p in (a, b)},
        }


def controls(table):
    count = {}
    for volume, entries in table.items():
        with TTFont(HOME / TTF[volume], lazy=True) as ref:
            ids = sequences(ref)
            for code, (name, gid, rid) in entries.items():
                require(ids[(code, None)] == rid, "unexpected reference alias")
                count[code] = padded(
                    HOME / TTF[volume], code, 256, NATIVE | ft.FT_LOAD_NO_HINTING
                )
    return count


def assess(samples, bitmaps, label, table, target, frames):
    for code, (name, gid, rid) in table.items():
        key = name + "/" + label
        output = []
        images = []
        for size in SIZES:
            a, y = frames[0][code, size]
            b, z = frames[1][code, size]
            require(y == z, "baseline")
            item = differences(a, b, target[code], size, y)
            output.append(
                {"size": size, "changed": item["different"], "events": item["changes"]}
            )
            images.append([a.tolist(), b.tolist()])
        require(key not in samples, "duplicate test")
        samples[key] = output
        bitmaps[key] = images


def check_face(face, engine, constant=False):
    plans = HOME / "constant" if constant else SUB
    destination = HOME / "checks-constant" if constant else DEST
    cv2.setNumThreads(1)
    destination.mkdir(exist_ok=True, parents=True)
    jobs = list(files(face, constant))
    target = controls({v: table for _, v, _, _, table, _ in jobs})
    checks = {}
    images = {}
    samples = {}
    with ExitStack() as stack:
        if engine == "freetype":
            version = ".".join(map(str, ft.version()))
        else:
            api = stack.enter_context(sync_playwright())
            app = getattr(api, engine)
            options = {}
            if engine == "chromium":
                options["executable_path"] = os.environ.get(
                    "CHROME", "/usr/bin/google-chrome"
                )
            browser = app.launch(**options)
            stack.callback(browser.close)
            version = browser.version
        for index, (label, volume, a, b, table, proof) in enumerate(jobs):
            key = volume + "/" + label
            if engine == "freetype":
                checks[key] = verify(a, b, table, proof, constant)
                modes = [(label, NATIVE)]
                if label == "ttf":
                    modes.append(
                        ("default", ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_PEDANTIC)
                    )
                for mode, flags in modes:
                    frames = []
                    for path in (a, b):
                        entries = {}
                        for cp in table:
                            for size in SIZES:
                                x, y, width = padded(path, cp, size, flags)
                                require(width == 64 * size, "advance error")
                                entries[cp, size] = x, y
                        frames.append(entries)
                    assess(samples, images, mode, table, target, frames)
            else:
                truth = read(destination / f"{face}-freetype.json")["checks"][key]
                require(
                    truth["files"] == {p.name: hash_of(p) for p in (a, b)},
                    "unverified build",
                )
                page = browser.new_page(device_scale_factor=1, service_workers="block")
                page.route("**/*", lambda route: route.abort())
                page.route(
                    "http://proof.invalid/",
                    lambda route: route.fulfill(
                        body="<!doctype html>", content_type="text/html"
                    ),
                )
                page.goto("http://proof.invalid/")
                frames = []
                digest = []
                # Add a character outside the test set as a negative control.
                extra = 0x65E5 if volume == "MJ" else None
                chars = sorted(table)
                if extra is not None:
                    chars.append(extra)
                for i, path in enumerate((a, b)):
                    f, c = ink(page, path, chars, index * 2 + i)
                    frames.append(f)
                    digest.append(c)
                if extra is not None:
                    require(
                        all(
                            np.array_equal(
                                frames[0][extra, s][0], frames[1][extra, s][0]
                            )
                            for s in SIZES
                        ),
                        "closed control changed",
                    )
                page.close()
                checks[key] = digest
                assess(samples, images, label, table, target, frames)
            print(face, engine, key, "pass", flush=True)
    findings = Counter()
    for key, rows in samples.items():
        for r in rows:
            findings["pairs"] += 1
            findings["different"] += int(bool(r["changed"]))
            for _, kind, _, event in r["events"]:
                findings[kind + "_" + event] += 1
    print(face, engine, dict(findings), flush=True)
    image_path = destination / f"{face}-{engine}-pixels.json"
    image_path.write_text(pack(images) + "\n")
    info = {
        "face": face,
        "engine": engine,
        "version": version,
        "policy": hash_of(plans / (face + ".json")),
        "findings": findings,
        "checks": checks,
        "samples": samples,
        "pixels": hash_of(image_path),
    }
    (destination / f"{face}-{engine}.json").write_text(pack(info) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("face", choices=FACES)
    p.add_argument("engine", choices=(*BROWSERS, "freetype"))
    p.add_argument(
        "--constant",
        action="store_true",
        help="Use the weight-only median on the same three forms",
    )
    a = p.parse_args()
    check_face(a.face, a.engine, a.constant)
