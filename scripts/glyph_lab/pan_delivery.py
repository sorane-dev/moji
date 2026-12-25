"""Validate public OTC or independent Duo OTFs against their real sources."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTFont

from pan_family import normalized
from pan_layout import shape
from pan_package import guard
from pan_plan import FILES, GROUPS, SIZES, digest, reach, read, sources, store, vertical
from pan_publish import REVISION, VERSION, identity


def audit(entry, variable, expected):
    t = entry["font_tables"]
    hygiene = next(axis["metrics"] for axis in entry["axes"] if axis["id"] == "outline_hygiene")
    guard(
        entry["target_count"] == 400
        and t["draw_errors"] == t["hinted_errors"] == 0
        and t["version_str"] == "Version " + VERSION
        and abs(t["font_revision"] - REVISION) < 0.00001
        and t["glyph_count"] == expected
        and t["is_variable"] == variable
        and hygiene["non_finite_glyphs"] == hygiene["open_subpath_glyphs"] == 0
        and entry["overall_score"] >= 50,
        "quality gate failed",
    )
    return entry["overall_score"]


def verify_layout(reference, file, index, count, duo):
    with (
        TTFont(reference, lazy=True, fontNumber=index) as original,
        TTFont(file, lazy=True, fontNumber=index) as new,
    ):
        seq = reach(original)
        extra_keys = {}
        if duo:
            from duo_ivs import extra

            extra_keys = extra(original)
            guard(not (seq.keys() & extra_keys.keys()), "unexpected existing registrations")
        vertical_map = vertical(original)
        guard(seq | extra_keys == reach(new) and vertical_map == vertical(new), "changed layout keys")
        guard(len(new.getGlyphOrder()) == count, "truncated output")
        vertical_subs = len(vertical(new))
    a = hb.Font(hb.Face(hb.Blob.from_file_path(str(reference)), index))
    b = hb.Font(hb.Face(hb.Blob.from_file_path(str(file)), index))
    guard(b.face.upem == 16384 and b.face.glyph_count == count, "wrong HarfBuzz face")
    if duo:
        guard(a.face.upem == 2048, "wrong original")
        for gid in range(count):
            guard(8 * a.get_glyph_h_advance(gid) == b.get_glyph_h_advance(gid), f"advance {gid}")
            guard(8 * a.get_glyph_v_advance(gid) == b.get_glyph_v_advance(gid), f"vertical advance {gid}")
            x, y = a.get_glyph_v_origin(gid)
            xx, yy = b.get_glyph_v_origin(gid)
            guard(abs(8 * x - xx) <= 4 and 8 * y == yy, f"vertical origin {gid}: {x} {y} / {xx} {yy}")
    counts = Counter()
    for key, gid in (seq | extra_keys).items():
        got = b.get_nominal_glyph(*key) if len(key) == 1 else b.get_variation_glyph(*key)
        guard(got == gid, f"unresolved cmap key {key}")
        counts["scalar" if len(key) == 1 else "IVS" if key[1] >= 0xE0100 else "SVS"] += 1
        for ttb in (False, True):
            target = (
                shape(a, list(key), ttb) if key in seq else [vertical_map.get(gid, gid) if ttb else gid]
            )
            guard(target == shape(b, list(key), ttb), f"shaping changed {key} {ttb}")
    n = len(seq) + len(extra_keys)
    return {
        "keys": n,
        "cases": 2 * n,
        "added": len(extra_keys),
        "vertical": vertical_subs,
        "counts": dict(counts),
        "original": digest(reference),
        "harfbuzz": hb.version_string(),
    }


def verify_binary(masters, pub, style, group, variable, reference, index, ots, reports, total):
    duo = style == "Duo"
    meta = read(masters / style / group / "recipe.json")
    name = identity(style, group)
    mode = "variable" if variable else "regular"
    suffix = "-VF" if variable else ""
    path = pub / style / (name["stem"] + suffix + ".otf")
    file = path if duo else pub / style / (f"Bunsen{style}-PanCJK{suffix}.otc")
    key = digest(path)
    guard(key == meta["compiled"][mode], "public OTF mismatch")
    with TTFont(file, lazy=True, fontNumber=index) as face, TTFont(path, lazy=True) as source:
        guard(set(face.reader.keys()) == set(source.reader.keys()), "unexpected sfnt table set")
        for tag in sorted(source.reader.keys()):
            guard(
                normalized(tag, source.reader[tag]) == normalized(tag, face.reader[tag]),
                f"changed table {tag}",
            )
        names = face["name"]
        guard(
            names.getDebugName(6) == name["postscript"]
            and names.getDebugName(5) == name["version"]
            and names.getDebugName(1) == name["family"]
            and names.getName(1, 3, 1, 0x411).toUnicode() == name["localized"],
            "incorrect names",
        )
        guard(("IPA Font License" if duo else "SIL Open Font License") in names.getDebugName(13), "terms")
        for row in names.names:
            if row.nameID in (0, 13, 14) or (duo and row.nameID == 10):
                continue
            guard(
                not any(
                    token in row.toUnicode()
                    for token in ("IPA", "GJMincho", "GJ明朝", "Source Han", "Proof", "Study", "試作")
                ),
                "foreign names",
            )
        if not variable:
            top = face["CFF "].cff.topDictIndex[0]
            guard(top.FontName == name["postscript"] and top.FamilyName == name["family"], "CFF names")
        guard(face["OS/2"].achVendID == "MOJI" and not face["OS/2"].fsType, "embedding restricted")
    with TemporaryDirectory() as tmp:
        args = [ots, file, Path(tmp) / "sanitized.otf"]
        if not duo:
            args.append(str(index))
        subprocess.run(args, check=True)
    probe = ft.Face(str(file), index=index)
    guard(
        probe.num_faces == (1 if duo else 3)
        and probe.family_name.decode() == name["family"]
        and probe.num_glyphs == total,
        "FreeType face mismatch",
    )
    for w in (300, 400, 531, 700) if variable else (400,):
        if variable:
            probe.set_var_design_coords([w])
        probe.load_glyph(total - 1, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING)
        guard(probe.glyph.outline.n_points > 0, "empty last slot")
    label = style.lower() + ("-vf_" if variable else "-static_") + group.lower()
    score = audit(read(reports / (label + ".json")), variable, total)
    layout = verify_layout(reference, file, index, total, duo)
    sha = digest(file)
    store(
        reports / "verified" / (label + ".json"),
        {
            "file": file.name,
            "sha256": sha,
            "single": key,
            "index": index,
            "count": total,
            "layout": layout,
            "score": score,
            "ots": "passed",
            "version": name["version"],
        },
    )
    print("verified", file.name, group, total, layout["cases"], round(score, 3), flush=True)


def verify_gj_file(masters, pub, reports, ots, variable):
    """Duo ships the already validated Mincho GJ component outside the OTC."""
    label = "vf" if variable else "static"
    item = read(reports / "verified" / f"mincho-{label}_gj.json")
    spec = read(masters / "Mincho/GJ/recipe.json")
    path = pub / "Mincho" / (spec["stem"] + ("-VF" if variable else "") + ".otf")
    sha = digest(path)
    guard(
        sha == item["single"] == spec["compiled"]["variable" if variable else "regular"]
        and digest(pub / "Mincho" / item["file"]) == item["sha256"]
        and item["count"] == SIZES[1]
        and item["ots"] == "passed",
        "mismatched GJ component",
    )
    with TemporaryDirectory() as tmp:
        subprocess.run([ots, path, Path(tmp) / "sanitized.otf"], check=True)
    probe = ft.Face(str(path))
    guard(
        probe.num_faces == 1
        and probe.num_glyphs == item["count"]
        and probe.family_name.decode() == spec["family"],
        "standalone GJ mismatch",
    )
    item.update(file=path.name, sha256=sha, index=0)
    store(reports / "verified" / f"duo-{label}_gj.json", item)
    print("verified", path.name, "standalone", item["count"], flush=True)


def run(root, masters, pub, reports, ots, style):
    if style == "Duo":
        from duo_master import TOTAL, paths

        original = paths(root)[0]
        faces = [("MJ", TOTAL)]
    else:
        original = sources(root)[style]
        guard(digest(original) == FILES[style][1], "wrong public source")
        faces = list(zip(GROUPS, SIZES, strict=True))
    for variable in (False, True):
        for i, (group, count) in enumerate(faces):
            verify_binary(masters, pub, style, group, variable, original, i, ots, reports, count)
        if style == "Duo":
            verify_gj_file(masters, pub, reports, ots, variable)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("root", "masters", "pub", "reports", "ots"):
        p.add_argument(field, type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic", "Duo"])
    run(**vars(p.parse_args()))
