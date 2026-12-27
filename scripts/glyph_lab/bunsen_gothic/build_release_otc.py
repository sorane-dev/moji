#!/usr/bin/env python3
"""Build license-separated 2-face Variable OTC under 128 MB:
  Face 0: Bunsen Gothic MJ (IPA Font License v1.0) — Tier 1 IPAex + Tier 2 IPAmj->Gothic + MJ PUP
  Face 1: Bunsen Gothic KAGE GJ (SIL OFL 1.1) — Tier 3 KAGE fallback + GJ (9,420 + 202 PUP)
"""

import json
import time
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

ROOT = Path("work/bunsen-gothic-proto")
MJ_VF = ROOT / "BunsenGothic-MJ-v2-VF.ttf"
KAGE_OTC = ROOT / "sources/kage-gothic/BunsenKAGEGothic-v0.14.0/BunsenKAGEGothic-VF.otc"
PUP_JSON = Path("data/backward-compat-pup.json")
OUT_MJ = ROOT / "BunsenGothic-MJ-Release-VF.ttf"
OUT_FB = ROOT / "BunsenGothic-KAGE-GJ-Release-VF.ttf"
OUT_OTC = ROOT / "BunsenGothic-VF.otc"


def get_reach_pairs(tt):
    cm = tt.getBestCmap() or {}
    singles = set(cm.keys())
    ivs = set()
    for t in tt["cmap"].tables:
        if t.format == 14:
            for vs, pairs in t.uvsDict.items():
                for cp, g in pairs:
                    if g is not None or cp in cm:
                        ivs.add((cp, vs))
    return singles, ivs


def add_mj_pup(tt, pup_data):
    """Add v0.14.0 MJ backward-compat PUP mappings (U+101000..U+104295) sharing existing MJ GIDs."""
    # Map MJ000001.. -> gid via glyph names in ipamjm (post table has mjXXXXXX names)
    order = tt.getGlyphOrder()
    by_mj = {}
    for gname in order:
        low = gname.lower()
        if low.startswith("mj") and len(low) == 8 and low[2:].isdigit():
            by_mj[low.upper()] = gname

    cm = tt.getBestCmap() or {}
    uvs = {}
    for t in tt["cmap"].tables:
        if t.format == 14:
            for vs, pairs in t.uvsDict.items():
                for cp, g in pairs:
                    uvs[(cp, vs)] = cm.get(cp) if g is None else g

    added = 0
    new_entries = {}
    for entry in pup_data.get("mj_pup", []):
        pup_cp = int(entry["pup"].lstrip("U+"), 16) if isinstance(entry["pup"], str) else int(entry["pup"])
        mj_id = entry.get("mj", "")
        gname = by_mj.get(mj_id)
        if not gname:
            continue
        # Only map if target glyph is active in Face 0 (either in cm or uvs)
        if gname in cm.values() or gname in uvs.values():
            new_entries[pup_cp] = gname
            added += 1

    for t in tt["cmap"].tables:
        if t.format == 12:
            t.cmap.update(new_entries)
    return added


def subset_face(src_tt, unicodes, glyph_names=None):
    opts = Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_legacy = True
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = True
    opts.hinting = False
    opts.desubroutinize = False
    opts.drop_tables = []
    sub = Subsetter(opts)
    sub.populate(unicodes=unicodes, glyphs=glyph_names or [])
    sub.subset(src_tt)
    return src_tt


