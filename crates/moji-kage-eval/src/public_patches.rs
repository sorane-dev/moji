use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use kurbo::{BezPath, Shape};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_strokes,
    render_strokes,
};
use moji_kage_format::doc::{KageEntry, KageGlyph, StrokeKind, expand_doc_glyph, parse_kage_doc};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, Stroke, expand_glyph, parse_kage,
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use skrifa::GlyphId;

use crate::EvalError;
use crate::audit::{AuditTarget, collect_font_targets, has_oob};
use crate::corpus::SourceSet;
use crate::metrics::{compute_ious, count_enclosed_counters};
use crate::quality::{TopoSummary, compute_topology_summary, detect_t_junction_gaps};
use crate::raster::{
    TriStyleContactRow, rasterize_kage_path, render_tri_style_contact_sheet, write_png_rgba,
};
use crate::ref_font::RefFont;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PatchVerificationMetrics {
    pub mincho_iou_delta_mean: f64,
    pub mincho_iou_delta_min: f64,
    pub opened_counters_before: usize,
    pub opened_counters_after: usize,
    pub new_counters_before: usize,
    pub new_counters_after: usize,
    pub missing_marks_before: usize,
    pub missing_marks_after: usize,
    pub declared_t_gaps_before: usize,
    pub declared_t_gaps_after: usize,
    pub t_gaps_before: usize,
    pub t_gaps_after: usize,
    pub gothic_t_gaps_before: usize,
    pub gothic_t_gaps_after: usize,
    pub gothic_zero_ctr_before: usize,
    pub gothic_zero_ctr_after: usize,
    pub mincho_zero_ctr_before: usize,
    pub mincho_zero_ctr_after: usize,
    pub oob_before: usize,
    pub oob_after: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PublicKagePatch {
    pub kage_name: String,
    pub category: String,
    pub upstream_url: String,
    pub before_kage: String,
    pub after_kage: String,
    pub reason: String,
    pub affected_targets: usize,
    pub sample_targets: Vec<String>,
    pub metrics: PatchVerificationMetrics,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PublicKagePatchPack {
    pub schema_version: u32,
    pub generated_date: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dump_sha256: Option<String>,
    pub patches: Vec<PublicKagePatch>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PublicPatchAuditReport {
    pub public_targets_scanned: usize,
    pub public_evaluated: usize,
    pub candidate_nodes_checked: usize,
    pub patches_accepted: usize,
    pub total_affected_target_hits: usize,
    pub unique_affected_targets: usize,
    pub by_category: BTreeMap<String, usize>,
    pub public_missing_marks_glyphs: usize,
}

#[derive(Clone, Copy, Debug)]
struct TargetMetrics {
    iou_128: f64,
    topo: TopoSummary,
    m_decl: usize,
    m_prox: usize,
    g_decl: usize,
    g_prox: usize,
    ref_c: usize,
    m_c: usize,
    g_c: usize,
    g_ink: f64,
    g_valid: bool,
    oob: bool,
}

impl TargetMetrics {
    #[inline]
    fn t_gaps(self) -> usize {
        self.m_decl + self.m_prox
    }

    #[inline]
    fn g_tgaps(self) -> usize {
        self.g_decl + self.g_prox
    }

    #[inline]
    fn decl_tgaps(self) -> usize {
        self.m_decl + self.g_decl
    }

    #[inline]
    fn g_zero_ctr(self) -> usize {
        usize::from(self.ref_c > 0 && self.g_c == 0)
    }

    #[inline]
    fn m_zero_ctr(self) -> usize {
        usize::from(self.ref_c > 0 && self.m_c == 0)
    }

    #[inline]
    fn g_ctr_loss(self) -> usize {
        self.ref_c.saturating_sub(self.g_c)
    }
}

struct PatchedStore<'a> {
    base: &'a MemoryGlyphStore,
    patches: &'a HashMap<String, String>,
    trial: Option<(&'a str, &'a str)>,
}

impl<'a> GlyphStore for PatchedStore<'a> {
    fn get(&self, name: &str) -> Option<&str> {
        self.get_resolved(name).map(|(_, kage)| kage)
    }

    fn get_resolved<'b>(&self, name: &'b str) -> Option<(&'b str, &str)> {
        let Some((resolved, base_kage)) = self.base.get_resolved(name) else {
            if let Some((t_name, t_kage)) = self.trial
                && t_name == name
            {
                return Some((name, t_kage));
            }
            if let Some(p_kage) = self.patches.get(name) {
                return Some((name, p_kage.as_str()));
            }
            return None;
        };
        if let Some((t_name, t_kage)) = self.trial
            && t_name == resolved
        {
            return Some((resolved, t_kage));
        }
        if let Some(p_kage) = self.patches.get(resolved) {
            return Some((resolved, p_kage.as_str()));
        }
        Some((resolved, base_kage))
    }
}

#[inline]
fn path_has_finite_nonempty_bounds(path: &BezPath) -> bool {
    let bb = path.bounding_box();
    bb.width() > 0.0
        && bb.height() > 0.0
        && bb.x0.is_finite()
        && bb.y0.is_finite()
        && bb.x1.is_finite()
        && bb.y1.is_finite()
}

#[inline]
fn mask_ink_fraction(mask: &[u8]) -> f64 {
    let sum: u64 = mask.iter().map(|&v| u64::from(v)).sum();
    sum as f64 / (mask.len() as f64 * 255.0)
}

fn utc_date_string() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    // Howard Hinnant's civil-from-days algorithm in days since 1970-01-01.
    let z = secs.div_euclid(86_400) + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = y + i64::from(m <= 2);
    format!("{y:04}-{m:02}-{d:02}")
}

fn upstream_wiki_url(kage_name: &str) -> String {
    let base = kage_name.split('@').next().unwrap_or(kage_name).trim();
    format!("https://glyphwiki.org/wiki/{base}")
}

fn evaluate_target_with_store<S: GlyphStore>(
    store: &S,
    kage_name: &str,
    ref_128: &[u8],
    ref_c: usize,
    m_opts: &RenderOptions,
    g_opts: &GothicRenderOptions,
) -> Option<TargetMetrics> {
    let exp = expand_glyph(store, kage_name, m_opts.max_depth);
    if exp.strokes.is_empty() || !exp.missing_refs.is_empty() || exp.truncated_depth {
        return None;
    }
    let oob = has_oob(&exp.strokes);
    let m_path = render_strokes(&exp.strokes, m_opts).unwrap_or_default();
    let m_128 = rasterize_kage_path(&m_path, 128);
    let (iou_128, _) = compute_ious(&m_128, ref_128);
    let topo = compute_topology_summary(ref_128, &m_128);
    let (m_c, _) = count_enclosed_counters(&m_128, 128);
    let (m_decl, m_prox, _) = detect_t_junction_gaps(&exp.strokes, &m_128, ref_128);

    let g_path = render_gothic_strokes(&exp.strokes, g_opts).unwrap_or_default();
    let g_valid = path_has_finite_nonempty_bounds(&g_path);
    let g_128 = rasterize_kage_path(&g_path, 128);
    let g_ink = mask_ink_fraction(&g_128);
    let (g_c, _) = if g_valid {
        count_enclosed_counters(&g_128, 128)
    } else {
        (0, 0.0)
    };
    let (g_decl, g_prox, _) = if g_valid {
        detect_t_junction_gaps(&exp.strokes, &g_128, ref_128)
    } else {
        (0, 0, 0.0)
    };

    Some(TargetMetrics {
        iou_128,
        topo,
        m_decl,
        m_prox,
        g_decl,
        g_prox,
        ref_c,
        m_c,
        g_c,
        g_ink,
        g_valid,
        oob,
    })
}

fn collect_reachable_nodes(
    store: &MemoryGlyphStore,
    root_name: &str,
    depth: usize,
    seen: &mut HashSet<String>,
) {
    if depth > 12 {
        return;
    }
    let Some((resolved, raw)) = store.get_resolved(root_name) else {
        return;
    };
    if !seen.insert(resolved.to_string()) {
        return;
    }
    for stroke in parse_kage(raw) {
        if let Stroke::ComponentRef { name, .. } = stroke {
            collect_reachable_nodes(store, &name, depth + 1, seen);
        }
    }
}

#[derive(Clone, Copy)]
struct OrthoSeg {
    axis_coord: f64,
    span0: f64,
    span1: f64,
}

fn collect_ortho_segments(strokes: &[ExpandedStroke]) -> (Vec<OrthoSeg>, Vec<OrthoSeg>) {
    let mut horiz = Vec::new();
    let mut vert = Vec::new();
    for s in strokes {
        if let ExpandedStroke::Straight { p1, p2, .. } = *s {
            if (p2.y - p1.y).abs() <= 2.5 && (p2.x - p1.x).abs() >= 10.0 {
                horiz.push(OrthoSeg {
                    axis_coord: 0.5 * (p1.y + p2.y),
                    span0: p1.x.min(p2.x),
                    span1: p1.x.max(p2.x),
                });
            }
            if (p2.x - p1.x).abs() <= 2.5 && (p2.y - p1.y).abs() >= 10.0 {
                vert.push(OrthoSeg {
                    axis_coord: 0.5 * (p1.x + p2.x),
                    span0: p1.y.min(p2.y),
                    span1: p1.y.max(p2.y),
                });
            }
        }
    }
    (horiz, vert)
}

#[inline]
fn point_dist_to_seg_sq(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let dx = bx - ax;
    let dy = by - ay;
    let len_sq = dx * dx + dy * dy;
    if len_sq <= 1e-9 {
        return (px - ax).powi(2) + (py - ay).powi(2);
    }
    let t = (((px - ax) * dx + (py - ay) * dy) / len_sq).clamp(0.0, 1.0);
    let qx = ax + t * dx;
    let qy = ay + t * dy;
    (px - qx).powi(2) + (py - qy).powi(2)
}

fn point_touches_curve_or_sweep(px: f64, py: f64, strokes: &[ExpandedStroke]) -> bool {
    const MAX_SQ: f64 = 2.5 * 2.5;
    for s in strokes {
        match *s {
            ExpandedStroke::Straight { .. } => {}
            ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
                if point_dist_to_seg_sq(px, py, p1.x, p1.y, p2.x, p2.y) <= MAX_SQ {
                    return true;
                }
                let mut prev_x = p2.x;
                let mut prev_y = p2.y;
                for i in 1..=8 {
                    let t = f64::from(i) / 8.0;
                    let mt = 1.0 - t;
                    let qx = mt * mt * p2.x + 2.0 * mt * t * p3.x + t * t * p4.x;
                    let qy = mt * mt * p2.y + 2.0 * mt * t * p3.y + t * t * p4.y;
                    if point_dist_to_seg_sq(px, py, prev_x, prev_y, qx, qy) <= MAX_SQ {
                        return true;
                    }
                    prev_x = qx;
                    prev_y = qy;
                }
            }
            ExpandedStroke::Bend { p1, p2, p3, .. } => {
                if point_dist_to_seg_sq(px, py, p1.x, p1.y, p2.x, p2.y) <= MAX_SQ
                    || point_dist_to_seg_sq(px, py, p2.x, p2.y, p3.x, p3.y) <= MAX_SQ
                {
                    return true;
                }
            }
            ExpandedStroke::QuadCurve { p1, p2, p3, .. }
            | ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
                let mut prev_x = p1.x;
                let mut prev_y = p1.y;
                for i in 1..=8 {
                    let t = f64::from(i) / 8.0;
                    let mt = 1.0 - t;
                    let qx = mt * mt * p1.x + 2.0 * mt * t * p2.x + t * t * p3.x;
                    let qy = mt * mt * p1.y + 2.0 * mt * t * p2.y + t * t * p3.y;
                    if point_dist_to_seg_sq(px, py, prev_x, prev_y, qx, qy) <= MAX_SQ {
                        return true;
                    }
                    prev_x = qx;
                    prev_y = qy;
                }
            }
            ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
                let mut prev_x = p1.x;
                let mut prev_y = p1.y;
                for i in 1..=10 {
                    let t = f64::from(i) / 10.0;
                    let mt = 1.0 - t;
                    let qx = mt * mt * mt * p1.x
                        + 3.0 * mt * mt * t * p2.x
                        + 3.0 * mt * t * t * p3.x
                        + t * t * t * p4.x;
                    let qy = mt * mt * mt * p1.y
                        + 3.0 * mt * mt * t * p2.y
                        + 3.0 * mt * t * t * p3.y
                        + t * t * t * p4.y;
                    if point_dist_to_seg_sq(px, py, prev_x, prev_y, qx, qy) <= MAX_SQ {
                        return true;
                    }
                    prev_x = qx;
                    prev_y = qy;
                }
            }
            ExpandedStroke::FillShape { .. } => {}
        }
    }
    false
}

