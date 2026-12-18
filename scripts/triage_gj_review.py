#!/usr/bin/env python3
"""Visual triage and diagnostic contact-sheet generator for GJ AI catalog review items.

Classifies ``needs_review`` (and optional ``abstain`` / flagged) items in
``gj-catalog.json`` into deterministic priority tiers (``P0_structural``,
``P1_major``, ``P2_borderline``), computes Before/After deltas against a
baseline catalog, and renders side-by-side diagnostic PNG contact sheets
(Reference | Mincho | Gothic | Diff + KAGE centerline/component overlay).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile
import zlib
from collections import Counter


DEFAULT_TILE = 128
# Tiny 5x7 ASCII bitmap font subset for labels in PNG headers (uppercase, digits, +, -, _, .)
_FONT_5X7: dict[str, tuple[str, ...]] = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10011", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    "<": ("00010", "00100", "01000", "10000", "01000", "00100", "00010"),
    ">": ("01000", "00100", "00010", "00001", "00010", "00100", "01000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def kage_counts(kage: str) -> tuple[int, int]:
    """Return ``(stroke_entries, part_ref_entries)`` in a serialized KAGE string."""
    strokes = 0
    parts = 0
    for seg in kage.split("$"):
        seg = seg.strip()
        if not seg:
            continue
        if seg.startswith("99:"):
            parts += 1
        else:
            strokes += 1
    return strokes, parts


def classify_item(item: dict) -> tuple[str, list[str]]:
    """Classify a catalog item into P0_structural, P1_major, or P2_borderline."""
    q = item.get("quality") or {}
    topo = q.get("topology") or {}
    conn = q.get("connectivity") or {}
    iou = float(q.get("iou", 1.0))
    chamfer = float(q.get("chamfer_kage", 0.0))
    miss = int(q.get("max_missing_blob", 0))
    extra = int(q.get("max_extra_blob", 0))
    tiny = int(q.get("tiny_stroke_count", 0))
    strokes = int(q.get("stroke_count", 0))
    strategy = item.get("strategy") or ""

    missing_marks = int(topo.get("missing_marks", 0))
    opened_counters = int(topo.get("opened_counters", 0))
    new_counters = int(topo.get("new_counters", 0))
    topo_errs = missing_marks + opened_counters + new_counters
    breaks = int(conn.get("breaks", 0))
    joins = int(conn.get("joins", 0))

    reasons: list[str] = []
    if iou < 0.78:
        reasons.append(f"iou<{0.78:.2f}({iou:.3f})")
    if missing_marks > 0:
        reasons.append(f"missing_marks={missing_marks}")
    if opened_counters > 0:
        reasons.append(f"opened_counters={opened_counters}")
    if new_counters > 0:
        reasons.append(f"new_counters={new_counters}")
    if strategy == "skeleton_trace":
        reasons.append("skeleton_trace")
    if chamfer > 0.20:
        reasons.append(f"chamfer>{0.20:.2f}({chamfer:.3f})")
    if miss > 18:
        reasons.append(f"miss_blob={miss}")
    if extra > 22:
        reasons.append(f"extra_blob={extra}")
    if breaks > 0:
        reasons.append(f"conn_breaks={breaks}")
    if tiny > 4:
        reasons.append(f"tiny={tiny}")
    if strokes > 45:
        reasons.append(f"strokes={strokes}")
    if joins > 0 and not reasons:
        reasons.append(f"conn_joins={joins}")

    if iou < 0.78 or topo_errs > 0:
        tier = "P0_structural"
    elif (
        strategy == "skeleton_trace"
        or chamfer > 0.20
        or miss >= 28
        or extra >= 32
        or breaks > 0
    ):
        tier = "P1_major"
    else:
        tier = "P2_borderline"
    return tier, reasons


def priority_sort_key(row: dict) -> tuple:
    tier_rank = {"P0_structural": 0, "P1_major": 1, "P2_borderline": 2}
    topo = row.get("topology") or {}
    topo_sum = int(topo.get("missing_marks", 0)) + int(topo.get("opened_counters", 0)) + int(
        topo.get("new_counters", 0)
    )
    max_blob = max(int(row.get("max_missing_blob", 0)), int(row.get("max_extra_blob", 0)))
    return (
        tier_rank.get(row["tier"], 9),
        -topo_sum,
        round(float(row.get("iou", 1.0)), 6),
        -max_blob,
        row["figure_name"],
    )


def summarize_catalog(
    catalog: dict,
    baseline: dict | None = None,
    include_statuses: tuple[str, ...] = ("needs_review", "abstain"),
) -> dict:
    """Compute tier counts, priority queue, and optional baseline comparison."""
    items = catalog.get("items") or []
    status_counts = Counter(it.get("reviewer_status", "unknown") for it in items)
    topo_err_glyphs = sum(
        1
        for it in items
        if sum(int(v) for v in ((it.get("quality") or {}).get("topology") or {}).values()) > 0
    )
    ious = [float((it.get("quality") or {}).get("iou", 0.0)) for it in items]
    mean_iou = (sum(ious) / len(ious)) if ious else 0.0

    queue: list[dict] = []
    tier_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    for it in items:
        if it.get("reviewer_status") not in include_statuses:
            continue
        tier, reasons = classify_item(it)
        tier_counts[tier] += 1
        for r in reasons:
            reason_counts[r.split("(", 1)[0].split("=", 1)[0]] += 1
        q = it.get("quality") or {}
        strokes, parts = kage_counts(it.get("kage") or "")
        queue.append(
            {
                "figure_name": it["figure_name"],
                "glyphwiki_name": it.get("glyphwiki_name", ""),
                "provisional_codepoint_hex": it.get("provisional_codepoint_hex", ""),
                "reviewer_status": it.get("reviewer_status", ""),
                "tier": tier,
                "reasons": reasons,
                "strategy": it.get("strategy"),
                "iou": round(float(q.get("iou", 0.0)), 6),
                "chamfer_kage": round(float(q.get("chamfer_kage", 0.0)), 6),
                "max_missing_blob": int(q.get("max_missing_blob", 0)),
                "max_extra_blob": int(q.get("max_extra_blob", 0)),
                "topology": q.get("topology") or {},
                "connectivity": q.get("connectivity") or {},
                "source_reference": it.get("source_reference"),
                "kage_strokes": strokes,
                "kage_parts": parts,
            }
        )

    queue.sort(key=priority_sort_key)

    flagged_hc = 0
    for it in items:
        if it.get("reviewer_status") == "high_confidence":
            q = it.get("quality") or {}
            if it.get("strategy") == "skeleton_trace" or float(q.get("chamfer_kage", 0.0)) > 0.20:
                flagged_hc += 1

    summary: dict = {
        "generated_phase": catalog.get("generated_phase"),
        "total_items": len(items),
        "status_counts": dict(status_counts),
        "topo_err_glyphs": topo_err_glyphs,
        "mean_iou": round(mean_iou, 6),
        "flagged_high_confidence_count": flagged_hc,
        "tier_counts": {
            "P0_structural": tier_counts["P0_structural"],
            "P1_major": tier_counts["P1_major"],
            "P2_borderline": tier_counts["P2_borderline"],
        },
        "trigger_counts": dict(reason_counts.most_common()),
        "queue": queue,
    }

    if baseline is not None:
        b_items = {it["figure_name"]: it for it in (baseline.get("items") or [])}
        b_status = Counter(it.get("reviewer_status", "unknown") for it in b_items.values())
        b_tiers: Counter[str] = Counter()
        for it in b_items.values():
            if it.get("reviewer_status") in include_statuses:
                t, _ = classify_item(it)
                b_tiers[t] += 1
        b_topo = sum(
            1
            for it in b_items.values()
            if sum(int(v) for v in ((it.get("quality") or {}).get("topology") or {}).values()) > 0
        )
        b_ious = [float((it.get("quality") or {}).get("iou", 0.0)) for it in b_items.values()]
        b_mean_iou = (sum(b_ious) / len(b_ious)) if b_ious else 0.0

        changed_kage = []
        promoted_to_hc = []
        demoted_from_hc = []
        mincho_v5_review_changed = []
        for it in items:
            fig = it["figure_name"]
            prev = b_items.get(fig)
            if not prev:
                continue
            if it.get("kage") != prev.get("kage"):
                changed_kage.append(fig)
                if (prev.get("source_reference") or "").endswith("+mincho-v5-review"):
                    mincho_v5_review_changed.append(fig)
            ps, ns = prev.get("reviewer_status"), it.get("reviewer_status")
            if ps != "high_confidence" and ns == "high_confidence":
                promoted_to_hc.append(fig)
            elif ps == "high_confidence" and ns != "high_confidence":
                demoted_from_hc.append(fig)

        summary["baseline"] = {
            "generated_phase": baseline.get("generated_phase"),
            "status_counts": dict(b_status),
            "topo_err_glyphs": b_topo,
            "mean_iou": round(b_mean_iou, 6),
            "tier_counts": {
                "P0_structural": b_tiers["P0_structural"],
                "P1_major": b_tiers["P1_major"],
                "P2_borderline": b_tiers["P2_borderline"],
            },
            "delta": {
                "high_confidence": status_counts["high_confidence"] - b_status["high_confidence"],
                "needs_review": status_counts["needs_review"] - b_status["needs_review"],
                "abstain": status_counts["abstain"] - b_status["abstain"],
                "P0_structural": tier_counts["P0_structural"] - b_tiers["P0_structural"],
                "P1_major": tier_counts["P1_major"] - b_tiers["P1_major"],
                "P2_borderline": tier_counts["P2_borderline"] - b_tiers["P2_borderline"],
                "topo_err_glyphs": topo_err_glyphs - b_topo,
                "mean_iou": round(mean_iou - b_mean_iou, 6),
                "changed_kage_count": len(changed_kage),
                "promoted_to_hc_count": len(promoted_to_hc),
                "demoted_from_hc_count": len(demoted_from_hc),
                "mincho_v5_review_changed": mincho_v5_review_changed,
            },
        }
    return summary


# ---------------------------------------------------------------------------
# Lightweight RGB PNG & FreeType / KAGE diagnostic rendering
# ---------------------------------------------------------------------------


def write_rgb_png(path: Path | str, w: int, h: int, rgb: bytes | bytearray) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    stride = w * 3
    raw = bytearray((stride + 1) * h)
    for y in range(h):
        off_src = y * stride
        off_dst = y * (stride + 1)
        raw[off_dst] = 0
        raw[off_dst + 1 : off_dst + 1 + stride] = rgb[off_src : off_src + stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    payload = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    Path(path).write_bytes(payload)


def read_png_gray(path: Path | str) -> tuple[int, int, bytearray]:
    data = Path(path).read_bytes()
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


class _FTVector(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _FTGlyphMetrics(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_long),
        ("height", ctypes.c_long),
        ("horiBearingX", ctypes.c_long),
        ("horiBearingY", ctypes.c_long),
        ("horiAdvance", ctypes.c_long),
        ("vertBearingX", ctypes.c_long),
        ("vertBearingY", ctypes.c_long),
        ("vertAdvance", ctypes.c_long),
    ]


class _FTBitmap(ctypes.Structure):
    _fields_ = [
        ("rows", ctypes.c_uint),
        ("width", ctypes.c_uint),
        ("pitch", ctypes.c_int),
        ("buffer", ctypes.POINTER(ctypes.c_ubyte)),
        ("num_grays", ctypes.c_ushort),
        ("pixel_mode", ctypes.c_ubyte),
        ("palette_mode", ctypes.c_ubyte),
        ("palette", ctypes.c_void_p),
    ]


class _FTGlyphSlotRec(ctypes.Structure):
    _fields_ = [
        ("library", ctypes.c_void_p),
        ("face", ctypes.c_void_p),
        ("next", ctypes.c_void_p),
        ("glyph_index", ctypes.c_uint),
        ("generic_data", ctypes.c_void_p),
        ("generic_finalizer", ctypes.c_void_p),
        ("metrics", _FTGlyphMetrics),
        ("linearHoriAdvance", ctypes.c_long),
        ("linearVertAdvance", ctypes.c_long),
        ("advance", _FTVector),
        ("format", ctypes.c_uint),
        ("bitmap", _FTBitmap),
        ("bitmap_left", ctypes.c_int),
        ("bitmap_top", ctypes.c_int),
    ]


class _FTFaceRec(ctypes.Structure):
    _fields_ = [
        ("num_faces", ctypes.c_long),
        ("face_index", ctypes.c_long),
        ("face_flags", ctypes.c_long),
        ("style_flags", ctypes.c_long),
        ("num_glyphs", ctypes.c_long),
        ("family_name", ctypes.c_char_p),
        ("style_name", ctypes.c_char_p),
        ("num_fixed_sizes", ctypes.c_int),
        ("available_sizes", ctypes.c_void_p),
        ("num_charmaps", ctypes.c_int),
        ("charmaps", ctypes.c_void_p),
        ("generic_data", ctypes.c_void_p),
        ("generic_finalizer", ctypes.c_void_p),
        ("bbox_xMin", ctypes.c_long),
        ("bbox_yMin", ctypes.c_long),
        ("bbox_xMax", ctypes.c_long),
        ("bbox_yMax", ctypes.c_long),
        ("units_per_EM", ctypes.c_ushort),
        ("ascender", ctypes.c_short),
        ("descender", ctypes.c_short),
        ("height", ctypes.c_short),
        ("max_advance_width", ctypes.c_short),
        ("max_advance_height", ctypes.c_short),
        ("underline_position", ctypes.c_short),
        ("underline_thickness", ctypes.c_short),
        ("glyph", ctypes.POINTER(_FTGlyphSlotRec)),
    ]


class _FTSession:
    def __init__(self) -> None:
        self.ft = ctypes.CDLL("libfreetype.so.6")
        self.lib = ctypes.c_void_p()
        if self.ft.FT_Init_FreeType(ctypes.byref(self.lib)) != 0:
            raise RuntimeError("FT_Init_FreeType failed")
        self.ft.FT_New_Face.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)]
        self.ft.FT_Set_Pixel_Sizes.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        self.ft.FT_Get_Char_Index.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.ft.FT_Get_Char_Index.restype = ctypes.c_uint
        self.ft.FT_Load_Glyph.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int32]
        self.ft.FT_Done_Face.argtypes = [ctypes.c_void_p]
        self.ft.FT_Done_FreeType.argtypes = [ctypes.c_void_p]
        self.faces: list[ctypes.c_void_p] = []

    def open_face(self, path: str, index: int = 0) -> ctypes.c_void_p:
        face = ctypes.c_void_p()
        if self.ft.FT_New_Face(self.lib, path.encode("utf-8"), index, ctypes.byref(face)) != 0:
            raise RuntimeError(f"Failed to load font face {path}[{index}]")
        self.faces.append(face)
        return face

    def render_ink(self, face: ctypes.c_void_p, cp: int, px: int = DEFAULT_TILE) -> bytearray:
        self.ft.FT_Set_Pixel_Sizes(face, 0, px)
        gid = self.ft.FT_Get_Char_Index(face, cp)
        ink = bytearray(px * px)
        if gid == 0 or self.ft.FT_Load_Glyph(face, gid, 4 | 2) != 0:
            return ink
        rec = ctypes.cast(face, ctypes.POINTER(_FTFaceRec)).contents
        slot = rec.glyph.contents
        bm = slot.bitmap
        base_y = round(px * 0.88)
        pitch = abs(bm.pitch)
        if bm.width > 0 and bm.rows > 0:
            buf = bm.buffer
            for r in range(bm.rows):
                cy = base_y - slot.bitmap_top + r
                if cy < 0 or cy >= px:
                    continue
                row_off = r * pitch
                for c in range(bm.width):
                    cx = slot.bitmap_left + c
                    if cx < 0 or cx >= px:
                        continue
                    v = (255 if (buf[row_off + (c >> 3)] & (0x80 >> (c & 7))) else 0) if bm.pixel_mode == 1 else buf[row_off + c]
                    if v > ink[cy * px + cx]:
                        ink[cy * px + cx] = v
        return ink

    def close(self) -> None:
        for f in self.faces:
            self.ft.FT_Done_Face(f)
        self.faces.clear()
        if self.lib:
            self.ft.FT_Done_FreeType(self.lib)
            self.lib = ctypes.c_void_p()


def _draw_line_rgb(rgb: bytearray, w: int, h: int, x0: float, y0: float, x1: float, y1: float, color: tuple[int, int, int]) -> None:
    steps = max(int(math.ceil(max(abs(x1 - x0), abs(y1 - y0)) * 1.5)), 1)
    for i in range(steps + 1):
        t = i / steps
        x = round(x0 + (x1 - x0) * t)
        y = round(y0 + (y1 - y0) * t)
        if 0 <= x < w and 0 <= y < h:
            idx = (y * w + x) * 3
            rgb[idx], rgb[idx + 1], rgb[idx + 2] = color


def _draw_rect_rgb(rgb: bytearray, w: int, h: int, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
    for x in range(max(0, x0), min(w, x1 + 1)):
        for y in (y0, y1):
            if 0 <= y < h:
                idx = (y * w + x) * 3
                rgb[idx], rgb[idx + 1], rgb[idx + 2] = color
    for y in range(max(0, y0), min(h, y1 + 1)):
        for x in (x0, x1):
            if 0 <= x < w:
                idx = (y * w + x) * 3
                rgb[idx], rgb[idx + 1], rgb[idx + 2] = color


def _draw_text_rgb(rgb: bytearray, w: int, h: int, x0: int, y0: int, text: str, color: tuple[int, int, int]) -> None:
    cx = x0
    for ch in text.upper():
        rows = _FONT_5X7.get(ch)
        if rows is None:
            cx += 4
            continue
        for ry, row in enumerate(rows):
            py = y0 + ry
            if not (0 <= py < h):
                continue
            for rx, bit in enumerate(row):
                if bit == "1":
                    px = cx + rx
                    if 0 <= px < w:
                        idx = (py * w + px) * 3
                        rgb[idx], rgb[idx + 1], rgb[idx + 2] = color
        cx += 6


def _rasterize_kage_wireframe_ink(kage: str, deps: dict[str, str], tile: int = DEFAULT_TILE) -> bytearray:
    """Offline fallback ink mask when neither compiled fonts nor moji-kage binary are used."""
    ink = bytearray(tile * tile)
    scale = tile / 200.0

    def plot(x: float, y: float, r: int = 2) -> None:
        ix, iy = round(x), round(y)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    px, py = ix + dx, iy + dy
                    if 0 <= px < tile and 0 <= py < tile:
                        ink[py * tile + px] = 255

    def walk(raw: str, tx0: float, ty0: float, tx1: float, ty1: float, depth: int = 0) -> None:
        if depth > 8 or not raw:
            return
        for seg in raw.split("$"):
            cols = seg.split(":")
            if len(cols) < 7:
                continue
            if cols[0] == "99" and len(cols) >= 8:
                bx0, by0, bx1, by1 = (float(cols[3]), float(cols[4]), float(cols[5]), float(cols[6]))
                nx0 = tx0 + (bx0 / 200.0) * (tx1 - tx0)
                ny0 = ty0 + (by0 / 200.0) * (ty1 - ty0)
                nx1 = tx0 + (bx1 / 200.0) * (tx1 - tx0)
                ny1 = ty0 + (by1 / 200.0) * (ty1 - ty0)
                walk(deps.get(cols[7].strip(), ""), nx0, ny0, nx1, ny1, depth + 1)
            else:
                pts = []
                for k in range(3, len(cols) - 1, 2):
                    try:
                        kx, ky = float(cols[k]), float(cols[k + 1])
                    except ValueError:
                        continue
                    pts.append(((tx0 + (kx / 200.0) * (tx1 - tx0)) * scale, (ty0 + (ky / 200.0) * (ty1 - ty0)) * scale))
                for i in range(len(pts) - 1):
                    x0, y0 = pts[i]
                    x1, y1 = pts[i + 1]
                    steps = max(int(math.ceil(max(abs(x1 - x0), abs(y1 - y0)) * 2)), 1)
                    for s in range(steps + 1):
                        t = s / steps
                        plot(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 2)

    walk(kage, 0.0, 0.0, 200.0, 200.0, 0)
    return ink


def _collect_deps(kage: str, deps: dict[str, str], out: dict[str, str], depth: int = 0) -> None:
    if depth > 10 or not kage:
        return
    for seg in kage.split("$"):
        if seg.startswith("99:"):
            cols = seg.split(":")
            if len(cols) >= 8:
                key = cols[7].strip()
                if key in deps and key not in out:
                    out[key] = deps[key]
                    _collect_deps(deps[key], deps, out, depth + 1)


def _render_via_moji_kage_cli(
    items: list[dict],
    deps: dict[str, str],
    moji_kage_bin: Path,
    tile: int = DEFAULT_TILE,
) -> dict[tuple[str, str], bytearray]:
    """Render Mincho & Gothic tiles for selected items via `moji-kage render`."""
    rendered: dict[tuple[str, str], bytearray] = {}
    if not items:
        return rendered
    needed_deps: dict[str, str] = {}
    for it in items:
        _collect_deps(it.get("kage") or "", deps, needed_deps)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        dump_path = tmp_dir / "triage-dump.txt"
        lines = [" name | related | data\n", "------+---------+------\n"]
        for k, v in sorted(needed_deps.items()):
            lines.append(f" {k} | u3013 | {v}\n")
        for it in items:
            gname = it.get("glyphwiki_name") or it["figure_name"].lower()
            lines.append(f" {gname} | u3013 | {it['kage']}\n")
        dump_path.write_text("".join(lines), encoding="utf-8")
        for it in items:
            gname = it.get("glyphwiki_name") or it["figure_name"].lower()
            for style in ("mincho", "gothic"):
                out_png = tmp_dir / f"{it['figure_name']}_{style}.png"
                res = subprocess.run(
                    [
                        str(moji_kage_bin),
                        "render",
                        "--dump",
                        str(dump_path),
                        "--glyph",
                        gname,
                        "--out",
                        str(out_png),
                        "--style",
                        style,
                        "--size",
                        str(tile),
                    ],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0 and out_png.exists():
                    _, _, ink = read_png_gray(out_png)
                    rendered[(it["figure_name"], style)] = ink
    return rendered


def _overlay_kage_on_rgb(
    rgb: bytearray,
    w: int,
    h: int,
    ox: int,
    oy: int,
    kage: str,
    tile: int = DEFAULT_TILE,
) -> None:
    scale = tile / 200.0
    for seg in kage.split("$"):
        cols = seg.split(":")
        if len(cols) < 7:
            continue
        if cols[0] == "99":
            try:
                x0 = ox + round(float(cols[3]) * scale)
                y0 = oy + round(float(cols[4]) * scale)
                x1 = ox + round(float(cols[5]) * scale)
                y1 = oy + round(float(cols[6]) * scale)
                _draw_rect_rgb(rgb, w, h, x0, y0, x1, y1, (185, 70, 200))
            except ValueError:
                pass
        else:
            pts = []
            for k in range(3, len(cols) - 1, 2):
                try:
                    pts.append((ox + float(cols[k]) * scale, oy + float(cols[k + 1]) * scale))
                except ValueError:
                    continue
            for i in range(len(pts) - 1):
                _draw_line_rgb(rgb, w, h, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], (0, 155, 95))
            if pts:
                sx, sy = round(pts[0][0]), round(pts[0][1])
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        px, py = sx + dx, sy + dy
                        if ox <= px < ox + tile and oy <= py < oy + tile:
                            idx = (py * w + px) * 3
                            rgb[idx], rgb[idx + 1], rgb[idx + 2] = (230, 130, 0)


def render_contact_sheet(
    rows: list[dict],
    catalog_items: dict[str, dict],
    deps: dict[str, str],
    out_png: Path,
    title: str,
    acgjm_ttf: Path | None = None,
    mincho_font: tuple[Path, int] | None = None,
    gothic_font: tuple[Path, int] | None = None,
    moji_kage_bin: Path | None = None,
    tile: int = DEFAULT_TILE,
) -> None:
    """Render side-by-side Reference | Mincho | Gothic | Diff+Centerline PNG."""
    header_h = 24
    if not rows:
        w, h = 520, 48
        rgb = bytearray([252] * (w * h * 3))
        _draw_text_rgb(rgb, w, h, 8, 10, f"{title} - NONE (0 ITEMS)", (40, 45, 50))
        write_rgb_png(out_png, w, h, rgb)
        return

    row_label_h = 14
    pad = 4
    cols = 4
    group_w = tile * cols + pad * 2
    grid_cols = 2 if len(rows) > 1 else 1
    grid_gap = 12
    grid_rows = (len(rows) + grid_cols - 1) // grid_cols
    row_h = row_label_h + tile + pad
    w = grid_cols * group_w + (grid_cols - 1) * grid_gap + 16
    h = header_h + grid_rows * row_h + 8
    rgb = bytearray([248] * (w * h * 3))

    _draw_text_rgb(rgb, w, h, 8, 8, f"{title} ({len(rows)}) | REF | MIN | GOT | DIFF+KAGE", (30, 35, 45))

    ft = _FTSession() if (acgjm_ttf or mincho_font or gothic_font) else None
    cli_renders: dict[tuple[str, str], bytearray] = {}
    try:
        ref_face = ft.open_face(str(acgjm_ttf), 0) if (ft and acgjm_ttf) else None
        min_face = ft.open_face(str(mincho_font[0]), mincho_font[1]) if (ft and mincho_font) else None
        got_face = ft.open_face(str(gothic_font[0]), gothic_font[1]) if (ft and gothic_font) else None

        if (min_face is None or got_face is None) and moji_kage_bin and moji_kage_bin.exists():
            cat_subset = [catalog_items[r["figure_name"]] for r in rows if r["figure_name"] in catalog_items]
            cli_renders = _render_via_moji_kage_cli(cat_subset, deps, moji_kage_bin, tile=tile)

        for ridx, row in enumerate(rows):
            fig = row["figure_name"]
            item = catalog_items[fig]
            cp = int(item["provisional_codepoint_hex"].replace("U+", ""), 16)
            gr = ridx // grid_cols
            gc = ridx % grid_cols
            gx = 8 + gc * (group_w + grid_gap)
            oy_base = header_h + gr * row_h
            label = f"{fig} {row['tier'][:2]} IOU={row['iou']:.3f} M={row['max_missing_blob']} E={row['max_extra_blob']}"
            _draw_text_rgb(rgb, w, h, gx, oy_base + 3, label, (35, 45, 55))

            ref_ink = ft.render_ink(ref_face, cp, tile) if (ft and ref_face) else bytearray(tile * tile)
            min_ink = (
                ft.render_ink(min_face, cp, tile)
                if (ft and min_face)
                else cli_renders.get((fig, "mincho"), _rasterize_kage_wireframe_ink(item.get("kage") or "", deps, tile))
            )
            got_ink = (
                ft.render_ink(got_face, cp, tile)
                if (ft and got_face)
                else cli_renders.get((fig, "gothic"), _rasterize_kage_wireframe_ink(item.get("kage") or "", deps, tile))
            )
            if not (ft and ref_face):
                # Without acgjm, compare Mincho vs wireframe as fallback indicator
                ref_ink = min_ink

            oy = oy_base + row_label_h
            for cidx, ink in enumerate((ref_ink, min_ink, got_ink)):
                ox = gx + pad + cidx * tile
                for y in range(tile):
                    for x in range(tile):
                        v = 255 - ink[y * tile + x]
                        p = ((oy + y) * w + (ox + x)) * 3
                        rgb[p], rgb[p + 1], rgb[p + 2] = v, v, v
                _draw_rect_rgb(rgb, w, h, ox, oy, ox + tile - 1, oy + tile - 1, (210, 214, 220))

            # Tile 4: pixel diff + KAGE stroke/component overlay
            ox = gx + pad + 3 * tile
            for y in range(tile):
                for x in range(tile):
                    rb = ref_ink[y * tile + x] >= 102
                    gb = min_ink[y * tile + x] >= 102
                    if rb and gb:
                        col = (70, 72, 75)
                    elif rb and not gb:
                        col = (40, 110, 235)
                    elif gb and not rb:
                        col = (225, 50, 50)
                    else:
                        col = (252, 252, 252)
                    p = ((oy + y) * w + (ox + x)) * 3
                    rgb[p], rgb[p + 1], rgb[p + 2] = col
            _overlay_kage_on_rgb(rgb, w, h, ox, oy, item.get("kage") or "", tile=tile)
            _draw_rect_rgb(rgb, w, h, ox, oy, ox + tile - 1, oy + tile - 1, (210, 214, 220))
    finally:
        if ft is not None:
            ft.close()

    write_rgb_png(out_png, w, h, rgb)


def _extract_acgjm(path: Path, scratch_dir: Path) -> Path:
    if path.suffix.lower() in (".ttf", ".otf"):
        return path
    out_ttf = scratch_dir / "acgjm.ttf"
    if not out_ttf.exists():
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.lower().endswith("acgjm.ttf"):
                    out_ttf.write_bytes(zf.read(name))
                    break
    if not out_ttf.exists():
        raise FileNotFoundError(f"acgjm.ttf not found inside {path}")
    return out_ttf


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", required=True, type=Path, help="Path to gj-catalog.json")
    ap.add_argument("--baseline", type=Path, default=None, help="Optional baseline catalog JSON")
    ap.add_argument("--acgjm", type=Path, default=None, help="Path to acgjm-20260818.zip or acgjm.ttf")
    ap.add_argument("--mincho-font", type=Path, default=None, help="Optional compiled Mincho OTC/OTF/TTF")
    ap.add_argument("--mincho-face", type=int, default=1, help="Face index in Mincho OTC (default: 1 for GJ)")
    ap.add_argument("--gothic-font", type=Path, default=None, help="Optional compiled Gothic OTC/OTF/TTF")
    ap.add_argument("--gothic-face", type=int, default=1, help="Face index in Gothic OTC (default: 1 for GJ)")
    ap.add_argument("--moji-kage", type=Path, default=Path("target/release/moji-kage"), help="Path to moji-kage CLI")
    ap.add_argument("--top-p1", type=int, default=32, help="Max P1 items rendered in contact-p1-top.png")
    ap.add_argument("--max-p0", type=int, default=64, help="Max P0 items rendered in contact-p0.png")
    ap.add_argument("--out-dir", required=True, type=Path, help="Output directory")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    summary = summarize_catalog(catalog, baseline=baseline)

    summary_path = args.out_dir / "triage-summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    catalog_items = {it["figure_name"]: it for it in (catalog.get("items") or [])}
    deps = catalog.get("dependencies") or {}
    p0_rows = [r for r in summary["queue"] if r["tier"] == "P0_structural"][: args.max_p0]
    p1_rows = [r for r in summary["queue"] if r["tier"] == "P1_major"][: args.top_p1]

    with tempfile.TemporaryDirectory() as tmp:
        acgjm_ttf = _extract_acgjm(args.acgjm, Path(tmp)) if args.acgjm else None
        m_font = (args.mincho_font, args.mincho_face) if args.mincho_font else None
        g_font = (args.gothic_font, args.gothic_face) if args.gothic_font else None
        render_contact_sheet(
            p0_rows,
            catalog_items,
            deps,
            args.out_dir / "contact-p0.png",
            "P0 STRUCTURAL",
            acgjm_ttf=acgjm_ttf,
            mincho_font=m_font,
            gothic_font=g_font,
            moji_kage_bin=args.moji_kage,
        )
        render_contact_sheet(
            p1_rows,
            catalog_items,
            deps,
            args.out_dir / "contact-p1-top.png",
            "P1 MAJOR TOP",
            acgjm_ttf=acgjm_ttf,
            mincho_font=m_font,
            gothic_font=g_font,
            moji_kage_bin=args.moji_kage,
        )

    print(
        f"Triage complete: total={summary['total_items']} status={summary['status_counts']} "
        f"tiers={summary['tier_counts']} topo_err={summary['topo_err_glyphs']} mean_iou={summary['mean_iou']}"
    )
    if "baseline" in summary:
        print("Baseline delta:", json.dumps(summary["baseline"]["delta"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
