use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;

use kurbo::{BezPath, Shape};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_strokes,
    render_strokes,
};
use moji_kage_format::{ExpandedStroke, GlyphStore, expand_glyph};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use skrifa::GlyphId;

use crate::EvalError;
use crate::audit::{
    AuditTarget, catalog_gothic_mask, catalog_mask, collect_font_targets, has_oob,
    mask_geometry_kage,
};
use crate::corpus::SourceSet;
use crate::metrics::{compute_ious, count_enclosed_counters};
use crate::raster::{
    ContactSheetRow, TriStyleContactRow, rasterize_kage_path, render_contact_sheet,
    render_tri_style_contact_sheet, write_png_rgba,
};
use crate::ref_font::RefFont;

const TOPO_THRESHOLDS: [u8; 3] = [102, 77, 128];

#[derive(Debug, Clone, Copy, Default, Serialize, Deserialize)]
pub struct TopoSummary {
    pub missing_marks: usize,
    pub opened_counters: usize,
    pub new_counters: usize,
    pub cc_diff: isize,
}

impl TopoSummary {
    pub fn errors(self) -> usize {
        self.missing_marks + self.opened_counters + self.new_counters
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CohortQualityStats {
    pub name: String,
    pub count: usize,
    pub clean_count: usize,
    pub mean_iou_128: f64,
    pub mean_iou_48: f64,
    pub mean_iou_24: f64,
    pub mean_iou_16: f64,
    pub mincho_mean_ink: f64,
    pub mincho_ink_stddev: f64,
    pub mincho_ink_p10: f64,
    pub mincho_ink_p90: f64,
    pub mincho_mean_ink_diff: f64,
    pub mincho_bbox_w_stddev: f64,
    pub mincho_bbox_h_stddev: f64,
    pub topo_error_glyphs: usize,
    pub topo_error_rate: f64,
    pub missing_marks_total: usize,
    pub opened_counters_total: usize,
    pub new_counters_total: usize,
    pub cc_diff_nonzero_glyphs: usize,
    pub t_junction_gap_glyphs: usize,
    pub t_junction_gap_total: usize,
    pub declared_t_gap_glyphs: usize,
    pub declared_t_gap_total: usize,
    pub proximity_t_gap_glyphs: usize,
    pub proximity_t_gap_total: usize,
    pub mincho_counters_128_nonzero: usize,
    pub mincho_counters_24_retained: usize,
    pub mincho_counter_24_retention: f64,
    pub gothic_clean_count: usize,
    pub gothic_mean_ink: f64,
    pub gothic_ink_stddev: f64,
    pub gothic_ink_p10: f64,
    pub gothic_ink_p90: f64,
    pub gothic_over_dark_count: usize,
    pub gothic_bbox_w_stddev: f64,
    pub gothic_bbox_h_stddev: f64,
    pub gothic_counters_128_nonzero: usize,
    pub gothic_counters_24_retained: usize,
    pub gothic_counter_24_retention: f64,
    pub gothic_t_gap_glyphs: usize,
    pub gothic_t_gap_total: usize,
    pub gothic_declared_t_gap_total: usize,
    pub gothic_proximity_t_gap_total: usize,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct AssetHazardsSummary {
    pub total: usize,
    pub curve_start_22_glyphs: usize,
    pub curve_start_22_strokes: usize,
    pub tiny_stroke_glyphs: usize,
    pub tiny_stroke_count: usize,
    pub oob_glyphs: usize,
    pub missing_ref_glyphs: usize,
    pub truncated_depth_glyphs: usize,
    pub invalid_gothic_path_glyphs: usize,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct AssetHazardGroups {
    pub ipamj: AssetHazardsSummary,
    pub acgjm_clean: AssetHazardsSummary,
    pub acgjm_ai: AssetHazardsSummary,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct IvsQualitySummary {
    pub base_codepoints_total: usize,
    pub base_codepoints_evaluated: usize,
    pub pair_count: usize,
    pub distinct_kage_pair_count: usize,
    pub same_kage_name_pair_count: usize,
    pub mincho_mean_ref_pair_iou: f64,
    pub mincho_mean_gen_pair_iou: f64,
    pub gothic_mean_gen_pair_iou: f64,
    pub mincho_mean_min_margin: f64,
    pub mincho_confused_count: usize,
    pub mincho_collapsed_count: usize,
    pub gothic_collapsed_count: usize,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct AiGjCrossStyleSummary {
    pub total_targets: usize,
    pub clean_rendered: usize,
    pub mincho_mean_iou_128: f64,
    pub mincho_mean_iou_24: f64,
    pub mincho_topo_error_glyphs: usize,
    pub mincho_missing_marks_total: usize,
    pub mincho_opened_counters_total: usize,
    pub mincho_new_counters_total: usize,
    pub t_junction_gap_glyphs: usize,
    pub declared_t_gap_glyphs: usize,
    pub proximity_t_gap_glyphs: usize,
    pub gothic_t_gap_glyphs: usize,
    pub mincho_mean_ink: f64,
    pub gothic_mean_ink: f64,
    pub gothic_over_dark_count: usize,
    pub mincho_zero_ctr_when_ref_nonzero: usize,
    pub gothic_zero_ctr_when_ref_nonzero: usize,
    pub gothic_ctr_loss_ge2_count: usize,
    pub gothic_invalid_path_count: usize,
    pub curve_start_22_glyphs: usize,
    pub tiny_stroke_glyphs: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct QualityAuditReport {
    pub total_queued: usize,
    pub total_evaluated: usize,
    pub ref_empty_count: usize,
    pub overall_all: CohortQualityStats,
    pub kanji_1_6: CohortQualityStats,
    pub kanji_7_12: CohortQualityStats,
    pub kanji_13_18: CohortQualityStats,
    pub kanji_19_24: CohortQualityStats,
    pub kanji_25_plus: CohortQualityStats,
    pub kana: CohortQualityStats,
    pub ascii_halfwidth: CohortQualityStats,
    pub nonkanji_fullwidth: CohortQualityStats,
    pub acgjm_clean: CohortQualityStats,
    pub acgjm_ai: CohortQualityStats,
    pub ivs_summary: IvsQualitySummary,
    pub ai_gj_cross_style: AiGjCrossStyleSummary,
    pub asset_hazards: AssetHazardGroups,
}

#[derive(Clone)]
struct QualityRow {
    source: SourceSet,
    gid: u32,
    kage_name: String,
    match_kind: String,
    cp_str: String,
    unicode_block: String,
    ref_advance_width: u16,
    stroke_count: usize,
    missing_refs: usize,
    truncated_depth: bool,
    has_oob: bool,
    curve_start_22_strokes: usize,
    tiny_strokes: usize,
    iou_128: f64,
    iou_48: f64,
    iou_24: f64,
    iou_16: f64,
    mincho_ink: f64,
    ink_diff: f64,
    mincho_bbox_w: f64,
    mincho_bbox_h: f64,
    cr_128: usize,
    cr_24: usize,
    gap_sites: Vec<JunctionSite>,
    cg_m_128: usize,
    cg_m_24: usize,
    topo: TopoSummary,
    regions: Vec<TopologyRegion>,
    t_junction_gap_count: usize,
    declared_t_gap_count: usize,
    proximity_t_gap_count: usize,
    max_t_junction_gap_kage: f64,
    gothic_valid_path: bool,
    gothic_ink: f64,
    gothic_bbox_w: f64,
    gothic_bbox_h: f64,
    cg_g_128: usize,
    cg_g_24: usize,
    gothic_t_junction_gap_count: usize,
    gothic_declared_t_gap_count: usize,
    gothic_proximity_t_gap_count: usize,
    gothic_max_t_junction_gap_kage: f64,
}

impl QualityRow {
    fn is_clean(&self) -> bool {
        self.stroke_count > 0 && self.missing_refs == 0 && !self.truncated_depth
    }

    fn is_gothic_clean(&self) -> bool {
        self.is_clean() && !self.has_oob && self.gothic_valid_path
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

pub(crate) fn resample_mask(mask_128: &[u8], dst_side: usize) -> Vec<u8> {
    if dst_side == 128 {
        return mask_128.to_vec();
    }
    let mut out = vec![0u8; dst_side * dst_side];
    for y in 0..dst_side {
        let y0 = (y * 128) / dst_side;
        let y1 = (((y + 1) * 128) / dst_side).max(y0 + 1).min(128);
        for x in 0..dst_side {
            let x0 = (x * 128) / dst_side;
            let x1 = (((x + 1) * 128) / dst_side).max(x0 + 1).min(128);
            let mut sum = 0u32;
            let mut cnt = 0u32;
            for sy in y0..y1 {
                for sx in x0..x1 {
                    sum += u32::from(mask_128[sy * 128 + sx]);
                    cnt += 1;
                }
            }
            out[y * dst_side + x] = (sum / cnt.max(1)) as u8;
        }
    }
    out
}

fn extract_topo_regions(mask: &[u8], thresh: u8, ink: bool) -> Vec<Vec<usize>> {
    let side = 128usize;
    let pixels_len = side * side;
    let mut seen = vec![false; pixels_len];
    let mut out = Vec::new();
    let mut queue = Vec::new();

    for start in 0..pixels_len {
        let is_ink = mask[start] >= thresh;
        if seen[start] || is_ink != ink {
            continue;
        }
        queue.clear();
        queue.push(start);
        seen[start] = true;
        let mut border = false;
        let mut cursor = 0usize;
        while cursor < queue.len() {
            let i = queue[cursor];
            cursor += 1;
            let x = i % side;
            let y = i / side;
            border |= x == 0 || y == 0 || x == side - 1 || y == side - 1;
            for ny in y.saturating_sub(1)..=(y + 1).min(side - 1) {
                for nx in x.saturating_sub(1)..=(x + 1).min(side - 1) {
                    if !ink && nx != x && ny != y {
                        continue;
                    }
                    let j = ny * side + nx;
                    if !seen[j] && (mask[j] >= thresh) == ink {
                        seen[j] = true;
                        queue.push(j);
                    }
                }
            }
        }
        if (ink && queue.len() >= 12) || (!ink && !border && queue.len() >= 4) {
            out.push(std::mem::take(&mut queue));
        }
    }
    out
}

fn unmatched_counters(counters: &[Vec<usize>], other: &[Vec<usize>]) -> Vec<Vec<usize>> {
    let mut labels = vec![0usize; 128 * 128];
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
        .filter(|(id, cell)| cell.len() >= 32 && !covered[id + 1])
        .map(|(_, cell)| cell.clone())
        .collect()
}

struct TopoDiff {
    marks: Vec<Vec<usize>>,
    opened: Vec<Vec<usize>>,
    closed: Vec<Vec<usize>>,
}

fn compare_topo_at(reference: &[u8], rendered: &[u8], thresh: u8) -> (TopoDiff, isize) {
    let ref_marks = extract_topo_regions(reference, thresh, true);
    let ref_ink_cc = ref_marks.len();
    let ref_counters = extract_topo_regions(reference, thresh, false);
    let gen_marks = extract_topo_regions(rendered, thresh, true);
    let gen_counters = extract_topo_regions(rendered, thresh, false);

    let marks = ref_marks
        .into_iter()
        .filter(|part| !part.iter().any(|&i| rendered[i] >= thresh))
        .collect();
    let opened = unmatched_counters(&ref_counters, &gen_counters);
    let closed = unmatched_counters(&gen_counters, &ref_counters);

    let cc_diff = gen_marks.len() as isize - ref_ink_cc as isize;

    (
        TopoDiff {
            marks,
            opened,
            closed,
        },
        cc_diff,
    )
}

fn retain_matching_regions(regions: &mut Vec<Vec<usize>>, other: &[Vec<usize>]) {
    regions.retain(|r| other.iter().any(|o| o.contains(&r[0]) || r.contains(&o[0])));
}

/// An isolated warning retained by all three cutoffs, in the 128px frame.
/// Bounds are [x0, y0, x1, y1], with the far edges excluded. Two errors in
/// different parts of a glyph should never cancel each other by count.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct TopologyRegion {
    pub kind: String,
    pub rect: [usize; 4],
    pub area: usize,
}
fn regions(d: &TopoDiff) -> Vec<TopologyRegion> {
    let mut sites = Vec::new();
    for (kind, parts) in [
        ("missing_marks", &d.marks),
        ("opened_counters", &d.opened),
        ("new_counters", &d.closed),
    ] {
        for pixels in parts {
            let mut rect = [128, 128, 0, 0];
            for &i in pixels {
                let (x, y) = (i % 128, i / 128);
                rect = [
                    rect[0].min(x),
                    rect[1].min(y),
                    rect[2].max(x + 1),
                    rect[3].max(y + 1),
                ];
            }
            sites.push(TopologyRegion {
                kind: kind.into(),
                rect,
                area: pixels.len(),
            })
        }
    }
    sites
}
pub fn topology_with_regions(ref_128: &[u8], gen_128: &[u8]) -> (TopoSummary, Vec<TopologyRegion>) {
    let (stats, d) = topology(ref_128, gen_128);
    (stats, regions(&d))
}

/// Detect whole missing marks, opened counters, newly closed counters, and 8-connected ink CC diff.
pub fn compute_topology_summary(ref_128: &[u8], gen_128: &[u8]) -> TopoSummary {
    topology(ref_128, gen_128).0
}
fn topology(ref_128: &[u8], gen_128: &[u8]) -> (TopoSummary, TopoDiff) {
    let (mut diff, cc_diff) = compare_topo_at(ref_128, gen_128, TOPO_THRESHOLDS[0]);
    for &thresh in &TOPO_THRESHOLDS[1..] {
        if diff.marks.is_empty() && diff.opened.is_empty() && diff.closed.is_empty() {
            break;
        }
        let (other, _) = compare_topo_at(ref_128, gen_128, thresh);
        retain_matching_regions(&mut diff.marks, &other.marks);
        retain_matching_regions(&mut diff.opened, &other.opened);
        retain_matching_regions(&mut diff.closed, &other.closed);
    }
    (
        TopoSummary {
            missing_marks: diff.marks.len(),
            opened_counters: diff.opened.len(),
            new_counters: diff.closed.len(),
            cc_diff,
        },
        diff,
    )
}

struct PreparedRefThresh {
    ref_marks: Vec<Vec<u16>>,
    ref_counters: Vec<Vec<u16>>,
    ref_counter_labels: Vec<u16>,
}

impl PreparedRefThresh {
    fn from_mask(ref_128: &[u8], thresh: u8) -> Self {
        let ref_marks: Vec<Vec<u16>> = extract_topo_regions(ref_128, thresh, true)
            .into_iter()
            .map(|part| part.into_iter().map(|i| i as u16).collect())
            .collect();
        let ref_counters: Vec<Vec<u16>> = extract_topo_regions(ref_128, thresh, false)
            .into_iter()
            .map(|cell| cell.into_iter().map(|i| i as u16).collect())
            .collect();
        let mut ref_counter_labels = vec![0u16; 128 * 128];
        for (id, cell) in ref_counters.iter().enumerate() {
            let lbl = (id + 1) as u16;
            for &p in cell {
                ref_counter_labels[p as usize] = lbl;
            }
        }
        Self {
            ref_marks,
            ref_counters,
            ref_counter_labels,
        }
    }
}

/// Precomputed multi-threshold reference topology for fast exact evaluation across many candidates.
pub(crate) struct PreparedRefTopology {
    thresholds: [PreparedRefThresh; 3],
}

struct TopoEvalScratch {
    seen: Vec<u32>,
    epoch: u32,
    queue: Vec<u16>,
    gen_labels: Vec<u16>,
    flat_pixels: Vec<u16>,
    slices: Vec<(usize, usize)>,
    overlap: Vec<usize>,
    ref_covered: Vec<bool>,
    gen_covered: Vec<bool>,
}

impl TopoEvalScratch {
    fn new() -> Self {
        Self {
            seen: vec![0; 128 * 128],
            epoch: 0,
            queue: Vec::with_capacity(512),
            gen_labels: vec![0; 128 * 128],
            flat_pixels: Vec::with_capacity(2048),
            slices: Vec::with_capacity(64),
            overlap: Vec::with_capacity(64),
            ref_covered: Vec::with_capacity(64),
            gen_covered: Vec::with_capacity(64),
        }
    }

    fn extract_gen_counters(&mut self, gen_128: &[u8], thresh: u8) {
        self.epoch = self.epoch.wrapping_add(1);
        if self.epoch == 0 {
            self.seen.fill(0);
            self.epoch = 1;
        }
        let epoch = self.epoch;
        self.gen_labels.fill(0);
        self.flat_pixels.clear();
        self.slices.clear();

        let side = 128usize;
        let pixels_len = side * side;
        for start in 0..pixels_len {
            if self.seen[start] == epoch || gen_128[start] >= thresh {
                continue;
            }
            self.queue.clear();
            self.queue.push(start as u16);
            self.seen[start] = epoch;
            let mut border = false;
            let mut cursor = 0usize;
            while cursor < self.queue.len() {
                let i = self.queue[cursor] as usize;
                cursor += 1;
                let x = i % side;
                let y = i / side;
                border |= x == 0 || y == 0 || x == side - 1 || y == side - 1;
                if x > 0 {
                    let j = i - 1;
                    if self.seen[j] != epoch && gen_128[j] < thresh {
                        self.seen[j] = epoch;
                        self.queue.push(j as u16);
                    }
                }
                if x + 1 < side {
                    let j = i + 1;
                    if self.seen[j] != epoch && gen_128[j] < thresh {
                        self.seen[j] = epoch;
                        self.queue.push(j as u16);
                    }
                }
                if y > 0 {
                    let j = i - side;
                    if self.seen[j] != epoch && gen_128[j] < thresh {
                        self.seen[j] = epoch;
                        self.queue.push(j as u16);
                    }
                }
                if y + 1 < side {
                    let j = i + side;
                    if self.seen[j] != epoch && gen_128[j] < thresh {
                        self.seen[j] = epoch;
                        self.queue.push(j as u16);
                    }
                }
            }
            if !border && self.queue.len() >= 4 {
                let off = self.flat_pixels.len();
                let len = self.queue.len();
                self.flat_pixels.extend_from_slice(&self.queue);
                self.slices.push((off, len));
                let lbl = self.slices.len() as u16;
                for &p in &self.queue {
                    self.gen_labels[p as usize] = lbl;
                }
            }
        }
    }

    fn mark_ref_covered(&mut self, ref_t: &PreparedRefThresh) {
        let rc_len = ref_t.ref_counters.len() + 1;
        self.ref_covered.clear();
        self.ref_covered.resize(rc_len, false);
        if self.overlap.len() < rc_len {
            self.overlap.resize(rc_len, 0);
        }
        for &(off, len) in &self.slices {
            self.overlap[..rc_len].fill(0);
            for &p in &self.flat_pixels[off..off + len] {
                let lbl = ref_t.ref_counter_labels[p as usize] as usize;
                self.overlap[lbl] += 1;
            }
            let mut best = 0usize;
            self.overlap[0] = 0;
            for (id, &ov) in self.overlap[..rc_len].iter().enumerate().skip(1) {
                if ov > self.overlap[best] {
                    best = id;
                }
            }
            self.ref_covered[best] = true;
        }
    }

    fn mark_gen_covered(&mut self, ref_t: &PreparedRefThresh) {
        let gc_len = self.slices.len() + 1;
        self.gen_covered.clear();
        self.gen_covered.resize(gc_len, false);
        if self.overlap.len() < gc_len {
            self.overlap.resize(gc_len, 0);
        }
        for cell in &ref_t.ref_counters {
            self.overlap[..gc_len].fill(0);
            for &p in cell {
                let lbl = self.gen_labels[p as usize] as usize;
                self.overlap[lbl] += 1;
            }
            let mut best = 0usize;
            self.overlap[0] = 0;
            for (id, &ov) in self.overlap[..gc_len].iter().enumerate().skip(1) {
                if ov > self.overlap[best] {
                    best = id;
                }
            }
            self.gen_covered[best] = true;
        }
    }
}

thread_local! {
    static TOPO_EVAL_SCRATCH: std::cell::RefCell<TopoEvalScratch> =
        std::cell::RefCell::new(TopoEvalScratch::new());
}

impl PreparedRefTopology {
    pub fn from_mask(ref_128: &[u8]) -> Self {
        assert_eq!(ref_128.len(), 128 * 128);
        Self {
            thresholds: [
                PreparedRefThresh::from_mask(ref_128, TOPO_THRESHOLDS[0]),
                PreparedRefThresh::from_mask(ref_128, TOPO_THRESHOLDS[1]),
                PreparedRefThresh::from_mask(ref_128, TOPO_THRESHOLDS[2]),
            ],
        }
    }

    /// Exact `(missing_marks, opened_counters, new_counters)` matching [`compute_topology_summary`].
    pub fn count_errors(&self, gen_128: &[u8]) -> (usize, usize, usize) {
        TOPO_EVAL_SCRATCH.with(|cell| {
            let mut scratch = cell.borrow_mut();
            let t0 = &self.thresholds[0];
            let thresh0 = TOPO_THRESHOLDS[0];

            let mut rem_marks: Vec<usize> = t0
                .ref_marks
                .iter()
                .enumerate()
                .filter(|(_, part)| !part.iter().any(|&p| gen_128[p as usize] >= thresh0))
                .map(|(id, _)| id)
                .collect();

            scratch.extract_gen_counters(gen_128, thresh0);
            scratch.mark_ref_covered(t0);
            let mut rem_opened: Vec<usize> = t0
                .ref_counters
                .iter()
                .enumerate()
                .filter(|(id, c)| c.len() >= 32 && !scratch.ref_covered[id + 1])
                .map(|(id, _)| id)
                .collect();

            scratch.mark_gen_covered(t0);
            let mut rem_closed: Vec<Vec<u16>> = Vec::new();
            for (id, &(off, len)) in scratch.slices.iter().enumerate() {
                if len >= 32 && !scratch.gen_covered[id + 1] {
                    rem_closed.push(scratch.flat_pixels[off..off + len].to_vec());
                }
            }

            for idx in 1..3 {
                if rem_marks.is_empty() && rem_opened.is_empty() && rem_closed.is_empty() {
                    break;
                }
                let rt = &self.thresholds[idx];
                let thresh = TOPO_THRESHOLDS[idx];

                if !rem_marks.is_empty() {
                    let prev_marks = &self.thresholds[0].ref_marks;
                    let other_marks: Vec<&[u16]> = rt
                        .ref_marks
                        .iter()
                        .filter(|part| !part.iter().any(|&p| gen_128[p as usize] >= thresh))
                        .map(Vec::as_slice)
                        .collect();
                    rem_marks.retain(|&id| {
                        let r = &prev_marks[id];
                        other_marks
                            .iter()
                            .any(|o| o.contains(&r[0]) || r.contains(&o[0]))
                    });
                }

                if !rem_opened.is_empty() || !rem_closed.is_empty() {
                    scratch.extract_gen_counters(gen_128, thresh);
                    if !rem_opened.is_empty() {
                        scratch.mark_ref_covered(rt);
                        let prev_counters = &self.thresholds[0].ref_counters;
                        let other_opened: Vec<&[u16]> = rt
                            .ref_counters
                            .iter()
                            .enumerate()
                            .filter(|(id, c)| c.len() >= 32 && !scratch.ref_covered[id + 1])
                            .map(|(_, c)| c.as_slice())
                            .collect();
                        rem_opened.retain(|&id| {
                            let r = &prev_counters[id];
                            other_opened
                                .iter()
                                .any(|o| o.contains(&r[0]) || r.contains(&o[0]))
                        });
                    }
                    if !rem_closed.is_empty() {
                        scratch.mark_gen_covered(rt);
                        let mut unmatched_slices = Vec::new();
                        for (id, &(off, len)) in scratch.slices.iter().enumerate() {
                            if len >= 32 && !scratch.gen_covered[id + 1] {
                                unmatched_slices.push((id + 1, off, len));
                            }
                        }
                        rem_closed.retain(|r| {
                            let r0 = r[0];
                            let lbl_r0 = scratch.gen_labels[r0 as usize] as usize;
                            unmatched_slices.iter().any(|&(id_lbl, off, len)| {
                                lbl_r0 == id_lbl
                                    || r.contains(&scratch.flat_pixels[off..off + len][0])
                            })
                        });
                    }
                }
            }

            (rem_marks.len(), rem_opened.len(), rem_closed.len())
        })
    }
}

fn has_ink_perp(mask: &[u8], px: isize, py: isize, horiz_bridge: bool, thresh: u8) -> bool {
    if horiz_bridge {
        for dy in -1..=1 {
            let y = (py + dy).clamp(0, 127) as usize;
            if mask[y * 128 + (px as usize)] >= thresh {
                return true;
            }
        }
    } else {
        for dx in -1..=1 {
            let x = (px + dx).clamp(0, 127) as usize;
            if mask[(py as usize) * 128 + x] >= thresh {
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
    let horiz_bridge = (bx - ax).abs() >= (by - ay).abs();
    let steps = (gap * 2.0).ceil().clamp(3.0, 16.0) as usize;
    let mut saw_gen_hole = false;
    for step in 0..=steps {
        let t = step as f64 / steps as f64;
        let kx = ax + (bx - ax) * t;
        let ky = ay + (by - ay) * t;
        let px = ((kx * 128.0 / 200.0).round() as isize).clamp(0, 127);
        let py = ((ky * 128.0 / 200.0).round() as isize).clamp(0, 127);
        if !has_ink_perp(ref_128, px, py, horiz_bridge, 102) {
            return false;
        }
        if gen_128[(py as usize) * 128 + (px as usize)] < 102 {
            saw_gen_hole = true;
        }
    }
    saw_gen_hole
}

/// Detect orthogonal straight-stroke T-junction gaps confirmed by missing rendered ink in `gen_128`
/// where `ref_128` continuously bridges the junction.
///
/// Returns `(declared_gaps, proximity_gaps, max_gap)`.
pub fn detect_t_junction_gaps(
    strokes: &[ExpandedStroke],
    gen_128: &[u8],
    ref_128: &[u8],
) -> (usize, usize, f64) {
    let (d, p, m, _) = junction_sites(strokes, gen_128, ref_128);
    (d, p, m)
}

/// A confirmed bridge in the input reference that the rendering missed.
/// Keep both ends so a new defect cannot hide behind a resolved one.
#[derive(Clone, Debug, Serialize)]
pub struct JunctionSite {
    pub start: [f64; 2],
    pub end: [f64; 2],
    pub declared: bool,
}
pub fn junction_sites(
    strokes: &[ExpandedStroke],
    gen_128: &[u8],
    ref_128: &[u8],
) -> (usize, usize, f64, Vec<JunctionSite>) {
    let mut sites = Vec::new();
    struct Horiz {
        y: f64,
        x0: f64,
        x1: f64,
        p1: moji_kage_format::Point2,
        p2: moji_kage_format::Point2,
        head_raw: i32,
        tail_raw: i32,
    }
    struct Vert {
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
    for s in strokes {
        if let ExpandedStroke::Straight {
            head, tail, p1, p2, ..
        } = *s
        {
            if (p2.y - p1.y).abs() <= 2.5 && (p2.x - p1.x).abs() >= 10.0 {
                horiz.push(Horiz {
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
    let mut max_gap = 0.0f64;

    for h in &horiz {
        for (pt, other, declared) in [
            (h.p1, h.p2, is_declared_head(h.head_raw)),
            (h.p2, h.p1, is_declared_horiz_tail(h.tail_raw)),
        ] {
            let already_connected = vert
                .iter()
                .any(|v| pt.y >= v.y0 - 2.0 && pt.y <= v.y1 + 2.0 && (v.x - pt.x).abs() <= 0.5);
            if already_connected {
                continue;
            }
            let mut best: Option<(f64, f64)> = None;
            for v in &vert {
                if pt.y < v.y0 - 1.5 || pt.y > v.y1 + 1.5 {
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
                sites.push(JunctionSite {
                    start: [pt.x, pt.y],
                    end: [vx, pt.y],
                    declared,
                });
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
                max_gap = max_gap.max(gap);
            }
        }
    }

    for v in &vert {
        for (pt, other, declared) in [
            (v.p1, v.p2, is_declared_head(v.head_raw)),
            (v.p2, v.p1, is_declared_vert_tail(v.tail_raw)),
        ] {
            let already_connected = horiz
                .iter()
                .any(|h| pt.x >= h.x0 - 2.0 && pt.x <= h.x1 + 2.0 && (h.y - pt.y).abs() <= 0.5);
            if already_connected {
                continue;
            }
            let mut best: Option<(f64, f64)> = None;
            for h in &horiz {
                if pt.x < h.x0 - 1.5 || pt.x > h.x1 + 1.5 {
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
                sites.push(JunctionSite {
                    start: [pt.x, pt.y],
                    end: [pt.x, hy],
                    declared,
                });
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
                max_gap = max_gap.max(gap);
            }
        }
    }

    (declared_gaps, proximity_gaps, max_gap, sites)
}

fn count_asset_hazards(strokes: &[ExpandedStroke]) -> (usize, usize) {
    let mut curve_start_22 = 0usize;
    let mut tiny_strokes = 0usize;
    for s in strokes {
        if matches!(
            s,
            ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
        ) && s.head().raw == 22
        {
            curve_start_22 += 1;
        }
        let pts = s.all_points();
        let len: f64 = pts
            .windows(2)
            .map(|w| (w[0].x - w[1].x).hypot(w[0].y - w[1].y))
            .sum();
        if len < 9.0 {
            tiny_strokes += 1;
        }
    }
    (curve_start_22, tiny_strokes)
}

fn is_ipamj_kanji_block(block: &str) -> bool {
    matches!(block, "CJK_URO" | "CJK_ExtA" | "CJK_Compat" | "CJK_SIP_TIP")
}

fn is_kanji_row(r: &QualityRow) -> bool {
    is_ipamj_kanji_block(&r.unicode_block)
        || (r.source == SourceSet::Acgjm && r.unicode_block == "PUA")
}

fn mean(vals: &[f64]) -> f64 {
    if vals.is_empty() {
        0.0
    } else {
        vals.iter().sum::<f64>() / vals.len() as f64
    }
}

fn stddev(vals: &[f64]) -> f64 {
    if vals.len() <= 1 {
        return 0.0;
    }
    let m = mean(vals);
    let var = vals.iter().map(|v| (v - m).powi(2)).sum::<f64>() / vals.len() as f64;
    var.sqrt()
}

fn percentile_sorted(sorted: &[f64], num: usize, den: usize) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let idx = ((sorted.len() - 1) * num) / den;
    sorted[idx]
}

fn summarize_cohort(name: &str, rows: &[&QualityRow]) -> CohortQualityStats {
    let count = rows.len();
    let clean: Vec<&&QualityRow> = rows.iter().filter(|r| r.is_clean()).collect();
    let clean_count = clean.len();

    let iou128: Vec<f64> = clean.iter().map(|r| r.iou_128).collect();
    let iou48: Vec<f64> = clean.iter().map(|r| r.iou_48).collect();
    let iou24: Vec<f64> = clean.iter().map(|r| r.iou_24).collect();
    let iou16: Vec<f64> = clean.iter().map(|r| r.iou_16).collect();
    let mut m_inks: Vec<f64> = clean.iter().map(|r| r.mincho_ink).collect();
    let m_ink_diffs: Vec<f64> = clean.iter().map(|r| r.ink_diff).collect();
    let m_ws: Vec<f64> = clean.iter().map(|r| r.mincho_bbox_w).collect();
    let m_hs: Vec<f64> = clean.iter().map(|r| r.mincho_bbox_h).collect();
    m_inks.sort_by(f64::total_cmp);

    let mut topo_error_glyphs = 0usize;
    let mut missing_marks_total = 0usize;
    let mut opened_counters_total = 0usize;
    let mut new_counters_total = 0usize;
    let mut cc_diff_nonzero_glyphs = 0usize;
    let mut t_junction_gap_glyphs = 0usize;
    let mut t_junction_gap_total = 0usize;
    let mut declared_t_gap_glyphs = 0usize;
    let mut declared_t_gap_total = 0usize;
    let mut proximity_t_gap_glyphs = 0usize;
    let mut proximity_t_gap_total = 0usize;
    let mut m_c128 = 0usize;
    let mut m_c24 = 0usize;

    for r in &clean {
        if r.topo.errors() > 0 {
            topo_error_glyphs += 1;
        }
        missing_marks_total += r.topo.missing_marks;
        opened_counters_total += r.topo.opened_counters;
        new_counters_total += r.topo.new_counters;
        if r.topo.cc_diff != 0 {
            cc_diff_nonzero_glyphs += 1;
        }
        if r.t_junction_gap_count > 0 {
            t_junction_gap_glyphs += 1;
            t_junction_gap_total += r.t_junction_gap_count;
        }
        if r.declared_t_gap_count > 0 {
            declared_t_gap_glyphs += 1;
            declared_t_gap_total += r.declared_t_gap_count;
        }
        if r.proximity_t_gap_count > 0 {
            proximity_t_gap_glyphs += 1;
            proximity_t_gap_total += r.proximity_t_gap_count;
        }
        if r.cg_m_128 > 0 {
            m_c128 += 1;
            if r.cg_m_24 > 0 {
                m_c24 += 1;
            }
        }
    }

    let g_clean: Vec<&&QualityRow> = rows.iter().filter(|r| r.is_gothic_clean()).collect();
    let gothic_clean_count = g_clean.len();
    let mut g_inks: Vec<f64> = g_clean.iter().map(|r| r.gothic_ink).collect();
    let g_ws: Vec<f64> = g_clean.iter().map(|r| r.gothic_bbox_w).collect();
    let g_hs: Vec<f64> = g_clean.iter().map(|r| r.gothic_bbox_h).collect();
    g_inks.sort_by(f64::total_cmp);
    let gothic_over_dark_count = g_clean.iter().filter(|r| r.gothic_ink > 0.55).count();
    let mut g_c128 = 0usize;
    let mut g_c24 = 0usize;
    let mut g_t_gap_glyphs = 0usize;
    let mut g_t_gap_total = 0usize;
    let mut g_declared_t_gap_total = 0usize;
    let mut g_proximity_t_gap_total = 0usize;
    for r in &g_clean {
        if r.cg_g_128 > 0 {
            g_c128 += 1;
            if r.cg_g_24 > 0 {
                g_c24 += 1;
            }
        }
        if r.gothic_t_junction_gap_count > 0 {
            g_t_gap_glyphs += 1;
            g_t_gap_total += r.gothic_t_junction_gap_count;
            g_declared_t_gap_total += r.gothic_declared_t_gap_count;
            g_proximity_t_gap_total += r.gothic_proximity_t_gap_count;
        }
    }

    CohortQualityStats {
        name: name.to_string(),
        count,
        clean_count,
        mean_iou_128: mean(&iou128),
        mean_iou_48: mean(&iou48),
        mean_iou_24: mean(&iou24),
        mean_iou_16: mean(&iou16),
        mincho_mean_ink: mean(&m_inks),
        mincho_ink_stddev: stddev(&m_inks),
        mincho_ink_p10: percentile_sorted(&m_inks, 1, 10),
        mincho_ink_p90: percentile_sorted(&m_inks, 9, 10),
        mincho_mean_ink_diff: mean(&m_ink_diffs),
        mincho_bbox_w_stddev: stddev(&m_ws),
        mincho_bbox_h_stddev: stddev(&m_hs),
        topo_error_glyphs,
        topo_error_rate: if clean_count > 0 {
            topo_error_glyphs as f64 / clean_count as f64
        } else {
            0.0
        },
        missing_marks_total,
        opened_counters_total,
        new_counters_total,
        cc_diff_nonzero_glyphs,
        t_junction_gap_glyphs,
        t_junction_gap_total,
        declared_t_gap_glyphs,
        declared_t_gap_total,
        proximity_t_gap_glyphs,
        proximity_t_gap_total,
        mincho_counters_128_nonzero: m_c128,
        mincho_counters_24_retained: m_c24,
        mincho_counter_24_retention: if m_c128 > 0 {
            m_c24 as f64 / m_c128 as f64
        } else {
            1.0
        },
        gothic_clean_count,
        gothic_mean_ink: mean(&g_inks),
        gothic_ink_stddev: stddev(&g_inks),
        gothic_ink_p10: percentile_sorted(&g_inks, 1, 10),
        gothic_ink_p90: percentile_sorted(&g_inks, 9, 10),
        gothic_over_dark_count,
        gothic_bbox_w_stddev: stddev(&g_ws),
        gothic_bbox_h_stddev: stddev(&g_hs),
        gothic_counters_128_nonzero: g_c128,
        gothic_counters_24_retained: g_c24,
        gothic_counter_24_retention: if g_c128 > 0 {
            g_c24 as f64 / g_c128 as f64
        } else {
            1.0
        },
        gothic_t_gap_glyphs: g_t_gap_glyphs,
        gothic_t_gap_total: g_t_gap_total,
        gothic_declared_t_gap_total: g_declared_t_gap_total,
        gothic_proximity_t_gap_total: g_proximity_t_gap_total,
    }
}

fn summarize_hazards(rows: &[&QualityRow]) -> AssetHazardsSummary {
    let mut s = AssetHazardsSummary {
        total: rows.len(),
        ..Default::default()
    };
    for r in rows {
        if r.curve_start_22_strokes > 0 {
            s.curve_start_22_glyphs += 1;
            s.curve_start_22_strokes += r.curve_start_22_strokes;
        }
        if r.tiny_strokes > 0 {
            s.tiny_stroke_glyphs += 1;
            s.tiny_stroke_count += r.tiny_strokes;
        }
        if r.has_oob {
            s.oob_glyphs += 1;
        }
        if r.missing_refs > 0 {
            s.missing_ref_glyphs += 1;
        }
        if r.truncated_depth {
            s.truncated_depth_glyphs += 1;
        }
        if r.stroke_count > 0 && !r.gothic_valid_path {
            s.invalid_gothic_path_glyphs += 1;
        }
    }
    s
}

enum QualityOutcome {
    RefEmpty,
    Evaluated(Box<QualityRow>),
}

struct IvsPairOutput {
    base_str: String,
    var_a: String,
    gid_a: u32,
    kage_a: String,
    var_b: String,
    gid_b: u32,
    kage_b: String,
    same_kage_name: bool,
    ref_pair_iou: f64,
    mincho_pair_iou: f64,
    gothic_pair_iou: f64,
    own_iou_a: f64,
    cross_iou_ab: f64,
    margin_a: f64,
    own_iou_b: f64,
    cross_iou_ba: f64,
    margin_b: f64,
    min_margin: f64,
    mincho_confused: bool,
    mincho_collapsed: bool,
    gothic_collapsed: bool,
}

/// Optional per-stroke renderer for evaluating the same drawing used by
/// build-font. Returning None retains the standard drawing (including the
/// document fill convention of frozen GJ entries). It receives no reference.
pub type MinchoLayers<'a> =
    dyn Fn(&str, &[ExpandedStroke], &MinchoParams) -> Option<Vec<BezPath>> + Sync + 'a;

#[derive(Default, Clone, Copy)]
pub struct AuditOptions<'a> {
    pub layers: Option<&'a MinchoLayers<'a>>,
    /// Read both Mincho mask sizes and all IVS pairs from the compiled files.
    pub compiled: Option<&'a crate::printed::Compiled>,
    /// Export one JSON record per evaluated glyph, with localized warnings.
    pub by_glyph: bool,
}

impl AuditOptions<'_> {
    fn variant(
        self,
        gid: GlyphId,
        name: &str,
        strokes: &[ExpandedStroke],
        opts: &RenderOptions,
    ) -> Result<BezPath, EvalError> {
        if let Some(set) = self.compiled {
            set.path(SourceSet::Ipamj, gid)
        } else {
            Ok(self.outline(name, strokes, opts))
        }
    }
    fn paint(
        self,
        name: &str,
        strokes: &[ExpandedStroke],
        opts: &RenderOptions,
    ) -> Option<Vec<BezPath>> {
        self.layers.and_then(|f| f(name, strokes, &opts.params))
    }
    fn outline(self, name: &str, strokes: &[ExpandedStroke], opts: &RenderOptions) -> BezPath {
        if let Some(parts) = self.paint(name, strokes, opts) {
            assemble(&parts)
        } else {
            render_strokes(strokes, opts).unwrap_or_default()
        }
    }
}

fn assemble(parts: &[BezPath]) -> BezPath {
    let mut out = BezPath::new();
    for p in parts {
        out.extend(p.iter())
    }
    out
}

fn evaluate_ivs_group<S: GlyphStore>(
    store: &S,
    ipamj: &RefFont,
    base: char,
    variants: &[(String, AuditTarget)],
    m_opts: &RenderOptions,
    g_opts: &GothicRenderOptions,
    drawing: AuditOptions<'_>,
) -> Result<Vec<IvsPairOutput>, EvalError> {
    struct VariantMasks {
        label: String,
        target: AuditTarget,
        ref_128: Vec<u8>,
        m_128: Vec<u8>,
        g_128: Vec<u8>,
        own_iou: f64,
    }

    let mut rendered = Vec::with_capacity(variants.len());
    for (label, target) in variants {
        let ref_path = ipamj.extract_kage_outline(target.gid)?;
        if ref_path.elements().is_empty() {
            continue;
        }
        let ref_128 = rasterize_kage_path(&ref_path, 128);
        let exp = expand_glyph(store, &target.kage_name, m_opts.max_depth);
        if exp.strokes.is_empty() {
            continue;
        }
        let m_path = drawing.variant(target.gid, &target.kage_name, &exp.strokes, m_opts)?;
        let m_128 = rasterize_kage_path(&m_path, 128);
        let g_path = render_gothic_strokes(&exp.strokes, g_opts).unwrap_or_default();
        let g_128 = rasterize_kage_path(&g_path, 128);
        let (own_iou, _) = compute_ious(&m_128, &ref_128);
        rendered.push(VariantMasks {
            label: label.clone(),
            target: target.clone(),
            ref_128,
            m_128,
            g_128,
            own_iou,
        });
    }

    let base_str = format!("U+{:04X}", base as u32);
    let mut pairs = Vec::new();
    for i in 0..rendered.len() {
        for j in (i + 1)..rendered.len() {
            let a = &rendered[i];
            let b = &rendered[j];
            let (ref_pair_iou, _) = compute_ious(&a.ref_128, &b.ref_128);
            let (mincho_pair_iou, _) = compute_ious(&a.m_128, &b.m_128);
            let (gothic_pair_iou, _) = compute_ious(&a.g_128, &b.g_128);
            let (cross_iou_ab, _) = compute_ious(&a.m_128, &b.ref_128);
            let (cross_iou_ba, _) = compute_ious(&b.m_128, &a.ref_128);
            let margin_a = a.own_iou - cross_iou_ab;
            let margin_b = b.own_iou - cross_iou_ba;
            let min_margin = margin_a.min(margin_b);
            let same_kage_name = a.target.kage_name == b.target.kage_name;
            let mincho_confused = min_margin <= 0.0;
            let mincho_collapsed = ref_pair_iou < 0.92 && mincho_pair_iou >= 0.96;
            let gothic_collapsed = ref_pair_iou < 0.92 && gothic_pair_iou >= 0.96;
            pairs.push(IvsPairOutput {
                base_str: base_str.clone(),
                var_a: a.label.clone(),
                gid_a: a.target.gid.to_u32(),
                kage_a: a.target.kage_name.clone(),
                var_b: b.label.clone(),
                gid_b: b.target.gid.to_u32(),
                kage_b: b.target.kage_name.clone(),
                same_kage_name,
                ref_pair_iou,
                mincho_pair_iou,
                gothic_pair_iou,
                own_iou_a: a.own_iou,
                cross_iou_ab,
                margin_a,
                own_iou_b: b.own_iou,
                cross_iou_ba,
                margin_b,
                min_margin,
                mincho_confused,
                mincho_collapsed,
                gothic_collapsed,
            });
        }
    }
    Ok(pairs)
}

#[allow(clippy::too_many_arguments)]
type TargetMasks = (Vec<u8>, Vec<u8>, Vec<u8>, Vec<u8>, bool);
fn render_target_masks<S: GlyphStore>(
    effective_store: &S,
    t: &AuditTarget,
    exp_strokes: &[ExpandedStroke],
    m_opts: &RenderOptions,
    g_opts: &GothicRenderOptions,
    drawing: AuditOptions<'_>,
) -> Result<TargetMasks, EvalError> {
    let is_ai = t.match_kind.starts_with("ai_jgj_");
    let (m_128, m_24) = if let Some(set) = drawing.compiled {
        let path = set.path(t.source, t.gid)?;
        (
            rasterize_kage_path(&path, 128),
            rasterize_kage_path(&path, 24),
        )
    } else {
        let trial = drawing.paint(&t.kage_name, exp_strokes, m_opts);
        let m_path = match &trial {
            Some(layers) => assemble(layers),
            None => render_strokes(exp_strokes, m_opts).unwrap_or_default(),
        };
        if let Some(layers) = trial.as_ref().filter(|_| is_ai) {
            let fill = |size| moji_kage_engine::raster::rasterize_layers(layers.iter(), size);
            (fill(128), fill(24))
        } else if is_ai {
            let c128 = catalog_mask(effective_store, &t.kage_name, m_opts.params, 128)
                .unwrap_or_else(|| rasterize_kage_path(&m_path, 128));
            let c24 = catalog_mask(effective_store, &t.kage_name, m_opts.params, 24)
                .unwrap_or_else(|| rasterize_kage_path(&m_path, 24));
            (c128, c24)
        } else {
            (
                rasterize_kage_path(&m_path, 128),
                rasterize_kage_path(&m_path, 24),
            )
        }
    };

    let (g_valid, g_128, g_24) = if is_ai {
        if let (Some(c128), Some(c24)) = (
            catalog_gothic_mask(effective_store, &t.kage_name, g_opts.params, 128),
            catalog_gothic_mask(effective_store, &t.kage_name, g_opts.params, 24),
        ) {
            let valid = c128.iter().any(|&v| v >= 20);
            (valid, c128, c24)
        } else {
            let g_path = render_gothic_strokes(exp_strokes, g_opts).unwrap_or_default();
            (
                path_has_finite_nonempty_bounds(&g_path),
                rasterize_kage_path(&g_path, 128),
                rasterize_kage_path(&g_path, 24),
            )
        }
    } else {
        let g_path = render_gothic_strokes(exp_strokes, g_opts).unwrap_or_default();
        (
            path_has_finite_nonempty_bounds(&g_path),
            rasterize_kage_path(&g_path, 128),
            rasterize_kage_path(&g_path, 24),
        )
    };

    Ok((m_128, m_24, g_128, g_24, g_valid))
}

/// Run the unified 70k multi-axis Mincho + Gothic quality audit.
#[allow(clippy::too_many_arguments)]
pub fn run_quality_audit<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    mincho_params: &MinchoParams,
    gothic_params: &GothicParams,
    out_dir: &Path,
    ai_match_kinds: Option<&HashMap<String, String>>,
    frozen: Option<&S>,
) -> Result<QualityAuditReport, EvalError> {
    run_quality_audit_with_options(
        store,
        ipamj,
        acgjm,
        mincho_params,
        gothic_params,
        out_dir,
        ai_match_kinds,
        frozen,
        AuditOptions::default(),
    )
}

/// Use one rendering policy for the complete audit, IVS pairs and sheets.
#[allow(clippy::too_many_arguments)]
pub fn run_quality_audit_with_options<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    mincho_params: &MinchoParams,
    gothic_params: &GothicParams,
    out_dir: &Path,
    ai_match_kinds: Option<&HashMap<String, String>>,
    frozen: Option<&S>,
    drawing: AuditOptions<'_>,
) -> Result<QualityAuditReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    let (ipamj_targets, _) = collect_font_targets(store, ipamj, SourceSet::Ipamj, None);
    let mut all_targets = ipamj_targets.clone();
    if let Some(gj) = acgjm {
        let (gj_targets, _) = collect_font_targets(store, gj, SourceSet::Acgjm, ai_match_kinds);
        all_targets.extend(gj_targets);
    }
    let total_queued = all_targets.len();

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

    let outcomes: Vec<Result<QualityOutcome, EvalError>> = all_targets
        .par_iter()
        .map(|t| {
            let ref_font = match t.source {
                SourceSet::Ipamj => ipamj,
                SourceSet::Acgjm => acgjm.expect("acgjm target requires acgjm RefFont"),
            };
            let ref_path = ref_font.extract_kage_outline(t.gid)?;
            if ref_path.elements().is_empty() {
                return Ok(QualityOutcome::RefEmpty);
            }
            let effective_store = if t.match_kind.starts_with("ai_jgj_") {
                frozen.unwrap_or(store)
            } else {
                store
            };
            let exp = expand_glyph(effective_store, &t.kage_name, m_opts.max_depth);
            let ref_128 = rasterize_kage_path(&ref_path, 128);
            let ref_24 = rasterize_kage_path(&ref_path, 24);
            let (ink_ref, _, _, _, _, _) = mask_geometry_kage(&ref_128, 128);
            let (cr_128, _) = count_enclosed_counters(&ref_128, 128);
            let cr_24 = if drawing.by_glyph {
                count_enclosed_counters(&ref_24, 24).0
            } else {
                0
            };

            if exp.strokes.is_empty() {
                return Ok(QualityOutcome::Evaluated(Box::new(QualityRow {
                    source: t.source,
                    gid: t.gid.to_u32(),
                    kage_name: t.kage_name.clone(),
                    match_kind: t.match_kind.clone(),
                    cp_str: t.cp_str.clone(),
                    unicode_block: t.unicode_block.clone(),
                    ref_advance_width: t.ref_advance_width,
                    stroke_count: 0,
                    missing_refs: exp.missing_refs.len(),
                    truncated_depth: exp.truncated_depth,
                    has_oob: false,
                    curve_start_22_strokes: 0,
                    tiny_strokes: 0,
                    iou_128: 0.0,
                    iou_48: 0.0,
                    iou_24: 0.0,
                    iou_16: 0.0,
                    mincho_ink: 0.0,
                    ink_diff: -ink_ref,
                    mincho_bbox_w: 0.0,
                    mincho_bbox_h: 0.0,
                    cr_128,
                    cr_24,
                    gap_sites: vec![],
                    cg_m_128: 0,
                    cg_m_24: 0,
                    topo: TopoSummary::default(),
                    regions: Vec::new(),
                    t_junction_gap_count: 0,
                    declared_t_gap_count: 0,
                    proximity_t_gap_count: 0,
                    max_t_junction_gap_kage: 0.0,
                    gothic_valid_path: false,
                    gothic_ink: 0.0,
                    gothic_bbox_w: 0.0,
                    gothic_bbox_h: 0.0,
                    cg_g_128: 0,
                    cg_g_24: 0,
                    gothic_t_junction_gap_count: 0,
                    gothic_declared_t_gap_count: 0,
                    gothic_proximity_t_gap_count: 0,
                    gothic_max_t_junction_gap_kage: 0.0,
                })));
            }

            let oob = has_oob(&exp.strokes);
            let (curve_start_22_strokes, tiny_strokes) = count_asset_hazards(&exp.strokes);
            let (m_128, m_24, g_128, g_24, g_valid) =
                render_target_masks(effective_store, t, &exp.strokes, &m_opts, &g_opts, drawing)?;

            let ref_48 = resample_mask(&ref_128, 48);
            let ref_16 = resample_mask(&ref_128, 16);
            let m_48 = resample_mask(&m_128, 48);
            let m_16 = resample_mask(&m_128, 16);

            let (iou_128, _) = compute_ious(&m_128, &ref_128);
            let (iou_48, _) = compute_ious(&m_48, &ref_48);
            let (iou_24, _) = compute_ious(&m_24, &ref_24);
            let (iou_16, _) = compute_ious(&m_16, &ref_16);

            let (mincho_ink, _, _, mincho_bbox_w, mincho_bbox_h, _) =
                mask_geometry_kage(&m_128, 128);
            let ink_diff = mincho_ink - ink_ref;
            let (cg_m_128, _) = count_enclosed_counters(&m_128, 128);
            let (cg_m_24, _) = count_enclosed_counters(&m_24, 24);
            let (topo, regions) = if drawing.by_glyph {
                topology_with_regions(&ref_128, &m_128)
            } else {
                (compute_topology_summary(&ref_128, &m_128), vec![])
            };
            let (declared_t_gap_count, proximity_t_gap_count, max_t_junction_gap_kage, gap_sites) =
                junction_sites(&exp.strokes, &m_128, &ref_128);
            let t_junction_gap_count = declared_t_gap_count + proximity_t_gap_count;

            let gothic_ink = mask_ink_fraction(&g_128);
            let (_, _, _, gothic_bbox_w, gothic_bbox_h, _) = mask_geometry_kage(&g_128, 128);
            let (cg_g_128, _) = count_enclosed_counters(&g_128, 128);
            let (cg_g_24, _) = count_enclosed_counters(&g_24, 24);
            let (
                gothic_declared_t_gap_count,
                gothic_proximity_t_gap_count,
                gothic_max_t_junction_gap_kage,
            ) = if !oob && g_valid {
                detect_t_junction_gaps(&exp.strokes, &g_128, &ref_128)
            } else {
                (0, 0, 0.0)
            };
            let gothic_t_junction_gap_count =
                gothic_declared_t_gap_count + gothic_proximity_t_gap_count;

            Ok(QualityOutcome::Evaluated(Box::new(QualityRow {
                source: t.source,
                gid: t.gid.to_u32(),
                kage_name: t.kage_name.clone(),
                match_kind: t.match_kind.clone(),
                cp_str: t.cp_str.clone(),
                unicode_block: t.unicode_block.clone(),
                ref_advance_width: t.ref_advance_width,
                stroke_count: exp.strokes.len(),
                missing_refs: exp.missing_refs.len(),
                truncated_depth: exp.truncated_depth,
                has_oob: oob,
                curve_start_22_strokes,
                tiny_strokes,
                iou_128,
                iou_48,
                iou_24,
                iou_16,
                mincho_ink,
                ink_diff,
                mincho_bbox_w,
                mincho_bbox_h,
                cr_128,
                cr_24,
                gap_sites,
                cg_m_128,
                cg_m_24,
                topo,
                regions,
                t_junction_gap_count,
                declared_t_gap_count,
                proximity_t_gap_count,
                max_t_junction_gap_kage,
                gothic_valid_path: g_valid,
                gothic_ink,
                gothic_bbox_w,
                gothic_bbox_h,
                cg_g_128,
                cg_g_24,
                gothic_t_junction_gap_count,
                gothic_declared_t_gap_count,
                gothic_proximity_t_gap_count,
                gothic_max_t_junction_gap_kage,
            })))
        })
        .collect();

    let mut rows = Vec::with_capacity(total_queued);
    let mut ref_empty_count = 0usize;
    for res in outcomes {
        match res? {
            QualityOutcome::RefEmpty => ref_empty_count += 1,
            QualityOutcome::Evaluated(r) => rows.push(*r),
        }
    }

    if drawing.by_glyph {
        let mut out = BufWriter::new(File::create(out_dir.join("quality_glyphs.jsonl"))?);
        for r in &rows {
            serde_json::to_writer(
                &mut out,
                &serde_json::json!({
                    "source":r.source,"gid":r.gid,"name":r.kage_name,"kind":r.match_kind,
                    "cp":r.cp_str,"block":r.unicode_block,"strokes":r.stroke_count,"valid":r.is_clean(),
                    "iou":[r.iou_128,r.iou_48,r.iou_24,r.iou_16],"ink":r.mincho_ink,"ink_delta":r.ink_diff,
                    "counters":[r.cr_128,r.cg_m_128,r.cg_m_24],"ref24":r.cr_24,"gap_sites":r.gap_sites,
                    "topo":r.topo,"regions":r.regions,
                    "junctions":[r.declared_t_gap_count,r.proximity_t_gap_count],
                    "gothic_junctions":[r.gothic_declared_t_gap_count,r.gothic_proximity_t_gap_count],
                }),
            )?;
            writeln!(out)?;
        }
        out.flush()?;
    }

    // Cohort breakdowns
    let all_refs: Vec<&QualityRow> = rows.iter().collect();
    let k_1_6: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| is_kanji_row(r) && (1..=6).contains(&r.stroke_count))
        .collect();
    let k_7_12: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| is_kanji_row(r) && (7..=12).contains(&r.stroke_count))
        .collect();
    let k_13_18: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| is_kanji_row(r) && (13..=18).contains(&r.stroke_count))
        .collect();
    let k_19_24: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| is_kanji_row(r) && (19..=24).contains(&r.stroke_count))
        .collect();
    let k_25_plus: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| is_kanji_row(r) && r.stroke_count >= 25)
        .collect();
    let kana_rows: Vec<&QualityRow> = rows.iter().filter(|r| r.unicode_block == "Kana").collect();
    let ascii_hw_rows: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| {
            r.source == SourceSet::Ipamj
                && !is_ipamj_kanji_block(&r.unicode_block)
                && r.ref_advance_width < 1500
        })
        .collect();
    let nonkanji_fw_rows: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| {
            r.source == SourceSet::Ipamj
                && !is_ipamj_kanji_block(&r.unicode_block)
                && r.ref_advance_width >= 1500
        })
        .collect();
    let gj_clean_rows: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| r.source == SourceSet::Acgjm && r.match_kind == "post_jgj")
        .collect();
    let gj_ai_rows: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| r.source == SourceSet::Acgjm && r.match_kind.starts_with("ai_jgj_"))
        .collect();

    // T-junction gaps TSV + PNG
    let mut t_gaps: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| {
            r.is_clean()
                && (r.t_junction_gap_count > 0
                    || (r.is_gothic_clean() && r.gothic_t_junction_gap_count > 0))
        })
        .collect();
    t_gaps.sort_by(|a, b| {
        b.declared_t_gap_count
            .cmp(&a.declared_t_gap_count)
            .then_with(|| b.t_junction_gap_count.cmp(&a.t_junction_gap_count))
            .then_with(|| {
                b.gothic_t_junction_gap_count
                    .cmp(&a.gothic_t_junction_gap_count)
            })
            .then_with(|| {
                b.max_t_junction_gap_kage
                    .total_cmp(&a.max_t_junction_gap_kage)
            })
            .then_with(|| a.iou_128.total_cmp(&b.iou_128))
            .then_with(|| a.kage_name.cmp(&b.kage_name))
    });
    let mut t_tsv = BufWriter::new(File::create(out_dir.join("t_junction_gaps.tsv"))?);
    writeln!(
        t_tsv,
        "source\tkage_name\tmatch_kind\tcp\tblock\tstrokes\tgap_count\tdeclared_gaps\tproximity_gaps\tmax_gap_kage\tgothic_gap_count\tgothic_declared_gaps\tgothic_proximity_gaps\tgothic_max_gap_kage\tiou_128\tiou_24\tmissing_marks\topened_counters\tnew_counters"
    )?;
    for r in &t_gaps {
        let src = match r.source {
            SourceSet::Ipamj => "IPAmj",
            SourceSet::Acgjm => "acgjm",
        };
        writeln!(
            t_tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.2}\t{}\t{}\t{}\t{:.2}\t{:.4}\t{:.4}\t{}\t{}\t{}",
            src,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.stroke_count,
            r.t_junction_gap_count,
            r.declared_t_gap_count,
            r.proximity_t_gap_count,
            r.max_t_junction_gap_kage,
            r.gothic_t_junction_gap_count,
            r.gothic_declared_t_gap_count,
            r.gothic_proximity_t_gap_count,
            r.gothic_max_t_junction_gap_kage,
            r.iou_128,
            r.iou_24,
            r.topo.missing_marks,
            r.topo.opened_counters,
            r.topo.new_counters
        )?;
    }
    t_tsv.flush()?;

    if !t_gaps.is_empty() {
        let mut bufs = Vec::new();
        for r in t_gaps.iter().take(24) {
            let effective_store = if r.match_kind.starts_with("ai_jgj_") {
                frozen.unwrap_or(store)
            } else {
                store
            };
            let exp = expand_glyph(effective_store, &r.kage_name, m_opts.max_depth);
            let target = AuditTarget {
                source: r.source,
                gid: GlyphId::new(r.gid),
                ref_name: r.kage_name.clone(),
                kage_name: r.kage_name.clone(),
                match_kind: r.match_kind.clone(),
                cp_str: r.cp_str.clone(),
                unicode_block: r.unicode_block.clone(),
                is_ivs: false,
                ref_advance_width: r.ref_advance_width,
            };
            let (m128, m24, _, _, _) = render_target_masks(
                effective_store,
                &target,
                &exp.strokes,
                &m_opts,
                &g_opts,
                drawing,
            )?;
            let ref_font = match r.source {
                SourceSet::Ipamj => ipamj,
                SourceSet::Acgjm => acgjm.expect("acgjm target requires RefFont"),
            };
            let ref_path = ref_font.extract_kage_outline(GlyphId::new(r.gid))?;
            let r128 = rasterize_kage_path(&ref_path, 128);
            let r24 = rasterize_kage_path(&ref_path, 24);
            let label = format!(
                "{} ({})\ngaps={}(d={},p={}) g={}\nIoU={:.3} open={} max={:.1}",
                r.kage_name,
                r.cp_str,
                r.t_junction_gap_count,
                r.declared_t_gap_count,
                r.proximity_t_gap_count,
                r.gothic_t_junction_gap_count,
                r.iou_128,
                r.topo.opened_counters,
                r.max_t_junction_gap_kage,
            );
            bufs.push((label, m128, r128, m24, r24));
        }
        let sheet_rows: Vec<ContactSheetRow<'_>> = bufs
            .iter()
            .map(|(label, m128, r128, m24, r24)| ContactSheetRow {
                label: label.as_str(),
                gen_128: m128.as_slice(),
                ref_128: r128.as_slice(),
                gen_24: m24.as_slice(),
                ref_24: r24.as_slice(),
            })
            .collect();
        let (w, h, rgba) =
            render_contact_sheet(&sheet_rows, "Confirmed T-Junction Gaps (MINCHO | REF)");
        write_png_rgba(&out_dir.join("contact_t_junction_gaps.png"), w, h, &rgba)?;
    }

    // Asset hazards TSV + grouped summary
    let ipamj_rows: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| r.source == SourceSet::Ipamj)
        .collect();
    let asset_hazards = AssetHazardGroups {
        ipamj: summarize_hazards(&ipamj_rows),
        acgjm_clean: summarize_hazards(&gj_clean_rows),
        acgjm_ai: summarize_hazards(&gj_ai_rows),
    };
    let mut hazards: Vec<&QualityRow> = rows
        .iter()
        .filter(|r| {
            r.curve_start_22_strokes > 0
                || r.tiny_strokes > 0
                || r.has_oob
                || r.missing_refs > 0
                || r.truncated_depth
                || (r.stroke_count > 0 && !r.gothic_valid_path)
        })
        .collect();
    hazards.sort_by(|a, b| {
        b.curve_start_22_strokes
            .cmp(&a.curve_start_22_strokes)
            .then_with(|| b.tiny_strokes.cmp(&a.tiny_strokes))
            .then_with(|| b.has_oob.cmp(&a.has_oob))
            .then_with(|| a.kage_name.cmp(&b.kage_name))
    });
    let mut h_tsv = BufWriter::new(File::create(out_dir.join("asset_hazards.tsv"))?);
    writeln!(
        h_tsv,
        "source\tkage_name\tmatch_kind\tcp\tblock\tstrokes\tcurve_start_22\ttiny_strokes\thas_oob\tmissing_refs\ttruncated_depth\tgothic_valid_path"
    )?;
    for r in &hazards {
        let src = match r.source {
            SourceSet::Ipamj => "IPAmj",
            SourceSet::Acgjm => "acgjm",
        };
        writeln!(
            h_tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            src,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.stroke_count,
            r.curve_start_22_strokes,
            r.tiny_strokes,
            r.has_oob,
            r.missing_refs,
            r.truncated_depth,
            r.gothic_valid_path
        )?;
    }
    h_tsv.flush()?;

    // Cross-style AI GJ summary, TSV, and tri-style PNG
    let mut ai_sorted = gj_ai_rows.clone();
    ai_sorted.sort_by(|a, b| {
        let a_bad =
            !a.gothic_valid_path || a.gothic_ink > 0.55 || (a.cr_128 > 0 && a.cg_g_128 == 0);
        let b_bad =
            !b.gothic_valid_path || b.gothic_ink > 0.55 || (b.cr_128 > 0 && b.cg_g_128 == 0);
        let a_topo = a.topo.errors() > 0;
        let b_topo = b.topo.errors() > 0;
        let a_loss = a.cr_128.saturating_sub(a.cg_g_128);
        let b_loss = b.cr_128.saturating_sub(b.cg_g_128);
        b_bad
            .cmp(&a_bad)
            .then_with(|| b_loss.cmp(&a_loss))
            .then_with(|| b_topo.cmp(&a_topo))
            .then_with(|| b.topo.errors().cmp(&a.topo.errors()))
            .then_with(|| b.gothic_ink.total_cmp(&a.gothic_ink))
            .then_with(|| a.iou_128.total_cmp(&b.iou_128))
            .then_with(|| a.kage_name.cmp(&b.kage_name))
    });

    let mut ai_tsv = BufWriter::new(File::create(out_dir.join("ai_gj_cross_style.tsv"))?);
    writeln!(
        ai_tsv,
        "kage_name\tmatch_kind\tcp\tstrokes\tref_cg_128\tmincho_iou_128\tmincho_iou_24\tmincho_topo_errors\tmincho_ink\tmincho_cg_128\tgothic_ink_128\tgothic_cg_128\tgothic_cg_24\tgothic_valid_path\tgothic_over_dark\tgothic_counter_collapse\tgothic_counter_loss\tink_delta\ttiny_strokes\tcurve_start_22\tt_junction_gaps\tdeclared_t_gaps\tproximity_t_gaps\tgothic_t_gaps"
    )?;
    for r in &ai_sorted {
        let g_over = r.gothic_ink > 0.55;
        let g_collapse = r.cr_128 > 0 && r.cg_g_128 == 0;
        let g_loss = r.cr_128.saturating_sub(r.cg_g_128);
        writeln!(
            ai_tsv,
            "{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{}\t{:.4}\t{}\t{:.4}\t{}\t{}\t{}\t{}\t{}\t{}\t{:+.4}\t{}\t{}\t{}\t{}\t{}\t{}",
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.stroke_count,
            r.cr_128,
            r.iou_128,
            r.iou_24,
            r.topo.errors(),
            r.mincho_ink,
            r.cg_m_128,
            r.gothic_ink,
            r.cg_g_128,
            r.cg_g_24,
            r.gothic_valid_path,
            g_over,
            g_collapse,
            g_loss,
            r.gothic_ink - r.mincho_ink,
            r.tiny_strokes,
            r.curve_start_22_strokes,
            r.t_junction_gap_count,
            r.declared_t_gap_count,
            r.proximity_t_gap_count,
            r.gothic_t_junction_gap_count
        )?;
    }
    ai_tsv.flush()?;

    if !ai_sorted.is_empty()
        && let Some(gj) = acgjm
    {
        let mut bufs = Vec::new();
        let effective_store = frozen.unwrap_or(store);
        for r in ai_sorted.iter().take(24) {
            let exp = expand_glyph(effective_store, &r.kage_name, m_opts.max_depth);
            let target = AuditTarget {
                source: r.source,
                gid: GlyphId::new(r.gid),
                ref_name: r.kage_name.clone(),
                kage_name: r.kage_name.clone(),
                match_kind: r.match_kind.clone(),
                cp_str: r.cp_str.clone(),
                unicode_block: r.unicode_block.clone(),
                is_ivs: false,
                ref_advance_width: r.ref_advance_width,
            };
            let (m128, m24, g128, g24, _) = render_target_masks(
                effective_store,
                &target,
                &exp.strokes,
                &m_opts,
                &g_opts,
                drawing,
            )?;
            let ref_path = gj.extract_kage_outline(GlyphId::new(r.gid))?;
            let r128 = rasterize_kage_path(&ref_path, 128);
            let label = format!(
                "{} ({})\nMIoU={:.3} Mtopo={}\nGink={:.3} ctr R{} M{} G{}",
                r.kage_name,
                r.match_kind,
                r.iou_128,
                r.topo.errors(),
                r.gothic_ink,
                r.cr_128,
                r.cg_m_128,
                r.cg_g_128
            );
            bufs.push((label, r128, m128, g128, m24, g24));
        }
        let sheet_rows: Vec<TriStyleContactRow<'_>> = bufs
            .iter()
            .map(|(label, r128, m128, g128, m24, g24)| TriStyleContactRow {
                label: label.as_str(),
                col1_128: r128.as_slice(),
                col2_128: m128.as_slice(),
                col3_128: g128.as_slice(),
                col2_24: m24.as_slice(),
                col3_24: g24.as_slice(),
            })
            .collect();
        let (w, h, rgba) = render_tri_style_contact_sheet(
            &sheet_rows,
            "AI GJ Cross-Style Worst (REF | MINCHO | GOTHIC)",
            ["REF", "MINCHO", "GOTHIC"],
        );
        write_png_rgba(
            &out_dir.join("contact_ai_gj_cross_style_worst.png"),
            w,
            h,
            &rgba,
        )?;
    }

    let ai_clean: Vec<&&QualityRow> = gj_ai_rows.iter().filter(|r| r.is_clean()).collect();
    let ai_gj_cross_style = AiGjCrossStyleSummary {
        total_targets: gj_ai_rows.len(),
        clean_rendered: ai_clean.len(),
        mincho_mean_iou_128: mean(&ai_clean.iter().map(|r| r.iou_128).collect::<Vec<_>>()),
        mincho_mean_iou_24: mean(&ai_clean.iter().map(|r| r.iou_24).collect::<Vec<_>>()),
        mincho_topo_error_glyphs: ai_clean.iter().filter(|r| r.topo.errors() > 0).count(),
        mincho_missing_marks_total: ai_clean.iter().map(|r| r.topo.missing_marks).sum(),
        mincho_opened_counters_total: ai_clean.iter().map(|r| r.topo.opened_counters).sum(),
        mincho_new_counters_total: ai_clean.iter().map(|r| r.topo.new_counters).sum(),
        t_junction_gap_glyphs: ai_clean
            .iter()
            .filter(|r| r.t_junction_gap_count > 0)
            .count(),
        declared_t_gap_glyphs: ai_clean
            .iter()
            .filter(|r| r.declared_t_gap_count > 0)
            .count(),
        proximity_t_gap_glyphs: ai_clean
            .iter()
            .filter(|r| r.proximity_t_gap_count > 0)
            .count(),
        gothic_t_gap_glyphs: ai_clean
            .iter()
            .filter(|r| r.is_gothic_clean() && r.gothic_t_junction_gap_count > 0)
            .count(),
        mincho_mean_ink: mean(&ai_clean.iter().map(|r| r.mincho_ink).collect::<Vec<_>>()),
        gothic_mean_ink: mean(&ai_clean.iter().map(|r| r.gothic_ink).collect::<Vec<_>>()),
        gothic_over_dark_count: ai_clean.iter().filter(|r| r.gothic_ink > 0.55).count(),
        mincho_zero_ctr_when_ref_nonzero: ai_clean
            .iter()
            .filter(|r| r.cr_128 > 0 && r.cg_m_128 == 0)
            .count(),
        gothic_zero_ctr_when_ref_nonzero: ai_clean
            .iter()
            .filter(|r| r.cr_128 > 0 && r.cg_g_128 == 0)
            .count(),
        gothic_ctr_loss_ge2_count: ai_clean
            .iter()
            .filter(|r| r.cr_128.saturating_sub(r.cg_g_128) >= 2)
            .count(),
        gothic_invalid_path_count: gj_ai_rows
            .iter()
            .filter(|r| r.stroke_count > 0 && !r.gothic_valid_path)
            .count(),
        curve_start_22_glyphs: gj_ai_rows
            .iter()
            .filter(|r| r.curve_start_22_strokes > 0)
            .count(),
        tiny_stroke_glyphs: gj_ai_rows.iter().filter(|r| r.tiny_strokes > 0).count(),
    };

    // Axis 2: Full IPAmj IVS Discrimination Audit
    let gid_to_target: HashMap<u32, &AuditTarget> =
        ipamj_targets.iter().map(|t| (t.gid.to_u32(), t)).collect();
    let cmap_by_char: HashMap<char, GlyphId> = ipamj.codepoint_mappings().collect();
    let ivs_map = ipamj.ivs_entries();
    let base_codepoints_total = ivs_map.len();

    let mut groups: Vec<(char, Vec<(String, AuditTarget)>)> = Vec::new();
    for (&base, variants) in ivs_map {
        let mut seen_gids = BTreeMap::new();
        if let Some(&base_gid) = cmap_by_char.get(&base)
            && let Some(&t) = gid_to_target.get(&base_gid.to_u32())
        {
            seen_gids.insert(base_gid.to_u32(), ("base".to_string(), t.clone()));
        }
        for &(vs, ivs_gid) in variants {
            if let Some(&t) = gid_to_target.get(&ivs_gid.to_u32()) {
                seen_gids
                    .entry(ivs_gid.to_u32())
                    .or_insert_with(|| (format!("U+{:04X}", vs as u32), t.clone()));
            }
        }
        if seen_gids.len() >= 2 {
            let list: Vec<(String, AuditTarget)> = seen_gids.into_values().collect();
            groups.push((base, list));
        }
    }
    groups.sort_by_key(|(base, _)| *base as u32);
    let base_codepoints_evaluated = groups.len();

    let pair_batches: Vec<Result<Vec<IvsPairOutput>, EvalError>> = groups
        .par_iter()
        .map(|(base, vars)| {
            evaluate_ivs_group(store, ipamj, *base, vars, &m_opts, &g_opts, drawing)
        })
        .collect();

    let mut ivs_pairs = Vec::new();
    for res in pair_batches {
        ivs_pairs.extend(res?);
    }
    ivs_pairs.sort_by(|a, b| {
        a.min_margin
            .total_cmp(&b.min_margin)
            .then_with(|| a.base_str.cmp(&b.base_str))
            .then_with(|| a.var_a.cmp(&b.var_a))
            .then_with(|| a.var_b.cmp(&b.var_b))
    });

    let mut ivs_tsv = BufWriter::new(File::create(out_dir.join("ivs_audit.tsv"))?);
    writeln!(
        ivs_tsv,
        "base\tvar_a\tgid_a\tkage_a\tvar_b\tgid_b\tkage_b\tsame_kage_name\tref_pair_iou\tmincho_pair_iou\tgothic_pair_iou\town_iou_a\tcross_iou_ab\tmargin_a\town_iou_b\tcross_iou_ba\tmargin_b\tmin_margin\tmincho_confused\tmincho_collapsed\tgothic_collapsed"
    )?;
    for p in &ivs_pairs {
        writeln!(
            ivs_tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.4}\t{:.4}\t{:.4}\t{:+.4}\t{:.4}\t{:.4}\t{:+.4}\t{:+.4}\t{}\t{}\t{}",
            p.base_str,
            p.var_a,
            p.gid_a,
            p.kage_a,
            p.var_b,
            p.gid_b,
            p.kage_b,
            p.same_kage_name,
            p.ref_pair_iou,
            p.mincho_pair_iou,
            p.gothic_pair_iou,
            p.own_iou_a,
            p.cross_iou_ab,
            p.margin_a,
            p.own_iou_b,
            p.cross_iou_ba,
            p.margin_b,
            p.min_margin,
            p.mincho_confused,
            p.mincho_collapsed,
            p.gothic_collapsed
        )?;
    }
    ivs_tsv.flush()?;

