use super::{Error, Point};

pub(super) const SIDE: usize = u32::BITS as usize;
const DENS_SIDE: usize = 8;
const DENSITY_SIZE: usize = DENS_SIDE * DENS_SIDE;
const DIR_SIDE: usize = 6;
const DIR_SIGNED: bool = true;
const DIRECTIONS: usize = if DIR_SIGNED { 8 } else { 4 };
pub(super) const FEATURE_SIZE: usize = DENSITY_SIZE + DIR_SIDE * DIR_SIDE * DIRECTIONS;
const W_DIR: f32 = 0.88;
const W_DENS: f32 = 0.474_973_68;
// Separable 5-tap Gaussian kernel (sigma ≈ 0.85, normalized).
const GAUSS_5: [f32; 5] = [0.06136, 0.24477, 0.38774, 0.24477, 0.06136];
const FIELD_SIDE: usize = SIDE + 2;
const MAX_DISTANCE: u8 = 15;
const MAX_STROKES: usize = 128;
const MAX_POINTS: usize = 8192;

#[derive(Clone, Copy)]
pub(super) struct Feature {
    pub data: [u8; FEATURE_SIZE],
    pub norm_inv: f32,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(super) struct Mask(pub [u32; SIDE]);

impl Mask {
    pub fn empty() -> Self {
        Self([0; SIDE])
    }

    pub fn is_empty(&self) -> bool {
        self.0.iter().all(|&row| row == 0)
    }

    pub fn from_strokes(strokes: &[impl AsRef<[Point]>]) -> Result<Self, Error> {
        let mut min = [f64::INFINITY; 2];
        let mut max = [f64::NEG_INFINITY; 2];
        let mut count = 0;
        if strokes.len() > MAX_STROKES {
            return Err(Error::TooManyPoints);
        }
        for stroke in strokes {
            let stroke = stroke.as_ref();
            if stroke.len() > MAX_POINTS - count {
                return Err(Error::TooManyPoints);
            }
            count += stroke.len();
            for &[x, y] in stroke {
                if !x.is_finite() || !y.is_finite() {
                    return Err(Error::InvalidPoint);
                }
                for (axis, value) in [f64::from(x), f64::from(y)].into_iter().enumerate() {
                    min[axis] = min[axis].min(value);
                    max[axis] = max[axis].max(value);
                }
            }
        }
        let mut mask = Self::empty();
        if count == 0 {
            return Ok(mask);
        }
        let map = fit(min, max);
        for stroke in strokes {
            if let Some((&first, rest)) = stroke.as_ref().split_first() {
                let mut from = map(first.map(f64::from));
                if rest.is_empty() {
                    mask.segment(from, from);
                }
                for &point in rest {
                    let to = map(point.map(f64::from));
                    mask.segment(from, to);
                    from = to;
                }
            }
        }
        Ok(mask)
    }

    fn segment(&mut self, mut a: [f64; 2], mut b: [f64; 2]) {
        // Evaluate both pen directions with identical floating-point operations.
        if b < a {
            std::mem::swap(&mut a, &mut b);
        }
        const RADIUS: f64 = 0.8;
        let [dx, dy] = [b[0] - a[0], b[1] - a[1]];
        let length_sq = dx * dx + dy * dy;
        let inverse = if length_sq == 0.0 {
            0.0
        } else {
            length_sq.recip()
        };
        let bounds = |axis: usize| {
            ((a[axis].min(b[axis]) - RADIUS).ceil() as usize)
                ..=((a[axis].max(b[axis]) + RADIUS).floor() as usize).min(SIDE - 1)
        };
        for y in bounds(1) {
            for x in bounds(0) {
                let [px, py] = [x as f64 - a[0], y as f64 - a[1]];
                let t = ((px * dx + py * dy) * inverse).clamp(0.0, 1.0);
                if (px - t * dx).powi(2) + (py - t * dy).powi(2) <= RADIUS * RADIUS {
                    self.0[y] |= 1 << x;
                }
            }
        }
    }

