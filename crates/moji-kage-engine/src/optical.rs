//! Predict *changes* in ink, leaving the type codes, positioning, shared
//! outlines and data model alone. No call into the training environment.
use crate::{
    AnalyzedStroke, DensityConfig, MinchoParams, analyze_strokes_with_topology,
    mincho::render_analyzed_stroke,
};
use kurbo::BezPath;
use moji_kage_format::ExpandedStroke;

pub const CHANNELS: usize = 5;
pub type Controls = [f64; CHANNELS];

pub fn analyze<'a>(src: &'a [ExpandedStroke], params: &MinchoParams) -> Vec<AnalyzedStroke<'a>> {
    analyze_strokes_with_topology(src, &DensityConfig::from_mincho(params)).0
}

/// Pressure along stems, across hairlines, serif scale, hook reach and
/// release at the end of a sweep. 0 is the exact unmodified Regular.
pub fn draw(a: &AnalyzedStroke, params: &MinchoParams, delta: Controls) -> BezPath {
    let mut p = *params;
    let [vert, horiz, serif, hook, sweep] = delta;
    p.vert_half_w *= 1. + vert;
    p.curve_half_w *= 1. + vert;
    p.dot_start_w *= 1. + vert;
    p.dot_end_w *= 1. + vert;
    p.right_sweep_start_w *= 1. + vert;
    p.right_sweep_max_w *= 1. + vert;
    p.horiz_half_w *= 1. + horiz;
    p.uroko_w *= 1. + serif;
    p.uroko_h *= 1. + serif;
    p.hook_left_dx *= 1. + hook;
    p.hook_left_dy *= 1. + hook;
    p.hook_up_dx *= 1. + hook;
    p.hook_up_dy *= 1. + hook;
    p.sweep_taper_exp *= 1. + sweep;
    p.sweep_tip_w *= 1. + sweep;
    p.right_sweep_foot_len *= 1. + sweep;
    p.right_sweep_foot_drop *= 1. + sweep;
    render_analyzed_stroke(a, &p)
}

