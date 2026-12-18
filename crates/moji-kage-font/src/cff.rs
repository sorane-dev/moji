mod retrace;

use std::collections::HashMap;

use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use serde::{Deserialize, Serialize};
use write_fonts::tables::glyf::Bbox;

use crate::FontBuildError;

/// OpenType/CFF keyspace mode (`CID-keyed` vs `Name-keyed`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum CffKeying {
    /// Adobe-Identity-0 CID-keyed CFF1 with multi-FD Font DICTs and minimal String INDEX.
    #[default]
    Cid,
    /// Traditional Name-keyed CFF1 preserving per-glyph PostScript names (falls back to CID on SID overflow).
    Name,
}
use crate::cff_hint::{
    CffHinting, CffPrivateHintParams, CffStem, GlyphCffHints, compute_glyph_cff_hints,
};
use crate::cff_simplify::{compute_contour_order, hygiene_quant_contour, simplify_em_subpath};
use crate::metrics::FontMetrics;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum DrawOp {
    MoveTo(i16, i16),
    Line(i16, i16),
    Curve(i16, i16, i16, i16, i16, i16),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum CsItem {
    /// Non-subroutinizable bytes: stem declarations, cntrmask, hintmask, width-bearing ops, endchar.
    RawBarrier(Vec<u8>),
    /// Subroutinizable relative drawing operation (always post-width, never crossing hintmasks).
    Draw(DrawOp),
}

/// Built Type 2 CharString, geometric bounding box, and optional stem/mask stats for one CFF glyph.
#[derive(Debug, Clone, Default)]
pub struct CffGlyphData {
    pub charstring: Vec<u8>,
    pub bbox: Option<Bbox>,
    pub h_stem_widths: Vec<i16>,
    pub v_stem_widths: Vec<i16>,
    pub hint_stem_count: u16,
    pub hintmask_count: u16,
    pub cntrmask_count: u16,
    pub(crate) items: Vec<CsItem>,
    pub(crate) fd_index: u8,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct IPoint {
    pub x: i16,
    pub y: i16,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum QuantSeg {
    Line(IPoint),
    Curve(IPoint, IPoint, IPoint),
}

pub(crate) struct QuantContour {
    pub start: IPoint,
    pub segs: Vec<QuantSeg>,
}

#[inline]
pub(crate) fn is_finite_point(p: Point) -> bool {
    p.x.is_finite() && p.y.is_finite()
}

#[inline]
pub(crate) fn round_i16(name: &str, v: f64, axis: &str) -> Result<i16, FontBuildError> {
    if !v.is_finite() {
        return Err(FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: format!("non-finite {axis} coordinate"),
        });
    }
    let r = v.round();
    if r < f64::from(i16::MIN) || r > f64::from(i16::MAX) {
        return Err(FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: format!("{axis} coordinate {r} exceeds 16-bit CFF charstring range"),
        });
    }
    Ok(r as i16)
}

#[inline]
pub(crate) fn round_pt(name: &str, p: Point) -> Result<IPoint, FontBuildError> {
    Ok(IPoint {
        x: round_i16(name, p.x, "x")?,
        y: round_i16(name, p.y, "y")?,
    })
}

#[inline]
fn quant_seg_to_path_el(seg: QuantSeg) -> PathEl {
    match seg {
        QuantSeg::Line(p) => PathEl::LineTo(Point::new(f64::from(p.x), f64::from(p.y))),
        QuantSeg::Curve(c1, c2, p3) => PathEl::CurveTo(
            Point::new(f64::from(c1.x), f64::from(c1.y)),
            Point::new(f64::from(c2.x), f64::from(c2.y)),
            Point::new(f64::from(p3.x), f64::from(p3.y)),
        ),
    }
}

/// Convert a KAGE-space `BezPath` (cubic/quadratic/line, y-down) directly into an unhinted CFF
/// Type 2 CharString (cubic curves preserved, y-up EM coordinates, PostScript CCW outer /
/// CW hole winding) and its tight geometric bounding box.
pub fn bezpath_to_cff_glyph(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    advance_width: Option<u16>,
) -> Result<CffGlyphData, FontBuildError> {
    bezpath_to_cff_glyph_with_hinting(name, path, metrics, advance_width, CffHinting::None)
}

/// Convert a KAGE-space `BezPath` into a CFF Type 2 CharString with configurable hinting.
pub fn bezpath_to_cff_glyph_with_hinting(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    advance_width: Option<u16>,
    hinting: CffHinting,
) -> Result<CffGlyphData, FontBuildError> {
    bezpath_to_cff_glyph_configured(
        name,
        path,
        metrics,
        advance_width,
        metrics.default_advance_width,
        metrics.default_advance_width / 2,
        hinting,
        false,
        0,
    )
}

/// Convert a KAGE-space `BezPath` into structured Type 2 CharString items and encoded bytes
/// with configurable FD width reference, hinting, and EM-space contour simplification.
#[allow(clippy::too_many_arguments)]
pub fn bezpath_to_cff_glyph_configured(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    advance_width: Option<u16>,
    default_width_x: u16,
    nominal_width_x: u16,
    hinting: CffHinting,
    simplify: bool,
    fd_index: u8,
) -> Result<CffGlyphData, FontBuildError> {
    bezpath_to_cff_glyph_with_trim(
        name,
        path,
        metrics,
        advance_width,
        default_width_x,
        nominal_width_x,
        hinting,
        simplify,
        fd_index,
        false,
    )
}

fn reorder_contours_and_hints(
    contours: &mut Vec<QuantContour>,
    hints: Option<&mut GlyphCffHints>,
) {
    let n = contours.len();
    if n <= 1 {
        return;
    }
    let order = match hints.as_deref() {
        Some(h) if h.uses_masks && h.has_overlap && h.contour_masks.len() == n => {
            let mut exit_masks = h.contour_masks.clone();
            for (c_idx, exit_mask) in exit_masks.iter_mut().enumerate() {
                if let Some((_, ov_mask)) = h
                    .segment_mask_overrides
                    .iter()
                    .filter(|&(&(c, _), _)| c == c_idx)
                    .max_by_key(|&(&(_, seg), _)| seg)
                {
                    *exit_mask = ov_mask.clone();
                }
            }
            compute_contour_order(contours, Some(&h.contour_masks), Some(&exit_masks))
        }
        _ => compute_contour_order(contours, None, None),
    };

    let mut c_slots: Vec<Option<QuantContour>> = contours.drain(..).map(Some).collect();
    for &idx in &order {
        contours.push(c_slots[idx].take().expect("valid contour permutation"));
    }

    if let Some(h) = hints
        && h.contour_masks.len() == n
    {
        let mut m_slots: Vec<Option<Vec<u8>>> = h.contour_masks.drain(..).map(Some).collect();
        for &idx in &order {
            h.contour_masks
                .push(m_slots[idx].take().expect("valid mask permutation"));
        }
        if !h.segment_mask_overrides.is_empty() {
            let mut old_to_new = vec![0usize; n];
            for (new_idx, &old_idx) in order.iter().enumerate() {
                old_to_new[old_idx] = new_idx;
            }
            let old_overrides = std::mem::take(&mut h.segment_mask_overrides);
            for ((old_c, seg), mask) in old_overrides {
                let new_c = if old_c < n { old_to_new[old_c] } else { old_c };
                h.segment_mask_overrides.insert((new_c, seg), mask);
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn bezpath_to_cff_glyph_with_trim(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    advance_width: Option<u16>,
    default_width_x: u16,
    nominal_width_x: u16,
    hinting: CffHinting,
    simplify: bool,
    fd_index: u8,
    trim_retraces: bool,
) -> Result<CffGlyphData, FontBuildError> {
    let aw = advance_width.unwrap_or(default_width_x);
    let width_delta = if aw != default_width_x {
        Some(i32::from(aw) - i32::from(nominal_width_x))
    } else {
        None
    };

    let (mut contours, bbox) =
        quantize_em_contours(name, path, metrics, simplify, trim_retraces)?;
    if contours.is_empty() {
        let mut cs = Vec::with_capacity(4);
        if let Some(wd) = width_delta {
            push_t2_int(&mut cs, wd);
        }
        cs.push(14); // endchar
        return Ok(CffGlyphData {
            charstring: cs.clone(),
            bbox: None,
            items: vec![CsItem::RawBarrier(cs)],
            fd_index,
            ..Default::default()
        });
    }

    let mut hints = match hinting {
        CffHinting::None => None,
        CffHinting::Auto => Some(compute_glyph_cff_hints(&contours, metrics.units_per_em)),
    };
    if simplify && contours.len() > 1 {
        reorder_contours_and_hints(&mut contours, hints.as_mut());
    }
    let (items, hintmask_count, cntrmask_count) =
        encode_charstring_items(&contours, width_delta, hints.as_ref());
    let charstring = encode_items_to_charstring(&items);

    let (h_stem_widths, v_stem_widths, hint_stem_count) = if let Some(ref h) = hints {
        let total = (h.h_stems.len() + h.v_stems.len()).min(usize::from(u16::MAX)) as u16;
        (h.h_stem_widths.clone(), h.v_stem_widths.clone(), total)
    } else {
        (Vec::new(), Vec::new(), 0)
    };

    Ok(CffGlyphData {
        charstring,
        bbox,
        h_stem_widths,
        v_stem_widths,
        hint_stem_count,
        hintmask_count,
        cntrmask_count,
        items,
        fd_index,
    })
}

#[cfg(test)]
pub(crate) fn decode_quant_contours_for_test(
    path: &BezPath,
    metrics: &FontMetrics,
) -> Vec<QuantContour> {
    quantize_em_contours("test", path, metrics, false, false)
        .map(|(c, _)| c)
        .unwrap_or_default()
}

fn quantize_em_contours(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    simplify: bool,
    trim_retraces: bool,
) -> Result<(Vec<QuantContour>, Option<Bbox>), FontBuildError> {
    if path.elements().is_empty() {
        return Ok((Vec::new(), None));
    }

    let upem = f64::from(metrics.units_per_em);
    let scale = upem / 200.0;
    let scale_ratio = upem / 2048.0;
    let min_dist = 0.5 * scale_ratio;
    let min_area = 4.0 * scale_ratio * scale_ratio;

    let to_em = Affine::translate(Vec2::new(0.0, f64::from(metrics.ascender)))
        * Affine::scale_non_uniform(scale, -scale);
    let mut em_path = path.clone();
    em_path.apply_affine(to_em);

    let mut contours: Vec<QuantContour> = Vec::new();
    let mut full_rounded = BezPath::new();

    let mut sub_els: Vec<PathEl> = Vec::new();
    let mut cursor = Point::ZERO;
    let mut sub_start = Point::ZERO;
    let mut in_sub = false;

    let mut flush_sub = |els: &mut Vec<PathEl>, start: Point| -> Result<(), FontBuildError> {
        while matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - start).hypot() < min_dist) {
            els.pop();
        }
        if els.len() < 3 {
            els.clear();
            return Ok(());
        }
        let mut sub = BezPath::new();
        for el in els.iter() {
            sub.push(*el);
        }
        sub.close_path();
        els.clear();

        let area = sub.area();
        if !area.is_finite() || area.abs() < min_area {
            return Ok(());
        }
        let bb = sub.bounding_box();
        if !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < min_dist && bb.height() < min_dist)
        {
            return Ok(());
        }

        // Transform applied (scale, -scale) produced TrueType CW outer / CCW hole.
        // Reverse contour direction for PostScript / CFF CCW outer / CW hole winding.
        let ps_raw = sub.reverse_subpaths();
        let ps_sub = if simplify {
            simplify_em_subpath(&ps_raw, metrics.units_per_em)
        } else {
            ps_raw
        };

        let mut q_start: Option<IPoint> = None;
        let mut q_cur = IPoint { x: 0, y: 0 };
        let mut q_segs: Vec<QuantSeg> = Vec::new();
        for el in ps_sub.elements() {
            match *el {
                PathEl::MoveTo(p) => {
                    let ip = round_pt(name, p)?;
                    q_start = Some(ip);
                    q_cur = ip;
                }
                PathEl::LineTo(p) => {
                    let ip = round_pt(name, p)?;
                    if ip != q_cur {
                        q_segs.push(QuantSeg::Line(ip));
                        q_cur = ip;
                    }
                }
                PathEl::CurveTo(c1, c2, p3) => {
                    let ic1 = round_pt(name, c1)?;
                    let ic2 = round_pt(name, c2)?;
                    let ip3 = round_pt(name, p3)?;
                    if ic1 != q_cur || ic2 != q_cur || ip3 != q_cur {
                        q_segs.push(QuantSeg::Curve(ic1, ic2, ip3));
                        q_cur = ip3;
                    }
                }
                PathEl::QuadTo(q1, q2) => {
                    let p0 = Point::new(f64::from(q_cur.x), f64::from(q_cur.y));
                    let c1 = p0 + (2.0 / 3.0) * (q1 - p0);
                    let c2 = q2 + (2.0 / 3.0) * (q1 - q2);
                    let ic1 = round_pt(name, c1)?;
                    let ic2 = round_pt(name, c2)?;
                    let ip3 = round_pt(name, q2)?;
                    if ic1 != q_cur || ic2 != q_cur || ip3 != q_cur {
                        q_segs.push(QuantSeg::Curve(ic1, ic2, ip3));
                        q_cur = ip3;
                    }
                }
                PathEl::ClosePath => {}
            }
        }

        let Some(start_ip) = q_start else {
            return Ok(());
        };
        if trim_retraces {
            retrace::trim(start_ip, &mut q_segs, metrics.units_per_em);
        }
        while matches!(q_segs.last(), Some(QuantSeg::Line(p)) if *p == start_ip) {
            q_segs.pop();
        }
        let mut qc = QuantContour {
            start: start_ip,
            segs: q_segs,
        };
        if simplify {
            hygiene_quant_contour(&mut qc, metrics.units_per_em);
        }
        if qc.segs.is_empty() {
            return Ok(());
        }

        // Verify quantized contour retains non-zero area and bounds.
        let mut rounded_sub = BezPath::new();
        rounded_sub.move_to(Point::new(f64::from(qc.start.x), f64::from(qc.start.y)));
        for &seg in &qc.segs {
            rounded_sub.push(quant_seg_to_path_el(seg));
        }
        rounded_sub.close_path();
        if rounded_sub.area().abs() < 0.5 {
            return Ok(());
        }
        for el in rounded_sub.elements() {
            full_rounded.push(*el);
        }
        contours.push(qc);
        Ok(())
    };

    for el in em_path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                if in_sub {
                    flush_sub(&mut sub_els, sub_start)?;
                }
                if !is_finite_point(p) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite MoveTo coordinate".into(),
                    });
                }
                sub_els.push(PathEl::MoveTo(p));
                cursor = p;
                sub_start = p;
                in_sub = true;
            }
            PathEl::LineTo(p) => {
                if !is_finite_point(p) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite LineTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p));
                    sub_start = p;
                    cursor = p;
                    in_sub = true;
                } else if (p - cursor).hypot() >= min_dist {
                    sub_els.push(PathEl::LineTo(p));
                    cursor = p;
                }
            }
            PathEl::QuadTo(p1, p2) => {
                if !is_finite_point(p1) || !is_finite_point(p2) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite QuadTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p2));
                    sub_start = p2;
                    in_sub = true;
                } else {
                    let c1 = cursor + (2.0 / 3.0) * (p1 - cursor);
                    let c2 = p2 + (2.0 / 3.0) * (p1 - p2);
                    sub_els.push(PathEl::CurveTo(c1, c2, p2));
                }
                cursor = p2;
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !is_finite_point(p1) || !is_finite_point(p2) || !is_finite_point(p3) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite CurveTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p3));
                    sub_start = p3;
                    in_sub = true;
                } else {
                    sub_els.push(PathEl::CurveTo(p1, p2, p3));
                }
                cursor = p3;
            }
            PathEl::ClosePath => {
                if in_sub {
                    flush_sub(&mut sub_els, sub_start)?;
                    in_sub = false;
                }
            }
        }
    }
    if in_sub {
        flush_sub(&mut sub_els, sub_start)?;
    }

    if contours.is_empty() {
        return Ok((Vec::new(), None));
    }

    let bb = full_rounded.bounding_box();
    let bbox = Bbox {
        x_min: bb
            .x0
            .floor()
            .clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_min: bb
            .y0
            .floor()
            .clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        x_max: bb.x1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
        y_max: bb.y1.ceil().clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16,
    };

    Ok((contours, Some(bbox)))
}

