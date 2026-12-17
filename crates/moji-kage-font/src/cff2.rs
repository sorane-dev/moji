//! OpenType `CFF2` Variable Font builder (native cubic Type 2 CharStrings + `blend` + `vstore`).

use std::collections::HashMap;

use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use write_fonts::FontBuilder;
use write_fonts::tables::glyf::Bbox;
use write_fonts::tables::maxp::Maxp;
use write_fonts::tables::post::Post;
use write_fonts::tables::variations::{ItemVariationData, ItemVariationStore, VariationRegionList};
use write_fonts::types::{Tag, Version16Dot16};

use crate::FontBuildError;
use crate::builder::{FontBuildOptions, build_shared_tables, notdef_kage_path};
use crate::cff::{
    CffGlyphData, CffKeying, IPoint, bezpath_to_cff_glyph_configured, encode_fd_select,
    format_inv_upem_sci, push_dict_bcd_ascii, push_dict_delta_array, push_dict_i32_fixed5,
    push_dict_int_compact, push_t2_int, round_pt,
};
use crate::cff_hint::{CffFdKind, CffHinting, CffPrivateHintParams, classify_glyph_fd};
use crate::metrics::FontMetrics;
use crate::variable::{
    VariableFontSpec, VariableGlyphEntry, append_variable_name_records, build_avar_table,
    build_fvar_table, build_hvar_table, build_stat_table, build_vvar_table,
};
use crate::vertical::build_vorg_table;

#[inline]
fn is_finite_point(p: Point) -> bool {
    p.x.is_finite() && p.y.is_finite()
}

/// Encode a CFF2 INDEX using a 4-byte `count: u32` header (`0` -> 4 zero bytes).
pub(crate) fn encode_cff2_index(items: &[&[u8]]) -> Vec<u8> {
    if items.is_empty() {
        return vec![0, 0, 0, 0];
    }
    let total_data: usize = items.iter().map(|s| s.len()).sum();
    let max_offset = total_data + 1;
    let off_size: u8 = if max_offset <= u8::MAX as usize {
        1
    } else if max_offset <= u16::MAX as usize {
        2
    } else if max_offset <= 0x00FF_FFFF {
        3
    } else {
        4
    };
    let count = items.len() as u32;
    let mut out = Vec::with_capacity(5 + (items.len() + 1) * usize::from(off_size) + total_data);
    out.extend_from_slice(&count.to_be_bytes());
    out.push(off_size);

    let write_offset = |buf: &mut Vec<u8>, off: u32, sz: u8| {
        let be = off.to_be_bytes();
        match sz {
            1 => buf.push(be[3]),
            2 => buf.extend_from_slice(&be[2..]),
            3 => buf.extend_from_slice(&be[1..]),
            _ => buf.extend_from_slice(&be),
        }
    };

    let mut offset = 1u32;
    write_offset(&mut out, offset, off_size);
    for item in items {
        offset += item.len() as u32;
        write_offset(&mut out, offset, off_size);
    }
    for item in items {
        out.extend_from_slice(item);
    }
    out
}

#[inline]
fn t2_int_len(v: i32) -> usize {
    if (-107..=107).contains(&v) {
        1
    } else if (-1131..=1131).contains(&v) {
        2
    } else {
        3
    }
}

#[derive(Clone)]
struct BlendedArg {
    base: i32,
    deltas: Vec<i32>,
}

impl BlendedArg {
    fn from_master_vals(vals: &[i32], def_idx: usize, spec: &VariableFontSpec) -> Self {
        let base = vals[def_idx];
        let deltas = spec
            .regions
            .iter()
            .map(|r| vals[r.master_index] - base)
            .collect();
        Self { base, deltas }
    }

    #[inline]
    fn is_all_zero(&self) -> bool {
        self.base == 0 && self.deltas.iter().all(|&d| d == 0)
    }
}

#[allow(clippy::enum_variant_names)]
enum CompactCff2Op {
    RMoveTo(BlendedArg, BlendedArg),
    HMoveTo(BlendedArg),
    VMoveTo(BlendedArg),
    RLineTo(BlendedArg, BlendedArg),
    HLineTo(BlendedArg),
    VLineTo(BlendedArg),
    RRCurveTo([BlendedArg; 6]),
    HVCurveTo([BlendedArg; 4]),
    VHCurveTo([BlendedArg; 4]),
}

/// Losslessly emit blended Type 2 operands using exact 2-state DP over contiguous `blend` runs
/// (`<= 48` operands per run so `push_t2_int(run_len)` + `blend` always costs 2 bytes and CFF2
/// stack stays well within 513). Zero-delta operands are kept unblended when shorter.
fn emit_blended_args(out: &mut Vec<u8>, args: &[BlendedArg]) {
    let m = args.len();
    if m == 0 {
        return;
    }
    if args[0].deltas.is_empty() {
        for arg in args {
            push_t2_int(out, arg.base);
        }
        return;
    }

    const INF: usize = usize::MAX / 4;
    let mut cost0 = vec![INF; m + 1];
    let mut cost1 = vec![INF; m + 1];
    let mut prev0 = vec![false; m + 1];
    let mut prev1 = vec![false; m + 1];
    cost0[0] = 0;

    for i in 0..m {
        let bl = t2_int_len(args[i].base);
        let dl: usize = args[i].deltas.iter().map(|&d| t2_int_len(d)).sum();
        let all_zero = args[i].deltas.iter().all(|&d| d == 0);

        if all_zero {
            let from0 = cost0[i].saturating_add(bl);
            let from1 = cost1[i].saturating_add(2 + bl);
            if from0 <= from1 {
                cost0[i + 1] = from0;
                prev0[i + 1] = false;
            } else {
                cost0[i + 1] = from1;
                prev0[i + 1] = true;
            }
        }

        let start_new = cost0[i].saturating_add(bl + dl);
        let cont_run = cost1[i].saturating_add(bl + dl);
        if start_new <= cont_run {
            cost1[i + 1] = start_new;
            prev1[i + 1] = false;
        } else {
            cost1[i + 1] = cont_run;
            prev1[i + 1] = true;
        }
    }

    let mut is_blended = vec![false; m];
    let mut in_blend = cost1[m].saturating_add(2) < cost0[m];
    for i in (1..=m).rev() {
        is_blended[i - 1] = in_blend;
        in_blend = if in_blend { prev1[i] } else { prev0[i] };
    }

    let mut i = 0;
    while i < m {
        if !is_blended[i] {
            push_t2_int(out, args[i].base);
            i += 1;
        } else {
            let mut j = i + 1;
            while j < m && is_blended[j] {
                j += 1;
            }
            for arg in &args[i..j] {
                push_t2_int(out, arg.base);
            }
            for arg in &args[i..j] {
                for &d in &arg.deltas {
                    push_t2_int(out, d);
                }
            }
            push_t2_int(out, (j - i) as i32);
            out.push(16); // blend
            i = j;
        }
    }
}

