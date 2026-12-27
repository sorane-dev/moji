#!/usr/bin/env python3
"""Generate 2000-glyph variable WOFF2 subsets for both BunsenMincho v0.14.0 and BunsenGothic v0.20.0,
plus compact JSON indices for site/public/bunsen/compare/.
"""

import argparse
import json
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

CHUNK = 2000


def subset_worker(args):
    font_path, face_idx, prefix, out_dir, chunks = args
    import io
    tt_base = TTFont(font_path, fontNumber=face_idx, lazy=False)
    valid_glyphs = set(tt_base.getGlyphOrder())
    buf = io.BytesIO()
    tt_base.save(buf)
    raw_bytes = buf.getvalue()
    del tt_base, buf

    results = []
    for cid, cps, gnames, extra_pua in chunks:
        out_path = out_dir / f"{prefix}-{cid:03d}.woff2" if isinstance(cid, int) else out_dir / f"{prefix}-{cid}.woff2"
        if out_path.exists():
            results.append((cid, out_path.stat().st_size))
            continue
        tt = TTFont(io.BytesIO(raw_bytes), lazy=False)
        if extra_pua:
            cmap_table = tt["cmap"]
            for st in cmap_table.tables:
                if st.format in (4, 12):
                    for pua_cp, gn in extra_pua:
                        if gn in valid_glyphs and (st.format == 12 or pua_cp <= 0xFFFF):
                            st.cmap[pua_cp] = gn
        opts = Options()
        opts.layout_features = ["jp90", "vert", "vrt2", "ccmp", "hwid", "fwid", "pwid"]
        opts.flavor = "woff2"
        opts.hinting = False
        opts.notdef_outline = True
        sub = Subsetter(opts)
        keep_gnames = [gn for gn in gnames if gn in valid_glyphs]
        keep_cps = list(cps) + [pua_cp for pua_cp, gn in extra_pua if gn in valid_glyphs]
        sub.populate(unicodes=keep_cps, glyphs=keep_gnames)
        sub.subset(tt)
        tt.save(out_path)
        results.append((cid, out_path.stat().st_size))
    return prefix, results


