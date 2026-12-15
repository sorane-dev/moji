//! Reading specimens in the browser. Two local turning histograms and
//! a moment-normalized low-resolution silhouette, plus islands and white.
//! The contact-sheet feature code uses a 1/32 fractional grid for sampling.

const N: usize = 128;
const P: usize = N * N;
const E: usize = 80;

fn mirror(i: i32) -> usize {
    if i < 0 {
        (-i) as usize
    } else if i >= N as i32 {
        2 * N - 2 - i as usize
    } else {
        i as usize
    }
}

fn smooth(input: &[f32], r: i32, sigma: f64) -> Vec<f32> {
    let mut gauss: Vec<f64> = (-r..=r)
        .map(|i| (-0.5 * (i as f64 / sigma).powi(2)).exp())
        .collect();
    let count = gauss.iter().sum::<f64>();
    for v in &mut gauss {
        *v /= count;
    }
    let kernel: Vec<f32> = gauss.into_iter().map(|v| v as f32).collect();
    let mut out = vec![0.; P];
    let mut tmp = vec![0.; P];
    for y in 0..N {
        for x in 0..N {
            let mut value = 0.;
            for (i, &w) in (-r..=r).zip(&kernel) {
                value += w * input[y * N + mirror(x as i32 + i)];
            }
            tmp[x * N + y] = value;
        }
    }
    for x in 0..N {
        for y in 0..N {
            let mut value = 0.;
            for (i, &w) in (-r..=r).zip(&kernel) {
                value += w * tmp[x * N + mirror(y as i32 + i)];
            }
            out[y * N + x] = value;
        }
    }
    out
}

fn derivatives(a: &[f32]) -> (Vec<f32>, Vec<f32>) {
    let mut dx = vec![0.; P];
    let mut dy = vec![0.; P];
    for i in 0..N {
        let t = mirror(i as i32 - 1) * N;
        let y = i * N;
        let b = mirror(i as i32 + 1) * N;
        for x in 0..N {
            let l = mirror(x as i32 - 1);
            let r = mirror(x as i32 + 1);
            dx[y + x] = 0.125
                * ((a[t + r] - a[t + l]) + (a[b + r] - a[b + l]) + 2. * (a[y + r] - a[y + l]));
            dy[y + x] = 0.125
                * ((a[b + r] + a[b + l] + 2. * a[b + x]) - (a[t + r] + a[t + l] + 2. * a[t + x]));
        }
    }
    (dx, dy)
}

fn interpolate(image: &[f32], x: i32, y: i32) -> f32 {
    let (ix, iy) = (x >> 5, y >> 5);
    let (rx, ry) = ((x & 31) as f32 / 32., (y & 31) as f32 / 32.);
    let at = |u: i32, v: i32| -> f32 {
        if (0..N as i32).contains(&u) && (0..N as i32).contains(&v) {
            image[v as usize * N + u as usize]
        } else {
            0.
        }
    };
    let top = (1. - rx) * at(ix, iy) + rx * at(ix + 1, iy);
    let low = (1. - rx) * at(ix, iy + 1) + rx * at(ix + 1, iy + 1);
    top * (1. - ry) + low * ry
}

fn crossing(a: &[f32]) -> Option<[f64; E]> {
    let b = smooth(a, 3, 0.94);
    let (dx, dy) = derivatives(&b);
    let mut hist = [0.; E];
    let mut count = 0;
    let mut total = 0.;
    for j in 0..P {
        let (u, v) = (dx[j], dy[j]);
        let m = u.hypot(v);
        if m <= 0.14 {
            continue;
        }
        count += 1;
        let x = (j % N) as f32;
        let y = (j / N) as f32;
        let index =
            ((v.atan2(u) * 4. / std::f32::consts::PI + 0.5).floor() as i32).rem_euclid(8) as usize;
        let angle = |t: f32| -> f32 {
            let i = ((x - t * (v / m)) * 32.).round_ties_even() as i32;
            let k = ((y + t * (u / m)) * 32.).round_ties_even() as i32;
            let a = interpolate(&dx, i, k);
            let b = interpolate(&dy, i, k);
            (u * b - v * a) / (m * a.hypot(b).max(0.01))
        };
        for (o, t) in [(0, 1.), (40, 3.)] {
            let z = (angle(t) - angle(-t)) * 2. + 2.5;
            let q = z.clamp(0., 4.) as usize;
            hist[o + 5 * index + q] += m as f64;
        }
        total += m as f64;
    }
    if count < 8 {
        return None;
    }
    for t in &mut hist {
        *t = (*t / total).sqrt();
    }
    Some(hist)
}

