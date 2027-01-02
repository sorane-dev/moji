//! Pure-Rust closed-form ridge whitening matrix trainer.
//!
//! Uses only `std` for linear algebra (Cholesky factorization in `f64`).
//! Generates a 100% synthetic parametric CJK-like stroke corpus with zero
//! third-party data, so the resulting `ridge_matrix.bin` is purely
//! `MIT OR Apache-2.0`.

use crate::Point;
use crate::shape::{FEATURE_SIZE, Feature, Mask};
use crate::sources::thin_mask;

/// Deterministic xorshift64 PRNG (zero external dependencies).
struct Rng(u64);

impl Rng {
    fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }

    fn f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    fn range(&mut self, lo: f64, hi: f64) -> f64 {
        lo + (hi - lo) * self.f64()
    }

    fn usize(&mut self, n: usize) -> usize {
        (self.next_u64() as usize) % n
    }

    fn chance(&mut self, p: f64) -> bool {
        self.f64() < p
    }
}

fn decode_feature(feat: &Feature) -> [f32; FEATURE_SIZE] {
    let mut out = [0.0f32; FEATURE_SIZE];
    let s = feat.norm_inv;
    for (dst, &v) in out.iter_mut().zip(feat.data.iter()) {
        *dst = f32::from(v) * s;
    }
    out
}

/// Push a slightly curved 3-point stroke inside `[x0, x1] × [y0, y1]`.
fn push_stroke(strokes: &mut Vec<Vec<Point>>, rng: &mut Rng, x0: f64, y0: f64, x1: f64, y1: f64) {
    let w = (x1 - x0).max(0.05);
    let h = (y1 - y0).max(0.05);
    let kind = rng.usize(10);
    let mut s = Vec::with_capacity(5);
    match kind {
        // Horizontal stroke (most common in CJK).
        0..=2 => {
            let y = rng.range(y0, y1);
            let a = rng.range(x0, x0 + 0.5 * w);
            let b = rng.range(a + 0.15 * w, x1);
            let tilt = rng.range(-0.08, 0.08) * (b - a);
            let bow = rng.range(-0.04, 0.04) * (b - a);
            s.push([a as f32, y as f32]);
            s.push([((a + b) * 0.5) as f32, (y + tilt * 0.5 + bow) as f32]);
            s.push([b as f32, (y + tilt) as f32]);
        }
        // Vertical stroke.
        3..=5 => {
            let x = rng.range(x0, x1);
            let a = rng.range(y0, y0 + 0.5 * h);
            let b = rng.range(a + 0.15 * h, y1);
            let tilt = rng.range(-0.06, 0.06) * (b - a);
            let bow = rng.range(-0.03, 0.03) * (b - a);
            s.push([x as f32, a as f32]);
            s.push([(x + tilt * 0.5 + bow) as f32, ((a + b) * 0.5) as f32]);
            s.push([(x + tilt) as f32, b as f32]);
        }
        // Left-falling diagonal (harai / Sweep left-down).
        6 => {
            let ax = rng.range(x0 + 0.2 * w, x1);
            let ay = rng.range(y0, y0 + 0.6 * h);
            let len = rng.range(0.2, 0.7) * w.max(h);
            let dx = -len * rng.range(0.35, 0.85);
            let dy = len * rng.range(0.5, 1.0);
            let mx = ax + dx * 0.55 + len * rng.range(0.02, 0.12);
            let my = ay + dy * 0.45;
            s.push([ax as f32, ay as f32]);
            s.push([mx as f32, my as f32]);
            s.push([(ax + dx) as f32, (ay + dy) as f32]);
        }
        // Right-falling diagonal or short dot.
        7 => {
            let ax = rng.range(x0, x1 - 0.15 * w);
            let ay = rng.range(y0, y1 - 0.15 * h);
            let len = rng.range(0.12, 0.65) * w.max(h);
            let dx = len * rng.range(0.4, 0.9);
            let dy = len * rng.range(0.35, 0.95);
            let mx = ax + dx * 0.45 - len * rng.range(0.0, 0.10);
            let my = ay + dy * 0.55;
            s.push([ax as f32, ay as f32]);
            s.push([mx as f32, my as f32]);
            s.push([(ax + dx) as f32, (ay + dy) as f32]);
        }
        // Horizontal-then-vertical corner (折れ).
        8 => {
            let ax = rng.range(x0, x0 + 0.55 * w);
            let ay = rng.range(y0, y0 + 0.55 * h);
            let bx = rng.range(ax + 0.18 * w, x1);
            let cy = rng.range(ay + 0.18 * h, y1);
            let in_tilt = rng.range(-0.1, 0.04) * (bx - ax);
            s.push([ax as f32, ay as f32]);
            s.push([bx as f32, ay as f32]);
            s.push([(bx + in_tilt) as f32, cy as f32]);
        }
        // Vertical-then-horizontal or hook / upward sweep (はね / 挑ね).
        _ => {
            if rng.chance(0.5) {
                let ax = rng.range(x0, x1 - 0.15 * w);
                let ay = rng.range(y0, y0 + 0.5 * h);
                let by = rng.range(ay + 0.2 * h, y1);
                let cx = rng.range(ax + 0.15 * w, x1);
                s.push([ax as f32, ay as f32]);
                s.push([ax as f32, by as f32]);
                s.push([cx as f32, by as f32]);
            } else {
                // Upward rising stroke (てへん / さんずい).
                let ax = rng.range(x0, x1 - 0.1 * w);
                let ay = rng.range(y0 + 0.2 * h, y1);
                let len = rng.range(0.15, 0.5) * w.max(h);
                s.push([ax as f32, ay as f32]);
                s.push([(ax + len * 0.85) as f32, (ay - len * 0.45) as f32]);
            }
        }
    }
    strokes.push(s);
}

