//! OpenType `CFF2` Variable Font builder (native cubic Type 2 CharStrings + `blend` + `vstore` + `GlobalSubrs`/`LocalSubrs`).

use std::collections::HashMap;

use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use write_fonts::FontBuilder;
use write_fonts::tables::glyf::Bbox;
use write_fonts::tables::maxp::Maxp;
use write_fonts::tables::post::Post;
use write_fonts::tables::variations::{
    ItemVariationData, ItemVariationStore, RegionAxisCoordinates, VariationRegion,
    VariationRegionList,
};
use write_fonts::types::{F2Dot14, Tag, Version16Dot16};

use crate::FontBuildError;
use crate::builder::{FontBuildOptions, build_shared_tables, notdef_kage_path};
use crate::cff::{
    CffGlyphData, CffKeying, IPoint, QuantContour, QuantSeg, bezpath_to_cff_glyph_configured,
    encode_fd_select, format_inv_upem_sci, is_finite_point, push_dict_bcd_ascii,
    push_dict_delta_array, push_dict_i32_fixed5, push_dict_int_compact, push_t2_int, round_pt,
};
use crate::cff_hint::{CffFdKind, CffHinting, CffPrivateHintParams, classify_glyph_fd};
use crate::cff_simplify::{
    compute_contour_order, hygiene_quant_contours_synced, simplify_em_subpaths_synced,
};
use crate::cff_subr::t2_int_len;
use crate::cff2_subr::subroutinize_cff2_charstrings;
use crate::metrics::FontMetrics;
use crate::variable::{
    VariableFontSpec, VariableGlyphEntry, append_variable_name_records, build_avar_table,
    build_fvar_table, build_hvar_table, build_stat_table, build_vvar_table,
};
use crate::vertical::build_vorg_table;

pub(crate) const MAX_INLINE_REGIONS: usize = 4;
const CFF2_ADAPTIVE_MED_TOL_EM: f64 = 1.2;
const VSINDEX_OP: u8 = 15;

/// Detect a standard 3-region single-axis `wght` spec `[Light, Med, Bold]` suitable for
/// adaptive 2-region (`vsindex = 0`: `[Light, Bold]`) / 3-region (`vsindex = 1`: exact `[Light, Med, Bold]`)
/// encoding. Returns `(m_light, m_med, m_bold, med_peak)`.
fn detect_adaptive_3region_wght(spec: &VariableFontSpec) -> Option<(usize, usize, usize, f32)> {
    if spec.regions.len() != 3 {
        return None;
    }
    let r0 = spec.regions[0];
    let r1 = spec.regions[1];
    let r2 = spec.regions[2];
    if r0.start == -1.0
        && r0.peak == -1.0
        && r0.end == 0.0
        && r1.start == 0.0
        && r1.end == 1.0
        && r1.peak > 0.0
        && r1.peak < 1.0
        && (r2.start - r1.peak).abs() < 1e-4
        && r2.peak == 1.0
        && r2.end == 1.0
    {
        Some((r0.master_index, r1.master_index, r2.master_index, r1.peak))
    } else {
        None
    }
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

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) struct BlendedVal {
    pub(crate) base: i16,
    pub(crate) deltas: [i16; MAX_INLINE_REGIONS],
    pub(crate) num_regions: u8,
}

impl BlendedVal {
    fn from_master_vals(
        name: &str,
        vals: &[i32],
        def_idx: usize,
        spec: &VariableFontSpec,
    ) -> Result<Self, FontBuildError> {
        let nr = spec.regions.len();
        if nr > MAX_INLINE_REGIONS {
            return Err(FontBuildError::Build(format!(
                "CFF2 supports at most {MAX_INLINE_REGIONS} variation regions inline (got {nr})"
            )));
        }
        let base_i32 = vals[def_idx];
        let base = i16::try_from(base_i32).map_err(|_| FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: format!("CFF2 base delta {base_i32} exceeds i16 range"),
        })?;
        let mut deltas = [0i16; MAX_INLINE_REGIONS];
        for (slot, region) in deltas.iter_mut().zip(&spec.regions) {
            let d_i32 = vals[region.master_index] - base_i32;
            *slot = i16::try_from(d_i32).map_err(|_| FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: format!("CFF2 region delta {d_i32} exceeds i16 range"),
            })?;
        }
        Ok(Self {
            base,
            deltas,
            num_regions: nr as u8,
        })
    }

    #[inline]
    pub(crate) fn is_all_zero(&self) -> bool {
        self.base == 0 && self.deltas[..usize::from(self.num_regions)].iter().all(|&d| d == 0)
    }

    #[inline]
    pub(crate) fn has_deltas(&self) -> bool {
        self.deltas_slice().iter().any(|&d| d != 0)
    }

    #[inline]
    fn deltas_slice(&self) -> &[i16] {
        &self.deltas[..usize::from(self.num_regions)]
    }
}

