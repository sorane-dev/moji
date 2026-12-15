//! Shape measurements used by the vector-only composer. The same code
//! runs during Python training and in the Wasm client. Coordinates are in
//! the 128-unit design square, with positive y down. Cubic outlines remain
//! untouched. Only the measurement uses polyline quadrature.
use std::ops::{Add, Mul, Sub};

pub const FEATURES: usize = 64;
const PIECES: usize = 12;

#[repr(C)]
#[derive(Clone, Copy, Default, Debug)]
pub struct Pt {
    pub x: f32,
    pub y: f32,
}
impl Add for Pt {
    type Output = Self;
    fn add(self, r: Pt) -> Pt {
        Pt {
            x: self.x + r.x,
            y: self.y + r.y,
        }
    }
}
impl Sub for Pt {
    type Output = Self;
    fn sub(self, r: Pt) -> Pt {
        Pt {
            x: self.x - r.x,
            y: self.y - r.y,
        }
    }
}
impl Mul<f32> for Pt {
    type Output = Self;
    fn mul(self, t: f32) -> Pt {
        Pt {
            x: self.x * t,
            y: self.y * t,
        }
    }
}
impl Pt {
    fn dot(self, v: Self) -> f32 {
        self.x * v.x + self.y * v.y
    }
    fn cross(self, v: Self) -> f32 {
        self.x * v.y - self.y * v.x
    }
    fn norm(self) -> f32 {
        self.dot(self).sqrt()
    }
}
#[derive(Clone, Copy)]
struct Line {
    a: Pt,
    b: Pt,
    part: usize,
}

#[derive(Default)]
struct Totals {
    twice: f64,
    x: f64,
    y: f64,
    xx: f64,
    yy: f64,
    horiz: f64,
    vert: f64,
    edges: f64,
}

impl Totals {
    fn add(&mut self, a: Pt, b: Pt) {
        let x = a.x as f64;
        let y = a.y as f64;
        let u = b.x as f64;
        let v = b.y as f64;
        let z = x * v - y * u;
        self.twice += z;
        self.x += (x + u) * z;
        self.y += (y + v) * z;
        self.xx += (x * x + x * u + u * u) * z;
        self.yy += (y * y + y * v + v * v) * z;
        self.horiz += (x - u).abs();
        self.vert += (y - v).abs();
        self.edges += (a - b).norm() as f64;
    }
    fn measures(&self) -> [f32; 8] {
        if self.twice.abs() < 1.0e-6 {
            return [0.; 8];
        }
        let x = self.x / (3. * self.twice);
        let y = self.y / (3. * self.twice);
        [
            self.twice.abs() / 16384.,
            x / 128.,
            y / 128.,
            (self.xx / (6. * self.twice) - x * x).max(0.).sqrt() / 53.,
            (self.yy / (6. * self.twice) - y * y).max(0.).sqrt() / 53.,
            self.horiz / 1500.,
            self.vert / 1500.,
            self.twice.abs() / (self.edges.max(1.) * 12.),
        ]
        .map(|v| v.clamp(0., 1.) as f32)
    }
}
struct Stroke {
    i: usize,
    span: usize,
    first: usize,
    steps: usize,
}
fn reduce(x: &[Pt], flags: &[u8], split: usize) -> Option<(Vec<Line>, Vec<Stroke>, [[f32; 8]; 2])> {
    let mut lines = Vec::new();
    let mut strokes = Vec::new();
    let mut sums = [Totals::default(), Totals::default()];
    let mut begin = 0;
    if split == 0 || split >= x.len() || x.len() != flags.len() || flags[split - 1] & 2 == 0 {
        return None;
    }
    for (j, &flag) in flags.iter().enumerate() {
        if flag & 2 == 0 {
            continue;
        }
        let end = j + 1;
        let part = usize::from(begin >= split);
        let mut i = begin;
        while i < end {
            if flags[i] & 1 == 0 {
                return None;
            }
            let first = lines.len();
            let k = if i + 1 < end { i + 1 } else { begin };
            let a = x[i];
            let (span, steps) = if flags[k] & 1 != 0 {
                lines.push(Line { a, b: x[k], part });
                (1, 1)
            } else {
                if i + 3 > end || flags[i + 2] & 1 != 0 {
                    return None;
                }
                let b = x[i + 1];
                let c = x[i + 2];
                let d = if i + 3 < end { x[i + 3] } else { x[begin] };
                let mut prev = a;
                for w in 1..=PIECES {
                    let t = w as f32 / PIECES as f32;
                    let r = 1. - t;
                    let q = a * (r * r * r)
                        + b * (3. * r * r * t)
                        + c * (3. * r * t * t)
                        + d * (t * t * t);
                    lines.push(Line {
                        a: prev,
                        b: q,
                        part,
                    });
                    prev = q;
                }
                (3, PIECES)
            };
            for edge in &lines[first..] {
                sums[part].add(edge.a, edge.b)
            }
            strokes.push(Stroke {
                i,
                span,
                first,
                steps,
            });
            i += span;
        }
        begin = end;
    }
    if begin != x.len() {
        return None;
    }
    Some((lines, strokes, [sums[0].measures(), sums[1].measures()]))
}

