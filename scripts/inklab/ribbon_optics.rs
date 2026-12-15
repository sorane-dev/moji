//! Bilinear sampling into a slanted 96 x 48 frame, with OpenCV 5 subpixel
//! positions and uint8 rounding at the input only.
use super::ribbon_dense::{H, W};
use super::ribbon_search::Trace;
pub const N: usize = 128;
#[derive(Clone, Copy)]
pub struct Frame {
    a: f64,
    b: f64,
    c: f64,
    d: f64,
    x: f64,
    y: f64,
    vertical: bool,
}

pub fn at(vertical: bool, u: usize, v: usize) -> usize {
    if vertical { u * N + v } else { v * N + u }
}

impl Frame {
    pub fn new(p: &Trace, vertical: bool) -> Self {
        let mid = |r: &[usize]| (r[0] + r[1] + r[2]) as f64 / 3. + 0.5;
        let n = p.points.len();
        let first = mid(&p.points);
        let last = mid(&p.points[n - 3..]);
        let x = 3. * p.start as f64;
        let a = (n * 3) as f64 / 68.;
        let b = (last - first) / 68.;
        let ratio = (0.67 / (a * a + b * b).sqrt().max(0.02)).max(1.);
        let c = -b * ratio;
        let d = a * ratio;
        let x = x + 1.5 * n as f64 - a * 48. - c * 24.;
        let y = (first + last) * 0.5 - b * 48. - d * 24.;
        Self {
            a,
            b,
            c,
            d,
            x,
            y,
            vertical,
        }
    }

    pub fn crop(self, data: &[u8]) -> Vec<f32> {
        let mut out = vec![0_f32; W * H];
        let sample = |x: i32, y: i32| {
            if !(0..128).contains(&x) || !(0..128).contains(&y) {
                0
            } else {
                data[at(self.vertical, x as usize, y as usize)] as i32
            }
        };
        let px = self.x as f32 - 0.5;
        let py = self.y as f32 - 0.5;
        for i in 0..W {
            let u = i as f32 + 0.5;
            for j in 0..H {
                let v = j as f32 + 0.5;
                let x = px + self.a as f32 * u + self.c as f32 * v;
                let y = py + self.b as f32 * u + self.d as f32 * v;
                let (k, l) = (x.floor() as i32, y.floor() as i32);
                let (q, r) = (x - k as f32, y - l as f32);
                let s = (sample(k, l) as f32 * (1. - q) + sample(k + 1, l) as f32 * q) * (1. - r)
                    + (sample(k, l + 1) as f32 * (1. - q) + sample(k + 1, l + 1) as f32 * q) * r;
                out[i * H + j] = s.round_ties_even() / 255.;
            }
        }
        out
    }

    pub fn scan(self, cells: &[f32], mut emit: impl FnMut(usize, usize, f64, f64)) {
        let det = self.a * self.d - self.b * self.c;
        let a = self.d / det;
        let c = -self.c / det;
        let b = -self.b / det;
        let d = self.a / det;
        let x = self.x + 0.5 * (self.a + self.c) - 0.5;
        let y = self.y + 0.5 * (self.b + self.d) - 0.5;
        let ox = -(a * x + c * y);
        let oy = -(b * x + d * y);
        let sample = |x: i32, y: i32| {
            if !(0..W as i32).contains(&x) || !(0..H as i32).contains(&y) {
                (0., 0.)
            } else {
                let k = x as usize * 2 * H + y as usize;
                (cells[k] as f64, cells[k + H] as f64)
            }
        };
        for i in 0..N {
            let x = a * i as f64 + ox;
            let y = b * i as f64 + oy;
            for j in 0..N {
                let s = x + c * j as f64;
                let t = y + d * j as f64;
                let (k, l) = (s.floor() as i32, t.floor() as i32);
                if k < -1 || k >= W as i32 || l < -1 || l >= H as i32 {
                    continue;
                }
                let (q, r) = (s - k as f64, t - l as f64);
                let (mut alpha, mut cover) = (0., 0.);
                for ((f, g), wt) in [
                    (sample(k, l), (1. - q) * (1. - r)),
                    (sample(k + 1, l), q * (1. - r)),
                    (sample(k, l + 1), (1. - q) * r),
                    (sample(k + 1, l + 1), q * r),
                ] {
                    alpha += f * wt;
                    cover += g * wt;
                }
                emit(i, j, alpha, cover)
            }
        }
    }
}
