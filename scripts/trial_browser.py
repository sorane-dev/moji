#!/usr/bin/env python3
"""Read the very same 48 complete GJ volumes in a browser at integer ppem.

No public listener, uploads, installed GJ font or network required. Playwright
intercepts requests for exactly one volume at a time. Check recognizable ink
and a 256 px comparison against FreeType for every loaded trial + control.
"""

import argparse
import base64
import logging
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from finish_plan import read, require, save
from playwright.sync_api import sync_playwright
from trial_catalog import CAT, FACES, HANDS, PATCHES, hashfile
from trial_prints import (
    COVER,
    NATIVE,
    SIZES,
    check_input,
    differences,
    open_volumes,
    padded,
)

LARGE = 256
TESTS = (*SIZES, LARGE)
DRAW = """
async args => {
 const name="Proof"+args.n;
 const data=await (await fetch(args.url)).arrayBuffer();
 const face=await new FontFace(name, data).load();
 if(face.status!=="loaded") throw Error("bad font");
 document.fonts.add(face);
 const c=document.createElement('canvas'), g=c.getContext('2d',{willReadFrequently:true});
 const out=[];
 for(const [size,y] of args.runs){
   c.height=c.width=size+6;
   g.font=size+"px "+name;
   g.textBaseline="alphabetic";
   for(const cp of args.chars) {
     const t=String.fromCodePoint(cp);
     if(!document.fonts.check(g.font,t) || Math.abs(g.measureText(t).width-size)>0.01)
        throw Error('missing '+cp);
     g.clearRect(0,0,c.width,c.height);
     g.fillText(t,3,y);
     const a=g.getImageData(0,0,c.width,c.height).data;
     let bytes='';
     for(let i=3;i<a.length;i+=4) bytes+=String.fromCharCode(a[i]);
     out.push(btoa(bytes));
   }
 }
 document.fonts.delete(face);
 return out;
}
"""


