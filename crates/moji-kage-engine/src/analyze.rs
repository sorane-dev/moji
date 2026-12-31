use moji_kage_format::{ExpandedStroke, HeadShape, Point2, TailShape};

use crate::geometry::{is_horiz_delta, is_vert_delta};
use crate::params::{GothicParams, MinchoParams};

/// Style-agnostic density & topology compensation parameters passed to [`analyze_strokes_with_density`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DensityConfig {
    pub density_strength: f64,
    pub density_min_scale: f64,
    pub density_global_thresh: f64,
    pub modifier_thin_scale: f64,
    pub global_slope: f64,
    pub global_tau: f64,
    pub chain_all_connect_starts: bool,
    pub kana_chain_all_connect: bool,
    pub sparse_boost: f64,
}

impl DensityConfig {
    pub const fn from_mincho(p: &MinchoParams) -> Self {
        Self {
            density_strength: p.density_strength,
            density_min_scale: p.density_min_scale,
            density_global_thresh: p.density_global_thresh,
            modifier_thin_scale: p.modifier_thin_scale,
            global_slope: 0.015,
            global_tau: p.density_global_tau,
            chain_all_connect_starts: false,
            kana_chain_all_connect: p.kana_chain_smooth > 0.0,
            sparse_boost: p.sparse_boost,
        }
    }

    pub const fn from_gothic(p: &GothicParams) -> Self {
        Self {
            density_strength: p.density_strength,
            density_min_scale: p.density_min_scale,
            density_global_thresh: p.density_global_thresh,
            modifier_thin_scale: p.modifier_thin_scale,
            global_slope: 0.030,
            global_tau: p.density_global_tau,
            chain_all_connect_starts: true,
            kana_chain_all_connect: true,
            sparse_boost: 0.0,
        }
    }
}

/// Glyph-level stroke topology summary derived purely from expanded stroke geometry.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct GlyphTopology {
    /// True when strokes match GlyphWiki's calligraphic Kana KAGE idiom
    /// (chained `2/6:7/32:7/8` brush curves without structural Kanji framing).
    pub is_calligraphic_kana: bool,
    /// True when `is_calligraphic_kana` and at least one core stroke (`head.raw < 1000`) is a `CubicCurve`.
    pub has_kana_cubic: bool,
    /// True when `is_calligraphic_kana` and a top-right dakuten (`゛`) or handakuten (`゜`)
    /// mark is detected purely from stroke geometry.
    pub has_kana_dakuten: bool,
    /// Raw centerline bounding box `[x0, y0, x1, y1]` in KAGE 200x200 space.
    pub bbox: [f64; 4],
    /// Non-dakuten centerline bounding box `[x0, y0, x1, y1]` in KAGE 200x200 space.
    pub base_bbox: [f64; 4],
    /// Effective stroke count excluding Mincho Kana ornaments.
    pub effective_stroke_count: usize,
}

impl GlyphTopology {
    /// True when the glyph matches calligraphic Kana idioms AND occupies a
    /// fullwidth bounding box (`base_bbox[2] > 112.0`), excluding halfwidth
    /// ASCII / Latin / digits (whose curved `2`/`6`/`7` strokes live in x <= 105).
    #[inline]
    pub fn is_fullwidth_kana(&self) -> bool {
        self.is_calligraphic_kana && self.base_bbox[2] > 112.0
    }

    /// True when the glyph matches calligraphic Kana idioms inside a halfwidth box
    /// (`base_bbox[2] <= 112.0`), covering Halfwidth Katakana.
    #[inline]
    pub fn is_halfwidth_kana(&self) -> bool {
        self.is_calligraphic_kana && self.base_bbox[2] <= 112.0
    }

    /// True when the glyph occupies a halfwidth ASCII/Latin-like box (`x <= 108`)
    /// and is not a fullwidth calligraphic Kana glyph.
    #[inline]
    pub fn is_halfwidth_latin_like(&self) -> bool {
        !self.is_fullwidth_kana()
            && self.base_bbox[0] >= -2.0
            && self.base_bbox[2] <= 108.0
            && (self.base_bbox[3] - self.base_bbox[1]) >= 45.0
    }
}

#[derive(Debug, Clone)]
pub struct AnalyzedStroke<'a> {
    pub stroke: &'a ExpandedStroke,
    pub scale_h: f64,
    pub scale_v: f64,
    pub uroko_scale: f64,
    pub modifier_scale: f64,
    pub hook_clearance_scale: f64,
    pub dot_clearance_scale: f64,
    pub dot_start_trim: f64,
    pub horiz_left_ext_scale: f64,
    pub dot_tail_chained: bool,
    pub sweep_tail_joined: bool,
    pub is_calligraphic_kana: bool,
    pub is_cursive_kana: bool,
    pub is_duplicate_curve: bool,
    pub is_kana_ornament: bool,
    pub is_kana_dakuten: bool,
    pub glyph_topology: GlyphTopology,
}

#[derive(Debug, Clone, Copy)]
struct BBox {
    x0: f64,
    x1: f64,
    y0: f64,
    y1: f64,
    is_horiz: bool,
    is_vert: bool,
}

