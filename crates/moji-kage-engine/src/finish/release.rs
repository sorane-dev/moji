//! Emit both sides of one sweep together. Entry tangents are supplied
//! by the source contour. The cap has precisely two corners at lift-off.
use super::cut::Cut;
use kurbo::{BezPath, Point};
use serde::Deserialize;
#[derive(Deserialize)]
struct Dense {
    weight: Vec<Vec<f32>>,
    bias: Vec<f32>,
}

#[derive(Deserialize)]
pub(super) struct Release {
    version: u32,
    offset: Vec<f32>,
    scale: Vec<f32>,
    layers: [Dense; 3],
}

fn sane(data: &[f32], n: usize) -> bool {
    data.len() == n && data.iter().all(|v| v.is_finite() && v.abs() < 1e7_f32)
}

impl Release {
    pub fn read(data: &[u8]) -> Result<Self, String> {
        let r: Self = serde_json::from_slice(data).map_err(|e| e.to_string())?;
        let inputs = match r.version {
            1 => 53,
            2 | 3 => 65,
            _ => return Err("unknown left-sweep model".into()),
        };
        let size = [inputs, 64, 48, if r.version == 3 { 6 } else { 5 }];
        if !sane(&r.offset, inputs)
            || !sane(&r.scale, inputs)
            || r.scale.iter().any(|v| *v <= 0.)
            || !r.layers.iter().enumerate().all(|(i, k)| {
                sane(&k.bias, size[i + 1])
                    && k.weight.len() == size[i + 1]
                    && k.weight.iter().all(|row| sane(row, size[i]))
            })
        {
            return Err("invalid left-sweep model".into());
        }
        Ok(r)
    }
    pub fn values(&self, features: &[f32]) -> Option<[f32; 6]> {
        if !sane(features, 53) || ![-1., 0., 1., 2.].contains(&features[0]) {
            return None;
        }
        let mut inputs = features.to_vec();
        if inputs[0] == 2.0 {
            inputs[0] = 1.5;
        }
        if self.version >= 2 {
            inputs.extend(motion(features));
        }
        let mut z: Vec<f32> = inputs
            .iter()
            .zip(&self.offset)
            .zip(&self.scale)
            .map(|((&x, &o), &s)| ((x - o) / s).clamp(-4., 4.))
            .collect();
        for (i, m) in self.layers.iter().enumerate() {
            z = m
                .weight
                .iter()
                .zip(&m.bias)
                .map(|(w, &b)| {
                    let y = b + w.iter().zip(&z).map(|(a, x)| a * x).sum::<f32>();
                    if i == 2 { y } else { y / (1. + (-y).exp()) }
                })
                .collect();
        }
        if self.version < 3 {
            z.push(0.);
        }
        if !sane(&z, 6) {
            return None;
        }
        z.try_into().ok()
    }

    pub fn render(&self, cut: &Cut, feat: &[f32]) -> Option<BezPath> {
        let z = self.values(feat)?.map(f64::from);
        let m = cut.dir.map(|t| t.y / t.x);
        path(cut.depth, cut.width, m, feat[8] as f64, z)
    }
}

/// Both directions are measured in the same outward, left-slanting frame
/// as the cut. Only the original stroke and its seam enter these cues.
fn motion(x: &[f32]) -> [f32; 12] {
    let d = x[3] as f64;
    let w = x[4] as f64;
    let slope = |v: f64| v / (1. - v * v).max(0.04).sqrt();
    let (a, b) = (slope(x[5] as f64), slope(x[6] as f64));
    let entry = (a + b) * 0.5;
    let (dx, dy) = (x[16] as f64, x[17] as f64);
    let end = (-0.6 * dx - 0.8 * dy) / (-0.8 * dx + 0.6 * dy).max(0.25);
    let change = (a - b) * d;
    let center = x[8] as f64;
    [
        entry,
        end,
        end.atan() - entry.atan(),
        change.clamp(-100., 100.),
        (w + change).clamp(-100., 100.),
        change / w.max(5.),
        w / entry.hypot(1.),
        center - entry * d,
        center - 0.5 * (entry + end) * d,
        center - end * d,
        d / (x[18] as f64).max(40.),
        ((center - entry * d) / entry.hypot(1.)) / w.max(5.),
    ]
    .map(|v| v as f32)
}

