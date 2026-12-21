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
use crate::params::MinchoParams;
use crate::ribbon::{
    RibbonCap, RibbonSample, StrokePart, build_ribbon, normalize_positive_winding, top_normal,
    unit_or_default,
};

pub(crate) trait PartSink {
    fn len(&self) -> usize;
    fn push_path(&mut self, path: BezPath);
    fn push_ribbon(&mut self, samples: Vec<RibbonSample>, start_cap: RibbonCap, end_cap: RibbonCap);
    fn translate_range(&mut self, start: usize, shift: Vec2);
}

impl PartSink for Vec<BezPath> {
    fn len(&self) -> usize {
        Vec::len(self)
    }

    fn push_path(&mut self, mut path: BezPath) {
        if !path.is_empty() {
            normalize_positive_winding(&mut path);
        }
        self.push(path);
    }

    fn push_ribbon(&mut self, samples: Vec<RibbonSample>, start_cap: RibbonCap, end_cap: RibbonCap) {
        self.push(build_ribbon(&samples, start_cap, end_cap));
    }

    fn translate_range(&mut self, start: usize, shift: Vec2) {
        let af = Affine::translate(shift);
        for p in &mut self[start..] {
            p.apply_affine(af);
        }
    }
}

impl PartSink for Vec<StrokePart> {
    fn len(&self) -> usize {
        Vec::len(self)
    }

    fn push_path(&mut self, path: BezPath) {
        self.push(StrokePart::Path(path));
    }

    fn push_ribbon(&mut self, samples: Vec<RibbonSample>, start_cap: RibbonCap, end_cap: RibbonCap) {
        self.push(StrokePart::Ribbon {
            samples,
            start_cap,
            end_cap,
        });
    }

    fn translate_range(&mut self, start: usize, shift: Vec2) {
        let af = Affine::translate(shift);
        let shift_cap = |cap: &mut RibbonCap| {
            if let RibbonCap::Custom(c) = cap {
                c.p1 += shift;
                c.p2 += shift;
                c.p3 += shift;
            }
        };
        for part in &mut self[start..] {
            match part {
                StrokePart::Path(p) => p.apply_affine(af),
                StrokePart::Ribbon {
                    samples,
                    start_cap,
                    end_cap,
                } => {
                    for s in samples {
                        s.pos += shift;
                    }
                    shift_cap(start_cap);
                    shift_cap(end_cap);
                }
            }
        }
    }
}

/// Options controlling KAGE glyph synthesis.
#[derive(Debug, Clone)]
pub struct RenderOptions {
    pub params: MinchoParams,
    pub max_depth: usize,
    pub remove_overlaps: bool,
}

impl Default for RenderOptions {
    fn default() -> Self {
        Self {
            params: MinchoParams::default(),
            max_depth: 12,
            remove_overlaps: false,
        }
    }
}

impl StrokeStylist for MinchoParams {
    fn density_config(&self) -> DensityConfig {
        DensityConfig::from_mincho(self)
    }

    fn framing_affine(&self) -> Affine {
        framing_affine_xy(self.scale_x, self.scale_y, self.offset_x, self.offset_y)
    }

