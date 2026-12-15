//! Portable column inferrer for the learned 64-pixel vector field.
//! This module has no filesystem, network, or dependency on a JS runtime.
//! The caller supplies row-major weights and normalized inputs. The same
//! network can be compared layer-for-layer with PyTorch, with or without
//! rounding individual weight rows to 8 bits.

use std::{cell::RefCell, collections::BTreeMap};

#[derive(Default)]
struct Weight {
    k: usize,
    n: usize,
    // n / 8 panels, k rows by 8 columns
    b: Vec<f32>,
}
impl Weight {
    fn new(rows: usize, cols: usize, src: &[f32]) -> Self {
        assert_eq!(rows % 8, 0);
        assert_eq!(rows * cols, src.len());
        let mut b = vec![0.; src.len()];
        for base in (0..rows).step_by(8) {
            for j in 0..8 {
                for k in 0..cols {
                    b[base * cols + k * 8 + j] = src[(base + j) * cols + k];
                }
            }
        }
        Self {
            k: cols,
            n: rows,
            b,
        }
    }
    fn mul(&self, x: &[f32], bias: &[f32], dest: &mut [f32]) {
        let (k, n) = (self.k, self.n);
        assert!(k > 0 && n > 0 && n % 8 == 0);
        let m = x.len() / k;
        assert_eq!(x.len(), m * k);
        assert_eq!(bias.len(), n);
        assert_eq!(dest.len(), m * n);
        assert_eq!(self.b.len(), n * k);
        assert!(m > 0);
        for block in (0..m).step_by(32) {
            let end = (block + 32).min(m);
            for col in (0..n).step_by(8) {
                let b = &self.b[col * k..(col + 8) * k];
                let base = &bias[col..col + 8];
                let mut i = block;
                #[cfg(target_arch = "wasm32")]
                while i + 4 <= end {
                    // SAFETY: complete 4 by 8 tile, all row strides and
                    // matrix lengths checked at entry, nonaliasing output.
                    unsafe {
                        simd::four(
                            x.as_ptr().add(i * k),
                            b.as_ptr(),
                            base.as_ptr(),
                            dest.as_mut_ptr().add(i * n + col),
                            k,
                            n,
                        );
                    }
                    i += 4;
                }
                while i < end {
                    let mut acc = [0.; 8];
                    acc.copy_from_slice(base);
                    for p in 0..k {
                        for s in 0..8 {
                            acc[s] += x[i * k + p] * b[p * 8 + s]
                        }
                    }
                    dest[i * n + col..i * n + col + 8].copy_from_slice(&acc);
                    i += 1;
                }
            }
        }
    }
}

#[cfg(target_arch = "wasm32")]
mod simd {
    use core::arch::wasm32::*;
    #[inline(always)]
    fn add_mul(a: v128, b: v128, c: v128) -> v128 {
        #[cfg(target_feature = "relaxed-simd")]
        {
            f32x4_relaxed_madd(a, b, c)
        }
        #[cfg(not(target_feature = "relaxed-simd"))]
        {
            f32x4_add(f32x4_mul(a, b), c)
        }
    }
    #[inline(always)]
    pub unsafe fn four(
        a: *const f32,
        b: *const f32,
        bias: *const f32,
        d: *mut f32,
        k: usize,
        n: usize,
    ) {
        unsafe {
            let mut a0 = v128_load(bias.cast());
            let mut a1 = v128_load(bias.add(4).cast());
            let (mut b0, mut b1, mut c0, mut c1, mut d0, mut d1) = (a0, a1, a0, a1, a0, a1);
            for p in 0..k {
                let l = v128_load(b.add(p * 8).cast());
                let r = v128_load(b.add(p * 8 + 4).cast());
                let x = f32x4_splat(*a.add(p));
                a0 = add_mul(x, l, a0);
                a1 = add_mul(x, r, a1);
                let x = f32x4_splat(*a.add(k + p));
                b0 = add_mul(x, l, b0);
                b1 = add_mul(x, r, b1);
                let x = f32x4_splat(*a.add(2 * k + p));
                c0 = add_mul(x, l, c0);
                c1 = add_mul(x, r, c1);
                let x = f32x4_splat(*a.add(3 * k + p));
                d0 = add_mul(x, l, d0);
                d1 = add_mul(x, r, d1);
            }
            v128_store(d.cast(), a0);
            v128_store(d.add(4).cast(), a1);
            v128_store(d.add(n).cast(), b0);
            v128_store(d.add(n + 4).cast(), b1);
            v128_store(d.add(2 * n).cast(), c0);
            v128_store(d.add(2 * n + 4).cast(), c1);
            v128_store(d.add(3 * n).cast(), d0);
            v128_store(d.add(3 * n + 4).cast(), d1);
        }
    }
}

