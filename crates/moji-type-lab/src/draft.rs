//! Turn predicted optical goals into an editable, bounded stroke program.
//! This module cannot see a reference glyph. Both the intermediate proof and
//! the final proof are drawn by moji, using the same expanded KAGE entries.
use crate::{
    features::{Structure, TARGET_SCALE},
    measure::{Metrics, axis},
    model::{Designer, Prediction},
    profile::{Profile, standard},
    spacing,
};
use kurbo::{Affine, BezPath, ParamCurveNearest, Shape};
use moji_kage_engine::{
    DensityConfig, StyleParams, analyze_strokes_with_density, gothic, mincho, stroke_centerline,
};
use moji_kage_format::{ExpandResult, ExpandedStroke};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Controls {
    pub seed: u32,
    pub protect: bool,
    pub horizontal: f32,
    pub vertical: f32,
    pub aperture: f32,
    pub terminals: f32,
    pub size: f32,
    pub overrides: Vec<f32>,
    pub pressure: Vec<[f32; 3]>,
    /// Per-stroke translations requested in 1/200 em on the finished proof.
    pub offsets: Vec<[f32; 2]>,
    pub examples: Vec<crate::feedback::Example>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fitting: Option<crate::rhythm::Fitting>,
}

impl Default for Controls {
    fn default() -> Self {
        Self {
            seed: 0,
            protect: true,
            horizontal: 1.,
            vertical: 1.,
            aperture: 0.,
            terminals: 1.,
            size: 1.,
            overrides: vec![],
            pressure: vec![],
            offsets: vec![],
            examples: vec![],
            fitting: None,
        }
    }
}

impl Controls {
    /// Retain the designer's general preferences, never another glyph's stroke indices.
    pub fn clear_local(&mut self) {
        self.overrides.clear();
        self.pressure.clear();
        self.offsets.clear();
        self.fitting = None;
    }

    pub fn check(&self, n: usize) -> Result<(), String> {
        if !(0.55..=1.55).contains(&self.horizontal)
            || !(0.55..=1.55).contains(&self.vertical)
            || !(-1.0..=1.0).contains(&self.aperture)
            || !(0.0..=1.6).contains(&self.terminals)
            || !(0.82..=1.12).contains(&self.size)
            || self.fitting.is_some_and(|f| !f.valid())
            || (!self.overrides.is_empty() && self.overrides.len() != n)
            || (!self.pressure.is_empty() && self.pressure.len() != n)
            || (!self.offsets.is_empty() && self.offsets.len() != n)
            || self
                .offsets
                .iter()
                .flatten()
                .any(|x| !(-16.0..=16.).contains(x))
            || self
                .pressure
                .iter()
                .flatten()
                .any(|x| !(0.5..=1.5).contains(x))
            || self.overrides.iter().any(|x| !(0.4..=1.8).contains(x))
        {
            return Err("調整値の範囲または画数が一致しません".into());
        }
        crate::feedback::check(&self.examples)
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Flow,
    Mean,
    Global,
    Local,
    Sampled,
    Heuristic,
    NoBrush,
    Uncalibrated,
}

pub struct Draft {
    pub paths: Vec<BezPath>,
    pub skeleton: Vec<BezPath>,
    pub plan: Plan,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Plan {
    pub target: Metrics,
    /// Horizontal, vertical and uroko multipliers in input stroke order.
    pub pens: Vec<[f32; 3]>,
    pub pressure: Vec<Option<[f32; 3]>>,
    pub aperture: [f32; 2],
    pub scale: [f32; 2],
    pub shift: [f32; 2],
    pub gain: f32,
    pub fit: f32,
    pub shifts: Vec<[f32; 2]>,
    pub applied_offsets: Vec<[f32; 2]>,
    pub relief: Vec<f32>,
    pub pairs: Vec<[usize; 2]>,
    pub adaptations: Vec<[f32; 4]>,
    pub left_tip: Option<f64>,
}

pub fn combine(paths: &[BezPath]) -> BezPath {
    paths
        .iter()
        .flat_map(|p| p.elements().iter().copied())
        .collect()
}

pub struct Proposal<'a> {
    pub glyph: &'a ExpandResult,
    pub profile: Profile,
    pub base: Metrics,
    pub prediction: Prediction,
    pub prior: BezPath,
    pub connections: Vec<f32>,
}

impl<'a> Proposal<'a> {
    pub fn new(glyph: &'a ExpandResult, p: Profile, model: &Designer, seed: u32) -> Self {
        let structure = Structure::new(glyph);
        let prior = standard(glyph, p.params());
        let base = Metrics::of(&prior);
        let prediction = model.predict(&structure, &structure.condition(p, base), seed);
        let connections = model.connected(glyph, &structure, p);
        Self {
            glyph,
            profile: p,
            base,
            prediction,
            prior,
            connections,
        }
    }

