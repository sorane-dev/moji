use kurbo::{Affine, BezPath, CubicBez, ParamCurve, Point, QuadBez, Vec2};
use moji_kage_format::{
    EndpointCode, ExpandedStroke, GlyphStore, HeadShape, Point2, TailShape, expand_glyph,
    expand_kage,
};

use crate::EngineError;
use crate::analyze::{AnalyzedStroke, DensityConfig, analyze_strokes_with_density};
use crate::boolean::remove_overlaps;
use crate::params::GothicParams;
use crate::ribbon::{
    RibbonCap, RibbonSample, build_ribbon, normalize_positive_winding, unit_or_default,
};

/// Options controlling clean-room Kaku-Gothic KAGE glyph synthesis.
#[derive(Debug, Clone)]
pub struct GothicRenderOptions {
    pub params: GothicParams,
    pub max_depth: usize,
    pub remove_overlaps: bool,
}

impl Default for GothicRenderOptions {
    fn default() -> Self {
        Self {
            params: GothicParams::default(),
            max_depth: 12,
            remove_overlaps: false,
        }
    }
}

/// Expand and render a named glyph from a `GlyphStore` into a Kaku-Gothic `kurbo::BezPath`.
pub fn render_gothic_glyph<S: GlyphStore + ?Sized>(
    store: &S,
    name: &str,
    options: &GothicRenderOptions,
) -> Result<BezPath, EngineError> {
    let expanded = expand_glyph(store, name, options.max_depth);
    render_gothic_strokes(&expanded.strokes, options)
}

/// Expand and render a raw KAGE definition string into a Kaku-Gothic `kurbo::BezPath`.
pub fn render_gothic_kage<S: GlyphStore + ?Sized>(
    store: &S,
    kage: &str,
    options: &GothicRenderOptions,
) -> Result<BezPath, EngineError> {
    let expanded = expand_kage(store, kage, options.max_depth);
    render_gothic_strokes(&expanded.strokes, options)
}

/// Return the global EM framing affine transform applied to synthesized Gothic outlines.
pub(crate) fn gothic_framing_affine(params: &GothicParams) -> Affine {
    Affine::translate(Vec2::new(100.0 + params.offset_x, 100.0 + params.offset_y))
        * Affine::scale_non_uniform(params.scale_x, params.scale_y)
        * Affine::translate(Vec2::new(-100.0, -100.0))
}

/// Synthesize a Kaku-Gothic `kurbo::BezPath` from already-expanded KAGE primitive strokes.
pub fn render_gothic_strokes(
    strokes: &[ExpandedStroke],
    options: &GothicRenderOptions,
) -> Result<BezPath, EngineError> {
    let params = &options.params;
    let cfg = DensityConfig::from_gothic(params);
    let analyzed = analyze_strokes_with_density(strokes, &cfg);

    let mut stroke_paths: Vec<BezPath> = Vec::with_capacity(analyzed.len() * 2);
    for a in &analyzed {
        build_analyzed_stroke(a, params, &mut stroke_paths);
    }

    let mut combined = BezPath::new();
    for sp in stroke_paths {
        if sp.elements().is_empty() {
            continue;
        }
        for el in sp.elements() {
            combined.push(*el);
        }
    }

    if options.remove_overlaps && !combined.elements().is_empty() {
        combined = remove_overlaps(&combined)?;
    }

    combined.apply_affine(gothic_framing_affine(params));

    Ok(combined)
}

/// Synthesize one Kaku-Gothic `kurbo::BezPath` per input stroke in `strokes`.
///
/// Density and corner context are computed across the entire glyph, and the same
/// EM framing affine is applied so concatenating the outputs matches `render_gothic_strokes`.
pub fn render_gothic_strokes_per_stroke(
    strokes: &[ExpandedStroke],
    options: &GothicRenderOptions,
) -> Result<Vec<BezPath>, EngineError> {
    let params = &options.params;
    let cfg = DensityConfig::from_gothic(params);
    let analyzed = analyze_strokes_with_density(strokes, &cfg);
    let framing = gothic_framing_affine(params);
    let mut out = Vec::with_capacity(analyzed.len());

    for a in &analyzed {
        let mut per = Vec::with_capacity(4);
        build_analyzed_stroke(a, params, &mut per);
        let mut combined = BezPath::new();
        for sp in per {
            if sp.elements().is_empty() {
                continue;
            }
            for el in sp.elements() {
                combined.push(*el);
            }
        }
        if options.remove_overlaps && !combined.elements().is_empty() {
            combined = remove_overlaps(&combined)?;
        }
        if !combined.elements().is_empty() {
            combined.apply_affine(framing);
        }
        out.push(combined);
    }

    Ok(out)
}

