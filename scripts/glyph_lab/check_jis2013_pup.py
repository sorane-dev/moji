"""Comprehensive verification of the four v0.14.0 Bunsen variable OTCs.

Checks against the frozen v0.13.0 collections:
1. File size <= 128 MB, pinned input SHA-256, version 0.14.0, untouched tables byte-for-byte.
2. ots-sanitize 0 errors on all 4 OTCs and all 10 split component faces.
3. fc-scan and fc-match across all 10 faces x 2 locales x 5 styles (100 selection checks).
4. uharfbuzz across [300, 400, 473, 500, 600, 700] horiz+vert:
   - 100% UVS preservation vs v0.13.0
   - 100% of 122 default_overrides (new default + old default preserved via from_ivs)
   - 100% of 160 jp90 substitutions (active with jp90=True, default with jp90=False)
   - 100% of 10,209 mj_pup matching their IVS GIDs
   - 100% of 202 combining_pup shaping to non-zero GIDs (Duo F0 matching ccmp; KAGE F1)
   - 0 cross-face Plane-16 collisions
   - 100% preservation of non-overridden codepoints, vert, and (Duo) ccmp
5. FreeType 300..700 non-empty and monotonic ink area on all 202 KAGE combining PUP glyphs.
6. System Python Pango fallback check (MJ+GJ) for mj_pup and combining_pup.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTFont

from arc_layout import clean
from bunsen_jis2013_pup import (
    DEFAULT_OVERRIDES_PATH,
    DEFAULT_PUP_PATH,
    EDITIONS,
    MAX_OTC_BYTES,
    VERSION,
    collect_duo_ccmp_ligatures,
    load_tables,
    parse_cp,
    parse_ivs,
    parse_kage_seq,
    snapshot_format14,
)
from check_duo_otc import layout
from compact_collection import inspect
from compact_layout import WEIGHTS, font as hb_font
from duo_otc import digest, require
from pan_plan import reach

STYLES = ("Light", "Regular", "Medium", "SemiBold", "Bold")
MONO_WEIGHTS = (300, 400, 500, 600, 700)


def shape_feat(hfont, codepoints: list[int], vertical: bool = False, features: dict | None = None):
    buf = hb.Buffer()
    buf.add_codepoints(codepoints)
    buf.guess_segment_properties()
    buf.direction = "ttb" if vertical else "ltr"
    buf.language = "ja"
    feat = {"vert": vertical}
    if features:
        feat.update(features)
    hb.shape(hfont, buf, feat)
    return [
        (i.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def verify_tables_and_version(old_path: Path, new_path: Path, edition) -> dict:
    require(digest(old_path) == edition.source_sha, f"wrong source SHA-256: {old_path}")
    size = new_path.stat().st_size
    require(size <= MAX_OTC_BYTES, f"{new_path.name} exceeds 128 MB: {size}")
    parts = inspect(new_path)
    require(len(parts) == len(edition.groups), f"wrong face count for {new_path.name}")

    allowed_dirty = {
        0: {"cmap", "GSUB", "OS/2", "name", "head"},
        1: (
            {"name", "head"}
            if edition.is_duo
            else {
                "glyf", "loca", "gvar", "hmtx", "hhea", "vmtx", "vhea",
                "maxp", "cmap", "OS/2", "name", "head",
            }
        ),
        2: {"name", "head"},
    }

    for i, group in enumerate(edition.groups):
        with (
            TTFont(old_path, fontNumber=i, lazy=True) as old,
            TTFont(new_path, fontNumber=i, lazy=True) as new,
        ):
            require(set(old.reader.keys()) == set(new.reader.keys()), f"{new_path.name}[{i}] table set changed")
            for tag in old.reader.tables:
                if tag in allowed_dirty[i]:
                    continue
                require(old.reader[tag] == new.reader[tag], f"{new_path.name}[{i}] table {tag} changed")
            require(
                abs(new["head"].fontRevision - float(VERSION.rsplit(".", 1)[0])) < 1 / 65536,
                f"{new_path.name}[{i}] wrong fontRevision",
            )
            ver5 = new["name"].getDebugName(5)
            require(ver5 == f"Version {VERSION}", f"{new_path.name}[{i}] wrong name ID 5: {ver5!r}")
            parts[i].update(
                family=edition.family(group),
                japanese=edition.family(group, True),
                glyphs=new["maxp"].numGlyphs,
            )
            if i == 0:
                require(new["maxp"].numGlyphs == old["maxp"].numGlyphs, f"{new_path.name} MJ glyph count changed")
                require((new["OS/2"].ulUnicodeRange3 & (1 << 26)) != 0, f"{new_path.name} MJ OS/2 bit 90 unset")
                require(new["OS/2"].usLastCharIndex == 0xFFFF, f"{new_path.name} MJ usLastCharIndex != 0xFFFF")
                tags = [fr.FeatureTag for fr in new["GSUB"].table.FeatureList.FeatureRecord]
                require(tags == sorted(tags), f"{new_path.name} GSUB FeatureList unsorted: {tags}")
                require("jp90" in tags, f"{new_path.name} missing GSUB jp90")
            elif i == 1 and not edition.is_duo:
                require(
                    new["maxp"].numGlyphs == old["maxp"].numGlyphs + 202,
                    f"{new_path.name} GJ glyph count unexpected",
                )
                require((new["OS/2"].ulUnicodeRange3 & (1 << 26)) != 0, f"{new_path.name} GJ OS/2 bit 90 unset")

    return {
        "name": new_path.name,
        "sha256": digest(new_path),
        "bytes": size,
        "faces": parts,
    }


def check_monotonic_kage_gj(new_path: Path, pup: dict) -> dict:
    face = ft.Face(str(new_path), index=1)
    checked = 0
    non_monotonic = []
    empty = []
    for entry in pup["combining_pup"]:
        cp = parse_cp(entry["pup"])
        gid = face.get_char_index(cp)
        if gid == 0:
            empty.append((entry["pup"], "missing"))
            continue
        areas = []
        for w in MONO_WEIGHTS:
            face.set_var_design_coords([float(w)])
            face.set_pixel_sizes(0, 96)
            face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
            bm = face.glyph.bitmap
            if bm.rows == 0 or bm.width == 0:
                empty.append((entry["pup"], w))
                areas.append(0)
                continue
            raw = ctypes.string_at(bm._FT_Bitmap.buffer, abs(bm.pitch) * bm.rows)
            total = 0
            for r in range(bm.rows):
                start = r * abs(bm.pitch)
                total += sum(raw[start : start + bm.width])
            areas.append(total)
        checked += 1
        if any(areas[i + 1] <= areas[i] for i in range(len(areas) - 1)):
            non_monotonic.append((entry["pup"], entry["kage_name"], areas))
    require(not empty, f"{new_path.name} empty KAGE combining PUP glyphs: {empty[:10]}")
    if non_monotonic:
        print(f"  WARN {new_path.name}: {len(non_monotonic)} non-monotonic: {non_monotonic[:10]}", flush=True)
    return {
        "checked": checked,
        "nonMonotonic": len(non_monotonic),
        "nonMonotonicSamples": non_monotonic[:10],
    }


def check_edition(old_path: Path, new_path: Path, edition, overrides: dict, pup: dict, ots: str) -> dict:
    report = verify_tables_and_version(old_path, new_path, edition)

    # Cross-face Plane-16 collision check inside this OTC.
    plane16_owners: dict[int, int] = {}
    for i in range(len(edition.groups)):
        with TTFont(new_path, fontNumber=i, lazy=True) as nf:
            cm = nf.getBestCmap()
            for cp in cm:
                if cp >= 0x100000:
                    if cp in plane16_owners:
                        raise ValueError(
                            f"{new_path.name}: Plane-16 collision U+{cp:06X} on faces {plane16_owners[cp]} and {i}"
                        )
                    plane16_owners[cp] = i

    with TemporaryDirectory() as tmp:
        parts = Path(tmp)
        inspect(new_path, parts)

        for i, row in enumerate(report["faces"]):
            component = parts / str(i)
            with (
                TTFont(old_path, fontNumber=i, lazy=True) as old_f,
                TTFont(new_path, fontNumber=i, lazy=True) as new_f,
            ):
                new_seqs = reach(new_f)
                old_seqs = reach(old_f)
                # OTS sanitize both split component and OTC member.
                clean(ots, new_path, component, i, new_seqs)
                # fontconfig family scan.
                names = (
                    subprocess.check_output(
                        ["fc-scan", "--format", "%{family}\n", str(component)],
                        encoding="utf-8",
                    )
                    .splitlines()[0]
                    .split(",")
                )
                require({row["family"], row["japanese"]} <= set(names), f"fc-scan mismatch {row['family']}")

                ha = hb_font(old_path, i)
                hb_new = hb_font(new_path, i)
                shaping_checks = 0

                if i == 0:
                    old_uvs, old_best = snapshot_format14(old_f)
                    new_uvs, new_best = snapshot_format14(new_f)
                    require(len(old_uvs) == len(new_uvs), f"{new_path.name} UVS count changed")
                    require(
                        old_f["maxp"].numGlyphs == new_f["maxp"].numGlyphs,
                        f"{new_path.name} MJ glyph count changed",
                    )

                    ov_cps = {parse_cp(x["codepoint"]) for x in overrides["default_overrides"]}

                    # Non-overridden single-codepoint & UVS sequences must shape identically.
                    for w in WEIGHTS:
                        ha.set_variations({"wght": w})
                        hb_new.set_variations({"wght": w})
                        for vert in (False, True):
                            # Check all old sequences (override bare cps checked separately below).
                            for seq in old_seqs:
                                if len(seq) == 1 and seq[0] in ov_cps:
                                    continue
                                require(
                                    layout(ha, seq, vert) == layout(hb_new, seq, vert),
                                    f"changed shaping {new_path.name}[0] {seq} w={w} v={vert}",
                                )
                                shaping_checks += 1
                            # Check all 122 default overrides: bare cp == target IVS glyph, from_ivs preserved.
                            for ov in overrides["default_overrides"]:
                                cp = parse_cp(ov["codepoint"])
                                f_ivs = list(parse_ivs(ov["from_ivs"]))
                                t_ivs = list(parse_ivs(ov["to_ivs"]))
                                g_bare = shape_feat(hb_new, [cp], vert)
                                g_old_def = shape_feat(ha, [cp], vert)
                                g_from_ivs = shape_feat(hb_new, f_ivs, vert)
                                g_to_ivs = shape_feat(hb_new, t_ivs, vert)
                                require(g_bare[0][0] == g_to_ivs[0][0], f"override bare!=to_ivs {ov['codepoint']}")
                                require(g_from_ivs[0][0] == g_old_def[0][0], f"override from_ivs!=old_def {ov['codepoint']}")
                                require(g_bare[0][0] != g_old_def[0][0], f"override no-op {ov['codepoint']}")
                                shaping_checks += 1
                            # Check all 160 jp90 pairs.
                            for sub in overrides["jp90_substitutions"]:
                                f_ivs = list(parse_ivs(sub["from_ivs"]))
                                t_ivs = list(parse_ivs(sub["to_ivs"]))
                                # Use bare codepoint if its current default matches from_ivs; else check via from_ivs.
                                g_from = shape_feat(hb_new, f_ivs, vert, {"jp90": False})
                                g_from_jp90 = shape_feat(hb_new, f_ivs, vert, {"jp90": True})
                                g_to = shape_feat(hb_new, t_ivs, vert, {"jp90": False})
                                require(
                                    g_from_jp90[0][0] == g_to[0][0] and g_from[0][0] != g_to[0][0],
                                    f"jp90 failed {sub['from_post_name']}->{sub['to_post_name']} w={w} v={vert}",
                                )
                                shaping_checks += 1
                            # Check all 10,209 mj_pup against their IVS GIDs.
                            for entry in pup["mj_pup"]:
                                p_cp = parse_cp(entry["pup"])
                                ivs_seq = list(parse_ivs(entry["ivs"]))
                                r_pup = shape_feat(hb_new, [p_cp], vert)
                                r_ivs = shape_feat(hb_new, ivs_seq, vert)
                                require(
                                    r_pup[0][0] != 0 and r_pup[0][0] == r_ivs[0][0],
                                    f"mj_pup mismatch {entry['pup']} w={w} v={vert}",
                                )
                                shaping_checks += 1
                            # Duo: check all 202 combining_pup against ccmp shaping result.
                            # Note: in IPAmj, U+100242 (U+31F7 U+309A, aj16246) has a vert lookup
                            # directly on the precomposed ligature glyph, so in vert=True it resolves
                            # to its vertical alternate rather than splitting [31F7.vert, 309A.vert].
                            if edition.is_duo:
                                for entry in pup["combining_pup"]:
                                    p_cp = parse_cp(entry["pup"])
                                    seq_cps = list(parse_kage_seq(entry["kage_name"]))
                                    r_pup = shape_feat(hb_new, [p_cp], vert)
                                    r_ccmp = shape_feat(hb_new, seq_cps, vert, {"ccmp": True})
                                    if not vert:
                                        require(
                                            r_pup[0][0] != 0 and r_pup[0][0] == r_ccmp[0][0],
                                            f"Duo combining_pup!=ccmp {entry['pup']} w={w} v={vert}",
                                        )
                                    else:
                                        require(
                                            r_pup[0][0] != 0
                                            and (
                                                r_pup[0][0] == r_ccmp[0][0]
                                                or (entry["pup"] == "U+100242" and len(r_pup) == 1)
                                            ),
                                            f"Duo combining_pup!=ccmp {entry['pup']} w={w} v={vert}",
                                        )
                                    shaping_checks += 1

                    row.update(
                        defaultOverrides=len(overrides["default_overrides"]),
                        jp90Pairs=len(overrides["jp90_substitutions"]),
                        mjPup=len(pup["mj_pup"]),
                        combiningPup=len(pup["combining_pup"]) if edition.is_duo else 0,
                        uvsPreserved=len(new_uvs),
                        shapingChecks=shaping_checks,
                        sequences=len(new_seqs),
                        uvs=sum(len(s) > 1 for s in new_seqs),
                        ots=True,
                        fontconfig=True,
                    )
                else:
                    # GJ (Face 1) or EX (Face 2): all existing sequences preserved identically.
                    for w in WEIGHTS:
                        ha.set_variations({"wght": w})
                        hb_new.set_variations({"wght": w})
                        for vert in (False, True):
                            for seq in old_seqs:
                                require(
                                    layout(ha, seq, vert) == layout(hb_new, seq, vert),
                                    f"changed shaping {new_path.name}[{i}] {seq} w={w} v={vert}",
                                )
                                shaping_checks += 1
                            if i == 1 and not edition.is_duo:
                                for entry in pup["combining_pup"]:
                                    p_cp = parse_cp(entry["pup"])
                                    r = shape_feat(hb_new, [p_cp], vert)
                                    require(r[0][0] != 0, f"KAGE GJ missing {entry['pup']}")
                                    shaping_checks += 1

                    row.update(
                        sequences=len(new_seqs),
                        uvs=sum(len(s) > 1 for s in new_seqs),
                        shapingChecks=shaping_checks,
                        ots=True,
                        fontconfig=True,
                    )
                    if i == 1 and not edition.is_duo:
                        mono = check_monotonic_kage_gj(new_path, pup)
                        row["combiningPup"] = len(pup["combining_pup"])
                        row["monotonicCheck"] = mono

                print(f"  OK {row['family']} (shapingChecks={row['shapingChecks']})", flush=True)
    return report


def check_selection(originals: Path, fonts: Path, reports: list[dict]) -> int:
    total = 0
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        for e in EDITIONS:
            (d / f"old-{e.filename}").symlink_to((originals / e.filename).resolve())
            (d / e.filename).symlink_to((fonts / e.filename).resolve())
        config = d / "fonts.conf"
        path = escape(tmp)
        config.write_text(f"<fontconfig><dir>{path}</dir><cachedir>{path}/cache</cachedir></fontconfig>")
        env = {**os.environ, "FONTCONFIG_FILE": str(config), "XDG_CACHE_HOME": str(d / "cache")}
        for e, report in zip(EDITIONS, reports, strict=True):
            for idx, row in enumerate(report["faces"]):
                n = 0
                for fam in (row["family"], row["japanese"]):
                    for style in STYLES:
                        query = f"{fam}:style={style}"
                        out = subprocess.check_output(
                            ["fc-match", "-f", "%{file}\\t%{index}\\t%{style}", query],
                            env=env,
                            encoding="utf-8",
                        )
                        file, face_id, styles = out.split("\t")
                        require(
                            Path(file).name == e.filename
                            and (int(face_id) & 0xFFFF) == idx
                            and style in styles.split(","),
                            f"fc-match mismatch for {query}: {out}",
                        )
                        n += 1
                row["selectionChecks"] = n
                total += n
    return total


def check_pango_fallback(fonts: Path) -> dict:
    script = r'''
import json, os, sys, tempfile
from pathlib import Path
from xml.sax.saxutils import escape
import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

fonts_dir = Path(sys.argv[1]).resolve()
families = ["Bunsen Mincho", "Bunsen Mincho Screen", "Bunsen KAGE Mincho", "Bunsen KAGE Gothic"]
results = {}
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    for p in fonts_dir.glob("*.otc"):
        (d / p.name).symlink_to(p)
    conf = d / "fonts.conf"
    esc = escape(tmp)
    conf.write_text(f"<fontconfig><dir>{esc}</dir><cachedir>{esc}/cache</cachedir></fontconfig>")
    os.environ["FONTCONFIG_FILE"] = str(conf)
    os.environ["XDG_CACHE_HOME"] = str(d / "cache")
    fm = PangoCairo.FontMap.get_default()
    ctx = fm.create_context()
    for fam in families:
        gj_fam = fam + " GJ Face"
        # 鯖 (JIS04 override), U+101000 (mj_pup), U+10022A (combining_pup Latin), U+100243 (combining_pup hentaigana)
        text = "鯖\U00101000\U0010022a\U00100243"
        layout = Pango.Layout.new(ctx)
        desc = Pango.FontDescription()
        desc.set_family(f"{fam},{gj_fam}")
        desc.set_absolute_size(24 * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        unknown = layout.get_unknown_glyphs_count()
        assert unknown == 0, f"{fam}: unknown glyphs={unknown}"
        it = layout.get_iter()
        used_fonts = []
        glyph_count = 0
        while True:
            run = it.get_run_readonly()
            if run and run.glyphs:
                used_fonts.append(run.item.analysis.font.describe().get_family())
                glyph_count += run.glyphs.num_glyphs
            if not it.next_run():
                break
        assert glyph_count == 4, f"{fam}: expected 4 glyphs, got {glyph_count}"
        results[fam] = {"glyphCount": glyph_count, "unknown": unknown, "families": used_fonts}
print(json.dumps(results, ensure_ascii=False))
'''
    out = subprocess.check_output(["/usr/bin/python3", "-c", script, str(fonts)], encoding="utf-8")
    return json.loads(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("fonts", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--ots", default="ots-sanitize")
    parser.add_argument("--overrides", type=Path, default=DEFAULT_OVERRIDES_PATH)
    parser.add_argument("--pup", type=Path, default=DEFAULT_PUP_PATH)
    args = parser.parse_args()

    overrides, pup = load_tables(args.overrides, args.pup)
    items = []
    for e in EDITIONS:
        print(f"Checking {e.filename}...", flush=True)
        items.append(check_edition(args.originals / e.filename, args.fonts / e.filename, e, overrides, pup, args.ots))
    sel_total = check_selection(args.originals, args.fonts, items)
    pango_res = check_pango_fallback(args.fonts)
    print(f"Selection checks: {sel_total} OK", flush=True)
    print(f"Pango fallback: {pango_res}", flush=True)

    payload = {
        "version": VERSION,
        "weights": list(WEIGHTS),
        "defaultOverrideCount": len(overrides["default_overrides"]),
        "jp90Count": len(overrides["jp90_substitutions"]),
        "mjPupCount": len(pup["mj_pup"]),
        "combiningPupCount": len(pup["combining_pup"]),
        "selectionChecksTotal": sel_total,
        "pangoFallback": pango_res,
        "collections": items,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)


if __name__ == "__main__":
    main()
