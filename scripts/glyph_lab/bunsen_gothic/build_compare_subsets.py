#!/usr/bin/env python3
"""Generate 2000-glyph variable WOFF2 subsets for both BunsenMincho v0.14.0 and BunsenGothic v0.20.0,
plus compact JSON indices for site/public/bunsen/compare/.
"""

import argparse
import hashlib
import io
import json
import multiprocessing
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import fontTools
import uharfbuzz as hb
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

if __package__:
    from .classify_ipamj import build_reach
    from .gothic_data import digest
else:
    from classify_ipamj import build_reach
    from gothic_data import digest

CHUNK = 2000


def shape(font, text, feature=""):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {feature: True} if feature else {})
    return [i.codepoint for i in buf.glyph_infos]


def display_input(font, gid, sequences, aliases):
    """Keep the old label if it really selects this glyph on the final face."""
    options = sorted((tuple(s) for s in sequences), key=lambda s: (len(s), s[0]))
    for points in options + sorted(
        aliases, key=lambda s: (s[0] >= 0x100000, len(s), s)
    ):
        if shape(font, "".join(map(chr, points))) == [gid]:
            return points
    raise ValueError(f"No input selecting GID {gid}")


def cached(path, record, key):
    if not path.exists() or not record.exists():
        return False
    with path.open("rb") as stream:
        if stream.read(4) != b"wOF2":
            return False
    try:
        summary = json.loads(record.read_text())
    except (ValueError, UnicodeError):
        return False
    return summary == {"key": key, "sha256": digest(path)}


def verify_woff2(output, tests, gid_map):
    """Shape the decompressed file. Closure and renumbering differ between faces."""
    with TTFont(output, lazy=True, recalcTimestamp=False) as check:
        if check.flavor != "woff2" or "fvar" not in check:
            raise ValueError(f"Not a variable WOFF2: {output}")
        check.flavor = None
        buf = io.BytesIO()
        check.save(buf)
    font = hb.Font(hb.Face(buf.getvalue()))
    for gid, text, feat in tests:
        ids = shape(font, text, feat)
        if not gid or ids != [gid_map.get(gid)]:
            raise ValueError(
                f"{output.name}: input {text!r} feature {feat!r}, expected GID {gid}->{gid_map.get(gid)}, got {ids}"
            )


def make_subset(font_path, face_idx, chunk, out_path):
    _, cps, tests, extra_pua = chunk
    with TTFont(font_path, fontNumber=face_idx, lazy=True, recalcTimestamp=False) as tt:
        if extra_pua:
            # Unencoded MJ glyphs have no shared PostScript names in the Mincho
            # and Gothic collections. Select by the verified full-face GID.
            for st in tt["cmap"].tables:
                if st.format == 12 and st.isUnicode():
                    for cp, gid in extra_pua:
                        name = tt.getGlyphName(gid)
                        if cp in st.cmap and st.cmap[cp] != name:
                            raise ValueError(f"PUA collision at U+{cp:04X}")
                        st.cmap[cp] = name
        opts = Options()
        opts.layout_features = ["jp90", "vert", "vrt2", "ccmp", "hwid", "fwid", "pwid"]
        opts.hinting = False
        opts.notdef_outline = True
        sub = Subsetter(opts)
        sub.populate(
            unicodes=cps + [cp for cp, _ in extra_pua],
            gids={gid for gid, _, _ in tests},
        )
        sub.subset(tt)
        # Subsetter.Options.flavor alone is ignored when saving a TTFont directly.
        tt.flavor = "woff2"
        with tempfile.TemporaryDirectory(dir=out_path.parent) as temp:
            output = Path(temp) / out_path.name
            tt.save(output)
            verify_woff2(output, tests, sub.glyph_index_map)
            output.replace(out_path)