#[inline]
pub(crate) fn push_t2_int(out: &mut Vec<u8>, v: i32) {
    if (-107..=107).contains(&v) {
        out.push((v + 139) as u8);
    } else if (108..=1131).contains(&v) {
        let adjusted = v - 108;
        out.push(((adjusted >> 8) + 247) as u8);
        out.push((adjusted & 0xFF) as u8);
    } else if (-1131..=-108).contains(&v) {
        let adjusted = -v - 108;
        out.push(((adjusted >> 8) + 251) as u8);
        out.push((adjusted & 0xFF) as u8);
    } else {
        let clamped = v.clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
        out.push(28);
        out.extend_from_slice(&clamped.to_be_bytes());
    }
}

fn push_delta_stems(out: &mut Vec<u8>, stems: &[CffStem]) {
    let mut u = 0i32;
    for s in stems {
        push_t2_int(out, s.edge - u);
        push_t2_int(out, s.width);
        u = s.edge + s.width;
    }
}

#[inline]
fn to_i16_clamped(v: i32) -> i16 {
    v.clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16
}

fn hv_line_run_len(ops: &[DrawOp], start: usize) -> usize {
    let Some(DrawOp::Line(dx0, dy0)) = ops.get(start).copied() else {
        return 0;
    };
    if !((dx0 == 0) ^ (dy0 == 0)) {
        return 0;
    }
    let start_horiz = dy0 == 0;
    let mut len = 1usize;
    while len < 46 {
        let Some(DrawOp::Line(dx, dy)) = ops.get(start + len).copied() else {
            break;
        };
        let want_horiz = start_horiz ^ (len % 2 == 1);
        if (want_horiz && dy == 0 && dx != 0) || (!want_horiz && dx == 0 && dy != 0) {
            len += 1;
        } else {
            break;
        }
    }
    len
}

fn measure_hv_vh(ops: &[DrawOp], start: usize, start_horiz: bool) -> (usize, bool) {
    let mut count = 0usize;
    let mut trailing = false;
    while count < 10 {
        let Some(DrawOp::Curve(dx1, dy1, _, _, dx3, dy3)) = ops.get(start + count).copied() else {
            break;
        };
        let horiz = start_horiz ^ (count % 2 == 1);
        if horiz {
            if dy1 != 0 {
                break;
            }
            count += 1;
            if dx3 != 0 {
                trailing = true;
                break;
            }
        } else {
            if dx1 != 0 {
                break;
            }
            count += 1;
            if dy3 != 0 {
                trailing = true;
                break;
            }
        }
    }
    (count, trailing)
}