    fn occupied(&self) -> impl Iterator<Item = (usize, usize)> + '_ {
        self.0.iter().enumerate().flat_map(|(y, &row)| {
            let mut remaining = row;
            std::iter::from_fn(move || {
                if remaining == 0 {
                    return None;
                }
                let x = remaining.trailing_zeros() as usize;
                remaining &= remaining - 1;
                Some((x, y))
            })
        })
    }

    /// Separable 5-tap Gaussian blur of the mask, zero-padded with a 2-pixel border (`(SIDE + 4)²`).
    /// Pixel `(x, y)` for `x, y in 0..SIDE` sits at `(y + 2) * BLUR_STRIDE + (x + 2)`.
    fn blurred_padded(&self) -> [f32; (SIDE + 4) * (SIDE + 4)] {
        const PAD: usize = 2;
        const STRIDE: usize = SIDE + 2 * PAD;
        let mut tmp = [0.0f32; STRIDE * STRIDE];
        for (y, &row) in self.0.iter().enumerate() {
            if row == 0 {
                continue;
            }
            let base = (y + PAD) * STRIDE;
            let mut rem = row;
            while rem != 0 {
                let x = rem.trailing_zeros() as usize;
                rem &= rem - 1;
                let dst = base + x;
                tmp[dst] += GAUSS_5[0];
                tmp[dst + 1] += GAUSS_5[1];
                tmp[dst + 2] += GAUSS_5[2];
                tmp[dst + 3] += GAUSS_5[3];
                tmp[dst + 4] += GAUSS_5[4];
            }
        }
        let mut blur = [0.0f32; STRIDE * STRIDE];
        for y in 0..SIDE {
            let out = (y + PAD) * STRIDE;
            let r0 = y * STRIDE;
            let r1 = (y + 1) * STRIDE;
            let r2 = (y + 2) * STRIDE;
            let r3 = (y + 3) * STRIDE;
            let r4 = (y + 4) * STRIDE;
            for x in PAD..(PAD + SIDE) {
                blur[out + x] = GAUSS_5[0] * tmp[r0 + x]
                    + GAUSS_5[1] * tmp[r1 + x]
                    + GAUSS_5[2] * tmp[r2 + x]
                    + GAUSS_5[3] * tmp[r3 + x]
                    + GAUSS_5[4] * tmp[r4 + x];
            }
        }
        blur
    }

