//! Synchronized multi-master outline synthesis across weight masters (`300..=700`).
//!
//! Guarantees identical contour counts, command sequences (`MoveTo`, `LineTo`, `QuadTo`,
//! `CurveTo`, `ClosePath`), and winding orientations across all masters so OpenType `CFF2`
//! charstrings and TrueType `gvar` tables compile with zero incompatible outlines.

use kurbo::{BezPath, PathEl, Shape};
use moji_kage_format::ExpandedStroke;

use crate::analyze::{
    AnalyzedStroke, DensityConfig, analyze_strokes_with_topology,
    analyze_strokes_with_topology_and_thin_override,
};
use crate::geometry::StrokeStylist;
use crate::gothic::build_gothic_analyzed_stroke_parts;
use crate::mincho::build_analyzed_stroke_parts;
use crate::params::{GothicParams, MinchoParams};
use crate::ribbon::{
    StrokePart, build_ribbon, build_ribbon_synced, build_ribbon_synced_resampled,
    normalize_positive_winding,
};

/// Standard 4-master weight coordinates: Light (300), Regular (400, default), Medium (500), Bold (700).
pub const STANDARD_WEIGHTS: [u16; 4] = [300, 400, 500, 700];

/// Index of Regular (400) inside [`STANDARD_WEIGHTS`].
pub const DEFAULT_MASTER_INDEX: usize = 1;

/// Synchronized multi-master glyph outlines produced in EM coordinates.
#[derive(Debug, Clone)]
pub struct MultiMasterGlyph {
    pub weights: Vec<u16>,
    pub default_index: usize,
    pub paths: Vec<BezPath>,
    /// Number of stroke parts that could not be synchronized and fell back to the default master.
    pub fallback_parts: usize,
    pub finish_terminals_changed: usize,
    pub finish_feet_changed: usize,
    pub finish_crossbar_changed: usize,
}

/// Returns `true` iff two `BezPath` outlines share the exact same sequence of path command types.
pub fn paths_are_compatible(a: &BezPath, b: &BezPath) -> bool {
    let ea = a.elements();
    let eb = b.elements();
    if ea.len() != eb.len() {
        return false;
    }
    ea.iter().zip(eb.iter()).all(|(pa, pb)| {
        matches!(
            (pa, pb),
            (PathEl::MoveTo(_), PathEl::MoveTo(_))
                | (PathEl::LineTo(_), PathEl::LineTo(_))
                | (PathEl::QuadTo(..), PathEl::QuadTo(..))
                | (PathEl::CurveTo(..), PathEl::CurveTo(..))
                | (PathEl::ClosePath, PathEl::ClosePath)
        )
    })
}

/// Apply 5-channel optical pressure deltas (`[vert, horiz, serif, hook, sweep]`) to `MinchoParams`
/// without perturbing bend/otsu radii or EM framing parameters.
pub fn mincho_params_with_controls(params: &MinchoParams, delta: [f64; 5]) -> MinchoParams {
    let mut p = *params;
    let [vert, horiz, serif, hook, sweep] = delta;
    p.vert_half_w *= 1.0 + vert;
    p.curve_half_w *= 1.0 + vert;
    p.dot_start_w *= 1.0 + vert;
    p.dot_end_w *= 1.0 + vert;
    p.right_sweep_start_w *= 1.0 + vert;
    p.right_sweep_max_w *= 1.0 + vert;
    p.horiz_half_w *= 1.0 + horiz;
    p.uroko_w *= 1.0 + serif;
    p.uroko_h *= 1.0 + serif;
    p.hook_left_dx *= 1.0 + hook;
    p.hook_left_dy *= 1.0 + hook;
    p.hook_up_dx *= 1.0 + hook;
    p.hook_up_dy *= 1.0 + hook;
    p.sweep_taper_exp *= 1.0 + sweep;
    p.sweep_tip_w *= 1.0 + sweep;
    p.right_sweep_foot_len *= 1.0 + sweep;
    p.right_sweep_foot_drop *= 1.0 + sweep;
    p
}

/// Calibrated Bold (700) optical pressure controls derived from a stroke's Medium (500) controls
/// and light controls, enforcing strict per-stroke monotonicity `light < 0 < medium < bold`
/// with crowd damping on dense multi-stroke characters to preserve white counters.
pub fn mincho_bold_controls(
    medium: [f64; 5],
    light: [f64; 5],
    stroke: &AnalyzedStroke<'_>,
) -> [f64; 5] {
    let crowd_damp = stroke.scale_v.clamp(0.75, 1.0);
    let m0 = medium[0].max(0.12);
    let m1 = medium[1].max(0.10);
    let vert = (m0 * 2.35 * crowd_damp).clamp(0.32, 0.72).max(m0 + 0.14);
    let horiz = (m1 * 2.20 * crowd_damp).clamp(0.24, 0.62).max(m1 + 0.10);
    let serif = (medium[2] * 1.45).clamp(-0.10, 0.30);
    let hook = (medium[3] * 1.35).clamp(-0.10, 0.25);
    let sweep = (medium[4] * 1.30).clamp(-0.25, 0.25);
    let _ = light; // Reserved for symmetric constraint checks if needed downstream.
    [vert, horiz, serif, hook, sweep]
}

/// Calibrate Light (300) optical pressure controls with optional horizontal hairline protection
/// and dense/halfwidth-Latin moderation so Light stays strictly lighter than Regular while keeping
/// thin horizontal strokes legible at small sizes (16–24px).
pub fn calibrate_mincho_light_controls(
    raw: [f64; 5],
    stroke: &AnalyzedStroke<'_>,
    params: &MinchoParams,
    enforce_vf_floor: bool,
) -> [f64; 5] {
    if params.light_horiz_protect <= 0.0 {
        return if enforce_vf_floor {
            [raw[0].min(-0.10), raw[1].min(-0.12), raw[2], raw[3], raw[4]]
        } else {
            raw
        };
    }
    let p = params.light_horiz_protect.clamp(0.0, 1.0);
    let mut out = raw;
    if stroke.scale_v < 0.85 || stroke.glyph_topology.is_halfwidth_latin_like() {
        out[0] = (out[0] * (1.0 - 0.30 * p)).clamp(-0.22, -0.08);
    } else if enforce_vf_floor {
        out[0] = out[0].min(-0.10);
    }
    let min_h = -(0.22 - 0.13 * p);
    out[1] = (out[1] * (1.0 - 0.60 * p)).clamp(min_h, -0.04);
    out
}

/// Calibrate Bold (700) optical pressure controls with optional crowd damping to keep dense Kanji
/// counters open and tighten `ink_stddev` / `p90` without losing strong Bold contrast.
pub fn calibrate_mincho_bold_controls(
    medium: [f64; 5],
    light: [f64; 5],
    stroke: &AnalyzedStroke<'_>,
    params: &MinchoParams,
) -> [f64; 5] {
    if params.bold_crowd_damp <= 0.0 {
        return mincho_bold_controls(medium, light, stroke);
    }
    let d = params.bold_crowd_damp.clamp(0.0, 1.0);
    let floor = 0.75 - 0.17 * d;
    let crowd_v = stroke.scale_v.clamp(floor, 1.0);
    let crowd_h = stroke.scale_h.clamp(floor, 1.0);
    let m0 = medium[0].max(0.11);
    let m1 = medium[1].max(0.08);
    let vert = (m0 * 2.35 * crowd_v).clamp(0.28, 0.70).max(m0 + 0.12);
    let horiz = (m1 * (2.20 - 0.45 * d) * crowd_h)
        .clamp(0.18, 0.56)
        .max(m1 + 0.08);
    let serif = (medium[2] * 1.45 * crowd_v).clamp(-0.10, 0.28);
    let hook = (medium[3] * 1.35 * crowd_v).clamp(-0.10, 0.24);
    let sweep = (medium[4] * 1.30).clamp(-0.25, 0.25);
    let _ = light;
    [vert, horiz, serif, hook, sweep]
}