#[derive(Clone, Copy)]
struct Boxed {
    a: f64,
    b: f64,
    c: f64,
    d: f64,
    len: f64,
    h: f64,
    v: f64,
}
fn bounds(item: &AnalyzedStroke) -> Boxed {
    let pts = item.stroke.all_points();
    let mut a = 200_f64;
    let mut b = 200_f64;
    let mut c = 0_f64;
    let mut d = 0_f64;
    let mut len = 0.;
    let mut h = 0.;
    let mut v = 0.;
    for p in &pts {
        a = a.min(p.x);
        b = b.min(p.y);
        c = c.max(p.x);
        d = d.max(p.y);
    }
    for s in pts.windows(2) {
        let dx = (s[1].x - s[0].x).abs();
        let dy = (s[1].y - s[0].y).abs();
        let r = dx.hypot(dy).max(1e-5);
        len += r;
        h += dx * dx / r;
        v += dy * dy / r;
    }
    Boxed {
        a,
        b,
        c,
        d,
        len,
        h,
        v,
    }
}
pub fn features(items: &[AnalyzedStroke]) -> Vec<Vec<f32>> {
    let ext: Vec<_> = items.iter().map(bounds).collect();
    let n = items.len() as f64;
    let sum = |f: fn(&Boxed) -> f64| ext.iter().map(f).sum::<f64>();
    let length = sum(|r| r.len).max(0.1);
    let ink = sum(|r| r.h * 6. + r.v * 12.) / 40000.;
    let mut result = Vec::with_capacity(items.len());
    for (i, t) in items.iter().enumerate() {
        let stroke = t.stroke;
        let kind = match stroke {
            ExpandedStroke::Straight { .. } => 0,
            ExpandedStroke::QuadCurve { .. } => 1,
            ExpandedStroke::CubicCurve { .. } => 2,
            ExpandedStroke::Bend { .. } => 3,
            ExpandedStroke::OtsuCurve { .. } => 4,
            ExpandedStroke::VertSweep { .. } => 5,
        };
        let e = ext[i];
        let len = e.len.max(0.1);
        let start = stroke.start_point();
        let end = stroke.end_point();
        let mut air = [50_f64; 4];
        let mut near = [50_f64; 2];
        let mut crowd = 0.;
        for (j, q) in ext.iter().enumerate() {
            if i == j {
                continue;
            }
            // Overlap in the long direction and clearance in the other.
            let along = (e.c.min(q.c) - e.a.max(q.a)).max(0.);
            let across = (e.d.min(q.d) - e.b.max(q.b)).max(0.);
            if along > 4. && q.h > q.v {
                if e.b >= q.d {
                    air[0] = air[0].min(e.b - q.d)
                }
                if q.b >= e.d {
                    air[1] = air[1].min(q.b - e.d)
                }
            }
            if across > 4. && q.v > q.h {
                if e.a >= q.c {
                    air[2] = air[2].min(e.a - q.c)
                }
                if q.a >= e.c {
                    air[3] = air[3].min(q.a - e.c)
                }
            }
            for (k, p) in [start, end].iter().enumerate() {
                let dx = (p.x - q.c).max(q.a - p.x).max(0.);
                let dy = (p.y - q.d).max(q.b - p.y).max(0.);
                near[k] = near[k].min(dx.hypot(dy));
            }
            let dx = (e.a - q.c).max(q.a - e.c).max(0.);
            let dy = (e.b - q.d).max(q.b - e.d).max(0.);
            crowd += (1. - dx.hypot(dy) / 38.).max(0.);
        }
        let mut x = vec![
            n / 20.,
            length / 1000.,
            sum(|q| q.h) / length,
            ink,
            len / 160.,
            e.h / len,
            e.v / len,
            (e.c - e.a) / 160.,
            (e.d - e.b) / 160.,
            (end.x - start.x) / 160.,
            (end.y - start.y) / 160.,
            (start.x - 100.) / 100.,
            (start.y - 100.) / 100.,
            (end.x - 100.) / 100.,
            (end.y - 100.) / 100.,
            t.scale_h,
            t.scale_v,
            t.uroko_scale,
            t.modifier_scale,
            crowd / 10.,
        ];
        x.extend(air.map(|v| v / 50.));
        x.extend(near.map(|v| v / 50.));
        x.extend((0..6).map(|k| (k == kind) as i32 as f64));
        for code in [stroke.head().raw, stroke.tail().raw] {
            x.extend(
                [0, 2, 4, 5, 7, 8, 12, 13, 22, 23, 32].map(|v| (code % 100 == v) as i32 as f64),
            )
        }
        result.push(x.iter().map(|&v| v as f32).collect());
    }
    result
}