    let mut m_ivs_candidates: Vec<&IvsPairOutput> = ivs_pairs
        .iter()
        .filter(|p| !p.same_kage_name && p.ref_pair_iou < 0.94)
        .collect();
    m_ivs_candidates.sort_by(|a, b| {
        b.mincho_collapsed
            .cmp(&a.mincho_collapsed)
            .then_with(|| b.mincho_pair_iou.total_cmp(&a.mincho_pair_iou))
            .then_with(|| a.ref_pair_iou.total_cmp(&b.ref_pair_iou))
            .then_with(|| a.base_str.cmp(&b.base_str))
    });
    if !m_ivs_candidates.is_empty() {
        let mut bufs = Vec::with_capacity(20);
        for p in m_ivs_candidates.into_iter().take(20) {
            let ref_path = ipamj.extract_kage_outline(GlyphId::new(p.gid_a))?;
            let r128 = rasterize_kage_path(&ref_path, 128);
            let exp_a = expand_glyph(store, &p.kage_a, m_opts.max_depth);
            let exp_b = expand_glyph(store, &p.kage_b, m_opts.max_depth);
            let ma_path =
                drawing.variant(GlyphId::new(p.gid_a), &p.kage_a, &exp_a.strokes, &m_opts)?;
            let mb_path =
                drawing.variant(GlyphId::new(p.gid_b), &p.kage_b, &exp_b.strokes, &m_opts)?;
            let ma128 = rasterize_kage_path(&ma_path, 128);
            let mb128 = rasterize_kage_path(&mb_path, 128);
            let ma24 = rasterize_kage_path(&ma_path, 24);
            let mb24 = rasterize_kage_path(&mb_path, 24);
            let label = format!(
                "{} {} vs {}\nref={:.3} m={:.3} g={:.3}\nmm={:+.3}",
                p.base_str,
                p.kage_a,
                p.kage_b,
                p.ref_pair_iou,
                p.mincho_pair_iou,
                p.gothic_pair_iou,
                p.min_margin
            );
            bufs.push((label, r128, ma128, mb128, ma24, mb24));
        }
        let sheet_rows: Vec<TriStyleContactRow<'_>> = bufs
            .iter()
            .map(
                |(label, r128, ma128, mb128, ma24, mb24)| TriStyleContactRow {
                    label: label.as_str(),
                    col1_128: r128.as_slice(),
                    col2_128: ma128.as_slice(),
                    col3_128: mb128.as_slice(),
                    col2_24: ma24.as_slice(),
                    col3_24: mb24.as_slice(),
                },
            )
            .collect();
        let (w, h, rgba) = render_tri_style_contact_sheet(
            &sheet_rows,
            "IVS Diff-KAGE Collapsed / Near-Collapsed Pairs (MINCHO)",
            ["REF_A", "GEN_M_A", "GEN_M_B"],
        );
        write_png_rgba(
            &out_dir.join("contact_ivs_collapsed_mincho.png"),
            w,
            h,
            &rgba,
        )?;
    }