#[derive(Clone, Copy)]
enum Cff2Seg {
    Move(IPoint),
    Line(IPoint),
    Curve(IPoint, IPoint, IPoint),
}

/// Encode synchronized multi-master KAGE `BezPath`s into a single CFF2 CharString (cubic curves,
/// y-up EM coords, PostScript CCW outer winding, zero glyph-width operand, no `endchar`)
/// plus the quantized default-master bounding box.
pub(crate) fn encode_cff2_charstring(
    name: &str,
    master_paths: &[BezPath],
    metrics: &FontMetrics,
    spec: &VariableFontSpec,
) -> Result<(Vec<u8>, Option<Bbox>), FontBuildError> {
    let m_count = master_paths.len();
    let def_idx = spec.default_master_index;
    if m_count == 0 || master_paths[def_idx].elements().is_empty() {
        return Ok((Vec::new(), None));
    }

    let upem = f64::from(metrics.units_per_em);
    let scale = upem / 200.0;
    let scale_ratio = upem / 2048.0;
    let min_dist = 0.5 * scale_ratio;
    let min_area = 4.0 * scale_ratio * scale_ratio;

    let to_em = Affine::translate(Vec2::new(0.0, f64::from(metrics.ascender)))
        * Affine::scale_non_uniform(scale, -scale);

    let em_paths: Vec<BezPath> = master_paths
        .iter()
        .map(|p| {
            let mut ep = p.clone();
            ep.apply_affine(to_em);
            ep
        })
        .collect();

    let ref_els = em_paths[def_idx].elements();
    let ref_len = ref_els.len();
    if em_paths.iter().any(|p| p.elements().len() != ref_len) {
        return Err(FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: "CFF2 master BezPaths differ in command count".into(),
        });
    }

    // Collect synchronized PostScript-winding subpaths across all masters.
    let mut synced_contours: Vec<Vec<Vec<Cff2Seg>>> = vec![Vec::new(); m_count];
    let mut sub_els: Vec<Vec<PathEl>> = vec![Vec::new(); m_count];
    let mut sub_starts = vec![Point::ZERO; m_count];
    let mut cursors = vec![Point::ZERO; m_count];
    let mut in_sub = false;

    let mut flush_sub = |els_by_m: &mut [Vec<PathEl>],
                         starts: &[Point]|
     -> Result<(), FontBuildError> {
        while els_by_m.iter().enumerate().all(|(m, els)| {
            matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - starts[m]).hypot() < min_dist)
        }) {
            for els in els_by_m.iter_mut() {
                els.pop();
            }
        }
        if els_by_m[def_idx].len() < 3 {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return Ok(());
        }

        let mut ref_sub = BezPath::new();
        for el in &els_by_m[def_idx] {
            ref_sub.push(*el);
        }
        ref_sub.close_path();
        let area = ref_sub.area();
        let bb = ref_sub.bounding_box();
        if !area.is_finite()
            || area.abs() < min_area
            || !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < min_dist && bb.height() < min_dist)
        {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return Ok(());
        }

        let mut per_master_segs: Vec<Vec<Cff2Seg>> = Vec::with_capacity(m_count);
        for els in els_by_m.iter_mut() {
            let mut sub = BezPath::new();
            for el in els.iter() {
                sub.push(*el);
            }
            sub.close_path();
            els.clear();
            let ps_sub = sub.reverse_subpaths();

            let mut segs: Vec<Cff2Seg> = Vec::with_capacity(ps_sub.elements().len());
            let mut q_cur = IPoint { x: 0, y: 0 };
            for el in ps_sub.elements() {
                match *el {
                    PathEl::MoveTo(p) => {
                        let ip = round_pt(name, p)?;
                        segs.push(Cff2Seg::Move(ip));
                        q_cur = ip;
                    }
                    PathEl::LineTo(p) => {
                        let ip = round_pt(name, p)?;
                        segs.push(Cff2Seg::Line(ip));
                        q_cur = ip;
                    }
                    PathEl::CurveTo(c1, c2, p3) => {
                        let ic1 = round_pt(name, c1)?;
                        let ic2 = round_pt(name, c2)?;
                        let ip3 = round_pt(name, p3)?;
                        segs.push(Cff2Seg::Curve(ic1, ic2, ip3));
                        q_cur = ip3;
                    }
                    PathEl::QuadTo(q1, q2) => {
                        let p0 = Point::new(f64::from(q_cur.x), f64::from(q_cur.y));
                        let c1 = p0 + (2.0 / 3.0) * (q1 - p0);
                        let c2 = q2 + (2.0 / 3.0) * (q1 - q2);
                        let ic1 = round_pt(name, c1)?;
                        let ic2 = round_pt(name, c2)?;
                        let ip3 = round_pt(name, q2)?;
                        segs.push(Cff2Seg::Curve(ic1, ic2, ip3));
                        q_cur = ip3;
                    }
                    PathEl::ClosePath => {}
                }
            }
            per_master_segs.push(segs);
        }

        let seg_len = per_master_segs[def_idx].len();
        if seg_len >= 2
            && per_master_segs.iter().all(|s| s.len() == seg_len)
        {
            // Pop redundant final LineTo returning to contour start only if true in ALL masters.
            let start_pts: Vec<Option<IPoint>> = per_master_segs
                .iter()
                .map(|s| match s.first() {
                    Some(Cff2Seg::Move(ip)) => Some(*ip),
                    _ => None,
                })
                .collect();
            while per_master_segs[0].len() >= 2
                && per_master_segs.iter().enumerate().all(|(m, segs)| {
                    matches!((start_pts[m], segs.last()), (Some(st), Some(Cff2Seg::Line(end))) if *end == st)
                })
            {
                for segs in &mut per_master_segs {
                    segs.pop();
                }
            }
            if per_master_segs[def_idx].len() >= 2 {
                for (m, segs) in per_master_segs.into_iter().enumerate() {
                    synced_contours[m].push(segs);
                }
            }
        }
        Ok(())
    };

    for (idx, ref_el) in ref_els.iter().enumerate() {
        match *ref_el {
            PathEl::MoveTo(_) => {
                if in_sub {
                    flush_sub(&mut sub_els, &sub_starts)?;
                }
                for (m, emp) in em_paths.iter().enumerate() {
                    let PathEl::MoveTo(p) = emp.elements()[idx] else {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "CFF2 master MoveTo mismatch".into(),
                        });
                    };
                    if !is_finite_point(p) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite MoveTo coordinate".into(),
                        });
                    }
                    sub_els[m].push(PathEl::MoveTo(p));
                    sub_starts[m] = p;
                    cursors[m] = p;
                }
                in_sub = true;
            }
            PathEl::LineTo(_) => {
                for emp in &em_paths {
                    let PathEl::LineTo(p) = emp.elements()[idx] else {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "CFF2 master LineTo mismatch".into(),
                        });
                    };
                    if !is_finite_point(p) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite LineTo coordinate".into(),
                        });
                    }
                }
                if !in_sub {
                    for m in 0..m_count {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        sub_els[m].push(PathEl::MoveTo(p));
                        sub_starts[m] = p;
                        cursors[m] = p;
                    }
                    in_sub = true;
                } else {
                    let skip_all = (0..m_count).all(|m| {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        (p - cursors[m]).hypot() < min_dist
                    });
                    if !skip_all {
                        for m in 0..m_count {
                            let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                                unreachable!()
                            };
                            sub_els[m].push(PathEl::LineTo(p));
                            cursors[m] = p;
                        }
                    }
                }
            }
            PathEl::QuadTo(..) => {
                for m in 0..m_count {
                    let PathEl::QuadTo(q1, q2) = em_paths[m].elements()[idx] else {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "CFF2 master QuadTo mismatch".into(),
                        });
                    };
                    if !is_finite_point(q1) || !is_finite_point(q2) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite QuadTo coordinate".into(),
                        });
                    }
                    if !in_sub {
                        sub_els[m].push(PathEl::MoveTo(q2));
                        sub_starts[m] = q2;
                    } else {
                        sub_els[m].push(PathEl::QuadTo(q1, q2));
                    }
                    cursors[m] = q2;
                }
                in_sub = true;
            }
            PathEl::CurveTo(..) => {
                for m in 0..m_count {
                    let PathEl::CurveTo(c1, c2, p3) = em_paths[m].elements()[idx] else {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "CFF2 master CurveTo mismatch".into(),
                        });
                    };
                    if !is_finite_point(c1) || !is_finite_point(c2) || !is_finite_point(p3) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite CurveTo coordinate".into(),
                        });
                    }
                    if !in_sub {
                        sub_els[m].push(PathEl::MoveTo(p3));
                        sub_starts[m] = p3;
                    } else {
                        sub_els[m].push(PathEl::CurveTo(c1, c2, p3));
                    }
                    cursors[m] = p3;
                }
                in_sub = true;
            }
            PathEl::ClosePath => {
                if in_sub {
                    flush_sub(&mut sub_els, &sub_starts)?;
                    in_sub = false;
                }
            }
        }
    }
    if in_sub {
        flush_sub(&mut sub_els, &sub_starts)?;
    }

    if synced_contours[def_idx].is_empty() {
        return Ok((Vec::new(), None));
    }

    // Compute default master bounding box across all emitted coordinates.
    let mut def_bez = BezPath::new();
    for contour in &synced_contours[def_idx] {
        for &seg in contour {
            match seg {
                Cff2Seg::Move(p) => {
                    def_bez.move_to(Point::new(f64::from(p.x), f64::from(p.y)));
                }
                Cff2Seg::Line(p) => {
                    def_bez.line_to(Point::new(f64::from(p.x), f64::from(p.y)));
                }
                Cff2Seg::Curve(c1, c2, p3) => {
                    def_bez.curve_to(
                        Point::new(f64::from(c1.x), f64::from(c1.y)),
                        Point::new(f64::from(c2.x), f64::from(c2.y)),
                        Point::new(f64::from(p3.x), f64::from(p3.y)),
                    );
                }
            }
        }
        def_bez.close_path();
    }
    let bb = def_bez.bounding_box();
    let font_bbox = Some(Bbox {
        x_min: bb.x0.floor().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_min: bb.y0.floor().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        x_max: bb.x1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_max: bb.y1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
    });

    // Lower synchronized segments into compact Type 2 operators tracking integer cursors
    // independently per master so zero drift occurs at any master weight.
    let mut compact_ops: Vec<CompactCff2Op> = Vec::with_capacity(64);
    let mut cur = vec![IPoint { x: 0, y: 0 }; m_count];
    let mut buf_x = vec![0i32; m_count];
    let mut buf_y = vec![0i32; m_count];
    let mut buf_c = vec![vec![0i32; 6]; m_count];
    let n_contours = synced_contours[def_idx].len();

    for c_idx in 0..n_contours {
        let seg_count = synced_contours[def_idx][c_idx].len();
        for s_idx in 0..seg_count {
            match synced_contours[def_idx][c_idx][s_idx] {
                Cff2Seg::Move(_) => {
                    for m in 0..m_count {
                        let Cff2Seg::Move(p) = synced_contours[m][c_idx][s_idx] else {
                            unreachable!()
                        };
                        buf_x[m] = i32::from(p.x) - i32::from(cur[m].x);
                        buf_y[m] = i32::from(p.y) - i32::from(cur[m].y);
                        cur[m] = p;
                    }
                    let dx = BlendedArg::from_master_vals(&buf_x, def_idx, spec);
                    let dy = BlendedArg::from_master_vals(&buf_y, def_idx, spec);
                    if dx.is_all_zero() {
                        compact_ops.push(CompactCff2Op::VMoveTo(dy));
                    } else if dy.is_all_zero() {
                        compact_ops.push(CompactCff2Op::HMoveTo(dx));
                    } else {
                        compact_ops.push(CompactCff2Op::RMoveTo(dx, dy));
                    }
                }
                Cff2Seg::Line(_) => {
                    for m in 0..m_count {
                        let Cff2Seg::Line(p) = synced_contours[m][c_idx][s_idx] else {
                            unreachable!()
                        };
                        buf_x[m] = i32::from(p.x) - i32::from(cur[m].x);
                        buf_y[m] = i32::from(p.y) - i32::from(cur[m].y);
                        cur[m] = p;
                    }
                    let dx = BlendedArg::from_master_vals(&buf_x, def_idx, spec);
                    let dy = BlendedArg::from_master_vals(&buf_y, def_idx, spec);
                    if !(dx.is_all_zero() && dy.is_all_zero()) {
                        if dx.is_all_zero() {
                            compact_ops.push(CompactCff2Op::VLineTo(dy));
                        } else if dy.is_all_zero() {
                            compact_ops.push(CompactCff2Op::HLineTo(dx));
                        } else {
                            compact_ops.push(CompactCff2Op::RLineTo(dx, dy));
                        }
                    }
                }
                Cff2Seg::Curve(..) => {
                    for m in 0..m_count {
                        let Cff2Seg::Curve(c1, c2, p3) = synced_contours[m][c_idx][s_idx] else {
                            unreachable!()
                        };
                        buf_c[m][0] = i32::from(c1.x) - i32::from(cur[m].x);
                        buf_c[m][1] = i32::from(c1.y) - i32::from(cur[m].y);
                        buf_c[m][2] = i32::from(c2.x) - i32::from(c1.x);
                        buf_c[m][3] = i32::from(c2.y) - i32::from(c1.y);
                        buf_c[m][4] = i32::from(p3.x) - i32::from(c2.x);
                        buf_c[m][5] = i32::from(p3.y) - i32::from(c2.y);
                        cur[m] = p3;
                    }
                    let mut c_args: Vec<BlendedArg> = (0..6)
                        .map(|coord_idx| {
                            let vals: Vec<i32> =
                                (0..m_count).map(|m| buf_c[m][coord_idx]).collect();
                            BlendedArg::from_master_vals(&vals, def_idx, spec)
                        })
                        .collect();
                    if !c_args.iter().all(BlendedArg::is_all_zero) {
                        let p5 = c_args.pop().unwrap();
                        let p4 = c_args.pop().unwrap();
                        let p3 = c_args.pop().unwrap();
                        let p2 = c_args.pop().unwrap();
                        let p1 = c_args.pop().unwrap();
                        let p0 = c_args.pop().unwrap();
                        if p1.is_all_zero() && p4.is_all_zero() {
                            compact_ops.push(CompactCff2Op::HVCurveTo([p0, p2, p3, p5]));
                        } else if p0.is_all_zero() && p5.is_all_zero() {
                            compact_ops.push(CompactCff2Op::VHCurveTo([p1, p2, p3, p4]));
                        } else {
                            compact_ops.push(CompactCff2Op::RRCurveTo([p0, p1, p2, p3, p4, p5]));
                        }
                    }
                }
            }
        }
    }

    let k = spec.regions.len();
    let max_args = (480 / (k + 1)).clamp(6, 48);
    let mut cs = Vec::with_capacity(256);
    let mut op_idx = 0usize;
    while op_idx < compact_ops.len() {
        match &compact_ops[op_idx] {
            CompactCff2Op::RMoveTo(dx, dy) => {
                emit_blended_args(&mut cs, &[dx.clone(), dy.clone()]);
                cs.push(21);
                op_idx += 1;
            }
            CompactCff2Op::HMoveTo(dx) => {
                emit_blended_args(&mut cs, std::slice::from_ref(dx));
                cs.push(22);
                op_idx += 1;
            }
            CompactCff2Op::VMoveTo(dy) => {
                emit_blended_args(&mut cs, std::slice::from_ref(dy));
                cs.push(4);
                op_idx += 1;
            }
            CompactCff2Op::HVCurveTo(args) => {
                emit_blended_args(&mut cs, args);
                cs.push(31);
                op_idx += 1;
            }
            CompactCff2Op::VHCurveTo(args) => {
                emit_blended_args(&mut cs, args);
                cs.push(30);
                op_idx += 1;
            }
            CompactCff2Op::RLineTo(..) => {
                let cap = (max_args / 2) * 2;
                let mut batch = Vec::with_capacity(cap.min(16));
                while op_idx < compact_ops.len() && batch.len() + 2 <= cap {
                    if let CompactCff2Op::RLineTo(dx, dy) = &compact_ops[op_idx] {
                        batch.push(dx.clone());
                        batch.push(dy.clone());
                        op_idx += 1;
                    } else {
                        break;
                    }
                }
                emit_blended_args(&mut cs, &batch);
                cs.push(5);
            }
            CompactCff2Op::RRCurveTo(..) => {
                let cap = (max_args / 6) * 6;
                let mut batch = Vec::with_capacity(cap.min(24));
                while op_idx < compact_ops.len() && batch.len() + 6 <= cap {
                    if let CompactCff2Op::RRCurveTo(args) = &compact_ops[op_idx] {
                        batch.extend(args.iter().cloned());
                        op_idx += 1;
                    } else {
                        break;
                    }
                }
                emit_blended_args(&mut cs, &batch);
                cs.push(8);
            }
            CompactCff2Op::HLineTo(first) => {
                let mut batch = Vec::with_capacity(8);
                batch.push(first.clone());
                op_idx += 1;
                let mut expect_v = true;
                while op_idx < compact_ops.len() && batch.len() < max_args {
                    match (&compact_ops[op_idx], expect_v) {
                        (CompactCff2Op::VLineTo(dy), true) => {
                            batch.push(dy.clone());
                            expect_v = false;
                            op_idx += 1;
                        }
                        (CompactCff2Op::HLineTo(dx), false) => {
                            batch.push(dx.clone());
                            expect_v = true;
                            op_idx += 1;
                        }
                        _ => break,
                    }
                }
                emit_blended_args(&mut cs, &batch);
                cs.push(6);
            }
            CompactCff2Op::VLineTo(first) => {
                let mut batch = Vec::with_capacity(8);
                batch.push(first.clone());
                op_idx += 1;
                let mut expect_h = true;
                while op_idx < compact_ops.len() && batch.len() < max_args {
                    match (&compact_ops[op_idx], expect_h) {
                        (CompactCff2Op::HLineTo(dx), true) => {
                            batch.push(dx.clone());
                            expect_h = false;
                            op_idx += 1;
                        }
                        (CompactCff2Op::VLineTo(dy), false) => {
                            batch.push(dy.clone());
                            expect_h = true;
                            op_idx += 1;
                        }
                        _ => break,
                    }
                }
                emit_blended_args(&mut cs, &batch);
                cs.push(7);
            }
        }
    }

    Ok((cs, font_bbox))
}

