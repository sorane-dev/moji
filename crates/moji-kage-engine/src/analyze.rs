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

#[derive(Debug, Clone)]
pub struct AnalyzedStroke<'a> {
    pub stroke: &'a ExpandedStroke,
    pub scale_h: f64,
    pub scale_v: f64,
    pub uroko_scale: f64,
    pub modifier_scale: f64,
    pub dot_tail_chained: bool,
    pub is_calligraphic_kana: bool,
    pub is_cursive_kana: bool,
    pub is_duplicate_curve: bool,
    pub is_kana_ornament: bool,
    pub is_kana_dakuten: bool,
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

        let no_skip = vec![false; n];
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
                let cond_a = approx_len < 42.0
                    && dot_tail_chained[i]
                    && min_dist_to_other_strokes(i, *p1, strokes, &no_skip) >= 12.0;
                let cond_b = approx_len < 44.0
                    && !dot_tail_chained[i]
                    && p3.x > p1.x + 8.0
                    && p2.y < p1.y.min(p3.y) - 2.0
                    && horiz_bar_tails.iter().any(|tp| dist_p2(*p1, *tp) <= 24.0);
                if cond_a || cond_b {
                    is_kana_ornament[i] = true;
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

    let density_strokes = if cfg.chain_all_connect_starts {
        effective_stroke_count
    } else {
        n
    };
    let excess_strokes = (density_strokes as f64 - cfg.density_global_thresh).max(0.0);
    // Sub-linear saturation prevents 23-30+ stroke kanji from over-thinning while keeping
    // mid-density (11-15 stroke) weight and local crowding compensation intact.
    let effective_excess = excess_strokes / (1.0 + excess_strokes / cfg.global_tau);
    let global_thin = (1.0 - cfg.density_strength * cfg.global_slope * effective_excess)
        .clamp(cfg.density_min_scale, 1.0);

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

        let scale_h = global_thin.min(local_h).clamp(cfg.density_min_scale, 1.0);
        let scale_v = global_thin.min(local_v).clamp(cfg.density_min_scale, 1.0);

        // Attenuate uroko when a horizontal bar clearly meets a vertical/curved stem at its right tip
        // or sits inside a crowded horizontal stack.
        let mut uroko_scale = scale_h;
        if bi.is_horiz && stroke.tail().tail_shape() == TailShape::Open {
            let end_pt = stroke.end_point();
            for (j, other) in strokes.iter().enumerate() {
                if i == j {
                    continue;
                }
                if boxes[j].is_vert {
                    let (dist, t) =
                        point_to_segment_dist(end_pt, other.start_point(), other.end_point());
                    if dist <= 3.0 && t > 0.08 && t < 0.96 {
                        uroko_scale *= 0.25;
                        break;
                    }
                }
            }
        }

        let modifier_scale = if stroke.modifier() > 0 {
            cfg.modifier_thin_scale
        } else {
            1.0
        };

        out.push(AnalyzedStroke {
            stroke,
            scale_h,
            scale_v,
            uroko_scale,
            modifier_scale,
            dot_tail_chained: dot_tail_chained[i],
            is_calligraphic_kana,
            is_cursive_kana: has_kana_cubic,
            is_duplicate_curve: is_duplicate_curve[i],
            is_kana_ornament: is_kana_ornament[i],
            is_kana_dakuten: is_kana_dakuten[i],
        });
    }

    let topo = GlyphTopology {
        is_calligraphic_kana,
        has_kana_cubic,
        has_kana_dakuten,
        bbox,
        base_bbox,
        effective_stroke_count,
    };

    (out, topo, global_thin)
}