fn path(depth: f64, width: f64, slope: [f64; 2], datum: f64, z: [f64; 6]) -> Option<BezPath> {
    let g = 0.72 * z[5].tanh();
    let center = datum + 13. * z[0].clamp(-4., 4.);
    let dx = 8. * z[1].clamp(-3., 3.);
    let dy = (17.5 + 4. * z[2]).clamp(8., 29.);
    let length = [depth + dx.min(0.), depth - dx.max(0.)];
    if length.iter().any(|&v| v < 3.) {
        return None;
    }
    let side = |j: usize| {
        let sign = if j == 0 { 0.5 } else { -0.5 };
        let l = length[j];
        let start = sign * width;
        let goal = center + sign * dy;
        let velocity = slope[j] * l;
        // x(t)=l*q with q=t+g*t*(1-t). Its derivative is always positive.
        // y(t)=start+v*q+(goal-start-v-b)*t²+b*t³.
        let b = 14. * z[3 + j].clamp(-3.5, 3.5);
        let a = goal - start - velocity - b;
        [
            Point::new(0., start),
            Point::new((1. + g) * l / 3., start + (1. + g) * velocity / 3.),
            Point::new((2. + g) * l / 3., start + ((2. + g) * velocity + a) / 3.),
            Point::new(l, goal),
        ]
    };
    let [p, q] = [side(0), side(1)];
    let mut cap = BezPath::new();
    cap.move_to(p[0]);
    cap.curve_to(p[1], p[2], p[3]);
    cap.line_to(q[3]);
    cap.curve_to(q[2], q[1], q[0]);
    cap.is_finite().then_some(cap)
}

#[cfg(test)]
mod tests {
    use super::*;
    use kurbo::{PathEl, Shape};
    #[test]
    fn seam_velocity_and_lift_are_independent() {
        let z = [0.25, 1.5, -0.25, 1., -1., 1.5];
        let result = path(187., 48., [-0.2, -0.1], -10., z).unwrap();
        let [
            PathEl::MoveTo(p),
            PathEl::CurveTo(a, _, l),
            PathEl::LineTo(r),
            PathEl::CurveTo(_, b, q),
        ] = result.elements()
        else {
            panic!("wrong or missing corners")
        };
        assert_eq!(*p, Point::new(0., 24.));
        assert_eq!(*q, Point::new(0., -24.));
        assert!(((a.y - p.y) / a.x + 0.2).abs() < 1e-12);
        assert!(((b.y - q.y) / b.x + 0.1).abs() < 1e-12);
        assert_eq!(l.x - r.x, 12.);
        assert_eq!(l.y - r.y, 16.5);
        assert!((result.bounding_box().x1 - 187.).abs() < 1e-8);
        assert!(result.area() < 0.);
    }
    #[test]
    fn two_beziers_follow_the_trained_motion() {
        use kurbo::{CubicBez, ParamCurve};
        for speed in [-4., -0.6, 0., 0.8, 4.] {
            let z = [0.25, -1.5, -0.25, 1., -1., speed];
            let path = path(187., 48., [-0.2, -0.1], -10., z).unwrap();
            let [
                PathEl::MoveTo(p),
                PathEl::CurveTo(a, b, l),
                PathEl::LineTo(r),
                PathEl::CurveTo(c, d, q),
            ] = path.elements()
            else {
                panic!("invalid lift")
            };
            for (curve, length, slope, start, end, turn) in [
                (CubicBez::new(*p, *a, *b, *l), 175., -0.2, 24., 1.5, 14.),
                (CubicBez::new(*q, *d, *c, *r), 187., -0.1, -24., -15., -14.),
            ] {
                for i in 0..=32 {
                    let s = f64::from(i) / 32.;
                    let g = 0.72 * speed.tanh();
                    let t = 2. * s / (1. + g + ((1. + g).powi(2) - 4. * g * s).sqrt());
                    let y = start
                        + s * length * slope
                        + t * t * (end - start - length * slope + turn * (t - 1.));
                    let pt = curve.eval(t);
                    assert!((pt.x - s * length).abs() < 1e-10);
                    assert!((pt.y - y).abs() < 1e-10);
                }
            }
        }
    }

    #[test]
    fn reject_nonfinite_and_short_cuts() {
        assert!(path(15., 10., [0.; 2], 15., [2.; 6]).is_none());
        assert!(path(180., 60., [0., f64::NAN], 0., [0.; 6]).is_none());
        assert!(Release::read(b"{}").is_err());
    }
}
