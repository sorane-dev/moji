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

    pub fn feature(&self) -> Feature {
        let mut tmp = [0.0f32; SIDE * SIDE];
        // Horizontal Gaussian pass directly from bitmask rows.
        for (y, &row) in self.0.iter().enumerate() {
            if row == 0 {
                continue;
            }
            let base = y * SIDE;
            let mut remaining = row;
            while remaining != 0 {
                let x = remaining.trailing_zeros() as usize;
                remaining &= remaining - 1;
                let x0 = x.saturating_sub(2);
                let x1 = (x + 2).min(SIDE - 1);
                for xx in x0..=x1 {
                    let k = (xx as isize - x as isize + 2) as usize;
                    tmp[base + xx] += GAUSS_5[k];
                }
            }
        }

        // Vertical Gaussian pass (zero-padded).
        let mut blur = [0.0f32; SIDE * SIDE];
        for y in 0..SIDE {
            let y0 = y.saturating_sub(2);
            let y1 = (y + 2).min(SIDE - 1);
            let out_base = y * SIDE;
            for yy in y0..=y1 {
                let w = GAUSS_5[(y as isize - yy as isize + 2) as usize];
                let in_base = yy * SIDE;
                for x in 0..SIDE {
                    blur[out_base + x] += w * tmp[in_base + x];
                }
            }
        }

        const DENS_BINS: [[(usize, f32); 2]; SIDE] = const_bins::<DENS_SIDE>();
        const DIR_BINS: [[(usize, f32); 2]; SIDE] = const_bins::<DIR_SIDE>();
        let mut vals = [0.0f32; FEATURE_SIZE];
        let dir_cells = DIR_SIDE * DIR_SIDE;

        let sample = |buf: &[f32; SIDE * SIDE], x: isize, y: isize| -> f32 {
            if (0..SIDE as isize).contains(&x) && (0..SIDE as isize).contains(&y) {
                buf[y as usize * SIDE + x as usize]
            } else {
                0.0
            }
        };

        for y in 0..SIDE {
            let yi = y as isize;
            let dens_y = DENS_BINS[y];
            let dir_y = DIR_BINS[y];
            let row_base = y * SIDE;
            for x in 0..SIDE {
                let xi = x as isize;
                // Pool blurred ink density.
                let d = blur[row_base + x];
                if d > 0.0 {
                    let dens_x = DENS_BINS[x];
                    for &(cy, wy) in &dens_y {
                        if wy == 0.0 {
                            continue;
                        }
                        for &(cx, wx) in &dens_x {
                            vals[cy * DENS_SIDE + cx] += d * wy * wx;
                        }
                    }
                }

                // Sobel 3x3 gradient on blurred ink image.
                let tl = sample(&blur, xi - 1, yi - 1);
                let tc = sample(&blur, xi, yi - 1);
                let tr = sample(&blur, xi + 1, yi - 1);
                let ml = sample(&blur, xi - 1, yi);
                let mr = sample(&blur, xi + 1, yi);
                let bl = sample(&blur, xi - 1, yi + 1);
                let bc = sample(&blur, xi, yi + 1);
                let br = sample(&blur, xi + 1, yi + 1);
                let dx = (tr - tl) + 2.0 * (mr - ml) + (br - bl);
                let dy = (bl - tl) + 2.0 * (bc - tc) + (br - tr);
                let ax = dx.abs();
                let ay = dy.abs();
                if ax + ay <= 1e-6 {
                    continue;
                }

                // Exact trig-free decomposition onto the two bracketing orientation basis vectors.
                // Zero leakage into orthogonal orientations.
                let (axis_bin, axis_mag, diag_bin, diag_mag) = if ax >= ay {
                    let b_axis = if !DIR_SIGNED || dx >= 0.0 { 0 } else { 4 };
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
                    (b_axis, ax - ay, b_diag, ay * std::f32::consts::SQRT_2)
                } else {
                    let b_axis = if !DIR_SIGNED || dy >= 0.0 { 2 } else { 6 };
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
                    (b_axis, ay - ax, b_diag, ax * std::f32::consts::SQRT_2)
                };

                let dir_x = DIR_BINS[x];
                let axis_off = DENSITY_SIZE + axis_bin * dir_cells;
                let diag_off = DENSITY_SIZE + diag_bin * dir_cells;
                for &(cy, wy) in &dir_y {
                    if wy == 0.0 {
                        continue;
                    }
                    let row = cy * DIR_SIDE;
                    for &(cx, wx) in &dir_x {
                        let w = wy * wx;
                        if w == 0.0 {
                            continue;
                        }
                        let cell = row + cx;
                        vals[axis_off + cell] += axis_mag * w;
                        vals[diag_off + cell] += diag_mag * w;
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
        let mut tmp = [0.0f32; SIDE * SIDE];
        for (y, &row) in self.0.iter().enumerate() {
            if row == 0 {
                continue;
            }
            let base = y * SIDE;
            let mut rem = row;
            while rem != 0 {
                let x = rem.trailing_zeros() as usize;
                rem &= rem - 1;
                let x0 = x.saturating_sub(2);
                let x1 = (x + 2).min(SIDE - 1);
                for xx in x0..=x1 {
                    tmp[base + xx] += GAUSS_5[(xx as isize - x as isize + 2) as usize];
                }
            }
        }
        let mut blur = [0.0f32; SIDE * SIDE];
        for y in 0..SIDE {
            let y0 = y.saturating_sub(2);
            let y1 = (y + 2).min(SIDE - 1);
            let out_base = y * SIDE;
            for yy in y0..=y1 {
                let w = GAUSS_5[(y as isize - yy as isize + 2) as usize];
                let in_base = yy * SIDE;
                for x in 0..SIDE {
                    blur[out_base + x] += w * tmp[in_base + x];
                }
            }
        }
        let sample = |x: isize, y: isize| -> f32 {
            if (0..SIDE as isize).contains(&x) && (0..SIDE as isize).contains(&y) {
                blur[y as usize * SIDE + x as usize]
            } else {
                0.0
            }
        };
        let mut planes = [Mask::empty(); 4];
        for (x, y) in self.occupied() {
            let xi = x as isize;
            let yi = y as isize;
            // Compare gradient energy along the 4 axes on a 3x3 patch (or use blurred Sobel at neighbors).
            // Sum |dx|, |dy|, |dx+dy|/sqrt2, |dx-dy|/sqrt2 over the 3x3 window so the center of a symmetric
            // stroke still gets its exact dominant orientation.
            let mut e = [0.0f32; 4];
            for oy in -1..=1 {
                for ox in -1..=1 {
                    let cx = xi + ox;
                    let cy = yi + oy;
                    let tl = sample(cx - 1, cy - 1);
                    let tc = sample(cx, cy - 1);
                    let tr = sample(cx + 1, cy - 1);
                    let ml = sample(cx - 1, cy);
                    let mr = sample(cx + 1, cy);
                    let bl = sample(cx - 1, cy + 1);
                    let bc = sample(cx, cy + 1);
                    let br = sample(cx + 1, cy + 1);
                    let dx = (tr - tl) + 2.0 * (mr - ml) + (br - bl);
                    let dy = (bl - tl) + 2.0 * (bc - tc) + (br - tr);
                    e[0] += dx.abs();
                    e[1] += dy.abs();
                    e[2] += (dx + dy).abs() * std::f32::consts::FRAC_1_SQRT_2;
                    e[3] += (dx - dy).abs() * std::f32::consts::FRAC_1_SQRT_2;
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
        let mut dot = 0i32;
        for (&qv, &tv) in self.q_i16.iter().zip(template.data.iter()) {
            dot += i32::from(qv) * i32::from(tv);
        }
        dot as f32 * (self.q_scale * template.norm_inv)
    }

    /// Convert a precomputed unnormalized `ridge_score` to exact Mahalanobis cosine
    /// `(f^T A x) / sqrt((f^T A f) * (x^T A x))` using sparse symmetric quadratic form.
    pub fn to_mahalanobis_cosine(&self, raw_score: f32, template: &Feature) -> f32 {
        if self.q_mahal_inv == 0.0 {
            return 0.0;
        }
        let a = ridge_matrix();
        let s = template.norm_inv;
        let mut nz = [(0usize, 0.0f32); FEATURE_SIZE];
        let mut len = 0usize;
        for (i, &tv) in template.data.iter().enumerate() {
            if tv != 0 {
                nz[len] = (i, f32::from(tv) * s);
                len += 1;
            }
        }
        let active = &nz[..len];
        let mut diag = 0.0f32;
        let mut off = 0.0f32;
        for (idx, &(i, vi)) in active.iter().enumerate() {
            let row = &a[i * FEATURE_SIZE..];
            diag += vi * vi * row[i];
            let mut sum = 0.0f32;
            for &(j, vj) in &active[idx + 1..] {
                sum += row[j] * vj;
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
}
