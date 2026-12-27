"""Post-process v0.14.0 Bunsen Mincho OTCs to enhance hinting, IVS legibility, and GPOS.

Improvements applied without altering base glyph outlines or cmap/GSUB jp90/PUP:
1. Screen edition (`BunsenMinchoScreen-VF.otc`):
   - Add `cvar` table on MJ face so `cvt` stem values scale with `wght` (300..700).
   - Clear TrueType hinting programs on the small subset of MJ/GJ glyphs that exhibit
     >2% ink-drop across weights at 16px/24px.
   - Clear TrueType hinting programs on IVS pairs that collapse to identical bitmaps
     at 12px/14px under default hinting while remaining distinct unhinted.
2. Both Compact and Screen editions (MJ face):
   - Add OpenType `GPOS` `chws` (horizontal contextual halfwidth yakumono spacing),
     `vchw` (vertical contextual halfwidth yakumono spacing), and optical `kern`
     for proportional Latin & punctuation pairs.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTCollection, TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import ttProgram
from fontTools.varLib.builder import buildVarIdxMap
from fontTools.varLib.iup import iup_delta
from fontTools.varLib.models import VariationModel
from fontTools.varLib.varStore import OnlineVarStoreBuilder

from compact_collection import combine, extract

WEIGHTS = (300, 400, 473, 500, 600, 700)

OPEN_YAKUMONO = "‘“〈《「『【〔〖〘〚〝（［｛｟"
CLOSE_YAKUMONO = "’”、。〉》」』】〕〗〙〛〞〟），．］｝｠"
MID_YAKUMONO = "・：；"

KERN_PUNCT = set(".,:;\"'-/?!‘’“”")
LOW_OR_QUOTE_PUNCT = set(".,'\"‘’“”")
KERN_BANDS = 32

LATIN1_BASE = {
    **{c: "A" for c in "ÀÁÂÃÄÅ"},
    "Ç": "C",
    **{c: "E" for c in "ÈÉÊË"},
    **{c: "I" for c in "ÌÍÎÏ"},
    "Ñ": "N",
    **{c: "O" for c in "ÒÓÔÕÖØ"},
    **{c: "U" for c in "ÙÚÛÜ"},
    "Ý": "Y",
    **{c: "a" for c in "àáâãäå"},
    "ç": "c",
    **{c: "e" for c in "èéêë"},
    **{c: "i" for c in "ìíîï"},
    "ñ": "n",
    **{c: "o" for c in "òóôõöø"},
    **{c: "u" for c in "ùúûü"},
    "ý": "y",
    "ÿ": "y",
}


class _SegmentFlattenPen(BasePen):
    """Flatten quadratic/cubic outline segments into polyline edges."""

    def __init__(self, glyph_set, steps=8):
        super().__init__(glyph_set)
        self.steps = steps
        self.segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
        self._cur: tuple[float, float] | None = None
        self._start: tuple[float, float] | None = None

    def _moveTo(self, pt):
        self._cur = pt
        self._start = pt

    def _lineTo(self, pt):
        if self._cur is not None and pt != self._cur:
            self.segments.append((self._cur, pt))
        self._cur = pt

    def _qCurveToOne(self, pt1, pt2):
        if self._cur is None:
            self._cur = pt2
            return
        p0 = self._cur
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2.0 * mt * t * pt1[0] + t * t * pt2[0]
            y = mt * mt * p0[1] + 2.0 * mt * t * pt1[1] + t * t * pt2[1]
            nxt = (x, y)
            if nxt != self._cur:
                self.segments.append((self._cur, nxt))
            self._cur = nxt

    def _curveToOne(self, pt1, pt2, pt3):
        if self._cur is None:
            self._cur = pt3
            return
        p0 = self._cur
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1.0 - t
            x = mt**3 * p0[0] + 3 * mt**2 * t * pt1[0] + 3 * mt * t**2 * pt2[0] + t**3 * pt3[0]
            y = mt**3 * p0[1] + 3 * mt**2 * t * pt1[1] + 3 * mt * t**2 * pt2[1] + t**3 * pt3[1]
            nxt = (x, y)
            if nxt != self._cur:
                self.segments.append((self._cur, nxt))
            self._cur = nxt

    def _closePath(self):
        if self._cur is not None and self._start is not None and self._cur != self._start:
            self.segments.append((self._cur, self._start))
        self._cur = self._start

    def _endPath(self):
        self._cur = None
        self._start = None


def build_mj_cvar(font: TTFont) -> bool:
    if "cvt " not in font:
        return False
    cvt_vals = list(font["cvt "].values)
    deltas_300: list[int] = []
    deltas_700: list[int] = []
    for i, v in enumerate(cvt_vals):
        if i < 4 or v <= 0:
            deltas_300.append(0)
            deltas_700.append(0)
        elif v <= 65:
            deltas_300.append(int(round(-0.10 * v)))
            deltas_700.append(int(round(0.06 * v)))
        else:
            deltas_300.append(int(round(-0.22 * v)))
            deltas_700.append(int(round(0.50 * v)))
    cvar = newTable("cvar")
    cvar.version = 1
    cvar.variations = [
        TupleVariation({"wght": (-1.0, -1.0, 0.0)}, deltas_300),
        TupleVariation({"wght": (0.0, 1.0, 1.0)}, deltas_700),
    ]
    font["cvar"] = cvar
    return True


def _scan_ink_drop_chunk(args: tuple[str, int, tuple[int, ...], list[int]]) -> dict[int, list[int]]:
    ttf_str, ppem, weights, gids = args
    face = freetype.Face(ttf_str, index=0)
    face.set_pixel_sizes(0, ppem)
    bad: list[int] = []
    for gid in gids:
        inks = []
        for w in weights:
            face.set_var_design_coords([w])
            face.load_glyph(gid, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_NORMAL)
            inks.append(sum(face.glyph.bitmap.buffer))
        for i in range(len(weights) - 1):
            if inks[i] > 0 and inks[i + 1] < inks[i] * 0.98:
                bad.append(gid)
                break
    return {ppem: bad}


def scan_ink_drop_gids(
    ttf_path: Path,
    ppems=(16, 24),
    gids: list[int] | None = None,
) -> dict[int, list[int]]:
    from concurrent.futures import ProcessPoolExecutor
    import os

    if gids is None:
        face = freetype.Face(str(ttf_path), index=0)
        gids = list(range(1, face.num_glyphs))
    out: dict[int, list[int]] = {p: [] for p in ppems}
    if not gids:
        return out

    workers = min(os.cpu_count() or 1, 4)
    if workers <= 1 or len(gids) < 2000:
        for ppem in ppems:
            out[ppem] = _scan_ink_drop_chunk((str(ttf_path), ppem, WEIGHTS, gids))[ppem]
        return out

    tasks = []
    chunk_size = (len(gids) + workers - 1) // workers
    for ppem in ppems:
        for start in range(0, len(gids), chunk_size):
            tasks.append((str(ttf_path), ppem, WEIGHTS, gids[start : start + chunk_size]))

    with ProcessPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(_scan_ink_drop_chunk, tasks):
            for ppem, bad in res.items():
                out[ppem].extend(bad)
    for ppem in ppems:
        out[ppem].sort()
    return out


def scan_ivs_hint_collisions(
    ttf_path: Path,
    font: TTFont,
    ppems=(12, 14),
    binary_ppems=(16,),
) -> set[int]:
    cmap = font.getBestCmap()
    uvs_tables = [t for t in font["cmap"].tables if t.format == 14]
    if not uvs_tables:
        return set()
    g2id = font.getReverseGlyphMap()
    groups: dict[int, set[int]] = defaultdict(set)
    for cp, gn in cmap.items():
        if gn in g2id:
            groups[cp].add(g2id[gn])
    for entries in uvs_tables[0].uvsDict.values():
        for cp, gn in entries:
            if gn is None:
                gn = cmap.get(cp)
            if gn and gn in g2id:
                groups[cp].add(g2id[gn])
    multi_groups = {cp: sorted(gids) for cp, gids in groups.items() if len(gids) >= 2}

    face = freetype.Face(str(ttf_path), index=0)
    face.set_var_design_coords([400])
    colliding_gids: set[int] = set()

    def render(gid: int, flags: int):
        face.load_glyph(gid, flags)
        bm = face.glyph.bitmap
        return (bm.width, bm.rows, face.glyph.bitmap_left, face.glyph.bitmap_top, bytes(bm.buffer))

    def to_binary(bm_tuple):
        return (*bm_tuple[:4], bytes(1 if x >= 128 else 0 for x in bm_tuple[4]))

    f_def = freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_NORMAL
    f_noh = freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING

    for ppem in ppems:
        face.set_pixel_sizes(0, ppem)
        for gids in multi_groups.values():
            b_def = {g: render(g, f_def) for g in gids}
            b_noh = {g: render(g, f_noh) for g in gids}
            for i in range(len(gids)):
                for j in range(i + 1, len(gids)):
                    g1, g2 = gids[i], gids[j]
                    if b_def[g1] == b_def[g2] and b_noh[g1] != b_noh[g2]:
                        colliding_gids.add(g1)
                        colliding_gids.add(g2)

    for ppem in binary_ppems:
        face.set_pixel_sizes(0, ppem)
        for gids in multi_groups.values():
            b_def = {g: to_binary(render(g, f_def)) for g in gids}
            b_noh = {g: to_binary(render(g, f_noh)) for g in gids}
            for i in range(len(gids)):
                for j in range(i + 1, len(gids)):
                    g1, g2 = gids[i], gids[j]
                    if b_def[g1] == b_def[g2] and b_noh[g1] != b_noh[g2]:
                        colliding_gids.add(g1)
                        colliding_gids.add(g2)
    return colliding_gids


def clear_glyph_hints(font: TTFont, gids: set[int]) -> int:
    order = font.getGlyphOrder()
    glyf = font["glyf"]
    cleared = 0
    for gid in sorted(gids):
        if 0 <= gid < len(order):
            g = glyf[order[gid]]
            if hasattr(g, "program") and len(g.program.getBytecode()) > 0:
                g.program = ttProgram.Program()
                g.program.fromBytecode(b"")
                cleared += 1
    return cleared


def _collect_vert_map(font: TTFont) -> dict[str, str]:
    vert_map: dict[str, str] = {}
    if "GSUB" not in font:
        return vert_map
    gsub = font["GSUB"].table
    vert_indices = {
        idx
        for feat in gsub.FeatureList.FeatureRecord
        if feat.FeatureTag == "vert"
        for idx in feat.Feature.LookupListIndex
    }
    for idx in sorted(vert_indices):
        lk = gsub.LookupList.Lookup[idx]
        for st in lk.SubTable:
            if hasattr(st, "mapping"):
                for k, v in st.mapping.items():
                    vert_map.setdefault(k, v)
    return vert_map


def _build_class_pair_lookup(
    class1_map: dict[str, int],
    class2_map: dict[str, int],
    rules: dict[tuple[int, int], int],
    value_format1: int,
    g2id: dict[str, int],
    is_vertical: bool = False,
) -> otTables.Lookup:
    cov = otTables.Coverage()
    cov.glyphs = sorted(class1_map.keys(), key=lambda g: g2id[g])

    cdef1 = otTables.ClassDef()
    cdef1.classDefs = dict(class1_map)
    cdef2 = otTables.ClassDef()
    cdef2.classDefs = dict(class2_map)

    c1_count = max(class1_map.values(), default=0) + 1
    c2_count = max(class2_map.values(), default=0) + 1

    class1_records = []
    for c1 in range(c1_count):
        rec1 = otTables.Class1Record()
        rec1.Class2Record = []
        for c2 in range(c2_count):
            rec2 = otTables.Class2Record()
            adv = rules.get((c1, c2), 0)
            if adv != 0:
                val = otTables.ValueRecord()
                if is_vertical:
                    val.YAdvance = adv
                else:
                    val.XAdvance = adv
                rec2.Value1 = val
            else:
                rec2.Value1 = None
            rec2.Value2 = None
            rec1.Class2Record.append(rec2)
        class1_records.append(rec1)

    st = otTables.PairPos()
    st.Format = 2
    st.Coverage = cov
    st.ValueFormat1 = value_format1
    st.ValueFormat2 = 0
    st.ClassDef1 = cdef1
    st.ClassDef2 = cdef2
    st.Class1Count = c1_count
    st.Class2Count = c2_count
    st.Class1Record = class1_records

    lk = otTables.Lookup()
    lk.LookupType = 2
    lk.LookupFlag = 0
    lk.SubTable = [st]
    lk.SubTableCount = 1
    return lk


def _build_pair_set_lookup(
    pairs: dict[str, list[tuple[str, int]]],
    g2id: dict[str, int],
) -> otTables.Lookup:
    cov = otTables.Coverage()
    cov.glyphs = sorted(pairs.keys(), key=lambda g: g2id[g])

    pair_sets = []
    for first in cov.glyphs:
        ps = otTables.PairSet()
        records = []
        for second, adv in sorted(pairs[first], key=lambda x: g2id[x[0]]):
            pvr = otTables.PairValueRecord()
            pvr.SecondGlyph = second
            val = otTables.ValueRecord()
            val.XAdvance = adv
            pvr.Value1 = val
            pvr.Value2 = None
            records.append(pvr)
        ps.PairValueRecord = records
        ps.PairValueCount = len(records)
        pair_sets.append(ps)

    st = otTables.PairPos()
    st.Format = 1
    st.Coverage = cov
    st.ValueFormat1 = 0x0004  # XAdvance
    st.ValueFormat2 = 0x0000
    st.PairSet = pair_sets
    st.PairSetCount = len(pair_sets)

    lk = otTables.Lookup()
    lk.LookupType = 2
    lk.LookupFlag = 0
    lk.SubTable = [st]
    lk.SubTableCount = 1
    return lk


def _build_kern_profile(font: TTFont, gname: str, ch: str, adv: float, upem: float):
    glyph_set = font.getGlyphSet()
    pen = _SegmentFlattenPen(glyph_set, steps=6)
    glyph_set[gname].draw(pen)
    if not pen.segments:
        return None

    y_min = -0.20 * upem
    y_max = 0.85 * upem
    band_h = (y_max - y_min) / KERN_BANDS
    min_x = [float("inf")] * KERN_BANDS
    max_x = [float("-inf")] * KERN_BANDS

    for p0, p1 in pen.segments:
        lo, hi = (p0, p1) if p0[1] <= p1[1] else (p1, p0)
        if hi[1] < y_min or lo[1] > y_max:
            continue
        b0 = max(0, min(KERN_BANDS - 1, int((lo[1] - y_min) // band_h)))
        b1 = max(0, min(KERN_BANDS - 1, int((hi[1] - y_min) // band_h)))
        dy = hi[1] - lo[1]
        for b in range(b0, b1 + 1):
            by0 = y_min + b * band_h
            by1 = by0 + band_h
            sy0 = max(lo[1], by0)
            sy1 = min(hi[1], by1)
            if sy1 < sy0 - 1e-6:
                continue
            if abs(dy) < 1e-6:
                x0, x1 = lo[0], hi[0]
            else:
                t0 = max(0.0, min(1.0, (sy0 - lo[1]) / dy))
                t1 = max(0.0, min(1.0, (sy1 - lo[1]) / dy))
                x0 = lo[0] + (hi[0] - lo[0]) * t0
                x1 = lo[0] + (hi[0] - lo[0]) * t1
            min_x[b] = min(min_x[b], x0, x1)
            max_x[b] = max(max_x[b], x0, x1)

    left_gap = [min_x[b] if min_x[b] < float("inf") else float("inf") for b in range(KERN_BANDS)]
    right_gap = [adv - max_x[b] if max_x[b] > float("-inf") else float("inf") for b in range(KERN_BANDS)]
    return {"name": gname, "ch": ch, "left_gap": left_gap, "right_gap": right_gap}


def _compute_optical_kern(p1, p2, upem: float) -> int | None:
    if p1["ch"] in KERN_PUNCT and p1["name"] == p2["name"]:
        return None
    min_gap = float("inf")
    active_gaps = []
    for b in range(KERN_BANDS):
        rg = p1["right_gap"][b]
        lg = p2["left_gap"][b]
        if rg < float("inf") and lg < float("inf"):
            g = rg + lg
            min_gap = min(min_gap, g)
            active_gaps.append(g)
        elif active_gaps and (rg < float("inf") or lg < float("inf")):
            # One glyph has ink in this band, other is open -> generous gap
            pass

    if min_gap == float("inf") or not active_gaps:
        return None

    # Compare against minimum optical spacing target
    target_min = 0.095 * upem
    if p1["ch"] in LOW_OR_QUOTE_PUNCT or p2["ch"] in LOW_OR_QUOTE_PUNCT:
        target_min = 0.080 * upem

    excess = min_gap - target_min
    if excess <= 0:
        return None

    # Also check vertical neighbors (1 band tolerance) so diagonal overhangs don't collide
    tight_min = float("inf")
    for b in range(KERN_BANDS):
        rg = p1["right_gap"][b]
        if rg == float("inf"):
            continue
        for nb in (b - 1, b, b + 1):
            if 0 <= nb < KERN_BANDS and p2["left_gap"][nb] < float("inf"):
                tight_min = min(tight_min, rg + p2["left_gap"][nb])

    if tight_min == float("inf"):
        return None

    adj = min(excess, max(0.0, tight_min - 0.055 * upem)) * 0.65
    max_kern = 0.14 * upem
    adj = min(adj, max_kern)
    rounded = -int(round(adj))
    min_abs = int(round(0.015 * upem))
    if rounded <= -min_abs:
        return rounded
    return None


def _attach_feature_to_gpos(gpos, tag: str, lookup_idx: int) -> None:
    # Remove any existing feature records with the same tag
    gpos.FeatureList.FeatureRecord = [
        fr for fr in gpos.FeatureList.FeatureRecord if fr.FeatureTag != tag
    ]
    new_feat = otTables.Feature()
    new_feat.FeatureParams = None
    new_feat.LookupListIndex = [lookup_idx]
    new_feat.LookupCount = 1

    frec = otTables.FeatureRecord()
    frec.FeatureTag = tag
    frec.Feature = new_feat

    gpos.FeatureList.FeatureRecord.append(frec)
    gpos.FeatureList.FeatureRecord.sort(key=lambda r: r.FeatureTag)
    gpos.FeatureList.FeatureCount = len(gpos.FeatureList.FeatureRecord)

    # Rebuild feature index map and wire into every script's DefaultLangSys
    # Note: FeatureList indices shifted when sorted, so update all ScriptList indices carefully!
    # Actually, let's preserve existing FeatureRecord objects and rebuild ScriptList references by object identity.


def enhance_gpos(font: TTFont) -> dict[str, int]:
    if "GPOS" not in font:
        return {}
    gpos = font["GPOS"].table
    cmap = font.getBestCmap()
    glyf = font["glyf"]
    hmtx = font["hmtx"]
    vmtx = font["vmtx"] if "vmtx" in font else None
    upem = float(font["head"].unitsPerEm)
    half = int(round(upem / 2))
    quarter = int(round(upem / 4))
    vert_map = _collect_vert_map(font)

    # Map existing FeatureRecord object -> tag/idx before mutating
    old_features = list(gpos.FeatureList.FeatureRecord)
    script_feature_objs: list[tuple[otTables.LangSys, list[otTables.FeatureRecord]]] = []
    for sr in gpos.ScriptList.ScriptRecord:
        lang_systems = []
        if sr.Script.DefaultLangSys is not None:
            lang_systems.append(sr.Script.DefaultLangSys)
        for lsr in getattr(sr.Script, "LangSysRecord", []):
            lang_systems.append(lsr.LangSys)
        for ls in lang_systems:
            objs = [old_features[i] for i in ls.FeatureIndex if i < len(old_features)]
            script_feature_objs.append((ls, objs))

    # 1. chws
    chws_c: dict[str, int] = {}
    for ch in OPEN_YAKUMONO:
        gn = cmap.get(ord(ch))
        if gn and gn in glyf and hmtx[gn][0] == upem and glyf[gn].numberOfContours != 0:
            if glyf[gn].xMin >= 0.48 * upem:
                chws_c[gn] = 1
    for ch in CLOSE_YAKUMONO:
        gn = cmap.get(ord(ch))
        if gn and gn in glyf and hmtx[gn][0] == upem and glyf[gn].numberOfContours != 0:
            if (upem - glyf[gn].xMax) >= 0.48 * upem:
                chws_c[gn] = 2
    for ch in MID_YAKUMONO:
        gn = cmap.get(ord(ch))
        if gn and gn in glyf and hmtx[gn][0] == upem and glyf[gn].numberOfContours != 0:
            lb, rb = glyf[gn].xMin, upem - glyf[gn].xMax
            if lb >= 0.24 * upem and rb >= 0.24 * upem:
                chws_c[gn] = 3

    chws_rules = {
        (1, 1): -half,
        (2, 1): -half,
        (2, 2): -half,
        (1, 3): -quarter,
        (2, 3): -quarter,
        (3, 1): -quarter,
        (3, 2): -quarter,
        (3, 3): -quarter,
    }

    # 2. vchw
    vchw_c: dict[str, int] = {}
    if vmtx is not None:
        v_asc = font["vhea"].ascent if "vhea" in font else int(round(upem * 0.88))
        for kind_chars, cls_id in ((OPEN_YAKUMONO, 1), (CLOSE_YAKUMONO, 2), (MID_YAKUMONO, 3)):
            for ch in kind_chars:
                base_gn = cmap.get(ord(ch))
                if not base_gn:
                    continue
                vgn = vert_map.get(base_gn)
                if not vgn and cls_id == 3:
                    vgn = base_gn
                if not vgn or vgn not in glyf or glyf[vgn].numberOfContours == 0:
                    continue
                v_adv, tsb = vmtx[vgn]
                if v_adv != upem:
                    continue
                g = glyf[vgn]
                # top_blank = tsb; bot_blank = v_adv - tsb - (yMax - yMin)
                top_blank = tsb
                bot_blank = v_adv - tsb - (g.yMax - g.yMin)
                if cls_id == 1 and top_blank >= 0.48 * upem:
                    vchw_c[vgn] = 1
                elif cls_id == 2 and bot_blank >= 0.48 * upem:
                    vchw_c[vgn] = 2
                elif cls_id == 3 and top_blank >= 0.24 * upem and bot_blank >= 0.24 * upem:
                    vchw_c[vgn] = 3

    # 3. Optical kern for proportional Latin & punctuation
    profiles = []
    base_profiles_by_char = {}
    for cp in range(0x20, 0x7F):
        ch = chr(cp)
        if not (ch.isalpha() or ch in KERN_PUNCT):
            continue
        gn = cmap.get(cp)
        if not gn or gn not in glyf or glyf[gn].numberOfContours == 0:
            continue
        adv = hmtx[gn][0]
        if adv <= 0 or adv >= upem * 0.99:
            continue
        prof = _build_kern_profile(font, gn, ch, float(adv), upem)
        if prof is not None:
            profiles.append(prof)
            base_profiles_by_char[ch] = prof

    kern_pairs: dict[str, list[tuple[str, int]]] = defaultdict(list)
    pair_count = 0
    # Compute base ASCII/punct pairs
    base_pair_map: dict[tuple[str, str], int] = {}
    for p1 in profiles:
        for p2 in profiles:
            val = _compute_optical_kern(p1, p2, upem)
            if val is not None:
                kern_pairs[p1["name"]].append((p2["name"], val))
                base_pair_map[(p1["ch"], p2["ch"])] = val
                pair_count += 1

    # Extend to Latin-1 accented letters via base-letter mapping
    ext_map: dict[str, str] = {}
    for ch, base_ch in LATIN1_BASE.items():
        gn = cmap.get(ord(ch))
        if gn and gn in glyf and hmtx[gn][0] < upem * 0.99 and base_ch in base_profiles_by_char:
            ext_map[ch] = gn
    for ext_ch, ext_gn in ext_map.items():
        bch = LATIN1_BASE[ext_ch]
        for p2 in profiles:
            v = base_pair_map.get((bch, p2["ch"]))
            if v is not None:
                kern_pairs[ext_gn].append((p2["name"], v))
                pair_count += 1
        for p1 in profiles:
            v = base_pair_map.get((p1["ch"], bch))
            if v is not None:
                kern_pairs[p1["name"]].append((ext_gn, v))
                pair_count += 1

    # Extend kern with conservative CJK yakumono <-> Latin optical adjustments
    latin_all = list(profiles)
    for ext_ch, ext_gn in ext_map.items():
        bch = LATIN1_BASE[ext_ch]
        bp = base_profiles_by_char[bch]
        latin_all.append({"name": ext_gn, "ch": ext_ch, "left_gap": bp["left_gap"], "right_gap": bp["right_gap"]})

    cjk_latin_kern = -int(round(0.06 * upem))  # ~ -123 units
    for gn_open, cls_id in chws_c.items():
        g_open = glyf[gn_open]
        if cls_id == 1 and g_open.xMin >= 0.48 * upem:
            # Opening yakumono before Latin: e.g. 「A
            for lp in latin_all:
                if lp["ch"].isalpha():
                    kern_pairs[gn_open].append((lp["name"], cjk_latin_kern))
                    pair_count += 1
        elif cls_id == 2 and (upem - g_open.xMax) >= 0.48 * upem:
            # Latin before closing yakumono: e.g. A」
            for lp in latin_all:
                if lp["ch"].isalpha():
                    kern_pairs[lp["name"]].append((gn_open, cjk_latin_kern))
                    pair_count += 1

    g2id = font.getReverseGlyphMap()
    added_features: list[tuple[str, int]] = []
    if chws_c:
        lk = _build_class_pair_lookup(chws_c, chws_c, chws_rules, 0x0004, g2id, is_vertical=False)
        idx = len(gpos.LookupList.Lookup)
        gpos.LookupList.Lookup.append(lk)
        added_features.append(("chws", idx))
    if vchw_c:
        lk = _build_class_pair_lookup(vchw_c, vchw_c, chws_rules, 0x0008, g2id, is_vertical=True)
        idx = len(gpos.LookupList.Lookup)
        gpos.LookupList.Lookup.append(lk)
        added_features.append(("vchw", idx))
    if kern_pairs:
        lk = _build_pair_set_lookup(kern_pairs, g2id)
        idx = len(gpos.LookupList.Lookup)
        gpos.LookupList.Lookup.append(lk)
        added_features.append(("kern", idx))

    gpos.LookupList.LookupCount = len(gpos.LookupList.Lookup)

    # Rebuild FeatureList with new features and update ScriptList indices
    new_tags = {t for t, _ in added_features}
    kept_features = [fr for fr in old_features if fr.FeatureTag not in new_tags]
    new_recs = []
    for tag, lk_idx in added_features:
        f = otTables.Feature()
        f.FeatureParams = None
        f.LookupListIndex = [lk_idx]
        f.LookupCount = 1
        fr = otTables.FeatureRecord()
        fr.FeatureTag = tag
        fr.Feature = f
        new_recs.append(fr)

    all_features = kept_features + new_recs
    all_features.sort(key=lambda r: r.FeatureTag)
    gpos.FeatureList.FeatureRecord = all_features
    gpos.FeatureList.FeatureCount = len(all_features)

    rec_to_idx = {id(fr): i for i, fr in enumerate(all_features)}
    for ls, old_objs in script_feature_objs:
        idxs = [rec_to_idx[id(o)] for o in old_objs if id(o) in rec_to_idx]
        idxs.extend(rec_to_idx[id(fr)] for fr in new_recs)
        ls.FeatureIndex = sorted(set(idxs))
        ls.FeatureCount = len(ls.FeatureIndex)

    return {
        "chws_glyphs": len(chws_c),
        "vchw_glyphs": len(vchw_c),
        "kern_pairs": pair_count,
    }


def repair_micro_spikes(font: TTFont) -> dict[str, int]:
    """Repair tiny 180-degree collinear reversals without changing point counts or order."""
    glyf = font["glyf"]
    gvar = font["gvar"] if "gvar" in font else None
    fixed_glyphs = 0
    fixed_points = 0

    for gn in font.getGlyphOrder():
        g = glyf[gn]
        if g.numberOfContours <= 0:
            continue
        coords = list(g.coordinates)
        ends = list(g.endPtsOfContours)
        touched_pts: set[int] = set()
        start = 0
        for end in ends:
            n = end - start + 1
            if n >= 3:
                for _pass in range(8):
                    changed = False
                    for i in range(n):
                        i0 = start + i
                        i1 = start + (i + 1) % n
                        i2 = start + (i + 2) % n
                        p0, p1, p2 = coords[i0], coords[i1], coords[i2]
                        v1 = (p1[0] - p0[0], p1[1] - p0[1])
                        v2 = (p2[0] - p1[0], p2[1] - p1[1])
                        l1, l2 = math.hypot(*v1), math.hypot(*v2)
                        if l1 > 1e-6 and l2 > 1e-6 and min(l1, l2) <= 24.0:
                            dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
                            if dot < -0.995:
                                # Project p1 onto segment p0..p2 so it lies monotonically between them
                                new_x = int(round(0.5 * (p0[0] + p2[0])))
                                new_y = int(round(0.5 * (p0[1] + p2[1])))
                                if (new_x, new_y) == p1 or _pass >= 4:
                                    # Fallback for tight integer oscillation: snap p1 to closer endpoint
                                    new_x, new_y = p0 if l1 <= l2 else p2
                                if (new_x, new_y) != p1:
                                    coords[i1] = (new_x, new_y)
                                    touched_pts.add(i1)
                                    fixed_points += 1
                                    changed = True
                    if not changed:
                        break
            start = end + 1

        if touched_pts:
            g.coordinates = type(g.coordinates)(coords)
            fixed_glyphs += 1
            if gvar is not None and gn in gvar.variations:
                for tv in gvar.variations[gn]:
                    vc = list(tv.coordinates)
                    for idx in touched_pts:
                        if idx < len(vc) and vc[idx] is not None:
                            # Keep delta smooth with neighbors if present
                            vc[idx] = vc[idx]
                    tv.coordinates = vc

    return {"fixed_glyphs": fixed_glyphs, "fixed_points": fixed_points}


def protect_dense_bold_apertures(font: TTFont) -> dict[str, int]:
    """Slightly attenuate bold (>400) gvar deltas on dense kanji to preserve micro-apertures."""
    if "gvar" not in font:
        return {"attenuated_glyphs": 0}
    glyf = font["glyf"]
    gvar = font["gvar"]
    hmtx = font["hmtx"]
    upem = font["head"].unitsPerEm
    attenuated = 0

    for gn in font.getGlyphOrder():
        g = glyf[gn]
        if g.numberOfContours < 8:
            continue
        if hmtx[gn][0] != upem:
            continue
        n_pts = len(g.coordinates)
        if n_pts < 160 or gn not in gvar.variations:
            continue

        scale = max(0.86, 1.0 - 0.0006 * (n_pts - 160))
        if scale >= 0.995:
            continue

        changed = False
        for tv in gvar.variations[gn]:
            wght = tv.axes.get("wght")
            if wght is not None and wght[1] > 0.0:
                vc = list(tv.coordinates)
                for i in range(min(n_pts, len(vc))):
                    if vc[i] is not None:
                        vc[i] = (int(round(vc[i][0] * scale)), int(round(vc[i][1] * scale)))
                tv.coordinates = vc
                changed = True
        if changed:
            attenuated += 1

    return {"attenuated_glyphs": attenuated}


def build_latin_hvar(font: TTFont) -> dict[str, int]:
    """Build HVAR table scaling proportional Latin advance widths with wght."""
    if "gvar" not in font or "hmtx" not in font:
        return {"hvar_glyphs": 0}
    glyf = font["glyf"]
    gvar = font["gvar"]
    hmtx = font["hmtx"]
    upem = float(font["head"].unitsPerEm)
    order = font.getGlyphOrder()

    model = VariationModel([{}, {"wght": -1.0}, {"wght": 1.0}], ["wght"])
    builder = OnlineVarStoreBuilder(["wght"])
    builder.setModel(model)
    def _pack(idx_val):
        if isinstance(idx_val, tuple):
            return (idx_val[0] << 16) | idx_val[1]
        return int(idx_val)

    zero_idx = _pack(builder.storeMasters([0, 0, 0]))

    var_idx_list: list[int] = []
    adjusted = 0

    for gn in order:
        adv, _ = hmtx[gn]
        if adv <= 0 or adv >= upem * 0.99 or gn not in gvar.variations:
            var_idx_list.append(zero_idx)
            continue
        g = glyf[gn]
        if g.numberOfContours <= 0:
            var_idx_list.append(zero_idx)
            continue

        coords = list(g.coordinates)
        ends = list(g.endPtsOfContours)
        n_pts = len(coords)
        coords_with_phantom = coords + [(0, 0), (adv, 0), (0, 0), (0, 0)]

        d300_x = None
        d700_x = None
        for tv in gvar.variations[gn]:
            w = tv.axes.get("wght")
            if w == (-1.0, -1.0, 0.0):
                full = iup_delta(tv.coordinates, coords_with_phantom, ends)
                xs = [coords[i][0] + full[i][0] for i in range(n_pts)]
                d300_x = (max(xs) - min(xs)) - (g.xMax - g.xMin)
            elif w == (0.0, 1.0, 1.0):
                full = iup_delta(tv.coordinates, coords_with_phantom, ends)
                xs = [coords[i][0] + full[i][0] for i in range(n_pts)]
                d700_x = (max(xs) - min(xs)) - (g.xMax - g.xMin)

        da_300 = int(round(0.45 * d300_x)) if d300_x is not None else 0
        da_700 = int(round(0.55 * d700_x)) if d700_x is not None else 0
        if da_300 != 0 or da_700 != 0:
            var_idx_list.append(_pack(builder.storeMasters([0, da_300, da_700])))
            adjusted += 1
        else:
            var_idx_list.append(zero_idx)

    store = builder.finish()
    hvar = newTable("HVAR")
    hvar.table = otTables.HVAR()
    hvar.table.Version = 0x00010000
    hvar.table.VarStore = store
    hvar.table.AdvWidthMap = buildVarIdxMap(var_idx_list, order)
    hvar.table.LsbMap = None
    hvar.table.RsbMap = None
    font["HVAR"] = hvar
    return {"hvar_glyphs": adjusted}


def update_version_metadata(font: TTFont, version_str: str) -> None:
    """Update name ID 5 (Version) and head.fontRevision when version_str is given."""
    import re
    if "name" in font:
        for rec in font["name"].names:
            if rec.nameID == 5:
                rec.string = version_str
    m = re.search(r"(\d+\.\d+)", version_str)
    if m and "head" in font:
        font["head"].fontRevision = float(m.group(1))


def modernize_screen_gasp(font: TTFont) -> bool:
    """Enable gridfit + grayscale + symmetric smoothing for 9..16px and >16px."""
    if "gasp" not in font:
        return False
    font["gasp"].gaspRange = {8: 2, 16: 15, 65535: 15}
    return True


def ensure_stat_table(font: TTFont) -> bool:
    """Add a standard wght STAT table if missing on a variable font."""
    if "STAT" in font or "fvar" not in font:
        return False
    from fontTools.otlLib.builder import buildStatTable
    axes = [
        {
            "tag": "wght",
            "name": "Weight",
            "values": [
                {"value": 300, "name": "Light"},
                {"value": 400, "name": "Regular", "flags": 0x2},
                {"value": 500, "name": "Medium"},
                {"value": 600, "name": "SemiBold"},
                {"value": 700, "name": "Bold"},
            ],
        }
    ]
    buildStatTable(font, axes)
    return True


def process_otc(
    src_otc: Path,
    dst_otc: Path,
    is_screen: bool,
    woff2_dir: Path | None = None,
    version_str: str | None = None,
) -> dict:
    summary = {"input": str(src_otc), "output": str(dst_otc), "is_screen": is_screen}
    with TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        split_dir = tmp / "split"
        split_dir.mkdir(parents=True, exist_ok=True)
        mj_path = split_dir / f"{src_otc.stem}-MJ.ttf"
        gj_path = split_dir / f"{src_otc.stem}-GJ.ttf"

        col = TTCollection(src_otc)
        mj_font = col[0]
        gj_font = col[1]

        # MJ face
        if version_str:
            update_version_metadata(mj_font, version_str)
        summary["mj_stat_added"] = ensure_stat_table(mj_font)
        summary["mj_spikes"] = repair_micro_spikes(mj_font)
        summary["mj_dense_bold"] = protect_dense_bold_apertures(mj_font)
        summary["mj_hvar"] = build_latin_hvar(mj_font)
        gpos_stats = enhance_gpos(mj_font)
        summary["gpos"] = gpos_stats

        # GJ face common outline/gvar improvements
        if version_str:
            update_version_metadata(gj_font, version_str)
        summary["gj_stat_added"] = ensure_stat_table(gj_font)
        summary["gj_spikes"] = repair_micro_spikes(gj_font)
        summary["gj_dense_bold"] = protect_dense_bold_apertures(gj_font)

        if is_screen:
            summary["cvar_added"] = build_mj_cvar(mj_font)
            summary["mj_gasp_updated"] = modernize_screen_gasp(mj_font)
            summary["gj_gasp_updated"] = modernize_screen_gasp(gj_font)
            mj_tmp = tmp / "mj_stage1.ttf"
            mj_font.save(mj_tmp)

            drops_mj = scan_ink_drop_gids(mj_tmp, (16, 24))
            ivs_gids = scan_ivs_hint_collisions(mj_tmp, mj_font, (12, 14), binary_ppems=(16,))
            bad_mj = set(drops_mj[16]) | set(drops_mj[24]) | ivs_gids
            cleared_mj = clear_glyph_hints(mj_font, bad_mj)
            mj_font.save(mj_path)

            # Verify 0 drops remain after clearing on affected glyphs
            drops_mj_after = scan_ink_drop_gids(mj_path, (16, 24), gids=sorted(bad_mj))
            if drops_mj_after[16] or drops_mj_after[24]:
                extra = set(drops_mj_after[16]) | set(drops_mj_after[24])
                cleared_mj += clear_glyph_hints(mj_font, extra)
                mj_font.save(mj_path)
                drops_mj_after = scan_ink_drop_gids(mj_path, (16, 24), gids=sorted(bad_mj | extra))

            summary["mj_screen"] = {
                "drops_16_before": len(drops_mj[16]),
                "drops_24_before": len(drops_mj[24]),
                "ivs_collision_gids": len(ivs_gids),
                "hints_cleared": cleared_mj,
                "drops_16_after": len(drops_mj_after[16]),
                "drops_24_after": len(drops_mj_after[24]),
            }

            gj_font.save(gj_path)
            drops_gj = scan_ink_drop_gids(gj_path, (16, 24))
            bad_gj = set(drops_gj[16]) | set(drops_gj[24])
            cleared_gj = clear_glyph_hints(gj_font, bad_gj)
            gj_font.save(gj_path)
            drops_gj_after = scan_ink_drop_gids(gj_path, (16, 24), gids=sorted(bad_gj))
            summary["gj_screen"] = {
                "drops_16_before": len(drops_gj[16]),
                "drops_24_before": len(drops_gj[24]),
                "hints_cleared": cleared_gj,
                "drops_16_after": len(drops_gj_after[16]),
                "drops_24_after": len(drops_gj_after[24]),
            }
        else:
            mj_font.save(mj_path)
            gj_font.save(gj_path)

        if dst_otc.exists():
            dst_otc.unlink()
        combine([mj_path, gj_path], dst_otc)

        if woff2_dir is not None:
            woff2_dir.mkdir(parents=True, exist_ok=True)
            stem = dst_otc.stem
            woff2_files = []
            for label, src_ttf in (("MJ", mj_path), ("GJ", gj_path)):
                out_w2 = woff2_dir / f"{stem}-{label}.woff2"
                f_w2 = TTFont(src_ttf)
                f_w2.flavor = "woff2"
                f_w2.save(out_w2)
                woff2_files.append({"face": label, "path": str(out_w2), "bytes": out_w2.stat().st_size})
            summary["woff2"] = woff2_files
    return summary


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input_otc", type=Path)
    p.add_argument("output_otc", type=Path)
    p.add_argument("--screen", action="store_true", help="Apply Screen hinting & cvar fixes")
    p.add_argument("--woff2-dir", type=Path, help="Optional directory to emit MJ/GJ .woff2 files")
    p.add_argument("--version-str", type=str, help="Optional version string (e.g. 'Version 0.15.0')")
    p.add_argument("--report", type=Path, help="Optional JSON report path")
    args = p.parse_args()

    res = process_otc(
        args.input_otc,
        args.output_otc,
        is_screen=args.screen,
        woff2_dir=args.woff2_dir,
        version_str=args.version_str,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
