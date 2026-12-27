#!/usr/bin/env python3
"""Full-scale 3-tier Bunsen Gothic builder (resumable in 1024-glyph chunks).

Stages:
  1. infer: Render Tier 2 glyphs from ipamjm.ttf and run glyph_transfer in chunks.
  2. build: Vectorize passing Tier 2 glyphs, route failing glyphs to Tier 3 KAGE fallback,
            copy Tier 1 glyphs from ipaexg.ttf, and assemble BunsenGothic-MJ.ttf +
            multi-face BunsenGothic-Proto.otc (MJ: IPA License, KAGE MJ/GJ/EX: OFL 1.1).
"""

import argparse
import json
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

if __package__:
    from .gothic_cache import Chunk, fingerprint
    from .gothic_fit import fit
    from .gothic_quality import components, render, soft_iou
else:
    from gothic_cache import Chunk, fingerprint
    from gothic_fit import fit
    from gothic_quality import components, render, soft_iou

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"
KAGE_OTC = ROOT / "sources/kage-gothic/BunsenKAGEGothic-v0.14.0/BunsenKAGEGothic-VF.otc"
DEFAULT_CKPT = ROOT / "ipaex_train_1k/ckpt/epoch-004.bpk"
GLYPH_TRANSFER = Path("target/release/examples/glyph_transfer")
CHUNK_SIZE = 1024


def run_glyph_transfer(ckpt, inputs_u8, *, device="flex", binary=None, wide=False):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        in_file = p / "in.raw"
        out_file = p / "out.raw"
        inputs_u8.tofile(in_file)
        cmd = [
            str(binary or GLYPH_TRANSFER),
            "--device",
            device,
            "--input",
            str(in_file),
            "--size",
            "256",
            "--batch",
            "32",
            "--initial",
            str(ckpt),
            "--out",
            str(out_file),
            "--detail",
            "--quad",
        ]
        if wide:
            cmd.append("--wide")
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        return np.fromfile(out_file, dtype=np.uint8).reshape(inputs_u8.shape)


def check_structure_tuned(src, pred):
    """Tuned guard: strict 1-to-1 counter check + no lost src strokes, allowing touching Gothic strokes."""
    # 1. Strict enclosed white counter check
    p, v = components(src, True)
    q, w = components(pred, True)
    n = len(w) + 1
    if len(v) * len(w) > 16384:
        return "fragmentation"
    if len(v) or len(w):
        common = np.bincount((p * n + q).ravel(), minlength=(len(v) + 1) * n).reshape(
            len(v) + 1, n
        )[1:, 1:]
        for x, y, xy in ((v, w, common), (w, v, common.T)):
            keep = np.flatnonzero(x >= 19)
            if not len(keep):
                continue
            if not len(y):
                return "counter"
            best = xy[keep].argmax(axis=1)
            shared = xy[keep, best]
            if (
                (shared < x[keep] * 0.19).any()
                or (shared < y[best] * 0.17).any()
                or not np.array_equal(xy[:, best].argmax(axis=0), keep)
            ):
                return "counter"

    # 2. Stroke retention check (no src stroke >= 20px lost)
    ps, vs = components(src, False)
    qs, ws = components(pred, False)
    ns = len(ws) + 1
    if len(vs):
        common_s = np.bincount(
            (ps * ns + qs).ravel(), minlength=(len(vs) + 1) * ns
        ).reshape(len(vs) + 1, ns)[1:, 1:]
        keep_s = np.flatnonzero(vs >= 20)
        if len(keep_s):
            if not len(ws):
                return "stroke_lost"
            best_s = common_s[keep_s].argmax(axis=1)
            shared_s = common_s[keep_s, best_s]
            if (shared_s < vs[keep_s] * 0.19).any():
                return "stroke_lost"
    return None


def copy_ttglyph(gset, name, scale=1.0):
    pen = TTGlyphPen(None)
    if scale != 1.0:
        tpen = TransformPen(pen, (scale, 0, 0, scale, 0, 0))
        gset[name].draw(tpen)
    else:
        gset[name].draw(pen)
    return pen.glyph()