fn stroke_bbox(stroke: &ExpandedStroke) -> BBox {
    let pts = stroke.all_points();
    let mut x0 = f64::INFINITY;
    let mut x1 = f64::NEG_INFINITY;
    let mut y0 = f64::INFINITY;
    let mut y1 = f64::NEG_INFINITY;
    for p in pts {
        x0 = x0.min(p.x);
        x1 = x1.max(p.x);
        y0 = y0.min(p.y);
        y1 = y1.max(p.y);
    }
    let s = stroke.start_point();
    let e = stroke.end_point();
    let dx = (e.x - s.x).abs();
    let dy = (e.y - s.y).abs();
    let is_straight = matches!(stroke, ExpandedStroke::Straight { .. });
    let is_horiz = is_straight && is_horiz_delta(dx, dy);
    let is_vert = is_straight && is_vert_delta(dx, dy);
    BBox {
        x0,
        x1,
        y0,
        y1,
        is_horiz,
        is_vert,
    }
}

#[inline]
fn dist_p2(a: Point2, b: Point2) -> f64 {
    (a.x - b.x).hypot(a.y - b.y)
}

fn stroke_polyline_len(stroke: &ExpandedStroke) -> f64 {
    let pts = stroke.all_points();
    pts.windows(2).map(|w| dist_p2(w[0], w[1])).sum()
}

fn detect_calligraphic_kana(strokes: &[ExpandedStroke]) -> bool {
    let mut core_count = 0usize;
    let mut n_bend = 0usize;
    let mut n_conn_bend = 0usize;
    let mut n_otsu_vsweep = 0usize;
    let mut n_brush = 0usize;
    let mut n_cvc = 0usize;
    let mut n_dot_stop = 0usize;
    let mut n_sob = 0usize;
    let mut min_len = f64::INFINITY;

    for s in strokes {
        let head = s.head();
        if head.raw >= 1000 {
            continue;
        }
        core_count += 1;
        min_len = min_len.min(stroke_polyline_len(s));

        let hs = head.head_shape();
        let ts = s.tail().tail_shape();
        match s {
            ExpandedStroke::Bend { .. } => {
                n_bend += 1;
                if matches!(hs, HeadShape::ConnectVert | HeadShape::ThinConnect) {
                    n_conn_bend += 1;
                }
            }
            ExpandedStroke::OtsuCurve { .. } | ExpandedStroke::VertSweep { .. } => {
                n_otsu_vsweep += 1;
            }
            ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. } => {
                if matches!(hs, HeadShape::ThinStart | HeadShape::ConnectVert)
                    && matches!(ts, TailShape::SweepSharp | TailShape::DotStop)
                {
                    n_brush += 1;
                }
                if hs == HeadShape::ConnectVert {
                    n_cvc += 1;
                }
                if ts == TailShape::DotStop {
                    n_dot_stop += 1;
                }
            }
            ExpandedStroke::Straight { .. } => {
                if matches!(
                    hs,
                    HeadShape::Open
                        | HeadShape::ConnectHoriz
                        | HeadShape::CornerTopLeft
                        | HeadShape::CornerTopRight
                ) && matches!(
                    ts,
                    TailShape::Open
                        | TailShape::ConnectHoriz
                        | TailShape::ConnectVert
                        | TailShape::CornerBottomLeft
                        | TailShape::CornerBottomRight
                        | TailShape::CornerBottomRightAlt
                ) {
                    n_sob += 1;
                }
            }
            ExpandedStroke::FillShape { .. } => {
                core_count = core_count.saturating_sub(1);
            }
        }
    }

    if core_count == 0 {
        return false;
    }

    let sob_ok = n_sob == 0 || (n_sob == 1 && n_brush >= 5);
    let brush_ok = (n_brush * 2 >= core_count)
        && (n_cvc >= 1 || (core_count == 3 && n_brush == 3 && min_len >= 65.0));
    let bend_ok = n_otsu_vsweep == 0
        && (n_bend == 0
            || (n_bend == 1 && n_conn_bend == 1 && n_sob == 0 && n_dot_stop >= 2 && n_brush >= 4));

    bend_ok && n_dot_stop >= 1 && sob_ok && brush_ok
}

fn point_to_segment_dist(p: Point2, a: Point2, b: Point2) -> (f64, f64) {
    let vx = b.x - a.x;
    let vy = b.y - a.y;
    let len2 = vx * vx + vy * vy;
    if len2 < 1e-6 {
        return (((p.x - a.x).powi(2) + (p.y - a.y).powi(2)).sqrt(), 0.0);
    }
    let t = (((p.x - a.x) * vx + (p.y - a.y) * vy) / len2).clamp(0.0, 1.0);
    let qx = a.x + t * vx;
    let qy = a.y + t * vy;
    (((p.x - qx).powi(2) + (p.y - qy).powi(2)).sqrt(), t)
}