// Pixels, attention windows and hidden channels are all channels-last.
fn rearrange(src: &[f32], w: usize, c: usize, r: usize, down: bool) -> Vec<f32> {
    assert_eq!(w % r, 0);
    assert_eq!(src.len() % (r * w * c), 0);
    let mut out = vec![0.; src.len()];
    let stride = r * w * c;
    for (s, d) in src.chunks_exact(stride).zip(out.chunks_exact_mut(stride)) {
        for j in 0..r {
            for x in 0..w / r {
                let i = (w * j + x * r) * c;
                let p = (x * r + j) * r * c;
                if down {
                    d[p..p + r * c].copy_from_slice(&s[i..i + r * c]);
                } else {
                    d[i..i + r * c].copy_from_slice(&s[p..p + r * c]);
                }
            }
        }
    }
    out
}

fn layer_norm(x: &[f32], y: &mut [f32]) {
    let avg = x.iter().sum::<f32>() / x.len() as f32;
    let s = (x.iter().map(|q| (q - avg) * (q - avg)).sum::<f32>() / x.len() as f32 + 1e-5)
        .sqrt()
        .recip();
    for (v, d) in x.iter().zip(y) {
        *d = (*v - avg) * s
    }
}

fn act(mut x: Vec<f32>) -> Vec<f32> {
    for v in &mut x {
        *v /= 1. + (-*v).exp()
    }
    x
}

fn sum(a: &mut [f32], b: &[f32]) {
    assert_eq!(a.len(), b.len());
    for (x, y) in a.iter_mut().zip(b) {
        *x += *y
    }
}

#[derive(Default)]
struct Net {
    mats: BTreeMap<String, Weight>,
    vecs: BTreeMap<String, Vec<f32>>,
}
impl Net {
    fn linear(&self, key: &str, x: &[f32]) -> Vec<f32> {
        let w = &self.mats[key];
        let mut out = vec![0.; x.len() / w.k * w.n];
        w.mul(x, &self.vecs[key], &mut out);
        out
    }
    fn local(&self, key: &str, src: &[f32], width: usize) -> Vec<f32> {
        let layer = &self.mats[key];
        let c = layer.k / 9;
        let rows = src.len() / c;
        assert_eq!(rows % width, 0);
        let mut dst = vec![0.; rows * layer.n];
        let mut tile = vec![0.; 32 * 9 * c];
        // Eight neighbours and the centre. No wrap from the right edge to
        // the left, no padding at the boundary between two letters.
        for i in (0..rows).step_by(32) {
            let count = (rows - i).min(32);
            let patch = &mut tile[..count * 9 * c];
            patch.fill(0.);
            for j in 0..count {
                let mid = i + j;
                let left = usize::from(mid % width != 0);
                let right = usize::from(mid % width != width - 1);
                for dy in 0..3 {
                    let row = mid + (dy * width);
                    if !(width..rows + width).contains(&row) {
                        continue;
                    }
                    let from = (row - width - left) * c;
                    let at = (j * 9 + dy * 3 + 1 - left) * c;
                    let len = (1 + left + right) * c;
                    patch[at..at + len].copy_from_slice(&src[from..from + len]);
                }
            }
            layer.mul(
                patch,
                &self.vecs[key],
                &mut dst[i * layer.n..(i + count) * layer.n],
            );
        }
        dst
    }
    fn residual(&self, key: &str, mut x: Vec<f32>, z: &[f32], w: usize) -> Vec<f32> {
        let style = self.linear(&format!("{key}.affine"), z);
        let c = style.len() / (z.len() / 256) / 2;
        let mut v = vec![0.; x.len()];
        for (l, (s, d)) in x
            .chunks_exact(w * w * c)
            .zip(v.chunks_exact_mut(w * w * c))
            .enumerate()
        {
            let t = &style[2 * l * c..];
            for (src, dst) in s.chunks_exact(c).zip(d.chunks_exact_mut(c)) {
                layer_norm(src, dst);
                for j in 0..c {
                    dst[j] = dst[j] * (1. + t[j + c]) + t[j]
                }
            }
        }
        let h = act(self.local(&format!("{key}.net.0"), &v, w));
        sum(&mut x, &self.linear(&format!("{key}.net.2"), &h));
        x
    }