    pub fn feature(&self) -> Feature {
        const PAD: usize = 2;
        const STRIDE: usize = SIDE + 2 * PAD;
        const DENS_BINS: [[(usize, f32); 2]; SIDE] = const_bins::<DENS_SIDE>();
        const DIR_BINS: [[(usize, f32); 2]; SIDE] = const_bins::<DIR_SIDE>();
        const DIR_CELLS: usize = DIR_SIDE * DIR_SIDE;

        let blur = self.blurred_padded();
        let mut vals = [0.0f32; FEATURE_SIZE];

        for y in 0..SIDE {
            let py = y + PAD;
            let rm1 = (py - 1) * STRIDE;
            let r0 = py * STRIDE;
            let rp1 = (py + 1) * STRIDE;
            let [(dy0, dwy0), (dy1, dwy1)] = DENS_BINS[y];
            let [(oy0, owy0), (oy1, owy1)] = DIR_BINS[y];
            let dens_r0 = dy0 * DENS_SIDE;
            let dens_r1 = dy1 * DENS_SIDE;
            let dir_r0 = oy0 * DIR_SIDE;
            let dir_r1 = oy1 * DIR_SIDE;

            for x in 0..SIDE {
                let px = x + PAD;
                let d = blur[r0 + px];
                if d > 0.0 {
                    let [(dx0, dwx0), (dx1, dwx1)] = DENS_BINS[x];
                    let t0 = d * dwy0;
                    vals[dens_r0 + dx0] += t0 * dwx0;
                    vals[dens_r0 + dx1] += t0 * dwx1;
                    if dwy1 != 0.0 {
                        let t1 = d * dwy1;
                        vals[dens_r1 + dx0] += t1 * dwx0;
                        vals[dens_r1 + dx1] += t1 * dwx1;
                    }
                }

                // Sobel 3x3 gradient on zero-padded blurred image (zero bounds checks).
                let tl = blur[rm1 + px - 1];
                let tc = blur[rm1 + px];
                let tr = blur[rm1 + px + 1];
                let ml = blur[r0 + px - 1];
                let mr = blur[r0 + px + 1];
                let bl = blur[rp1 + px - 1];
                let bc = blur[rp1 + px];
                let br = blur[rp1 + px + 1];
                let dx = (tr - tl) + 2.0 * (mr - ml) + (br - bl);
                let dy = (bl - tl) + 2.0 * (bc - tc) + (br - tr);
                let ax = dx.abs();
                let ay = dy.abs();
                if ax + ay <= 1e-6 {
                    continue;
                }

                // Exact trig-free decomposition onto the two bracketing orientation basis vectors.
                // Zero leakage into orthogonal orientations.
                let b_diag = match (dx >= 0.0, dy >= 0.0) {
                    (true, true) => 1,
                    (false, true) => 3,
                    (false, false) => {
                        if DIR_SIGNED {
                            5
                        } else {
                            1
                        }
                    }
                    (true, false) => {
                        if DIR_SIGNED {
                            7
                        } else {
                            3
                        }
                    }
                };
                let (axis_bin, axis_mag, diag_mag) = if ax >= ay {
                    let b_axis = if !DIR_SIGNED || dx >= 0.0 { 0 } else { 4 };
                    (b_axis, ax - ay, ay * std::f32::consts::SQRT_2)
                } else {
                    let b_axis = if !DIR_SIGNED || dy >= 0.0 { 2 } else { 6 };
                    (b_axis, ay - ax, ax * std::f32::consts::SQRT_2)
                };

                let [(ox0, owx0), (ox1, owx1)] = DIR_BINS[x];
                let axis_off = DENSITY_SIZE + axis_bin * DIR_CELLS;
                let diag_off = DENSITY_SIZE + b_diag * DIR_CELLS;
                let w00 = owy0 * owx0;
                let w01 = owy0 * owx1;
                vals[axis_off + dir_r0 + ox0] += axis_mag * w00;
                vals[diag_off + dir_r0 + ox0] += diag_mag * w00;
                if owx1 != 0.0 {
                    vals[axis_off + dir_r0 + ox1] += axis_mag * w01;
                    vals[diag_off + dir_r0 + ox1] += diag_mag * w01;
                }
                if owy1 != 0.0 {
                    let w10 = owy1 * owx0;
                    let w11 = owy1 * owx1;
                    vals[axis_off + dir_r1 + ox0] += axis_mag * w10;
                    vals[diag_off + dir_r1 + ox0] += diag_mag * w10;
                    if owx1 != 0.0 {
                        vals[axis_off + dir_r1 + ox1] += axis_mag * w11;
                        vals[diag_off + dir_r1 + ox1] += diag_mag * w11;
                    }
                }
            }
        }

        // Hellinger (sqrt) compression on directional bins, then L2-normalize each block.
        let (dens, dir) = vals.split_at_mut(DENSITY_SIZE);
        for v in dir.iter_mut() {
            *v = v.sqrt();
        }
        let dens_norm = l2_norm(dens);
        if dens_norm > 0.0 {
            let s = W_DENS / dens_norm;
            for v in dens.iter_mut() {
                *v *= s;
            }
        }
        let dir_norm = l2_norm(dir);
        if dir_norm > 0.0 {
            let s = W_DIR / dir_norm;
            for v in dir.iter_mut() {
                *v *= s;
            }
        }

        // Quantize to u8 preserving full per-template dynamic range.
        let max_val = vals.iter().copied().fold(0.0f32, f32::max);
        let scale = if max_val > 0.0 { 255.0 / max_val } else { 0.0 };
        let mut data = [0u8; FEATURE_SIZE];
        let mut sq = 0u32;
        for (dst, &v) in data.iter_mut().zip(vals.iter()) {
            let q = (v * scale).round().clamp(0.0, 255.0) as u8;
            *dst = q;
            let qi = u32::from(q);
            sq += qi * qi;
        }
        let norm_inv = if sq > 0 {
            (sq as f32).sqrt().recip()
        } else {
            0.0
        };
        Feature { data, norm_inv }
    }