fn clearance_dist_to_stroke(p: Point2, other: &ExpandedStroke) -> f64 {
    match other {
        ExpandedStroke::Straight { p1, p2, .. } => point_to_segment_dist(p, *p1, *p2).0,
        ExpandedStroke::Bend { p1, p2, p3, .. } | ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
            point_to_segment_dist(p, *p1, *p2)
                .0
                .min(point_to_segment_dist(p, *p2, *p3).0)
        }
        ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
            let eval = |t: f64| {
                let mt = 1.0 - t;
                Point2::new(
                    mt * mt * p1.x + 2.0 * mt * t * p2.x + t * t * p3.x,
                    mt * mt * p1.y + 2.0 * mt * t * p2.y + t * t * p3.y,
                )
            };
            let mut best = f64::INFINITY;
            let mut prev = *p1;
            for k in 1..=8 {
                let next = eval(k as f64 / 8.0);
                best = best.min(point_to_segment_dist(p, prev, next).0);
                prev = next;
            }
            best
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            let eval = |t: f64| {
                let mt = 1.0 - t;
                let mt2 = mt * mt;
                let t2 = t * t;
                Point2::new(
                    mt2 * mt * p1.x
                        + 3.0 * mt2 * t * p2.x
                        + 3.0 * mt * t2 * p3.x
                        + t2 * t * p4.x,
                    mt2 * mt * p1.y
                        + 3.0 * mt2 * t * p2.y
                        + 3.0 * mt * t2 * p3.y
                        + t2 * t * p4.y,
                )
            };
            let mut best = f64::INFINITY;
            let mut prev = *p1;
            for k in 1..=8 {
                let next = eval(k as f64 / 8.0);
                best = best.min(point_to_segment_dist(p, prev, next).0);
                prev = next;
            }
            best
        }
        ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
            let mut best = point_to_segment_dist(p, *p1, *p2).0;
            let eval = |t: f64| {
                let mt = 1.0 - t;
                Point2::new(
                    mt * mt * p2.x + 2.0 * mt * t * p3.x + t * t * p4.x,
                    mt * mt * p2.y + 2.0 * mt * t * p3.y + t * t * p4.y,
                )
            };
            let mut prev = *p2;
            for k in 1..=6 {
                let next = eval(k as f64 / 6.0);
                best = best.min(point_to_segment_dist(p, prev, next).0);
                prev = next;
            }
            best
        }
        ExpandedStroke::FillShape { .. } => f64::INFINITY,
    }
}

fn eval_stroke_point(stroke: &ExpandedStroke, t: f64) -> Point2 {
    match stroke {
        ExpandedStroke::Straight { p1, p2, .. } => {
            Point2::new(p1.x + (p2.x - p1.x) * t, p1.y + (p2.y - p1.y) * t)
        }
        ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
            let mt = 1.0 - t;
            Point2::new(
                mt * mt * p1.x + 2.0 * mt * t * p2.x + t * t * p3.x,
                mt * mt * p1.y + 2.0 * mt * t * p2.y + t * t * p3.y,
            )
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            let mt = 1.0 - t;
            let mt2 = mt * mt;
            let t2 = t * t;
            Point2::new(
                mt2 * mt * p1.x + 3.0 * mt2 * t * p2.x + 3.0 * mt * t2 * p3.x + t2 * t * p4.x,
                mt2 * mt * p1.y + 3.0 * mt2 * t * p2.y + 3.0 * mt * t2 * p3.y + t2 * t * p4.y,
            )
        }
        _ => stroke.start_point(),
    }
}

fn min_gap_above_in_x_band(other: &ExpandedStroke, x0: f64, x1: f64, ref_y: f64) -> f64 {
    let mut min_gap = f64::INFINITY;
    let mut check_seg = |a: Point2, b: Point2| {
        if a.x.max(b.x) < x0 || a.x.min(b.x) > x1 {
            return;
        }
        let dx = b.x - a.x;
        let (t0, t1) = if dx.abs() < 1e-6 {
            (0.0, 1.0)
        } else {
            let s0 = ((x0 - a.x) / dx).clamp(0.0, 1.0);
            let s1 = ((x1 - a.x) / dx).clamp(0.0, 1.0);
            (s0.min(s1), s0.max(s1))
        };
        for s in [t0, 0.5 * (t0 + t1), t1] {
            let y = a.y + (b.y - a.y) * s;
            if y < ref_y - 1.0 {
                min_gap = min_gap.min(ref_y - y);
            }
        }
    };
    match other {
        ExpandedStroke::Straight { p1, p2, .. } => check_seg(*p1, *p2),
        ExpandedStroke::Bend { p1, p2, p3, .. } | ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
            check_seg(*p1, *p2);
            check_seg(*p2, *p3);
        }
        ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
            let mut prev = *p1;
            for k in 1..=8 {
                let t = k as f64 / 8.0;
                let mt = 1.0 - t;
                let next = Point2::new(
                    mt * mt * p1.x + 2.0 * mt * t * p2.x + t * t * p3.x,
                    mt * mt * p1.y + 2.0 * mt * t * p2.y + t * t * p3.y,
                );
                check_seg(prev, next);
                prev = next;
            }
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            let mut prev = *p1;
            for k in 1..=8 {
                let t = k as f64 / 8.0;
                let mt = 1.0 - t;
                let mt2 = mt * mt;
                let t2 = t * t;
                let next = Point2::new(
                    mt2 * mt * p1.x + 3.0 * mt2 * t * p2.x + 3.0 * mt * t2 * p3.x + t2 * t * p4.x,
                    mt2 * mt * p1.y + 3.0 * mt2 * t * p2.y + 3.0 * mt * t2 * p3.y + t2 * t * p4.y,
                );
                check_seg(prev, next);
                prev = next;
            }
        }
        ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
            check_seg(*p1, *p2);
            let mut prev = *p2;
            for k in 1..=6 {
                let t = k as f64 / 6.0;
                let mt = 1.0 - t;
                let next = Point2::new(
                    mt * mt * p2.x + 2.0 * mt * t * p3.x + t * t * p4.x,
                    mt * mt * p2.y + 2.0 * mt * t * p3.y + t * t * p4.y,
                );
                check_seg(prev, next);
                prev = next;
            }
        }
        ExpandedStroke::FillShape { .. } => {}
    }
    min_gap
}