    pub fn draft(&self, mode: Mode, ctl: &Controls) -> Result<Draft, String> {
        let g = self.glyph;
        let learned = self.adaptations(ctl)?;
        let mut params = self.profile.params();
        if let Some(c) = self.profile.calibration {
            c.apply(&mut params);
        }
        let mut plan = self.plan(mode, ctl);
        let mut strokes = warp(&g.strokes, plan.aperture);
        if self.profile.calibration.is_some() && !self.profile.mincho {
            let tracks: Vec<_> = strokes.iter().map(stroke_centerline).collect();
            for (i, stroke) in strokes.iter_mut().enumerate() {
                if stroke.tail().base != 7 {
                    continue;
                }
                let tip = stroke.end_point();
                let anchored = tracks.iter().enumerate().any(|(j, track)| {
                    i != j
                        && track
                            .segments()
                            .any(|s| s.nearest((tip.x, tip.y).into(), 0.2).distance_sq <= 64.)
                });
                if anchored {
                    continue;
                }
                let weight = plan.pressure[i].unwrap_or([1.; 3])[2] * plan.pens[i][1];
                let p = &params.gothic;
                trim_sweep(stroke, p.sweep_tip_w * p.curve_half_w * f64::from(weight));
            }
        }
        if !matches!(mode, Mode::Local | Mode::Sampled) {
            // A scalar ink correction. Width controls are applied *after*
            // this feedback so the requested edits are never normalized away.
            let preview = paint(&strokes, params, &plan, &Controls::default());
            let m = Metrics::of(&combine(&preview));
            if m.ink > 0.1 {
                plan.gain = (plan.target.ink / m.ink).powf(1.1).clamp(0.82, 1.19);
            }
            for k in 0..2 {
                plan.shift[k] = (plan.target.center[k] - m.center[k]).clamp(-6., 6.);
            }
        }
        if ctl.protect && strokes.len() > 1 {
            let mut guide = plan.clone();
            let thin_h = if self.profile.mincho { 4.3 } else { 9. };
            for (p, g) in plan.pens.iter_mut().zip(&mut guide.pens) {
                p[0] *= plan.gain;
                p[1] *= plan.gain;
                g[0] = p[0] * (thin_h / self.profile.horizontal).min(1.);
                g[1] = p[1] * (10. / self.profile.vertical).min(1.);
                g[2] = p[2]
                    * if self.profile.mincho {
                        (8.5 / self.profile.uroko).min(1.)
                    } else {
                        1.
                    };
            }
            let default = Controls::default();
            let reference = paint(&strokes, params, &guide, &default);
            let initial = paint(&strokes, params, &plan, &default);
            let links = if matches!(mode, Mode::Heuristic | Mode::Sampled) {
                &[][..]
            } else {
                self.connections.as_slice()
            };
            let spacing = spacing::Spacing::from_proofs(&reference, &initial, &strokes, links);
            plan.relief = spacing.relief;
            plan.shifts = spacing.shifts;
            plan.pairs = spacing.pairs;
            for (p, &r) in plan.pens.iter_mut().zip(&plan.relief) {
                p[0] *= r / plan.gain;
                p[1] *= r / plan.gain;
                p[2] *= r;
            }
        }
        // Estimate the final ink including pressure corrections, and use only
        // translation to make up the remaining center error where possible.
        if !matches!(mode, Mode::Local | Mode::Sampled) {
            let mut proof = plan.clone();
            for p in &mut proof.pens {
                p[0] *= plan.gain;
                p[1] *= plan.gain;
            }
            let mut p = paint(&strokes, params, &proof, &Controls::default());
            spacing::shift(&mut p, &plan.shifts);
            let path = combine(&p);
            let m = Metrics::of(&path);
            let mut area = 1.;
            for k in 0..2 {
                let correction = if m.span[k] > 55. {
                    1. + 0.93 * (plan.target.span[k] / m.span[k] - 1.).clamp(-0.07, 0.055)
                } else {
                    1.
                };
                area *= correction;
                plan.scale[k] *= correction;
                let center = 100. + (m.center[k] - 100. - plan.shift[k]) * correction;
                plan.shift[k] = (plan.target.center[k] - center).clamp(-7., 7.);
            }
            if m.ink > 0.1 {
                plan.gain =
                    (plan.gain * (plan.target.ink / (m.ink * area)).powf(1.08)).clamp(0.8, 1.26);
            }
        }
        plan.adaptations = learned;
        for (i, pen) in plan.pens.iter_mut().enumerate() {
            let a = plan.adaptations[i];
            let edit = (ctl.overrides.get(i).copied().unwrap_or(1.) * a[0]).clamp(0.4, 1.8);
            pen[0] *= plan.gain * ctl.horizontal * edit;
            pen[1] *= plan.gain * ctl.vertical * edit;
            pen[2] *= ctl.terminals;
            if let Some(ratios) = &mut plan.pressure[i] {
                let edits = ctl.pressure.get(i).copied().unwrap_or([1.; 3]);
                for k in 0..3 {
                    ratios[k] *= (edits[k] * a[k + 1]).clamp(0.5, 1.5);
                }
            }
        }
        for k in 0..2 {
            plan.scale[k] *= ctl.size;
        }
        let mut paths = paint(&strokes, params, &plan, ctl);
        spacing::shift(&mut paths, &plan.shifts);
        if paths.iter().any(|p| p.is_empty() || !p.is_finite()) {
            return Err("輪郭を描けない画があります。骨格を確認してください".into());
        }
        let mut bounds = combine(&paths).bounding_box();
        let nudge = |low: f64, high: f64| {
            if high - low > 199. {
                100. - (low + high) * 0.5
            } else {
                0f64.max(0.5 - low).min(199.5 - high)
            }
        };
        let dx = nudge(bounds.x0, bounds.x1);
        let dy = nudge(bounds.y0, bounds.y1);
        plan.shift[0] += dx as f32;
        plan.shift[1] += dy as f32;
        let reposition = Affine::translate((dx, dy));
        for path in &mut paths {
            path.apply_affine(reposition);
        }
        bounds = reposition.transform_rect_bbox(bounds);
        let extent = (bounds.x1 - 100.)
            .max(100. - bounds.x0)
            .max(bounds.y1 - 100.)
            .max(100. - bounds.y0);
        if extent > 99.5 {
            plan.fit = (99.5 / extent) as f32;
            for p in &mut paths {
                p.apply_affine(Affine::scale_about(plan.fit as f64, (100., 100.)));
            }
        }
        let frame = framing(params, &plan);
        let mut skeleton: Vec<_> = strokes
            .iter()
            .map(|s| frame * stroke_centerline(s))
            .collect();
        let shifts: Vec<_> = plan
            .shifts
            .iter()
            .map(|d| d.map(|x| x * plan.fit))
            .collect();
        spacing::shift(&mut skeleton, &shifts);
        // Freeze the global framing before moving ink by hand. Otherwise a
        // dot near the em boundary can move every other stroke on the page.
        for (ink, requested) in paths.iter().zip(&ctl.offsets) {
            let b = ink.bounding_box();
            let limit = |low: f64, high: f64, value: f32| {
                let start = (0.5 - low).min(0.) as f32;
                let end = (199.5 - high).max(0.) as f32;
                value.clamp(start, end)
            };
            plan.applied_offsets.push([
                limit(b.x0, b.x1, requested[0]),
                limit(b.y0, b.y1, requested[1]),
            ]);
        }
        spacing::shift(&mut paths, &plan.applied_offsets);
        spacing::shift(&mut skeleton, &plan.applied_offsets);
        if let Some(fit) = ctl.fitting {
            let transform = fit.transform(&paths);
            for path in paths.iter_mut().chain(&mut skeleton) {
                path.apply_affine(transform);
            }
        }
        Ok(Draft {
            paths,
            skeleton,
            plan,
        })
    }