def ink(page, path, chars, serial):
    url = f"http://proof.invalid/face{serial}"
    page.route(
        url,
        lambda route: route.fulfill(path=path, content_type="application/octet-stream"),
        times=1,
    )
    face = ft.Face(str(path))
    runs = [[s, round(s * face.ascender / face.units_per_EM) + 3] for s in TESTS]
    data = page.evaluate(DRAW, {"url": url, "chars": chars, "n": serial, "runs": runs})
    frames = {}
    digest = sha256()
    require(len(data) == len(TESTS) * len(chars), "incomplete sizes")
    similarity = []
    for index, payload in enumerate(data):
        code = chars[index % len(chars)]
        size, baseline = runs[index // len(chars)]
        bitmap = base64.b64decode(payload, validate=True)
        a = np.frombuffer(bitmap, np.uint8).reshape((size + 6,) * 2)
        require(
            a.max() > 50 and a[[0, -1]].max() == 0 and a[:, [0, -1]].max() == 0,
            "blank or clipped",
        )
        if size == LARGE:
            b, y, _ = padded(path, code, size, NATIVE | ft.FT_LOAD_NO_HINTING)
            overlap = float(np.minimum(a, b).sum() / np.maximum(a, b).sum())
            require(
                y == baseline and overlap > 0.85,
                f"face or baseline mismatch {path.name}, {code:x}: {overlap}",
            )
            similarity.append(overlap)
        else:
            digest.update(bitmap)
            frames[code, size] = (a, baseline)
    return frames, {"ink": digest.hexdigest(), "check": min(similarity)}


def examine(browser, folder, trials, table, reference, strips=None):
    page = browser.new_page(device_scale_factor=1, service_workers="block")
    page.route("**/*", lambda route: route.abort())
    page.route(
        "http://proof.invalid/",
        lambda route: route.fulfill(body="<!doctype html>", content_type="text/html"),
    )
    page.goto("http://proof.invalid/")
    keys = {row["id"]: row["batch"] for row in table["cases"]}
    require(
        keys
        == {
            case["change"]["id"]: tag
            for tag, trial in trials.items()
            for case in trial.values()
        },
        "wrong trial",
    )
    chars = sorted({code for trial in trials.values() for code in trial})
    targets = {
        c: padded(reference, c, 256, NATIVE | ft.FT_LOAD_NO_HINTING) for c in chars
    }
    results = {k: {"changes": [], "different": {}} for k in keys}
    controls = {}
    serial = 0
    for hand in HANDS:
        for label in FACES:
            key = hand + "/" + label
            paths, hashes, common = open_volumes(
                folder, [0, *trials], hand, label, table["inputs"]["acgjm"]
            )
            require(
                common == table["inputs"] and hashes == table["prints"][key]["files"],
                "different volumes",
            )
            frames = []
            controls[key] = []
            for path in paths:
                serial += 1
                pictures, control = ink(page, path, chars, serial)
                controls[key].append(control)
                if strips is not None:
                    raw = b"".join(image.tobytes() for image, _ in pictures.values())
                    require(
                        sha256(raw).hexdigest() == control["ink"], "different order"
                    )
                    strips[f"{hand}-{label}-{len(frames)}"] = np.frombuffer(
                        raw, np.uint8
                    )
                frames.append(pictures)
            n = 0
            for tag, trial in trials.items():
                for code in chars:
                    for size in SIZES:
                        a, old = frames[0][code, size]
                        b, y = frames[tag][code, size]
                        require(old == y, "baseline drift")
                        if code not in trial:
                            require(np.array_equal(a, b), "unrelated character changed")
                            continue
                        uid = trial[code]["change"]["id"]
                        data = results[uid]
                        row = differences(a, b, targets[code], size, y)
                        if row["different"]:
                            data["different"].setdefault(key, []).append(size)
                            n += 1
                        data["changes"].extend(
                            [key, size, *event] for event in row["changes"]
                        )
            print(key, "changed", n, "of", len(keys) * len(SIZES))
    require(any(r["different"] for r in results.values()), "empty positive control")
    for uid, record in results.items():
        print(
            uid[:17],
            sum(map(len, record["different"].values())),
            Counter(e[-1] for e in record["changes"]),
        )
    return {"browser": browser.version, "controls": controls, "cases": results}


def run(a):
    cv2.setNumThreads(1)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    require(not a.output.exists(), "choose new output")
    if a.plates:
        require(
            a.plates != a.output and not a.plates.exists(), "choose new proof paths"
        )
    ink_strips = {} if a.plates else None
    trials = check_input(a.folder, a.catalog, a.edits, a.patches)
    table = read(a.table)
    require(
        table["review_only"] is True
        and table["edits"] == hashfile(a.edits)
        and table["inputs"]["acgjm"] == hashfile(a.reference)
        and list(table["freetype"]) == list(ft.version())
        and table["levels"] == list(COVER)
        and table["sizes"] == list(SIZES),
        "recompute trial",
    )
    with TemporaryDirectory() as parent, sync_playwright() as p:
        with ZipFile(a.reference) as z:
            (entry,) = [s for s in z.namelist() if s.split("/")[-1] == "acgjm.ttf"]
            ref = Path(parent) / "original.ttf"
            ref.write_bytes(z.read(entry))
        browser = getattr(p, a.engine).launch(executable_path=a.executable)
        try:
            result = examine(browser, a.folder, trials, table, ref, ink_strips)
        finally:
            browser.close()
    if ink_strips:
        with a.plates.open("xb") as f:
            np.savez_compressed(f, **ink_strips)
    save(
        a.output,
        {
            "review_only": True,
            "engine": a.engine,
            "table": hashfile(a.table),
            "checkSize": LARGE,
            "codepoints": sorted({c for t in trials.values() for c in t}),
            **result,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("edits", "folder", "reference", "table", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("--catalog", type=Path, default=CAT)
    p.add_argument("--patches", type=Path, default=PATCHES)
    p.add_argument(
        "--engine", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    p.add_argument("--executable", type=Path)
    p.add_argument(
        "--plates",
        type=Path,
        help="save trial volume ink (no reference) for the proof reader",
    )
    run(p.parse_args())