#[inline]
fn point_is_oob(x: f32, y: f32) -> bool {
    !(-15.0..=215.0).contains(&x) || !(-15.0..=215.0).contains(&y)
}

fn generate_oob_candidates(glyph: &KageGlyph) -> Vec<(KageGlyph, String)> {
    let has_any_oob = glyph.entries.iter().any(|e| match e {
        KageEntry::Stroke(s) => s.points.iter().any(|p| point_is_oob(p.x, p.y)),
        _ => false,
    });
    if !has_any_oob {
        return Vec::new();
    }
    let mut out = Vec::new();
    for (lo, hi, label) in [
        (0.0f32, 200.0f32, "clamp [0, 200]"),
        (-10.0f32, 210.0f32, "clamp [-10, 210]"),
    ] {
        let mut trial = glyph.clone();
        let mut modified = Vec::new();
        for (idx, entry) in trial.entries.iter_mut().enumerate() {
            if let KageEntry::Stroke(s) = entry
                && s.points.iter().any(|p| point_is_oob(p.x, p.y))
            {
                for pt in &mut s.points {
                    if point_is_oob(pt.x, pt.y) {
                        pt.x = pt.x.clamp(lo, hi);
                        pt.y = pt.y.clamp(lo, hi);
                    }
                }
                modified.push(idx);
            }
        }
        if !modified.is_empty() {
            out.push((trial, format!("Out-of-bounds stroke coordinates ({label})")));
        }
    }
    out
}

#[derive(Clone)]
struct GapSnap {
    entry_idx: usize,
    is_head: bool,
    is_horiz: bool,
    orig_coord: f32,
    target_coord: f32,
    new_code: Option<u32>,
    gap: f64,
    declared: bool,
}

#[inline]
fn clean_snap_coord(orig: f32, axis: f64) -> f32 {
    let rounded = if (axis - axis.round()).abs() <= 0.15 {
        axis.round()
    } else if axis > f64::from(orig) {
        axis.ceil()
    } else {
        axis.floor()
    };
    (rounded as f32).clamp(1.0, 199.0)
}

fn find_node_t_gap_snaps<S: GlyphStore>(
    glyph: &KageGlyph,
    store: &S,
    declared_only: bool,
) -> Vec<GapSnap> {
    find_node_t_gap_snaps_with_limits(glyph, store, declared_only, 5.0, 6.5)
}

fn find_node_t_gap_snaps_with_limits<S: GlyphStore>(
    glyph: &KageGlyph,
    store: &S,
    declared_only: bool,
    prox_h_max: f64,
    prox_v_max: f64,
) -> Vec<GapSnap> {
    let expanded = expand_doc_glyph(glyph, store, 12);
    let (horiz, vert) = collect_ortho_segments(&expanded.strokes);
    let is_declared_head = |raw: u32| matches!(raw % 100, 2 | 32);
    let is_declared_horiz_tail = |raw: u32| matches!(raw % 100, 2 | 23 | 32);
    let is_declared_vert_tail = |raw: u32| matches!(raw % 100, 2 | 32);

    let mut snaps = Vec::new();
    let h_max_gap = if declared_only { 10.5 } else { prox_h_max };
    let v_max_gap = if declared_only { 10.5 } else { prox_v_max };

    for (entry_idx, entry) in glyph.entries.iter().enumerate() {
        let KageEntry::Stroke(s) = entry else {
            continue;
        };
        if s.kind != StrokeKind::Straight || s.points.len() < 2 {
            continue;
        }
        let p1 = s.points[0];
        let p2 = s.points[s.points.len() - 1];
        let is_horiz = (p2.y - p1.y).abs() <= 2.5 && (p2.x - p1.x).abs() >= 10.0;
        let is_vert = (p2.x - p1.x).abs() <= 2.5 && (p2.y - p1.y).abs() >= 10.0;

        if is_horiz {
            for (is_head, pt, other, code, declared) in [
                (true, p1, p2, s.head, is_declared_head(s.head)),
                (false, p2, p1, s.tail, is_declared_horiz_tail(s.tail)),
            ] {
                if declared_only != declared {
                    continue;
                }
                let py = f64::from(pt.y);
                let px = f64::from(pt.x);
                let ox = f64::from(other.x);
                let already_connected = vert.iter().any(|v| {
                    py >= v.span0 - 2.0 && py <= v.span1 + 2.0 && (v.axis_coord - px).abs() <= 0.5
                });
                if already_connected {
                    continue;
                }
                let mut best: Option<(f64, f64)> = None;
                for v in &vert {
                    if py < v.span0 - 1.5 || py > v.span1 + 1.5 {
                        continue;
                    }
                    if (v.axis_coord - px) * (ox - px) >= 0.0 {
                        continue;
                    }
                    let gap = (v.axis_coord - px).abs();
                    if gap > 0.25 && gap <= h_max_gap && best.is_none_or(|(bg, _)| gap < bg) {
                        best = Some((gap, v.axis_coord));
                    }
                }
                if let Some((gap, vx)) = best {
                    let vx_clamped = clean_snap_coord(pt.x, vx);
                    snaps.push(GapSnap {
                        entry_idx,
                        is_head,
                        is_horiz: true,
                        orig_coord: pt.x,
                        target_coord: vx_clamped,
                        new_code: None,
                        gap,
                        declared,
                    });
                    if !declared && code % 100 == 0 {
                        snaps.push(GapSnap {
                            entry_idx,
                            is_head,
                            is_horiz: true,
                            orig_coord: pt.x,
                            target_coord: vx_clamped,
                            new_code: Some((code / 100) * 100 + 2),
                            gap,
                            declared,
                        });
                    }
                }
                if declared_only
                    && best.is_none_or(|(g, _)| g >= 5.0)
                    && !point_touches_curve_or_sweep(px, py, &expanded.strokes)
                {
                    let cleared = (code / 100) * 100;
                    if cleared != code {
                        snaps.push(GapSnap {
                            entry_idx,
                            is_head,
                            is_horiz: true,
                            orig_coord: pt.x,
                            target_coord: pt.x,
                            new_code: Some(cleared),
                            gap: best.map_or(0.0, |(g, _)| g),
                            declared: true,
                        });
                    }
                }
            }
        }
        if is_vert {
            for (is_head, pt, other, code, declared) in [
                (true, p1, p2, s.head, is_declared_head(s.head)),
                (false, p2, p1, s.tail, is_declared_vert_tail(s.tail)),
            ] {
                if declared_only != declared {
                    continue;
                }
                let px = f64::from(pt.x);
                let py = f64::from(pt.y);
                let oy = f64::from(other.y);
                let already_connected = horiz.iter().any(|h| {
                    px >= h.span0 - 2.0 && px <= h.span1 + 2.0 && (h.axis_coord - py).abs() <= 0.5
                });
                if already_connected {
                    continue;
                }
                let mut best: Option<(f64, f64)> = None;
                for h in &horiz {
                    if px < h.span0 - 1.5 || px > h.span1 + 1.5 {
                        continue;
                    }
                    if (h.axis_coord - py) * (oy - py) >= 0.0 {
                        continue;
                    }
                    let gap = (h.axis_coord - py).abs();
                    if gap > 0.25 && gap <= v_max_gap && best.is_none_or(|(bg, _)| gap < bg) {
                        best = Some((gap, h.axis_coord));
                    }
                }
                if let Some((gap, hy)) = best {
                    let hy_clamped = clean_snap_coord(pt.y, hy);
                    snaps.push(GapSnap {
                        entry_idx,
                        is_head,
                        is_horiz: false,
                        orig_coord: pt.y,
                        target_coord: hy_clamped,
                        new_code: None,
                        gap,
                        declared,
                    });
                    if !declared && code % 100 == 0 {
                        snaps.push(GapSnap {
                            entry_idx,
                            is_head,
                            is_horiz: false,
                            orig_coord: pt.y,
                            target_coord: hy_clamped,
                            new_code: Some((code / 100) * 100 + 32),
                            gap,
                            declared,
                        });
                    }
                }
                if declared_only
                    && best.is_none_or(|(g, _)| g >= 5.0)
                    && !point_touches_curve_or_sweep(px, py, &expanded.strokes)
                {
                    let cleared = (code / 100) * 100;
                    if cleared != code {
                        snaps.push(GapSnap {
                            entry_idx,
                            is_head,
                            is_horiz: false,
                            orig_coord: pt.y,
                            target_coord: pt.y,
                            new_code: Some(cleared),
                            gap: best.map_or(0.0, |(g, _)| g),
                            declared: true,
                        });
                    }
                }
            }
        }
    }
    snaps
}

fn apply_snap(glyph: &mut KageGlyph, snap: &GapSnap) {
    let Some(KageEntry::Stroke(s)) = glyph.entries.get_mut(snap.entry_idx) else {
        return;
    };
    if s.points.len() < 2 {
        return;
    }
    let idx = if snap.is_head { 0 } else { s.points.len() - 1 };
    if snap.is_horiz {
        s.points[idx].x = snap.target_coord;
    } else {
        s.points[idx].y = snap.target_coord;
    }
    if let Some(code) = snap.new_code {
        if snap.is_head {
            s.head = code;
        } else {
            s.tail = code;
        }
    }
}

fn generate_tgap_candidates<S: GlyphStore>(
    glyph: &KageGlyph,
    store: &S,
    declared_only: bool,
) -> Vec<(KageGlyph, String)> {
    generate_tgap_candidates_with_limits(glyph, store, declared_only, 5.0, 6.5)
}

