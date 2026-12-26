#!/usr/bin/env python3
"""Audit JIS X 0213:2004 default glyphs in IPAmjMincho using clean non-CC-BY-SA sources.

Sources (no mji.00602.xlsx):
  - JIS X 0213:2004 (Python euc_jis_2004 codec)
  - IPAmjMincho 006.01 (IPA Font License v1.0)
  - IPAexMincho 004.01 (IPA Font License v1.0)
  - Noto Serif CJK JP Regular (SIL OFL 1.1)
  - BIZ UD Mincho Regular (SIL OFL 1.1)
  - GlyphWiki dump_newest_only.txt (GlyphWiki License)
  - Unicode IVD_Sequences.txt (Unicode License V3)

Phase 1 (--audit):
  Writes /tmp/jisx0213-audit/candidates.json and contact-sheet PNGs for visual audit.
Phase 2 (--emit):
  Reads curated decisions (if provided via --decisions) and writes
  data/jisx0213-default-overrides.json.
"""

import argparse
import ctypes
import json
import sys
from collections import defaultdict
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

LAB = Path(__file__).resolve().parent / "glyph_lab"
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from duo_ivs import EXPECTED as DUO_EXTRA_IVS

DEFAULT_IPAMJ = Path("work/type-lab/sources/ipamj-reference-font/ipamjm.ttf")
DEFAULT_IPAEX = Path("work/type-lab/sources/ipaex/ipaexm.ttf")
DEFAULT_NOTO = Path("work/type-lab/sources/fonts/NotoSerifCJK-Regular.ttc")
DEFAULT_BIZUD = Path("work/type-lab/sources/fonts/bizudmincho/BIZUDMincho-Regular.ttf")
DEFAULT_GW = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
DEFAULT_IVD = Path("work/issue-133/switch/pan/evidence/IVD_Sequences.txt")


class _CG(ctypes.Structure):
    _fields_ = [("index", ctypes.c_ulong), ("x", ctypes.c_double), ("y", ctypes.c_double)]


class Renderer:
    """FreeType + Cairo rasterizer that renders glyphs by exact GID without hinting."""

    def __init__(self, size: int = 64):
        self.size = size
        self.ft = ctypes.CDLL("libfreetype.so.6")
        self.lc = ctypes.CDLL("libcairo.so.2")
        self.ft_lib = ctypes.c_void_p()
        if self.ft.FT_Init_FreeType(ctypes.byref(self.ft_lib)) != 0:
            raise RuntimeError("FT_Init_FreeType failed")
        self.lc.cairo_ft_font_face_create_for_ft_face.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lc.cairo_ft_font_face_create_for_ft_face.restype = ctypes.c_void_p
        self.lc.cairo_image_surface_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
        self.lc.cairo_image_surface_create.restype = ctypes.c_void_p
        self.lc.cairo_create.argtypes = [ctypes.c_void_p]
        self.lc.cairo_create.restype = ctypes.c_void_p
        self.lc.cairo_set_font_face.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.lc.cairo_set_font_size.argtypes = [ctypes.c_void_p, ctypes.c_double]
        self.lc.cairo_set_operator.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lc.cairo_paint.argtypes = [ctypes.c_void_p]
        self.lc.cairo_show_glyphs.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CG), ctypes.c_int]
        self.lc.cairo_surface_flush.argtypes = [ctypes.c_void_p]
        self.lc.cairo_image_surface_get_data.argtypes = [ctypes.c_void_p]
        self.lc.cairo_image_surface_get_data.restype = ctypes.POINTER(ctypes.c_ubyte)
        self.lc.cairo_image_surface_get_stride.argtypes = [ctypes.c_void_p]
        self.lc.cairo_image_surface_get_stride.restype = ctypes.c_int
        self.lc.cairo_font_options_create.restype = ctypes.c_void_p
        self.lc.cairo_font_options_set_hint_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lc.cairo_set_font_options.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        self.surf = self.lc.cairo_image_surface_create(2, size, size)  # CAIRO_FORMAT_A8
        self.cr = self.lc.cairo_create(self.surf)
        opts = self.lc.cairo_font_options_create()
        self.lc.cairo_font_options_set_hint_style(opts, 1)  # CAIRO_HINT_STYLE_NONE
        self.lc.cairo_set_font_options(self.cr, opts)
        self.stride = self.lc.cairo_image_surface_get_stride(self.surf)
        self.buf_ptr = self.lc.cairo_image_surface_get_data(self.surf)
        self.lc.cairo_set_font_size(self.cr, size * 0.86)
        self._faces = []

    def open_face(self, path: Path, index: int = 0):
        face = ctypes.c_void_p()
        if self.ft.FT_New_Face(self.ft_lib, str(path).encode(), index, ctypes.byref(face)) != 0:
            raise RuntimeError(f"FT_New_Face failed: {path}#{index}")
        cf = self.lc.cairo_ft_font_face_create_for_ft_face(face, 0)
        self._faces.append((face, cf))
        return cf

    def render_bytes(self, cf, gid: int) -> bytes:
        self.lc.cairo_set_operator(self.cr, 0)  # CLEAR
        self.lc.cairo_paint(self.cr)
        self.lc.cairo_set_operator(self.cr, 2)  # OVER
        self.lc.cairo_set_font_face(self.cr, cf)
        g = _CG(gid, self.size * 0.07, self.size * 0.81)
        self.lc.cairo_show_glyphs(self.cr, ctypes.byref(g), 1)
        self.lc.cairo_surface_flush(self.surf)
        return ctypes.string_at(self.buf_ptr, self.stride * self.size)

    def render_image(self, cf, gid: int) -> Image.Image:
        raw = self.render_bytes(cf, gid)
        alpha = Image.frombytes("L", (self.size, self.size), raw, "raw", "L", self.stride, 1)
        # Black ink on white background
        return Image.eval(alpha, lambda v: 255 - v).convert("RGB")


