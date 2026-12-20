use std::collections::{BTreeMap, BTreeSet, VecDeque};

use kurbo::{BezPath, PathEl, Point, Vec2};
use moji_kage_engine::aperture::{Limit, measure as measure_aperture};
use moji_kage_engine::boolean::inspect_outline;
use moji_kage_engine::raster::rasterize_path_u8;
use moji_kage_engine::variable::{
    GothicMasterRenderer, MinchoMasterRenderer, paths_are_compatible,
};
use moji_kage_engine::{
    FontStyle, GothicParams, GothicRenderOptions, MinchoParams, RenderOptions,
    render_gothic_strokes, render_strokes,
};
use moji_kage_format::ExpandedStroke;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use skrifa::MetadataProvider;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};

use crate::EvalError;
use crate::audit::{classify_block, has_oob, mask_geometry_kage};
use crate::metrics::count_enclosed_counters;
use crate::quality::resample_mask;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IntrinsicConfig {
    pub style: FontStyle,
    pub mincho: MinchoParams,
    pub gothic: GothicParams,
    pub check_weights: bool,
    pub aperture_limit: usize,
    pub max_glyphs: usize,
    pub max_overall_drop: f64,
    pub max_axis_drop: f64,
}

impl Default for IntrinsicConfig {
    fn default() -> Self {
        Self {
            style: FontStyle::Mincho,
            mincho: MinchoParams::default(),
            gothic: GothicParams::default(),
            check_weights: false,
            aperture_limit: 120,
            max_glyphs: 600,
            max_overall_drop: 0.5,
            max_axis_drop: 1.5,
        }
    }
}