def build_gsub_fallback_map(tt_mj):
    """Map unencoded glyph names to (feature_tag, src_text, src_cps) via 1-step GSUB."""
    cm = tt_mj.getBestCmap() or {}
    gn_to_cp = {}
    for cp, gn in cm.items():
        if cp < 0x100000:
            gn_to_cp.setdefault(gn, cp)

    gsub = tt_mj["GSUB"].table
    resolved = {}
    for feat in gsub.FeatureList.FeatureRecord:
        tag = feat.FeatureTag
        for li in feat.Feature.LookupListIndex:
            lk = gsub.LookupList.Lookup[li]
            for st in lk.SubTable:
                if lk.LookupType == 1 and hasattr(st, "mapping"):
                    for src, dst in st.mapping.items():
                        if src in gn_to_cp and dst not in resolved:
                            cp = gn_to_cp[src]
                            resolved[dst] = (tag, chr(cp), [cp])
                elif lk.LookupType == 4 and hasattr(st, "ligatures"):
                    for first, ligs in st.ligatures.items():
                        if first not in gn_to_cp:
                            continue
                        for lig in ligs:
                            dst = lig.LigGlyph
                            if dst not in resolved and all(c in gn_to_cp for c in lig.Component):
                                seq = [gn_to_cp[first]] + [gn_to_cp[c] for c in lig.Component]
                                resolved[dst] = (tag, "".join(chr(c) for c in seq), seq)
    return resolved


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proto", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--v020", type=Path, default=Path("work/bunsen-gothic-v020"))
    p.add_argument("--site-out", type=Path, default=Path("site/public/bunsen/compare"))
    p.add_argument("--only", choices=["all", "mincho", "gothic", "gj"], default="all")
    p.add_argument("--force", action="store_true", help="Overwrite existing WOFF2 files")
    args = p.parse_args()

    t0 = time.time()
    woff2_dir = args.v020 / "compare_woff2"
    woff2_dir.mkdir(parents=True, exist_ok=True)
    if args.force:
        for old in woff2_dir.glob("*.woff2"):
            old.unlink()
    data_dir = args.site_out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    mincho_otc = Path("work/bunsen-gothic-v099/mincho-v014/BunsenMincho-v0.14.0/BunsenMincho-VF.otc")
    gothic_otc = args.v020 / "BunsenGothic-VF.otc"
    if not gothic_otc.exists():
        gothic_otc = Path("work/bunsen-gothic-v099/BunsenGothic-VF.otc")

    cls = json.loads((args.proto / "classification.json").read_text())
    mj_tt = TTFont(gothic_otc, fontNumber=0, lazy=True)
    cm_mj = mj_tt.getBestCmap() or {}
    gname_to_cp = {}
    for cp, gn in cm_mj.items():
        if cp < 0x100000:
            gname_to_cp.setdefault(gn, cp)

    gsub_map = build_gsub_fallback_map(mj_tt)

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import bunsen_jis2013_pup as bjp
    overrides, _ = bjp.load_tables()
    jp90_cps = {bjp.parse_cp(ov["codepoint"]) for ov in overrides["jp90_substitutions"]}

    mj_items = []
    orphan_idx = 0
    for r in cls["rows"]:
        if r["tier"] in ("notdef", "space"):
            continue
        gid = r["gid"]
        gname = r["name"]
        cat = "t1" if r["tier"].startswith("tier1_") else "t2"
        seqs = r.get("seqs") or ([r["seq"]] if "seq" in r else [])
        cps_for_glyph = set()
        text = ""
        code_str = ""
        feat = ""
        pua_cp = None
        has_ivs = False
        is_jp90 = False
        if seqs:
            seqs_sorted = sorted(seqs, key=lambda s: (len(s), s[0]))
            s0 = seqs_sorted[0]
            text = "".join(chr(c) for c in s0)
            code_str = " ".join(f"U+{c:04X}" for c in s0)
            has_ivs = any(len(s) == 2 for s in seqs)
            is_jp90 = any(len(s) == 1 and s[0] in jp90_cps for s in seqs)
            for s in seqs:
                cps_for_glyph.update(s)
        elif gname in gname_to_cp:
            cp = gname_to_cp[gname]
            text = chr(cp)
            code_str = f"U+{cp:04X}"
            cps_for_glyph.add(cp)
        elif gname in gsub_map:
            tag, src_text, src_cps = gsub_map[gname]
            text = src_text
            code_str = " ".join(f"U+{c:04X}" for c in src_cps) + f" [{tag}]"
            feat = "" if tag == "ccmp" else tag
            cps_for_glyph.update(src_cps)
        else:
            cat = "orphan"
            pua_cp = 0xF0000 + orphan_idx
            orphan_idx += 1
            text = chr(pua_cp)
            code_str = f"(unencoded)"
        mj_items.append((gid, gname, cat, text, code_str, 1 if has_ivs else 0, 1 if is_jp90 else 0, sorted(cps_for_glyph), feat, pua_cp))

    mj_chunks = []
    mj_json = []
    for cid, start in enumerate(range(0, len(mj_items), CHUNK)):
        batch = mj_items[start : start + CHUNK]
        cps = set()
        gnames = []
        extra_pua = []
        for gid, gname, cat, text, code_str, has_ivs, is_jp90, item_cps, feat, pua_cp in batch:
            cps.update(item_cps)
            gnames.append(gname)
            if pua_cp is not None:
                extra_pua.append((pua_cp, gname))
            row = [gid, gname, cat, text, code_str, has_ivs, is_jp90, cid]
            if feat:
                row.append(feat)
            mj_json.append(row)
        mj_chunks.append((cid, sorted(cps), gnames, extra_pua))

    gj_tt = TTFont(gothic_otc, fontNumber=1, lazy=True)
    cm_gj = gj_tt.getBestCmap() or {}
    gj_items = [(gn, chr(cp), f"U+{cp:06X}", cp) for cp, gn in sorted(cm_gj.items()) if 0x100000 <= cp <= 0x10FFFF]
    gj_chunks = []
    gj_json = []
    for cid, start in enumerate(range(0, len(gj_items), CHUNK)):
        batch = gj_items[start : start + CHUNK]
        cps = [x[3] for x in batch]
        gnames = [x[0] for x in batch]
        for gn, ch, cstr, cp in batch:
            row = [gn, ch, cstr, cid]
            if 0x10022A <= cp <= 0x1002F3:
                row.append(1)  # flag: Mincho uses Face 0 PUP subset (mincho-gj-pup.woff2)
            gj_json.append(row)
        gj_chunks.append((cid, cps, gnames, []))

    jp90_json = []
    for sub in overrides["jp90_substitutions"]:
        cp = bjp.parse_cp(sub["codepoint"])
        cid = next((x[7] for x in mj_json if x[4] == f"U+{cp:04X}"), 0)
        jp90_json.append([chr(cp), f"U+{cp:04X}", sub["from_post_name"], sub["to_post_name"], cid])

    (data_dir / "mj.json").write_text(json.dumps(mj_json, ensure_ascii=False, separators=(",", ":")))
    (data_dir / "gj.json").write_text(json.dumps(gj_json, ensure_ascii=False, separators=(",", ":")))
    (data_dir / "jp90.json").write_text(json.dumps(jp90_json, ensure_ascii=False, separators=(",", ":")))
    print(f"Wrote compare JSONs: MJ={len(mj_json)} (orphans={orphan_idx}, {len(mj_chunks)} chunks), GJ={len(gj_json)} ({len(gj_chunks)} chunks), JP90={len(jp90_json)}", flush=True)

    tasks = []
    if args.only in ("all", "mincho"):
        for k in range(3):
            tasks.append((str(mincho_otc), 0, "mincho-mj", woff2_dir, mj_chunks[k::3]))
    if args.only in ("all", "gothic"):
        for k in range(3):
            tasks.append((str(gothic_otc), 0, "gothic-mj", woff2_dir, mj_chunks[k::3]))
    if args.only in ("all", "gj"):
        tasks.append((str(mincho_otc), 1, "mincho-gj", woff2_dir, gj_chunks))
        tasks.append((str(gothic_otc), 1, "gothic-gj", woff2_dir, gj_chunks))
        pup_cps = list(range(0x10022A, 0x1002F4))
        tasks.append((str(mincho_otc), 0, "mincho-gj", woff2_dir, [("pup", pup_cps, [], [])]))

    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=3, mp_context=ctx) as ex:
        for prefix, res in ex.map(subset_worker, tasks):
            tot_b = sum(b for _, b in res)
            print(f"  {prefix}: {len(res)} woff2 files, {tot_b/1e6:.2f} MB ({time.time()-t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
