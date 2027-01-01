#!/usr/bin/env python3
"""Assemble full-scale 126,094-glyph Bunsen KAGE Mincho OFF5 Tier 1 (Cubic GLYF)
or Tier 1+2 Hybrid (VARC + Cubic GLYF) fonts from off5_hybrid_export JSONL outputs.

Preserves all non-KAGE glyphs (GJ acgjm, EX Noto, .notdef, space), cmap 12+15 (UVS),
GSUB (jp90/vert), GPOS, STAT, avar, name, OS/2, and horizontal/vertical advance widths.
"""

from __future__ import annotations

import argparse
import array
import json
import struct
import time
from pathlib import Path

from fontTools.misc.transform import DecomposedTransform
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.varLib.iup import iup_delta_optimize

HIDDEN_AXIS_FLAG = 0x0001
WGHT_500_NORM = 0.28875732421875  # matches template avar map for wght=500
AXIS_INDICES_FULL = [(1,), (2,), (3,), (1, 2), (1, 3), (2, 3), (1, 2, 3)]
AXIS_INDEX_MAP = {t: i for i, t in enumerate(AXIS_INDICES_FULL)}


def _contours_to_glyph(ctrs: list[dict]) -> Glyph:
    if not ctrs:
        return Glyph()
    coords: list[tuple[int, int]] = []
    flags: list[int] = []
    end_pts: list[int] = []
    for c in ctrs:
        p = c["p"]
        f = c["f"]
        n = len(f)
        if n < 3:
            continue
        for i in range(n):
            coords.append((p[2 * i], p[2 * i + 1]))
            flags.append(f[i])
        end_pts.append(len(coords) - 1)
    if not end_pts:
        return Glyph()
    gl = Glyph()
    gl.numberOfContours = len(end_pts)
    gl.coordinates = GlyphCoordinates(coords)
    gl.flags = array.array("B", flags)
    gl.endPtsOfContours = end_pts
    gl.program = Program()
    return gl


