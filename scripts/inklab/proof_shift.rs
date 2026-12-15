//! Pull a small number of critical-pixel constraints back to the curves.
//! Translate a knot and both its handles together. This keeps the direction
//! and length of each handle, including intentional corners.
//!
//! The map u -> positions is linear. Correlate shifts with a Gaussian
//! kernel on a circle parameterized by cumulative knot distance.
use super::kana_lens::Loops;
use std::ops::{Add, Mul, Sub};

#[derive(Clone, Copy, Debug, Default)]
pub struct P(pub f64, pub f64);
impl Add for P {
    type Output = Self;
    fn add(self, z: Self) -> Self {
        P(self.0 + z.0, self.1 + z.1)
    }
}
impl Sub for P {
    type Output = Self;
    fn sub(self, z: Self) -> Self {
        P(self.0 - z.0, self.1 - z.1)
    }
}
impl Mul<f64> for P {
    type Output = Self;
    fn mul(self, t: f64) -> Self {
        P(self.0 * t, self.1 * t)
    }
}
impl P {
    pub fn dot(self, z: Self) -> f64 {
        self.0 * z.0 + self.1 * z.1
    }
    pub fn norm(self) -> f64 {
        self.dot(self).sqrt()
    }
    pub fn at(x: &[f64], i: usize) -> Self {
        P(x[i], x[i + 1])
    }
    pub fn write(self, x: &mut [f64], i: usize) {
        x[i] += self.0;
        x[i + 1] += self.1;
    }
}

type Curve = [P; 4];

fn bisect([a, b, c, d]: Curve) -> (Curve, Curve) {
    let (p, q, r) = ((a + b) * 0.5, (b + c) * 0.5, (c + d) * 0.5);
    let (u, v) = ((p + q) * 0.5, (q + r) * 0.5);
    let w = (u + v) * 0.5;
    ([a, p, u, w], [w, v, r, d])
}

fn clip_arc(c: Curve, offset: f64, span: f64, origin: P, out: &mut [P; 2]) {
    let x = c.map(|p| p.0 - origin.0);
    let y = c.map(|p| p.1 - origin.1);
    if x.iter().all(|v| *v < 0.)
        || y.iter().all(|v| *v < 0.)
        || x.iter().all(|v| *v > 1.)
        || y.iter().all(|v| *v > 1.)
    {
        return;
    }
    let inside = x.iter().chain(y.iter()).all(|v| (0.0..=1.).contains(v));
    if !inside && span > 1.0e-7 {
        let (first, second) = bisect(c);
        let h = span * 0.5;
        clip_arc(first, offset, h, origin, out);
        clip_arc(second, offset + h, h, origin, out);
        return;
    }
    let [a, b, c, d] = c;
    let mut factor = 1.;
    for axis in [x, y] {
        if axis.iter().all(|v| v.abs() < 1e-11) || axis.iter().all(|v| (v - 1.).abs() < 1e-11) {
            factor *= 0.5;
        }
    }
    // Integrate N_i(t) times the exterior line normal. On this subcurve
    // the derivative is a quadratic in local time, while N_i uses the
    // full segment time. Three nodes integrate their product exactly.
    for (s, w) in [
        (0.11270166537925831, 5. / 18.),
        (0.5, 8. / 18.),
        (0.8872983346207417, 5. / 18.),
    ] {
        let q = 1. - s;
        if !inside {
            let place =
                a * (q * q * q) + b * (3. * q * q * s) + c * (3. * q * s * s) + d * (s * s * s)
                    - origin;
            if !(0.0..=1.).contains(&place.0) || !(0.0..=1.).contains(&place.1) {
                continue;
            }
        }
        let dp = (b - a) * (3. * q * q) + (c - b) * (6. * q * s) + (d - c) * (3. * s * s);
        let t = offset + s * span;
        let power = t * t * (3. - 2. * t);
        let z = P(-dp.1, dp.0) * (w * factor);
        out[0] = out[0] + z * (1. - power);
        out[1] = out[1] + z * power;
    }
}