// Match the training set's reductions of 128-sample float32 rows. With
// very small vertical variance, cancellation in E[y²] − E[y]² matters.
fn sum_row(a: &[f32]) -> f32 {
    if a.len() > 128 {
        let (u, v) = a.split_at(a.len() / 2);
        return sum_row(u) + sum_row(v);
    }
    let mut r = [0f32; 8];
    for w in a.chunks_exact(8) {
        for i in 0..8 {
            r[i] += w[i];
        }
    }
    ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]))
}
fn moment(a: &[f32], p: &mut [f64]) {
    let total = sum_row(a);
    let pos = |i: usize| (i as f64 + 0.5) / 128.;
    let mut columns = [0f32; 128];
    let (mut x, mut y, mut u, mut v, mut w) = (0., 0., 0., 0., 0.);
    for (j, row) in a.chunks_exact(128).enumerate() {
        let val = (sum_row(row) / total) as f64;
        y += val * pos(j);
        v += val * pos(j).powi(2);
        let mut s = 0.;
        for (i, &a) in row.iter().enumerate() {
            columns[i] += a;
            s += a as f64 * pos(i);
        }
        w += s * pos(j);
    }
    for (i, a) in columns.into_iter().enumerate() {
        let val = (a / total) as f64;
        x += val * pos(i);
        u += val * pos(i).powi(2);
    }
    let rx = (u - x * x).sqrt();
    let ry = (v - y * y).sqrt();
    if rx > 1e-7 && ry > 1e-7 {
        p[..6].copy_from_slice(&[
            ((total / P as f32).ln()) as f64,
            x,
            y,
            rx.ln(),
            ry.ln(),
            (w / total as f64 - x * y) / (rx * ry),
        ]);
    }
}
fn silhouette(a: &[f32], props: &[f64]) -> Vec<f64> {
    let b = smooth(a, 7, 2.3);
    let coords = |axis: usize| {
        let ratio = 128. * props[axis + 3].exp() / 4.15;
        let start = 128. * props[axis + 1] - ratio * 11.5 - 0.5;
        // The training environment uses full-precision bilinear
        // interpolation for inverse affine maps but 1/32 for remap.
        (0..24)
            .map(|j| start + ratio * j as f64)
            .collect::<Vec<_>>()
    };
    let cols = coords(0);
    let mut out = Vec::with_capacity(576);
    for j in coords(1) {
        for &i in &cols {
            let (x, y) = (i.floor() as i32, j.floor() as i32);
            let at = |u: i32, v: i32| {
                if (0..128).contains(&u) && (0..128).contains(&v) {
                    b[(v * 128 + u) as usize] as f64
                } else {
                    0.
                }
            };
            let (p, q) = (i - x as f64, j - y as f64);
            let row = |v| (1. - p) * at(x, v) + p * at(x + 1, v);
            out.push((1. - q) * row(y) + q * row(y + 1));
        }
    }
    let norm = out.iter().map(|v| v * v).sum::<f64>().sqrt().max(0.001);
    for v in &mut out {
        *v /= norm;
    }
    out
}

fn count(a: &[f64]) -> [f64; 3] {
    let mut seen = vec![false; P];
    let mut q = vec![];
    let (mut black, mut closed, mut area) = (0usize, 0usize, 0usize);
    for i in 0..P {
        if seen[i] {
            continue;
        }
        let ink = a[i] >= 0.5;
        q.push(i);
        seen[i] = true;
        let mut n = 0;
        let mut outside = false;
        while let Some(j) = q.pop() {
            n += 1;
            let (u, v) = (j % N, j / N);
            outside |= u == 0 || v == 0 || u + 1 == N || v + 1 == N;
            for y in v.saturating_sub(1)..=(v + 1).min(N - 1) {
                for x in u.saturating_sub(1)..=(u + 1).min(N - 1) {
                    let k = y * N + x;
                    if (ink || y == v || x == u) && !seen[k] && (a[k] >= 0.5) == ink {
                        q.push(k);
                        seen[k] = true;
                    }
                }
            }
        }
        if ink {
            black += 1;
        } else if !outside {
            closed += 1;
            area += n;
        }
    }
    [black as f64, closed as f64, area as f64]
}

pub fn observe(bytes: &[f64]) -> Option<Vec<f64>> {
    if bytes.len() != P || bytes.iter().any(|x| !(0.0..=255.).contains(x)) {
        return None;
    }
    let v = bytes.iter().map(|x| x / 255.).collect::<Vec<_>>();
    let a = v.iter().map(|x| *x as f32).collect::<Vec<_>>();
    let mut props = super::kana_space::finish::kana_lens::properties(&v)?;
    moment(&a, &mut props);
    let mut out = props.to_vec();
    out.extend(crossing(&a)?);
    out.extend(silhouette(&a, &props));
    out.extend(count(&v));
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn connected() {
        let mut a = vec![0.; P];
        for y in 0..25 {
            for x in 0..25 {
                if x > 1 && x < 20 && y > 1 && y < 20 {
                    continue;
                }
                a[y * N + x] = 1.;
            }
        }
        a[25 * N + 25] = 1.;
        assert_eq!(count(&a), [1., 1., 324.]);
        a[29 * N + 29] = 1.;
        assert_eq!(count(&a), [2., 1., 324.]);
        assert!(observe(&a[..18]).is_none());
    }
}