fn build_cff2_private_dict(private_hints: Option<&CffPrivateHintParams>) -> Vec<u8> {
    let mut pdict = Vec::with_capacity(48);
    if let Some(ph) = private_hints {
        if !ph.blue_values.is_empty() {
            push_dict_delta_array(&mut pdict, &ph.blue_values);
            pdict.push(6); // BlueValues
        }
        push_dict_int_compact(&mut pdict, ph.std_hw);
        pdict.push(10); // StdHW
        push_dict_int_compact(&mut pdict, ph.std_vw);
        pdict.push(11); // StdVW
        push_dict_bcd_ascii(&mut pdict, ph.blue_scale_str);
        pdict.extend_from_slice(&[12, 9]); // BlueScale
        push_dict_int_compact(&mut pdict, ph.blue_shift);
        pdict.extend_from_slice(&[12, 10]); // BlueShift
        push_dict_int_compact(&mut pdict, ph.blue_fuzz);
        pdict.extend_from_slice(&[12, 11]); // BlueFuzz
        if !ph.stem_snap_h.is_empty() {
            push_dict_delta_array(&mut pdict, &ph.stem_snap_h);
            pdict.extend_from_slice(&[12, 12]); // StemSnapH
        }
        if !ph.stem_snap_v.is_empty() {
            push_dict_delta_array(&mut pdict, &ph.stem_snap_v);
            pdict.extend_from_slice(&[12, 13]); // StemSnapV
        }
        push_dict_int_compact(&mut pdict, ph.language_group);
        pdict.extend_from_slice(&[12, 17]); // LanguageGroup
    } else {
        // Ensure every CFF2 Private DICT is non-empty (valid per OpenType CFF2 / OTS).
        push_dict_int_compact(&mut pdict, 1);
        pdict.extend_from_slice(&[12, 17]); // LanguageGroup 1
    }
    pdict
}