    fn plan(&self, mode: Mode, ctl: &Controls) -> Plan {
        let b = self.base;
        let mut target = b;
        let mut scale = [1.; 2];
        let mut aperture = [0.; 2];
        if !matches!(mode, Mode::Local | Mode::Sampled) {
            let z = if mode == Mode::Mean {
                self.prediction.mean
            } else {
                self.prediction.flow
            };
            let correction = self
                .profile
                .calibration
                .filter(|_| mode != Mode::Uncalibrated)
                .map_or([0.; 9], |v| v.correction);
            let dx: [f32; 9] =
                std::array::from_fn(|i| (z[i] + correction[i]).clamp(-2.6, 2.6) * TARGET_SCALE[i]);
            target.ink = b.ink * dx[0].exp();
            for k in 0..2 {
                target.center[k] += dx[k + 1];
                target.span[k] += dx[k + 3];
                target.spread[k] += dx[k + 5];
                target.gap[k] = (b.gap[k] + dx[k + 7]).max(0.);
                if b.span[k] > 50. {
                    scale[k] = (target.span[k] / b.span[k]).clamp(0.91, 1.105);
                    let spread = target.spread[k] / b.spread[k].max(10.) - scale[k];
                    let gap = if b.gap[k] > 5. {
                        target.gap[k] / b.gap[k] - scale[k]
                    } else {
                        0.
                    };
                    aperture[k] = (1.5 * spread + 0.13 * gap).clamp(-0.065, 0.085);
                }
            }
        }
        for a in &mut aperture {
            *a += ctl.aperture * 0.145;
        }
        let cfg = if self.profile.mincho {
            DensityConfig::from_mincho(&self.profile.params().mincho)
        } else {
            DensityConfig::from_gothic(&self.profile.params().gothic)
        };
        let pens = analyze_strokes_with_density(&self.glyph.strokes, &cfg)
            .iter()
            .enumerate()
            .map(|(i, a)| {
                let mut pen = [a.scale_h as f32, a.scale_v as f32, a.uroko_scale as f32];
                if !matches!(mode, Mode::Global | Mode::Sampled)
                    && let Some(k) = axis(a.stroke)
                {
                    let [width, tip, ..] = self.prediction.local[i];
                    pen[k] = (width * 0.16).exp().clamp(0.55, 1.16);
                    if k == 0 && self.profile.mincho && a.stroke.tail().base == 0 {
                        // Keep the renderer's existing suppression at a junction.
                        pen[2] = (tip * 0.29).exp().clamp(0.4, 1.18)
                            * (a.uroko_scale / a.scale_h) as f32;
                    }
                }
                pen
            })
            .collect();
        let pressure = self
            .glyph
            .strokes
            .iter()
            .enumerate()
            .map(|(i, s)| {
                crate::nib::role(s).map(|role| {
                    std::array::from_fn(|k| {
                        if mode == Mode::Sampled {
                            (self.profile.brush[3 * role + k] * 0.88)
                                .exp()
                                .clamp(0.69, 1.34)
                        } else if mode == Mode::NoBrush || mode == Mode::Global {
                            1.
                        } else {
                            (self.prediction.local[i][2 + k] * 0.22)
                                .exp()
                                .clamp(0.69, 1.34)
                        }
                    })
                })
            })
            .collect();
        Plan {
            target,
            pens,
            pressure,
            aperture,
            scale,
            shift: [0.; 2],
            gain: 1.,
            fit: 1.,
            relief: vec![1.; self.glyph.strokes.len()],
            shifts: vec![[0.; 2]; self.glyph.strokes.len()],
            applied_offsets: vec![],
            pairs: vec![],
            adaptations: vec![],
            left_tip: self
                .profile
                .calibration
                .map(|c| c.left_sweep(self.profile.vertical)),
        }
    }
}

/// A pointed left sweep ends at the extremum of the stroke. After a broad
/// cut, move the centre of the cut inside that envelope by its projected
/// half-width. Leave the start, all junctions and the KAGE program intact.
fn trim_sweep(stroke: &mut ExpandedStroke, radius: f64) {
    if stroke.tail().base != 7 {
        return;
    }
    let start = stroke.start_point();
    let (ctrl, end) = match stroke {
        ExpandedStroke::QuadCurve { p2, p3, .. } => (p2, p3),
        ExpandedStroke::CubicCurve { p3, p4, .. } | ExpandedStroke::VertSweep { p3, p4, .. } => {
            (p3, p4)
        }
        _ => return,
    };
    let dx = ctrl.x - end.x;
    let dy = end.y - ctrl.y;
    if dx < 0. || dy < 0. || end.y - start.y < 7. {
        return;
    }
    let length = dx.hypot(dy);
    let chord = (end.x - start.x).hypot(end.y - start.y);
    let ratio = (0.85 * radius).min(chord * 0.16).min(length * 0.35) / length.max(0.1);
    end.x += dy * ratio;
    end.y -= dx * ratio;
    ctrl.x += dy * ratio * 0.45;
    ctrl.y -= dx * ratio * 0.45;
}

/// A shared monotone mapping fixes exact joins and keeps all horizontal and
/// vertical stems straight. No learned control point is written back to KAGE.
fn warp(strokes: &[ExpandedStroke], aperture: [f32; 2]) -> Vec<ExpandedStroke> {
    let map = |v: f64, k: usize| {
        let u = (v - 100.) / 100.;
        v + 100. * aperture[k] as f64 * u * (1. - u * u).max(0.)
    };
    let mut copy = strokes.to_owned();
    for stroke in &mut copy {
        stroke.map_points(|p| moji_kage_format::Point2::new(map(p.x, 0), map(p.y, 1)));
    }
    copy
}

fn extra(plan: &Plan) -> Affine {
    let [sx, sy] = plan.scale.map(f64::from);
    let [dx, dy] = plan.shift.map(f64::from);
    Affine::new([sx, 0., 0., sy, 100. * (1. - sx) + dx, 100. * (1. - sy) + dy])
}

fn framing(p: StyleParams, plan: &Plan) -> Affine {
    let (m, g) = (p.mincho, p.gothic);
    let (sx, sy, x, y) = if p.style == moji_kage_engine::FontStyle::Mincho {
        (m.scale_x, m.scale_y, m.offset_x, m.offset_y)
    } else {
        (g.scale_x, g.scale_y, g.offset_x, g.offset_y)
    };
    Affine::scale_about(plan.fit as f64, (100., 100.))
        * extra(plan)
        * Affine::new([sx, 0., 0., sy, 100. * (1. - sx) + x, 100. * (1. - sy) + y])
}

fn paint(
    strokes: &[ExpandedStroke],
    mut p: StyleParams,
    plan: &Plan,
    ctl: &Controls,
) -> Vec<BezPath> {
    let mincho = p.style == moji_kage_engine::FontStyle::Mincho;
    let cfg = if mincho {
        DensityConfig::from_mincho(&p.mincho)
    } else {
        DensityConfig::from_gothic(&p.gothic)
    };
    let term = f64::from(ctl.terminals);
    p.mincho.hook_left_dx *= term;
    p.mincho.hook_up_dy *= term;
    p.gothic.hook_left_dx *= term;
    p.gothic.hook_up_dy *= term;
    let frame = extra(plan);
    analyze_strokes_with_density(strokes, &cfg)
        .into_iter()
        .zip(&plan.pens)
        .enumerate()
        .map(|(i, (mut a, pen))| {
            [a.scale_h, a.scale_v, a.uroko_scale] = pen.map(f64::from);
            let weight = plan.pressure[i].unwrap_or([1.; 3]).map(f64::from);
            let path = if mincho {
                let mut m = p.mincho;
                if let Some(tip) = plan.left_tip
                    && a.stroke.tail().base == 7
                {
                    m.sweep_tip_w = (tip * a.scale_v).min(m.vert_half_w * 0.85).max(0.4);
                }
                mincho::render_analyzed_stroke_with_pressure(&a, &m, weight)
            } else {
                let mut g = p.gothic;
                if let Some(h) = spacing::corner(strokes, &plan.pens, i, &mut g) {
                    a.scale_h = h / a.modifier_scale;
                }
                gothic::render_analyzed_stroke_with_pressure(&a, &g, weight)
            };
            frame * path
        })
        .collect()
}