/// Parametric `MinchoParams` for arbitrary weight `300..=700` (used as fallback when the
/// neural optical model feature is disabled, or for parametric parameter inspection).
pub fn mincho_params_for_weight(base: &MinchoParams, weight: u16) -> MinchoParams {
    let w = (weight as f64).clamp(300.0, 700.0);
    let anchors: [(f64, [f64; 5]); 4] = [
        (300.0, [-0.26, -0.24, -0.10, -0.05, 0.0]),
        (400.0, [0.0, 0.0, 0.0, 0.0, 0.0]),
        (500.0, [0.22, 0.18, 0.08, 0.05, 0.0]),
        (700.0, [0.54, 0.44, 0.18, 0.12, 0.0]),
    ];
    let delta = interpolate_controls(&anchors, w);
    mincho_params_with_controls(base, delta)
}

#[inline]
fn interpolate_controls(anchors: &[(f64, [f64; 5])], w: f64) -> [f64; 5] {
    for win in anchors.windows(2) {
        let (w0, c0) = win[0];
        let (w1, c1) = win[1];
        if w <= w1 {
            let t = ((w - w0) / (w1 - w0)).clamp(0.0, 1.0);
            let mut out = [0.0; 5];
            for i in 0..5 {
                out[i] = c0[i] + (c1[i] - c0[i]) * t;
            }
            return out;
        }
    }
    anchors.last().unwrap().1
}

/// Calibrated parametric `GothicParams` across weights `300..=700` (`Light 300`, `Regular 400`,
/// `Medium 500`, `Bold 700`), preserving centerline geometry, bend radii, and Kana framing.
pub fn gothic_params_for_weight(base: &GothicParams, weight: u16) -> GothicParams {
    if weight == 400 {
        return *base;
    }
    let w = (weight as f64).clamp(300.0, 700.0);
    // Anchor tuples: (weight, stem_scale, horiz_extra_ratio, curve_extra_ratio, density_min_mult, hook_w_mult)
    let anchors: [(f64, [f64; 5]); 4] = [
        (300.0, [0.72, 0.96, 0.98, 1.06, 1.00]),
        (400.0, [1.00, 1.00, 1.00, 1.00, 1.00]),
        (500.0, [1.18, 0.99, 1.00, 0.97, 0.98]),
        (700.0, [1.48, 0.96, 0.97, 0.90, 0.92]),
    ];
    let c = interpolate_controls(&anchors, w);
    let stem = c[0];
    let horiz_extra = c[1];
    let curve_extra = c[2];
    let dens_mult = c[3];
    let hook_mult = c[4];

    let mut out = *base;
    out.vert_half_w *= stem;
    out.horiz_half_w *= stem * horiz_extra;
    out.curve_half_w *= stem * curve_extra;
    out.density_min_scale = (base.density_min_scale * dens_mult).clamp(0.42, 0.92);
    out.box_bottom_overhang *= stem.powf(0.45);
    out.hook_left_w *= hook_mult;
    out.hook_up_w *= hook_mult;
    out
}

/// Synthesize framed per-stroke Bold (700) Mincho layers using PR #73's `Pen` optical predictor
/// and synchronized white-passage protection against Regular (400).
#[cfg(feature = "optical-weights")]
pub fn render_mincho_bold_layers(
    items: &[AnalyzedStroke<'_>],
    params: &MinchoParams,
    pen: &crate::optical::Pen,
) -> Vec<BezPath> {
    let shifts = pen.predict(items, crate::optical::Response::Stroke);
    let mut base_strokes = Vec::with_capacity(items.len());
    let mut bold_strokes = Vec::with_capacity(items.len());
    for (item, row) in items.iter().zip(&shifts) {
        let mut reg_parts = Vec::with_capacity(2);
        let mut bold_parts = Vec::with_capacity(2);
        let bold_delta = calibrate_mincho_bold_controls(row[1], row[0], item, params);
        let bold_p = mincho_params_with_controls(params, bold_delta);
        build_analyzed_stroke_parts(item, params, params, &mut reg_parts);
        build_analyzed_stroke_parts(item, &bold_p, params, &mut bold_parts);
        let (synced, _) = assemble_synced_stroke_parts(vec![reg_parts, bold_parts], 0);
        base_strokes.push(synced[0].clone());
        bold_strokes.push(synced[1].clone());
    }
    let mut guarded = crate::preserve::enforce_synced(&base_strokes, bold_strokes, 1);
    let framing = items
        .first()
        .map(|it| params.framing_affine_for_topology(&it.glyph_topology))
        .unwrap_or_else(|| params.framing_affine());
    for p in &mut guarded {
        if !p.is_empty() {
            p.apply_affine(framing);
        }
    }
    guarded
}

/// Render a static Bold (700) Mincho outline using PR #73's `Pen` optical predictor
/// and synchronized white-passage protection against Regular (400).
#[cfg(feature = "optical-weights")]
pub fn render_mincho_bold_static(
    strokes: &[ExpandedStroke],
    params: &MinchoParams,
    pen: &crate::optical::Pen,
) -> BezPath {
    if strokes.is_empty() {
        return BezPath::new();
    }
    if strokes.iter().any(|s| s.is_cutout()) {
        return crate::geometry::render_stylist_strokes(params, strokes, true)
            .or_else(|_| crate::geometry::render_stylist_strokes(params, strokes, false))
            .unwrap_or_default();
    }
    let items = crate::optical::analyze(strokes, params);
    crate::optical::assembled(&render_mincho_bold_layers(&items, params, pen))
}

fn assemble_synced_stroke_parts(
    master_parts: Vec<Vec<StrokePart>>,
    default_idx: usize,
) -> (Vec<BezPath>, usize) {
    assemble_synced_stroke_parts_inner(master_parts, default_idx, false)
}

fn assemble_synced_stroke_parts_resampled(
    master_parts: Vec<Vec<StrokePart>>,
    default_idx: usize,
) -> (Vec<BezPath>, usize) {
    assemble_synced_stroke_parts_inner(master_parts, default_idx, true)
}

fn assemble_synced_stroke_parts_inner(
    master_parts: Vec<Vec<StrokePart>>,
    default_idx: usize,
    resample_ribbons: bool,
) -> (Vec<BezPath>, usize) {
    let m_count = master_parts.len();
    if m_count == 0 {
        return (Vec::new(), 0);
    }
    let ref_idx = default_idx.min(m_count - 1);
    let part_count = master_parts[ref_idx].len();
    let mut out = vec![BezPath::new(); m_count];
    let mut fallback_parts = 0usize;

    if master_parts.iter().any(|p| p.len() != part_count) {
        if resample_ribbons {
            let ref_ribbons: Vec<(usize, &Vec<_>, _, _)> = master_parts[ref_idx]
                .iter()
                .enumerate()
                .filter_map(|(idx, p)| match p {
                    StrokePart::Ribbon {
                        samples,
                        start_cap,
                        end_cap,
                    } => Some((idx, samples, *start_cap, *end_cap)),
                    StrokePart::Path(_) => None,
                })
                .collect();
            let all_same_ribbon_count = !ref_ribbons.is_empty()
                && master_parts.iter().all(|parts| {
                    parts
                        .iter()
                        .filter(|p| matches!(p, StrokePart::Ribbon { .. }))
                        .count()
                        == ref_ribbons.len()
                });
            if all_same_ribbon_count {
                let master_ribbons: Vec<Vec<(&Vec<_>, _, _)>> = master_parts
                    .iter()
                    .map(|parts| {
                        parts
                            .iter()
                            .filter_map(|p| match p {
                                StrokePart::Ribbon {
                                    samples,
                                    start_cap,
                                    end_cap,
                                } => Some((samples, *start_cap, *end_cap)),
                                StrokePart::Path(_) => None,
                            })
                            .collect()
                    })
                    .collect();
                let mut ref_anchor = kurbo::Point::ZERO;
                let mut master_anchors = vec![kurbo::Point::ZERO; m_count];
                for k in 0..ref_ribbons.len() {
                    let samples: Vec<Vec<_>> =
                        master_ribbons.iter().map(|v| v[k].0.clone()).collect();
                    let start_caps: Vec<_> = master_ribbons.iter().map(|v| v[k].1).collect();
                    let end_caps: Vec<_> = master_ribbons.iter().map(|v| v[k].2).collect();
                    if k == 0 {
                        if let Some(s0) = samples[ref_idx].first() {
                            ref_anchor = s0.pos;
                        }
                        for (m, s) in samples.iter().enumerate() {
                            if let Some(s0) = s.first() {
                                master_anchors[m] = s0.pos;
                            }
                        }
                    }
                    let mut built =
                        build_ribbon_synced_resampled(&samples, &start_caps, &end_caps, ref_idx);
                    let ref_path = &built[ref_idx];
                    if !built.iter().all(|p| paths_are_compatible(ref_path, p)) {
                        fallback_parts += 1;
                        let clone_ref = ref_path.clone();
                        for p in &mut built {
                            *p = clone_ref.clone();
                        }
                    }
                    for (dst, src) in out.iter_mut().zip(built) {
                        if !src.is_empty() {
                            dst.extend(src.iter());
                        }
                    }
                }
                for p in &master_parts[ref_idx] {
                    if let StrokePart::Path(raw) = p
                        && !raw.is_empty()
                    {
                        let mut base = raw.clone();
                        normalize_positive_winding(&mut base);
                        for (m, dst) in out.iter_mut().enumerate() {
                            let mut shifted = base.clone();
                            shifted.apply_affine(kurbo::Affine::translate(
                                master_anchors[m] - ref_anchor,
                            ));
                            dst.extend(shifted.iter());
                        }
                    }
                }
                return (out, fallback_parts);
            }
        }
        fallback_parts += 1;
        let mut ref_combined = BezPath::new();
        for part in &master_parts[ref_idx] {
            let mut p = match part {
                StrokePart::Path(path) => path.clone(),
                StrokePart::Ribbon {
                    samples,
                    start_cap,
                    end_cap,
                } => build_ribbon(samples, *start_cap, *end_cap),
            };
            if !p.is_empty() {
                normalize_positive_winding(&mut p);
                ref_combined.extend(p.iter());
            }
        }
        for path in &mut out {
            *path = ref_combined.clone();
        }
        return (out, fallback_parts);
    }

    for k in 0..part_count {
        let mut ribbons: Option<Vec<(&Vec<_>, _, _)>> = Some(Vec::with_capacity(m_count));
        for parts in &master_parts {
            if let StrokePart::Ribbon {
                samples,
                start_cap,
                end_cap,
            } = &parts[k]
            {
                if let Some(ref mut vec) = ribbons {
                    vec.push((samples, *start_cap, *end_cap));
                }
            } else {
                ribbons = None;
                break;
            }
        }

        if let Some(rib_refs) = ribbons {
            let samples: Vec<Vec<_>> = rib_refs.iter().map(|(s, _, _)| (*s).clone()).collect();
            let start_caps: Vec<_> = rib_refs.iter().map(|(_, sc, _)| *sc).collect();
            let end_caps: Vec<_> = rib_refs.iter().map(|(_, _, ec)| *ec).collect();
            let mut built = if resample_ribbons {
                build_ribbon_synced_resampled(&samples, &start_caps, &end_caps, ref_idx)
            } else {
                build_ribbon_synced(&samples, &start_caps, &end_caps, ref_idx)
            };
            let ref_path = &built[ref_idx];
            if !built
                .iter()
                .all(|p| paths_are_compatible(ref_path, p))
            {
                fallback_parts += 1;
                let clone_ref = ref_path.clone();
                for p in &mut built {
                    *p = clone_ref.clone();
                }
            }
            for (dst, src) in out.iter_mut().zip(built) {
                if !src.is_empty() {
                    dst.extend(src.iter());
                }
            }
            continue;
        }

        let mut raw_paths: Option<Vec<BezPath>> = Some(Vec::with_capacity(m_count));
        for parts in &master_parts {
            if let StrokePart::Path(p) = &parts[k] {
                if let Some(ref mut vec) = raw_paths {
                    vec.push(p.clone());
                }
            } else {
                raw_paths = None;
                break;
            }
        }

        if let Some(mut paths) = raw_paths {
            if paths[ref_idx].area() < 0.0 {
                for p in &mut paths {
                    *p = p.reverse_subpaths();
                }
            }
            let ref_path = &paths[ref_idx];
            if !paths.iter().all(|p| paths_are_compatible(ref_path, p)) {
                fallback_parts += 1;
                let clone_ref = ref_path.clone();
                for p in &mut paths {
                    *p = clone_ref.clone();
                }
            }
            for (dst, src) in out.iter_mut().zip(paths) {
                if !src.is_empty() {
                    dst.extend(src.iter());
                }
            }
        } else {
            fallback_parts += 1;
            let mut ref_path = match &master_parts[ref_idx][k] {
                StrokePart::Path(p) => p.clone(),
                StrokePart::Ribbon {
                    samples,
                    start_cap,
                    end_cap,
                } => build_ribbon(samples, *start_cap, *end_cap),
            };
            if !ref_path.is_empty() {
                normalize_positive_winding(&mut ref_path);
                for dst in &mut out {
                    dst.extend(ref_path.iter());
                }
            }
        }
    }

    (out, fallback_parts)
}

/// Contextual Mincho finish mode for variable multi-master rendering.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum VariableFinishMode {
    #[default]
    None,
    Book,
    Wide,
}