    let mut g_ivs_candidates: Vec<&IvsPairOutput> = ivs_pairs
        .iter()
        .filter(|p| !p.same_kage_name && p.ref_pair_iou < 0.94)
        .collect();
    g_ivs_candidates.sort_by(|a, b| {
        b.gothic_collapsed
            .cmp(&a.gothic_collapsed)
            .then_with(|| b.gothic_pair_iou.total_cmp(&a.gothic_pair_iou))
            .then_with(|| a.ref_pair_iou.total_cmp(&b.ref_pair_iou))
            .then_with(|| a.base_str.cmp(&b.base_str))
    });
    if !g_ivs_candidates.is_empty() {
        let mut bufs = Vec::with_capacity(20);
        for p in g_ivs_candidates.into_iter().take(20) {
            let ref_path = ipamj.extract_kage_outline(GlyphId::new(p.gid_a))?;
            let r128 = rasterize_kage_path(&ref_path, 128);
            let exp_a = expand_glyph(store, &p.kage_a, g_opts.max_depth);
            let exp_b = expand_glyph(store, &p.kage_b, g_opts.max_depth);
            let ga_path = render_gothic_strokes(&exp_a.strokes, &g_opts).unwrap_or_default();
            let gb_path = render_gothic_strokes(&exp_b.strokes, &g_opts).unwrap_or_default();
            let ga128 = rasterize_kage_path(&ga_path, 128);
            let gb128 = rasterize_kage_path(&gb_path, 128);
            let ga24 = rasterize_kage_path(&ga_path, 24);
            let gb24 = rasterize_kage_path(&gb_path, 24);
            let label = format!(
                "{} {} vs {}\nref={:.3} m={:.3} g={:.3}\nmm={:+.3}",
                p.base_str,
                p.kage_a,
                p.kage_b,
                p.ref_pair_iou,
                p.mincho_pair_iou,
                p.gothic_pair_iou,
                p.min_margin
            );
            bufs.push((label, r128, ga128, gb128, ga24, gb24));
        }
        let sheet_rows: Vec<TriStyleContactRow<'_>> = bufs
            .iter()
            .map(
                |(label, r128, ga128, gb128, ga24, gb24)| TriStyleContactRow {
                    label: label.as_str(),
                    col1_128: r128.as_slice(),
                    col2_128: ga128.as_slice(),
                    col3_128: gb128.as_slice(),
                    col2_24: ga24.as_slice(),
                    col3_24: gb24.as_slice(),
                },
            )
            .collect();
        let (w, h, rgba) = render_tri_style_contact_sheet(
            &sheet_rows,
            "IVS Diff-KAGE Collapsed / Near-Collapsed Pairs (GOTHIC)",
            ["REF_A", "GEN_G_A", "GEN_G_B"],
        );
        write_png_rgba(
            &out_dir.join("contact_ivs_collapsed_gothic.png"),
            w,
            h,
            &rgba,
        )?;
    }

