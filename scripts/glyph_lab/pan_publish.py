"""Bind the reviewed outlines to the public OpenType identities.

These operations have no rendering, training or path editing step. Compare
programs at every GID, not just a visual sample. The archive compiler itself
lives in rebuild.py and needs only fontTools plus the editable source bundle.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont

from pan_codec import UPEM
from pan_family import INPUTS, source_path
from pan_font import JAPANESE, WEIGHTS
from pan_master import REGULAR
from pan_package import guard
from pan_plan import GROUPS, digest, read, store
from rebuild import VARIANTS, build

VERSION = "0.10.0"
REVISION = 0.910
TAG = "bunsen-v" + VERSION
STAMP = 3880915200  # 2026-12-24 UTC, seconds since 1904-01-01
REPOSITORY = "https://github.com/sorane-dev/moji"
NOTICE = "Copyright (c) 2026 moji contributors."
KAGE = "Glyph data: Copyright 2009 GlyphWiki Project."


def identity(style, group):
    if style == "Duo":
        guard(group == "MJ", "Duo adds a separate MJ only")
        return {
            "family": "Bunsen Mincho Duo MJ",
            "localized": "文選明朝 二面版 MJ",
            "prefix": "BunsenMinchoDuoMJ",
            "postscript": "BunsenMinchoDuoMJ-Regular",
            "stem": "BunsenMinchoDuo-MJ",
            "version": "Version " + VERSION,
        }
    guard(style in JAPANESE and group in GROUPS, "unknown public face")
    ps = "Bunsen" + style + group
    return {
        "family": f"Bunsen {style} {group}",
        "localized": f"{JAPANESE[style]} {group}",
        "prefix": ps,
        "postscript": ps + "Regular",
        "stem": f"Bunsen{style}-{group}",
        "version": "Version " + VERSION,
    }


def labels(recipe, copyright, variable):
    fb = FontBuilder(UPEM, isTTF=False)
    name, jp, ps = recipe["family"], recipe["localized"], recipe["prefix"]
    duo = name == "Bunsen Mincho Duo MJ"
    if duo:
        license_text = "IPA Font License Agreement v1.0. See IPA_Font_License_Agreement_v1.0.txt."
        license_url = "https://moji.or.jp/mojikiban/font/"
        description = (
            "Derived from IPAmj Mincho 006.01. See REPLACE.txt and the accompanying source archive."
        )
    else:
        license_text = "This Font Software is licensed under the SIL Open Font License, Version 1.1."
        license_url = "https://openfontlicense.org/"
        description = "See sources.tsv, NOTICE.txt and OFL.txt for provenance and terms."
    fb.setupNameTable(
        {
            0: copyright,
            1: {"en": name, "ja": jp},
            2: "Regular",
            3: "MOJI:" + name + (" VF:" if variable else " Regular:") + recipe["version"],
            4: {"en": name + " Regular", "ja": jp + " Regular"},
            5: recipe["version"],
            6: recipe["postscript"],
            8: "moji contributors",
            10: description,
            11: REPOSITORY,
            13: license_text,
            14: license_url,
        },
        mac=False,
    )
    if variable:
        fb.font["name"].setName(ps, 25, 3, 1, 0x409)
        fb.setupFvar(
            [("wght", 300, 400, 700, "Weight")],
            [
                {
                    "location": {"wght": w},
                    "stylename": style,
                    "postscriptfontname": recipe["postscript"] if w == 400 else ps + "-" + style,
                }
                for w, style in WEIGHTS.items()
            ],
        )
        fb.setupStat(
            [
                {
                    "tag": "wght",
                    "name": "Weight",
                    "ordering": 0,
                    "values": [
                        {"value": w, "name": style, "flags": 2 if w == 400 else 0}
                        for w, style in WEIGHTS.items()
                    ],
                }
            ]
        )
    return {k: fb.font.getTableData(k) for k in (("name", "fvar", "STAT") if variable else ("name",))}


def template(folder, recipe, font, variant, tables, copyright):
    head = font["head"]
    head.fontRevision = REVISION
    head.created = head.modified = STAMP
    head.checkSumAdjustment = 0
    tables["head"] = font.getTableData("head")
    for tag, data in labels(recipe, copyright, variant == "variable").items():
        if tag in tables:
            guard(data == tables[tag], f"changed {tag} references")
        tables[tag] = data
    dest = folder / variant
    dest.mkdir(exist_ok=True, parents=True)
    info = {}
    for tag, data in sorted(tables.items()):
        guard(len(tag) == 4 and tag not in VARIANTS.values(), "not a valid layout template")
        (dest / (tag.encode("ascii").hex() + ".bin")).write_bytes(data)
        info[tag] = sha256(data).hexdigest()
    box = [head.xMin, head.yMin, head.xMax, head.yMax]
    guard(recipe.setdefault("bbox", box) == box, "different bounding boxes")
    recipe.setdefault("tables", {})[variant] = info


def inputs(root, style, group):
    vf = source_path(root, style, group)
    result = {"regular": vf.with_name(vf.name.removesuffix("-VF.otf") + ".otf"), "variable": vf}
    guard(digest(vf) == INPUTS[style, group][0], "variable reference not reviewed")
    guard(digest(result["regular"]) == REGULAR[style, group], "regular reference not reviewed")
    return result


def certify(src, dest, recipe, variant):
    tag = VARIANTS[variant]
    with TTFont(src, lazy=True) as a, TTFont(dest, lazy=True) as b:
        names = a.getGlyphOrder()
        guard(names == b.getGlyphOrder() and len(names) == recipe["count"], "changed glyph order")
        guard(set(a.reader.keys()) == set(b.reader.keys()), "changed OpenType table set")
        for key in set(a.reader.keys()) - {"head", "name", "CFF "}:
            guard(a.reader[key] == b.reader[key], f"unexpected changes in {key}")
        if tag == "CFF ":
            from pan_delta import dictionary

            old, left = dictionary(a, tag, recipe["count"])
            new, right = dictionary(b, tag, recipe["count"])
            for fields in (old, new):
                for key in ("FamilyName", "FullName", "FontName", "version"):
                    fields.pop(key, None)
                fields["font_dictionary"].pop("FontName", None)
            guard(old == new, "different shared font program")
            for i, name in enumerate(names):
                guard(left[name].bytecode == right[name].bytecode, f"different regular glyph {i}")
        guard(
            b["name"].getDebugName(6) == recipe["postscript"]
            and b["name"].getDebugName(5) == recipe["version"]
            and abs(b["head"].fontRevision - REVISION) < 0.00001,
            "wrong public identity",
        )
    print("certified", dest.name, len(names), flush=True)


def compile_ofl(root, masters, pub, style, group):
    folder = masters / style / group
    sources = inputs(root, style, group)
    recipe = identity(style, group)
    recipe.update(
        count=read(folder / "outlines/index.json")["count"], geometry=digest(folder / "outlines/index.json")
    )
    for variant, path in sources.items():
        with TTFont(path, lazy=True, recalcBBoxes=False, recalcTimestamp=False) as f:
            raw = {
                k: f.reader[k] for k in sorted(f.reader.keys()) if k not in {"CFF ", "CFF2", "name", "head"}
            }
            credits = f["name"].getDebugName(0)
            guard("IPAmj" not in credits, "mixed licenses")
            if KAGE not in credits and (style, group) != ("Mincho", "GJ"):
                credits += " " + KAGE
            template(folder, recipe, f, variant, raw, credits)
    dest = pub / style
    store(folder / "recipe.json", recipe)
    recipe["compiled"] = build(folder, dest)
    for variant, src in sources.items():
        target = dest / (recipe["stem"] + ("-VF" if variant == "variable" else "") + ".otf")
        certify(src, target, recipe, variant)
    store(folder / "recipe.json", recipe)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("masters", type=Path)
    p.add_argument("pub", type=Path)
    p.add_argument("style", choices=JAPANESE)
    p.add_argument("group", choices=GROUPS)
    compile_ofl(**vars(p.parse_args()))