    fn attention(&self, mut x: Vec<f32>) -> Vec<f32> {
        const D: usize = 256;
        let rows = x.len() / D;
        let scale = &self.vecs["glimpse.norm.weight"];
        let offset = &self.vecs["glimpse.norm.bias"];
        let mut y = vec![0.; x.len()];
        for (s, t) in x.chunks_exact(D).zip(y.chunks_exact_mut(D)) {
            layer_norm(s, t);
            for j in 0..D {
                t[j] = t[j] * scale[j] + offset[j]
            }
        }
        let qkv = self.linear("glimpse.qkv", &y);
        let mut p = vec![0.; rows];
        for (i, row) in y.chunks_exact_mut(D).enumerate() {
            for h in (0..D).step_by(32) {
                let q = &qkv[3 * D * i + h..][..32];
                let mut peak = f32::NEG_INFINITY;
                for (w, block) in p.iter_mut().zip(qkv.chunks_exact(3 * D)) {
                    let k = &block[D + h..][..32];
                    *w = q.iter().zip(k).map(|(a, b)| a * b).sum::<f32>() * (32f32.sqrt().recip());
                    peak = peak.max(*w);
                }
                let mut total = 0.;
                for w in &mut p {
                    *w = (*w - peak).exp();
                    total += *w;
                }
                let target = &mut row[h..h + 32];
                target.fill(0.);
                for (w, block) in p.iter().zip(qkv.chunks_exact(3 * D)) {
                    let v = &block[2 * D + h..][..32];
                    let a = w / total;
                    for j in 0..32 {
                        target[j] += a * v[j];
                    }
                }
            }
        }
        sum(&mut x, &self.linear("glimpse.out", &y));
        x
    }
    fn join(&self, src: &[f32], skip: &[f32], width: usize, c: usize, level: usize) -> Vec<f32> {
        let up = self.linear(&format!("up{level}"), src);
        let a = rearrange(&up, width, c, 2, false);
        assert_eq!(a.len(), skip.len());
        let mut cat = Vec::with_capacity(skip.len() * 2);
        for (s, t) in skip.chunks_exact(c).zip(a.chunks_exact(c)) {
            cat.extend_from_slice(s);
            cat.extend_from_slice(t);
        }
        self.linear(&format!("mix{level}"), &cat)
    }
    fn representation(&self, t: f32, cond: &[f32]) -> Vec<f32> {
        let mut angle = [0.; 256];
        for (j, f) in self.vecs["time.freq"].iter().enumerate() {
            let (s, c) = (t * f).sin_cos();
            angle[j] = c;
            angle[j + 128] = s;
        }
        let stamp = self.linear("time.net.2", &act(self.linear("time.net.0", &angle)));
        let mut z = cond.to_vec();
        for word in z.chunks_exact_mut(256) {
            sum(word, &stamp);
        }
        self.linear("cond.2", &act(self.linear("cond.0", &z)))
    }
    fn chart(&self, small: &[f32]) -> Vec<f32> {
        let x: Vec<_> = small.iter().map(|a| a * 3.).collect();
        self.local("plan.net.2", &act(self.local("plan.net.0", &x, 16)), 16)
    }
    fn eval(&self, x: &[f32], t: f32, cond: &[f32], hint: &[f32]) -> Vec<f32> {
        let z = self.representation(t, cond);
        let mut h = self.linear("from_pixels", &rearrange(x, 64, 1, 4, true));
        sum(&mut h, hint);
        let h0 = self.residual("enc0", h, &z, 16);
        let h = self.linear("down1", &rearrange(&h0, 16, 64, 2, true));
        let h1 = self.residual("enc1", h, &z, 8);
        let mut h = self.linear("down2", &rearrange(&h1, 8, 128, 2, true));
        h = self.residual("center.0", h, &z, 4);
        h = self.residual("center.1", h, &z, 4);
        h = self.attention(h);
        h = self.residual("center.2", h, &z, 4);
        h = self.join(&h, &h1, 8, 128, 1);
        h = self.residual("dec1", h, &z, 8);
        h = self.join(&h, &h0, 16, 64, 0);
        h = self.residual("dec0", h, &z, 16);
        let out = self.linear("last.2", &act(self.local("last.0", &h, 16)));
        rearrange(&out, 64, 1, 4, false)
    }
}

