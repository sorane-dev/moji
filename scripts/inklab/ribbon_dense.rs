//! A column-wise temporal network, evaluated at the design table.
//! Weight panels of 16 outputs let the compiler vectorize four adjacent
//! time samples together on wasm SIMD128 without a BLAS dependency.
use std::convert::TryInto;
pub const W: usize = 96;
pub const H: usize = 48;
const GROUP: usize = 16;
type Panel = [f32; GROUP];

struct Buffer<'a>(&'a [f32]);
impl<'a> Buffer<'a> {
    fn size(&mut self) -> Option<usize> {
        let a = *self.0.first()?;
        if !(1.0..=256.0).contains(&a) || a.round() != a {
            return None;
        }
        self.0 = &self.0[1..];
        Some(a as usize)
    }
    fn take(&mut self, n: usize) -> Option<&'a [f32]> {
        if n > self.0.len() {
            return None;
        }
        let (v, b) = self.0.split_at(n);
        self.0 = b;
        Some(v)
    }
}

struct Matrix {
    weight: Vec<Panel>,
    bias: Vec<Panel>,
    dim: usize,
    channels: usize,
}

impl Matrix {
    fn parse(z: &mut Buffer, dim: usize, channels: usize) -> Option<Self> {
        if !channels.is_multiple_of(GROUP) {
            return None;
        }
        let raw = z.take(dim * channels)?;
        let mut weight = Vec::with_capacity(raw.len() / GROUP);
        for tile in raw.chunks_exact(dim * GROUP) {
            for i in 0..dim {
                weight.push(std::array::from_fn(|j| tile[j * dim + i]))
            }
        }
        let bias = z
            .take(channels)?
            .chunks_exact(GROUP)
            .map(|b| b.try_into().unwrap())
            .collect();
        Some(Self {
            weight,
            bias,
            dim,
            channels,
        })
    }

    #[inline(never)]
    fn apply(&self, v: &[f32], out: &mut [f32]) {
        let d = self.dim;
        let c = self.channels;
        for (parts, slice) in v.chunks_exact(4 * d).zip(out.chunks_exact_mut(4 * c)) {
            let (x0, parts) = parts.split_at(d);
            let (x1, parts) = parts.split_at(d);
            let (x2, x3) = parts.split_at(d);
            for (j, panel) in self.weight.chunks_exact(d).enumerate() {
                let mut y0 = self.bias[j];
                let mut y1 = y0;
                let mut y2 = y0;
                let mut y3 = y0;
                for i in 0..d {
                    let a = &panel[i];
                    let u = x0[i];
                    let v = x1[i];
                    let r = x2[i];
                    let s = x3[i];
                    for k in 0..GROUP {
                        y0[k] += a[k] * u;
                        y1[k] += a[k] * v;
                        y2[k] += a[k] * r;
                        y3[k] += a[k] * s;
                    }
                }
                let t = j * GROUP;
                slice[t..t + GROUP].copy_from_slice(&y0);
                slice[t + c..t + c + GROUP].copy_from_slice(&y1);
                slice[t + 2 * c..t + 2 * c + GROUP].copy_from_slice(&y2);
                slice[t + 3 * c..t + 3 * c + GROUP].copy_from_slice(&y3);
            }
        }
    }
}

struct Norm {
    gain: Vec<f32>,
    shift: Vec<f32>,
}

impl Norm {
    fn parse(z: &mut Buffer, n: usize) -> Option<Self> {
        Some(Self {
            gain: z.take(n)?.to_vec(),
            shift: z.take(n)?.to_vec(),
        })
    }

    fn apply(&self, x: &[f32], y: &mut [f32]) {
        let m = self.gain.len();
        for (v, u) in x.chunks_exact(m).zip(y.chunks_exact_mut(m)) {
            let mu = v.iter().sum::<f32>() / (m as f32);
            let var = v.iter().map(|x| (x - mu) * (x - mu)).sum::<f32>() / (m as f32);
            let scale = 1. / (var + 1e-5).sqrt();
            for t in 0..m {
                u[t] = (v[t] - mu) * scale * self.gain[t] + self.shift[t]
            }
        }
    }
}