def subset_worker(args):
    font_path, face_idx, prefix, out_dir, chunks, force = args
    version = (
        digest(font_path),
        face_idx,
        digest(Path(__file__)),
        fontTools.__version__,
        hb.__version__,
    )
    stamps = out_dir.parent / (out_dir.name + "-cache")
    stamps.mkdir(exist_ok=True, parents=True)
    results = []
    for chunk in chunks:
        cid = chunk[0]
        stem = f"{cid:03d}" if isinstance(cid, int) else cid
        out_path = out_dir / f"{prefix}-{stem}.woff2"
        key = hashlib.sha256(json.dumps([version, chunk]).encode()).hexdigest()
        record = stamps / (out_path.name + ".json")
        if force or not cached(out_path, record, key):
            make_subset(font_path, face_idx, chunk, out_path)
            record.write_text(json.dumps({"key": key, "sha256": digest(out_path)}))
        results.append((cid, out_path.stat().st_size))
    return prefix, results


def check_mj_order(gothic, mincho):
    ref = build_reach(gothic)
    other = build_reach(mincho)
    if len(gothic.getGlyphOrder()) != len(mincho.getGlyphOrder()) or any(
        other.get(s) != gid for s, gid in ref.items()
    ):
        raise ValueError("Incompatible MJ GID order or character mappings")