/// Synthesize only the Kaku-Gothic `kurbo::BezPath` elements belonging to `target_entry_idx`,
/// while computing full-glyph density and topology context from all `strokes`.
pub fn render_gothic_strokes_for_source_entry(
    strokes: &[ExpandedStroke],
    sources: &[usize],
    target_entry_idx: usize,
    options: &GothicRenderOptions,
) -> BezPath {
    let params = &options.params;
    let cfg = DensityConfig::from_gothic(params);
    let analyzed = analyze_strokes_with_density(strokes, &cfg);
    let mut stroke_paths = Vec::with_capacity(4);

    for (idx, a) in analyzed.iter().enumerate() {
        if sources.get(idx).copied() == Some(target_entry_idx) {
            build_analyzed_stroke(a, params, &mut stroke_paths);
        }
    }

    let mut combined = BezPath::new();
    for sp in stroke_paths {
        if sp.elements().is_empty() {
            continue;
        }
        for el in sp.elements() {
            combined.push(*el);
        }
    }
    if !combined.elements().is_empty() {
        combined.apply_affine(gothic_framing_affine(params));
    }
    combined
}

#[inline]
fn pt(p: Point2) -> Point {
    Point::new(p.x, p.y)
}

#[inline]
fn extended_head_scales(head: EndpointCode) -> (f64, f64) {
    if head.raw >= 1000 {
        let tier = (head.raw / 1000).clamp(0, 9) as f64;
        let scale_v = (1.0 - 0.022 * tier).clamp(0.80, 1.0);
        let scale_h = (1.0 - 0.010 * tier).clamp(0.92, 1.0);
        (scale_h, scale_v)
    } else {
        (1.0, 1.0)
    }
}

#[inline]
fn directional_half_w(
    tangent: Vec2,
    params: &GothicParams,
    scale_h: f64,
    scale_v: f64,
    mod_scale: f64,
) -> f64 {
    let t = unit_or_default(tangent, Vec2::new(1.0, 0.0));
    let sin2 = t.y * t.y;
    let h = params.horiz_half_w * scale_h;
    let v = params.vert_half_w * scale_v;
    let blend = h + (v - h) * (sin2 * params.diag_contrast + (1.0 - params.diag_contrast) * sin2.sqrt());
    (blend * mod_scale).max(0.35)
}

#[inline]
fn curved_directional_half_w(
    tangent: Vec2,
    params: &GothicParams,
    scale_h: f64,
    scale_v: f64,
    mod_scale: f64,
) -> f64 {
    let t = unit_or_default(tangent, Vec2::new(1.0, 0.0));
    let sin2 = t.y * t.y;
    let avg_scale = 0.5 * (scale_h + scale_v);
    let h = (params.horiz_half_w * 0.6 + params.curve_half_w * 0.4) * scale_h;
    let c = params.curve_half_w * avg_scale;
    let frac = (sin2 * params.diag_contrast + (1.0 - params.diag_contrast) * sin2.sqrt()).powf(0.75);
    let blend = h + (c - h) * frac;
    (blend * mod_scale).max(0.35)
}

