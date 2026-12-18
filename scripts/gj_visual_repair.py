#!/usr/bin/env python3
"""Visual-guided GJ repair toolkit: diagnose, eval, apply, and compare-sheet.

Reuses WASM Fit-Gap evaluation via ``scripts/eval_gj_wasm.mjs`` and PNG helpers
from ``scripts/triage_gj_review.py`` so coordinate diagnosis, structural counter
checks, Gothic parity gating, and contact sheets reflect exact production scores.
"""

from __future__ import annotations

import argparse
import base64
from collections import deque
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import zlib

try:
    from scripts import triage_gj_review as triage
except ImportError:
    import triage_gj_review as triage


REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SCRIPT = REPO_ROOT / "scripts" / "eval_gj_wasm.mjs"
NATIVE_EVAL_BIN = REPO_ROOT / "target" / "release" / "moji-kage-ai"
INK_THRESHOLD = 102  # round(0.40 * 255) == 102


def kage_sha256(kage: str) -> str:
    return hashlib.sha256(kage.encode("utf-8")).hexdigest()


def read_png_gray_bytes(data: bytes, *, alpha_mask: bool = False) -> tuple[int, int, bytearray]:
    """Decode an uncompressed/filtered PNG byte buffer into 0..255 ink intensity."""
    pos = 8
    idat = bytearray()
    w = h = ctype = 0
    while pos < len(data):
        ln = struct.unpack_from(">I", data, pos)[0]
        tag = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, _, ctype = struct.unpack_from(">IIBB", payload, 0)
        elif tag == b"IDAT":
            idat.extend(payload)
    raw = zlib.decompress(bytes(idat))
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    stride = w * bpp
    recon = bytearray(h * stride)

    def paeth(a: int, b: int, c: int) -> int:
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        return a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)

    for y in range(h):
        ft = raw[y * (stride + 1)]
        row = raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)]
        dst = y * stride
        for x in range(stride):
            v = row[x]
            a = recon[dst + x - bpp] if x >= bpp else 0
            b = recon[dst - stride + x] if y > 0 else 0
            c = recon[dst - stride + x - bpp] if (x >= bpp and y > 0) else 0
            if ft == 1:
                v = (v + a) & 0xFF
            elif ft == 2:
                v = (v + b) & 0xFF
            elif ft == 3:
                v = (v + ((a + b) >> 1)) & 0xFF
            elif ft == 4:
                v = (v + paeth(a, b, c)) & 0xFF
            recon[dst + x] = v

    ink = bytearray(w * h)
    for i in range(w * h):
        if ctype == 6:
            r, g, b, a = recon[i * 4 : i * 4 + 4]
            if alpha_mask:
                ink[i] = a
            else:
                lum = (r + g + b) // 3
                ink[i] = 255 - ((lum * a + 255 * (255 - a)) // 255)
        elif ctype == 2:
            r, g, b = recon[i * 3 : i * 3 + 3]
            ink[i] = 255 - ((r + g + b) // 3)
        elif ctype == 0:
            ink[i] = 255 - recon[i]
        elif ctype == 4:
            lum, a = recon[i * 2 : i * 2 + 2]
            ink[i] = 255 - ((lum * a + 255 * (255 - a)) // 255)
    return w, h, ink


def decode_data_url_png(url: str) -> tuple[int, int, bytearray]:
    prefix = "data:image/png;base64,"
    if not url.startswith(prefix):
        raise ValueError(f"Unsupported PNG data URL prefix: {url[:40]!r}")
    return read_png_gray_bytes(base64.b64decode(url[len(prefix) :]), alpha_mask=True)


def _pixels_summary(pixels: list[int], tile: int) -> dict:
    x0 = tile
    y0 = tile
    x1 = -1
    y1 = -1
    sx = 0.0
    sy = 0.0
    scale = 200.0 / tile
    for idx in pixels:
        px = idx % tile
        py = idx // tile
        if px < x0:
            x0 = px
        if py < y0:
            y0 = py
        if px > x1:
            x1 = px
        if py > y1:
            y1 = py
        sx += (px + 0.5) * scale
        sy += (py + 0.5) * scale
    n = max(len(pixels), 1)
    return {
        "area": len(pixels),
        "bbox_px": [x0, y0, x1, y1],
        "bbox_kage": [
            round((x0 + 0.5) * scale, 1),
            round((y0 + 0.5) * scale, 1),
            round((x1 + 0.5) * scale, 1),
            round((y1 + 0.5) * scale, 1),
        ],
        "centroid_kage": [round(sx / n, 1), round(sy / n, 1)],
    }


def find_diff_blobs(
    ref_ink: bytes | bytearray,
    cand_ink: bytes | bytearray,
    *,
    extra: bool,
    min_area: int = 6,
    tile: int = 128,
) -> list[dict]:
    visited = bytearray(tile * tile)
    blobs: list[list[int]] = []
    q: deque[int] = deque()
    for start in range(tile * tile):
        if visited[start]:
            continue
        match = (
            (cand_ink[start] >= INK_THRESHOLD and ref_ink[start] < INK_THRESHOLD)
            if extra
            else (ref_ink[start] >= INK_THRESHOLD and cand_ink[start] < INK_THRESHOLD)
        )
        if not match:
            continue
        visited[start] = 1
        q.append(start)
        comp: list[int] = []
        while q:
            cur = q.popleft()
            comp.append(cur)
            x, y = cur % tile, cur // tile
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < tile and 0 <= ny < tile:
                    ni = ny * tile + nx
                    if not visited[ni]:
                        n_match = (
                            (cand_ink[ni] >= INK_THRESHOLD and ref_ink[ni] < INK_THRESHOLD)
                            if extra
                            else (ref_ink[ni] >= INK_THRESHOLD and cand_ink[ni] < INK_THRESHOLD)
                        )
                        if n_match:
                            visited[ni] = 1
                            q.append(ni)
        if len(comp) >= min_area:
            blobs.append(comp)
    blobs.sort(key=lambda b: (-len(b), b[0]))
    return [_pixels_summary(b, tile) for b in blobs]


def downsample_128_to_64(ink128: bytes | bytearray) -> bytearray:
    if len(ink128) != 128 * 128:
        raise ValueError(f"Expected 128x128 mask (16384 bytes), got {len(ink128)}")
    out = bytearray(64 * 64)
    for y in range(64):
        r0 = (2 * y) * 128
        r1 = r0 + 128
        dst_row = y * 64
        for x in range(64):
            c0 = 2 * x
            s = ink128[r0 + c0] + ink128[r0 + c0 + 1] + ink128[r1 + c0] + ink128[r1 + c0 + 1]
            out[dst_row + x] = (s + 2) // 4
    return out


def find_diff_blobs_64(
    ref128: bytes | bytearray,
    cand128: bytes | bytearray,
    *,
    extra: bool,
    min_area: int = 10,
) -> list[dict]:
    ref64 = downsample_128_to_64(ref128)
    cand64 = downsample_128_to_64(cand128)
    return find_diff_blobs(ref64, cand64, extra=extra, min_area=min_area, tile=64)


def find_enclosed_counters(ink: bytes | bytearray, *, tile: int = 128, min_area: int = 3) -> list[set[int]]:
    visited = bytearray(tile * tile)
    counters: list[set[int]] = []
    q: deque[int] = deque()
    for start in range(tile * tile):
        if visited[start] or ink[start] >= INK_THRESHOLD:
            continue
        visited[start] = 1
        q.append(start)
        comp: list[int] = []
        touches_border = False
        while q:
            cur = q.popleft()
            comp.append(cur)
            x, y = cur % tile, cur // tile
            if x == 0 or y == 0 or x == tile - 1 or y == tile - 1:
                touches_border = True
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < tile and 0 <= ny < tile:
                    ni = ny * tile + nx
                    if not visited[ni] and ink[ni] < INK_THRESHOLD:
                        visited[ni] = 1
                        q.append(ni)
        if not touches_border and len(comp) >= min_area:
            counters.append(set(comp))
    counters.sort(key=lambda c: (-len(c), min(c)))
    return counters


def analyze_masks(
    ref_ink: bytes | bytearray,
    mincho_ink: bytes | bytearray,
    gothic_ink: bytes | bytearray | None = None,
    tile: int = 128,
) -> dict:
    ref_ctrs = find_enclosed_counters(ref_ink, tile=tile)
    min_ctrs = find_enclosed_counters(mincho_ink, tile=tile)
    ref_union = set().union(*ref_ctrs) if ref_ctrs else set()
    min_union = set().union(*min_ctrs) if min_ctrs else set()

    opened_boxes = [
        _pixels_summary(sorted(c), tile) for c in ref_ctrs if not (c & min_union)
    ]
    new_boxes = [
        _pixels_summary(sorted(c), tile) for c in min_ctrs if not (c & ref_union)
    ]
    missing_blobs = find_diff_blobs(ref_ink, mincho_ink, extra=False, min_area=6, tile=tile)
    extra_blobs = find_diff_blobs(ref_ink, mincho_ink, extra=True, min_area=6, tile=tile)

    out = {
        "ref_counters": len(ref_ctrs),
        "mincho_counters": len(min_ctrs),
        "opened_counter_boxes": opened_boxes,
        "new_counter_boxes": new_boxes,
        "missing_blobs": missing_blobs,
        "extra_blobs": extra_blobs,
    }
    if gothic_ink is not None:
        got_ctrs = find_enclosed_counters(gothic_ink, tile=tile)
        got_dark = sum(1 for v in gothic_ink if v >= INK_THRESHOLD)
        out["gothic_counters"] = len(got_ctrs)
        out["gothic_zero_ctr"] = len(ref_ctrs) > 0 and len(got_ctrs) == 0
        out["gothic_ink"] = round(got_dark / float(tile * tile), 6)
    return out


def invoke_eval_wasm(
    catalog_path: Path,
    entries: list[dict],
    *,
    include_images: bool = False,
    run_gothic: bool = True,
) -> list[dict]:
    cmd = ["node", str(EVAL_SCRIPT), "--catalog", str(catalog_path)]
    if include_images:
        cmd.append("--include-images")
    if not run_gothic:
        cmd.append("--no-gothic")
    proc = subprocess.run(
        cmd,
        input=json.dumps(entries),
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"eval_gj_wasm.mjs failed (rc={proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def invoke_eval_native(
    catalog_path: Path,
    entries: list[dict],
    *,
    include_images: bool = False,
) -> list[dict]:
    cmd = [str(NATIVE_EVAL_BIN), "eval-batch", "--catalog", str(catalog_path)]
    if include_images:
        cmd.append("--include-images")
    proc = subprocess.run(
        cmd,
        input=json.dumps(entries),
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"moji-kage-ai eval-batch failed (rc={proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def parse_kage_entries(kage: str) -> list[dict]:
    out = []
    for idx, seg in enumerate(kage.split("$")):
        seg = seg.strip()
        if not seg:
            continue
        cols = seg.split(":")
        kind = "component" if cols[0] == "99" else f"stroke:{cols[0]}"
        pts: list[tuple[float, float]] = []
        if cols[0] == "99" and len(cols) >= 7:
            try:
                pts = [(float(cols[3]), float(cols[4])), (float(cols[5]), float(cols[6]))]
            except ValueError:
                pts = []
        else:
            for k in range(3, len(cols) - 1, 2):
                try:
                    pts.append((float(cols[k]), float(cols[k + 1])))
                except ValueError:
                    continue
        out.append({"idx": idx, "raw": seg, "kind": kind, "points": pts})
    return out


def _fill_rect_rgb(
    rgb: bytearray,
    w: int,
    h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
) -> None:
    for py in range(max(0, y0), min(h, y1 + 1)):
        row_off = py * w
        for px in range(max(0, x0), min(w, x1 + 1)):
            idx = (row_off + px) * 3
            rgb[idx], rgb[idx + 1], rgb[idx + 2] = color


def _draw_badge_rgb(
    rgb: bytearray,
    w: int,
    h: int,
    cx: int,
    cy: int,
    text: str,
    fg: tuple[int, int, int],
    bg: tuple[int, int, int] = (255, 255, 255),
    border: tuple[int, int, int] = (40, 40, 40),
) -> None:
    tw = max(len(text) * 6 - 1, 4)
    th = 7
    bx0 = max(1, min(w - tw - 4, cx - tw // 2 - 1))
    by0 = max(1, min(h - th - 4, cy - th // 2 - 1))
    bx1 = bx0 + tw + 2
    by1 = by0 + th + 2
    _fill_rect_rgb(rgb, w, h, bx0, by0, bx1, by1, bg)
    triage._draw_rect_rgb(rgb, w, h, bx0, by0, bx1, by1, border)
    triage._draw_text_rgb(rgb, w, h, bx0 + 2, by0 + 2, text, fg)


def _blit_gray_upscaled(
    rgb: bytearray,
    w: int,
    h: int,
    ox: int,
    oy: int,
    ink: bytes | bytearray,
    src_size: int,
    dst_size: int,
) -> None:
    for dy in range(dst_size):
        sy = min(src_size - 1, (dy * src_size) // dst_size)
        for dx in range(dst_size):
            sx = min(src_size - 1, (dx * src_size) // dst_size)
            v = 255 - ink[sy * src_size + sx]
            idx = ((oy + dy) * w + (ox + dx)) * 3
            rgb[idx], rgb[idx + 1], rgb[idx + 2] = v, v, v


def _blit_diff_upscaled(
    rgb: bytearray,
    w: int,
    h: int,
    ox: int,
    oy: int,
    ref_ink: bytes | bytearray,
    cand_ink: bytes | bytearray,
    src_size: int,
    dst_size: int,
) -> None:
    for dy in range(dst_size):
        sy = min(src_size - 1, (dy * src_size) // dst_size)
        for dx in range(dst_size):
            sx = min(src_size - 1, (dx * src_size) // dst_size)
            si = sy * src_size + sx
            rb = ref_ink[si] >= INK_THRESHOLD
            cb = cand_ink[si] >= INK_THRESHOLD
            if rb and cb:
                c = (75, 75, 75)
            elif rb:
                c = (235, 35, 35)
            elif cb:
                c = (35, 95, 240)
            else:
                c = (252, 252, 252)
            idx = ((oy + dy) * w + (ox + dx)) * 3
            rgb[idx], rgb[idx + 1], rgb[idx + 2] = c


def _draw_kage_with_ids(
    rgb: bytearray,
    w: int,
    h: int,
    ox: int,
    oy: int,
    kage: str,
    tile: int,
) -> None:
    entries = parse_kage_entries(kage)
    scale = tile / 200.0
    placed: list[tuple[int, int]] = []

    def place_anchor(ax: float, ay: float) -> tuple[int, int]:
        px = ox + max(10, min(tile - 12, round(ax)))
        py = oy + max(8, min(tile - 8, round(ay)))
        for step in range(8):
            if all(abs(px - ox0) >= 16 or abs(py - oy0) >= 10 for ox0, oy0 in placed):
                break
            py = oy + max(8, min(tile - 8, py - oy + (10 if step % 2 == 0 else -12)))
        placed.append((px, py))
        return px, py

    for ent in entries:
        pts = [(ox + x * scale, oy + y * scale) for x, y in ent["points"]]
        if ent["kind"] == "component" and len(pts) >= 2:
            x0, y0 = round(pts[0][0]), round(pts[0][1])
            x1, y1 = round(pts[1][0]), round(pts[1][1])
            triage._draw_rect_rgb(rgb, w, h, x0, y0, x1, y1, (185, 50, 210))
            triage._draw_rect_rgb(rgb, w, h, x0 + 1, y0 + 1, x1 - 1, y1 - 1, (185, 50, 210))
            bx, by = place_anchor(x0 - ox + 12, y0 - oy + 8)
            _draw_badge_rgb(rgb, w, h, bx, by, f"P{ent['idx']}", (150, 0, 190), border=(150, 0, 190))
        elif pts:
            for i in range(len(pts) - 1):
                triage._draw_line_rgb(rgb, w, h, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], (0, 165, 95))
            mid = pts[len(pts) // 2]
            if len(pts) == 2:
                mid = ((pts[0][0] + pts[1][0]) * 0.5, (pts[0][1] + pts[1][1]) * 0.5)
            bx, by = place_anchor(mid[0] - ox, mid[1] - oy)
            _draw_badge_rgb(rgb, w, h, bx, by, str(ent["idx"]), (230, 80, 0), border=(180, 60, 0))


def _draw_callout_boxes(
    rgb: bytearray,
    w: int,
    h: int,
    ox: int,
    oy: int,
    boxes: list[dict],
    color: tuple[int, int, int],
    tile: int,
    tag_prefix: str = "",
) -> None:
    scale = tile / 128.0
    for idx, b in enumerate(boxes):
        x0, y0, x1, y1 = b["bbox_px"]
        rx0 = ox + max(0, round(x0 * scale) - 2)
        ry0 = oy + max(0, round(y0 * scale) - 2)
        rx1 = ox + min(tile - 1, round((x1 + 1) * scale) + 1)
        ry1 = oy + min(tile - 1, round((y1 + 1) * scale) + 1)
        triage._draw_rect_rgb(rgb, w, h, rx0, ry0, rx1, ry1, color)
        triage._draw_rect_rgb(rgb, w, h, rx0 + 1, ry0 + 1, rx1 - 1, ry1 - 1, color)
        if tag_prefix:
            _draw_badge_rgb(rgb, w, h, min(ox + tile - 14, rx1 + 4), max(oy + 7, ry0), f"{tag_prefix}{idx}", color, border=color)


def topo_errors(quality: dict) -> int:
    t = quality.get("topology") or {}
    return int(t.get("missing_marks", 0)) + int(t.get("opened_counters", 0)) + int(t.get("new_counters", 0))


def blob_excess(quality: dict) -> int:
    return max(0, int(quality.get("max_extra_blob", 0)) - 22) + max(0, int(quality.get("max_missing_blob", 0)) - 18)


def check_patch_acceptance(
    *,
    before_q: dict,
    after_q: dict,
    before_analysis: dict,
    after_analysis: dict,
    gothic_ok: bool,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if not gothic_ok or after_analysis.get("gothic_ink", 0.0) <= 0.0:
        reasons.append("gothic_invalid_or_empty")

    bt = before_q.get("topology") or {}
    at = after_q.get("topology") or {}
    for key in ("missing_marks", "opened_counters", "new_counters"):
        if int(at.get(key, 0)) > int(bt.get(key, 0)):
            reasons.append(f"topology_regressed:{key}={bt.get(key, 0)}->{at.get(key, 0)}")

    if after_analysis.get("gothic_zero_ctr") and not before_analysis.get("gothic_zero_ctr"):
        reasons.append("gothic_zero_ctr_introduced")
    ref_ctrs = int(after_analysis.get("ref_counters", 0))
    b_gctrs = int(before_analysis.get("gothic_counters", 0))
    a_gctrs = int(after_analysis.get("gothic_counters", 0))
    if a_gctrs < max(0, min(b_gctrs, ref_ctrs) - 1):
        reasons.append(f"gothic_counter_drop:{b_gctrs}->{a_gctrs}(ref={ref_ctrs})")
    b_gink = float(before_analysis.get("gothic_ink", 0.0))
    a_gink = float(after_analysis.get("gothic_ink", 0.0))
    if a_gink > max(0.54, b_gink + 0.01):
        reasons.append(f"gothic_over_dark:{b_gink:.3f}->{a_gink:.3f}")

    b_iou = float(before_q.get("iou", 0.0))
    a_iou = float(after_q.get("iou", 0.0))
    promoted_hc = (
        before_q.get("status") != "HighConfidence"
        and after_q.get("status") == "HighConfidence"
        and a_iou >= b_iou - 0.015
        and a_iou >= 0.80
    )
    topo_improved = (
        topo_errors(after_q) < topo_errors(before_q)
        and a_iou >= b_iou - 0.010
        and a_iou >= 0.80
    )
    excess_delta = blob_excess(before_q) - blob_excess(after_q)
    excess_improved = excess_delta >= 5 and a_iou >= b_iou - 0.005
    if not (promoted_hc or topo_improved or excess_improved):
        reasons.append(
            f"no_qualifying_gain(st={before_q.get('status')}->{after_q.get('status')},"
            f"topo={topo_errors(before_q)}->{topo_errors(after_q)},"
            f"excess_drop={excess_delta},iou={b_iou:.4f}->{a_iou:.4f})"
        )
    return len(reasons) == 0, reasons


def cmd_diagnose(args: argparse.Namespace) -> None:
    catalog_path = Path(args.catalog)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    items_map = {it["figure_name"]: it for it in catalog["items"]}

    if args.ids:
        target_ids = [s.strip() for s in args.ids.split(",") if s.strip()]
    else:
        ts = json.loads(Path(args.from_triage).read_text(encoding="utf-8"))
        rows = ts["queue"]
        if args.tier:
            rows = [r for r in rows if r["tier"] == args.tier]
        if args.min_blob is not None:
            rows = [
                r
                for r in rows
                if max(int(r.get("max_missing_blob", 0)), int(r.get("max_extra_blob", 0))) >= args.min_blob
            ]
            rows.sort(
                key=lambda r: (
                    -max(int(r.get("max_missing_blob", 0)), int(r.get("max_extra_blob", 0))),
                    float(r.get("iou", 1.0)),
                    r["figure_name"],
                )
            )
        if args.limit is not None:
            rows = rows[: args.limit]
        target_ids = [r["figure_name"] for r in rows]

    req = [{"figure_name": fn, "kage": items_map[fn]["kage"]} for fn in target_ids]
    evals = invoke_eval_wasm(catalog_path, req, include_images=True)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tile = args.tile
    per_sheet = args.per_sheet
    pad = 8
    header_h = 24
    panel_gap = 4
    row_h = header_h + tile + pad
    img_w = pad * 2 + tile * 4 + panel_gap * 3

    manifest: list[dict] = []
    sheet_items: list[tuple[str, dict, dict, dict]] = []
    for ev in evals:
        fn = ev["figure_name"]
        if not ev.get("ok"):
            raise RuntimeError(f"WASM diagnosis failed for {fn}: {ev}")
        item = items_map[fn]
        _, _, ref_ink = decode_data_url_png(ev["images"]["reference"])
        _, _, min_ink = decode_data_url_png(ev["images"]["after"])
        _, _, got_ink = decode_data_url_png(ev["images"]["gothic_after"])
        analysis = analyze_masks(ref_ink, min_ink, got_ink, tile=128)
        deps_used: dict[str, str] = {}
        triage._collect_deps(item["kage"], catalog.get("dependencies") or {}, deps_used)
        rec = {
            "figure_name": fn,
            "glyphwiki_name": item.get("glyphwiki_name"),
            "provisional_codepoint_hex": item.get("provisional_codepoint_hex"),
            "quality": ev["after"],
            "base_kage_sha256": kage_sha256(item["kage"]),
            "kage": item["kage"],
            "kage_entries": [
                {"idx": e["idx"], "raw": e["raw"], "kind": e["kind"]}
                for e in parse_kage_entries(item["kage"])
            ],
            "expanded_components": deps_used,
            "missing_blobs": analysis["missing_blobs"][:3],
            "extra_blobs": analysis["extra_blobs"][:3],
            "opened_counter_boxes": analysis["opened_counter_boxes"],
            "new_counter_boxes": analysis["new_counter_boxes"],
            "ref_counters": analysis["ref_counters"],
            "mincho_counters": analysis["mincho_counters"],
            "gothic_counters": analysis["gothic_counters"],
            "gothic_ink": analysis["gothic_ink"],
        }
        manifest.append(rec)
        sheet_items.append((fn, rec, analysis, {"ref": ref_ink, "min": min_ink, "got": got_ink}))

    (out_dir / "diag.json").write_text(
        json.dumps({"catalog": str(catalog_path), "count": len(manifest), "items": manifest}, indent=2),
        encoding="utf-8",
    )

    sheet_paths: list[str] = []
    for s_idx in range(0, max(1, len(sheet_items)), per_sheet):
        chunk = sheet_items[s_idx : s_idx + per_sheet]
        if not chunk:
            continue
        title_h = 24
        img_h = title_h + pad + len(chunk) * row_h
        rgb = bytearray([246] * (img_w * img_h * 3))
        triage._draw_text_rgb(
            rgb,
            img_w,
            img_h,
            pad,
            8,
            f"DIAG {s_idx + 1}-{s_idx + len(chunk)} OF {len(sheet_items)} | REF | MIN+STROKE IDS | GOT | DIFF+BOXES",
            (25, 30, 35),
        )
        for r_idx, (fn, rec, analysis, imgs) in enumerate(chunk):
            ry = title_h + pad + r_idx * row_h
            q = rec["quality"]
            topo = q.get("topology") or {}
            hdr = (
                f"{fn} {rec.get('provisional_codepoint_hex', '')} "
                f"IOU={q['iou']:.3f} M={q['max_missing_blob']} E={q['max_extra_blob']} "
                f"OPEN={topo.get('opened_counters', 0)} NEW={topo.get('new_counters', 0)} "
                f"GCTR={analysis['gothic_counters']}"
            )
            triage._draw_text_rgb(rgb, img_w, img_h, pad, ry + 6, hdr, (20, 25, 30))
            py = ry + header_h
            ox0 = pad
            ox1 = ox0 + tile + panel_gap
            ox2 = ox1 + tile + panel_gap
            ox3 = ox2 + tile + panel_gap
            _blit_gray_upscaled(rgb, img_w, img_h, ox0, py, imgs["ref"], 128, tile)
            _blit_gray_upscaled(rgb, img_w, img_h, ox1, py, imgs["min"], 128, tile)
            _draw_kage_with_ids(rgb, img_w, img_h, ox1, py, rec["kage"], tile)
            _blit_gray_upscaled(rgb, img_w, img_h, ox2, py, imgs["got"], 128, tile)
            _blit_diff_upscaled(rgb, img_w, img_h, ox3, py, imgs["ref"], imgs["min"], 128, tile)
            _draw_callout_boxes(rgb, img_w, img_h, ox3, py, analysis["missing_blobs"][:3], (215, 155, 0), tile, "M")
            _draw_callout_boxes(rgb, img_w, img_h, ox3, py, analysis["extra_blobs"][:3], (215, 155, 0), tile, "E")
            _draw_callout_boxes(rgb, img_w, img_h, ox3, py, analysis["opened_counter_boxes"], (215, 0, 175), tile, "O")
            _draw_callout_boxes(rgb, img_w, img_h, ox3, py, analysis["new_counter_boxes"], (215, 0, 175), tile, "N")
            for ox in (ox0, ox1, ox2, ox3):
                triage._draw_rect_rgb(rgb, img_w, img_h, ox, py, ox + tile - 1, py + tile - 1, (200, 205, 210))
        out_png = out_dir / f"diag-{s_idx // per_sheet + 1:02d}.png"
        triage.write_rgb_png(out_png, img_w, img_h, rgb)
        sheet_paths.append(str(out_png))
    print(f"Diagnosed {len(manifest)} glyphs -> {out_dir / 'diag.json'} ({len(sheet_paths)} sheets)")


def evaluate_patches(catalog_path: Path, patches_path: Path) -> tuple[bool, list[dict]]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    items_map = {it["figure_name"]: it for it in catalog["items"]}
    doc = json.loads(patches_path.read_text(encoding="utf-8"))
    patches = doc.get("patches", doc) if isinstance(doc, dict) else doc

    eval_req = []
    pre_errors: dict[str, str] = {}
    for p in patches:
        fn = p["figure_name"]
        it = items_map.get(fn)
        if not it:
            pre_errors[fn] = "unknown_figure_name"
            continue
        cur_sha = kage_sha256(it["kage"])
        base_sha = p.get("base_kage_sha256")
        if base_sha != cur_sha:
            pre_errors[fn] = f"base_kage_sha256_mismatch(expected={cur_sha[:12]},got={str(base_sha)[:12]})"
            continue
        eval_req.append(
            {
                "figure_name": fn,
                "kage": p["after_kage"],
                "dependencies": p.get("dependencies") or {},
            }
        )

    wasm_by_name: dict[str, dict] = {}
    if eval_req:
        for res in invoke_eval_wasm(catalog_path, eval_req, include_images=True):
            wasm_by_name[res["figure_name"]] = res

    rows: list[dict] = []
    all_passed = True
    for p in patches:
        fn = p["figure_name"]
        if fn in pre_errors:
            all_passed = False
            rows.append({"figure_name": fn, "passed": False, "reasons": [pre_errors[fn]], "patch": p})
            continue
        res = wasm_by_name[fn]
        if not res.get("ok"):
            all_passed = False
            rows.append({"figure_name": fn, "passed": False, "reasons": [res.get("error", "wasm_error")], "wasm": res, "patch": p})
            continue
        _, _, ref_ink = decode_data_url_png(res["images"]["reference"])
        _, _, b_min_ink = decode_data_url_png(res["images"]["before"])
        _, _, a_min_ink = decode_data_url_png(res["images"]["after"])
        _, _, b_got_ink = decode_data_url_png(res["images"]["gothic_before"])
        _, _, a_got_ink = decode_data_url_png(res["images"]["gothic_after"])
        before_analysis = analyze_masks(ref_ink, b_min_ink, b_got_ink, tile=128)
        after_analysis = analyze_masks(ref_ink, a_min_ink, a_got_ink, tile=128)
        passed, reasons = check_patch_acceptance(
            before_q=res["before"],
            after_q=res["after"],
            before_analysis=before_analysis,
            after_analysis=after_analysis,
            gothic_ok=bool(res.get("gothic_ok")),
        )
        if not passed:
            all_passed = False
        rows.append(
            {
                "figure_name": fn,
                "passed": passed,
                "reasons": reasons,
                "patch": p,
                "wasm": res,
                "before_analysis": before_analysis,
                "after_analysis": after_analysis,
                "imgs": {
                    "ref": ref_ink,
                    "b_min": b_min_ink,
                    "a_min": a_min_ink,
                    "a_got": a_got_ink,
                },
            }
        )
    return all_passed, rows


def _print_eval_table(rows: list[dict]) -> None:
    hdr = f"{'FIGURE':8} {'RES':4} {'STATUS':19} {'IOU':15} {'M':7} {'E':7} {'TOPO':6} {'GCTR':6} {'REASONS'}"
    print(hdr)
    for r in rows:
        fn = r["figure_name"]
        if "wasm" not in r or not r["wasm"].get("ok"):
            print(f"{fn:8} FAIL {'-':19} {'-':15} {'-':7} {'-':7} {'-':6} {'-':6} {','.join(r['reasons'])}")
            continue
        bq = r["wasm"]["before"]
        aq = r["wasm"]["after"]
        ba = r["before_analysis"]
        aa = r["after_analysis"]
        st = f"{bq['status'][:2]}->{aq['status'][:2]}"
        iou = f"{bq['iou']:.4f}->{aq['iou']:.4f}"
        m = f"{bq['max_missing_blob']}->{aq['max_missing_blob']}"
        e = f"{bq['max_extra_blob']}->{aq['max_extra_blob']}"
        tp = f"{topo_errors(bq)}->{topo_errors(aq)}"
        gc = f"{ba['gothic_counters']}->{aa['gothic_counters']}"
        verdict = "PASS" if r["passed"] else "FAIL"
        print(f"{fn:8} {verdict:4} {st:19} {iou:15} {m:7} {e:7} {tp:6} {gc:6} {','.join(r['reasons']) or 'ok'}")


def cmd_eval(args: argparse.Namespace) -> int:
    all_passed, rows = evaluate_patches(Path(args.catalog), Path(args.patches))
    _print_eval_table(rows)
    if args.out_json:
        summary = [
            {
                "figure_name": r["figure_name"],
                "passed": r["passed"],
                "reasons": r["reasons"],
                "before": r.get("wasm", {}).get("before"),
                "after": r.get("wasm", {}).get("after"),
                "before_gothic": {
                    k: r["before_analysis"][k]
                    for k in ("gothic_counters", "gothic_zero_ctr", "gothic_ink")
                    if "before_analysis" in r and k in r["before_analysis"]
                },
                "after_gothic": {
                    k: r["after_analysis"][k]
                    for k in ("gothic_counters", "gothic_zero_ctr", "gothic_ink")
                    if "after_analysis" in r and k in r["after_analysis"]
                },
            }
            for r in rows
        ]
        Path(args.out_json).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0 if all_passed else 1


def cmd_apply(args: argparse.Namespace) -> int:
    catalog_path = Path(args.catalog)
    patches_path = Path(args.patches)
    all_passed, rows = evaluate_patches(catalog_path, patches_path)
    _print_eval_table(rows)
    if not all_passed:
        print("Aborting apply: at least one patch failed the strict acceptance gate.", file=sys.stderr)
        return 1

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    items_map = {it["figure_name"]: it for it in catalog["items"]}
    status_map = {"HighConfidence": "high_confidence", "NeedsReview": "needs_review", "Abstain": "abstain"}
    applied = 0
    for r in rows:
        it = items_map[r["figure_name"]]
        res = r["wasm"]
        p = r["patch"]
        it["kage"] = res["kage"]
        src = it.get("source_reference") or ""
        if "+visual-repair" not in src:
            it["source_reference"] = f"{src}+visual-repair" if src else "visual-repair"
        rf = it.get("render_fit")
        if isinstance(rf, dict) and rf.get("applies_to_item") is True:
            it["render_fit"] = {"source": "catalog_updated", "applies_to_item": False}
        it["quality"] = res["after"]
        if it.get("reviewer_status") in ("high_confidence", "needs_review", "abstain", "ai_draft"):
            it["reviewer_status"] = status_map[res["after"]["status"]]
        deps = catalog.setdefault("dependencies", {})
        for k, v in (p.get("dependencies") or {}).items():
            if k not in deps:
                deps[k] = v
        for k, v in (res.get("added_dependencies") or {}).items():
            if k not in deps:
                deps[k] = v
        applied += 1

    if args.phase:
        catalog["generated_phase"] = args.phase
    out_path = Path(args.out)
    out_path.write_text(json.dumps(catalog), encoding="utf-8")

    if getattr(args, "showcase", None):
        showcase_path = Path(args.showcase)
        showcase = json.loads(showcase_path.read_text(encoding="utf-8"))
        showcase["generated_phase"] = catalog.get("generated_phase")
        patched_names = {r["figure_name"] for r in rows}
        cat_deps = catalog.get("dependencies") or {}
        show_deps = showcase.setdefault("dependencies", {})

        def _sync_deps(kage_str: str) -> None:
            stack = [kage_str]
            seen_refs: set[str] = set()
            while stack:
                cur_k = stack.pop()
                for entry in cur_k.split("$"):
                    if entry.startswith("99:"):
                        cols = entry.split(":")
                        if len(cols) >= 8:
                            key = cols[7]
                            if key not in seen_refs:
                                seen_refs.add(key)
                                if key not in show_deps and key in cat_deps:
                                    show_deps[key] = cat_deps[key]
                                    stack.append(cat_deps[key])

        show_synced = 0
        for row in showcase.get("items", []):
            fn = row.get("figure_name")
            if fn in patched_names and fn in items_map:
                cat_it = items_map[fn]
                for field in ("kage", "quality", "reviewer_status", "source_reference", "render_fit"):
                    row[field] = cat_it[field]
                if row.get("candidates"):
                    row["candidates"][0]["kage"] = cat_it["kage"]
                    row["candidates"][0]["quality"] = cat_it["quality"]
                    row["candidates"][0]["source_reference"] = cat_it["source_reference"]
                _sync_deps(cat_it["kage"])
                for cand in row.get("candidates") or []:
                    _sync_deps(cand["kage"])
                show_synced += 1
        showcase_path.write_text(json.dumps(showcase), encoding="utf-8")
        print(
            f"Applied {applied} verified patches -> {out_path} "
            f"(phase={catalog.get('generated_phase')}, showcase_synced={show_synced})"
        )
        return 0

    print(f"Applied {applied} verified patches -> {out_path} (phase={catalog.get('generated_phase')})")
    return 0


def cmd_compare_sheet(args: argparse.Namespace) -> int:
    all_passed, rows = evaluate_patches(Path(args.catalog), Path(args.patches))
    valid_rows = [r for r in rows if "imgs" in r]
    if not valid_rows:
        raise RuntimeError("No valid rows with rendered images to compare")
    tile = args.tile
    pad = 8
    header_h = 20
    panel_gap = 4
    row_h = header_h + tile + pad
    img_w = pad * 2 + tile * 5 + panel_gap * 4
    title_h = 22
    img_h = title_h + pad + len(valid_rows) * row_h
    rgb = bytearray([246] * (img_w * img_h * 3))
    triage._draw_text_rgb(
        rgb,
        img_w,
        img_h,
        pad,
        7,
        f"COMPARE {len(valid_rows)} PATCHES | REF | BEFORE MIN | AFTER MIN | AFTER GOT | AFTER DIFF",
        (25, 30, 35),
    )
    for r_idx, r in enumerate(valid_rows):
        fn = r["figure_name"]
        bq = r["wasm"]["before"]
        aq = r["wasm"]["after"]
        ry = title_h + pad + r_idx * row_h
        hdr = (
            f"{fn} {'PASS' if r['passed'] else 'FAIL'} {bq['status'][:2]}->{aq['status'][:2]} "
            f"IOU={bq['iou']:.3f}->{aq['iou']:.3f} "
            f"M={bq['max_missing_blob']}->{aq['max_missing_blob']} "
            f"E={bq['max_extra_blob']}->{aq['max_extra_blob']} "
            f"TOPO={topo_errors(bq)}->{topo_errors(aq)}"
        )
        triage._draw_text_rgb(rgb, img_w, img_h, pad, ry + 5, hdr, (20, 120, 40) if r["passed"] else (180, 30, 30))
        py = ry + header_h
        oxs = [pad + i * (tile + panel_gap) for i in range(5)]
        imgs = r["imgs"]
        _blit_gray_upscaled(rgb, img_w, img_h, oxs[0], py, imgs["ref"], 128, tile)
        _blit_gray_upscaled(rgb, img_w, img_h, oxs[1], py, imgs["b_min"], 128, tile)
        _blit_gray_upscaled(rgb, img_w, img_h, oxs[2], py, imgs["a_min"], 128, tile)
        _blit_gray_upscaled(rgb, img_w, img_h, oxs[3], py, imgs["a_got"], 128, tile)
        _blit_diff_upscaled(rgb, img_w, img_h, oxs[4], py, imgs["ref"], imgs["a_min"], 128, tile)
        for ox in oxs:
            triage._draw_rect_rgb(rgb, img_w, img_h, ox, py, ox + tile - 1, py + tile - 1, (200, 205, 210))
    out_png = Path(args.out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    triage.write_rgb_png(out_png, img_w, img_h, rgb)
    print(f"Wrote compare sheet ({len(valid_rows)} glyphs, all_passed={all_passed}) -> {out_png}")
    return 0


def _fmt_kage_num(val: float) -> str:
    r = round(val, 1)
    if abs(r - round(r)) < 1e-9:
        return str(int(round(r)))
    return f"{r:.1f}"


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _point_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx = bx - ax
    vy = by - ay
    d2 = vx * vx + vy * vy
    if d2 <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / d2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _entry_dist_to_blob(entry: dict, blob: dict) -> tuple[float, float, float]:
    pts = entry.get("points") or []
    if not pts:
        return (1e9, 1e9, 1e9)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ex0, ex1 = min(xs), max(xs)
    ey0, ey1 = min(ys), max(ys)
    bx0, by0, bx1, by1 = blob["bbox_kage"]
    cx, cy = blob["centroid_kage"]
    dx = max(0.0, ex0 - bx1, bx0 - ex1)
    dy = max(0.0, ey0 - by1, by0 - ey1)
    bbox_dist = math.hypot(dx, dy)
    span_area = max(1.0, (ex1 - ex0) * (ey1 - ey0))

    if entry["kind"] == "component":
        if ex0 <= cx <= ex1 and ey0 <= cy <= ey1:
            detail_dist = min(abs(cx - ex0), abs(ex1 - cx), abs(cy - ey0), abs(ey1 - cy))
        else:
            detail_dist = math.hypot(max(0.0, ex0 - cx, cx - ex1), max(0.0, ey0 - cy, cy - ey1))
        return (bbox_dist, detail_dist, span_area)

    if len(pts) == 1:
        detail_dist = math.hypot(cx - pts[0][0], cy - pts[0][1])
    else:
        detail_dist = min(
            _point_seg_dist(cx, cy, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
            for i in range(len(pts) - 1)
        )
    return (bbox_dist, detail_dist, span_area)


def _select_target_blobs(
    ref128: bytes | bytearray,
    cand128: bytes | bytearray,
    quality: dict,
) -> list[dict]:
    m_over = max(0, int(quality.get("max_missing_blob", 0)) - 18)
    e_over = max(0, int(quality.get("max_extra_blob", 0)) - 22)

    m_blobs = find_diff_blobs_64(ref128, cand128, extra=False, min_area=10)
    if m_over > 0 and not m_blobs:
        m_blobs = find_diff_blobs_64(ref128, cand128, extra=False, min_area=4)
    e_blobs = find_diff_blobs_64(ref128, cand128, extra=True, min_area=10)
    if e_over > 0 and not e_blobs:
        e_blobs = find_diff_blobs_64(ref128, cand128, extra=True, min_area=4)

    chosen: list[dict] = []
    if m_over > 0 and e_over > 0:
        primary, secondary = (m_blobs, e_blobs) if m_over >= e_over else (e_blobs, m_blobs)
        if primary:
            chosen.append(primary[0])
        if secondary:
            chosen.append(secondary[0])
        elif len(primary) > 1:
            chosen.append(primary[1])
    elif m_over > 0:
        chosen.extend(m_blobs[:2])
    elif e_over > 0:
        chosen.extend(e_blobs[:2])
    else:
        combined = sorted(m_blobs + e_blobs, key=lambda b: -b["area"])
        chosen.extend(combined[:2])
    return chosen[:2]


def _select_nearby_entries(entries: list[dict], blobs: list[dict], max_entries: int = 5) -> list[dict]:
    if not entries or not blobs:
        return []
    scored: list[tuple[float, float, float, dict]] = []
    for ent in entries:
        best_score = min((_entry_dist_to_blob(ent, b) for b in blobs), default=(1e9, 1e9, 1e9))
        if best_score[0] < 1e8:
            scored.append((*best_score, ent))
    if not scored:
        return []
    within = [s for s in scored if s[0] <= 10.0]
    pool = within if within else [s for s in scored if s[0] <= 35.0]
    if not pool:
        pool = scored
    pool.sort(key=lambda item: (item[1], item[0], item[2], item[3]["idx"]))

    selected = [item[3] for item in pool[:max_entries]]
    sel_ids = {e["idx"] for e in selected}
    # Ensure at least one enclosing/adjacent 99: component within margin is tried if present
    for item in pool:
        if item[3]["kind"] == "component" and item[0] <= 10.0 and item[3]["idx"] not in sel_ids:
            selected.append(item[3])
            break
    return selected[:6]


def expand_single_component_inline(
    kage: str,
    entry_idx: int,
    deps: dict[str, str],
    *,
    max_depth: int = 4,
    max_entries: int = 48,
) -> str | None:
    raw_segs = [s.strip() for s in kage.split("$")]
    if entry_idx < 0 or entry_idx >= len(raw_segs) or not raw_segs[entry_idx]:
        return None
    non_empty_before = sum(1 for s in raw_segs[:entry_idx] if s)
    non_empty_after = sum(1 for s in raw_segs[entry_idx + 1 :] if s)

    def _is_zero_field(val: str) -> bool:
        v = val.strip()
        if not v:
            return True
        try:
            return abs(float(v)) <= 1e-6
        except ValueError:
            return False

    def _parse_pure_box_99(cols: list[str]) -> tuple[float, float, float, float, str] | None:
        if cols[0] != "99" or len(cols) < 8:
            return None
        if not (_is_zero_field(cols[1]) and _is_zero_field(cols[2])):
            return None
        if any(not _is_zero_field(c) for c in cols[8:]):
            return None
        try:
            x1, y1, x2, y2 = float(cols[3]), float(cols[4]), float(cols[5]), float(cols[6])
        except ValueError:
            return None
        if abs(x2 - x1) < 1e-6 or abs(y2 - y1) < 1e-6:
            return None
        name = cols[7].strip()
        if not name:
            return None
        return (x1, y1, x2, y2, name)

    def _expand_comp(
        comp_name: str,
        ax0: float,
        ay0: float,
        ax1: float,
        ay1: float,
        depth: int,
        visiting: set[str],
    ) -> list[str] | None:
        if depth > max_depth or comp_name in visiting:
            return None
        comp_def = deps.get(comp_name)
        if comp_def is None and "@" in comp_name:
            comp_def = deps.get(comp_name.split("@", 1)[0])
        if comp_def is None:
            return None
        sub_visiting = visiting | {comp_name}
        expanded: list[str] = []
        for seg in comp_def.split("$"):
            seg = seg.strip()
            if not seg:
                continue
            cols = seg.split(":")
            try:
                raw_type = int(cols[0])
            except ValueError:
                return None
            if raw_type == 99:
                box = _parse_pure_box_99(cols)
                if box is None:
                    return None
                cx0, cy0, cx1, cy1, sub_name = box
                nx0 = ax0 + (cx0 / 200.0) * (ax1 - ax0)
                ny0 = ay0 + (cy0 / 200.0) * (ay1 - ay0)
                nx1 = ax0 + (cx1 / 200.0) * (ax1 - ax0)
                ny1 = ay0 + (cy1 / 200.0) * (ay1 - ay0)
                sub_lines = _expand_comp(sub_name, nx0, ny0, nx1, ny1, depth + 1, sub_visiting)
                if sub_lines is None:
                    return None
                expanded.extend(sub_lines)
            elif raw_type == 0 or raw_type < 0:
                return None
            else:
                base_type = raw_type % 100
                if base_type == 1:
                    coord_end = 7
                elif base_type in (2, 3, 4):
                    coord_end = 9
                elif base_type in (6, 7):
                    coord_end = 11
                else:
                    return None
                if len(cols) < coord_end:
                    return None
                new_cols = list(cols)
                try:
                    for k in range(3, coord_end, 2):
                        px = float(cols[k])
                        py = float(cols[k + 1])
                        mx = _clamp(ax0 + (px / 200.0) * (ax1 - ax0), 0.0, 200.0)
                        my = _clamp(ay0 + (py / 200.0) * (ay1 - ay0), 0.0, 200.0)
                        new_cols[k] = _fmt_kage_num(mx)
                        new_cols[k + 1] = _fmt_kage_num(my)
                except ValueError:
                    return None
                expanded.append(":".join(new_cols))
            if non_empty_before + len(expanded) + non_empty_after > max_entries:
                return None
        return expanded

    root_cols = raw_segs[entry_idx].split(":")
    root_box = _parse_pure_box_99(root_cols)
    if root_box is None:
        return None
    rx0, ry0, rx1, ry1, root_name = root_box
    inlined = _expand_comp(root_name, rx0, ry0, rx1, ry1, 1, set())
    if inlined is None or not inlined:
        return None
    out_segs: list[str] = []
    for i, seg in enumerate(raw_segs):
        if i == entry_idx:
            out_segs.extend(inlined)
        elif seg:
            out_segs.append(seg)
    return "$".join(out_segs)


def _generate_entry_candidates(kage: str, entry: dict, *, allow_drop: bool = False) -> list[tuple[str, str]]:
    segs = [s.strip() for s in kage.split("$")]
    idx = entry["idx"]
    if idx < 0 or idx >= len(segs) or not segs[idx]:
        return []
    cols = segs[idx].split(":")
    out: list[tuple[str, str]] = []
    shift_deltas = (-0.4, 0.4, -0.8, 0.8, -1.2, 1.2, -2.0, 2.0, -3.0, 3.0)
    stretch_deltas = (-2.5, 2.5, -5.0, 5.0)

    def _emit(desc: str, new_cols: list[str]) -> None:
        new_segs = list(segs)
        new_segs[idx] = ":".join(new_cols)
        new_kage = "$".join(s for s in new_segs if s)
        if new_kage != kage:
            out.append((desc, new_kage))

    if cols[0] == "99" and len(cols) >= 7:
        try:
            x1, y1, x2, y2 = float(cols[3]), float(cols[4]), float(cols[5]), float(cols[6])
        except ValueError:
            return []
        c99 = lambda v: _clamp(v, -12.0, 212.0)

        def _emit99(desc: str, nx1: float, ny1: float, nx2: float, ny2: float) -> None:
            if nx2 < nx1 + 4.0 or ny2 < ny1 + 4.0:
                return
            nc = list(cols)
            nc[3] = _fmt_kage_num(nx1)
            nc[4] = _fmt_kage_num(ny1)
            nc[5] = _fmt_kage_num(nx2)
            nc[6] = _fmt_kage_num(ny2)
            _emit(desc, nc)

        for d in shift_deltas:
            _emit99(f"[{idx}]99 x{d:+.1f}", c99(x1 + d), y1, c99(x2 + d), y2)
            _emit99(f"[{idx}]99 y{d:+.1f}", x1, c99(y1 + d), x2, c99(y2 + d))
        for d in shift_deltas:
            _emit99(f"[{idx}]99 x1{d:+.1f}", c99(x1 + d), y1, x2, y2)
            _emit99(f"[{idx}]99 x2{d:+.1f}", x1, y1, c99(x2 + d), y2)
            _emit99(f"[{idx}]99 y1{d:+.1f}", x1, c99(y1 + d), x2, y2)
            _emit99(f"[{idx}]99 y2{d:+.1f}", x1, y1, x2, c99(y2 + d))
        return out

    if len(cols) < 7:
        return []
    try:
        kind_num = int(cols[0])
    except ValueError:
        return []
    if kind_num == 0:
        return []

    pt_pairs: list[tuple[int, int]] = []
    pts: list[tuple[float, float]] = []
    for k in range(3, len(cols) - 1, 2):
        try:
            pts.append((float(cols[k]), float(cols[k + 1])))
            pt_pairs.append((k, k + 1))
        except ValueError:
            continue
    if len(pts) < 2:
        return []

    cst = lambda v: _clamp(v, 0.0, 200.0)

    def _emit_pts(desc: str, new_pts: list[tuple[float, float]]) -> None:
        nc = list(cols)
        for (ix, iy), (px, py) in zip(pt_pairs, new_pts):
            nc[ix] = _fmt_kage_num(cst(px))
            nc[iy] = _fmt_kage_num(cst(py))
        _emit(desc, nc)

    # Tier 1: fine sub-pixel + small/medium axis shifts before style toggles
    for d in (-0.4, 0.4, -0.8, 0.8, -1.2, 1.2, -2.0, 2.0):
        _emit_pts(f"[{idx}] x{d:+.1f}", [(x + d, y) for x, y in pts])
        _emit_pts(f"[{idx}] y{d:+.1f}", [(x, y + d) for x, y in pts])

    base_kind = kind_num % 100
    if base_kind in (1, 2, 3, 4, 6, 7) and 0 < kind_num < 200:
        alt_kind = kind_num + 100 if kind_num < 100 else kind_num - 100
        nc = list(cols)
        nc[0] = str(alt_kind)
        _emit(f"[{idx}] {'narrow' if alt_kind >= 100 else 'normal'}", nc)
    if cols[1] in ("0", "2"):
        nc = list(cols)
        nc[1] = "2" if cols[1] == "0" else "0"
        _emit(f"[{idx}] head={nc[1]}", nc)
    if cols[2] in ("0", "2"):
        nc = list(cols)
        nc[2] = "2" if cols[2] == "0" else "0"
        _emit(f"[{idx}] tail={nc[2]}", nc)
    if allow_drop and entry.get("kind") != "component" and sum(1 for s in segs if s) >= 4:
        dropped_kage = "$".join(s for i, s in enumerate(segs) if i != idx and s)
        if dropped_kage and dropped_kage != kage:
            out.append((f"[{idx}] drop", dropped_kage))

    def _add_endpoint_stretches(deltas: tuple[float, ...]) -> None:
        dx0 = pts[0][0] - pts[1][0]
        dy0 = pts[0][1] - pts[1][1]
        n0 = math.hypot(dx0, dy0)
        if n0 > 0.5:
            ux, uy = dx0 / n0, dy0 / n0
            for d in deltas:
                np = list(pts)
                np[0] = (pts[0][0] + ux * d, pts[0][1] + uy * d)
                _emit_pts(f"[{idx}] p0{d:+.1f}", np)
        dx1 = pts[-1][0] - pts[-2][0]
        dy1 = pts[-1][1] - pts[-2][1]
        n1 = math.hypot(dx1, dy1)
        if n1 > 0.5:
            ux, uy = dx1 / n1, dy1 / n1
            for d in deltas:
                np = list(pts)
                np[-1] = (pts[-1][0] + ux * d, pts[-1][1] + uy * d)
                _emit_pts(f"[{idx}] p{len(pts)-1}{d:+.1f}", np)

    _add_endpoint_stretches((-2.5, 2.5))

    # Tier 2: larger shifts, midpoint tweaks, larger stretches
    for d in (-3.0, 3.0):
        _emit_pts(f"[{idx}] x{d:+.1f}", [(x + d, y) for x, y in pts])
        _emit_pts(f"[{idx}] y{d:+.1f}", [(x, y + d) for x, y in pts])
    _add_endpoint_stretches((-5.0, 5.0))

    if len(pts) >= 3:
        for mid_i in range(1, len(pts) - 1):
            for dx, dy in ((-2.5, 0.0), (2.5, 0.0), (0.0, -2.5), (0.0, 2.5)):
                np = list(pts)
                np[mid_i] = (pts[mid_i][0] + dx, pts[mid_i][1] + dy)
                _emit_pts(f"[{idx}] m{mid_i}({dx:+.1f},{dy:+.1f})", np)
    return out


def _generate_glyph_candidates(
    kage: str,
    ref128: bytes | bytearray,
    cand128: bytes | bytearray,
    quality: dict,
    *,
    max_candidates: int = 96,
    allow_drop_on_extra: bool = False,
) -> list[tuple[str, str]]:
    blobs = _select_target_blobs(ref128, cand128, quality)
    if not blobs:
        return []
    entries = parse_kage_entries(kage)
    selected = _select_nearby_entries(entries, blobs, max_entries=5)
    if not selected:
        return []

    allow_drop = allow_drop_on_extra and int(quality.get("max_extra_blob", 0)) > 22
    per_entry = [_generate_entry_candidates(kage, ent, allow_drop=allow_drop) for ent in selected]
    seen = {kage}
    merged: list[tuple[str, str]] = []
    max_len = max((len(c) for c in per_entry), default=0)
    for pos in range(max_len):
        for lst in per_entry:
            if pos >= len(lst):
                continue
            desc, new_kage = lst[pos]
            if new_kage in seen:
                continue
            seen.add(new_kage)
            merged.append((desc, new_kage))
            if len(merged) >= max_candidates:
                return merged
    return merged


def _eval_batches(
    catalog_path: Path,
    entries: list[dict],
    *,
    batch_size: int,
    include_images: bool,
    run_gothic: bool,
    use_native: bool = False,
) -> list[dict]:
    if not entries:
        return []
    if use_native and not run_gothic and NATIVE_EVAL_BIN.exists():
        step = max(batch_size, 4000)
        out: list[dict] = []
        for i in range(0, len(entries), step):
            chunk = entries[i : i + step]
            out.extend(
                invoke_eval_native(
                    catalog_path,
                    chunk,
                    include_images=include_images,
                )
            )
        return out
    step = max(1, batch_size)
    out = []
    for i in range(0, len(entries), step):
        chunk = entries[i : i + step]
        out.extend(
            invoke_eval_wasm(
                catalog_path,
                chunk,
                include_images=include_images,
                run_gothic=run_gothic,
            )
        )
    return out


def _candidate_score_key(q: dict) -> tuple[int, int, int, float]:
    return (
        1 if q.get("status") == "HighConfidence" else 0,
        -blob_excess(q),
        -max(int(q.get("max_missing_blob", 0)), int(q.get("max_extra_blob", 0))),
        round(float(q.get("iou", 0.0)), 6),
    )


def _same_topology(a: dict, b: dict) -> bool:
    at = a.get("topology") or {}
    bt = b.get("topology") or {}
    return (
        int(at.get("missing_marks", 0)) == int(bt.get("missing_marks", 0))
        and int(at.get("opened_counters", 0)) == int(bt.get("opened_counters", 0))
        and int(at.get("new_counters", 0)) == int(bt.get("new_counters", 0))
    )


def cmd_propose_align(args: argparse.Namespace) -> int:
    catalog_path = Path(args.catalog)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    items_map = {it["figure_name"]: it for it in catalog["items"]}

    target_fns: list[str] = []
    seen_fns: set[str] = set()
    if args.ids:
        for fn in [x.strip() for x in args.ids.split(",") if x.strip()]:
            if fn in items_map and fn not in seen_fns:
                seen_fns.add(fn)
                target_fns.append(fn)
    elif args.from_triage:
        tiers = {t.strip() for t in args.tiers.split(",") if t.strip()}
        triage_doc = json.loads(Path(args.from_triage).read_text(encoding="utf-8"))
        for row in triage_doc.get("queue", []):
            fn = row.get("figure_name")
            if row.get("tier") in tiers and fn in items_map and fn not in seen_fns:
                seen_fns.add(fn)
                target_fns.append(fn)

    include_map: dict[str, dict] = {}
    if args.include_patches:
        inc_doc = json.loads(Path(args.include_patches).read_text(encoding="utf-8"))
        inc_patches = inc_doc.get("patches", inc_doc) if isinstance(inc_doc, dict) else inc_doc
        for p in inc_patches:
            fn = p["figure_name"]
            it = items_map.get(fn)
            if not it:
                continue
            cur_sha = kage_sha256(it["kage"])
            if p.get("base_kage_sha256") != cur_sha:
                raise RuntimeError(
                    f"--include-patches sha mismatch for {fn}: expected {cur_sha[:12]}, got {str(p.get('base_kage_sha256'))[:12]}"
                )
            include_map[fn] = p
            if fn not in seen_fns:
                seen_fns.add(fn)
                target_fns.append(fn)

    if not target_fns:
        raise SystemExit("No target glyphs matched (--ids / --from-triage / --include-patches)")

    orig_sha = {fn: kage_sha256(items_map[fn]["kage"]) for fn in target_fns}
    seed_kage = {
        fn: (include_map[fn]["after_kage"] if fn in include_map else items_map[fn]["kage"])
        for fn in target_fns
    }
    work_deps = {
        fn: (include_map[fn].get("dependencies") or {} if fn in include_map else {})
        for fn in target_fns
    }

    img_batch = min(200, max(1, args.batch_size // 2))
    base_eval = _eval_batches(
        catalog_path,
        [{"figure_name": fn, "kage": seed_kage[fn], "dependencies": work_deps[fn]} for fn in target_fns],
        batch_size=img_batch,
        include_images=True,
        run_gothic=False,
        use_native=True,
    )

    seed_q: dict[str, dict] = {}
    cur_kage: dict[str, str] = {}
    cur_q: dict[str, dict] = {}
    cur_imgs: dict[str, tuple[bytearray, bytearray]] = {}
    edit_history: dict[str, list[str]] = {}
    active_fns: list[str] = []

    for res in base_eval:
        fn = res["figure_name"]
        if not res.get("ok"):
            continue
        aq = res["after"]
        seed_q[fn] = aq
        if topo_errors(aq) == 0 and (int(aq.get("max_missing_blob", 0)) > 18 or int(aq.get("max_extra_blob", 0)) > 22):
            active_fns.append(fn)
            cur_kage[fn] = res["kage"]
            cur_q[fn] = aq
            _, _, ref128 = decode_data_url_png(res["images"]["reference"])
            _, _, cand128 = decode_data_url_png(res["images"]["after"])
            cur_imgs[fn] = (ref128, cand128)
            edit_history[fn] = []

    print(
        f"propose-align: {len(target_fns)} targets loaded "
        f"({len(include_map)} seeded from --include-patches), {len(active_fns)} eligible (topo==0 & blob>threshold)",
        flush=True,
    )

    if getattr(args, "expand_component_on_blob", False) and active_fns:
        cat_deps = catalog.get("dependencies") or {}
        exp_reqs: list[dict] = []
        exp_meta: list[tuple[str, int, str, int]] = []
        for fn in active_fns:
            ref128, cand128 = cur_imgs[fn]
            blobs = _select_target_blobs(ref128, cand128, cur_q[fn])
            entries = parse_kage_entries(cur_kage[fn])
            comp_scored: list[tuple[float, float, float, dict]] = []
            for ent in entries:
                if ent.get("kind") != "component":
                    continue
                best_sc = min((_entry_dist_to_blob(ent, b) for b in blobs), default=(1e9, 1e9, 1e9))
                if best_sc[0] <= 10.0:
                    comp_scored.append((*best_sc, ent))
            comp_scored.sort(key=lambda item: (item[1], item[0], item[2], item[3]["idx"]))
            fn_deps = cat_deps if not work_deps[fn] else {**cat_deps, **work_deps[fn]}
            for rank, item in enumerate(comp_scored[:2]):
                ent = item[3]
                cols = ent["raw"].split(":")
                comp_name = cols[7].strip() if len(cols) >= 8 else ""
                exp_kage = expand_single_component_inline(cur_kage[fn], ent["idx"], fn_deps)
                if exp_kage and exp_kage != cur_kage[fn]:
                    exp_reqs.append({"figure_name": fn, "kage": exp_kage, "dependencies": work_deps[fn]})
                    exp_meta.append((fn, rank, comp_name, ent["idx"]))
        if exp_reqs:
            exp_eval = _eval_batches(
                catalog_path,
                exp_reqs,
                batch_size=img_batch,
                include_images=True,
                run_gothic=False,
                use_native=True,
            )
            chosen_exp: dict[str, tuple[int, float, dict, dict]] = {}
            for (fn, rank, comp_name, ent_idx), res in zip(exp_meta, exp_eval):
                if not res.get("ok"):
                    continue
                aq = res["after"]
                sq = seed_q[fn]
                if not _same_topology(aq, sq):
                    continue
                iou_diff = abs(float(aq.get("iou", 0.0)) - float(sq.get("iou", 0.0)))
                if iou_diff > 0.002:
                    continue
                prev = chosen_exp.get(fn)
                if prev is None or (rank, iou_diff) < (prev[0], prev[1]):
                    chosen_exp[fn] = (rank, iou_diff, {"comp": comp_name, "idx": ent_idx}, res)
            for fn, (_, _, info, res) in chosen_exp.items():
                cur_kage[fn] = res["kage"]
                cur_q[fn] = res["after"]
                _, _, ref128 = decode_data_url_png(res["images"]["reference"])
                _, _, cand128 = decode_data_url_png(res["images"]["after"])
                cur_imgs[fn] = (ref128, cand128)
                edit_history[fn].append(f"expand[{info['idx']}]({info['comp']})")
            print(
                f"propose-align: --expand-component-on-blob expanded {len(chosen_exp)}/{len(active_fns)} glyphs cleanly",
                flush=True,
            )

    improved_fns: set[str] = set()
    round_fns = list(active_fns)

    for rnd in range(1, args.max_rounds + 1):
        if not round_fns:
            break
        if rnd > 1:
            img_eval = _eval_batches(
                catalog_path,
                [{"figure_name": fn, "kage": cur_kage[fn], "dependencies": work_deps[fn]} for fn in round_fns],
                batch_size=img_batch,
                include_images=True,
                run_gothic=False,
                use_native=True,
            )
            for res in img_eval:
                if res.get("ok"):
                    fn = res["figure_name"]
                    _, _, ref128 = decode_data_url_png(res["images"]["reference"])
                    _, _, cand128 = decode_data_url_png(res["images"]["after"])
                    cur_imgs[fn] = (ref128, cand128)

        cand_reqs: list[dict] = []
        cand_meta: list[tuple[str, str]] = []
        for fn in round_fns:
            ref128, cand128 = cur_imgs[fn]
            cands = _generate_glyph_candidates(
                cur_kage[fn],
                ref128,
                cand128,
                cur_q[fn],
                allow_drop_on_extra=getattr(args, "allow_drop_on_extra", False),
            )
            for desc, new_kage in cands:
                cand_reqs.append({"figure_name": fn, "kage": new_kage, "dependencies": work_deps[fn]})
                cand_meta.append((fn, desc))

        print(f"Round {rnd}: searching {len(round_fns)} glyphs ({len(cand_reqs)} candidates)...", flush=True)
        if not cand_reqs:
            break

        eval_out = _eval_batches(
            catalog_path,
            cand_reqs,
            batch_size=args.batch_size,
            include_images=False,
            run_gothic=False,
            use_native=True,
        )

        best_by_fn: dict[str, tuple[tuple[int, int, int, float], str, str, dict]] = {}
        for meta, res in zip(cand_meta, eval_out):
            fn, desc = meta
            if not res.get("ok"):
                continue
            bq = cur_q[fn]
            aq = res["after"]
            if not _same_topology(aq, bq):
                continue
            if desc.endswith(" drop"):
                if float(aq.get("iou", 0.0)) < float(bq.get("iou", 0.0)) - 0.002:
                    continue
                if int(aq.get("max_missing_blob", 0)) > max(18, int(bq.get("max_missing_blob", 0)) + 2):
                    continue
            if float(aq.get("iou", 0.0)) < float(bq.get("iou", 0.0)) - 0.004:
                continue
            promoted_hc = aq.get("status") == "HighConfidence" and bq.get("status") != "HighConfidence"
            reduced_excess = blob_excess(aq) < blob_excess(bq)
            if not (promoted_hc or reduced_excess):
                continue
            key = _candidate_score_key(aq)
            prev = best_by_fn.get(fn)
            if prev is None or key > prev[0]:
                best_by_fn[fn] = (key, desc, res["kage"], aq)

        next_round_fns: list[str] = []
        rnd_hc = 0
        for fn, (_, desc, new_kage, aq) in best_by_fn.items():
            cur_kage[fn] = new_kage
            cur_q[fn] = aq
            edit_history[fn].append(desc)
            improved_fns.add(fn)
            if aq.get("status") == "HighConfidence":
                rnd_hc += 1
            elif blob_excess(aq) > 0:
                next_round_fns.append(fn)

        print(
            f"Round {rnd}: improved {len(best_by_fn)}/{len(round_fns)} glyphs "
            f"(to HighConfidence={rnd_hc}, advancing non-HC={len(next_round_fns)})",
            flush=True,
        )
        round_fns = next_round_fns

    final_candidates = [fn for fn in target_fns if fn in improved_fns and cur_kage[fn] != seed_kage[fn]]
    print(f"Final Mincho+Gothic verification on {len(final_candidates)} improved glyphs...", flush=True)

    seed_gothic_analysis: dict[str, dict] = {}
    seeded_improved = [fn for fn in final_candidates if fn in include_map]
    if seeded_improved:
        seed_got_eval = _eval_batches(
            catalog_path,
            [{"figure_name": fn, "kage": seed_kage[fn], "dependencies": work_deps[fn]} for fn in seeded_improved],
            batch_size=img_batch,
            include_images=True,
            run_gothic=True,
        )
        for res in seed_got_eval:
            if res.get("ok"):
                fn = res["figure_name"]
                _, _, ref_ink = decode_data_url_png(res["images"]["reference"])
                _, _, sm_ink = decode_data_url_png(res["images"]["after"])
                _, _, sg_ink = decode_data_url_png(res["images"]["gothic_after"])
                seed_gothic_analysis[fn] = analyze_masks(ref_ink, sm_ink, sg_ink)

    final_eval = _eval_batches(
        catalog_path,
        [{"figure_name": fn, "kage": cur_kage[fn], "dependencies": work_deps[fn]} for fn in final_candidates],
        batch_size=img_batch,
        include_images=True,
        run_gothic=True,
    )

    patches: list[dict] = []
    hc_count = 0
    big_drop_count = 0
    rejected_counts: dict[str, int] = {}

    for res in final_eval:
        fn = res["figure_name"]
        if not res.get("ok") or not res.get("gothic_ok"):
            rejected_counts["wasm_or_gothic_err"] = rejected_counts.get("wasm_or_gothic_err", 0) + 1
            continue
        _, _, ref_ink = decode_data_url_png(res["images"]["reference"])
        _, _, bm_ink = decode_data_url_png(res["images"]["before"])
        _, _, bg_ink = decode_data_url_png(res["images"]["gothic_before"])
        _, _, am_ink = decode_data_url_png(res["images"]["after"])
        _, _, ag_ink = decode_data_url_png(res["images"]["gothic_after"])
        before_an = analyze_masks(ref_ink, bm_ink, bg_ink)
        after_an = analyze_masks(ref_ink, am_ink, ag_ink)

        gate_ok, gate_reasons = check_patch_acceptance(
            before_q=res["before"],
            after_q=res["after"],
            before_analysis=before_an,
            after_analysis=after_an,
            gothic_ok=True,
        )
        if not gate_ok:
            key = gate_reasons[0].split(":")[0]
            rejected_counts[key] = rejected_counts.get(key, 0) + 1
            continue

        sq = seed_q[fn]
        aq = res["after"]
        if float(aq.get("iou", 0.0)) < float(sq.get("iou", 0.0)) - 0.004:
            rejected_counts["seed_iou_drop"] = rejected_counts.get("seed_iou_drop", 0) + 1
            continue
        if not _same_topology(aq, sq):
            rejected_counts["seed_topo_changed"] = rejected_counts.get("seed_topo_changed", 0) + 1
            continue

        if fn in seed_gothic_analysis:
            sa = seed_gothic_analysis[fn]
            if after_an.get("gothic_zero_ctr") and not sa.get("gothic_zero_ctr"):
                rejected_counts["seed_gothic_zero_ctr"] = rejected_counts.get("seed_gothic_zero_ctr", 0) + 1
                continue
            ref_ctrs = int(after_an.get("ref_counters", 0))
            if int(after_an.get("gothic_counters", 0)) < max(0, min(int(sa.get("gothic_counters", 0)), ref_ctrs) - 1):
                rejected_counts["seed_gothic_ctr_drop"] = rejected_counts.get("seed_gothic_ctr_drop", 0) + 1
                continue
            if float(after_an.get("gothic_ink", 0.0)) > max(0.54, float(sa.get("gothic_ink", 0.0)) + 0.01):
                rejected_counts["seed_gothic_over_dark"] = rejected_counts.get("seed_gothic_over_dark", 0) + 1
                continue

        promoted_hc = sq.get("status") != "HighConfidence" and aq.get("status") == "HighConfidence"
        seed_max_blob = max(int(sq.get("max_missing_blob", 0)), int(sq.get("max_extra_blob", 0)))
        excess_drop = blob_excess(sq) - blob_excess(aq)
        qualifies_align = promoted_hc or (excess_drop >= 10 and seed_max_blob >= 30)
        if not qualifies_align:
            rejected_counts["insufficient_align_gain"] = rejected_counts.get("insufficient_align_gain", 0) + 1
            continue

        if promoted_hc:
            hc_count += 1
        else:
            big_drop_count += 1

        edits_summary = "; ".join(edit_history.get(fn, []))
        seed_prefix = f"{include_map[fn]['reason']} + " if fn in include_map and include_map[fn].get("reason") else ""
        tag = "HC" if promoted_hc else f"excess-{excess_drop}"
        reason_str = (
            f"{seed_prefix}Align {edits_summary}: "
            f"M={sq['max_missing_blob']}->{aq['max_missing_blob']}, "
            f"E={sq['max_extra_blob']}->{aq['max_extra_blob']}, "
            f"IoU {sq['iou']:.3f}->{aq['iou']:.3f} [{tag}]"
        )
        patches.append(
            {
                "figure_name": fn,
                "base_kage_sha256": orig_sha[fn],
                "after_kage": res["kage"],
                "dependencies": work_deps[fn],
                "reason": reason_str,
                "rationale": f"64px WASM alignment ({edits_summary})",
            }
        )

    out_path = Path(args.out_patches)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"schema_version": 1, "patches": patches}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"Accepted {len(patches)} alignment patches -> {out_path} "
        f"(HC_promoted={hc_count}, nonHC_big_blob_drop={big_drop_count}, rejected={rejected_counts})",
        flush=True,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Visual-guided GJ repair toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("diagnose")
    d.add_argument("--catalog", required=True)
    d.add_argument("--out-dir", required=True)
    d.add_argument("--ids")
    d.add_argument("--from-triage")
    d.add_argument("--tier", choices=["P0_structural", "P1_major", "P2_borderline"])
    d.add_argument("--min-blob", type=int)
    d.add_argument("--limit", type=int)
    d.add_argument("--per-sheet", type=int, default=6)
    d.add_argument("--tile", type=int, default=256)

    ev = sub.add_parser("eval")
    ev.add_argument("--catalog", required=True)
    ev.add_argument("--patches", required=True)
    ev.add_argument("--out-json")

    ap = sub.add_parser("apply")
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--patches", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--showcase")
    ap.add_argument("--phase", default="GJ-2026-12-18.2")

    cs = sub.add_parser("compare-sheet")
    cs.add_argument("--catalog", required=True)
    cs.add_argument("--patches", required=True)
    cs.add_argument("--out-png", required=True)
    cs.add_argument("--tile", type=int, default=192)

    pa = sub.add_parser("propose-align")
    pa.add_argument("--catalog", required=True)
    pa.add_argument("--ids")
    pa.add_argument("--from-triage")
    pa.add_argument("--tiers", default="P1_major,P2_borderline")
    pa.add_argument("--include-patches")
    pa.add_argument("--out-patches", required=True)
    pa.add_argument("--max-rounds", type=int, default=3)
    pa.add_argument("--batch-size", type=int, default=4000)
    pa.add_argument("--expand-component-on-blob", action="store_true")
    pa.add_argument("--allow-drop-on-extra", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "diagnose":
        if not args.ids and not args.from_triage:
            raise SystemExit("diagnose requires either --ids or --from-triage")
        cmd_diagnose(args)
        return 0
    if args.cmd == "eval":
        return cmd_eval(args)
    if args.cmd == "apply":
        return cmd_apply(args)
    if args.cmd == "compare-sheet":
        return cmd_compare_sheet(args)
    if args.cmd == "propose-align":
        return cmd_propose_align(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