fn generate_synthetic_glyph(rng: &mut Rng) -> Vec<Vec<Point>> {
    let mut strokes = Vec::with_capacity(18);
    // Optional structural sub-regions mirroring common CJK layouts.
    let layout = rng.usize(5);
    let regions: &[(f64, f64, f64, f64, f64)] = match layout {
        // Whole box.
        0 => &[(0.0, 0.0, 1.0, 1.0, 1.0)],
        // Left-right (hen + tsukuri).
        1 => &[(0.0, 0.0, 0.42, 1.0, 0.35), (0.38, 0.0, 1.0, 1.0, 0.65)],
        // Top-bottom (kanmuri + ashi).
        2 => &[(0.0, 0.0, 1.0, 0.42, 0.35), (0.0, 0.38, 1.0, 1.0, 0.65)],
        // Enclosure / inner box.
        3 => &[(0.0, 0.0, 1.0, 1.0, 0.45), (0.2, 0.2, 0.8, 0.8, 0.55)],
        // Triple / balanced.
        _ => &[
            (0.0, 0.0, 0.45, 0.5, 0.3),
            (0.5, 0.0, 1.0, 0.5, 0.3),
            (0.1, 0.45, 0.9, 1.0, 0.4),
        ],
    };

    let n_strokes = 2 + rng.usize(16);
    // Occasionally draw an explicit aligned box (口 / 日 / 目 motif).
    if rng.chance(0.35) {
        let bx0 = rng.range(0.08, 0.35);
        let by0 = rng.range(0.08, 0.35);
        let bx1 = rng.range(bx0 + 0.25, 0.95);
        let by1 = rng.range(by0 + 0.25, 0.95);
        strokes.push(vec![[bx0 as f32, by0 as f32], [bx0 as f32, by1 as f32]]);
        strokes.push(vec![
            [bx0 as f32, by0 as f32],
            [bx1 as f32, by0 as f32],
            [bx1 as f32, by1 as f32],
        ]);
        strokes.push(vec![[bx0 as f32, by1 as f32], [bx1 as f32, by1 as f32]]);
        if rng.chance(0.5) {
            let ym = (by0 + by1) * 0.5;
            strokes.push(vec![[bx0 as f32, ym as f32], [bx1 as f32, ym as f32]]);
        }
    }

    for _ in 0..n_strokes {
        let mut r = rng.f64();
        let mut chosen = regions[0];
        for &reg in regions {
            if r <= reg.4 {
                chosen = reg;
                break;
            }
            r -= reg.4;
        }
        push_stroke(&mut strokes, rng, chosen.0, chosen.1, chosen.2, chosen.3);
    }

    // Apply mild global affine handwriting variation on half the samples.
    if rng.chance(0.5) {
        let angle = rng.range(-6.0, 6.0).to_radians();
        let (sa, ca) = angle.sin_cos();
        let shear_x = rng.range(-0.10, 0.10);
        let aspect = rng.range(0.85, 1.18);
        let sx = aspect.sqrt();
        let sy = sx.recip();
        for s in &mut strokes {
            for p in s {
                let gx = (f64::from(p[0]) - 0.5) * sx;
                let gy = (f64::from(p[1]) - 0.5) * sy;
                let gx2 = gx + shear_x * gy;
                p[0] = (0.5 + gx2 * ca - gy * sa) as f32;
                p[1] = (0.5 + gx2 * sa + gy * ca) as f32;
            }
        }
    }
    strokes
}