    fn framing_affine_for_topology(&self, topo: &GlyphTopology) -> Affine {
        if !topo.is_fullwidth_kana() {
            return self.framing_affine();
        }
        let [bx0, by0, bx1, by1] = topo.base_bbox;
        let kh = (by1 - by0).max(0.0);
        let kcx = 0.5 * (bx0 + bx1);
        let kcy = 0.5 * (by0 + by1);
        let is_small_kana = kcy >= 115.0 && kh > 10.0 && kh < 140.0;

        let sx = self.scale_x * self.kana_scale_x;
        let sy = self.scale_y * self.kana_scale_y;
        let ox = self.offset_x + self.kana_offset_x;
        let oy = self.offset_y + self.kana_offset_y;
        let base_af = framing_affine_xy(sx, sy, ox, oy);

        if is_small_kana && (self.small_kana_scale - 1.0).abs() > 1e-6 {
            let local = Affine::translate(Vec2::new(kcx, kcy))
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

/// Expand and render a named glyph from a `GlyphStore` into a `kurbo::BezPath`.
pub fn render_glyph<S: GlyphStore + ?Sized>(
    store: &S,
    name: &str,
    options: &RenderOptions,
) -> Result<BezPath, EngineError> {
    let expanded = expand_glyph(store, name, options.max_depth);
    render_strokes(&expanded.strokes, options)
}

/// Expand and render a raw KAGE definition string into a `kurbo::BezPath`.
pub fn render_kage<S: GlyphStore + ?Sized>(
    store: &S,
    kage: &str,
    options: &RenderOptions,
) -> Result<BezPath, EngineError> {
    let expanded = expand_kage(store, kage, options.max_depth);
    render_strokes(&expanded.strokes, options)
}

/// Synthesize a Mincho `kurbo::BezPath` from already-expanded KAGE primitive strokes.
pub fn render_strokes(
    strokes: &[ExpandedStroke],
    options: &RenderOptions,
) -> Result<BezPath, EngineError> {
    render_stylist_strokes(&options.params, strokes, options.remove_overlaps)
}

/// Synthesize one Mincho `kurbo::BezPath` per input stroke in `strokes`.
///
/// Density and corner context are computed across the entire glyph, and the same
/// EM framing affine is applied so concatenating the outputs matches `render_strokes`.
pub fn render_strokes_per_stroke(
    strokes: &[ExpandedStroke],
    options: &RenderOptions,
) -> Result<Vec<BezPath>, EngineError> {
    render_stylist_strokes_per_stroke(&options.params, strokes, options.remove_overlaps)
}

/// Render one stroke with a previously computed neighborhood. This keeps
/// density, chaining and serif decisions fixed during local fitting.
pub fn render_analyzed_stroke(a: &AnalyzedStroke<'_>, params: &MinchoParams) -> BezPath {
    let mut parts = Vec::with_capacity(4);
    params.build_stroke(a, &mut parts);
    let mut path = BezPath::new();
    crate::geometry::append_paths(&mut path, parts);
    path.apply_affine(params.framing_affine_for_topology(&a.glyph_topology));
    path
}

/// Synthesize only the Mincho `kurbo::BezPath` elements belonging to `target_entry_idx`,
/// while computing full-glyph density and corner context from all `strokes`.
pub fn render_strokes_for_source_entry(
    strokes: &[ExpandedStroke],
    sources: &[usize],
    target_entry_idx: usize,
    options: &RenderOptions,
) -> BezPath {
    render_stylist_strokes_for_source_entry(&options.params, strokes, sources, target_entry_idx)
}

#[inline]
fn clamp_outside_start_cap(anchor: Point, tangent: Vec2, pt: Point) -> Point {
    let t = unit_or_default(tangent, Vec2::new(0.0, 1.0));
    let d = (pt - anchor).dot(t);
    if d > -0.55 {
        pt - t * (d + 0.55)
    } else {
        pt
    }
}

fn ordered_start_cap(
    anchor: Point,
    tangent: Vec2,
    a: Point,
    b: Point,
    ref_pair: Option<(Point, Point)>,
    clamp_outside: bool,
) -> RibbonCap {
    let n = top_normal(tangent);
    let (ra, rb) = ref_pair.unwrap_or((a, b));
    let (a, b) = if clamp_outside {
        (
            clamp_outside_start_cap(anchor, tangent, a),
            clamp_outside_start_cap(anchor, tangent, b),
        )
    } else {
        (a, b)
    };
    if (ra - anchor).dot(n) <= (rb - anchor).dot(n) {
        RibbonCap::custom2(a, b)
    } else {
        RibbonCap::custom2(b, a)
    }
}

#[inline]
fn directional_half_w(
    tangent: Vec2,
    params: &MinchoParams,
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
        0.3,
    )
}

fn curved_directional_half_w(
    tangent: Vec2,
    params: &MinchoParams,
    scale_h: f64,
    scale_v: f64,
    mod_scale: f64,
) -> f64 {
    let t = unit_or_default(tangent, Vec2::new(1.0, 0.0));
    let sin2 = t.y * t.y;
    let h = (params.horiz_half_w * 1.15) * scale_h;
    let c = params.curve_half_w * scale_v;
    let frac =
        (sin2 * params.diag_contrast + (1.0 - params.diag_contrast) * sin2.sqrt()).powf(0.70);
    let blend = h + (c - h) * frac;
    (blend * mod_scale).max(0.35)
}

fn build_analyzed_stroke(a: &AnalyzedStroke<'_>, params: &MinchoParams, out: &mut Vec<BezPath>) {
    build_analyzed_stroke_into(a, params, None, out);
}

pub(crate) fn build_analyzed_stroke_parts(
    a: &AnalyzedStroke<'_>,
    params: &MinchoParams,
    ref_params: &MinchoParams,
    out: &mut Vec<StrokePart>,
) {
    build_analyzed_stroke_into(a, params, Some(ref_params), out);
}

fn with_kana_params(params: &MinchoParams, effective_stroke_count: usize) -> MinchoParams {
    let mut p = *params;
    let r_base = p.kana_width_ratio.clamp(0.5, 1.5);
    let cubic_base = p.kana_cubic_ratio.clamp(0.7, 1.4);
    let (r, cubic_r) = if p.kana_dense_damp > 0.0 && effective_stroke_count > 8 {
        let t = ((effective_stroke_count as f64 - 8.0) / 10.0).clamp(0.0, 1.0);
        let damp = (t * p.kana_dense_damp.clamp(0.0, 1.0)).clamp(0.0, 1.0);
        (
            r_base + (0.94 - r_base) * damp,
            cubic_base + (0.96 - cubic_base) * damp,
        )
    } else {
        (r_base, cubic_base)
    };
    p.horiz_half_w *= r;
    p.vert_half_w *= r;
    p.curve_half_w *= r;
    p.dot_start_w *= r;
    if p.kana_chain_smooth > 0.0 {
        p.dot_end_w *= (1.0 + (r - 1.0) * 0.72).max(0.85);
    } else {
        p.dot_end_w *= r;
    }
    p.right_sweep_start_w *= r;
    p.right_sweep_max_w *= r;
    p.cubic_width_ratio = (p.cubic_width_ratio * cubic_r).clamp(0.5, 1.35);
    if p.kana_contrast_boost > 0.0 {
        let b = p.kana_contrast_boost.clamp(0.0, 0.75);
        p.diag_contrast = (p.diag_contrast + b).clamp(0.0, 0.92);
        p.curve_half_w *= 1.0 + 0.18 * b;
        p.horiz_half_w *= 1.0 - 0.10 * b;
    }
    p
}

fn with_latin_params(params: &MinchoParams) -> MinchoParams {
    let mut p = *params;
    let r = p.latin_width_ratio.clamp(0.7, 1.5);
    p.horiz_half_w *= r;
    p.vert_half_w *= r;
    p.curve_half_w *= r;
    p.dot_start_w *= r;
    p.dot_end_w *= r;
    p.cubic_width_ratio = (p.cubic_width_ratio * (1.0 + (r - 1.0) * 0.7)).clamp(0.5, 1.25);
    p
}

fn build_analyzed_stroke_into<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    params: &MinchoParams,
    ref_params: Option<&MinchoParams>,
    out: &mut S,
) {
    if a.is_kana_ornament && a.glyph_topology.is_halfwidth_kana() {
        return;
    }
    let eff_strokes = a.glyph_topology.effective_stroke_count;
    let kana_scaled = a.glyph_topology.is_fullwidth_kana()
        && ((params.kana_width_ratio - 1.0).abs() > 1e-12
            || (params.kana_cubic_ratio - 1.0).abs() > 1e-12
            || params.kana_contrast_boost > 0.0
            || params.kana_dense_damp > 0.0
            || params.kana_chain_smooth > 0.0);
    let latin_scaled = !kana_scaled
        && a.glyph_topology.is_halfwidth_latin_like()
        && (params.latin_width_ratio - 1.0).abs() > 1e-12;
    let scaled_p;
    let scaled_ref;
    let (params, ref_params) = if kana_scaled {
        scaled_p = with_kana_params(params, eff_strokes);
        scaled_ref = ref_params.map(|rp| with_kana_params(rp, eff_strokes));
        (&scaled_p, scaled_ref.as_ref())
    } else if latin_scaled {
        scaled_p = with_latin_params(params);
        scaled_ref = ref_params.map(with_latin_params);
        (&scaled_p, scaled_ref.as_ref())
    } else {
        (params, ref_params)
    };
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
}

#[allow(clippy::too_many_arguments)]
fn build_straight<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    params: &MinchoParams,
    ref_params: Option<&MinchoParams>,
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
        // Ensure canonical left-to-right direction for horizontal bar uroko/entry logic
        let (s, e, h_code, t_code) = if p2.x >= p1.x {
            (p1, p2, head, tail)
        } else {
            (p2, p1, tail, head)
        };
        let d = unit_or_default(e - s, Vec2::new(1.0, 0.0));
        let n_up = Vec2::new(d.y, -d.x);
        let h_scale = if (params.horiz_density_ratio - 1.0).abs() < 1e-12 {
            a.scale_h
        } else {
            (1.0 - (1.0 - a.scale_h) * params.horiz_density_ratio.clamp(0.0, 1.0))
                .clamp(params.density_min_scale, 1.0)
        };
        let is_enclosed_horiz = matches!(
            h_code.head_shape(),
            HeadShape::ConnectHoriz | HeadShape::ConnectVert
        ) && matches!(
            t_code.tail_shape(),
            TailShape::ConnectHoriz | TailShape::ConnectVert | TailShape::CornerBottomRight
        );
        let enc_ratio = if is_enclosed_horiz {
            params.horiz_enclosed_ratio
        } else {
            1.0
        };
        let hw = (params.horiz_half_w * h_scale * enc_ratio * head_sh * a.modifier_scale).max(0.45);