/// Configuration for optional synchronized 4-master contextual finish on Mincho VF.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct VariableFinishConfig {
    pub mode: VariableFinishMode,
    pub feet: bool,
    pub crossbar: bool,
}

impl VariableFinishConfig {
    pub fn is_active(self) -> bool {
        self.mode != VariableFinishMode::None || self.feet || self.crossbar
    }
}

/// Specification for a single master in [`MinchoMasterRenderer::render_variant_masters`].
#[derive(Debug, Clone, Copy)]
pub struct VariantMasterSpec<'a> {
    pub strokes: &'a [ExpandedStroke],
    pub weight: u16,
    pub global_thin_override: Option<f64>,
}

/// Reusable 4-master Mincho synthesizer across `[300, 400, 500, 700]`.
pub struct MinchoMasterRenderer {
    params: MinchoParams,
    #[cfg(feature = "optical-weights")]
    pen: Option<Box<crate::optical::Pen>>,
    finish: VariableFinishConfig,
}

impl MinchoMasterRenderer {
    pub fn new(params: MinchoParams) -> Self {
        Self::new_with_finish(params, VariableFinishConfig::default())
            .expect("default variable finish config")
    }

    pub fn new_with_finish(
        params: MinchoParams,
        finish: VariableFinishConfig,
    ) -> Result<Self, String> {
        if finish.feet && finish.mode == VariableFinishMode::None {
            return Err("variable finish feet requires Book or Wide mode".into());
        }
        #[cfg(not(feature = "ink-models"))]
        if finish.is_active() {
            return Err(
                "contextual variable finish requires `moji-kage-engine` compiled with `ink-models`"
                    .into(),
            );
        }
        #[cfg(feature = "ink-models")]
        if finish.is_active() {
            match finish.mode {
                VariableFinishMode::None => {}
                VariableFinishMode::Book => {
                    let _ = crate::finish::Pen::bundled_book();
                }
                VariableFinishMode::Wide => {
                    let _ = crate::finish::Pen::bundled_wide();
                }
            }
            if finish.feet {
                let _ = crate::finish::feet::Feet::bundled();
            }
            if finish.crossbar {
                let _ = crate::finish::crossbar::Stop::bundled();
            }
        }
        #[cfg(feature = "optical-weights")]
        let pen = crate::optical::Pen::parse(crate::optical::WEIGHTS)
            .ok()
            .map(Box::new);
        Ok(Self {
            params,
            #[cfg(feature = "optical-weights")]
            pen,
            finish,
        })
    }

    pub fn finish_config(&self) -> VariableFinishConfig {
        self.finish
    }