def chunks(ckpt, rows, limit=None, device="flex"):
    if limit is not None and limit < 1:
        raise ValueError("--limit must be positive")
    gids = tuple(r["gid"] for r in rows if r["tier"].startswith("tier2_"))[:limit]
    if not gids or len(set(gids)) != len(gids):
        raise ValueError("Missing or duplicate Tier 2 GIDs")
    key = fingerprint(
        ckpt,
        IPAMJ,
        GLYPH_TRANSFER,
        kind="quad-v1",
        size=256,
        detail=True,
        batch=32,
        device=device,
        hint=False,
        baseline="ascender",
    )
    for start in range(0, len(gids), CHUNK_SIZE):
        yield Chunk(
            ROOT / "chunks" / f"chunk_{start:05d}.npz",
            key,
            gids[start : start + CHUNK_SIZE],
        )


def stage_infer(ckpt, limit=None, max_chunks=None, device="flex"):
    rows = json.loads((ROOT / "classification.json").read_text())["rows"]
    mj_face = ft.Face(str(IPAMJ))
    t0 = time.time()
    ran = 0
    for chunk in chunks(ckpt, rows, limit, device):
        if chunk.ready():
            continue
        if max_chunks is not None and ran >= max_chunks:
            print(
                f"Reached max_chunks={max_chunks}, stopping cleanly for resume.",
                flush=True,
            )
            break
        images = np.stack([render(mj_face, gid) for gid in chunk.gids])
        pred = run_glyph_transfer(ckpt, images, device=device)
        chunk.write(src=images, pred=pred)
        ran += 1
        print(f"Inferred {chunk.path.name} ({time.time() - t0:.1f}s)", flush=True)


def predictions(ckpt, rows, limit=None, device="flex"):
    for chunk in chunks(ckpt, rows, limit, device):
        data = chunk.read()
        yield from zip(chunk.gids, data["src"], data["pred"], strict=True)