    let distinct_kage_pairs: Vec<&IvsPairOutput> =
        ivs_pairs.iter().filter(|p| !p.same_kage_name).collect();
    let ivs_summary = IvsQualitySummary {
        base_codepoints_total,
        base_codepoints_evaluated,
        pair_count: ivs_pairs.len(),
        distinct_kage_pair_count: distinct_kage_pairs.len(),
        same_kage_name_pair_count: ivs_pairs.iter().filter(|p| p.same_kage_name).count(),
        mincho_mean_ref_pair_iou: mean(
            &ivs_pairs.iter().map(|p| p.ref_pair_iou).collect::<Vec<_>>(),
        ),
        mincho_mean_gen_pair_iou: mean(
            &ivs_pairs
                .iter()
                .map(|p| p.mincho_pair_iou)
                .collect::<Vec<_>>(),
        ),
        gothic_mean_gen_pair_iou: mean(
            &ivs_pairs
                .iter()
                .map(|p| p.gothic_pair_iou)
                .collect::<Vec<_>>(),
        ),
        mincho_mean_min_margin: mean(
            &distinct_kage_pairs
                .iter()
                .map(|p| p.min_margin)
                .collect::<Vec<_>>(),
        ),
        mincho_confused_count: ivs_pairs.iter().filter(|p| p.mincho_confused).count(),
        mincho_collapsed_count: ivs_pairs.iter().filter(|p| p.mincho_collapsed).count(),
        gothic_collapsed_count: ivs_pairs.iter().filter(|p| p.gothic_collapsed).count(),
    };