/// Accumulated second-moment matrix `G = (1/N) X^T X`.
pub struct Moments {
    g: Vec<f64>,
    pub count: usize,
}

impl Moments {
    /// Generate a 100% synthetic parametric CJK-like stroke corpus (zero external data).
    pub fn from_synthetic(num_glyphs: usize, seed: u64) -> Self {
        let d = FEATURE_SIZE;
        let mut g = vec![0.0f64; d * d];
        let mut count = 0usize;
        let mut rng = Rng(seed);
        let mut nz = [(0usize, 0.0f64); FEATURE_SIZE];

        let mut accumulate = |mask: Mask| {
            if mask.is_empty() {
                return;
            }
            let f = decode_feature(&mask.feature());
            let mut len = 0usize;
            for (i, &v) in f.iter().enumerate() {
                if v != 0.0 {
                    nz[len] = (i, f64::from(v));
                    len += 1;
                }
            }
            let active = &nz[..len];
            for (pos, &(i, vi)) in active.iter().enumerate() {
                let row = i * d;
                for &(j, vj) in &active[pos..] {
                    g[row + j] += vi * vj;
                }
            }
            count += 1;
        };

        for _ in 0..num_glyphs {
            let strokes = generate_synthetic_glyph(&mut rng);
            if let Ok(mask) = Mask::from_strokes(&strokes) {
                accumulate(mask);
                if rng.chance(0.5) {
                    accumulate(thin_mask(mask));
                }
            }
        }
        let inv = 1.0 / count.max(1) as f64;
        for i in 0..d {
            for j in i..d {
                let val = g[i * d + j] * inv;
                g[i * d + j] = val;
                g[j * d + i] = val;
            }
        }
        Self { g, count }
    }

    /// Solve `(G + lambda * I)^{-1}` via `f64` Cholesky factorization.
    pub fn invert_ridge(&self, lambda: f64) -> Result<Vec<f64>, String> {
        let d = FEATURE_SIZE;
        let mut l = vec![0.0f64; d * d];
        for i in 0..d {
            for j in 0..=i {
                let mut sum = self.g[i * d + j] + if i == j { lambda } else { 0.0 };
                for k in 0..j {
                    sum -= l[i * d + k] * l[j * d + k];
                }
                if i == j {
                    if sum <= 0.0 {
                        return Err(format!("matrix not positive definite at {i}: {sum}"));
                    }
                    l[i * d + j] = sum.sqrt();
                } else {
                    l[i * d + j] = sum / l[j * d + j];
                }
            }
        }
        let mut a = vec![0.0f64; d * d];
        let mut y = vec![0.0f64; d];
        let mut x = vec![0.0f64; d];
        for col in 0..d {
            for i in 0..d {
                let mut sum = if i == col { 1.0 } else { 0.0 };
                for k in 0..i {
                    sum -= l[i * d + k] * y[k];
                }
                y[i] = sum / l[i * d + i];
            }
            for i in (0..d).rev() {
                let mut sum = y[i];
                for k in (i + 1)..d {
                    sum -= l[k * d + i] * x[k];
                }
                x[i] = sum / l[i * d + i];
            }
            for i in 0..d {
                a[i * d + col] = x[i];
            }
        }
        Ok(a)
    }
}

/// Write a compact symmetric `D×D` matrix (`scale: f32` LE + upper-triangular `i16` LE).
pub fn save_sym_i16(a: &[f64], path: &str) -> std::io::Result<usize> {
    let d = FEATURE_SIZE;
    let mut max_abs = 0.0f64;
    for &v in a {
        max_abs = max_abs.max(v.abs());
    }
    let scale = if max_abs > 0.0 {
        (max_abs / 32_767.0) as f32
    } else {
        1.0
    };
    let inv = 1.0 / f64::from(scale);
    let mut buf = Vec::with_capacity(4 + d * (d + 1));
    buf.extend_from_slice(&scale.to_le_bytes());
    for i in 0..d {
        for j in i..d {
            let q = (a[i * d + j] * inv).round().clamp(-32_767.0, 32_767.0) as i16;
            buf.extend_from_slice(&q.to_le_bytes());
        }
    }
    std::fs::write(path, &buf)?;
    Ok(buf.len())
}
