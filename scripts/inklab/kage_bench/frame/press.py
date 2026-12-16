"""Portable side-by-side 9–18 ppem impressions from the complete trial fonts.

Package the candidate (not reference) outlines and browser impressions only.
Companion CLI scripts in feat/kage-proof must be available on PYTHONPATH.
"""

import argparse
import base64
import gzip
import json
import logging
from pathlib import Path

import freetype as ft
import numpy as np
from sources import hash_of
from trial_catalog import CAT, FACES, HANDS, PATCHES
from trial_plate import glyph, paths, strip
from trial_prints import NATIVE, SIZES, padded
from trial_review import ENGINES, draft, evidence, priority

from .atlas import check
from .workshop import FOCUS, OUT, WEB

LABELS = {
    "GJ006562": ("縦画を1縮める", "1.5縮める"),
    "GJ006632": ("横画を1.5伸ばす", "両端と長さを変える"),
    "GJ006127": ("横画を1伸ばす", "1.5伸ばす"),
    "GJ006644": ("両端を変える", "位置も変える"),
    "GJ006613": ("両端と長さを変える",),
    "GJ008371": ("横画を1.5伸ばす",),
    "GJ003737": ("始筆と位置を変える",),
}


def b64(value):
    return base64.b64encode(value).decode("ascii")


def describe(key):
    focus, title, note = FOCUS[key]
    if key == "GJ006562":
        focus = [30, 125, 60]
        title = "縦画の先を、あと0.5だけ縮めると"
        note = "下の囲みの左足は、どちらの案でも横画から離れます。中太のTTFを12pxで比べると、右端の案では上の「羽」まで動きます。"
    if key == "GJ006127":
        focus = [80, 63, 48]
        title = "左端をどこまで伸ばすか"
        note = "字の中央の短い横画です。ゴシックのすき間が埋まるか、明朝の中でつぶれる場所がないかを見ます。"
    return {"focus": focus, "title": title, "note": note}


def package(repo, root, folder):
    catalog = repo / CAT
    data, proof, web = evidence(folder, catalog, repo / PATCHES)
    check(proof["freetype"] == list(ft.version()), "different FreeType")
    cases = {}
    for key in LABELS:
        cases[key] = {**describe(key), "items": [{"label": "元の原稿"}]}
    flags = {r["id"]: r for r in priority(proof, web)}
    for row in proof["cases"]:
        uid = row["id"]
        rec = data[uid]
        c = rec["change"]
        key = c["figure"]
        group = cases[key]
        tag = row["batch"]
        check(len(group["items"]) == tag, "unordered proof")
        for k in ("cp", "before", "entry"):
            check(group.setdefault(k, c[k]) == c[k], "different original")
        obj = draft(catalog, rec, flags[uid], folder / "table.json")
        events = {
            engine: result["cases"][uid]["changes"] for engine, result in web.items()
        }
        events["native"] = []
        events["auto"] = []
        for hand, control in row["hands"].items():
            for face, *event in control["events"]:
                auto = face == "default"
                events["auto" if auto else "native"].append(
                    [hand + ("/ttf" if auto else "/" + face), *event]
                )
        group["items"].append(
            {
                "label": LABELS[key][tag - 1],
                "id": uid,
                "after": c["after"],
                "url": obj["url"],
                "via": [row["source"] for row in rec["evidence"]],
                "events": events,
                "loss": flags[uid]["loss"],
                "flags": flags[uid]["flags"],
                "confirmed": sorted({face for face, _ in rec["stable"]}),
            }
        )
    check(
        all(len(v["items"]) == len(LABELS[k]) + 1 for k, v in cases.items()),
        "missing edit",
    )
    aliases = {}
    images = {}
    for engine in ENGINES:
        ds = web[engine]
        same = next((k for k in images if web[k]["controls"] == ds["controls"]), None)
        if same:
            check(ds["cases"] == web[same]["cases"], "different events")
            aliases[engine] = same
            continue
        store = {}
        with np.load(root / (engine + ".npz"), allow_pickle=False) as files:
            for form, v in ds["controls"].items():
                h, label = form.split("/")
                for i in range(len(v)):
                    strip(files, ds, h, label, i)
                    store[form + "/" + str(i)] = b64(
                        files[f"{h}-{label}-{i}"].tobytes()
                    )
        images[engine] = store
    check(next(iter(images)) == "chromium", "missing primary browser")
    glyphs = {}
    extra = {"native": {}, "auto": {}}
    points = web["chromium"]["codepoints"]
    check(
        set(points) == {int(v["cp"].removeprefix("U+"), 16) for v in cases.values()},
        "different repertoire",
    )
    for h in HANDS:
        for label in FACES:
            for i, path in enumerate(paths(root / "alternatives", proof, h, label)):
                key = f"{h}/{label}/{i}"
                for g, v in cases.items():
                    if i >= len(v["items"]):
                        continue
                    d = glyph(path, "gj" + g[2:], int(v["cp"].removeprefix("U+"), 16))
                    item = f"{g}/{h}/{FACES[label][0]}/{i}"
                    check(glyphs.setdefault(item, d) == d, "hints affected the drawing")
                for mode, opts in [
                    ("native", NATIVE),
                    ("auto", ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_PEDANTIC),
                ]:
                    if mode == "auto" and label != "ttf":
                        continue
                    extra[mode][key] = b64(
                        b"".join(
                            padded(path, code, size, opts)[0].tobytes()
                            for size in SIZES
                            for code in points
                        )
                    )
    return {
        "cases": cases,
        "forms": glyphs,
        "images": {**images, **extra},
        "codes": points,
        "aliases": aliases,
        "sha256": hash_of(folder / "table.json"),
        "versions": {k: v["browser"] for k, v in web.items()},
        "ft": ".".join(map(str, ft.version())),
    }


def write(data, out):
    value = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    packed = b64(gzip.compress(value, compresslevel=8, mtime=0))
    html = (WEB / "press.html").read_text()
    program = (WEB / "press.js").read_text()
    check(
        program.count("/*PRINTS*/") == 1 and "</script" not in program.lower(),
        "missing marker",
    )
    for token, replace in [
        ("/*SCRIPT*/", program.replace("/*PRINTS*/", packed)),
        ("/*STYLE*/", (WEB / "press.css").read_text()),
    ]:
        check(html.count(token) == 1, "template")
        html = html.replace(token, replace)
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(html)
    print(out.name, len(value), len(html.encode()), hash_of(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path)
    p.add_argument("trial", type=Path)
    p.add_argument("--out", type=Path, default=OUT / "press.html")
    p.add_argument("--reuse", action="store_true")
    p.add_argument(
        "--evidence",
        type=Path,
        help="matching trial reports, default is the checked-in set",
    )
    args = p.parse_args()
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    cache = args.trial / "bundle.json"
    where = args.evidence or args.repo / "docs/trial-catalog"
    if args.reuse:
        bundle = json.loads(cache.read_bytes())
        check(
            bundle["sha256"] == hash_of(where / "table.json"),
            "different proof",
        )
    else:
        bundle = package(args.repo, args.trial, where)
        cache.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False))
    write(bundle, args.out)
