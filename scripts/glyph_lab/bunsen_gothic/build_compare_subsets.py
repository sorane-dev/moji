#!/usr/bin/env python3
"""Generate 1000-glyph variable WOFF2 subsets for both BunsenMincho v0.14.0 and BunsenGothic v0.99.0,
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
    for cid, cps, gnames in chunks:
        out_path = out_dir / f"{prefix}-{cid:03d}.woff2"
        if out_path.exists():
            results.append((cid, out_path.stat().st_size))
            continue
        tt = TTFont(io.BytesIO(raw_bytes), lazy=False)
        opts = Options()
        opts.layout_features = ["jp90", "vert", "vrt2"]
        opts.flavor = "woff2"
        opts.hinting = False
        opts.notdef_outline = True
        sub = Subsetter(opts)
        keep_gnames = [gn for gn in gnames if gn in valid_glyphs]
        sub.populate(unicodes=cps, glyphs=keep_gnames)
        sub.subset(tt)
        tt.save(out_path)
        results.append((cid, out_path.stat().st_size))
    return prefix, results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proto", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--v020", type=Path, default=Path("work/bunsen-gothic-v020"))
    p.add_argument("--site-out", type=Path, default=Path("site/public/bunsen/compare"))
    p.add_argument("--only", choices=["all", "mincho", "gothic", "gj"], default="all")
    args = p.parse_args()

    t0 = time.time()
    woff2_dir = args.v020 / "compare_woff2"
    woff2_dir.mkdir(parents=True, exist_ok=True)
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

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import bunsen_jis2013_pup as bjp
    overrides, _ = bjp.load_tables()
    jp90_cps = {bjp.parse_cp(ov["codepoint"]) for ov in overrides["jp90_substitutions"]}

    mj_items = []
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
        mj_items.append((gid, gname, cat, text, code_str, 1 if has_ivs else 0, 1 if is_jp90 else 0, sorted(cps_for_glyph)))

    mj_chunks = []
    mj_json = []
    for cid, start in enumerate(range(0, len(mj_items), CHUNK)):
        batch = mj_items[start : start + CHUNK]
        cps = set()
        gnames = []
        for gid, gname, cat, text, code_str, has_ivs, is_jp90, item_cps in batch:
            cps.update(item_cps)
            gnames.append(gname)
            mj_json.append([gid, gname, cat, text, code_str, has_ivs, is_jp90, cid])
        mj_chunks.append((cid, sorted(cps), gnames))

    gj_tt = TTFont(gothic_otc, fontNumber=1, lazy=True)
    cm_gj = gj_tt.getBestCmap() or {}
    gj_items = [(gn, chr(cp), f"U+{cp:06X}", cp) for cp, gn in sorted(cm_gj.items()) if 0x100000 <= cp <= 0x10FFFF]
    gj_chunks = []
    gj_json = []
    for cid, start in enumerate(range(0, len(gj_items), CHUNK)):
        batch = gj_items[start : start + CHUNK]
        cps = [x[3] for x in batch]
        gnames = [x[0] for x in batch]
        for gn, ch, cstr, _ in batch:
            gj_json.append([gn, ch, cstr, cid])
        gj_chunks.append((cid, cps, gnames))

    jp90_json = []
    for sub in overrides["jp90_substitutions"]:
        cp = bjp.parse_cp(sub["codepoint"])
        cid = next((x[7] for x in mj_json if x[4] == f"U+{cp:04X}"), 0)
        jp90_json.append([chr(cp), f"U+{cp:04X}", sub["from_post_name"], sub["to_post_name"], cid])

    (data_dir / "mj.json").write_text(json.dumps(mj_json, ensure_ascii=False, separators=(",", ":")))
    (data_dir / "gj.json").write_text(json.dumps(gj_json, ensure_ascii=False, separators=(",", ":")))
    (data_dir / "jp90.json").write_text(json.dumps(jp90_json, ensure_ascii=False, separators=(",", ":")))
    print(f"Wrote compare JSONs: MJ={len(mj_json)} ({len(mj_chunks)} chunks), GJ={len(gj_json)} ({len(gj_chunks)} chunks), JP90={len(jp90_json)}", flush=True)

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

    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=3, mp_context=ctx) as ex:
        for prefix, res in ex.map(subset_worker, tasks):
            tot_b = sum(b for _, b in res)
            print(f"  {prefix}: {len(res)} woff2 files, {tot_b/1e6:.2f} MB ({time.time()-t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