fn measure_hh_vv(ops: &[DrawOp], start: usize, is_hh: bool) -> (usize, bool) {
    let Some(DrawOp::Curve(dx1, dy1, _, _, dx3, dy3)) = ops.get(start).copied() else {
        return (0, false);
    };
    let (leading_odd, first_ok) = if is_hh {
        (dy1 != 0, dy3 == 0)
    } else {
        (dx1 != 0, dx3 == 0)
    };
    if !first_ok {
        return (0, false);
    }
    let mut count = 1usize;
    while count < 11 {
        let Some(DrawOp::Curve(cdx1, cdy1, _, _, cdx3, cdy3)) = ops.get(start + count).copied()
        else {
            break;
        };
        let ok = if is_hh {
            cdy1 == 0 && cdy3 == 0
        } else {
            cdx1 == 0 && cdx3 == 0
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
enum CurveRunKind {
    Hv { count: usize, trailing: bool },
    Vh { count: usize, trailing: bool },
    Hh { count: usize, leading_odd: bool },
    Vv { count: usize, leading_odd: bool },
}

impl CurveRunKind {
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

fn pick_best_curve_chain(ops: &[DrawOp], start: usize, allow_single_5arg: bool) -> Option<CurveRunKind> {
    let (hv_c, hv_t) = measure_hv_vh(ops, start, true);
    let (vh_c, vh_t) = measure_hv_vh(ops, start, false);
    let (hh_c, hh_o) = measure_hh_vv(ops, start, true);
    let (vv_c, vv_o) = measure_hh_vv(ops, start, false);

    let candidates = [
        CurveRunKind::Hv {
            count: hv_c,
            trailing: hv_t,
        },
        CurveRunKind::Vh {
            count: vh_c,
            trailing: vh_t,
        },
        CurveRunKind::Hh {
            count: hh_c,
            leading_odd: hh_o,
        },
        CurveRunKind::Vv {
            count: vv_c,
            leading_odd: vv_o,
        },
    ];

    let mut best: Option<CurveRunKind> = None;
    for cand in candidates {
        if cand.count() == 0 {
            continue;
        }
        let saved = cand.saved_args();
        if saved < 2 && (!allow_single_5arg || matches!(ops.get(start + 1), Some(DrawOp::Curve(..)))) {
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

pub(crate) fn encode_draw_ops(ops: &[DrawOp], out: &mut Vec<u8>) {
    let mut i = 0usize;
    while i < ops.len() {
        match ops[i] {
            DrawOp::MoveTo(dx, dy) => {
                if dy == 0 && dx != 0 {
                    push_t2_int(out, i32::from(dx));
                    out.push(22); // hmoveto
                } else if dx == 0 && dy != 0 {
                    push_t2_int(out, i32::from(dy));
                    out.push(4); // vmoveto
                } else {
                    push_t2_int(out, i32::from(dx));
                    push_t2_int(out, i32::from(dy));
                    out.push(21); // rmoveto
                }
                i += 1;
            }
            DrawOp::Line(dx0, dy0) => {
                let hv_len = hv_line_run_len(ops, i);
                if hv_len >= 2
                    || (hv_len == 1 && !matches!(ops.get(i + 1), Some(DrawOp::Line(..))))
                {
                    let start_horiz = dy0 == 0;
                    for step in 0..hv_len {
                        if let DrawOp::Line(dx, dy) = ops[i + step] {
                            let val = if start_horiz ^ (step % 2 == 1) { dx } else { dy };
                            push_t2_int(out, i32::from(val));
                        }
                    }
                    out.push(if start_horiz { 6 } else { 7 }); // hlineto / vlineto
                    i += hv_len;
                } else {
                    let mut end = i + 1;
                    let max_end = (i + 23).min(ops.len());
                    while end < max_end && matches!(ops[end], DrawOp::Line(..)) {
                        if hv_line_run_len(ops, end) >= 2 {
                            break;
                        }
                        end += 1;
                    }
                    let count = end - i;
                    if count == 1 && dy0 == 0 {
                        push_t2_int(out, i32::from(dx0));
                        out.push(6); // hlineto
                        i += 1;
                    } else if count == 1 && dx0 == 0 {
                        push_t2_int(out, i32::from(dy0));
                        out.push(7); // vlineto
                        i += 1;
                    } else {
                        for seg in &ops[i..end] {
                            if let DrawOp::Line(dx, dy) = *seg {
                                push_t2_int(out, i32::from(dx));
                                push_t2_int(out, i32::from(dy));
                            }
                        }
                        if count <= 20
                            && let Some(DrawOp::Curve(dx1, dy1, dx2, dy2, dx3, dy3)) =
                                ops.get(end).copied()
                            && pick_best_curve_chain(ops, end, true).is_none()
                        {
                            push_t2_int(out, i32::from(dx1));
                            push_t2_int(out, i32::from(dy1));
                            push_t2_int(out, i32::from(dx2));
                            push_t2_int(out, i32::from(dy2));
                            push_t2_int(out, i32::from(dx3));
                            push_t2_int(out, i32::from(dy3));
                            out.push(25); // rlinecurve
                            i = end + 1;
                        } else {
                            out.push(5); // rlineto
                            i = end;
                        }
                    }
                }
            }
            DrawOp::Curve(..) => {
                if let Some(kind) = pick_best_curve_chain(ops, i, true) {
                    match kind {
                        CurveRunKind::Hv { count, trailing } => {
                            for k in 0..count {
                                if let DrawOp::Curve(dx1, _dy1, dx2, dy2, dx3, dy3) = ops[i + k] {
                                    let is_last_trailing = trailing && (k + 1 == count);
                                    if k % 2 == 0 {
                                        push_t2_int(out, i32::from(dx1));
                                        push_t2_int(out, i32::from(dx2));
                                        push_t2_int(out, i32::from(dy2));
                                        push_t2_int(out, i32::from(dy3));
                                        if is_last_trailing {
                                            push_t2_int(out, i32::from(dx3));
                                        }
                                    } else {
                                        // Swap order read by evaluator (`MaybeDxDy` vs `DxMaybeDy`): dy1 dx2 dy2 dx3 [dy3]
                                        if let DrawOp::Curve(_, cdy1, cdx2, cdy2, cdx3, cdy3) =
                                            ops[i + k]
                                        {
                                            push_t2_int(out, i32::from(cdy1));
                                            push_t2_int(out, i32::from(cdx2));
                                            push_t2_int(out, i32::from(cdy2));
                                            push_t2_int(out, i32::from(cdx3));
                                            if is_last_trailing {
                                                push_t2_int(out, i32::from(cdy3));
                                            }
                                        }
                                    }
                                }
                            }
                            out.push(31); // hvcurveto
                            i += count;
                        }
                        CurveRunKind::Vh { count, trailing } => {
                            for k in 0..count {
                                if let DrawOp::Curve(dx1, dy1, dx2, dy2, dx3, dy3) = ops[i + k] {
                                    let is_last_trailing = trailing && (k + 1 == count);
                                    if k % 2 == 0 {
                                        push_t2_int(out, i32::from(dy1));
                                        push_t2_int(out, i32::from(dx2));
                                        push_t2_int(out, i32::from(dy2));
                                        push_t2_int(out, i32::from(dx3));
                                        if is_last_trailing {
                                            push_t2_int(out, i32::from(dy3));
                                        }
                                    } else {
                                        push_t2_int(out, i32::from(dx1));
                                        push_t2_int(out, i32::from(dx2));
                                        push_t2_int(out, i32::from(dy2));
                                        push_t2_int(out, i32::from(dy3));
                                        if is_last_trailing {
                                            push_t2_int(out, i32::from(dx3));
                                        }
                                    }
                                }
                            }
                            out.push(30); // vhcurveto
                            i += count;
                        }
                        CurveRunKind::Hh { count, leading_odd } => {
                            if leading_odd && let DrawOp::Curve(_, dy1, ..) = ops[i] {
                                push_t2_int(out, i32::from(dy1));
                            }
                            for k in 0..count {
                                if let DrawOp::Curve(dx1, _, dx2, dy2, dx3, _) = ops[i + k] {
                                    push_t2_int(out, i32::from(dx1));
                                    push_t2_int(out, i32::from(dx2));
                                    push_t2_int(out, i32::from(dy2));
                                    push_t2_int(out, i32::from(dx3));
                                }
                            }
                            out.push(27); // hhcurveto
                            i += count;
                        }
                        CurveRunKind::Vv { count, leading_odd } => {
                            if leading_odd && let DrawOp::Curve(dx1, ..) = ops[i] {
                                push_t2_int(out, i32::from(dx1));
                            }
                            for k in 0..count {
                                if let DrawOp::Curve(_, dy1, dx2, dy2, _, dy3) = ops[i + k] {
                                    push_t2_int(out, i32::from(dy1));
                                    push_t2_int(out, i32::from(dx2));
                                    push_t2_int(out, i32::from(dy2));
                                    push_t2_int(out, i32::from(dy3));
                                }
                            }
                            out.push(26); // vvcurveto
                            i += count;
                        }
                    }
                } else {
                    let mut end = i + 1;
                    let max_end = (i + 7).min(ops.len());
                    while end < max_end && matches!(ops[end], DrawOp::Curve(..)) {
                        if pick_best_curve_chain(ops, end, false).is_some() {
                            break;
                        }
                        end += 1;
                    }
                    for seg in &ops[i..end] {
                        if let DrawOp::Curve(dx1, dy1, dx2, dy2, dx3, dy3) = *seg {
                            push_t2_int(out, i32::from(dx1));
                            push_t2_int(out, i32::from(dy1));
                            push_t2_int(out, i32::from(dx2));
                            push_t2_int(out, i32::from(dy2));
                            push_t2_int(out, i32::from(dx3));
                            push_t2_int(out, i32::from(dy3));
                        }
                    }
                    if let Some(DrawOp::Line(dx, dy)) = ops.get(end).copied()
                        && !matches!(ops.get(end + 1), Some(DrawOp::Line(..)))
                        && (dx != 0 && dy != 0)
                    {
                        push_t2_int(out, i32::from(dx));
                        push_t2_int(out, i32::from(dy));
                        out.push(24); // rcurveline
                        i = end + 1;
                    } else {
                        out.push(8); // rrcurveto
                        i = end;
                    }
                }
            }
        }
    }
}

pub(crate) fn encode_items_to_charstring(items: &[CsItem]) -> Vec<u8> {
    let mut out = Vec::with_capacity(128);
    let mut run: Vec<DrawOp> = Vec::new();
    for item in items {
        match item {
            CsItem::Draw(op) => run.push(*op),
            CsItem::RawBarrier(bytes) => {
                if !run.is_empty() {
                    encode_draw_ops(&run, &mut out);
                    run.clear();
                }
                out.extend_from_slice(bytes);
            }
        }
    }
    if !run.is_empty() {
        encode_draw_ops(&run, &mut out);
    }
    out
}

fn encode_charstring_items(
    contours: &[QuantContour],
    mut width_delta: Option<i32>,
    hints: Option<&GlyphCffHints>,
) -> (Vec<CsItem>, u16, u16) {
    let mut items: Vec<CsItem> = Vec::with_capacity(64);
    let mut preamble = Vec::new();
    let mut hintmask_count: u16 = 0;
    let mut cntrmask_count: u16 = 0;
    let mut active_mask: Option<&[u8]> = None;
    let mut v_pending = false;

    if let Some(h) = hints
        && (!h.h_stems.is_empty() || !h.v_stems.is_empty())
    {
        if !h.uses_masks {
            if !h.h_stems.is_empty() {
                if let Some(wd) = width_delta.take() {
                    push_t2_int(&mut preamble, wd);
                }
                push_delta_stems(&mut preamble, &h.h_stems);
                preamble.push(1); // hstem
            }
            if !h.v_stems.is_empty() {
                if let Some(wd) = width_delta.take() {
                    push_t2_int(&mut preamble, wd);
                }
                push_delta_stems(&mut preamble, &h.v_stems);
                preamble.push(3); // vstem
            }
        } else {
            if !h.h_stems.is_empty() {
                if let Some(wd) = width_delta.take() {
                    push_t2_int(&mut preamble, wd);
                }
                push_delta_stems(&mut preamble, &h.h_stems);
                preamble.push(18); // hstemhm
            }
            v_pending = !h.v_stems.is_empty();
            for cm in &h.cntrmasks {
                if v_pending {
                    if let Some(wd) = width_delta.take() {
                        push_t2_int(&mut preamble, wd);
                    }
                    push_delta_stems(&mut preamble, &h.v_stems);
                    v_pending = false;
                }
                preamble.push(20); // cntrmask
                preamble.extend_from_slice(cm);
                cntrmask_count = cntrmask_count.saturating_add(1);
            }
        }
    }
    let mut seen_first_op = !preamble.is_empty();
    if !preamble.is_empty() {
        items.push(CsItem::RawBarrier(preamble));
    }

    let mut cur_x = 0i32;
    let mut cur_y = 0i32;

    for (c_idx, contour) in contours.iter().enumerate() {
        if let Some(h) = hints
            && h.uses_masks
            && (v_pending || h.has_overlap)
            && let Some(cmask) = h.contour_masks.get(c_idx)
        {
            let cm_slice = cmask.as_slice();
            if v_pending || active_mask != Some(cm_slice) {
                let mut barrier = Vec::with_capacity(cm_slice.len() + 16);
                if v_pending {
                    if let Some(wd) = width_delta.take() {
                        push_t2_int(&mut barrier, wd);
                    }
                    push_delta_stems(&mut barrier, &h.v_stems);
                    v_pending = false;
                }
                barrier.push(19); // hintmask
                barrier.extend_from_slice(cm_slice);
                hintmask_count = hintmask_count.saturating_add(1);
                active_mask = Some(cm_slice);
                seen_first_op = true;
                items.push(CsItem::RawBarrier(barrier));
            }
        }

        let sx = i32::from(contour.start.x);
        let sy = i32::from(contour.start.y);
        let dx = sx - cur_x;
        let dy = sy - cur_y;
        let wd = width_delta.take();
        if wd.is_some() || !seen_first_op {
            let mut m = Vec::with_capacity(8);
            if let Some(w) = wd {
                push_t2_int(&mut m, w);
            }
            if dy == 0 && dx != 0 {
                push_t2_int(&mut m, dx);
                m.push(22); // hmoveto
            } else if dx == 0 && dy != 0 {
                push_t2_int(&mut m, dy);
                m.push(4); // vmoveto
            } else {
                push_t2_int(&mut m, dx);
                push_t2_int(&mut m, dy);
                m.push(21); // rmoveto
            }
            seen_first_op = true;
            items.push(CsItem::RawBarrier(m));
        } else {
            items.push(CsItem::Draw(DrawOp::MoveTo(
                to_i16_clamped(dx),
                to_i16_clamped(dy),
            )));
        }
        cur_x = sx;
        cur_y = sy;

        for (seg_idx, seg) in contour.segs.iter().enumerate() {
            if let Some(h) = hints
                && let Some(ov_mask) = h.segment_mask_overrides.get(&(c_idx, seg_idx))
            {
                let om_slice = ov_mask.as_slice();
                if active_mask != Some(om_slice) {
                    let mut barrier = Vec::with_capacity(om_slice.len() + 1);
                    barrier.push(19); // hintmask
                    barrier.extend_from_slice(om_slice);
                    hintmask_count = hintmask_count.saturating_add(1);
                    active_mask = Some(om_slice);
                    items.push(CsItem::RawBarrier(barrier));
                }
            }

            match *seg {
                QuantSeg::Line(p) => {
                    let px = i32::from(p.x);
                    let py = i32::from(p.y);
                    items.push(CsItem::Draw(DrawOp::Line(
                        to_i16_clamped(px - cur_x),
                        to_i16_clamped(py - cur_y),
                    )));
                    cur_x = px;
                    cur_y = py;
                }
                QuantSeg::Curve(c1, c2, p3) => {
                    let c1x = i32::from(c1.x);
                    let c1y = i32::from(c1.y);
                    let c2x = i32::from(c2.x);
                    let c2y = i32::from(c2.y);
                    let p3x = i32::from(p3.x);
                    let p3y = i32::from(p3.y);
                    items.push(CsItem::Draw(DrawOp::Curve(
                        to_i16_clamped(c1x - cur_x),
                        to_i16_clamped(c1y - cur_y),
                        to_i16_clamped(c2x - c1x),
                        to_i16_clamped(c2y - c1y),
                        to_i16_clamped(p3x - c2x),
                        to_i16_clamped(p3y - c2y),
                    )));
                    cur_x = p3x;
                    cur_y = p3y;
                }
            }
        }
    }

    let mut tail = Vec::with_capacity(4);
    if let Some(wd) = width_delta {
        push_t2_int(&mut tail, wd);
    }
    tail.push(14); // endchar
    items.push(CsItem::RawBarrier(tail));
    (items, hintmask_count, cntrmask_count)
}

#[inline]
pub(crate) fn push_dict_int_compact(out: &mut Vec<u8>, v: i32) {
    if (-107..=107).contains(&v) {
        out.push((v + 139) as u8);
    } else if (108..=1131).contains(&v) {
        let adjusted = v - 108;
        out.push(((adjusted >> 8) + 247) as u8);
        out.push((adjusted & 0xFF) as u8);
    } else if (-1131..=-108).contains(&v) {
        let adjusted = -v - 108;
        out.push(((adjusted >> 8) + 251) as u8);
        out.push((adjusted & 0xFF) as u8);
    } else if v >= i32::from(i16::MIN) && v <= i32::from(i16::MAX) {
        out.push(28);
        out.extend_from_slice(&(v as i16).to_be_bytes());
    } else {
        out.push(29);
        out.extend_from_slice(&v.to_be_bytes());
    }
}

#[inline]
pub(crate) fn push_dict_i32_fixed5(out: &mut Vec<u8>, v: i32) {
    out.push(29);
    out.extend_from_slice(&v.to_be_bytes());
}

pub(crate) fn push_dict_bcd_ascii(out: &mut Vec<u8>, s: &str) {
    out.push(0x1E);
    let mut nibbles: Vec<u8> = Vec::with_capacity(s.len() + 2);
    let bytes = s.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            b'0'..=b'9' => nibbles.push(bytes[i] - b'0'),
            b'.' => nibbles.push(0xA),
            b'E' | b'e' => {
                if bytes.get(i + 1) == Some(&b'-') {
                    nibbles.push(0xC);
                    i += 1;
                } else {
                    if bytes.get(i + 1) == Some(&b'+') {
                        i += 1;
                    }
                    nibbles.push(0xB);
                }
            }
            b'-' => nibbles.push(0xE),
            _ => {}
        }
        i += 1;
    }
    nibbles.push(0xF);
    for pair in nibbles.chunks(2) {
        let hi = pair[0];
        let lo = if pair.len() > 1 { pair[1] } else { 0xF };
        out.push((hi << 4) | lo);
    }
}

pub(crate) fn format_inv_upem_sci(upem: u16) -> String {
    let v = 1.0 / f64::from(upem.max(1));
    let raw = format!("{v:.8e}");
    let (mant, exp_str) = raw.split_once('e').unwrap_or((&raw, "0"));
    let mant_trimmed = mant.trim_end_matches('0').trim_end_matches('.');
    let exp: i32 = exp_str.parse().unwrap_or(0);
    if exp == 0 {
        mant_trimmed.to_string()
    } else {
        format!("{mant_trimmed}E{exp}")
    }
}

fn encode_index(items: &[&[u8]]) -> Vec<u8> {
    if items.is_empty() {
        return vec![0x00, 0x00];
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
    let count = items.len() as u16;
    let mut out = Vec::with_capacity(3 + (items.len() + 1) * usize::from(off_size) + total_data);
    out.extend_from_slice(&count.to_be_bytes());
    out.push(off_size);

    let mut offset = 1u32;
    let write_offset = |buf: &mut Vec<u8>, off: u32, sz: u8| {
        let be = off.to_be_bytes();
        match sz {
            1 => buf.push(be[3]),
            2 => buf.extend_from_slice(&be[2..]),
            3 => buf.extend_from_slice(&be[1..]),
            _ => buf.extend_from_slice(&be),
        }
    };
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

struct StringTable {
    std_map: HashMap<&'static str, u16>,
    custom_map: HashMap<String, u16>,
    custom: Vec<String>,
}

impl StringTable {
    fn new() -> Self {
        let mut std_map = HashMap::with_capacity(STANDARD_STRINGS.len());
        for (idx, &s) in STANDARD_STRINGS.iter().enumerate() {
            std_map.insert(s, idx as u16);
        }
        Self {
            std_map,
            custom_map: HashMap::new(),
            custom: Vec::new(),
        }
    }

    fn intern(&mut self, s: &str) -> Result<u16, FontBuildError> {
        if let Some(&sid) = self.std_map.get(s) {
            return Ok(sid);
        }
        if let Some(&sid) = self.custom_map.get(s) {
            return Ok(sid);
        }
        let sid_usize = STANDARD_STRINGS.len() + self.custom.len();
        let sid = u16::try_from(sid_usize).map_err(|_| {
            FontBuildError::Build("CFF custom string count exceeds 16-bit SID limit".into())
        })?;
        self.custom.push(s.to_string());
        self.custom_map.insert(s.to_string(), sid);
        Ok(sid)
    }

    fn would_exceed_sid(&self, unique_glyph_count_estimate: usize) -> bool {
        STANDARD_STRINGS.len() + self.custom.len() + unique_glyph_count_estimate + 16
            > usize::from(u16::MAX)
    }
}

fn encode_charset_from_sids(sids_without_notdef: &[u16]) -> Vec<u8> {
    if sids_without_notdef.is_empty() {
        return Vec::new();
    }
    let fmt0_len = 1 + sids_without_notdef.len() * 2;
    let mut ranges: Vec<(u16, u16)> = Vec::new();
    let mut cur_first = sids_without_notdef[0];
    let mut cur_left = 0u16;
    for &sid in &sids_without_notdef[1..] {
        if u32::from(cur_first) + u32::from(cur_left) + 1 == u32::from(sid) && cur_left < u16::MAX {
            cur_left += 1;
        } else {
            ranges.push((cur_first, cur_left));
            cur_first = sid;
            cur_left = 0;
        }
    }
    ranges.push((cur_first, cur_left));
    let fmt2_len = 1 + ranges.len() * 4;

    if fmt2_len <= fmt0_len {
        let mut out = Vec::with_capacity(fmt2_len);
        out.push(2);
        for (first, n_left) in ranges {
            out.extend_from_slice(&first.to_be_bytes());
            out.extend_from_slice(&n_left.to_be_bytes());
        }
        out
    } else {
        let mut out = Vec::with_capacity(fmt0_len);
        out.push(0);
        for &sid in sids_without_notdef {
            out.extend_from_slice(&sid.to_be_bytes());
        }
        out
    }
}

pub(crate) fn push_dict_delta_array(out: &mut Vec<u8>, values: &[i32]) {
    let mut prev = 0i32;
    for &v in values {
        push_dict_int_compact(out, v - prev);
        prev = v;
    }
}

/// Per-FontDICT specification for single- or multi-FD CFF table generation.
#[derive(Debug, Clone)]
pub(crate) struct CffFdSpec {
    pub name_suffix: String,
    pub default_width_x: u16,
    pub nominal_width_x: u16,
    pub private_hints: Option<CffPrivateHintParams>,
    pub local_subrs: Vec<Vec<u8>>,
}

pub(crate) fn encode_fd_select(glyph_fds: &[u8]) -> Vec<u8> {
    if glyph_fds.is_empty() {
        return Vec::new();
    }
    let fmt0_len = 1 + glyph_fds.len();

    let mut ranges: Vec<(u16, u8)> = Vec::new();
    let mut cur_first = 0u16;
    let mut cur_fd = glyph_fds[0];
    for (idx, &fd) in glyph_fds.iter().enumerate().skip(1) {
        if fd != cur_fd {
            ranges.push((cur_first, cur_fd));
            cur_first = idx as u16;
            cur_fd = fd;
        }
    }
    ranges.push((cur_first, cur_fd));
    let fmt3_len = 1 + 2 + ranges.len() * 3 + 2;

    if fmt3_len <= fmt0_len {
        let mut out = Vec::with_capacity(fmt3_len);
        out.push(3);
        out.extend_from_slice(&(ranges.len() as u16).to_be_bytes());
        for (first, fd) in ranges {
            out.extend_from_slice(&first.to_be_bytes());
            out.push(fd);
        }
        out.extend_from_slice(&(glyph_fds.len() as u16).to_be_bytes());
        out
    } else {
        let mut out = Vec::with_capacity(fmt0_len);
        out.push(0);
        out.extend_from_slice(glyph_fds);
        out
    }
}

fn build_private_dict_and_subrs(spec: &CffFdSpec) -> (Vec<u8>, Vec<u8>) {
    let mut pdict = Vec::with_capacity(64);
    if let Some(ref ph) = spec.private_hints {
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
        if ph.force_bold {
            push_dict_int_compact(&mut pdict, 1);
            pdict.extend_from_slice(&[12, 14]); // ForceBold
        }
        push_dict_int_compact(&mut pdict, ph.language_group);
        pdict.extend_from_slice(&[12, 17]); // LanguageGroup
    }
    push_dict_int_compact(&mut pdict, i32::from(spec.default_width_x));
    pdict.push(20); // defaultWidthX
    push_dict_int_compact(&mut pdict, i32::from(spec.nominal_width_x));
    pdict.push(21); // nominalWidthX

    if spec.local_subrs.is_empty() {
        return (pdict, Vec::new());
    }

    let lsubr_refs: Vec<&[u8]> = spec.local_subrs.iter().map(Vec::as_slice).collect();
    let lsubrs_index = encode_index(&lsubr_refs);

    // Solve exact Private DICT self-relative offset to the trailing LocalSubrs INDEX.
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

/// Assemble a CFF v1.0 table (`CFF `) from glyph names and Type 2 CharStrings.
#[allow(clippy::too_many_arguments)]
pub fn build_cff_table(
    ps_name: &str,
    glyph_names: &[String],
    glyph_data: &[CffGlyphData],
    metrics: &FontMetrics,
    font_bbox: Bbox,
    version_str: &str,
    family_name: &str,
    full_name: &str,
    copyright: &str,
    private_hints: Option<&CffPrivateHintParams>,
) -> Result<Vec<u8>, FontBuildError> {
    build_cff_table_impl(
        ps_name,
        glyph_names,
        glyph_data,
        metrics,
        font_bbox,
        version_str,
        family_name,
        full_name,
        copyright,
        private_hints,
        false,
    )
}

#[allow(clippy::too_many_arguments)]
fn build_cff_table_impl(
    ps_name: &str,
    glyph_names: &[String],
    glyph_data: &[CffGlyphData],
    metrics: &FontMetrics,
    font_bbox: Bbox,
    version_str: &str,
    family_name: &str,
    full_name: &str,
    copyright: &str,
    private_hints: Option<&CffPrivateHintParams>,
    force_cid: bool,
) -> Result<Vec<u8>, FontBuildError> {
    let fd_specs = [CffFdSpec {
        name_suffix: "Ideograph".to_string(),
        default_width_x: metrics.default_advance_width,
        nominal_width_x: metrics.default_advance_width / 2,
        private_hints: private_hints.cloned(),
        local_subrs: Vec::new(),
    }];
    let glyph_fds = vec![0u8; glyph_data.len()];
    build_cff_table_configured(
        ps_name,
        glyph_names,
        glyph_data,
        metrics,
        font_bbox,
        version_str,
        family_name,
        full_name,
        copyright,
        &fd_specs,
        &glyph_fds,
        &[],
        if force_cid {
            CffKeying::Cid
        } else {
            CffKeying::Name
        },
    )
}

/// Assemble a single- or multi-FD CFF v1.0 table (`CFF `) with configurable keying,
/// per-FD Private DICTs / LocalSubrs, and GlobalSubrs.
#[allow(clippy::too_many_arguments)]
pub(crate) fn build_cff_table_configured(
    ps_name: &str,
    glyph_names: &[String],
    glyph_data: &[CffGlyphData],
    metrics: &FontMetrics,
    font_bbox: Bbox,
    version_str: &str,
    family_name: &str,
    full_name: &str,
    copyright: &str,
    fd_specs: &[CffFdSpec],
    glyph_fds: &[u8],
    global_subrs: &[Vec<u8>],
    keying: CffKeying,
) -> Result<Vec<u8>, FontBuildError> {
    if glyph_names.len() != glyph_data.len() || glyph_names.is_empty() {
        return Err(FontBuildError::Build(
            "CFF glyph names and charstrings length mismatch".into(),
        ));
    }
    if fd_specs.is_empty() {
        return Err(FontBuildError::Build(
            "CFF builder requires at least one Font DICT spec".into(),
        ));
    }
    if glyph_fds.len() != glyph_data.len() {
        return Err(FontBuildError::Build(
            "CFF glyph FD assignments length mismatch".into(),
        ));
    }
    let num_glyphs =
        u16::try_from(glyph_names.len()).map_err(|_| FontBuildError::TooManyGlyphs {
            count: glyph_names.len(),
        })?;

    let mut clean_ps: String = ps_name
        .chars()
        .filter(|c| {
            c.is_ascii_graphic()
                && !matches!(c, '[' | ']' | '(' | ')' | '{' | '}' | '<' | '>' | '/' | '%')
        })
        .collect();
    if clean_ps.is_empty() {
        clean_ps = "MojiKageFont".to_string();
    }

    let mut strings = StringTable::new();
    let non_notdef_count = glyph_names.len().saturating_sub(1);
    let use_cid = keying == CffKeying::Cid
        || fd_specs.len() > 1
        || (non_notdef_count > 1 && strings.would_exceed_sid(non_notdef_count));

    // Intern glyph names before Top DICT metadata strings so consecutive custom names form compact Charset ranges.
    let charset_bytes: Vec<u8> = if use_cid {
        if non_notdef_count == 0 {
            Vec::new()
        } else {
            let mut cs = Vec::with_capacity(5);
            cs.push(2); // Charset Format 2
            cs.extend_from_slice(&1u16.to_be_bytes());
            cs.extend_from_slice(&((non_notdef_count - 1) as u16).to_be_bytes());
            cs
        }
    } else if non_notdef_count == 0 {
        Vec::new()
    } else {
        let mut sids = Vec::with_capacity(non_notdef_count);
        for name in &glyph_names[1..] {
            sids.push(strings.intern(name)?);
        }
        encode_charset_from_sids(&sids)
    };

    let (ros_reg_sid, ros_ord_sid) = if use_cid {
        (
            Some(strings.intern("Adobe")?),
            Some(strings.intern("Identity")?),
        )
    } else {
        (None, None)
    };

    let version_sid = (!version_str.is_empty())
        .then(|| strings.intern(version_str))
        .transpose()?;
    let full_name_sid = (!full_name.is_empty())
        .then(|| strings.intern(full_name))
        .transpose()?;
    let family_name_sid = (!family_name.is_empty())
        .then(|| strings.intern(family_name))
        .transpose()?;
    let copyright_sid = (!copyright.is_empty())
        .then(|| strings.intern(copyright))
        .transpose()?;

    let active_fds = if use_cid { fd_specs } else { &fd_specs[..1] };
    let fd_font_name_sids: Vec<u16> = if use_cid {
        let mut out = Vec::with_capacity(active_fds.len());
        for spec in active_fds {
            let fd_name = if spec.name_suffix.is_empty() {
                clean_ps.clone()
            } else {
                format!("{clean_ps}-{}", spec.name_suffix)
            };
            out.push(strings.intern(&fd_name)?);
        }
        out
    } else {
        Vec::new()
    };

    let mut private_dicts: Vec<Vec<u8>> = Vec::with_capacity(active_fds.len());
    let mut local_subr_indices: Vec<Vec<u8>> = Vec::with_capacity(active_fds.len());
    for spec in active_fds {
        let (pdict, lsubr_idx) = build_private_dict_and_subrs(spec);
        private_dicts.push(pdict);
        local_subr_indices.push(lsubr_idx);
    }

    let charstring_refs: Vec<&[u8]> = glyph_data.iter().map(|g| g.charstring.as_slice()).collect();
    let charstrings_index = encode_index(&charstring_refs);

    let custom_str_refs: Vec<&[u8]> = strings.custom.iter().map(|s| s.as_bytes()).collect();
    let string_index = encode_index(&custom_str_refs);
    let name_index = encode_index(&[clean_ps.as_bytes()]);
    let global_subr_refs: Vec<&[u8]> = global_subrs.iter().map(Vec::as_slice).collect();
    let global_subrs_index = encode_index(&global_subr_refs);

    let fd_select_bytes: Vec<u8> = if use_cid {
        encode_fd_select(glyph_fds)
    } else {
        Vec::new()
    };

    let header: [u8; 4] = [1, 0, 4, 4];

    let build_top_dict = |charset_off: i32,
                          charstrings_off: i32,
                          private_len: i32,
                          private_off: i32,
                          fd_array_off: i32,
                          fd_select_off: i32|
     -> Vec<u8> {
        let mut td = Vec::with_capacity(128);
        if let (Some(reg), Some(ord)) = (ros_reg_sid, ros_ord_sid) {
            push_dict_int_compact(&mut td, i32::from(reg));
            push_dict_int_compact(&mut td, i32::from(ord));
            push_dict_int_compact(&mut td, 0); // Supplement 0
            td.extend_from_slice(&[12, 30]); // ROS
        }
        if let Some(sid) = version_sid {
            push_dict_int_compact(&mut td, i32::from(sid));
            td.push(0); // version
        }
        if let Some(sid) = copyright_sid {
            push_dict_int_compact(&mut td, i32::from(sid));
            td.extend_from_slice(&[12, 0]); // Copyright
        }
        if let Some(sid) = full_name_sid {
            push_dict_int_compact(&mut td, i32::from(sid));
            td.push(2); // FullName
        }
        if let Some(sid) = family_name_sid {
            push_dict_int_compact(&mut td, i32::from(sid));
            td.push(3); // FamilyName
        }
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
        push_dict_int_compact(&mut td, i32::from(font_bbox.x_min));
        push_dict_int_compact(&mut td, i32::from(font_bbox.y_min));
        push_dict_int_compact(&mut td, i32::from(font_bbox.x_max));
        push_dict_int_compact(&mut td, i32::from(font_bbox.y_max));
        td.push(5); // FontBBox

        if use_cid {
            push_dict_int_compact(&mut td, i32::from(num_glyphs));
            td.extend_from_slice(&[12, 34]); // CIDCount
            push_dict_i32_fixed5(&mut td, fd_array_off);
            td.extend_from_slice(&[12, 36]); // FDArray
            push_dict_i32_fixed5(&mut td, fd_select_off);
            td.extend_from_slice(&[12, 37]); // FDSelect
        } else {
            push_dict_i32_fixed5(&mut td, private_len);
            push_dict_i32_fixed5(&mut td, private_off);
            td.push(18); // Private
        }

        // Charset offset 0 selects ISOAdobe (valid when only .notdef is present)
        if !charset_bytes.is_empty() {
            push_dict_i32_fixed5(&mut td, charset_off);
            td.push(15); // charset
        }
        push_dict_i32_fixed5(&mut td, charstrings_off);
        td.push(17); // CharStrings
        td
    };

    let build_fd_array = |private_offs: &[i32]| -> Vec<u8> {
        let mut entries: Vec<Vec<u8>> = Vec::with_capacity(active_fds.len());
        for (k, (&fn_sid, pdict)) in fd_font_name_sids.iter().zip(private_dicts.iter()).enumerate()
        {
            let mut fd = Vec::with_capacity(20);
            push_dict_int_compact(&mut fd, i32::from(fn_sid));
            fd.extend_from_slice(&[12, 38]); // FontName
            push_dict_i32_fixed5(&mut fd, pdict.len() as i32);
            push_dict_i32_fixed5(&mut fd, private_offs[k]);
            fd.push(18); // Private
            entries.push(fd);
        }
        let refs: Vec<&[u8]> = entries.iter().map(Vec::as_slice).collect();
        encode_index(&refs)
    };

    // Pass 1: measure Top DICT and FDArray sizes using placeholder offsets.
    let dummy_td = build_top_dict(0, 0, 0, 0, 0, 0);
    let dummy_td_index = encode_index(&[dummy_td.as_slice()]);
    let zero_offs = vec![0i32; active_fds.len()];
    let dummy_fd_array = if use_cid {
        build_fd_array(&zero_offs)
    } else {
        Vec::new()
    };

    let prefix_len = header.len()
        + name_index.len()
        + dummy_td_index.len()
        + string_index.len()
        + global_subrs_index.len();
    let charset_off = if charset_bytes.is_empty() {
        0i32
    } else {
        prefix_len as i32
    };
    let mut cursor = prefix_len + charset_bytes.len();
    let fd_select_off = if use_cid { cursor as i32 } else { 0 };
    cursor += fd_select_bytes.len();
    let charstrings_off = cursor as i32;
    cursor += charstrings_index.len();
    let fd_array_off = if use_cid { cursor as i32 } else { 0 };
    cursor += dummy_fd_array.len();

    let mut private_offs: Vec<i32> = Vec::with_capacity(active_fds.len());
    for (pdict, lsubr) in private_dicts.iter().zip(local_subr_indices.iter()) {
        private_offs.push(cursor as i32);
        cursor += pdict.len() + lsubr.len();
    }

    let final_td = build_top_dict(
        charset_off,
        charstrings_off,
        private_dicts[0].len() as i32,
        private_offs[0],
        fd_array_off,
        fd_select_off,
    );
    let final_td_index = encode_index(&[final_td.as_slice()]);
    assert_eq!(final_td_index.len(), dummy_td_index.len());
    let final_fd_array = if use_cid {
        let fda = build_fd_array(&private_offs);
        assert_eq!(fda.len(), dummy_fd_array.len());
        fda
    } else {
        Vec::new()
    };

    let total_len = cursor;
    let mut cff = Vec::with_capacity(total_len);
    cff.extend_from_slice(&header);
    cff.extend_from_slice(&name_index);
    cff.extend_from_slice(&final_td_index);
    cff.extend_from_slice(&string_index);
    cff.extend_from_slice(&global_subrs_index);
    cff.extend_from_slice(&charset_bytes);
    cff.extend_from_slice(&fd_select_bytes);
    cff.extend_from_slice(&charstrings_index);
    cff.extend_from_slice(&final_fd_array);
    for (pdict, lsubr) in private_dicts.iter().zip(local_subr_indices.iter()) {
        cff.extend_from_slice(pdict);
        cff.extend_from_slice(lsubr);
    }
    debug_assert_eq!(cff.len(), total_len);
    Ok(cff)
}

/// PostScript Appendix A standard strings (`SID 0..=390`).
const STANDARD_STRINGS: &[&str] = &[
    ".notdef",
    "space",
    "exclam",
    "quotedbl",
    "numbersign",
    "dollar",
    "percent",
    "ampersand",
    "quoteright",
    "parenleft",
    "parenright",
    "asterisk",
    "plus",
    "comma",
    "hyphen",
    "period",
    "slash",
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "colon",
    "semicolon",
    "less",
    "equal",
    "greater",
    "question",
    "at",
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
    "H",
    "I",
    "J",
    "K",
    "L",
    "M",
    "N",
    "O",
    "P",
    "Q",
    "R",
    "S",
    "T",
    "U",
    "V",
    "W",
    "X",
    "Y",
    "Z",
    "bracketleft",
    "backslash",
    "bracketright",
    "asciicircum",
    "underscore",
    "quoteleft",
    "a",
    "b",
    "c",
    "d",
    "e",
    "f",
    "g",
    "h",
    "i",
    "j",
    "k",
    "l",
    "m",
    "n",
    "o",
    "p",
    "q",
    "r",
    "s",
    "t",
    "u",
    "v",
    "w",
    "x",
    "y",
    "z",
    "braceleft",
    "bar",
    "braceright",
    "asciitilde",
    "exclamdown",
    "cent",
    "sterling",
    "fraction",
    "yen",
    "florin",
    "section",
    "currency",
    "quotesingle",
    "quotedblleft",
    "guillemotleft",
    "guilsinglleft",
    "guilsinglright",
    "fi",
    "fl",
    "endash",
    "dagger",
    "daggerdbl",
    "periodcentered",
    "paragraph",
    "bullet",
    "quotesinglbase",
    "quotedblbase",
    "quotedblright",
    "guillemotright",
    "ellipsis",
    "perthousand",
    "questiondown",
    "grave",
    "acute",
    "circumflex",
    "tilde",
    "macron",
    "breve",
    "dotaccent",
    "dieresis",
    "ring",
    "cedilla",
    "hungarumlaut",
    "ogonek",
    "caron",
    "emdash",
    "AE",
    "ordfeminine",
    "Lslash",
    "Oslash",
    "OE",
    "ordmasculine",
    "ae",
    "dotlessi",
    "lslash",
    "oslash",
    "oe",
    "germandbls",
    "onesuperior",
    "logicalnot",
    "mu",
    "trademark",
    "Eth",
    "onehalf",
    "plusminus",
    "Thorn",
    "onequarter",
    "divide",
    "brokenbar",
    "degree",
    "thorn",
    "threequarters",
    "twosuperior",
    "registered",
    "minus",
    "eth",
    "multiply",
    "threesuperior",
    "copyright",
    "Aacute",
    "Acircumflex",
    "Adieresis",
    "Agrave",
    "Aring",
    "Atilde",
    "Ccedilla",
    "Eacute",
    "Ecircumflex",
    "Edieresis",
    "Egrave",
    "Iacute",
    "Icircumflex",
    "Idieresis",
    "Igrave",
    "Ntilde",
    "Oacute",
    "Ocircumflex",
    "Odieresis",
    "Ograve",
    "Otilde",
    "Scaron",
    "Uacute",
    "Ucircumflex",
    "Udieresis",
    "Ugrave",
    "Yacute",
    "Ydieresis",
    "Zcaron",
    "aacute",
    "acircumflex",
    "adieresis",
    "agrave",
    "aring",
    "atilde",
    "ccedilla",
    "eacute",
    "ecircumflex",
    "edieresis",
    "egrave",
    "iacute",
    "icircumflex",
    "idieresis",
    "igrave",
    "ntilde",
    "oacute",
    "ocircumflex",
    "odieresis",
    "ograve",
    "otilde",
    "scaron",
    "uacute",
    "ucircumflex",
    "udieresis",
    "ugrave",
    "yacute",
    "ydieresis",
    "zcaron",
    "exclamsmall",
    "Hungarumlautsmall",
    "dollaroldstyle",
    "dollarsuperior",
    "ampersandsmall",
    "Acutesmall",
    "parenleftsuperior",
    "parenrightsuperior",
    "twodotenleader",
    "onedotenleader",
    "zerooldstyle",
    "oneoldstyle",
    "twooldstyle",
    "threeoldstyle",
    "fouroldstyle",
    "fiveoldstyle",
    "sixoldstyle",
    "sevenoldstyle",
    "eightoldstyle",
    "nineoldstyle",
    "commasuperior",
    "threequartersemdash",
    "periodsuperior",
    "questionsmall",
    "asuperior",
    "bsuperior",
    "centsuperior",
    "dsuperior",
    "esuperior",
    "isuperior",
    "lsuperior",
    "msuperior",
    "nsuperior",
    "osuperior",
    "rsuperior",
    "ssuperior",
    "tsuperior",
    "ff",
    "ffi",
    "ffl",
    "parenleftinferior",
    "parenrightinferior",
    "Circumflexsmall",
    "hyphensuperior",
    "Gravesmall",
    "Asmall",
    "Bsmall",
    "Csmall",
    "Dsmall",
    "Esmall",
    "Fsmall",
    "Gsmall",
    "Hsmall",
    "Ismall",
    "Jsmall",
    "Ksmall",
    "Lsmall",
    "Msmall",
    "Nsmall",
    "Osmall",
    "Psmall",
    "Qsmall",
    "Rsmall",
    "Ssmall",
    "Tsmall",
    "Usmall",
    "Vsmall",
    "Wsmall",
    "Xsmall",
    "Ysmall",
    "Zsmall",
    "colonmonetary",
    "onefitted",
    "rupiah",
    "Tildesmall",
    "exclamdownsmall",
    "centoldstyle",
    "Lslashsmall",
    "Scaronsmall",
    "Zcaronsmall",
    "Dieresissmall",
    "Brevesmall",
    "Caronsmall",
    "Dotaccentsmall",
    "Macronsmall",
    "figuredash",
    "hypheninferior",
    "Ogoneksmall",
    "Ringsmall",
    "Cedillasmall",
    "questiondownsmall",
    "oneeighth",
    "threeeighths",
    "fiveeighths",
    "seveneighths",
    "onethird",
    "twothirds",
    "zerosuperior",
    "foursuperior",
    "fivesuperior",
    "sixsuperior",
    "sevensuperior",
    "eightsuperior",
    "ninesuperior",
    "zeroinferior",
    "oneinferior",
    "twoinferior",
    "threeinferior",
    "fourinferior",
    "fiveinferior",
    "sixinferior",
    "seveninferior",
    "eightinferior",
    "nineinferior",
    "centinferior",
    "dollarinferior",
    "periodinferior",
    "commainferior",
    "Agravesmall",
    "Aacutesmall",
    "Acircumflexsmall",
    "Atildesmall",
    "Adieresissmall",
    "Aringsmall",
    "AEsmall",
    "Ccedillasmall",
    "Egravesmall",
    "Eacutesmall",
    "Ecircumflexsmall",
    "Edieresissmall",
    "Igravesmall",
    "Iacutesmall",
    "Icircumflexsmall",
    "Idieresissmall",
    "Ethsmall",
    "Ntildesmall",
    "Ogravesmall",
    "Oacutesmall",
    "Ocircumflexsmall",
    "Otildesmall",
    "Odieresissmall",
    "OEsmall",
    "Oslashsmall",
    "Ugravesmall",
    "Uacutesmall",
    "Ucircumflexsmall",
    "Udieresissmall",
    "Yacutesmall",
    "Thornsmall",
    "Ydieresissmall",
    "001.000",
    "001.001",
    "001.002",
    "001.003",
    "Black",
    "Bold",
    "Book",
    "Light",
    "Medium",
    "Regular",
    "Roman",
    "Semibold",
];

const _: () = assert!(STANDARD_STRINGS.len() == 391);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn standard_strings_match_appendix_a_landmarks() {
        assert_eq!(STANDARD_STRINGS[0], ".notdef");
        assert_eq!(STANDARD_STRINGS[1], "space");
        assert_eq!(STANDARD_STRINGS[15], "period");
        assert_eq!(STANDARD_STRINGS[34], "A");
        assert_eq!(STANDARD_STRINGS[170], "copyright");
        assert_eq!(STANDARD_STRINGS[383], "Black");
        assert_eq!(STANDARD_STRINGS[388], "Regular");
        assert_eq!(STANDARD_STRINGS[390], "Semibold");
    }

    #[test]
    fn type2_stack_batching_handles_long_curve_chains() {
        // Build a large convex 64-segment cubic ring in KAGE space -> exceeds 48-arg single op limit.
        let mut p = BezPath::new();
        let n = 64usize;
        let r = 70.0;
        let cx = 100.0;
        let cy = 100.0;
        for i in 0..n {
            let a0 = (i as f64) * std::f64::consts::TAU / (n as f64);
            let a1 = ((i + 1) as f64) * std::f64::consts::TAU / (n as f64);
            let p0 = Point::new(cx + r * a0.cos(), cy + r * a0.sin());
            let p3 = Point::new(cx + r * a1.cos(), cy + r * a1.sin());
            let k = (a1 - a0).tan() * (4.0 / 3.0) * 0.5;
            let c1 = Point::new(p0.x - k * r * a0.sin(), p0.y + k * r * a0.cos());
            let c2 = Point::new(p3.x + k * r * a1.sin(), p3.y - k * r * a1.cos());
            if i == 0 {
                p.move_to(p0);
            }
            p.curve_to(c1, c2, p3);
        }
        p.close_path();

        let metrics = FontMetrics::cff_default();
        let g = bezpath_to_cff_glyph("ring64", &p, &metrics, Some(1000)).unwrap();
        let bb = g.bbox.unwrap();
        let names = vec![".notdef".to_string(), "ring64".to_string()];
        let data = vec![
            CffGlyphData {
                charstring: vec![14],
                bbox: None,
                ..Default::default()
            },
            g,
        ];
        let cff_bytes = build_cff_table(
            "TestRing",
            &names,
            &data,
            &metrics,
            bb,
            "1.0",
            "TestRing",
            "TestRing Regular",
            "MIT",
            None,
        )
        .unwrap();

        let mut builder = write_fonts::FontBuilder::new();
        let head = write_fonts::tables::head::Head {
            units_per_em: 1000,
            x_min: bb.x_min,
            y_min: bb.y_min,
            x_max: bb.x_max,
            y_max: bb.y_max,
            ..Default::default()
        };
        let hhea = write_fonts::tables::hhea::Hhea::new(
            880.into(),
            (-120).into(),
            0.into(),
            1000.into(),
            0.into(),
            0.into(),
            bb.x_max.into(),
            1,
            0,
            0,
            2,
        );
        let maxp = write_fonts::tables::maxp::Maxp::new(2);
        let hmtx = write_fonts::tables::hmtx::Hmtx::new(
            vec![
                write_fonts::tables::hmtx::LongMetric::new(1000, 0),
                write_fonts::tables::hmtx::LongMetric::new(1000, bb.x_min),
            ],
            vec![],
        );
        let post = write_fonts::tables::post::Post {
            version: write_fonts::types::Version16Dot16::VERSION_3_0,
            ..Default::default()
        };
        builder
            .add_table(&head)
            .unwrap()
            .add_table(&hhea)
            .unwrap()
            .add_table(&maxp)
            .unwrap()
            .add_table(&hmtx)
            .unwrap()
            .add_table(&post)
            .unwrap()
            .add_raw(write_fonts::types::Tag::new(b"CFF "), cff_bytes);
        let otf = builder.build();

        use skrifa::MetadataProvider;
        let fref = read_fonts::FontRef::new(&otf).unwrap();
        let outlines = fref.outline_glyphs();
        let og = outlines.get(skrifa::GlyphId::new(1)).unwrap();

        struct CountPen(usize, usize);
        impl skrifa::outline::OutlinePen for CountPen {
            fn move_to(&mut self, _: f32, _: f32) {}
            fn line_to(&mut self, _: f32, _: f32) {}
            fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {
                self.0 += 1;
            }
            fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {
                self.1 += 1;
            }
            fn close(&mut self) {}
        }
        let mut pen = CountPen(0, 0);
        og.draw(
            skrifa::outline::DrawSettings::unhinted(
                skrifa::instance::Size::unscaled(),
                skrifa::instance::LocationRef::default(),
            ),
            &mut pen,
        )
        .unwrap();
        assert_eq!(pen.0, 0);
        assert_eq!(pen.1, 64);
    }

    #[test]
    fn cid_keyed_cff_fallback_decodes_cleanly() {
        let mut box_p = BezPath::new();
        box_p.move_to((20.0, 20.0));
        box_p.line_to((180.0, 20.0));
        box_p.line_to((180.0, 180.0));
        box_p.line_to((20.0, 180.0));
        box_p.close_path();

        let metrics = FontMetrics::cff_default();
        let g1 = bezpath_to_cff_glyph("cid1", &box_p, &metrics, Some(1000)).unwrap();
        let bb = g1.bbox.unwrap();
        let names = vec![".notdef".into(), "mj000001".into()];
        let data = vec![
            CffGlyphData {
                charstring: vec![14],
                bbox: None,
                ..Default::default()
            },
            g1,
        ];
        let cff_bytes = build_cff_table_impl(
            "CidTest",
            &names,
            &data,
            &metrics,
            bb,
            "1.0",
            "CidTest",
            "CidTest Regular",
            "MIT",
            None,
            true,
        )
        .unwrap();

        let mut builder = write_fonts::FontBuilder::new();
        let head = write_fonts::tables::head::Head {
            units_per_em: 1000,
            x_min: bb.x_min,
            y_min: bb.y_min,
            x_max: bb.x_max,
            y_max: bb.y_max,
            ..Default::default()
        };
        let hhea = write_fonts::tables::hhea::Hhea::new(
            880.into(),
            (-120).into(),
            0.into(),
            1000.into(),
            0.into(),
            0.into(),
            bb.x_max.into(),
            1,
            0,
            0,
            2,
        );
        let maxp = write_fonts::tables::maxp::Maxp::new(2);
        let hmtx = write_fonts::tables::hmtx::Hmtx::new(
            vec![
                write_fonts::tables::hmtx::LongMetric::new(1000, 0),
                write_fonts::tables::hmtx::LongMetric::new(1000, bb.x_min),
            ],
            vec![],
        );
        let post = write_fonts::tables::post::Post {
            version: write_fonts::types::Version16Dot16::VERSION_3_0,
            ..Default::default()
        };
        builder
            .add_table(&head)
            .unwrap()
            .add_table(&hhea)
            .unwrap()
            .add_table(&maxp)
            .unwrap()
            .add_table(&hmtx)
            .unwrap()
            .add_table(&post)
            .unwrap()
            .add_raw(write_fonts::types::Tag::new(b"CFF "), cff_bytes);
        let otf = builder.build();

        use skrifa::MetadataProvider;
        let fref = read_fonts::FontRef::new(&otf).unwrap();
        let cff_tbl = read_fonts::TableProvider::cff(&fref).unwrap();
        assert!(cff_tbl.charset(0).is_none()); // ROS CID-keyed font

        let outlines = fref.outline_glyphs();
        let og = outlines.get(skrifa::GlyphId::new(1)).unwrap();
        struct CheckPen(usize);
        impl skrifa::outline::OutlinePen for CheckPen {
            fn move_to(&mut self, _: f32, _: f32) {
                self.0 += 1;
            }
            fn line_to(&mut self, _: f32, _: f32) {
                self.0 += 1;
            }
            fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {}
            fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {}
            fn close(&mut self) {}
        }
        let mut pen = CheckPen(0);
        og.draw(
            skrifa::outline::DrawSettings::unhinted(
                skrifa::instance::Size::unscaled(),
                skrifa::instance::LocationRef::default(),
            ),
            &mut pen,
        )
        .unwrap();
        assert!(pen.0 >= 4);
    }

    #[test]
    fn type2_specialized_operators_roundtrip_exactly() {
        let metrics = FontMetrics::cff_default();
        // Exercise:
        // 1. hlineto/vlineto chain
        // 2. hvcurveto chain + trailing diagonal delta
        // 3. vhcurveto chain + trailing diagonal delta
        // 4. hhcurveto with leading odd dy1 & 2 curves
        // 5. vvcurveto with leading odd dx1 & 2 curves
        // 6. rlinecurve + rcurveline
        let ops = vec![
            DrawOp::MoveTo(100, 100),
            // h/v line chain -> hlineto
            DrawOp::Line(100, 0),
            DrawOp::Line(0, 50),
            DrawOp::Line(-40, 0),
            DrawOp::Line(0, 60),
            // hvcurveto 3-curve chain ending with non-zero dx3
            DrawOp::Curve(20, 0, 15, 10, 0, 30),
            DrawOp::Curve(0, 20, -10, 15, -30, 0),
            DrawOp::Curve(-15, 0, -10, -12, 7, -25),
            // MoveTo + vhcurveto 2-curve chain ending with non-zero dy3
            DrawOp::MoveTo(200, 300),
            DrawOp::Curve(0, 25, 12, 15, 25, 0),
            DrawOp::Curve(18, 0, 12, -10, -9, -22),
            // hhcurveto (leading odd dy1 + 2 curves ending horizontal)
            DrawOp::Curve(10, 7, 20, 15, 30, 0),
            DrawOp::Curve(25, 0, 15, -12, 20, 0),
            // vvcurveto (leading odd dx1 + 2 curves ending vertical)
            DrawOp::Curve(8, 12, 14, 20, 0, 30),
            DrawOp::Curve(0, 18, -12, 14, 0, 25),
            // rlinecurve (2 diagonal lines + 1 general curve)
            DrawOp::Line(11, 13),
            DrawOp::Line(-17, 19),
            DrawOp::Curve(11, 13, 17, 23, 29, 31),
            // MoveTo + rcurveline (2 general curves + 1 diagonal line)
            DrawOp::MoveTo(-50, 20),
            DrawOp::Curve(5, 9, 12, 14, 18, 22),
            DrawOp::Curve(7, 11, 13, 19, 21, 29),
            DrawOp::Line(13, -17),
        ];

        let mut encoded = Vec::new();
        encode_draw_ops(&ops, &mut encoded);
        encoded.push(14); // endchar

        // Confirm specialized Type 2 opcodes were emitted.
        for op_byte in [6u8, 31, 30, 27, 26, 25, 24] {
            assert!(
                encoded.contains(&op_byte),
                "expected specialized Type 2 opcode {op_byte} in {encoded:?}"
            );
        }

        // Compute ground-truth path points from DrawOp stream.
        #[derive(Debug, PartialEq)]
        enum Ev {
            M(i32, i32),
            L(i32, i32),
            C(i32, i32, i32, i32, i32, i32),
        }
        let mut expected = Vec::new();
        let (mut cx, mut cy) = (0i32, 0i32);
        for op in &ops {
            match *op {
                DrawOp::MoveTo(dx, dy) => {
                    cx += i32::from(dx);
                    cy += i32::from(dy);
                    expected.push(Ev::M(cx, cy));
                }
                DrawOp::Line(dx, dy) => {
                    cx += i32::from(dx);
                    cy += i32::from(dy);
                    expected.push(Ev::L(cx, cy));
                }
                DrawOp::Curve(dx1, dy1, dx2, dy2, dx3, dy3) => {
                    let x1 = cx + i32::from(dx1);
                    let y1 = cy + i32::from(dy1);
                    let x2 = x1 + i32::from(dx2);
                    let y2 = y1 + i32::from(dy2);
                    let x3 = x2 + i32::from(dx3);
                    let y3 = y2 + i32::from(dy3);
                    expected.push(Ev::C(x1, y1, x2, y2, x3, y3));
                    cx = x3;
                    cy = y3;
                }
            }
        }

        let bb = Bbox {
            x_min: -500,
            y_min: -500,
            x_max: 2000,
            y_max: 2000,
        };
        let names = vec![".notdef".to_string(), "specops".to_string()];
        let data = vec![
            CffGlyphData {
                charstring: vec![14],
                bbox: None,
                ..Default::default()
            },
            CffGlyphData {
                charstring: encoded,
                bbox: Some(bb),
                ..Default::default()
            },
        ];
        let cff_bytes = build_cff_table(
            "SpecOpsTest",
            &names,
            &data,
            &metrics,
            bb,
            "1.0",
            "SpecOpsTest",
            "SpecOpsTest Regular",
            "MIT",
            None,
        )
        .unwrap();

        let mut fb = write_fonts::FontBuilder::new();
        fb.add_table(&write_fonts::tables::head::Head {
            units_per_em: 1000,
            x_min: bb.x_min,
            y_min: bb.y_min,
            x_max: bb.x_max,
            y_max: bb.y_max,
            ..Default::default()
        })
        .unwrap()
        .add_table(&write_fonts::tables::hhea::Hhea::new(
            880.into(),
            (-120).into(),
            0.into(),
            1000.into(),
            0.into(),
            0.into(),
            bb.x_max.into(),
            1,
            0,
            0,
            2,
        ))
        .unwrap()
        .add_table(&write_fonts::tables::maxp::Maxp::new(2))
        .unwrap()
        .add_table(&write_fonts::tables::hmtx::Hmtx::new(
            vec![
                write_fonts::tables::hmtx::LongMetric::new(1000, 0),
                write_fonts::tables::hmtx::LongMetric::new(1000, 0),
            ],
            vec![],
        ))
        .unwrap()
        .add_table(&write_fonts::tables::post::Post {
            version: write_fonts::types::Version16Dot16::VERSION_3_0,
            ..Default::default()
        })
        .unwrap()
        .add_raw(write_fonts::types::Tag::new(b"CFF "), cff_bytes);
        let otf = fb.build();

        use skrifa::MetadataProvider;
        let fref = read_fonts::FontRef::new(&otf).unwrap();
        struct RecPen(Vec<Ev>);
        impl skrifa::outline::OutlinePen for RecPen {
            fn move_to(&mut self, x: f32, y: f32) {
                self.0.push(Ev::M(x.round() as i32, y.round() as i32));
            }
            fn line_to(&mut self, x: f32, y: f32) {
                self.0.push(Ev::L(x.round() as i32, y.round() as i32));
            }
            fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {}
            fn curve_to(
                &mut self,
                c1x: f32,
                c1y: f32,
                c2x: f32,
                c2y: f32,
                x: f32,
                y: f32,
            ) {
                self.0.push(Ev::C(
                    c1x.round() as i32,
                    c1y.round() as i32,
                    c2x.round() as i32,
                    c2y.round() as i32,
                    x.round() as i32,
                    y.round() as i32,
                ));
            }
            fn close(&mut self) {}
        }
        let mut pen = RecPen(Vec::new());
        fref.outline_glyphs()
            .get(skrifa::GlyphId::new(1))
            .unwrap()
            .draw(
                skrifa::outline::DrawSettings::unhinted(
                    skrifa::instance::Size::unscaled(),
                    skrifa::instance::LocationRef::default(),
                ),
                &mut pen,
            )
            .unwrap();
        assert_eq!(pen.0, expected);
    }
}