    pub fn distance_field(&self) -> DistanceField {
        let mut values = [MAX_DISTANCE; FIELD_SIDE * FIELD_SIDE];
        for (x, y) in self.occupied() {
            values[(y + 1) * FIELD_SIDE + x + 1] = 0;
        }
        // The padding removes boundary checks from the two chamfer passes.
        for y in 1..=SIDE {
            for x in 1..=SIDE {
                let i = y * FIELD_SIDE + x;
                values[i] = values[i]
                    .min(values[i - 1] + 3)
                    .min(values[i - FIELD_SIDE] + 3)
                    .min(values[i - FIELD_SIDE - 1] + 4)
                    .min(values[i - FIELD_SIDE + 1] + 4);
            }
        }
        for y in (1..=SIDE).rev() {
            for x in (1..=SIDE).rev() {
                let i = y * FIELD_SIDE + x;
                values[i] = values[i]
                    .min(values[i + 1] + 3)
                    .min(values[i + FIELD_SIDE] + 3)
                    .min(values[i + FIELD_SIDE + 1] + 4)
                    .min(values[i + FIELD_SIDE - 1] + 4);
            }
        }
        DistanceField(values)
    }

    /// Split ink pixels into 4 unsigned dominant-orientation planes:
    /// `[vertical_edge (|dx| dominant = vertical stroke), horizontal_stroke (|dy| dominant), diag_/, diag_\]`.
    /// Note: gradient `(dx, dy)` is perpendicular to the stroke tangent, so `|dy|` dominant = horizontal stroke.
    pub fn orientation_masks(&self) -> [Mask; 4] {
        const PAD: usize = 2;
        const STRIDE: usize = SIDE + 2 * PAD;
        let blur = self.blurred_padded();

        // Precompute gradient energy along the 4 axes for every coordinate in -1..=SIDE
        // so each occupied pixel's 3×3 window is a bounds-check-free sum.
        let mut energy = [[0.0f32; 4]; FIELD_SIDE * FIELD_SIDE];
        for cy in 0..FIELD_SIDE {
            let py = cy + 1;
            let rm1 = (py - 1) * STRIDE;
            let r0 = py * STRIDE;
            let rp1 = (py + 1) * STRIDE;
            let erow = cy * FIELD_SIDE;
            for cx in 0..FIELD_SIDE {
                let px = cx + 1;
                let tl = blur[rm1 + px - 1];
                let tc = blur[rm1 + px];
                let tr = blur[rm1 + px + 1];
                let ml = blur[r0 + px - 1];
                let mr = blur[r0 + px + 1];
                let bl = blur[rp1 + px - 1];
                let bc = blur[rp1 + px];
                let br = blur[rp1 + px + 1];
                let dx = (tr - tl) + 2.0 * (mr - ml) + (br - bl);
                let dy = (bl - tl) + 2.0 * (bc - tc) + (br - tr);
                energy[erow + cx] = [
                    dx.abs(),
                    dy.abs(),
                    (dx + dy).abs() * std::f32::consts::FRAC_1_SQRT_2,
                    (dx - dy).abs() * std::f32::consts::FRAC_1_SQRT_2,
                ];
            }
        }

        let mut planes = [Mask::empty(); 4];
        for (x, y) in self.occupied() {
            let mut e = [0.0f32; 4];
            for row in y..=y + 2 {
                let base = row * FIELD_SIDE + x;
                for col in 0..3 {
                    let v = energy[base + col];
                    e[0] += v[0];
                    e[1] += v[1];
                    e[2] += v[2];
                    e[3] += v[3];
                }
            }
            let best = (0..4).max_by(|&a, &b| e[a].total_cmp(&e[b])).unwrap_or(0);
            planes[best].0[y] |= 1 << x;
        }
        planes
    }

