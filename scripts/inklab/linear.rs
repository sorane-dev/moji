// Shared CPU and WebAssembly matrix kernels for the column and vector models.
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
}