#[derive(Debug, Clone)]
pub struct IntrinsicTarget {
    pub id: String,
    pub label: String,
    pub codepoint: Option<char>,
    pub cohort: String,
    pub kage: String,
    pub expanded: Vec<ExpandedStroke>,
    pub component_count: usize,
    pub used_box_transform: bool,
    pub missing_ref_count: usize,
    pub depth_truncated: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FontTableSummary {
    pub version_str: Option<String>,
    pub font_revision: Option<f64>,
    pub glyph_count: usize,
    pub draw_errors: usize,
    pub hinted_errors: usize,
    pub is_cid: bool,
    pub has_vorg: bool,
    pub has_gsub_vert: bool,
    pub has_gpos: bool,
    pub is_variable: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AxisScore {
    pub id: String,
    pub name: String,
    pub score: Option<f64>,
    pub summary: String,
    pub metrics: serde_json::Value,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GlyphIntrinsicIssue {
    pub id: String,
    pub label: String,
    pub cohort: String,
    pub issues: Vec<String>,
    pub penalty: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IntrinsicReport {
    pub schema_version: u32,
    pub mode: String,
    pub style: String,
    pub target_count: usize,
    pub overall_score: f64,
    pub axes: Vec<AxisScore>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub font_tables: Option<FontTableSummary>,
    pub worst_glyphs: Vec<GlyphIntrinsicIssue>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AxisDelta {
    pub id: String,
    pub name: String,
    pub baseline: Option<f64>,
    pub current: Option<f64>,
    pub delta: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegressionComparison {
    pub baseline_overall: f64,
    pub current_overall: f64,
    pub delta_overall: f64,
    pub axis_deltas: Vec<AxisDelta>,
    pub passed: bool,
    pub failures: Vec<String>,
}

#[derive(Debug, Clone)]
struct GlyphMeasurement {
    id: String,
    label: String,
    codepoint: Option<char>,
    cohort: String,
    stroke_count: usize,
    ink_128: f64,
    cx: f64,
    cy: f64,
    bw: f64,
    bh: f64,
    bbox: [f64; 4],
    t_gap_declared: usize,
    t_gap_prox: usize,
    oob: bool,
    missing_ref_count: usize,
    depth_truncated: bool,
    counters_128: usize,
    counters_48: usize,
    counters_24: usize,
    counters_16: usize,
    aperture_probe_kage: Option<f64>,
    counter_leaks: usize,
    component_count: usize,
    curve_start_22: usize,
    tiny_kage_strokes: usize,
    naturalness: moji_kage_format::NaturalnessSummary,
    used_box_transform: bool,
    non_finite_coords: usize,
    open_subpaths: usize,
    tiny_segments: usize,
    acute_reversals: usize,
    contours: usize,
    commands: usize,
    issues: Vec<String>,
    penalty: f64,
    path: BezPath,
    mask_128: Vec<u8>,
}

#[derive(Debug, Clone, Copy)]
struct CounterHole {
    probe_x: f64,
    probe_y: f64,
    inscribed_diam_kage: f64,
}

fn clamp_score(v: f64) -> f64 {
    if v.is_finite() {
        (v.clamp(0.0, 100.0) * 100.0).round() / 100.0
    } else {
        0.0
    }
}

fn mean(vals: &[f64]) -> f64 {
    if vals.is_empty() {
        0.0
    } else {
        vals.iter().sum::<f64>() / vals.len() as f64
    }
}

fn stddev(vals: &[f64], m: f64) -> f64 {
    if vals.len() <= 1 {
        0.0
    } else {
        let var = vals.iter().map(|&v| (v - m) * (v - m)).sum::<f64>() / vals.len() as f64;
        var.sqrt()
    }
}

fn percentile(sorted: &[f64], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let idx = ((sorted.len() - 1) as f64 * p).round() as usize;
    sorted[idx.min(sorted.len() - 1)]
}

fn is_yakumono_char(ch: char) -> bool {
    matches!(
        ch,
        '、' | '。' | '，' | '．' | '「' | '」' | '『' | '』' | '（' | '）' | '・'
    )
}

fn render_with_style(
    strokes: &[ExpandedStroke],
    cfg: &IntrinsicConfig,
) -> Result<BezPath, EvalError> {
    let mut path = match cfg.style {
        FontStyle::Mincho | FontStyle::Wireframe => render_strokes(
            strokes,
            &RenderOptions {
                params: cfg.mincho,
                remove_overlaps: false,
                max_depth: 12,
            },
        )?,
        FontStyle::Gothic => render_gothic_strokes(
            strokes,
            &GothicRenderOptions {
                params: cfg.gothic,
                remove_overlaps: false,
                max_depth: 12,
            },
        )?,
    };
    if cfg.style == FontStyle::Wireframe {
        let _ = &mut path;
    }
    Ok(path)
}

fn check_turn(
    d: Vec2,
    tiny_segments: &mut usize,
    acute_reversals: &mut usize,
    prev: &mut Option<Vec2>,
    first: &mut Option<Vec2>,
) {
    let len = d.hypot();
    if len < 0.25 {
        *tiny_segments += 1;
    }
    if len <= 1e-6 {
        return;
    }
    let u = d / len;
    if let Some(p) = *prev {
        if p.dot(u) < -0.999 {
            *acute_reversals += 1;
        }
    } else {
        *first = Some(u);
    }
    *prev = Some(u);
}

fn inspect_hygiene(path: &BezPath) -> (usize, usize, usize, usize) {
    let stats = inspect_outline(path);
    let mut open_subpaths = 0usize;
    let mut tiny_segments = 0usize;
    let mut acute_reversals = 0usize;

    let mut in_sub = false;
    let mut sub_has_draw = false;
    let mut sub_start = Point::ZERO;
    let mut cur = Point::ZERO;
    let mut first_dir: Option<Vec2> = None;
    let mut prev_dir: Option<Vec2> = None;

    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                if in_sub && sub_has_draw {
                    open_subpaths += 1;
                }
                in_sub = true;
                sub_has_draw = false;
                sub_start = p;
                cur = p;
                first_dir = None;
                prev_dir = None;
            }
            PathEl::LineTo(p) => {
                sub_has_draw = true;
                let d = p - cur;
                check_turn(
                    d,
                    &mut tiny_segments,
                    &mut acute_reversals,
                    &mut prev_dir,
                    &mut first_dir,
                );
                cur = p;
            }
            PathEl::QuadTo(c, p) => {
                sub_has_draw = true;
                let len = (p - cur).hypot().max((c - cur).hypot());
                if len < 0.25 {
                    tiny_segments += 1;
                }
                let start_t = if (c - cur).hypot() > 1e-6 {
                    c - cur
                } else {
                    p - cur
                };
                if start_t.hypot() > 1e-6 {
                    let u = start_t / start_t.hypot();
                    if let Some(prev) = prev_dir
                        && prev.dot(u) < -0.999
                    {
                        acute_reversals += 1;
                    }
                    if first_dir.is_none() {
                        first_dir = Some(u);
                    }
                }
                let end_t = if (p - c).hypot() > 1e-6 {
                    p - c
                } else {
                    p - cur
                };
                if end_t.hypot() > 1e-6 {
                    prev_dir = Some(end_t / end_t.hypot());
                }
                cur = p;
            }
            PathEl::CurveTo(c1, c2, p) => {
                sub_has_draw = true;
                let chord = (p - cur).hypot();
                let ctrl = (c1 - cur).hypot() + (c2 - c1).hypot() + (p - c2).hypot();
                if chord < 0.25 && ctrl < 0.25 {
                    tiny_segments += 1;
                }
                let start_t = if (c1 - cur).hypot() > 1e-6 {
                    c1 - cur
                } else if (c2 - cur).hypot() > 1e-6 {
                    c2 - cur
                } else {
                    p - cur
                };
                if start_t.hypot() > 1e-6 {
                    let u = start_t / start_t.hypot();
                    if let Some(prev) = prev_dir
                        && prev.dot(u) < -0.999
                    {
                        acute_reversals += 1;
                    }
                    if first_dir.is_none() {
                        first_dir = Some(u);
                    }
                }
                let end_t = if (p - c2).hypot() > 1e-6 {
                    p - c2
                } else if (p - c1).hypot() > 1e-6 {
                    p - c1
                } else {
                    p - cur
                };
                if end_t.hypot() > 1e-6 {
                    prev_dir = Some(end_t / end_t.hypot());
                }
                cur = p;
            }
            PathEl::ClosePath => {
                if in_sub {
                    let d = sub_start - cur;
                    if d.hypot() > 1e-3 {
                        let u = d / d.hypot();
                        if let Some(prev) = prev_dir
                            && prev.dot(u) < -0.999
                        {
                            acute_reversals += 1;
                        }
                        if let Some(first) = first_dir
                            && u.dot(first) < -0.999
                        {
                            acute_reversals += 1;
                        }
                    } else if let (Some(prev), Some(first)) = (prev_dir, first_dir)
                        && prev.dot(first) < -0.999
                    {
                        acute_reversals += 1;
                    }
                }
                in_sub = false;
                sub_has_draw = false;
            }
        }
    }
    if in_sub && sub_has_draw {
        open_subpaths += 1;
    }

    (
        stats.non_finite_coords,
        open_subpaths,
        tiny_segments,
        acute_reversals,
    )
}

fn confirm_white_gap_in_gen(gen_128: &[u8], x0: f64, y0: f64, x1: f64, y1: f64, gap: f64) -> bool {
    let steps = (gap.ceil() as usize * 2).clamp(4, 16);
    let mut white_samples = 0usize;
    for k in 1..steps {
        let t = k as f64 / steps as f64;
        let x = x0 + (x1 - x0) * t;
        let y = y0 + (y1 - y0) * t;
        let px = ((x * 128.0) / 200.0).round() as isize;
        let py = ((y * 128.0) / 200.0).round() as isize;
        if !(0..128).contains(&px) || !(0..128).contains(&py) {
            continue;
        }
        let idx = py as usize * 128 + px as usize;
        if gen_128[idx] < 96 {
            white_samples += 1;
        }
    }
    white_samples > 0
}

fn detect_intrinsic_t_gaps(strokes: &[ExpandedStroke], gen_128: &[u8]) -> (usize, usize) {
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

    for h in &horiz {
        for (pt, other, declared) in [
            (h.p1, h.p2, is_declared_head(h.head_raw)),
            (h.p2, h.p1, is_declared_horiz_tail(h.tail_raw)),
        ] {
            let connected = vert
                .iter()
                .any(|v| pt.y >= v.y0 - 2.0 && pt.y <= v.y1 + 2.0 && (v.x - pt.x).abs() <= 0.5);
            if connected {
                continue;
            }
            let max_allowed = if declared { 10.0 } else { 4.5 };
            let mut best: Option<(f64, f64)> = None;
            for v in &vert {
                if pt.y < v.y0 - 1.5 || pt.y > v.y1 + 1.5 {
                    continue;
                }
                if (v.x - pt.x) * (other.x - pt.x) >= 0.0 {
                    continue;
                }
                let gap = (v.x - pt.x).abs();
                if gap > 0.5 && gap <= max_allowed && best.is_none_or(|(bg, _)| gap < bg) {
                    best = Some((gap, v.x));
                }
            }
            if let Some((gap, vx)) = best
                && confirm_white_gap_in_gen(gen_128, pt.x, h.y, vx, h.y, gap)
            {
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
            }
        }
    }

    for v in &vert {
        for (pt, other, declared) in [
            (v.p1, v.p2, is_declared_head(v.head_raw)),
            (v.p2, v.p1, is_declared_vert_tail(v.tail_raw)),
        ] {
            let connected = horiz
                .iter()
                .any(|h| pt.x >= h.x0 - 2.0 && pt.x <= h.x1 + 2.0 && (h.y - pt.y).abs() <= 0.5);
            if connected {
                continue;
            }
            let max_allowed = if declared { 10.0 } else { 4.5 };
            let mut best: Option<(f64, f64)> = None;
            for h in &horiz {
                if pt.x < h.x0 - 1.5 || pt.x > h.x1 + 1.5 {
                    continue;
                }
                if (h.y - pt.y) * (other.y - pt.y) >= 0.0 {
                    continue;
                }
                let gap = (h.y - pt.y).abs();
                if gap > 0.5 && gap <= max_allowed && best.is_none_or(|(bg, _)| gap < bg) {
                    best = Some((gap, h.y));
                }
            }
            if let Some((gap, hy)) = best
                && confirm_white_gap_in_gen(gen_128, v.x, pt.y, v.x, hy, gap)
            {
                if declared {
                    declared_gaps += 1;
                } else {
                    proximity_gaps += 1;
                }
            }
        }
    }

    (declared_gaps, proximity_gaps)
}

fn find_counter_holes(mask_128: &[u8]) -> Vec<CounterHole> {
    let side = 128usize;
    let total = side * side;
    if mask_128.len() != total {
        return Vec::new();
    }

    let mut dist = vec![u16::MAX; total];
    let mut bfs = VecDeque::with_capacity(2048);
    for (i, &v) in mask_128.iter().enumerate() {
        if v >= 128 {
            dist[i] = 0;
            bfs.push_back(i);
        }
    }
    while let Some(i) = bfs.pop_front() {
        let d = dist[i].saturating_add(1);
        let x = i % side;
        let y = i / side;
        if x > 0 {
            let j = i - 1;
            if dist[j] > d {
                dist[j] = d;
                bfs.push_back(j);
            }
        }
        if x + 1 < side {
            let j = i + 1;
            if dist[j] > d {
                dist[j] = d;
                bfs.push_back(j);
            }
        }
        if y > 0 {
            let j = i - side;
            if dist[j] > d {
                dist[j] = d;
                bfs.push_back(j);
            }
        }
        if y + 1 < side {
            let j = i + side;
            if dist[j] > d {
                dist[j] = d;
                bfs.push_back(j);
            }
        }
    }

    let mut seen = vec![false; total];
    let mut queue = Vec::new();
    let mut holes = Vec::new();
    let scale = 200.0 / side as f64;
    for start in 0..total {
        if seen[start] || mask_128[start] >= 128 {
            continue;
        }
        queue.clear();
        queue.push(start);
        seen[start] = true;
        let mut border = false;
        let mut best_idx = start;
        let mut best_dist = dist[start];
        let mut cursor = 0usize;
        while cursor < queue.len() {
            let i = queue[cursor];
            cursor += 1;
            if dist[i] > best_dist {
                best_dist = dist[i];
                best_idx = i;
            }
            let x = i % side;
            let y = i / side;
            border |= x == 0 || y == 0 || x == side - 1 || y == side - 1;
            if x > 0 {
                let j = i - 1;
                if !seen[j] && mask_128[j] < 128 {
                    seen[j] = true;
                    queue.push(j);
                }
            }
            if x + 1 < side {
                let j = i + 1;
                if !seen[j] && mask_128[j] < 128 {
                    seen[j] = true;
                    queue.push(j);
                }
            }
            if y > 0 {
                let j = i - side;
                if !seen[j] && mask_128[j] < 128 {
                    seen[j] = true;
                    queue.push(j);
                }
            }
            if y + 1 < side {
                let j = i + side;
                if !seen[j] && mask_128[j] < 128 {
                    seen[j] = true;
                    queue.push(j);
                }
            }
        }
        if !border && queue.len() >= 4 && best_dist > 0 && best_dist != u16::MAX {
            let px = ((best_idx % side) as f64 + 0.5) * scale;
            let py = ((best_idx / side) as f64 + 0.5) * scale;
            let diam = 2.0 * f64::from(best_dist) * scale;
            holes.push(CounterHole {
                probe_x: px,
                probe_y: py,
                inscribed_diam_kage: diam,
            });
        }
    }
    holes
}

#[allow(clippy::too_many_arguments)]
fn measure_glyph_base(
    id: &str,
    label: &str,
    codepoint: Option<char>,
    cohort: &str,
    strokes: &[ExpandedStroke],
    component_count: usize,
    has_fractional_coords: bool,
    used_box_transform: bool,
    missing_ref_count: usize,
    depth_truncated: bool,
    path: BezPath,
) -> GlyphMeasurement {
    let mask_128 = rasterize_path_u8(&path, 128);
    let mask_48 = resample_mask(&mask_128, 48);
    let mask_24 = resample_mask(&mask_128, 24);
    let mask_16 = resample_mask(&mask_128, 16);

    let (ink_128, cx, cy, bw, bh, bbox) = mask_geometry_kage(&mask_128, 128);
    let (counters_128, _) = count_enclosed_counters(&mask_128, 128);
    let (counters_48, _) = count_enclosed_counters(&mask_48, 48);
    let (counters_24, _) = count_enclosed_counters(&mask_24, 24);
    let (counters_16, _) = count_enclosed_counters(&mask_16, 16);

    let (t_gap_declared, t_gap_prox) = detect_intrinsic_t_gaps(strokes, &mask_128);
    let oob = has_oob(strokes);

    let mut curve_start_22 = 0usize;
    let mut tiny_kage_strokes = 0usize;
    for s in strokes {
        match *s {
            ExpandedStroke::Straight {
                head, tail, p1, p2, ..
            } => {
                if head.raw.rem_euclid(100) == 22 || tail.raw.rem_euclid(100) == 22 {
                    curve_start_22 += 1;
                }
                if (p2.x - p1.x).hypot(p2.y - p1.y) < 9.0 {
                    tiny_kage_strokes += 1;
                }
            }
            ExpandedStroke::QuadCurve {
                head,
                tail,
                p1,
                p2,
                p3,
                ..
            } => {
                if head.raw.rem_euclid(100) == 22 || tail.raw.rem_euclid(100) == 22 {
                    curve_start_22 += 1;
                }
                let span = (p2.x - p1.x).hypot(p2.y - p1.y) + (p3.x - p2.x).hypot(p3.y - p2.y);
                if span < 9.0 {
                    tiny_kage_strokes += 1;
                }
            }
            ExpandedStroke::Bend {
                head,
                tail,
                p1,
                p2,
                p3,
                ..
            }
            | ExpandedStroke::OtsuCurve {
                head,
                tail,
                p1,
                p2,
                p3,
                ..
            } => {
                if head.raw.rem_euclid(100) == 22 || tail.raw.rem_euclid(100) == 22 {
                    curve_start_22 += 1;
                }
                let span = (p2.x - p1.x).hypot(p2.y - p1.y) + (p3.x - p2.x).hypot(p3.y - p2.y);
                if span < 9.0 {
                    tiny_kage_strokes += 1;
                }
            }
            ExpandedStroke::CubicCurve { head, tail, .. }
            | ExpandedStroke::VertSweep { head, tail, .. } => {
                if head.raw.rem_euclid(100) == 22 || tail.raw.rem_euclid(100) == 22 {
                    curve_start_22 += 1;
                }
            }
            ExpandedStroke::FillShape { .. } => {}
        }
    }

    let stats = inspect_outline(&path);
    let (non_finite_coords, open_subpaths, tiny_segments, acute_reversals) = inspect_hygiene(&path);

    let mut issues = Vec::new();
    let mut penalty = 0.0;
    if oob {
        issues.push("oob".to_string());
        penalty += 4.0;
    }
    if missing_ref_count > 0 {
        issues.push(format!("missing_ref:{missing_ref_count}"));
        penalty += 5.0 * missing_ref_count as f64;
    }
    if depth_truncated {
        issues.push("depth_truncated".to_string());
        penalty += 2.0;
    }
    if t_gap_declared > 0 {
        issues.push(format!("t_gap_decl:{t_gap_declared}"));
        penalty += 3.0 * t_gap_declared as f64;
    }
    if t_gap_prox > 0 {
        issues.push(format!("t_gap_prox:{t_gap_prox}"));
        penalty += 1.5 * t_gap_prox as f64;
    }
    if non_finite_coords > 0 {
        issues.push(format!("non_finite:{non_finite_coords}"));
        penalty += 10.0;
    }
    if open_subpaths > 0 {
        issues.push(format!("open_subpaths:{open_subpaths}"));
        penalty += 4.0 * open_subpaths as f64;
    }
    if acute_reversals > 0 {
        issues.push(format!("acute_spikes:{acute_reversals}"));
        penalty += 1.0 * acute_reversals as f64;
    }
    if counters_128 > 0 && counters_24 == 0 {
        issues.push("24px_counter_collapse".to_string());
        penalty += 2.5;
    }

    let naturalness =
        moji_kage_format::analyze_expanded_strokes(strokes, component_count, has_fractional_coords)
            .summary;
    if naturalness.interior_uroko > 0 {
        issues.push(format!("interior_uroko:{}", naturalness.interior_uroko));
    }
    if naturalness.split_bar_uroko > 0 {
        issues.push(format!("split_bar_uroko:{}", naturalness.split_bar_uroko));
    }
    if naturalness.reversed_strokes > 0 {
        issues.push(format!("reversed_stroke:{}", naturalness.reversed_strokes));
    }
    if naturalness.illegal_horiz_ornaments > 0 {
        issues.push(format!(
            "illegal_horiz_orn:{}",
            naturalness.illegal_horiz_ornaments
        ));
    }
    if naturalness.hairpin_or_loops > 0 {
        issues.push(format!("hairpin_or_loop:{}", naturalness.hairpin_or_loops));
    }
    if naturalness.micro_patches > 0 {
        issues.push(format!("micro_patch:{}", naturalness.micro_patches));
    }
    if naturalness.buried_patches > 0 {
        issues.push(format!("buried_patch:{}", naturalness.buried_patches));
    }
    if naturalness.p0_count > 0 || naturalness.p1_count > 0 {
        penalty += 3.0 * naturalness.p0_count as f64 + 0.5 * naturalness.p1_count as f64;
    }

    GlyphMeasurement {
        id: id.to_string(),
        label: label.to_string(),
        codepoint,
        cohort: cohort.to_string(),
        stroke_count: strokes.len(),
        ink_128,
        cx,
        cy,
        bw,
        bh,
        bbox,
        t_gap_declared,
        t_gap_prox,
        oob,
        missing_ref_count,
        depth_truncated,
        counters_128,
        counters_48,
        counters_24,
        counters_16,
        aperture_probe_kage: None,
        counter_leaks: 0,
        component_count,
        curve_start_22,
        tiny_kage_strokes,
        naturalness,
        used_box_transform,
        non_finite_coords,
        open_subpaths,
        tiny_segments,
        acute_reversals,
        contours: stats.contour_count,
        commands: stats.element_count,
        issues,
        penalty,
        path,
        mask_128,
    }
}

fn attach_aperture_probes(measurements: &mut [GlyphMeasurement], limit: usize) {
    if limit == 0 {
        return;
    }
    let mut probed = 0usize;
    for gm in measurements.iter_mut() {
        if probed >= limit || gm.counters_128 == 0 {
            continue;
        }
        let holes = find_counter_holes(&gm.mask_128);
        if holes.is_empty() {
            continue;
        }
        probed += 1;
        let min_diam = holes
            .iter()
            .map(|h| h.inscribed_diam_kage)
            .fold(f64::INFINITY, f64::min);
        if min_diam.is_finite() {
            gm.aperture_probe_kage = Some(min_diam);
        }
        let paths = std::slice::from_ref(&gm.path);
        let mut leaks = 0usize;
        for h in &holes {
            if let Ok(passage) =
                measure_aperture(paths, Point::new(h.probe_x, h.probe_y), None, 0.05, 20.0)
                && passage.limit == Limit::Neck
            {
                leaks += 1;
            }
        }
        if leaks > 0 {
            gm.counter_leaks = leaks;
            gm.issues.push(format!("counter_leak:{leaks}"));
            gm.penalty += 3.5 * leaks as f64;
        }
    }
}

fn aggregate_report(
    mode: &str,
    cfg: &IntrinsicConfig,
    mut measurements: Vec<GlyphMeasurement>,
    font_tables: Option<FontTableSummary>,
    weight_summary: Option<serde_json::Value>,
    include_kage_craft: bool,
) -> (IntrinsicReport, Vec<(String, BezPath)>) {
    attach_aperture_probes(&mut measurements, cfg.aperture_limit);

    let n = measurements.len();
    let n_f = n.max(1) as f64;

    // Axis 1: Structure Integrity
    let t_decl_glyphs = measurements
        .iter()
        .filter(|g| g.t_gap_declared > 0)
        .count();
    let t_prox_glyphs = measurements.iter().filter(|g| g.t_gap_prox > 0).count();
    let oob_glyphs = measurements.iter().filter(|g| g.oob).count();
    let missing_ref_glyphs = measurements
        .iter()
        .filter(|g| g.missing_ref_count > 0)
        .count();
    let leak_glyphs = measurements.iter().filter(|g| g.counter_leaks > 0).count();
    let probed_holes = measurements
        .iter()
        .filter(|g| g.aperture_probe_kage.is_some())
        .count();
    let structure_score = if n == 0 {
        0.0
    } else {
        let gap_rate = (t_decl_glyphs as f64 + 0.5 * t_prox_glyphs as f64) / n_f;
        let defect_rate = (oob_glyphs + missing_ref_glyphs + leak_glyphs) as f64 / n_f;
        clamp_score(100.0 - 260.0 * gap_rate - 400.0 * defect_rate)
    };
    let axis_structure = AxisScore {
        id: "structure".to_string(),
        name: "Structure Integrity".to_string(),
        score: Some(structure_score),
        summary: format!(
            "t_decl={t_decl_glyphs}, t_prox={t_prox_glyphs}, leaks={leak_glyphs}/{probed_holes}, oob={oob_glyphs}, missing={missing_ref_glyphs}"
        ),
        metrics: serde_json::json!({
            "t_junction_declared_glyphs": t_decl_glyphs,
            "t_junction_proximity_glyphs": t_prox_glyphs,
            "counter_leak_glyphs": leak_glyphs,
            "aperture_probed_glyphs": probed_holes,
            "oob_glyphs": oob_glyphs,
            "missing_ref_glyphs": missing_ref_glyphs,
        }),
    };

    // Axis 2: Aperture & Micro-Legibility
    let mut sum_c128 = 0usize;
    let mut sum_c48 = 0usize;
    let mut sum_c24 = 0usize;
    let mut sum_c16 = 0usize;
    let mut dense_c128 = 0usize;
    let mut dense_c24 = 0usize;
    let mut ap_diams = Vec::new();
    for g in &measurements {
        sum_c128 += g.counters_128;
        sum_c48 += g.counters_48;
        sum_c24 += g.counters_24;
        sum_c16 += g.counters_16;
        if g.stroke_count >= 19 {
            dense_c128 += g.counters_128;
            dense_c24 += g.counters_24;
        }
        if let Some(d) = g.aperture_probe_kage {
            ap_diams.push(d);
        }
    }
    let ret_48 = if sum_c128 > 0 {
        sum_c48 as f64 / sum_c128 as f64
    } else {
        1.0
    };
    let ret_24 = if sum_c128 > 0 {
        sum_c24 as f64 / sum_c128 as f64
    } else {
        1.0
    };
    let ret_16 = if sum_c128 > 0 {
        sum_c16 as f64 / sum_c128 as f64
    } else {
        1.0
    };
    let dense_ret_24 = if dense_c128 > 0 {
        dense_c24 as f64 / dense_c128 as f64
    } else {
        ret_24
    };
    let mean_ap_diam = mean(&ap_diams);
    let min_ap_diam = ap_diams.iter().copied().fold(f64::INFINITY, f64::min);
    let min_ap_val = if min_ap_diam.is_finite() {
        min_ap_diam
    } else {
        0.0
    };
    let legibility_score = clamp_score(
        100.0
            * (0.35 * ret_48.min(1.0)
                + 0.35 * ret_24.min(1.0)
                + 0.15 * ret_16.min(1.0)
                + 0.15 * dense_ret_24.min(1.0)),
    );
    let axis_legibility = AxisScore {
        id: "legibility".to_string(),
        name: "Aperture & Micro-Legibility".to_string(),
        score: Some(legibility_score),
        summary: format!(
            "ret48={:.1}%, ret24={:.1}%, ret16={:.1}%, dense24={:.1}%, mean_ap={mean_ap_diam:.1}",
            ret_48 * 100.0,
            ret_24 * 100.0,
            ret_16 * 100.0,
            dense_ret_24 * 100.0,
        ),
        metrics: serde_json::json!({
            "counters_128": sum_c128,
            "counters_48": sum_c48,
            "counters_24": sum_c24,
            "counters_16": sum_c16,
            "retention_48": ret_48,
            "retention_24": ret_24,
            "retention_16": ret_16,
            "dense_retention_24": dense_ret_24,
            "mean_aperture_diam_kage": mean_ap_diam,
            "min_aperture_diam_kage": min_ap_val,
        }),
    };

    // Axis 3: Typographic Color Balance (per-cohort CJK/GJ so half-width Latin & Punct don't skew Kanji variance)
    let cjk_slice: Vec<&GlyphMeasurement> = measurements
        .iter()
        .filter(|g| g.cohort.starts_with("CJK") || g.cohort == "GJ")
        .collect();
    let active_slice: Vec<&GlyphMeasurement> = if cjk_slice.is_empty() {
        measurements.iter().collect()
    } else {
        cjk_slice
    };

    let mut inks: Vec<f64> = active_slice.iter().map(|g| g.ink_128).collect();
    inks.sort_by(f64::total_cmp);
    let ink_mean = mean(&inks);
    let ink_std = stddev(&inks, ink_mean);
    let ink_p10 = percentile(&inks, 0.10);
    let ink_p90 = percentile(&inks, 0.90);

    let all_inks: Vec<f64> = measurements.iter().map(|g| g.ink_128).collect();
    let all_ink_mean = mean(&all_inks);
    let all_ink_std = stddev(&all_inks, all_ink_mean);

    let light_inks: Vec<f64> = active_slice
        .iter()
        .filter(|g| (1..=6).contains(&g.stroke_count))
        .map(|g| g.ink_128)
        .collect();
    let med_inks: Vec<f64> = active_slice
        .iter()
        .filter(|g| (7..=14).contains(&g.stroke_count))
        .map(|g| g.ink_128)
        .collect();
    let dense_inks: Vec<f64> = active_slice
        .iter()
        .filter(|g| g.stroke_count >= 15)
        .map(|g| g.ink_128)
        .collect();
    let dense_to_light = if !light_inks.is_empty() && !dense_inks.is_empty() {
        Some(mean(&dense_inks) / mean(&light_inks).max(1e-6))
    } else {
        None
    };

    let kanji_inks: Vec<f64> = measurements
        .iter()
        .filter(|g| g.cohort.starts_with("CJK") || g.cohort == "GJ")
        .map(|g| g.ink_128)
        .collect();
    let kana_inks: Vec<f64> = measurements
        .iter()
        .filter(|g| g.cohort == "Kana")
        .map(|g| g.ink_128)
        .collect();
    let latin_inks: Vec<f64> = measurements
        .iter()
        .filter(|g| g.cohort == "Latin" || g.cohort == "ASCII")
        .map(|g| g.ink_128)
        .collect();
    let kana_to_kanji = if !kanji_inks.is_empty() && !kana_inks.is_empty() {
        Some(mean(&kana_inks) / mean(&kanji_inks).max(1e-6))
    } else {
        None
    };

    let bws: Vec<f64> = active_slice.iter().map(|g| g.bw).collect();
    let bhs: Vec<f64> = active_slice.iter().map(|g| g.bh).collect();
    let cxs: Vec<f64> = active_slice.iter().map(|g| g.cx).collect();
    let cys: Vec<f64> = active_slice.iter().map(|g| g.cy).collect();
    let bw_std = stddev(&bws, mean(&bws));
    let bh_std = stddev(&bhs, mean(&bhs));
    let cx_std = stddev(&cxs, mean(&cxs));
    let cy_std = stddev(&cys, mean(&cys));

    let all_bws: Vec<f64> = measurements.iter().map(|g| g.bw).collect();
    let all_bhs: Vec<f64> = measurements.iter().map(|g| g.bh).collect();
    let all_bw_mean = mean(&all_bws).max(1e-6);
    let all_bh_mean = mean(&all_bhs).max(1e-6);
    let all_box_cv =
        0.5 * ((stddev(&all_bws, all_bw_mean) / all_bw_mean) + (stddev(&all_bhs, all_bh_mean) / all_bh_mean));

    let cv_ink = if ink_mean > 1e-6 {
        ink_std / ink_mean
    } else {
        1.0
    };
    let ratio_penalty = dense_to_light
        .map(|r| (r - 1.55).abs().max(0.0) * 14.0)
        .unwrap_or(0.0)
        + kana_to_kanji
            .map(|r| {
                let dist = if r < 0.45 {
                    0.45 - r
                } else if r > 0.62 {
                    r - 0.62
                } else {
                    0.0
                };
                dist * 30.0
            })
            .unwrap_or(0.0);
    let color_score = clamp_score(100.0 - 95.0 * (cv_ink - 0.12).max(0.0) - ratio_penalty);
    let axis_color = AxisScore {
        id: "color_balance".to_string(),
        name: "Typographic Color Balance".to_string(),
        score: Some(color_score),
        summary: format!(
            "ink_mean={ink_mean:.3}, std={ink_std:.3}, p10={ink_p10:.3}, p90={ink_p90:.3}"
        ),
        metrics: serde_json::json!({
            "ink_mean": ink_mean,
            "ink_stddev": ink_std,
            "ink_p10": ink_p10,
            "ink_p90": ink_p90,
            "all_ink_mean": all_ink_mean,
            "all_ink_std": all_ink_std,
            "kana_ink_mean": (!kana_inks.is_empty()).then(|| mean(&kana_inks)),
            "latin_ink_mean": (!latin_inks.is_empty()).then(|| mean(&latin_inks)),
            "light_ink_mean": (!light_inks.is_empty()).then(|| mean(&light_inks)),
            "medium_ink_mean": (!med_inks.is_empty()).then(|| mean(&med_inks)),
            "dense_ink_mean": (!dense_inks.is_empty()).then(|| mean(&dense_inks)),
            "dense_to_light_ink_ratio": dense_to_light,
            "kana_to_kanji_ink_ratio": kana_to_kanji,
            "bbox_w_stddev": bw_std,
            "bbox_h_stddev": bh_std,
            "centroid_x_stddev_kage": cx_std,
            "centroid_y_stddev_kage": cy_std,
        }),
    };

    // Axis 4: Family & Component Consistency
    let reuse_count = measurements
        .iter()
        .filter(|g| g.component_count > 0)
        .count();
    let reuse_rate = reuse_count as f64 / n_f;
    let bw_mean = mean(&bws).max(1e-6);
    let bh_mean = mean(&bhs).max(1e-6);
    let box_cv = 0.5 * ((bw_std / bw_mean) + (bh_std / bh_mean));

    let (w_mono_ok, w_total, vf_compat_ok, vf_total) = if let Some(ref ws) = weight_summary {
        (
            ws["monotonic_ok"].as_u64().unwrap_or(0) as usize,
            ws["checked"].as_u64().unwrap_or(0) as usize,
            ws["vf_compatible"].as_u64().unwrap_or(0) as usize,
            ws["checked"].as_u64().unwrap_or(0) as usize,
        )
    } else {
        (0, 0, 0, 0)
    };
    let weight_bonus_pen = if w_total > 0 {
        let mono_rate = w_mono_ok as f64 / w_total as f64;
        let vf_rate = vf_compat_ok as f64 / vf_total.max(1) as f64;
        30.0 * (1.0 - mono_rate) + 20.0 * (1.0 - vf_rate)
    } else {
        0.0
    };
    let consistency_score = clamp_score(100.0 - 80.0 * (box_cv - 0.08).max(0.0) - weight_bonus_pen);
    let axis_consistency = AxisScore {
        id: "consistency".to_string(),
        name: "Family & Component Consistency".to_string(),
        score: Some(consistency_score),
        summary: format!(
            "box_cv={box_cv:.3}, reuse={:.1}%{}",
            reuse_rate * 100.0,
            if w_total > 0 {
                format!(", weight_mono={w_mono_ok}/{w_total}, vf_compat={vf_compat_ok}/{vf_total}")
            } else {
                String::new()
            }
        ),
        metrics: serde_json::json!({
            "bbox_cv": box_cv,
            "all_box_cv": all_box_cv,
            "component_reuse_glyphs": reuse_count,
            "component_reuse_rate": reuse_rate,
            "weights": weight_summary,
        }),
    };

    // Axis 5: Typesetting, Yakumono, Latin & IVS
    let yakumono_glyphs: Vec<&GlyphMeasurement> = measurements
        .iter()
        .filter(|g| g.codepoint.is_some_and(is_yakumono_char))
        .collect();
    let yakumono_ok = yakumono_glyphs
        .iter()
        .filter(|g| {
            let [x0, y0, x1, y1] = g.bbox;
            g.ink_128 > 0.002 && x1 > x0 && y1 > y0 && x0 >= -5.0 && x1 <= 205.0
        })
        .count();
    let latin_glyphs: Vec<&GlyphMeasurement> = measurements
        .iter()
        .filter(|g| {
            g.codepoint
                .is_some_and(|ch| ch.is_ascii_alphanumeric() || ch.is_ascii_punctuation())
        })
        .collect();
    let latin_baseline_std = {
        let ys: Vec<f64> = latin_glyphs
            .iter()
            .filter(|g| g.codepoint.is_some_and(|ch| ch.is_ascii_uppercase()))
            .map(|g| g.bbox[3])
            .collect();
        stddev(&ys, mean(&ys))
    };
    let mut ts_penalty = 0.0;
    if !yakumono_glyphs.is_empty() {
        let bad = yakumono_glyphs.len() - yakumono_ok;
        ts_penalty += 40.0 * (bad as f64 / yakumono_glyphs.len() as f64);
    }
    if !latin_glyphs.is_empty() {
        ts_penalty += (latin_baseline_std - 4.0).max(0.0) * 2.5;
    }
    if let Some(ref ft) = font_tables {
        if ft.draw_errors > 0 {
            ts_penalty += 35.0;
        }
        if ft.hinted_errors > 0 {
            ts_penalty += 25.0;
        }
        if !ft.has_gpos {
            ts_penalty += 5.0;
        }
        if !ft.has_gsub_vert {
            ts_penalty += 5.0;
        }
    }
    let typesetting_score = clamp_score(100.0 - ts_penalty);
    let axis_typesetting = AxisScore {
        id: "typesetting".to_string(),
        name: "Typesetting, Yakumono, Latin & IVS".to_string(),
        score: Some(typesetting_score),
        summary: format!(
            "yakumono={yakumono_ok}/{}, latin={}{}",
            yakumono_glyphs.len(),
            latin_glyphs.len(),
            font_tables
                .as_ref()
                .map(|ft| format!(
                    ", sfnt(draw_err={}, hint_err={}, gpos={}, vert={}, vorg={})",
                    ft.draw_errors, ft.hinted_errors, ft.has_gpos, ft.has_gsub_vert, ft.has_vorg
                ))
                .unwrap_or_default()
        ),
        metrics: serde_json::json!({
            "yakumono_count": yakumono_glyphs.len(),
            "yakumono_ok": yakumono_ok,
            "latin_count": latin_glyphs.len(),
            "latin_uppercase_baseline_stddev": latin_baseline_std,
            "font_tables": font_tables,
        }),
    };

    // Axis 6: Outline & Engineering Hygiene
    let non_finite_glyphs = measurements
        .iter()
        .filter(|g| g.non_finite_coords > 0)
        .count();
    let open_subpath_glyphs = measurements.iter().filter(|g| g.open_subpaths > 0).count();
    let tiny_seg_total: usize = measurements.iter().map(|g| g.tiny_segments).sum();
    let acute_total: usize = measurements.iter().map(|g| g.acute_reversals).sum();
    let total_commands: usize = measurements.iter().map(|g| g.commands).sum();
    let total_contours: usize = measurements.iter().map(|g| g.contours).sum();
    let hygiene_score = if n == 0 {
        0.0
    } else {
        let fatal_rate = (non_finite_glyphs + open_subpath_glyphs) as f64 / n_f;
        let spike_rate = acute_total as f64 / n_f;
        let tiny_rate = tiny_seg_total as f64 / (n_f * 10.0);
        clamp_score(100.0 - 400.0 * fatal_rate - 12.0 * spike_rate - 8.0 * tiny_rate)
    };
    let axis_hygiene = AxisScore {
        id: "outline_hygiene".to_string(),
        name: "Outline & Engineering Hygiene".to_string(),
        score: Some(hygiene_score),
        summary: format!(
            "non_finite={non_finite_glyphs}, open={open_subpath_glyphs}, spikes={acute_total}, tiny_seg={tiny_seg_total}"
        ),
        metrics: serde_json::json!({
            "non_finite_glyphs": non_finite_glyphs,
            "open_subpath_glyphs": open_subpath_glyphs,
            "acute_reversals_total": acute_total,
            "tiny_segments_total": tiny_seg_total,
            "mean_contours": total_contours as f64 / n_f,
            "mean_commands": total_commands as f64 / n_f,
        }),
    };

    // Axis 7: KAGE Craftsmanship (KAGE mode only; None in --font mode)
    let axis_craft = if include_kage_craft && n > 0 {
        let c22_glyphs = measurements.iter().filter(|g| g.curve_start_22 > 0).count();
        let tiny_kage_glyphs = measurements
            .iter()
            .filter(|g| g.tiny_kage_strokes > 0)
            .count();
        let box_xfm_glyphs = measurements
            .iter()
            .filter(|g| g.used_box_transform)
            .count();
        let trunc_glyphs = measurements.iter().filter(|g| g.depth_truncated).count();
        let p0_glyphs = measurements
            .iter()
            .filter(|g| g.naturalness.p0_count > 0)
            .count();
        let p1_glyphs = measurements
            .iter()
            .filter(|g| g.naturalness.p1_count > 0)
            .count();
        let interior_uroko_glyphs = measurements
            .iter()
            .filter(|g| g.naturalness.interior_uroko > 0)
            .count();
        let buried_patch_glyphs = measurements
            .iter()
            .filter(|g| g.naturalness.buried_patches > 0)
            .count();
        let reversed_stroke_glyphs = measurements
            .iter()
            .filter(|g| g.naturalness.reversed_strokes > 0)
            .count();
        let mean_nat_score = measurements
            .iter()
            .map(|g| f64::from(g.naturalness.naturalness_score))
            .sum::<f64>()
            / n_f;
        let p0_rate = p0_glyphs as f64 / n_f;
        let c22_rate = c22_glyphs as f64 / n_f;
        let tiny_rate = tiny_kage_glyphs as f64 / n_f;
        let trunc_rate = trunc_glyphs as f64 / n_f;
        let craft_score = clamp_score(
            82.0 + 18.0 * reuse_rate
                - 55.0 * p0_rate
                - 12.0 * (p1_glyphs as f64 / n_f)
                - 15.0 * c22_rate
                - 10.0 * tiny_rate
                - 300.0 * trunc_rate,
        );
        AxisScore {
            id: "kage_craft".to_string(),
            name: "KAGE Craftsmanship".to_string(),
            score: Some(craft_score),
            summary: format!(
                "nat={mean_nat_score:.2}, p0={p0_glyphs}/{n} ({:.1}%), uroko={interior_uroko_glyphs}, patch={buried_patch_glyphs}, rev={reversed_stroke_glyphs}, reuse={:.1}%, curve22={c22_glyphs}, tiny={tiny_kage_glyphs}",
                p0_rate * 100.0,
                reuse_rate * 100.0
            ),
            metrics: serde_json::json!({
                "component_reuse_rate": reuse_rate,
                "p0_defect_glyphs": p0_glyphs,
                "p0_defect_rate": p0_rate,
                "p1_defect_glyphs": p1_glyphs,
                "interior_uroko_glyphs": interior_uroko_glyphs,
                "buried_patch_glyphs": buried_patch_glyphs,
                "reversed_stroke_glyphs": reversed_stroke_glyphs,
                "mean_naturalness_score": mean_nat_score,
                "curve_start_22_glyphs": c22_glyphs,
                "tiny_kage_stroke_glyphs": tiny_kage_glyphs,
                "box_transform_glyphs": box_xfm_glyphs,
                "depth_truncated_glyphs": trunc_glyphs,
            }),
        }
    } else {
        AxisScore {
            id: "kage_craft".to_string(),
            name: "KAGE Craftsmanship".to_string(),
            score: None,
            summary: "N/A (compiled font mode)".to_string(),
            metrics: serde_json::json!(null),
        }
    };

    let axes = vec![
        axis_structure,
        axis_legibility,
        axis_color,
        axis_consistency,
        axis_typesetting,
        axis_hygiene,
        axis_craft,
    ];

    let scored: Vec<f64> = axes.iter().filter_map(|a| a.score).collect();
    let overall_score = clamp_score(mean(&scored));

    measurements.sort_by(|a, b| {
        b.penalty
            .total_cmp(&a.penalty)
            .then_with(|| a.id.cmp(&b.id))
    });

    let worst_glyphs: Vec<GlyphIntrinsicIssue> = measurements
        .iter()
        .filter(|g| g.penalty > 0.0)
        .take(32)
        .map(|g| GlyphIntrinsicIssue {
            id: g.id.clone(),
            label: g.label.clone(),
            cohort: g.cohort.clone(),
            issues: g.issues.clone(),
            penalty: (g.penalty * 100.0).round() / 100.0,
        })
        .collect();

    let mut samples: Vec<(String, BezPath)> = Vec::new();
    let mut picked = BTreeSet::new();
    for g in measurements.iter().filter(|g| g.penalty > 0.0).take(24) {
        if picked.insert(g.id.clone()) {
            let tag = if let Some(first_issue) = g.issues.first() {
                format!("{} [{}]", g.label, first_issue)
            } else {
                g.label.clone()
            };
            samples.push((tag, g.path.clone()));
        }
    }
    let mut rep: Vec<&GlyphMeasurement> = measurements
        .iter()
        .filter(|g| !picked.contains(&g.id))
        .collect();
    rep.sort_by(|a, b| a.id.cmp(&b.id));
    for g in rep.into_iter().take(48usize.saturating_sub(samples.len())) {
        samples.push((g.label.clone(), g.path.clone()));
    }

    let style_name = match cfg.style {
        FontStyle::Mincho => "mincho",
        FontStyle::Gothic => "gothic",
        FontStyle::Wireframe => "wireframe",
    };

    let report = IntrinsicReport {
        schema_version: 1,
        mode: mode.to_string(),
        style: style_name.to_string(),
        target_count: n,
        overall_score,
        axes,
        font_tables,
        worst_glyphs,
    };
    (report, samples)
}

pub fn evaluate_kage_intrinsic(
    targets: &[IntrinsicTarget],
    cfg: &IntrinsicConfig,
) -> (IntrinsicReport, Vec<(String, BezPath)>) {
    let measurements: Vec<GlyphMeasurement> = targets
        .par_iter()
        .filter_map(|t| {
            let path = render_with_style(&t.expanded, cfg).ok()?;
            Some(measure_glyph_base(
                &t.id,
                &t.label,
                t.codepoint,
                &t.cohort,
                &t.expanded,
                t.component_count,
                t.kage.contains('.'),
                t.used_box_transform,
                t.missing_ref_count,
                t.depth_truncated,
                path,
            ))
        })
        .collect();

    let weight_summary = if cfg.check_weights {
        let mincho_renderer = match cfg.style {
            FontStyle::Mincho | FontStyle::Wireframe => Some(MinchoMasterRenderer::new(cfg.mincho)),
            FontStyle::Gothic => None,
        };
        let gothic_renderer = match cfg.style {
            FontStyle::Gothic => Some(GothicMasterRenderer::new(cfg.gothic)),
            FontStyle::Mincho | FontStyle::Wireframe => None,
        };
        let mut checked = 0usize;
        let mut monotonic_ok = 0usize;
        let mut vf_compatible = 0usize;
        let mut fallback_parts_total = 0usize;
        for t in targets.iter().take(64) {
            if t.expanded.is_empty() {
                continue;
            }
            let mm = if let Some(ref r) = mincho_renderer {
                r.render_masters(&t.expanded)
            } else {
                gothic_renderer
                    .as_ref()
                    .expect("gothic renderer")
                    .render_masters(&t.expanded)
            };
            let inks: Vec<f64> = mm
                .paths
                .iter()
                .map(|p| {
                    let m = rasterize_path_u8(p, 128);
                    mask_geometry_kage(&m, 128).0
                })
                .collect();
            checked += 1;
            if inks.len() == 4 && inks[0] < inks[1] && inks[1] < inks[2] && inks[2] < inks[3] {
                monotonic_ok += 1;
            }
            fallback_parts_total += mm.fallback_parts;
            if mm.fallback_parts == 0
                && mm.paths.len() == 4
                && paths_are_compatible(&mm.paths[0], &mm.paths[1])
                && paths_are_compatible(&mm.paths[1], &mm.paths[2])
                && paths_are_compatible(&mm.paths[2], &mm.paths[3])
            {
                vf_compatible += 1;
            }
        }
        Some(serde_json::json!({
            "checked": checked,
            "monotonic_ok": monotonic_ok,
            "vf_compatible": vf_compatible,
            "fallback_parts_total": fallback_parts_total,
        }))
    } else {
        None
    };

    aggregate_report("kage", cfg, measurements, None, weight_summary, true)
}

struct KageOutlinePen {
    path: BezPath,
    scale: f64,
    ascender: f64,
}

impl KageOutlinePen {
    #[inline]
    fn pt(&self, x: f32, y: f32) -> Point {
        Point::new(
            f64::from(x) * self.scale,
            (self.ascender - f64::from(y)) * self.scale,
        )
    }
}

impl OutlinePen for KageOutlinePen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.path.move_to(self.pt(x, y));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.path.line_to(self.pt(x, y));
    }
    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.path.quad_to(self.pt(cx0, cy0), self.pt(x, y));
    }
    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.path
            .curve_to(self.pt(cx0, cy0), self.pt(cx1, cy1), self.pt(x, y));
    }
    fn close(&mut self) {
        self.path.close_path();
    }
}