    /// Weighted squared chamfer distance across 4 orientation planes (normalized to [0, 1]).
    pub fn oriented_chamfer(
        query_planes: &[Mask; 4],
        query_fields: &[DistanceField; 4],
        tpl_planes: &[Mask; 4],
    ) -> f32 {
        let tpl_fields: [DistanceField; 4] =
            std::array::from_fn(|p| tpl_planes[p].distance_field());
        let max_sq = u32::from(MAX_DISTANCE).pow(2) as f32;
        let mut fwd_sum = 0.0f32;
        let mut fwd_cnt = 0u32;
        let mut rev_sum = 0.0f32;
        let mut rev_cnt = 0u32;
        for p in 0..4 {
            for (x, y) in tpl_planes[p].occupied() {
                let d = u32::from(query_fields[p].0[(y + 1) * FIELD_SIDE + x + 1]);
                fwd_sum += (d * d) as f32;
                fwd_cnt += 1;
            }
            for (x, y) in query_planes[p].occupied() {
                let d = u32::from(tpl_fields[p].0[(y + 1) * FIELD_SIDE + x + 1]);
                rev_sum += (d * d) as f32;
                rev_cnt += 1;
            }
        }
        let fwd = if fwd_cnt > 0 {
            fwd_sum / (fwd_cnt as f32 * max_sq)
        } else {
            1.0
        };
        let rev = if rev_cnt > 0 {
            rev_sum / (rev_cnt as f32 * max_sq)
        } else {
            1.0
        };
        0.5 * (fwd + rev)
    }
}

pub(super) struct DistanceField([u8; FIELD_SIDE * FIELD_SIDE]);

// Bilinear soft pooling weights mapping pixel centers in 0..SIDE onto a grid of `G` cells.
const fn const_bins<const G: usize>() -> [[(usize, f32); 2]; SIDE] {
    let mut table = [[(0, 0.0); 2]; SIDE];
    let mut p = 0;
    while p < SIDE {
        let u = (p as f32 + 0.5) * (G as f32 / SIDE as f32) - 0.5;
        let c0 = if u <= 0.0 {
            0
        } else {
            let ci = u as usize;
            if ci >= G - 1 { G - 1 } else { ci }
        };
        let c1 = if c0 + 1 < G { c0 + 1 } else { c0 };
        let frac = if u <= 0.0 || u >= (G - 1) as f32 {
            0.0
        } else {
            u - c0 as f32
        };
        table[p] = [(c0, 1.0 - frac), (c1, frac)];
        p += 1;
    }
    table
}

fn l2_norm(slice: &[f32]) -> f32 {
    slice.iter().map(|&v| v * v).sum::<f32>().sqrt()
}

// Allow moderate aspect-ratio variation while keeping narrow strokes narrow.
pub(super) fn fit(min: [f64; 2], max: [f64; 2]) -> impl Fn([f64; 2]) -> [f64; 2] {
    let width = max[0] - min[0];
    let height = max[1] - min[1];
    let longest = width.max(height);
    let scale = [width, height].map(|extent| {
        let denominator = extent.max(0.65 * longest);
        if denominator == 0.0 {
            0.0
        } else {
            (SIDE as f64 - 5.0) / denominator
        }
    });
    let center = [min[0] + width / 2.0, min[1] + height / 2.0];
    move |point| {
        std::array::from_fn(|axis| {
            (point[axis] - center[axis]) * scale[axis] + (SIDE as f64 - 1.0) / 2.0
        })
    }
}

