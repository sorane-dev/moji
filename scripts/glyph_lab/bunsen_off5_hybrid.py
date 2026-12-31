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
) -> TupleVariation | None:
    deltas = [(t[0] - b[0], t[1] - b[1]) for b, t in zip(base, target)]
    if not any(dx or dy for dx, dy in deltas):
        return None
    deltas.extend([(0, 0), (0, 0), (0, 0), (0, 0)])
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


def main() -> int:
    t0 = time.monotonic()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--template", type=Path, required=True)
    p.add_argument("--export-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--report-json", type=Path, default=None)
    p.add_argument("--iup-tol", type=float, default=1.0)
    p.add_argument("--two-weight", action="store_true", help="Omit wght=500 tuple to match template 2-tuple [300, 700]")
    args = p.parse_args()

    iup_tol = args.iup_tol if args.iup_tol >= 0 else None
    export_stats = json.loads((args.export_dir / "stats.json").read_text(encoding="utf-8"))
    is_hybrid = export_stats["mode"] == "Hybrid"

    print(f"[1/4] Loading template {args.template}...", flush=True)
    font = TTFont(args.template, recalcBBoxes=False)
    glyph_order = list(font.getGlyphOrder())
    glyf_table = font["GLYF"]
    gvar_table = font["GVAR"]
    hmtx_table = font["HMTX"]
    vmtx_table = font["VMTX"]
    ascender = int(font["HHEA"].ascent)
    upem = int(font["head"].unitsPerEm)
    orig_count = len(glyph_order)

    # Ensure template glyphs & variations are loaded before mutation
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
        parts_path = args.export_dir / "parts.jsonl"
        print(f"[2/4] Loading VARC parts from {parts_path}...", flush=True)
        with parts_path.open(encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                gn = rec["gn"]
                ms = rec["m"]
                # [0:400, 1:300, 2:500, 3:700, 4:cw-, 5:cw+, 6:ch-, 7:ch+, 8:d1, 9:w700*d1,
                #  10:w300*d1, 11:cw-*ch-, 12:cw+*ch-, 13:cw-*ch+, 14:cw+*ch+]
                gl = _contours_to_glyph(ms[0])
                glyph_order.append(gn)
                glyf_table.glyphs[gn] = gl
                base = _flat_pts(ms[0])
                tvs: list[TupleVariation] = []
                if base:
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
                    if not args.two_weight:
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
                gvar_table.variations[gn] = tvs
                if gl.numberOfContours > 0:
                    gl.recalcBounds(glyf_table)
                    hmtx_table[gn] = (upem, int(gl.xMin))
                    vmtx_table[gn] = (upem, int(ascender - gl.yMax))
                else:
                    hmtx_table[gn] = (upem, 0)
                    vmtx_table[gn] = (upem, 0)
                parts_added += 1
        print(f"  added {parts_added:,} part glyphs ({time.monotonic() - t0:.1f}s)", flush=True)

        # Extend fvar & avar with hidden CWDT, CHGT, DENS axes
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

    glyphs_path = args.export_dir / "glyphs.jsonl"
    print(f"[3/4] Replacing glyphs from {glyphs_path}...", flush=True)
    replaced_flat = 0
    replaced_varc = 0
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
                varc_entries.append((gid, gn, comps))
                replaced_varc += 1
            else:
                ms = rec["m"]  # [400, 300, 500, 700]
                gl = _contours_to_glyph(ms[0])
                glyf_table.glyphs[gn] = gl
                base = _flat_pts(ms[0])
                tvs = []
                if base:
                    fw_specs = [
                        ({"wght": (-1.0, -1.0, 0.0)}, 1),
                        ({"wght": (0.0, 1.0, 1.0)}, 3),
                    ]
                    if not args.two_weight:
                        fw_specs.insert(1, ({"wght": (0.0, WGHT_500_NORM, 1.0)}, 2))
                    for axes, idx in fw_specs:
                        tv = _make_tv(axes, base, _flat_pts(ms[idx]), gl, iup_tol)
                        if tv is not None:
                            tvs.append(tv)
                gvar_table.variations[gn] = tvs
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
        font["VARC"] = vt

    args.out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[4/4] Saving {args.out} ({len(glyph_order):,} glyphs)...", flush=True)
    font.save(args.out)

    sizes = _table_sizes(args.out)
    total_bytes = args.out.stat().st_size
    report = {
        "out": str(args.out),
        "mode": export_stats["mode"],
        "iup_tol": iup_tol,
        "bytes": total_bytes,
        "orig_glyphs": orig_count,
        "total_glyphs": len(glyph_order),
        "parts_added": parts_added,
        "replaced_flat": replaced_flat,
        "replaced_varc": replaced_varc,
        "skipped_protected_composites": skipped_protected,
        "export_stats": export_stats,
        "tables": sizes,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }
    if args.report_json:
        args.report_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"DONE {args.out.name}: {total_bytes:,} B ({total_bytes/1e6:.2f} MB) | "
        f"GLYF={sizes.get('GLYF',0):,} GVAR={sizes.get('GVAR',0):,} VARC={sizes.get('VARC',0):,} | "
        f"{time.monotonic() - t0:.1f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