        let left_ext = match h_code.head_shape() {
            HeadShape::ConnectHoriz | HeadShape::ConnectVert => 0.0,
            HeadShape::CornerTopLeft => hw * 0.5,
            _ => hw * 0.85 * a.horiz_left_ext_scale,
        };
        let right_ext = match t_code.tail_shape() {
            TailShape::ConnectHoriz | TailShape::ConnectVert | TailShape::CornerBottomRight => 0.0,
            TailShape::Open => hw * 0.5,
            _ => hw * 0.5,
        };

        let ps = s - d * left_ext;
        let pe = e + d * right_ext;

        let mut p = BezPath::new();
        p.move_to(ps + n_up * hw);

        // Top edge + optional Mincho uroko at right end
        if t_code.tail_shape() == TailShape::Open {
            let short_damp = (len / params.uroko_short_threshold.max(1.0)).clamp(0.25, 1.0);
            let uw = (params.uroko_w * a.uroko_scale * short_damp).min(len * 0.65);
            let uh = params.uroko_h * a.uroko_scale * short_damp;
            let emit_uroko = if let Some(rp) = ref_params {
                let r_damp = (len / rp.uroko_short_threshold.max(1.0)).clamp(0.25, 1.0);
                let r_uw = (rp.uroko_w * a.uroko_scale * r_damp).min(len * 0.65);
                let r_uh = rp.uroko_h * a.uroko_scale * r_damp;
                r_uw > 1.5 && r_uh > 0.8
            } else {
                uw > 1.5 && uh > 0.8
            };
            if emit_uroko {
                let slope_start = pe - d * uw + n_up * hw;
                let peak = pe - d * (uw * 0.42) + n_up * (hw + uh);
                let right_tip = pe + n_up * (hw * 0.25);
                p.line_to(slope_start);
                let ctrl1 = slope_start.lerp(peak, 0.55) - n_up * (uh * params.uroko_curve * 0.3);
                p.quad_to(ctrl1, peak);
                let ctrl2 = peak.lerp(right_tip, 0.5) + d * (uw * params.uroko_curve * 0.25);
                p.quad_to(ctrl2, right_tip);
                p.line_to(pe - n_up * hw);
            } else {
                p.line_to(pe + n_up * hw);
                p.line_to(pe - n_up * hw);
            }
        } else {
            p.line_to(pe + n_up * hw);
            p.line_to(pe - n_up * hw);
        }