    let report = QualityAuditReport {
        total_queued,
        total_evaluated: rows.len(),
        ref_empty_count,
        overall_all: summarize_cohort("overall_all", &all_refs),
        kanji_1_6: summarize_cohort("kanji_1_6", &k_1_6),
        kanji_7_12: summarize_cohort("kanji_7_12", &k_7_12),
        kanji_13_18: summarize_cohort("kanji_13_18", &k_13_18),
        kanji_19_24: summarize_cohort("kanji_19_24", &k_19_24),
        kanji_25_plus: summarize_cohort("kanji_25_plus", &k_25_plus),
        kana: summarize_cohort("kana", &kana_rows),
        ascii_halfwidth: summarize_cohort("ascii_halfwidth", &ascii_hw_rows),
        nonkanji_fullwidth: summarize_cohort("nonkanji_fullwidth", &nonkanji_fw_rows),
        acgjm_clean: summarize_cohort("acgjm_clean", &gj_clean_rows),
        acgjm_ai: summarize_cohort("acgjm_ai", &gj_ai_rows),
        ivs_summary,
        ai_gj_cross_style,
        asset_hazards,
    };

    fs::write(
        out_dir.join("quality_summary.json"),
        serde_json::to_string_pretty(&report)?,
    )?;

    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::{EndpointCode, MemoryGlyphStore, Point2, expand_glyph};