fn generate_tgap_candidates_with_limits<S: GlyphStore>(
    glyph: &KageGlyph,
    store: &S,
    declared_only: bool,
    prox_h_max: f64,
    prox_v_max: f64,
) -> Vec<(KageGlyph, String)> {
    let snaps = find_node_t_gap_snaps_with_limits(glyph, store, declared_only, prox_h_max, prox_v_max);
    if snaps.is_empty() {
        return Vec::new();
    }

    // Group symmetric twin parallel stems (same axis/end/declaration/code and matching coords)
    // so symmetric shapes (e.g., 鹿's inner stems) never emit an asymmetric single-stroke fix.
    let mut assigned = vec![false; snaps.len()];
    let mut groups: Vec<Vec<usize>> = Vec::new();
    for i in 0..snaps.len() {
        if assigned[i] {
            continue;
        }
        assigned[i] = true;
        let mut grp = vec![i];
        let a = &snaps[i];
        for j in (i + 1)..snaps.len() {
            if assigned[j] {
                continue;
            }
            let b = &snaps[j];
            if a.is_horiz == b.is_horiz
                && a.is_head == b.is_head
                && a.declared == b.declared
                && a.new_code == b.new_code
                && (a.target_coord - b.target_coord).abs() <= 1.0
                && (a.orig_coord - b.orig_coord).abs() <= 1.5
            {
                assigned[j] = true;
                grp.push(j);
            }
        }
        groups.push(grp);
    }

    let mut out = Vec::new();
    let mut code_preserving_groups = 0usize;
    let mut code_preserving_snaps = 0usize;
    let mut code_clearing_groups = 0usize;
    let mut code_clearing_snaps = 0usize;
    for grp in &groups {
        let first = &snaps[grp[0]];
        let mut trial = glyph.clone();
        for &idx in grp {
            apply_snap(&mut trial, &snaps[idx]);
        }
        let is_clear_only =
            (first.target_coord - first.orig_coord).abs() < 1e-4 && first.new_code.is_some();
        if is_clear_only {
            code_clearing_groups += 1;
            code_clearing_snaps += grp.len();
        } else if first.new_code.is_none() {
            code_preserving_groups += 1;
            code_preserving_snaps += grp.len();
        }
        let kind_lbl = if first.declared {
            "declared T-junction"
        } else {
            "proximity T-junction"
        };
        let axis_lbl = if first.is_horiz { "x" } else { "y" };
        let end_lbl = if first.is_head { "head" } else { "tail" };
        let desc = if is_clear_only {
            let new_c = first.new_code.unwrap_or(0);
            if grp.len() == 1 {
                format!(
                    "Clear false declared T-junction code on stroke #{} {end_lbl} -> {new_c}",
                    first.entry_idx
                )
            } else {
                let ids: Vec<String> = grp
                    .iter()
                    .map(|&idx| format!("#{}", snaps[idx].entry_idx))
                    .collect();
                format!(
                    "Clear false declared T-junction code on paired strokes [{}] {end_lbl} -> {new_c}",
                    ids.join(",")
                )
            }
        } else if grp.len() == 1 {
            format!(
                "Snap {kind_lbl} stroke #{} {end_lbl} {axis_lbl}->{:.0} (gap {:.1})",
                first.entry_idx, first.target_coord, first.gap
            )
        } else {
            let ids: Vec<String> = grp
                .iter()
                .map(|&idx| format!("#{}", snaps[idx].entry_idx))
                .collect();
            format!(
                "Snap {kind_lbl} paired strokes [{}] {end_lbl} {axis_lbl}->{:.0} (gap {:.1})",
                ids.join(","),
                first.target_coord,
                first.gap
            )
        };
        out.push((trial, desc));
    }

    // Also try simultaneous snaps when >=2 code-preserving snap groups exist in the same node.
    if code_preserving_groups >= 2 {
        let mut trial = glyph.clone();
        for snap in snaps.iter().filter(|s| s.new_code.is_none()) {
            apply_snap(&mut trial, snap);
        }
        out.push((
            trial,
            format!("Snap {code_preserving_snaps} T-junction endpoints simultaneously"),
        ));
    }
    if code_clearing_groups >= 2 {
        let mut trial = glyph.clone();
        for snap in snaps
            .iter()
            .filter(|s| s.new_code.is_some() && (s.target_coord - s.orig_coord).abs() < 1e-4)
        {
            apply_snap(&mut trial, snap);
        }
        out.push((
            trial,
            format!("Clear {code_clearing_snaps} false declared T-junction codes simultaneously"),
        ));
    }
    out
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum PatchCategory {
    OobCoords,
    DeclaredTGap,
    ProximityTGap,
    IvsAliasFix,
}

impl PatchCategory {
    const fn as_str(self) -> &'static str {
        match self {
            Self::OobCoords => "oob_coords",
            Self::DeclaredTGap => "declared_t_gap",
            Self::ProximityTGap => "proximity_t_gap",
            Self::IvsAliasFix => "ivs_alias_fix",
        }
    }
}

#[inline]
fn passes_hard_per_target(before: &TargetMetrics, after: &TargetMetrics) -> bool {
    if before.g_valid && !after.g_valid {
        return false;
    }
    if after.g_ink > 0.55f64.max(before.g_ink + 0.005) {
        return false;
    }
    if after.topo.missing_marks > before.topo.missing_marks
        || after.topo.opened_counters > before.topo.opened_counters
        || after.topo.new_counters > before.topo.new_counters
    {
        return false;
    }
    if (before.m_c > 0 && after.m_c == 0) || (before.g_c > 0 && after.g_c == 0) {
        return false;
    }
    if after.g_ctr_loss() > before.g_ctr_loss() {
        return false;
    }
    if after.iou_128 + 0.004 < before.iou_128 {
        return false;
    }
    if !before.oob && after.oob {
        return false;
    }
    true
}

fn summarize_pair(before: &[TargetMetrics], after: &[TargetMetrics]) -> PatchVerificationMetrics {
    let n = before.len().max(1) as f64;
    let mut sum_delta = 0.0f64;
    let mut min_delta = f64::INFINITY;
    let mut m = PatchVerificationMetrics {
        mincho_iou_delta_mean: 0.0,
        mincho_iou_delta_min: 0.0,
        opened_counters_before: 0,
        opened_counters_after: 0,
        new_counters_before: 0,
        new_counters_after: 0,
        missing_marks_before: 0,
        missing_marks_after: 0,
        declared_t_gaps_before: 0,
        declared_t_gaps_after: 0,
        t_gaps_before: 0,
        t_gaps_after: 0,
        gothic_t_gaps_before: 0,
        gothic_t_gaps_after: 0,
        gothic_zero_ctr_before: 0,
        gothic_zero_ctr_after: 0,
        mincho_zero_ctr_before: 0,
        mincho_zero_ctr_after: 0,
        oob_before: 0,
        oob_after: 0,
    };

    for (b, a) in before.iter().zip(after.iter()) {
        let delta = a.iou_128 - b.iou_128;
        sum_delta += delta;
        min_delta = min_delta.min(delta);
        m.opened_counters_before += b.topo.opened_counters;
        m.opened_counters_after += a.topo.opened_counters;
        m.new_counters_before += b.topo.new_counters;
        m.new_counters_after += a.topo.new_counters;
        m.missing_marks_before += b.topo.missing_marks;
        m.missing_marks_after += a.topo.missing_marks;
        m.declared_t_gaps_before += b.decl_tgaps();
        m.declared_t_gaps_after += a.decl_tgaps();
        m.t_gaps_before += b.t_gaps();
        m.t_gaps_after += a.t_gaps();
        m.gothic_t_gaps_before += b.g_tgaps();
        m.gothic_t_gaps_after += a.g_tgaps();
        m.gothic_zero_ctr_before += b.g_zero_ctr();
        m.gothic_zero_ctr_after += a.g_zero_ctr();
        m.mincho_zero_ctr_before += b.m_zero_ctr();
        m.mincho_zero_ctr_after += a.m_zero_ctr();
        m.oob_before += usize::from(b.oob);
        m.oob_after += usize::from(a.oob);
    }

    m.mincho_iou_delta_mean = sum_delta / n;
    m.mincho_iou_delta_min = if min_delta.is_finite() {
        min_delta
    } else {
        0.0
    };
    m
}

fn passes_aggregate_gate(category: PatchCategory, m: &PatchVerificationMetrics) -> bool {
    if m.new_counters_after > m.new_counters_before
        || m.missing_marks_after > m.missing_marks_before
        || m.opened_counters_after > m.opened_counters_before
        || m.gothic_zero_ctr_after > m.gothic_zero_ctr_before
        || m.mincho_zero_ctr_after > m.mincho_zero_ctr_before
    {
        return false;
    }
    match category {
        PatchCategory::OobCoords => m.oob_after < m.oob_before && m.mincho_iou_delta_mean >= -0.005,
        PatchCategory::DeclaredTGap => {
            (m.declared_t_gaps_after < m.declared_t_gaps_before
                || m.opened_counters_after < m.opened_counters_before)
                && m.declared_t_gaps_after <= m.declared_t_gaps_before
                && m.t_gaps_after <= m.t_gaps_before
                && m.gothic_t_gaps_after <= m.gothic_t_gaps_before
                && m.mincho_iou_delta_mean >= 0.0
        }
        PatchCategory::ProximityTGap => {
            (m.opened_counters_after < m.opened_counters_before
                || m.gothic_zero_ctr_after < m.gothic_zero_ctr_before
                || m.mincho_zero_ctr_after < m.mincho_zero_ctr_before
                || (m.t_gaps_after < m.t_gaps_before
                    && m.gothic_t_gaps_after < m.gothic_t_gaps_before))
                && m.t_gaps_after <= m.t_gaps_before
                && m.gothic_t_gaps_after <= m.gothic_t_gaps_before
                && m.mincho_iou_delta_mean >= 0.0
        }
        PatchCategory::IvsAliasFix => {
            m.declared_t_gaps_after <= m.declared_t_gaps_before
                && m.t_gaps_after <= m.t_gaps_before
                && m.gothic_t_gaps_after <= m.gothic_t_gaps_before
                && m.mincho_iou_delta_mean >= 0.02
        }
    }
}

fn candidate_rank(
    m: &PatchVerificationMetrics,
) -> (usize, usize, usize, usize, usize, usize, usize, i64) {
    let fixed_oob = m.oob_before.saturating_sub(m.oob_after);
    let fixed_open = m
        .opened_counters_before
        .saturating_sub(m.opened_counters_after);
    let fixed_zero = m
        .gothic_zero_ctr_before
        .saturating_sub(m.gothic_zero_ctr_after)
        + m.mincho_zero_ctr_before
            .saturating_sub(m.mincho_zero_ctr_after);
    let fixed_decl = m
        .declared_t_gaps_before
        .saturating_sub(m.declared_t_gaps_after);
    let fixed_t = m.t_gaps_before.saturating_sub(m.t_gaps_after);
    let fixed_g = m.gothic_t_gaps_before.saturating_sub(m.gothic_t_gaps_after);
    let fixed_new = m.new_counters_before.saturating_sub(m.new_counters_after);
    let iou_micros = (m.mincho_iou_delta_mean * 1_000_000.0).round() as i64;
    (
        fixed_oob,
        fixed_open,
        fixed_zero,
        fixed_decl,
        fixed_new,
        fixed_t + fixed_g,
        fixed_g,
        iou_micros,
    )
}

#[allow(clippy::too_many_arguments)]
fn eval_candidate_across_targets(
    targets: &[AuditTarget],
    affected: &[usize],
    ref_cache: &HashMap<usize, (Vec<u8>, usize)>,
    store: &MemoryGlyphStore,
    patches: &HashMap<String, String>,
    node_name: &str,
    cand_raw: &str,
    before_metrics: &[TargetMetrics],
    m_opts: &RenderOptions,
    g_opts: &GothicRenderOptions,
) -> Option<Vec<TargetMetrics>> {
    let patched = PatchedStore {
        base: store,
        patches,
        trial: Some((node_name, cand_raw)),
    };
    let mut after_metrics = Vec::with_capacity(affected.len());
    // Evaluate in chunks so any hard per-target violation aborts early on large shared parts.
    for (chunk_idx, chunk) in affected.chunks(32).enumerate() {
        let base_offset = chunk_idx * 32;
        let chunk_res: Option<Vec<TargetMetrics>> = chunk
            .par_iter()
            .enumerate()
            .map(|(offset, &t_idx)| {
                let b = &before_metrics[base_offset + offset];
                let (ref_128, ref_c) = &ref_cache[&t_idx];
                let a = evaluate_target_with_store(
                    &patched,
                    &targets[t_idx].kage_name,
                    ref_128,
                    *ref_c,
                    m_opts,
                    g_opts,
                )?;
                passes_hard_per_target(b, &a).then_some(a)
            })
            .collect();
        after_metrics.extend(chunk_res?);
    }
    Some(after_metrics)
}

#[derive(Clone)]
struct VisualSample {
    target_idx: usize,
    node_name: String,
    category: PatchCategory,
    score: usize,
    before_iou: f64,
    after_iou: f64,
    gap_gain: usize,
}

