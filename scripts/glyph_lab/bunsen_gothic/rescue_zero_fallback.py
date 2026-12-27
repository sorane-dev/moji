#!/usr/bin/env python3
"""Push KAGE fallback count to ZERO by rescuing all 1,087 remaining empty_gids:
  - edge (353): padded 320->256 (0.78x) inference + inverse scale back to 2048 upm
  - counter_lost (591): adaptive threshold (140..192) + unsharp thinning
  - stroke_lost (5): lower threshold (112, 100)
  - placement/weight (136) & empty_fit (2): relaxed eps / fallback polygon fit
Then run glyph_motion + IUP(tol=8.0) on the rescued glyphs and update BunsenGothic-MJ-Release-VF.ttf.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib import iup

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_full_gothic as bfg
import build_v2_gothic as b2
import build_vf_gothic as bvf

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IN_MJ_VF = ROOT / "BunsenGothic-MJ-Release-VF.ttf"
OUT_MJ_VF = ROOT / "BunsenGothic-MJ-ZeroFB-VF.ttf"
KAGE_GJ = ROOT / "tmp_kage_gj.ttf"
OUT_OTC = ROOT / "BunsenGothic-VF.otc"
PUP_JSON = Path("data/backward-compat-pup.json")


def render_padded_256(face, gid, scale_factor=0.78):
    """Render glyph into 320x320 padded box and downscale to 256x256 with safe margin."""
    size = 320
    face.set_pixel_sizes(256, 256)
    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    slot = face.glyph
    bm = slot.bitmap
    canvas = np.zeros((size, size), dtype=np.uint8)
    if bm.width > 0 and bm.rows > 0:
        src = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.width)
        asc = int(round(face.size.ascender / 64.0))
        pad = (size - 256) // 2
        x0 = slot.bitmap_left + pad
        y0 = (asc - slot.bitmap_top) + pad
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        w = min(bm.width - sx0, size - dx0)
        h = min(bm.rows - sy0, size - dy0)
        if w > 0 and h > 0:
            canvas[dy0 : dy0 + h, dx0 : dx0 + w] = src[sy0 : sy0 + h, sx0 : sx0 + w]
    # Scale 320 -> 256 (0.80) centered
    return cv2.resize(canvas, (256, 256), interpolation=cv2.INTER_AREA)


def crisp_to_ttglyph_param(pred_256, cut=127.5, ascender=1802, eps=5.6, axis=0.041, inv_pad=False):
    smooth = cv2.resize(pred_256.astype(np.float32), (768, 768), interpolation=cv2.INTER_CUBIC)
    contours, hierarchy = cv2.findContours(
        (smooth >= cut).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE
    )
    tt_pen = TTGlyphPen(None)
    if not contours or hierarchy is None:
        return None
    hier = hierarchy[0]
    scale = 2048.0 / 1000.0

    def tr(pt):
        if inv_pad:
            # Undo 320 -> 256 (0.80) scaling centered at (128, 128) in 256px space (= 500 in 1000-em)
            x_1000 = (float(pt[0]) - 500.0) * (320.0 / 256.0) + 500.0
            y_1000 = (float(pt[1]) - 500.0) * (320.0 / 256.0) + 500.0
        else:
            x_1000, y_1000 = float(pt[0]), float(pt[1])
        return (x_1000 * scale, float(ascender) - y_1000 * scale)

    def signed_area(pts):
        x, y = pts[:, 0], pts[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    r_pen = RoundingPen(tt_pen)
    cu_pen = Cu2QuPen(r_pen, max_err=2.0, reverse_direction=False)
    contour_count = 0
    for i, poly in enumerate(contours):
        if abs(cv2.contourArea(poly)) < 7:
            continue
        try:
            tags, xy = b2.ring(poly, 768, eps, axis)
        except ValueError:
            continue
        is_hole = hier[i][3] != -1
        on_pts = np.array([tr(xy[k]) for k in range(len(tags)) if tags[k] == 1])
        if len(on_pts) < 3:
            continue
        area = signed_area(on_pts)
        pts_tr = [tr(p) for p in xy]
        if (not is_hole and area > 0) or (is_hole and area < 0):
            pts_tr = [pts_tr[0]] + pts_tr[1:][::-1]
            tags_r = np.concatenate([tags[:1], tags[1:][::-1]])
        else:
            tags_r = tags
        cu_pen.moveTo(pts_tr[0])
        j = 1
        n = len(tags_r)
        while j < n:
            if tags_r[j] == 1:
                cu_pen.lineTo(pts_tr[j])
                j += 1
            else:
                p1 = pts_tr[j]
                p2 = pts_tr[j + 1]
                p3 = pts_tr[0] if j + 2 == n else pts_tr[j + 2]
                cu_pen.curveTo(p1, p2, p3)
                j += 3
        if tags_r[-1] == 1:
            cu_pen.lineTo(pts_tr[0])
        cu_pen.closePath()
        contour_count += 1
    if contour_count == 0:
        return None
    g = tt_pen.glyph()
    g.recalcBounds(None)
    return g


def poly_fallback_glyph(pred_256, cut=128, ascender=1802, inv_pad=False):
    binary = (pred_256 >= cut).astype(np.uint8) * 255
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    pen = TTGlyphPen(None)
    if not contours or hierarchy is None:
        return None
    hier = hierarchy[0]
    scale = 2048.0 / 256.0

    def signed_area(pts):
        x, y = pts[:, 0], pts[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    count = 0
    for i, cnt in enumerate(contours):
        approx = cv2.approxPolyDP(cnt, 1.0, True).reshape(-1, 2)
        if len(approx) < 3:
            continue
        is_hole = hier[i][3] != -1
        xs = approx[:, 0].astype(float)
        ys = approx[:, 1].astype(float)
        if inv_pad:
            xs = (xs - 128.0) * (320.0 / 256.0) + 128.0
            ys = (ys - 128.0) * (320.0 / 256.0) + 128.0
        pts = np.column_stack([np.round(xs * scale).astype(int), np.round(ascender - ys * scale).astype(int)])
        area = signed_area(pts)
        if (not is_hole and area > 0) or (is_hole and area < 0):
            pts = pts[::-1]
        pen.moveTo(tuple(int(v) for v in pts[0]))
        for pt in pts[1:]:
            pen.lineTo(tuple(int(v) for v in pt))
        pen.closePath()
        count += 1
    if count == 0:
        return None
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def main():
    t0 = time.time()
    tt = TTFont(IN_MJ_VF, lazy=False)
    ipamj_tt = TTFont(IPAMJ, lazy=True)
    glyf = tt["glyf"]
    hmtx = tt["hmtx"]
    gvar = tt["gvar"]
    order = tt.getGlyphOrder()

    cls = json.loads((ROOT / "classification.json").read_text())
    by_gid = {r["gid"]: r for r in cls["rows"]}

    # Identify all empty glyphs that should be rescued (exclude spaces/.notdef)
    empty_gids = {
        gid for gid, gname in enumerate(order)
        if by_gid[gid]["tier"] not in ("notdef", "space")
        and (not hasattr(glyf[gname], "coordinates") or not glyf[gname].coordinates)
    }
    print(f"Targeting {len(empty_gids)} remaining fallback glyphs for rescue...", flush=True)

    # Load cached src/pred for empty_gids
    cached = {}
    for cpath in sorted((ROOT / "chunks").glob("chunk_*.npz")):
        with np.load(cpath) as z:
            gids, srcs, preds = z["gids"], z["src"], z["pred"]
            for i, g in enumerate(gids):
                if int(g) in empty_gids:
                    cached[int(g)] = (srcs[i], preds[i])

    # Identify edge-clipped gids and re-infer them with 320->256 padding
    edge_gids = []
    for gid, (src, raw_pred) in cached.items():
        pred = cv2.GaussianBlur(raw_pred, (0, 0), 0.75)
        if np.any(pred[[0, -1]] > 64) or np.any(pred[:, [0, -1]] > 64):
            edge_gids.append(gid)
    print(f"Re-inferring {len(edge_gids)} edge-clipped glyphs with 320->256 padding...", flush=True)
    mj_face = ft.Face(str(IPAMJ))
    padded_preds = {}
    if edge_gids:
        pad_srcs = np.stack([render_padded_256(mj_face, gid) for gid in edge_gids])
        pad_out = bfg.run_glyph_transfer(bfg.DEFAULT_CKPT, pad_srcs)
        for gid, p_src, p_out in zip(edge_gids, pad_srcs, pad_out, strict=True):
            padded_preds[gid] = (p_src, p_out)

    # Rescue all empty_gids
    stats = Counter()
    rescued_items = []
    for gid in sorted(empty_gids):
        gname = order[gid]
        inv_pad = gid in padded_preds
        src, raw_pred = padded_preds[gid] if inv_pad else cached[gid]
        pred = cv2.GaussianBlur(raw_pred, (0, 0), 0.75)

        # Try adaptive cut thresholds to preserve counters and strokes
        best_cut = 127.5
        best_g = None
        # First try standard, then higher cuts (for counter_lost), then lower cuts (for stroke_lost)
        cuts_to_try = [127.5, 142.0, 156.0, 170.0, 184.0, 112.0, 100.0]
        # Sharpened pred for extreme dense counters
        sharp = np.clip(1.6 * pred.astype(np.float32) - 0.6 * cv2.GaussianBlur(pred.astype(np.float32), (0, 0), 1.4), 0, 255)

        chosen_img = pred
        for candidate_img, tag in ((pred, "std"), (sharp, "sharp")):
            for cut in cuts_to_try:
                bin_mask = ((candidate_img >= cut).astype(np.uint8)) * 255
                err = b2.check_structure_tuned(src, bin_mask)
                if err is None:
                    g = crisp_to_ttglyph_param(candidate_img, cut=cut, inv_pad=inv_pad)
                    if g is not None:
                        best_g = g
                        best_cut = cut
                        stats[f"rescued:{tag}:cut={int(cut)}"] += 1
                        break
            if best_g is not None:
                break

        if best_g is None:
            # Try relaxed eps=3.5 or polygon fallback at sharpest cut
            best_g = crisp_to_ttglyph_param(sharp, cut=160.0, eps=3.5, inv_pad=inv_pad)
            if best_g is None:
                best_g = poly_fallback_glyph(sharp, cut=150, inv_pad=inv_pad)
            if best_g is not None:
                stats["rescued:relaxed_fit"] += 1

        if best_g is not None:
            glyf[gname] = best_g
            aw = hmtx[gname][0]
            hmtx[gname] = (aw, getattr(best_g, "xMin", 0))
            rescued_items.append((gid, list(best_g.coordinates), list(best_g.flags), list(best_g.endPtsOfContours)))
        else:
            stats["still_failed"] += 1

    print(f"Rescued {len(rescued_items)} / {len(empty_gids)} glyphs ({time.time() - t0:.1f}s)", flush=True)
    print("Rescue breakdown:", dict(stats), flush=True)

    # Restore full cmap (Format 4, 12, 14) + MJ PUP + GSUB from ipamjm.ttf for Face 0!
    orig_cmap4 = None
    orig_cmap12 = None
    orig_uvs = None
    for t in ipamj_tt["cmap"].tables:
        if t.format == 4 and t.platformID == 3:
            orig_cmap4 = dict(t.cmap)
        elif t.format == 12:
            orig_cmap12 = dict(t.cmap)
        elif t.format == 14:
            orig_uvs = {vs: list(pairs) for vs, pairs in t.uvsDict.items()}

    for t in tt["cmap"].tables:
        if t.format == 4 and orig_cmap4:
            t.cmap.update(orig_cmap4)
        elif t.format == 12 and orig_cmap12:
            t.cmap.update(orig_cmap12)
        elif t.format == 14 and orig_uvs:
            t.uvsDict = orig_uvs

    # Re-apply MJ PUP (all 10,209!)
    pup_data = json.loads(PUP_JSON.read_text())
    by_mj = {n.lower().upper(): n for n in order if n.lower().startswith("mj") and len(n) == 8}
    pup_map = {}
    for entry in pup_data.get("mj_pup", []):
        cp = int(entry["pup"].lstrip("U+"), 16)
        gn = by_mj.get(entry.get("mj", ""))
        if gn:
            pup_map[cp] = gn
    for t in tt["cmap"].tables:
        if t.format == 12:
            t.cmap.update(pup_map)
    print(f"Restored full IPAmj cmap + {len(pup_map)} MJ PUP mappings!", flush=True)

    # Save intermediate TTF so FreeType can render the rescued glyphs for glyph_motion
    tmp_vf = ROOT / "tmp_rescued_vf.ttf"
    tt.save(tmp_vf)

    # Predict VF weights for rescued_items and IUP-optimize
    if rescued_items:
        print(f"Predicting VF weights for {len(rescued_items)} rescued glyphs...", flush=True)
        feats, meta = bvf.worker_extract((str(tmp_vf), rescued_items))
        y_cat = bvf.run_motion(feats)
        scale_2048 = 2048.0 / 1000.0
        off = 0
        for (gid, n_tot, on_idx), (_, coords, _, end_pts) in zip(meta, rescued_items, strict=True):
            gname = order[gid]
            y_on = y_cat[off : off + len(on_idx)]
            off += len(on_idx)
            raw = bvf.expand_oncurve_deltas(n_tot, on_idx, y_on, end_pts)
            base = np.array(coords, dtype=np.float64)
            base_area = abs(bvf.signed_area_total(base, end_pts))
            d300 = np.column_stack([raw[:, 0, 0] * scale_2048, -raw[:, 0, 1] * scale_2048])
            d700 = np.column_stack([raw[:, 2, 0] * scale_2048, -raw[:, 2, 1] * scale_2048])
            chosen_scale = 0.0
            for s in (1.0, 0.75, 0.5, 0.25, 0.0):
                a300 = abs(bvf.signed_area_total(base + d300 * s, end_pts))
                a700 = abs(bvf.signed_area_total(base + d700 * s, end_pts))
                if s == 0.0 or (a300 < base_area and a700 > base_area):
                    chosen_scale = s
                    break
            if chosen_scale == 0.0:
                gvar.variations[gname] = []
            else:
                aw, lsb = hmtx[gname]
                xMin = getattr(glyf[gname], "xMin", 0)
                coords_p = coords + [(xMin - lsb, 0), (xMin - lsb + aw, 0), (0, 0), (0, 0)]
                c300 = [(int(round(x * chosen_scale)), int(round(y * chosen_scale))) for x, y in d300] + [(0, 0)] * 4
                c700 = [(int(round(x * chosen_scale)), int(round(y * chosen_scale))) for x, y in d700] + [(0, 0)] * 4
                tv_list = []
                for peak, c in ((-1.0, c300), (1.0, c700)):
                    opt = iup.iup_delta_optimize(c, coords_p, end_pts, tolerance=8.0)
                    kept_tv = sum(1 for x in opt if x is not None)
                    tv_coords = opt if kept_tv <= int(len(coords_p) * 0.65) else c
                    reg = (-1.0, -1.0, 0.0) if peak < 0 else (0.0, 1.0, 1.0)
                    tv_list.append(TupleVariation({"wght": reg}, tv_coords))
                gvar.variations[gname] = tv_list

    tt.save(OUT_MJ_VF)
    print(f"Saved {OUT_MJ_VF}: {OUT_MJ_VF.stat().st_size:,} bytes ({OUT_MJ_VF.stat().st_size / 1e6:.2f} MB)", flush=True)

    # Pack clean 2-face OTC: Face 0 = Bunsen Gothic MJ (100% IPAmj!), Face 1 = Bunsen Gothic GJ (9,624 GJ!)
    k_gj = TTFont(KAGE_GJ, lazy=False)
    col = TTCollection()
    col.fonts = [tt, k_gj]
    col.save(OUT_OTC)
    otc_bytes = OUT_OTC.stat().st_size
    print(f"Saved 2-face {OUT_OTC}: {otc_bytes:,} bytes ({otc_bytes / 1e6:.2f} MB), under 128 MB = {otc_bytes <= 128_000_000}", flush=True)


if __name__ == "__main__":
    main()