def iou_bytes(a: bytes, b: bytes) -> float:
    inter = union = 0
    for x, y in zip(a, b):
        if x or y:
            if x < y:
                inter += x
                union += y
            else:
                inter += y
                union += x
    return inter / union if union else 1.0


def load_jp90_map(font: TTFont) -> dict[str, str]:
    gsub = font["GSUB"].table
    lids = set()
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag == "jp90":
            lids.update(fr.Feature.LookupListIndex)
    m = {}
    for lid in sorted(lids):
        for st in gsub.LookupList.Lookup[lid].SubTable:
            if hasattr(st, "mapping"):
                m.update(st.mapping)
            elif hasattr(st, "ExtSubTable") and hasattr(st.ExtSubTable, "mapping"):
                m.update(st.ExtSubTable.mapping)
    return m


def load_glyphwiki_aliases(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    jmj = {}
    u_alias = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            p = line.split("|")
            if len(p) < 3:
                continue
            k = p[0].strip()
            body = p[2].strip()
            target = (
                body.split(":")[7].strip()
                if ("$" not in body and body.startswith("99:0:0:0:0:200:200:"))
                else "(inline)"
            )
            if k.startswith("jmj-"):
                jmj[k] = target
            elif k.startswith("u") and "-" not in k and "@" not in k and target != "(inline)":
                u_alias[k] = target
    return jmj, u_alias


def jis_x_0213_kanji() -> dict[int, tuple[str, int]]:
    out = {}
    for plane in (1, 2):
        for ku in range(1, 95):
            if plane == 2 and ku < 78 and ku not in (1, 3, 4, 5, 8, 12, 13, 14, 15):
                continue
            for ten in range(1, 95):
                raw = (b"" if plane == 1 else b"\x8f") + bytes((ku + 160, ten + 160))
                try:
                    chars = raw.decode("euc_jis_2004")
                except UnicodeDecodeError:
                    continue
                if len(chars) == 1 and not (plane == 1 and ku < 14):
                    lvl = (
                        4
                        if plane == 2
                        else (
                            1
                            if (16, 1) <= (ku, ten) <= (47, 51)
                            else (2 if (48, 1) <= (ku, ten) <= (84, 6) else 3)
                        )
                    )
                    out[ord(chars)] = (f"{plane}-{ku:02}-{ten:02}", lvl)
    assert len(out) == 10050, f"expected 10050 JIS X 0213 kanji, got {len(out)}"
    return out


def canonical_contours(font: TTFont, glyph_name: str):
    glyph = font["glyf"][glyph_name]
    if glyph.numberOfContours <= 0:
        return None
    coords, end_pts, flags = glyph.getCoordinates(font["glyf"])
    contours = []
    start = 0
    for ep in end_pts:
        pts = [(coords[i][0], coords[i][1], flags[i] & 1) for i in range(start, ep + 1)]
        mi = min(range(len(pts)), key=lambda i: pts[i])
        contours.append(tuple(pts[mi:] + pts[:mi]))
        start = ep + 1
    contours.sort()
    return tuple(contours)


def load_ivd_labels(ivd_path: Path) -> dict[tuple[int, int], list[str]]:
    labels = defaultdict(list)
    with ivd_path.open(encoding="utf-8") as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if not s:
                continue
            seq, col, cid = [x.strip() for x in s.split(";")]
            b, vs = [int(x, 16) for x in seq.split()]
            labels[(b, vs)].append(f"{col}:{cid}")
    return labels


def format_seq(cp: int, vs: int | None) -> str:
    if vs is None:
        return f"U+{cp:04X}"
    return f"U+{cp:04X} U+{vs:04X}"


def best_vs_for_glyph(cp: int, target_gn: str, vs_list: list[int], ivd_labels: dict) -> int:
    # Prefer Moji_Joho selector, then lowest selector codepoint
    mj = [v for v in vs_list if any(lbl.startswith("Moji_Joho:") for lbl in ivd_labels.get((cp, v), []))]
    if mj:
        return min(mj)
    return min(vs_list)


def render_audit_sheet(
    items: list[dict],
    out_path: Path,
    renderer: Renderer,
    mj_f: TTFont,
    ex_f: TTFont,
    nt_f: TTFont,
    bz_f: TTFont,
    mj_cf,
    ex_cf,
    nt_cf,
    bz_cf,
    ex_cm: dict,
    nt_cm: dict,
    bz_cm: dict,
    ex_jp90: dict,
    title: str,
):
    if not items:
        return
    cell = renderer.size
    label_w = 290
    cols = 8  # IPAex 04 | Noto 04 | BIZUD 04 | IPAmj def | Cand 1 | Cand 2 | Cand 3 | IPAex jp90
    header_h = 44
    row_h = cell + 22
    w = label_w + cols * (cell + 6) + 16
    h = header_h + len(items) * row_h + 10
    sheet = Image.new("RGB", (w, h), (248, 248, 248))
    draw = ImageDraw.Draw(sheet)
    try:
        mono = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 11)
        mono_b = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 13)
    except OSError:
        mono = mono_b = ImageFont.load_default()

    draw.text((8, 6), title, fill=(10, 10, 10), font=mono_b)
    headers = ["EX04", "NT04", "BZ04", "MJdef", "Cand1", "Cand2", "Cand3", "EX90"]
    for ci, htxt in enumerate(headers):
        draw.text((label_w + ci * (cell + 6) + 4, 26), htxt, fill=(40, 40, 120), font=mono)

    for ri, item in enumerate(items):
        cp = int(item["codepoint"][2:], 16)
        y = header_h + ri * row_h
        if ri % 2 == 1:
            draw.rectangle([0, y, w, y + row_h - 1], fill=(238, 240, 244))
        tag = f"#{item['idx']:03d} {item['codepoint']} [{item['jis_cell']} L{item['jis_level']}]"
        if item["in_jp90"]:
            tag += " JP90"
        draw.text((6, y + 4), tag, fill=(0, 0, 0), font=mono)
        line2 = f"def:{item['default_post_name']}({item['default_gw'][:11]})"
        draw.text((6, y + 20), line2, fill=(140, 30, 30), font=mono)
        if item["recommended_post_name"]:
            line3 = f"rec:{item['recommended_post_name']}({item['recommended_gw'][:11]})"
            draw.text((6, y + 36), line3, fill=(20, 110, 30), font=mono)
        line4 = f"flags:{','.join(item['flags'])[:36]}"
        draw.text((6, y + 52), line4, fill=(70, 70, 70), font=mono)

        def paste_glyph(ci, cf, gid, border=None, sub=""):
            x = label_w + ci * (cell + 6)
            if gid is not None:
                im = renderer.render_image(cf, gid)
                sheet.paste(im, (x, y + 2))
            else:
                draw.rectangle([x, y + 2, x + cell - 1, y + 2 + cell - 1], fill=(225, 225, 225))
            if border:
                draw.rectangle([x - 1, y + 1, x + cell, y + 2 + cell], outline=border, width=2)
            if sub:
                draw.text((x, y + cell + 4), sub[:10], fill=(30, 30, 30), font=mono)

        ex_gn = ex_cm.get(cp)
        nt_gn = nt_cm.get(cp)
        bz_gn = bz_cm.get(cp)
        paste_glyph(0, ex_cf, ex_f.getGlyphID(ex_gn) if ex_gn else None, sub="ex04")
        paste_glyph(1, nt_cf, nt_f.getGlyphID(nt_gn) if nt_gn else None, sub="nt04")
        paste_glyph(2, bz_cf, bz_f.getGlyphID(bz_gn) if bz_gn else None, sub="bz04")
        paste_glyph(
            3,
            mj_cf,
            mj_f.getGlyphID(item["default_post_name"]),
            border=(180, 40, 40),
            sub=f"{item['default_ex_iou']:.2f}",
        )
        # Candidate IVS glyphs (up to 3, sorted by best score / recommended first)
        cands = [c for c in item["candidates"] if c["post_name"] != item["default_post_name"]]
        cands.sort(
            key=lambda c: (
                c["post_name"] != item["recommended_post_name"],
                -c["ex_iou"],
            )
        )
        for k in range(3):
            if k < len(cands):
                c = cands[k]
                bcol = (20, 140, 40) if c["post_name"] == item["recommended_post_name"] else (120, 120, 120)
                paste_glyph(
                    4 + k,
                    mj_cf,
                    mj_f.getGlyphID(c["post_name"]),
                    border=bcol,
                    sub=f"{c['post_name'][2:]}:{c['ex_iou']:.2f}" if c["post_name"].startswith("mj") else f"{c['post_name']}:{c['ex_iou']:.2f}",
                )
            else:
                paste_glyph(4 + k, None, None)

        jp90_gn = ex_jp90.get(ex_gn) if ex_gn else None
        paste_glyph(7, ex_cf, ex_f.getGlyphID(jp90_gn) if jp90_gn else None, sub="ex90" if jp90_gn else "")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)