/// Symmetric 352×352 ridge whitening matrix `A = ((1/N) X^T X + λI)^{-1}` (λ = 0.001).
///
/// Generated deterministically from a 100% synthetic parametric CJK-like stroke corpus
/// (zero third-party data; purely `MIT OR Apache-2.0`), quantized to little-endian
/// `scale: f32` + upper-triangular `i16` (124,260 bytes).
/// Reproduce with:
/// `handwriting train-whitening crates/moji-handwriting/src/ridge_matrix.bin 0.001 40000`
const RIDGE_MATRIX_BYTES: &[u8] = include_bytes!("ridge_matrix.bin");
const RIDGE_EXPECTED_BYTES: usize = 4 + FEATURE_SIZE * (FEATURE_SIZE + 1);

fn ridge_matrix() -> &'static [f32] {
    static MATRIX: std::sync::OnceLock<Box<[f32]>> = std::sync::OnceLock::new();
    MATRIX.get_or_init(|| {
        assert_eq!(
            RIDGE_MATRIX_BYTES.len(),
            RIDGE_EXPECTED_BYTES,
            "invalid embedded ridge_matrix.bin size"
        );
        let scale = f32::from_le_bytes(RIDGE_MATRIX_BYTES[..4].try_into().unwrap());
        let mut mat = vec![0.0f32; FEATURE_SIZE * FEATURE_SIZE];
        let mut pos = 4;
        for i in 0..FEATURE_SIZE {
            for j in i..FEATURE_SIZE {
                let q = i16::from_le_bytes([RIDGE_MATRIX_BYTES[pos], RIDGE_MATRIX_BYTES[pos + 1]]);
                pos += 2;
                let v = f32::from(q) * scale;
                mat[i * FEATURE_SIZE + j] = v;
                mat[j * FEATURE_SIZE + i] = v;
            }
        }
        mat.into_boxed_slice()
    })
}

/// Precomputed query projection `q = A * f` for fast Stage-1 scanning and exact Stage-2
/// Mahalanobis cosine scoring.
pub(super) struct WhitenedQuery {
    q_i16: [i16; FEATURE_SIZE],
    q_scale: f32,
    q_mahal_inv: f32,
}

impl WhitenedQuery {
    pub fn from_feature(feat: &Feature) -> Self {
        let a = ridge_matrix();
        let mut f = [0.0f32; FEATURE_SIZE];
        let s = feat.norm_inv;
        for (dst, &v) in f.iter_mut().zip(feat.data.iter()) {
            *dst = f32::from(v) * s;
        }
        let mut q = [0.0f32; FEATURE_SIZE];
        let mut q_max = 0.0f32;
        let mut q_norm_sq = 0.0f32;
        for i in 0..FEATURE_SIZE {
            let row = &a[i * FEATURE_SIZE..(i + 1) * FEATURE_SIZE];
            let mut sum = 0.0f32;
            for j in 0..FEATURE_SIZE {
                sum += row[j] * f[j];
            }
            q[i] = sum;
            q_max = q_max.max(sum.abs());
            q_norm_sq += f[i] * sum;
        }
        // Safe i16 range: 352 * 16383 * 255 = 1.47e9 < i32::MAX (2.14e9).
        let q_scale = if q_max > 0.0 { q_max / 16_383.0 } else { 1.0 };
        let q_inv = q_scale.recip();
        let mut q_i16 = [0i16; FEATURE_SIZE];
        for (dst, &qv) in q_i16.iter_mut().zip(q.iter()) {
            *dst = (qv * q_inv).round().clamp(-16_383.0, 16_383.0) as i16;
        }
        let q_mahal_inv = if q_norm_sq > 1e-12 {
            q_norm_sq.sqrt().recip()
        } else {
            0.0
        };
        Self {
            q_i16,
            q_scale,
            q_mahal_inv,
        }
    }

    /// Fast unnormalized ridge score `f^T A x` via integer `i16 * u8 -> i32` dot product.
    pub fn ridge_score(&self, template: &Feature) -> f32 {
        const { assert!(FEATURE_SIZE.is_multiple_of(8)) };
        let mut acc = [0i32; 8];
        for (q_chunk, t_chunk) in self
            .q_i16
            .as_chunks::<8>()
            .0
            .iter()
            .zip(template.data.as_chunks::<8>().0.iter())
        {
            for k in 0..8 {
                acc[k] += i32::from(q_chunk[k]) * i32::from(t_chunk[k]);
            }
        }
        let dot: i32 = acc.iter().sum();
        dot as f32 * (self.q_scale * template.norm_inv)
    }