fn build_cff2_table(
    charstrings: &[Vec<u8>],
    glyph_fds: &[u8],
    private_dicts: &[Vec<u8>],
    metrics: &FontMetrics,
    spec: &VariableFontSpec,
) -> Result<Vec<u8>, FontBuildError> {
    let region_tuples = spec.region_tuples();
    let region_indices: Vec<u16> = (0..region_tuples.len() as u16).collect();
    let ivs = ItemVariationStore::new(
        VariationRegionList::new(1, region_tuples),
        vec![Some(ItemVariationData::new(0, 0, region_indices, Vec::new()))],
    );
    let ivs_bytes = write_fonts::dump_table(&ivs)
        .map_err(|e| FontBuildError::Build(format!("CFF2 ItemVariationStore: {e}")))?;
    let ivs_len_u16 = u16::try_from(ivs_bytes.len())
        .map_err(|_| FontBuildError::Build("CFF2 vstore exceeds u16 length".into()))?;
    let mut vstore_blob = Vec::with_capacity(2 + ivs_bytes.len());
    vstore_blob.extend_from_slice(&ivs_len_u16.to_be_bytes());
    vstore_blob.extend_from_slice(&ivs_bytes);

    let global_subrs_index = encode_cff2_index(&[]);
    let use_fd_select = private_dicts.len() > 1;
    let fd_select_bytes = if use_fd_select {
        encode_fd_select(glyph_fds)
    } else {
        Vec::new()
    };

    let cs_refs: Vec<&[u8]> = charstrings.iter().map(Vec::as_slice).collect();
    let charstrings_index = encode_cff2_index(&cs_refs);

    let build_top_dict = |charstrings_off: i32,
                          fd_array_off: i32,
                          fd_select_off: i32,
                          vstore_off: i32|
     -> Vec<u8> {
        let mut td = Vec::with_capacity(48);
        if metrics.units_per_em != 1000 {
            let inv_str = format_inv_upem_sci(metrics.units_per_em);
            push_dict_bcd_ascii(&mut td, &inv_str);
            push_dict_int_compact(&mut td, 0);
            push_dict_int_compact(&mut td, 0);
            push_dict_bcd_ascii(&mut td, &inv_str);
            push_dict_int_compact(&mut td, 0);
            push_dict_int_compact(&mut td, 0);
            td.extend_from_slice(&[12, 7]); // FontMatrix
        }
        push_dict_i32_fixed5(&mut td, charstrings_off);
        td.push(17); // CharStrings
        push_dict_i32_fixed5(&mut td, fd_array_off);
        td.extend_from_slice(&[12, 36]); // FDArray
        if use_fd_select {
            push_dict_i32_fixed5(&mut td, fd_select_off);
            td.extend_from_slice(&[12, 37]); // FDSelect
        }
        push_dict_i32_fixed5(&mut td, vstore_off);
        td.push(24); // vstore
        td
    };

    let build_fd_array = |private_offs: &[i32]| -> Vec<u8> {
        let fds: Vec<Vec<u8>> = private_dicts
            .iter()
            .zip(private_offs)
            .map(|(pdict, &poff)| {
                let mut fd = Vec::with_capacity(12);
                push_dict_i32_fixed5(&mut fd, pdict.len() as i32);
                push_dict_i32_fixed5(&mut fd, poff);
                fd.push(18); // Private
                fd
            })
            .collect();
        let refs: Vec<&[u8]> = fds.iter().map(Vec::as_slice).collect();
        encode_cff2_index(&refs)
    };

    let dummy_td = build_top_dict(0, 0, 0, 0);
    let top_dict_len = u16::try_from(dummy_td.len())
        .map_err(|_| FontBuildError::Build("CFF2 Top DICT exceeds u16 length".into()))?;
    let zero_priv_offs = vec![0i32; private_dicts.len()];
    let dummy_fd_array = build_fd_array(&zero_priv_offs);

    let mut cursor = 5usize + dummy_td.len() + global_subrs_index.len();
    let vstore_off = cursor as i32;
    cursor += vstore_blob.len();
    let fd_select_off = if use_fd_select { cursor as i32 } else { 0 };
    cursor += fd_select_bytes.len();
    let charstrings_off = cursor as i32;
    cursor += charstrings_index.len();
    let fd_array_off = cursor as i32;
    cursor += dummy_fd_array.len();

    let mut private_offs = Vec::with_capacity(private_dicts.len());
    for pdict in private_dicts {
        private_offs.push(cursor as i32);
        cursor += pdict.len();
    }

    let final_td = build_top_dict(charstrings_off, fd_array_off, fd_select_off, vstore_off);
    assert_eq!(final_td.len(), dummy_td.len());
    let final_fd_array = build_fd_array(&private_offs);
    assert_eq!(final_fd_array.len(), dummy_fd_array.len());

    let mut out = Vec::with_capacity(cursor);
    out.extend_from_slice(&[2, 0, 5]);
    out.extend_from_slice(&top_dict_len.to_be_bytes());
    out.extend_from_slice(&final_td);
    out.extend_from_slice(&global_subrs_index);
    out.extend_from_slice(&vstore_blob);
    out.extend_from_slice(&fd_select_bytes);
    out.extend_from_slice(&charstrings_index);
    out.extend_from_slice(&final_fd_array);
    for pdict in private_dicts {
        out.extend_from_slice(pdict);
    }
    Ok(out)
}

