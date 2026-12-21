use std::collections::{HashSet, VecDeque};

use kurbo::{BezPath, Shape};
use moji_glyph_io::TargetGlyph;
use moji_kage_engine::{StyleParams, rasterize_doc_glyph, rasterize_rendered, render_doc_glyph};
use moji_kage_format::doc::{
    KageEntry, KageGlyph, KageStroke, Point, StrokeKind, expand_doc_glyph, parse_kage_doc,
};
use moji_kage_format::{ExpandedStroke, GlyphStore};

use crate::{QualityReport, TriageStatus, count_tiny_strokes, evaluate_rendered_128_detailed};

const SIDE: usize = 128;
const PIXELS: usize = SIDE * SIDE;

#[derive(Debug, Clone)]
pub struct DetectedTGap {
    pub source_entry_idx: usize,
    pub stroke_idx: usize,
    pub is_head: bool,
    pub is_horiz: bool,
    pub target_coord: f64,
    pub gap: f64,
    pub declared: bool,
}

#[derive(Debug, Clone)]
pub struct CrossStyleEval {
    pub is_complete: bool,
    pub mincho: QualityReport,
    pub ref_u8: Vec<u8>,
    pub mincho_u8: Vec<u8>,
    pub gothic_u8: Vec<u8>,
    pub ref_counters_128: usize,
    pub mincho_counters_128: usize,
    pub gothic_counters_128: usize,
    pub gothic_valid_path: bool,
    pub gothic_ink: f64,
    pub mincho_decl_tgaps: usize,
    pub mincho_prox_tgaps: usize,
    pub gothic_decl_tgaps: usize,
    pub gothic_prox_tgaps: usize,
    pub mincho_gap_details: Vec<DetectedTGap>,
    pub gothic_gap_details: Vec<DetectedTGap>,
}

impl CrossStyleEval {
    pub fn gothic_zero_ctr(&self) -> bool {
        self.ref_counters_128 > 0 && self.gothic_counters_128 == 0
    }

    pub fn gothic_ctr_loss(&self) -> usize {
        self.ref_counters_128
            .saturating_sub(self.gothic_counters_128)
    }

    pub fn mincho_zero_ctr(&self) -> bool {
        self.ref_counters_128 > 0 && self.mincho_counters_128 == 0
    }

    pub fn total_decl_tgaps(&self) -> usize {
        self.mincho_decl_tgaps + self.gothic_decl_tgaps
    }

    pub fn total_tgaps(&self) -> usize {
        self.mincho_decl_tgaps
            + self.mincho_prox_tgaps
            + self.gothic_decl_tgaps
            + self.gothic_prox_tgaps
    }

    pub fn needs_repair(&self) -> bool {
        self.gothic_zero_ctr()
            || self.gothic_ctr_loss() >= 2
            || self.mincho_zero_ctr()
            || self.mincho.topology.errors() > 0
            || self.total_tgaps() > 0
    }
}

