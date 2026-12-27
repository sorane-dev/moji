#!/usr/bin/env python3
"""Classify all IPAmjMincho glyphs into Tier 1 (IPAex Gothic), Tier 2 (IPAmj->Gothic),
and check KAGE Gothic fallback coverage.
"""

import json
from collections import Counter, defaultdict
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IPAEXM = ROOT / "sources/ipaex/IPAexfont00401/ipaexm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"
KAGE_OTC = ROOT / "sources/kage-gothic/BunsenKAGEGothic-v0.14.0/BunsenKAGEGothic-VF.otc"


def build_reach(ttfont):
    """Map (cp,) and (cp, vs) -> gid."""
    cmap = ttfont.getBestCmap() or {}
    mapping = {(cp,): ttfont.getGlyphID(name) for cp, name in cmap.items()}
    if "cmap" in ttfont:
        for t in ttfont["cmap"].tables:
            if t.format == 14:
                for vs, pairs in t.uvsDict.items():
                    for cp, g in pairs:
                        if g is None:
                            if (cp,) in mapping:
                                mapping[(cp, vs)] = mapping[(cp,)]
                        else:
                            mapping[(cp, vs)] = ttfont.getGlyphID(g)
    return mapping


def render_glyph(face, gid, size=64):
    """Render glyph with fixed em origin at `size` px."""
    face.set_pixel_sizes(size, size)
    flags = ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    face.load_glyph(gid, flags)
    slot = face.glyph
    bm = slot.bitmap
    arr = np.zeros((size, size), dtype=np.uint8)
    if bm.width == 0 or bm.rows == 0:
        return arr
    src = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.width)
    asc = int(round(face.size.ascender / 64.0))
    x0 = slot.bitmap_left
    y0 = asc - slot.bitmap_top
    # Clip to canvas
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    w = min(bm.width - sx0, size - dx0)
    h = min(bm.rows - sy0, size - dy0)
    if w > 0 and h > 0:
        arr[dy0 : dy0 + h, dx0 : dx0 + w] = src[sy0 : sy0 + h, sx0 : sx0 + w]
    return arr


def soft_iou(a, b):
    a_f = a.astype(np.float32)
    b_f = b.astype(np.float32)
    num = np.minimum(a_f, b_f).sum()
    den = np.maximum(a_f, b_f).sum()
    if den == 0:
        return 1.0
    return float(num / den)


def is_kanji(cp):
    return (
        0x3400 <= cp <= 0x4DBF
        or 0x4E00 <= cp <= 0x9FFF
        or 0xF900 <= cp <= 0xFAFF
        or 0x20000 <= cp <= 0x3FFFF
    )


def main():
    print("Loading fonts...")
    mj_tt = TTFont(IPAMJ, lazy=True)
    exm_tt = TTFont(IPAEXM, lazy=True)
    exg_tt = TTFont(IPAEXG, lazy=True)
    kage_mj_tt = TTFont(KAGE_OTC, fontNumber=0, lazy=True)
    kage_ex_tt = TTFont(KAGE_OTC, fontNumber=2, lazy=True)

    mj_reach = build_reach(mj_tt)
    exm_reach = build_reach(exm_tt)
    exg_reach = build_reach(exg_tt)
    kage_mj_reach = build_reach(kage_mj_tt)
    kage_ex_reach = build_reach(kage_ex_tt)

    mj_order = mj_tt.getGlyphOrder()
    num_glyphs = len(mj_order)
    print(f"IPAmj total glyphs: {num_glyphs}")
    print(f"IPAmj reach sequences: {len(mj_reach)}")
    print(f"IPAexM reach sequences: {len(exm_reach)}")
    print(f"IPAexG reach sequences: {len(exg_reach)}")

    gid_to_seqs = defaultdict(list)
    for seq, gid in mj_reach.items():
        gid_to_seqs[gid].append(seq)

    mj_face = ft.Face(str(IPAMJ))
    exm_face = ft.Face(str(IPAEXM))
    exg_face = ft.Face(str(IPAEXG))

    stats = Counter()
    iou_buckets = Counter()
    rows = []

    for gid in range(num_glyphs):
        name = mj_order[gid]
        seqs = gid_to_seqs.get(gid, [])
        # Check empty / space / .notdef
        mj_face.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
        is_empty = mj_face.glyph.outline.n_points == 0

        if gid == 0:
            tier = "notdef"
            stats[tier] += 1
            rows.append({"gid": gid, "name": name, "tier": tier})
            continue
        if is_empty:
            tier = "space"
            stats[tier] += 1
            rows.append({"gid": gid, "name": name, "tier": tier})
            continue

        # Find matching sequence in IPAexG and IPAexM
        matched_seqs = [s for s in seqs if s in exg_reach and s in exm_reach]
        kage_match = None
        for s in seqs:
            if s in kage_mj_reach:
                kage_match = ("MJ", kage_mj_reach[s], s)
                break
            if s in kage_ex_reach:
                kage_match = ("EX", kage_ex_reach[s], s)
                break

        if matched_seqs:
            # Prefer non-IVS 1-codepoint sequence if available
            matched_seqs.sort(key=lambda s: (len(s), s))
            seq = matched_seqs[0]
            exm_gid = exm_reach[seq]
            exg_gid = exg_reach[seq]

            # Check non-kanji: always Tier 1 (IPAexG)
            if not is_kanji(seq[0]):
                tier = "tier1_ipaex_nonkanji"
                stats[tier] += 1
                rows.append({
                    "gid": gid, "name": name, "tier": tier,
                    "seq": list(seq), "exg_gid": exg_gid, "kage": kage_match,
                })
                continue

            # Compare IPAmj vs IPAexM at 64px
            a = render_glyph(mj_face, gid, 64)
            b = render_glyph(exm_face, exm_gid, 64)
            iou = soft_iou(a, b)
            if iou >= 0.90:
                iou_buckets[">=0.90"] += 1
                tier = "tier1_ipaex_kanji"
            elif iou >= 0.80:
                iou_buckets["0.80-0.90"] += 1
                tier = "tier2_ipamj_transfer_diff"
            else:
                iou_buckets["<0.80"] += 1
                tier = "tier2_ipamj_transfer_diff"
            stats[tier] += 1
            rows.append({
                "gid": gid, "name": name, "tier": tier,
                "seq": list(seq), "exg_gid": exg_gid, "iou_mj_exm": round(iou, 4),
                "kage": kage_match,
            })
        else:
            tier = "tier2_ipamj_transfer_only" if seqs else "tier2_ipamj_unencoded"
            stats[tier] += 1
            rows.append({
                "gid": gid, "name": name, "tier": tier,
                "seqs": [list(s) for s in seqs[:3]], "kage": kage_match,
            })

    kage_covered = sum(1 for r in rows if r.get("kage") is not None)
    tier2_total = (
        stats["tier2_ipamj_transfer_diff"]
        + stats["tier2_ipamj_transfer_only"]
        + stats["tier2_ipamj_unencoded"]
    )
    tier2_kage_covered = sum(
        1 for r in rows if r["tier"].startswith("tier2_") and r.get("kage") is not None
    )

    summary = {
        "total_glyphs": num_glyphs,
        "stats": dict(stats),
        "kanji_iou_buckets": dict(iou_buckets),
        "tier1_total": stats["tier1_ipaex_nonkanji"] + stats["tier1_ipaex_kanji"],
        "tier2_total": tier2_total,
        "kage_covered_total": kage_covered,
        "tier2_kage_covered": tier2_kage_covered,
        "tier2_kage_uncovered": tier2_total - tier2_kage_covered,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    (ROOT / "classification.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
