#!/usr/bin/env python3
"""Full QA suite for an experimental OFF 5th Edition single-face Bunsen KAGE TTF.

Checks:
1. HarfBuzz 15 shaping parity across all codepoints, UVS/IVS pairs, jp90, and vert
   (weights 300, 400, 500, 700).
2. Exact weight-propagation & outline parity for every cross-face deduplicated
   composite glyph (plus stratified samples from MJ/GJ/EX) via both HarfBuzz 15
   draw_glyph and native FreeType 2.15.0 (ctypes).
3. Fontconfig 2.19 discovery + hb-subset -> fontTools beyond64k lower roundtrip.
4. Rust `moji-kage verify-font` (skrifa 0.50.0) structural/outline verification.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

WEIGHTS = (300, 400, 500, 700)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _hb_font(path: Path, face_index: int = 0):
    import uharfbuzz as hb

    blob = hb.Blob.from_file_path(str(path))
    face = hb.Face(blob, face_index)
    font = hb.Font(face)
    return font


def _hb_shape(font, codepoints: list[int], features: dict[str, bool] | None = None, vertical: bool = False):
    import uharfbuzz as hb

    buf = hb.Buffer()
    buf.add_codepoints(codepoints)
    buf.guess_segment_properties()
    if vertical:
        buf.direction = "ttb"
    hb.shape(font, buf, features or {})
    return [
        (info.codepoint, pos.x_advance, pos.y_advance, pos.x_offset, pos.y_offset)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def _hb_draw_sig(font, gid: int) -> tuple[int, tuple[float, float, float, float] | None, bytes]:
    import uharfbuzz as hb

    h = hashlib.blake2b(digest_size=16)
    state = [0, None]  # count, [xmin, ymin, xmax, ymax]

    def _pt(x: float, y: float) -> None:
        bb = state[1]
        if bb is None:
            state[1] = [x, y, x, y]
        else:
            if x < bb[0]:
                bb[0] = x
            if y < bb[1]:
                bb[1] = y
            if x > bb[2]:
                bb[2] = x
            if y > bb[3]:
                bb[3] = y

    def _move(x, y, _):
        state[0] += 1
        _pt(x, y)
        h.update(f"M{x:.2f},{y:.2f}".encode())

    def _line(x, y, _):
        state[0] += 1
        _pt(x, y)
        h.update(f"L{x:.2f},{y:.2f}".encode())

    def _quad(cx, cy, x, y, _):
        state[0] += 1
        _pt(cx, cy)
        _pt(x, y)
        h.update(f"Q{cx:.2f},{cy:.2f},{x:.2f},{y:.2f}".encode())

    def _cubic(c1x, c1y, c2x, c2y, x, y, _):
        state[0] += 1
        _pt(c1x, c1y)
        _pt(c2x, c2y)
        _pt(x, y)
        h.update(f"C{c1x:.2f},{c1y:.2f},{c2x:.2f},{c2y:.2f},{x:.2f},{y:.2f}".encode())

    def _close(_):
        state[0] += 1
        h.update(b"Z")

    funcs = hb.DrawFuncs()
    funcs.set_move_to_func(_move)
    funcs.set_line_to_func(_line)
    funcs.set_quadratic_to_func(_quad)
    funcs.set_cubic_to_func(_cubic)
    funcs.set_close_path_func(_close)
    font.draw_glyph(gid, funcs, None)
    bb_tup = tuple(round(v, 2) for v in state[1]) if state[1] is not None else None
    return state[0], bb_tup, h.digest()


def _check_shaping_parity(source_otc: Path, off5_ttf: Path, gid_map: dict) -> dict:
    from fontTools.ttLib import TTFont

    face_names = ["MJ", "GJ", "EX"]
    face_gid_map = gid_map["face_gid_map"]

    seqs_by_face: dict[str, list[list[int]]] = {}
    jp90_cps: list[int] = []
    vert_cps_by_face: dict[str, list[int]] = {}
    seen_cps: set[int] = set()
    seen_uvs: set[tuple[int, int]] = set()

    for idx, label in enumerate(face_names):
        with TTFont(source_otc, fontNumber=idx, lazy=True) as f:
            best = f.getBestCmap() or {}
            seqs: list[list[int]] = []
            for cp in sorted(best.keys()):
                if cp in seen_cps:
                    continue
                seen_cps.add(cp)
                seqs.append([cp])
            for t in f["cmap"].tables:
                if t.format == 14:
                    for vs, pairs in t.uvsDict.items():
                        for base_cp, _gn in pairs:
                            if (base_cp, vs) in seen_uvs:
                                continue
                            seen_uvs.add((base_cp, vs))
                            seqs.append([base_cp, vs])
            seqs_by_face[label] = seqs

            rev_cmap: dict[str, int] = {}
            for cp, gn in best.items():
                rev_cmap.setdefault(gn, cp)
            if "GSUB" in f and f["GSUB"].table.FeatureList:
                fl = f["GSUB"].table.FeatureList.FeatureRecord
                ll = f["GSUB"].table.LookupList.Lookup
                for fr in fl:
                    for li in fr.Feature.LookupListIndex:
                        lk = ll[li]
                        if lk.LookupType != 1:
                            continue
                        for st in lk.SubTable:
                            for src_gn in st.mapping:
                                cp = rev_cmap.get(src_gn)
                                if cp is None:
                                    continue
                                if fr.FeatureTag == "jp90" and label == "MJ":
                                    jp90_cps.append(cp)
                                elif fr.FeatureTag == "vert":
                                    vert_cps_by_face.setdefault(label, []).append(cp)

    jp90_cps = sorted(set(jp90_cps))
    for k in vert_cps_by_face:
        vert_cps_by_face[k] = sorted(set(vert_cps_by_face[k]))

    src_fonts = [_hb_font(source_otc, i) for i in range(3)]
    off5_font = _hb_font(off5_ttf, 0)

    total_checked = 0
    mismatches: list[str] = []

    for w in WEIGHTS:
        for sf in src_fonts:
            sf.set_variations({"wght": w})
        off5_font.set_variations({"wght": w})

        for idx, label in enumerate(face_names):
            fmap = face_gid_map[label]
            sf = src_fonts[idx]
            for seq in seqs_by_face[label]:
                sr = _hb_shape(sf, seq)
                or_ = _hb_shape(off5_font, seq)
                total_checked += 1
                if len(sr) != len(or_):
                    mismatches.append(f"len {label} w={w} {seq}: {sr} vs {or_}")
                    continue
                for (sg, sxa, sya, sxo, syo), (og, oxa, oya, oxo, oyo) in zip(sr, or_, strict=True):
                    expected_og = fmap.get(str(sg))
                    if og == 0 or expected_og != og or (sxa, sya, sxo, syo) != (oxa, oya, oxo, oyo):
                        mismatches.append(
                            f"shape {label} w={w} {[hex(c) for c in seq]}: "
                            f"src=({sg},{sxa},{sya},{sxo},{syo}) off5=({og},{oxa},{oya},{oxo},{oyo}) exp={expected_og}"
                        )
                        if len(mismatches) >= 20:
                            break
                if len(mismatches) >= 20:
                    break
            if len(mismatches) >= 20:
                break

        # jp90 (horizontal)
        mj_map = face_gid_map["MJ"]
        for cp in jp90_cps:
            sr = _hb_shape(src_fonts[0], [cp], features={"jp90": True})
            or_ = _hb_shape(off5_font, [cp], features={"jp90": True})
            base_or = _hb_shape(off5_font, [cp])
            total_checked += 1
            if sr[0][0] == 0 or or_[0][0] != mj_map.get(str(sr[0][0])) or or_[0][0] == base_or[0][0]:
                mismatches.append(f"jp90 w={w} U+{cp:04X}: src={sr} off5={or_} base={base_or}")

        # vert (MJ + EX)
        for idx, label in enumerate(face_names):
            fmap = face_gid_map[label]
            for cp in vert_cps_by_face.get(label, []):
                sr = _hb_shape(src_fonts[idx], [cp], vertical=True)
                or_ = _hb_shape(off5_font, [cp], vertical=True)
                total_checked += 1
                if (
                    sr[0][0] == 0
                    or or_[0][0] != fmap.get(str(sr[0][0]))
                    or sr[0][1:] != or_[0][1:]
                ):
                    mismatches.append(f"vert {label} w={w} U+{cp:04X}: src={sr} off5={or_}")

    if mismatches:
        raise AssertionError(f"Shaping parity failed ({len(mismatches)} shown): {mismatches[:5]}")

    return {
        "weights": list(WEIGHTS),
        "cmap_sequences": sum(len(v) for v in seqs_by_face.values()),
        "uvs_sequences": len(seen_uvs),
        "jp90_pairs": len(jp90_cps),
        "vert_pairs": sum(len(v) for v in vert_cps_by_face.values()),
        "total_shaping_checks": total_checked,
        "mismatches": 0,
    }


def _ft_probe_outlines(source_otc: Path, off5_ttf: Path, pairs: list[tuple[int, int, int]]) -> dict:
    """Compile and run a tiny native FreeType 2.15.0 outline/bbox parity check."""
    src = r"""