#[derive(Debug, Clone, Default)]
pub struct CrossStyleRepairStats {
    pub rounds: usize,
    pub tgap_edits: usize,
    pub counter_edits: usize,
    pub combo_edits: usize,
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

#[inline]
fn to_u8_mask(ink: &[f32]) -> Vec<u8> {
    ink.iter()
        .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect()
}

/// Exact match to `moji_kage_eval::metrics::count_enclosed_counters` at 128x128 (`thr=128`, 4-connected, `min_area=6`).
pub fn count_enclosed_counters_128(mask: &[u8]) -> (usize, Vec<Vec<usize>>) {
    let mut visited = vec![false; PIXELS];
    let mut queue = VecDeque::new();

    for x in 0..SIDE {
        for y in [0, SIDE - 1] {
            let i = y * SIDE + x;
            if mask[i] < 128 && !visited[i] {
                visited[i] = true;
                queue.push_back(i);
            }
        }
    }
    for y in 0..SIDE {
        for x in [0, SIDE - 1] {
            let i = y * SIDE + x;
            if mask[i] < 128 && !visited[i] {
                visited[i] = true;
                queue.push_back(i);
            }
        }
    }

    while let Some(idx) = queue.pop_front() {
        let x = idx % SIDE;
        let y = idx / SIDE;
        let neighbors = [
            x.checked_sub(1).map(|nx| y * SIDE + nx),
            (x + 1 < SIDE).then(|| y * SIDE + x + 1),
            y.checked_sub(1).map(|ny| ny * SIDE + x),
            (y + 1 < SIDE).then(|| (y + 1) * SIDE + x),
        ];
        for n in neighbors.into_iter().flatten() {
            if mask[n] < 128 && !visited[n] {
                visited[n] = true;
                queue.push_back(n);
            }
        }
    }

    let min_area = (PIXELS / 2500).max(2);
    let mut regions = Vec::new();
    for start in 0..PIXELS {
        if mask[start] < 128 && !visited[start] {
            visited[start] = true;
            queue.push_back(start);
            let mut comp = Vec::new();
            while let Some(idx) = queue.pop_front() {
                comp.push(idx);
                let x = idx % SIDE;
                let y = idx / SIDE;
                let neighbors = [
                    x.checked_sub(1).map(|nx| y * SIDE + nx),
                    (x + 1 < SIDE).then(|| y * SIDE + x + 1),
                    y.checked_sub(1).map(|ny| ny * SIDE + x),
                    (y + 1 < SIDE).then(|| (y + 1) * SIDE + x),
                ];
                for n in neighbors.into_iter().flatten() {
                    if mask[n] < 128 && !visited[n] {
                        visited[n] = true;
                        queue.push_back(n);
                    }
                }
            }
            if comp.len() >= min_area {
                regions.push(comp);
            }
        }
    }
    (regions.len(), regions)
}

fn unmatched_counter_regions(counters: &[Vec<usize>], other: &[Vec<usize>]) -> Vec<Vec<usize>> {
    let mut labels = vec![0usize; PIXELS];
    for (id, cell) in counters.iter().enumerate() {
        for &p in cell {
            labels[p] = id + 1;
        }
    }
    let mut covered = vec![false; counters.len() + 1];
    let mut overlap = vec![0usize; counters.len() + 1];
    for cell in other {
        overlap.fill(0);
        for &p in cell {
            overlap[labels[p]] += 1;
        }
        let mut best = 0usize;
        overlap[0] = 0;
        for (id, &ov) in overlap.iter().enumerate().skip(1) {
            if ov > overlap[best] {
                best = id;
            }
        }
        covered[best] = true;
    }
    counters
        .iter()
        .enumerate()
        .filter(|(id, _)| !covered[id + 1])
        .map(|(_, cell)| cell.clone())
        .collect()
}

fn has_ink_within_radius(mask: &[u8], px: isize, py: isize, radius: isize, thresh: u8) -> bool {
    for y in (py - radius).max(0)..=(py + radius).min(127) {
        let row = (y as usize) * SIDE;
        for x in (px - radius).max(0)..=(px + radius).min(127) {
            if mask[row + (x as usize)] >= thresh {
                return true;
            }
        }
    }
    false
}

fn confirm_bridge_gap(
    gen_128: &[u8],
    ref_128: &[u8],
    ax: f64,
    ay: f64,
    bx: f64,
    by: f64,
    gap: f64,
) -> bool {
    let steps = (gap * 2.0).ceil().clamp(3.0, 16.0) as usize;
    let mut saw_gen_hole = false;
    for step in 0..=steps {
        let t = step as f64 / steps as f64;
        let kx = ax + (bx - ax) * t;
        let ky = ay + (by - ay) * t;
        let px = ((kx * 128.0 / 200.0).round() as isize).clamp(0, 127);
        let py = ((ky * 128.0 / 200.0).round() as isize).clamp(0, 127);
        if !has_ink_within_radius(ref_128, px, py, 1, 102) {
            return false;
        }
        if gen_128[(py as usize) * SIDE + (px as usize)] < 102 {
            saw_gen_hole = true;
        }
    }
    saw_gen_hole
}

/// Detect orthogonal straight-stroke T-junction gaps identically to `moji_kage_eval::quality::detect_t_junction_gaps`,
/// recording `source_entry_idx` and target geometry so Pass 1 can repair the exact KAGE entry.
pub fn detect_t_junction_gaps_detailed(
    strokes: &[ExpandedStroke],
    source_entry_indices: &[usize],
    gen_128: &[u8],
    ref_128: &[u8],
) -> (usize, usize, Vec<DetectedTGap>) {
    struct Horiz {
        stroke_idx: usize,
        source_entry_idx: usize,
        y: f64,
        x0: f64,
        x1: f64,
        p1: moji_kage_format::Point2,
        p2: moji_kage_format::Point2,
        head_raw: i32,
        tail_raw: i32,
    }
    struct Vert {
        stroke_idx: usize,
        source_entry_idx: usize,
        x: f64,
        y0: f64,
        y1: f64,
        p1: moji_kage_format::Point2,
        p2: moji_kage_format::Point2,
        head_raw: i32,
        tail_raw: i32,
    }

    let mut horiz = Vec::new();
    let mut vert = Vec::new();
    for (idx, s) in strokes.iter().enumerate() {
        let source_entry_idx = source_entry_indices.get(idx).copied().unwrap_or(idx);
        if let ExpandedStroke::Straight {
            head, tail, p1, p2, ..
        } = *s
        {
            if (p2.y - p1.y).abs() <= 2.5 && (p2.x - p1.x).abs() >= 10.0 {
                horiz.push(Horiz {
                    stroke_idx: idx,
                    source_entry_idx,
                    y: 0.5 * (p1.y + p2.y),
                    x0: p1.x.min(p2.x),
                    x1: p1.x.max(p2.x),
                    p1,
                    p2,
                    head_raw: head.raw,
                    tail_raw: tail.raw,
                });
            }
            if (p2.x - p1.x).abs() <= 2.5 && (p2.y - p1.y).abs() >= 10.0 {
                vert.push(Vert {
                    stroke_idx: idx,
                    source_entry_idx,
                    x: 0.5 * (p1.x + p2.x),
                    y0: p1.y.min(p2.y),
                    y1: p1.y.max(p2.y),
                    p1,
                    p2,
                    head_raw: head.raw,
                    tail_raw: tail.raw,
                });
            }
        }
    }

    let is_declared_head = |raw: i32| matches!(raw.rem_euclid(100), 2 | 32);
    let is_declared_horiz_tail = |raw: i32| matches!(raw.rem_euclid(100), 2 | 23 | 32);
    let is_declared_vert_tail = |raw: i32| matches!(raw.rem_euclid(100), 2 | 32);
    let mut declared_gaps = 0usize;
    let mut proximity_gaps = 0usize;
    let mut details = Vec::new();

    for h in &horiz {
        for (is_head, pt, other, declared) in [
            (true, h.p1, h.p2, is_declared_head(h.head_raw)),
            (false, h.p2, h.p1, is_declared_horiz_tail(h.tail_raw)),
        ] {
            let mut best: Option<(f64, f64)> = None;
            for v in &vert {
                if pt.y < v.y0 - 3.0 || pt.y > v.y1 + 3.0 {
                    continue;
                }
                if (v.x - pt.x) * (other.x - pt.x) >= 0.0 {
                    continue;
                }
                let gap = (v.x - pt.x).abs();
                if gap <= 10.0 && best.is_none_or(|(bg, _)| gap < bg) {
                    best = Some((gap, v.x));
                }
            }
            if let Some((gap, vx)) = best
                && gap > 0.0
                && confirm_bridge_gap(gen_128, ref_128, pt.x, pt.y, vx, pt.y, gap)
            {
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
                details.push(DetectedTGap {
                    source_entry_idx: h.source_entry_idx,
                    stroke_idx: h.stroke_idx,
                    is_head,
                    is_horiz: true,
                    target_coord: vx,
                    gap,
                    declared,
                });
            }
        }
    }

    for v in &vert {
        for (is_head, pt, other, declared) in [
            (true, v.p1, v.p2, is_declared_head(v.head_raw)),
            (false, v.p2, v.p1, is_declared_vert_tail(v.tail_raw)),
        ] {
            let mut best: Option<(f64, f64)> = None;
            for h in &horiz {
                if pt.x < h.x0 - 3.0 || pt.x > h.x1 + 3.0 {
                    continue;
                }
                if (h.y - pt.y) * (other.y - pt.y) >= 0.0 {
                    continue;
                }
                let gap = (h.y - pt.y).abs();
                if gap <= 10.0 && best.is_none_or(|(bg, _)| gap < bg) {
                    best = Some((gap, h.y));
                }
            }
            if let Some((gap, hy)) = best
                && gap > 0.0
                && confirm_bridge_gap(gen_128, ref_128, pt.x, pt.y, pt.x, hy, gap)
            {
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
                details.push(DetectedTGap {
                    source_entry_idx: v.source_entry_idx,
                    stroke_idx: v.stroke_idx,
                    is_head,
                    is_horiz: false,
                    target_coord: hy,
                    gap,
                    declared,
                });
            }
        }
    }

    (declared_gaps, proximity_gaps, details)
}

pub fn evaluate_cross_style(
    target: &TargetGlyph,
    ref_u8_128: Option<&[u8]>,
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
) -> CrossStyleEval {
    evaluate_cross_style_with_params(
        target,
        ref_u8_128,
        glyph,
        store,
        StyleParams::mincho(),
        StyleParams::gothic(),
    )
}

pub fn evaluate_cross_style_with_params(
    target: &TargetGlyph,
    ref_u8_128: Option<&[u8]>,
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    mincho_params: StyleParams,
    gothic_params: StyleParams,
) -> CrossStyleEval {
    let ref_u8 = match ref_u8_128 {
        Some(slice) if slice.len() == PIXELS => slice.to_vec(),
        _ => to_u8_mask(&target.features_128.ink),
    };
    let expanded = expand_doc_glyph(glyph, store, 16);
    let is_complete = !expanded.truncated_depth
        && expanded.missing_refs.is_empty()
        && !expanded.strokes.is_empty();
    let mincho_f32 = rasterize_doc_glyph(glyph, store, mincho_params, 128);
    let mincho = evaluate_rendered_128_detailed(
        target,
        &mincho_f32,
        glyph.stroke_count(),
        glyph.component_count(),
        count_tiny_strokes(glyph, 9.0),
    );
    let mincho_u8 = to_u8_mask(&mincho_f32);

    let g_rendered = render_doc_glyph(glyph, store, gothic_params);
    let gothic_f32 = rasterize_rendered(&g_rendered, 128);
    let gothic_u8 = to_u8_mask(&gothic_f32);
    let gothic_valid_path = gothic_u8.iter().any(|&v| v >= 20)
        && g_rendered.strokes.iter().all(|s| {
            s.outline.elements().is_empty() || path_has_finite_nonempty_bounds(&s.outline)
        });
    let gothic_ink = mask_ink_fraction(&gothic_u8);

    let (ref_counters_128, _) = count_enclosed_counters_128(&ref_u8);
    let (mincho_counters_128, _) = count_enclosed_counters_128(&mincho_u8);
    let (gothic_counters_128, _) = if gothic_valid_path {
        count_enclosed_counters_128(&gothic_u8)
    } else {
        (0, Vec::new())
    };

    let (mincho_decl_tgaps, mincho_prox_tgaps, mincho_gap_details) =
        detect_t_junction_gaps_detailed(
            &expanded.strokes,
            &expanded.source_entry_indices,
            &mincho_u8,
            &ref_u8,
        );
    let (gothic_decl_tgaps, gothic_prox_tgaps, gothic_gap_details) = if gothic_valid_path {
        detect_t_junction_gaps_detailed(
            &expanded.strokes,
            &expanded.source_entry_indices,
            &gothic_u8,
            &ref_u8,
        )
    } else {
        (0, 0, Vec::new())
    };

    CrossStyleEval {
        is_complete,
        mincho,
        ref_u8,
        mincho_u8,
        gothic_u8,
        ref_counters_128,
        mincho_counters_128,
        gothic_counters_128,
        gothic_valid_path,
        gothic_ink,
        mincho_decl_tgaps,
        mincho_prox_tgaps,
        gothic_decl_tgaps,
        gothic_prox_tgaps,
        mincho_gap_details,
        gothic_gap_details,
    }
}

#[inline]
fn status_rank(s: TriageStatus) -> u8 {
    match s {
        TriageStatus::HighConfidence => 2,
        TriageStatus::NeedsReview => 1,
        TriageStatus::Abstain => 0,
    }
}

/// Strict monotonic acceptance gate for a cross-style repair relative to `(orig, cur)`.
pub fn accepts_cross_style_edit(
    orig: &CrossStyleEval,
    cur: &CrossStyleEval,
    cand: &CrossStyleEval,
) -> bool {
    if !cand.is_complete || !cand.gothic_valid_path {
        return false;
    }
    if cand.gothic_ink > 0.54f64.max(orig.gothic_ink + 0.005) {
        return false;
    }
    if cand.mincho.topology.missing_marks > cur.mincho.topology.missing_marks
        || cand.mincho.topology.opened_counters > cur.mincho.topology.opened_counters
        || cand.mincho.topology.new_counters > cur.mincho.topology.new_counters
    {
        return false;
    }
    if status_rank(cand.mincho.status) < status_rank(cur.mincho.status) {
        return false;
    }
    if orig.mincho.status == TriageStatus::HighConfidence {
        if cand.mincho.status != TriageStatus::HighConfidence {
            return false;
        }
        // Keep a safety buffer away from WASM 128px/score rounding thresholds.
        if cand.mincho.max_missing_blob > orig.mincho.max_missing_blob.max(16)
            || cand.mincho.max_extra_blob > orig.mincho.max_extra_blob.max(20)
        {
            return false;
        }
        let iou_floor = if orig.mincho.iou >= 0.785 {
            0.785
        } else {
            orig.mincho.iou
        };
        if cand.mincho.iou < iou_floor {
            return false;
        }
    }
    if cur.mincho.component_count > 0 && cand.mincho.component_count == 0 {
        return false;
    }
    if cur.mincho_counters_128 > 0 && cand.mincho_counters_128 == 0 {
        return false;
    }
    if cur.gothic_counters_128 > 0 && cand.gothic_counters_128 == 0 {
        return false;
    }
    if cand.gothic_ctr_loss() > cur.gothic_ctr_loss() {
        return false;
    }
    if cand.gothic_counters_128 > cur.gothic_counters_128.max(orig.ref_counters_128) + 1 {
        return false;
    }

    let tier_a = cur.gothic_zero_ctr()
        && !cand.gothic_zero_ctr()
        && cand.mincho.iou + 0.004 >= orig.mincho.iou
        && cand.mincho.chamfer_kage <= orig.mincho.chamfer_kage + 0.25;

    let fixed_mincho_ctr_or_topo = (cur.mincho_zero_ctr() && !cand.mincho_zero_ctr())
        || cand.mincho.topology.errors() < cur.mincho.topology.errors()
        || status_rank(cand.mincho.status) > status_rank(cur.mincho.status);
    let tier_b = fixed_mincho_ctr_or_topo
        && cand.mincho.iou + 0.005 >= orig.mincho.iou
        && cand.mincho.chamfer_kage <= orig.mincho.chamfer_kage + 0.25;

    let tier_c = cur.gothic_ctr_loss() >= 2
        && cand.gothic_ctr_loss() < cur.gothic_ctr_loss()
        && cand.mincho.iou + 0.003 >= orig.mincho.iou
        && cand.mincho.chamfer_kage <= orig.mincho.chamfer_kage + 0.20;

    let tier_d = (cand.total_decl_tgaps() < cur.total_decl_tgaps()
        || (cand.total_decl_tgaps() <= cur.total_decl_tgaps()
            && cand.total_tgaps() < cur.total_tgaps()))
        && cand.mincho.iou >= orig.mincho.iou - 0.0005
        && cand.mincho.composite_score >= orig.mincho.composite_score - 0.0005;

    tier_a || tier_b || tier_c || tier_d
}

fn candidate_cmp(a: &CrossStyleEval, b: &CrossStyleEval) -> std::cmp::Ordering {
    (!a.gothic_zero_ctr())
        .cmp(&!b.gothic_zero_ctr())
        .then_with(|| (!a.mincho_zero_ctr()).cmp(&!b.mincho_zero_ctr()))
        .then_with(|| status_rank(a.mincho.status).cmp(&status_rank(b.mincho.status)))
        .then_with(|| b.mincho.topology.errors().cmp(&a.mincho.topology.errors()))
        .then_with(|| b.gothic_ctr_loss().cmp(&a.gothic_ctr_loss()))
        .then_with(|| b.total_decl_tgaps().cmp(&a.total_decl_tgaps()))
        .then_with(|| b.total_tgaps().cmp(&a.total_tgaps()))
        .then_with(|| {
            a.mincho
                .composite_score
                .total_cmp(&b.mincho.composite_score)
        })
        .then_with(|| a.mincho.iou.total_cmp(&b.mincho.iou))
}

/// Strictly better check for comparing external fallback candidates against `best_eval`.
pub fn is_better_cross_style(cand: &CrossStyleEval, best: &CrossStyleEval) -> bool {
    candidate_cmp(cand, best) == std::cmp::Ordering::Greater
}

fn clamp_kage_pt(p: Point) -> Point {
    Point::new(p.x.clamp(1.0, 199.0), p.y.clamp(1.0, 199.0))
}

fn mutate_end_code(code: u32, new_low: u32) -> u32 {
    (code / 100) * 100 + new_low
}

fn serialize_and_eval(
    target: &TargetGlyph,
    ref_u8_128: &[u8],
    trial: &KageGlyph,
    store: &dyn GlyphStore,
    seen: &mut HashSet<String>,
) -> Option<(KageGlyph, CrossStyleEval)> {
    let raw = trial.to_kage_string();
    if !seen.insert(raw.clone()) {
        return None;
    }
    let parsed = parse_kage_doc(&raw).ok()?;
    let ev = evaluate_cross_style(target, Some(ref_u8_128), &parsed, store);
    Some((parsed, ev))
}

fn pass1_tgap_candidates(glyph: &KageGlyph, cur: &CrossStyleEval) -> Vec<KageGlyph> {
    let mut out = Vec::new();
    for gap in cur
        .mincho_gap_details
        .iter()
        .chain(cur.gothic_gap_details.iter())
    {
        let Some(KageEntry::Stroke(orig_s)) = glyph.entries.get(gap.source_entry_idx) else {
            continue;
        };
        if orig_s.kind != StrokeKind::Straight || orig_s.points.len() < 2 {
            continue;
        }
        let end_idx = if gap.is_head {
            0
        } else {
            orig_s.points.len() - 1
        };
        let other_idx = if gap.is_head {
            1
        } else {
            orig_s.points.len() - 2
        };
        let p = orig_s.points[end_idx];
        let q = orig_s.points[other_idx];

        let mut snapped_pt = p;
        let overshoot_pt = if gap.is_horiz {
            let vx = gap.target_coord as f32;
            snapped_pt.x = vx.clamp(1.0, 199.0);
            let dir = if vx >= q.x { 1.0f32 } else { -1.0f32 };
            Point::new((vx + dir * 1.5).clamp(1.0, 199.0), p.y)
        } else {
            let hy = gap.target_coord as f32;
            snapped_pt.y = hy.clamp(1.0, 199.0);
            let dir = if hy >= q.y { 1.0f32 } else { -1.0f32 };
            Point::new(p.x, (hy + dir * 1.5).clamp(1.0, 199.0))
        };

        let cur_code = if gap.is_head {
            orig_s.head
        } else {
            orig_s.tail
        };
        let low = cur_code % 100;

        let push_variant = |out: &mut Vec<KageGlyph>, new_pt: Point, new_code: u32| {
            let mut next_s = orig_s.clone();
            next_s.points[end_idx] = new_pt;
            if gap.is_head {
                next_s.head = new_code;
            } else {
                next_s.tail = new_code;
            }
            let mut next_g = glyph.clone();
            next_g.entries[gap.source_entry_idx] = KageEntry::Stroke(next_s);
            out.push(next_g);
        };

        // 1. Snap to target centerline keeping endpoint code.
        push_variant(&mut out, snapped_pt, cur_code);
        // 2. Snap to target centerline converting open/tapered codes to connect (`2`), or connect->open (`0`).
        if matches!(low, 0 | 4 | 7 | 8) {
            push_variant(&mut out, snapped_pt, mutate_end_code(cur_code, 2));
        } else if matches!(low, 2 | 23 | 32) {
            push_variant(&mut out, snapped_pt, mutate_end_code(cur_code, 0));
        }
        // 3. Snap +1.5 past target centerline.
        push_variant(&mut out, overshoot_pt, cur_code);
        if matches!(low, 0 | 4 | 7 | 8) {
            push_variant(&mut out, overshoot_pt, mutate_end_code(cur_code, 2));
        }
        // 4. For small gaps (<= 4.0), try endpoint-code-only adjustment.
        if gap.gap <= 4.0 {
            if low == 0 {
                push_variant(&mut out, p, mutate_end_code(cur_code, 2));
                push_variant(&mut out, p, mutate_end_code(cur_code, 32));
                if gap.is_horiz && !gap.is_head {
                    push_variant(&mut out, p, mutate_end_code(cur_code, 23));
                }
            } else if matches!(low, 2 | 23 | 32) {
                push_variant(&mut out, p, mutate_end_code(cur_code, 0));
            }
        }
    }
    out
}

fn dilate_region_mask(regions: &[Vec<usize>], radius: isize) -> Vec<bool> {
    let mut out = vec![false; PIXELS];
    for reg in regions {
        for &idx in reg {
            let x = (idx % SIDE) as isize;
            let y = (idx / SIDE) as isize;
            for ny in (y - radius).max(0)..=(y + radius).min(127) {
                let row = (ny as usize) * SIDE;
                for nx in (x - radius).max(0)..=(x + radius).min(127) {
                    out[row + (nx as usize)] = true;
                }
            }
        }
    }
    out
}

fn counter_bboxes_kage(regions: &[Vec<usize>]) -> Vec<(f32, f32, f32, f32)> {
    regions
        .iter()
        .filter(|r| !r.is_empty())
        .map(|r| {
            let mut min_x = 200.0f32;
            let mut min_y = 200.0f32;
            let mut max_x = 0.0f32;
            let mut max_y = 0.0f32;
            for &idx in r {
                let kx = ((idx % SIDE) as f32 + 0.5) * 200.0 / 128.0;
                let ky = ((idx / SIDE) as f32 + 0.5) * 200.0 / 128.0;
                min_x = min_x.min(kx);
                min_y = min_y.min(ky);
                max_x = max_x.max(kx);
                max_y = max_y.max(ky);
            }
            (min_x, min_y, max_x, max_y)
        })
        .collect()
}

fn leak_opening_score(mask: &[u8], leak_ring: &[bool]) -> usize {
    let mut border_white = vec![false; PIXELS];
    let mut queue = VecDeque::new();
    for x in 0..SIDE {
        for y in [0, SIDE - 1] {
            let i = y * SIDE + x;
            if mask[i] < 128 && !border_white[i] {
                border_white[i] = true;
                queue.push_back(i);
            }
        }
    }
    for y in 0..SIDE {
        for x in [0, SIDE - 1] {
            let i = y * SIDE + x;
            if mask[i] < 128 && !border_white[i] {
                border_white[i] = true;
                queue.push_back(i);
            }
        }
    }
    while let Some(idx) = queue.pop_front() {
        let x = idx % SIDE;
        let y = idx / SIDE;
        let neighbors = [
            x.checked_sub(1).map(|nx| y * SIDE + nx),
            (x + 1 < SIDE).then(|| y * SIDE + x + 1),
            y.checked_sub(1).map(|ny| ny * SIDE + x),
            (y + 1 < SIDE).then(|| (y + 1) * SIDE + x),
        ];
        for n in neighbors.into_iter().flatten() {
            if mask[n] < 128 && !border_white[n] {
                border_white[n] = true;
                queue.push_back(n);
            }
        }
    }
    (0..PIXELS)
        .filter(|&i| leak_ring[i] && border_white[i])
        .count()
}

fn nearest_point_in_halfspace(
    p: Point,
    outward: Point,
    other_strokes: &[KageStroke],
    max_dist: f32,
) -> Option<Point> {
    let mut best_d = max_dist;
    let mut best_pt = None;
    for s in other_strokes {
        for w in s.points.windows(2) {
            let (a, b) = (w[0], w[1]);
            let abx = b.x - a.x;
            let aby = b.y - a.y;
            let len2 = abx * abx + aby * aby;
            let proj = if len2 <= 1e-4 {
                a
            } else {
                let t = (((p.x - a.x) * abx + (p.y - a.y) * aby) / len2).clamp(0.0, 1.0);
                Point::new(a.x + t * abx, a.y + t * aby)
            };
            let d = p.dist(proj);
            if d < 0.5 || d > best_d {
                continue;
            }
            let dot = (proj.x - p.x) * outward.x + (proj.y - p.y) * outward.y;
            if d <= 5.0 || dot >= -0.25 * d {
                best_d = d;
                best_pt = Some(proj);
            }
        }
    }
    best_pt
}

/// Generate `(entry_idx, mutated_entry, priority)` candidates for Pass 2 counter-leak seam sealing.
fn pass2_entry_edits(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    cur: &CrossStyleEval,
    store: &dyn GlyphStore,
) -> (Vec<(usize, KageEntry)>, Vec<bool>, bool) {
    let mut leaking_regions: Vec<Vec<usize>> = Vec::new();
    let (_, ref_regs) = count_enclosed_counters_128(&cur.ref_u8);
    let check_gothic = cur.gothic_zero_ctr() || cur.gothic_ctr_loss() >= 2;
    let check_mincho = cur.mincho_zero_ctr() || cur.mincho.topology.opened_counters > 0;

    if check_gothic {
        let (_, g_regs) = count_enclosed_counters_128(&cur.gothic_u8);
        leaking_regions.extend(unmatched_counter_regions(&ref_regs, &g_regs));
    }
    if check_mincho {
        let (_, m_regs) = count_enclosed_counters_128(&cur.mincho_u8);
        leaking_regions.extend(unmatched_counter_regions(&ref_regs, &m_regs));
        let m_f32: Vec<f32> = cur.mincho_u8.iter().map(|&v| v as f32 / 255.0).collect();
        let topo_diff = crate::topology::differences(&target.features_128.ink, &m_f32);
        leaking_regions.extend(topo_diff.opened);
    }

    if leaking_regions.is_empty() {
        return (Vec::new(), Vec::new(), check_gothic);
    }

    let seam_band = dilate_region_mask(&leaking_regions, 6);
    let leak_ring = dilate_region_mask(&leaking_regions, 2);
    let bboxes = counter_bboxes_kage(&leaking_regions);

    let near_leak = |x: f32, y: f32| -> bool {
        let px = ((x * 128.0 / 200.0).round() as isize).clamp(0, 127) as usize;
        let py = ((y * 128.0 / 200.0).round() as isize).clamp(0, 127) as usize;
        seam_band[py * SIDE + px]
            || bboxes.iter().any(|&(x0, y0, x1, y1)| {
                x >= x0 - 14.0 && x <= x1 + 14.0 && y >= y0 - 14.0 && y <= y1 + 14.0
            })
    };

    let expanded = expand_doc_glyph(glyph, store, 16);
    let resolved_all: Vec<(usize, KageStroke)> = expanded
        .strokes
        .iter()
        .zip(expanded.source_entry_indices.iter().copied())
        .map(|(s, idx)| (idx, KageStroke::from_expanded_stroke(s)))
        .collect();

    let mut edits = Vec::new();

    for (entry_idx, entry) in glyph.entries.iter().enumerate() {
        match entry {
            KageEntry::Stroke(s) => {
                if s.points.len() < 2 {
                    continue;
                }
                let others: Vec<KageStroke> = resolved_all
                    .iter()
                    .filter(|(src, _)| *src != entry_idx)
                    .map(|(_, st)| st.clone())
                    .collect();

                for &is_head in &[true, false] {
                    let end_idx = if is_head { 0 } else { s.points.len() - 1 };
                    let prev_idx = if is_head { 1 } else { s.points.len() - 2 };
                    let p = s.points[end_idx];
                    if !near_leak(p.x, p.y) {
                        continue;
                    }
                    let adj = s.points[prev_idx];
                    let vx = p.x - adj.x;
                    let vy = p.y - adj.y;
                    let vlen = (vx * vx + vy * vy).sqrt();
                    if vlen < 0.5 {
                        continue;
                    }
                    let outward = Point::new(vx / vlen, vy / vlen);
                    let cur_code = if is_head { s.head } else { s.tail };
                    let low = cur_code % 100;

                    let mut push_s = |pt: Point, code: u32| {
                        let mut ns = s.clone();
                        ns.points[end_idx] = clamp_kage_pt(pt);
                        if is_head {
                            ns.head = code;
                        } else {
                            ns.tail = code;
                        }
                        edits.push((entry_idx, KageEntry::Stroke(ns)));
                    };

                    // (a) Nearest stroke segment snap + +1.5 overshoot
                    if let Some(proj) = nearest_point_in_halfspace(p, outward, &others, 14.0) {
                        push_s(proj, cur_code);
                        if matches!(low, 0 | 4 | 7 | 8) {
                            push_s(proj, mutate_end_code(cur_code, 2));
                        }
                        if matches!(low, 4 | 7 | 8) {
                            push_s(proj, mutate_end_code(cur_code, 0));
                        }
                        let dx = proj.x - p.x;
                        let dy = proj.y - p.y;
                        let dl = (dx * dx + dy * dy).sqrt().max(1e-4);
                        let over = Point::new(proj.x + 1.5 * dx / dl, proj.y + 1.5 * dy / dl);
                        push_s(over, cur_code);
                        if matches!(low, 0 | 4 | 7 | 8) {
                            push_s(over, mutate_end_code(cur_code, 2));
                        }
                    }

                    // (b) Outward tangent extension
                    for &ext in &[2.0f32, 4.0, 6.5, 9.0] {
                        let ext_pt = Point::new(p.x + outward.x * ext, p.y + outward.y * ext);
                        push_s(ext_pt, cur_code);
                        if matches!(low, 4 | 7 | 8) {
                            push_s(ext_pt, mutate_end_code(cur_code, 0));
                        }
                        if matches!(low, 0 | 4 | 7 | 8) {
                            push_s(ext_pt, mutate_end_code(cur_code, 2));
                        }
                    }

                    // (c) Endpoint code toggle at unchanged coordinate
                    if matches!(low, 2 | 4 | 7 | 8 | 12 | 22 | 32) {
                        push_s(p, mutate_end_code(cur_code, 0));
                    }
                    if matches!(low, 0 | 4 | 7 | 8) {
                        push_s(p, mutate_end_code(cur_code, 2));
                    }
                }
            }
            KageEntry::Component(c) => {
                let touches = bboxes.iter().any(|&(x0, y0, x1, y1)| {
                    c.x2 >= x0 - 14.0 && c.x1 <= x1 + 14.0 && c.y2 >= y0 - 14.0 && c.y1 <= y1 + 14.0
                });
                if !touches {
                    continue;
                }
                for &delta in &[-4.0f32, -2.0, 2.0, 4.0] {
                    if c.x1 + delta >= 0.0 && c.x2 > c.x1 + delta + 6.0 {
                        let mut nc = c.clone();
                        nc.x1 += delta;
                        edits.push((entry_idx, KageEntry::Component(nc)));
                    }
                    if c.x2 + delta <= 200.0 && c.x2 + delta > c.x1 + 6.0 {
                        let mut nc = c.clone();
                        nc.x2 += delta;
                        edits.push((entry_idx, KageEntry::Component(nc)));
                    }
                    if c.y1 + delta >= 0.0 && c.y2 > c.y1 + delta + 6.0 {
                        let mut nc = c.clone();
                        nc.y1 += delta;
                        edits.push((entry_idx, KageEntry::Component(nc)));
                    }
                    if c.y2 + delta <= 200.0 && c.y2 + delta > c.y1 + 6.0 {
                        let mut nc = c.clone();
                        nc.y2 += delta;
                        edits.push((entry_idx, KageEntry::Component(nc)));
                    }
                }
            }
            KageEntry::Transform(_) => {}
        }
    }

    (edits, leak_ring, check_gothic)
}

pub fn repair_cross_style_junctions_and_counters(
    target: &TargetGlyph,
    ref_u8_128: Option<&[u8]>,
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    max_rounds: usize,
) -> (KageGlyph, CrossStyleEval, CrossStyleRepairStats) {
    let orig_eval = evaluate_cross_style(target, ref_u8_128, glyph, store);
    let mut stats = CrossStyleRepairStats::default();
    if !orig_eval.is_complete || !orig_eval.needs_repair() || max_rounds == 0 {
        return (glyph.clone(), orig_eval, stats);
    }

    let ref_u8 = orig_eval.ref_u8.clone();
    let mut cur_glyph = glyph.clone();
    let mut cur_eval = orig_eval.clone();
    let mut seen = HashSet::new();
    seen.insert(cur_glyph.to_kage_string());

    for _round in 0..max_rounds {
        if !cur_eval.needs_repair() {
            break;
        }
        stats.rounds += 1;
        let mut accepted_step = false;

        // Pass 1: Confirmed orthogonal T-junction gap repair.
        if cur_eval.total_tgaps() > 0 {
            let p1_trials = pass1_tgap_candidates(&cur_glyph, &cur_eval);
            let mut best: Option<(KageGlyph, CrossStyleEval)> = None;
            for trial in p1_trials {
                let Some((parsed, cand_eval)) =
                    serialize_and_eval(target, &ref_u8, &trial, store, &mut seen)
                else {
                    continue;
                };
                if accepts_cross_style_edit(&orig_eval, &cur_eval, &cand_eval)
                    && best.as_ref().is_none_or(|(_, b)| {
                        candidate_cmp(&cand_eval, b) == std::cmp::Ordering::Greater
                    })
                {
                    best = Some((parsed, cand_eval));
                }
            }
            if let Some((next_g, next_ev)) = best {
                cur_glyph = next_g;
                cur_eval = next_ev;
                stats.tgap_edits += 1;
                accepted_step = true;
            }
        }

        if accepted_step {
            continue;
        }

        // Pass 2: Counter-leak seam sealing (Gothic 0-ctr, Gothic loss>=2, Mincho 0-ctr / opened counters).
        if cur_eval.gothic_zero_ctr()
            || cur_eval.gothic_ctr_loss() >= 2
            || cur_eval.mincho_zero_ctr()
            || cur_eval.mincho.topology.opened_counters > 0
        {
            let (entry_edits, leak_ring, prefer_gothic_leak) =
                pass2_entry_edits(target, &cur_glyph, &cur_eval, store);
            if entry_edits.is_empty() {
                break;
            }

            let base_leak = if prefer_gothic_leak {
                leak_opening_score(&cur_eval.gothic_u8, &leak_ring)
            } else {
                leak_opening_score(&cur_eval.mincho_u8, &leak_ring)
            };

            let mut best_single: Option<(KageGlyph, CrossStyleEval)> = None;
            let mut partial_by_entry: Vec<(usize, usize, KageEntry)> = Vec::new();
            let mut local_seen = HashSet::new();

            for (entry_idx, new_entry) in entry_edits {
                let mut trial = cur_glyph.clone();
                trial.entries[entry_idx] = new_entry.clone();
                let raw = trial.to_kage_string();
                if !local_seen.insert(raw.clone()) {
                    continue;
                }
                if seen.contains(&raw) {
                    continue;
                }
                let Ok(parsed) = parse_kage_doc(&raw) else {
                    continue;
                };
                let cand_eval = evaluate_cross_style(target, Some(&ref_u8), &parsed, store);
                seen.insert(raw);

                if accepts_cross_style_edit(&orig_eval, &cur_eval, &cand_eval) {
                    if best_single.as_ref().is_none_or(|(_, b)| {
                        candidate_cmp(&cand_eval, b) == std::cmp::Ordering::Greater
                    }) {
                        best_single = Some((parsed, cand_eval));
                    }
                    continue;
                }

                // Record promising partial leak-narrowing edits for 2-gap combo fallback.
                if (cur_eval.gothic_zero_ctr()
                    || cur_eval.gothic_ctr_loss() >= 2
                    || cur_eval.mincho_zero_ctr())
                    && cand_eval.is_complete
                    && cand_eval.gothic_valid_path
                    && cand_eval.gothic_ink <= 0.54f64.max(orig_eval.gothic_ink + 0.005)
                    && cand_eval.mincho.topology.missing_marks
                        <= cur_eval.mincho.topology.missing_marks
                    && cand_eval.mincho.topology.opened_counters
                        <= cur_eval.mincho.topology.opened_counters
                    && cand_eval.mincho.topology.new_counters
                        <= cur_eval.mincho.topology.new_counters
                    && status_rank(cand_eval.mincho.status) >= status_rank(cur_eval.mincho.status)
                    && cand_eval.mincho.iou + 0.003 >= orig_eval.mincho.iou
                {
                    let leak = if prefer_gothic_leak {
                        leak_opening_score(&cand_eval.gothic_u8, &leak_ring)
                    } else {
                        leak_opening_score(&cand_eval.mincho_u8, &leak_ring)
                    };
                    if leak < base_leak {
                        partial_by_entry.push((base_leak - leak, entry_idx, new_entry));
                    }
                }
            }

            if let Some((next_g, next_ev)) = best_single {
                cur_glyph = next_g;
                cur_eval = next_ev;
                stats.counter_edits += 1;
                accepted_step = true;
            } else if !partial_by_entry.is_empty() {
                partial_by_entry.sort_by_key(|b| std::cmp::Reverse(b.0));
                let mut distinct_partials: Vec<(usize, KageEntry)> = Vec::new();
                let mut seen_entries = HashSet::new();
                for (_, idx, entry) in partial_by_entry {
                    if seen_entries.insert(idx) {
                        distinct_partials.push((idx, entry));
                        if distinct_partials.len() >= 8 {
                            break;
                        }
                    }
                }
                let mut best_combo: Option<(KageGlyph, CrossStyleEval)> = None;
                for i in 0..distinct_partials.len() {
                    for j in (i + 1)..distinct_partials.len() {
                        let mut trial = cur_glyph.clone();
                        trial.entries[distinct_partials[i].0] = distinct_partials[i].1.clone();
                        trial.entries[distinct_partials[j].0] = distinct_partials[j].1.clone();
                        let Some((parsed, cand_eval)) =
                            serialize_and_eval(target, &ref_u8, &trial, store, &mut seen)
                        else {
                            continue;
                        };
                        if accepts_cross_style_edit(&orig_eval, &cur_eval, &cand_eval)
                            && best_combo.as_ref().is_none_or(|(_, b)| {
                                candidate_cmp(&cand_eval, b) == std::cmp::Ordering::Greater
                            })
                        {
                            best_combo = Some((parsed, cand_eval));
                        }
                    }
                }
                if let Some((next_g, next_ev)) = best_combo {
                    cur_glyph = next_g;
                    cur_eval = next_ev;
                    stats.combo_edits += 1;
                    accepted_step = true;
                }
            }
        }

        if !accepted_step {
            break;
        }
    }

    (cur_glyph, cur_eval, stats)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_engine::{StyleParams, raster::rasterize_doc_glyph};
    use moji_kage_format::MemoryGlyphStore;

    fn make_target(
        name: &str,
        kage: &str,
        params: StyleParams,
        store: &dyn GlyphStore,
    ) -> (TargetGlyph, Vec<u8>) {
        let g = parse_kage_doc(kage).unwrap();
        let f32_mask = rasterize_doc_glyph(&g, store, params, 128);
        let u8_mask = to_u8_mask(&f32_mask);
        let mut q4 = f32_mask;
        for px in &mut q4 {
            *px = (*px * 15.0).round() / 15.0;
        }
        let target = build_target_glyph(name, q4, ScriptHint::Kanji, 0.4, 1, false);
        (target, u8_mask)
    }

    #[test]
    fn closes_confirmed_orthogonal_t_junction_gap() {
        let store = MemoryGlyphStore::new();
        let ref_kage = "1:12:12:40:30:40:170$1:12:12:160:30:160:170$1:2:2:40:40:160:40$1:2:2:40:100:160:100$1:2:2:40:160:160:160";
        let gapped_kage = "1:12:12:40:30:40:170$1:12:12:160:30:160:170$1:2:2:40:40:160:40$1:2:2:49:100:160:100$1:2:2:40:160:160:160";
        let (target, ref_u8) = make_target("hi-gap", ref_kage, StyleParams::mincho(), &store);
        let gapped = parse_kage_doc(gapped_kage).unwrap();
        let before = evaluate_cross_style(&target, Some(&ref_u8), &gapped, &store);
        assert!(before.total_tgaps() > 0, "expected detected T-junction gap");

        let (repaired, after, stats) =
            repair_cross_style_junctions_and_counters(&target, Some(&ref_u8), &gapped, &store, 6);
        assert!(stats.tgap_edits > 0, "expected T-gap repair step");
        assert!(
            after.total_tgaps() < before.total_tgaps(),
            "expected T-junction gaps reduced: before={} after={}",
            before.total_tgaps(),
            after.total_tgaps()
        );
        assert_eq!(after.mincho_counters_128, before.ref_counters_128);
        assert!(after.gothic_counters_128 >= 1);
        assert_ne!(repaired.to_kage_string(), gapped_kage);
    }

    #[test]
    fn seals_gothic_hairline_counter_collapse() {
        let store = MemoryGlyphStore::new();
        // Clean closed box reference vs box whose right vertical bar stops slightly short so
        // Gothic (without Mincho corner overhang) leaves a hairline leak.
        let ref_kage =
            "1:12:12:45:40:45:160$1:2:2:45:40:155:40$1:12:12:155:40:155:160$1:2:2:45:160:155:160";
        let leak_kage =
            "1:12:12:45:40:45:160$1:2:2:45:40:155:40$1:0:2:155:49:155:160$1:2:2:45:160:155:160";
        let (target, ref_u8) = make_target("kuchi-leak", ref_kage, StyleParams::mincho(), &store);
        let leak = parse_kage_doc(leak_kage).unwrap();
        let before = evaluate_cross_style(&target, Some(&ref_u8), &leak, &store);
        assert!(
            before.gothic_zero_ctr() || before.mincho_zero_ctr(),
            "expected counter leak before repair (gothic={}, mincho={})",
            before.gothic_counters_128,
            before.mincho_counters_128
        );

        let (_repaired, after, _stats) =
            repair_cross_style_junctions_and_counters(&target, Some(&ref_u8), &leak, &store, 6);
        assert_eq!(after.gothic_counters_128, 1);
        assert_eq!(after.mincho_counters_128, 1);
        assert_eq!(after.mincho.topology.errors(), 0);
        assert_eq!(after.mincho.status, TriageStatus::HighConfidence);
    }

    #[test]
    fn rejects_false_positive_t_snap_on_intentional_gap() {
        let store = MemoryGlyphStore::new();
        // Intentional open gap (9 KAGE units) between outer vertical stems (x=40, 160)
        // and inner horizontal bar (x=49..151), verified against thin wireframe reference ink.
        let open_kage = "1:12:12:40:30:40:170$1:0:0:49:90:151:90$1:12:12:160:40:160:170";
        let (target, ref_u8) = make_target(
            "intentional-gap",
            open_kage,
            StyleParams::wireframe(),
            &store,
        );
        let glyph = parse_kage_doc(open_kage).unwrap();
        let before = evaluate_cross_style(&target, Some(&ref_u8), &glyph, &store);
        assert_eq!(before.total_tgaps(), 0);

        let (repaired, after, stats) =
            repair_cross_style_junctions_and_counters(&target, Some(&ref_u8), &glyph, &store, 6);
        assert_eq!(repaired.to_kage_string(), glyph.to_kage_string());
        assert_eq!(stats.tgap_edits, 0);
        assert_eq!(stats.counter_edits, 0);
        assert_eq!(after.total_tgaps(), 0);
    }

    #[cfg(feature = "native")]
    #[test]
    fn evaluate_cross_style_with_bunsen_params_validates_box_glyph() {
        let store = MemoryGlyphStore::new();
        let box_kage = "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:2:50:100:150:100$1:2:2:50:170:150:170";
        let mincho = crate::bunsen_production_style_params(moji_kage_engine::FontStyle::Mincho);
        let gothic = crate::bunsen_production_style_params(moji_kage_engine::FontStyle::Gothic);
        let (target, ref_u8) = make_target("bunsen-cs-box", box_kage, mincho, &store);
        let glyph = parse_kage_doc(box_kage).unwrap();
        let ev = evaluate_cross_style_with_params(
            &target,
            Some(&ref_u8),
            &glyph,
            &store,
            mincho,
            gothic,
        );
        assert!(ev.is_complete);
        assert!(ev.gothic_valid_path);
        assert!(!ev.gothic_zero_ctr());
        assert!(ev.mincho.iou > 0.99);
    }
}
