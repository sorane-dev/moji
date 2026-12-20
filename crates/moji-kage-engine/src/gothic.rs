use kurbo::{Affine, BezPath, CubicBez, ParamCurve, Point, QuadBez, Vec2};
use moji_kage_format::{
    EndpointCode, ExpandedStroke, GlyphStore, HeadShape, TailShape, expand_glyph, expand_kage,
};

use crate::EngineError;
use crate::analyze::{AnalyzedStroke, DensityConfig, GlyphTopology};
use crate::geometry::{
    BendGeometry, Centerline, StraightOrientation, StrokeStylist, classify_curved_role,
    classify_straight_delta, classify_straight_role,
    directional_half_w as shared_directional_half_w, extended_head_scales, framing_affine_xy, pt,
    render_stylist_strokes, render_stylist_strokes_for_source_entry,
    render_stylist_strokes_per_stroke,
};
use crate::mincho::PartSink;
use crate::params::GothicParams;
use crate::ribbon::{
    RibbonCap, RibbonSample, StrokePart, normalize_positive_winding, unit_or_default,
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

impl StrokeStylist for GothicParams {
    fn density_config(&self) -> DensityConfig {
        DensityConfig::from_gothic(self)
    }

    fn framing_affine(&self) -> Affine {
        framing_affine_xy(self.scale_x, self.scale_y, self.offset_x, self.offset_y)
    }

    fn framing_affine_for_topology(&self, topo: &GlyphTopology) -> Affine {
        if !topo.is_fullwidth_kana() {
            return self.framing_affine();
        }
        let [bx0, by0, bx1, by1] = topo.base_bbox;
        let kw = (bx1 - bx0).max(0.0);
        let kh = (by1 - by0).max(0.0);
        let kcx = 0.5 * (bx0 + bx1);
        let kcy = 0.5 * (by0 + by1);
        let is_small_kana = kcy >= 115.0 && kh > 10.0 && kh < 140.0;

        let base_af = if topo.has_kana_cubic {
            let sx = self.scale_x * self.cursive_kana_scale;
            let sy = self.scale_y * self.cursive_kana_scale;
            let mut ox = self.offset_x + self.cursive_kana_offset_x;
            let mut oy = self.offset_y + self.cursive_kana_offset_y;
            if topo.has_kana_dakuten {
                ox += self.kana_voiced_offset_x;
                oy += self.kana_voiced_offset_y;
            }
            framing_affine_xy(sx, sy, ox, oy)
        } else {
            let sx = self.scale_x * self.kana_scale_x;
            let mut sy = self.scale_y * self.kana_scale_y;
            let mut ox = self.offset_x + self.kana_offset_x;
            let mut oy = self.offset_y + self.kana_offset_y;
            // Centered wide-short angular Kana (エ, ニ, コ, ロ, ユ, ハ, マ, ヱ) expand vertically
            // toward Gothic square proportions; excludes small Kana (kcy >= 115) and cursive Kana.
            if !is_small_kana
                && (65.0..130.0).contains(&kh)
                && kw >= 110.0
                && (kcy - 100.0).abs() <= 13.0
            {
                let u = ((130.0 - kh) / 45.0).clamp(0.0, 1.0);
                sy *= 1.0 + self.kana_short_y_boost * u;
            }
            if topo.has_kana_dakuten {
                ox += self.kana_voiced_offset_x;
                oy += self.kana_voiced_offset_y;
            }
            framing_affine_xy(sx, sy, ox, oy)
        };

        if is_small_kana
            && ((self.small_kana_scale - 1.0).abs() > 1e-6 || self.small_kana_offset_y.abs() > 1e-6)
        {
            let local = Affine::translate(Vec2::new(kcx, kcy + self.small_kana_offset_y))
                * Affine::scale(self.small_kana_scale)
                * Affine::translate(Vec2::new(-kcx, -kcy));
            base_af * local
        } else {
            base_af
        }
    }

    fn build_stroke(&self, a: &AnalyzedStroke<'_>, out: &mut Vec<BezPath>) {
        build_analyzed_stroke(a, self, out);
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

/// Synthesize a Kaku-Gothic `kurbo::BezPath` from already-expanded KAGE primitive strokes.
pub fn render_gothic_strokes(
    strokes: &[ExpandedStroke],
    options: &GothicRenderOptions,
) -> Result<BezPath, EngineError> {
    render_stylist_strokes(&options.params, strokes, options.remove_overlaps)
}

/// Synthesize one Kaku-Gothic `kurbo::BezPath` per input stroke in `strokes`.
///
/// Density and corner context are computed across the entire glyph, and the same
/// EM framing affine is applied so concatenating the outputs matches `render_gothic_strokes`.
pub fn render_gothic_strokes_per_stroke(
    strokes: &[ExpandedStroke],
    options: &GothicRenderOptions,
) -> Result<Vec<BezPath>, EngineError> {
    render_stylist_strokes_per_stroke(&options.params, strokes, options.remove_overlaps)
}

/// Synthesize only the Kaku-Gothic `kurbo::BezPath` elements belonging to `target_entry_idx`,
/// while computing full-glyph density and topology context from all `strokes`.
pub fn render_gothic_strokes_for_source_entry(
    strokes: &[ExpandedStroke],
    sources: &[usize],
    target_entry_idx: usize,
    options: &GothicRenderOptions,
) -> BezPath {
    render_stylist_strokes_for_source_entry(&options.params, strokes, sources, target_entry_idx)
}

#[inline]
fn directional_half_w(
    tangent: Vec2,
    params: &GothicParams,
    scale_h: f64,
    scale_v: f64,
    mod_scale: f64,
) -> f64 {
    shared_directional_half_w(
        tangent,
        params.horiz_half_w,
        params.vert_half_w,
        params.diag_contrast,
        scale_h,
        scale_v,
        mod_scale,
        0.35,
    )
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
    let frac =
        (sin2 * params.diag_contrast + (1.0 - params.diag_contrast) * sin2.sqrt()).powf(0.75);
    let blend = h + (c - h) * frac;
    (blend * mod_scale).max(0.35)
}

fn build_analyzed_stroke(a: &AnalyzedStroke<'_>, params: &GothicParams, out: &mut Vec<BezPath>) {
    build_analyzed_stroke_into(a, params, None, out);
}

pub(crate) fn build_gothic_analyzed_stroke_parts(
    a: &AnalyzedStroke<'_>,
    params: &GothicParams,
    ref_params: &GothicParams,
    out: &mut Vec<StrokePart>,
) {
    build_analyzed_stroke_into(a, params, Some(ref_params), out);
}

fn build_analyzed_stroke_into<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    params: &GothicParams,
    ref_params: Option<&GothicParams>,
    out: &mut S,
) {
    let ornament_scale = ref_params
        .map(|rp| rp.kana_ornament_scale)
        .unwrap_or(params.kana_ornament_scale);
    if a.is_kana_ornament && ornament_scale < 0.08 {
        return;
    }
    let start_len = out.len();
    match a.stroke {
        ExpandedStroke::Straight {
            head, tail, p1, p2, ..
        } => build_straight(a, *head, *tail, pt(*p1), pt(*p2), params, ref_params, out),
        ExpandedStroke::QuadCurve {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => {
            let q = QuadBez::new(pt(*p1), pt(*p2), pt(*p3));
            build_curved_centerline(a, *head, *tail, &Centerline::Quad(q), params, ref_params, out);
        }
        ExpandedStroke::Bend {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => build_bend(
            a,
            *head,
            *tail,
            pt(*p1),
            pt(*p2),
            pt(*p3),
            false,
            params,
            ref_params,
            out,
        ),
        ExpandedStroke::OtsuCurve {
            head,
            tail,
            p1,
            p2,
            p3,
            ..
        } => build_bend(
            a,
            *head,
            *tail,
            pt(*p1),
            pt(*p2),
            pt(*p3),
            true,
            params,
            ref_params,
            out,
        ),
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
            build_curved_centerline(
                a,
                *head,
                *tail,
                &Centerline::Cubic(c),
                params,
                ref_params,
                out,
            );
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
            build_curved_centerline(a, *head, *tail, &c, params, ref_params, out);
        }
        ExpandedStroke::FillShape {
            kind,
            points,
            cutout,
        } => {
            if !*cutout {
                let p = crate::geometry::build_fill_shape_path(*kind, points);
                if !p.elements().is_empty() {
                    out.push_path(p);
                }
            }
        }
    }
    if a.is_kana_dakuten
        && (params.kana_dakuten_offset_x.abs() > 1e-6 || params.kana_dakuten_offset_y.abs() > 1e-6)
    {
        out.translate_range(
            start_len,
            Vec2::new(params.kana_dakuten_offset_x, params.kana_dakuten_offset_y),
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_straight<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    params: &GothicParams,
    ref_params: Option<&GothicParams>,
    out: &mut S,
) {
    let delta = p2 - p1;
    let len = delta.hypot();
    if len < 0.2 {
        return;
    }
    let dir = delta / len;
    let (head_sh, head_sv) = extended_head_scales(head);
    let orientation = classify_straight_delta(delta);

    if orientation == StraightOrientation::Horizontal {
        let (s, e, h_code, t_code) = if p2.x >= p1.x {
            (p1, p2, head, tail)
        } else {
            (p2, p1, tail, head)
        };
        let d = unit_or_default(e - s, Vec2::new(1.0, 0.0));
        let n_up = Vec2::new(d.y, -d.x);
        let hw = (params.horiz_half_w * a.scale_h * head_sh * a.modifier_scale).max(0.45);
        let vert_hw = (params.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45);

        let left_ext = match h_code.head_shape() {
            HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
                vert_hw * params.connect_overlap
            }
            HeadShape::CornerTopLeft => vert_hw.max(hw * params.corner_overhang),
            _ => hw * params.open_end_ext,
        };
        let right_ext = match t_code.tail_shape() {
            TailShape::ConnectHoriz
            | TailShape::ConnectVert
            | TailShape::CornerBottomRight
            | TailShape::CornerBottomRightAlt => vert_hw * params.connect_overlap,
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
        out.push_path(p);
        return;
    }

    if orientation == StraightOrientation::Vertical {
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
        let hook_damp = (len / 56.0).clamp(0.40, 1.0);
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
                end_ext = params.box_bottom_overhang * a.scale_v * len_damp * 0.98;
                RibbonCap::Flat
            }
            TailShape::SweepSharp => {
                end_ext = 0.0;
                RibbonCap::Flat
            }
            TailShape::HookLeft => {
                end_ext = 0.0;
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        -rp.hook_left_dx * a.scale_v * hook_damp,
                        -rp.hook_left_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_gothic_hook_polygon(
                    e,
                    d,
                    hw,
                    Vec2::new(
                        -params.hook_left_dx * a.scale_v * hook_damp,
                        -params.hook_left_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_left_w * hw,
                    ref_vec,
                ));
                RibbonCap::Flat
            }
            TailShape::HookUpRight => {
                end_ext = 0.0;
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        rp.hook_up_dx * a.scale_v * hook_damp,
                        -rp.hook_up_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_gothic_hook_polygon(
                    e,
                    d,
                    hw,
                    Vec2::new(
                        params.hook_up_dx * a.scale_v * hook_damp,
                        -params.hook_up_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_up_w * hw,
                    ref_vec,
                ));
                RibbonCap::Flat
            }
            _ => RibbonCap::Flat,
        };

        let ps = s - d * start_ext;
        let pe = e + d * end_ext;

        if h_code.head_shape() != HeadShape::ThinStart
            && t_code.tail_shape() != TailShape::SweepSharp
        {
            let n_up = Vec2::new(d.y, -d.x);
            let mut p = BezPath::new();
            p.move_to(ps + n_up * hw);
            p.line_to(pe + n_up * hw);
            p.line_to(pe - n_up * hw);
            p.line_to(ps - n_up * hw);
            p.close_path();
            out.push_path(p);
            return;
        }

        let samples = 10usize;
        let mut ribbon = Vec::with_capacity(samples);
        for i in 0..samples {
            let t = i as f64 / (samples - 1) as f64;
            let pos = ps.lerp(pe, t);
            let mut w = hw;
            if h_code.head_shape() == HeadShape::ThinStart && t < 0.18 {
                w *= 0.80 + 0.20 * (t / 0.18);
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
        out.push_ribbon(ribbon, RibbonCap::Flat, end_cap);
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
    let role = classify_straight_role(head, tail, p1, p2, len, 62.0, a.dot_tail_chained);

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
    } else if matches!(
        tail.tail_shape(),
        TailShape::SweepSharp | TailShape::DotStop
    ) {
        0.0
    } else {
        base_hw * params.open_end_ext
    };
    let ps = p1 - dir * ext_s;
    let pe = p2 + dir * ext_e;

    let is_upward_flick =
        tail.tail_shape() == TailShape::SweepSharp && p2.y < p1.y - 4.0 && p2.x > p1.x + 4.0;
    let samples = 12usize;
    let mut ribbon = Vec::with_capacity(samples);
    for i in 0..samples {
        let t = i as f64 / (samples - 1) as f64;
        let pos = ps.lerp(pe, t);
        let w = stroke_width_profile(
            base_hw,
            t,
            t,
            len,
            head,
            tail,
            role.is_right_sweep,
            role.is_short_dot,
            role.is_teardrop_dot,
            false,
            false,
            is_upward_flick,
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
    let start_cap = RibbonCap::Flat;
    let end_cap = RibbonCap::Flat;
    out.push_ribbon(ribbon, start_cap, end_cap);
}

#[allow(clippy::too_many_arguments)]
fn stroke_width_profile(
    base_hw: f64,
    t: f64,
    taper_t: f64,
    len: f64,
    head: EndpointCode,
    tail: EndpointCode,
    is_right_sweep: bool,
    is_short_dot: bool,
    is_teardrop_dot: bool,
    is_horiz_kana_bar_sweep: bool,
    is_cubic: bool,
    is_upward_flick: bool,
    a: &AnalyzedStroke<'_>,
    params: &GothicParams,
) -> f64 {
    let h_shape = head.head_shape();
    let t_shape = tail.tail_shape();
    let kana_mult = if is_cubic {
        1.0
    } else {
        params.kana_curve_ratio
    };

    // Right sweep (右払い): clean monotonic transition from entry to broad terminal cut
    if is_right_sweep {
        let s_w = base_hw * params.right_sweep_start_w;
        let e_w = base_hw * params.right_sweep_end_w;
        return (s_w + (e_w - s_w) * t.powf(0.85)).max(0.35);
    }

    // Teardrop dot vs chained/long Kana DotStop
    if h_shape == HeadShape::ThinStart && t_shape == TailShape::DotStop {
        if is_teardrop_dot {
            let long_blend = ((len - 48.0) / 28.0).clamp(0.0, 1.0);
            let start_ratio = params.dot_start_w + (kana_mult - params.dot_start_w) * long_blend;
            let end_ratio = params.dot_end_w + (kana_mult - params.dot_end_w) * long_blend;
            let s_w = base_hw * start_ratio;
            let e_w = base_hw * end_ratio;
            let exp = if is_short_dot { 0.85 } else { 0.65 };
            return (s_w + (e_w - s_w) * t.powf(exp)).max(0.35);
        } else {
            let target = base_hw * kana_mult;
            let start = (target * 0.88).max(0.35);
            return (start + (target - start) * t.powf(0.55)).max(0.35);
        }
    }

    let mut w = base_hw;

    if h_shape == HeadShape::ThinStart && t < 0.18 {
        let u = t / 0.18;
        w *= 0.80 + 0.20 * u;
    }

    match t_shape {
        TailShape::SweepSharp => {
            if is_horiz_kana_bar_sweep {
                w *= kana_mult;
            } else {
                if a.glyph_topology.is_fullwidth_kana() && !a.is_kana_ornament && !is_cubic {
                    w *= kana_mult;
                }
                if taper_t > params.sweep_taper_start {
                    let u = ((taper_t - params.sweep_taper_start)
                        / (1.0 - params.sweep_taper_start).max(0.05))
                    .clamp(0.0, 1.0);
                    let taper = (1.0 - u.powf(params.sweep_taper_exp)).max(0.0);
                    let tip_ratio = if is_upward_flick {
                        params.sweep_tip_w.max(0.45)
                    } else {
                        params.sweep_tip_w
                    };
                    let tip = (w * tip_ratio).max(0.30);
                    w = tip + (w - tip) * taper;
                }
            }
        }
        TailShape::DotStop => {
            if h_shape == HeadShape::ConnectVert || a.dot_tail_chained {
                w *= kana_mult;
            } else {
                let e_w = (base_hw * params.dot_end_w).max(w);
                w += (e_w - w) * t.powf(1.1);
            }
        }
        _ => {}
    }

    w.max(0.35)
}

fn build_curved_centerline<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    cl: &Centerline,
    params: &GothicParams,
    ref_params: Option<&GothicParams>,
    out: &mut S,
) {
    let len = cl.approx_len();
    if len < 0.2 {
        return;
    }
    let n = ((len / 6.0).ceil() as usize).clamp(14, 28);
    let (p0, t0) = cl.eval_pos_tan(0.0);
    let (pn, tn) = cl.eval_pos_tan(1.0);
    let mut role = classify_curved_role(head, tail, p0, pn, cl, len, 62.0, a.dot_tail_chained);
    let is_horiz_quad =
        matches!(cl, Centerline::Quad(_)) && (pn.x - p0.x).abs() > 1.75 * (pn.y - p0.y).abs();
    if is_horiz_quad {
        role.is_teardrop_dot = false;
    }
    let is_horiz_kana_bar_sweep = is_horiz_quad
        && head.head_shape() == HeadShape::ConnectVert
        && tail.tail_shape() == TailShape::SweepSharp;
    let is_cubic = cl.is_cubic();
    let is_upward_flick = !is_horiz_kana_bar_sweep
        && tail.tail_shape() == TailShape::SweepSharp
        && pn.y < p0.y - 4.0
        && pn.x > p0.x + 4.0;
    let cubic_scale = if is_cubic {
        params.cubic_width_ratio
    } else {
        1.0
    };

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
                (curved_directional_half_w(
                    tan,
                    params,
                    a.scale_h * head_sh,
                    a.scale_v * head_sv,
                    a.modifier_scale,
                ) * cubic_scale)
                    .max(0.45),
                u,
            )
        };
        let mut w = stroke_width_profile(
            base_w,
            u,
            taper_t,
            len,
            head,
            tail,
            role.is_right_sweep,
            role.is_short_dot,
            role.is_teardrop_dot,
            is_horiz_kana_bar_sweep,
            is_cubic,
            is_upward_flick,
            a,
            params,
        );
        if a.glyph_topology.is_fullwidth_kana() && a.is_cursive_kana && !a.is_kana_ornament {
            w = (w * params.cursive_kana_width_ratio).max(0.35);
        }
        if a.is_kana_ornament {
            w = (w * params.kana_ornament_scale).max(0.35);
        }
        samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: w,
            bot_w: w,
        });
    }

    // Extend start on Corner/Connect/Open so curve joints meet without hairline counter cracks
    let start_ext = match head.head_shape() {
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
            samples[0].top_w * params.connect_overlap
        }
        HeadShape::CornerTopLeft | HeadShape::CornerTopRight => {
            (params.horiz_half_w * a.scale_h).max(samples[0].top_w * params.corner_overhang)
        }
        HeadShape::Open => samples[0].top_w * params.open_end_ext,
        _ => 0.0,
    };
    if start_ext > 0.0 {
        samples[0].pos -= unit_or_default(t0, Vec2::new(1.0, 0.0)) * start_ext;
    }

    let start_cap = RibbonCap::Flat;

    let hook_damp = (len / 56.0).clamp(0.40, 1.0);
    let end_cap = if role.is_right_sweep {
        RibbonCap::Flat
    } else {
        let last_w = samples.last().map(|s| s.top_w).unwrap_or(1.0);
        match tail.tail_shape() {
            TailShape::HookLeft => {
                let end_hw = last_w;
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        -rp.hook_left_dx * a.scale_v * hook_damp,
                        -rp.hook_left_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_gothic_hook_polygon(
                    pn,
                    tn,
                    end_hw,
                    Vec2::new(
                        -params.hook_left_dx * a.scale_v * hook_damp,
                        -params.hook_left_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_left_w * end_hw,
                    ref_vec,
                ));
                RibbonCap::Flat
            }
            TailShape::HookUpRight => {
                let end_hw = last_w;
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        rp.hook_up_dx * a.scale_v * hook_damp,
                        -rp.hook_up_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_gothic_hook_polygon(
                    pn,
                    tn,
                    end_hw,
                    Vec2::new(
                        params.hook_up_dx * a.scale_v * hook_damp,
                        -params.hook_up_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_up_w * end_hw,
                    ref_vec,
                ));
                RibbonCap::Flat
            }
            TailShape::ConnectHoriz | TailShape::ConnectVert => {
                let ext = last_w * params.connect_overlap;
                if ext > 0.0
                    && let Some(last) = samples.last_mut()
                {
                    last.pos += unit_or_default(tn, Vec2::new(1.0, 0.0)) * ext;
                }
                RibbonCap::Flat
            }
            TailShape::CornerBottomLeft
            | TailShape::CornerBottomRight
            | TailShape::CornerBottomRightAlt => {
                let ext = last_w * params.connect_overlap;
                if ext > 0.0
                    && let Some(last) = samples.last_mut()
                {
                    last.pos += unit_or_default(tn, Vec2::new(1.0, 0.0)) * ext;
                }
                RibbonCap::Flat
            }
            TailShape::Open => {
                let ext = last_w * params.open_end_ext;
                if ext > 0.0
                    && let Some(last) = samples.last_mut()
                {
                    last.pos += unit_or_default(tn, Vec2::new(1.0, 0.0)) * ext;
                }
                RibbonCap::Flat
            }
            TailShape::DotStop if a.dot_tail_chained || !role.is_short_dot => {
                let ext = last_w * params.open_end_ext;
                if ext > 0.0
                    && let Some(last) = samples.last_mut()
                {
                    last.pos += unit_or_default(tn, Vec2::new(1.0, 0.0)) * ext;
                }
                RibbonCap::Flat
            }
            _ => RibbonCap::Flat,
        }
    };

    if a.is_kana_dakuten
        && (params.kana_voiced_offset_x != 0.0 || params.kana_voiced_offset_y != 0.0)
    {
        let shift = Vec2::new(
            0.55 * params.kana_voiced_offset_x,
            0.75 * params.kana_voiced_offset_y,
        );
        for s in &mut samples {
            s.pos += shift;
        }
    }

    out.push_ribbon(samples, start_cap, end_cap);
}

