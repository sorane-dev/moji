#!/usr/bin/env python3
"""Build v2 BunsenGothic-MJ-Regular.ttf with:
  1. Smooth quadratic Bezier curves (pan_crisp.ring + Cu2QuPen) for Tier 2 glyphs.
  2. Inherited vertical metrics (vhea/vmtx) and OpenType layout (GSUB vert/ccmp, GPOS halt/palt/vhal/vpal) from ipamjm.ttf.
  3. IPAex Gothic vertical alternates for Tier 1 punctuation/kana.
"""

import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import ttProgram

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"


def unit(x):
    return x / np.maximum(1.0e-6, np.linalg.norm(x, axis=1, keepdims=True))


def portion(k, raw):
    order = {int(p[0]) * 4096 + int(p[1]): i for i, p in enumerate(raw)}
    v = np.array([order[int(p[0]) * 4096 + int(p[1])] for p in k])
    length = (np.roll(v, -1) - v) % len(raw)
    if (length < 1).any() or length.sum() != len(raw):
        raise ValueError("retraced or degenerate ring")
    a = np.repeat(np.arange(len(k)), length)
    start = np.cumsum(length) - length
    t = (np.arange(len(a)) - start[a]) / length[a]
    return a, t, np.roll(raw, -v[0], axis=0)


def ring(raw, size, eps, axis):
    scale = 1000.0 / size
    pts = cv2.approxPolyDP(raw, eps / scale, True).reshape(-1, 2)
    if len(pts) < 3:
        raise ValueError("lost component")
    idx, t, all_xy = portion(pts, raw[:, 0])
    p = (pts + 0.5) * scale
    sample = (all_xy + 0.5) * scale
    mid = (t > 0.14) & (t < 0.86)
    chord = np.roll(p, -1, axis=0) - p
    n = len(p)
    length = np.linalg.norm(chord, axis=1)
    a = idx[mid]
    u = sample[mid]
    count = np.bincount(a, minlength=n)
    avg = np.stack([np.bincount(a, weights=col, minlength=n) for col in u.T], axis=1) / np.maximum(count[:, None], 1)
    avg[count < 2] = (p + 0.5 * chord)[count < 2]
    v = u - avg[a]
    along = (v * chord[a]).sum(1)
    tangent = np.stack([np.bincount(a, weights=col * along, minlength=n) for col in v.T], axis=1)
    tangent[count < 4] = chord[count < 4]
    direction = unit(tangent)
    wrong = (unit(chord) * direction).sum(1) < 0.94
    direction[wrong] = unit(chord)[wrong]
    follow = np.abs(direction) < axis + np.minimum(0.055, 2.4 / np.maximum(1, length[:, None]))
    align = follow.any(1) & (length > 10.0)
    direction[follow & align[:, None]] = 0
    direction = unit(direction)
    before = np.roll(direction, 1, axis=0)
    dot = (direction * before).sum(1)
    tangent = unit(direction + before)
    smooth = dot > 0.70
    prev = np.roll(avg, 1, axis=0)
    normal = np.column_stack((-direction[:, 1], direction[:, 0]))
    left = np.roll(normal, 1, axis=0)
    denom = (left * direction).sum(axis=1)
    shift = ((prev - avg) * left).sum(axis=1) / np.where(abs(denom) > 0.38, denom, 1.0)
    joint = avg + shift[:, None] * direction
    move = np.linalg.norm(joint - p, axis=1)
    ok = (~smooth) & (abs(denom) > 0.38) & (move < 2.35 * eps)
    p[ok] = joint[ok]
    straight = align & (length > 30.0)
    at = np.roll(straight, 1)
    tangent[at] = before[at]
    tangent[straight] = direction[straight]
    for j in (0, 1):
        keep = follow[:, j] & align
        p[keep, j] = avg[keep, j]
        p[(np.flatnonzero(keep) + 1) % n, j] = avg[keep, j]
    outgoing = np.where(smooth[:, None], tangent, direction)
    incoming = np.where(smooth[:, None], tangent, before)
    endpoint = np.roll(p, -1, axis=0)
    delta = endpoint - p
    span = np.linalg.norm(delta, axis=1)
    curved = (smooth | np.roll(smooth, -1)) & ~straight & (span > eps)
    a_c = p + outgoing * span[:, None] * 0.335
    b_c = endpoint - np.roll(incoming, -1, axis=0) * span[:, None] * 0.335
    widths = 1 + 2 * curved.astype(np.int64)
    starts = np.cumsum(widths) - widths
    xy = np.empty((int(widths.sum()), 2))
    tags = np.full(len(xy), 2, dtype=np.uint8)
    tags[starts] = 1
    xy[starts] = p
    xy[starts[curved] + 1] = a_c[curved]
    xy[starts[curved] + 2] = b_c[curved]
    return tags, xy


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
    p, v = components(src, True)
    q, w = components(pred, True)
    n = len(w) + 1
    if len(v) * len(w) > 16384:
        return "fragmentation"
    if len(v):
        common = np.bincount((p * n + q).ravel(), minlength=(len(v) + 1) * n).reshape(len(v) + 1, n)[1:, 1:]
        keep = np.flatnonzero(v >= 25)
        if len(keep):
            if not len(w):
                return "counter_lost"
            best = common[keep].argmax(axis=1)
            shared = common[keep, best]
            if (shared < v[keep] * 0.18).any():
                return "counter_lost"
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


