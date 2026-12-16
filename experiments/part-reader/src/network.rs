//! Inference for two fixed architectures. NHWC, PyTorch pixel packing,
//! 3x3 padded cross-correlation and layer norm over the last dimension.
//! Each tensor has its own 16-bit quantization scale.
use crate::{Bytes, Check};

fn dot(a: &[f32], b: &[f32]) -> f32 {
    debug_assert_eq!(a.len(), b.len());
    debug_assert_eq!(a.len() % 8, 0);
    let mut cells = [0.0; 8];
    for (x, y) in a.as_chunks::<8>().0.iter().zip(b.as_chunks::<8>().0) {
        for i in 0..8 {
            cells[i] += x[i] * y[i]
        }
    }
    cells.into_iter().sum()
}

fn logistic(v: f32) -> f32 {
    // Round after exponentiation. expf differs at the last bit between
    // native and WebAssembly libm. The mismatch otherwise compounds over
    // several SiLU layers and can change the ordering of two hits.
    1. / (1. + f64::from(-v).exp() as f32)
}

#[derive(Debug)]
struct Affine {
    weight: Vec<f32>,
    bias: Vec<f32>,
}
impl Affine {
    fn read(f: &mut Bytes, cin: usize, cout: usize) -> Check<Self> {
        Ok(Self {
            weight: f.tensor(cin * cout)?,
            bias: f.tensor(cout)?,
        })
    }
    fn dense(&self, x: &[f32]) -> Vec<f32> {
        let cout = self.bias.len();
        let cin = self.weight.len() / cout;
        debug_assert_eq!(x.len() % cin, 0);
        let mut result = Vec::with_capacity(x.len() / cin * cout);
        for src in x.chunks_exact(cin) {
            for (weights, bias) in self.weight.chunks_exact(cin).zip(&self.bias) {
                result.push(dot(src, weights) + bias);
            }
        }
        result
    }
    fn norm(&self, x: &mut [f32], activation: bool) {
        let n = self.bias.len() as f32;
        for chunk in x.chunks_exact_mut(self.bias.len()) {
            let mean = chunk.iter().sum::<f32>() / n;
            let variance = chunk.iter().map(|v| (v - mean) * (v - mean)).sum::<f32>() / n;
            let scale = (variance + 1e-5).sqrt().recip();
            for ((v, g), b) in chunk.iter_mut().zip(&self.weight).zip(&self.bias) {
                let u = (*v - mean) * scale * g + b;
                *v = if activation { u * logistic(u) } else { u };
            }
        }
    }
}

/// Space-to-depth and its exact inverse. Zero padding is used only by Local.
fn pack(x: &[f32], side: usize, factor: usize) -> Vec<f32> {
    let channels = x.len() / (side * side);
    let span = channels * factor;
    let mut y = Vec::with_capacity(x.len());
    for j in (0..side).step_by(factor) {
        for i in (0..side).step_by(factor) {
            for dy in 0..factor {
                let start = ((j + dy) * side + i) * channels;
                y.extend_from_slice(&x[start..start + span]);
            }
        }
    }
    y
}
fn unpack(x: &[f32], side: usize, factor: usize) -> Vec<f32> {
    let span = x.len() / (side * side * factor);
    let mut y = Vec::with_capacity(x.len());
    for j in 0..side {
        for dy in 0..factor {
            for i in 0..side {
                let start = ((j * side + i) * factor + dy) * span;
                y.extend_from_slice(&x[start..start + span]);
            }
        }
    }
    y
}
fn cat(a: &[f32], b: &[f32], side: usize) -> Vec<f32> {
    let mut out = Vec::with_capacity(a.len() + b.len());
    let f = side * side;
    for (x, y) in a.chunks_exact(a.len() / f).zip(b.chunks_exact(b.len() / f)) {
        out.extend_from_slice(x);
        out.extend_from_slice(y);
    }
    out
}
fn local(x: &[f32], n: usize) -> Vec<f32> {
    let width = x.len() / (n * n);
    let mut y = vec![0.; x.len() * 9];
    for j in 0..n {
        for i in 0..n {
            let mut at = (j * n + i) * 9 * width;
            for dy in 0..3 {
                for dx in 0..3 {
                    if (1..=n).contains(&(i + dx)) && (1..=n).contains(&(j + dy)) {
                        let origin = ((j + dy - 1) * n + i + dx - 1) * width;
                        y[at..at + width].copy_from_slice(&x[origin..origin + width]);
                    }
                    at += width;
                }
            }
        }
    }
    y
}