    fn solid_box_mask(x0: usize, y0: usize, x1: usize, y1: usize) -> Vec<u8> {
        let mut mask = vec![0u8; 128 * 128];
        for y in y0..=y1 {
            for x in x0..=x1 {
                mask[y * 128 + x] = 255;
            }
        }
        mask
    }

    #[test]
    fn trial_outline_keeps_order_and_uses_the_stock_path_on_abstention() {
        let mut store = MemoryGlyphStore::new();
        store.insert("a", "1:0:0:20:41:146:41$1:0:4:74:43:74:151");
        let exp = expand_glyph(&store, "a", 12);
        let opts = RenderOptions::default();
        let stock = render_strokes(&exp.strokes, &opts).unwrap();
        let paint = |key: &str, strokes: &[ExpandedStroke], p: &MinchoParams| {
            if key != "a" {
                return None;
            }
            let mut parts = moji_kage_engine::render_strokes_per_stroke(
                strokes,
                &RenderOptions {
                    params: *p,
                    ..RenderOptions::default()
                },
            )
            .unwrap();
            parts[0] = BezPath::new();
            Some(parts)
        };
        let trial = AuditOptions {
            layers: Some(&paint),
            compiled: None,
            by_glyph: true,
        };
        assert_eq!(stock, trial.outline("keep", &exp.strokes, &opts));
        assert_ne!(stock, trial.outline("a", &exp.strokes, &opts));
        assert_eq!(
            stock,
            AuditOptions::default().outline("a", &exp.strokes, &opts)
        );
    }