        // Bottom edge back to start
        p.line_to(ps - n_up * hw);
        if matches!(h_code.head_shape(), HeadShape::Open | HeadShape::ThinStart) {
            p.line_to(ps - d * (hw * 0.35 * a.horiz_left_ext_scale));
        }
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

        let samples = 10usize;
        let mut ribbon = Vec::with_capacity(samples);
        for i in 0..samples {
            let t = i as f64 / (samples - 1) as f64;
            let pos = s.lerp(e, t);
            let mut w = hw;
            if t < 0.15 && matches!(h_code.head_shape(), HeadShape::Open) {
                w += params.vert_head_slant * a.scale_v * (1.0 - t / 0.15) * 0.35;
            }
            if t > 0.85 && matches!(t_code.tail_shape(), TailShape::Open) {
                w += params.vert_tail_bulge * a.scale_v * ((t - 0.85) / 0.15);
            }
            if matches!(h_code.head_shape(), HeadShape::ThinStart) && t < 0.25 {
                w *= 0.45 + 0.55 * (t / 0.25);
            }
            ribbon.push(RibbonSample {
                pos,
                tangent: d,
                top_w: w,
                bot_w: w,
            });
        }

        let start_cap = match h_code.head_shape() {
            HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
                RibbonCap::Flat
            }
            HeadShape::CornerTopLeft => {
                let over = params.corner_tl_overhang * a.scale_v;
                let left_pt = s + Vec2::new(-hw - over * 0.5, -over);
                let right_pt = s + Vec2::new(hw, 0.0);
                RibbonCap::custom2(left_pt, right_pt)
            }
            HeadShape::CornerTopRight => {
                let ex = params.corner_tr_extra_x * a.scale_v;
                let ey = params.corner_tr_extra_y * a.scale_v;
                RibbonCap::custom3(
                    s + Vec2::new(-hw * 0.9, -ey * 0.55),
                    s + Vec2::new(hw * 0.35, -ey),
                    s + Vec2::new(hw + ex, ey * 0.15),
                )
            }
            _ => {
                // Classic Mincho 打ち込み on top of vertical stem
                let ex = params.vert_head_extra_x * a.scale_v;
                let ey = params.vert_head_extra_y * a.scale_v;
                let sl = params.vert_head_slant * a.scale_v;
                let p_left = s + Vec2::new(-hw - ex * 0.45, -ey);
                let p_right = s + Vec2::new(hw + sl, ey * 0.35);
                RibbonCap::custom2(p_left, p_right)
            }
        };

        let len_damp = (len / 28.0).clamp(0.55, 1.0);
        let hook_damp = (len / 42.0).clamp(0.55, 1.0) * a.hook_clearance_scale;
        let end_cap = match t_code.tail_shape() {
            TailShape::ConnectHoriz | TailShape::ConnectVert => RibbonCap::Flat,
            TailShape::CornerBottomLeft => {
                let ext = params.box_bottom_overhang
                    * a.scale_v
                    * len_damp
                    * if t_code.opt > 0 { 1.15 } else { 1.0 };
                let bl = e + Vec2::new(-hw, ext);
                let br = e + Vec2::new(hw, ext * 0.45);
                RibbonCap::custom2(br, bl)
            }
            TailShape::CornerBottomRight | TailShape::CornerBottomRightAlt => {
                let ext = params.box_bottom_overhang
                    * a.scale_v
                    * len_damp
                    * params.box_bottom_right_ratio;
                let br = e + Vec2::new(hw, ext * 0.5);
                let bl = e + Vec2::new(-hw, ext * 0.85);
                RibbonCap::custom2(br, bl)
            }
            TailShape::SweepSharp => RibbonCap::Pointed { tip_ext: hw * 1.4 },
            TailShape::HookLeft => {
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        -rp.hook_left_dx * a.scale_v * hook_damp,
                        -rp.hook_left_dy * a.scale_v * hook_damp,
                    )
                });
                let hook_path = build_hook_polygon(
                    e,
                    d,
                    hw,
                    Vec2::new(
                        -params.hook_left_dx * a.scale_v * hook_damp,
                        -params.hook_left_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_left_w * hw,
                    ref_vec,
                );
                out.push_path(hook_path);
                RibbonCap::Round { bulge: 0.45 }
            }
            TailShape::HookUpRight => {
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        rp.hook_up_dx * a.scale_v * hook_damp,
                        -rp.hook_up_dy * a.scale_v * hook_damp,
                    )
                });
                let hook_path = build_hook_polygon(
                    e,
                    d,
                    hw,
                    Vec2::new(
                        params.hook_up_dx * a.scale_v * hook_damp,
                        -params.hook_up_dy * a.scale_v * hook_damp,
                    ),
                    params.hook_up_w * hw,
                    ref_vec,
                );
                out.push_path(hook_path);
                RibbonCap::Round { bulge: 0.45 }
            }
            _ => RibbonCap::Round { bulge: 0.35 },
        };

        out.push_ribbon(ribbon, start_cap, end_cap);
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
    let role = classify_straight_role(head, tail, p1, p2, len, 72.0, a.dot_tail_chained);
    let samples = 12usize;
    let mut ribbon = Vec::with_capacity(samples);
    for i in 0..samples {
        let t = i as f64 / (samples - 1) as f64;
        let pos = p1.lerp(p2, t);
        let w = stroke_width_profile(
            base_hw,
            t,
            t,
            head,
            tail,
            role.is_right_sweep,
            role.is_short_dot,
            role.is_teardrop_dot,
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
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
            RibbonCap::Flat
        }
        HeadShape::ThinStart => RibbonCap::Round { bulge: 0.55 },
        _ => RibbonCap::Round { bulge: 0.45 },
    };
    let end_cap = match tail.tail_shape() {
        TailShape::SweepSharp => RibbonCap::Pointed {
            tip_ext: base_hw * 1.2,
        },
        TailShape::ConnectHoriz | TailShape::ConnectVert => RibbonCap::Flat,
        _ => RibbonCap::Round { bulge: 0.5 },
    };
    out.push_ribbon(ribbon, start_cap, end_cap);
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
    params: &MinchoParams,
) -> f64 {
    let h_shape = head.head_shape();
    let t_shape = tail.tail_shape();

    // Teardrop dot (点) vs long Kana curve ending with DotStop
    if h_shape == HeadShape::ThinStart && t_shape == TailShape::DotStop {
        let s_w = params.dot_start_w * a.scale_v * a.modifier_scale;
        let e_w = params.dot_end_w * a.scale_v * a.modifier_scale;
        if is_teardrop_dot {
            let ds = a.dot_clearance_scale;
            let ds_sw = s_w * ds.powf(1.35);
            let ds_ew = e_w * (0.62 + 0.38 * ds);
            if is_short_dot {
                let exp = params.dot_taper_exp / ds.sqrt();
                return (ds_sw + (ds_ew - ds_sw) * t.powf(exp)).max(0.25);
            } else {
                let start = (ds_sw * 1.45).max(base_hw * 0.65);
                return (start + (ds_ew - start) * t.powf(0.62)).max(0.25);
            }
        } else {
            // Kana/non-teardrop curved DotStop (6:7:8 cubic arcs, chained 2:7:8 entry
            // segments feeding head=32:tail=8, upward/horizontal 2:7:8)
            let target = (base_hw * 0.94).min(e_w);
            let start = (s_w * 0.95).min(target * 0.55);
            return (start + (target - start) * t.powf(0.75)).max(0.25);
        }
    }

    // Right sweep (右払い / 捺): peak at t=0.88 and gentle taper 1.0->0.88 before flared foot
    if is_right_sweep {
        let s_w = params.right_sweep_start_w * a.scale_v * a.modifier_scale;
        let max_w = params.right_sweep_max_w * a.scale_v * a.modifier_scale;
        let w = if t < 0.88 {
            s_w + (max_w - s_w) * (t / 0.88).powf(1.08)
        } else {
            let u = (t - 0.88) / 0.12;
            max_w * (1.0 - 0.12 * u)
        };
        return w.max(0.25);
    }

    let mut w = base_hw;

    if h_shape == HeadShape::ThinStart && t < 0.32 {
        let u = t / 0.32;
        let r = params.sweep_head_ratio;
        w *= r + (1.0 - r) * u;
    }

    match t_shape {
        TailShape::SweepSharp => {
            let mut tip = (params.sweep_tip_w * a.modifier_scale).max(0.25);
            if a.sweep_tail_joined && params.joined_sweep_tip_ratio > 0.0 {
                let joined_floor = (params.horiz_half_w
                    * a.scale_h
                    * params.joined_sweep_tip_ratio
                    * a.modifier_scale)
                    .max(0.25);
                tip = tip.max(joined_floor);
            }
            let taper = (1.0 - taper_t.powf(params.sweep_taper_exp)).max(0.0);
            w = tip + (w - tip) * taper;
        }
        TailShape::DotStop => {
            if h_shape == HeadShape::ConnectVert {
                // Continuation curve segment (2:32:8 / 6:32:8): preserve directional width
                // without inflating to kanji teardrop dot_end_w.
                w *= 0.94;
            } else {
                let e_w = (params.dot_end_w * a.scale_v * a.modifier_scale).max(w);
                w += (e_w - w) * t.powf(1.2);
            }
        }
        _ => {}
    }

    w.max(0.25)
}