struct Block {
    base: Affine,
    ln: Affine,
    conv: Affine,
    norm: Affine,
    end: Affine,
}
impl Block {
    fn read(f: &mut Bytes, cin: usize, w: usize) -> Check<Self> {
        Ok(Self {
            base: Affine::read(f, cin, w)?,
            ln: Affine::read(f, 1, w)?,
            conv: Affine::read(f, w * 9, w)?,
            norm: Affine::read(f, 1, w)?,
            end: Affine::read(f, w, w)?,
        })
    }
    fn predict(&self, x: &[f32], side: usize) -> Vec<f32> {
        let mut a = self.base.dense(x);
        self.ln.norm(&mut a, true);
        let mut b = self.conv.dense(&local(&a, side));
        self.norm.norm(&mut b, true);
        for (y, v) in a.iter_mut().zip(self.end.dense(&b)) {
            *y += v
        }
        a
    }
}
struct Encoder {
    a: Block,
    b: Block,
    c: Block,
    norm: Affine,
    mix: Affine,
}
impl Encoder {
    fn read(f: &mut Bytes, w: usize, d: usize, flat: usize) -> Check<Self> {
        Ok(Self {
            a: Block::read(f, 16, w)?,
            b: Block::read(f, w * 4, w * 2)?,
            c: Block::read(f, w * 8, w * 4)?,
            norm: Affine::read(f, 1, flat)?,
            mix: Affine::read(f, flat, d)?,
        })
    }
    fn predict(&self, ink: &[u8], side: usize, center: f32) -> [Vec<f32>; 4] {
        let px = ink
            .iter()
            .map(|q| (*q as f32 / 255. - center) * 3.)
            .collect::<Vec<_>>();
        let a = self.a.predict(&pack(&px, side, 4), side / 4);
        let b = self.b.predict(&pack(&a, side / 4, 2), side / 8);
        let c = self.c.predict(&pack(&b, side / 8, 2), side / 16);
        let mut d = c.clone();
        self.norm.norm(&mut d, false);
        let z = self.mix.dense(&d);
        [a, b, c, z]
    }
}

pub struct Model {
    split: Encoder,
    decision: Affine,
    context: Affine,
    merge: Block,
    fine: Block,
    tip: Block,
    output: Affine,
    reader: Encoder,
}
impl Model {
    pub fn load(f: &mut Bytes) -> Check<Self> {
        Ok(Self {
            split: Encoder::read(f, 24, 192, 1536)?,
            decision: Affine::read(f, 192, 2)?,
            context: Affine::read(f, 192, 768)?,
            merge: Block::read(f, 144, 96)?,
            fine: Block::read(f, 72, 96)?,
            tip: Block::read(f, 48, 24)?,
            output: Affine::read(f, 24, 32)?,
            reader: Encoder::read(f, 32, 192, 1152)?,
        })
    }
    /// Return the probability assigned to horizontal layout and a per-pixel
    /// allocation for each direction. Values interleave left then top.
    pub fn divide(&self, x: &[u8]) -> (f32, Vec<f32>) {
        debug_assert_eq!(x.len(), 4096);
        let [a, b, c, mut z] = self.split.predict(x, 64, 0.2);
        for v in &mut z {
            *v *= logistic(*v)
        }
        let decision = self.decision.dense(&z);
        let ctx = self.context.dense(&z);
        let top = self.merge.predict(&cat(&ctx, &c, 4), 4);
        let mid = self.fine.predict(&cat(&unpack(&top, 4, 2), &b, 8), 8);
        let fine = self.tip.predict(&cat(&unpack(&mid, 8, 2), &a, 16), 16);
        let mut pixels = unpack(&self.output.dense(&fine), 16, 4);
        for v in &mut pixels {
            *v = logistic(*v);
        }
        (logistic(decision[0] - decision[1]), pixels)
    }
    pub fn embed(&self, x: &[u8]) -> Vec<f32> {
        debug_assert_eq!(x.len(), 48 * 48);
        let [_, _, _, mut z] = self.reader.predict(x, 48, 0.18);
        let inv = dot(&z, &z).sqrt().max(1e-10).recip();
        for v in &mut z {
            *v *= inv
        }
        z
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn packing_order_and_padding() {
        let x: Vec<f32> = (0..256).map(|v| v as f32).collect();
        let p = pack(&x, 8, 4);
        assert_eq!(&p[12..20], &[12., 13., 14., 15., 32., 33., 34., 35.]);
        assert_eq!(unpack(&p, 2, 4), x);
        let patch = local(&[1., 2., 3., 4.], 2);
        assert_eq!(&patch[..9], &[0., 0., 0., 0., 1., 2., 0., 3., 4.]);
        assert_eq!(&patch[27..], &[1., 2., 0., 3., 4., 0., 0., 0., 0.]);
    }
}