#[allow(clippy::too_many_arguments)]
fn build_bend<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    p3: Point,
    is_otsu: bool,
    params: &GothicParams,
    ref_params: Option<&GothicParams>,
    out: &mut S,
) {
    let radius_src = ref_params.unwrap_or(params);
    let target_r = if is_otsu {
        radius_src.otsu_radius
    } else {
        radius_src.bend_radius
    };
    let max_r_frac = if is_otsu { 0.48 } else { 0.42 };
    let Some(bg) = BendGeometry::new(p1, p2, p3, target_r, max_r_frac) else {
        return;
    };

    let (head_sh, head_sv) = extended_head_scales(head);
    let hw1 = directional_half_w(
        bg.d1,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(0.45);
    let hw2 = directional_half_w(
        bg.d2,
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
    let ps = p1 - bg.d1 * start_ext;

    let mut samples = Vec::with_capacity(28);
    let n1 = ((bg.l1 - bg.r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    for i in 0..n1 {
        let u = i as f64 / n1 as f64;
        samples.push(RibbonSample {
            pos: ps.lerp(bg.c_in, u),
            tangent: bg.d1,
            top_w: hw1,
            bot_w: hw1,
        });
    }

    let nc = 10usize;
    for i in 0..=nc {
        let u = i as f64 / nc as f64;
        let pos = bg.corner_q.eval(u);
        let deriv = (bg.corner_q.p1 - bg.corner_q.p0) * (2.0 * (1.0 - u))
            + (bg.corner_q.p2 - bg.corner_q.p1) * (2.0 * u);
        let tan = unit_or_default(deriv, bg.d1.lerp(bg.d2, u));
        let w = hw1 + (hw2 - hw1) * u;
        samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: w,
            bot_w: w,
        });
    }

    let pe = match tail.tail_shape() {
        TailShape::ConnectHoriz | TailShape::ConnectVert => {
            p3 + bg.d2 * (hw2 * params.connect_overlap)
        }
        TailShape::HookUpRight | TailShape::HookLeft | TailShape::SweepSharp => p3,
        _ => p3 + bg.d2 * (hw2 * params.open_end_ext),
    };

    let n2 = ((bg.l2 - bg.r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    for i in 1..=n2 {
        let u = i as f64 / n2 as f64;
        let w = if tail.tail_shape() == TailShape::SweepSharp && u > params.sweep_taper_start {
            let tu = ((u - params.sweep_taper_start) / (1.0 - params.sweep_taper_start).max(0.05))
                .clamp(0.0, 1.0);
            let taper = (1.0 - tu.powf(params.sweep_taper_exp)).max(0.0);
            let tip = (hw2 * params.sweep_tip_w).max(0.30);
            tip + (hw2 - tip) * taper
        } else {
            hw2
        };
        samples.push(RibbonSample {
            pos: bg.c_out.lerp(pe, u),
            tangent: bg.d2,
            top_w: w,
            bot_w: w,
        });
    }

    let hook_damp = (bg.l2 / 56.0).clamp(0.40, 1.0);
    let end_cap = match tail.tail_shape() {
        TailShape::HookUpRight => {
            let ref_vec = ref_params.map(|rp| {
                Vec2::new(
                    rp.hook_up_dx * a.scale_v * hook_damp,
                    -rp.hook_up_dy * a.scale_v * hook_damp,
                )
            });
            out.push_path(build_gothic_hook_polygon(
                pe,
                bg.d2,
                hw2,
                Vec2::new(
                    params.hook_up_dx * a.scale_v * hook_damp,
                    -params.hook_up_dy * a.scale_v * hook_damp,
                ),
                params.hook_up_w * hw2,
                ref_vec,
            ));
            RibbonCap::Flat
        }
        TailShape::HookLeft => {
            let ref_vec = ref_params.map(|rp| {
                Vec2::new(
                    -rp.hook_left_dx * a.scale_v * hook_damp,
                    -rp.hook_left_dy * a.scale_v * hook_damp,
                )
            });
            out.push_path(build_gothic_hook_polygon(
                pe,
                bg.d2,
                hw2,
                Vec2::new(
                    -params.hook_left_dx * a.scale_v * hook_damp,
                    -params.hook_left_dy * a.scale_v * hook_damp,
                ),
                params.hook_left_w * hw2,
                ref_vec,
            ));
            RibbonCap::Flat
        }
        _ => RibbonCap::Flat,
    };

    out.push_ribbon(samples, RibbonCap::Flat, end_cap);
}

fn build_gothic_hook_polygon(
    anchor: Point,
    stem_dir: Vec2,
    stem_hw: f64,
    hook_vec: Vec2,
    heel_hw: f64,
    ref_hook_vec: Option<Vec2>,
) -> BezPath {
    let decision_vec = ref_hook_vec.unwrap_or(hook_vec);
    let decision_len = decision_vec.hypot();
    let mut path = BezPath::new();
    if decision_len < 0.5 {
        return path;
    }
    let sdir = unit_or_default(stem_dir, Vec2::new(0.0, 1.0));
    let len = hook_vec.hypot();
    let hdir = if len >= 1e-6 {
        hook_vec / len
    } else {
        decision_vec / decision_len
    };
    let ref_hdir = decision_vec / decision_len;
    let mut s_perp = Vec2::new(-sdir.y, sdir.x);
    if s_perp.dot(ref_hdir) < 0.0 {
        s_perp = -s_perp;
    }
    // Inward normal to hook direction pointing back into the glyph/stem rather than protruding past anchor
    let mut n_in = Vec2::new(hdir.y, -hdir.x);
    let ref_n_in = Vec2::new(ref_hdir.y, -ref_hdir.x);
    if ref_n_in.dot(sdir) > 0.0 {
        n_in = -n_in;
    }
    let full_heel = (heel_hw * 1.65).max(0.8);
    let full_tip = (heel_hw * 0.95).max(0.6);
    let outer_base = anchor + s_perp * (stem_hw * 0.35);
    let outer_tip = anchor + hook_vec;
    let inner_tip = outer_tip + n_in * full_tip;
    let inner_base =
        anchor - sdir * (stem_hw * 0.15) + s_perp * (stem_hw * 0.35) + n_in * full_heel;

    path.move_to(outer_base);
    path.line_to(outer_tip);
    path.line_to(inner_tip);
    path.line_to(inner_base);
    path.close_path();
    if ref_hook_vec.is_none() {
        normalize_positive_winding(&mut path);
    }
    path
}