pub fn evaluate_font_intrinsic(
    font_bytes: &[u8],
    face_index: u32,
    cfg: &IntrinsicConfig,
    font_tables: Option<FontTableSummary>,
) -> Result<(IntrinsicReport, Vec<(String, BezPath)>), EvalError> {
    let font = skrifa::FontRef::from_index(font_bytes, face_index)
        .map_err(|e| EvalError::FontRead(e.to_string()))?;
    let head = skrifa::raw::TableProvider::head(&font)
        .map_err(|e| EvalError::FontRead(e.to_string()))?;
    let hhea = skrifa::raw::TableProvider::hhea(&font)
        .map_err(|e| EvalError::FontRead(e.to_string()))?;
    let upem = f64::from(head.units_per_em().max(1));
    let ascender = if let Ok(os2) = skrifa::raw::TableProvider::os2(&font) {
        let ta = f64::from(os2.s_typo_ascender());
        let td = f64::from(os2.s_typo_descender());
        if ta > 0.0 && (ta - td - upem).abs() <= upem * 0.05 {
            ta
        } else {
            f64::from(hhea.ascender().to_i16())
        }
    } else {
        f64::from(hhea.ascender().to_i16())
    };
    let scale = 200.0 / upem;

    let mut mapped: BTreeMap<u32, skrifa::GlyphId> = BTreeMap::new();
    for (cp, gid) in font.charmap().mappings() {
        mapped.entry(cp).or_insert(gid);
    }

    let mut cohort_buckets: BTreeMap<String, Vec<(u32, skrifa::GlyphId)>> = BTreeMap::new();
    for (cp, gid) in mapped {
        let Some(ch) = char::from_u32(cp) else {
            continue;
        };
        let cohort = classify_block(ch).to_string();
        cohort_buckets.entry(cohort).or_default().push((cp, gid));
    }

    let limit = cfg.max_glyphs.max(1);
    let mut selected: Vec<(u32, skrifa::GlyphId, String)> = Vec::new();
    let per_bucket = (limit / cohort_buckets.len().max(1)).max(1);
    for (cohort, list) in &cohort_buckets {
        let step = (list.len() / per_bucket).max(1);
        for &(cp, gid) in list.iter().step_by(step).take(per_bucket) {
            selected.push((cp, gid, cohort.clone()));
        }
    }
    if selected.len() < limit {
        let mut seen: BTreeSet<u32> = selected.iter().map(|&(cp, _, _)| cp).collect();
        for (cohort, list) in &cohort_buckets {
            for &(cp, gid) in list {
                if selected.len() >= limit {
                    break;
                }
                if seen.insert(cp) {
                    selected.push((cp, gid, cohort.clone()));
                }
            }
        }
    }
    selected.sort_by_key(|&(cp, _, _)| cp);
    selected.truncate(limit);

    let outlines = font.outline_glyphs();
    let mut measurements = Vec::with_capacity(selected.len());
    for (cp, gid, cohort) in selected {
        let ch = char::from_u32(cp);
        let id = format!("U+{cp:04X}");
        let label = ch.map(|c| format!("{id} {c}")).unwrap_or_else(|| id.clone());
        let mut pen = KageOutlinePen {
            path: BezPath::new(),
            scale,
            ascender,
        };
        if let Some(og) = outlines.get(gid) {
            let _ = og.draw(
                DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                &mut pen,
            );
        }
        measurements.push(measure_glyph_base(
            &id,
            &label,
            ch,
            &cohort,
            &[],
            0,
            false,
            false,
            0,
            false,
            pen.path,
        ));
    }

    Ok(aggregate_report("font", cfg, measurements, font_tables, None, false))
}