    /// Convert a precomputed unnormalized `ridge_score` to exact Mahalanobis cosine
    /// `(f^T A x) / sqrt((f^T A f) * (x^T A x))` using contiguous upper-triangular slices.
    pub fn to_mahalanobis_cosine(&self, raw_score: f32, template: &Feature) -> f32 {
        if self.q_mahal_inv == 0.0 {
            return 0.0;
        }
        let a = ridge_matrix();
        let s = template.norm_inv;
        let mut x = [0.0f32; FEATURE_SIZE];
        for (dst, &tv) in x.iter_mut().zip(template.data.iter()) {
            *dst = f32::from(tv) * s;
        }
        let mut diag = 0.0f32;
        let mut off = 0.0f32;
        for i in 0..FEATURE_SIZE {
            let vi = x[i];
            if vi == 0.0 {
                continue;
            }
            let row = &a[i * FEATURE_SIZE..(i + 1) * FEATURE_SIZE];
            diag += vi * vi * row[i];
            let mut sum = 0.0f32;
            for (&av, &vj) in row[i + 1..].iter().zip(x[i + 1..].iter()) {
                sum += av * vj;
            }
            off += vi * sum;
        }
        let quad = diag + 2.0 * off;
        if quad > 1e-12 {
            (raw_score * self.q_mahal_inv * quad.sqrt().recip()).clamp(-1.0, 1.0)
        } else {
            0.0
        }
    }

    /// Batch-convert precomputed `ridge_score` values `(score, glyph_idx, tpl_idx)` to exact
    /// Mahalanobis cosine, tiling 16 templates at a time so each row of the 352×352 ridge matrix
    /// is read 16× fewer times with contiguous SSE/NEON/WASM-SIMD friendly inner loops.
    pub fn to_mahalanobis_cosine_batch(
        &self,
        items: &mut [(f32, usize, usize)],
        features: &[Feature],
    ) {
        if self.q_mahal_inv == 0.0 {
            for item in items {
                item.0 = 0.0;
            }
            return;
        }
        const BATCH: usize = 16;
        let a = ridge_matrix();
        for chunk in items.chunks_mut(BATCH) {
            let mut xt = [[0.0f32; BATCH]; FEATURE_SIZE];
            for (b, item) in chunk.iter().enumerate() {
                let feat = &features[item.2];
                let s = feat.norm_inv;
                for (j, &tv) in feat.data.iter().enumerate() {
                    xt[j][b] = f32::from(tv) * s;
                }
            }
            let mut diag = [0.0f32; BATCH];
            let mut off = [0.0f32; BATCH];
            for i in 0..FEATURE_SIZE {
                let xi = xt[i];
                if xi.iter().all(|&v| v == 0.0) {
                    continue;
                }
                let row = &a[i * FEATURE_SIZE..(i + 1) * FEATURE_SIZE];
                let d = row[i];
                for b in 0..BATCH {
                    diag[b] += xi[b] * xi[b] * d;
                }
                let mut sum = [0.0f32; BATCH];
                for (&av, xj) in row[i + 1..].iter().zip(&xt[i + 1..]) {
                    for b in 0..BATCH {
                        sum[b] += av * xj[b];
                    }
                }
                for b in 0..BATCH {
                    off[b] += xi[b] * sum[b];
                }
            }
            for (b, item) in chunk.iter_mut().enumerate() {
                let quad = diag[b] + 2.0 * off[b];
                item.0 = if quad > 1e-12 {
                    (item.0 * self.q_mahal_inv * quad.sqrt().recip()).clamp(-1.0, 1.0)
                } else {
                    0.0
                };
            }
        }
    }
}