def run_audit(args):
    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    ivd_labels = load_ivd_labels(args.ivd)
    gw_jmj, gw_u = load_glyphwiki_aliases(args.gw)
    jis = jis_x_0213_kanji()

    mj_f = TTFont(args.ipamj, lazy=True)
    ex_f = TTFont(args.ipaex, lazy=True)
    nt_f = TTFont(args.noto, fontNumber=0, lazy=True)
    bz_f = TTFont(args.bizud, lazy=True)

    mj_cm = mj_f.getBestCmap()
    mj_uvs = next(t for t in mj_f["cmap"].tables if t.format == 14)
    ex_cm, nt_cm, bz_cm = ex_f.getBestCmap(), nt_f.getBestCmap(), bz_f.getBestCmap()
    ex_jp90 = load_jp90_map(ex_f)
    nt_jp90 = load_jp90_map(nt_f)
    bz_jp90 = load_jp90_map(bz_f)

    # All JIS X 0213 kanji in any jp90 table
    jp90_cps = sorted(
        (
            {cp for cp, g in ex_cm.items() if g in ex_jp90}
            | {cp for cp, g in nt_cm.items() if g in nt_jp90}
            | {cp for cp, g in bz_cm.items() if g in bz_jp90}
        )
        & set(jis.keys())
    )
    print(f"JIS X 0213 kanji in jp90 union (IPAex/Noto/BIZUD): {len(jp90_cps)}")

    # Build cp -> {post_name: [vs...]} including the 8 extra Moji_Joho IVS from duo_ivs
    cp_cands = defaultdict(lambda: defaultdict(list))
    for vs, pairs in mj_uvs.uvsDict.items():
        for cp, gn in pairs:
            actual = mj_cm[cp] if gn is None else gn
            cp_cands[cp][actual].append(vs)
    for (cp, vs), mj_name in DUO_EXTRA_IVS.items():
        gn = mj_name.lower()
        if gn in mj_f.getGlyphOrder():
            if vs not in cp_cands[cp][gn]:
                cp_cands[cp][gn].append(vs)

    renderer = Renderer(size=64)
    mj_cf = renderer.open_face(args.ipamj)
    ex_cf = renderer.open_face(args.ipaex)
    nt_cf = renderer.open_face(args.noto, 0)
    bz_cf = renderer.open_face(args.bizud)

    # Exact contour index for IPAex kanji
    ex_f_geom = TTFont(args.ipaex, lazy=False)
    mj_f_geom = TTFont(args.ipamj, lazy=False)

    audit_items = []
    jp90_records = []

    for cp, (cell, lvl) in sorted(jis.items()):
        if cp not in mj_cm:
            continue
        def_gn = mj_cm[cp]
        in_jp90 = cp in jp90_cps
        cands_map = cp_cands.get(cp, {})
        if len(cands_map) <= 1:
            if in_jp90:
                print(f"WARNING: jp90 char U+{cp:04X} ({chr(cp)}) has only 1 GID in IPAmj!")
            continue

        gnames = list(cands_map.keys())
        # Pre-render references & candidates
        imgs_mj = {gn: renderer.render_bytes(mj_cf, mj_f.getGlyphID(gn)) for gn in gnames}
        ex_gn = ex_cm.get(cp)
        nt_gn = nt_cm.get(cp)
        bz_gn = bz_cm.get(cp)
        im_ex04 = renderer.render_bytes(ex_cf, ex_f.getGlyphID(ex_gn)) if ex_gn else None
        im_nt04 = renderer.render_bytes(nt_cf, nt_f.getGlyphID(nt_gn)) if nt_gn else None
        im_bz04 = renderer.render_bytes(bz_cf, bz_f.getGlyphID(bz_gn)) if bz_gn else None
        jp90_gn = ex_jp90.get(ex_gn) if ex_gn else None
        if not jp90_gn and nt_gn and nt_gn in nt_jp90:
            im_90 = renderer.render_bytes(nt_cf, nt_f.getGlyphID(nt_jp90[nt_gn]))
            jp90_src = "noto"
        elif jp90_gn:
            im_90 = renderer.render_bytes(ex_cf, ex_f.getGlyphID(jp90_gn))
            jp90_src = "ipaex"
        else:
            im_90 = None
            jp90_src = ""

        u_plain = f"u{cp:04x}"
        u_j = f"u{cp:04x}-j"
        u_jn = f"u{cp:04x}-jn"
        u_ja = f"u{cp:04x}-ja"
        u_target = gw_u.get(u_plain, u_plain)
        gw_targets = {gn: gw_jmj.get("jmj-" + gn[2:], "") if gn.startswith("mj") else "" for gn in gnames}
        gw_def_ok = gw_targets[def_gn] in (u_plain, u_j, u_jn, u_ja, u_target)
        gw_other_hits = [
            gn for gn in gnames if gn != def_gn and gw_targets[gn] in (u_plain, u_j, u_jn, u_ja, u_target)
        ]

        # Exact contour match vs IPAex default
        exact_ex_hits = []
        if ex_gn:
            ex_c = canonical_contours(ex_f_geom, ex_gn)
            if ex_c is not None:
                for gn in gnames:
                    if canonical_contours(mj_f_geom, gn) == ex_c:
                        exact_ex_hits.append(gn)
        exact_prefers_other = bool(exact_ex_hits and def_gn not in exact_ex_hits)

        cands_info = []
        for gn in gnames:
            ex_s = iou_bytes(imgs_mj[gn], im_ex04) if im_ex04 else 0.0
            nt_s = iou_bytes(imgs_mj[gn], im_nt04) if im_nt04 else 0.0
            bz_s = iou_bytes(imgs_mj[gn], im_bz04) if im_bz04 else 0.0
            s90 = iou_bytes(imgs_mj[gn], im_90) if im_90 else 0.0
            vs = best_vs_for_glyph(cp, gn, cands_map[gn], ivd_labels)
            cands_info.append(
                {
                    "post_name": gn,
                    "vs_list": [f"U+{v:04X}" for v in sorted(cands_map[gn])],
                    "preferred_vs": f"U+{vs:04X}",
                    "gw": gw_targets[gn],
                    "ex_iou": round(ex_s, 4),
                    "nt_iou": round(nt_s, 4),
                    "bz_iou": round(bz_s, 4),
                    "jp90_iou": round(s90, 4),
                    "exact_ex": gn in exact_ex_hits,
                }
            )

        def_info = next(c for c in cands_info if c["post_name"] == def_gn)
        best_ex = max(cands_info, key=lambda c: c["ex_iou"])
        best_nt = max(cands_info, key=lambda c: c["nt_iou"])
        best_bz = max(cands_info, key=lambda c: c["bz_iou"])
        best_90 = max(cands_info, key=lambda c: c["jp90_iou"]) if im_90 else None
        gain_ex = best_ex["ex_iou"] - def_info["ex_iou"]
        gain_nt = best_nt["nt_iou"] - def_info["nt_iou"]
        gain_bz = best_bz["bz_iou"] - def_info["bz_iou"]

        votes = defaultdict(int)
        if best_ex["post_name"] != def_gn and gain_ex >= 0.02:
            votes[best_ex["post_name"]] += 1
        if best_nt["post_name"] != def_gn and gain_nt >= 0.02:
            votes[best_nt["post_name"]] += 1
        if best_bz["post_name"] != def_gn and gain_bz >= 0.02:
            votes[best_bz["post_name"]] += 1

        flags = []
        if in_jp90:
            flags.append("jp90")
        if exact_prefers_other:
            flags.append("exact_ex")
        if gw_other_hits and not gw_def_ok:
            flags.append("gw_j")
        if gain_ex >= 0.025 and best_ex["post_name"] != def_gn:
            flags.append(f"ex+{gain_ex:.2f}")
        if votes and max(votes.values()) >= 2:
            flags.append(f"vote{max(votes.values())}")
        if in_jp90 and best_90 and best_90["post_name"] == def_gn and (def_info["jp90_iou"] > def_info["ex_iou"] + 0.01):
            flags.append("def_is_90")

        # Record jp90 pair info for ALL jp90 kanji
        if in_jp90:
            if exact_prefers_other:
                rec04 = exact_ex_hits[0]
            elif gw_other_hits and not gw_def_ok:
                rec04 = gw_other_hits[0]
            elif best_ex["post_name"] != def_gn and (
                gain_ex >= 0.02 or def_info["jp90_iou"] > def_info["ex_iou"] + 0.01
            ):
                rec04 = best_ex["post_name"]
            else:
                rec04 = def_gn
            # Best jp90 glyph: if rec04 != def_gn, usually def_gn IS the jp90 glyph; verify against im_90
            rec90 = best_90["post_name"] if best_90 else def_gn
            jp90_records.append(
                {
                    "codepoint": f"U+{cp:04X}",
                    "char": chr(cp),
                    "jis_cell": cell,
                    "jis_level": lvl,
                    "jp90_src": jp90_src,
                    "default_post_name": def_gn,
                    "default_gw": gw_targets[def_gn],
                    "rec04_post_name": rec04,
                    "rec04_vs": next(c["preferred_vs"] for c in cands_info if c["post_name"] == rec04),
                    "rec04_gw": gw_targets[rec04],
                    "rec90_post_name": rec90,
                    "rec90_vs": next(c["preferred_vs"] for c in cands_info if c["post_name"] == rec90),
                    "rec90_gw": gw_targets[rec90],
                    "def_ex_iou": def_info["ex_iou"],
                    "def_90_iou": def_info["jp90_iou"],
                    "rec04_ex_iou": next(c["ex_iou"] for c in cands_info if c["post_name"] == rec04),
                    "rec90_90_iou": next(c["jp90_iou"] for c in cands_info if c["post_name"] == rec90),
                    "flags": flags,
                }
            )

        # Should this char appear on the visual audit sheet?
        include = (
            exact_prefers_other
            or (gw_other_hits and not gw_def_ok)
            or (votes and max(votes.values()) >= 2)
            or (gain_ex >= 0.03 and best_ex["ex_iou"] >= 0.78 and best_ex["post_name"] != def_gn)
            or (in_jp90 and def_info["jp90_iou"] > def_info["ex_iou"] + 0.005)
        )
        if include:
            if exact_prefers_other:
                rec = exact_ex_hits[0]
            elif gw_other_hits and not gw_def_ok:
                rec = gw_other_hits[0]
            elif votes and max(votes.values()) >= 2:
                rec = max(votes, key=votes.get)
            else:
                rec = best_ex["post_name"]
            audit_items.append(
                {
                    "codepoint": f"U+{cp:04X}",
                    "char": chr(cp),
                    "jis_cell": cell,
                    "jis_level": lvl,
                    "in_jp90": in_jp90,
                    "default_post_name": def_gn,
                    "default_vs": def_info["preferred_vs"],
                    "default_gw": gw_targets[def_gn],
                    "default_ex_iou": def_info["ex_iou"],
                    "default_90_iou": def_info["jp90_iou"],
                    "recommended_post_name": rec if rec != def_gn else "",
                    "recommended_vs": next(c["preferred_vs"] for c in cands_info if c["post_name"] == rec) if rec != def_gn else "",
                    "recommended_gw": gw_targets[rec] if rec != def_gn else "",
                    "flags": flags,
                    "candidates": cands_info,
                }
            )

    # Sort audit items: jp90 first, then non-jp90
    audit_items.sort(key=lambda x: (not x["in_jp90"], int(x["codepoint"][2:], 16)))
    for i, it in enumerate(audit_items, 1):
        it["idx"] = i

    payload = {
        "jp90_total": len(jp90_records),
        "audit_total": len(audit_items),
        "jp90_records": jp90_records,
        "audit_items": audit_items,
    }
    (out_dir / "candidates.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {out_dir / 'candidates.json'}: jp90_records={len(jp90_records)}, audit_items={len(audit_items)}")

    # Render contact sheets (25 rows per PNG)
    per_sheet = 25
    for start in range(0, len(audit_items), per_sheet):
        chunk = audit_items[start : start + per_sheet]
        idx = start // per_sheet + 1
        png = out_dir / f"sheet_{idx:02d}.png"
        render_audit_sheet(
            chunk,
            png,
            renderer,
            mj_f,
            ex_f,
            nt_f,
            bz_f,
            mj_cf,
            ex_cf,
            nt_cf,
            bz_cf,
            ex_cm,
            nt_cm,
            bz_cm,
            ex_jp90,
            f"JIS X 0213 Audit Sheet {idx} (#{chunk[0]['idx']}..#{chunk[-1]['idx']} of {len(audit_items)})",
        )
        print(f"Wrote {png}")

    # Also render a sheet for jp90 records NOT in audit_items so we verify 0 missed swaps in jp90
    audit_cps = {it["codepoint"] for it in audit_items}
    missed_jp90 = [r for r in jp90_records if r["codepoint"] not in audit_cps]
    print(f"jp90 records NOT flagged as differing (already JIS2004): {len(missed_jp90)}")
    # Save quick summary of jp90_records where rec90 == rec04 (potential detection issues)
    bad_90 = [r for r in jp90_records if r["rec04_post_name"] == r["rec90_post_name"]]
    print(f"jp90 records where rec04 == rec90 (needs inspection): {len(bad_90)}")
    for r in bad_90:
        print("  ", r["codepoint"], r["char"], r["default_post_name"], r["default_gw"], "04:", r["def_ex_iou"], "90:", r["def_90_iou"])

    mj_f.close()
    ex_f.close()
    nt_f.close()
    bz_f.close()
    ex_f_geom.close()
    mj_f_geom.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ipamj", type=Path, default=DEFAULT_IPAMJ)
    p.add_argument("--ipaex", type=Path, default=DEFAULT_IPAEX)
    p.add_argument("--noto", type=Path, default=DEFAULT_NOTO)
    p.add_argument("--bizud", type=Path, default=DEFAULT_BIZUD)
    p.add_argument("--gw", type=Path, default=DEFAULT_GW)
    p.add_argument("--ivd", type=Path, default=DEFAULT_IVD)
    p.add_argument("--out", type=Path, default=Path("/tmp/jisx0213-audit"))
    args = p.parse_args()
    run_audit(args)


if __name__ == "__main__":
    main()
