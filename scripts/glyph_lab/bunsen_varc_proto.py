#!/usr/bin/env python3
"""Build OFF 5th Edition VARC prototype variable fonts from varc_kage_export JSON.

Outputs into --out-dir:
  - ds1-flat-vf.ttf             (Dataset 1: 856 real gj-catalog glyphs, flat glyf+gvar)
  - ds1-varc-vf.ttf             (Dataset 1: VARC + hidden CWDT/CHGT axes + wght)
  - ds2-flat-vf.ttf             (Dataset 2: 400 pure-99 proxy Kanji, flat glyf+gvar)
  - ds2-varc-hidden-vf.ttf      (Dataset 2: VARC + hidden CWDT/CHGT axes + wght)
  - ds2-varc-affine-vf.ttf      (Dataset 2: control — VARC affine scaleX/scaleY, no hidden axes)
  - ds2-varc-hidden-off5-vf.ttf (Dataset 2: VARC + OFF5 uppercase GLYF/GVAR/MAXP tables)
"""

from __future__ import annotations

import argparse
import array
import json
import struct
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.transform import DecomposedTransform
from fontTools.ttLib import newTable
from fontTools.ttLib.beyond64k import upper_tables
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.varLib.iup import iup_delta_optimize

HIDDEN_AXIS_FLAG = 0x0001
AXIS_INDICES_CWCH = [(1,), (2,), (1, 2)]  # CWDT=1, CHGT=2
AXIS_INDICES_DENS = [(1,), (2,), (3,), (1, 2), (1, 3), (2, 3), (1, 2, 3)]  # CWDT=1, CHGT=2, DENS=3


def _contours_to_simple_glyph(contours: list[dict]) -> Glyph:
    if not contours:
        return Glyph()
    coords: list[tuple[int, int]] = []
    flags: list[int] = []
    end_pts: list[int] = []
    for c in contours:
        pts = c["points"]
        fl = c["flags"]
        if len(pts) < 3:
            continue
        for p, f in zip(pts, fl, strict=True):
            coords.append((int(p[0]), int(p[1])))
            flags.append(int(f))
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