pub fn jacobian(g: &Loops, p: &[f64], pixel: usize, scale: f64, side: usize) -> Vec<P> {
    let mut out = vec![P::default(); g.next.len()];
    let o = P((pixel % side) as f64, (pixel / side) as f64);
    for (i, &j) in g.next.iter().enumerate() {
        let mut d = [P::default(); 2];
        let at = |k| P::at(p, k);
        clip_arc(
            [at(6 * i), at(6 * i + 2), at(6 * i + 4), at(6 * j)],
            0.,
            1.,
            o,
            &mut d,
        );
        out[i] = out[i] + d[0] * scale;
        out[j] = out[j] + d[1] * scale;
    }
    out
}

pub fn apply(g: &Loops, src: &[f64], shift: &[P], step: f64) -> Vec<f64> {
    let mut result = src.to_vec();
    for (i, &s) in shift.iter().enumerate() {
        let d = s * step;
        d.write(&mut result, 6 * i);
        d.write(&mut result, 6 * i + 2);
        d.write(&mut result, 6 * g.prev[i] + 4);
    }
    result
}
pub fn dot(a: &[P], b: &[P]) -> f64 {
    a.iter().zip(b).map(|(&x, &y)| x.dot(y)).sum()
}

pub struct Kernel {
    pub adj: Vec<Vec<(usize, f64)>>,
}
impl Kernel {
    pub fn new(g: &Loops, x: &[f64], radius: f64) -> Self {
        let n = g.next.len();
        let mut adj = vec![vec![]; n];
        let mut k = 0;
        for &len in &g.lengths {
            let mut arc = vec![0.];
            for id in k..k + len {
                let q = (P::at(x, 6 * id) - P::at(x, 6 * g.next[id]))
                    .norm()
                    .max(0.4);
                arc.push(arc.last().unwrap() + q);
            }
            let s = arc[len];
            for i in 0..len {
                for j in 0..len {
                    let diff = (arc[i] - arc[j]).abs();
                    let pi = std::f64::consts::PI;
                    let d = (pi * diff / s).sin() * (s / pi);
                    let v = (-0.5 * (d / radius.max(1e-6)).powi(2)).exp();
                    // Identity residual keeps sub-knot-width cuts adjustable.
                    adj[k + i].push((k + j, if i == j { 1.045 } else { v }));
                }
            }
            k += len;
        }
        Self { adj }
    }
    pub fn smooth(&self, v: &[P]) -> Vec<P> {
        self.adj
            .iter()
            .map(|row| row.iter().fold(P::default(), |p, &(i, w)| p + v[i] * w))
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kana_lens::Film;
    #[test]
    fn compare_directional_derivatives() {
        let g = Loops::new(&[4.]).unwrap();
        // Exclude integer tangencies where a symmetric finite difference
        // converges only as sqrt(step).
        let p = [
            11.21, 62., 11.21, 82., 38., 111.1, 63., 111.1, 88., 111.1, 113.06, 84., 113.06, 61.,
            113.06, 32., 81., 10.75, 64., 10.75, 33., 10.75, 11.21, 44.,
        ];
        let direction = [P(0.9, -0.2), P(0.1, 0.7), P(-1., 0.57), P(-0.9, -0.83)];
        let step = 1e-5;
        let a = Film::paint(&g, &apply(&g, &p, &direction, step), false);
        let b = Film::paint(&g, &apply(&g, &p, &direction, -step), false);
        for j in 0..a.alpha.len() {
            if (a.alpha[j] - b.alpha[j]).abs() > 1e-10 {
                let expected = (a.alpha[j] - b.alpha[j]) / (2. * step);
                let actual = dot(&jacobian(&g, &p, j, 1., 128), &direction);
                assert!((expected - actual).abs() < 0.00002, "{expected} {actual}");
            }
        }
    }
}