fn min_dist_to_other_strokes(
    idx: usize,
    p: Point2,
    strokes: &[ExpandedStroke],
    skip: &[bool],
) -> f64 {
    let mut best = f64::INFINITY;
    for (j, other) in strokes.iter().enumerate() {
        if j == idx || skip[j] {
            continue;
        }
        let pts = other.all_points();
        for w in pts.windows(2) {
            best = best.min(point_to_segment_dist(p, w[0], w[1]).0);
        }
        match other {
            ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
                for t in [0.25_f64, 0.5, 0.75] {
                    let mt = 1.0 - t;
                    let qx = mt * mt * p1.x + 2.0 * mt * t * p2.x + t * t * p3.x;
                    let qy = mt * mt * p1.y + 2.0 * mt * t * p2.y + t * t * p3.y;
                    best = best.min((p.x - qx).hypot(p.y - qy));
                }
            }
            ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
                for t in [0.25_f64, 0.5, 0.75] {
                    let mt = 1.0 - t;
                    let mt2 = mt * mt;
                    let t2 = t * t;
                    let qx = mt2 * mt * p1.x
                        + 3.0 * mt2 * t * p2.x
                        + 3.0 * mt * t2 * p3.x
                        + t2 * t * p4.x;
                    let qy = mt2 * mt * p1.y
                        + 3.0 * mt2 * t * p2.y
                        + 3.0 * mt * t2 * p3.y
                        + t2 * t * p4.y;
                    best = best.min((p.x - qx).hypot(p.y - qy));
                }
            }
            _ => {}
        }
    }
    best
}

/// Analyze stroke neighborhood density and junction proximity for Mincho optical compensation.
pub fn analyze_strokes<'a>(
    strokes: &'a [ExpandedStroke],
    params: &MinchoParams,
) -> Vec<AnalyzedStroke<'a>> {
    analyze_strokes_with_density(strokes, &DensityConfig::from_mincho(params))
}

/// Style-agnostic neighborhood density and topology analyzer shared by Mincho and Gothic.
pub fn analyze_strokes_with_density<'a>(
    strokes: &'a [ExpandedStroke],
    cfg: &DensityConfig,
) -> Vec<AnalyzedStroke<'a>> {
    analyze_strokes_with_global_thin(strokes, cfg).0
}

/// Classify glyph-level stroke topology purely from expanded strokes without rendering.
pub fn classify_glyph_topology(strokes: &[ExpandedStroke]) -> GlyphTopology {
    let cfg = DensityConfig {
        density_strength: 0.0,
        density_min_scale: 1.0,
        density_global_thresh: 999.0,
        modifier_thin_scale: 1.0,
        global_slope: 0.0,
        global_tau: 1.0,
        chain_all_connect_starts: true,
        kana_chain_all_connect: true,
        sparse_boost: 0.0,
    };
    analyze_strokes_with_topology(strokes, &cfg).1
}

/// Same as [`analyze_strokes_with_density`], also returning the global stroke-count scaling factor.
pub fn analyze_strokes_with_global_thin<'a>(
    strokes: &'a [ExpandedStroke],
    cfg: &DensityConfig,
) -> (Vec<AnalyzedStroke<'a>>, f64) {
    let (out, _topo, global_thin) = analyze_strokes_with_topology(strokes, cfg);
    (out, global_thin)
}

/// Analyze stroke neighborhood density, Kana topology, and optical compensation, returning
/// per-stroke states, [`GlyphTopology`], and global stroke-count scaling factor.
pub fn analyze_strokes_with_topology<'a>(
    strokes: &'a [ExpandedStroke],
    cfg: &DensityConfig,
) -> (Vec<AnalyzedStroke<'a>>, GlyphTopology, f64) {
    analyze_strokes_with_topology_and_thin_override(strokes, cfg, None)
}