use serde::Deserialize;
#[derive(Deserialize)]
struct Dense {
    weight: Vec<Vec<f32>>,
    bias: Vec<f32>,
}
#[derive(Deserialize)]
struct Head {
    low: [[f32; 5]; 2],
    span: [[f32; 5]; 2],
    bias: [[f32; 5]; 2],
    layers: Vec<Dense>,
}
#[derive(Deserialize)]
pub struct Pen {
    format: u32,
    mean: Vec<f32>,
    scale: Vec<f32>,
    global: Head,
    stroke: Head,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Response {
    Global,
    Stroke,
}

fn sigmoid(x: f32) -> f32 {
    1. / (1. + (-x).exp())
}

impl Pen {
    pub fn parse(raw: &[u8]) -> Result<Self, String> {
        let net: Self = serde_json::from_slice(raw).map_err(|e| e.to_string())?;
        let finite = |a: &[f32]| a.iter().all(|x| x.is_finite() && x.abs() < 500.);
        if net.format != 1
            || net.mean.len() != 54
            || net.scale.len() != 54
            || !finite(&net.mean)
            || !finite(&net.scale)
            || net.scale.iter().any(|x| *x < 0.001)
            || !net.global.layers.is_empty()
            || net.stroke.layers.len() != 3
        {
            return Err("wrong input shape or model version".to_owned());
        }
        for head in [&net.global, &net.stroke] {
            for row in 0..2 {
                if !finite(&head.bias[row]) || !finite(&head.low[row]) || !finite(&head.span[row]) {
                    return Err("invalid calibration".to_owned());
                }
                for (&x, &u) in head.low[row].iter().zip(&head.span[row]) {
                    if x < -0.5 || u <= 0. || x + u > 0.5 {
                        return Err("invalid pressure limits".to_owned());
                    }
                }
            }
            for (layer, (from, to)) in head.layers.iter().zip([(54, 40), (40, 24), (24, 10)]) {
                if layer.bias.len() != to
                    || layer.weight.len() != to
                    || !finite(&layer.bias)
                    || !layer.weight.iter().all(|r| r.len() == from && finite(r))
                {
                    return Err("invalid dimensions".to_owned());
                }
            }
        }
        Ok(net)
    }
    fn control(&self, f: Vec<f32>, mode: Response) -> [Controls; 2] {
        let head = if mode == Response::Global {
            &self.global
        } else {
            &self.stroke
        };
        let mut x: Vec<f32> = f
            .iter()
            .enumerate()
            .map(|(i, q)| (q - self.mean[i]) / self.scale[i])
            .collect();
        for (j, l) in head.layers.iter().enumerate() {
            x = l
                .weight
                .iter()
                .zip(&l.bias)
                .map(|(w, b)| {
                    let u = w.iter().zip(&x).fold(*b, |v, (a, z)| v + a * z);
                    if j + 1 < head.layers.len() {
                        u * sigmoid(u)
                    } else {
                        u
                    }
                })
                .collect()
        }
        std::array::from_fn(|i| {
            std::array::from_fn(|j| {
                let offset = if head.layers.is_empty() {
                    0.
                } else {
                    x[i * CHANNELS + j]
                };
                f64::from(head.low[i][j] + head.span[i][j] * sigmoid(offset + head.bias[i][j]))
            })
        })
    }
    pub fn predict(&self, items: &[AnalyzedStroke], mode: Response) -> Vec<[Controls; 2]> {
        features(items)
            .into_iter()
            .map(|f| self.control(f, mode))
            .collect()
    }
}

pub fn assembled(parts: &[BezPath]) -> BezPath {
    let mut path = BezPath::new();
    for p in parts {
        path.extend(p.iter())
    }
    path
}
pub fn apply(
    controls: &[[Controls; 2]],
    items: &[AnalyzedStroke],
    p: &MinchoParams,
    which: usize,
) -> Vec<BezPath> {
    assert_eq!(items.len(), controls.len());
    items
        .iter()
        .zip(controls)
        .map(|(a, ctrl)| draw(a, p, ctrl[which]))
        .collect()
}

/// Bundled optical-weight predictor, shared by the native tool and the editor.
pub const WEIGHTS: &[u8] = include_bytes!("ink-weights.json");

#[derive(Clone, Copy)]
pub enum Pressure<'p> {
    Light(&'p Pen),
    Regular,
    Medium(&'p Pen),
}

#[derive(Clone, Copy)]
pub enum Treatment {
    Global,
    Stroke,
    Guarded,
    Balanced,
}

impl Pressure<'_> {
    pub fn coordinate(self) -> i8 {
        match self {
            Self::Light(_) => -1,
            Self::Regular => 0,
            Self::Medium(_) => 1,
        }
    }

    /// Build the stroke layers before the optional terminal pen. This is
    /// also the fallback when a proposed terminal does not pass its proof.
    pub fn layers(self, a: &[AnalyzedStroke], p: &MinchoParams, method: Treatment) -> Vec<BezPath> {
        let (pen, which) = match self {
            Self::Light(pen) => (pen, 0),
            Self::Medium(pen) => (pen, 1),
            Self::Regular => return a.iter().map(|s| draw(s, p, [0.; CHANNELS])).collect(),
        };
        let mode = match method {
            Treatment::Global => Response::Global,
            _ => Response::Stroke,
        };
        let shifts = pen.predict(a, mode);
        match method {
            Treatment::Balanced => crate::preserve::balanced(a, p, &shifts, which).0,
            Treatment::Guarded => {
                let paths = apply(&shifts, a, p, which);
                crate::preserve::enforce(a, p, paths, which).0
            }
            Treatment::Global | Treatment::Stroke => apply(&shifts, a, p, which),
        }
    }
}