def stage_build(limit=None, ckpt=DEFAULT_CKPT, device="flex"):
    rows = json.loads((ROOT / "classification.json").read_text())["rows"]
    pred_by_gid = {gid: (s, p) for gid, s, p in predictions(ckpt, rows, limit, device)}

    print(f"Loaded {len(pred_by_gid)} inferred Tier 2 glyphs from chunks")

    mj_tt = TTFont(IPAMJ, lazy=False)
    exg_tt = TTFont(IPAEXG, lazy=False)
    exg_gset = exg_tt.getGlyphSet()
    mj_gset = mj_tt.getGlyphSet()

    # Build cmap reverse map from ipamjm.ttf
    mj_cmap = mj_tt.getBestCmap() or {}
    mj_uvs = {}
    for t in mj_tt["cmap"].tables:
        if t.format == 14:
            mj_uvs = t.uvsDict

    mj_order = mj_tt.getGlyphOrder()
    mj_hmtx = mj_tt["hmtx"]
    exg_hmtx = exg_tt["hmtx"]

    glyph_order = []
    glyf_map = {}
    hmtx_map = {}
    stats = Counter()
    fallback_gids = set()

    t0 = time.time()
    for r in rows:
        gid = r["gid"]
        gname = mj_order[gid]
        glyph_order.append(gname)

        if r["tier"] in ("notdef", "space"):
            glyf_map[gname] = copy_ttglyph(mj_gset, gname)
            hmtx_map[gname] = mj_hmtx[gname]
            stats[r["tier"]] += 1
        elif r["tier"].startswith("tier1_"):
            exg_name = exg_tt.getGlyphName(r["exg_gid"])
            glyf_map[gname] = copy_ttglyph(exg_gset, exg_name)
            hmtx_map[gname] = exg_hmtx[exg_name]
            stats["tier1_ipaex"] += 1
        else:
            if gid not in pred_by_gid:
                # Not yet inferred -> mark as fallback
                glyf_map[gname] = TTGlyphPen(None).glyph()
                hmtx_map[gname] = mj_hmtx[gname]
                fallback_gids.add(gid)
                stats["tier3_uninferred"] += 1
                continue

            src, raw_pred = pred_by_gid[gid]
            pred = cv2.GaussianBlur(raw_pred, (0, 0), 0.75)
            src_sum = float(src.sum())
            pred_sum = float(pred.sum())
            ratio = pred_sum / src_sum if src_sum > 0 else 0.0
            iou_orig = soft_iou(pred, src)
            edge_clip = bool(
                np.any(pred[[0, -1]] > 64) or np.any(pred[:, [0, -1]] > 64)
            )
            struct_err = check_structure_tuned(src, pred)

            fail_reason = None
            if edge_clip:
                fail_reason = "edge"
            elif not (1.015 <= ratio <= 2.15):
                fail_reason = "weight"
            elif iou_orig < 0.48:
                fail_reason = "placement"
            elif struct_err:
                fail_reason = struct_err

            if fail_reason is None:
                result = fit(src, pred)
                g = result.glyph
                if g is None:
                    fail_reason = "rejected_fit"
            if fail_reason is None:
                glyf_map[gname] = g
                hmtx_map[gname] = (mj_hmtx[gname][0], getattr(g, "xMin", 0))
                stats["tier2_ipamj_gothic"] += 1
            else:
                # Omit from MJ face cmap (routed to KAGE face in OTC)
                glyf_map[gname] = TTGlyphPen(None).glyph()
                hmtx_map[gname] = mj_hmtx[gname]
                fallback_gids.add(gid)
                stats[f"tier3_kage_fallback:{fail_reason}"] += 1

        if (gid + 1) % 10000 == 0:
            print(
                f"Processed {gid + 1}/{len(rows)} ({time.time() - t0:.1f}s)", flush=True
            )

    # Filter cmap & Format 14 UVS so fallback_gids are omitted from Face 0 (falling through to Face 1 KAGE)
    fallback_names = {mj_order[gid] for gid in fallback_gids}
    clean_cmap = {
        cp: name for cp, name in mj_cmap.items() if name not in fallback_names
    }

    fb = FontBuilder(2048, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(clean_cmap)
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics(hmtx_map)
    fb.setupHorizontalHeader(ascent=1802, descent=-246)
    fb.setupNameTable(
        {
            "familyName": "Bunsen Gothic MJ",
            "styleName": "Regular",
            "licenseDescription": "IPA Font License Agreement v1.0",
        }
    )
    fb.setupOS2(
        sTypoAscender=1802, sTypoDescender=-246, usWinAscent=1802, usWinDescent=246
    )
    fb.setupPost()

    if mj_uvs:
        sub14 = CmapSubtable.newSubtable(14)
        sub14.platformID = 0
        sub14.platEncID = 5
        sub14.language = 0
        sub14.cmap = {}
        new_uvs = {}
        for vs, pairs in mj_uvs.items():
            kept = []
            for cp, gname in pairs:
                target_name = clean_cmap.get(cp) if gname is None else gname
                if target_name and target_name not in fallback_names:
                    kept.append((cp, gname))
            if kept:
                new_uvs[vs] = kept
        sub14.uvsDict = new_uvs
        fb.font["cmap"].tables.append(sub14)

    out_mj = ROOT / "BunsenGothic-MJ-Regular.ttf"
    fb.save(out_mj)

    report = {
        "stats": dict(stats),
        "fallback_count": len(fallback_gids),
        "mj_ttf_bytes": out_mj.stat().st_size,
        "cmap_entries": len(clean_cmap),
    }
    (ROOT / "full_build_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False)
    )
    print("Full MJ face build complete:")
    print(json.dumps(report, indent=2, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["infer", "build"])
    p.add_argument("--ckpt", type=Path, default=DEFAULT_CKPT)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    p.add_argument("--limit", type=int)
    p.add_argument("--max-chunks", type=int)
    args = p.parse_args()
    if args.action == "infer":
        stage_infer(
            args.ckpt, limit=args.limit, max_chunks=args.max_chunks, device=args.device
        )
    else:
        stage_build(limit=args.limit, ckpt=args.ckpt, device=args.device)


if __name__ == "__main__":
    main()
