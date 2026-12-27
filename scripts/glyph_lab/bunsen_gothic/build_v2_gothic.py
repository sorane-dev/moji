#!/usr/bin/env python3
"""Build v2 BunsenGothic-MJ-Regular.ttf with:
1. Smooth quadratic Bezier curves (pan_crisp.ring + Cu2QuPen) for Tier 2 glyphs.
2. Inherited vertical metrics (vhea/vmtx) and OpenType layout (GSUB vert/ccmp, GPOS halt/palt/vhal/vpal) from ipamjm.ttf.
3. IPAex Gothic vertical alternates for Tier 1 punctuation/kana.
"""

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import ttProgram

if __package__:
    from . import build_full_gothic as bfg
    from .gothic_fit import criteria, fit, set_metrics
else:
    import build_full_gothic as bfg
    from gothic_fit import criteria, fit, set_metrics

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"


def process_chunk(chunk):
    """Reject the whole glyph if the saved outline loses a stroke or a counter."""
    cv2.setNumThreads(1)
    out = {}
    data = chunk.read()
    for gid, src, raw in zip(chunk.gids, data["src"], data["pred"], strict=True):
        pred = cv2.GaussianBlur(raw, (0, 0), 0.75)
        reason = criteria(pred, src)
        if reason:
            out[gid] = (reason, None, {})
            continue
        trial = fit(src, pred)
        reason = None if trial.glyph is not None else "rejected_fit"
        out[gid] = (
            reason,
            trial.glyph,
            trial.report() if reason or trial.trials > 1 else {},
        )
    return out