// Only a single exchange buffer crosses the memory boundary. JS creates
// views after calls that might cause memory growth, never across calls.
#[derive(Default)]
struct Program {
    net: Net,
    cond: [Vec<f32>; 2],
    plan: [Vec<f32>; 2],
    tmp: Vec<f32>,
}
thread_local! {static MACHINE:RefCell<Program>=RefCell::new(Program::default());}

#[unsafe(no_mangle)]
pub extern "C" fn buffer(len: usize) -> *mut f32 {
    assert!(len <= 4_194_304);
    MACHINE.with_borrow_mut(|p| {
        p.tmp.resize(len, 0.);
        p.tmp.as_mut_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn load(len: usize, n: usize, k: usize) {
    MACHINE.with_borrow_mut(|p| {
        assert!(len < 128 && len < p.tmp.len());
        let key: String = p.tmp[..len].iter().map(|x| (*x as u8) as char).collect();
        let data = &p.tmp[len..];
        if n == 0 {
            p.net.vecs.insert(key, data.to_vec());
        } else {
            p.net.mats.insert(key, Weight::new(n, k, data));
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn condition(branch: usize) {
    MACHINE.with_borrow_mut(|p| {
        let h = p.tmp.len() / 2;
        assert_eq!(h % 256, 0);
        assert!((256..=12 * 256).contains(&h));
        assert_eq!(2 * h, p.tmp.len());
        p.cond[branch] = p.tmp[..h].to_vec();
        p.plan[branch] = p.net.chart(&p.tmp[h..]);
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn velocity(branch: usize, t: f32) -> *mut f32 {
    MACHINE.with_borrow_mut(|p| {
        let z = &p.cond[branch];
        assert!(!z.is_empty() && z.len() * 16 == p.tmp.len() && t.is_finite());
        p.tmp = p.net.eval(&p.tmp, t, z, &p.plan[branch]);
        p.tmp.as_mut_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn patches() {
        let v: Vec<_> = (0..8 * 15 * 2).map(|i| i as f32).collect();
        let mut net = Net::default();
        let mut a = vec![0.; 8 * 18];
        for i in 0..8 {
            a[18 * i + 2 * (i + 1) + i % 2] = 1.;
        }
        net.mats.insert("op".to_string(), Weight::new(8, 18, &a));
        net.vecs.insert("op".to_string(), vec![0.; 8]);
        let data = net.local("op", &v, 8);
        for y in 0..15 {
            for x in 0..8 {
                for j in 0..8 {
                    let px = x as isize + ((j + 1) % 3) as isize - 1;
                    let py = y as isize + ((j + 1) / 3) as isize - 1;
                    let ok = (0..8).contains(&px) && (0..15).contains(&py);
                    let expected = if ok {
                        v[((py * 8 + px) * 2) as usize + j % 2]
                    } else {
                        0.
                    };
                    assert_eq!(data[(y * 8 + x) * 8 + j], expected);
                }
            }
        }
    }
    #[test]
    fn subpixels() {
        for r in [2, 4] {
            let a: Vec<_> = (0..16 * 32 * 64).map(|i| i as f32).collect();
            let b = rearrange(&a, 16, 64, r, true);
            assert_eq!(rearrange(&b, 16, 64, r, false), a);
            assert_eq!(b[64 * r], 16. * 64.);
        }
    }
    #[test]
    fn same_as_row_major() {
        for rows in [1, 3, 4, 8, 15, 39, 65] {
            let cols = 23;
            let a: Vec<_> = (0..rows * cols).map(|i| (i % 31) as f32).collect();
            let w: Vec<_> = (0..16 * cols).map(|i| (i % 17) as f32).collect();
            let layer = Weight::new(16, cols, &w);
            let mut y = vec![0.; 16 * rows];
            layer.mul(&a, &[1.; 16], &mut y);
            for i in 0..rows {
                for j in 0..16 {
                    let expected: f32 = (0..cols)
                        .map(|k| a[i * cols + k] * w[j * cols + k])
                        .sum::<f32>()
                        + 1.;
                    assert_eq!(y[i * 16 + j], expected);
                }
            }
        }
    }
}