#[allow(clippy::too_many_arguments)]
pub fn run_public_patch_audit(
    store: &MemoryGlyphStore,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    ai_match_kinds: Option<&HashMap<String, String>>,
    mincho_params: &MinchoParams,
    gothic_params: &GothicParams,
    dump_sha256: Option<String>,
    out_dir: &Path,
) -> Result<PublicPatchAuditReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    let (ipamj_targets, _) = collect_font_targets(store, ipamj, SourceSet::Ipamj, None);
    let mut public_targets: Vec<AuditTarget> = ipamj_targets
        .into_iter()
        .filter(|t| !t.match_kind.starts_with("ai_jgj_"))
        .collect();
    if let Some(gj) = acgjm {
        let (gj_targets, _) = collect_font_targets(store, gj, SourceSet::Acgjm, ai_match_kinds);
        public_targets.extend(
            gj_targets
                .into_iter()
                .filter(|t| !t.match_kind.starts_with("ai_jgj_")),
        );
    }
    let public_targets_scanned = public_targets.len();

    let m_opts = RenderOptions {
        params: *mincho_params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let g_opts = GothicRenderOptions {
        params: *gothic_params,
        max_depth: 12,
        remove_overlaps: false,
    };

    // Build reverse dependency index: resolved component/root name -> public target indices.
    let per_target_nodes: Vec<HashSet<String>> = public_targets
        .par_iter()
        .map(|t| {
            let mut set = HashSet::new();
            collect_reachable_nodes(store, &t.kage_name, 0, &mut set);
            set
        })
        .collect();
    let mut node_to_targets: HashMap<String, Vec<usize>> = HashMap::new();
    for (t_idx, set) in per_target_nodes.into_iter().enumerate() {
        for node in set {
            node_to_targets.entry(node).or_default().push(t_idx);
        }
    }
    for list in node_to_targets.values_mut() {
        list.sort_unstable();
        list.dedup();
    }

    // Parallel baseline scan across all public targets (no mask retention yet).
    let baseline: Vec<Result<Option<TargetMetrics>, EvalError>> = public_targets
        .par_iter()
        .map(|t| {
            let rf = match t.source {
                SourceSet::Ipamj => ipamj,
                SourceSet::Acgjm => acgjm.expect("acgjm target requires acgjm RefFont"),
            };
            let ref_path = rf.extract_kage_outline(t.gid)?;
            if ref_path.elements().is_empty() {
                return Ok(None);
            }
            let ref_128 = rasterize_kage_path(&ref_path, 128);
            let (ref_c, _) = count_enclosed_counters(&ref_128, 128);
            Ok(evaluate_target_with_store(
                store,
                &t.kage_name,
                &ref_128,
                ref_c,
                &m_opts,
                &g_opts,
            ))
        })
        .collect();

    let mut base_metrics: Vec<Option<TargetMetrics>> = Vec::with_capacity(public_targets_scanned);
    for item in baseline {
        base_metrics.push(item?);
    }
    let public_evaluated = base_metrics.iter().filter(|m| m.is_some()).count();

    // Emit public_missing_marks.tsv for upstream/editorial visibility.
    let mut missing_tsv = BufWriter::new(File::create(out_dir.join("public_missing_marks.tsv"))?);
    writeln!(
        missing_tsv,
        "source\tkage_name\tmatch_kind\tcp\tblock\tiou_128\tmissing_marks\topened_counters\tnew_counters"
    )?;
    let mut public_missing_marks_glyphs = 0usize;
    let mut missing_rows: Vec<(usize, &TargetMetrics)> = Vec::new();
    for (idx, m_opt) in base_metrics.iter().enumerate() {
        if let Some(m) = m_opt
            && m.topo.missing_marks > 0
        {
            public_missing_marks_glyphs += 1;
            missing_rows.push((idx, m));
        }
    }
    missing_rows.sort_by(|a, b| {
        b.1.topo
            .missing_marks
            .cmp(&a.1.topo.missing_marks)
            .then_with(|| a.1.iou_128.total_cmp(&b.1.iou_128))
            .then_with(|| {
                public_targets[a.0]
                    .kage_name
                    .cmp(&public_targets[b.0].kage_name)
            })
    });
    for (idx, m) in missing_rows {
        let t = &public_targets[idx];
        let src = match t.source {
            SourceSet::Ipamj => "IPAmj",
            SourceSet::Acgjm => "acgjm",
        };
        writeln!(
            missing_tsv,
            "{src}\t{}\t{}\t{}\t{}\t{:.4}\t{}\t{}\t{}",
            t.kage_name,
            t.match_kind,
            t.cp_str,
            t.unicode_block,
            m.iou_128,
            m.topo.missing_marks,
            m.topo.opened_counters,
            m.topo.new_counters
        )?;
    }
    missing_tsv.flush()?;

    // Flag defective targets and collect touched resolved nodes.
    #[derive(Default, Clone, Copy)]
    struct NodeFlags {
        oob: bool,
        decl_tgap: bool,
        prox_tgap: bool,
    }
    let mut node_flags: HashMap<String, NodeFlags> = HashMap::new();
    for (idx, m_opt) in base_metrics.iter().enumerate() {
        let Some(m) = m_opt else { continue };
        let is_oob = m.oob;
        let is_decl = m.decl_tgaps() > 0;
        let is_prox = (m.m_prox > 0 || m.g_prox > 0)
            && (m.topo.opened_counters > 0
                || m.g_zero_ctr() > 0
                || m.m_zero_ctr() > 0
                || (m.m_prox > 0 && m.g_prox > 0));
        if !is_oob && !is_decl && !is_prox {
            continue;
        }
        let mut nodes = HashSet::new();
        collect_reachable_nodes(store, &public_targets[idx].kage_name, 0, &mut nodes);
        for n in nodes {
            let f = node_flags.entry(n).or_default();
            f.oob |= is_oob;
            f.decl_tgap |= is_decl;
            f.prox_tgap |= is_prox;
        }
    }

    let mut candidate_nodes: Vec<(String, NodeFlags, usize)> = node_flags
        .into_iter()
        .map(|(n, f)| {
            let aff_len = node_to_targets.get(&n).map_or(0, Vec::len);
            (n, f, aff_len)
        })
        .collect();
    candidate_nodes.sort_by(|a, b| {
        b.1.oob
            .cmp(&a.1.oob)
            .then_with(|| b.1.decl_tgap.cmp(&a.1.decl_tgap))
            .then_with(|| b.2.cmp(&a.2))
            .then_with(|| a.0.cmp(&b.0))
    });

    let candidate_nodes_checked = candidate_nodes.len();
    let mut working_patches: HashMap<String, String> = HashMap::new();
    let mut ref_cache: HashMap<usize, (Vec<u8>, usize)> = HashMap::new();
    let mut patches: Vec<PublicKagePatch> = Vec::new();
    let mut unique_affected = HashSet::new();
    let mut by_category: BTreeMap<String, usize> = BTreeMap::new();
    let mut visual_samples: Vec<VisualSample> = Vec::new();

    for (node_name, flags, _) in candidate_nodes {
        let Some(orig_raw) = store.get_exact(&node_name).map(str::to_string) else {
            continue;
        };
        let Some(raw_affected) = node_to_targets.get(&node_name) else {
            continue;
        };
        let affected: Vec<usize> = raw_affected
            .iter()
            .copied()
            .filter(|t_idx| base_metrics[*t_idx].is_some())
            .collect();
        if affected.is_empty() {
            continue;
        }

        // Quick structural pre-check before touching RefFont cache so clean shared components skip in <1us.
        let mut cur_raw = working_patches
            .get(&node_name)
            .cloned()
            .unwrap_or_else(|| orig_raw.clone());
        let Ok(init_glyph) = parse_kage_doc(&cur_raw) else {
            continue;
        };
        let quick_has_cands = {
            let ro_store = PatchedStore {
                base: store,
                patches: &working_patches,
                trial: None,
            };
            (flags.oob && !generate_oob_candidates(&init_glyph).is_empty())
                || (flags.decl_tgap
                    && !find_node_t_gap_snaps(&init_glyph, &ro_store, true).is_empty())
                || (flags.prox_tgap
                    && !find_node_t_gap_snaps(&init_glyph, &ro_store, false).is_empty())
        };
        if !quick_has_cands {
            continue;
        }

        // Populate ref_cache lazily only for affected targets of nodes with concrete candidate edits.
        for &t_idx in &affected {
            if let std::collections::hash_map::Entry::Vacant(e) = ref_cache.entry(t_idx) {
                let t = &public_targets[t_idx];
                let rf = match t.source {
                    SourceSet::Ipamj => ipamj,
                    SourceSet::Acgjm => acgjm.expect("acgjm target requires acgjm RefFont"),
                };
                let ref_path = rf.extract_kage_outline(t.gid)?;
                let ref_128 = rasterize_kage_path(&ref_path, 128);
                let (ref_c, _) = count_enclosed_counters(&ref_128, 128);
                e.insert((ref_128, ref_c));
            }
        }

        // Compute current baseline across affected targets under current working_patches.
        let cur_before_metrics: Vec<TargetMetrics> = {
            let ro_store = PatchedStore {
                base: store,
                patches: &working_patches,
                trial: None,
            };
            affected
                .par_iter()
                .map(|&t_idx| {
                    let (ref_128, ref_c) = &ref_cache[&t_idx];
                    evaluate_target_with_store(
                        &ro_store,
                        &public_targets[t_idx].kage_name,
                        ref_128,
                        *ref_c,
                        &m_opts,
                        &g_opts,
                    )
                    .unwrap_or_else(|| base_metrics[t_idx].unwrap())
                })
                .collect()
        };

        let mut step_before = cur_before_metrics.clone();
        let initial_before_raw = cur_raw.clone();
        let mut accepted_category: Option<PatchCategory> = None;
        let mut reasons: Vec<String> = Vec::new();
        let mut seen_raws = HashSet::new();
        seen_raws.insert(cur_raw.clone());

        let mut categories = Vec::new();
        if flags.oob {
            categories.push(PatchCategory::OobCoords);
        }
        if flags.decl_tgap {
            categories.push(PatchCategory::DeclaredTGap);
        }
        if flags.prox_tgap {
            categories.push(PatchCategory::ProximityTGap);
        }

        for round in 0..4 {
            let Ok(cur_glyph) = parse_kage_doc(&cur_raw) else {
                break;
            };
            let mut trials: Vec<(PatchCategory, KageGlyph, String)> = Vec::new();
            let ro_store = PatchedStore {
                base: store,
                patches: &working_patches,
                trial: Some((node_name.as_str(), cur_raw.as_str())),
            };

            for &cat in &categories {
                let produced = match cat {
                    PatchCategory::OobCoords if round == 0 => generate_oob_candidates(&cur_glyph),
                    PatchCategory::DeclaredTGap => {
                        generate_tgap_candidates(&cur_glyph, &ro_store, true)
                    }
                    PatchCategory::ProximityTGap => {
                        generate_tgap_candidates(&cur_glyph, &ro_store, false)
                    }
                    PatchCategory::OobCoords | PatchCategory::IvsAliasFix => Vec::new(),
                };
                for (tg, why) in produced {
                    trials.push((cat, tg, why));
                }
            }
            if trials.is_empty() {
                break;
            }

            let mut best_for_round: Option<(
                PatchCategory,
                String,
                String,
                Vec<TargetMetrics>,
                PatchVerificationMetrics,
            )> = None;

            for (cat, trial_g, why) in trials {
                let cand_raw = trial_g.to_kage_string();
                if !seen_raws.insert(cand_raw.clone()) {
                    continue;
                }
                if parse_kage_doc(&cand_raw).is_err() {
                    continue;
                }
                let Some(cand_after) = eval_candidate_across_targets(
                    &public_targets,
                    &affected,
                    &ref_cache,
                    store,
                    &working_patches,
                    &node_name,
                    &cand_raw,
                    &step_before,
                    &m_opts,
                    &g_opts,
                ) else {
                    continue;
                };
                let summary = summarize_pair(&step_before, &cand_after);
                if passes_aggregate_gate(cat, &summary)
                    && best_for_round
                        .as_ref()
                        .is_none_or(|b| candidate_rank(&summary) > candidate_rank(&b.4))
                {
                    best_for_round = Some((cat, cand_raw, why, cand_after, summary));
                }
            }

            let Some((win_cat, win_raw, win_why, win_after, _)) = best_for_round else {
                break;
            };
            if accepted_category.is_none() || win_cat == PatchCategory::OobCoords {
                accepted_category = Some(win_cat);
            }
            cur_raw = win_raw;
            step_before = win_after;
            reasons.push(win_why);
        }

        if cur_raw != initial_before_raw
            && let Some(cat) = accepted_category
        {
            let final_summary = summarize_pair(&cur_before_metrics, &step_before);
            let mut sample_ranked: Vec<(usize, f64, usize)> = affected
                .iter()
                .zip(cur_before_metrics.iter().zip(step_before.iter()))
                .map(|(&t_idx, (b, a))| {
                    let gap_gain = b.oob.saturating_sub_diff(a.oob) * 10
                        + b.topo
                            .opened_counters
                            .saturating_sub(a.topo.opened_counters)
                            * 5
                        + b.decl_tgaps().saturating_sub(a.decl_tgaps()) * 3
                        + b.t_gaps().saturating_sub(a.t_gaps())
                        + b.g_tgaps().saturating_sub(a.g_tgaps());
                    let score =
                        gap_gain * 100 + ((a.iou_128 - b.iou_128).max(0.0) * 1000.0) as usize;
                    (t_idx, a.iou_128 - b.iou_128, score)
                })
                .collect();
            sample_ranked.sort_by(|a, b| b.2.cmp(&a.2).then_with(|| a.0.cmp(&b.0)));

            let sample_targets: Vec<String> = sample_ranked
                .iter()
                .take(6)
                .map(|&(t_idx, _, _)| public_targets[t_idx].kage_name.clone())
                .collect();
            if let Some(&(best_t_idx, _, best_score)) = sample_ranked.first() {
                let pos = affected.iter().position(|&x| x == best_t_idx).unwrap_or(0);
                let b = &cur_before_metrics[pos];
                let a = &step_before[pos];
                visual_samples.push(VisualSample {
                    target_idx: best_t_idx,
                    node_name: node_name.clone(),
                    category: cat,
                    score: best_score + affected.len() * 10,
                    before_iou: b.iou_128,
                    after_iou: a.iou_128,
                    gap_gain: b.t_gaps().saturating_sub(a.t_gaps())
                        + b.g_tgaps().saturating_sub(a.g_tgaps())
                        + usize::from(b.oob && !a.oob),
                });
            }

            for &t_idx in &affected {
                unique_affected.insert(t_idx);
            }
            *by_category.entry(cat.as_str().to_string()).or_insert(0) += 1;
            working_patches.insert(node_name.clone(), cur_raw.clone());

            patches.push(PublicKagePatch {
                upstream_url: upstream_wiki_url(&node_name),
                kage_name: node_name,
                category: cat.as_str().to_string(),
                before_kage: initial_before_raw,
                after_kage: cur_raw,
                reason: reasons.join("; "),
                affected_targets: affected.len(),
                sample_targets,
                metrics: final_summary,
            });
        }
    }

    run_ivs_alias_fix_pass(
        store,
        ipamj,
        &public_targets,
        &base_metrics,
        &node_to_targets,
        &mut ref_cache,
        &mut working_patches,
        &mut patches,
        &mut unique_affected,
        &mut by_category,
        &mut visual_samples,
        &m_opts,
        &g_opts,
    )?;

    // Sort patches for clean upstream review: OOB & multi-glyph fixes first.
    patches.sort_by(|a, b| {
        b.metrics
            .oob_before
            .saturating_sub(b.metrics.oob_after)
            .cmp(&a.metrics.oob_before.saturating_sub(a.metrics.oob_after))
            .then_with(|| {
                b.metrics
                    .declared_t_gaps_before
                    .saturating_sub(b.metrics.declared_t_gaps_after)
                    .cmp(
                        &a.metrics
                            .declared_t_gaps_before
                            .saturating_sub(a.metrics.declared_t_gaps_after),
                    )
            })
            .then_with(|| b.affected_targets.cmp(&a.affected_targets))
            .then_with(|| a.kage_name.cmp(&b.kage_name))
    });

    let total_affected_target_hits: usize = patches.iter().map(|p| p.affected_targets).sum();
    let pack = PublicKagePatchPack {
        schema_version: 1,
        generated_date: utc_date_string(),
        dump_sha256,
        patches,
    };
    fs::write(
        out_dir.join("public-kage-patches.json"),
        serde_json::to_string_pretty(&pack)?,
    )?;

    // Write human/upstream report markdown in out_dir.
    let mut md = BufWriter::new(File::create(out_dir.join("public_kage_patches_report.md"))?);
    writeln!(
        md,
        "# Public GlyphWiki KAGE Verified Patch Pack ({})\n",
        pack.generated_date
    )?;
    writeln!(
        md,
        "- Public targets scanned: {} (evaluated cleanly: {})\n- Candidate nodes checked: {}\n- Verified patches accepted: {} (covering {} unique targets / {} target hits)\n- Public targets with `missing_marks > 0`: {} (listed in `public_missing_marks.tsv`)\n",
        public_targets_scanned,
        public_evaluated,
        candidate_nodes_checked,
        pack.patches.len(),
        unique_affected.len(),
        total_affected_target_hits,
        public_missing_marks_glyphs
    )?;
    writeln!(
        md,
        "| Node | Category | Affected | DeclT (B->A) | OpenCtr (B->A) | TGaps M/G (B->A) | Mean dIoU | Upstream |\n|---|---|---:|---:|---:|---:|---:|---|"
    )?;
    for p in &pack.patches {
        let pm = &p.metrics;
        writeln!(
            md,
            "| `{}` | `{}` | {} | {} -> {} | {} -> {} | {}/{} -> {}/{} | {:+.5} | {} |",
            p.kage_name,
            p.category,
            p.affected_targets,
            pm.declared_t_gaps_before,
            pm.declared_t_gaps_after,
            pm.opened_counters_before,
            pm.opened_counters_after,
            pm.t_gaps_before,
            pm.gothic_t_gaps_before,
            pm.t_gaps_after,
            pm.gothic_t_gaps_after,
            pm.mincho_iou_delta_mean,
            p.upstream_url
        )?;
    }
    md.flush()?;

    // Render Before/After contact sheets for Mincho & Gothic across top 40 highest-impact patches.
    if !visual_samples.is_empty() {
        visual_samples.sort_by(|a, b| {
            b.score.cmp(&a.score).then_with(|| {
                public_targets[a.target_idx]
                    .kage_name
                    .cmp(&public_targets[b.target_idx].kage_name)
            })
        });
        visual_samples.dedup_by_key(|s| s.target_idx);
        let top_n = visual_samples.len().min(40);
        let patched_all = PatchedStore {
            base: store,
            patches: &working_patches,
            trial: None,
        };
        let mut m_bufs = Vec::with_capacity(top_n);
        let mut g_bufs = Vec::with_capacity(top_n);

        for s in visual_samples.iter().take(top_n) {
            let t = &public_targets[s.target_idx];
            let (ref_128, _) = &ref_cache[&s.target_idx];
            let exp_b = expand_glyph(store, &t.kage_name, m_opts.max_depth);
            let exp_a = expand_glyph(&patched_all, &t.kage_name, m_opts.max_depth);

            let mb_path = render_strokes(&exp_b.strokes, &m_opts).unwrap_or_default();
            let ma_path = render_strokes(&exp_a.strokes, &m_opts).unwrap_or_default();
            let gb_path = render_gothic_strokes(&exp_b.strokes, &g_opts).unwrap_or_default();
            let ga_path = render_gothic_strokes(&exp_a.strokes, &g_opts).unwrap_or_default();

            let label = format!(
                "{} via {}\n{}\nIoU {:+.4} fix={}",
                t.kage_name,
                s.node_name,
                s.category.as_str(),
                s.after_iou - s.before_iou,
                s.gap_gain
            );
            m_bufs.push((
                label.clone(),
                ref_128.clone(),
                rasterize_kage_path(&mb_path, 128),
                rasterize_kage_path(&ma_path, 128),
                rasterize_kage_path(&mb_path, 24),
                rasterize_kage_path(&ma_path, 24),
            ));
            g_bufs.push((
                label,
                ref_128.clone(),
                rasterize_kage_path(&gb_path, 128),
                rasterize_kage_path(&ga_path, 128),
                rasterize_kage_path(&gb_path, 24),
                rasterize_kage_path(&ga_path, 24),
            ));
        }

        let m_rows: Vec<TriStyleContactRow<'_>> = m_bufs
            .iter()
            .map(|(l, c1, c2, c3, s2, s3)| TriStyleContactRow {
                label: l.as_str(),
                col1_128: c1,
                col2_128: c2,
                col3_128: c3,
                col2_24: s2,
                col3_24: s3,
            })
            .collect();
        let (mw, mh, m_rgba) = render_tri_style_contact_sheet(
            &m_rows,
            "Public GlyphWiki Verified Patches (MINCHO)",
            ["REF", "BEFORE", "AFTER"],
        );
        write_png_rgba(
            &out_dir.join("contact_public_patches_mincho.png"),
            mw,
            mh,
            &m_rgba,
        )?;

        let g_rows: Vec<TriStyleContactRow<'_>> = g_bufs
            .iter()
            .map(|(l, c1, c2, c3, s2, s3)| TriStyleContactRow {
                label: l.as_str(),
                col1_128: c1,
                col2_128: c2,
                col3_128: c3,
                col2_24: s2,
                col3_24: s3,
            })
            .collect();
        let (gw, gh, g_rgba) = render_tri_style_contact_sheet(
            &g_rows,
            "Public GlyphWiki Verified Patches (GOTHIC)",
            ["REF", "BEFORE_G", "AFTER_G"],
        );
        write_png_rgba(
            &out_dir.join("contact_public_patches_gothic.png"),
            gw,
            gh,
            &g_rgba,
        )?;
    }

    Ok(PublicPatchAuditReport {
        public_targets_scanned,
        public_evaluated,
        candidate_nodes_checked,
        patches_accepted: pack.patches.len(),
        total_affected_target_hits,
        unique_affected_targets: unique_affected.len(),
        by_category,
        public_missing_marks_glyphs,
    })
}

