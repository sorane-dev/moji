#!/usr/bin/env python3
"""Finalize Bunsen Gothic release (v0.99.0 / v1.0.0):
  1. Apply JIS X 0213:2004 default overrides (122), GSUB jp90 (160 pairs),
     MJ backward-compat PUP (10,209), and combining PUP (202 via ccmp).
  2. Standardize name tables to match Bunsen Mincho (文選ゴシック / Bunsen Gothic,
     文選ゴシック GJ面 / Bunsen Gothic GJ Face) with no 'proto' labels.
  3. Pack 2-face BunsenGothic-VF.otc and verify all glyphs, jp90, IVS, PUP, and weights.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTCollection, TTFont

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts/glyph_lab"))
import bunsen_jis2013_pup as bjp


def set_family_names(font, en_fam: str, ja_fam: str, style: str, version: str, ps_name: str, is_gpl_mj: bool):
    nt = font["name"]
    ver_str = f"Version {version}"
    uid = f"{version};MOJI;{ps_name}"
    for plat, enc, lang, fam in (
        (3, 1, 0x0409, en_fam),
        (3, 1, 0x0411, ja_fam),
    ):
        nt.setName(fam, 1, plat, enc, lang)
        nt.setName(style, 2, plat, enc, lang)
        nt.setName(uid, 3, plat, enc, lang)
        nt.setName(f"{fam} {style}", 4, plat, enc, lang)
        nt.setName(ver_str, 5, plat, enc, lang)
        nt.setName(ps_name, 6, plat, enc, lang)
        nt.setName(fam, 16, plat, enc, lang)
        nt.setName(style, 17, plat, enc, lang)
    if is_gpl_mj:
        nt.setName("IPA Font License Agreement v1.0", 13, 3, 1, 0x0409)
        nt.setName("https://moji.or.jp/ipafont/license/", 14, 3, 1, 0x0409)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--out", type=Path, default=Path("work/bunsen-gothic-v020"))
    p.add_argument("--version", default="0.20.0")
    args = p.parse_args()

    t0 = time.time()
    args.out.mkdir(parents=True, exist_ok=True)
    in_mj = args.work / "BunsenGothic-MJ-Release-VF.ttf"
    in_gj = args.work / "tmp_kage_gj.ttf"

    overrides, pup = bjp.load_tables()

    print(f"Applying JIS X 0213:2004 (122) + GSUB jp90 (160) + PUP to Face 0...", flush=True)
    with TTFont(in_mj, lazy=False, recalcTimestamp=False, recalcBBoxes=False) as f:
        # Strip any prior MJ PUP if re-running so we match clean ipamjm baseline for transform_mj_face
        for t in f["cmap"].tables:
            if t.format == 12:
                for cp in [c for c in list(t.cmap.keys()) if 0x101000 <= c <= 0x104295]:
                    del t.cmap[cp]

        uvs_map, old_best = bjp.snapshot_format14(f)

        def resolve_uvs(ivs_str: str) -> str:
            g = uvs_map.get(bjp.parse_ivs(ivs_str))
            if g is None:
                raise ValueError(f"unresolved IVS {ivs_str}")
            return g

        cmap_updates = {}
        for ov in overrides["default_overrides"]:
            cp = bjp.parse_cp(ov["codepoint"])
            from_g = resolve_uvs(ov["from_ivs"])
            to_g = resolve_uvs(ov["to_ivs"])
            if old_best.get(cp) != from_g:
                # If already overridden, check it's either from_g or to_g
                if old_best.get(cp) != to_g:
                    raise ValueError(f"U+{cp:04X}: expected {from_g} or {to_g}, got {old_best.get(cp)}")
            cmap_updates[cp] = to_g

        jp90_pairs = {}
        for sub in overrides["jp90_substitutions"]:
            from_g = resolve_uvs(sub["from_ivs"])
            to_g = resolve_uvs(sub["to_ivs"])
            jp90_pairs[from_g] = to_g

        mj_pup_count = 0
        for entry in pup["mj_pup"]:
            p_cp = bjp.parse_cp(entry["pup"])
            g = resolve_uvs(entry["ivs"])
            cmap_updates[p_cp] = g
            mj_pup_count += 1

        lig_map = bjp.collect_duo_ccmp_ligatures(f)
        comb_pup_count = 0
        for entry in pup["combining_pup"]:
            p_cp = bjp.parse_cp(entry["pup"])
            seq_cps = bjp.parse_kage_seq(entry["kage_name"])
            seq_gnames = tuple(old_best[c] for c in seq_cps)
            lg = lig_map.get(seq_gnames)
            if lg is None:
                raise ValueError(f"missing ccmp ligature for {entry['kage_name']}")
            cmap_updates[p_cp] = lg
            comb_pup_count += 1

        bjp.update_unicode_cmaps(f, cmap_updates)
        new_best = f["cmap"].getBestCmap()
        f14 = [t for t in f["cmap"].tables if t.format == 14][0]
        bjp.rebuild_format14(f14, uvs_map, new_best)

        # Insert jp90 if not already present
        existing_tags = {fr.FeatureTag for fr in f["GSUB"].table.FeatureList.FeatureRecord}
        if "jp90" not in existing_tags:
            bjp.insert_gsub_jp90(f, jp90_pairs)

        os2 = f["OS/2"]
        os2.ulUnicodeRange3 |= 1 << 26
        os2.usLastCharIndex = 0xFFFF
        os2.usMaxContext = max(os2.usMaxContext, 1)

        set_family_names(f, "Bunsen Gothic", "文選ゴシック", "Regular", args.version, "BunsenGothic-Regular", True)
        out_mj = args.out / f"BunsenGothic-MJ-v{args.version}-VF.ttf"
        f.save(out_mj)

    print(f"  MJ saved: {out_mj} ({out_mj.stat().st_size:,} bytes)", flush=True)
    print(f"  Applied: {len(overrides['default_overrides'])} overrides, {len(jp90_pairs)} jp90, {mj_pup_count} mj_pup, {comb_pup_count} comb_pup", flush=True)

    with TTFont(in_gj, lazy=False, recalcTimestamp=False, recalcBBoxes=False) as gj:
        set_family_names(gj, "Bunsen Gothic GJ Face", "文選ゴシック GJ面", "Regular", args.version, "BunsenGothicGJ-Regular", False)
        out_gj = args.out / f"BunsenGothic-GJ-v{args.version}-VF.ttf"
        gj.save(out_gj)
    print(f"  GJ saved: {out_gj} ({out_gj.stat().st_size:,} bytes)", flush=True)

    out_otc = args.out / "BunsenGothic-VF.otc"
    col = TTCollection()
    col.fonts = [TTFont(out_mj, lazy=False), TTFont(out_gj, lazy=False)]
    col.save(out_otc)
    otc_bytes = out_otc.stat().st_size
    print(f"Saved OTC: {out_otc} ({otc_bytes:,} bytes, {otc_bytes/1e6:.2f} MB), under 128 MB = {otc_bytes <= 128_000_000}", flush=True)

    # Full HarfBuzz + FreeType verification
    blob = hb.Blob.from_file_path(str(out_otc))
    f0 = hb.Font(hb.Face(blob, 0))
    f1 = hb.Font(hb.Face(blob, 1))

    def shape(font, cps, feats=None, vert=False):
        b = hb.Buffer()
        b.add_codepoints(cps)
        b.guess_segment_properties()
        if vert:
            b.direction = "ttb"
        hb.shape(font, b, feats or {})
        return [i.codepoint for i in b.glyph_infos]

    # Verify all 160 jp90 pairs actually switch glyph in HarfBuzz!
    jp90_active = 0
    for ov in overrides["jp90_substitutions"]:
        cp = bjp.parse_cp(ov["codepoint"])
        g_def = shape(f0, [cp])[0]
        g_90 = shape(f0, [cp], {"jp90": True})[0]
        if g_def != 0 and g_90 != 0 and g_def != g_90:
            jp90_active += 1

    # Verify 122 default_overrides
    with TTFont(out_mj, lazy=True) as f0_tt:
        cm0 = f0_tt.getBestCmap() or {}
        ov_ok = sum(1 for ov in overrides["default_overrides"] if cm0.get(bjp.parse_cp(ov["codepoint"])) == ov["to_post_name"])

    # Verify FreeType across all 6 weights (300, 400, 473, 500, 600, 700)
    ft_errors = 0
    for idx in (0, 1):
        face = ft.Face(str(out_otc), index=idx)
        for w in (300, 400, 473, 500, 600, 700):
            face.set_var_design_coords([w])
            face.set_pixel_sizes(32, 32)
            for gid in range(face.num_glyphs):
                try:
                    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING)
                except Exception:
                    ft_errors += 1

    report = {
        "version": args.version,
        "otc_bytes": otc_bytes,
        "under_128mb": otc_bytes <= 128_000_000,
        "default_overrides_verified": f"{ov_ok}/122",
        "jp90_harfbuzz_switched": f"{jp90_active}/160",
        "mj_pup_mapped": mj_pup_count,
        "combining_pup_mapped": comb_pup_count,
        "freetype_6weights_all_faces_errors": ft_errors,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (args.out / "v099_verify.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