fn build_curved_centerline<S: PartSink>(
    a: &AnalyzedStroke<'_>,
    head: EndpointCode,
    tail: EndpointCode,
    cl: &Centerline,
    params: &MinchoParams,
    ref_params: Option<&MinchoParams>,
    out: &mut S,
) {
    let len = cl.approx_len();
    if len < 0.2 {
        return;
    }
    let n = ((len / 6.0).ceil() as usize).clamp(14, 28);
    let (p0, t0) = cl.eval_pos_tan(0.0);
    let (pn, tn) = cl.eval_pos_tan(1.0);
    let role = classify_curved_role(head, tail, p0, pn, cl, len, 72.0, a.dot_tail_chained);

    let split_opt = cl.straight_split();
    let (head_sh, head_sv) = extended_head_scales(head);
    let cubic_scale = if cl.is_cubic() {
        params.cubic_width_ratio
    } else {
        1.0
    };
    let is_flat_open_sweep = !cl.is_cubic()
        && split_opt.is_none()
        && head.head_shape() == HeadShape::Open
        && tail.tail_shape() == TailShape::SweepSharp
        && t0.y.abs() < t0.x.abs() * 0.6;
    let vert_hw = (params.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45);
    let dot_trim = if role.is_teardrop_dot && a.dot_start_trim > 0.0 {
        a.dot_start_trim.clamp(0.0, 0.25)
    } else {
        0.0
    };

    let mut samples = Vec::with_capacity(n + 3);
    for i in 0..n {
        let u = i as f64 / (n - 1) as f64;
        let eval_u = dot_trim + u * (1.0 - dot_trim);
        let (pos, tan) = cl.eval_pos_tan(eval_u);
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
            let mut bw = curved_directional_half_w(
                tan,
                params,
                a.scale_h * head_sh,
                a.scale_v * head_sv,
                a.modifier_scale,
            ) * cubic_scale;
            if is_flat_open_sweep && params.flat_sweep_head_boost > 0.0 && u < 0.55 {
                let target = params.curve_half_w * a.scale_v * head_sv * a.modifier_scale;
                if target > bw {
                    let decay = 1.0 - u / 0.55;
                    bw += (target - bw) * params.flat_sweep_head_boost.clamp(0.0, 1.0) * decay;
                }
            }
            (bw.max(0.45), u)
        };
        let w = stroke_width_profile(
            base_w,
            u,
            taper_t,
            head,
            tail,
            role.is_right_sweep,
            role.is_short_dot,
            role.is_teardrop_dot,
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

    if a.glyph_topology.is_fullwidth_kana() && params.kana_curvature_thin > 0.0 && samples.len() >= 4
    {
        let m = samples.len();
        let mut kappas = vec![0.0_f64; m];
        for i in 1..(m - 1) {
            let ds = (samples[i + 1].pos - samples[i - 1].pos).hypot().max(2.0);
            let dot = samples[i - 1]
                .tangent
                .dot(samples[i + 1].tangent)
                .clamp(-1.0, 1.0);
            kappas[i] = dot.acos() / ds;
        }
        kappas[0] = kappas[1] * 0.5;
        kappas[m - 1] = kappas[m - 2] * 0.5;
        let k_strength = params.kana_curvature_thin.clamp(0.0, 0.45);
        for i in 0..m {
            let prev = if i > 0 { kappas[i - 1] } else { kappas[i] };
            let next = if i + 1 < m { kappas[i + 1] } else { kappas[i] };
            let smooth_k = 0.25 * prev + 0.5 * kappas[i] + 0.25 * next;
            let excess = (smooth_k - 0.022).max(0.0);
            let factor = 1.0 - k_strength * (excess / (excess + 0.045));
            samples[i].top_w = (samples[i].top_w * factor).max(0.40);
            samples[i].bot_w = (samples[i].bot_w * factor).max(0.40);
        }
    }

    // Add flared two-sample foot extension for right sweep (右払い)
    let hook_damp = (len / 42.0).clamp(0.55, 1.0) * a.hook_clearance_scale;
    let end_cap = if role.is_right_sweep {
        let max_w = params.right_sweep_max_w * a.scale_v * a.modifier_scale;
        let foot_scale = ((195.0 - pn.x) / params.right_sweep_foot_len.max(1.0)).clamp(0.4, 1.0);
        let eff_len = params.right_sweep_foot_len * a.scale_v * foot_scale;
        let foot_dir = unit_or_default(
            Vec2::new(eff_len, params.right_sweep_foot_drop * a.scale_v),
            Vec2::new(1.0, 0.2),
        );
        samples.push(RibbonSample {
            pos: pn + foot_dir * (eff_len * 0.45),
            tangent: foot_dir,
            top_w: (max_w * 0.48).max(0.4),
            bot_w: (max_w * 0.72).max(0.5),
        });
        samples.push(RibbonSample {
            pos: pn + foot_dir * eff_len,
            tangent: foot_dir,
            top_w: params.sweep_tip_w.max(0.25),
            bot_w: params.sweep_tip_w.max(0.25),
        });
        RibbonCap::Pointed {
            tip_ext: (eff_len * 0.14).max(1.0),
        }
    } else {
        match tail.tail_shape() {
            TailShape::SweepSharp => RibbonCap::Pointed {
                tip_ext: if a.sweep_tail_joined && params.joined_sweep_tip_ratio > 0.0 {
                    0.35
                } else {
                    1.8
                },
            },
            TailShape::DotStop => RibbonCap::Round {
                bulge: if role.is_teardrop_dot && role.is_short_dot {
                    0.95
                } else if a.dot_tail_chained {
                    0.35
                } else {
                    0.55
                },
            },
            TailShape::HookLeft => {
                let end_hw = samples
                    .last()
                    .map(|s| s.top_w)
                    .unwrap_or(params.curve_half_w);
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        -rp.hook_left_dx * a.scale_v * hook_damp,
                        -rp.hook_left_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_hook_polygon(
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
                RibbonCap::Round { bulge: 0.5 }
            }
            TailShape::HookUpRight => {
                let end_hw = samples
                    .last()
                    .map(|s| s.top_w)
                    .unwrap_or(params.curve_half_w);
                let ref_vec = ref_params.map(|rp| {
                    Vec2::new(
                        rp.hook_up_dx * a.scale_v * hook_damp,
                        -rp.hook_up_dy * a.scale_v * hook_damp,
                    )
                });
                out.push_path(build_hook_polygon(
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
                RibbonCap::Round { bulge: 0.5 }
            }
            TailShape::ConnectHoriz | TailShape::ConnectVert => RibbonCap::Flat,
            _ => RibbonCap::Round { bulge: 0.55 },
        }
    };

    let ref_w0 = ref_params.map(|rp| {
        if split_opt.is_some() {
            (rp.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45)
        } else {
            let cs = if cl.is_cubic() {
                rp.cubic_width_ratio
            } else {
                1.0
            };
            let mut bw = curved_directional_half_w(
                t0,
                rp,
                a.scale_h * head_sh,
                a.scale_v * head_sv,
                a.modifier_scale,
            ) * cs;
            if is_flat_open_sweep && rp.flat_sweep_head_boost > 0.0 {
                let target = rp.curve_half_w * a.scale_v * head_sv * a.modifier_scale;
                if target > bw {
                    bw += (target - bw) * rp.flat_sweep_head_boost.clamp(0.0, 1.0);
                }
            }
            bw.max(0.45)
        }
    });

    let start_cap = match head.head_shape() {
        HeadShape::ThinConnect => RibbonCap::Round { bulge: 0.35 },
        HeadShape::ConnectVert => RibbonCap::Round { bulge: 0.22 },
        HeadShape::ConnectHoriz => RibbonCap::Flat,
        HeadShape::ThinStart => RibbonCap::Pointed { tip_ext: 0.8 },
        HeadShape::CornerTopRight => {
            let w0 = samples[0].top_w;
            let ex = params.corner_tr_extra_x * a.scale_v;
            let ey = params.corner_tr_extra_y * a.scale_v;
            let ref_pair = ref_params.zip(ref_w0).map(|(rp, rw0)| {
                let rex = rp.corner_tr_extra_x * a.scale_v;
                let rey = rp.corner_tr_extra_y * a.scale_v;
                (
                    p0 + Vec2::new(-rw0 * 0.85, -rey),
                    p0 + Vec2::new(rw0 + rex, -rey * 0.35),
                )
            });
            ordered_start_cap(
                p0,
                t0,
                p0 + Vec2::new(-w0 * 0.85, -ey),
                p0 + Vec2::new(w0 + ex, -ey * 0.35),
                ref_pair,
                params.min_tip_angle_ratio > 0.0,
            )
        }
        HeadShape::Open if t0.y.abs() >= t0.x.abs() * 0.6 => {
            let w0 = samples[0].top_w;
            let ex = params.vert_head_extra_x * a.scale_v * 0.8;
            let ey = params.vert_head_extra_y * a.scale_v * 0.8;
            let sl = params.vert_head_slant * a.scale_v * 0.8;
            let ref_pair = ref_params.zip(ref_w0).map(|(rp, rw0)| {
                let rex = rp.vert_head_extra_x * a.scale_v * 0.8;
                let rey = rp.vert_head_extra_y * a.scale_v * 0.8;
                let rsl = rp.vert_head_slant * a.scale_v * 0.8;
                (
                    p0 + Vec2::new(-rw0 - rex * 0.4, -rey),
                    p0 + Vec2::new(rw0 + rsl, rey * 0.3),
                )
            });
            ordered_start_cap(
                p0,
                t0,
                p0 + Vec2::new(-w0 - ex * 0.4, -ey),
                p0 + Vec2::new(w0 + sl, ey * 0.3),
                ref_pair,
                params.min_tip_angle_ratio > 0.0,
            )
        }
        _ => RibbonCap::Round { bulge: 0.5 },
    };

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
    params: &MinchoParams,
    ref_params: Option<&MinchoParams>,
    out: &mut S,
) {
    let radius_src = ref_params.unwrap_or(params);
    let target_r = if is_otsu {
        radius_src.bend_radius * 2.8
    } else {
        radius_src.bend_radius
    };
    let max_r_frac = if is_otsu { 0.48 } else { 0.44 };
    let Some(bg) = BendGeometry::new(p1, p2, p3, target_r, max_r_frac) else {
        return;
    };

    let mut samples = Vec::with_capacity(28);

    // First leg: p1 -> c_in
    let (head_sh, head_sv) = extended_head_scales(head);
    let n1 = ((bg.l1 - bg.r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    let v_hw = (params.vert_half_w * a.scale_v * head_sv * a.modifier_scale).max(0.45);
    let hw1 = directional_half_w(
        bg.d1,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(0.45);
    let has_hook = matches!(
        tail.tail_shape(),
        TailShape::HookUpRight | TailShape::HookLeft
    );
    let hw2 = directional_half_w(
        bg.d2,
        params,
        a.scale_h * head_sh,
        a.scale_v * head_sv,
        a.modifier_scale,
    )
    .max(v_hw * params.bend_horiz_ratio)
    .max(0.45);

    for i in 0..n1 {
        let u = i as f64 / n1 as f64;
        samples.push(RibbonSample {
            pos: p1.lerp(bg.c_in, u),
            tangent: bg.d1,
            top_w: hw1,
            bot_w: hw1,
        });
    }

    // Rounded corner: c_in -> c_out via p2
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

    // Second leg: c_out -> p3
    let n2 = ((bg.l2 - bg.r) / 8.0).ceil().clamp(4.0, 10.0) as usize;
    for i in 1..=n2 {
        let u = i as f64 / n2 as f64;
        let swell = if has_hook && u > 0.65 {
            1.0 + 0.10 * ((u - 0.65) / 0.35)
        } else {
            1.0
        };
        samples.push(RibbonSample {
            pos: bg.c_out.lerp(p3, u),
            tangent: bg.d2,
            top_w: hw2 * swell,
            bot_w: hw2 * swell,
        });
    }

    let ref_hw1 = ref_params.map(|rp| {
        directional_half_w(
            bg.d1,
            rp,
            a.scale_h * head_sh,
            a.scale_v * head_sv,
            a.modifier_scale,
        )
        .max(0.45)
    });

    let start_cap = match head.head_shape() {
        HeadShape::ConnectHoriz | HeadShape::ConnectVert | HeadShape::ThinConnect => {
            RibbonCap::Flat
        }
        HeadShape::CornerTopRight => {
            let ex = params.corner_tr_extra_x * a.scale_v;
            let ey = params.corner_tr_extra_y * a.scale_v;
            let ref_pair = ref_params.zip(ref_hw1).map(|(rp, rhw1)| {
                let rex = rp.corner_tr_extra_x * a.scale_v;
                let rey = rp.corner_tr_extra_y * a.scale_v;
                (
                    p1 + Vec2::new(-rhw1 * 0.85, -rey),
                    p1 + Vec2::new(rhw1 + rex, -rey * 0.35),
                )
            });
            ordered_start_cap(
                p1,
                bg.d1,
                p1 + Vec2::new(-hw1 * 0.85, -ey),
                p1 + Vec2::new(hw1 + ex, -ey * 0.35),
                ref_pair,
                false,
            )
        }
        HeadShape::Open if bg.d1.y.abs() >= bg.d1.x.abs() * 0.5 => {
            let ex = params.vert_head_extra_x * a.scale_v;
            let ey = params.vert_head_extra_y * a.scale_v;
            let sl = params.vert_head_slant * a.scale_v;
            let ref_pair = ref_params.zip(ref_hw1).map(|(rp, rhw1)| {
                let rex = rp.vert_head_extra_x * a.scale_v;
                let rey = rp.vert_head_extra_y * a.scale_v;
                let rsl = rp.vert_head_slant * a.scale_v;
                (
                    p1 + Vec2::new(-rhw1 - rex * 0.4, -rey),
                    p1 + Vec2::new(rhw1 + rsl, rey * 0.35),
                )
            });
            ordered_start_cap(
                p1,
                bg.d1,
                p1 + Vec2::new(-hw1 - ex * 0.4, -ey),
                p1 + Vec2::new(hw1 + sl, ey * 0.35),
                ref_pair,
                params.min_tip_angle_ratio > 0.0,
            )
        }
        _ => RibbonCap::Round { bulge: 0.45 },
    };

    let hook_damp = (bg.l2 / 42.0).clamp(0.55, 1.0) * a.hook_clearance_scale;
    let end_cap = match tail.tail_shape() {
        TailShape::HookUpRight => {
            let ref_vec = ref_params.map(|rp| {
                Vec2::new(
                    rp.hook_up_dx * a.scale_v * hook_damp,
                    -rp.hook_up_dy * a.scale_v * hook_damp,
                )
            });
            out.push_path(build_hook_polygon(
                p3,
                bg.d2,
                hw2,
                Vec2::new(
                    params.hook_up_dx * a.scale_v * hook_damp,
                    -params.hook_up_dy * a.scale_v * hook_damp,
                ),
                params.hook_up_w * hw2,
                ref_vec,
            ));
            RibbonCap::Round { bulge: 0.55 }
        }
        TailShape::HookLeft => {
            let ref_vec = ref_params.map(|rp| {
                Vec2::new(
                    -rp.hook_left_dx * a.scale_v * hook_damp,
                    -rp.hook_left_dy * a.scale_v * hook_damp,
                )
            });
            out.push_path(build_hook_polygon(
                p3,
                bg.d2,
                hw2,
                Vec2::new(
                    -params.hook_left_dx * a.scale_v * hook_damp,
                    -params.hook_left_dy * a.scale_v * hook_damp,
                ),
                params.hook_left_w * hw2,
                ref_vec,
            ));
            RibbonCap::Round { bulge: 0.55 }
        }
        TailShape::SweepSharp => RibbonCap::Pointed { tip_ext: hw2 * 1.2 },
        TailShape::ConnectHoriz | TailShape::ConnectVert => RibbonCap::Flat,
        _ => RibbonCap::Round { bulge: 0.5 },
    };

    out.push_ribbon(samples, start_cap, end_cap);
}

fn build_hook_polygon(
    anchor: Point,
    _stem_tan: Vec2,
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
    let len = hook_vec.hypot();
    let dir = if len >= 1e-6 {
        hook_vec / len
    } else {
        decision_vec / decision_len
    };
    let n = Vec2::new(dir.y, -dir.x);
    let base = anchor - dir * (stem_hw * 0.35);
    let tip = anchor + hook_vec;
    let heel_a = base + n * heel_hw;
    let heel_b = base - n * heel_hw;
    let mid_a = anchor.lerp(tip, 0.45) + n * (heel_hw * 0.35);
    let mid_b = anchor.lerp(tip, 0.45) - n * (heel_hw * 0.35);

    path.move_to(heel_a);
    path.quad_to(mid_a, tip);
    path.quad_to(mid_b, heel_b);
    path.close_path();
    if ref_hook_vec.is_none() {
        normalize_positive_winding(&mut path);
    }
    path
}