fn probe(all: &[Line], start: usize, t: f32, out: &mut [f32]) {
    let l = all[start];
    let origin = l.a + (l.b - l.a) * t;
    let v = l.b - l.a;
    let tangent = v * (1. / v.norm().max(0.00001));
    // Retain three crossings in each direction, plus the winding
    // contribution of the positive/negative half-line, for each part.
    let mut depth = [[1e6f32; 3]; 4];
    let mut winding = [0i32; 4];
    for (i, edge) in all.iter().enumerate() {
        if i == start {
            continue;
        }
        let a = edge.a - origin;
        let b = edge.b - origin;
        let u = a.dot(tangent);
        let v = b.dot(tangent);
        if (u < 0.) == (v < 0.) {
            continue;
        }
        let p = a + (b - a) * (u / (u - v));
        let d = tangent.cross(p);
        let k = usize::from(edge.part != l.part) * 2 + usize::from(d > 0.);
        winding[k] += if u < 0. { 1 } else { -1 };
        let mut q = d.abs();
        for f in &mut depth[k] {
            if q < *f {
                std::mem::swap(&mut q, f)
            }
        }
    }
    for k in 0..4 {
        for j in 0..3 {
            let d = depth[k][j];
            out[4 * k + j] = d / (d + 7.)
        }
        out[4 * k + 3] = 0.5 + 0.5 * (winding[k].clamp(-1, 1) as f32)
    }
}

pub fn measure(x: &[Pt], flags: &[u8], split: usize, out: &mut [f32]) -> bool {
    if out.len() != x.len() * FEATURES
        || x.len() > 4096
        || x.iter().any(|p| !p.x.is_finite() || !p.y.is_finite())
    {
        return false;
    }
    let Some((lines, strokes, measures)) = reduce(x, flags, split) else {
        return false;
    };
    for s in strokes {
        let mut f = [0f32; FEATURES];
        for (k, t) in [0.125f32, 0.52, 0.875].iter().enumerate() {
            let w = *t * s.steps as f32;
            probe(
                &lines,
                s.first + w as usize,
                w.fract(),
                &mut f[16 * k..16 * k + 16],
            );
        }
        let own = usize::from(s.i >= split);
        f[48..56].copy_from_slice(&measures[own]);
        f[56..].copy_from_slice(&measures[1 - own]);
        for j in s.i..s.i + s.span {
            out[j * FEATURES..(j + 1) * FEATURES].copy_from_slice(&f)
        }
    }
    true
}

/// Native interface for generating the training table.
///
/// # Safety
/// All pointers must be valid and aligned for n points, n flag bytes, and
/// n * 64 disjoint output floats for the duration of this call.
#[cfg(not(target_arch = "wasm32"))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn ray_table(
    x: *const Pt,
    flags: *const u8,
    n: usize,
    split: usize,
    dst: *mut f32,
) -> i32 {
    if x.is_null() || flags.is_null() || dst.is_null() || n > 4096 {
        return 0;
    }
    unsafe {
        measure(
            std::slice::from_raw_parts(x, n),
            std::slice::from_raw_parts(flags, n),
            split,
            std::slice::from_raw_parts_mut(dst, n * FEATURES),
        ) as i32
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn box_points(a: f32, b: f32) -> [Pt; 4] {
        [
            Pt { x: a, y: 10. },
            Pt { x: b, y: 10. },
            Pt { x: b, y: 40. },
            Pt { x: a, y: 40. },
        ]
    }
    #[test]
    fn strips() {
        let x = [box_points(8., 14.), box_points(20., 28.)].concat();
        let mut f = [0f32; 8 * FEATURES];
        let flags = [1, 1, 1, 3, 1, 1, 1, 3];
        assert!(measure(&x, &flags, 4, &mut f));
        assert!((f[48] - 360. / 16384.).abs() < 1e-6);
        assert!((f[49] * 128. - 11.).abs() < 1e-5);
        assert!((f[50] * 128. - 25.).abs() < 1e-5);
        assert!((f[FEATURES + 4] - 6. / 13.).abs() < 1e-5);
        assert!((f[FEATURES + 8] - 6. / 13.).abs() < 1e-5);
        assert!((f[FEATURES + 9] - 14. / 21.).abs() < 1e-5);
        assert!(f.iter().all(|x| *x >= 0. && *x <= 1.));
    }
    #[test]
    fn curve_handles() {
        let x = [box_points(8., 14.), box_points(20., 28.)].concat();
        let mut f = [0f32; 8 * FEATURES];
        let mut flags = [1, 1, 1, 3, 1, 1, 1, 3];
        flags[1] = 0;
        flags[2] = 0;
        assert!(measure(&x, &flags, 4, &mut f));
        assert_eq!(&f[..64], &f[64..128]);
        assert_eq!(&f[..64], &f[128..192]);
        flags[1] = 1;
        assert!(!measure(&x, &flags, 4, &mut f));
        assert!(!measure(&x, &flags, 3, &mut f));
    }
}