pub fn compare_intrinsic_reports(
    baseline: &IntrinsicReport,
    current: &IntrinsicReport,
    max_overall_drop: f64,
    max_axis_drop: f64,
) -> RegressionComparison {
    let delta_overall = ((current.overall_score - baseline.overall_score) * 100.0).round() / 100.0;
    let mut failures = Vec::new();
    if baseline.overall_score - current.overall_score > max_overall_drop {
        failures.push(format!(
            "overall_score dropped by {:.2} (baseline {:.2} -> current {:.2}, max allowed drop {:.2})",
            baseline.overall_score - current.overall_score,
            baseline.overall_score,
            current.overall_score,
            max_overall_drop
        ));
    }

    let base_map: BTreeMap<&str, &AxisScore> =
        baseline.axes.iter().map(|a| (a.id.as_str(), a)).collect();
    let mut axis_deltas = Vec::with_capacity(current.axes.len());
    for cur_ax in &current.axes {
        let base_score = base_map.get(cur_ax.id.as_str()).and_then(|a| a.score);
        let delta = match (base_score, cur_ax.score) {
            (Some(b), Some(c)) => {
                if b - c > max_axis_drop {
                    failures.push(format!(
                        "axis '{}' dropped by {:.2} (baseline {:.2} -> current {:.2}, max allowed drop {:.2})",
                        cur_ax.id,
                        b - c,
                        b,
                        c,
                        max_axis_drop
                    ));
                }
                Some(((c - b) * 100.0).round() / 100.0)
            }
            _ => None,
        };
        axis_deltas.push(AxisDelta {
            id: cur_ax.id.clone(),
            name: cur_ax.name.clone(),
            baseline: base_score,
            current: cur_ax.score,
            delta,
        });
    }

    RegressionComparison {
        baseline_overall: baseline.overall_score,
        current_overall: current.overall_score,
        delta_overall,
        axis_deltas,
        passed: failures.is_empty(),
        failures,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::{GlyphStore, MemoryGlyphStore, expand_glyph};

    fn make_target(id: &str, ch: Option<char>, cohort: &str, store: &MemoryGlyphStore) -> IntrinsicTarget {
        let kage = store.get(id).unwrap().to_string();
        let ex = expand_glyph(store, id, 12);
        IntrinsicTarget {
            id: id.to_string(),
            label: ch.map(|c| format!("{id} {c}")).unwrap_or_else(|| id.to_string()),
            codepoint: ch,
            cohort: cohort.to_string(),
            kage,
            expanded: ex.strokes,
            component_count: ex.ref_count,
            used_box_transform: ex.used_box_transform,
            missing_ref_count: ex.missing_refs.len(),
            depth_truncated: ex.truncated_depth,
        }
    }

    #[test]
    fn evaluates_all_seven_axes_and_weight_monotonicity() {
        let mut store = MemoryGlyphStore::new();
        // Box character 口 + Kanji 二 + Kana ー + Yakumono 。
        store.insert(
            "u53e3",
            "1:0:0:40:40:40:160$1:0:0:40:40:160:40$1:0:0:160:40:160:160$1:0:0:40:160:160:160",
        );
        store.insert("u4e8c", "1:0:0:35:65:165:65$1:0:0:25:145:175:145");
        store.insert("u30fc", "1:0:0:30:100:170:100");
        store.insert(
            "u3002",
            "1:0:0:45:150:75:150$1:0:0:45:150:45:175$1:0:0:75:150:75:175$1:0:0:45:175:75:175",
        );

        let targets = vec![
            make_target("u53e3", Some('口'), "CJK_URO", &store),
            make_target("u4e8c", Some('二'), "CJK_URO", &store),
            make_target("u30fc", Some('ー'), "Kana", &store),
            make_target("u3002", Some('。'), "CJK_Sym", &store),
        ];

        let cfg = IntrinsicConfig {
            check_weights: true,
            aperture_limit: 16,
            ..Default::default()
        };
        let (report, samples) = evaluate_kage_intrinsic(&targets, &cfg);
        assert_eq!(report.mode, "kage");
        assert_eq!(report.target_count, 4);
        assert_eq!(report.axes.len(), 7);
        assert!(report.overall_score > 60.0);
        for ax in &report.axes {
            assert!(ax.score.is_some(), "expected KAGE score for {}", ax.id);
        }
        let cons = report.axes.iter().find(|a| a.id == "consistency").unwrap();
        let w = &cons.metrics["weights"];
        assert_eq!(w["checked"], 4);
        assert_eq!(w["monotonic_ok"], 4);
        assert_eq!(w["vf_compatible"], 4);
        assert_eq!(w["fallback_parts_total"], 0);
        assert_eq!(samples.len(), 4);
    }

    #[test]
    fn evaluates_curved_kanji_and_kana_vf_compatibility_for_mincho_and_gothic() {
        let mut store = MemoryGlyphStore::new();
        // 心 (2:7:8 + 3:0:5 bend), 乙 (1 + 4 otsu bend), 力 (1 + 2 + 6 cubic), あ (calligraphic Kana)
        store.insert(
            "u5fc3",
            "2:7:8:38:80:37:131:15:146$3:0:5:68:63:68:173:148:173$2:7:8:74:19:105:32:118:60$2:7:8:149:79:176:101:182:134",
        );
        store.insert("u4e59", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
        store.insert(
            "u529b",
            "1:0:2:22:60:169:60$2:22:4:169:60:169:150:153:175$6:0:7:97:15:97:132:71:163:13:185",
        );
        store.insert(
            "u3042",
            "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
        );

        let targets = vec![
            make_target("u5fc3", Some('心'), "CJK_URO", &store),
            make_target("u4e59", Some('乙'), "CJK_URO", &store),
            make_target("u529b", Some('力'), "CJK_URO", &store),
            make_target("u3042", Some('あ'), "Kana", &store),
        ];

        for style in [FontStyle::Mincho, FontStyle::Gothic] {
            let cfg = IntrinsicConfig {
                style,
                check_weights: true,
                aperture_limit: 16,
                ..Default::default()
            };
            let (report, _) = evaluate_kage_intrinsic(&targets, &cfg);
            let cons = report.axes.iter().find(|a| a.id == "consistency").unwrap();
            let w = &cons.metrics["weights"];
            assert_eq!(w["checked"], targets.len() as u64, "{style:?}: checked mismatch");
            assert_eq!(
                w["vf_compatible"],
                targets.len() as u64,
                "{style:?}: vf_compatible mismatch: {w}"
            );
            assert_eq!(
                w["fallback_parts_total"], 0,
                "{style:?}: fallback_parts_total non-zero: {w}"
            );
            assert_eq!(
                w["monotonic_ok"],
                targets.len() as u64,
                "{style:?}: monotonic_ok mismatch: {w}"
            );
        }
    }

    #[test]
    fn compare_intrinsic_reports_catches_regressions_and_allows_small_noise() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:0:20:100:180:100");
        let targets = vec![make_target("u4e00", Some('一'), "CJK_URO", &store)];
        let (base, _) = evaluate_kage_intrinsic(&targets, &IntrinsicConfig::default());

        let same = compare_intrinsic_reports(&base, &base, 0.5, 1.5);
        assert!(same.passed);
        assert!(same.failures.is_empty());

        let mut degraded = base.clone();
        degraded.overall_score -= 1.0;
        degraded.axes[0].score = degraded.axes[0].score.map(|s| s - 2.0);
        let cmp = compare_intrinsic_reports(&base, &degraded, 0.5, 1.5);
        assert!(!cmp.passed);
        assert_eq!(cmp.failures.len(), 2);
    }

    #[test]
    fn per_cohort_color_and_consistency_ignore_latin_and_punct_outliers() {
        let mut store = MemoryGlyphStore::new();
        // Two uniform CJK square glyphs.
        store.insert("u53e3", "1:12:13:40:40:40:160$1:2:2:40:40:160:40$1:22:23:160:40:160:160$1:2:2:40:160:160:160");
        store.insert("u65e5", "1:12:13:40:40:40:160$1:2:2:40:40:160:40$1:22:23:160:40:160:160$1:2:2:40:100:160:100$1:2:2:40:160:160:160");
        // Narrow Latin 'i' and tiny punctuation '、' that previously inflated mixed variance.
        store.insert("u0069", "1:0:0:50:70:50:150");
        store.insert("u3001", "1:0:8:10:150:25:165");

        let cjk_only = vec![
            make_target("u53e3", Some('口'), "CJK_URO", &store),
            make_target("u65e5", Some('日'), "CJK_URO", &store),
        ];
        let mut mixed = cjk_only.clone();
        mixed.push(make_target("u0069", Some('i'), "Latin", &store));
        mixed.push(make_target("u3001", Some('、'), "Punct", &store));

        let cfg = IntrinsicConfig::default();
        let (r_cjk, _) = evaluate_kage_intrinsic(&cjk_only, &cfg);
        let (r_mix, _) = evaluate_kage_intrinsic(&mixed, &cfg);

        let c_cjk = r_cjk.axes.iter().find(|a| a.id == "color_balance").unwrap();
        let c_mix = r_mix.axes.iter().find(|a| a.id == "color_balance").unwrap();
        assert!((c_cjk.score.unwrap() - c_mix.score.unwrap()).abs() < 1e-6);
        assert!(c_mix.metrics["latin_ink_mean"].is_number());
        assert!(c_mix.metrics["all_ink_std"].as_f64().unwrap() > c_mix.metrics["ink_stddev"].as_f64().unwrap());

        let k_cjk = r_cjk.axes.iter().find(|a| a.id == "consistency").unwrap();
        let k_mix = r_mix.axes.iter().find(|a| a.id == "consistency").unwrap();
        assert!((k_cjk.score.unwrap() - k_mix.score.unwrap()).abs() < 1e-6);
        assert!(k_mix.metrics["all_box_cv"].as_f64().unwrap() > k_mix.metrics["bbox_cv"].as_f64().unwrap());
    }
}