def main():
    t0 = time.time()
    print("Preparing Face 0 (Bunsen Gothic MJ)...")
    mj_tt = TTFont(MJ_VF, lazy=False)
    pup_data = json.loads(PUP_JSON.read_text())
    pup_added = add_mj_pup(mj_tt, pup_data)
    print(f"  Added {pup_added} MJ backward-compat PUP mappings to Face 0")
    mj_tt.save(OUT_MJ)
    print(f"  Face 0 size: {OUT_MJ.stat().st_size:,} bytes")

    f0_singles, f0_ivs = get_reach_pairs(mj_tt)

    # Identify all fallback codepoints + IVS from classification.json that are NOT in Face 0
    cls_data = json.loads((ROOT / "classification.json").read_text())
    fb_singles = set()
    fb_ivs = set()
    for r in cls_data["rows"]:
        seqs = r.get("seqs") or ([r["seq"]] if "seq" in r else [])
        for s in seqs:
            if len(s) == 1 and s[0] not in f0_singles:
                fb_singles.add(s[0])
            elif len(s) == 2 and tuple(s) not in f0_ivs:
                fb_ivs.add(tuple(s))
    # Also include any missing MJ PUP in fallback
    for entry in pup_data.get("mj_pup", []):
        pup_cp = int(entry["pup"].lstrip("U+"), 16) if isinstance(entry["pup"], str) else int(entry["pup"])
        if pup_cp not in f0_singles:
            fb_singles.add(pup_cp)

    print(f"Fallback targets needed: {len(fb_singles)} singles, {len(fb_ivs)} IVS")

    # Subset KAGE MJ (index 0) for fallback + KAGE GJ (index 1) for all GJ
    kage_col = TTCollection(KAGE_OTC, lazy=False)
    k_mj = kage_col.fonts[0]
    k_gj = kage_col.fonts[1]
    k_ex = kage_col.fonts[2]

    # Collect unicodes + IVS selectors needed from KAGE MJ
    kmj_singles, kmj_ivs = get_reach_pairs(k_mj)
    need_kmj_cps = set(fb_singles & kmj_singles)
    for cp, vs in fb_ivs & kmj_ivs:
        need_kmj_cps.add(cp)
        need_kmj_cps.add(vs)

    # Also collect any fallback singles only in KAGE EX
    kex_singles, _ = get_reach_pairs(k_ex)
    need_kex_cps = (fb_singles - need_kmj_cps) & kex_singles
    print(f"  KAGE MJ subset CPs: {len(need_kmj_cps)}, KAGE EX extra CPs: {len(need_kex_cps)}")

    k_mj_sub = subset_face(TTFont(KAGE_OTC, fontNumber=0, lazy=False), need_kmj_cps)
    # Trim Format 14 in k_mj_sub to only needed IVS
    for t in k_mj_sub["cmap"].tables:
        if t.format == 14:
            new_uvs = {}
            for vs, pairs in t.uvsDict.items():
                kept = [(cp, g) for cp, g in pairs if (cp, vs) in fb_ivs]
                if kept:
                    new_uvs[vs] = kept
            t.uvsDict = new_uvs

    # Merge KAGE GJ (all 9,624 glyphs) + KAGE MJ fallback into a single Face 1 (SIL OFL 1.1)
    # Using fontTools.merge or building a clean combined Face 1:
    # Actually, keeping Face 1 = KAGE MJ fallback + GJ is cleanest via TTFont merge or 3-face OTC:
    # Wait: let's check sizes of k_mj_sub and k_gj!
    sub_mj_path = ROOT / "tmp_kage_fb.ttf"
    k_mj_sub.save(sub_mj_path)
    sub_gj_path = ROOT / "tmp_kage_gj.ttf"
    for rec in k_gj["name"].names:
        if rec.nameID in (1, 4, 6, 16):
            s = {1: "Bunsen Gothic GJ", 4: "Bunsen Gothic GJ Regular", 6: "BunsenGothicGJ-Regular", 16: "Bunsen Gothic GJ"}[rec.nameID]
            rec.string = s.encode("utf-16-be") if rec.isUnicode() else s.encode("latin-1", "replace")
    k_gj.save(sub_gj_path)

    for rec in k_mj_sub["name"].names:
        if rec.nameID in (1, 4, 6, 16):
            s = {1: "Bunsen Gothic KAGE", 4: "Bunsen Gothic KAGE Regular", 6: "BunsenGothicKAGE-Regular", 16: "Bunsen Gothic KAGE"}[rec.nameID]
            rec.string = s.encode("utf-16-be") if rec.isUnicode() else s.encode("latin-1", "replace")
    k_mj_sub.save(sub_mj_path)

    print(f"  KAGE Fallback face size: {sub_mj_path.stat().st_size:,} bytes ({len(k_mj_sub.getGlyphOrder())} glyphs)")
    print(f"  KAGE GJ face size:       {sub_gj_path.stat().st_size:,} bytes ({len(k_gj.getGlyphOrder())} glyphs)")

    col = TTCollection()
    col.fonts = [mj_tt, k_mj_sub, k_gj]
    col.save(OUT_OTC)
    otc_size = OUT_OTC.stat().st_size
    print(f"Saved {OUT_OTC}: {otc_size:,} bytes ({otc_size / 1e6:.2f} MB), under 128 MB = {otc_size <= 128_000_000}")
    print(f"Elapsed: {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