#[inline]
pub(crate) fn blended_val_est_bytes(v: BlendedVal) -> usize {
    let base_len = t2_int_len(i32::from(v.base));
    let deltas = v.deltas_slice();
    if deltas.iter().all(|&d| d == 0) {
        base_len
    } else {
        base_len
            + deltas
                .iter()
                .map(|&d| t2_int_len(i32::from(d)))
                .sum::<usize>()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Cff2DrawOp {
    MoveTo(BlendedVal, BlendedVal),
    Line(BlendedVal, BlendedVal),
    Curve([BlendedVal; 6]),
}

/// Losslessly emit blended Type 2 operands using exact 2-state DP over contiguous `blend` runs
/// (`<= 48` operands per run so `push_t2_int(run_len)` + `blend` always costs 2 bytes and CFF2
/// stack stays well within 513). Zero-delta operands are kept unblended when shorter.
fn emit_blended_args(out: &mut Vec<u8>, args: &[BlendedVal]) {
    let m = args.len();
    if m == 0 {
        return;
    }
    if args[0].num_regions == 0 {
        for arg in args {
            push_t2_int(out, i32::from(arg.base));
        }
        return;
    }

    if m > 64 {
        for chunk in args.chunks(48) {
            emit_blended_args(out, chunk);
        }
        return;
    }

    const INF: usize = usize::MAX / 4;
    let mut cost0 = [INF; 65];
    let mut cost1 = [INF; 65];
    let mut prev0 = [false; 65];
    let mut prev1 = [false; 65];
    cost0[0] = 0;

    for i in 0..m {
        let bl = t2_int_len(i32::from(args[i].base));
        let ds = args[i].deltas_slice();
        let dl: usize = ds.iter().map(|&d| t2_int_len(i32::from(d))).sum();
        let all_zero = ds.iter().all(|&d| d == 0);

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

    let mut is_blended = [false; 64];
    let mut in_blend = cost1[m].saturating_add(2) < cost0[m];
    for i in (1..=m).rev() {
        is_blended[i - 1] = in_blend;
        in_blend = if in_blend { prev1[i] } else { prev0[i] };
    }

    let mut i = 0;
    while i < m {
        if !is_blended[i] {
            push_t2_int(out, i32::from(args[i].base));
            i += 1;
        } else {
            let mut j = i + 1;
            while j < m && is_blended[j] {
                j += 1;
            }
            for arg in &args[i..j] {
                push_t2_int(out, i32::from(arg.base));
            }
            for arg in &args[i..j] {
                for &d in arg.deltas_slice() {
                    push_t2_int(out, i32::from(d));
                }
            }
            push_t2_int(out, (j - i) as i32);
            out.push(16); // blend
            i = j;
        }
    }
}

fn cff2_hv_line_run_len(ops: &[Cff2DrawOp], start: usize, max_len: usize) -> usize {
    let Some(Cff2DrawOp::Line(dx0, dy0)) = ops.get(start).copied() else {
        return 0;
    };
    let dx0_z = dx0.is_all_zero();
    let dy0_z = dy0.is_all_zero();
    if !(dx0_z ^ dy0_z) {
        return 0;
    }
    let start_horiz = dy0_z;
    let cap = max_len.min(46);
    let mut len = 1usize;
    while len < cap {
        let Some(Cff2DrawOp::Line(dx, dy)) = ops.get(start + len).copied() else {
            break;
        };
        let want_horiz = start_horiz ^ (len % 2 == 1);
        if (want_horiz && dy.is_all_zero() && !dx.is_all_zero())
            || (!want_horiz && dx.is_all_zero() && !dy.is_all_zero())
        {
            len += 1;
        } else {
            break;
        }
    }
    len
}

fn cff2_measure_hv_vh(
    ops: &[Cff2DrawOp],
    start: usize,
    start_horiz: bool,
    max_curves: usize,
) -> (usize, bool) {
    let cap = max_curves.min(10);
    let mut count = 0usize;
    let mut trailing = false;
    while count < cap {
        let Some(Cff2DrawOp::Curve([dx1, dy1, _, _, dx3, dy3])) = ops.get(start + count).copied()
        else {
            break;
        };
        let horiz = start_horiz ^ (count % 2 == 1);
        if horiz {
            if !dy1.is_all_zero() {
                break;
            }
            count += 1;
            if !dx3.is_all_zero() {
                trailing = true;
                break;
            }
        } else {
            if !dx1.is_all_zero() {
                break;
            }
            count += 1;
            if !dy3.is_all_zero() {
                trailing = true;
                break;
            }
        }
    }
    (count, trailing)
}

fn cff2_measure_hh_vv(
    ops: &[Cff2DrawOp],
    start: usize,
    is_hh: bool,
    max_curves: usize,
) -> (usize, bool) {
    let cap = max_curves.min(11);
    if cap == 0 {
        return (0, false);
    }
    let Some(Cff2DrawOp::Curve([dx1, dy1, _, _, dx3, dy3])) = ops.get(start).copied() else {
        return (0, false);
    };
    let (leading_odd, first_ok) = if is_hh {
        (!dy1.is_all_zero(), dy3.is_all_zero())
    } else {
        (!dx1.is_all_zero(), dx3.is_all_zero())
    };
    if !first_ok {
        return (0, false);
    }
    let mut count = 1usize;
    while count < cap {
        let Some(Cff2DrawOp::Curve([cdx1, cdy1, _, _, cdx3, cdy3])) =
            ops.get(start + count).copied()
        else {
            break;
        };
        let ok = if is_hh {
            cdy1.is_all_zero() && cdy3.is_all_zero()
        } else {
            cdx1.is_all_zero() && cdx3.is_all_zero()
        };
        if ok {
            count += 1;
        } else {
            break;
        }
    }
    (count, leading_odd)
}

#[derive(Debug, Clone, Copy)]
enum Cff2CurveRunKind {
    Hv { count: usize, trailing: bool },
    Vh { count: usize, trailing: bool },
    Hh { count: usize, leading_odd: bool },
    Vv { count: usize, leading_odd: bool },
}

impl Cff2CurveRunKind {
    #[inline]
    fn count(self) -> usize {
        match self {
            Self::Hv { count, .. }
            | Self::Vh { count, .. }
            | Self::Hh { count, .. }
            | Self::Vv { count, .. } => count,
        }
    }

    #[inline]
    fn has_extra(self) -> bool {
        match self {
            Self::Hv { trailing, .. } | Self::Vh { trailing, .. } => trailing,
            Self::Hh { leading_odd, .. } | Self::Vv { leading_odd, .. } => leading_odd,
        }
    }

    #[inline]
    fn saved_args(self) -> usize {
        self.count() * 2 - usize::from(self.has_extra())
    }
}

fn cff2_pick_best_curve_chain(
    ops: &[Cff2DrawOp],
    start: usize,
    allow_single_5arg: bool,
    max_args: usize,
) -> Option<Cff2CurveRunKind> {
    let max_curves = max_args.saturating_sub(1) / 4;
    if max_curves == 0 {
        return None;
    }
    let (hv_c, hv_t) = cff2_measure_hv_vh(ops, start, true, max_curves);
    let (vh_c, vh_t) = cff2_measure_hv_vh(ops, start, false, max_curves);
    let (hh_c, hh_o) = cff2_measure_hh_vv(ops, start, true, max_curves);
    let (vv_c, vv_o) = cff2_measure_hh_vv(ops, start, false, max_curves);

    let candidates = [
        Cff2CurveRunKind::Hv {
            count: hv_c,
            trailing: hv_t,
        },
        Cff2CurveRunKind::Vh {
            count: vh_c,
            trailing: vh_t,
        },
        Cff2CurveRunKind::Hh {
            count: hh_c,
            leading_odd: hh_o,
        },
        Cff2CurveRunKind::Vv {
            count: vv_c,
            leading_odd: vv_o,
        },
    ];

    let mut best: Option<Cff2CurveRunKind> = None;
    for cand in candidates {
        if cand.count() == 0 {
            continue;
        }
        let saved = cand.saved_args();
        if saved < 2 && (!allow_single_5arg || matches!(ops.get(start + 1), Some(Cff2DrawOp::Curve(..))))
        {
            continue;
        }
        let replace = match best {
            None => true,
            Some(prev) => {
                (saved, !cand.has_extra(), cand.count())
                    > (prev.saved_args(), !prev.has_extra(), prev.count())
            }
        };
        if replace {
            best = Some(cand);
        }
    }
    best
}

pub(crate) fn encode_cff2_draw_ops(ops: &[Cff2DrawOp], num_regions: usize, out: &mut Vec<u8>) {
    let max_args = (480 / (num_regions + 1)).clamp(6, 48);
    let mut args_buf: Vec<BlendedVal> = Vec::with_capacity(max_args);

    let mut i = 0usize;
    while i < ops.len() {
        match ops[i] {
            Cff2DrawOp::MoveTo(dx, dy) => {
                if dy.is_all_zero() && !dx.is_all_zero() {
                    emit_blended_args(out, &[dx]);
                    out.push(22); // hmoveto
                } else if dx.is_all_zero() && !dy.is_all_zero() {
                    emit_blended_args(out, &[dy]);
                    out.push(4); // vmoveto
                } else {
                    emit_blended_args(out, &[dx, dy]);
                    out.push(21); // rmoveto
                }
                i += 1;
            }
            Cff2DrawOp::Line(dx0, dy0) => {
                let hv_len = cff2_hv_line_run_len(ops, i, max_args);
                if hv_len >= 2
                    || (hv_len == 1 && !matches!(ops.get(i + 1), Some(Cff2DrawOp::Line(..))))
                {
                    let start_horiz = dy0.is_all_zero();
                    args_buf.clear();
                    for step in 0..hv_len {
                        if let Cff2DrawOp::Line(dx, dy) = ops[i + step] {
                            args_buf.push(if start_horiz ^ (step % 2 == 1) { dx } else { dy });
                        }
                    }
                    emit_blended_args(out, &args_buf);
                    out.push(if start_horiz { 6 } else { 7 }); // hlineto / vlineto
                    i += hv_len;
                } else {
                    let max_lines = (max_args / 2).min(23);
                    let mut end = i + 1;
                    let max_end = (i + max_lines).min(ops.len());
                    while end < max_end && matches!(ops[end], Cff2DrawOp::Line(..)) {
                        if cff2_hv_line_run_len(ops, end, max_args) >= 2 {
                            break;
                        }
                        end += 1;
                    }
                    let count = end - i;
                    if count == 1 && dy0.is_all_zero() {
                        emit_blended_args(out, &[dx0]);
                        out.push(6); // hlineto
                        i += 1;
                    } else if count == 1 && dx0.is_all_zero() {
                        emit_blended_args(out, &[dy0]);
                        out.push(7); // vlineto
                        i += 1;
                    } else {
                        args_buf.clear();
                        for seg in &ops[i..end] {
                            if let Cff2DrawOp::Line(dx, dy) = *seg {
                                args_buf.push(dx);
                                args_buf.push(dy);
                            }
                        }
                        if count <= 20
                            && args_buf.len() + 6 <= max_args
                            && let Some(Cff2DrawOp::Curve(cargs)) = ops.get(end).copied()
                            && cff2_pick_best_curve_chain(ops, end, true, max_args).is_none()
                        {
                            args_buf.extend_from_slice(&cargs);
                            emit_blended_args(out, &args_buf);
                            out.push(25); // rlinecurve
                            i = end + 1;
                        } else {
                            emit_blended_args(out, &args_buf);
                            out.push(5); // rlineto
                            i = end;
                        }
                    }
                }
            }
            Cff2DrawOp::Curve(..) => {
                if let Some(kind) = cff2_pick_best_curve_chain(ops, i, true, max_args) {
                    args_buf.clear();
                    match kind {
                        Cff2CurveRunKind::Hv { count, trailing } => {
                            for k in 0..count {
                                if let Cff2DrawOp::Curve([dx1, dy1, dx2, dy2, dx3, dy3]) =
                                    ops[i + k]
                                {
                                    let is_last_trailing = trailing && (k + 1 == count);
                                    if k % 2 == 0 {
                                        args_buf.push(dx1);
                                        args_buf.push(dx2);
                                        args_buf.push(dy2);
                                        args_buf.push(dy3);
                                        if is_last_trailing {
                                            args_buf.push(dx3);
                                        }
                                    } else {
                                        args_buf.push(dy1);
                                        args_buf.push(dx2);
                                        args_buf.push(dy2);
                                        args_buf.push(dx3);
                                        if is_last_trailing {
                                            args_buf.push(dy3);
                                        }
                                    }
                                }
                            }
                            emit_blended_args(out, &args_buf);
                            out.push(31); // hvcurveto
                            i += count;
                        }
                        Cff2CurveRunKind::Vh { count, trailing } => {
                            for k in 0..count {
                                if let Cff2DrawOp::Curve([dx1, dy1, dx2, dy2, dx3, dy3]) =
                                    ops[i + k]
                                {
                                    let is_last_trailing = trailing && (k + 1 == count);
                                    if k % 2 == 0 {
                                        args_buf.push(dy1);
                                        args_buf.push(dx2);
                                        args_buf.push(dy2);
                                        args_buf.push(dx3);
                                        if is_last_trailing {
                                            args_buf.push(dy3);
                                        }
                                    } else {
                                        args_buf.push(dx1);
                                        args_buf.push(dx2);
                                        args_buf.push(dy2);
                                        args_buf.push(dy3);
                                        if is_last_trailing {
                                            args_buf.push(dx3);
                                        }
                                    }
                                }
                            }
                            emit_blended_args(out, &args_buf);
                            out.push(30); // vhcurveto
                            i += count;
                        }
                        Cff2CurveRunKind::Hh { count, leading_odd } => {
                            if leading_odd
                                && let Cff2DrawOp::Curve([_, dy1, ..]) = ops[i]
                            {
                                args_buf.push(dy1);
                            }
                            for k in 0..count {
                                if let Cff2DrawOp::Curve([dx1, _, dx2, dy2, dx3, _]) = ops[i + k] {
                                    args_buf.push(dx1);
                                    args_buf.push(dx2);
                                    args_buf.push(dy2);
                                    args_buf.push(dx3);
                                }
                            }
                            emit_blended_args(out, &args_buf);
                            out.push(27); // hhcurveto
                            i += count;
                        }
                        Cff2CurveRunKind::Vv { count, leading_odd } => {
                            if leading_odd
                                && let Cff2DrawOp::Curve([dx1, ..]) = ops[i]
                            {
                                args_buf.push(dx1);
                            }
                            for k in 0..count {
                                if let Cff2DrawOp::Curve([_, dy1, dx2, dy2, _, dy3]) = ops[i + k] {
                                    args_buf.push(dy1);
                                    args_buf.push(dx2);
                                    args_buf.push(dy2);
                                    args_buf.push(dy3);
                                }
                            }
                            emit_blended_args(out, &args_buf);
                            out.push(26); // vvcurveto
                            i += count;
                        }
                    }
                } else {
                    let max_curves = (max_args / 6).clamp(1, 7);
                    let mut end = i + 1;
                    let max_end = (i + max_curves).min(ops.len());
                    while end < max_end && matches!(ops[end], Cff2DrawOp::Curve(..)) {
                        if cff2_pick_best_curve_chain(ops, end, false, max_args).is_some() {
                            break;
                        }
                        end += 1;
                    }
                    args_buf.clear();
                    for seg in &ops[i..end] {
                        if let Cff2DrawOp::Curve(cargs) = *seg {
                            args_buf.extend_from_slice(&cargs);
                        }
                    }
                    if args_buf.len() + 2 <= max_args
                        && let Some(Cff2DrawOp::Line(dx, dy)) = ops.get(end).copied()
                        && !matches!(ops.get(end + 1), Some(Cff2DrawOp::Line(..)))
                        && (!dx.is_all_zero() && !dy.is_all_zero())
                    {
                        args_buf.push(dx);
                        args_buf.push(dy);
                        emit_blended_args(out, &args_buf);
                        out.push(24); // rcurveline
                        i = end + 1;
                    } else {
                        emit_blended_args(out, &args_buf);
                        out.push(8); // rrcurveto
                        i = end;
                    }
                }
            }
        }
    }
}

/// Extract synchronized multi-master CFF2 drawing operations (with optional synced contour
/// simplification, hygiene, and adaptive 2/3-region encoding), default-master bounding box, and
/// `vsindex` (`0` = default 2-region `[Light, Bold]` or legacy table, `1` = exact 3-region `[Light, Med, Bold]`).
pub(crate) fn extract_cff2_glyph_ops(
    name: &str,
    master_paths: &[BezPath],
    metrics: &FontMetrics,
    spec: &VariableFontSpec,
    simplify: bool,
) -> Result<(Vec<Cff2DrawOp>, Option<Bbox>, u8), FontBuildError> {
    if spec.regions.len() > MAX_INLINE_REGIONS {
        return Err(FontBuildError::Build(format!(
            "CFF2 supports at most {MAX_INLINE_REGIONS} variation regions (got {})",
            spec.regions.len()
        )));
    }
    let m_count = master_paths.len();
    let def_idx = spec.default_master_index;
    if m_count == 0 || master_paths[def_idx].elements().is_empty() {
        return Ok((Vec::new(), None, 0));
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

    // Collect synchronized PostScript-winding QuantContours across all masters.
    let mut synced_contours: Vec<Vec<QuantContour>> =
        (0..m_count).map(|_| Vec::new()).collect();
    let mut def_bez = BezPath::new();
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

        let mut ps_subs: Vec<BezPath> = Vec::with_capacity(m_count);
        for els in els_by_m.iter_mut() {
            let mut sub = BezPath::new();
            for el in els.iter() {
                sub.push(*el);
            }
            sub.close_path();
            els.clear();
            ps_subs.push(sub.reverse_subpaths());
        }

        if simplify {
            ps_subs = simplify_em_subpaths_synced(&ps_subs, metrics.units_per_em);
        }

        let ps_len = ps_subs[def_idx].elements().len();
        if ps_len < 3 || ps_subs.iter().any(|s| s.elements().len() != ps_len) {
            return Ok(());
        }

        let mut start_ips: Vec<Option<IPoint>> = vec![None; m_count];
        let mut q_cur = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut q_segs: Vec<Vec<QuantSeg>> = vec![Vec::with_capacity(ps_len); m_count];

        let mut ip_buf = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut c1_buf = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut c2_buf = vec![IPoint { x: 0, y: 0 }; m_count];

        for idx in 0..ps_len {
            match ps_subs[def_idx].elements()[idx] {
                PathEl::MoveTo(_) => {
                    for m in 0..m_count {
                        let PathEl::MoveTo(p) = ps_subs[m].elements()[idx] else {
                            return Ok(());
                        };
                        let ip = round_pt(name, p)?;
                        start_ips[m] = Some(ip);
                        q_cur[m] = ip;
                    }
                }
                PathEl::LineTo(_) => {
                    for m in 0..m_count {
                        let PathEl::LineTo(p) = ps_subs[m].elements()[idx] else {
                            return Ok(());
                        };
                        ip_buf[m] = round_pt(name, p)?;
                    }
                    if !(0..m_count).all(|m| ip_buf[m] == q_cur[m]) {
                        for m in 0..m_count {
                            q_segs[m].push(QuantSeg::Line(ip_buf[m]));
                            q_cur[m] = ip_buf[m];
                        }
                    }
                }
                PathEl::CurveTo(..) => {
                    for m in 0..m_count {
                        let PathEl::CurveTo(c1, c2, p3) = ps_subs[m].elements()[idx] else {
                            return Ok(());
                        };
                        c1_buf[m] = round_pt(name, c1)?;
                        c2_buf[m] = round_pt(name, c2)?;
                        ip_buf[m] = round_pt(name, p3)?;
                    }
                    if !(0..m_count)
                        .all(|m| c1_buf[m] == q_cur[m] && c2_buf[m] == q_cur[m] && ip_buf[m] == q_cur[m])
                    {
                        for m in 0..m_count {
                            q_segs[m].push(QuantSeg::Curve(c1_buf[m], c2_buf[m], ip_buf[m]));
                            q_cur[m] = ip_buf[m];
                        }
                    }
                }
                PathEl::QuadTo(..) => {
                    for m in 0..m_count {
                        let PathEl::QuadTo(q1, q2) = ps_subs[m].elements()[idx] else {
                            return Ok(());
                        };
                        let p0 = Point::new(f64::from(q_cur[m].x), f64::from(q_cur[m].y));
                        let c1 = p0 + (2.0 / 3.0) * (q1 - p0);
                        let c2 = q2 + (2.0 / 3.0) * (q1 - q2);
                        c1_buf[m] = round_pt(name, c1)?;
                        c2_buf[m] = round_pt(name, c2)?;
                        ip_buf[m] = round_pt(name, q2)?;
                    }
                    if !(0..m_count)
                        .all(|m| c1_buf[m] == q_cur[m] && c2_buf[m] == q_cur[m] && ip_buf[m] == q_cur[m])
                    {
                        for m in 0..m_count {
                            q_segs[m].push(QuantSeg::Curve(c1_buf[m], c2_buf[m], ip_buf[m]));
                            q_cur[m] = ip_buf[m];
                        }
                    }
                }
                PathEl::ClosePath => {}
            }
        }

        if start_ips.iter().any(Option::is_none) {
            return Ok(());
        }
        let mut q_contours: Vec<QuantContour> = start_ips
            .into_iter()
            .zip(q_segs)
            .map(|(st, segs)| QuantContour {
                start: st.unwrap(),
                segs,
            })
            .collect();

        // Strip trailing Line returning to contour start only when true across ALL masters.
        while !q_contours[0].segs.is_empty()
            && q_contours
                .iter()
                .all(|qc| matches!(qc.segs.last(), Some(QuantSeg::Line(p)) if *p == qc.start))
        {
            for qc in &mut q_contours {
                qc.segs.pop();
            }
        }

        if simplify {
            hygiene_quant_contours_synced(&mut q_contours, def_idx, metrics.units_per_em);
        }

        if q_contours[def_idx].segs.is_empty() {
            return Ok(());
        }

        let mut rounded_sub = BezPath::new();
        let def_qc = &q_contours[def_idx];
        rounded_sub.move_to(Point::new(f64::from(def_qc.start.x), f64::from(def_qc.start.y)));
        for &seg in &def_qc.segs {
            match seg {
                QuantSeg::Line(p) => rounded_sub.line_to(Point::new(f64::from(p.x), f64::from(p.y))),
                QuantSeg::Curve(c1, c2, p3) => rounded_sub.curve_to(
                    Point::new(f64::from(c1.x), f64::from(c1.y)),
                    Point::new(f64::from(c2.x), f64::from(c2.y)),
                    Point::new(f64::from(p3.x), f64::from(p3.y)),
                ),
            }
        }
        rounded_sub.close_path();
        if rounded_sub.area().abs() < 0.5 {
            return Ok(());
        }

        for el in rounded_sub.elements() {
            def_bez.push(*el);
        }
        for (m, qc) in q_contours.into_iter().enumerate() {
            synced_contours[m].push(qc);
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
        return Ok((Vec::new(), None, 0));
    }

    let bb = def_bez.bounding_box();
    let font_bbox = Some(Bbox {
        x_min: bb.x0.floor().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_min: bb.y0.floor().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        x_max: bb.x1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_max: bb.y1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
    });

    if simplify && synced_contours[def_idx].len() > 1 {
        let order = compute_contour_order(&synced_contours[def_idx], None, None);
        for m_contours in &mut synced_contours {
            let mut slots: Vec<Option<QuantContour>> =
                m_contours.drain(..).map(Some).collect();
            for &idx in &order {
                m_contours.push(slots[idx].take().expect("valid contour permutation"));
            }
        }
    }

    let mut ops: Vec<Cff2DrawOp> = Vec::with_capacity(64);
    let n_contours = synced_contours[def_idx].len();

    if simplify && let Some((m_light, m_med, m_bold, peak)) = detect_adaptive_3region_wght(spec) {
        let peak_f = f64::from(peak);
        let mut max_med_err = 0.0f64;
        let mut check_pt = |c_idx: usize, s_opt: Option<usize>, pt_idx: usize| {
            let pt = |m: usize| -> IPoint {
                match s_opt {
                    None => synced_contours[m][c_idx].start,
                    Some(s_idx) => match synced_contours[m][c_idx].segs[s_idx] {
                        QuantSeg::Line(p) => p,
                        QuantSeg::Curve(c1, c2, p3) => match pt_idx {
                            0 => c1,
                            1 => c2,
                            _ => p3,
                        },
                    },
                }
            };
            let pd = pt(def_idx);
            let pm = pt(m_med);
            let pb = pt(m_bold);
            let ex = (f64::from(pm.x) - f64::from(pd.x)
                - peak_f * (f64::from(pb.x) - f64::from(pd.x)))
            .abs();
            let ey = (f64::from(pm.y) - f64::from(pd.y)
                - peak_f * (f64::from(pb.y) - f64::from(pd.y)))
            .abs();
            let weight = if s_opt.is_some()
                && matches!(synced_contours[def_idx][c_idx].segs[s_opt.unwrap()], QuantSeg::Curve(..))
                && pt_idx < 2
            {
                0.60
            } else {
                1.0
            };
            max_med_err = max_med_err.max(ex * weight).max(ey * weight);
        };

        for (c_idx, def_contour) in synced_contours[def_idx].iter().enumerate() {
            check_pt(c_idx, None, 0);
            for (s_idx, seg) in def_contour.segs.iter().enumerate() {
                match seg {
                    QuantSeg::Line(_) => check_pt(c_idx, Some(s_idx), 0),
                    QuantSeg::Curve(..) => {
                        check_pt(c_idx, Some(s_idx), 0);
                        check_pt(c_idx, Some(s_idx), 1);
                        check_pt(c_idx, Some(s_idx), 2);
                    }
                }
            }
        }

        let use_linear_2reg = max_med_err <= CFF2_ADAPTIVE_MED_TOL_EM;
        let vsindex: u8 = if use_linear_2reg { 0 } else { 1 };
        let nr: u8 = if use_linear_2reg { 2 } else { 3 };
        let mut cur_pt = vec![IPoint { x: 0, y: 0 }; m_count];
        let to_i16 = |v: i32, kind: &str| -> Result<i16, FontBuildError> {
            i16::try_from(v).map_err(|_| FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: format!("CFF2 {kind} {v} exceeds i16 range"),
            })
        };

        let mut step_point = |next_pts: &[IPoint]| -> Result<(BlendedVal, BlendedVal), FontBuildError> {
            let base_dx = i32::from(next_pts[def_idx].x) - i32::from(cur_pt[def_idx].x);
            let base_dy = i32::from(next_pts[def_idx].y) - i32::from(cur_pt[def_idx].y);
            let dl_dx = (i32::from(next_pts[m_light].x) - i32::from(cur_pt[m_light].x)) - base_dx;
            let dl_dy = (i32::from(next_pts[m_light].y) - i32::from(cur_pt[m_light].y)) - base_dy;
            let db_dx = (i32::from(next_pts[m_bold].x) - i32::from(cur_pt[m_bold].x)) - base_dx;
            let db_dy = (i32::from(next_pts[m_bold].y) - i32::from(cur_pt[m_bold].y)) - base_dy;

            let (dx_deltas, dy_deltas) = if use_linear_2reg {
                (
                    [to_i16(dl_dx, "light dx")?, to_i16(db_dx, "bold dx")?, 0, 0],
                    [to_i16(dl_dy, "light dy")?, to_i16(db_dy, "bold dy")?, 0, 0],
                )
            } else {
                let dm_dx = (i32::from(next_pts[m_med].x) - i32::from(cur_pt[m_med].x)) - base_dx;
                let dm_dy = (i32::from(next_pts[m_med].y) - i32::from(cur_pt[m_med].y)) - base_dy;
                (
                    [
                        to_i16(dl_dx, "light dx")?,
                        to_i16(dm_dx, "med dx")?,
                        to_i16(db_dx, "bold dx")?,
                        0,
                    ],
                    [
                        to_i16(dl_dy, "light dy")?,
                        to_i16(dm_dy, "med dy")?,
                        to_i16(db_dy, "bold dy")?,
                        0,
                    ],
                )
            };

            cur_pt.copy_from_slice(next_pts);

            let bx = BlendedVal {
                base: to_i16(base_dx, "base dx")?,
                deltas: dx_deltas,
                num_regions: nr,
            };
            let by = BlendedVal {
                base: to_i16(base_dy, "base dy")?,
                deltas: dy_deltas,
                num_regions: nr,
            };
            Ok((bx, by))
        };

        let mut pt_buf = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut c1_buf = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut c2_buf = vec![IPoint { x: 0, y: 0 }; m_count];
        let mut p3_buf = vec![IPoint { x: 0, y: 0 }; m_count];

        for c_idx in 0..n_contours {
            for m in 0..m_count {
                pt_buf[m] = synced_contours[m][c_idx].start;
            }
            let (bx, by) = step_point(&pt_buf)?;
            ops.push(Cff2DrawOp::MoveTo(bx, by));

            let seg_count = synced_contours[def_idx][c_idx].segs.len();
            for s_idx in 0..seg_count {
                match synced_contours[def_idx][c_idx].segs[s_idx] {
                    QuantSeg::Line(_) => {
                        for m in 0..m_count {
                            let QuantSeg::Line(p) = synced_contours[m][c_idx].segs[s_idx] else {
                                unreachable!();
                            };
                            pt_buf[m] = p;
                        }
                        let (bx, by) = step_point(&pt_buf)?;
                        if !(bx.is_all_zero() && by.is_all_zero()) {
                            ops.push(Cff2DrawOp::Line(bx, by));
                        }
                    }
                    QuantSeg::Curve(..) => {
                        for m in 0..m_count {
                            let QuantSeg::Curve(c1, c2, p3) = synced_contours[m][c_idx].segs[s_idx]
                            else {
                                unreachable!();
                            };
                            c1_buf[m] = c1;
                            c2_buf[m] = c2;
                            p3_buf[m] = p3;
                        }
                        let (dx1, dy1) = step_point(&c1_buf)?;
                        let (dx2, dy2) = step_point(&c2_buf)?;
                        let (dx3, dy3) = step_point(&p3_buf)?;
                        let c_args = [dx1, dy1, dx2, dy2, dx3, dy3];
                        if !c_args.iter().all(BlendedVal::is_all_zero) {
                            ops.push(Cff2DrawOp::Curve(c_args));
                        }
                    }
                }
            }
        }

        return Ok((ops, font_bbox, vsindex));
    }

    // Legacy / non-adaptive path: lower synchronized QuantContours directly from `spec.regions`.
    let mut cur = vec![IPoint { x: 0, y: 0 }; m_count];
    let mut buf_x = vec![0i32; m_count];
    let mut buf_y = vec![0i32; m_count];
    let mut buf_c = vec![[0i32; 6]; m_count];
    let mut buf_coord = vec![0i32; m_count];

    for c_idx in 0..n_contours {
        for m in 0..m_count {
            let p = synced_contours[m][c_idx].start;
            buf_x[m] = i32::from(p.x) - i32::from(cur[m].x);
            buf_y[m] = i32::from(p.y) - i32::from(cur[m].y);
            cur[m] = p;
        }
        let bx = BlendedVal::from_master_vals(name, &buf_x, def_idx, spec)?;
        let by = BlendedVal::from_master_vals(name, &buf_y, def_idx, spec)?;
        ops.push(Cff2DrawOp::MoveTo(bx, by));

        let seg_count = synced_contours[def_idx][c_idx].segs.len();
        for s_idx in 0..seg_count {
            match synced_contours[def_idx][c_idx].segs[s_idx] {
                QuantSeg::Line(_) => {
                    for m in 0..m_count {
                        let QuantSeg::Line(p) = synced_contours[m][c_idx].segs[s_idx] else {
                            unreachable!();
                        };
                        buf_x[m] = i32::from(p.x) - i32::from(cur[m].x);
                        buf_y[m] = i32::from(p.y) - i32::from(cur[m].y);
                        cur[m] = p;
                    }
                    let bx = BlendedVal::from_master_vals(name, &buf_x, def_idx, spec)?;
                    let by = BlendedVal::from_master_vals(name, &buf_y, def_idx, spec)?;
                    if !(bx.is_all_zero() && by.is_all_zero()) {
                        ops.push(Cff2DrawOp::Line(bx, by));
                    }
                }
                QuantSeg::Curve(..) => {
                    for m in 0..m_count {
                        let QuantSeg::Curve(c1, c2, p3) = synced_contours[m][c_idx].segs[s_idx]
                        else {
                            unreachable!();
                        };
                        buf_c[m][0] = i32::from(c1.x) - i32::from(cur[m].x);
                        buf_c[m][1] = i32::from(c1.y) - i32::from(cur[m].y);
                        buf_c[m][2] = i32::from(c2.x) - i32::from(c1.x);
                        buf_c[m][3] = i32::from(c2.y) - i32::from(c1.y);
                        buf_c[m][4] = i32::from(p3.x) - i32::from(c2.x);
                        buf_c[m][5] = i32::from(p3.y) - i32::from(c2.y);
                        cur[m] = p3;
                    }
                    let zero_val = BlendedVal {
                        base: 0,
                        deltas: [0; MAX_INLINE_REGIONS],
                        num_regions: spec.regions.len() as u8,
                    };
                    let mut c_args = [zero_val; 6];
                    for coord_idx in 0..6 {
                        for m in 0..m_count {
                            buf_coord[m] = buf_c[m][coord_idx];
                        }
                        c_args[coord_idx] =
                            BlendedVal::from_master_vals(name, &buf_coord, def_idx, spec)?;
                    }
                    if !c_args.iter().all(BlendedVal::is_all_zero) {
                        ops.push(Cff2DrawOp::Curve(c_args));
                    }
                }
            }
        }
    }

    Ok((ops, font_bbox, 0))
}

/// Encode synchronized multi-master KAGE `BezPath`s into a single CFF2 CharString (cubic curves,
/// y-up EM coords, PostScript CCW outer winding, zero glyph-width operand, no `endchar`)
/// plus the quantized default-master bounding box.
#[cfg(test)]
pub(crate) fn encode_cff2_charstring(
    name: &str,
    master_paths: &[BezPath],
    metrics: &FontMetrics,
    spec: &VariableFontSpec,
) -> Result<(Vec<u8>, Option<Bbox>), FontBuildError> {
    let (ops, bbox, _vs) = extract_cff2_glyph_ops(name, master_paths, metrics, spec, false)?;
    let mut cs = Vec::with_capacity(256);
    encode_cff2_draw_ops(&ops, spec.regions.len(), &mut cs);
    Ok((cs, bbox))
}

fn build_cff2_private_dict(
    private_hints: Option<&CffPrivateHintParams>,
    local_subrs: &[Vec<u8>],
) -> (Vec<u8>, Vec<u8>) {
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

    if local_subrs.is_empty() {
        return (pdict, Vec::new());
    }

    let lsubr_refs: Vec<&[u8]> = local_subrs.iter().map(Vec::as_slice).collect();
    let lsubrs_index = encode_cff2_index(&lsubr_refs);

    // Solve exact Private DICT self-relative offset to the immediately-following LocalSubrs INDEX.
    let base_len = pdict.len();
    let mut off = base_len;
    loop {
        let mut tmp = Vec::with_capacity(6);
        push_dict_int_compact(&mut tmp, off as i32);
        tmp.push(19); // Subrs
        let new_off = base_len + tmp.len();
        if new_off == off {
            pdict.extend_from_slice(&tmp);
            break;
        }
        off = new_off;
    }

    (pdict, lsubrs_index)
}

fn build_cff2_table(
    charstrings: &[Vec<u8>],
    glyph_fds: &[u8],
    global_subrs: &[Vec<u8>],
    private_entries: &[(Vec<u8>, Vec<u8>)],
    metrics: &FontMetrics,
    spec: &VariableFontSpec,
    adaptive_peak: Option<f32>,
) -> Result<Vec<u8>, FontBuildError> {
    let ivs = if let Some(peak) = adaptive_peak {
        let regions = vec![
            VariationRegion::new(vec![RegionAxisCoordinates::new(
                F2Dot14::from_f32(-1.0),
                F2Dot14::from_f32(-1.0),
                F2Dot14::from_f32(0.0),
            )]),
            VariationRegion::new(vec![RegionAxisCoordinates::new(
                F2Dot14::from_f32(0.0),
                F2Dot14::from_f32(1.0),
                F2Dot14::from_f32(1.0),
            )]),
            VariationRegion::new(vec![RegionAxisCoordinates::new(
                F2Dot14::from_f32(0.0),
                F2Dot14::from_f32(peak),
                F2Dot14::from_f32(1.0),
            )]),
            VariationRegion::new(vec![RegionAxisCoordinates::new(
                F2Dot14::from_f32(peak),
                F2Dot14::from_f32(1.0),
                F2Dot14::from_f32(1.0),
            )]),
        ];
        ItemVariationStore::new(
            VariationRegionList::new(1, regions),
            vec![
                Some(ItemVariationData::new(0, 0, vec![0, 1], Vec::new())),
                Some(ItemVariationData::new(0, 0, vec![0, 2, 3], Vec::new())),
            ],
        )
    } else {
        let region_tuples = spec.region_tuples();
        let region_indices: Vec<u16> = (0..region_tuples.len() as u16).collect();
        ItemVariationStore::new(
            VariationRegionList::new(1, region_tuples),
            vec![Some(ItemVariationData::new(0, 0, region_indices, Vec::new()))],
        )
    };
    let ivs_bytes = write_fonts::dump_table(&ivs)
        .map_err(|e| FontBuildError::Build(format!("CFF2 ItemVariationStore: {e}")))?;
    let ivs_len_u16 = u16::try_from(ivs_bytes.len())
        .map_err(|_| FontBuildError::Build("CFF2 vstore exceeds u16 length".into()))?;
    let mut vstore_blob = Vec::with_capacity(2 + ivs_bytes.len());
    vstore_blob.extend_from_slice(&ivs_len_u16.to_be_bytes());
    vstore_blob.extend_from_slice(&ivs_bytes);

    let gsubr_refs: Vec<&[u8]> = global_subrs.iter().map(Vec::as_slice).collect();
    let global_subrs_index = encode_cff2_index(&gsubr_refs);
    let use_fd_select = private_entries.len() > 1;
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
        let fds: Vec<Vec<u8>> = private_entries
            .iter()
            .zip(private_offs)
            .map(|((pdict, _lsubrs), &poff)| {
                let mut fd = Vec::with_capacity(12);
                // FDArray Private entry encodes Private DICT size ONLY (excluding trailing LocalSubrs INDEX).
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
    let zero_priv_offs = vec![0i32; private_entries.len()];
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

    let mut private_offs = Vec::with_capacity(private_entries.len());
    for (pdict, lsubrs) in private_entries {
        private_offs.push(cursor as i32);
        cursor += pdict.len() + lsubrs.len();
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
    for (pdict, lsubrs) in private_entries {
        out.extend_from_slice(pdict);
        out.extend_from_slice(lsubrs);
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
    if spec.regions.len() > MAX_INLINE_REGIONS {
        return Err(FontBuildError::Build(format!(
            "CFF2 supports at most {MAX_INLINE_REGIONS} variation regions (got {})",
            spec.regions.len()
        )));
    }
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
    let simplify = options.cff_simplify;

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

    let adaptive_peak = if simplify {
        detect_adaptive_3region_wght(spec).map(|(_, _, _, pk)| pk)
    } else {
        None
    };
    let vs_num_regions: Vec<usize> = if adaptive_peak.is_some() {
        vec![2, 3]
    } else {
        vec![spec.regions.len()]
    };

    let notdef_paths = vec![notdef_kage_path(); m_count];
    let (notdef_ops, notdef_bbox, notdef_vs) =
        extract_cff2_glyph_ops(".notdef", &notdef_paths, m, spec, simplify)?;

    #[cfg(feature = "parallel")]
    let built_entries: Vec<(Vec<Cff2DrawOp>, Option<Bbox>, u8, u8)> = {
        use rayon::prelude::*;
        entries
            .par_iter()
            .zip(entry_kinds.par_iter())
            .map(|(entry, &kind)| {
                let (ops, bb, vs) = extract_cff2_glyph_ops(
                    &entry.default_entry.name,
                    &entry.master_paths,
                    m,
                    spec,
                    simplify,
                )?;
                Ok((ops, bb, kind_to_fd_idx(kind), vs))
            })
            .collect::<Result<Vec<_>, FontBuildError>>()?
    };

    #[cfg(not(feature = "parallel"))]
    let built_entries: Vec<(Vec<Cff2DrawOp>, Option<Bbox>, u8, u8)> = entries
        .iter()
        .zip(entry_kinds.iter())
        .map(|(entry, &kind)| {
            let (ops, bb, vs) = extract_cff2_glyph_ops(
                &entry.default_entry.name,
                &entry.master_paths,
                m,
                spec,
                simplify,
            )?;
            Ok((ops, bb, kind_to_fd_idx(kind), vs))
        })
        .collect::<Result<Vec<_>, FontBuildError>>()?;

    let default_entries: Vec<_> = entries.iter().map(|e| e.default_entry.clone()).collect();
    let glyph_bboxes: Vec<Option<Bbox>> = built_entries.iter().map(|(_, bb, _, _)| *bb).collect();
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
    let mut all_ops: Vec<Vec<Cff2DrawOp>> = Vec::with_capacity(total_glyphs);
    all_ops.push(notdef_ops);
    let mut glyph_fds = Vec::with_capacity(total_glyphs);
    glyph_fds.push(0u8);
    let mut glyph_vsindex = Vec::with_capacity(total_glyphs);
    glyph_vsindex.push(notdef_vs);

    for (entry, (ops, _, fd_idx, vs)) in entries.iter().zip(built_entries) {
        all_ops.push(ops);
        glyph_fds.push(fd_idx);
        glyph_vsindex.push(vs);
        per_gid_advances.push(entry.master_advances.clone());
    }

    let (charstrings, global_subrs, local_subrs) = if options.cff_subroutinize {
        let res = subroutinize_cff2_charstrings(
            &all_ops,
            &glyph_fds,
            &glyph_vsindex,
            &vs_num_regions,
            active_kinds.len(),
        );
        drop(all_ops);
        (res.charstrings, res.global_subrs, res.local_subrs)
    } else {
        let encode_one = |ops: &[Cff2DrawOp], vs: u8| -> Vec<u8> {
            let nr = vs_num_regions[usize::from(vs)];
            let mut buf = Vec::with_capacity(128);
            if vs != 0 && !ops.is_empty() {
                push_t2_int(&mut buf, i32::from(vs));
                buf.push(VSINDEX_OP);
            }
            encode_cff2_draw_ops(ops, nr, &mut buf);
            buf
        };
        #[cfg(feature = "parallel")]
        let cs: Vec<Vec<u8>> = {
            use rayon::prelude::*;
            all_ops
                .par_iter()
                .zip(glyph_vsindex.par_iter())
                .map(|(ops, &vs)| encode_one(ops, vs))
                .collect()
        };
        #[cfg(not(feature = "parallel"))]
        let cs: Vec<Vec<u8>> = all_ops
            .iter()
            .zip(glyph_vsindex.iter())
            .map(|(ops, &vs)| encode_one(ops, vs))
            .collect();
        drop(all_ops);
        (cs, Vec::new(), vec![Vec::new(); active_kinds.len()])
    };

    // Calibrate CFF2 Private DICT hints from sampled default-master contours per FD.
    let mut private_entries: Vec<(Vec<u8>, Vec<u8>)> = Vec::with_capacity(active_kinds.len());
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
                simplify,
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
                    simplify,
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
            private_entries.push(build_cff2_private_dict(Some(&ph), &local_subrs[fd_idx]));
        }
    } else {
        for (fd_idx, _) in active_kinds.iter().enumerate() {
            private_entries.push(build_cff2_private_dict(None, &local_subrs[fd_idx]));
        }
    }

    let cff2_bytes = build_cff2_table(
        &charstrings,
        &glyph_fds,
        &global_subrs,
        &private_entries,
        m,
        spec,
        adaptive_peak,
    )?;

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

    fn bv(base: i16, deltas: [i16; 3]) -> BlendedVal {
        BlendedVal {
            base,
            deltas: [deltas[0], deltas[1], deltas[2], 0],
            num_regions: 3,
        }
    }

    #[test]
    fn dp_selective_blend_omits_runs_of_zero_deltas() {
        let args = [
            bv(50, [10, -5, 15]),
            bv(20, [0, 0, 0]),
            bv(30, [0, 0, 0]),
            bv(-40, [8, 0, -4]),
        ];
        let mut opt = Vec::new();
        emit_blended_args(&mut opt, &args);
        // Naive all-blended: 4 bases + 12 deltas + 2 blend overhead = 18 bytes.
        // Optimal: blend(50) [1+3+2=6] + unblended(20,30) [2] + blend(-40) [1+3+2=6] = 14 bytes.
        assert_eq!(opt.len(), 14, "expected optimal 14 bytes, got {:?}", opt);
    }

    #[test]
    fn compact_cff2_uses_hv_hh_vv_ops_and_draws_cleanly() {
        let rect = |half_w: f64| {
            let mut p = BezPath::new();
            p.move_to((100.0 - half_w, 40.0));
            p.line_to((100.0 + half_w, 40.0));
            p.curve_to(
                (100.0 + half_w, 80.0),
                (100.0 + half_w, 120.0),
                (100.0 + half_w, 160.0),
            );
            p.line_to((100.0 - half_w, 160.0));
            p.close_path();
            p
        };
        let spec = VariableFontSpec::default_wght_300_700();
        let metrics = FontMetrics::cff_default();
        let master_paths = vec![rect(8.0), rect(12.0), rect(16.0), rect(24.0)];
        let (cs, bbox) = encode_cff2_charstring("test_rect", &master_paths, &metrics, &spec).unwrap();
        assert!(bbox.is_some());
        // Must contain compact H/V Type 2 opcodes (`hlineto`/`vlineto`/`vvcurveto`/`hvcurveto`/`vhcurveto`).
        assert!(
            cs.contains(&6) || cs.contains(&7) || cs.contains(&26) || cs.contains(&27) || cs.contains(&30) || cs.contains(&31),
            "expected compact H/V Type 2 opcodes in {:?}",
            cs
        );
    }

    #[test]
    fn adaptive_vsindex_0_and_1_evaluate_accurately_across_all_weights() {
        use skrifa::MetadataProvider;
        use skrifa::instance::{LocationRef, Size};
        use skrifa::outline::{DrawSettings, OutlinePen};

        #[derive(Default)]
        struct BboxAndPoints {
            pts: Vec<(u8, f32, f32)>,
        }
        impl OutlinePen for BboxAndPoints {
            fn move_to(&mut self, x: f32, y: f32) {
                self.pts.push((0, x, y));
            }
            fn line_to(&mut self, x: f32, y: f32) {
                self.pts.push((1, x, y));
            }
            fn quad_to(&mut self, _cx: f32, _cy: f32, x: f32, y: f32) {
                self.pts.push((2, x, y));
            }
            fn curve_to(&mut self, cx1: f32, cy1: f32, cx2: f32, cy2: f32, x: f32, y: f32) {
                self.pts.push((3, cx1, cy1));
                self.pts.push((4, cx2, cy2));
                self.pts.push((5, x, y));
            }
            fn close(&mut self) {}
        }

        // Two contours per glyph: contour 0 has a curve + line, contour 1 is a rectangle.
        let mk_shape = |half_w: f64| {
            let mut p = BezPath::new();
            // Contour 0 (curved right edge)
            p.move_to((60.0 - half_w, 30.0));
            p.line_to((60.0 + half_w, 30.0));
            p.curve_to(
                (60.0 + half_w + 10.0, 60.0),
                (60.0 + half_w + 10.0, 100.0),
                (60.0 + half_w, 130.0),
            );
            p.line_to((60.0 - half_w, 130.0));
            p.close_path();
            // Contour 1 (second contour to exercise MoveTo residual telescoping)
            p.move_to((150.0 - half_w, 40.0));
            p.line_to((150.0 + half_w, 40.0));
            p.line_to((150.0 + half_w, 160.0));
            p.line_to((150.0 - half_w, 160.0));
            p.close_path();
            p
        };

        let spec = VariableFontSpec::default_wght_300_700();
        let metrics = FontMetrics::cff_default();
        // peak = 0.40625 => linear half_w at Med = 20.0 + 0.40625*(30.0 - 20.0) = 24.0625
        let lin_paths = vec![mk_shape(10.0), mk_shape(20.0), mk_shape(24.0625), mk_shape(30.0)];
        let nl_paths = vec![mk_shape(10.0), mk_shape(20.0), mk_shape(35.0), mk_shape(30.0)];

        let entries = vec![
            VariableGlyphEntry {
                default_entry: crate::builder::GlyphEntry {
                    name: "g_lin".to_string(),
                    path: lin_paths[1].clone(),
                    codepoints: vec!['A'],
                    advance_width: Some(1000),
                    advance_height: Some(1000),
                    has_overlaps: Some(false),
                },
                master_paths: lin_paths,
                master_advances: vec![1000; 4],
            },
            VariableGlyphEntry {
                default_entry: crate::builder::GlyphEntry {
                    name: "g_nl".to_string(),
                    path: nl_paths[1].clone(),
                    codepoints: vec!['B'],
                    advance_width: Some(1000),
                    advance_height: Some(1000),
                    has_overlaps: Some(false),
                },
                master_paths: nl_paths,
                master_advances: vec![1000; 4],
            },
        ];

        for &subr in &[false, true] {
            let opts = FontBuildOptions {
                family_name: "AdaptiveVsTest".to_string(),
                metrics: metrics.clone(),
                cff_hinting: CffHinting::None,
                cff_simplify: true,
                cff_subroutinize: subr,
                ..FontBuildOptions::default()
            };
            let otf = build_variable_otf(&entries, &[], &opts, &spec).unwrap();
            let font = skrifa::FontRef::new(&otf).unwrap();
            let gid_nl = skrifa::GlyphId::new(2);
            let gid_lin = skrifa::GlyphId::new(1);

            let check_bounds = |gid: skrifa::GlyphId, w: f32, expected_hw: f32, tol: f32, label: &str| {
                let loc = font.axes().location([(Tag::new(b"wght"), w)]);
                let og = font.outline_glyphs().get(gid).unwrap();
                let mut pen = BboxAndPoints::default();
                og.draw(
                    DrawSettings::unhinted(Size::unscaled(), LocationRef::from(&loc)),
                    &mut pen,
                )
                .unwrap();
                let min_x = pen.pts.iter().map(|p| p.1).fold(f32::INFINITY, f32::min);
                let max_x = pen.pts.iter().map(|p| p.1).fold(f32::NEG_INFINITY, f32::max);
                // Contour 0 left edge: (60 - hw) * 5; Contour 1 right edge: (150 + hw) * 5.
                let exp_min_x = (60.0 - expected_hw) * 5.0;
                let exp_max_x = (150.0 + expected_hw) * 5.0;
                assert!(
                    (min_x - exp_min_x).abs() <= tol && (max_x - exp_max_x).abs() <= tol,
                    "{label} subr={subr} w={w}: got min_x={min_x:.3} max_x={max_x:.3}, expected {exp_min_x:.3}..{exp_max_x:.3} (tol={tol})"
                );
            };

            // Linear glyph (vsindex=0)
            check_bounds(gid_lin, 300.0, 10.0, 0.6, "lin");
            check_bounds(gid_lin, 400.0, 20.0, 0.1, "lin");
            check_bounds(gid_lin, 500.0, 24.0625, 1.0, "lin");
            check_bounds(gid_lin, 700.0, 30.0, 0.6, "lin");

            // Non-linear glyph (vsindex=1: exact [Light, Med, Bold])
            check_bounds(gid_nl, 300.0, 10.0, 0.1, "nl");
            check_bounds(gid_nl, 400.0, 20.0, 0.1, "nl");
            check_bounds(gid_nl, 500.0, 35.0, 0.1, "nl");
            check_bounds(gid_nl, 600.0, 32.5, 0.6, "nl");
            check_bounds(gid_nl, 700.0, 30.0, 0.1, "nl");
        }
    }
}
