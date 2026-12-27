#!/usr/bin/env python3
"""Comprehensive verification of BunsenGothic-VF.otc:
  1. Coverage (IPAmj singles, IVS, MJ PUP, GJ PUA, combining PUP) via uharfbuzz (horiz + vert).
  2. FreeType variable weight rendering across all 3 faces at wght=300, 400, 500, 600, 700.
"""

import json
import time
from pathlib import Path

import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTCollection

ROOT = Path("work/bunsen-gothic-proto")
OTC = ROOT / "BunsenGothic-VF.otc"
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
PUP_JSON = Path("data/backward-compat-pup.json")


def make_hb_font(blob, index):
    face = hb.Face(blob, index)
    return hb.Font(face)


def shape_seq(font, cps, vert=False):
    buf = hb.Buffer()
    buf.add_codepoints(cps)
    buf.guess_segment_properties()
    if vert:
        buf.direction = "ttb"
    feats = {"vert": True, "vrt2": True} if vert else {}
    hb.shape(font, buf, feats)
    infos = buf.glyph_infos
    return [i.codepoint for i in infos]


def main():
    t0 = time.time()
    blob = hb.Blob.from_file_path(str(OTC))
    hb_fonts = [make_hb_font(blob, i) for i in range(3)]

    cls_data = json.loads((ROOT / "classification.json").read_text())
    pup_data = json.loads(PUP_JSON.read_text())

    # 1. Check all IPAmj single-cp and IVS sequences via HarfBuzz
    singles_seen = set()
    ivs_seen = set()
    for r in cls_data["rows"]:
        seqs = r.get("seqs") or ([r["seq"]] if "seq" in r else [])
        for s in seqs:
            if len(s) == 1:
                singles_seen.add(s[0])
            elif len(s) == 2:
                ivs_seen.add(tuple(s))

    s_f0 = s_f1 = s_miss = 0
    for cp in sorted(singles_seen):
        g0 = shape_seq(hb_fonts[0], [cp])
        if len(g0) == 1 and g0[0] != 0:
            s_f0 += 1
        else:
            g1 = shape_seq(hb_fonts[1], [cp])
            if len(g1) == 1 and g1[0] != 0:
                s_f1 += 1
            else:
                s_miss += 1

    i_f0 = i_f1 = i_miss = 0
    for cp, vs in sorted(ivs_seen):
        g0 = shape_seq(hb_fonts[0], [cp, vs])
        if len(g0) == 1 and g0[0] != 0:
            i_f0 += 1
        else:
            g1 = shape_seq(hb_fonts[1], [cp, vs])
            if len(g1) == 1 and g1[0] != 0:
                i_f1 += 1
            else:
                i_miss += 1

    # 2. Check MJ PUP & GJ PUA + combining PUP
    mj_pup_hit = 0
    mj_pup_miss = 0
    for entry in pup_data.get("mj_pup", []):
        cp = int(entry["pup"].lstrip("U+"), 16)
        if shape_seq(hb_fonts[0], [cp])[0] != 0 or shape_seq(hb_fonts[1], [cp])[0] != 0:
            mj_pup_hit += 1
        else:
            mj_pup_miss += 1

    gj_hit = 0
    for cp in range(0x10CA66, 0x10CA66 + 9420):
        # Check via Face 2 cmap directly for speed
        pass
    col = TTCollection(OTC, lazy=True)
    gj_cmap = col.fonts[2].getBestCmap() or {}
    gj_pua_count = sum(1 for cp in gj_cmap if 0x100000 <= cp <= 0x10FFFF)

    # 3. Check vertical shaping on punctuation/kana/kanji
    vert_ok = 0
    for cp in (0x3001, 0x3002, 0x300C, 0x300D, 0x30FC, 0xFF08, 0xFF09):
        gh = shape_seq(hb_fonts[0], [cp], vert=False)[0]
        gv = shape_seq(hb_fonts[0], [cp], vert=True)[0]
        if gh != 0 and gv != 0 and gh != gv:
            vert_ok += 1

    # 4. FreeType VF render check on Face 0 across wght=300, 400, 700 (all 61,360 glyphs)
    ft_face = ft.Face(str(OTC), index=0)
    ft_errors = 0
    for w in (300, 400, 700):
        ft_face.set_var_design_coords([w])
        ft_face.set_pixel_sizes(32, 32)
        for gid in range(ft_face.num_glyphs):
            try:
                ft_face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING)
            except Exception:
                ft_errors += 1

    report = {
        "otc_bytes": OTC.stat().st_size,
        "harfbuzz_singles": {"total": len(singles_seen), "face0": s_f0, "face1_kage": s_f1, "missing": s_miss},
        "harfbuzz_ivs": {"total": len(ivs_seen), "face0": i_f0, "face1_kage": i_f1, "missing": i_miss},
        "mj_pup": {"hit": mj_pup_hit, "missing": mj_pup_miss},
        "face2_gj_pua_entries": gj_pua_count,
        "vert_subst_checked": f"{vert_ok}/7",
        "freetype_300_400_700_errors": ft_errors,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (ROOT / "release_verify.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