def crisp_to_ttglyph(pred_256, ascender=1802, eps=5.6, axis=0.041):
    smooth = cv2.resize(pred_256.astype(np.float32), (768, 768), interpolation=cv2.INTER_CUBIC)
    contours, hierarchy = cv2.findContours(
        (smooth >= 127.5).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE
    )
    tt_pen = TTGlyphPen(None)
    if not contours or hierarchy is None:
        return None
    hier = hierarchy[0]
    scale = 2048.0 / 1000.0

    def tr(pt):
        return (float(pt[0]) * scale, float(ascender) - float(pt[1]) * scale)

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
            tags, xy = ring(poly, 768, eps, axis)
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


def process_chunk(cpath):
    """Evaluate and curve-fit all glyphs in one chunk."""
    cv2.setNumThreads(1)
    out = {}
    with np.load(cpath) as z:
        gids = z["gids"]
        srcs = z["src"]
        preds = z["pred"]
    for i, gid in enumerate(gids):
        gid = int(gid)
        src = srcs[i]
        pred = cv2.GaussianBlur(preds[i], (0, 0), 0.75)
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
            g = crisp_to_ttglyph(pred)
            if g is None:
                out[gid] = ("fallback", "empty_fit", None)
            else:
                out[gid] = ("pass", "pass", g)
        else:
            out[gid] = ("fallback", fail_reason, None)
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
    t0 = time.time()
    cls_data = json.loads((ROOT / "classification.json").read_text())
    rows = cls_data["rows"]

    chunk_paths = sorted((ROOT / "chunks").glob("chunk_*.npz"))
    print(f"Curve-fitting {len(chunk_paths)} chunks across 4 workers...")
    tier2_results = {}
    with ProcessPoolExecutor(max_workers=4) as ex:
        for done_i, res in enumerate(ex.map(process_chunk, chunk_paths), 1):
            tier2_results.update(res)
            if done_i % 10 == 0 or done_i == len(chunk_paths):
                print(f"  fitted chunks {done_i}/{len(chunk_paths)} ({time.time() - t0:.1f}s)", flush=True)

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
            status, reason, g = tier2_results.get(gid, ("fallback", "missing", None))
            if status == "pass" and g is not None:
                mj_glyf[gname] = g
                aw = mj_hmtx[gname][0]
                mj_hmtx[gname] = (aw, getattr(g, "xMin", 0))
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
                    for k in [k for k, v in st.mapping.items() if k in fallback_names or v in fallback_names]:
                        del st.mapping[k]

    # Update name table
    for rec in mj_tt["name"].names:
        if rec.nameID in (1, 4, 6, 16):
            s = {1: "Bunsen Gothic MJ", 4: "Bunsen Gothic MJ Regular", 6: "BunsenGothicMJ-Regular", 16: "Bunsen Gothic MJ"}[rec.nameID]
            rec.string = s.encode("utf-16-be") if rec.isUnicode() else s.encode("latin-1", "replace")

    out_path = ROOT / "BunsenGothic-MJ-v2-Regular.ttf"
    mj_tt.save(out_path)

    report = {
        "stats": dict(stats),
        "vert_tier1_copied": vert_copied,
        "fallback_count": len(fallback_names),
        "ttf_bytes": out_path.stat().st_size,
        "elapsed_s": round(time.time() - t0, 1),
    }
    (ROOT / "v2_build_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print("v2 build complete:")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