def extract_vert_map(tt):
    res = {}
    if "GSUB" not in tt:
        return res
    gsub = tt["GSUB"].table
    for rec in gsub.FeatureList.FeatureRecord:
        if rec.FeatureTag not in ("vert", "vrt2"):
            continue
        for li in rec.Feature.LookupListIndex:
            for st in gsub.LookupList.Lookup[li].SubTable:
                if hasattr(st, "mapping"):
                    for k, v in st.mapping.items():
                        res[k] = v
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ckpt", type=Path, default=bfg.DEFAULT_CKPT)
    parser.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    args = parser.parse_args()
    t0 = time.time()
    cls_data = json.loads((ROOT / "classification.json").read_text())
    rows = cls_data["rows"]

    chunk_paths = list(bfg.chunks(args.ckpt, rows, device=args.device))
    print(f"Curve-fitting {len(chunk_paths)} chunks across 4 workers...")
    tier2_results = {}
    with ProcessPoolExecutor(max_workers=4) as ex:
        for done_i, res in enumerate(ex.map(process_chunk, chunk_paths), 1):
            tier2_results.update(res)
            if done_i % 10 == 0 or done_i == len(chunk_paths):
                print(
                    f"  fitted chunks {done_i}/{len(chunk_paths)} ({time.time() - t0:.1f}s)",
                    flush=True,
                )

    (ROOT / "fit_retries.json").write_text(
        json.dumps(
            {gid: detail for gid, (_, _, detail) in tier2_results.items() if detail},
            indent=2,
        )
    )
    print("Loading IPAmj and IPAexG base fonts...")
    mj_tt = TTFont(IPAMJ, lazy=False)
    exg_tt = TTFont(IPAEXG, lazy=False)
    mj_glyf = mj_tt["glyf"]
    exg_glyf = exg_tt["glyf"]
    mj_hmtx = mj_tt["hmtx"]
    exg_hmtx = exg_tt["hmtx"]
    mj_vmtx = mj_tt["vmtx"]
    exg_vmtx = exg_tt["vmtx"]
    mj_order = mj_tt.getGlyphOrder()

    # Strip hinting tables
    for tag in ("fpgm", "prep", "cvt ", "gasp"):
        if tag in mj_tt:
            del mj_tt[tag]

    mj_vert = extract_vert_map(mj_tt)
    exg_vert = extract_vert_map(exg_tt)

    stats = Counter()
    fallback_names = set()
    tier1_vert_overrides = {}

    for r in rows:
        gid = r["gid"]
        gname = mj_order[gid]
        if r["tier"] in ("notdef", "space"):
            if hasattr(mj_glyf[gname], "program"):
                mj_glyf[gname].program = ttProgram.Program()
            stats[r["tier"]] += 1
        elif r["tier"].startswith("tier1_"):
            exg_name = exg_tt.getGlyphName(r["exg_gid"])
            g = exg_glyf[exg_name]
            if hasattr(g, "program"):
                g.program = ttProgram.Program()
            mj_glyf[gname] = g
            mj_hmtx[gname] = exg_hmtx[exg_name]
            if exg_name in exg_vmtx.metrics:
                mj_vmtx[gname] = exg_vmtx[exg_name]
            if gname in mj_vert and exg_name in exg_vert:
                tier1_vert_overrides[mj_vert[gname]] = exg_vert[exg_name]
            stats["tier1_ipaex"] += 1
        else:
            reason, g, _ = tier2_results[gid]
            if g is not None:
                set_metrics(mj_tt, gname, g, mj_tt)
                mj_glyf[gname] = g
                stats["tier2_ipamj_gothic_curved"] += 1
            else:
                mj_glyf[gname] = TTGlyphPen(None).glyph()
                fallback_names.add(gname)
                stats[f"tier3_kage_fallback:{reason}"] += 1

    # Apply IPAexG vertical alternate outlines for Tier 1 glyphs
    vert_copied = 0
    for mj_vname, exg_vname in tier1_vert_overrides.items():
        if mj_vname in mj_glyf:
            g = exg_glyf[exg_vname]
            if hasattr(g, "program"):
                g.program = ttProgram.Program()
            mj_glyf[mj_vname] = g
            mj_hmtx[mj_vname] = exg_hmtx[exg_vname]
            if exg_vname in exg_vmtx.metrics:
                mj_vmtx[mj_vname] = exg_vmtx[exg_vname]
            fallback_names.discard(mj_vname)
            vert_copied += 1

    # Prune fallback_names from cmap (Format 4, 12, 14) and GSUB vert
    for table in mj_tt["cmap"].tables:
        if table.format in (4, 12):
            for cp in [c for c, n in table.cmap.items() if n in fallback_names]:
                del table.cmap[cp]
        elif table.format == 14:
            best = mj_tt.getBestCmap() or {}
            new_uvs = {}
            for vs, pairs in table.uvsDict.items():
                kept = []
                for cp, gn in pairs:
                    tgt = best.get(cp) if gn is None else gn
                    if tgt and tgt not in fallback_names:
                        kept.append((cp, gn))
                if kept:
                    new_uvs[vs] = kept
            table.uvsDict = new_uvs

    if "GSUB" in mj_tt:
        gsub = mj_tt["GSUB"].table
        for lookup in gsub.LookupList.Lookup:
            for st in lookup.SubTable:
                if hasattr(st, "mapping"):
                    for k in [
                        k
                        for k, v in st.mapping.items()
                        if k in fallback_names or v in fallback_names
                    ]:
                        del st.mapping[k]

    # Update name table
    for rec in mj_tt["name"].names:
        if rec.nameID in (1, 4, 6, 16):
            s = {
                1: "Bunsen Gothic MJ",
                4: "Bunsen Gothic MJ Regular",
                6: "BunsenGothicMJ-Regular",
                16: "Bunsen Gothic MJ",
            }[rec.nameID]
            rec.string = (
                s.encode("utf-16-be")
                if rec.isUnicode()
                else s.encode("latin-1", "replace")
            )

    out_path = ROOT / "BunsenGothic-MJ-v2-Regular.ttf"
    mj_tt.save(out_path)

    report = {
        "stats": dict(stats),
        "vert_tier1_copied": vert_copied,
        "fallback_count": len(fallback_names),
        "ttf_bytes": out_path.stat().st_size,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (ROOT / "v2_build_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False)
    )
    print("v2 build complete:")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