    pub fn render_masters(&self, strokes: &[ExpandedStroke]) -> MultiMasterGlyph {
        let weights = STANDARD_WEIGHTS.to_vec();
        let m_count = weights.len();
        if strokes.is_empty() {
            return MultiMasterGlyph {
                weights,
                default_index: DEFAULT_MASTER_INDEX,
                paths: vec![BezPath::new(); m_count],
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }
        if strokes.iter().any(|s| s.is_cutout()) {
            let static_path =
                crate::geometry::render_stylist_strokes(&self.params, strokes, true)
                    .or_else(|_| {
                        crate::geometry::render_stylist_strokes(&self.params, strokes, false)
                    })
                    .unwrap_or_default();
            return MultiMasterGlyph {
                weights,
                default_index: DEFAULT_MASTER_INDEX,
                paths: vec![static_path; m_count],
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }

        let cfg = DensityConfig::from_mincho(&self.params);
        let (analyzed, topo, _) = analyze_strokes_with_topology(strokes, &cfg);

        #[cfg(feature = "optical-weights")]
        let predicted = self
            .pen
            .as_deref()
            .map(|pen| pen.predict(&analyzed, crate::optical::Response::Stroke));

        let mut per_master_strokes: Vec<Vec<BezPath>> =
            vec![Vec::with_capacity(analyzed.len()); m_count];
        let mut fallback_parts = 0usize;

        for (idx, item) in analyzed.iter().enumerate() {
            let stroke_params: [MinchoParams; 4] = {
                #[cfg(feature = "optical-weights")]
                if let Some(ref shifts) = predicted {
                    let row = shifts[idx];
                    let light = calibrate_mincho_light_controls(row[0], item, &self.params, true);
                    let mut med = row[1];
                    if self.params.bold_crowd_damp > 0.0 {
                        med[0] = med[0].max(0.09);
                        med[1] = med[1].max(0.06);
                    } else {
                        med[0] = med[0].max(0.08);
                        med[1] = med[1].max(0.10);
                    }
                    let bold = calibrate_mincho_bold_controls(med, light, item, &self.params);
                    [
                        mincho_params_with_controls(&self.params, light),
                        self.params,
                        mincho_params_with_controls(&self.params, med),
                        mincho_params_with_controls(&self.params, bold),
                    ]
                } else {
                    [
                        mincho_params_for_weight(&self.params, 300),
                        self.params,
                        mincho_params_for_weight(&self.params, 500),
                        mincho_params_for_weight(&self.params, 700),
                    ]
                }
                #[cfg(not(feature = "optical-weights"))]
                {
                    let _ = idx;
                    [
                        mincho_params_for_weight(&self.params, 300),
                        self.params,
                        mincho_params_for_weight(&self.params, 500),
                        mincho_params_for_weight(&self.params, 700),
                    ]
                }
            };

            let mut master_parts = Vec::with_capacity(m_count);
            for sp in &stroke_params {
                let mut parts = Vec::with_capacity(2);
                build_analyzed_stroke_parts(item, sp, &self.params, &mut parts);
                master_parts.push(parts);
            }
            let (synced, fb) = assemble_synced_stroke_parts(master_parts, DEFAULT_MASTER_INDEX);
            fallback_parts += fb;
            for (m, sp) in synced.into_iter().enumerate() {
                per_master_strokes[m].push(sp);
            }
        }

        #[cfg(feature = "optical-weights")]
        {
            let base = per_master_strokes[DEFAULT_MASTER_INDEX].clone();
            per_master_strokes[0] =
                crate::preserve::enforce_synced(&base, std::mem::take(&mut per_master_strokes[0]), 0);
            per_master_strokes[2] =
                crate::preserve::enforce_synced(&base, std::mem::take(&mut per_master_strokes[2]), 1);
            per_master_strokes[3] =
                crate::preserve::enforce_synced(&base, std::mem::take(&mut per_master_strokes[3]), 1);
        }

        let framing = if crate::geometry::is_edge_tiling_fill_glyph(strokes) {
            kurbo::Affine::IDENTITY
        } else {
            self.params.framing_affine_for_topology(&topo)
        };
        for strokes_m in &mut per_master_strokes {
            for p in strokes_m {
                if !p.is_empty() {
                    p.apply_affine(framing);
                }
            }
        }

        #[cfg(feature = "ink-models")]
        let (finish_terminals_changed, finish_feet_changed, finish_crossbar_changed) =
            if self.finish.is_active() {
                let pen = match self.finish.mode {
                    VariableFinishMode::None => None,
                    VariableFinishMode::Book => Some(crate::finish::Pen::bundled_book()),
                    VariableFinishMode::Wide => Some(crate::finish::Pen::bundled_wide()),
                };
                let master_weights: [i8; 4] = [-1, 0, 1, 2];
                match crate::finish::apply_suite_synced_with_summary(
                    pen,
                    self.finish.feet,
                    self.finish.crossbar,
                    &analyzed,
                    &mut per_master_strokes,
                    &master_weights,
                    DEFAULT_MASTER_INDEX,
                    crate::finish::Mode::Context,
                ) {
                    Ok(rep) => (
                        rep.terminals_changed,
                        rep.feet_changed,
                        rep.crossbar_changed,
                    ),
                    Err(_) => (0, 0, 0),
                }
            } else {
                (0, 0, 0)
            };
        #[cfg(not(feature = "ink-models"))]
        let (finish_terminals_changed, finish_feet_changed, finish_crossbar_changed) = (0, 0, 0);

        let mut combined_paths: Vec<BezPath> = per_master_strokes
            .into_iter()
            .map(|strokes_m| {
                let mut combined = BezPath::new();
                crate::geometry::append_paths(&mut combined, strokes_m);
                combined
            })
            .collect();

        let ref_combined = &combined_paths[DEFAULT_MASTER_INDEX];
        if !combined_paths
            .iter()
            .all(|p| paths_are_compatible(ref_combined, p))
        {
            fallback_parts += 1;
            let clone_ref = ref_combined.clone();
            for p in &mut combined_paths {
                *p = clone_ref.clone();
            }
        }

        MultiMasterGlyph {
            weights,
            default_index: DEFAULT_MASTER_INDEX,
            paths: combined_paths,
            fallback_parts,
            finish_terminals_changed,
            finish_feet_changed,
            finish_crossbar_changed,
        }
    }

    /// Synthesize jointly topology-synchronized outlines across arbitrary box, weight, and
    /// `global_thin` variations (used for OFF 5th Edition `VARC` reusable components).
    ///
    /// Unlike [`Self::render_masters`], all specs share stroke-part synchronization across every
    /// variant simultaneously using arc-length ribbon resampling so `CWDT`/`CHGT`/`DENS` masters
    /// stay point-compatible.
    pub fn render_variant_masters(
        &self,
        specs: &[VariantMasterSpec<'_>],
        default_idx: usize,
    ) -> MultiMasterGlyph {
        let m_count = specs.len();
        let weights: Vec<u16> = specs.iter().map(|s| s.weight).collect();
        if m_count == 0 {
            return MultiMasterGlyph {
                weights,
                default_index: 0,
                paths: Vec::new(),
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }
        let ref_idx = default_idx.min(m_count - 1);
        let ref_len = specs[ref_idx].strokes.len();
        if ref_len == 0 || specs.iter().any(|s| s.strokes.len() != ref_len) {
            let paths: Vec<BezPath> = specs
                .iter()
                .map(|s| {
                    let p = mincho_params_for_weight(&self.params, s.weight);
                    crate::geometry::render_stylist_strokes(&p, s.strokes, false).unwrap_or_default()
                })
                .collect();
            return MultiMasterGlyph {
                weights,
                default_index: ref_idx,
                paths,
                fallback_parts: usize::from(ref_len > 0),
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }

        let cfg = DensityConfig::from_mincho(&self.params);
        let analyzed_by_m: Vec<(Vec<AnalyzedStroke<'_>>, _)> = specs
            .iter()
            .map(|spec| {
                let (a, topo, _) = analyze_strokes_with_topology_and_thin_override(
                    spec.strokes,
                    &cfg,
                    spec.global_thin_override,
                );
                (a, topo)
            })
            .collect();

        #[cfg(feature = "optical-weights")]
        let predicted_by_m: Vec<Option<Vec<[[f64; 5]; 2]>>> = analyzed_by_m
            .iter()
            .map(|(a, _)| {
                self.pen
                    .as_deref()
                    .map(|pen| pen.predict(a, crate::optical::Response::Stroke))
            })
            .collect();

        let mut per_master_strokes: Vec<Vec<BezPath>> =
            vec![Vec::with_capacity(ref_len); m_count];
        let mut fallback_parts = 0usize;

        #[allow(clippy::needless_range_loop)]
        for stroke_idx in 0..ref_len {
            let mut master_parts: Vec<Vec<StrokePart>> = Vec::with_capacity(m_count);
            for (m, spec) in specs.iter().enumerate() {
                let item = &analyzed_by_m[m].0[stroke_idx];
                let sp = {
                    #[cfg(feature = "optical-weights")]
                    if let Some(ref shifts) = predicted_by_m[m] {
                        let row = shifts[stroke_idx];
                        let light =
                            calibrate_mincho_light_controls(row[0], item, &self.params, true);
                        let mut med = row[1];
                        if self.params.bold_crowd_damp > 0.0 {
                            med[0] = med[0].max(0.09);
                            med[1] = med[1].max(0.06);
                        } else {
                            med[0] = med[0].max(0.08);
                            med[1] = med[1].max(0.10);
                        }
                        let bold = calibrate_mincho_bold_controls(med, light, item, &self.params);
                        let anchors = [
                            (300.0, light),
                            (400.0, [0.0; 5]),
                            (500.0, med),
                            (700.0, bold),
                        ];
                        mincho_params_with_controls(
                            &self.params,
                            interpolate_controls(&anchors, (spec.weight as f64).clamp(300.0, 700.0)),
                        )
                    } else {
                        mincho_params_for_weight(&self.params, spec.weight)
                    }
                    #[cfg(not(feature = "optical-weights"))]
                    {
                        mincho_params_for_weight(&self.params, spec.weight)
                    }
                };
                let mut parts = Vec::with_capacity(2);
                build_analyzed_stroke_parts(item, &sp, &self.params, &mut parts);
                master_parts.push(parts);
            }

            let (synced, fb) = assemble_synced_stroke_parts_resampled(master_parts, ref_idx);
            fallback_parts += fb;
            for (m, sp) in synced.into_iter().enumerate() {
                per_master_strokes[m].push(sp);
            }
        }

        #[cfg(feature = "optical-weights")]
        {
            for m in 0..m_count {
                let spec = &specs[m];
                if spec.weight == 400 {
                    continue;
                }
                let Some(base_m) = specs.iter().position(|b| {
                    b.weight == 400
                        && std::ptr::eq(b.strokes, spec.strokes)
                        && b.global_thin_override == spec.global_thin_override
                }) else {
                    continue;
                };
                let side = usize::from(spec.weight > 400);
                let pre = per_master_strokes[m].clone();
                let guarded = crate::preserve::enforce_synced(
                    &per_master_strokes[base_m],
                    per_master_strokes[m].clone(),
                    side,
                );
                let compat = guarded.len() == pre.len()
                    && guarded
                        .iter()
                        .zip(&pre)
                        .all(|(g, p)| paths_are_compatible(p, g));
                if compat {
                    per_master_strokes[m] = guarded;
                } else {
                    per_master_strokes[m] = pre;
                }
            }
        }

        // Apply optional framing per master matching each variant's topology.
        for (m, spec) in specs.iter().enumerate() {
            let framing = if crate::geometry::is_edge_tiling_fill_glyph(spec.strokes) {
                kurbo::Affine::IDENTITY
            } else {
                self.params.framing_affine_for_topology(&analyzed_by_m[m].1)
            };
            for p in &mut per_master_strokes[m] {
                if !p.is_empty() {
                    p.apply_affine(framing);
                }
            }
        }

        #[cfg(feature = "ink-models")]
        let (finish_terminals_changed, finish_feet_changed, finish_crossbar_changed) =
            if self.finish.is_active() {
                let pen = match self.finish.mode {
                    VariableFinishMode::None => None,
                    VariableFinishMode::Book => Some(crate::finish::Pen::bundled_book()),
                    VariableFinishMode::Wide => Some(crate::finish::Pen::bundled_wide()),
                };
                let master_weights: Vec<i8> = specs
                    .iter()
                    .map(|s| {
                        if s.weight <= 350 {
                            -1
                        } else if s.weight <= 450 {
                            0
                        } else if s.weight <= 600 {
                            1
                        } else {
                            2
                        }
                    })
                    .collect();
                match crate::finish::apply_suite_synced_with_summary(
                    pen,
                    self.finish.feet,
                    self.finish.crossbar,
                    &analyzed_by_m[ref_idx].0,
                    &mut per_master_strokes,
                    &master_weights,
                    ref_idx,
                    crate::finish::Mode::Context,
                ) {
                    Ok(rep) => (
                        rep.terminals_changed,
                        rep.feet_changed,
                        rep.crossbar_changed,
                    ),
                    Err(_) => (0, 0, 0),
                }
            } else {
                (0, 0, 0)
            };
        #[cfg(not(feature = "ink-models"))]
        let (finish_terminals_changed, finish_feet_changed, finish_crossbar_changed) = (0, 0, 0);

        let mut combined_paths: Vec<BezPath> = per_master_strokes
            .into_iter()
            .map(|strokes_m| {
                let mut combined = BezPath::new();
                crate::geometry::append_paths(&mut combined, strokes_m);
                combined
            })
            .collect();

        let ref_combined = &combined_paths[ref_idx];
        if !combined_paths
            .iter()
            .all(|p| paths_are_compatible(ref_combined, p))
        {
            fallback_parts += 1;
            let clone_ref = ref_combined.clone();
            for p in &mut combined_paths {
                *p = clone_ref.clone();
            }
        }

        MultiMasterGlyph {
            weights,
            default_index: ref_idx,
            paths: combined_paths,
            fallback_parts,
            finish_terminals_changed,
            finish_feet_changed,
            finish_crossbar_changed,
        }
    }
}

/// Reusable 4-master Kaku-Gothic synthesizer across `[300, 400, 500, 700]`.
pub struct GothicMasterRenderer {
    params: GothicParams,
    master_params: [GothicParams; 4],
}

impl GothicMasterRenderer {
    pub fn new(params: GothicParams) -> Self {
        let master_params = [
            gothic_params_for_weight(&params, 300),
            params,
            gothic_params_for_weight(&params, 500),
            gothic_params_for_weight(&params, 700),
        ];
        Self {
            params,
            master_params,
        }
    }

    pub fn render_masters(&self, strokes: &[ExpandedStroke]) -> MultiMasterGlyph {
        let weights = STANDARD_WEIGHTS.to_vec();
        let m_count = weights.len();
        if strokes.is_empty() {
            return MultiMasterGlyph {
                weights,
                default_index: DEFAULT_MASTER_INDEX,
                paths: vec![BezPath::new(); m_count],
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }
        if strokes.iter().any(|s| s.is_cutout()) {
            let static_path =
                crate::geometry::render_stylist_strokes(&self.params, strokes, true)
                    .or_else(|_| {
                        crate::geometry::render_stylist_strokes(&self.params, strokes, false)
                    })
                    .unwrap_or_default();
            return MultiMasterGlyph {
                weights,
                default_index: DEFAULT_MASTER_INDEX,
                paths: vec![static_path; m_count],
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }

        let analyzed_by_master: Vec<_> = self
            .master_params
            .iter()
            .map(|p| analyze_strokes_with_topology(strokes, &DensityConfig::from_gothic(p)))
            .collect();
        let topo = analyzed_by_master[DEFAULT_MASTER_INDEX].1;

        let mut combined_paths = vec![BezPath::new(); m_count];
        let mut fallback_parts = 0usize;

        let a0 = &analyzed_by_master[0].0;
        let a1 = &analyzed_by_master[1].0;
        let a2 = &analyzed_by_master[2].0;
        let a3 = &analyzed_by_master[3].0;
        for (((s0, s1), s2), s3) in a0.iter().zip(a1).zip(a2).zip(a3) {
            let mut master_parts = Vec::with_capacity(m_count);
            for (item, mp) in [s0, s1, s2, s3].into_iter().zip(&self.master_params) {
                let mut parts = Vec::with_capacity(2);
                build_gothic_analyzed_stroke_parts(item, mp, &self.params, &mut parts);
                master_parts.push(parts);
            }
            let (synced, fb) = assemble_synced_stroke_parts(master_parts, DEFAULT_MASTER_INDEX);
            fallback_parts += fb;
            for (dst, src) in combined_paths.iter_mut().zip(synced) {
                if !src.is_empty() {
                    dst.extend(src.iter());
                }
            }
        }

        let framing = if crate::geometry::is_edge_tiling_fill_glyph(strokes) {
            kurbo::Affine::IDENTITY
        } else {
            self.params.framing_affine_for_topology(&topo)
        };
        for p in &mut combined_paths {
            if !p.is_empty() {
                p.apply_affine(framing);
            }
        }

        let ref_combined = &combined_paths[DEFAULT_MASTER_INDEX];
        if !combined_paths
            .iter()
            .all(|p| paths_are_compatible(ref_combined, p))
        {
            fallback_parts += 1;
            let clone_ref = ref_combined.clone();
            for p in &mut combined_paths {
                *p = clone_ref.clone();
            }
        }

        MultiMasterGlyph {
            weights,
            default_index: DEFAULT_MASTER_INDEX,
            paths: combined_paths,
            fallback_parts,
            finish_terminals_changed: 0,
            finish_feet_changed: 0,
            finish_crossbar_changed: 0,
        }
    }

    /// Synthesize jointly topology-synchronized Gothic outlines across arbitrary box, weight,
    /// and `global_thin` variations (used for OFF 5th Edition `VARC` reusable components).
    pub fn render_variant_masters(
        &self,
        specs: &[VariantMasterSpec<'_>],
        default_idx: usize,
    ) -> MultiMasterGlyph {
        let m_count = specs.len();
        let weights: Vec<u16> = specs.iter().map(|s| s.weight).collect();
        if m_count == 0 {
            return MultiMasterGlyph {
                weights,
                default_index: 0,
                paths: Vec::new(),
                fallback_parts: 0,
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }
        let ref_idx = default_idx.min(m_count - 1);
        let ref_len = specs[ref_idx].strokes.len();
        if ref_len == 0 || specs.iter().any(|s| s.strokes.len() != ref_len) {
            let paths: Vec<BezPath> = specs
                .iter()
                .map(|s| {
                    let p = gothic_params_for_weight(&self.params, s.weight);
                    crate::geometry::render_stylist_strokes(&p, s.strokes, false).unwrap_or_default()
                })
                .collect();
            return MultiMasterGlyph {
                weights,
                default_index: ref_idx,
                paths,
                fallback_parts: usize::from(ref_len > 0),
                finish_terminals_changed: 0,
                finish_feet_changed: 0,
                finish_crossbar_changed: 0,
            };
        }

        let mp_by_m: Vec<GothicParams> = specs
            .iter()
            .map(|s| gothic_params_for_weight(&self.params, s.weight))
            .collect();
        let analyzed_by_m: Vec<(Vec<AnalyzedStroke<'_>>, _)> = specs
            .iter()
            .zip(&mp_by_m)
            .map(|(spec, mp)| {
                let (a, topo, _) = analyze_strokes_with_topology_and_thin_override(
                    spec.strokes,
                    &DensityConfig::from_gothic(mp),
                    spec.global_thin_override,
                );
                (a, topo)
            })
            .collect();

        let mut per_master_strokes: Vec<Vec<BezPath>> =
            vec![Vec::with_capacity(ref_len); m_count];
        let mut fallback_parts = 0usize;

        #[allow(clippy::needless_range_loop)]
        for stroke_idx in 0..ref_len {
            let mut master_parts: Vec<Vec<StrokePart>> = Vec::with_capacity(m_count);
            for m in 0..m_count {
                let item = &analyzed_by_m[m].0[stroke_idx];
                let mut parts = Vec::with_capacity(2);
                build_gothic_analyzed_stroke_parts(item, &mp_by_m[m], &self.params, &mut parts);
                master_parts.push(parts);
            }
            let (synced, fb) = assemble_synced_stroke_parts_resampled(master_parts, ref_idx);
            fallback_parts += fb;
            for (m, sp) in synced.into_iter().enumerate() {
                per_master_strokes[m].push(sp);
            }
        }

        for (m, spec) in specs.iter().enumerate() {
            let framing = if crate::geometry::is_edge_tiling_fill_glyph(spec.strokes) {
                kurbo::Affine::IDENTITY
            } else {
                self.params.framing_affine_for_topology(&analyzed_by_m[m].1)
            };
            for p in &mut per_master_strokes[m] {
                if !p.is_empty() {
                    p.apply_affine(framing);
                }
            }
        }

        let mut combined_paths: Vec<BezPath> = per_master_strokes
            .into_iter()
            .map(|strokes_m| {
                let mut combined = BezPath::new();
                crate::geometry::append_paths(&mut combined, strokes_m);
                combined
            })
            .collect();

        let ref_combined = &combined_paths[ref_idx];
        if !combined_paths
            .iter()
            .all(|p| paths_are_compatible(ref_combined, p))
        {
            fallback_parts += 1;
            let clone_ref = ref_combined.clone();
            for p in &mut combined_paths {
                *p = clone_ref.clone();
            }
        }

        MultiMasterGlyph {
            weights,
            default_index: ref_idx,
            paths: combined_paths,
            fallback_parts,
            finish_terminals_changed: 0,
            finish_feet_changed: 0,
            finish_crossbar_changed: 0,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::render_gothic_strokes;
    use crate::render_strokes;
    use crate::{GothicRenderOptions, RenderOptions};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    fn test_kage_samples() -> [&'static str; 6] {
        [
            // 三 (horizontal strokes)
            "1:0:0:20:40:180:40$1:0:0:30:100:170:100$1:0:0:12:165:188:165",
            // 川 (vertical + sweep)
            "1:22:7:45:25:45:165$1:22:0:100:30:100:155$1:22:0:160:20:160:182",
            // 永 (dot + bend + hooks + sweeps)
            "1:12:8:95:16:112:38$1:22:0:72:56:155:56$1:0:5:96:42:96:182$2:22:7:36:85:78:85:32:150$2:7:0:158:64:132:96:110:112$2:7:0:110:104:146:142:182:168",
            // 口 + 折れ (box + corner caps + hook)
            "1:0:13:40:30:40:170$21:2:23:40:30:160:30:160:170$1:2:2:40:165:160:165$99:0:0:0:0:200:200",
            // あ-like cubic curve
            "1:0:0:45:42:155:42$1:0:0:98:20:98:172$6:2:8:125:68:162:118:112:165:52:142",
            // Dense multi-stroke test
            "1:0:0:20:20:180:20$1:0:0:20:45:180:45$1:0:0:20:70:180:70$1:0:0:20:95:180:95$1:0:0:20:120:180:120$1:0:0:20:145:180:145$1:0:0:20:170:180:170$1:0:0:45:15:45:185$1:0:0:100:15:100:185$1:0:0:155:15:155:185",
        ]
    }

    #[test]
    fn mincho_masters_are_compatible_and_preserve_regular() {
        let params = MinchoParams::default();
        let renderer = MinchoMasterRenderer::new(params);
        let static_opts = RenderOptions {
            params,
            ..Default::default()
        };
        for kage in test_kage_samples() {
            let expanded = expand_kage(&MemoryGlyphStore::new(), kage, 12);
            let mm = renderer.render_masters(&expanded.strokes);
            assert_eq!(mm.weights, vec![300, 400, 500, 700]);
            assert_eq!(mm.fallback_parts, 0, "fallback in {kage}");
            let def = &mm.paths[mm.default_index];
            for (idx, p) in mm.paths.iter().enumerate() {
                assert!(
                    paths_are_compatible(def, p),
                    "master idx {idx} incompatible for {kage}"
                );
            }
            // Note: Regular master uses synced spline splits which can differ by sub-0.06u
            // from static `render_strokes`, but bounding box & element area match closely.
            let reg = render_strokes(&expanded.strokes, &static_opts).unwrap();
            let b_mm = def.bounding_box();
            let b_st = reg.bounding_box();
            assert!((b_mm.width() - b_st.width()).abs() < 0.5);
            assert!((b_mm.height() - b_st.height()).abs() < 0.5);
        }
    }

    #[test]
    fn gothic_masters_are_compatible_and_preserve_regular() {
        let params = GothicParams::default();
        let renderer = GothicMasterRenderer::new(params);
        let static_opts = GothicRenderOptions {
            params,
            ..Default::default()
        };
        for kage in test_kage_samples() {
            let expanded = expand_kage(&MemoryGlyphStore::new(), kage, 12);
            let mm = renderer.render_masters(&expanded.strokes);
            assert_eq!(mm.weights, vec![300, 400, 500, 700]);
            assert_eq!(mm.fallback_parts, 0, "gothic fallback in {kage}");
            let def = &mm.paths[mm.default_index];
            for (idx, p) in mm.paths.iter().enumerate() {
                assert!(
                    paths_are_compatible(def, p),
                    "gothic master idx {idx} incompatible for {kage}"
                );
            }
            let reg = render_gothic_strokes(&expanded.strokes, &static_opts).unwrap();
            let b_mm = def.bounding_box();
            let b_st = reg.bounding_box();
            assert!((b_mm.width() - b_st.width()).abs() < 0.5);
            assert!((b_mm.height() - b_st.height()).abs() < 0.5);
        }
    }

    #[cfg(feature = "raster")]
    #[test]
    fn mincho_and_gothic_masters_have_monotonic_ink() {
        let mincho = MinchoMasterRenderer::new(MinchoParams::default());
        let gothic = GothicMasterRenderer::new(GothicParams::default());
        let ink = |p: &BezPath| -> u64 {
            crate::raster::rasterize_path_u8(p, 160)
                .iter()
                .map(|&v| v as u64)
                .sum()
        };
        for kage in test_kage_samples() {
            let strokes = expand_kage(&MemoryGlyphStore::new(), kage, 12).strokes;
            let mm = mincho.render_masters(&strokes);
            let mi: Vec<u64> = mm.paths.iter().map(ink).collect();
            assert!(
                mi[0] < mi[1] && mi[1] < mi[2] && mi[2] < mi[3],
                "mincho non-monotonic ink {mi:?} for {kage}"
            );

            let gm = gothic.render_masters(&strokes);
            let gi: Vec<u64> = gm.paths.iter().map(ink).collect();
            assert!(
                gi[0] < gi[1] && gi[1] < gi[2] && gi[2] < gi[3],
                "gothic non-monotonic ink {gi:?} for {kage}"
            );
        }
    }

    #[cfg(all(feature = "raster", feature = "ink-models"))]
    #[test]
    fn mincho_vf_contextual_finish_book_and_wide_preserve_compatibility_and_ink() {
        let params = MinchoParams::default();
        let enclosure =
            "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";
        let ink = |p: &BezPath| -> u64 {
            crate::raster::rasterize_path_u8(p, 160)
                .iter()
                .map(|&v| v as u64)
                .sum()
        };

        for mode in [VariableFinishMode::Book, VariableFinishMode::Wide] {
            let renderer = MinchoMasterRenderer::new_with_finish(
                params,
                VariableFinishConfig {
                    mode,
                    feet: true,
                    crossbar: true,
                },
            )
            .unwrap();
            let mut total_terminals = 0usize;
            let mut total_feet = 0usize;
            let mut total_crossbars = 0usize;

            for kage in test_kage_samples()
                .into_iter()
                .chain(std::iter::once(enclosure))
            {
                let strokes = expand_kage(&MemoryGlyphStore::new(), kage, 12).strokes;
                let mm = renderer.render_masters(&strokes);
                assert_eq!(
                    mm.fallback_parts, 0,
                    "unexpected VF finish fallback in mode={mode:?} for {kage}"
                );
                let def = &mm.paths[mm.default_index];
                for (idx, p) in mm.paths.iter().enumerate() {
                    assert!(
                        paths_are_compatible(def, p),
                        "master {idx} incompatible with finish mode={mode:?} for {kage}"
                    );
                }
                let mi: Vec<u64> = mm.paths.iter().map(ink).collect();
                assert!(
                    mi[0] < mi[1] && mi[1] < mi[2] && mi[2] < mi[3],
                    "non-monotonic ink {mi:?} in mode={mode:?} for {kage}"
                );
                total_terminals += mm.finish_terminals_changed;
                total_feet += mm.finish_feet_changed;
                total_crossbars += mm.finish_crossbar_changed;
            }
            assert!(total_terminals > 0, "expected terminal changes for {mode:?}");
            assert!(total_feet > 0, "expected feet changes for {mode:?}");
            assert!(total_crossbars > 0, "expected crossbar changes for {mode:?}");
        }
    }

    #[test]
    fn fill_shape_and_cutout_masters_are_compatible_and_edge_tiling() {
        let mincho = MinchoMasterRenderer::new(MinchoParams::default());
        let gothic = GothicMasterRenderer::new(GothicParams::default());
        // BoxDrawing edge-tiling rect + polygon + ellipse
        let kage_box = "0:96:0:0:95.5:200:104.5$0:96:0:95.5:0:104.5:200";
        let kage_poly = "0:96:2:100:10:190:180:10:180$0:96:1:60:60:140:140";
        // Negative circled digit 8-like shape (two overlapping bars + ellipse cutout)
        let kage_cutout =
            "1:0:0:80:50:120:50$1:0:0:80:100:120:100$1:0:0:80:150:120:150$1:0:0:80:50:80:150$1:0:0:120:50:120:150$0:94:1:12:12:188:188";

        for kage in [kage_box, kage_poly, kage_cutout] {
            let strokes = expand_kage(&MemoryGlyphStore::new(), kage, 12).strokes;
            let mm = mincho.render_masters(&strokes);
            let gm = gothic.render_masters(&strokes);
            assert_eq!(mm.paths.len(), 4);
            assert_eq!(gm.paths.len(), 4);
            for idx in 0..4 {
                assert!(paths_are_compatible(&mm.paths[1], &mm.paths[idx]));
                assert!(paths_are_compatible(&gm.paths[1], &gm.paths[idx]));
            }
            if kage == kage_box {
                let mb = mm.paths[1].bounding_box();
                let gb = gm.paths[1].bounding_box();
                assert!((mb.x0 - 0.0).abs() < 1e-4 && (mb.x1 - 200.0).abs() < 1e-4);
                assert!((mb.y0 - 0.0).abs() < 1e-4 && (mb.y1 - 200.0).abs() < 1e-4);
                assert!((gb.x0 - 0.0).abs() < 1e-4 && (gb.x1 - 200.0).abs() < 1e-4);
                assert!((gb.y0 - 0.0).abs() < 1e-4 && (gb.y1 - 200.0).abs() < 1e-4);
            }
            if kage == kage_cutout {
                let ms = crate::boolean::inspect_outline(&mm.paths[1]);
                let gs = crate::boolean::inspect_outline(&gm.paths[1]);
                // Outer black disc + 2 inner white counter islands ("8" holes) => outer_contours >= 3
                assert!(ms.outer_contours >= 3, "mincho cutout stats: {ms:?}");
                assert!(ms.hole_contours >= 1, "mincho cutout stats: {ms:?}");
                assert!(gs.outer_contours >= 3, "gothic cutout stats: {gs:?}");
                assert!(gs.hole_contours >= 1, "gothic cutout stats: {gs:?}");
            }
        }
    }

    #[cfg(feature = "optical-weights")]
    #[test]
    fn render_mincho_bold_static_preserves_cutout_disc() {
        let kage_cutout = "1:0:0:95:40:95:160$0:94:1:12:12:188:188";
        let strokes = expand_kage(&MemoryGlyphStore::new(), kage_cutout, 12).strokes;
        let params = MinchoParams::default();
        let pen = crate::optical::Pen::parse(crate::optical::WEIGHTS).unwrap();
        let path = render_mincho_bold_static(&strokes, &params, &pen);
        let stats = crate::boolean::inspect_outline(&path);
        assert!(stats.outer_contours >= 1, "bold cutout stats: {stats:?}");
        assert!(stats.hole_contours >= 1, "bold cutout stats: {stats:?}");

        let size = 128u32;
        let ras = crate::raster::rasterize_path_u8(&path, size);
        let ink = ras.iter().filter(|&&v| v >= 128).count() as f64 / (size * size) as f64;
        assert!(ink > 0.40, "expected solid cutout disc ink > 0.40, got {ink:.4}");
        let center_white = ras[(64 * size + 62) as usize] < 128;
        assert!(center_white, "expected carved white interior in cutout glyph");
    }

    #[test]
    fn resample_ribbon_samples_preserves_endpoints_and_syncs_lengths() {
        use crate::ribbon::{RibbonCap, RibbonSample, build_ribbon_synced_resampled, resample_ribbon_samples};
        use kurbo::{Point, Vec2};

        let make_line = |count: usize, x1: f64| -> Vec<RibbonSample> {
            (0..count)
                .map(|i| {
                    let t = i as f64 / (count - 1) as f64;
                    RibbonSample {
                        pos: Point::new(10.0 + (x1 - 10.0) * t, 50.0 + 4.0 * (t * std::f64::consts::PI).sin()),
                        tangent: Vec2::new(1.0, 0.0),
                        top_w: 3.0 + t,
                        bot_w: 3.0 + 0.5 * t,
                    }
                })
                .collect()
        };

        let short = make_line(5, 80.0);
        let long = make_line(13, 180.0);
        let res = resample_ribbon_samples(&long, short.len());
        assert_eq!(res.len(), short.len());
        assert!((res[0].pos - long[0].pos).hypot() < 1e-9);
        assert!((res.last().unwrap().pos - long.last().unwrap().pos).hypot() < 1e-9);

        let caps = [RibbonCap::Flat, RibbonCap::Flat];
        let paths = build_ribbon_synced_resampled(&[short, long], &caps, &caps, 0);
        assert!(paths_are_compatible(&paths[0], &paths[1]));
    }

    #[test]
    fn render_variant_masters_syncs_nine_component_masters() {
        let params = MinchoParams {
            sparse_boost: 0.0,
            ..Default::default()
        };
        let renderer = MinchoMasterRenderer::new(params);
        let store = MemoryGlyphStore::new();
        let make = |x2: f64, y2: f64| {
            let kage = format!("1:0:0:20:40:{x2}:40$1:0:0:{} :10:{}:{y2}$2:7:8:{} :45:20:{y2}", x2 * 0.5, x2 * 0.5, x2 * 0.5);
            expand_kage(&store, &kage.replace(' ', ""), 12).strokes
        };
        let s_med = make(130.0, 140.0);
        let s_wmin = make(60.0, 140.0);
        let s_wmax = make(190.0, 140.0);
        let s_hmin = make(130.0, 80.0);
        let s_hmax = make(130.0, 195.0);
        let dmin = params.density_min_scale;
        let specs = [
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(dmin) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(dmin) },
        ];
        let mm = renderer.render_variant_masters(&specs, 0);
        assert_eq!(mm.paths.len(), 9);
        assert_eq!(mm.fallback_parts, 0);
        for (i, p) in mm.paths.iter().enumerate() {
            assert!(paths_are_compatible(&mm.paths[0], p), "master {i} incompatible");
        }
        // DENS=+1 must have strictly less area than DENS=0 at wght=400
        assert!(mm.paths[7].area().abs() < mm.paths[0].area().abs());
    }

    #[test]
    fn render_variant_masters_moves_sweeps_across_boxes_without_freezing() {
        let params = MinchoParams {
            sparse_boost: 0.0,
            ..Default::default()
        };
        let renderer = MinchoMasterRenderer::new(params);
        let store = MemoryGlyphStore::new();
        let make = |w: f64, h: f64| {
            let kage = format!(
                "99:0:0:0:0:{w:.1}:{h:.1}:u5f73_test:0:0:0"
            );
            let mut st = MemoryGlyphStore::new();
            let _ = &store;
            st.insert(
                "u5f73_test".to_string(),
                "2:7:8:120:10:80:40:20:80$2:7:8:130:55:85:95:15:140$1:0:0:85:100:85:190",
            );
            expand_kage(&st, &kage, 12).strokes
        };
        let s_med = make(128.0, 130.0);
        let s_wmin = make(60.0, 130.0);
        let s_wmax = make(196.0, 130.0);
        let s_hmin = make(128.0, 52.0);
        let s_hmax = make(128.0, 198.0);
        let specs = [
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
        ];
        let mm = renderer.render_variant_masters(&specs, 0);
        assert_eq!(mm.fallback_parts, 0, "expected zero fallbacks across wide/narrow boxes");
        for (i, p) in mm.paths.iter().enumerate() {
            assert!(paths_are_compatible(&mm.paths[0], p), "master {i} incompatible");
        }
        let b_wmin = mm.paths[3].bounding_box();
        let b_wmax = mm.paths[4].bounding_box();
        assert!(b_wmax.x1 - b_wmin.x1 > 20.0, "expected right edge to move across CWDT");
        let b_hmin = mm.paths[5].bounding_box();
        let b_hmax = mm.paths[6].bounding_box();
        assert!(b_hmax.y1 - b_hmin.y1 > 20.0, "expected bottom edge to move across CHGT");
    }

    #[cfg(all(feature = "raster", feature = "ink-models"))]
    #[test]
    fn render_variant_masters_with_finish_book_feet_crossbar_is_compatible() {
        let params = MinchoParams {
            sparse_boost: 0.0,
            ..Default::default()
        };
        let renderer = MinchoMasterRenderer::new_with_finish(
            params,
            VariableFinishConfig {
                mode: VariableFinishMode::Book,
                feet: true,
                crossbar: true,
            },
        )
        .unwrap();
        let store = MemoryGlyphStore::new();
        let make = |x1: f64, x2: f64, y1: f64, y2: f64| {
            let kage = format!(
                "1:12:13:{x1}:{y1}:{x1}:{y2}$1:2:2:{x1}:{y1}:{x2}:{y1}$1:22:23:{x2}:{y1}:{x2}:{y2}$1:2:0:{x1}:{} :{x2}:{} $1:2:2:{x1}:{y2}:{x2}:{y2}",
                0.5 * (y1 + y2),
                0.5 * (y1 + y2)
            );
            expand_kage(&store, &kage.replace(' ', ""), 12).strokes
        };
        let s_med = make(46.0, 154.0, 32.0, 168.0);
        let s_wmin = make(58.0, 142.0, 32.0, 168.0);
        let s_wmax = make(32.0, 168.0, 32.0, 168.0);
        let s_hmin = make(46.0, 154.0, 48.0, 152.0);
        let s_hmax = make(46.0, 154.0, 20.0, 180.0);
        let dmin = params.density_min_scale;
        let specs = [
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(dmin) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(dmin) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(dmin) },
        ];
        let mm = renderer.render_variant_masters(&specs, 0);
        assert_eq!(mm.fallback_parts, 0, "expected zero fallbacks with finish suite");
        assert!(
            mm.finish_crossbar_changed > 0 || mm.finish_feet_changed > 0 || mm.finish_terminals_changed > 0,
            "expected finish suite to apply at least one adjustment"
        );
        for (i, p) in mm.paths.iter().enumerate() {
            assert!(paths_are_compatible(&mm.paths[0], p), "master {i} incompatible");
            assert!(p.is_finite(), "master {i} has non-finite coords");
        }
    }

    #[test]
    fn gothic_render_variant_masters_syncs_component_masters() {
        let params = GothicParams::default();
        let renderer = GothicMasterRenderer::new(params);
        let store = MemoryGlyphStore::new();
        let make = |x2: f64, y2: f64| {
            let kage = format!(
                "1:0:0:20:40:{x2}:40$1:0:0:{}:10:{}:{y2}$2:7:8:{}:45:20:{y2}",
                x2 * 0.5,
                x2 * 0.5,
                x2 * 0.5
            );
            expand_kage(&store, &kage, 12).strokes
        };
        let s_med = make(130.0, 140.0);
        let s_wmin = make(60.0, 140.0);
        let s_wmax = make(190.0, 140.0);
        let s_hmin = make(130.0, 80.0);
        let s_hmax = make(130.0, 195.0);
        let dmin = params.density_min_scale;
        let specs = [
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 500, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
            VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(dmin) },
            VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(dmin) },
            VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(dmin) },
        ];
        let mm = renderer.render_variant_masters(&specs, 0);
        assert_eq!(mm.paths.len(), 11);
        assert_eq!(mm.fallback_parts, 0, "expected zero fallbacks in gothic variant masters");
        for (i, p) in mm.paths.iter().enumerate() {
            assert!(paths_are_compatible(&mm.paths[0], p), "gothic master {i} incompatible");
            assert!(p.is_finite(), "gothic master {i} non-finite");
        }
        let b_wmin = mm.paths[4].bounding_box();
        let b_wmax = mm.paths[5].bounding_box();
        assert!(b_wmax.x1 - b_wmin.x1 > 20.0, "expected Gothic right edge to move across CWDT");
        let b_hmin = mm.paths[6].bounding_box();
        let b_hmax = mm.paths[7].bounding_box();
        assert!(b_hmax.y1 - b_hmin.y1 > 20.0, "expected Gothic bottom edge to move across CHGT");
        assert!(mm.paths[8].area().abs() < mm.paths[0].area().abs());
    }
}