def _flat_pts(ctrs: list[dict]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for c in ctrs:
        p = c["p"]
        f = c["f"]
        n = len(f)
        if n < 3:
            continue
        for i in range(n):
            out.append((p[2 * i], p[2 * i + 1]))
    return out


def _make_tv(
    axes: dict[str, tuple[float, float, float]],
    base: list[tuple[int, int]],
    target: list[tuple[int, int]],
    gl: Glyph,
    iup_tol: float | None,
    *,
    aw_delta: int = 0,
) -> TupleVariation | None:
    deltas = [(t[0] - b[0], t[1] - b[1]) for b, t in zip(base, target)]
    if not aw_delta and not any(dx or dy for dx, dy in deltas):
        return None
    deltas.extend([(0, 0), (aw_delta, 0), (0, 0), (0, 0)])
    if iup_tol is not None and gl.numberOfContours > 0:
        coords = list(gl.coordinates) + [(0, 0), (0, 0), (0, 0), (0, 0)]
        opt = iup_delta_optimize(deltas, coords, gl.endPtsOfContours, tolerance=iup_tol)
        # Only keep IUP sparse representation when it saves at least 20% of points
        n_kept = sum(1 for d in opt if d is not None)
        if n_kept == 0:
            return None
        if n_kept <= int(len(deltas) * 0.72):
            return TupleVariation(axes, opt)
    return TupleVariation(axes, deltas)


def _make_tv_bilinear(
    axes: dict[str, tuple[float, float, float]],
    m0: list[tuple[int, int]],
    ma: list[tuple[int, int]],
    mb: list[tuple[int, int]],
    mab: list[tuple[int, int]],
    gl: Glyph,
    iup_tol: float | None,
) -> TupleVariation | None:
    deltas = [
        (ab[0] - a[0] - b[0] + z[0], ab[1] - a[1] - b[1] + z[1])
        for z, a, b, ab in zip(m0, ma, mb, mab)
    ]
    if not any(dx or dy for dx, dy in deltas):
        return None
    deltas.extend([(0, 0), (0, 0), (0, 0), (0, 0)])
    if iup_tol is not None and gl.numberOfContours > 0:
        coords = list(gl.coordinates) + [(0, 0), (0, 0), (0, 0), (0, 0)]
        opt = iup_delta_optimize(deltas, coords, gl.endPtsOfContours, tolerance=iup_tol)
        n_kept = sum(1 for d in opt if d is not None)
        if n_kept == 0:
            return None
        if n_kept <= int(len(deltas) * 0.72):
            return TupleVariation(axes, opt)
    return TupleVariation(axes, deltas)


def _make_vc(r: dict) -> otTables.VarComponent:
    vc = otTables.VarComponent()
    flags = 0
    vc.glyphName = r["gn"]
    vc.transform = DecomposedTransform()
    tx = int(r["tx"])
    ty = int(r["ty"])
    if tx != 0:
        flags |= otTables.VarComponentFlags.HAVE_TRANSLATE_X
        vc.transform.translateX = float(tx)
    if ty != 0:
        flags |= otTables.VarComponentFlags.HAVE_TRANSLATE_Y
        vc.transform.translateY = float(ty)
    cw = float(r["cw"])
    ch = float(r["ch"])
    d = float(r["d"])
    ax_idxs: list[int] = []
    ax_vals: list[float] = []
    if abs(cw) > 1e-4:
        ax_idxs.append(1)
        ax_vals.append(max(-1.0, min(1.0, cw)))
    if abs(ch) > 1e-4:
        ax_idxs.append(2)
        ax_vals.append(max(-1.0, min(1.0, ch)))
    if abs(d) > 1e-4:
        ax_idxs.append(3)
        ax_vals.append(max(0.0, min(1.0, d)))
    if ax_idxs:
        flags |= otTables.VarComponentFlags.HAVE_AXES
        vc.axisIndicesIndex = AXIS_INDEX_MAP[tuple(ax_idxs)]
        vc.axisValues = tuple(ax_vals)
    vc.flags = flags
    return vc


def _table_sizes(font_path: Path) -> dict[str, int]:
    sizes: dict[str, int] = {}
    with font_path.open("rb") as f:
        _sfnt, num_tables, _sr, _es, _rs = struct.unpack(">4sHHHH", f.read(12))
        for _ in range(num_tables):
            tag, _csum, _off, length = struct.unpack(">4sIII", f.read(16))
            sizes[tag.decode("latin1")] = length
    return sizes


def _build_part_tvs(
    ms: list[list[dict]],
    gl: Glyph,
    iup_tol: float | None,
    two_weight: bool,
) -> list[TupleVariation]:
    # [0:400, 1:300, 2:500, 3:700, 4:cw-, 5:cw+, 6:ch-, 7:ch+, 8:d1, 9:w700*d1,
    #  10:w300*d1, 11:cw-*ch-, 12:cw+*ch-, 13:cw-*ch+, 14:cw+*ch+]
    base = _flat_pts(ms[0])
    tvs: list[TupleVariation] = []
    if not base:
        return tvs
    m_cw_lo = _flat_pts(ms[4])
    m_cw_hi = _flat_pts(ms[5])
    m_ch_lo = _flat_pts(ms[6])
    m_ch_hi = _flat_pts(ms[7])
    m_d1 = _flat_pts(ms[8])
    m_w300 = _flat_pts(ms[1])
    m_w700 = _flat_pts(ms[3])
    w_specs = [
        ({"wght": (-1.0, -1.0, 0.0)}, m_w300),
        ({"wght": (0.0, 1.0, 1.0)}, m_w700),
        ({"CWDT": (-1.0, -1.0, 0.0)}, m_cw_lo),
        ({"CWDT": (0.0, 1.0, 1.0)}, m_cw_hi),
        ({"CHGT": (-1.0, -1.0, 0.0)}, m_ch_lo),
        ({"CHGT": (0.0, 1.0, 1.0)}, m_ch_hi),
        ({"DENS": (0.0, 1.0, 1.0)}, m_d1),
    ]
    if not two_weight:
        w_specs.insert(1, ({"wght": (0.0, WGHT_500_NORM, 1.0)}, _flat_pts(ms[2])))
    for axes, pts in w_specs:
        tv = _make_tv(axes, base, pts, gl, iup_tol)
        if tv is not None:
            tvs.append(tv)
    tv_int = _make_tv_bilinear(
        {"wght": (0.0, 1.0, 1.0), "DENS": (0.0, 1.0, 1.0)},
        base,
        m_w700,
        m_d1,
        _flat_pts(ms[9]),
        gl,
        iup_tol,
    )
    if tv_int is not None:
        tvs.append(tv_int)
    if len(ms) >= 11:
        tv_ld = _make_tv_bilinear(
            {"wght": (-1.0, -1.0, 0.0), "DENS": (0.0, 1.0, 1.0)},
            base,
            m_w300,
            m_d1,
            _flat_pts(ms[10]),
            gl,
            iup_tol,
        )
        if tv_ld is not None:
            tvs.append(tv_ld)
    if len(ms) >= 15:
        for c_axes, ma, mb, c_idx in (
            ({"CWDT": (-1.0, -1.0, 0.0), "CHGT": (-1.0, -1.0, 0.0)}, m_cw_lo, m_ch_lo, 11),
            ({"CWDT": (0.0, 1.0, 1.0), "CHGT": (-1.0, -1.0, 0.0)}, m_cw_hi, m_ch_lo, 12),
            ({"CWDT": (-1.0, -1.0, 0.0), "CHGT": (0.0, 1.0, 1.0)}, m_cw_lo, m_ch_hi, 13),
            ({"CWDT": (0.0, 1.0, 1.0), "CHGT": (0.0, 1.0, 1.0)}, m_cw_hi, m_ch_hi, 14),
        ):
            tv_c = _make_tv_bilinear(
                c_axes,
                base,
                ma,
                mb,
                _flat_pts(ms[c_idx]),
                gl,
                iup_tol,
            )
            if tv_c is not None:
                tvs.append(tv_c)
    return tvs


def _build_flat_tvs(
    ms: list[list[dict]],
    gl: Glyph,
    iup_tol: float | None,
    two_weight: bool,
    aw_m: list[int] | None = None,
) -> list[TupleVariation]:
    base = _flat_pts(ms[0])
    tvs: list[TupleVariation] = []
    if not base:
        return tvs
    fw_specs = [
        ({"wght": (-1.0, -1.0, 0.0)}, 1),
        ({"wght": (0.0, 1.0, 1.0)}, 3),
    ]
    if not two_weight:
        fw_specs.insert(1, ({"wght": (0.0, WGHT_500_NORM, 1.0)}, 2))
    aw0 = int(aw_m[0]) if aw_m else 0
    for axes, idx in fw_specs:
        aw_delta = (int(aw_m[idx]) - aw0) if aw_m else 0
        tv = _make_tv(axes, base, _flat_pts(ms[idx]), gl, iup_tol, aw_delta=aw_delta)
        if tv is not None:
            tvs.append(tv)
    return tvs


NATIVE_SCRIPTS = ("DFLT", "cyrl", "grek", "hani", "kana", "latn")


def _make_value_record(d: dict | None) -> tuple[otTables.ValueRecord | None, int]:
    if not d:
        return None, 0
    vf = 0
    vr = otTables.ValueRecord()
    xp = int(d.get("x_placement", 0))
    yp = int(d.get("y_placement", 0))
    xa = int(d.get("x_advance", 0))
    ya = int(d.get("y_advance", 0))
    if xp:
        vr.XPlacement = xp
        vf |= 0x0001
    if yp:
        vr.YPlacement = yp
        vf |= 0x0002
    if xa:
        vr.XAdvance = xa
        vf |= 0x0004
    if ya:
        vr.YAdvance = ya
        vf |= 0x0008
    return (vr, vf) if vf else (None, 0)


def _normalize_vr(d: dict | None, vf: int) -> otTables.ValueRecord | None:
    if vf == 0:
        return None
    vr = otTables.ValueRecord()
    src = d or {}
    if vf & 0x0001:
        vr.XPlacement = int(src.get("x_placement", 0))
    if vf & 0x0002:
        vr.YPlacement = int(src.get("y_placement", 0))
    if vf & 0x0004:
        vr.XAdvance = int(src.get("x_advance", 0))
    if vf & 0x0008:
        vr.YAdvance = int(src.get("y_advance", 0))
    return vr


def _build_native_gsub(gsub_spec: dict, gid_of: dict[str, int]):
    feat_map: dict[str, dict[str, str]] = {}
    for tag in ("jp90", "vert"):
        mapping: dict[str, str] = {}
        for pair in gsub_spec.get(tag, []) or []:
            src_gn, dst_gn = pair[0], pair[1]
            if src_gn in gid_of and dst_gn in gid_of and src_gn not in mapping:
                mapping[src_gn] = dst_gn
        if mapping:
            feat_map[tag] = mapping
    if not feat_map:
        return None

    tbl = otTables.GSUB()
    tbl.Version = 0x00010000
    tbl.FeatureList = otTables.FeatureList()
    tbl.FeatureList.FeatureRecord = []
    tbl.LookupList = otTables.LookupList()
    tbl.LookupList.Lookup = []
    for idx, tag in enumerate(sorted(feat_map.keys())):
        fr = otTables.FeatureRecord()
        fr.FeatureTag = tag
        fr.Feature = otTables.Feature()
        fr.Feature.LookupListIndex = [idx]
        tbl.FeatureList.FeatureRecord.append(fr)

        lk = otTables.Lookup()
        lk.LookupType = 1
        lk.LookupFlag = 0
        st = otTables.SingleSubst()
        st.mapping = dict(feat_map[tag])
        lk.SubTable = [st]
        tbl.LookupList.Lookup.append(lk)

    feat_idxs = list(range(len(tbl.FeatureList.FeatureRecord)))
    tbl.ScriptList = otTables.ScriptList()
    tbl.ScriptList.ScriptRecord = []
    for stag in NATIVE_SCRIPTS:
        sr = otTables.ScriptRecord()
        sr.ScriptTag = stag
        sr.Script = otTables.Script()
        sr.Script.DefaultLangSys = otTables.LangSys()
        sr.Script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
        sr.Script.DefaultLangSys.FeatureIndex = list(feat_idxs)
        sr.Script.LangSysRecord = []
        tbl.ScriptList.ScriptRecord.append(sr)

    gt = newTable("GSUB")
    gt.table = tbl
    return gt


def _build_single_pos_lookup(entries: list[dict], gid_of: dict[str, int]):
    filtered: dict[str, dict] = {}
    vf = 0
    for e in entries:
        gn = e["glyph"]
        if gn not in gid_of or gn in filtered:
            continue
        _vr, evf = _make_value_record(e.get("value"))
        if evf:
            filtered[gn] = e.get("value") or {}
            vf |= evf
    if not filtered or vf == 0:
        return None
    glyphs = sorted(filtered.keys(), key=lambda g: gid_of[g])
    sp = otTables.SinglePos()
    sp.Format = 2
    sp.Coverage = otTables.Coverage()
    sp.Coverage.glyphs = glyphs
    sp.ValueFormat = vf
    sp.Value = [_normalize_vr(filtered[g], vf) for g in glyphs]
    sp.ValueCount = len(glyphs)
    lk = otTables.Lookup()
    lk.LookupType = 1
    lk.LookupFlag = 0
    lk.SubTable = [sp]
    return lk


def _build_pair_pos_fmt1_subtable(pairs: list[dict], gid_of: dict[str, int]):
    by_first: dict[str, dict[str, dict]] = {}
    vf1 = 0
    vf2 = 0
    for p in pairs:
        g1, g2 = p["first"], p["second"]
        if g1 not in gid_of or g2 not in gid_of:
            continue
        _v1, f1 = _make_value_record(p.get("first_value"))
        _v2, f2 = _make_value_record(p.get("second_value"))
        if not (f1 or f2):
            continue
        vf1 |= f1
        vf2 |= f2
        by_first.setdefault(g1, {})[g2] = p
    if not by_first or (vf1 == 0 and vf2 == 0):
        return None
    firsts = sorted(by_first.keys(), key=lambda g: gid_of[g])
    pp = otTables.PairPos()
    pp.Format = 1
    pp.Coverage = otTables.Coverage()
    pp.Coverage.glyphs = firsts
    pp.ValueFormat1 = vf1
    pp.ValueFormat2 = vf2
    pp.PairSet = []
    for g1 in firsts:
        ps = otTables.PairSet()
        ps.PairValueRecord = []
        for g2 in sorted(by_first[g1].keys(), key=lambda g: gid_of[g]):
            rec = by_first[g1][g2]
            pvr = otTables.PairValueRecord()
            pvr.SecondGlyph = g2
            pvr.Value1 = _normalize_vr(rec.get("first_value"), vf1)
            pvr.Value2 = _normalize_vr(rec.get("second_value"), vf2)
            ps.PairValueRecord.append(pvr)
        ps.PairValueCount = len(ps.PairValueRecord)
        pp.PairSet.append(ps)
    pp.PairSetCount = len(pp.PairSet)
    return pp


def _build_pair_pos_fmt2_subtable(tbl_spec: dict | None, gid_of: dict[str, int]):
    if not tbl_spec:
        return None
    raw_rules = tbl_spec.get("rules") or []
    if not raw_rules:
        return None
    c1_map: dict[str, int] = {
        g: int(c) for g, c in tbl_spec.get("class1_glyphs", []) if g in gid_of and int(c) > 0
    }
    c2_map: dict[str, int] = {
        g: int(c) for g, c in tbl_spec.get("class2_glyphs", []) if g in gid_of and int(c) > 0
    }
    used_c1 = sorted({c for c in c1_map.values()})
    used_c2 = sorted({c for c in c2_map.values()})
    if not used_c1 or not used_c2:
        return None
    r1 = {c: i + 1 for i, c in enumerate(used_c1)}
    r2 = {c: i + 1 for i, c in enumerate(used_c2)}
    c1_dense = {g: r1[c] for g, c in c1_map.items()}
    c2_dense = {g: r2[c] for g, c in c2_map.items()}

    vf1 = 0
    vf2 = 0
    matrix: dict[tuple[int, int], dict] = {}
    for rule in raw_rules:
        oc1, oc2 = int(rule["class1"]), int(rule["class2"])
        if oc1 not in r1 or oc2 not in r2:
            continue
        _v1, f1 = _make_value_record(rule.get("first_value"))
        _v2, f2 = _make_value_record(rule.get("second_value"))
        if not (f1 or f2):
            continue
        vf1 |= f1
        vf2 |= f2
        matrix[(r1[oc1], r2[oc2])] = rule
    if not matrix or (vf1 == 0 and vf2 == 0):
        return None

    c1_cnt = len(used_c1) + 1
    c2_cnt = len(used_c2) + 1
    pp = otTables.PairPos()
    pp.Format = 2
    pp.Coverage = otTables.Coverage()
    pp.Coverage.glyphs = sorted(c1_dense.keys(), key=lambda g: gid_of[g])
    pp.ValueFormat1 = vf1
    pp.ValueFormat2 = vf2
    pp.ClassDef1 = otTables.ClassDef()
    pp.ClassDef1.classDefs = c1_dense
    pp.ClassDef2 = otTables.ClassDef()
    pp.ClassDef2.classDefs = c2_dense
    pp.Class1Count = c1_cnt
    pp.Class2Count = c2_cnt
    pp.Class1Record = []
    for i in range(c1_cnt):
        c1r = otTables.Class1Record()
        c1r.Class2Record = []
        for j in range(c2_cnt):
            c2r = otTables.Class2Record()
            rec = matrix.get((i, j))
            c2r.Value1 = _normalize_vr(rec.get("first_value") if rec else None, vf1)
            c2r.Value2 = _normalize_vr(rec.get("second_value") if rec else None, vf2)
            c1r.Class2Record.append(c2r)
        pp.Class1Record.append(c1r)
    return pp


def _build_native_gpos(gpos_data: dict, gid_of: dict[str, int]):
    lookups: list[otTables.Lookup] = []
    feat_lookups: dict[str, list[int]] = {}

    def _add_single(tag: str, entries: list[dict] | None) -> None:
        if not entries:
            return
        lk = _build_single_pos_lookup(entries, gid_of)
        if lk is not None:
            feat_lookups.setdefault(tag, []).append(len(lookups))
            lookups.append(lk)

    def _add_pair(tag: str, pairs: list[dict] | None, classes: dict | None) -> None:
        subs = []
        if pairs:
            st1 = _build_pair_pos_fmt1_subtable(pairs, gid_of)
            if st1 is not None:
                subs.append(st1)
        if classes:
            st2 = _build_pair_pos_fmt2_subtable(classes, gid_of)
            if st2 is not None:
                subs.append(st2)
        if subs:
            lk = otTables.Lookup()
            lk.LookupType = 2
            lk.LookupFlag = 0
            lk.SubTable = subs
            feat_lookups.setdefault(tag, []).append(len(lookups))
            lookups.append(lk)

    _add_pair("chws", gpos_data.get("chws_pairs"), gpos_data.get("chws_classes"))
    _add_single("halt", gpos_data.get("halt"))
    _add_pair("kern", gpos_data.get("kern_pairs"), gpos_data.get("kern_classes"))
    _add_single("palt", gpos_data.get("palt"))
    _add_pair("vchw", gpos_data.get("vchw_pairs"), gpos_data.get("vchw_classes"))
    _add_single("vhal", gpos_data.get("vhal"))
    _add_pair("vkrn", gpos_data.get("vkrn_pairs"), gpos_data.get("vkrn_classes"))
    _add_single("vpal", gpos_data.get("vpal"))

    if not feat_lookups:
        return None

    tbl = otTables.GPOS()
    tbl.Version = 0x00010000
    tbl.LookupList = otTables.LookupList()
    tbl.LookupList.Lookup = lookups
    tbl.FeatureList = otTables.FeatureList()
    tbl.FeatureList.FeatureRecord = []
    for tag in sorted(feat_lookups.keys()):
        fr = otTables.FeatureRecord()
        fr.FeatureTag = tag
        fr.Feature = otTables.Feature()
        fr.Feature.LookupListIndex = feat_lookups[tag]
        tbl.FeatureList.FeatureRecord.append(fr)

    feat_idxs = list(range(len(tbl.FeatureList.FeatureRecord)))
    tbl.ScriptList = otTables.ScriptList()
    tbl.ScriptList.ScriptRecord = []
    for stag in NATIVE_SCRIPTS:
        sr = otTables.ScriptRecord()
        sr.ScriptTag = stag
        sr.Script = otTables.Script()
        sr.Script.DefaultLangSys = otTables.LangSys()
        sr.Script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
        sr.Script.DefaultLangSys.FeatureIndex = list(feat_idxs)
        sr.Script.LangSysRecord = []
        tbl.ScriptList.ScriptRecord.append(sr)

    gt = newTable("GPOS")
    gt.table = tbl
    return gt


def _make_varc_table(varc_entries: list[tuple[int, str, list[otTables.VarComponent]]]):
    varc_entries.sort(key=lambda x: x[0])
    tbl = otTables.VARC()
    tbl.Version = 0x00010000
    cov = otTables.Coverage()
    cov.glyphs = [gn for _, gn, _ in varc_entries]
    tbl.Coverage = cov
    tbl.MultiVarStore = None
    tbl.ConditionList = None
    ail = otTables.AxisIndicesList()
    ail.Item = [list(t) for t in AXIS_INDICES_FULL]
    tbl.AxisIndicesList = ail
    vcgs = otTables.VarCompositeGlyphs()
    vcgs.VarCompositeGlyph = [otTables.VarCompositeGlyph(c) for _, _, c in varc_entries]
    tbl.VarCompositeGlyphs = vcgs
    vt = newTable("VARC")
    vt.table = tbl
    return vt


def _make_rect_glyph(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    gl = Glyph()
    gl.numberOfContours = 1
    gl.coordinates = GlyphCoordinates([(x0, y0), (x0, y1), (x1, y1), (x1, y0)])
    gl.flags = array.array("B", [1, 1, 1, 1])
    gl.endPtsOfContours = [3]
    gl.program = Program()
    return gl


def assemble_retrofit(
    template: Path,
    export_dir: Path,
    out: Path,
    *,
    iup_tol: float | None = 6.0,
    two_weight: bool = True,
    report_json: Path | None = None,
) -> dict:
    t0 = time.monotonic()
    export_stats = json.loads((export_dir / "stats.json").read_text(encoding="utf-8"))
    is_hybrid = export_stats["mode"] == "Hybrid"

    print(f"[1/4] Loading template {template}...", flush=True)
    font = TTFont(template, recalcBBoxes=False)
    glyph_order = list(font.getGlyphOrder())
    glyf_table = font["GLYF"]
    gvar_table = font["GVAR"]
    hmtx_table = font["HMTX"]
    vmtx_table = font["VMTX"]
    ascender = int(font["HHEA"].ascent)
    upem = int(font["head"].unitsPerEm)
    orig_count = len(glyph_order)

    _ = gvar_table.variations
    _ = glyf_table.glyphs

    # Protect any glyph referenced by a template TrueType composite glyph (numberOfContours == -1)
    # so FreeType/HarfBuzz never see a GLYF composite pointing at an empty-GLYF VARC stub.
    protected_gns: set[str] = set()
    for gn in glyph_order:
        gl = glyf_table.glyphs.get(gn)
        if gl is None:
            continue
        is_comp = (
            getattr(gl, "numberOfContours", 0) == -1
            if hasattr(gl, "numberOfContours")
            else (getattr(gl, "data", b"")[:2] == b"\xff\xff")
        )
        if is_comp:
            gl.expand(glyf_table)
            for comp in gl.components:
                protected_gns.add(comp.glyphName)
    if protected_gns:
        print(f"  protecting {len(protected_gns):,} template composite child glyphs from VARC replacement", flush=True)

    varc_entries: list[tuple[int, str, list[otTables.VarComponent]]] = []
    parts_added = 0

    if is_hybrid:
        parts_path = export_dir / "parts.jsonl"
        print(f"[2/4] Loading VARC parts from {parts_path}...", flush=True)
        with parts_path.open(encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                gn = rec["gn"]
                ms = rec["m"]
                gl = _contours_to_glyph(ms[0])
                glyph_order.append(gn)
                glyf_table.glyphs[gn] = gl
                gvar_table.variations[gn] = _build_part_tvs(ms, gl, iup_tol, two_weight)
                if gl.numberOfContours > 0:
                    gl.recalcBounds(glyf_table)
                    hmtx_table[gn] = (upem, int(gl.xMin))
                    vmtx_table[gn] = (upem, int(ascender - gl.yMax))
                else:
                    hmtx_table[gn] = (upem, 0)
                    vmtx_table[gn] = (upem, 0)
                parts_added += 1
        print(f"  added {parts_added:,} part glyphs ({time.monotonic() - t0:.1f}s)", flush=True)

        from fontTools.ttLib.tables._f_v_a_r import Axis

        name_table = font["name"]
        for tag, lo, default, hi, label in (
            ("CWDT", -1.0, 0.0, 1.0, "Component Width"),
            ("CHGT", -1.0, 0.0, 1.0, "Component Height"),
            ("DENS", 0.0, 0.0, 1.0, "Optical Density"),
        ):
            ax = Axis()
            ax.axisTag = tag
            ax.minValue = lo
            ax.defaultValue = default
            ax.maxValue = hi
            ax.flags = HIDDEN_AXIS_FLAG
            ax.axisNameID = name_table.addName(label)
            font["fvar"].axes.append(ax)
            font["avar"].segments[tag] = {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}
        for inst in font["fvar"].instances:
            inst.coordinates["CWDT"] = 0.0
            inst.coordinates["CHGT"] = 0.0
            inst.coordinates["DENS"] = 0.0

    glyphs_path = export_dir / "glyphs.jsonl"
    print(f"[3/4] Replacing glyphs from {glyphs_path}...", flush=True)
    replaced_flat = 0
    replaced_varc = 0
    residuals_added = 0
    skipped_protected = 0
    with glyphs_path.open(encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            gid = int(rec["gid"])
            gn = glyph_order[gid]
            orig_aw, _ = hmtx_table[gn]
            orig_ah, orig_tsb = vmtx_table[gn]
            if rec["k"] == "varc":
                if gn in protected_gns:
                    skipped_protected += 1
                    continue
                orig_gl = glyf_table.glyphs[gn]
                if hasattr(orig_gl, "yMax"):
                    orig_ymax = int(orig_gl.yMax)
                elif getattr(orig_gl, "data", b"") and len(orig_gl.data) >= 10:
                    orig_ymax = struct.unpack(">h", orig_gl.data[8:10])[0]
                elif hasattr(orig_gl, "numberOfContours") and orig_gl.numberOfContours != 0:
                    orig_gl.recalcBounds(glyf_table)
                    orig_ymax = int(orig_gl.yMax)
                else:
                    orig_ymax = 0
                glyf_table.glyphs[gn] = Glyph()
                gvar_table.variations[gn] = []
                hmtx_table[gn] = (orig_aw, 0)
                vmtx_table[gn] = (orig_ah, orig_tsb + orig_ymax)
                comps = [_make_vc(r) for r in rec["refs"]]
                res_m = rec.get("res_m")
                if res_m:
                    res_gl = _contours_to_glyph(res_m[0])
                    if res_gl.numberOfContours > 0:
                        res_gn = f"vr{gid:06d}"
                        glyph_order.append(res_gn)
                        glyf_table.glyphs[res_gn] = res_gl
                        gvar_table.variations[res_gn] = _build_flat_tvs(res_m, res_gl, iup_tol, two_weight)
                        res_gl.recalcBounds(glyf_table)
                        hmtx_table[res_gn] = (upem, int(res_gl.xMin))
                        vmtx_table[res_gn] = (upem, int(ascender - res_gl.yMax))
                        comps.append(_make_vc({"gn": res_gn, "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}))
                        residuals_added += 1
                varc_entries.append((gid, gn, comps))
                replaced_varc += 1
            else:
                ms = rec["m"]
                gl = _contours_to_glyph(ms[0])
                glyf_table.glyphs[gn] = gl
                gvar_table.variations[gn] = _build_flat_tvs(ms, gl, iup_tol, two_weight)
                if gl.numberOfContours > 0:
                    gl.recalcBounds(glyf_table)
                    hmtx_table[gn] = (orig_aw, int(gl.xMin))
                    vmtx_table[gn] = (orig_ah, int(ascender - gl.yMax))
                replaced_flat += 1
            if (replaced_flat + replaced_varc) % 25000 == 0:
                print(
                    f"  processed {replaced_flat + replaced_varc:,} (flat={replaced_flat:,}, varc={replaced_varc:,}) [{time.monotonic() - t0:.1f}s]",
                    flush=True,
                )

    font.setGlyphOrder(glyph_order)
    glyf_table.glyphOrder = glyph_order
    font["MAXP"].numGlyphs = len(glyph_order)

    if is_hybrid and varc_entries:
        font["VARC"] = _make_varc_table(varc_entries)

    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[4/4] Saving {out} ({len(glyph_order):,} glyphs)...", flush=True)
    font.save(out)

    sizes = _table_sizes(out)
    total_bytes = out.stat().st_size
    report = {
        "mode_pipeline": "retrofit",
        "out": str(out),
        "mode": export_stats["mode"],
        "iup_tol": iup_tol,
        "bytes": total_bytes,
        "orig_glyphs": orig_count,
        "total_glyphs": len(glyph_order),
        "parts_added": parts_added,
        "residuals_added": residuals_added,
        "replaced_flat": replaced_flat,
        "replaced_varc": replaced_varc,
        "skipped_protected_composites": skipped_protected,
        "export_stats": export_stats,
        "tables": sizes,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }
    if report_json:
        report_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"DONE {out.name}: {total_bytes:,} B ({total_bytes/1e6:.2f} MB) | "
        f"GLYF={sizes.get('GLYF',0):,} GVAR={sizes.get('GVAR',0):,} VARC={sizes.get('VARC',0):,} | "
        f"{time.monotonic() - t0:.1f}s"
    )
    return report


def assemble_native(
    export_dir: Path,
    out: Path,
    *,
    iup_tol: float | None = 6.0,
    two_weight: bool = True,
    family_en: str | None = None,
    family_ja: str | None = None,
    version_str: str = "Version 0.14.0",
    report_json: Path | None = None,
) -> dict:
    """Build a standalone OFF 5th Edition Variable Font directly from native KAGE export JSONLs."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.ttLib.beyond64k import upper_tables
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
    from fontTools.ttLib.tables._f_v_a_r import Axis
    from fontTools.ttLib.tables._g_l_y_f import table__g_l_y_f
    from fontTools.ttLib.tables._l_o_c_a import table__l_o_c_a

    t0 = time.monotonic()
    manifest = json.loads((export_dir / "manifest.json").read_text(encoding="utf-8"))
    export_stats = json.loads((export_dir / "stats.json").read_text(encoding="utf-8"))
    is_hybrid = export_stats["mode"] == "Hybrid"

    upem = int(manifest["upem"])
    ascender = int(manifest["ascender"])
    descent = int(manifest["descent"])
    fam_en = family_en or manifest["family_en"]
    fam_ja = family_ja or manifest["family_ja"]
    mglyphs = manifest["glyphs"]

    explicit_space = bool(manifest.get("explicit_space"))
    if explicit_space:
        glyph_order: list[str] = [".notdef"]
        gid_to_gn: dict[int, str] = {0: ".notdef"}
        cmap12: dict[int, str] = {}
    else:
        glyph_order = [".notdef", "space"]
        gid_to_gn = {0: ".notdef", 1: "space"}
        cmap12 = {0x0020: "space"}
    uvs_dict: dict[int, list[tuple[int, str]]] = {}
    aw_by_gn: dict[str, int] = {}
    ah_by_gn: dict[str, int] = {}

    for entry in mglyphs:
        gid = int(entry["gid"])
        gn = entry["gn"]
        glyph_order.append(gn)
        gid_to_gn[gid] = gn
        aw_by_gn[gn] = int(entry["aw"]) if entry.get("aw") is not None else upem
        ah_by_gn[gn] = int(entry["ah"]) if entry.get("ah") is not None else upem

        if entry.get("cps"):
            for cp in entry["cps"]:
                cmap12[int(cp)] = gn
        if entry.get("ivs"):
            for base_cp, vs_cp in entry["ivs"]:
                uvs_dict.setdefault(int(vs_cp), []).append((int(base_cp), gn))
        if not entry.get("cps") and not entry.get("ivs"):
            vs = entry.get("vs")
            cp = int(entry.get("cp", 0))
            if vs is not None:
                uvs_dict.setdefault(int(vs), []).append((cp, gn))
            elif cp > 0:
                cmap12[cp] = gn

    glyf_tbl = table__g_l_y_f()
    glyf_tbl.glyphs = {}
    gvar_vars: dict[str, list[TupleVariation]] = {}
    hmtx: dict[str, tuple[int, int]] = {}
    vmtx: dict[str, tuple[int, int]] = {}

    # .notdef (and legacy implicit space)
    notdef_gl = _make_rect_glyph(int(upem * 0.08), 0, int(upem * 0.42), int(upem * 0.72))
    notdef_gl.recalcBounds(glyf_tbl)
    glyf_tbl.glyphs[".notdef"] = notdef_gl
    gvar_vars[".notdef"] = []
    hmtx[".notdef"] = (upem, int(upem * 0.08))
    vmtx[".notdef"] = (upem, ascender - int(upem * 0.72))

    if not explicit_space:
        glyf_tbl.glyphs["space"] = Glyph()
        gvar_vars["space"] = []
        hmtx["space"] = (upem // 2, 0)
        vmtx["space"] = (upem, ascender)

    start_idx = 1 if explicit_space else 2
    for gn in glyph_order[start_idx:]:
        glyf_tbl.glyphs[gn] = Glyph()
        gvar_vars[gn] = []
        hmtx[gn] = (aw_by_gn.get(gn, upem), 0)
        vmtx[gn] = (ah_by_gn.get(gn, upem), ascender)

    print(f"[1/4] Building native OFF5 ({len(glyph_order):,} base glyphs, mode={export_stats['mode']})...", flush=True)

    max_points = 0
    max_contours = 0
    parts_added = 0
    if is_hybrid:
        parts_path = export_dir / "parts.jsonl"
        print(f"[2/4] Loading VARC parts from {parts_path}...", flush=True)
        with parts_path.open(encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                gn = rec["gn"]
                ms = rec["m"]
                gl = _contours_to_glyph(ms[0])
                glyph_order.append(gn)
                glyf_tbl.glyphs[gn] = gl
                gvar_vars[gn] = _build_part_tvs(ms, gl, iup_tol, two_weight)
                if gl.numberOfContours > 0:
                    gl.recalcBounds(glyf_tbl)
                    max_points = max(max_points, len(gl.coordinates))
                    max_contours = max(max_contours, gl.numberOfContours)
                    hmtx[gn] = (upem, int(gl.xMin))
                    vmtx[gn] = (upem, int(ascender - gl.yMax))
                else:
                    hmtx[gn] = (upem, 0)
                    vmtx[gn] = (upem, ascender)
                parts_added += 1

    glyphs_path = export_dir / "glyphs.jsonl"
    print(f"[3/4] Populating glyphs from {glyphs_path}...", flush=True)
    varc_entries: list[tuple[int, str, list[otTables.VarComponent]]] = []
    flat_count = 0
    varc_count = 0
    residuals_added = 0
    bbox_x0, bbox_y0, bbox_x1, bbox_y1 = 0, descent, upem, ascender

    with glyphs_path.open(encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            gid = int(rec["gid"])
            gn = gid_to_gn[gid]
            if rec["k"] == "varc":
                glyf_tbl.glyphs[gn] = Glyph()
                gvar_vars[gn] = []
                hmtx[gn] = (upem, 0)
                # Empty-GLYF VARC glyph: vertOriginY = 0 + tsb => set tsb = ascender
                vmtx[gn] = (upem, ascender)
                comps = [_make_vc(r) for r in rec["refs"]]
                res_m = rec.get("res_m")
                if res_m:
                    res_gl = _contours_to_glyph(res_m[0])
                    if res_gl.numberOfContours > 0:
                        res_gn = f"vr{gid:06d}"
                        glyph_order.append(res_gn)
                        glyf_tbl.glyphs[res_gn] = res_gl
                        gvar_vars[res_gn] = _build_flat_tvs(res_m, res_gl, iup_tol, two_weight)
                        res_gl.recalcBounds(glyf_tbl)
                        max_points = max(max_points, len(res_gl.coordinates))
                        max_contours = max(max_contours, res_gl.numberOfContours)
                        hmtx[res_gn] = (upem, int(res_gl.xMin))
                        vmtx[res_gn] = (upem, int(ascender - res_gl.yMax))
                        bbox_x0 = min(bbox_x0, int(res_gl.xMin))
                        bbox_y0 = min(bbox_y0, int(res_gl.yMin))
                        bbox_x1 = max(bbox_x1, int(res_gl.xMax))
                        bbox_y1 = max(bbox_y1, int(res_gl.yMax))
                        comps.append(_make_vc({"gn": res_gn, "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}))
                        residuals_added += 1
                varc_entries.append((gid, gn, comps))
                varc_count += 1
            else:
                ms = rec["m"]
                aw_m = rec.get("aw_m")
                gl = _contours_to_glyph(ms[0])
                glyf_tbl.glyphs[gn] = gl
                gvar_vars[gn] = _build_flat_tvs(ms, gl, iup_tol, two_weight, aw_m=aw_m)
                if gl.numberOfContours > 0:
                    gl.recalcBounds(glyf_tbl)
                    max_points = max(max_points, len(gl.coordinates))
                    max_contours = max(max_contours, gl.numberOfContours)
                    hmtx[gn] = (aw_by_gn.get(gn, upem), int(gl.xMin))
                    vmtx[gn] = (ah_by_gn.get(gn, upem), int(ascender - gl.yMax))
                    bbox_x0 = min(bbox_x0, int(gl.xMin))
                    bbox_y0 = min(bbox_y0, int(gl.yMin))
                    bbox_x1 = max(bbox_x1, int(gl.xMax))
                    bbox_y1 = max(bbox_y1, int(gl.yMax))
                flat_count += 1

    fb = FontBuilder(upem, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    if len(glyph_order) <= 65535:
        fb.setupCharacterMap(cmap12)
        if not any(t.format == 12 for t in fb.font["cmap"].tables):
            sub12 = CmapSubtable.newSubtable(12)
            sub12.platformID = 3
            sub12.platEncID = 10
            sub12.language = 0
            sub12.cmap = dict(cmap12)
            fb.font["cmap"].tables.append(sub12)
    else:
        # Beyond 64K glyphs: emit Format 12 directly (avoid 16-bit Format 4 overflow).
        cmap_tbl = newTable("cmap")
        cmap_tbl.tableVersion = 0
        cmap_tbl.tables = []
        for pid, peid in ((0, 4), (3, 10)):
            sub12 = CmapSubtable.newSubtable(12)
            sub12.platformID = pid
            sub12.platEncID = peid
            sub12.language = 0
            sub12.cmap = dict(cmap12)
            cmap_tbl.tables.append(sub12)
        fb.font["cmap"] = cmap_tbl
    if uvs_dict:
        sub14 = CmapSubtable.newSubtable(14)
        sub14.platformID = 0
        sub14.platEncID = 5
        sub14.language = 0
        sub14.cmap = {}
        sub14.uvsDict = {vs: sorted(pairs, key=lambda item: item[0]) for vs, pairs in sorted(uvs_dict.items())}
        fb.font["cmap"].tables.append(sub14)

    # Bypass setupGlyf() so cubic off-curve flags (0x80) are preserved verbatim.
    glyf_tbl.glyphOrder = glyph_order
    fb.font["glyf"] = glyf_tbl
    fb.font["loca"] = table__l_o_c_a()
    fb.font["maxp"] = newTable("maxp")
    fb.font["maxp"].tableVersion = 0x00010000
    fb.font["maxp"].numGlyphs = len(glyph_order)
    fb.font["maxp"].maxPoints = max(max_points, 4)
    fb.font["maxp"].maxContours = max(max_contours, 1)
    fb.font["maxp"].maxCompositePoints = 0
    fb.font["maxp"].maxCompositeContours = 0
    fb.font["maxp"].maxZones = 2
    fb.font["maxp"].maxTwilightPoints = 0
    fb.font["maxp"].maxStorage = 0
    fb.font["maxp"].maxFunctionDefs = 0
    fb.font["maxp"].maxInstructionDefs = 0
    fb.font["maxp"].maxStackElements = 0
    fb.font["maxp"].maxSizeOfInstructions = 0
    fb.font["maxp"].maxComponentElements = 0
    fb.font["maxp"].maxComponentDepth = 0

    fb.setupHorizontalMetrics(hmtx)
    fb.setupHorizontalHeader(ascent=ascender, descent=descent, lineGap=0)
    fb.setupVerticalMetrics(vmtx)
    fb.setupVerticalHeader(ascent=upem // 2, descent=-(upem // 2), lineGap=0)
    ps_base = fam_en.replace(" ", "")
    fb.setupNameTable(
        {
            "familyName": fam_en,
            "styleName": "Regular",
            "uniqueFontIdentifier": f"moji:{ps_base}",
            "fullName": f"{fam_en} Regular",
            "version": version_str,
            "psName": f"{ps_base}-Regular",
            "licenseDescription": "Licensed under the SIL Open Font License, Version 1.1 (OFL-1.1).",
        }
    )
    fb.font["name"].setName(fam_ja, 1, 3, 1, 0x411)
    fb.font["name"].setName(f"{fam_ja} Regular", 4, 3, 1, 0x411)
    fb.font["name"].setName(fam_en, 16, 3, 1, 0x409)
    fb.font["name"].setName(fam_ja, 16, 3, 1, 0x411)
    fb.setupOS2(
        version=4,
        sTypoAscender=ascender,
        sTypoDescender=descent,
        usWinAscent=ascender,
        usWinDescent=-descent,
        achVendID="BNSN",
        fsType=0,
        fsSelection=0x00C0,
        panose={
            "bFamilyType": 2,
            "bSerifStyle": 11 if str(manifest.get("style", "")).lower() == "gothic" else 2,
            "bWeight": 5,
            "bProportion": 0,
            "bContrast": 0,
            "bStrokeVariation": 0,
            "bArmStyle": 0,
            "bLetterForm": 0,
            "bMidline": 0,
            "bXHeight": 0,
        },
    )
    fb.setupPost(keepGlyphNames=False)
    fb.font["post"].formatType = 3.0
    fb.font["hhea"].numberOfHMetrics = len(glyph_order)
    fb.font["vhea"].numberOfVMetrics = len(glyph_order)

    gid_of = {g: i for i, g in enumerate(glyph_order)}
    gsub_spec = manifest.get("gsub")
    gsub_count = 0
    if gsub_spec:
        gsub_tbl = _build_native_gsub(gsub_spec, gid_of)
        if gsub_tbl is not None:
            fb.font["GSUB"] = gsub_tbl
            gsub_count = len(gsub_tbl.table.FeatureList.FeatureRecord)

    gpos_file = manifest.get("gpos_file")
    gpos_count = 0
    max_ctx = 1 if gsub_count > 0 else 0
    if gpos_file:
        gpos_path = export_dir / gpos_file
        if gpos_path.exists():
            gpos_data = json.loads(gpos_path.read_text(encoding="utf-8"))
            gpos_tbl = _build_native_gpos(gpos_data, gid_of)
            if gpos_tbl is not None:
                fb.font["GPOS"] = gpos_tbl
                gpos_count = len(gpos_tbl.table.FeatureList.FeatureRecord)
                has_pair = any(lk.LookupType == 2 for lk in gpos_tbl.table.LookupList.Lookup)
                max_ctx = max(max_ctx, 2 if has_pair else 1)
    fb.font["OS/2"].usMaxContext = max_ctx

    # Set head bounds before promoting to OFF5 to avoid O(N^2) VARC bbox scan.
    fb.font["head"].xMin = bbox_x0
    fb.font["head"].yMin = bbox_y0
    fb.font["head"].xMax = bbox_x1
    fb.font["head"].yMax = bbox_y1

    axes = [("wght", 300.0, 400.0, 700.0, "Weight")]
    instances = [
        {"location": {"wght": 300.0}, "stylename": "Light"},
        {"location": {"wght": 400.0}, "stylename": "Regular"},
        {"location": {"wght": 500.0}, "stylename": "Medium"},
        {"location": {"wght": 700.0}, "stylename": "Bold"},
    ]
    fb.setupFvar(axes, instances)
    avar = newTable("avar")
    avar.segments = {"wght": {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}}
    fb.font["avar"] = avar
    if is_hybrid:
        name_table = fb.font["name"]
        for tag, lo, default, hi, label in (
            ("CWDT", -1.0, 0.0, 1.0, "Component Width"),
            ("CHGT", -1.0, 0.0, 1.0, "Component Height"),
            ("DENS", 0.0, 0.0, 1.0, "Optical Density"),
        ):
            ax = Axis()
            ax.axisTag = tag
            ax.minValue = lo
            ax.defaultValue = default
            ax.maxValue = hi
            ax.flags = HIDDEN_AXIS_FLAG
            ax.axisNameID = name_table.addName(label)
            fb.font["fvar"].axes.append(ax)
            fb.font["avar"].segments[tag] = {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}
        for inst in fb.font["fvar"].instances:
            inst.coordinates["CWDT"] = 0.0
            inst.coordinates["CHGT"] = 0.0
            inst.coordinates["DENS"] = 0.0

    # Minimal STAT table
    from fontTools.otlLib.builder import buildStatTable

    stat_axes = [
        dict(
            tag="wght",
            name="Weight",
            values=[
                dict(value=300, name="Light"),
                dict(value=400, name="Regular", flags=0x2),
                dict(value=500, name="Medium"),
                dict(value=700, name="Bold"),
            ],
        )
    ]
    buildStatTable(fb.font, stat_axes)

    gvar = newTable("gvar")
    gvar.version = 1
    gvar.reserved = 0
    gvar.variations = gvar_vars
    fb.font["gvar"] = gvar

    if is_hybrid and varc_entries:
        fb.font["VARC"] = _make_varc_table(varc_entries)

    # Promote to ISO/IEC 14496-22:2026 (OFF 5th Edition) uppercase tables.
    upper_tables(fb.font)
    fb.font.recalcBBoxes = False

    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[4/4] Saving native OFF5 {out} ({len(glyph_order):,} glyphs)...", flush=True)
    fb.font.save(out)

    sizes = _table_sizes(out)
    total_bytes = out.stat().st_size
    report = {
        "mode_pipeline": "native",
        "out": str(out),
        "mode": export_stats["mode"],
        "iup_tol": iup_tol,
        "bytes": total_bytes,
        "total_glyphs": len(glyph_order),
        "parts_added": parts_added,
        "residuals_added": residuals_added,
        "flat_glyphs": flat_count,
        "varc_glyphs": varc_count,
        "cmap12_count": len(cmap12),
        "uvs_count": sum(len(v) for v in uvs_dict.values()),
        "gsub_features": gsub_count,
        "gpos_features": gpos_count,
        "export_stats": export_stats,
        "tables": sizes,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }
    if report_json:
        report_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"DONE {out.name}: {total_bytes:,} B ({total_bytes/1e6:.2f} MB) | "
        f"GLYF={sizes.get('GLYF',0):,} GVAR={sizes.get('GVAR',0):,} VARC={sizes.get('VARC',0):,} | "
        f"{time.monotonic() - t0:.1f}s"
    )
    return report


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--template", type=Path, help="Existing OFF5 TTF template (retrofit mode)")
    src.add_argument("--native", action="store_true", help="Build standalone OFF5 VF from manifest.json")
    p.add_argument("--export-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--report-json", type=Path, default=None)
    p.add_argument("--iup-tol", type=float, default=6.0)
    p.add_argument("--two-weight", action="store_true", help="Omit wght=500 tuple to match 2-tuple [300, 700]")
    p.add_argument("--family-en", type=str, default=None)
    p.add_argument("--family-ja", type=str, default=None)
    p.add_argument("--version-str", type=str, default="Version 0.14.0")
    args = p.parse_args()

    iup_tol = args.iup_tol if args.iup_tol >= 0 else None
    if args.native:
        assemble_native(
            args.export_dir,
            args.out,
            iup_tol=iup_tol,
            two_weight=args.two_weight,
            family_en=args.family_en,
            family_ja=args.family_ja,
            version_str=args.version_str,
            report_json=args.report_json,
        )
    else:
        assemble_retrofit(
            args.template,
            args.export_dir,
            args.out,
            iup_tol=iup_tol,
            two_weight=args.two_weight,
            report_json=args.report_json,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