fn resolve_alias_leaf<'a>(store: &'a MemoryGlyphStore, mut name: &'a str) -> &'a str {
    for _ in 0..6 {
        let Some(raw) = store.get(name) else {
            break;
        };
        let trimmed = raw.trim();
        if !trimmed.contains('$')
            && let Some(rest) = trimmed.strip_prefix("99:0:0:0:0:200:200:")
        {
            let next = rest.split(':').next().unwrap_or(rest).trim();
            if !next.is_empty() && next != name {
                name = next;
                continue;
            }
        }
        break;
    }
    name
}

struct IvsRenderSlot {
    t_idx: usize,
    ref_128: Vec<u8>,
    ref_c: usize,
    m_128: Vec<u8>,
    g_128: Vec<u8>,
    own_iou: f64,
}

#[allow(clippy::too_many_arguments)]
fn run_ivs_alias_fix_pass(
    store: &MemoryGlyphStore,
    ipamj: &RefFont,
    public_targets: &[AuditTarget],
    base_metrics: &[Option<TargetMetrics>],
    node_to_targets: &HashMap<String, Vec<usize>>,
    ref_cache: &mut HashMap<usize, (Vec<u8>, usize)>,
    working_patches: &mut HashMap<String, String>,
    patches: &mut Vec<PublicKagePatch>,
    unique_affected: &mut HashSet<usize>,
    by_category: &mut BTreeMap<String, usize>,
    visual_samples: &mut Vec<VisualSample>,
    m_opts: &RenderOptions,
    g_opts: &GothicRenderOptions,
) -> Result<(), EvalError> {
    let gid_to_tidx: HashMap<u32, usize> = public_targets
        .iter()
        .enumerate()
        .filter(|(idx, t)| t.source == SourceSet::Ipamj && base_metrics[*idx].is_some())
        .map(|(idx, t)| (t.gid.to_u32(), idx))
        .collect();
    if gid_to_tidx.is_empty() {
        return Ok(());
    }

    let cmap_by_char: HashMap<char, GlyphId> = ipamj.codepoint_mappings().collect();
    let ivs_map = ipamj.ivs_entries();
    let mut groups: Vec<(char, Vec<(String, usize)>)> = Vec::new();
    for (&base_ch, variants) in ivs_map {
        let mut seen_gids: BTreeMap<u32, (String, usize)> = BTreeMap::new();
        if let Some(&base_gid) = cmap_by_char.get(&base_ch)
            && let Some(&t_idx) = gid_to_tidx.get(&base_gid.to_u32())
        {
            seen_gids.insert(base_gid.to_u32(), ("base".to_string(), t_idx));
        }
        for &(vs, ivs_gid) in variants {
            if let Some(&t_idx) = gid_to_tidx.get(&ivs_gid.to_u32()) {
                seen_gids
                    .entry(ivs_gid.to_u32())
                    .or_insert_with(|| (format!("U+{:04X}", vs as u32), t_idx));
            }
        }
        if seen_gids.len() >= 2 {
            groups.push((base_ch, seen_gids.into_values().collect()));
        }
    }
    groups.sort_by_key(|(base_ch, _)| *base_ch as u32);
    if groups.is_empty() {
        return Ok(());
    }

    // Parallel quick-scan of all IVS groups under working_patches to locate only collapsed/confused groups.
    let flagged_indices: Vec<usize> = {
        let ro_store = PatchedStore {
            base: store,
            patches: working_patches,
            trial: None,
        };
        let flags: Vec<Result<Option<usize>, EvalError>> = groups
            .par_iter()
            .enumerate()
            .map(|(g_idx, (_, vars))| {
                let mut masks = Vec::with_capacity(vars.len());
                for (_, t_idx) in vars {
                    let t = &public_targets[*t_idx];
                    let ref_path = ipamj.extract_kage_outline(t.gid)?;
                    if ref_path.elements().is_empty() {
                        continue;
                    }
                    let ref_128 = rasterize_kage_path(&ref_path, 128);
                    let exp = expand_glyph(&ro_store, &t.kage_name, m_opts.max_depth);
                    if exp.strokes.is_empty() {
                        continue;
                    }
                    let m_path = render_strokes(&exp.strokes, m_opts).unwrap_or_default();
                    let m_128 = rasterize_kage_path(&m_path, 128);
                    let g_path = render_gothic_strokes(&exp.strokes, g_opts).unwrap_or_default();
                    let g_128 = rasterize_kage_path(&g_path, 128);
                    let (own_iou, _) = compute_ious(&m_128, &ref_128);
                    masks.push((ref_128, m_128, g_128, own_iou));
                }
                for i in 0..masks.len() {
                    for j in (i + 1)..masks.len() {
                        let (ref_pair, _) = compute_ious(&masks[i].0, &masks[j].0);
                        let (m_pair, _) = compute_ious(&masks[i].1, &masks[j].1);
                        let (g_pair, _) = compute_ious(&masks[i].2, &masks[j].2);
                        let (cross_ab, _) = compute_ious(&masks[i].1, &masks[j].0);
                        let (cross_ba, _) = compute_ious(&masks[j].1, &masks[i].0);
                        let min_margin = (masks[i].3 - cross_ab).min(masks[j].3 - cross_ba);
                        let collapsed = ref_pair < 0.92 && (m_pair >= 0.96 || g_pair >= 0.96);
                        let sev_confused = ref_pair < 0.90 && min_margin <= -0.05;
                        if collapsed || sev_confused {
                            return Ok(Some(g_idx));
                        }
                    }
                }
                Ok(None)
            })
            .collect();
        let mut out = Vec::new();
        for item in flags {
            if let Some(idx) = item? {
                out.push(idx);
            }
        }
        out
    };
    if flagged_indices.is_empty() {
        return Ok(());
    }

    let mut uhex_to_siblings: HashMap<String, Vec<String>> = HashMap::new();
    for name in store.names() {
        if name.contains('@') || name.ends_with("-vert") || !name.starts_with('u') {
            continue;
        }
        if matches!(
            name.split('-').nth(1),
            Some("01" | "02" | "03" | "04" | "05" | "08" | "09" | "10" | "11" | "12" | "13")
        ) {
            continue;
        }
        let head = name.split('-').next().unwrap_or(name);
        if head.len() >= 5 && head[1..].bytes().all(|b| b.is_ascii_hexdigit()) {
            uhex_to_siblings
                .entry(head.to_string())
                .or_default()
                .push(name.to_string());
        }
    }
    for list in uhex_to_siblings.values_mut() {
        list.sort_unstable();
        list.dedup();
    }

    for g_idx in flagged_indices {
        let (base_ch, vars) = &groups[g_idx];
        let base_hex = format!("u{:04x}", *base_ch as u32);
        let base_cp_str = format!("U+{:04X}", *base_ch as u32);

        let mut slots: Vec<IvsRenderSlot> = Vec::with_capacity(vars.len());
        let mut slot_vars: Vec<String> = Vec::with_capacity(vars.len());
        for (var_lbl, t_idx) in vars {
            let t = &public_targets[*t_idx];
            if let std::collections::hash_map::Entry::Vacant(e) = ref_cache.entry(*t_idx) {
                let ref_path = ipamj.extract_kage_outline(t.gid)?;
                if ref_path.elements().is_empty() {
                    continue;
                }
                let ref_128 = rasterize_kage_path(&ref_path, 128);
                let (ref_c, _) = count_enclosed_counters(&ref_128, 128);
                e.insert((ref_128, ref_c));
            }
            let (ref_128, ref_c) = ref_cache[t_idx].clone();
            let ro_store = PatchedStore {
                base: store,
                patches: working_patches,
                trial: None,
            };
            let exp = expand_glyph(&ro_store, &t.kage_name, m_opts.max_depth);
            if exp.strokes.is_empty() {
                continue;
            }
            let m_path = render_strokes(&exp.strokes, m_opts).unwrap_or_default();
            let m_128 = rasterize_kage_path(&m_path, 128);
            let g_path = render_gothic_strokes(&exp.strokes, g_opts).unwrap_or_default();
            let g_128 = rasterize_kage_path(&g_path, 128);
            let (own_iou, _) = compute_ious(&m_128, &ref_128);
            slots.push(IvsRenderSlot {
                t_idx: *t_idx,
                ref_128,
                ref_c,
                m_128,
                g_128,
                own_iou,
            });
            slot_vars.push(var_lbl.clone());
        }
        if slots.len() < 2 {
            continue;
        }

        for _pass in 0..2 {
            let mut changed_in_group = false;
            for pos in 0..slots.len() {
                let t_idx = slots[pos].t_idx;
                let t_kage = public_targets[t_idx].kage_name.clone();
                if working_patches.contains_key(&t_kage)
                    || node_to_targets.get(&t_kage).map_or(0, Vec::len) != 1
                {
                    continue;
                }
                let Some(orig_raw) = store.get_exact(&t_kage).map(str::to_string) else {
                    continue;
                };

                // Collect pair baselines involving `pos`.
                struct PairBase {
                    other_pos: usize,
                    ref_pair: f64,
                    old_margin: f64,
                    was_bad: bool,
                }
                let mut pair_bases = Vec::with_capacity(slots.len() - 1);
                let mut any_bad = false;
                let mut old_min_margin = f64::INFINITY;
                for other_pos in 0..slots.len() {
                    if other_pos == pos {
                        continue;
                    }
                    let (ref_pair, _) =
                        compute_ious(&slots[pos].ref_128, &slots[other_pos].ref_128);
                    let (m_pair, _) = compute_ious(&slots[pos].m_128, &slots[other_pos].m_128);
                    let (g_pair, _) = compute_ious(&slots[pos].g_128, &slots[other_pos].g_128);
                    let (cross_ab, _) =
                        compute_ious(&slots[pos].m_128, &slots[other_pos].ref_128);
                    let (cross_ba, _) =
                        compute_ious(&slots[other_pos].m_128, &slots[pos].ref_128);
                    let old_margin =
                        (slots[pos].own_iou - cross_ab).min(slots[other_pos].own_iou - cross_ba);
                    let collapsed = ref_pair < 0.92 && (m_pair >= 0.96 || g_pair >= 0.96);
                    let sev_confused = ref_pair < 0.90 && old_margin <= -0.05;
                    let was_bad = collapsed || sev_confused;
                    any_bad |= was_bad;
                    if ref_pair < 0.92 {
                        old_min_margin = old_min_margin.min(old_margin);
                    }
                    pair_bases.push(PairBase {
                        other_pos,
                        ref_pair,
                        old_margin,
                        was_bad,
                    });
                }
                if !any_bad {
                    continue;
                }
                if !old_min_margin.is_finite() {
                    old_min_margin = 0.0;
                }

                let cur_before = {
                    let ro_store = PatchedStore {
                        base: store,
                        patches: working_patches,
                        trial: None,
                    };
                    evaluate_target_with_store(
                        &ro_store,
                        &t_kage,
                        &slots[pos].ref_128,
                        slots[pos].ref_c,
                        m_opts,
                        g_opts,
                    )
                };
                let Some(cur_before) = cur_before else {
                    continue;
                };

                let mut cand_sibs: Vec<String> = Vec::new();
                let mut seen_sibs: HashSet<String> = HashSet::new();
                let var_lbl = &slot_vars[pos];
                if let Some(vs_hex) = var_lbl.strip_prefix("U+") {
                    let exact_sib = format!("{base_hex}-u{}", vs_hex.to_ascii_lowercase());
                    if store.get(&exact_sib).is_some() && seen_sibs.insert(exact_sib.clone()) {
                        let resolved = resolve_alias_leaf(store, &exact_sib);
                        cand_sibs.push(exact_sib.clone());
                        if resolved != exact_sib
                            && store.get(resolved).is_some()
                            && seen_sibs.insert(resolved.to_string())
                        {
                            cand_sibs.push(resolved.to_string());
                        }
                    }
                }
                if let Some(sibs) = uhex_to_siblings.get(&base_hex) {
                    for s in sibs {
                        if seen_sibs.insert(s.clone()) {
                            cand_sibs.push(s.clone());
                        }
                    }
                }

                let orig_leaf = resolve_alias_leaf(store, &t_kage);
                struct BestIvsCand {
                    sib: String,
                    cand_raw: String,
                    after_metrics: TargetMetrics,
                    summary: PatchVerificationMetrics,
                    m_128: Vec<u8>,
                    g_128: Vec<u8>,
                    fixed_pairs: usize,
                    new_min_margin: f64,
                    score: (usize, i64, i64),
                }
                let mut best: Option<BestIvsCand> = None;

                for sib in cand_sibs {
                    let cand_raw = format!("99:0:0:0:0:200:200:{sib}");
                    if cand_raw == orig_raw
                        || store.get(&sib).is_some_and(|r| r == orig_raw)
                        || resolve_alias_leaf(store, &sib) == orig_leaf
                    {
                        continue;
                    }
                    let cand_after = {
                        let trial_store = PatchedStore {
                            base: store,
                            patches: working_patches,
                            trial: Some((t_kage.as_str(), cand_raw.as_str())),
                        };
                        evaluate_target_with_store(
                            &trial_store,
                            &t_kage,
                            &slots[pos].ref_128,
                            slots[pos].ref_c,
                            m_opts,
                            g_opts,
                        )
                    };
                    let Some(cand_after) = cand_after else {
                        continue;
                    };
                    if !passes_hard_per_target(&cur_before, &cand_after)
                        || cand_after.decl_tgaps() > cur_before.decl_tgaps()
                        || cand_after.t_gaps() > cur_before.t_gaps()
                        || cand_after.g_tgaps() > cur_before.g_tgaps()
                        || cand_after.iou_128 < 0.35
                        || cand_after.iou_128 < cur_before.iou_128 + 0.02
                    {
                        continue;
                    }

                    let (cand_m128, cand_g128) = {
                        let trial_store = PatchedStore {
                            base: store,
                            patches: working_patches,
                            trial: Some((t_kage.as_str(), cand_raw.as_str())),
                        };
                        let exp = expand_glyph(&trial_store, &t_kage, m_opts.max_depth);
                        let mp = render_strokes(&exp.strokes, m_opts).unwrap_or_default();
                        let gp = render_gothic_strokes(&exp.strokes, g_opts).unwrap_or_default();
                        (rasterize_kage_path(&mp, 128), rasterize_kage_path(&gp, 128))
                    };

                    let mut ok = true;
                    let mut fixed_pairs = 0usize;
                    let mut new_min_margin = f64::INFINITY;
                    for pb in &pair_bases {
                        if pb.ref_pair >= 0.92 {
                            continue;
                        }
                        let other = &slots[pb.other_pos];
                        let (new_m_pair, _) = compute_ious(&cand_m128, &other.m_128);
                        let (new_g_pair, _) = compute_ious(&cand_g128, &other.g_128);
                        if new_m_pair >= 0.95 || new_g_pair >= 0.95 {
                            ok = false;
                            break;
                        }
                        let (cross_ab, _) = compute_ious(&cand_m128, &other.ref_128);
                        let (cross_ba, _) = compute_ious(&other.m_128, &slots[pos].ref_128);
                        let new_margin =
                            (cand_after.iou_128 - cross_ab).min(other.own_iou - cross_ba);
                        if (pb.old_margin > 0.0 && new_margin <= 0.0)
                            || new_margin + 0.005 < pb.old_margin
                        {
                            ok = false;
                            break;
                        }
                        new_min_margin = new_min_margin.min(new_margin);
                        if pb.was_bad && new_margin >= pb.old_margin + 0.02 && new_margin > 0.0 {
                            fixed_pairs += 1;
                        }
                    }
                    if !ok || fixed_pairs == 0 {
                        continue;
                    }
                    if !new_min_margin.is_finite() {
                        new_min_margin = 0.0;
                    }
                    let summary = summarize_pair(&[cur_before], &[cand_after]);
                    if !passes_aggregate_gate(PatchCategory::IvsAliasFix, &summary) {
                        continue;
                    }
                    let score = (
                        fixed_pairs,
                        ((new_min_margin - old_min_margin) * 1_000_000.0).round() as i64,
                        ((cand_after.iou_128 - cur_before.iou_128) * 1_000_000.0).round() as i64,
                    );
                    if best.as_ref().is_none_or(|b| score > b.score) {
                        best = Some(BestIvsCand {
                            sib,
                            cand_raw,
                            after_metrics: cand_after,
                            summary,
                            m_128: cand_m128,
                            g_128: cand_g128,
                            fixed_pairs,
                            new_min_margin,
                            score,
                        });
                    }
                }

                if let Some(win) = best {
                    let iou_gain = win.after_metrics.iou_128 - cur_before.iou_128;
                    let reason = format!(
                        "Resolve IVS {base_cp_str} ({var_lbl}) alias collapse via public sibling {} (own IoU {:.4}->{:.4}, min_margin {:+.4}->{:+.4})",
                        win.sib,
                        cur_before.iou_128,
                        win.after_metrics.iou_128,
                        old_min_margin,
                        win.new_min_margin
                    );
                    working_patches.insert(t_kage.clone(), win.cand_raw.clone());
                    slots[pos].m_128 = win.m_128;
                    slots[pos].g_128 = win.g_128;
                    slots[pos].own_iou = win.after_metrics.iou_128;
                    unique_affected.insert(t_idx);
                    *by_category
                        .entry(PatchCategory::IvsAliasFix.as_str().to_string())
                        .or_insert(0) += 1;
                    visual_samples.push(VisualSample {
                        target_idx: t_idx,
                        node_name: win.sib.clone(),
                        category: PatchCategory::IvsAliasFix,
                        score: 1000
                            + win.fixed_pairs * 200
                            + (iou_gain.max(0.0) * 1000.0) as usize,
                        before_iou: cur_before.iou_128,
                        after_iou: win.after_metrics.iou_128,
                        gap_gain: win.fixed_pairs,
                    });
                    patches.push(PublicKagePatch {
                        upstream_url: upstream_wiki_url(&t_kage),
                        kage_name: t_kage.clone(),
                        category: PatchCategory::IvsAliasFix.as_str().to_string(),
                        before_kage: orig_raw,
                        after_kage: win.cand_raw,
                        reason,
                        affected_targets: 1,
                        sample_targets: vec![t_kage],
                        metrics: win.summary,
                    });
                    changed_in_group = true;
                }
            }
            if !changed_in_group {
                break;
            }
        }
    }

    Ok(())
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AiGjRepairItem {
    pub kage_name: String,
    pub match_kind: String,
    pub cp: String,
    pub upstream_url: String,
    pub before_kage: String,
    pub after_kage: String,
    pub reason: String,
    pub metrics: PatchVerificationMetrics,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AiGjRepairReport {
    pub ai_targets_scanned: usize,
    pub flagged_targets: usize,
    pub repaired_count: usize,
    pub items: Vec<AiGjRepairItem>,
}

#[allow(clippy::too_many_arguments)]
pub fn run_ai_gj_tgap_repair(
    store: &MemoryGlyphStore,
    acgjm: &RefFont,
    ai_match_kinds: &HashMap<String, String>,
    mincho_params: &MinchoParams,
    gothic_params: &GothicParams,
    out_dir: &Path,
) -> Result<AiGjRepairReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    let (gj_targets, _) = collect_font_targets(store, acgjm, SourceSet::Acgjm, Some(ai_match_kinds));
    let ai_targets: Vec<AuditTarget> = gj_targets
        .into_iter()
        .filter(|t| t.match_kind.starts_with("ai_jgj_"))
        .collect();
    let ai_targets_scanned = ai_targets.len();

    let m_opts = RenderOptions {
        params: *mincho_params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let g_opts = GothicRenderOptions {
        params: *gothic_params,
        max_depth: 12,
        remove_overlaps: false,
    };

    struct FlaggedAiGj {
        idx: usize,
        ref_128: Vec<u8>,
        ref_c: usize,
        init_metrics: TargetMetrics,
    }

    let scanned: Vec<Result<Option<FlaggedAiGj>, EvalError>> = ai_targets
        .par_iter()
        .enumerate()
        .map(|(idx, t)| {
            let ref_path = acgjm.extract_kage_outline(t.gid)?;
            if ref_path.elements().is_empty() {
                return Ok(None);
            }
            let ref_128 = rasterize_kage_path(&ref_path, 128);
            let (ref_c, _) = count_enclosed_counters(&ref_128, 128);
            let Some(m) = evaluate_target_with_store(
                store,
                &t.kage_name,
                &ref_128,
                ref_c,
                &m_opts,
                &g_opts,
            ) else {
                return Ok(None);
            };
            if m.m_decl > 0 || m.m_prox > 0 || m.g_decl > 0 || m.g_prox > 0 || m.topo.opened_counters > 0 {
                Ok(Some(FlaggedAiGj {
                    idx,
                    ref_128,
                    ref_c,
                    init_metrics: m,
                }))
            } else {
                Ok(None)
            }
        })
        .collect();

    let mut flagged = Vec::new();
    for item in scanned {
        if let Some(v) = item? {
            flagged.push(v);
        }
    }
    let flagged_targets = flagged.len();
    let empty_patches: HashMap<String, String> = HashMap::new();
    let mut items = Vec::new();
    let mut m_vis_bufs = Vec::new();
    let mut g_vis_bufs = Vec::new();

    for FlaggedAiGj {
        idx,
        ref_128,
        ref_c,
        init_metrics,
    } in flagged
    {
        let t = &ai_targets[idx];
        let Some(orig_raw) = store.get_exact(&t.kage_name).map(str::to_string) else {
            continue;
        };

        let mut cur_raw = orig_raw.clone();
        let mut step_before = init_metrics;
        let mut reasons = Vec::new();
        let mut seen_raws = HashSet::new();
        seen_raws.insert(cur_raw.clone());

        let mut cats = Vec::new();
        if init_metrics.decl_tgaps() > 0 {
            cats.push(PatchCategory::DeclaredTGap);
        }
        if init_metrics.m_prox > 0 || init_metrics.g_prox > 0 || init_metrics.topo.opened_counters > 0 {
            cats.push(PatchCategory::ProximityTGap);
        }

        for _round in 0..4 {
            let Ok(cur_glyph) = parse_kage_doc(&cur_raw) else {
                break;
            };
            let trial_store = PatchedStore {
                base: store,
                patches: &empty_patches,
                trial: Some((t.kage_name.as_str(), cur_raw.as_str())),
            };
            let mut trials = Vec::new();
            for &cat in &cats {
                let cands = match cat {
                    PatchCategory::DeclaredTGap => {
                        generate_tgap_candidates_with_limits(&cur_glyph, &trial_store, true, 10.0, 10.0)
                    }
                    PatchCategory::ProximityTGap => {
                        generate_tgap_candidates_with_limits(&cur_glyph, &trial_store, false, 10.0, 10.0)
                    }
                    PatchCategory::OobCoords | PatchCategory::IvsAliasFix => Vec::new(),
                };
                for (tg, why) in cands {
                    trials.push((cat, tg, why));
                }
            }
            if trials.is_empty() {
                break;
            }

            let mut best_round: Option<(
                String,
                String,
                TargetMetrics,
                PatchVerificationMetrics,
            )> = None;
            for (cat, trial_g, why) in trials {
                let cand_raw = trial_g.to_kage_string();
                if !seen_raws.insert(cand_raw.clone()) || parse_kage_doc(&cand_raw).is_err() {
                    continue;
                }
                let cand_store = PatchedStore {
                    base: store,
                    patches: &empty_patches,
                    trial: Some((t.kage_name.as_str(), cand_raw.as_str())),
                };
                let Some(cand_after) = evaluate_target_with_store(
                    &cand_store,
                    &t.kage_name,
                    &ref_128,
                    ref_c,
                    &m_opts,
                    &g_opts,
                ) else {
                    continue;
                };
                if !passes_hard_per_target(&step_before, &cand_after) {
                    continue;
                }
                let summary = summarize_pair(&[step_before], &[cand_after]);
                let min_diou = if cat == PatchCategory::DeclaredTGap {
                    -0.0018
                } else {
                    0.0
                };
                let agg_ok = summary.new_counters_after <= summary.new_counters_before
                    && summary.missing_marks_after <= summary.missing_marks_before
                    && summary.opened_counters_after <= summary.opened_counters_before
                    && summary.gothic_zero_ctr_after <= summary.gothic_zero_ctr_before
                    && summary.mincho_zero_ctr_after <= summary.mincho_zero_ctr_before
                    && summary.declared_t_gaps_after <= summary.declared_t_gaps_before
                    && summary.t_gaps_after <= summary.t_gaps_before
                    && summary.gothic_t_gaps_after <= summary.gothic_t_gaps_before
                    && (summary.declared_t_gaps_after < summary.declared_t_gaps_before
                        || summary.opened_counters_after < summary.opened_counters_before
                        || summary.t_gaps_after + summary.gothic_t_gaps_after
                            < summary.t_gaps_before + summary.gothic_t_gaps_before)
                    && summary.mincho_iou_delta_mean >= min_diou;
                if agg_ok
                    && best_round
                        .as_ref()
                        .is_none_or(|b| candidate_rank(&summary) > candidate_rank(&b.3))
                {
                    best_round = Some((cand_raw, why, cand_after, summary));
                }
            }

            let Some((win_raw, win_why, win_after, _)) = best_round else {
                break;
            };
            cur_raw = win_raw;
            step_before = win_after;
            reasons.push(win_why);
        }

        if cur_raw != orig_raw {
            let final_summary = summarize_pair(&[init_metrics], &[step_before]);
            let exp_b = expand_glyph(store, &t.kage_name, m_opts.max_depth);
            let after_store = PatchedStore {
                base: store,
                patches: &empty_patches,
                trial: Some((t.kage_name.as_str(), cur_raw.as_str())),
            };
            let exp_a = expand_glyph(&after_store, &t.kage_name, m_opts.max_depth);

            let mb = render_strokes(&exp_b.strokes, &m_opts).unwrap_or_default();
            let ma = render_strokes(&exp_a.strokes, &m_opts).unwrap_or_default();
            let gb = render_gothic_strokes(&exp_b.strokes, &g_opts).unwrap_or_default();
            let ga = render_gothic_strokes(&exp_a.strokes, &g_opts).unwrap_or_default();

            let label = format!(
                "{} ({})\nD {}->{} M/G {}/{}->{}/{}\nIoU {:+.4}",
                t.kage_name,
                t.cp_str,
                init_metrics.decl_tgaps(),
                step_before.decl_tgaps(),
                init_metrics.t_gaps(),
                init_metrics.g_tgaps(),
                step_before.t_gaps(),
                step_before.g_tgaps(),
                step_before.iou_128 - init_metrics.iou_128,
            );
            m_vis_bufs.push((
                label.clone(),
                ref_128.clone(),
                rasterize_kage_path(&mb, 128),
                rasterize_kage_path(&ma, 128),
                rasterize_kage_path(&mb, 24),
                rasterize_kage_path(&ma, 24),
            ));
            g_vis_bufs.push((
                label,
                ref_128,
                rasterize_kage_path(&gb, 128),
                rasterize_kage_path(&ga, 128),
                rasterize_kage_path(&gb, 24),
                rasterize_kage_path(&ga, 24),
            ));

            items.push(AiGjRepairItem {
                upstream_url: upstream_wiki_url(&t.kage_name),
                kage_name: t.kage_name.clone(),
                match_kind: t.match_kind.clone(),
                cp: t.cp_str.clone(),
                before_kage: orig_raw,
                after_kage: cur_raw,
                reason: reasons.join("; "),
                metrics: final_summary,
            });
        }
    }

    let report = AiGjRepairReport {
        ai_targets_scanned,
        flagged_targets,
        repaired_count: items.len(),
        items,
    };
    fs::write(
        out_dir.join("ai-gj-repairs.json"),
        serde_json::to_string_pretty(&report)?,
    )?;

    if !m_vis_bufs.is_empty() {
        let m_rows: Vec<TriStyleContactRow<'_>> = m_vis_bufs
            .iter()
            .map(|(l, c1, c2, c3, s2, s3)| TriStyleContactRow {
                label: l.as_str(),
                col1_128: c1,
                col2_128: c2,
                col3_128: c3,
                col2_24: s2,
                col3_24: s3,
            })
            .collect();
        let (mw, mh, m_rgba) = render_tri_style_contact_sheet(
            &m_rows,
            "AI GJ Verified T-Gap Repairs (MINCHO)",
            ["REF", "BEFORE", "AFTER"],
        );
        write_png_rgba(
            &out_dir.join("contact_ai_gj_repairs_mincho.png"),
            mw,
            mh,
            &m_rgba,
        )?;

        let g_rows: Vec<TriStyleContactRow<'_>> = g_vis_bufs
            .iter()
            .map(|(l, c1, c2, c3, s2, s3)| TriStyleContactRow {
                label: l.as_str(),
                col1_128: c1,
                col2_128: c2,
                col3_128: c3,
                col2_24: s2,
                col3_24: s3,
            })
            .collect();
        let (gw, gh, g_rgba) = render_tri_style_contact_sheet(
            &g_rows,
            "AI GJ Verified T-Gap Repairs (GOTHIC)",
            ["REF", "BEFORE_G", "AFTER_G"],
        );
        write_png_rgba(
            &out_dir.join("contact_ai_gj_repairs_gothic.png"),
            gw,
            gh,
            &g_rgba,
        )?;
    }

    Ok(report)
}

trait BoolSatDiff {
    fn saturating_sub_diff(self, other: Self) -> usize;
}
impl BoolSatDiff for bool {
    fn saturating_sub_diff(self, other: Self) -> usize {
        usize::from(self).saturating_sub(usize::from(other))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn oob_candidate_clamps_out_of_range_control_point() {
        let oob_raw = "99:0:0:5:0:110:200:u2cf02-j$2:0:8:143:22:114:126:104:146$6:32:7:107:140:150:110:232:105:150:161";
        let g = parse_kage_doc(oob_raw).unwrap();
        let cands = generate_oob_candidates(&g);
        assert_eq!(cands.len(), 2);
        for (cand, _) in &cands {
            let expanded = expand_doc_glyph(cand, &MemoryGlyphStore::new(), 8);
            assert!(!has_oob(&expanded.strokes));
        }
        assert!(cands[0].0.to_kage_string().contains(":200:105:"));
        assert!(cands[1].0.to_kage_string().contains(":210:105:"));
    }

    #[test]
    fn declared_t_gap_candidate_snaps_u9e7f_jn_stems() {
        let store = MemoryGlyphStore::new();
        let deer_raw = "1:0:32:104:14:104:38$1:2:0:34:38:184:38$7:12:7:34:38:34:99:34:161:14:187$1:2:2:34:67:168:67$1:22:23:168:67:168:99$1:32:32:81:42:81:99$1:32:32:125:42:125:99$1:2:2:34:99:168:99";
        let g = parse_kage_doc(deer_raw).unwrap();
        let cands = generate_tgap_candidates(&g, &store, true);
        assert_eq!(
            cands.len(),
            1,
            "symmetric twin stems must emit ONLY the paired simultaneous candidate, got {:?}",
            cands.iter().map(|c| &c.1).collect::<Vec<_>>()
        );
        let combined = &cands[0].0;
        let combined_raw = combined.to_kage_string();
        assert!(
            combined_raw.contains("1:32:32:81:38:81:99"),
            "got {combined_raw}"
        );
        assert!(
            combined_raw.contains("1:32:32:125:38:125:99"),
            "got {combined_raw}"
        );
        assert!(find_node_t_gap_snaps(combined, &store, true).is_empty());
    }

    #[test]
    fn already_connected_corner_is_not_snapped_past_wall() {
        let store = MemoryGlyphStore::new();
        // Exact u657b-02 geometry: stroke #9 (96:80 -> 165:80) connects cleanly to vertical wall #10 (165:80 -> 165:128);
        // stroke #5 (174:49 -> 174:78) sits above y=80 and must not pull #9 past #10.
        let u657b_raw = "2:0:7:111:15:99:38:71:59$1:0:2:100:29:145:29$2:22:7:145:29:139:39:129:49$1:12:0:89:49:89:75$1:0:2:89:49:174:49$1:22:0:174:49:174:78$2:32:7:132:49:126:65:102:75$2:7:8:130:59:145:64:153:71$1:12:13:96:80:96:128$1:2:2:96:80:165:80$1:22:23:165:80:165:128$1:2:2:96:96:165:96$1:2:2:96:111:165:111$1:2:2:96:128:165:128$2:32:7:121:128:104:151:71:165$1:2:0:108:144:183:144$2:32:7:157:144:131:181:60:188$2:7:0:104:145:125:175:177:181";
        let g = parse_kage_doc(u657b_raw).unwrap();
        let decl_snaps = find_node_t_gap_snaps(&g, &store, true);
        let prox_snaps = find_node_t_gap_snaps(&g, &store, false);
        assert!(
            decl_snaps.iter().all(|s| s.entry_idx != 9),
            "connected corner stroke #9 must not snap past wall: {:?}",
            decl_snaps
                .iter()
                .map(|s| (s.entry_idx, s.target_coord))
                .collect::<Vec<_>>()
        );
        assert!(
            prox_snaps.iter().all(|s| s.entry_idx != 9),
            "proximity snaps must also skip connected stroke #9"
        );
    }

    #[test]
    fn snap_produces_clean_integer_coordinates() {
        let store = MemoryGlyphStore::new();
        let raw = "1:0:32:100:13:100:41$1:0:0:20:42.7:180:42.7";
        let g = parse_kage_doc(raw).unwrap();
        assert_eq!(clean_snap_coord(41.0, 42.7), 43.0);
        assert_eq!(clean_snap_coord(41.0, 42.9), 43.0);
        assert_eq!(clean_snap_coord(45.0, 42.3), 42.0);
        let cands = generate_tgap_candidates(&g, &store, true);
        assert_eq!(cands.len(), 1);
        let snapped = cands[0].0.to_kage_string();
        assert!(
            snapped.starts_with("1:0:32:100:13:100:43$"),
            "expected clean integer y=43, got {snapped}"
        );
    }

    #[test]
    fn declared_t_gap_snaps_wider_gap_8_7() {
        let store = MemoryGlyphStore::new();
        // Horizontal tail=2 at x=161.3, vertical bar at x=170.0 (gap 8.7 > old 5.0 cap).
        let raw = "1:0:2:60:80:161.3:80$1:0:0:170:30:170:170";
        let g = parse_kage_doc(raw).unwrap();
        let cands = generate_tgap_candidates(&g, &store, true);
        assert!(
            cands
                .iter()
                .any(|(cg, _)| cg.to_kage_string().contains("1:0:2:60:80:170:80")),
            "expected x->170 snap for 8.7 gap, got {:?}",
            cands.iter().map(|c| c.0.to_kage_string()).collect::<Vec<_>>()
        );
    }

    #[test]
    fn declared_t_gap_clears_false_declaration_on_open_box() {
        let store = MemoryGlyphStore::new();
        // Open right-hand half of u26951-03-var-004: stroke #4 (idx 4) has false head=2 at x=135 with no left vertical bar.
        let raw = "2:0:7:63:18:48:23:29:27$1:12:13:29:27:29:89$1:2:0:29:57:65:57$1:2:0:29:89:65:89$1:2:2:135:89:171:89$1:22:23:171:28:171:89$1:0:2:135:28:171:28$1:0:2:135:57:171:57";
        let g = parse_kage_doc(raw).unwrap();
        let cands = generate_tgap_candidates(&g, &store, true);
        assert!(
            cands.iter().any(|(cg, desc)| {
                desc.contains("Clear false declared")
                    && cg.to_kage_string().contains("1:0:2:135:89:171:89")
            }),
            "expected clear-false-declaration candidate 1:0:2:135:89:171:89, got {:?}",
            cands
                .iter()
                .map(|c| (&c.1, c.0.to_kage_string()))
                .collect::<Vec<_>>()
        );
    }
}