/// Same as [`analyze_strokes_with_topology`], optionally overriding the computed `global_thin`
/// stroke-count scaling factor (used when synthesizing reusable component `DENS` masters).
pub fn analyze_strokes_with_topology_and_thin_override<'a>(
    strokes: &'a [ExpandedStroke],
    cfg: &DensityConfig,
    global_thin_override: Option<f64>,
) -> (Vec<AnalyzedStroke<'a>>, GlyphTopology, f64) {
    let n = strokes.len();
    let boxes: Vec<BBox> = strokes.iter().map(stroke_bbox).collect();

    let mut bbox = [0.0_f64; 4];
    if !boxes.is_empty() {
        let mut gx0 = f64::INFINITY;
        let mut gy0 = f64::INFINITY;
        let mut gx1 = f64::NEG_INFINITY;
        let mut gy1 = f64::NEG_INFINITY;
        for b in &boxes {
            gx0 = gx0.min(b.x0);
            gy0 = gy0.min(b.y0);
            gx1 = gx1.max(b.x1);
            gy1 = gy1.max(b.y1);
        }
        if gx0.is_finite() && gy0.is_finite() && gx1.is_finite() && gy1.is_finite() {
            bbox = [gx0, gy0, gx1, gy1];
        }
    }

    let is_calligraphic_kana = detect_calligraphic_kana(strokes);
    let has_kana_cubic = is_calligraphic_kana
        && strokes
            .iter()
            .any(|s| s.head().raw < 1000 && matches!(s, ExpandedStroke::CubicCurve { .. }));

    let thin_connect_starts: Vec<(usize, Point2)> = strokes
        .iter()
        .enumerate()
        .filter(|(_, s)| {
            let h = s.head().head_shape();
            if cfg.chain_all_connect_starts {
                matches!(h, HeadShape::ConnectVert | HeadShape::ThinConnect)
            } else if is_calligraphic_kana && cfg.kana_chain_all_connect {
                matches!(
                    s,
                    ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
                ) && matches!(h, HeadShape::ConnectVert | HeadShape::ThinConnect)
            } else {
                h == HeadShape::ConnectVert && s.tail().tail_shape() == TailShape::DotStop
            }
        })
        .map(|(idx, s)| (idx, s.start_point()))
        .collect();

    let mut dot_tail_chained = vec![false; n];
    if !thin_connect_starts.is_empty() {
        for (i, stroke) in strokes.iter().enumerate() {
            if stroke.tail().tail_shape() == TailShape::DotStop {
                let end_pt = stroke.end_point();
                dot_tail_chained[i] = thin_connect_starts
                    .iter()
                    .any(|&(j, sp)| j != i && dist_p2(sp, end_pt) <= 10.0);
            }
        }
    }

    let mut is_duplicate_curve = vec![false; n];
    for i in 0..n {
        if is_duplicate_curve[i] {
            continue;
        }
        for j in (i + 1)..n {
            if is_duplicate_curve[j] {
                continue;
            }
            let dup = match (&strokes[i], &strokes[j]) {
                (
                    ExpandedStroke::QuadCurve {
                        p1: a1,
                        p2: a2,
                        p3: a3,
                        ..
                    },
                    ExpandedStroke::QuadCurve {
                        p1: b1,
                        p2: b2,
                        p3: b3,
                        ..
                    },
                ) => {
                    dist_p2(*a1, *b1) <= 12.0
                        && dist_p2(*a3, *b3) <= 12.0
                        && dist_p2(*a2, *b2) <= 16.0
                }
                (
                    ExpandedStroke::CubicCurve {
                        p1: a1,
                        p2: a2,
                        p3: a3,
                        p4: a4,
                        ..
                    },
                    ExpandedStroke::CubicCurve {
                        p1: b1,
                        p2: b2,
                        p3: b3,
                        p4: b4,
                        ..
                    },
                ) => {
                    dist_p2(*a1, *b1) <= 12.0
                        && dist_p2(*a4, *b4) <= 12.0
                        && dist_p2(*a2, *b2) <= 16.0
                        && dist_p2(*a3, *b3) <= 16.0
                }
                _ => false,
            };
            if dup {
                is_duplicate_curve[j] = true;
            }
        }
    }

    let mut is_kana_dakuten = vec![false; n];
    let mut has_kana_dakuten = false;
    if is_calligraphic_kana {
        let mut dot_cands: Vec<(usize, Point2, f64, f64)> = Vec::new();
        let mut circle_cands: Vec<usize> = Vec::new();
        for (i, stroke) in strokes.iter().enumerate() {
            match stroke {
                ExpandedStroke::QuadCurve {
                    head, tail, p1, p3, ..
                } if head.raw < 1000
                    && head.head_shape() == HeadShape::ThinStart
                    && tail.tail_shape() == TailShape::DotStop
                    && !dot_tail_chained[i] =>
                {
                    let dx = p3.x - p1.x;
                    let dy = p3.y - p1.y;
                    if p1.x >= 110.0
                        && p1.y <= 65.0
                        && (10.0..=45.0).contains(&dx)
                        && (12.0..=45.0).contains(&dy)
                    {
                        let l = dx.hypot(dy).max(1e-6);
                        dot_cands.push((i, *p1, dx / l, dy / l));
                    }
                }
                ExpandedStroke::CubicCurve { head, p1, .. }
                    if head.raw == 4032 && p1.x >= 120.0 && p1.y <= 70.0 =>
                {
                    circle_cands.push(i);
                }
                _ => {}
            }
        }
        for a_idx in 0..dot_cands.len() {
            for b_idx in (a_idx + 1)..dot_cands.len() {
                let (ia, pa, ux_a, uy_a) = dot_cands[a_idx];
                let (ib, pb, ux_b, uy_b) = dot_cands[b_idx];
                let sep = dist_p2(pa, pb);
                let align = ux_a * ux_b + uy_a * uy_b;
                if (10.0..=40.0).contains(&sep) && align > 0.5 {
                    is_kana_dakuten[ia] = true;
                    is_kana_dakuten[ib] = true;
                    has_kana_dakuten = true;
                }
            }
        }
        if circle_cands.len() >= 4 {
            for idx in circle_cands {
                is_kana_dakuten[idx] = true;
            }
            has_kana_dakuten = true;
        }
    }

    let mut is_kana_ornament = vec![false; n];
    if is_calligraphic_kana {
        let horiz_bar_tails: Vec<Point2> = strokes
            .iter()
            .filter_map(|s| match s {
                ExpandedStroke::QuadCurve {
                    head, tail, p1, p3, ..
                } if head.head_shape() == HeadShape::ConnectVert
                    && tail.tail_shape() == TailShape::SweepSharp
                    && (p3.x - p1.x).abs() > 1.75 * (p3.y - p1.y).abs() =>
                {
                    Some(*p3)
                }
                _ => None,
            })
            .collect();

        let is_hw = bbox[2] <= 112.0;
        let hw_ok = !is_hw || !horiz_bar_tails.is_empty();
        let max_len_a = if is_hw { 36.0 } else { 42.0 };
        let min_dist_a = if is_hw { 6.0 } else { 12.0 };
        let min_dx_b = if is_hw { 4.0 } else { 8.0 };
        let max_tail_dist_b = if is_hw { 18.0 } else { 24.0 };

        let no_skip = vec![false; n];
        if hw_ok {
            for (i, stroke) in strokes.iter().enumerate() {
                if is_kana_dakuten[i] || is_duplicate_curve[i] {
                    continue;
                }
                if let ExpandedStroke::QuadCurve {
                    head,
                    tail,
                    p1,
                    p2,
                    p3,
                    ..
                } = stroke
                    && head.raw < 1000
                    && head.head_shape() == HeadShape::ThinStart
                    && tail.tail_shape() == TailShape::DotStop
                {
                    let approx_len = dist_p2(*p1, *p2) + dist_p2(*p2, *p3);
                    let cond_a = approx_len < max_len_a
                        && dot_tail_chained[i]
                        && min_dist_to_other_strokes(i, *p1, strokes, &no_skip) >= min_dist_a;
                    let cond_b = approx_len < 44.0
                        && !dot_tail_chained[i]
                        && p3.x > p1.x + min_dx_b
                        && p2.y < p1.y.min(p3.y) - 2.0
                        && horiz_bar_tails
                            .iter()
                            .any(|tp| dist_p2(*p1, *tp) <= max_tail_dist_b);
                    if cond_a || cond_b {
                        is_kana_ornament[i] = true;
                    }
                }
            }
        }
    }

    let mut base_bbox = bbox;
    if has_kana_dakuten {
        let mut bx0 = f64::INFINITY;
        let mut by0 = f64::INFINITY;
        let mut bx1 = f64::NEG_INFINITY;
        let mut by1 = f64::NEG_INFINITY;
        let mut any_base = false;
        for (i, b) in boxes.iter().enumerate() {
            if is_kana_dakuten[i] {
                continue;
            }
            bx0 = bx0.min(b.x0);
            by0 = by0.min(b.y0);
            bx1 = bx1.max(b.x1);
            by1 = by1.max(b.y1);
            any_base = true;
        }
        if any_base && bx0.is_finite() && by0.is_finite() && bx1.is_finite() && by1.is_finite() {
            base_bbox = [bx0, by0, bx1, by1];
        }
    }

    let effective_stroke_count = (0..n).filter(|&i| !is_kana_ornament[i]).count();
    let topo = GlyphTopology {
        is_calligraphic_kana,
        has_kana_cubic,
        has_kana_dakuten,
        bbox,
        base_bbox,
        effective_stroke_count,
    };

    let density_strokes = if cfg.chain_all_connect_starts {
        effective_stroke_count
    } else {
        n
    };
    let excess_strokes = (density_strokes as f64 - cfg.density_global_thresh).max(0.0);
    // Sub-linear saturation prevents 23-30+ stroke kanji from over-thinning while keeping
    // mid-density (11-15 stroke) weight and local crowding compensation intact.
    let effective_excess = excess_strokes / (1.0 + excess_strokes / cfg.global_tau);
    let global_thin = match global_thin_override {
        Some(v) => v.clamp(cfg.density_min_scale, 1.0),
        None => (1.0 - cfg.density_strength * cfg.global_slope * effective_excess)
            .clamp(cfg.density_min_scale, 1.0),
    };

    let mut out = Vec::with_capacity(n);
    for (i, stroke) in strokes.iter().enumerate() {
        let bi = boxes[i];
        let mut crowd_h = 0.0_f64;
        let mut crowd_v = 0.0_f64;

        for (j, bj) in boxes.iter().enumerate() {
            if i == j {
                continue;
            }
            let x_overlap = bi.x0.max(bj.x0) <= bi.x1.min(bj.x1) + 6.0;
            let y_overlap = bi.y0.max(bj.y0) <= bi.y1.min(bj.y1) + 6.0;

            if bj.is_horiz && x_overlap {
                let y_dist = if bi.y1 < bj.y0 {
                    bj.y0 - bi.y1
                } else if bj.y1 < bi.y0 {
                    bi.y0 - bj.y1
                } else {
                    0.0
                };
                if y_dist < 32.0 {
                    let u = 1.0 - y_dist / 32.0;
                    crowd_h += 1.25 * u * u * (3.0 - 2.0 * u);
                }
            }

            if bj.is_vert && y_overlap {
                let x_dist = if bi.x1 < bj.x0 {
                    bj.x0 - bi.x1
                } else if bj.x1 < bi.x0 {
                    bi.x0 - bj.x1
                } else {
                    0.0
                };
                if x_dist < 32.0 {
                    let u = 1.0 - x_dist / 32.0;
                    crowd_v += 1.25 * u * u * (3.0 - 2.0 * u);
                }
            }
        }

        let local_h = (1.0 - cfg.density_strength * 0.065 * (crowd_h - 1.0).max(0.0))
            .clamp(cfg.density_min_scale, 1.0);
        let local_v = (1.0 - cfg.density_strength * 0.055 * (crowd_v - 1.0).max(0.0))
            .clamp(cfg.density_min_scale, 1.0);

        let sparse_mult = if !is_calligraphic_kana
            && !topo.is_halfwidth_latin_like()
            && cfg.sparse_boost > 0.0
            && (1..6).contains(&density_strokes)
        {
            let deficit = (6.0 - density_strokes as f64) / 5.0;
            1.0 + cfg.sparse_boost.clamp(0.0, 0.25) * deficit
        } else {
            1.0
        };
        let scale_h = (global_thin.min(local_h).clamp(cfg.density_min_scale, 1.0) * sparse_mult)
            .min(1.25);
        let scale_v = (global_thin.min(local_v).clamp(cfg.density_min_scale, 1.0) * sparse_mult)
            .min(1.25);

        // Attenuate uroko when a horizontal bar clearly meets a vertical/curved stem at its right tip
        // or sits tightly below an overhead stroke in a horizontal stack.
        let mut uroko_scale = if cfg.sparse_boost > 0.0 {
            scale_h.min(1.05)
        } else {
            scale_h
        };
        if bi.is_horiz && stroke.tail().tail_shape() == TailShape::Open {
            let s_pt = stroke.start_point();
            let e_pt = stroke.end_point();
            let right_end = if e_pt.x >= s_pt.x { e_pt } else { s_pt };
            let mut gap_above = f64::INFINITY;
            for (j, other) in strokes.iter().enumerate() {
                if i == j || is_kana_ornament[j] || is_duplicate_curve[j] {
                    continue;
                }
                if boxes[j].is_vert {
                    let (dist, t) =
                        point_to_segment_dist(e_pt, other.start_point(), other.end_point());
                    if dist <= 3.0 && t > 0.08 && t < 0.96 {
                        uroko_scale *= 0.25;
                        break;
                    }
                }
                if !is_calligraphic_kana && clearance_dist_to_stroke(right_end, other) > 3.0 {
                    gap_above = gap_above.min(min_gap_above_in_x_band(
                        other,
                        right_end.x - 16.0,
                        right_end.x + 2.0,
                        right_end.y,
                    ));
                }
            }
            if gap_above < 10.5 {
                uroko_scale *= ((gap_above - 3.0) / 7.5).clamp(0.28, 1.0);
            }
        }

        let mut horiz_left_ext_scale = 1.0_f64;
        if !is_calligraphic_kana && bi.is_horiz {
            let s_pt = stroke.start_point();
            let e_pt = stroke.end_point();
            let (left_end, left_head) = if e_pt.x >= s_pt.x {
                (s_pt, stroke.head())
            } else {
                (e_pt, stroke.tail())
            };
            if matches!(
                left_head.head_shape(),
                HeadShape::Open | HeadShape::ThinStart
            ) {
                for (j, bj) in boxes.iter().enumerate() {
                    if i == j || is_kana_ornament[j] || is_duplicate_curve[j] || !bj.is_vert {
                        continue;
                    }
                    let vx = 0.5 * (bj.x0 + bj.x1);
                    let dx = left_end.x - vx;
                    if (4.0..=11.0).contains(&dx)
                        && left_end.y > bj.y0 + 1.0
                        && left_end.y < bj.y1 - 1.0
                    {
                        horiz_left_ext_scale =
                            horiz_left_ext_scale.min(((dx - 4.0) / 7.0).clamp(0.15, 1.0));
                    }
                }
            }
        }

        let mut hook_clearance_scale = 1.0_f64;
        let tail_shape = stroke.tail().tail_shape();
        let skip_hook_clearance = tail_shape == TailShape::HookLeft
            && matches!(
                stroke,
                ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
            )
            && stroke.head().head_shape() == HeadShape::ThinStart;
        if !is_calligraphic_kana
            && !skip_hook_clearance
            && matches!(tail_shape, TailShape::HookLeft | TailShape::HookUpRight)
        {
            let end_pt = stroke.end_point();
            let non_joined: Vec<usize> = (0..n)
                .filter(|&j| {
                    j != i
                        && !is_kana_ornament[j]
                        && !is_duplicate_curve[j]
                        && clearance_dist_to_stroke(end_pt, &strokes[j]) > 4.0
                })
                .collect();
            if !non_joined.is_empty() {
                let (rx, ry, span, hit_dist, hit_margin, min_clamp, ts): (
                    f64,
                    f64,
                    f64,
                    f64,
                    f64,
                    f64,
                    &[f64],
                ) = match tail_shape {
                    TailShape::HookLeft => (
                        -36.0 * scale_v,
                        -11.66 * scale_v,
                        36.0 * scale_v,
                        6.2,
                        5.5,
                        0.42,
                        &[0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85],
                    ),
                    TailShape::HookUpRight => (
                        -4.8 * scale_v,
                        -40.0 * scale_v,
                        40.0 * scale_v,
                        8.5,
                        8.0,
                        0.28,
                        &[0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.92, 1.0],
                    ),
                    _ => unreachable!(),
                };
                if span > 1e-6 {
                    for &t in ts {
                        let probe = Point2::new(end_pt.x + rx * t, end_pt.y + ry * t);
                        let mut best = f64::INFINITY;
                        for &j in &non_joined {
                            best = best.min(clearance_dist_to_stroke(probe, &strokes[j]));
                        }
                        if best < hit_dist {
                            hook_clearance_scale =
                                ((t * span - hit_margin) / span).clamp(min_clamp, 1.0);
                            break;
                        }
                    }
                }
            }
        }

        let mut dot_clearance_scale = 1.0_f64;
        let mut dot_start_trim = 0.0_f64;
        if !is_calligraphic_kana
            && matches!(
                stroke,
                ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
            )
            && stroke.head().head_shape() == HeadShape::ThinStart
            && tail_shape == TailShape::DotStop
            && !dot_tail_chained[i]
        {
            let start_pt = stroke.start_point();
            let early_pt = eval_stroke_point(stroke, 0.25);
            let mid_pt = eval_stroke_point(stroke, 0.5);
            let end_pt = stroke.end_point();
            let chord_len =
                ((end_pt.x - start_pt.x).powi(2) + (end_pt.y - start_pt.y).powi(2)).sqrt();
            let mut d_start = f64::INFINITY;
            let mut d_near = f64::INFINITY;
            let mut d_end = f64::INFINITY;
            for (j, other) in strokes.iter().enumerate() {
                if j == i || is_kana_ornament[j] || is_duplicate_curve[j] {
                    continue;
                }
                let d_start_j = clearance_dist_to_stroke(start_pt, other);
                let d_end_j = clearance_dist_to_stroke(end_pt, other);
                if d_start_j <= 2.5 || d_end_j <= 2.5 {
                    continue;
                }
                d_start = d_start.min(d_start_j);
                d_near = d_near
                    .min(d_start_j)
                    .min(clearance_dist_to_stroke(early_pt, other))
                    .min(clearance_dist_to_stroke(mid_pt, other));
                d_end = d_end.min(d_end_j);
            }
            if d_near < 12.0 {
                dot_clearance_scale = ((d_near - 2.5) / 9.5).clamp(0.58, 1.0);
            }
            if d_end < 10.0 {
                dot_clearance_scale =
                    dot_clearance_scale.min(((d_end - 2.5) / 7.5).clamp(0.65, 1.0));
            }
            if chord_len <= 55.0 && d_start > 4.0 && d_start < 10.5 {
                dot_start_trim = ((10.5 - d_start) / 6.5 * 0.18).clamp(0.0, 0.18);
            }
        }

        let modifier_scale = if stroke.modifier() > 0 {
            cfg.modifier_thin_scale
        } else {
            1.0
        };

        let sweep_tail_joined = if matches!(
            stroke,
            ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
        ) && tail_shape == TailShape::SweepSharp
        {
            let h_shape = stroke.head().head_shape();
            let kana_or_latin = is_calligraphic_kana || topo.is_halfwidth_latin_like();
            let eligible = h_shape == HeadShape::ConnectVert
                || (h_shape == HeadShape::ThinStart && kana_or_latin);
            if eligible {
                let end_pt = stroke.end_point();
                strokes.iter().enumerate().any(|(j, other)| {
                    if j == i || is_kana_ornament[j] || is_duplicate_curve[j] {
                        return false;
                    }
                    dist_p2(end_pt, other.start_point()) <= 7.0
                        || dist_p2(end_pt, other.end_point()) <= 7.0
                        || (kana_or_latin && clearance_dist_to_stroke(end_pt, other) <= 4.5)
                })
            } else {
                false
            }
        } else {
            false
        };

        out.push(AnalyzedStroke {
            stroke,
            scale_h,
            scale_v,
            uroko_scale,
            modifier_scale,
            hook_clearance_scale,
            dot_clearance_scale,
            dot_start_trim,
            horiz_left_ext_scale,
            dot_tail_chained: dot_tail_chained[i],
            sweep_tail_joined,
            is_calligraphic_kana,
            is_cursive_kana: has_kana_cubic,
            is_duplicate_curve: is_duplicate_curve[i],
            is_kana_ornament: is_kana_ornament[i],
            is_kana_dakuten: is_kana_dakuten[i],
            glyph_topology: topo,
        });
    }

    (out, topo, global_thin)
}