    #[test]
    fn topology_summary_detects_missing_marks_and_opened_counters() {
        let mut closed = vec![0u8; 128 * 128];
        for y in 20..100 {
            for x in 20..100 {
                if !(26..94).contains(&x) || !(26..94).contains(&y) {
                    closed[y * 128 + x] = 255;
                }
            }
        }
        let mut divided = closed.clone();
        for x in 26..94 {
            for y in 58..64 {
                divided[y * 128 + x] = 255;
            }
        }
        let dot = solid_box_mask(54, 108, 66, 118);
        let mut divided_with_dot = divided.clone();
        for (dst, &src) in divided_with_dot.iter_mut().zip(dot.iter()) {
            *dst = (*dst).max(src);
        }

        let topo = compute_topology_summary(&divided_with_dot, &closed);
        assert_eq!(topo.missing_marks, 1);
        assert_eq!(topo.opened_counters, 1);
        assert_eq!(topo.new_counters, 0);
        assert_eq!(topo.cc_diff, -1);
        let (detailed, examples) = topology_with_regions(&divided_with_dot, &closed);
        assert_eq!(detailed.errors(), topo.errors());
        assert_eq!(examples.len(), 2);
        assert_eq!(
            examples[0],
            TopologyRegion {
                kind: "missing_marks".to_string(),
                rect: [54, 108, 67, 119],
                area: 143
            }
        );
        assert_eq!(examples[1].kind, "opened_counters");

        let rev = compute_topology_summary(&closed, &divided);
        assert_eq!(rev.opened_counters, 0);
        assert_eq!(rev.new_counters, 1);
    }