/// Compile an OpenType `CFF2` Variable Font (`.otf` with `CFF2`, `fvar`, `avar`, `STAT`, `HVAR`, `VVAR`, `VORG`, `GSUB`, `GPOS`).
pub fn build_variable_otf(
    entries: &[VariableGlyphEntry],
    ivs_mappings: &[crate::builder::IvsMapping],
    options: &FontBuildOptions,
    spec: &VariableFontSpec,
) -> Result<Vec<u8>, FontBuildError> {
    let total_glyphs = 1 + entries.len();
    if total_glyphs > u16::MAX as usize {
        return Err(FontBuildError::TooManyGlyphs {
            count: total_glyphs,
        });
    }

    let m = &options.metrics;
    let def_idx = spec.default_master_index;
    let m_count = spec.master_weights.len();
    let multi_fd = options.cff_keying == CffKeying::Cid;

    let mut entry_kinds: Vec<CffFdKind> = if multi_fd {
        entries
            .iter()
            .map(|e| {
                classify_glyph_fd(
                    &e.default_entry.codepoints,
                    e.default_entry.advance_width,
                    m.units_per_em,
                )
            })
            .collect()
    } else {
        vec![CffFdKind::Ideograph; entries.len()]
    };

    if multi_fd && !options.vertical_substitutions.is_empty() {
        let mut name_to_idx: HashMap<&str, usize> = HashMap::with_capacity(entries.len());
        for (i, e) in entries.iter().enumerate() {
            name_to_idx.entry(e.default_entry.name.as_str()).or_insert(i);
        }
        for sub in &options.vertical_substitutions {
            if let (Some(&src_idx), Some(&dst_idx)) = (
                name_to_idx.get(sub.from_glyph.as_str()),
                name_to_idx.get(sub.to_glyph.as_str()),
            ) && entries[dst_idx].default_entry.codepoints.is_empty()
                && entry_kinds[src_idx] == CffFdKind::Kana
            {
                entry_kinds[dst_idx] = CffFdKind::Kana;
            }
        }
    }

    let mut active_kinds = vec![CffFdKind::Ideograph];
    if multi_fd {
        for candidate in [CffFdKind::Kana, CffFdKind::Halfwidth] {
            if entry_kinds.contains(&candidate) {
                active_kinds.push(candidate);
            }
        }
    }
    let kind_to_fd_idx = |kind: CffFdKind| -> u8 {
        active_kinds
            .iter()
            .position(|&k| k == kind)
            .unwrap_or(0) as u8
    };

    let notdef_paths = vec![notdef_kage_path(); m_count];
    let (notdef_cs, notdef_bbox) = encode_cff2_charstring(".notdef", &notdef_paths, m, spec)?;

    #[cfg(feature = "parallel")]
    let built_entries: Vec<(Vec<u8>, Option<Bbox>, u8)> = {
        use rayon::prelude::*;
        entries
            .par_iter()
            .zip(entry_kinds.par_iter())
            .map(|(entry, &kind)| {
                let (cs, bb) =
                    encode_cff2_charstring(&entry.default_entry.name, &entry.master_paths, m, spec)?;
                Ok((cs, bb, kind_to_fd_idx(kind)))
            })
            .collect::<Result<Vec<_>, FontBuildError>>()?
    };

    #[cfg(not(feature = "parallel"))]
    let built_entries: Vec<(Vec<u8>, Option<Bbox>, u8)> = entries
        .iter()
        .zip(entry_kinds.iter())
        .map(|(entry, &kind)| {
            let (cs, bb) =
                encode_cff2_charstring(&entry.default_entry.name, &entry.master_paths, m, spec)?;
            Ok((cs, bb, kind_to_fd_idx(kind)))
        })
        .collect::<Result<Vec<_>, FontBuildError>>()?;

    let default_entries: Vec<_> = entries.iter().map(|e| e.default_entry.clone()).collect();
    let glyph_bboxes: Vec<Option<Bbox>> = built_entries.iter().map(|(_, bb, _)| *bb).collect();
    let mut shared = build_shared_tables(
        &default_entries,
        ivs_mappings,
        options,
        notdef_bbox,
        &glyph_bboxes,
        0,
    )?;

    let mut per_gid_advances = Vec::with_capacity(total_glyphs);
    per_gid_advances.push(vec![m.default_advance_width; m_count]);
    let mut charstrings = Vec::with_capacity(total_glyphs);
    charstrings.push(notdef_cs);
    let mut glyph_fds = Vec::with_capacity(total_glyphs);
    glyph_fds.push(0u8);

    for (entry, (cs, _, fd_idx)) in entries.iter().zip(built_entries) {
        charstrings.push(cs);
        glyph_fds.push(fd_idx);
        per_gid_advances.push(entry.master_advances.clone());
    }

    // Calibrate CFF2 Private DICT hints from sampled default-master contours per FD.
    let mut private_dicts: Vec<Vec<u8>> = Vec::with_capacity(active_kinds.len());
    if options.cff_hinting == CffHinting::Auto {
        let mut fallback_samples: Vec<CffGlyphData> = Vec::new();
        let step_global = (entries.len() / 512).max(1);
        for entry in entries.iter().step_by(step_global) {
            if let Ok(g) = bezpath_to_cff_glyph_configured(
                &entry.default_entry.name,
                &entry.master_paths[def_idx],
                m,
                entry.default_entry.advance_width,
                m.default_advance_width,
                m.default_advance_width / 2,
                CffHinting::Auto,
                false,
                0,
            ) {
                fallback_samples.push(g);
            }
        }
        for (fd_idx, &kind) in active_kinds.iter().enumerate() {
            let matching: Vec<_> = entries
                .iter()
                .zip(entry_kinds.iter())
                .filter(|(_, k)| usize::from(kind_to_fd_idx(**k)) == fd_idx)
                .map(|(e, _)| e)
                .collect();
            let step_fd = (matching.len() / 512).max(1);
            let mut fd_samples: Vec<CffGlyphData> = Vec::new();
            for entry in matching.into_iter().step_by(step_fd) {
                if let Ok(g) = bezpath_to_cff_glyph_configured(
                    &entry.default_entry.name,
                    &entry.master_paths[def_idx],
                    m,
                    entry.default_entry.advance_width,
                    m.default_advance_width,
                    m.default_advance_width / 2,
                    CffHinting::Auto,
                    false,
                    fd_idx as u8,
                ) {
                    fd_samples.push(g);
                }
            }
            let fd_refs: Vec<&CffGlyphData> = fd_samples.iter().collect();
            let ph = CffPrivateHintParams::from_glyphs_for_fd(
                &fd_refs,
                &fallback_samples,
                m,
                false,
                kind,
            );
            private_dicts.push(build_cff2_private_dict(Some(&ph)));
        }
    } else {
        for _ in &active_kinds {
            private_dicts.push(build_cff2_private_dict(None));
        }
    }

    let cff2_bytes = build_cff2_table(&charstrings, &glyph_fds, &private_dicts, m, spec)?;

    let name_ids = append_variable_name_records(&mut shared.name, &shared.ps_name, spec);
    let fvar = build_fvar_table(spec, &name_ids);
    let avar = build_avar_table(spec);
    let stat = build_stat_table(spec, &name_ids);
    let hvar = build_hvar_table(spec, &per_gid_advances);
    let vvar = build_vvar_table();

    let num_glyphs = total_glyphs as u16;
    let maxp = Maxp::new(num_glyphs);
    let post = Post {
        version: Version16Dot16::VERSION_3_0,
        ..Default::default()
    };

    let mut builder = FontBuilder::new();
    builder
        .add_table(&shared.head)
        .map_err(|e| FontBuildError::Build(format!("head: {e}")))?
        .add_table(&shared.hhea)
        .map_err(|e| FontBuildError::Build(format!("hhea: {e}")))?
        .add_table(&maxp)
        .map_err(|e| FontBuildError::Build(format!("maxp: {e}")))?
        .add_table(&shared.os2)
        .map_err(|e| FontBuildError::Build(format!("OS/2: {e}")))?
        .add_table(&shared.hmtx)
        .map_err(|e| FontBuildError::Build(format!("hmtx: {e}")))?
        .add_table(&shared.vhea)
        .map_err(|e| FontBuildError::Build(format!("vhea: {e}")))?
        .add_table(&shared.vmtx)
        .map_err(|e| FontBuildError::Build(format!("vmtx: {e}")))?
        .add_table(&shared.cmap)
        .map_err(|e| FontBuildError::Build(format!("cmap: {e}")))?
        .add_table(&shared.name)
        .map_err(|e| FontBuildError::Build(format!("name: {e}")))?
        .add_table(&post)
        .map_err(|e| FontBuildError::Build(format!("post: {e}")))?
        .add_table(&fvar)
        .map_err(|e| FontBuildError::Build(format!("fvar: {e}")))?
        .add_table(&avar)
        .map_err(|e| FontBuildError::Build(format!("avar: {e}")))?
        .add_table(&stat)
        .map_err(|e| FontBuildError::Build(format!("STAT: {e}")))?
        .add_table(&hvar)
        .map_err(|e| FontBuildError::Build(format!("HVAR: {e}")))?
        .add_table(&vvar)
        .map_err(|e| FontBuildError::Build(format!("VVAR: {e}")))?
        .add_raw(Tag::new(b"CFF2"), cff2_bytes);

    if options.emit_vorg {
        let vorg_bytes = build_vorg_table(m.ascender, &shared.vorg_overrides);
        builder.add_raw(Tag::new(b"VORG"), vorg_bytes);
    }
    if let Some(ref gsub) = shared.gsub {
        builder
            .add_table(gsub)
            .map_err(|e| FontBuildError::Build(format!("GSUB: {e}")))?;
    }
    if let Some(ref gpos) = shared.gpos {
        builder
            .add_table(gpos)
            .map_err(|e| FontBuildError::Build(format!("GPOS: {e}")))?;
    }

    Ok(builder.build())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dp_selective_blend_omits_runs_of_zero_deltas() {
        let args = vec![
            BlendedArg {
                base: 50,
                deltas: vec![10, -5, 15],
            },
            BlendedArg {
                base: 20,
                deltas: vec![0, 0, 0],
            },
            BlendedArg {
                base: 30,
                deltas: vec![0, 0, 0],
            },
            BlendedArg {
                base: -40,
                deltas: vec![8, 0, -4],
            },
        ];
        let mut opt = Vec::new();
        emit_blended_args(&mut opt, &args);
        // Naive all-blended: 4 bases + 12 deltas + 2 blend overhead = 18 bytes.
        // Optimal: blend(50) [1+3+2=6] + unblended(20,30) [2] + blend(-40) [1+3+2=6] = 14 bytes.
        assert_eq!(opt.len(), 14, "expected optimal 14 bytes, got {:?}", opt);
    }

    #[test]
    fn compact_cff2_uses_hv_ops_and_draws_cleanly() {
        let rect = |half_w: f64| {
            let mut p = BezPath::new();
            p.move_to((100.0 - half_w, 40.0));
            p.line_to((100.0 + half_w, 40.0));
            p.curve_to((100.0 + half_w, 80.0), (100.0 + half_w, 120.0), (100.0 + half_w, 160.0));
            p.line_to((100.0 - half_w, 160.0));
            p.close_path();
            p
        };
        let spec = VariableFontSpec::default_wght_300_700();
        let metrics = FontMetrics::cff_default();
        let master_paths = vec![rect(8.0), rect(12.0), rect(16.0), rect(24.0)];
        let (cs, bbox) = encode_cff2_charstring("test_rect", &master_paths, &metrics, &spec).unwrap();
        assert!(bbox.is_some());
        // Must contain alternating hlineto (6) or vlineto (7) compact op rather than only rlineto (5).
        assert!(
            cs.contains(&6) || cs.contains(&7) || cs.contains(&22) || cs.contains(&4),
            "expected compact H/V Type 2 opcodes in {:?}",
            cs
        );
    }
}
