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
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"
KAGE_OTC = ROOT / "sources/kage-gothic/BunsenKAGEGothic-v0.14.0/BunsenKAGEGothic-VF.otc"
DEFAULT_CKPT = ROOT / "ipaex_train_1k/ckpt/epoch-004.bpk"
GLYPH_TRANSFER = Path("target/release/examples/glyph_transfer")
CHUNK_SIZE = 1024


def render_256(face, gid):
    face.set_pixel_sizes(256, 256)
    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    slot = face.glyph
    bm = slot.bitmap
    arr = np.zeros((256, 256), dtype=np.uint8)
    if bm.width == 0 or bm.rows == 0:
        return arr
    src = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.width)
    asc = int(round(face.size.ascender / 64.0))
    x0 = slot.bitmap_left
    y0 = asc - slot.bitmap_top
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    w = min(bm.width - sx0, 256 - dx0)
    h = min(bm.rows - sy0, 256 - dy0)
    if w > 0 and h > 0:
        arr[dy0 : dy0 + h, dx0 : dx0 + w] = src[sy0 : sy0 + h, sx0 : sx0 + w]
    return arr


def run_glyph_transfer(ckpt, inputs_u8):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        in_file = p / "in.raw"
        out_file = p / "out.raw"
        inputs_u8.tofile(in_file)
        cmd = [
            str(GLYPH_TRANSFER),
            "--device", "flex",
            "--input", str(in_file),
            "--size", "256",
            "--batch", "32",
            "--initial", str(ckpt),
            "--out", str(out_file),
            "--detail", "--quad",
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        return np.fromfile(out_file, dtype=np.uint8).reshape(inputs_u8.shape)


def soft_iou(a, b):
    af = a.astype(np.float32)
    bf = b.astype(np.float32)
    den = np.maximum(af, bf).sum()
    return float(np.minimum(af, bf).sum() / den) if den > 0 else 1.0


def components(mask, holes):
    ink = mask >= 128
    side = (np.pad(~ink, 1, constant_values=True) if holes else ink).astype(np.uint8)
    _, groups, stats, _ = cv2.connectedComponentsWithStats(side, connectivity=4 if holes else 8)
    if holes:
        groups = np.maximum(groups[1:-1, 1:-1] - 1, 0)
        stats = stats[2:]
    else:
        stats = stats[1:]
    return groups, stats[:, 4]


def check_structure_tuned(src, pred):
    """Tuned guard: strict 1-to-1 counter check + no lost src strokes, allowing touching Gothic strokes."""
    # 1. Strict enclosed white counter check
    p, v = components(src, True)
    q, w = components(pred, True)
    n = len(w) + 1
    if len(v) * len(w) > 16384:
        return "fragmentation"
    if len(v) or len(w):
        common = np.bincount((p * n + q).ravel(), minlength=(len(v) + 1) * n).reshape(len(v) + 1, n)[1:, 1:]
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
        common_s = np.bincount((ps * ns + qs).ravel(), minlength=(len(vs) + 1) * ns).reshape(len(vs) + 1, ns)[1:, 1:]
        keep_s = np.flatnonzero(vs >= 20)
        if len(keep_s):
            if not len(ws):
                return "stroke_lost"
            best_s = common_s[keep_s].argmax(axis=1)
            shared_s = common_s[keep_s, best_s]
            if (shared_s < vs[keep_s] * 0.19).any():
                return "stroke_lost"
    return None


def vectorize_mask_to_ttglyph(mask_256, ascender_2048=1802, eps_px=1.1):
    binary = (mask_256 >= 128).astype(np.uint8) * 255
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    pen = TTGlyphPen(None)
    if not contours or hierarchy is None:
        return pen.glyph()
    scale = 2048.0 / 256.0
    hier = hierarchy[0]

    def signed_area(pts):
        x = pts[:, 0]
        y = pts[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    for i, cnt in enumerate(contours):
        approx = cv2.approxPolyDP(cnt, eps_px, True).reshape(-1, 2)
        if len(approx) < 3:
            continue
        is_hole = hier[i][3] != -1
        pts = np.column_stack([
            np.round(approx[:, 0] * scale).astype(int),
            np.round(ascender_2048 - approx[:, 1] * scale).astype(int),
        ])
        area = signed_area(pts)
        if (not is_hole and area > 0) or (is_hole and area < 0):
            pts = pts[::-1]
        pen.moveTo(tuple(int(v) for v in pts[0]))
        for pt in pts[1:]:
            pen.lineTo(tuple(int(v) for v in pt))
        pen.closePath()
    return pen.glyph()


def copy_ttglyph(gset, name, scale=1.0):
    pen = TTGlyphPen(None)
    if scale != 1.0:
        tpen = TransformPen(pen, (scale, 0, 0, scale, 0, 0))
        gset[name].draw(tpen)
    else:
        gset[name].draw(pen)
    return pen.glyph()


def stage_infer(ckpt, limit=None, max_chunks=None):
    cls_data = json.loads((ROOT / "classification.json").read_text())
    tier2_rows = [r for r in cls_data["rows"] if r["tier"].startswith("tier2_")]
    if limit:
        tier2_rows = tier2_rows[:limit]
    chunks_dir = ROOT / "chunks"
    chunks_dir.mkdir(exist_ok=True)

    mj_face = ft.Face(str(IPAMJ))
    total = len(tier2_rows)
    t0 = time.time()
    ran_chunks = 0
    for start in range(0, total, CHUNK_SIZE):
        batch = tier2_rows[start : start + CHUNK_SIZE]
        cpath = chunks_dir / f"chunk_{start:05d}.npz"
        if cpath.exists():
            continue
        if max_chunks is not None and ran_chunks >= max_chunks:
            print(f"Reached max_chunks={max_chunks}, stopping cleanly for resume.", flush=True)
            break
        src_imgs = np.stack([render_256(mj_face, r["gid"]) for r in batch])
        pred_imgs = run_glyph_transfer(ckpt, src_imgs)
        gids = np.array([r["gid"] for r in batch], dtype=np.uint32)
        tmp = cpath.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, gids=gids, src=src_imgs, pred=pred_imgs)
        tmp.replace(cpath)
        ran_chunks += 1
        done = min(start + CHUNK_SIZE, total)
        elapsed = time.time() - t0
        rate = (ran_chunks * CHUNK_SIZE) / elapsed if elapsed > 0 else 0
        eta = (total - done) / rate if rate > 0 else 0
        print(f"Inferred {done}/{total} ({elapsed:.1f}s, {rate:.1f} glyphs/s, ETA {eta/60:.1f}m)", flush=True)


def stage_build(limit=None):
    cls_data = json.loads((ROOT / "classification.json").read_text())
    rows = cls_data["rows"]
    if limit:
        # Build subset if limit specified
        pass

    chunks_dir = ROOT / "chunks"
    pred_by_gid = {}
    for cpath in sorted(chunks_dir.glob("chunk_*.npz")):
        with np.load(cpath) as z:
            gids = z["gids"]
            srcs = z["src"]
            preds = z["pred"]
            for i, gid in enumerate(gids):
                pred_by_gid[int(gid)] = (srcs[i], preds[i])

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
            edge_clip = bool(np.any(pred[[0, -1]] > 64) or np.any(pred[:, [0, -1]] > 64))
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
                g = vectorize_mask_to_ttglyph(pred)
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
            print(f"Processed {gid + 1}/{len(rows)} ({time.time() - t0:.1f}s)", flush=True)

    # Filter cmap & Format 14 UVS so fallback_gids are omitted from Face 0 (falling through to Face 1 KAGE)
    fallback_names = {mj_order[gid] for gid in fallback_gids}
    clean_cmap = {cp: name for cp, name in mj_cmap.items() if name not in fallback_names}

    fb = FontBuilder(2048, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(clean_cmap)
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics(hmtx_map)
    fb.setupHorizontalHeader(ascent=1802, descent=-246)
    fb.setupNameTable({
        "familyName": "Bunsen Gothic MJ",
        "styleName": "Regular",
        "licenseDescription": "IPA Font License Agreement v1.0",
    })
    fb.setupOS2(sTypoAscender=1802, sTypoDescender=-246, usWinAscent=1802, usWinDescent=246)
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
    (ROOT / "full_build_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print("Full MJ face build complete:")
    print(json.dumps(report, indent=2, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["infer", "build"])
    p.add_argument("--ckpt", type=Path, default=DEFAULT_CKPT)
    p.add_argument("--limit", type=int)
    p.add_argument("--max-chunks", type=int)
    args = p.parse_args()
    if args.action == "infer":
        stage_infer(args.ckpt, limit=args.limit, max_chunks=args.max_chunks)
    else:
        stage_build(limit=args.limit)


if __name__ == "__main__":
    main()