#include <stdio.h>
#include <stdlib.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_OUTLINE_H

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    FT_Library lib;
    if (FT_Init_FreeType(&lib)) return 3;
    FT_Int maj, min, pat;
    FT_Library_Version(lib, &maj, &min, &pat);
    FT_Face faces[3];
    for (int i = 0; i < 3; i++) {
        if (FT_New_Face(lib, argv[1], i, &faces[i])) return 4 + i;
    }
    FT_Face off5;
    if (FT_New_Face(lib, argv[2], 0, &off5)) return 10;

    int weights[4] = {300, 400, 500, 700};
    FILE *fp = fopen(argv[3], "r");
    if (!fp) return 11;
    int face_idx;
    unsigned int orig_gid, new_gid;
    int checked = 0, mismatched = 0;
    while (fscanf(fp, "%d %u %u", &face_idx, &orig_gid, &new_gid) == 3) {
        for (int wi = 0; wi < 4; wi++) {
            FT_Fixed coord = weights[wi] << 16;
            FT_Set_Var_Design_Coordinates(faces[face_idx], 1, &coord);
            FT_Set_Var_Design_Coordinates(off5, 1, &coord);
            if (FT_Load_Glyph(faces[face_idx], orig_gid, FT_LOAD_NO_SCALE | FT_LOAD_NO_HINTING) ||
                FT_Load_Glyph(off5, new_gid, FT_LOAD_NO_SCALE | FT_LOAD_NO_HINTING)) {
                mismatched++;
                if (mismatched <= 5) printf("LOAD_ERR f=%d orig=%u new=%u w=%d\n", face_idx, orig_gid, new_gid, weights[wi]);
                continue;
            }
            FT_Outline *oa = &faces[face_idx]->glyph->outline;
            FT_Outline *ob = &off5->glyph->outline;
            FT_BBox ba, bb;
            FT_Outline_Get_CBox(oa, &ba);
            FT_Outline_Get_CBox(ob, &bb);
            int ok = (oa->n_contours == ob->n_contours &&
                      oa->n_points == ob->n_points &&
                      ba.xMin == bb.xMin && ba.yMin == bb.yMin &&
                      ba.xMax == bb.xMax && ba.yMax == bb.yMax);
            if (ok) {
                for (int p = 0; p < oa->n_points; p++) {
                    if (oa->points[p].x != ob->points[p].x ||
                        oa->points[p].y != ob->points[p].y ||
                        (oa->tags[p] & 1) != (ob->tags[p] & 1)) {
                        ok = 0;
                        break;
                    }
                }
            }
            checked++;
            if (!ok) {
                mismatched++;
                if (mismatched <= 5) {
                    printf("DIFF f=%d orig=%u new=%u w=%d pts=%d/%d c=%d/%d bb=(%ld,%ld,%ld,%ld)/(%ld,%ld,%ld,%ld)\n",
                           face_idx, orig_gid, new_gid, weights[wi],
                           oa->n_points, ob->n_points, oa->n_contours, ob->n_contours,
                           ba.xMin, ba.yMin, ba.xMax, ba.yMax, bb.xMin, bb.yMin, bb.xMax, bb.yMax);
                }
            }
        }
    }
    fclose(fp);
    printf("FT=%d.%d.%d CHECKED=%d MISMATCHED=%d\n", maj, min, pat, checked, mismatched);
    for (int i = 0; i < 3; i++) FT_Done_Face(faces[i]);
    FT_Done_Face(off5);
    FT_Done_FreeType(lib);
    return mismatched ? 1 : 0;
}
"""
    with TemporaryDirectory() as d:
        td = Path(d)
        c_path = td / "ft_parity.c"
        bin_path = td / "ft_parity"
        list_path = td / "pairs.txt"
        c_path.write_text(src, encoding="utf-8")
        list_path.write_text(
            "".join(f"{fi} {og} {ng}\n" for fi, og, ng in pairs), encoding="utf-8"
        )
        cflags = subprocess.check_output(
            ["pkg-config", "--cflags", "--libs", "freetype2"], encoding="utf-8"
        ).split()
        subprocess.run(["cc", "-O2", str(c_path), *cflags, "-o", str(bin_path)], check=True)
        proc = subprocess.run(
            [str(bin_path), str(source_otc), str(off5_ttf), str(list_path)],
            capture_output=True,
            text=True,
        )
        out_line = (proc.stdout or "").strip()
        if proc.returncode != 0:
            raise AssertionError(f"FreeType outline parity failed: {out_line} {proc.stderr}")
        return {"raw": out_line, "pairs": len(pairs), "weights": list(WEIGHTS), "mismatched": 0}


def _check_dedup_and_samples(source_otc: Path, off5_ttf: Path, gid_map: dict) -> dict:
    face_idx_of = {"MJ": 0, "GJ": 1, "EX": 2}
    pairs: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()

    for rec in gid_map.get("dedup_refs", []):
        tup = (face_idx_of[rec["face"]], int(rec["orig_gid"]), int(rec["new_gid"]))
        if tup not in seen:
            seen.add(tup)
            pairs.append(tup)

    dedup_count = len(pairs)

    # Add stratified samples from MJ/GJ/EX
    for label, fidx in face_idx_of.items():
        fmap = gid_map["face_gid_map"][label]
        keys = sorted(int(k) for k in fmap)
        step = max(1, len(keys) // 200)
        for og in keys[::step]:
            tup = (fidx, og, int(fmap[str(og)]))
            if tup not in seen:
                seen.add(tup)
                pairs.append(tup)

    # 1. HarfBuzz 15 draw_glyph exact parity
    src_fonts = [_hb_font(source_otc, i) for i in range(3)]
    off5_font = _hb_font(off5_ttf, 0)
    hb_checked = 0
    hb_mismatches = []
    for w in WEIGHTS:
        for sf in src_fonts:
            sf.set_variations({"wght": w})
        off5_font.set_variations({"wght": w})
        for fi, og, ng in pairs:
            sa = _hb_draw_sig(src_fonts[fi], og)
            sb = _hb_draw_sig(off5_font, ng)
            hb_checked += 1
            if sa != sb:
                hb_mismatches.append(f"f={fi} orig={og} new={ng} w={w}: {sa[:2]} vs {sb[:2]}")
                if len(hb_mismatches) >= 10:
                    break
        if len(hb_mismatches) >= 10:
            break
    if hb_mismatches:
        raise AssertionError(f"HarfBuzz draw parity failed: {hb_mismatches[:5]}")

    # 2. FreeType 2.15.0 native exact point/contour/bbox parity
    ft_res = _ft_probe_outlines(source_otc, off5_ttf, pairs)

    return {
        "dedup_composite_glyphs": dedup_count,
        "total_outline_pairs": len(pairs),
        "harfbuzz_draw_checks": hb_checked,
        "harfbuzz_draw_mismatches": 0,
        "freetype": ft_res,
    }


def _check_fc_and_subset_lower(off5_ttf: Path, expected_en: str, expected_ja: str) -> dict:
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.beyond64k import lower_tables

    fc_out = subprocess.check_output(
        ["fc-query", "--format=%{family}|%{style}", str(off5_ttf)],
        encoding="utf-8",
    )
    families = set()
    styles = set()
    for line in fc_out.splitlines():
        if "|" not in line:
            continue
        fam_s, sty_s = line.split("|", 1)
        families.update(fam_s.split(","))
        styles.update(sty_s.split(","))
    if expected_en not in families or expected_ja not in families:
        raise AssertionError(f"Fontconfig missing expected families: {families}")

    test_str = (
        "永口葛齋葛\U000E0100葛\U000E0102博\U000E0103倦僅儲、。"
        "\U00100000\U00100001\U0010022A\U0010FFFD"
        "\U00030000\U00031350\U00033479\u452b\ufe00\u5f9a\ufe00\u301e\u3030\U0001B132"
    )
    with TemporaryDirectory() as d:
        td = Path(d)
        sub_path = td / "sub.ttf"
        low_path = td / "low.ttf"
        subprocess.run(
            ["hb-subset", str(off5_ttf), f"--text={test_str}", "--layout-features=*", f"--output-file={sub_path}"],
            check=True,
        )
        with TTFont(sub_path) as sf:
            lower_tables(sf)
            sf.save(low_path)
        with TTFont(low_path) as lf:
            ng = lf["maxp"].numGlyphs
            cm_fmts = sorted({t.format for t in lf["cmap"].tables})
            if ng > 65535 or "glyf" not in lf or "gvar" not in lf or 14 not in cm_fmts:
                raise AssertionError(f"Lowered subset check failed: ng={ng}, fmts={cm_fmts}")
            sub_bytes = sub_path.stat().st_size
            low_bytes = low_path.stat().st_size
            return {
                "fontconfig_families": sorted(families),
                "fontconfig_styles": sorted(styles),
                "hb_subset_bytes": sub_bytes,
                "lowered_bytes": low_bytes,
                "lowered_num_glyphs": ng,
                "lowered_cmap_formats": cm_fmts,
            }


def _check_rust_verify(off5_ttf: Path, verify_bin: Path) -> dict:
    out = subprocess.check_output(
        [str(verify_bin), "verify-font", "--font", str(off5_ttf)],
        encoding="utf-8",
    )
    for req in (
        "Verified SFNT font (GLYF):",
        "outline_draw_errors=0",
        "hinted_draw_errors=0",
        "non_finite_coords=0",
        "sampled_draw_err=0",
        "invalid_targets=0",
        "invalid_gids=0",
    ):
        if req not in out:
            raise AssertionError(f"verify-font check missing {req!r}:\n{out}")
    return {"passed": True, "summary": out.strip()}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_otc", type=Path)
    p.add_argument("off5_ttf", type=Path)
    p.add_argument("--gid-map", type=Path, required=True)
    p.add_argument("--report-json", type=Path, required=True)
    p.add_argument("--verify-bin", type=Path, default=Path("target/release/moji-kage"))
    args = p.parse_args(argv)

    from fontTools.ttLib import TTFont

    gid_map = json.loads(args.gid_map.read_text(encoding="utf-8"))
    with TTFont(args.off5_ttf, lazy=True) as f:
        en = (f["name"].getDebugName(1) or "").strip()
        ja_rec = f["name"].getName(1, 3, 1, 0x411)
        ja = ja_rec.toUnicode().strip() if ja_rec else en
        num_glyphs = f["MAXP"].numGlyphs

    print(f"[1/4] Checking shaping parity for {args.off5_ttf.name} ...", flush=True)
    shaping = _check_shaping_parity(args.source_otc, args.off5_ttf, gid_map)
    print(f"      OK: {shaping['total_shaping_checks']:,} checks, 0 mismatches", flush=True)

    print("[2/4] Checking dedup composite & stratified outline parity (HB15 + FT2.15) ...", flush=True)
    outlines = _check_dedup_and_samples(args.source_otc, args.off5_ttf, gid_map)
    print(
        f"      OK: {outlines['dedup_composite_glyphs']} dedup + samples "
        f"({outlines['harfbuzz_draw_checks']:,} HB checks, {outlines['freetype']['raw']})",
        flush=True,
    )

    print("[3/4] Checking Fontconfig 2.19 & hb-subset -> beyond64k lower ...", flush=True)
    fc_sub = _check_fc_and_subset_lower(args.off5_ttf, en, ja)
    print(
        f"      OK: lowered {fc_sub['lowered_num_glyphs']} glyphs ({fc_sub['lowered_bytes']:,} B)",
        flush=True,
    )

    print("[4/4] Checking Rust moji-kage verify-font (skrifa 0.50) ...", flush=True)
    rust_v = _check_rust_verify(args.off5_ttf, args.verify_bin)
    print("      OK", flush=True)

    report = {
        "source_otc": args.source_otc.name,
        "source_otc_sha256": _sha256(args.source_otc),
        "off5_ttf": args.off5_ttf.name,
        "off5_ttf_bytes": args.off5_ttf.stat().st_size,
        "off5_ttf_sha256": _sha256(args.off5_ttf),
        "family_en": en,
        "family_ja": ja,
        "num_glyphs": num_glyphs,
        "dedup_cross_face": bool(gid_map.get("dedup_cross_face")),
        "shaping": shaping,
        "outlines": outlines,
        "fontconfig_and_subset": fc_sub,
        "rust_verify": rust_v,
    }
    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    args.report_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote QA report: {args.report_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