def _flatten_points(contours: list[dict]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for c in contours:
        pts = c["points"]
        if len(pts) < 3:
            continue
        for p in pts:
            out.append((int(p[0]), int(p[1])))
    return out


def _maybe_iup(
    tv: TupleVariation | None,
    gl: Glyph,
    iup_tol: float | None,
) -> TupleVariation | None:
    if tv is None or iup_tol is None or gl.numberOfContours <= 0:
        return tv
    coords = list(gl.coordinates) + [(0, 0), (0, 0), (0, 0), (0, 0)]
    opt = iup_delta_optimize(tv.coordinates, coords, gl.endPtsOfContours, tolerance=iup_tol)
    if not any(d is not None for d in opt):
        return None
    return TupleVariation(tv.axes, opt)


def _make_tv(
    axes: dict[str, tuple[float, float, float]],
    base_pts: list[tuple[int, int]],
    target_pts: list[tuple[int, int]],
) -> TupleVariation | None:
    if len(base_pts) != len(target_pts):
        raise ValueError(f"Point count mismatch in TupleVariation: {len(base_pts)} vs {len(target_pts)}")
    deltas: list[tuple[int, int]] = [
        (t[0] - b[0], t[1] - b[1]) for b, t in zip(base_pts, target_pts, strict=True)
    ]
    if not any(dx or dy for dx, dy in deltas):
        return None
    # Append 4 zero phantom-point deltas
    deltas.extend([(0, 0), (0, 0), (0, 0), (0, 0)])
    return TupleVariation(axes, deltas)


def _make_tv_bilinear(
    axes: dict[str, tuple[float, float, float]],
    m0: list[tuple[int, int]],
    m_a: list[tuple[int, int]],
    m_b: list[tuple[int, int]],
    m_ab: list[tuple[int, int]],
) -> TupleVariation | None:
    if not (len(m0) == len(m_a) == len(m_b) == len(m_ab)):
        raise ValueError("Point count mismatch in bilinear TupleVariation")
    deltas: list[tuple[int, int]] = [
        (ab[0] - a[0] - b[0] + z[0], ab[1] - a[1] - b[1] + z[1])
        for z, a, b, ab in zip(m0, m_a, m_b, m_ab, strict=True)
    ]
    if not any(dx or dy for dx, dy in deltas):
        return None
    deltas.extend([(0, 0), (0, 0), (0, 0), (0, 0)])
    return TupleVariation(axes, deltas)


def _table_sizes(font_path: Path) -> dict[str, int]:
    sizes: dict[str, int] = {}
    with font_path.open("rb") as f:
        _sfnt, num_tables, _sr, _es, _rs = struct.unpack(">4sHHHH", f.read(12))
        for _ in range(num_tables):
            tag, _csum, _off, length = struct.unpack(">4sIII", f.read(16))
            sizes[tag.decode("latin1")] = length
    return sizes


def _make_base_builder(
    glyph_order: list[str],
    cmap: dict[int, str],
    family_name: str,
    upem: int,
    ascender: int,
    descender: int,
    glyf_dict: dict[str, Glyph],
    with_hidden_axes: bool,
    with_dens_axis: bool = False,
    allow_cubic: bool = False,
) -> FontBuilder:
    fb = FontBuilder(upem, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    if allow_cubic:
        fb.font["glyf"] = newTable("glyf")
        fb.font["glyf"].glyphOrder = list(glyph_order)
        fb.font["glyf"].glyphs = dict(glyf_dict)
        fb.font["loca"] = newTable("loca")
    else:
        fb.setupGlyf(glyf_dict)
    glyf_table = fb.font["glyf"]
    metrics: dict[str, tuple[int, int]] = {}
    vmetrics: dict[str, tuple[int, int]] = {}
    for gn in glyph_order:
        gl = glyf_table[gn]
        aw = upem // 2 if gn == ".notdef" else upem
        if gl.numberOfContours > 0:
            gl.recalcBounds(glyf_table)
            lsb = int(gl.xMin)
            tsb = int(ascender - gl.yMax)
        else:
            lsb = 0
            tsb = 0
        metrics[gn] = (aw, lsb)
        vmetrics[gn] = (upem, tsb)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=ascender, descent=descender, lineGap=0)
    fb.setupVerticalMetrics(vmetrics)
    fb.setupVerticalHeader(ascent=upem // 2, descent=-upem // 2, lineGap=0)
    fb.setupNameTable(
        {
            "familyName": family_name,
            "styleName": "Regular",
            "uniqueFontIdentifier": f"VARC-PROTO:{family_name}",
            "fullName": f"{family_name} Regular",
            "version": "Version 0.1.0",
            "psName": family_name.replace(" ", "") + "-Regular",
        }
    )
    fb.setupOS2(sTypoAscender=ascender, sTypoDescender=descender, usWinAscent=ascender, usWinDescent=-descender)
    fb.setupPost(keepGlyphNames=False)
    fb.font["post"].formatType = 3.0

    # Setup fvar (+ STAT for wght)
    if with_hidden_axes:
        axes = [
            ("wght", 300.0, 400.0, 700.0, "Weight"),
            ("CWDT", -1.0, 0.0, 1.0, "Component Width"),
            ("CHGT", -1.0, 0.0, 1.0, "Component Height"),
        ]
        base_loc = {"wght": 400.0, "CWDT": 0.0, "CHGT": 0.0}
        if with_dens_axis:
            axes.append(("DENS", 0.0, 0.0, 1.0, "Optical Density"))
            base_loc["DENS"] = 0.0
        instances = [
            {"location": {**base_loc, "wght": 300.0}, "stylename": "Light"},
            {"location": {**base_loc, "wght": 400.0}, "stylename": "Regular"},
            {"location": {**base_loc, "wght": 500.0}, "stylename": "Medium"},
            {"location": {**base_loc, "wght": 700.0}, "stylename": "Bold"},
        ]
    else:
        axes = [("wght", 300.0, 400.0, 700.0, "Weight")]
        instances = [
            {"location": {"wght": 300.0}, "stylename": "Light"},
            {"location": {"wght": 400.0}, "stylename": "Regular"},
            {"location": {"wght": 500.0}, "stylename": "Medium"},
            {"location": {"wght": 700.0}, "stylename": "Bold"},
        ]
    fb.setupFvar(axes, instances)
    if with_hidden_axes:
        for ax in fb.font["fvar"].axes:
            if ax.axisTag in ("CWDT", "CHGT", "DENS"):
                ax.flags |= HIDDEN_AXIS_FLAG
    return fb


def _notdef_glyph(upem: int, ascender: int, descender: int) -> Glyph:
    box = [
        {"points": [[100, descender + 100], [100, ascender - 100], [upem // 2 - 100, ascender - 100], [upem // 2 - 100, descender + 100]], "flags": [1, 1, 1, 1]},
        {"points": [[160, descender + 160], [upem // 2 - 160, descender + 160], [upem // 2 - 160, ascender - 160], [160, ascender - 160]], "flags": [1, 1, 1, 1]},
    ]
    return _contours_to_simple_glyph(box)


def _setup_gvar(font, variations: dict[str, list[TupleVariation]]) -> None:
    gvar = newTable("gvar")
    gvar.version = 1
    gvar.reserved = 0
    gvar.variations = variations
    font["gvar"] = gvar


def _make_var_component(
    glyph_name: str,
    tx: int,
    ty: int,
    *,
    axis_values: tuple[float, ...] | None = None,
    axis_indices_idx: int | None = None,
    scale_x: float | None = None,
    scale_y: float | None = None,
    tcenter_y: float | None = None,
) -> otTables.VarComponent:
    vc = otTables.VarComponent()
    flags = 0
    vc.glyphName = glyph_name
    vc.transform = DecomposedTransform()
    if tx != 0:
        flags |= otTables.VarComponentFlags.HAVE_TRANSLATE_X
        vc.transform.translateX = float(tx)
    if ty != 0:
        flags |= otTables.VarComponentFlags.HAVE_TRANSLATE_Y
        vc.transform.translateY = float(ty)
    if scale_x is not None and abs(scale_x - 1.0) > 1e-4:
        flags |= otTables.VarComponentFlags.HAVE_SCALE_X
        vc.transform.scaleX = float(scale_x)
    if scale_y is not None and abs(scale_y - 1.0) > 1e-4:
        flags |= otTables.VarComponentFlags.HAVE_SCALE_Y
        vc.transform.scaleY = float(scale_y)
    elif scale_x is not None and abs(scale_x - 1.0) > 1e-4:
        # Without HAVE_SCALE_Y, scaleY defaults to scaleX; explicitly set 1.0 when scaleY==1
        flags |= otTables.VarComponentFlags.HAVE_SCALE_Y
        vc.transform.scaleY = 1.0
    if tcenter_y is not None and abs(tcenter_y) > 1e-4:
        flags |= otTables.VarComponentFlags.HAVE_TCENTER_Y
        vc.transform.tCenterY = float(tcenter_y)
    if axis_values is not None and axis_indices_idx is not None:
        flags |= otTables.VarComponentFlags.HAVE_AXES
        vc.axisIndicesIndex = axis_indices_idx
        vc.axisValues = axis_values
    vc.flags = flags
    return vc


def _attach_varc(
    font,
    varc_entries: list[tuple[str, list[otTables.VarComponent]]],
    glyph_order: list[str],
    axis_indices: list[tuple[int, ...]] | None,
) -> None:
    gid_of = {g: i for i, g in enumerate(glyph_order)}
    varc_entries_sorted = sorted(varc_entries, key=lambda kv: gid_of[kv[0]])

    tbl = otTables.VARC()
    tbl.Version = 0x00010000
    cov = otTables.Coverage()
    cov.glyphs = [gn for gn, _ in varc_entries_sorted]
    tbl.Coverage = cov
    tbl.MultiVarStore = None
    tbl.ConditionList = None
    if axis_indices is not None:
        ail = otTables.AxisIndicesList()
        ail.Item = [list(t) for t in axis_indices]
        tbl.AxisIndicesList = ail
    else:
        tbl.AxisIndicesList = None

    vcgs = otTables.VarCompositeGlyphs()
    vcgs.VarCompositeGlyph = [otTables.VarCompositeGlyph(comps) for _, comps in varc_entries_sorted]
    tbl.VarCompositeGlyphs = vcgs

    varc_table = newTable("VARC")
    varc_table.table = tbl
    font["VARC"] = varc_table


def build_flat_font(
    bundle: dict,
    dataset_key: str,
    family: str,
    out_path: Path,
    *,
    to_off5: bool = False,
    use_cubic: bool = False,
    iup_tol: float | None = None,
) -> dict:
    upem, asc, desc = bundle["upem"], bundle["ascender"], bundle["descender"]
    items = bundle[dataset_key]
    glyph_order = [".notdef"]
    cmap: dict[int, str] = {}
    glyf_dict: dict[str, Glyph] = {".notdef": _notdef_glyph(upem, asc, desc)}
    variations: dict[str, list[TupleVariation]] = {".notdef": []}

    for idx, it in enumerate(items):
        gn = f"g_{idx:04d}"
        glyph_order.append(gn)
        if it["codepoint"] not in cmap:
            cmap[it["codepoint"]] = gn
        flat_src = it["cubic_flat"] if use_cubic else it["flat"]
        m0, m1, m2 = flat_src[0], flat_src[1], flat_src[2]  # [w400, w300, w700]
        gl = _contours_to_simple_glyph(m0)
        glyf_dict[gn] = gl
        bpts = _flatten_points(m0)
        tvs = []
        if bpts:
            for axes, m in (({"wght": (-1.0, -1.0, 0.0)}, m1), ({"wght": (0.0, 1.0, 1.0)}, m2)):
                tv = _maybe_iup(_make_tv(axes, bpts, _flatten_points(m)), gl, iup_tol)
                if tv is not None:
                    tvs.append(tv)
        variations[gn] = tvs

    fb = _make_base_builder(
        glyph_order,
        cmap,
        family,
        upem,
        asc,
        desc,
        glyf_dict,
        with_hidden_axes=False,
        allow_cubic=use_cubic,
    )
    _setup_gvar(fb.font, variations)
    if to_off5:
        upper_tables(fb.font)
    fb.font.save(out_path)
    sizes = _table_sizes(out_path)
    return {
        "file": out_path.name,
        "bytes": out_path.stat().st_size,
        "num_glyphs": len(glyph_order),
        "varc_glyphs": 0,
        "glyf": sizes.get("glyf", 0) + sizes.get("GLYF", 0),
        "gvar": sizes.get("gvar", 0) + sizes.get("GVAR", 0),
        "VARC": sizes.get("VARC", 0),
        "tables": sizes,
    }


def build_varc_font(
    bundle: dict,
    dataset_key: str,
    family: str,
    out_path: Path,
    *,
    mode: str,  # "hidden" | "hidden_dens" | "hidden_dens_int" | "hidden_dens_corners" | "affine"
    to_off5: bool = False,
    use_cubic: bool = False,
    iup_tol: float | None = None,
) -> dict:
    upem, asc, desc = bundle["upem"], bundle["ascender"], bundle["descender"]
    items = bundle[dataset_key]
    parts_by_gn = {p["glyph_name"]: p for p in bundle["parts"]}
    used_part_gns = sorted({r["part_glyph"] for it in items for r in it["refs"]})

    glyph_order = [".notdef"]
    cmap: dict[int, str] = {}
    glyf_dict: dict[str, Glyph] = {".notdef": _notdef_glyph(upem, asc, desc)}
    variations: dict[str, list[TupleVariation]] = {".notdef": []}

    with_hidden = mode in ("hidden", "hidden_dens", "hidden_dens_int", "hidden_dens_corners")
    with_dens = mode in ("hidden_dens", "hidden_dens_int", "hidden_dens_corners")
    with_dens_int = mode in ("hidden_dens_int", "hidden_dens_corners")
    with_corners = mode == "hidden_dens_corners"
    axis_indices = AXIS_INDICES_DENS if with_dens else (AXIS_INDICES_CWCH if with_hidden else None)
    axis_index_map = {t: i for i, t in enumerate(axis_indices)} if axis_indices else {}

    for pgn in used_part_gns:
        pe = parts_by_gn[pgn]
        glyph_order.append(pgn)
        ms = pe["cubic_masters"] if use_cubic else pe["masters"]
        # [0:def, 1:w300, 2:w700, 3:cw-, 4:cw+, 5:ch-, 6:ch+, 7:d1, 8:w700*d1, 9:w300*d1, 10:cw-*ch-, 11:cw+*ch-, 12:cw-*ch+, 13:cw+*ch+]
        gl = _contours_to_simple_glyph(ms[0])
        glyf_dict[pgn] = gl
        bpts = _flatten_points(ms[0])
        tvs: list[TupleVariation] = []
        if bpts:
            axis_specs = [
                ({"wght": (-1.0, -1.0, 0.0)}, ms[1]),
                ({"wght": (0.0, 1.0, 1.0)}, ms[2]),
            ]
            if with_hidden:
                axis_specs.extend(
                    [
                        ({"CWDT": (-1.0, -1.0, 0.0)}, ms[3]),
                        ({"CWDT": (0.0, 1.0, 1.0)}, ms[4]),
                        ({"CHGT": (-1.0, -1.0, 0.0)}, ms[5]),
                        ({"CHGT": (0.0, 1.0, 1.0)}, ms[6]),
                    ]
                )
            if with_dens and len(ms) >= 8:
                axis_specs.append(({"DENS": (0.0, 1.0, 1.0)}, ms[7]))
            for axes, m in axis_specs:
                tv = _maybe_iup(_make_tv(axes, bpts, _flatten_points(m)), gl, iup_tol)
                if tv is not None:
                    tvs.append(tv)
            if with_dens_int and len(ms) >= 9:
                tv_int = _maybe_iup(
                    _make_tv_bilinear(
                        {"wght": (0.0, 1.0, 1.0), "DENS": (0.0, 1.0, 1.0)},
                        bpts,
                        _flatten_points(ms[2]),
                        _flatten_points(ms[7]),
                        _flatten_points(ms[8]),
                    ),
                    gl,
                    iup_tol,
                )
                if tv_int is not None:
                    tvs.append(tv_int)
            if with_corners and len(ms) >= 14:
                tv_l_d = _maybe_iup(
                    _make_tv_bilinear(
                        {"wght": (-1.0, -1.0, 0.0), "DENS": (0.0, 1.0, 1.0)},
                        bpts,
                        _flatten_points(ms[1]),
                        _flatten_points(ms[7]),
                        _flatten_points(ms[9]),
                    ),
                    gl,
                    iup_tol,
                )
                if tv_l_d is not None:
                    tvs.append(tv_l_d)
                for c_axes, i_cw, i_ch, i_ab in (
                    ({"CWDT": (-1.0, -1.0, 0.0), "CHGT": (-1.0, -1.0, 0.0)}, 3, 5, 10),
                    ({"CWDT": (0.0, 1.0, 1.0), "CHGT": (-1.0, -1.0, 0.0)}, 4, 5, 11),
                    ({"CWDT": (-1.0, -1.0, 0.0), "CHGT": (0.0, 1.0, 1.0)}, 3, 6, 12),
                    ({"CWDT": (0.0, 1.0, 1.0), "CHGT": (0.0, 1.0, 1.0)}, 4, 6, 13),
                ):
                    tv_c = _maybe_iup(
                        _make_tv_bilinear(
                            c_axes,
                            bpts,
                            _flatten_points(ms[i_cw]),
                            _flatten_points(ms[i_ch]),
                            _flatten_points(ms[i_ab]),
                        ),
                        gl,
                        iup_tol,
                    )
                    if tv_c is not None:
                        tvs.append(tv_c)
        variations[pgn] = tvs

    varc_entries: list[tuple[str, list[otTables.VarComponent]]] = []
    for idx, it in enumerate(items):
        gn = f"g_{idx:04d}"
        if it["codepoint"] not in cmap:
            cmap[it["codepoint"]] = gn

        refs = it["refs"]
        residual = it.get("cubic_residual") if use_cubic else it["residual"]

        if not refs:
            m0, m1, m2 = residual[0], residual[1], residual[2]
            glyph_order.append(gn)
            gl = _contours_to_simple_glyph(m0)
            glyf_dict[gn] = gl
            bpts = _flatten_points(m0)
            tvs = []
            if bpts:
                for axes, m in (({"wght": (-1.0, -1.0, 0.0)}, m1), ({"wght": (0.0, 1.0, 1.0)}, m2)):
                    tv = _maybe_iup(_make_tv(axes, bpts, _flatten_points(m)), gl, iup_tol)
                    if tv is not None:
                        tvs.append(tv)
            variations[gn] = tvs
            continue

        comps: list[otTables.VarComponent] = []
        for r in refs:
            if with_hidden:
                cw = float(r["cw"])
                ch = float(r["ch"])
                dens = float(r.get("dens", 0.0)) if with_dens else 0.0
                ax_vals: list[float] = []
                ax_idxs: list[int] = []
                if abs(cw) > 1e-4:
                    ax_idxs.append(1)
                    ax_vals.append(max(-1.0, min(1.0, cw)))
                if abs(ch) > 1e-4:
                    ax_idxs.append(2)
                    ax_vals.append(max(-1.0, min(1.0, ch)))
                if with_dens and abs(dens) > 1e-4:
                    ax_idxs.append(3)
                    ax_vals.append(max(0.0, min(1.0, dens)))
                if ax_idxs:
                    ail_idx = axis_index_map[tuple(ax_idxs)]
                    comps.append(
                        _make_var_component(
                            r["part_glyph"],
                            int(r["tx"]),
                            int(r["ty"]),
                            axis_values=tuple(ax_vals),
                            axis_indices_idx=ail_idx,
                        )
                    )
                else:
                    comps.append(
                        _make_var_component(r["part_glyph"], int(r["tx"]), int(r["ty"]))
                    )
            else:
                comps.append(
                    _make_var_component(
                        r["part_glyph"],
                        int(r["tx"]),
                        int(r["ty"]),
                        scale_x=float(r["scale_x"]),
                        scale_y=float(r["scale_y"]),
                        tcenter_y=float(asc),
                    )
                )

        if residual is not None:
            rgn = f"res_{idx:04d}"
            glyph_order.append(rgn)
            m0, m1, m2 = residual[0], residual[1], residual[2]
            gl = _contours_to_simple_glyph(m0)
            glyf_dict[rgn] = gl
            bpts = _flatten_points(m0)
            tvs = []
            if bpts:
                for axes, m in (({"wght": (-1.0, -1.0, 0.0)}, m1), ({"wght": (0.0, 1.0, 1.0)}, m2)):
                    tv = _maybe_iup(_make_tv(axes, bpts, _flatten_points(m)), gl, iup_tol)
                    if tv is not None:
                        tvs.append(tv)
            variations[rgn] = tvs
            comps.append(_make_var_component(rgn, 0, 0))

        glyph_order.append(gn)
        glyf_dict[gn] = Glyph()
        variations[gn] = []
        varc_entries.append((gn, comps))

    fb = _make_base_builder(
        glyph_order,
        cmap,
        family,
        upem,
        asc,
        desc,
        glyf_dict,
        with_hidden_axes=with_hidden,
        with_dens_axis=with_dens,
        allow_cubic=use_cubic,
    )
    _setup_gvar(fb.font, variations)
    _attach_varc(fb.font, varc_entries, glyph_order, axis_indices=axis_indices)
    if to_off5:
        upper_tables(fb.font)
    fb.font.save(out_path)
    sizes = _table_sizes(out_path)
    return {
        "file": out_path.name,
        "bytes": out_path.stat().st_size,
        "num_glyphs": len(glyph_order),
        "shared_parts": len(used_part_gns),
        "varc_glyphs": len(varc_entries),
        "glyf": sizes.get("glyf", 0) + sizes.get("GLYF", 0),
        "gvar": sizes.get("gvar", 0) + sizes.get("GVAR", 0),
        "VARC": sizes.get("VARC", 0),
        "tables": sizes,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("/tmp/moji-off5-exp/varc/kage_export.json"))
    p.add_argument("--out-dir", type=Path, default=Path("/tmp/moji-off5-exp/varc"))
    p.add_argument("--suite", choices=("ds12", "ds3", "ds3_b2"), default="ds12")
    args = p.parse_args()

    bundle = json.loads(args.input.read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)

    if args.suite == "ds12":
        reports = [
            build_flat_font(bundle, "dataset1", "BunsenVARC DS1 Flat", args.out_dir / "ds1-flat-vf.ttf"),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS1 CWCH", args.out_dir / "ds1-varc-cwch-vf.ttf", mode="hidden"),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS1 DENS", args.out_dir / "ds1-varc-dens-vf.ttf", mode="hidden_dens"),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS1 DENSint", args.out_dir / "ds1-varc-dens-int-vf.ttf", mode="hidden_dens_int"),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS1 Corners", args.out_dir / "ds1-varc-dens-corners-vf.ttf", mode="hidden_dens_corners"),
            build_flat_font(bundle, "dataset2", "BunsenVARC DS2 Flat", args.out_dir / "ds2-flat-vf.ttf"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 Affine", args.out_dir / "ds2-varc-affine-vf.ttf", mode="affine"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 CWCH", args.out_dir / "ds2-varc-cwch-vf.ttf", mode="hidden"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 DENS", args.out_dir / "ds2-varc-dens-vf.ttf", mode="hidden_dens"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 DENSint", args.out_dir / "ds2-varc-dens-int-vf.ttf", mode="hidden_dens_int"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 Corners", args.out_dir / "ds2-varc-dens-corners-vf.ttf", mode="hidden_dens_corners"),
            build_varc_font(bundle, "dataset2", "BunsenVARC DS2 OFF5", args.out_dir / "ds2-varc-dens-off5-vf.ttf", mode="hidden_dens_corners", to_off5=True),
        ]
    elif args.suite == "ds3_b2":
        reports = [
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatQ", args.out_dir / "ds3-flat-quad-off5.ttf", to_off5=True, use_cubic=False),
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatQIUP05", args.out_dir / "ds3-flat-quad-iup05-off5.ttf", to_off5=True, use_cubic=False, iup_tol=0.5),
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatCSimp", args.out_dir / "ds3-flat-cubic-simp-off5.ttf", to_off5=True, use_cubic=True),
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatCSimpIUP05", args.out_dir / "ds3-flat-cubic-simp-iup05-off5.ttf", to_off5=True, use_cubic=True, iup_tol=0.5),
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatCSimpIUP10", args.out_dir / "ds3-flat-cubic-simp-iup10-off5.ttf", to_off5=True, use_cubic=True, iup_tol=1.0),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 DENSCSimpIUP05", args.out_dir / "ds3-varc-dens-cubic-simp-iup05-off5.ttf", mode="hidden_dens_int", to_off5=True, use_cubic=True, iup_tol=0.5),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 CornersCSimpIUP05", args.out_dir / "ds3-varc-corners-cubic-simp-iup05-off5.ttf", mode="hidden_dens_corners", to_off5=True, use_cubic=True, iup_tol=0.5),
        ]
    else:
        reports = [
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatQ", args.out_dir / "ds3-flat-quad-off5-vf.ttf", to_off5=True, use_cubic=False),
            build_flat_font(bundle, "dataset1", "BunsenVARC DS3 FlatC", args.out_dir / "ds3-flat-cubic-off5-vf.ttf", to_off5=True, use_cubic=True),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 CWCHQ", args.out_dir / "ds3-varc-cwch-quad-off5-vf.ttf", mode="hidden", to_off5=True, use_cubic=False),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 DENSQ", args.out_dir / "ds3-varc-dens-quad-off5-vf.ttf", mode="hidden_dens", to_off5=True, use_cubic=False),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 DENSintQ", args.out_dir / "ds3-varc-dens-int-quad-off5-vf.ttf", mode="hidden_dens_int", to_off5=True, use_cubic=False),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 CornersQ", args.out_dir / "ds3-varc-dens-corners-quad-off5-vf.ttf", mode="hidden_dens_corners", to_off5=True, use_cubic=False),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 DENSC", args.out_dir / "ds3-varc-dens-cubic-off5-vf.ttf", mode="hidden_dens_int", to_off5=True, use_cubic=True),
            build_varc_font(bundle, "dataset1", "BunsenVARC DS3 CornersC", args.out_dir / "ds3-varc-dens-corners-cubic-off5-vf.ttf", mode="hidden_dens_corners", to_off5=True, use_cubic=True),
        ]

    summary = {"stats": bundle["stats"], "fonts": reports}
    (args.out_dir / "sizes.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{'Font':30s} {'Total':>10s} {'glyf/GLYF':>10s} {'gvar/GVAR':>10s} {'VARC':>8s} {'Glyphs':>7s} {'VARC_g':>7s}")
    for r in reports:
        print(
            f"{r['file']:30s} {r['bytes']:>10,d} {r['glyf']:>10,d} {r['gvar']:>10,d} "
            f"{r['VARC']:>8,d} {r['num_glyphs']:>7,d} {r['varc_glyphs']:>7,d}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