fn build_analyzed_stroke(
    a: &AnalyzedStroke<'_>,
    params: &GothicParams,
    out: &mut Vec<BezPath>,
) {
    match a.stroke {
        ExpandedStroke::Straight {
            head,
            tail,
            p1,
            p2,
            ..
        } => build_straight(a, *head, *tail, pt(*p1), pt(*p2), params, out),
        ExpandedStroke::QuadCurve {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => {
            let q = QuadBez::new(pt(*p1), pt(*p2), pt(*p3));
            build_curved_centerline(a, *head, *tail, &Centerline::Quad(q), params, out);
        }
        ExpandedStroke::Bend {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => build_bend(a, *head, *tail, pt(*p1), pt(*p2), pt(*p3), false, params, out),
        ExpandedStroke::OtsuCurve {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => build_bend(a, *head, *tail, pt(*p1), pt(*p2), pt(*p3), true, params, out),
        ExpandedStroke::CubicCurve {
            head,
            tail,
            p1,
            p2,
            p3,
            p4,
            ..
        } => {
            let c = CubicBez::new(pt(*p1), pt(*p2), pt(*p3), pt(*p4));
            build_curved_centerline(a, *head, *tail, &Centerline::Cubic(c), params, out);
        }
        ExpandedStroke::VertSweep {
            head,
            tail,
            p1,
            p2,
            p3,
            p4,
            ..
        } => {
            let c = Centerline::VertSweep {
                p1: pt(*p1),
                p2: pt(*p2),
                p3: pt(*p3),
                p4: pt(*p4),
            };
            build_curved_centerline(a, *head, *tail, &c, params, out);
        }
    }
}

fn build_straight(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    params: &GothicParams,
    out: &mut Vec<BezPath>,
) {
    let delta = p2 - p1;
    let len = delta.hypot();
    if len < 0.2 {
        return;
    }
    let dir = delta / len;
    let (head_sh, head_sv) = extended_head_scales(head);
    let is_horiz = delta.y.abs() <= delta.x.abs() * 0.35 + 1.0;
    let is_vert = !is_horiz && delta.x.abs() <= delta.y.abs() * 0.35 + 1.0;

    if is_horiz {
        let (s, e, h_code, t_code) = if p2.x >= p1.x {
            (p1, p2, head, tail)
        } else {
            (p2, p1, tail, head)
        };
        let d = unit_or_default(e - s, Vec2::new(1.0, 0.0));
        let n_up = Vec2::new(d.y, -d.x);
        let hw = (params.horiz_half_w * a.scale_h * head_sh * a.modifier_scale).max(0.45);

        let left_ext = match h_code.head_shape() {
            HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
                hw * params.connect_overlap
            }
            HeadShape::CornerTopLeft => hw * params.corner_overhang,
            _ => hw * params.open_end_ext,
        };
        let right_ext = match t_code.tail_shape() {
            TailShape::ConnectHoriz
            | TailShape::ConnectVert
            | TailShape::CornerBottomRight
            | TailShape::CornerBottomRightAlt => hw * params.connect_overlap,
            _ => hw * params.open_end_ext,
        };

        let ps = s - d * left_ext;
        let pe = e + d * right_ext;

        let mut p = BezPath::new();
        p.move_to(ps + n_up * hw);
        p.line_to(pe + n_up * hw);
        p.line_to(pe - n_up * hw);
        p.line_to(ps - n_up * hw);
        p.close_path();
        normalize_positive_winding(&mut p);
        out.push(p);
        return;
    }

    if is_vert {
        let (s, e, h_code, t_code) = if p2.y >= p1.y {
            (p1, p2, head, tail)
        } else {
            (p2, p1, tail, head)
        };
        let d = unit_or_default(e - s, Vec2::new(0.0, 1.0));
        let hw = (params.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45);
        let horiz_hw = (params.horiz_half_w * a.scale_h * head_sh * a.modifier_scale).max(0.45);

        let start_ext = match h_code.head_shape() {
            HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
                hw * params.connect_overlap
            }
            HeadShape::CornerTopLeft | HeadShape::CornerTopRight => {
                horiz_hw.max(hw * params.corner_overhang)
            }
            HeadShape::ThinStart => 0.0,
            _ => hw * params.open_end_ext,
        };

        let len_damp = (len / 28.0).clamp(0.55, 1.0);
        let hook_damp = (len / 42.0).clamp(0.55, 1.0);
        let mut end_ext = hw * params.open_end_ext;
        let end_cap = match t_code.tail_shape() {
            TailShape::ConnectHoriz | TailShape::ConnectVert => {
                end_ext = hw * params.connect_overlap;
                RibbonCap::Flat
            }
            TailShape::CornerBottomLeft => {
                end_ext = params.box_bottom_overhang
                    * a.scale_v
                    * len_damp
                    * if t_code.opt > 0 { 1.15 } else { 1.0 };
                RibbonCap::Flat
            }
            TailShape::CornerBottomRight | TailShape::CornerBottomRightAlt => {
                end_ext = params.box_bottom_overhang * a.scale_v * len_damp * 0.85;
                RibbonCap::Flat
            }
            TailShape::SweepSharp => {
                end_ext = 0.0;
                RibbonCap::Pointed { tip_ext: hw * 0.25 }
            }
            TailShape::HookLeft => {
                end_ext = 0.0;
                out.push(build_gothic_hook_polygon(
                    e,
                    hw,
                    Vec2::new(
                        -params.hook_left_dx * a.scale_v * hook_damp,
                        -params.hook_left_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_left_w * hw,
                ));
                RibbonCap::Round { bulge: 0.14 }
            }
            TailShape::HookUpRight => {
                end_ext = 0.0;
                out.push(build_gothic_hook_polygon(
                    e,
                    hw,
                    Vec2::new(
                        params.hook_up_dx * a.scale_v * hook_damp,
                        -params.hook_up_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_up_w * hw,
                ));
                RibbonCap::Round { bulge: 0.14 }
            }
            _ => RibbonCap::Flat,
        };

        let ps = s - d * start_ext;
        let pe = e + d * end_ext;

        let samples = 10usize;
        let mut ribbon = Vec::with_capacity(samples);
        for i in 0..samples {
            let t = i as f64 / (samples - 1) as f64;
            let pos = ps.lerp(pe, t);
            let mut w = hw;
            if h_code.head_shape() == HeadShape::ThinStart && t < 0.24 {
                w *= 0.45 + 0.55 * (t / 0.24);
            }
            if t_code.tail_shape() == TailShape::SweepSharp && t > params.sweep_taper_start {
                let u = ((t - params.sweep_taper_start)
                    / (1.0 - params.sweep_taper_start).max(0.05))
                .clamp(0.0, 1.0);
                let taper = (1.0 - u.powf(params.sweep_taper_exp)).max(0.0);
                let tip = (hw * params.sweep_tip_w).max(0.30);
                w = tip + (w - tip) * taper;
            }
            ribbon.push(RibbonSample {
                pos,
                tangent: d,
                top_w: w,
                bot_w: w,
            });
        }
        out.push(build_ribbon(&ribbon, RibbonCap::Flat, end_cap));
        return;
    }

    // Diagonal straight stroke
    let base_hw = directional_half_w(
        dir,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(0.45);
    let is_right_sweep = head.head_shape() == HeadShape::ThinStart
        && tail.tail_shape() == TailShape::Open
        && p2.x > p1.x + 15.0
        && p2.y >= p1.y - 5.0;
    let is_short_dot = len <= 62.0;
    let is_teardrop_dot = tail.tail_shape() == TailShape::DotStop
        && head.head_shape() == HeadShape::ThinStart
        && !a.dot_tail_chained
        && p2.y > p1.y;

    let ext_s = if matches!(
        head.head_shape(),
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect
    ) {
        base_hw * params.connect_overlap
    } else if head.head_shape() == HeadShape::ThinStart {
        0.0
    } else {
        base_hw * params.open_end_ext
    };
    let ext_e = if matches!(
        tail.tail_shape(),
        TailShape::ConnectHoriz | TailShape::ConnectVert
    ) {
        base_hw * params.connect_overlap
    } else if matches!(tail.tail_shape(), TailShape::SweepSharp | TailShape::DotStop) {
        0.0
    } else {
        base_hw * params.open_end_ext
    };
    let ps = p1 - dir * ext_s;
    let pe = p2 + dir * ext_e;

    let samples = 12usize;
    let mut ribbon = Vec::with_capacity(samples);
    for i in 0..samples {
        let t = i as f64 / (samples - 1) as f64;
        let pos = ps.lerp(pe, t);
        let w = stroke_width_profile(
            base_hw,
            t,
            t,
            head,
            tail,
            is_right_sweep,
            is_short_dot,
            is_teardrop_dot,
            a,
            params,
        );
        ribbon.push(RibbonSample {
            pos,
            tangent: dir,
            top_w: w,
            bot_w: w,
        });
    }
    let start_cap = match head.head_shape() {
        HeadShape::ThinStart => RibbonCap::Round { bulge: 0.35 },
        _ => RibbonCap::Flat,
    };
    let end_cap = match tail.tail_shape() {
        TailShape::SweepSharp => RibbonCap::Pointed {
            tip_ext: (base_hw * 0.25).max(0.4),
        },
        TailShape::DotStop if is_teardrop_dot => RibbonCap::Round { bulge: 0.45 },
        _ => RibbonCap::Flat,
    };
    out.push(build_ribbon(&ribbon, start_cap, end_cap));
}

enum Centerline {
    Quad(QuadBez),
    Cubic(CubicBez),
    VertSweep {
        p1: Point,
        p2: Point,
        p3: Point,
        p4: Point,
    },
}

impl Centerline {
    fn eval_pos_tan(&self, t: f64) -> (Point, Vec2) {
        let t = t.clamp(0.0, 1.0);
        match self {
            Self::Quad(q) => {
                let p = q.eval(t);
                let d1 = q.p1 - q.p0;
                let d2 = q.p2 - q.p1;
                let deriv = d1 * (2.0 * (1.0 - t)) + d2 * (2.0 * t);
                let tan = if deriv.hypot2() > 1e-12 {
                    deriv
                } else {
                    q.p2 - q.p0
                };
                (p, unit_or_default(tan, Vec2::new(0.0, 1.0)))
            }
            Self::Cubic(c) => {
                let p = c.eval(t);
                let d1 = c.p1 - c.p0;
                let d2 = c.p2 - c.p1;
                let d3 = c.p3 - c.p2;
                let mt = 1.0 - t;
                let deriv = d1 * (3.0 * mt * mt) + d2 * (6.0 * mt * t) + d3 * (3.0 * t * t);
                let tan = if deriv.hypot2() > 1e-12 {
                    deriv
                } else {
                    c.p3 - c.p0
                };
                (p, unit_or_default(tan, Vec2::new(0.0, 1.0)))
            }
            Self::VertSweep { p1, p2, p3, p4 } => {
                let q = QuadBez::new(*p2, *p3, *p4);
                let split = self.straight_split().unwrap_or(0.4);
                if t <= split {
                    let lt = (t / split).clamp(0.0, 1.0);
                    let pos = p1.lerp(*p2, lt);
                    let tan = unit_or_default(*p2 - *p1, Vec2::new(0.0, 1.0));
                    (pos, tan)
                } else {
                    let lt = ((t - split) / (1.0 - split)).clamp(0.0, 1.0);
                    let pos = q.eval(lt);
                    let d1 = q.p1 - q.p0;
                    let d2 = q.p2 - q.p1;
                    let deriv = d1 * (2.0 * (1.0 - lt)) + d2 * (2.0 * lt);
                    let tan = if deriv.hypot2() > 1e-12 {
                        deriv
                    } else {
                        q.p2 - q.p0
                    };
                    (pos, unit_or_default(tan, Vec2::new(-1.0, 1.0)))
                }
            }
        }
    }

    fn straight_split(&self) -> Option<f64> {
        match self {
            Self::VertSweep { p1, p2, p3, p4 } => {
                let straight_len = (*p2 - *p1).hypot();
                let curve_len = (*p3 - *p2).hypot() + (*p4 - *p3).hypot();
                let split = if straight_len + curve_len > 1e-6 {
                    (straight_len / (straight_len + curve_len)).clamp(0.08, 0.85)
                } else {
                    0.4
                };
                Some(split)
            }
            _ => None,
        }
    }

    fn approx_len(&self) -> f64 {
        match self {
            Self::Quad(q) => (q.p1 - q.p0).hypot() + (q.p2 - q.p1).hypot(),
            Self::Cubic(c) => (c.p1 - c.p0).hypot() + (c.p2 - c.p1).hypot() + (c.p3 - c.p2).hypot(),
            Self::VertSweep { p1, p2, p3, p4 } => {
                (*p2 - *p1).hypot() + (*p3 - *p2).hypot() + (*p4 - *p3).hypot()
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn stroke_width_profile(
    base_hw: f64,
    t: f64,
    taper_t: f64,
    head: EndpointCode,
    tail: EndpointCode,
    is_right_sweep: bool,
    is_short_dot: bool,
    is_teardrop_dot: bool,
    a: &AnalyzedStroke<'_>,
    params: &GothicParams,
) -> f64 {
    let h_shape = head.head_shape();
    let t_shape = tail.tail_shape();

    // Right sweep (右払い): clean monotonic transition from entry to broad terminal cut
    if is_right_sweep {
        let s_w = base_hw * params.right_sweep_start_w;
        let e_w = base_hw * params.right_sweep_end_w;
        return (s_w + (e_w - s_w) * t.powf(0.85)).max(0.35);
    }

    // Teardrop dot vs chained/long Kana DotStop
    if h_shape == HeadShape::ThinStart && t_shape == TailShape::DotStop {
        if is_teardrop_dot {
            let s_w = base_hw * params.dot_start_w;
            let e_w = base_hw * params.dot_end_w;
            let exp = if is_short_dot { 0.85 } else { 0.65 };
            return (s_w + (e_w - s_w) * t.powf(exp)).max(0.35);
        } else {
            let target = base_hw * params.kana_curve_ratio;
            let start = (target * 0.72).max(0.35);
            return (start + (target - start) * t.powf(0.55)).max(0.35);
        }
    }

    let mut w = base_hw;

    if h_shape == HeadShape::ThinStart && t < 0.24 {
        let u = t / 0.24;
        w *= 0.48 + 0.52 * u.sqrt();
    }

    match t_shape {
        TailShape::SweepSharp => {
            if taper_t > params.sweep_taper_start {
                let u = ((taper_t - params.sweep_taper_start)
                    / (1.0 - params.sweep_taper_start).max(0.05))
                .clamp(0.0, 1.0);
                let taper = (1.0 - u.powf(params.sweep_taper_exp)).max(0.0);
                let tip = (base_hw * params.sweep_tip_w).max(0.30);
                w = tip + (w - tip) * taper;
            }
        }
        TailShape::DotStop => {
            if h_shape == HeadShape::ConnectVert || a.dot_tail_chained {
                w *= params.kana_curve_ratio;
            } else {
                let e_w = (base_hw * params.dot_end_w).max(w);
                w += (e_w - w) * t.powf(1.1);
            }
        }
        _ => {}
    }

    w.max(0.35)
}

fn build_curved_centerline(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    cl: &Centerline,
    params: &GothicParams,
    out: &mut Vec<BezPath>,
) {
    let len = cl.approx_len();
    if len < 0.2 {
        return;
    }
    let n = ((len / 6.0).ceil() as usize).clamp(14, 28);
    let (p0, t0) = cl.eval_pos_tan(0.0);
    let (pn, tn) = cl.eval_pos_tan(1.0);
    let is_right_sweep = head.head_shape() == HeadShape::ThinStart
        && tail.tail_shape() == TailShape::Open
        && pn.x > p0.x + 15.0
        && pn.y >= p0.y - 5.0;
    let is_short_dot = len <= 62.0;
    let is_cubic = matches!(cl, Centerline::Cubic(_));
    let is_quad_kana_arc = matches!(cl, Centerline::Quad(q) if q.p2.y <= q.p0.y);
    let is_teardrop_dot = tail.tail_shape() == TailShape::DotStop
        && head.head_shape() == HeadShape::ThinStart
        && !is_cubic
        && !a.dot_tail_chained
        && !is_quad_kana_arc;

    let split_opt = cl.straight_split();
    let (head_sh, head_sv) = extended_head_scales(head);
    let vert_hw = (params.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45);

    let mut samples = Vec::with_capacity(n + 2);
    for i in 0..n {
        let u = i as f64 / (n - 1) as f64;
        let (pos, tan) = cl.eval_pos_tan(u);
        let (base_w, taper_t) = if let Some(split) = split_opt {
            if u <= split {
                (vert_hw, 0.0)
            } else {
                let tt = ((u - split) / (1.0 - split)).clamp(0.0, 1.0);
                let c_w = curved_directional_half_w(
                    tan,
                    params,
                    a.scale_h * head_sh,
                    a.scale_v * head_sv,
                    a.modifier_scale,
                )
                .min(vert_hw)
                .max(0.45);
                let blend = (tt / 0.25).clamp(0.0, 1.0);
                (vert_hw + (c_w - vert_hw) * blend, tt)
            }
        } else {
            (
                curved_directional_half_w(
                    tan,
                    params,
                    a.scale_h * head_sh,
                    a.scale_v * head_sv,
                    a.modifier_scale,
                )
                .max(0.45),
                u,
            )
        };
        let w = stroke_width_profile(
            base_w,
            u,
            taper_t,
            head,
            tail,
            is_right_sweep,
            is_short_dot,
            is_teardrop_dot,
            a,
            params,
        );
        samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: w,
            bot_w: w,
        });
    }

    // Extend start slightly on CornerTopRight/Connect so joints meet without notches
    if matches!(
        head.head_shape(),
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect
    ) {
        let ext = samples[0].top_w * params.connect_overlap;
        samples[0].pos -= unit_or_default(t0, Vec2::new(1.0, 0.0)) * ext;
    } else if matches!(
        head.head_shape(),
        HeadShape::CornerTopLeft | HeadShape::CornerTopRight
    ) {
        let ext = (params.horiz_half_w * a.scale_h).max(samples[0].top_w * params.corner_overhang);
        samples[0].pos -= unit_or_default(t0, Vec2::new(0.0, 1.0)) * ext;
    }

    let start_cap = match head.head_shape() {
        HeadShape::ThinStart => RibbonCap::Round { bulge: 0.35 },
        _ => RibbonCap::Flat,
    };

    let hook_damp = (len / 42.0).clamp(0.55, 1.0);
    let end_cap = if is_right_sweep {
        RibbonCap::Flat
    } else {
        match tail.tail_shape() {
            TailShape::SweepSharp => {
                let end_hw = samples.last().map(|s| s.top_w).unwrap_or(0.5);
                RibbonCap::Pointed {
                    tip_ext: (end_hw * 0.4).max(0.4),
                }
            }
            TailShape::DotStop => RibbonCap::Round {
                bulge: if is_teardrop_dot { 0.45 } else { 0.28 },
            },
            TailShape::HookLeft => {
                let end_hw = samples
                    .last()
                    .map(|s| s.top_w)
                    .unwrap_or(params.curve_half_w);
                out.push(build_gothic_hook_polygon(
                    pn,
                    end_hw,
                    Vec2::new(
                        -params.hook_left_dx * a.scale_v * hook_damp,
                        -params.hook_left_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_left_w * end_hw,
                ));
                RibbonCap::Round { bulge: 0.14 }
            }
            TailShape::HookUpRight => {
                let end_hw = samples
                    .last()
                    .map(|s| s.top_w)
                    .unwrap_or(params.curve_half_w);
                out.push(build_gothic_hook_polygon(
                    pn,
                    end_hw,
                    Vec2::new(
                        params.hook_up_dx * a.scale_v * hook_damp,
                        -params.hook_up_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_up_w * end_hw,
                ));
                RibbonCap::Round { bulge: 0.14 }
            }
            TailShape::ConnectHoriz | TailShape::ConnectVert => {
                let ext = samples.last().map(|s| s.top_w).unwrap_or(1.0) * params.connect_overlap;
                if let Some(last) = samples.last_mut() {
                    last.pos += unit_or_default(tn, Vec2::new(1.0, 0.0)) * ext;
                }
                RibbonCap::Flat
            }
            _ => RibbonCap::Flat,
        }
    };

    out.push(build_ribbon(&samples, start_cap, end_cap));
}

#[allow(clippy::too_many_arguments)]
fn build_bend(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    p3: Point,
    is_otsu: bool,
    params: &GothicParams,
    out: &mut Vec<BezPath>,
) {
    let v1 = p2 - p1;
    let v2 = p3 - p2;
    let l1 = v1.hypot();
    let l2 = v2.hypot();
    if l1 < 0.2 || l2 < 0.2 {
        return;
    }
    let d1 = v1 / l1;
    let d2 = v2 / l2;

    let max_r = if is_otsu {
        0.48 * l1.min(l2)
    } else {
        0.42 * l1.min(l2)
    };
    let target_r = if is_otsu {
        params.otsu_radius
    } else {
        params.bend_radius
    };
    let r = target_r.min(max_r).max(1.0);

    let c_in = p2 - d1 * r;
    let c_out = p2 + d2 * r;
    let corner_q = QuadBez::new(c_in, p2, c_out);

    let (head_sh, head_sv) = extended_head_scales(head);
    let hw1 = directional_half_w(
        d1,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(0.45);
    let hw2 = directional_half_w(
        d2,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(0.45);

    let start_ext = match head.head_shape() {
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
            hw1 * params.connect_overlap
        }
        HeadShape::CornerTopLeft | HeadShape::CornerTopRight => hw1 * params.corner_overhang,
        _ => hw1 * params.open_end_ext,
    };
    let ps = p1 - d1 * start_ext;

    let mut samples = Vec::with_capacity(28);
    let n1 = ((l1 - r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    for i in 0..n1 {
        let u = i as f64 / n1 as f64;
        samples.push(RibbonSample {
            pos: ps.lerp(c_in, u),
            tangent: d1,
            top_w: hw1,
            bot_w: hw1,
        });
    }

    let nc = 10usize;
    for i in 0..=nc {
        let u = i as f64 / nc as f64;
        let pos = corner_q.eval(u);
        let deriv = (corner_q.p1 - corner_q.p0) * (2.0 * (1.0 - u))
            + (corner_q.p2 - corner_q.p1) * (2.0 * u);
        let tan = unit_or_default(deriv, d1.lerp(d2, u));
        let w = hw1 + (hw2 - hw1) * u;
        samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: w,
            bot_w: w,
        });
    }

    let pe = match tail.tail_shape() {
        TailShape::ConnectHoriz | TailShape::ConnectVert => p3 + d2 * (hw2 * params.connect_overlap),
        TailShape::HookUpRight | TailShape::HookLeft | TailShape::SweepSharp => p3,
        _ => p3 + d2 * (hw2 * params.open_end_ext),
    };

    let n2 = ((l2 - r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    for i in 1..=n2 {
        let u = i as f64 / n2 as f64;
        let w = if tail.tail_shape() == TailShape::SweepSharp && u > params.sweep_taper_start {
            let tu = ((u - params.sweep_taper_start)
                / (1.0 - params.sweep_taper_start).max(0.05))
            .clamp(0.0, 1.0);
            let taper = (1.0 - tu.powf(params.sweep_taper_exp)).max(0.0);
            let tip = (hw2 * params.sweep_tip_w).max(0.30);
            tip + (hw2 - tip) * taper
        } else {
            hw2
        };
        samples.push(RibbonSample {
            pos: c_out.lerp(pe, u),
            tangent: d2,
            top_w: w,
            bot_w: w,
        });
    }

    let hook_damp = (l2 / 42.0).clamp(0.55, 1.0);
    let end_cap = match tail.tail_shape() {
        TailShape::HookUpRight => {
            out.push(build_gothic_hook_polygon(
                pe,
                hw2,
                Vec2::new(
                    params.hook_up_dx * a.scale_v * hook_damp,
                    -params.hook_up_dy * a.scale_v * hook_damp,
                ),
                params.hook_up_w * hw2,
            ));
            RibbonCap::Round { bulge: 0.14 }
        }
        TailShape::HookLeft => {
            out.push(build_gothic_hook_polygon(
                pe,
                hw2,
                Vec2::new(
                    -params.hook_left_dx * a.scale_v * hook_damp,
                    -params.hook_left_dy * a.scale_v * hook_damp,
                ),
                params.hook_left_w * hw2,
            ));
            RibbonCap::Round { bulge: 0.14 }
        }
        TailShape::SweepSharp => RibbonCap::Pointed {
            tip_ext: (hw2 * 0.3).max(0.4),
        },
        _ => RibbonCap::Flat,
    };

    out.push(build_ribbon(&samples, RibbonCap::Flat, end_cap));
}

fn build_gothic_hook_polygon(
    anchor: Point,
    stem_hw: f64,
    hook_vec: Vec2,
    heel_hw: f64,
) -> BezPath {
    let len = hook_vec.hypot();
    let mut path = BezPath::new();
    if len < 0.5 {
        return path;
    }
    let dir = hook_vec / len;
    let n = Vec2::new(dir.y, -dir.x);
    let base = anchor - dir * (stem_hw * 0.25);
    let tip = anchor + hook_vec;
    let tip_w = (heel_hw * 0.62).max(0.45);
    let heel_a = base + n * heel_hw;
    let heel_b = base - n * heel_hw;
    let tip_a = tip + n * tip_w;
    let tip_b = tip - n * tip_w;
    let _mid_a = anchor.lerp(tip, 0.5) + n * (0.5 * (heel_hw + tip_w));
    let _mid_b = anchor.lerp(tip, 0.5) - n * (0.5 * (heel_hw + tip_w));

    path.move_to(heel_a);
    path.line_to(tip_a);
    path.line_to(tip_b);
    path.line_to(heel_b);
    path.close_path();
    normalize_positive_winding(&mut path);
    path
}