    #[test]
    fn t_junction_gap_detector_confirms_broken_orthogonal_join() {
        let mut store = MemoryGlyphStore::new();
        // Horizontal bar ends at x=94, 6 KAGE units short of vertical stem at x=100
        store.insert("tgap", "1:0:0:100:20:100:180$1:0:2:30:100:94:100");
        let exp = expand_glyph(&store, "tgap", 12);
        let m_opts = RenderOptions::default();
        let gen_path = render_strokes(&exp.strokes, &m_opts).unwrap();
        let gen_128 = rasterize_kage_path(&gen_path, 128);

        let mut full_store = MemoryGlyphStore::new();
        full_store.insert("tfull", "1:0:0:100:20:100:180$1:0:2:30:100:100:100");
        let full_exp = expand_glyph(&full_store, "tfull", 12);
        let ref_path = render_strokes(&full_exp.strokes, &m_opts).unwrap();
        let ref_128 = rasterize_kage_path(&ref_path, 128);

        // Zero out any tiny tip overshoot between x=61..64 on y=62..66 so gen clearly has a bridge gap
        let mut gapped = gen_128.clone();
        for y in 61..67 {
            for x in 60..63 {
                gapped[y * 128 + x] = 0;
            }
        }
        let (decl, prox, max_gap) = detect_t_junction_gaps(&exp.strokes, &gapped, &ref_128);
        assert_eq!(decl, 1);
        assert_eq!(prox, 0);
        assert!((max_gap - 6.0).abs() < 0.1);

        // Open endpoint (tail=0) within proximity reports as proximity_gap, not declared_gap
        let mut prox_store = MemoryGlyphStore::new();
        prox_store.insert("tprox", "1:0:0:100:20:100:180$1:0:0:30:100:94:100");
        let prox_exp = expand_glyph(&prox_store, "tprox", 12);
        let (p_decl, p_prox, p_max) = detect_t_junction_gaps(&prox_exp.strokes, &gapped, &ref_128);
        assert_eq!(p_decl, 0);
        assert_eq!(p_prox, 1);
        assert!((p_max - 6.0).abs() < 0.1);

        // Discontinuous reference across the bridge rejects false-positive gap
        let mut broken_ref = ref_128.clone();
        for y in 0..128 {
            for x in 59..64 {
                broken_ref[y * 128 + x] = 0;
            }
        }
        let (b_decl, b_prox, _) = detect_t_junction_gaps(&exp.strokes, &gapped, &broken_ref);
        assert_eq!(b_decl, 0);
        assert_eq!(b_prox, 0);

        let (closed_decl, closed_prox, _) =
            detect_t_junction_gaps(&full_exp.strokes, &ref_128, &ref_128);
        assert_eq!(closed_decl, 0);
        assert_eq!(closed_prox, 0);
    }

    #[test]
    fn t_junction_gap_detector_ignores_already_connected_corner_near_second_wall() {
        let mut store = MemoryGlyphStore::new();
        // Horizontal bar (96:80 -> 165:80) is already connected cleanly at x=165 to vertical wall (165:80 -> 165:128).
        // A second vertical wall above it (174:49 -> 174:78) must NOT trigger a false-positive T-junction gap.
        store.insert(
            "connected_corner",
            "1:0:2:89:49:174:49$1:22:0:174:49:174:78$1:12:13:96:80:96:128$1:2:2:96:80:165:80$1:22:23:165:80:165:128$1:2:2:96:128:165:128",
        );
        let exp = expand_glyph(&store, "connected_corner", 12);
        let m_opts = RenderOptions::default();
        let gen_path = render_strokes(&exp.strokes, &m_opts).unwrap();
        let gen_128 = rasterize_kage_path(&gen_path, 128);
        let mut bridged_ref = gen_128.clone();
        // Even if reference has ink between x=165..174 at y=80, an already-connected corner must not report a gap.
        let py = ((80.0_f64 * 128.0 / 200.0).round() as usize).clamp(0, 127);
        for dy in py.saturating_sub(2)..=(py + 2).min(127) {
            for dx in 105..=112 {
                bridged_ref[dy * 128 + dx] = 255;
            }
        }
        let (decl, prox, max_gap) = detect_t_junction_gaps(&exp.strokes, &gen_128, &bridged_ref);
        assert_eq!(decl, 0);
        assert_eq!(prox, 0);
        assert_eq!(max_gap, 0.0);
    }

    #[test]
    fn t_junction_gap_detector_ignores_intentional_1px_white_gap_in_reference() {
        let mut store = MemoryGlyphStore::new();
        // Horizontal bar at y=36 (x=40..160) and vertical stem at x=100, y=41..120 (head=32, gap=5.0)
        store.insert("roof_gap", "1:0:0:40:36:160:36$1:32:0:100:41:100:120");
        let exp = expand_glyph(&store, "roof_gap", 12);
        let m_opts = RenderOptions::default();
        let gen_path = render_strokes(&exp.strokes, &m_opts).unwrap();
        let gen_128 = rasterize_kage_path(&gen_path, 128);
        let ref_128 = gen_128.clone();

        // Both gen_128 and ref_128 share a clean 1-2px white gap between y=36 and y=41:
        // perpendicular-only sampling must NOT hallucinate a reference bridge across that gap.
        let (decl, prox, max_gap) = detect_t_junction_gaps(&exp.strokes, &gen_128, &ref_128);
        assert_eq!(decl, 0);
        assert_eq!(prox, 0);
        assert_eq!(max_gap, 0.0);

        // Once the reference genuinely bridges x=100 across y=36..41, it must be detected as a declared gap.
        let mut bridged_ref = ref_128;
        let px = ((100.0_f64 * 128.0 / 200.0).round() as usize).clamp(0, 127);
        let py0 = ((36.0_f64 * 128.0 / 200.0).floor() as usize).clamp(0, 127);
        let py1 = ((41.0_f64 * 128.0 / 200.0).ceil() as usize).clamp(0, 127);
        for py in py0..=py1 {
            bridged_ref[py * 128 + px] = 255;
        }
        let (b_decl, b_prox, b_max) = detect_t_junction_gaps(&exp.strokes, &gen_128, &bridged_ref);
        assert_eq!(b_decl, 1);
        assert_eq!(b_prox, 0);
        assert!(b_max >= 4.9, "expected gap >= 4.9, got {b_max}");
    }

    #[test]
    fn asset_hazard_counts_curve_start_22_and_tiny_strokes() {
        let strokes = vec![
            ExpandedStroke::QuadCurve {
                modifier: 0,
                head: EndpointCode::from_raw(22),
                tail: EndpointCode::from_raw(0),
                p1: Point2::new(50.0, 50.0),
                p2: Point2::new(60.0, 80.0),
                p3: Point2::new(80.0, 120.0),
            },
            ExpandedStroke::Straight {
                modifier: 0,
                head: EndpointCode::from_raw(0),
                tail: EndpointCode::from_raw(0),
                p1: Point2::new(100.0, 100.0),
                p2: Point2::new(104.0, 103.0),
            },
        ];
        let (c22, tiny) = count_asset_hazards(&strokes);
        assert_eq!(c22, 1);
        assert_eq!(tiny, 1);
    }

    #[test]
    fn cohort_quality_stats_computes_stddev_and_retention() {
        let r1 = QualityRow {
            source: SourceSet::Ipamj,
            gid: 1,
            kage_name: "u4e00".into(),
            match_kind: "post_u".into(),
            cp_str: "U+4E00".into(),
            unicode_block: "CJK_URO".into(),
            ref_advance_width: 2048,
            stroke_count: 1,
            missing_refs: 0,
            truncated_depth: false,
            has_oob: false,
            curve_start_22_strokes: 0,
            tiny_strokes: 0,
            iou_128: 0.8,
            iou_48: 0.75,
            iou_24: 0.7,
            iou_16: 0.65,
            mincho_ink: 0.2,
            ink_diff: 0.0,
            mincho_bbox_w: 160.0,
            mincho_bbox_h: 20.0,
            cr_128: 0,
            cr_24: 0,
            gap_sites: vec![],
            cg_m_128: 1,
            cg_m_24: 1,
            topo: TopoSummary::default(),
            regions: Vec::new(),
            t_junction_gap_count: 0,
            declared_t_gap_count: 0,
            proximity_t_gap_count: 0,
            max_t_junction_gap_kage: 0.0,
            gothic_valid_path: true,
            gothic_ink: 0.3,
            gothic_bbox_w: 160.0,
            gothic_bbox_h: 22.0,
            cg_g_128: 1,
            cg_g_24: 0,
            gothic_t_junction_gap_count: 0,
            gothic_declared_t_gap_count: 0,
            gothic_proximity_t_gap_count: 0,
            gothic_max_t_junction_gap_kage: 0.0,
        };
        let mut r2 = r1.clone();
        r2.mincho_ink = 0.4;
        r2.gothic_ink = 0.6;
        let s = summarize_cohort("test", &[&r1, &r2]);
        assert_eq!(s.clean_count, 2);
        assert!((s.mincho_mean_ink - 0.3).abs() < 1e-6);
        assert!((s.mincho_ink_stddev - 0.1).abs() < 1e-6);
        assert_eq!(s.gothic_over_dark_count, 1);
        assert!((s.gothic_counter_24_retention - 0.0).abs() < 1e-6);
    }

    #[test]
    fn prepared_ref_topology_matches_compute_topology_summary() {
        let mut base = vec![0u8; 128 * 128];
        for y in 20..108 {
            for x in 20..108 {
                if !(28..100).contains(&x) || !(28..100).contains(&y) {
                    base[y * 128 + x] = 255;
                }
            }
        }
        // Horizontal and vertical dividers making 4 internal counters + external dot
        let mut ref_complex = base.clone();
        for x in 28..100 {
            for y in 61..67 {
                ref_complex[y * 128 + x] = 255;
            }
        }
        for y in 28..100 {
            for x in 61..67 {
                ref_complex[y * 128 + x] = 255;
            }
        }
        let dot = solid_box_mask(10, 10, 18, 18);
        for (d, &s) in ref_complex.iter_mut().zip(dot.iter()) {
            *d = (*d).max(s);
        }

        let mut semi_gap = ref_complex.clone();
        for y in 40..50 {
            for x in 61..67 {
                semi_gap[y * 128 + x] = 90; // sits between thresh 77 and 102/128
            }
        }
        let mut broken_center = ref_complex.clone();
        for y in 36..52 {
            for x in 61..67 {
                broken_center[y * 128 + x] = 0;
            }
        }
        let mut merged_left = base.clone();
        for x in 28..100 {
            for y in 61..67 {
                merged_left[y * 128 + x] = 255;
            }
        }
        let empty = vec![0u8; 128 * 128];

        let masks = [
            &base,
            &ref_complex,
            &semi_gap,
            &broken_center,
            &merged_left,
            &empty,
        ];
        for (ri, r) in masks.iter().enumerate() {
            let prep = PreparedRefTopology::from_mask(r);
            for (gi, g) in masks.iter().enumerate() {
                let exact = compute_topology_summary(r, g);
                let fast = prep.count_errors(g);
                assert_eq!(
                    fast,
                    (
                        exact.missing_marks,
                        exact.opened_counters,
                        exact.new_counters
                    ),
                    "mismatch for ref_idx={ri}, gen_idx={gi}: fast={fast:?} exact={exact:?}"
                );
            }
        }
    }
}