def gj_chunks(font, rows, pup_only=None):
    cmap = font.getBestCmap()
    groups = defaultdict(list)
    for row in rows:
        is_pup = len(row) > 4 and row[4]
        if pup_only is not None and bool(is_pup) != pup_only:
            continue
        cid = "pup" if pup_only else row[3]
        cp = ord(row[1])
        groups[cid].append((font.getGlyphID(cmap[cp]), row[1], ""))
    return [
        (cid, [ord(t) for _, t, _ in tests], tests, []) for cid, tests in groups.items()
    ]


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
                            if dst not in resolved and all(
                                c in gn_to_cp for c in lig.Component
                            ):
                                seq = [gn_to_cp[first]] + [
                                    gn_to_cp[c] for c in lig.Component
                                ]
                                resolved[dst] = (tag, "".join(chr(c) for c in seq), seq)
    return resolved


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proto", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--v020", type=Path, default=Path("work/bunsen-gothic-v020"))
    p.add_argument("--site-out", type=Path, default=Path("site/public/bunsen/compare"))
    p.add_argument(
        "--only",
        choices=["all", "mincho", "gothic", "gothic-all", "gj", "index"],
        default="all",
    )
    p.add_argument("--gothic", type=Path)
    p.add_argument("--mincho", type=Path)
    p.add_argument("--woff2-out", type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument(
        "--force", action="store_true", help="Overwrite existing WOFF2 files"
    )
    args = p.parse_args()

    t0 = time.time()
    woff2_dir = args.woff2_out or args.v020 / "compare_woff2"
    if args.workers < 1:
        p.error("Expected positive --workers")
    if args.only != "index":
        woff2_dir.mkdir(parents=True, exist_ok=True)
    data_dir = args.site_out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    mincho_otc = args.mincho or Path(
        "work/bunsen-gothic-v099/mincho-v014/BunsenMincho-v0.14.0/BunsenMincho-VF.otc"
    )
    gothic_otc = args.gothic or args.v020 / "BunsenGothic-VF.otc"
    if not gothic_otc.is_file():
        p.error("Specify the actual comparison font with --gothic")

    cls = json.loads((args.proto / "classification.json").read_text())
    mj_tt = TTFont(gothic_otc, fontNumber=0, lazy=True)
    if [(r["gid"], r["name"]) for r in cls["rows"]] != list(
        enumerate(mj_tt.getGlyphOrder())
    ):
        raise ValueError("Gothic GID order does not match classification")
    final = hb.Font(hb.Face(hb.Blob.from_file_path(str(gothic_otc)), 0))
    aliases = defaultdict(list)
    for seq, gid in build_reach(mj_tt).items():
        aliases[gid].append(seq)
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
            s0 = display_input(final, gid, seqs, aliases[gid])
            cps_for_glyph.update(s0)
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
            code_str = "(unencoded)"
        mj_items.append(
            (
                gid,
                gname,
                cat,
                text,
                code_str,
                1 if has_ivs else 0,
                1 if is_jp90 else 0,
                sorted(cps_for_glyph),
                feat,
                pua_cp,
            )
        )

    mj_chunks = []
    mj_json = []
    for cid, start in enumerate(range(0, len(mj_items), CHUNK)):
        batch = mj_items[start : start + CHUNK]
        cps = set()
        tests = []
        extra_pua = []
        for (
            gid,
            gname,
            cat,
            text,
            code_str,
            has_ivs,
            is_jp90,
            item_cps,
            feat,
            pua_cp,
        ) in batch:
            cps.update(item_cps)
            tests.append((gid, text, feat))
            if pua_cp is not None:
                extra_pua.append((pua_cp, gid))
            row = [gid, gname, cat, text, code_str, has_ivs, is_jp90, cid]
            if feat:
                row.append(feat)
            mj_json.append(row)
        mj_chunks.append((cid, sorted(cps), tests, extra_pua))

    gj_tt = TTFont(gothic_otc, fontNumber=1, lazy=True)
    cm_gj = gj_tt.getBestCmap() or {}
    gj_items = [
        (gn, chr(cp), f"U+{cp:06X}", cp)
        for cp, gn in sorted(cm_gj.items())
        if 0x100000 <= cp <= 0x10FFFF
    ]
    gj_json = []
    for cid, start in enumerate(range(0, len(gj_items), CHUNK)):
        batch = gj_items[start : start + CHUNK]
        for gn, ch, cstr, cp in batch:
            row = [gn, ch, cstr, cid]
            if 0x10022A <= cp <= 0x1002F3:
                row.append(
                    1
                )  # flag: Mincho uses Face 0 PUP subset (mincho-gj-pup.woff2)
            gj_json.append(row)

    jp90_json = []
    chunk_by_name = {r[1]: r[7] for r in mj_json}
    for sub in overrides["jp90_substitutions"]:
        cp = bjp.parse_cp(sub["codepoint"])
        cid = chunk_by_name[cm_mj[cp]]
        if cp not in mj_chunks[cid][1]:
            mj_chunks[cid][1].append(cp)
        mj_chunks[cid][2].append(
            (mj_tt.getGlyphID(sub["to_post_name"]), chr(cp), "jp90")
        )
        jp90_json.append(
            [chr(cp), f"U+{cp:04X}", sub["from_post_name"], sub["to_post_name"], cid]
        )

    tasks = []
    if args.only in ("all", "mincho"):
        with TTFont(mincho_otc, fontNumber=0, lazy=True) as m:
            check_mj_order(mj_tt, m)
        for k in range(3):
            tasks.append((mincho_otc, 0, "mincho-mj", woff2_dir, mj_chunks[k::3]))
    if args.only in ("all", "gothic", "gothic-all"):
        for k in range(3):
            tasks.append((gothic_otc, 0, "gothic-mj", woff2_dir, mj_chunks[k::3]))
    if args.only in ("all", "gj"):
        for index in (1, 0):
            with TTFont(mincho_otc, fontNumber=index, lazy=True) as m:
                chunks = gj_chunks(m, gj_json, pup_only=index == 0)
            tasks.append((mincho_otc, index, "mincho-gj", woff2_dir, chunks))
    if args.only in ("all", "gj", "gothic-all"):
        tasks.append((gothic_otc, 1, "gothic-gj", woff2_dir, gj_chunks(gj_tt, gj_json)))
    mj_tt.close()
    gj_tt.close()

    for filename, records in [("mj", mj_json), ("gj", gj_json), ("jp90", jp90_json)]:
        (data_dir / f"{filename}.json").write_text(
            json.dumps(records, ensure_ascii=False, separators=(",", ":"))
        )
    print(
        f"Wrote compare JSONs: MJ={len(mj_json)} (orphans={orphan_idx}, {len(mj_chunks)} chunks), GJ={len(gj_json)}, JP90={len(jp90_json)}",
        flush=True,
    )

    if not tasks:
        return
    tasks = [(*job, args.force) for job in tasks]
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=ctx) as ex:
        for prefix, res in ex.map(subset_worker, tasks):
            tot_b = sum(b for _, b in res)
            print(
                f"  {prefix}: {len(res)} woff2 files, {tot_b / 1e6:.2f} MB ({time.time() - t0:.1f}s)",
                flush=True,
            )


if __name__ == "__main__":
    main()