struct Layer {
    delta: usize,
    norm: Norm,
    first: Matrix,
    second: Matrix,
}

pub struct Section {
    width: usize,
    phase: Vec<f32>,
    entry: Matrix,
    blocks: Vec<Layer>,
    norm: Norm,
    mask: Matrix,
}

impl Section {
    pub fn parse(raw: &[f32]) -> Option<Self> {
        if raw.iter().any(|x| !x.is_finite() || x.abs() > 500.) {
            return None;
        }
        let mut b = Buffer(raw);
        let n = b.size()?;
        let count = b.size()?;
        if count > 20 || n > 128 || n < 16 || !n.is_multiple_of(GROUP) {
            return None;
        }
        let phase = b.take(W)?.to_vec();
        let entry = Matrix::parse(&mut b, H + 2, n)?;
        let mut blocks = Vec::new();
        for _ in 0..count {
            let delta = b.size()?;
            if delta >= W {
                return None;
            }
            blocks.push(Layer {
                delta,
                norm: Norm::parse(&mut b, n)?,
                first: Matrix::parse(&mut b, n * 3, n * 2)?,
                second: Matrix::parse(&mut b, n * 2, n)?,
            });
        }
        let norm = Norm::parse(&mut b, n)?;
        let mask = Matrix::parse(&mut b, n, H * 2)?;
        if !b.0.is_empty() {
            return None;
        }
        Some(Self {
            width: n,
            phase,
            entry,
            blocks,
            norm,
            mask,
        })
    }

    pub fn predict(&self, raw: &[f32]) -> Vec<f32> {
        assert_eq!(raw.len(), W * H);
        let n = self.width;
        let mut f = vec![0.; (H + 2) * W];
        for (i, y) in f.chunks_exact_mut(H + 2).enumerate() {
            y[..H].copy_from_slice(&raw[i * H..(i + 1) * H]);
            y[H] = self.phase[i];
            y[H + 1] = self.phase[i].abs();
        }
        let mut x = vec![0.; n * W];
        let mut u = vec![0.; n * W];
        let mut parts = vec![0.; 3 * n * W];
        let mut hidden = vec![0.; 2 * n * W];
        self.entry.apply(&f, &mut x);
        for lay in &self.blocks {
            lay.norm.apply(&x, &mut u);
            parts.fill(0.);
            let d = lay.delta;
            for (i, v) in parts.chunks_exact_mut(3 * n).enumerate() {
                if i >= d {
                    v[..n].copy_from_slice(&u[(i - d) * n..(i - d + 1) * n])
                }
                v[n..2 * n].copy_from_slice(&u[i * n..(i + 1) * n]);
                if i + d < W {
                    v[2 * n..].copy_from_slice(&u[(i + d) * n..(i + d + 1) * n])
                }
            }
            lay.first.apply(&parts, &mut hidden);
            for g in hidden.iter_mut() {
                *g /= 1. + (-*g).exp();
            }
            lay.second.apply(&hidden, &mut u);
            for (a, b) in x.iter_mut().zip(&u) {
                *a += b
            }
        }
        self.norm.apply(&x, &mut u);
        let mut logits = vec![0.; 2 * H * W];
        self.mask.apply(&u, &mut logits);
        for t in &mut logits {
            *t = 1. / (1. + (-*t).exp())
        }
        logits
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn dense() {
        let mut p = vec![0.; 16 * 5];
        p[1] = 1.;
        p[5] = -2.;
        p[4 * 16 + 1] = 2.;
        let m = Matrix::parse(&mut Buffer(&p), 4, 16).unwrap();
        let mut result = vec![0.; 64];
        m.apply(
            &[
                0., 1., 0., 0., 1., 2., 3., 4., 5., 7., 8., 1., 2., 3., 2., 7.,
            ],
            &mut result,
        );
        assert_eq!(&result[16..18], &[2., -2.]);
        assert_eq!(&result[32..34], &[7., -12.]);
        assert_eq!(&result[48..50], &[3., -4.]);
    }
}
